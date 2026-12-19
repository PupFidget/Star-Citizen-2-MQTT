"""MQTT client, availability lifecycle, telemetry publisher, and command handler."""

from __future__ import annotations

import asyncio
import copy
import inspect
import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable

import paho.mqtt.client as mqtt

from . import SDK_VERSION
from .config import AppConfig
from .discovery import (
    ALLOWLIST_PATH,
    MQTT_SEGMENT_RE,
    build_discovery_configs,
    load_actions_allowlist,
    validate_topic_prefix,
)

logger = logging.getLogger(__name__)

CommandDispatchCallback = Callable[[dict[str, Any]], Any | Awaitable[Any]]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _gauge_pct(gauge: Any) -> float | None:
    if not isinstance(gauge, dict):
        return None
    cur = gauge.get("current")
    mx = gauge.get("max")
    if cur is None or mx is None:
        return None
    try:
        mx_f = float(mx)
        cur_f = float(cur)
    except (TypeError, ValueError):
        return None
    if mx_f <= 0.0:
        return None
    pct = (cur_f / mx_f) * 100.0
    return round(max(0.0, min(100.0, pct)), 2)


def _strip_instruments_from_vehicle_state(state: dict[str, Any]) -> dict[str, Any]:
    out = copy.copy(state)
    flight = state.get("flight")
    if isinstance(flight, dict):
        out["flight"] = {
            "state": flight.get("state"),
            "settings": flight.get("settings"),
        }
    return out


class _EntityActionRateLimiter:
    """Sliding-window per-entity rate limiter to block runaway HA automations."""

    def __init__(self, *, max_calls: int = 5, window_seconds: float = 1.0, time_fn: Callable[[], float] = time.monotonic) -> None:
        self._max_calls = max(1, int(max_calls))
        self._window = max(0.05, float(window_seconds))
        self._time_fn = time_fn
        self._history: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self._time_fn()
        cutoff = now - self._window
        with self._lock:
            dq = self._history.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self._max_calls:
                return False
            dq.append(now)
            return True


class MqttPublisher:
    """Manages Mosquitto connection, HA Discovery, state topics, and command routing."""

    def __init__(
        self,
        config: AppConfig,
        *,
        on_command_dispatch: CommandDispatchCallback | None = None,
        allowlist_path: Path = ALLOWLIST_PATH,
        mqtt_client: Any | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._config = config
        self._on_command_dispatch = on_command_dispatch
        self._allowlist = load_actions_allowlist(allowlist_path)
        self._denylist_regexes = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in self._allowlist.get("denylist_patterns", [])
        ]
        self._hold_bounds = self._allowlist.get("hold_ms_bounds", {"min": 50, "max": 5000, "default": 500})
        self._actions: dict[str, Any] = self._allowlist.get("actions", {})
        self._loop = loop

        self._topic_prefix = validate_topic_prefix(config.topic_prefix, label="topic_prefix")
        discovery_prefix = validate_topic_prefix(config.discovery_prefix, label="discovery_prefix")
        self._discovery_entities = build_discovery_configs(
            app_version=config.app_version,
            discovery_prefix=discovery_prefix,
            topic_prefix=self._topic_prefix,
            allowlist=self._allowlist,
        )
        self._entity_by_id = {ent.entity_id: ent for ent in self._discovery_entities}
        self._control_entity_ids = {
            spec["ha_entity"]["entity_id"] for spec in self._actions.values()
        }
        self._action_by_control_eid = {
            spec["ha_entity"]["entity_id"]: action_name
            for action_name, spec in self._actions.items()
        }
        self._sensor_entity_ids = set(self._entity_by_id.keys()) - self._control_entity_ids
        self._command_rate_limiter = _EntityActionRateLimiter(
            max_calls=config.command_rate_limit_per_sec,
            window_seconds=1.0,
        )
        self._disabled_sensors: set[str] = set()
        self._disabled_controls: set[str] = set()
        self._disabled_action_names: set[str] = set()

        self._client_injected = mqtt_client is not None
        if mqtt_client is not None:
            self._client = mqtt_client
        else:
            self._client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                client_id=config.mqtt_client_id,
                protocol=mqtt.MQTTv311,
            )

        self._state_lock = threading.RLock()
        self._mqtt_connected = False
        self._bridge_connected = False
        self._local_mock_active = False
        self._game_connected = False
        self._game_spawned = False
        self._patch_mode = "unknown"
        self._connection_state = "disconnected"
        self._sdk_version = SDK_VERSION
        self._actions_supported = False
        self._source_mode = "live"
        self._last_frame_ts: str | None = None
        self._frame_times: deque[float] = deque(maxlen=60)
        self._last_bridge_state_pub: float = 0.0
        self._last_bridge_state_sig: tuple[Any, ...] | None = None

        self._availability_cache: dict[str, str] = {}
        self._latest_ship_state: dict[str, Any] | None = None
        self._latest_telemetry: dict[str, Any] | None = None
        self._last_status: dict[str, Any] | None = None
        self._ship_group_seeded = False
        self._pilot_group_seeded = False
        self._game_group_seeded = False

        self._configure_client()

    @property
    def is_connected(self) -> bool:
        with self._state_lock:
            return self._mqtt_connected

    @property
    def patch_mode(self) -> str:
        with self._state_lock:
            return self._patch_mode

    @property
    def connection_state(self) -> str:
        with self._state_lock:
            return self._connection_state

    @property
    def sdk_version(self) -> str:
        with self._state_lock:
            return self._sdk_version

    @property
    def source_mode(self) -> str:
        with self._state_lock:
            return self._source_mode

    @property
    def game_connected(self) -> bool:
        with self._state_lock:
            return self._game_connected

    @property
    def game_spawned(self) -> bool:
        with self._state_lock:
            return self._game_spawned

    @property
    def actions_supported(self) -> bool:
        with self._state_lock:
            return self._actions_supported

    @property
    def latest_telemetry(self) -> dict[str, Any] | None:
        with self._state_lock:
            return self._latest_telemetry

    @property
    def last_status(self) -> dict[str, Any] | None:
        with self._state_lock:
            return copy.deepcopy(self._last_status) if self._last_status is not None else None

    @property
    def last_frame_ts(self) -> str | None:
        with self._state_lock:
            return self._last_frame_ts

    @property
    def frame_rate_hz(self) -> float:
        with self._state_lock:
            if len(self._frame_times) < 2:
                return 0.0
            span = self._frame_times[-1] - self._frame_times[0]
            if span <= 0:
                return 0.0
            return round((len(self._frame_times) - 1) / span, 2)

    def _t(self, suffix: str) -> str:
        return f"{self._topic_prefix}/{suffix}"

    def _configure_client(self) -> None:
        self._client.will_set(self._t("status"), payload="offline", qos=1, retain=True)
        if self._config.mqtt_username:
            self._client.username_pw_set(self._config.mqtt_username, self._config.mqtt_password)
        if self._config.mqtt_ssl and hasattr(self._client, "tls_set"):
            self._client.tls_set()
        if hasattr(self._client, "reconnect_delay_set"):
            self._client.reconnect_delay_set(min_delay=1, max_delay=10)

        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def start(self) -> None:
        """Start background MQTT network loop and connect asynchronously."""
        if not self._config.mqtt_host and not self._client_injected:
            logger.error("SC_MQTT_HOST / mqtt_host is empty; MQTT publisher is disabled")
            return
        if self._loop is None:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
        logger.info(
            "Connecting to MQTT broker at %s:%s (keepalive=%ss, ssl=%s)",
            self._config.mqtt_host,
            self._config.mqtt_port,
            self._config.mqtt_keepalive,
            self._config.mqtt_ssl,
        )
        self._client.connect_async(
            self._config.mqtt_host,
            port=self._config.mqtt_port,
            keepalive=self._config.mqtt_keepalive,
        )
        self._client.loop_start()

    def stop(self) -> None:
        """Publish offline availability/status, flush QoS-1 publishes, and disconnect."""
        infos: list[Any] = []
        with self._state_lock:
            if self._mqtt_connected:
                for subtopic in (
                    "bridge/availability",
                    "ship/availability",
                    "pilot/availability",
                    "actions/availability",
                ):
                    info = self._publish_availability(subtopic, "offline", force=True)
                    if info is not None:
                        infos.append(info)
                status_info = self._publish_raw(self._t("status"), "offline", qos=1, retain=True)
                if status_info is not None:
                    infos.append(status_info)
                self._mqtt_connected = False
        for info in infos:
            wait_fn = getattr(info, "wait_for_publish", None)
            if callable(wait_fn):
                try:
                    wait_fn(timeout=2.0)
                except Exception:
                    pass
        try:
            self._client.disconnect()
        except Exception:
            pass
        try:
            self._client.loop_stop()
        except Exception:
            pass

    def _publish_raw(self, topic: str, payload: str, *, qos: int = 0, retain: bool = False) -> Any:
        try:
            return self._client.publish(topic, payload=payload, qos=qos, retain=retain)
        except Exception as exc:
            logger.warning("Failed publishing to %s: %s", topic, exc)
            return None

    def _publish_json(self, topic: str, data: dict[str, Any], *, qos: int = 0, retain: bool = False) -> Any:
        return self._publish_raw(topic, json.dumps(data, separators=(",", ":")), qos=qos, retain=retain)

    def _publish_availability(self, subtopic: str, state: str, *, force: bool = False) -> Any:
        with self._state_lock:
            if not force and self._availability_cache.get(subtopic) == state:
                return None
            self._availability_cache[subtopic] = state
        return self._publish_raw(self._t(subtopic), state, qos=1, retain=True)

    def publish_discovery(self) -> None:
        """Publish retained Home Assistant MQTT Discovery payloads (clearing disabled entities)."""
        with self._state_lock:
            disabled_all = self._disabled_sensors | self._disabled_controls
        published = 0
        cleared = 0
        for entity in self._discovery_entities:
            if entity.entity_id in disabled_all:
                self._publish_raw(entity.topic, "", qos=1, retain=True)
                cleared += 1
            else:
                self._publish_json(entity.topic, entity.payload, qos=1, retain=True)
                published += 1
        logger.info(
            "Published %d Home Assistant MQTT Discovery configs (%d disabled/cleared)",
            published,
            cleared,
        )

    def get_entity_filters(self) -> dict[str, Any]:
        """Return current user-disabled sensor and control entity IDs."""
        with self._state_lock:
            disabled_all = self._disabled_sensors | self._disabled_controls
            total = len(self._discovery_entities)
            return {
                "disabled_sensors": sorted(self._disabled_sensors),
                "disabled_controls": sorted(self._disabled_controls),
                "active_entities_count": max(0, total - len(disabled_all)),
                "total_entities_count": total,
            }

    @staticmethod
    def _sanitize_entity_id_list(values: Iterable[Any] | None) -> set[str]:
        result: set[str] = set()
        if not values:
            return result
        for raw in values:
            eid = str(raw).strip()
            if not eid:
                continue
            if not MQTT_SEGMENT_RE.fullmatch(eid):
                raise ValueError(f"Invalid entity_id {eid!r}: must match ^[a-z0-9_]+$")
            result.add(eid)
        return result

    def apply_entity_filters(
        self,
        disabled_sensors: Iterable[str] | None,
        disabled_controls: Iterable[str] | None,
    ) -> dict[str, list[str]]:
        """Update disabled entity sets and sync MQTT Discovery retained topics."""
        new_sensors = self._sanitize_entity_id_list(disabled_sensors) & self._sensor_entity_ids
        new_controls = self._sanitize_entity_id_list(disabled_controls) & self._control_entity_ids
        new_actions = {
            self._action_by_control_eid[eid]
            for eid in new_controls
            if eid in self._action_by_control_eid
        }

        with self._state_lock:
            prev_all = self._disabled_sensors | self._disabled_controls
            next_all = new_sensors | new_controls
            newly_disabled = sorted(next_all - prev_all)
            newly_enabled = sorted(prev_all - next_all)
            self._disabled_sensors = new_sensors
            self._disabled_controls = new_controls
            self._disabled_action_names = new_actions
            mqtt_ready = self._mqtt_connected

        if mqtt_ready:
            for eid in newly_disabled:
                ent = self._entity_by_id.get(eid)
                if ent is not None:
                    self._publish_raw(ent.topic, "", qos=1, retain=True)
            for eid in newly_enabled:
                ent = self._entity_by_id.get(eid)
                if ent is not None:
                    self._publish_json(ent.topic, ent.payload, qos=1, retain=True)

        if newly_disabled or newly_enabled:
            logger.info(
                "Updated HA Discovery filters: unpublished=%d, republished=%d",
                len(newly_disabled),
                len(newly_enabled),
            )
        return {
            "unpublished": newly_disabled,
            "republished": newly_enabled,
        }

    def handle_config_update(self, payload: dict[str, Any]) -> None:
        """Handle live config_update message from pc-bridge."""
        filters = payload.get("entity_filters")
        if isinstance(filters, dict):
            self.apply_entity_filters(
                filters.get("disabled_sensors"),
                filters.get("disabled_controls"),
            )

    def _publish_bridge_state(self, *, force: bool = False) -> None:
        with self._state_lock:
            effective_connected = self._bridge_connected or self._local_mock_active
            sig = (
                effective_connected,
                self._game_connected,
                self._patch_mode,
                self._connection_state,
                self._sdk_version,
                self._actions_supported,
                self._source_mode,
                self._game_spawned,
            )
            now = time.monotonic()
            if not force and sig == self._last_bridge_state_sig and (now - self._last_bridge_state_pub) < 1.0:
                return
            self._last_bridge_state_sig = sig
            self._last_bridge_state_pub = now
            payload = {
                "connected": effective_connected,
                "game_connected": self._game_connected,
                "patch_mode": self._patch_mode,
                "connection_state": self._connection_state,
                "sdk_version": self._sdk_version,
                "actions_supported": self._actions_supported,
                "source_mode": self._source_mode,
                "game_spawned": self._game_spawned,
                "frame_rate_hz": self.frame_rate_hz,
                "last_frame_ts": self._last_frame_ts,
            }
        self._publish_json(self._t("bridge/state"), payload, qos=1, retain=True)

    # ------------------------------------------------------------------
    # paho-mqtt callbacks
    # ------------------------------------------------------------------
    def _on_connect(self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        failed = getattr(reason_code, "is_failure", False)
        if failed or (isinstance(reason_code, int) and reason_code != 0):
            logger.error("MQTT connection rejected: %s", reason_code)
            return

        with self._state_lock:
            self._mqtt_connected = True
            self._ship_group_seeded = False
            self._pilot_group_seeded = False
            self._game_group_seeded = False
            bridge_state = "online" if (self._bridge_connected or self._local_mock_active) else "offline"
            if bridge_state == "online":
                ship_state = self._availability_cache.get("ship/availability", "offline")
                pilot_state = self._availability_cache.get("pilot/availability", "offline")
                actions_state = (
                    "online"
                    if (self._game_connected and self._actions_supported)
                    else "offline"
                )
            else:
                ship_state = "offline"
                pilot_state = "offline"
                actions_state = "offline"

        logger.info("Connected to MQTT broker")
        self._publish_raw(self._t("status"), "online", qos=1, retain=True)
        self.publish_discovery()

        self._publish_availability("bridge/availability", bridge_state, force=True)
        self._publish_availability("ship/availability", ship_state, force=True)
        self._publish_availability("pilot/availability", pilot_state, force=True)
        self._publish_availability("actions/availability", actions_state, force=True)
        self._publish_bridge_state(force=True)

        client.subscribe(self._t("command/+"), qos=1)

    def _on_disconnect(
        self,
        client: Any,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        with self._state_lock:
            self._mqtt_connected = False
        logger.warning("Disconnected from MQTT broker: %s", reason_code)

    def _on_message(self, client: Any, userdata: Any, msg: Any) -> None:
        topic = getattr(msg, "topic", "")
        raw_payload = getattr(msg, "payload", b"")
        if isinstance(raw_payload, (bytes, bytearray)):
            payload_str = raw_payload.decode("utf-8", errors="replace")
        else:
            payload_str = str(raw_payload)

        prefix = f"{self._topic_prefix}/command/"
        if not topic.startswith(prefix):
            return
        action_id = topic[len(prefix):]
        if not action_id or action_id == "ack" or "/" in action_id:
            return

        if self._loop is not None and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self.handle_command_message(action_id, payload_str),
                self._loop,
            )
        else:
            self.process_command_sync(action_id, payload_str)

    # ------------------------------------------------------------------
    # Bridge / Telemetry lifecycle handlers
    # ------------------------------------------------------------------
    def set_local_mock_active(self, active: bool) -> None:
        """Update availability when HA-side local mock simulator starts or stops."""
        with self._state_lock:
            self._local_mock_active = active
            if active:
                self._bridge_connected = False
                self._source_mode = "mock"
                self._patch_mode = "5.0"
                self._connection_state = "connected"
                self._sdk_version = SDK_VERSION
                self._game_connected = True
                self._last_status = None
                self._publish_availability("bridge/availability", "online")
                self._publish_bridge_state(force=True)
            elif not self._bridge_connected:
                self._game_connected = False
                self._game_spawned = False
                self._patch_mode = "unknown"
                self._connection_state = "disconnected"
                self._actions_supported = False
                self._ship_group_seeded = False
                self._pilot_group_seeded = False
                self._game_group_seeded = False
                self._latest_ship_state = None
                self._last_status = None
                self._publish_availability("bridge/availability", "offline")
                self._publish_availability("ship/availability", "offline")
                self._publish_availability("pilot/availability", "offline")
                self._publish_availability("actions/availability", "offline")
                self._publish_bridge_state(force=True)

    def handle_hello(self, payload: dict[str, Any]) -> None:
        """Handle pc-bridge hello message."""
        with self._state_lock:
            self._bridge_connected = True
            self._local_mock_active = False
            self._source_mode = str(payload.get("source_mode") or "live")
            self._patch_mode = str(payload.get("patch_mode") or "5.0")
            self._connection_state = str(payload.get("connection_state") or ("connected" if payload.get("game_connected") else "waiting_for_game"))
            self._sdk_version = str(payload.get("sdk_version") or SDK_VERSION)
            self._game_connected = bool(payload.get("game_connected", False))
            self._game_spawned = bool(payload.get("game_spawned", False))
            self._actions_supported = bool(payload.get("actions_supported", False))

            self._publish_availability("bridge/availability", "online")
            actions_online = self._game_connected and self._actions_supported
            self._publish_availability("actions/availability", "online" if actions_online else "offline")
            if not self._game_connected or not self._game_spawned:
                self._ship_group_seeded = False
                self._pilot_group_seeded = False
                self._latest_ship_state = None
                self._publish_availability("ship/availability", "offline")
                self._publish_availability("pilot/availability", "offline")
            self._publish_bridge_state(force=True)

        filters = payload.get("entity_filters")
        if isinstance(filters, dict):
            self.apply_entity_filters(
                filters.get("disabled_sensors"),
                filters.get("disabled_controls"),
            )

    def handle_status(self, payload: dict[str, Any]) -> None:
        """Handle pc-bridge status update."""
        with self._state_lock:
            self._bridge_connected = True
            self._local_mock_active = False
            self._last_status = copy.deepcopy(payload)
            self._game_connected = bool(payload.get("game_connected", False))
            self._game_spawned = bool(payload.get("game_spawned", False))
            self._patch_mode = str(payload.get("patch_mode") or self._patch_mode)
            if payload.get("connection_state"):
                self._connection_state = str(payload["connection_state"])
            elif self._game_connected:
                self._connection_state = "connected"
            if payload.get("sdk_version"):
                self._sdk_version = str(payload["sdk_version"])
            self._actions_supported = bool(payload.get("actions_supported", False))

            self._publish_availability("bridge/availability", "online")
            if not self._game_connected or not self._game_spawned:
                self._ship_group_seeded = False
                self._pilot_group_seeded = False
                self._latest_ship_state = None
                self._publish_availability("ship/availability", "offline")
                self._publish_availability("pilot/availability", "offline")

            actions_online = self._game_connected and self._actions_supported
            self._publish_availability("actions/availability", "online" if actions_online else "offline")
            self._publish_bridge_state(force=True)

    def handle_bridge_disconnect(self, reason: str = "closed") -> None:
        """Handle pc-bridge WebSocket disconnect or dead-peer timeout."""
        logger.info("Marking bridge offline (%s)", reason)
        with self._state_lock:
            self._bridge_connected = False
            if self._local_mock_active:
                return
            self._game_connected = False
            self._game_spawned = False
            self._patch_mode = "unknown"
            self._connection_state = "disconnected"
            self._actions_supported = False
            self._ship_group_seeded = False
            self._pilot_group_seeded = False
            self._game_group_seeded = False
            self._latest_ship_state = None
            self._last_status = None
            self._publish_availability("bridge/availability", "offline")
            self._publish_availability("ship/availability", "offline")
            self._publish_availability("pilot/availability", "offline")
            self._publish_availability("actions/availability", "offline")
            self._publish_bridge_state(force=True)

    def handle_telemetry(self, payload: dict[str, Any], *, from_local_mock: bool = False) -> None:
        """Normalize group topics and publish MQTT telemetry + availability."""
        with self._state_lock:
            new_patch_mode = str(payload.get("patch_mode") or "5.0")
            if from_local_mock:
                self._local_mock_active = True
                self._actions_supported = True
            else:
                self._bridge_connected = True

            self._frame_times.append(time.monotonic())
            self._last_frame_ts = _utc_now_iso()
            self._latest_telemetry = payload

            self._source_mode = str(payload.get("source_mode") or self._source_mode)
            self._patch_mode = new_patch_mode
            self._connection_state = "connected"
            if payload.get("sdk_version"):
                self._sdk_version = str(payload["sdk_version"])
            self._game_connected = True
            self._game_spawned = bool(payload.get("game_spawned", False))

            vehicle = payload.get("vehicle")
            vehicle_state = vehicle.get("state") if isinstance(vehicle, dict) else None
            actor = payload.get("actor")
            weapons = payload.get("weapons")
            turret = payload.get("turret")
            force_feedback = payload.get("force_feedback")
            events_frame = payload.get("events")
            game_frame = payload.get("game")

            ship_online = self._game_spawned and isinstance(vehicle_state, dict)
            pilot_online = self._game_spawned and isinstance(actor, dict)
            actions_online = self._game_connected and self._actions_supported

            if not ship_online:
                self._ship_group_seeded = False
                self._latest_ship_state = None
            if not pilot_online:
                self._pilot_group_seeded = False

            self._publish_availability("bridge/availability", "online")
            self._publish_availability("ship/availability", "online" if ship_online else "offline")
            self._publish_availability("pilot/availability", "online" if pilot_online else "offline")
            self._publish_availability("actions/availability", "online" if actions_online else "offline")

            changed = set(payload.get("changed_groups") or [])

            # Game state & optional debug info (available even at main menu / loading)
            if isinstance(game_frame, dict) and (
                not changed or "game" in changed or "game.debug" in changed or not self._game_group_seeded
            ):
                self._publish_json(self._t("game/state"), game_frame, qos=0, retain=True)
                self._game_group_seeded = True

            if ship_online:
                # Ship state (non-instrument fields)
                if not changed or "vehicle.state" in changed or not self._ship_group_seeded:
                    stripped = _strip_instruments_from_vehicle_state(vehicle_state)
                    self._latest_ship_state = stripped
                    self._publish_json(self._t("ship/state"), stripped, qos=0, retain=True)

                # Ship instruments
                flight = vehicle_state.get("flight")
                instruments = flight.get("instruments") if isinstance(flight, dict) else None
                if isinstance(instruments, dict) and (
                    not changed or "vehicle.instruments" in changed or not self._ship_group_seeded
                ):
                    self._publish_json(self._t("ship/instruments"), instruments, qos=0, retain=False)

                # Weapons + Turret
                if (isinstance(weapons, dict) or isinstance(turret, dict)) and (
                    not changed or "weapons" in changed or "turret" in changed or not self._ship_group_seeded
                ):
                    weapons_payload: dict[str, Any] = copy.copy(weapons) if isinstance(weapons, dict) else {}
                    weapons_payload["turret"] = turret if isinstance(turret, dict) else None
                    self._publish_json(self._t("ship/weapons"), weapons_payload, qos=0, retain=True)

                # Force Feedback
                if isinstance(force_feedback, dict) and (
                    not changed or "force_feedback" in changed or not self._ship_group_seeded
                ):
                    self._publish_json(self._t("ship/force_feedback"), force_feedback, qos=0, retain=False)

                self._ship_group_seeded = True

            # Pilot vitals + derived *_pct + actor.environment
            if pilot_online:
                vitals = actor.get("vitals")
                env = actor.get("environment")
                if isinstance(vitals, dict) and (
                    not changed
                    or "actor.vitals" in changed
                    or "actor.environment" in changed
                    or not self._pilot_group_seeded
                ):
                    vitals_payload = copy.copy(vitals)
                    vitals_payload["health_pct"] = _gauge_pct(vitals.get("health"))
                    vitals_payload["oxygen_pct"] = _gauge_pct(vitals.get("oxygen"))
                    vitals_payload["hunger_pct"] = _gauge_pct(vitals.get("hunger"))
                    vitals_payload["thirst_pct"] = _gauge_pct(vitals.get("thirst"))
                    if isinstance(env, dict):
                        vitals_payload["external_temperature"] = env.get("external_temperature")
                        vitals_payload["ambient_radiation_rate"] = env.get("ambient_radiation_rate")
                        vitals_payload["breathable_atmosphere"] = env.get("breathable_atmosphere")
                    self._publish_json(self._t("pilot/vitals"), vitals_payload, qos=0, retain=True)

                # Pilot state (never log uec_balance at INFO+)
                actor_state = actor.get("state")
                if isinstance(actor_state, dict) and (
                    not changed or "actor.state" in changed or not self._pilot_group_seeded
                ):
                    self._publish_json(self._t("pilot/state"), actor_state, qos=0, retain=True)

                self._pilot_group_seeded = True

            # Events
            if isinstance(events_frame, dict):
                events_list = events_frame.get("events") or []
                if events_list:
                    last_evt = events_list[-1].get("type", "UNSPECIFIED") if isinstance(events_list[-1], dict) else "UNSPECIFIED"
                    self._publish_json(
                        self._t("events"),
                        {
                            "last_event": last_evt,
                            "events": events_list,
                            "timestamp": self._last_frame_ts,
                        },
                        qos=1,
                        retain=False,
                    )

            self._publish_bridge_state(force=False)

    def handle_command_ack(self, ack_payload: dict[str, Any]) -> None:
        """Publish incoming command_ack from pc-bridge or local mock to MQTT."""
        self._publish_json(self._t("command/ack"), ack_payload, qos=1, retain=False)

    # ------------------------------------------------------------------
    # Command Validation, Idempotency & Dispatch
    # ------------------------------------------------------------------
    def validate_action_command(self, action_id: str, hold_ms: Any) -> tuple[bool, str, str, int | None]:
        """Validate action against hard denylist, allowlist, and hold_ms bounds."""
        action_id = action_id.strip()
        for regex in self._denylist_regexes:
            if regex.search(action_id):
                return (
                    False,
                    "REJECTED_BLOCKED",
                    f"Action '{action_id}' is permanently blocked by safety denylist",
                    None,
                )

        if action_id not in self._actions:
            return (
                False,
                "REJECTED_NOT_ALLOWLISTED",
                f"Action '{action_id}' is not in the safety allowlist",
                None,
            )

        spec = self._actions[action_id]
        holdable = bool(spec.get("holdable", False))

        if hold_ms is not None:
            if not holdable:
                return (
                    False,
                    "HOLD_NOT_ALLOWED",
                    f"Action '{action_id}' is not holdable",
                    None,
                )
            if isinstance(hold_ms, bool) or not isinstance(hold_ms, int):
                return (
                    False,
                    "HOLD_NOT_ALLOWED",
                    f"Invalid hold_ms={hold_ms!r}; integer required",
                    None,
                )
            min_ms = int(spec.get("hold_ms_min") or self._hold_bounds.get("min", 50))
            max_ms = int(spec.get("hold_ms_max") or self._hold_bounds.get("max", 5000))
            if hold_ms < min_ms or hold_ms > max_ms:
                return (
                    False,
                    "HOLD_NOT_ALLOWED",
                    f"hold_ms={hold_ms} outside allowed bounds [{min_ms}, {max_ms}]",
                    None,
                )
            resolved_hold: int | None = hold_ms
        else:
            resolved_hold = int(spec.get("hold_ms_default") or self._hold_bounds.get("default", 500)) if holdable else None

        return True, "OK", "Validated", resolved_hold

    @staticmethod
    def parse_command_payload(payload_str: str) -> tuple[str, str, Any]:
        """Parse plain string or JSON command payload into (request_id, cmd_state, hold_ms)."""
        stripped = payload_str.strip()
        request_id = str(uuid.uuid4())
        hold_ms: Any = None
        cmd_state = stripped.upper() if stripped else "PRESS"

        if stripped.startswith(("{", "[")):
            try:
                data = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON command payload: {exc}") from exc
            if not isinstance(data, dict):
                raise ValueError("JSON command payload must decode to a JSON object")
            if isinstance(data.get("request_id"), str) and data["request_id"]:
                request_id = data["request_id"]
            if "hold_ms" in data:
                hold_ms = data["hold_ms"]
            raw_state = (
                data.get("payload")
                or data.get("state")
                or data.get("command")
                or data.get("action")
            )
            cmd_state = str(raw_state).strip().upper() if raw_state is not None else "PRESS"
        return request_id, cmd_state, hold_ms

    def _get_switch_state(self, action_id: str) -> bool | None:
        with self._state_lock:
            state = self._latest_ship_state
        if not isinstance(state, dict):
            return None

        flight = state.get("flight") if isinstance(state.get("flight"), dict) else {}
        flight_state = flight.get("state") if isinstance(flight.get("state"), dict) else {}
        flight_settings = flight.get("settings") if isinstance(flight.get("settings"), dict) else {}
        power = state.get("power") if isinstance(state.get("power"), dict) else {}
        doors = state.get("doors") if isinstance(state.get("doors"), dict) else {}

        if action_id == "v_lights":
            val = state.get("lights_enabled")
            return bool(val) if val is not None else None
        if action_id == "v_toggle_landing_system":
            gear = flight_state.get("gear")
            return gear in ("DEPLOYED", "DEPLOYING") if gear is not None else None
        if action_id == "v_vtol_toggle":
            vtol = flight_state.get("vtol")
            return vtol in ("DEPLOYED", "DEPLOYING") if vtol is not None else None
        if action_id == "v_toggle_all_doors":
            open_state = doors.get("open_state")
            return (open_state == "OPENED") if open_state is not None else None
        if action_id == "v_toggle_all_doorlocks":
            lock_state = doors.get("lock_state")
            return (lock_state == "LOCKED") if lock_state is not None else None
        if action_id == "v_light_amplification_toggle":
            val = flight_settings.get("flight_light_amplification")
            return bool(val) if val is not None else None

        setting_map = {
            "v_ifcs_vector_decoupling_toggle": "ifcs_coupled",
            "v_ifcs_throttle_swap_mode": "ifcs_cruise_mode",
            "v_ifcs_speed_limiter_toggle": "ifcs_speed_limiter",
            "v_ifcs_toggle_esp": "ifcs_esp",
            "v_ifcs_toggle_gforce_safety": "ifcs_g_safe",
            "v_ifcs_gravity_compensation_toggle": "ifcs_gravity_compensation",
            "v_ifcs_proximity_assist_toggle": "ifcs_proximity_assist",
            "v_ifcs_stability_toggle": "ifcs_stability",
            "v_ifcs_wind_compensation_toggle": "ifcs_wind_compensation",
        }
        if action_id in setting_map:
            avail_obj = flight_settings.get(setting_map[action_id])
            if isinstance(avail_obj, dict) and "active" in avail_obj:
                return bool(avail_obj["active"])
            if isinstance(avail_obj, dict) and "enabled" in avail_obj:
                return bool(avail_obj["enabled"])
            return None

        power_map = {
            "v_power_toggle_thrusters": "engines",
            "v_power_toggle_weapons": "weapons",
            "v_power_toggle_shields": "shield_generators",
        }
        if action_id in power_map:
            field = power_map[action_id]
            if field in power and power[field] is not None:
                return bool(power[field])
            return None

        return None

    def _prepare_command_dispatch(self, action_id: str, payload_str: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Validate & check idempotency. Returns (ack_now, dispatch_payload)."""
        action_id = action_id.strip()
        try:
            request_id, cmd_state, hold_ms = self.parse_command_payload(payload_str)
        except ValueError as exc:
            return (
                {
                    "request_id": str(uuid.uuid4()),
                    "kind": "game_action",
                    "action_name": action_id or None,
                    "accepted": False,
                    "status": "FAILED",
                    "message": str(exc),
                },
                None,
            )

        ok, status, message, resolved_hold = self.validate_action_command(action_id, hold_ms)
        if not ok:
            return (
                {
                    "request_id": request_id,
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": status,
                    "message": message,
                },
                None,
            )

        with self._state_lock:
            bridge_active = self._bridge_connected or self._local_mock_active
            patch_mode = self._patch_mode
            actions_supported = self._actions_supported
            disabled_by_user = action_id in self._disabled_action_names

        if disabled_by_user:
            return (
                {
                    "request_id": request_id,
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "REJECTED_DISABLED_BY_USER",
                    "message": f"Control '{action_id}' is disabled in pc-bridge settings",
                },
                None,
            )

        if not bridge_active:
            return (
                {
                    "request_id": request_id,
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "GAME_DISCONNECTED",
                    "message": "PC bridge is not connected",
                },
                None,
            )

        if not actions_supported:
            return (
                {
                    "request_id": request_id,
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "ACTIONS_DISABLED",
                    "message": "Game Telemetry Actions are disabled in Star Citizen",
                },
                None,
            )

        if not self._command_rate_limiter.allow(action_id):
            return (
                {
                    "request_id": request_id,
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "RATE_LIMITED",
                    "message": f"Rate limit exceeded for '{action_id}' (max {self._config.command_rate_limit_per_sec}/s)",
                },
                None,
            )

        spec = self._actions[action_id]
        ha_entity = spec["ha_entity"]
        if ha_entity["domain"] == "switch" and cmd_state in ("ON", "OFF"):
            current = self._get_switch_state(action_id)
            requested = cmd_state == "ON"
            if current is not None and current == requested:
                logger.info("Idempotent no-op for switch %s already %s", action_id, cmd_state)
                return (
                    {
                        "request_id": request_id,
                        "kind": "game_action",
                        "action_name": action_id,
                        "accepted": True,
                        "status": "OK",
                        "message": "No-op: already in requested state",
                    },
                    None,
                )

        dispatch_payload = {
            "request_id": request_id,
            "kind": "game_action",
            "action_name": action_id,
            "hold_ms": resolved_hold,
            "control": None,
            "source_entity": ha_entity["default_entity_id"],
        }
        return None, dispatch_payload

    def process_command_sync(self, action_id: str, payload_str: str) -> None:
        """Synchronous command processing path (used when no asyncio loop is bound)."""
        ack_now, dispatch_payload = self._prepare_command_dispatch(action_id, payload_str)
        if ack_now is not None:
            self.handle_command_ack(ack_now)
            return
        assert dispatch_payload is not None
        if self._on_command_dispatch is None:
            self.handle_command_ack(
                {
                    "request_id": dispatch_payload["request_id"],
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "GAME_DISCONNECTED",
                    "message": "No command dispatcher available",
                }
            )
            return
        result = self._on_command_dispatch(dispatch_payload)
        if isinstance(result, dict):
            self.handle_command_ack(result)
        elif result is False:
            self.handle_command_ack(
                {
                    "request_id": dispatch_payload["request_id"],
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "GAME_DISCONNECTED",
                    "message": "PC bridge is not connected",
                }
            )

    async def handle_command_message(self, action_id: str, payload_str: str) -> None:
        """Async command processing path validating, checking idempotency, and dispatching."""
        ack_now, dispatch_payload = self._prepare_command_dispatch(action_id, payload_str)
        if ack_now is not None:
            self.handle_command_ack(ack_now)
            return
        assert dispatch_payload is not None

        if self._on_command_dispatch is None:
            self.handle_command_ack(
                {
                    "request_id": dispatch_payload["request_id"],
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "GAME_DISCONNECTED",
                    "message": "No command dispatcher available",
                }
            )
            return

        result = self._on_command_dispatch(dispatch_payload)
        if inspect.isawaitable(result):
            result = await result

        if isinstance(result, dict):
            self.handle_command_ack(result)
        elif result is False:
            self.handle_command_ack(
                {
                    "request_id": dispatch_payload["request_id"],
                    "kind": "game_action",
                    "action_name": action_id,
                    "accepted": False,
                    "status": "GAME_DISCONNECTED",
                    "message": "PC bridge is not connected",
                }
            )
