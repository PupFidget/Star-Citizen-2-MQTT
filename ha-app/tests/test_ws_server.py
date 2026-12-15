"""Unit tests for the authenticated WebSocket server."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import aiohttp
import jsonschema
import pytest

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.config import AppConfig  # noqa: E402
from app.mock_simulator import LocalMockSimulator  # noqa: E402
from app.ws_server import TelemetryWsServer, utc_now_iso, verify_bearer_auth  # noqa: E402

SCHEMA_PATH = SC_TELEMETRY_DIR / "app" / "contract" / "sc_telemetry_contract.schema.json"
CONTRACT_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def test_verify_bearer_auth_rules() -> None:
    assert verify_bearer_auth("Bearer secret-123", "192.0.2.50", "secret-123")[0] is True
    assert verify_bearer_auth("Bearer wrong", "192.0.2.50", "secret-123")[0] is False
    assert verify_bearer_auth(None, "192.0.2.50", "secret-123")[0] is False
    assert verify_bearer_auth("Basic abc", "127.0.0.1", "secret-123")[0] is False

    # Empty token refuses non-loopback unless allow_insecure_no_token=True
    assert verify_bearer_auth(None, "192.0.2.50", "", allow_insecure_no_token=False)[0] is False
    assert verify_bearer_auth(None, "127.0.0.1", "", allow_insecure_no_token=False)[0] is True
    assert verify_bearer_auth(None, "192.0.2.50", "", allow_insecure_no_token=True)[0] is True


@pytest.mark.asyncio
async def test_ws_server_auth_and_protocol_roundtrips() -> None:
    received_hello: list[dict] = []
    received_telemetry: list[dict] = []
    received_acks: list[dict] = []
    disconnects: list[str] = []

    cfg = AppConfig(
        ws_host="127.0.0.1",
        ws_port=0,
        ws_token="test-bearer-token",
        ws_ping_interval=5.0,
        ws_dead_timeout=15.0,
    )
    server = TelemetryWsServer(
        cfg,
        on_hello=lambda p: received_hello.append(p),
        on_telemetry=lambda p: received_telemetry.append(p),
        on_command_ack=lambda p: received_acks.append(p),
        on_disconnect=lambda r: disconnects.append(r),
        mqtt_connected_fn=lambda: True,
    )
    await server.start()
    try:
        port = server.bound_port
        assert port is not None
        url = f"http://127.0.0.1:{port}/ws"

        async with aiohttp.ClientSession() as session:
            # Missing token -> HTTP 401
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc_missing:
                await session.ws_connect(url)
            assert exc_missing.value.status == 401

            # Wrong token -> HTTP 401
            with pytest.raises(aiohttp.WSServerHandshakeError) as exc_bad:
                await session.ws_connect(url, headers={"Authorization": "Bearer nope"})
            assert exc_bad.value.status == 401

            # Valid token -> succeeds
            async with session.ws_connect(
                url, headers={"Authorization": "Bearer test-bearer-token"}
            ) as ws:
                assert server.is_connected is True

                hello_env = {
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
                jsonschema.validate(hello_env, CONTRACT_SCHEMA)
                await ws.send_json(hello_env)

                ack_msg = await ws.receive_json(timeout=2.0)
                jsonschema.validate(ack_msg, CONTRACT_SCHEMA)
                assert ack_msg["type"] == "hello_ack"
                assert ack_msg["payload"]["accepted"] is True
                assert ack_msg["payload"]["mqtt_connected"] is True
                assert len(received_hello) == 1

                # Telemetry frame
                sim = LocalMockSimulator()
                tel_env = {
                    "schema_version": "1.0.0",
                    "type": "telemetry",
                    "seq": 2,
                    "timestamp": utc_now_iso(),
                    "payload": sim.build_frame(),
                }
                jsonschema.validate(tel_env, CONTRACT_SCHEMA)
                await ws.send_json(tel_env)
                await asyncio.sleep(0.05)
                assert len(received_telemetry) == 1

                # Ping / pong
                await ws.send_json(
                    {
                        "schema_version": "1.0.0",
                        "type": "ping",
                        "seq": 3,
                        "timestamp": utc_now_iso(),
                        "payload": {"nonce": "abc123"},
                    }
                )
                pong_msg = await ws.receive_json(timeout=2.0)
                jsonschema.validate(pong_msg, CONTRACT_SCHEMA)
                assert pong_msg["type"] == "pong"
                assert pong_msg["payload"]["nonce"] == "abc123"

                # Server -> Bridge command
                sent = await server.send_command(
                    {
                        "request_id": "req-1",
                        "kind": "game_action",
                        "action_name": "v_lights",
                        "hold_ms": None,
                        "control": None,
                        "source_entity": "switch.sc_cmd_ship_lights",
                    }
                )
                assert sent is True
                cmd_msg = await ws.receive_json(timeout=2.0)
                jsonschema.validate(cmd_msg, CONTRACT_SCHEMA)
                assert cmd_msg["type"] == "command"
                assert cmd_msg["payload"]["action_name"] == "v_lights"

                # Bridge -> Server command_ack
                ack_env = {
                    "schema_version": "1.0.0",
                    "type": "command_ack",
                    "seq": 4,
                    "timestamp": utc_now_iso(),
                    "payload": {
                        "request_id": "req-1",
                        "kind": "game_action",
                        "action_name": "v_lights",
                        "accepted": True,
                        "status": "OK",
                        "message": "Done",
                    },
                }
                jsonschema.validate(ack_env, CONTRACT_SCHEMA)
                await ws.send_json(ack_env)
                await asyncio.sleep(0.05)
                assert len(received_acks) == 1

            await asyncio.sleep(0.05)
            assert server.is_connected is False
            assert len(disconnects) == 1
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_ws_server_dead_timeout_and_replacement() -> None:
    disconnects: list[str] = []
    cfg = AppConfig(
        ws_host="127.0.0.1",
        ws_port=0,
        ws_token="tok",
        ws_ping_interval=0.1,
        ws_dead_timeout=0.35,
    )
    server = TelemetryWsServer(
        cfg,
        on_disconnect=lambda r: disconnects.append(r),
    )
    await server.start()
    try:
        url = f"http://127.0.0.1:{server.bound_port}/ws"
        async with aiohttp.ClientSession() as session:
            # Test replacement does not trigger offline disconnect
            ws1 = await session.ws_connect(url, headers={"Authorization": "Bearer tok"})
            ws2 = await session.ws_connect(url, headers={"Authorization": "Bearer tok"})
            close_msg = await ws1.receive(timeout=1.0)
            assert close_msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED)
            assert ws1.closed is True
            assert server.is_connected is True
            assert disconnects == []

            # Now stop responding on ws2 and verify server sends ping + times out
            msg = await ws2.receive_json(timeout=1.0)
            assert msg["type"] == "ping"

            await asyncio.sleep(0.55)
            assert server.is_connected is False
            assert disconnects == ["dead_timeout"]
            await ws2.close()
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_ws_server_malformed_telemetry_and_callback_resilience() -> None:
    received: list[dict] = []
    disconnects: list[str] = []
    call_count = 0

    def flaky_on_telemetry(payload: dict) -> None:
        nonlocal call_count
        call_count += 1
        if payload.get("raise_boom"):
            raise RuntimeError("Simulated callback failure")
        received.append(payload)

    cfg = AppConfig(
        ws_host="127.0.0.1",
        ws_port=0,
        ws_token="tok",
        ws_ping_interval=5.0,
        ws_dead_timeout=15.0,
    )
    server = TelemetryWsServer(
        cfg,
        on_telemetry=flaky_on_telemetry,
        on_disconnect=lambda r: disconnects.append(r),
    )
    await server.start()
    try:
        url = f"http://127.0.0.1:{server.bound_port}/ws"
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(url, headers={"Authorization": "Bearer tok"}) as ws:
                # 1. Malformed JSON text must not kill connection
                await ws.send_str('{"broken_json')
                # 2. Non-dict JSON must not kill connection
                await ws.send_str("[1, 2, 3]")
                # 3. Callback raising exception must not kill connection
                await ws.send_json(
                    {
                        "schema_version": "1.0.0",
                        "type": "telemetry",
                        "seq": 1,
                        "timestamp": utc_now_iso(),
                        "payload": {"raise_boom": True},
                    }
                )
                # 4. Subsequent valid telemetry frame must still be delivered on the same WS
                sim = LocalMockSimulator()
                await ws.send_json(
                    {
                        "schema_version": "1.0.0",
                        "type": "telemetry",
                        "seq": 2,
                        "timestamp": utc_now_iso(),
                        "payload": sim.build_frame(),
                    }
                )
                await asyncio.sleep(0.05)
                assert server.is_connected is True
                assert call_count == 2
                assert len(received) == 1
                assert disconnects == []
    finally:
        await server.stop()
