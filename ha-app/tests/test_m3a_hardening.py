"""Unit tests for Milestone 3A security hardening and dynamic Discovery filtering."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import aiohttp
import pytest
import yaml

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.config import AppConfig  # noqa: E402
from app.discovery import build_discovery_configs, validate_mqtt_segment, validate_topic_prefix  # noqa: E402
from app.mock_simulator import LocalMockSimulator  # noqa: E402
from app.mqtt_publisher import MqttPublisher  # noqa: E402
from app.ws_server import TelemetryWsServer, _AuthRateLimiter  # noqa: E402
from tests.test_mqtt_publisher import FakeMqttClient  # noqa: E402


def test_mqtt_topic_sanitization_rejects_invalid_segments() -> None:
    assert validate_mqtt_segment("sc_ship_speed") == "sc_ship_speed"
    assert validate_topic_prefix("starcitizen/telemetry") == "starcitizen/telemetry"

    for invalid in ("../escape", "bad+plus", "bad#hash", "Upper_Case", "space here", "bad-hyphen"):
        with pytest.raises(ValueError):
            validate_mqtt_segment(invalid)
        with pytest.raises(ValueError):
            validate_topic_prefix(f"starcitizen/{invalid}")

    with pytest.raises(ValueError):
        build_discovery_configs(topic_prefix="starcitizen/Bad+Prefix")


def test_manifest_and_dockerfile_least_privilege_non_root() -> None:
    cfg = yaml.safe_load((SC_TELEMETRY_DIR / "config.yaml").read_text(encoding="utf-8"))
    for forbidden in ("privileged", "full_access", "host_network", "hassio_api", "homeassistant_api"):
        assert forbidden not in cfg, f"config.yaml must not declare {forbidden}"
    assert cfg["services"] == ["mqtt:need"]
    assert cfg["ingress"] is True
    assert "ws_ssl" in cfg["options"]

    dockerfile = (SC_TELEMETRY_DIR / "Dockerfile").read_text(encoding="utf-8")
    assert "adduser" in dockerfile and "sc_telemetry" in dockerfile

    s6_run = (
        SC_TELEMETRY_DIR / "rootfs" / "etc" / "s6-overlay" / "s6-rc.d" / "sc-telemetry" / "run"
    ).read_text(encoding="utf-8")
    assert "s6-setuidgid sc_telemetry" in s6_run


def test_auth_rate_limiter_backoff_and_recovery() -> None:
    now = 10.0
    limiter = _AuthRateLimiter(max_failures=3, max_backoff_seconds=60.0, time_fn=lambda: now)

    assert limiter.record_failure("192.0.2.5") is None
    assert limiter.record_failure("192.0.2.5") is None
    blocked = limiter.record_failure("192.0.2.5")
    assert blocked == 1.0
    assert limiter.check_blocked("192.0.2.5") == pytest.approx(1.0)

    now += 1.1
    assert limiter.check_blocked("192.0.2.5") is None
    assert limiter.record_failure("192.0.2.5") == 2.0

    limiter.record_success("192.0.2.5")
    assert limiter.check_blocked("192.0.2.5") is None


@pytest.mark.asyncio
async def test_ws_server_rate_limit_max_msg_size_and_config_update() -> None:
    cfg_updates: list[dict] = []
    cfg = AppConfig(
        ws_host="127.0.0.1",
        ws_port=0,
        ws_token="secret-token",
        ws_max_msg_size=4096,
        ws_max_connections=2,
    )
    server = TelemetryWsServer(cfg, on_config_update=lambda p: cfg_updates.append(p))
    await server.start()
    try:
        url = f"http://127.0.0.1:{server.bound_port}/ws"
        async with aiohttp.ClientSession() as session:
            # 3 bad auth attempts -> 3rd triggers 429 + Retry-After
            for idx in range(3):
                with pytest.raises(aiohttp.WSServerHandshakeError) as exc_info:
                    await session.ws_connect(url, headers={"Authorization": "Bearer wrong"})
                expected = 401 if idx < 2 else 429
                assert exc_info.value.status == expected
                if expected == 429:
                    assert "Retry-After" in (exc_info.value.headers or {})

            # 4th attempt while blocked also gets 429
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc_blocked:
                await session.ws_connect(url, headers={"Authorization": "Bearer secret-token"})
            assert exc_blocked.value.status == 429

            await asyncio.sleep(1.1)

            # Valid auth succeeds and resets limiter
            async with session.ws_connect(url, headers={"Authorization": "Bearer secret-token"}) as ws:
                await ws.send_json(
                    {
                        "schema_version": "1.1.0",
                        "type": "config_update",
                        "seq": 1,
                        "timestamp": "2026-12-15T15:00:00Z",
                        "payload": {
                            "entity_filters": {
                                "disabled_sensors": ["sc_ship_ffb_gunfire"],
                                "disabled_controls": ["sc_cmd_ship_lights"],
                            }
                        },
                    }
                )
                await asyncio.sleep(0.05)
                assert len(cfg_updates) == 1
                assert cfg_updates[0]["entity_filters"]["disabled_controls"] == ["sc_cmd_ship_lights"]

                # Oversized frame (>4096 bytes) closes WS cleanly with 1009 MESSAGE_TOO_BIG
                await ws.send_str("x" * 5000)
                close_msg = await ws.receive(timeout=2.0)
                assert close_msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED)
    finally:
        await server.stop()


def test_mqtt_publisher_filter_sync_disabled_reject_and_rate_limit() -> None:
    fake = FakeMqttClient()
    dispatched: list[dict] = []
    cfg = AppConfig(mqtt_host="mosquitto", mqtt_port=1883, command_rate_limit_per_sec=3)
    def _dispatch(cmd: dict) -> dict:
        dispatched.append(cmd)
        return {
            "request_id": cmd["request_id"],
            "kind": "game_action",
            "action_name": cmd["action_name"],
            "accepted": True,
            "status": "OK",
            "message": "OK",
        }

    pub = MqttPublisher(
        cfg,
        on_command_dispatch=_dispatch,
        mqtt_client=fake,
    )
    pub.start()

    sim = LocalMockSimulator(patch_mode="5.x")
    pub.handle_hello(
        {
            "bridge_version": "1.1.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
            "entity_filters": {
                "disabled_sensors": ["sc_ship_ffb_gunfire"],
                "disabled_controls": ["sc_cmd_ship_lights"],
            },
        }
    )
    pub.handle_telemetry(sim.build_frame())

    # Empty retained payload published for disabled entities
    gunfire_msg = fake.last_by_topic("homeassistant/sensor/sc_telemetry/sc_ship_ffb_gunfire/config")
    lights_msg = fake.last_by_topic("homeassistant/switch/sc_telemetry/sc_cmd_ship_lights/config")
    assert gunfire_msg is not None and gunfire_msg.payload == "" and gunfire_msg.retain is True
    assert lights_msg is not None and lights_msg.payload == "" and lights_msg.retain is True

    # Disabled control rejected
    pub.process_command_sync("v_lights", "ON")
    ack_disabled = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_disabled["accepted"] is False
    assert ack_disabled["status"] == "REJECTED_DISABLED_BY_USER"
    assert len(dispatched) == 0

    # Re-enable control via config_update -> discovery config restored and command permitted
    pub.handle_config_update(
        {
            "entity_filters": {
                "disabled_sensors": ["sc_ship_ffb_gunfire"],
                "disabled_controls": [],
            }
        }
    )
    lights_restored = fake.last_by_topic("homeassistant/switch/sc_telemetry/sc_cmd_ship_lights/config")
    assert lights_restored is not None and json.loads(lights_restored.payload)["name"] == "Ship Lights"

    # Rate limit > 3/s per entity
    for _ in range(3):
        pub.process_command_sync("v_invoke_ping", "PRESS")
        ack = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
        assert ack["accepted"] is True
    pub.process_command_sync("v_invoke_ping", "PRESS")
    ack_rl = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_rl["accepted"] is False
    assert ack_rl["status"] == "RATE_LIMITED"
