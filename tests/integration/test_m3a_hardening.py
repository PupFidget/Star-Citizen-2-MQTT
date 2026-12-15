from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timezone

import aiohttp
import pytest

from test_e2e_smoke import MqttCollector

M2_MQTT_HOST = os.environ.get("SC_M2_MQTT_HOST", "mosquitto-m2")
M2_MQTT_PORT = int(os.environ.get("SC_M2_MQTT_PORT", "1883"))
M2_HA_WS_URL = os.environ.get("SC_M2_HA_WS_URL", "ws://ha-app-m2:8765/ws")
WS_TOKEN = os.environ.get("SC_WS_TOKEN", "ci-ephemeral-ws-token")


@pytest.fixture(scope="module")
def m3a_mqtt_collector() -> MqttCollector:
    collector = MqttCollector(
        M2_MQTT_HOST,
        M2_MQTT_PORT,
        client_id=f"sc_m3a_observer_{int(time.time() * 1000)}",
    )
    collector.start(timeout=15.0)
    collector.wait_for(
        lambda: collector.latest_payload("starcitizen/telemetry/status") == "online",
        timeout=20.0,
        description="ha-app-m2 MQTT status online for M3A",
    )
    try:
        yield collector
    finally:
        collector.stop()


def _env(msg_type: str, seq: int, payload: dict) -> dict:
    return {
        "schema_version": "1.1.0",
        "type": msg_type,
        "seq": seq,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "payload": payload,
    }


def test_m3a_live_entity_filter_sync_and_rate_limit(m3a_mqtt_collector: MqttCollector) -> None:
    """Verify live config_update removes/restores HA Discovery entities, blocks disabled controls, and rate-limits bursts."""

    async def _run() -> None:
        timeout = aiohttp.ClientTimeout(total=20.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(
                M2_HA_WS_URL,
                headers={"Authorization": f"Bearer {WS_TOKEN}"},
            ) as ws:
                await ws.send_json(
                    _env(
                        "hello",
                        1,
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
                        },
                    )
                )
                ack = await ws.receive_json(timeout=5.0)
                assert ack["type"] == "hello_ack"
                assert ack["payload"]["accepted"] is True

                await asyncio.to_thread(
                    m3a_mqtt_collector.wait_for,
                    lambda: (
                        m3a_mqtt_collector.latest_payload(
                            "homeassistant/sensor/sc_telemetry/sc_ship_ffb_gunfire/config"
                        )
                        == ""
                        and m3a_mqtt_collector.latest_payload(
                            "homeassistant/switch/sc_telemetry/sc_cmd_ship_lights/config"
                        )
                        == ""
                    ),
                    10.0,
                    "disabled entities unpublished via empty retained Discovery payload",
                )

                # Publish MQTT command to disabled control -> expect REJECTED_DISABLED_BY_USER
                ack_topic = "starcitizen/telemetry/command/ack"
                ack_idx = len(m3a_mqtt_collector.snapshot_topic(ack_topic))
                m3a_mqtt_collector.publish("starcitizen/telemetry/command/v_lights", "ON", qos=1)
                await asyncio.to_thread(
                    m3a_mqtt_collector.wait_for,
                    lambda: any(
                        json.loads(p).get("status") == "REJECTED_DISABLED_BY_USER"
                        for p, _r, _q, _t in m3a_mqtt_collector.snapshot_topic(ack_topic)[ack_idx:]
                    ),
                    10.0,
                    "REJECTED_DISABLED_BY_USER ack for disabled control",
                )

                # Re-enable both entities via config_update
                await ws.send_json(
                    _env(
                        "config_update",
                        2,
                        {
                            "entity_filters": {
                                "disabled_sensors": [],
                                "disabled_controls": [],
                            }
                        },
                    )
                )
                await asyncio.to_thread(
                    m3a_mqtt_collector.wait_for,
                    lambda: (
                        "Ship Lights"
                        in (
                            m3a_mqtt_collector.latest_payload(
                                "homeassistant/switch/sc_telemetry/sc_cmd_ship_lights/config"
                            )
                            or ""
                        )
                        and "Force Feedback Gunfire"
                        in (
                            m3a_mqtt_collector.latest_payload(
                                "homeassistant/sensor/sc_telemetry/sc_ship_ffb_gunfire/config"
                            )
                            or ""
                        )
                    ),
                    10.0,
                    "re-enabled entities republished to HA Discovery",
                )

                # Burst >5 commands/sec to v_invoke_ping -> expect RATE_LIMITED ack
                rl_idx = len(m3a_mqtt_collector.snapshot_topic(ack_topic))
                for i in range(7):
                    m3a_mqtt_collector.publish(
                        "starcitizen/telemetry/command/v_invoke_ping",
                        json.dumps({"request_id": f"burst-{i}", "payload": "PRESS"}),
                        qos=1,
                    )
                await asyncio.to_thread(
                    m3a_mqtt_collector.wait_for,
                    lambda: any(
                        json.loads(p).get("status") == "RATE_LIMITED"
                        for p, _r, _q, _t in m3a_mqtt_collector.snapshot_topic(ack_topic)[rl_idx:]
                    ),
                    10.0,
                    "RATE_LIMITED ack on rapid command burst",
                )

    asyncio.run(_run())


def test_m3a_ws_failed_auth_rate_limit() -> None:
    """Verify repeated failed WS auth attempts trigger HTTP 429 + Retry-After and recover after valid auth."""

    async def _run() -> None:
        timeout = aiohttp.ClientTimeout(total=15.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            statuses: list[int] = []
            for _ in range(3):
                try:
                    async with session.ws_connect(
                        M2_HA_WS_URL,
                        headers={"Authorization": "Bearer definitely-wrong"},
                    ):
                        statuses.append(101)
                except aiohttp.WSServerHandshakeError as exc:
                    statuses.append(exc.status)
                    if exc.status == 429:
                        assert "Retry-After" in (exc.headers or {})
            assert statuses == [401, 401, 429]

            # Wait out 1s backoff and reconnect cleanly with valid token to reset limiter
            await asyncio.sleep(1.2)
            async with session.ws_connect(
                M2_HA_WS_URL,
                headers={"Authorization": f"Bearer {WS_TOKEN}"},
            ) as ws:
                assert not ws.closed

    asyncio.run(_run())
