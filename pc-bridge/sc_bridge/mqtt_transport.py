"""Self-contained direct-to-MQTT transport for standalone pc-bridge --transport mqtt."""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable

import paho.mqtt.client as mqtt

from . import SDK_VERSION, __version__
from .allowlist import ActionAllowlist, ActionRateLimiter, MQTT_SEGMENT_RE, resolve_contract_dir
from .discovery import TOPIC_PREFIX, build_discovery_configs
from .ws_transport import utc_iso_now

logger = logging.getLogger(__name__)

CommandCallback = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
ConnectResetCallback = Callable[[], None]


def _calc_pct(gauge: dict[str, Any] | None) -> float | None:
    if not isinstance(gauge, dict):
        return None
    max_val = gauge.get("max", 0.0)
    cur_val = gauge.get("current", 0.0)
    if not isinstance(max_val, (int, float)) or max_val <= 0:
        return None
    return round((float(cur_val) / float(max_val)) * 100.0, 2)


def _strip_instruments_from_ship_state(vstate: dict[str, Any]) -> dict[str, Any]:
    out = dict(vstate)
    flight = out.get("flight")
    if isinstance(flight, dict):
        out["flight"] = {
            "state": flight.get("state"),
            "settings": flight.get("settings"),
        }
    return out


def _switch_current_state(action_name: str, ship_state: dict[str, Any] | None) -> bool | None:
    if not isinstance(ship_state, dict):
        return None

    if action_name == "v_lights":
        val = ship_state.get("lights_enabled")
        return bool(val) if isinstance(val, bool) else None

    flight = ship_state.get("flight")
    if action_name in ("v_toggle_landing_system", "v_vtol_toggle"):
        if not isinstance(flight, dict):
            return None
        fstate = flight.get("state")
        if not isinstance(fstate, dict):
            return None
        key = "gear" if action_name == "v_toggle_landing_system" else "vtol"
        dep = fstate.get(key)
        return (dep in ("DEPLOYED", "DEPLOYING")) if dep is not None else None

    if action_name in ("v_toggle_all_doors", "v_toggle_all_doorlocks"):
        doors = ship_state.get("doors")
        if not isinstance(doors, dict):
            return None
        if action_name == "v_toggle_all_doors":
            val = doors.get("open_state")
            return (val == "OPENED") if val is not None else None
        val = doors.get("lock_state")
        return (val == "LOCKED") if val is not None else None

    if action_name == "v_light_amplification_toggle":
        if not isinstance(flight, dict):
            return None
        fsettings = flight.get("settings")
        if not isinstance(fsettings, dict):
            return None
        val = fsettings.get("flight_light_amplification")
        return bool(val) if isinstance(val, bool) else None

    ifcs_map = {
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
    if action_name in ifcs_map:
        if not isinstance(flight, dict):
            return None
        fsettings = flight.get("settings")
        if not isinstance(fsettings, dict):
            return None
        sub = fsettings.get(ifcs_map[action_name])
        if not isinstance(sub, dict):
            return None
        active = sub.get("active")
        if isinstance(active, bool):
            return active
        enabled = sub.get("enabled")
        return bool(enabled) if isinstance(enabled, bool) else None

    power_map = {
        "v_power_toggle_thrusters": "engines",
        "v_power_toggle_weapons": "weapons",
        "v_power_toggle_shields": "shield_generators",
    }
    if action_name in power_map:
        power = ship_state.get("power")
        if not isinstance(power, dict):
            return None
        val = power.get(power_map[action_name])
        return bool(val) if isinstance(val, bool) else None

    return None


def parse_mqtt_command_payload(raw_payload: str | bytes) -> tuple[str, int | None]:
    """Parse string ('ON'/'OFF'/'TOGGLE'/'PRESS') or JSON command payload."""
    text = raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else str(raw_payload)
    stripped = text.strip()
    if stripped.startswith("{"):
        data = json.loads(stripped)
        if not isinstance(data, dict):
            raise ValueError("JSON command payload must be an object")
        action_val = (
            data.get("payload")
            or data.get("state")
            or data.get("action")
            or "PRESS"
        )
        hold_ms = data.get("hold_ms")
        return str(action_val).strip().upper(), hold_ms
    return stripped.upper(), None


class MqttTransport:
    """Standalone MQTT publisher & command subscriber mirroring ha-app topics."""

    def __init__(
        self,
        host: str,
        port: int = 1883,
        *,
        username: str = "",
        password: str = "",
        use_ssl: bool = False,
        keepalive: int = 10,
        client_id: str | None = None,
        on_command: CommandCallback | None = None,
        on_connect_reset: ConnectResetCallback | None = None,
        allowlist: ActionAllowlist | None = None,
        allowlist_path: Path | None = None,
        app_version: str = __version__,
        client_factory: Callable[..., Any] | None = None,
        disabled_sensors: Iterable[str] | None = None,
        disabled_controls: Iterable[str] | None = None,
        command_rate_limit_per_sec: int = 5,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.username = username
        self.password = password
        self.use_ssl = bool(use_ssl)
        self.keepalive = int(keepalive)
        self.client_id = client_id or f"sc_bridge_{uuid.uuid4().hex[:8]}"
        self._on_command = on_command
        self._on_connect_reset = on_connect_reset
        self._allowlist_path = allowlist_path or (resolve_contract_dir() / "actions_allowlist.json")
        self._allowlist = allowlist or ActionAllowlist(self._allowlist_path)
        self._app_version = app_version

        raw_allowlist = json.loads(Path(self._allowlist_path).read_text(encoding="utf-8"))
        self._switch_actions = {
            name
            for name, meta in (raw_allowlist.get("actions") or {}).items()
            if (meta.get("ha_entity") or {}).get("domain") == "switch"
        }
        self._discovery_configs = build_discovery_configs(
            app_version=self._app_version,
            allowlist_path=self._allowlist_path,
        )
        self._topic_by_entity_id: dict[str, str] = {
            cfg["default_entity_id"].split(".", 1)[1]: topic
            for topic, cfg in self._discovery_configs.items()
        }
        self._control_entity_ids = {
            (meta.get("ha_entity") or {}).get("entity_id")
            for meta in (raw_allowlist.get("actions") or {}).values()
            if (meta.get("ha_entity") or {}).get("entity_id")
        }
        self._sensor_entity_ids = set(self._topic_by_entity_id.keys()) - self._control_entity_ids
        self._disabled_sensors: set[str] = set()
        self._disabled_controls: set[str] = set()
        self._rate_limiter = ActionRateLimiter(max_calls=command_rate_limit_per_sec, window_seconds=1.0)
        if disabled_sensors or disabled_controls:
            self.apply_entity_filters(disabled_sensors, disabled_controls)

        self._lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._connected = False
        self._latest_ship_state: dict[str, Any] | None = None
        self._last_availability: dict[str, str] = {}
        self._frame_times: list[float] = []
        self._game_connected = False
        self._patch_mode = "5.0"
        self._connection_state = "disconnected"
        self._sdk_version = SDK_VERSION
        self._actions_supported = False

        factory = client_factory or mqtt.Client
        self._client = factory(mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id)
        if self.username:
            self._client.username_pw_set(self.username, self.password or None)
        if self.use_ssl:
            self._client.tls_set(cert_reqs=ssl.CERT_REQUIRED)

        self._client.will_set(
            f"{TOPIC_PREFIX}/status",
            payload="offline",
            qos=1,
            retain=True,
        )
        self._client.on_connect = self._handle_connect
        self._client.on_disconnect = self._handle_disconnect
        self._client.on_message = self._handle_message

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        with self._lock:
            if loop is not None:
                self._loop = loop
            else:
                try:
                    self._loop = asyncio.get_running_loop()
                except RuntimeError:
                    self._loop = None
        self._client.connect_async(self.host, self.port, keepalive=self.keepalive)
        self._client.loop_start()

    def stop(self) -> None:
        infos: list[Any] = []
        with self._lock:
            was_connected = self._connected
        if was_connected:
            for topic in (
                f"{TOPIC_PREFIX}/actions/availability",
                f"{TOPIC_PREFIX}/ship/availability",
                f"{TOPIC_PREFIX}/pilot/availability",
                f"{TOPIC_PREFIX}/bridge/availability",
                f"{TOPIC_PREFIX}/status",
            ):
                info = self._client.publish(topic, payload="offline", qos=1, retain=True)
                if info is not None:
                    infos.append(info)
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
        with self._lock:
            self._connected = False

    def _publish(self, topic: str, payload: str | dict[str, Any], *, qos: int, retain: bool) -> Any:
        data = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
        return self._client.publish(topic, payload=data, qos=qos, retain=retain)

    def _publish_availability(self, scope: str, state: str) -> None:
        with self._lock:
            if self._last_availability.get(scope) == state:
                return
            self._last_availability[scope] = state
        self._publish(f"{TOPIC_PREFIX}/{scope}", state, qos=1, retain=True)

    def _handle_connect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        if hasattr(reason_code, "is_failure") and reason_code.is_failure:
            logger.error("MQTT connect failed: %s", reason_code)
            return

        with self._lock:
            self._connected = True
            self._last_availability.clear()
            loop = self._loop
            reset_cb = self._on_connect_reset

        logger.info("Connected standalone MQTT transport to %s:%s", self.host, self.port)

        self._publish(f"{TOPIC_PREFIX}/status", "online", qos=1, retain=True)
        self.publish_discovery()
        self._publish_availability("bridge/availability", "online")
        self._client.subscribe(f"{TOPIC_PREFIX}/command/+", qos=1)

        if reset_cb is not None:
            if loop is not None and loop.is_running():
                loop.call_soon_threadsafe(reset_cb)
            else:
                reset_cb()

    def _handle_disconnect(
        self,
        client: Any,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        with self._lock:
            self._connected = False
        logger.warning("MQTT disconnected: %s", reason_code)

    @staticmethod
    def _sanitize_entity_ids(values: Iterable[Any] | None) -> set[str]:
        cleaned: set[str] = set()
        if not values:
            return cleaned
        for raw in values:
            eid = str(raw).strip()
            if not eid:
                continue
            if not MQTT_SEGMENT_RE.fullmatch(eid):
                raise ValueError(f"Invalid entity_id {eid!r}: must match ^[a-z0-9_]+$")
            cleaned.add(eid)
        return cleaned

    def apply_entity_filters(
        self,
        disabled_sensors: Iterable[str] | None,
        disabled_controls: Iterable[str] | None,
    ) -> dict[str, list[str]]:
        """Update entity filters and unpublish/republish retained HA MQTT Discovery topics."""
        new_sensors = self._sanitize_entity_ids(disabled_sensors) & self._sensor_entity_ids
        new_controls = self._sanitize_entity_ids(disabled_controls) & self._control_entity_ids
        with self._lock:
            prev_all = self._disabled_sensors | self._disabled_controls
            next_all = new_sensors | new_controls
            newly_disabled = sorted(next_all - prev_all)
            newly_enabled = sorted(prev_all - next_all)
            self._disabled_sensors = new_sensors
            self._disabled_controls = new_controls
            is_conn = self._connected

        if is_conn:
            for eid in newly_disabled:
                topic = self._topic_by_entity_id.get(eid)
                if topic:
                    self._publish(topic, "", qos=1, retain=True)
            for eid in newly_enabled:
                topic = self._topic_by_entity_id.get(eid)
                if topic and topic in self._discovery_configs:
                    self._publish(topic, self._discovery_configs[topic], qos=1, retain=True)
        return {"unpublished": newly_disabled, "republished": newly_enabled}

    def publish_discovery(self) -> None:
        with self._lock:
            disabled_all = self._disabled_sensors | self._disabled_controls
        for topic, cfg in self._discovery_configs.items():
            eid = cfg["default_entity_id"].split(".", 1)[1]
            if eid in disabled_all:
                self._publish(topic, "", qos=1, retain=True)
            else:
                self._publish(topic, cfg, qos=1, retain=True)

    def publish_status(self, status_payload: dict[str, Any]) -> None:
        patch_mode = str(status_payload.get("patch_mode", "5.0"))
        connection_state = str(status_payload.get("connection_state", "waiting_for_game"))
        sdk_version = str(status_payload.get("sdk_version", SDK_VERSION))
        actions_supported = bool(status_payload.get("actions_supported", False))
        game_connected = bool(status_payload.get("game_connected", False))
        game_spawned = bool(status_payload.get("game_spawned", False))

        with self._lock:
            self._game_connected = game_connected
            self._patch_mode = patch_mode
            self._connection_state = connection_state
            self._sdk_version = sdk_version
            self._actions_supported = actions_supported
            if not game_connected or not game_spawned:
                self._latest_ship_state = None

        self._publish_availability("bridge/availability", "online")
        self._publish_availability(
            "actions/availability",
            "online" if (game_connected and actions_supported) else "offline",
        )
        if not game_connected or not game_spawned:
            self._publish_availability("ship/availability", "offline")
            self._publish_availability("pilot/availability", "offline")

        bridge_state = {
            "connected": game_connected,
            "game_connected": game_connected,
            "patch_mode": patch_mode,
            "connection_state": connection_state,
            "sdk_version": sdk_version,
            "actions_supported": actions_supported,
            "source_mode": status_payload.get("source_mode", "live"),
            "game_spawned": game_spawned,
            "frame_rate_hz": self._current_hz(),
            "last_frame_ts": utc_iso_now(),
        }
        self._publish(f"{TOPIC_PREFIX}/bridge/state", bridge_state, qos=1, retain=True)

    def _current_hz(self) -> float:
        now = time.monotonic()
        with self._lock:
            self._frame_times = [t for t in self._frame_times if (now - t) <= 5.0]
            if len(self._frame_times) < 2:
                return 0.0
            span = self._frame_times[-1] - self._frame_times[0]
            return round((len(self._frame_times) - 1) / span, 2) if span > 0 else 0.0

    def publish_telemetry(
        self,
        payload: dict[str, Any],
        *,
        actions_supported: bool,
        game_connected: bool = True,
    ) -> None:
        patch_mode = str(payload.get("patch_mode", "5.0"))
        game_spawned = bool(payload.get("game_spawned", False))
        sdk_version = str(payload.get("sdk_version") or self._sdk_version)

        with self._lock:
            self._frame_times.append(time.monotonic())
            self._game_connected = game_connected
            self._patch_mode = patch_mode
            self._connection_state = "connected" if game_connected else "waiting_for_game"
            self._sdk_version = sdk_version
            self._actions_supported = actions_supported

        vehicle = payload.get("vehicle")
        vstate = (vehicle or {}).get("state") if isinstance(vehicle, dict) else None
        actor = payload.get("actor")
        game_frame = payload.get("game")

        self._publish_availability("bridge/availability", "online")
        self._publish_availability(
            "ship/availability",
            "online" if (game_connected and game_spawned and vstate is not None) else "offline",
        )
        self._publish_availability(
            "pilot/availability",
            "online" if (game_connected and game_spawned and actor is not None) else "offline",
        )
        self._publish_availability(
            "actions/availability",
            "online" if (game_connected and actions_supported) else "offline",
        )

        self._publish(
            f"{TOPIC_PREFIX}/bridge/state",
            {
                "connected": game_connected,
                "game_connected": game_connected,
                "patch_mode": patch_mode,
                "connection_state": "connected" if game_connected else "waiting_for_game",
                "sdk_version": sdk_version,
                "actions_supported": actions_supported,
                "source_mode": payload.get("source_mode", "live"),
                "game_spawned": game_spawned,
                "frame_rate_hz": self._current_hz(),
                "last_frame_ts": utc_iso_now(),
            },
            qos=1,
            retain=True,
        )

        if isinstance(game_frame, dict):
            self._publish(f"{TOPIC_PREFIX}/game/state", game_frame, qos=0, retain=True)

        if game_spawned and vstate is not None:
            ship_state_payload = _strip_instruments_from_ship_state(vstate)
            with self._lock:
                self._latest_ship_state = ship_state_payload
            self._publish(f"{TOPIC_PREFIX}/ship/state", ship_state_payload, qos=0, retain=True)
            inst = (vstate.get("flight") or {}).get("instruments")
            if isinstance(inst, dict):
                self._publish(f"{TOPIC_PREFIX}/ship/instruments", inst, qos=0, retain=False)
        else:
            with self._lock:
                self._latest_ship_state = None

        if game_spawned:
            weapons = payload.get("weapons")
            turret = payload.get("turret")
            if weapons is not None or turret is not None:
                weapons_payload = dict(weapons) if isinstance(weapons, dict) else {}
                weapons_payload["turret"] = turret
                self._publish(f"{TOPIC_PREFIX}/ship/weapons", weapons_payload, qos=0, retain=True)

            ffb = payload.get("force_feedback")
            if isinstance(ffb, dict):
                self._publish(f"{TOPIC_PREFIX}/ship/force_feedback", ffb, qos=0, retain=False)

        if isinstance(actor, dict):
            vitals = actor.get("vitals")
            env = actor.get("environment")
            if isinstance(vitals, dict) or isinstance(env, dict):
                pv: dict[str, Any] = {}
                if isinstance(vitals, dict):
                    pv.update(vitals)
                    pv["health_pct"] = _calc_pct(vitals.get("health"))
                    pv["oxygen_pct"] = _calc_pct(vitals.get("oxygen"))
                    pv["hunger_pct"] = _calc_pct(vitals.get("hunger"))
                    pv["thirst_pct"] = _calc_pct(vitals.get("thirst"))
                if isinstance(env, dict):
                    pv.update(env)
                self._publish(f"{TOPIC_PREFIX}/pilot/vitals", pv, qos=0, retain=True)

            astate = actor.get("state")
            if isinstance(astate, dict):
                self._publish(f"{TOPIC_PREFIX}/pilot/state", astate, qos=0, retain=True)

        events = (payload.get("events") or {}).get("events") if payload.get("events") else None
        if events:
            self._publish(
                f"{TOPIC_PREFIX}/events",
                {
                    "last_event": events[-1]["type"],
                    "events": events,
                    "timestamp": utc_iso_now(),
                },
                qos=1,
                retain=False,
            )

    def _handle_message(self, client: Any, userdata: Any, msg: Any) -> None:
        topic = str(getattr(msg, "topic", ""))
        prefix = f"{TOPIC_PREFIX}/command/"
        if not topic.startswith(prefix) or topic == f"{TOPIC_PREFIX}/command/ack":
            return
        action_name = topic[len(prefix) :]
        raw_payload = getattr(msg, "payload", b"")

        with self._lock:
            loop = self._loop

        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self.process_command_message(action_name, raw_payload),
                loop,
            )

    async def process_command_message(
        self,
        action_name: str,
        raw_payload: str | bytes,
    ) -> dict[str, Any]:
        """Process an incoming MQTT command: validate safety & runtime state BEFORE switch idempotency."""
        request_id = str(uuid.uuid4())
        try:
            cmd_str, hold_ms = parse_mqtt_command_payload(raw_payload)
        except Exception as exc:
            ack = {
                "request_id": request_id,
                "kind": "game_action",
                "action_name": action_name,
                "accepted": False,
                "status": "FAILED",
                "message": f"Invalid command payload: {exc}",
            }
            self._publish(f"{TOPIC_PREFIX}/command/ack", ack, qos=1, retain=False)
            return ack

        with self._lock:
            game_connected = self._game_connected
            patch_mode = self._patch_mode
            actions_supported = self._actions_supported
            ship_state = self._latest_ship_state
            disabled_controls = set(self._disabled_controls)

        # Validate allowlist, denylist, hold_ms, user filters, game_connected, and patch_mode BEFORE idempotency
        decision = self._allowlist.validate_action(
            action_name,
            hold_ms,
            game_connected=game_connected,
            patch_mode=patch_mode,
            actions_supported=actions_supported,
            disabled_controls=disabled_controls,
        )
        if not decision.accepted:
            ack = {
                "request_id": request_id,
                "kind": "game_action",
                "action_name": action_name,
                "accepted": False,
                "status": decision.status,
                "message": decision.message,
            }
            self._publish(f"{TOPIC_PREFIX}/command/ack", ack, qos=1, retain=False)
            return ack

        if not self._rate_limiter.allow(decision.action_name):
            ack = {
                "request_id": request_id,
                "kind": "game_action",
                "action_name": decision.action_name,
                "accepted": False,
                "status": "RATE_LIMITED",
                "message": f"Rate limit exceeded for '{decision.action_name}'",
            }
            self._publish(f"{TOPIC_PREFIX}/command/ack", ack, qos=1, retain=False)
            return ack

        if action_name in self._switch_actions and cmd_str in ("ON", "OFF"):
            current = _switch_current_state(action_name, ship_state)
            desired = cmd_str == "ON"
            if current is not None and current == desired:
                ack = {
                    "request_id": request_id,
                    "kind": "game_action",
                    "action_name": action_name,
                    "accepted": True,
                    "status": "OK",
                    "message": "No-op: already in requested state",
                }
                self._publish(f"{TOPIC_PREFIX}/command/ack", ack, qos=1, retain=False)
                return ack

        command_payload = {
            "request_id": request_id,
            "kind": "game_action",
            "action_name": action_name,
            "hold_ms": decision.hold_ms,
            "control": cmd_str,
            "source_entity": None,
        }

        if self._on_command is None:
            ack = {
                "request_id": request_id,
                "kind": "game_action",
                "action_name": action_name,
                "accepted": decision.accepted,
                "status": decision.status,
                "message": decision.message,
            }
        else:
            ack = await self._on_command(command_payload)

        self._publish(f"{TOPIC_PREFIX}/command/ack", ack, qos=1, retain=False)
        return ack
