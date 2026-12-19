"""Home Assistant Ingress web server (status API, telemetry inspector, and mock toggle)."""

from __future__ import annotations

import asyncio
import html as html_lib
import logging
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from .config import AppConfig
from .mock_simulator import LocalMockSimulator
from .mqtt_publisher import MqttPublisher, _gauge_pct
from .ws_server import TelemetryWsServer

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
VALID_MOCK_SCENARIOS = ("flight_cycle", "5x_cycle", "on_foot")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _build_ship_summary(telemetry: dict[str, Any] | None, game_spawned: bool) -> dict[str, Any] | None:
    if not game_spawned or not isinstance(telemetry, dict):
        return None
    vehicle = telemetry.get("vehicle")
    if not isinstance(vehicle, dict):
        return None
    state = vehicle.get("state")
    if not isinstance(state, dict):
        return None
    flight = state.get("flight") if isinstance(state.get("flight"), dict) else {}
    f_state = flight.get("state") if isinstance(flight.get("state"), dict) else {}
    instr = flight.get("instruments") if isinstance(flight.get("instruments"), dict) else {}
    doors = state.get("doors") if isinstance(state.get("doors"), dict) else {}
    shields = state.get("shields") if isinstance(state.get("shields"), dict) else None
    mm = state.get("master_mode") if isinstance(state.get("master_mode"), dict) else None
    qt = state.get("quantum_travel") if isinstance(state.get("quantum_travel"), dict) else None
    qt_dest = qt.get("destination") if qt and isinstance(qt.get("destination"), dict) else None
    return {
        "name": state.get("name"),
        "class_name": state.get("class_name"),
        "manufacturer": state.get("manufacturer"),
        "type": state.get("type"),
        "master_mode": mm.get("mode") if mm else None,
        "gear": f_state.get("gear"),
        "vtol": f_state.get("vtol"),
        "lights_enabled": state.get("lights_enabled"),
        "doors_open": doors.get("open_state"),
        "doors_lock": doors.get("lock_state"),
        "speed": instr.get("speed"),
        "altitude": instr.get("altitude"),
        "hydrogen_fuel": instr.get("hydrogen_fuel"),
        "quantum_fuel": instr.get("quantum_fuel"),
        "shields_level": shields.get("level") if shields else None,
        "health": state.get("health"),
        "qt_state": qt.get("state") if qt else None,
        "qt_destination": (qt_dest.get("display_name") or qt_dest.get("id")) if qt_dest else None,
    }


def _build_pilot_summary(telemetry: dict[str, Any] | None, game_spawned: bool) -> dict[str, Any] | None:
    if not game_spawned or not isinstance(telemetry, dict):
        return None
    actor = telemetry.get("actor")
    if not isinstance(actor, dict):
        return None
    vitals = actor.get("vitals") if isinstance(actor.get("vitals"), dict) else {}
    state = actor.get("state") if isinstance(actor.get("state"), dict) else {}
    env = actor.get("environment") if isinstance(actor.get("environment"), dict) else {}
    body_temp = vitals.get("body_temperature") if isinstance(vitals.get("body_temperature"), dict) else {}
    location = state.get("location") if isinstance(state.get("location"), dict) else {}
    hierarchy = location.get("hierarchy") if isinstance(location.get("hierarchy"), list) else []
    leaf = hierarchy[-1] if hierarchy and isinstance(hierarchy[-1], dict) else {}
    return {
        "locomotion": state.get("locomotion"),
        "crew_role": state.get("crew_role"),
        "seat_name": state.get("seat_name"),
        "location_zone": leaf.get("display_name") or leaf.get("id"),
        "crime_stat": state.get("crime_stat"),
        "health_pct": _gauge_pct(vitals.get("health")),
        "oxygen_pct": _gauge_pct(vitals.get("oxygen")),
        "hunger_pct": _gauge_pct(vitals.get("hunger")),
        "thirst_pct": _gauge_pct(vitals.get("thirst")),
        "body_temperature": body_temp.get("current"),
        "heart_rate": vitals.get("heart_rate"),
        "gravity": vitals.get("gravity"),
        "pressure": vitals.get("pressure"),
        "breathable_atmosphere": env.get("breathable_atmosphere"),
        "external_temperature": env.get("external_temperature"),
    }


class IngressServer:
    """Lightweight Ingress HTTP + WebSocket UI server."""

    def __init__(
        self,
        config: AppConfig,
        mqtt_publisher: MqttPublisher,
        ws_server: TelemetryWsServer,
        mock_simulator: LocalMockSimulator,
        *,
        history_size: int = 50,
    ) -> None:
        self._config = config
        self._mqtt = mqtt_publisher
        self._ws_server = ws_server
        self._mock = mock_simulator
        self._bridge_mock_requested = False
        self._mock_scenario = "flight_cycle"
        self._ui_clients: set[web.WebSocketResponse] = set()
        self._history: deque[dict[str, Any]] = deque(maxlen=max(1, history_size))
        self._ui_dirty = False
        self._pending_history_entry: dict[str, Any] | None = None
        self._broadcast_task: asyncio.Task[None] | None = None

        @web.middleware
        async def _static_cache_middleware(
            request: web.Request,
            handler: Any,
        ) -> web.StreamResponse:
            response = await handler(request)
            if request.path.startswith("/static/"):
                response.headers.setdefault("Cache-Control", "no-cache, must-revalidate")
            return response

        self._app = web.Application(middlewares=[_static_cache_middleware])
        self._app.router.add_get("/", self._handle_index)
        self._app.router.add_get("/api/status", self._handle_status)
        self._app.router.add_get("/api/telemetry", self._handle_telemetry)
        self._app.router.add_get("/api/history", self._handle_history)
        self._app.router.add_post("/api/mock/toggle", self._handle_mock_toggle)
        self._app.router.add_get("/ws-ui", self._handle_ws_ui)
        if STATIC_DIR.is_dir():
            self._app.router.add_static("/static", str(STATIC_DIR), show_index=False)

        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    @property
    def app(self) -> web.Application:
        return self._app

    @property
    def bridge_mock_requested(self) -> bool:
        return self._bridge_mock_requested

    @property
    def mock_scenario(self) -> str:
        return self._mock_scenario

    def record_telemetry(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Record a telemetry frame in the rolling inspector history."""
        entry = {
            "received_at": _utc_now_iso(),
            "frame_seq": payload.get("frame_seq"),
            "source_mode": payload.get("source_mode"),
            "patch_mode": payload.get("patch_mode"),
            "game_spawned": payload.get("game_spawned"),
            "changed_groups": list(payload.get("changed_groups") or []),
            "has_raw": payload.get("raw") is not None,
            "payload": payload,
        }
        self._history.append(entry)
        return entry

    def _bridge_mock_active(self) -> bool:
        return (
            self._ws_server.is_connected
            and self._mqtt.source_mode == "mock"
            and self._mqtt.game_connected
        )

    def status_snapshot(self) -> dict[str, Any]:
        latest = self._mqtt.latest_telemetry
        spawned = self._mqtt.game_spawned
        return {
            "app_version": self._config.app_version,
            "mqtt_connected": self._mqtt.is_connected,
            "ws_connected": self._ws_server.is_connected,
            "mock_running": self._mock.is_running or self._bridge_mock_active(),
            "local_mock_running": self._mock.is_running,
            "mock_scenario": self._mock_scenario,
            "patch_mode": self._mqtt.patch_mode,
            "connection_state": self._mqtt.connection_state,
            "sdk_version": self._mqtt.sdk_version,
            "source_mode": self._mqtt.source_mode,
            "game_connected": self._mqtt.game_connected,
            "game_spawned": spawned,
            "actions_supported": self._mqtt.actions_supported,
            "frame_rate_hz": self._mqtt.frame_rate_hz,
            "last_frame_ts": self._mqtt.last_frame_ts,
            "entity_filters": self._mqtt.get_entity_filters(),
            "last_status": self._mqtt.last_status,
            "history_count": len(self._history),
            "ship_summary": _build_ship_summary(latest, spawned),
            "pilot_summary": _build_pilot_summary(latest, spawned),
        }

    async def start(self) -> None:
        self._runner = web.AppRunner(self._app, access_log=None)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self._config.ingress_host, self._config.ingress_port)
        await self._site.start()
        logger.info("Ingress UI listening on %s:%s", self._config.ingress_host, self._config.ingress_port)

    async def stop(self) -> None:
        self._ui_dirty = False
        self._pending_history_entry = None
        task = self._broadcast_task
        self._broadcast_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        for client in list(self._ui_clients):
            try:
                await asyncio.wait_for(client.close(), timeout=0.5)
            except Exception:
                pass
        self._ui_clients.clear()
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            self._site = None

    def schedule_ui_update(self, *, history_entry: dict[str, Any] | None = None) -> None:
        """Coalesce and schedule non-blocking WebSocket UI broadcast."""
        if not self._ui_clients:
            return
        self._ui_dirty = True
        if history_entry is not None:
            self._pending_history_entry = history_entry
        if self._broadcast_task is None or self._broadcast_task.done():
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                return
            self._broadcast_task = loop.create_task(self._drain_broadcasts())

    async def _send_to_ui_client(self, client: web.WebSocketResponse, msg: dict[str, Any]) -> None:
        if client.closed:
            self._ui_clients.discard(client)
            return
        try:
            await asyncio.wait_for(client.send_json(msg), timeout=0.25)
        except Exception:
            self._ui_clients.discard(client)
            if not client.closed:
                try:
                    await asyncio.wait_for(client.close(), timeout=0.1)
                except Exception:
                    pass

    async def _drain_broadcasts(self) -> None:
        try:
            while self._ui_dirty and self._ui_clients:
                self._ui_dirty = False
                history_entry = self._pending_history_entry
                self._pending_history_entry = None
                msg: dict[str, Any] = {
                    "type": "update",
                    "status": self.status_snapshot(),
                    "telemetry": self._mqtt.latest_telemetry,
                }
                if history_entry is not None:
                    msg["history_entry"] = history_entry
                clients = list(self._ui_clients)
                await asyncio.gather(
                    *(self._send_to_ui_client(client, msg) for client in clients),
                    return_exceptions=True,
                )
        except asyncio.CancelledError:
            return

    async def notify_ui_update(self, *, history_entry: dict[str, Any] | None = None) -> None:
        self.schedule_ui_update(history_entry=history_entry)
        await asyncio.sleep(0)

    def _apply_local_mock_scenario(self, scenario: str) -> None:
        self._mock_scenario = scenario
        self._mock._patch_mode = "5.0"
        self._mock._seated = scenario != "on_foot"

    async def _handle_index(self, request: web.Request) -> web.Response:
        index_path = STATIC_DIR / "index.html"
        html = index_path.read_text(encoding="utf-8")
        version_q = html_lib.escape(str(self._config.app_version), quote=True)
        html = html.replace('href="./static/styles.css"', f'href="./static/styles.css?v={version_q}"', 1)
        html = html.replace('src="./static/app.js"', f'src="./static/app.js?v={version_q}"', 1)
        ingress_path = request.headers.get("X-Ingress-Path", "").strip().replace("\r", "").replace("\n", "")
        if ingress_path:
            normalized = "/" + ingress_path.strip("/") + "/"
            base_tag = f'<base href="{html_lib.escape(normalized, quote=True)}">'
            html = html.replace("<head>", f"<head>\n  {base_tag}", 1)
        return web.Response(
            text=html,
            content_type="text/html",
            charset="utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    async def _handle_status(self, request: web.Request) -> web.Response:
        return web.json_response(self.status_snapshot())

    async def _handle_telemetry(self, request: web.Request) -> web.Response:
        data = self._mqtt.latest_telemetry
        return web.json_response(data if data is not None else {})

    async def _handle_history(self, request: web.Request) -> web.Response:
        frames = list(self._history)
        return web.json_response({"frames": frames, "count": len(frames)})

    async def _handle_mock_toggle(self, request: web.Request) -> web.Response:
        desired: bool | None = None
        scenario: str | None = None
        if request.can_read_body:
            try:
                body = await request.json()
                if isinstance(body, dict):
                    if "enabled" in body and body["enabled"] is not None:
                        desired = bool(body["enabled"])
                    if "scenario" in body and body["scenario"] is not None:
                        scenario = str(body["scenario"]).strip()
            except Exception:
                pass

        if scenario is not None and scenario not in VALID_MOCK_SCENARIOS:
            return web.json_response(
                {
                    "error": f"Unsupported mock scenario '{scenario}'",
                    "valid_scenarios": list(VALID_MOCK_SCENARIOS),
                },
                status=400,
            )

        if self._ws_server.is_connected:
            current_mock = self._bridge_mock_active()
            target = (not current_mock) if desired is None else desired
            self._bridge_mock_requested = target
            control: dict[str, Any] = {"mock_mode": target}
            if scenario is not None:
                self._mock_scenario = scenario
                control["scenario"] = scenario
            await self._ws_server.send_command(
                {
                    "request_id": str(uuid.uuid4()),
                    "kind": "bridge_control",
                    "action_name": None,
                    "hold_ms": None,
                    "control": control,
                    "source_entity": "ingress_ui",
                }
            )
            self.schedule_ui_update()
            return web.json_response(
                {
                    "mock_running": target,
                    "target": "bridge",
                    "scenario": self._mock_scenario,
                }
            )

        if scenario is not None:
            self._apply_local_mock_scenario(scenario)

        target_local = (not self._mock.is_running) if desired is None else desired
        if target_local:
            self._apply_local_mock_scenario(self._mock_scenario)
            if not self._mock.is_running:
                await self._mock.start()
                # Re-apply seated flag synchronously before event loop yields to _run_loop
                self._mock._seated = self._mock_scenario != "on_foot"
        else:
            await self._mock.stop()

        self.schedule_ui_update()
        return web.json_response(
            {
                "mock_running": self._mock.is_running,
                "target": "local",
                "scenario": self._mock_scenario,
            }
        )

    async def _handle_ws_ui(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15.0)
        await ws.prepare(request)
        self._ui_clients.add(ws)
        try:
            await asyncio.wait_for(
                ws.send_json(
                    {
                        "type": "snapshot",
                        "status": self.status_snapshot(),
                        "telemetry": self._mqtt.latest_telemetry,
                        "history": list(self._history),
                    }
                ),
                timeout=1.0,
            )
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break
        except Exception:
            pass
        finally:
            self._ui_clients.discard(ws)
        return ws
