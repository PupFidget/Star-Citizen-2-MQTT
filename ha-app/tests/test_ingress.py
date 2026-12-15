"""Unit tests for Home Assistant Ingress UI server, static assets, APIs, and /ws-ui push."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiohttp
from aiohttp.test_utils import TestClient, TestServer
import pytest

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.config import AppConfig  # noqa: E402
from app.ingress import STATIC_DIR, IngressServer  # noqa: E402
from app.main import TelemetryAppRunner  # noqa: E402
from app.mock_simulator import LocalMockSimulator  # noqa: E402
from app.mqtt_publisher import MqttPublisher  # noqa: E402
from app.ws_server import TelemetryWsServer, utc_now_iso  # noqa: E402


@dataclass
class PublishedMsg:
    topic: str
    payload: str
    qos: int
    retain: bool


class FakeMqttClient:
    """Lightweight paho-mqtt stub for Ingress unit tests."""

    def __init__(self) -> None:
        self.will: tuple[str, str, int, bool] | None = None
        self.published: list[PublishedMsg] = []
        self.subscriptions: list[tuple[str, int]] = []
        self.on_connect: Any = None
        self.on_disconnect: Any = None
        self.on_message: Any = None

    def will_set(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> None:
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        pass

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        pass

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        pass

    def loop_start(self) -> None:
        if self.on_connect:
            self.on_connect(self, None, None, 0, None)

    def loop_stop(self) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscriptions.append((topic, qos))

    def publish(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> None:
        self.published.append(PublishedMsg(topic=topic, payload=str(payload), qos=qos, retain=retain))

    def last_by_topic(self, topic: str) -> PublishedMsg | None:
        for msg in reversed(self.published):
            if msg.topic == topic:
                return msg
        return None


def test_ingress_static_assets_and_relative_paths() -> None:
    index_path = STATIC_DIR / "index.html"
    styles_path = STATIC_DIR / "styles.css"
    app_js_path = STATIC_DIR / "app.js"

    assert index_path.is_file()
    assert styles_path.is_file()
    assert app_js_path.is_file()

    html = index_path.read_text(encoding="utf-8")
    css = styles_path.read_text(encoding="utf-8")
    js = app_js_path.read_text(encoding="utf-8")

    # Must reference static assets using relative paths
    assert "./static/styles.css" in html
    assert "./static/app.js" in html

    # Must use relative API paths in JS
    assert "./api/status" in js
    assert "./api/telemetry" in js
    assert "./api/history" in js
    assert "./api/mock/toggle" in js
    assert "ws-ui" in js

    # Must NOT contain root-relative URLs (/api/, /static/, /ws-ui) anywhere in HTML/JS/CSS
    root_rel_pattern = re.compile(r"""['"`\(=]\s*/(?:api|static|ws-ui)(?:/|['"`\s]|$)""")
    for fname, content in (("index.html", html), ("styles.css", css), ("app.js", js)):
        matches = root_rel_pattern.findall(content)
        assert not matches, f"Found forbidden root-relative path in {fname}: {matches}"

    # Must use "App" terminology, never "add-on", and zero hardcoded secrets/LAN IPs
    combined = f"{html}\n{css}\n{js}".lower()
    assert "add-on" not in combined
    assert "192.168." not in combined
    assert "172.30." not in combined

    # Explicit enabled toggle & trailing-slash apiBase normalization
    assert "!state.mock_running" in js
    assert "apiBase" in js
    assert "window.location.pathname" in js


@pytest.mark.asyncio
async def test_ingress_http_routes_and_status_snapshot() -> None:
    fake_mqtt = FakeMqttClient()
    cfg = AppConfig(mqtt_host="mosquitto", ws_token="test-token")
    mqtt = MqttPublisher(cfg, mqtt_client=fake_mqtt)
    mqtt.start()

    ws_server = TelemetryWsServer(cfg)
    mock = LocalMockSimulator(interval_seconds=0.1)
    ingress = IngressServer(cfg, mqtt, ws_server, mock)

    async with TestClient(TestServer(ingress.app)) as client:
        # HTML root
        resp = await client.get("/")
        assert resp.status == 200
        assert "text/html" in resp.headers["Content-Type"]
        html = await resp.text()
        assert "./static/styles.css" in html
        assert "./static/app.js" in html

        # Static CSS & JS
        css_resp = await client.get("/static/styles.css")
        assert css_resp.status == 200
        assert "text/css" in css_resp.headers["Content-Type"]

        js_resp = await client.get("/static/app.js")
        assert js_resp.status == 200
        assert "javascript" in js_resp.headers["Content-Type"]

        # Initial /api/status and /api/telemetry
        st_resp = await client.get("/api/status")
        assert st_resp.status == 200
        st = await st_resp.json()
        assert st["mqtt_connected"] is True
        assert st["ws_connected"] is False
        assert st["mock_running"] is False
        assert st["patch_mode"] == "unknown"
        assert st["history_count"] == 0
        assert st["ship_summary"] is None
        assert st["pilot_summary"] is None

        tel_resp = await client.get("/api/telemetry")
        assert tel_resp.status == 200
        assert await tel_resp.json() == {}

        # Feed a 5.x frame -> status summaries, telemetry, and history update
        frame = LocalMockSimulator(patch_mode="5.x").build_frame()
        mqtt.handle_hello(
            {
                "bridge_version": "1.0.0",
                "source_mode": "live",
                "patch_mode": "5.x",
                "game_connected": True,
                "game_spawned": True,
                "actions_supported": True,
                "triggerable_actions": [],
                "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
            }
        )
        mqtt.handle_telemetry(frame)
        ingress.record_telemetry(frame)

        st2 = await (await client.get("/api/status")).json()
        assert st2["patch_mode"] == "5.x"
        assert st2["actions_supported"] is True
        assert st2["history_count"] == 1
        assert st2["ship_summary"]["name"] == "AEGS_Avenger_Titan"
        assert st2["ship_summary"]["master_mode"] == "SCM"
        assert st2["pilot_summary"]["locomotion"] == "SEATED"
        assert st2["pilot_summary"]["health_pct"] == 99.0

        tel2 = await (await client.get("/api/telemetry")).json()
        assert tel2["frame_seq"] == frame["frame_seq"]

        hist = await (await client.get("/api/history")).json()
        assert hist["count"] == 1
        assert hist["frames"][0]["patch_mode"] == "5.x"


@pytest.mark.asyncio
async def test_ingress_mock_toggle_local_scenarios_and_bridge_forwarding() -> None:
    fake_mqtt = FakeMqttClient()
    cfg = AppConfig(
        ws_host="127.0.0.1",
        ws_port=0,
        ws_token="bridge-tok",
        mqtt_host="mosquitto",
    )
    runner = TelemetryAppRunner(cfg, mqtt_client=fake_mqtt)
    runner.mock_simulator = LocalMockSimulator(
        on_frame=runner._on_mock_frame,
        on_state_change=runner._on_mock_state_change,
        interval_seconds=0.1,
    )
    runner.ingress_server = IngressServer(
        cfg,
        runner.mqtt_publisher,
        runner.ws_server,
        runner.mock_simulator,
    )
    runner.mqtt_publisher.start()

    try:
        async with TestClient(TestServer(runner.ingress_server.app)) as client:
            # Invalid scenario rejected with 400
            bad_resp = await client.post("/api/mock/toggle", json={"scenario": "invalid_mode"})
            assert bad_resp.status == 400

            # Start local mock in 4x_cycle
            r_4x = await client.post("/api/mock/toggle", json={"enabled": True, "scenario": "4x_cycle"})
            assert r_4x.status == 200
            body_4x = await r_4x.json()
            assert body_4x == {"mock_running": True, "target": "local", "scenario": "4x_cycle"}

            await asyncio.sleep(0.2)
            assert runner.mqtt_publisher.patch_mode == "4.x"
            assert runner.mqtt_publisher.actions_supported is False
            assert fake_mqtt.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"

            # Switch to on_foot while keeping mock running
            r_foot = await client.post("/api/mock/toggle", json={"enabled": True, "scenario": "on_foot"})
            assert r_foot.status == 200
            await asyncio.sleep(0.2)
            assert runner.mqtt_publisher.latest_telemetry["vehicle"] is None
            assert runner.mqtt_publisher.latest_telemetry["actor"]["state"]["locomotion"] == "ON_FOOT"
            assert fake_mqtt.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
            assert fake_mqtt.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"

            # Stop local mock via toggle without body
            r_stop = await client.post("/api/mock/toggle")
            assert r_stop.status == 200
            assert (await r_stop.json())["mock_running"] is False
            assert fake_mqtt.last_by_topic("starcitizen/telemetry/bridge/availability").payload == "offline"

            # Now connect a pc-bridge WS client -> mock toggle forwards bridge_control command
            await runner.ws_server.start()
            ws_url = f"http://127.0.0.1:{runner.ws_server.bound_port}/ws"
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(
                    ws_url, headers={"Authorization": "Bearer bridge-tok"}
                ) as bridge_ws:
                    await bridge_ws.send_json(
                        {
                            "schema_version": "1.0.0",
                            "type": "hello",
                            "seq": 1,
                            "timestamp": utc_now_iso(),
                            "payload": {
                                "bridge_version": "1.0.0",
                                "source_mode": "live",
                                "patch_mode": "5.x",
                                "game_connected": True,
                                "game_spawned": True,
                                "actions_supported": True,
                                "triggerable_actions": [],
                                "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
                            },
                        }
                    )
                    hello_ack = await bridge_ws.receive_json(timeout=2.0)
                    assert hello_ack["type"] == "hello_ack"

                    r_bridge = await client.post(
                        "/api/mock/toggle",
                        json={"enabled": True, "scenario": "5x_cycle"},
                    )
                    assert r_bridge.status == 200
                    assert await r_bridge.json() == {
                        "mock_running": True,
                        "target": "bridge",
                        "scenario": "5x_cycle",
                    }
                    cmd_env = await bridge_ws.receive_json(timeout=2.0)
                    assert cmd_env["type"] == "command"
                    assert cmd_env["payload"]["kind"] == "bridge_control"
                    assert cmd_env["payload"]["control"] == {
                        "mock_mode": True,
                        "scenario": "5x_cycle",
                    }
    finally:
        await runner.mock_simulator.stop()
        await runner.ws_server.stop()
        runner.mqtt_publisher.stop()


@pytest.mark.asyncio
async def test_ingress_ws_ui_live_push() -> None:
    fake_mqtt = FakeMqttClient()
    cfg = AppConfig(mqtt_host="mosquitto")
    mqtt = MqttPublisher(cfg, mqtt_client=fake_mqtt)
    mqtt.start()
    ws_server = TelemetryWsServer(cfg)
    mock = LocalMockSimulator(interval_seconds=0.1)
    ingress = IngressServer(cfg, mqtt, ws_server, mock)

    async with TestClient(TestServer(ingress.app)) as client:
        async with client.ws_connect("/ws-ui") as ui_ws:
            snapshot = await ui_ws.receive_json(timeout=2.0)
            assert snapshot["type"] == "snapshot"
            assert snapshot["status"]["mqtt_connected"] is True
            assert snapshot["telemetry"] is None

            # Emit telemetry + notify UI -> live update pushed over /ws-ui
            frame = LocalMockSimulator(patch_mode="5.x").build_frame()
            mqtt.handle_hello(
                {
                    "bridge_version": "1.0.0",
                    "source_mode": "mock",
                    "patch_mode": "5.x",
                    "game_connected": True,
                    "game_spawned": True,
                    "actions_supported": True,
                    "triggerable_actions": [],
                    "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
                }
            )
            mqtt.handle_telemetry(frame)
            entry = ingress.record_telemetry(frame)
            await ingress.notify_ui_update(history_entry=entry)

            update = await ui_ws.receive_json(timeout=2.0)
            assert update["type"] == "update"
            assert update["status"]["patch_mode"] == "5.x"
            assert update["status"]["ship_summary"]["name"] == "AEGS_Avenger_Titan"
            assert update["telemetry"]["frame_seq"] == frame["frame_seq"]
            assert update["history_entry"]["frame_seq"] == frame["frame_seq"]


@pytest.mark.asyncio
async def test_ingress_paused_bridge_mock_reports_false_and_resumes_on_toggle() -> None:
    fake_mqtt = FakeMqttClient()
    cfg = AppConfig(
        ws_host="127.0.0.1",
        ws_port=0,
        ws_token="bridge-tok",
        mqtt_host="mosquitto",
    )
    runner = TelemetryAppRunner(cfg, mqtt_client=fake_mqtt)
    runner.mqtt_publisher.start()

    try:
        await runner.ws_server.start()
        ws_url = f"http://127.0.0.1:{runner.ws_server.bound_port}/ws"
        async with TestClient(TestServer(runner.ingress_server.app)) as client:
            # X-Ingress-Path without trailing slash injects normalized <base href="...">
            idx_resp = await client.get("/", headers={"X-Ingress-Path": "/api/hassio_ingress/tok123"})
            assert idx_resp.status == 200
            idx_html = await idx_resp.text()
            assert '<base href="/api/hassio_ingress/tok123/">' in idx_html

            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(
                    ws_url, headers={"Authorization": "Bearer bridge-tok"}
                ) as bridge_ws:
                    await bridge_ws.send_json(
                        {
                            "schema_version": "1.0.0",
                            "type": "hello",
                            "seq": 1,
                            "timestamp": utc_now_iso(),
                            "payload": {
                                "bridge_version": "1.0.0",
                                "source_mode": "mock",
                                "patch_mode": "5.x",
                                "game_connected": True,
                                "game_spawned": True,
                                "actions_supported": True,
                                "triggerable_actions": [],
                                "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
                            },
                        }
                    )
                    await bridge_ws.receive_json(timeout=2.0)

                    st_active = await (await client.get("/api/status")).json()
                    assert st_active["mock_running"] is True

                    # Pause --mock -> status updates game_connected=False while source_mode stays "mock"
                    await bridge_ws.send_json(
                        {
                            "schema_version": "1.0.0",
                            "type": "status",
                            "seq": 2,
                            "timestamp": utc_now_iso(),
                            "payload": {
                                "game_connected": False,
                                "game_spawned": False,
                                "patch_mode": "5.x",
                                "actions_supported": True,
                                "reconnect_attempt": 0,
                                "next_retry_seconds": None,
                                "error_code": "MOCK_PAUSED",
                                "message": "Mock paused",
                            },
                        }
                    )
                    await asyncio.sleep(0.05)

                    st_paused = await (await client.get("/api/status")).json()
                    assert st_paused["source_mode"] == "mock"
                    assert st_paused["game_connected"] is False
                    assert st_paused["mock_running"] is False

                    # Toggle with no enabled field -> resumes mock_mode=True
                    res_resume = await client.post("/api/mock/toggle", json={"scenario": "5x_cycle"})
                    assert res_resume.status == 200
                    assert (await res_resume.json())["mock_running"] is True
                    cmd_env = await bridge_ws.receive_json(timeout=2.0)
                    assert cmd_env["type"] == "command"
                    assert cmd_env["payload"]["control"] == {
                        "mock_mode": True,
                        "scenario": "5x_cycle",
                    }
    finally:
        await runner.mock_simulator.stop()
        await runner.ws_server.stop()
        runner.mqtt_publisher.stop()


@pytest.mark.asyncio
async def test_ingress_stalled_ws_ui_client_does_not_block_telemetry_or_healthy_clients() -> None:
    class _StalledWsClient:
        def __init__(self) -> None:
            self.closed = False
            self.close_called = False

        async def send_json(self, _data: Any) -> None:
            await asyncio.sleep(5.0)

        async def close(self) -> None:
            self.closed = True
            self.close_called = True

    fake_mqtt = FakeMqttClient()
    cfg = AppConfig(mqtt_host="mosquitto")
    runner = TelemetryAppRunner(cfg, mqtt_client=fake_mqtt)
    runner.mqtt_publisher.start()

    stalled = _StalledWsClient()
    try:
        async with TestClient(TestServer(runner.ingress_server.app)) as client:
            async with client.ws_connect("/ws-ui") as healthy_ws:
                snapshot = await healthy_ws.receive_json(timeout=2.0)
                assert snapshot["type"] == "snapshot"

                runner.ingress_server._ui_clients.add(stalled)  # type: ignore[arg-type]

                frame = LocalMockSimulator(patch_mode="5.x").build_frame()
                t0 = time.monotonic()
                await runner._on_bridge_telemetry(frame)
                elapsed = time.monotonic() - t0
                assert elapsed < 0.05, f"_on_bridge_telemetry blocked for {elapsed:.3f}s"

                # Healthy client still receives update promptly despite stalled peer
                update = await healthy_ws.receive_json(timeout=2.0)
                assert update["type"] == "update"
                assert update["telemetry"]["frame_seq"] == frame["frame_seq"]

                # After per-client timeout (0.25s), stalled client is dropped & closed
                await asyncio.sleep(0.35)
                assert stalled not in runner.ingress_server._ui_clients
                assert stalled.close_called is True
    finally:
        await runner.ingress_server.stop()
        runner.mqtt_publisher.stop()
