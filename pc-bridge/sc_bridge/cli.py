"""CLI and async pipeline orchestrator for pc-bridge."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import sys
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, Iterable, Protocol

from . import PATCH_MODE, SDK_VERSION, __version__
from .allowlist import ActionAllowlist, ActionRateLimiter, MQTT_SEGMENT_RE, resolve_contract_dir
from .auth import parse_passphrase
from .capability import CapabilityDetector
from .grpc_client import GrpcTelemetrySource
from .mock_source import MockTelemetrySource
from .normalizer import TelemetryNormalizer
from .privacy import RedactingLogFilter, attach_redacting_logging, scrub_sensitive_text
from .recorder import ReplaySourceAdapter, TelemetryRecorder
from .throttler import DEFAULT_MAX_HZ, TelemetryThrottler
from .ws_transport import DEFAULT_MAX_WS_MSG_SIZE, WebSocketTransport, is_non_loopback_ws_url

if TYPE_CHECKING:
    from .mqtt_transport import MqttTransport

logger = logging.getLogger("sc_bridge")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return float(raw)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


class TelemetrySourceAdapter(Protocol):
    """Source adapter contract for mock, replay (M2), and live gRPC (M2)."""

    source_mode: str

    @property
    def game_connected(self) -> bool: ...

    @property
    def game_spawned(self) -> bool: ...

    async def start(self, capability: CapabilityDetector) -> None: ...

    async def stop(self) -> None: ...

    def frames(self) -> AsyncIterator[Any]: ...

    async def trigger_action(
        self, action_name: str, hold_ms: int | None = None
    ) -> tuple[str, str]: ...


class MockSourceAdapter:
    """Adapter wrapping MockTelemetrySource for continuous async streaming."""

    source_mode = "mock"

    def __init__(self, *, scenario: str = "flight_cycle", hz: float = 10.0) -> None:
        self._mock = MockTelemetrySource(scenario=scenario)
        self._hz = max(0.5, float(hz))
        self._running = False
        self._stop_event = asyncio.Event()
        self._connected = True
        self._spawned = True

    @property
    def game_connected(self) -> bool:
        return self._connected

    @property
    def game_spawned(self) -> bool:
        return self._spawned

    async def start(self, capability: CapabilityDetector) -> None:
        self._running = True
        self._stop_event.clear()
        self._connected = True
        self._spawned = True
        capability.set_mock_capabilities(
            patch_mode=self._mock.patch_mode,
            actions_supported=self._mock.actions_supported,
            raw_actions=self._mock.list_triggerable_actions(),
        )

    async def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        self._connected = False
        self._spawned = False

    async def frames(self) -> AsyncIterator[Any]:
        interval = 1.0 / self._hz
        while self._running and not self._stop_event.is_set():
            yield self._mock.next_frame()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                pass

    async def trigger_action(
        self, action_name: str, hold_ms: int | None = None
    ) -> tuple[str, str]:
        return self._mock.trigger_action(action_name, hold_ms=hold_ms)


@dataclass
class BridgeConfig:
    mock: bool = False
    mock_hz: float = 10.0
    mock_scenario: str = "flight_cycle"
    transport: str = "ws"
    ws_url: str = "ws://127.0.0.1:8765/ws"
    ws_token: str = ""
    ws_ca_cert: str | None = None
    ws_max_msg_size: int = DEFAULT_MAX_WS_MSG_SIZE
    ws_reconnect_min: float = 1.0
    ws_reconnect_max: float = 30.0
    ping_interval: float = 10.0
    max_hz: float = DEFAULT_MAX_HZ
    expose_uec_balance: bool = True
    expose_player_name: bool = False
    strip_entity_ids: bool = True
    gravity_deadband: float = 0.0005
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_password: str = ""
    mqtt_ssl: bool = False
    grpc_target: str = "127.0.0.1:2942"
    telemetry_passphrase: str = ""
    spawn_timeout_seconds: float = 15.0
    record_path: str | None = None
    replay_path: str | None = None
    replay_speed: float = 1.0
    replay_loop: bool = False
    redact_pii: bool = False
    disabled_sensors: list[str] = field(default_factory=list)
    disabled_controls: list[str] = field(default_factory=list)
    command_rate_limit_per_sec: int = 5
    scrub_lan_ips: bool = False
    log_level: str = "INFO"


def _load_group_entity_map() -> dict[str, set[str]]:
    try:
        catalog_path = resolve_contract_dir() / "entity_catalog.json"
        if not catalog_path.is_file():
            return {}
        raw = json.loads(catalog_path.read_text(encoding="utf-8"))
        groups: dict[str, set[str]] = {}
        for item in raw.get("entities") or []:
            grp = str(item.get("telemetry_group") or "")
            eid = str(item.get("entity_id") or "")
            if grp and eid:
                groups.setdefault(grp, set()).add(eid)
        return groups
    except Exception:
        return {}


def _sanitize_entity_ids(values: Iterable[str] | None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in values or ():
        eid = str(raw).strip()
        if not eid or eid in seen:
            continue
        if not MQTT_SEGMENT_RE.fullmatch(eid):
            raise ValueError(f"Invalid entity_id {eid!r}: must match ^[a-z0-9_]+$")
        seen.add(eid)
        out.append(eid)
    return sorted(out)


class BridgeRunner:
    """Connects a TelemetrySourceAdapter -> Normalizer -> Throttler -> WS/MQTT transports."""

    def __init__(
        self,
        config: BridgeConfig,
        *,
        source: TelemetrySourceAdapter | None = None,
        allowlist: ActionAllowlist | None = None,
    ) -> None:
        self.config = config
        self.allowlist = allowlist or ActionAllowlist()
        self.capability = CapabilityDetector(allowlist=self.allowlist)
        self.normalizer = TelemetryNormalizer(
            expose_uec_balance=config.expose_uec_balance,
            expose_player_name=config.expose_player_name,
            strip_entity_ids=config.strip_entity_ids,
            gravity_deadband=config.gravity_deadband,
        )
        self.throttler = TelemetryThrottler(max_hz=config.max_hz)
        self._rate_limiter = ActionRateLimiter(
            max_calls=config.command_rate_limit_per_sec,
            window_seconds=1.0,
        )
        self._group_entities = _load_group_entity_map()
        self._disabled_sensors = _sanitize_entity_ids(config.disabled_sensors)
        self._disabled_controls = _sanitize_entity_ids(config.disabled_controls)
        self._frame_times: deque[float] = deque(maxlen=60)

        if source is None and config.mock and config.replay_path:
            raise ValueError("--mock and --replay cannot be enabled simultaneously")

        if source is not None:
            self.source = source
            set_cb = getattr(source, "set_callbacks", None)
            if callable(set_cb):
                set_cb(
                    on_status=self._on_source_status,
                    on_capability_change=self._on_source_capability_change,
                )
        elif config.mock:
            self.source = MockSourceAdapter(
                scenario=config.mock_scenario,
                hz=config.mock_hz,
            )
        elif config.replay_path:
            self.source = ReplaySourceAdapter(
                config.replay_path,
                speed=config.replay_speed,
                loop=config.replay_loop,
                on_status=self._on_source_status,
                on_capability_change=self._on_source_capability_change,
            )
        else:
            self.source = GrpcTelemetrySource(
                target=config.grpc_target,
                passphrase=parse_passphrase(config.telemetry_passphrase),
                allowlist=self.allowlist,
                spawn_timeout_seconds=config.spawn_timeout_seconds,
                on_status=self._on_source_status,
                on_capability_change=self._on_source_capability_change,
                on_session_reset=self.normalizer.reset_state,
            )

        self._primary_source: TelemetrySourceAdapter = self.source
        self._hot_mock_source: MockSourceAdapter | None = None
        self._mock_paused = False
        self._source_generation = 0
        self._source_switch_event = asyncio.Event()
        self._switch_lock = asyncio.Lock()
        self._recorder: TelemetryRecorder | None = (
            TelemetryRecorder(config.record_path, redact_pii=config.redact_pii)
            if config.record_path
            else None
        )

        self._ws: WebSocketTransport | None = None
        self._mqtt: MqttTransport | None = None
        self._stop_event = asyncio.Event()
        self._frame_seq = 0

        if config.transport in ("ws", "both"):
            self._ws = WebSocketTransport(
                config.ws_url,
                token=config.ws_token,
                ca_cert_path=config.ws_ca_cert,
                max_size=config.ws_max_msg_size,
                hello_provider=self.build_hello_payload,
                on_command=self.handle_command,
                on_hello_ack=self._on_ws_hello_ack,
                ping_interval=config.ping_interval,
                reconnect_min=config.ws_reconnect_min,
                reconnect_max=config.ws_reconnect_max,
            )
        if config.transport in ("mqtt", "both"):
            from .mqtt_transport import MqttTransport

            self._mqtt = MqttTransport(
                config.mqtt_host,
                port=config.mqtt_port,
                username=config.mqtt_user,
                password=config.mqtt_password,
                use_ssl=config.mqtt_ssl,
                on_command=self.handle_command,
                on_connect_reset=self._on_mqtt_connect_reset,
                allowlist=self.allowlist,
                app_version=__version__,
                disabled_sensors=self._disabled_sensors,
                disabled_controls=self._disabled_controls,
                command_rate_limit_per_sec=config.command_rate_limit_per_sec,
            )

    def get_entity_filters(self) -> dict[str, list[str]]:
        return {
            "disabled_sensors": list(self._disabled_sensors),
            "disabled_controls": list(self._disabled_controls),
        }

    def build_hello_payload(self) -> dict[str, Any]:
        return {
            "bridge_version": __version__,
            "sdk_version": SDK_VERSION,
            "source_mode": self.source.source_mode,
            "patch_mode": self.capability.patch_mode,
            "game_connected": self.source.game_connected,
            "game_spawned": self.source.game_spawned,
            "connection_state": getattr(self.source, "connection_state", "connected" if self.source.game_connected else "waiting_for_game"),
            "actions_supported": self.capability.actions_supported,
            "triggerable_actions": self.capability.triggerable_actions,
            "privacy": {
                "expose_uec_balance": self.config.expose_uec_balance,
                "expose_player_name": self.config.expose_player_name,
                "strip_entity_ids": self.config.strip_entity_ids,
            },
            "entity_filters": self.get_entity_filters(),
        }

    def _is_group_fully_disabled(self, group_name: str) -> bool:
        group_ids = self._group_entities.get(group_name)
        if not group_ids:
            return False
        disabled = set(self._disabled_sensors)
        return group_ids.issubset(disabled)

    def _apply_group_filters(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._disabled_sensors:
            return payload
        changed = list(payload.get("changed_groups") or [])
        if self._is_group_fully_disabled("force_feedback"):
            payload["force_feedback"] = None
            changed = [g for g in changed if g != "force_feedback"]
        if self._is_group_fully_disabled("weapons"):
            payload["weapons"] = None
            payload["turret"] = None
            changed = [g for g in changed if g not in ("weapons", "turret")]
        if self._is_group_fully_disabled("vehicle.instruments"):
            vehicle = payload.get("vehicle")
            if isinstance(vehicle, dict) and isinstance(vehicle.get("state"), dict):
                flight = vehicle["state"].get("flight")
                if isinstance(flight, dict):
                    flight["instruments"] = None
            changed = [g for g in changed if g != "vehicle.instruments"]
        payload["changed_groups"] = changed
        return payload

    async def update_runtime_config(
        self,
        *,
        max_hz: float | None = None,
        expose_uec_balance: bool | None = None,
        expose_player_name: bool | None = None,
        strip_entity_ids: bool | None = None,
        disabled_sensors: Iterable[str] | None = None,
        disabled_controls: Iterable[str] | None = None,
    ) -> None:
        """Hot-apply rate limit, privacy flags, and entity filters without dropping transports."""
        if max_hz is not None:
            self.config.max_hz = float(max_hz)
            self.throttler.max_hz = max(0.1, float(max_hz))
        if expose_uec_balance is not None:
            self.config.expose_uec_balance = bool(expose_uec_balance)
            self.normalizer.expose_uec_balance = bool(expose_uec_balance)
        if expose_player_name is not None:
            self.config.expose_player_name = bool(expose_player_name)
            self.normalizer.expose_player_name = bool(expose_player_name)
        if strip_entity_ids is not None:
            self.config.strip_entity_ids = bool(strip_entity_ids)
            self.normalizer.strip_entity_ids = bool(strip_entity_ids)
        if disabled_sensors is not None:
            self._disabled_sensors = _sanitize_entity_ids(disabled_sensors)
            self.config.disabled_sensors = list(self._disabled_sensors)
        if disabled_controls is not None:
            self._disabled_controls = _sanitize_entity_ids(disabled_controls)
            self.config.disabled_controls = list(self._disabled_controls)

        if self._mqtt is not None:
            self._mqtt.apply_entity_filters(self._disabled_sensors, self._disabled_controls)
        if self._ws is not None and self._ws.is_connected:
            await self._ws.send_config_update(
                {
                    "entity_filters": self.get_entity_filters(),
                    "max_hz": self.config.max_hz,
                    "privacy": {
                        "expose_uec_balance": self.config.expose_uec_balance,
                        "expose_player_name": self.config.expose_player_name,
                        "strip_entity_ids": self.config.strip_entity_ids,
                    },
                }
            )

    def get_status_snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        recent = [t for t in self._frame_times if (now - t) <= 5.0]
        hz = 0.0
        if len(recent) >= 2 and (recent[-1] - recent[0]) > 0:
            hz = round((len(recent) - 1) / (recent[-1] - recent[0]), 2)
        conn_state = getattr(
            self.source,
            "connection_state",
            "connected" if self.source.game_connected else "waiting_for_game",
        )
        return {
            "game_connected": self.source.game_connected,
            "game_spawned": self.source.game_spawned,
            "patch_mode": self.capability.patch_mode,
            "sdk_version": SDK_VERSION,
            "connection_state": conn_state,
            "auth_error": getattr(self.source, "auth_error", None),
            "actions_supported": self.capability.actions_supported,
            "source_mode": self.source.source_mode,
            "ws_connected": bool(self._ws is not None and self._ws.is_connected),
            "mqtt_connected": bool(self._mqtt is not None and self._mqtt.is_connected),
            "frame_rate_hz": hz,
            "ws_tls_warning": is_non_loopback_ws_url(self.config.ws_url)
            if self.config.transport in ("ws", "both")
            else False,
            "entity_filters": self.get_entity_filters(),
        }

    def build_status_payload(
        self,
        *,
        reconnect_attempt: int = 0,
        next_retry_seconds: float | None = None,
        error_code: str | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        return {
            "game_connected": self.source.game_connected,
            "game_spawned": self.source.game_spawned,
            "patch_mode": self.capability.patch_mode,
            "sdk_version": SDK_VERSION,
            "connection_state": getattr(
                self.source,
                "connection_state",
                "connected" if self.source.game_connected else "waiting_for_game",
            ),
            "actions_supported": self.capability.actions_supported,
            "reconnect_attempt": reconnect_attempt,
            "next_retry_seconds": next_retry_seconds,
            "error_code": error_code,
            "message": message,
        }

    async def _on_source_capability_change(self) -> None:
        if self._ws is not None and self._ws.is_connected:
            await self._ws.send_hello()
        if self._mqtt is not None and self._mqtt.is_connected:
            st = self.build_status_payload()
            st["source_mode"] = self.source.source_mode
            self._mqtt.publish_status(st)

    async def _on_source_status(self, status_payload: dict[str, Any]) -> None:
        if self._ws is not None and self._ws.is_connected and hasattr(self._ws, "send_status"):
            ws_status = {k: v for k, v in status_payload.items() if k != "auth_error"}
            await self._ws.send_status(ws_status)
        if self._mqtt is not None and self._mqtt.is_connected:
            mqtt_status = dict(status_payload)
            mqtt_status.setdefault("source_mode", self.source.source_mode)
            self._mqtt.publish_status(mqtt_status)

    async def _emit_hello_and_status(self, *, send_status: bool = True) -> None:
        if self._ws is not None and self._ws.is_connected:
            await self._ws.send_hello()
            if send_status and hasattr(self._ws, "send_status"):
                await self._ws.send_status(self.build_status_payload())
        if self._mqtt is not None and self._mqtt.is_connected:
            st = self.build_status_payload()
            st["source_mode"] = self.source.source_mode
            self._mqtt.publish_status(st)

    async def _handle_mock_mode_switch(
        self,
        request_id: str,
        kind: str,
        action_name: str | None,
        want_mock: bool,
        *,
        scenario: Any = None,
    ) -> dict[str, Any]:
        supported_scenarios = {"flight_cycle", "5x_cycle", "on_foot", "vitals_alert", "high_rate"}
        requested_scenario: str | None = None
        if scenario is not None:
            candidate = str(scenario).strip().lower()
            if candidate not in supported_scenarios:
                return {
                    "request_id": request_id,
                    "kind": kind,
                    "action_name": action_name,
                    "accepted": False,
                    "status": "FAILED",
                    "message": f"Unsupported mock scenario: {scenario!r}",
                }
            requested_scenario = "flight_cycle" if candidate == "5x_cycle" else candidate

        async with self._switch_lock:
            if want_mock:
                if isinstance(self._primary_source, MockSourceAdapter):
                    current_scenario = self._primary_source._mock.scenario
                    target_scenario = requested_scenario or current_scenario or "flight_cycle"
                    if target_scenario != current_scenario:
                        await self._primary_source.stop()
                        self._primary_source = MockSourceAdapter(
                            scenario=target_scenario,
                            hz=self.config.mock_hz,
                        )
                        self.source = self._primary_source
                        self._mock_paused = False
                        self._source_generation += 1
                        await self.source.start(self.capability)
                        self.throttler.reset()
                        self.normalizer.reset_state()
                        self._source_switch_event.set()
                    elif self._mock_paused:
                        self._mock_paused = False
                        self.source = self._primary_source
                        self._source_generation += 1
                        await self.source.start(self.capability)
                        self.throttler.reset()
                        self.normalizer.reset_state()
                        self._source_switch_event.set()
                    await self._emit_hello_and_status(send_status=True)
                    msg = f"Mock telemetry active (scenario={target_scenario})"
                else:
                    current_hot_scenario = (
                        self._hot_mock_source._mock.scenario
                        if self._hot_mock_source is not None
                        else None
                    )
                    target_scenario = requested_scenario or current_hot_scenario or "flight_cycle"
                    if (
                        self._hot_mock_source is None
                        or self.source is not self._hot_mock_source
                        or target_scenario != current_hot_scenario
                    ):
                        if self._hot_mock_source is not None:
                            await self._hot_mock_source.stop()
                        else:
                            await self._primary_source.stop()
                        self._hot_mock_source = MockSourceAdapter(
                            scenario=target_scenario,
                            hz=self.config.mock_hz,
                        )
                        self._source_generation += 1
                        self.source = self._hot_mock_source
                        await self.source.start(self.capability)
                        self.throttler.reset()
                        self.normalizer.reset_state()
                        self._source_switch_event.set()
                    await self._emit_hello_and_status(send_status=True)
                    msg = f"Switched to mock telemetry mode (scenario={target_scenario})"
            else:
                if isinstance(self._primary_source, MockSourceAdapter):
                    self._mock_paused = True
                    self._source_generation += 1
                    await self._primary_source.stop()
                    self.capability.reset()
                    self.throttler.reset()
                    self.normalizer.reset_state()
                    self._source_switch_event.set()
                    await self._emit_hello_and_status(send_status=True)
                    msg = "Mock telemetry paused"
                else:
                    if self._hot_mock_source is not None and self.source is self._hot_mock_source:
                        await self._hot_mock_source.stop()
                        self._hot_mock_source = None
                        self._source_generation += 1
                        self.source = self._primary_source
                        self.capability.reset()
                        await self.source.start(self.capability)
                        self.throttler.reset()
                        self.normalizer.reset_state()
                        self._source_switch_event.set()
                    await self._emit_hello_and_status(send_status=True)
                    msg = f"Restored {self.source.source_mode} telemetry mode"

        return {
            "request_id": request_id,
            "kind": kind,
            "action_name": action_name,
            "accepted": True,
            "status": "OK",
            "message": msg,
        }

    async def handle_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        request_id = str(cmd.get("request_id") or uuid.uuid4())
        kind = str(cmd.get("kind") or "game_action")
        action_name = cmd.get("action_name")

        if kind == "bridge_control":
            control = cmd.get("control")
            if isinstance(control, dict) and ("mock_mode" in control or "scenario" in control):
                want_mock = (
                    bool(control["mock_mode"])
                    if "mock_mode" in control
                    else (self.source.source_mode == "mock" and not self._mock_paused)
                )
                return await self._handle_mock_mode_switch(
                    request_id,
                    kind,
                    action_name,
                    want_mock,
                    scenario=control.get("scenario"),
                )
            return {
                "request_id": request_id,
                "kind": kind,
                "action_name": action_name,
                "accepted": True,
                "status": "OK",
                "message": "Bridge control acknowledged",
            }

        runtime_actions = [
            item["action_name"] for item in self.capability.triggerable_actions
        ] or None
        decision = self.allowlist.validate_action(
            action_name,
            cmd.get("hold_ms"),
            game_connected=self.source.game_connected,
            patch_mode=self.capability.patch_mode,
            actions_supported=self.capability.actions_supported,
            runtime_actions=runtime_actions,
            disabled_controls=self._disabled_controls,
        )
        if not decision.accepted:
            return {
                "request_id": request_id,
                "kind": kind,
                "action_name": action_name,
                "accepted": False,
                "status": decision.status,
                "message": decision.message,
            }

        if not self._rate_limiter.allow(decision.action_name):
            return {
                "request_id": request_id,
                "kind": kind,
                "action_name": decision.action_name,
                "accepted": False,
                "status": "RATE_LIMITED",
                "message": f"Rate limit exceeded for '{decision.action_name}'",
            }

        status_str, msg = await self.source.trigger_action(
            decision.action_name, hold_ms=decision.hold_ms
        )
        return {
            "request_id": request_id,
            "kind": kind,
            "action_name": decision.action_name,
            "accepted": status_str == "OK",
            "status": status_str,
            "message": msg,
        }

    def _on_ws_hello_ack(self, _ack: dict[str, Any]) -> None:
        self.throttler.reset()

    def _on_mqtt_connect_reset(self) -> None:
        self.throttler.reset()

    def _any_transport_connected(self) -> bool:
        ws_ok = self._ws is not None and self._ws.is_connected
        mqtt_ok = self._mqtt is not None and self._mqtt.is_connected
        return ws_ok or mqtt_ok

    def request_stop(self) -> None:
        self._stop_event.set()
        self._source_switch_event.set()

    async def run(self) -> None:
        await self.source.start(self.capability)
        if self._ws is not None:
            await self._ws.start()
            await self._ws.wait_connected(timeout=1.5)
        if self._mqtt is not None:
            self._mqtt.start(asyncio.get_running_loop())

        async def _watch_stop() -> None:
            await self._stop_event.wait()
            if self._hot_mock_source is not None:
                await self._hot_mock_source.stop()
            await self._primary_source.stop()

        stop_watcher = asyncio.create_task(_watch_stop(), name="sc-bridge-stop-watcher")
        try:
            while not self._stop_event.is_set():
                if self._mock_paused:
                    self._source_switch_event.clear()
                    if self._mock_paused and not self._stop_event.is_set():
                        await self._source_switch_event.wait()
                    continue

                active_source = self.source
                gen = self._source_generation
                self._source_switch_event.clear()

                async for raw_frame in active_source.frames():
                    if self._stop_event.is_set() or self._source_generation != gen:
                        break

                    if self._recorder is not None:
                        self._recorder.record_frame(
                            raw_frame,
                            patch_mode=self.capability.patch_mode,
                            actions_supported=self.capability.actions_supported,
                            triggerable_actions=self.capability.triggerable_actions,
                        )

                    # Never consume throttler state before at least one active transport is connected
                    if not self._any_transport_connected():
                        continue

                    self._frame_seq += 1
                    normalized = self.normalizer.normalize(
                        raw_frame,
                        source_mode=active_source.source_mode,
                        patch_mode=self.capability.patch_mode,
                        frame_seq=self._frame_seq,
                        game_spawned=active_source.game_spawned,
                    )
                    normalized = self._apply_group_filters(normalized)
                    filtered = self.throttler.filter(normalized)
                    if filtered is None:
                        continue

                    self._frame_times.append(time.monotonic())
                    if self._ws is not None and self._ws.is_connected:
                        await self._ws.send_telemetry(filtered)
                    if self._mqtt is not None and self._mqtt.is_connected:
                        self._mqtt.publish_telemetry(
                            filtered,
                            actions_supported=self.capability.actions_supported,
                            game_connected=active_source.game_connected,
                        )

                if self._source_generation == gen and not self._mock_paused:
                    break
        finally:
            self._stop_event.set()
            if not stop_watcher.done():
                stop_watcher.cancel()
                await asyncio.gather(stop_watcher, return_exceptions=True)
            if self._recorder is not None:
                self._recorder.close()
            if self._hot_mock_source is not None:
                await self._hot_mock_source.stop()
            await self._primary_source.stop()
            if self._ws is not None:
                await self._ws.stop()
            if self._mqtt is not None:
                self._mqtt.stop()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sc-bridge",
        description="Star Citizen Local Telemetry PC Collector Bridge",
    )
    parser.add_argument(
        "--mock",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_MOCK", False),
        help="Run using built-in synthetic telemetry generator",
    )
    parser.add_argument(
        "--mock-hz",
        type=float,
        default=_env_float("SC_MOCK_HZ", 10.0),
        help="Frame generation rate in --mock mode (default: 10.0)",
    )
    parser.add_argument(
        "--mock-scenario",
        default=os.environ.get("SC_MOCK_SCENARIO", "flight_cycle"),
        help="Mock scenario (flight_cycle, on_foot, vitals_alert, high_rate)",
    )
    parser.add_argument(
        "--transport",
        choices=("ws", "mqtt", "both"),
        default=os.environ.get("SC_TRANSPORT", "ws"),
        help="Output transport mode: ws, mqtt, or both (default: ws)",
    )
    parser.add_argument(
        "--ws-url",
        default=os.environ.get("SC_WS_URL", "ws://127.0.0.1:8765/ws"),
        help="WebSocket endpoint URL on ha-app",
    )
    parser.add_argument(
        "--ws-token",
        default=os.environ.get("SC_WS_TOKEN", ""),
        help="Bearer token for WebSocket authentication",
    )
    parser.add_argument(
        "--ws-ca-cert",
        default=os.environ.get("SC_WS_CA_CERT"),
        help="Optional custom CA certificate path for wss:// connections",
    )
    parser.add_argument(
        "--disabled-sensors",
        default=os.environ.get("SC_DISABLED_SENSORS", ""),
        help="Comma-separated sensor entity IDs to hide from HA Discovery",
    )
    parser.add_argument(
        "--disabled-controls",
        default=os.environ.get("SC_DISABLED_CONTROLS", ""),
        help="Comma-separated 5.0 control entity IDs to hide/disable",
    )
    parser.add_argument(
        "--ipc-stdio",
        action="store_true",
        help="Run as a managed JSON-lines stdin/stdout IPC worker for the Windows GUI",
    )
    parser.add_argument(
        "--ws-reconnect-min",
        type=float,
        default=_env_float("SC_WS_RECONNECT_MIN_SECONDS", 1.0),
        help="Minimum WebSocket reconnect backoff in seconds (default: 1.0)",
    )
    parser.add_argument(
        "--ws-reconnect-max",
        type=float,
        default=_env_float("SC_WS_RECONNECT_MAX_SECONDS", 30.0),
        help="Maximum WebSocket reconnect backoff in seconds (default: 30.0)",
    )
    parser.add_argument(
        "--ping-interval",
        type=float,
        default=_env_float("SC_WS_PING_INTERVAL", 10.0),
        help="WebSocket JSON ping interval in seconds (default: 10.0)",
    )
    parser.add_argument(
        "--max-hz",
        type=float,
        default=_env_float("SC_MAX_HZ", DEFAULT_MAX_HZ),
        help="Maximum numeric telemetry emit rate in Hz (default: 5.0)",
    )
    parser.add_argument(
        "--expose-uec",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_EXPOSE_UEC", True),
        help="Include actor.state.uec_balance in emitted telemetry (default: true)",
    )
    parser.add_argument(
        "--expose-player-name",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_EXPOSE_PLAYER_NAME", False),
        help="Include actor.state.player_name in emitted telemetry (default: false)",
    )
    parser.add_argument(
        "--strip-entity-ids",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_STRIP_ENTITY_IDS", True),
        help="Strip numeric entity ID suffixes from ship/weapon names (default: true)",
    )
    parser.add_argument(
        "--gravity-deadband",
        type=float,
        default=_env_float("SC_GRAVITY_DEADBAND", 0.0005),
        help="Gravity jitter deadband in G (default: 0.0005)",
    )
    parser.add_argument(
        "--mqtt-host",
        default=os.environ.get("SC_MQTT_HOST", "127.0.0.1"),
        help="MQTT broker host for --transport mqtt|both",
    )
    parser.add_argument(
        "--mqtt-port",
        type=int,
        default=_env_int("SC_MQTT_PORT", 1883),
        help="MQTT broker port (default: 1883)",
    )
    parser.add_argument(
        "--mqtt-user",
        default=os.environ.get("SC_MQTT_USER", ""),
        help="MQTT username",
    )
    parser.add_argument(
        "--mqtt-password",
        default=os.environ.get("SC_MQTT_PASSWORD", ""),
        help="MQTT password",
    )
    parser.add_argument(
        "--mqtt-ssl",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_MQTT_SSL", False),
        help="Enable TLS for standalone MQTT connection",
    )
    parser.add_argument(
        "--grpc-target",
        default=os.environ.get("SC_GRPC_TARGET", "127.0.0.1:2942"),
        help="Star Citizen 5.0 LIVE local gRPC server address (default: 127.0.0.1:2942)",
    )
    parser.add_argument(
        "--telemetry-passphrase",
        default=os.environ.get("SC_TELEMETRY_PASSPHRASE", ""),
        help="Star Citizen Game Telemetry Passphrase (prefer SC_TELEMETRY_PASSPHRASE or --ipc-stdio)",
    )
    parser.add_argument(
        "--spawn-timeout",
        type=float,
        default=_env_float("SC_SPAWN_TIMEOUT_SECONDS", 15.0),
        help="Seconds with 0 gRPC frames before marking game_spawned=false (default: 15.0)",
    )
    parser.add_argument(
        "--record",
        default=os.environ.get("SC_RECORD_PATH"),
        help="Record raw telemetry to JSONL file",
    )
    parser.add_argument(
        "--replay",
        default=os.environ.get("SC_REPLAY_PATH"),
        help="Replay recorded telemetry JSONL file",
    )
    parser.add_argument(
        "--replay-speed",
        type=float,
        default=_env_float("SC_REPLAY_SPEED", 1.0),
        help="Replay speed multiplier (default: 1.0; 0.0 = max speed / unpaced)",
    )
    parser.add_argument(
        "--replay-loop",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_REPLAY_LOOP", False),
        help="Loop recorded telemetry JSONL continuously in --replay mode",
    )
    parser.add_argument(
        "--redact-pii",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_REDACT_PII", False),
        help="Redact PII (uec_balance and entity IDs) in --record exports",
    )
    parser.add_argument(
        "--scrub-lan-ips",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("SC_SCRUB_LAN_IPS", False),
        help="Mask private RFC 1918 / LAN IPs in live logs (public IPs are always redacted; loopback is preserved)",
    )
    parser.add_argument(
        "--log-level",
        default=os.environ.get("SC_LOG_LEVEL", "INFO"),
        help="Logging level (DEBUG, INFO, WARNING, ERROR)",
    )
    return parser


def config_from_args(args: argparse.Namespace) -> BridgeConfig:
    disabled_sensors = [s.strip() for s in str(args.disabled_sensors or "").split(",") if s.strip()]
    disabled_controls = [s.strip() for s in str(args.disabled_controls or "").split(",") if s.strip()]
    return BridgeConfig(
        mock=bool(args.mock),
        mock_hz=float(args.mock_hz),
        mock_scenario=str(args.mock_scenario),
        transport=str(args.transport),
        ws_url=str(args.ws_url),
        ws_token=str(args.ws_token),
        ws_ca_cert=args.ws_ca_cert or None,
        ws_reconnect_min=float(args.ws_reconnect_min),
        ws_reconnect_max=float(args.ws_reconnect_max),
        ping_interval=float(args.ping_interval),
        max_hz=float(args.max_hz),
        expose_uec_balance=bool(args.expose_uec),
        expose_player_name=bool(args.expose_player_name),
        strip_entity_ids=bool(args.strip_entity_ids),
        gravity_deadband=float(args.gravity_deadband),
        mqtt_host=str(args.mqtt_host),
        mqtt_port=int(args.mqtt_port),
        mqtt_user=str(args.mqtt_user),
        mqtt_password=str(args.mqtt_password),
        mqtt_ssl=bool(args.mqtt_ssl),
        grpc_target=str(args.grpc_target),
        telemetry_passphrase=str(args.telemetry_passphrase),
        spawn_timeout_seconds=float(args.spawn_timeout),
        record_path=args.record,
        replay_path=args.replay,
        replay_speed=float(args.replay_speed),
        replay_loop=bool(args.replay_loop),
        redact_pii=bool(args.redact_pii),
        disabled_sensors=disabled_sensors,
        disabled_controls=disabled_controls,
        scrub_lan_ips=bool(args.scrub_lan_ips),
        log_level=str(args.log_level).upper(),
    )


async def _run_async(config: BridgeConfig) -> int:
    runner = BridgeRunner(config)
    loop = asyncio.get_running_loop()

    def _on_signal() -> None:
        logger.info("Shutdown signal received; stopping pc-bridge")
        runner.request_stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _on_signal)
        except NotImplementedError:
            # Windows ProactorEventLoop fallback
            signal.signal(sig, lambda _s, _f: runner.request_stop())

    await runner.run()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.ipc_stdio:
        from .ipc import run_ipc_stdio

        return run_ipc_stdio()

    config = config_from_args(args)

    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    attach_redacting_logging(
        logging.getLogger(),
        RedactingLogFilter(
            [config.ws_token, config.mqtt_password, config.telemetry_passphrase],
            scrub_lan_ips=config.scrub_lan_ips,
        ),
    )

    try:
        return asyncio.run(_run_async(config))
    except KeyboardInterrupt:
        return 0
    except (NotImplementedError, ValueError, FileNotFoundError) as exc:
        logger.error("%s", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
