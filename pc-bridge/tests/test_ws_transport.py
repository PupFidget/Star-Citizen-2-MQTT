"""Unit tests for sc_bridge.ws_transport."""

from __future__ import annotations

import asyncio
import json
from http import HTTPStatus

import pytest
import websockets

from sc_bridge.allowlist import ActionAllowlist
from sc_bridge.ws_transport import WebSocketTransport, build_envelope


@pytest.mark.asyncio
async def test_ws_transport_auth_hello_telemetry_ping_and_command_ack() -> None:
    expected_token = "test-secret-token"
    received: list[dict] = []
    auth_failures: list[str] = []
    allowlist = ActionAllowlist()

    async def process_request(connection, request):
        auth = request.headers.get("Authorization")
        if auth != f"Bearer {expected_token}":
            auth_failures.append(str(auth))
            return connection.respond(HTTPStatus.UNAUTHORIZED, "Unauthorized\n")
        return None

    async def handler(ws):
        async for raw in ws:
            msg = json.loads(raw)
            received.append(msg)
            mtype = msg.get("type")
            if mtype == "hello":
                await ws.send(
                    json.dumps(
                        build_envelope(
                            "hello_ack",
                            {
                                "accepted": True,
                                "app_version": "1.0.0",
                                "mqtt_connected": True,
                                "mock_mode_requested": False,
                                "server_time": "2026-12-13T03:30:00.000000Z",
                            },
                            1,
                        )
                    )
                )
                await ws.send(
                    json.dumps(
                        build_envelope(
                            "command",
                            {
                                "request_id": "cmd-1",
                                "kind": "game_action",
                                "action_name": "v_self_destruct",
                                "hold_ms": None,
                                "control": None,
                                "source_entity": None,
                            },
                            2,
                        )
                    )
                )
                await ws.send(
                    json.dumps(
                        build_envelope(
                            "command",
                            {
                                "request_id": "cmd-2",
                                "kind": "game_action",
                                "action_name": "v_lights",
                                "hold_ms": None,
                                "control": "ON",
                                "source_entity": "switch.sc_cmd_ship_lights",
                            },
                            3,
                        )
                    )
                )
            elif mtype == "ping":
                await ws.send(
                    json.dumps(
                        build_envelope("pong", {"nonce": msg["payload"]["nonce"]}, 4)
                    )
                )

    async def on_command(cmd: dict) -> dict:
        dec = allowlist.validate_action(cmd.get("action_name"), cmd.get("hold_ms"))
        return {
            "request_id": cmd["request_id"],
            "kind": cmd["kind"],
            "action_name": cmd.get("action_name"),
            "accepted": dec.accepted,
            "status": dec.status,
            "message": dec.message,
        }

    hello_acks: list[dict] = []

    def hello_provider() -> dict:
        return {
            "bridge_version": "1.0.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }

    async with websockets.serve(
        handler, "127.0.0.1", 0, process_request=process_request
    ) as server:
        port = server.sockets[0].getsockname()[1]
        ws_url = f"ws://127.0.0.1:{port}/ws"

        # 1. Verify bad token fails and triggers reconnect backoff cleanly
        bad_client = WebSocketTransport(
            ws_url,
            token="wrong-token",
            hello_provider=hello_provider,
            reconnect_min=0.05,
            reconnect_max=0.1,
        )
        await bad_client.start()
        await asyncio.sleep(0.15)
        assert bad_client.is_connected is False
        assert len(auth_failures) >= 1
        await bad_client.stop()

        # 2. Verify valid Bearer token handshake, status, ping, and command_ack
        client = WebSocketTransport(
            ws_url,
            token=expected_token,
            hello_provider=hello_provider,
            on_command=on_command,
            on_hello_ack=lambda ack: hello_acks.append(ack),
            ping_interval=0.1,
            reconnect_min=0.05,
        )
        await client.start()
        assert await client.wait_connected(timeout=2.0)

        await client.send_status(
            {
                "game_connected": True,
                "game_spawned": True,
                "patch_mode": "5.x",
                "actions_supported": True,
                "reconnect_attempt": 0,
                "next_retry_seconds": None,
                "error_code": None,
                "message": None,
            }
        )

        # Wait for hello, command_acks, status, and at least one ping
        for _ in range(30):
            types = {m["type"] for m in received}
            if {"hello", "status", "command_ack", "ping"}.issubset(types) and len(
                [m for m in received if m["type"] == "command_ack"]
            ) >= 2:
                break
            await asyncio.sleep(0.05)

        await client.stop()

    assert len(hello_acks) == 1
    assert hello_acks[0]["accepted"] is True

    acks = {m["payload"]["request_id"]: m["payload"] for m in received if m["type"] == "command_ack"}
    assert acks["cmd-1"]["accepted"] is False
    assert acks["cmd-1"]["status"] == "REJECTED_BLOCKED"
    assert acks["cmd-2"]["accepted"] is True
    assert acks["cmd-2"]["status"] == "OK"
    assert any(m["type"] == "ping" for m in received)
    assert any(m["type"] == "status" for m in received)


@pytest.mark.asyncio
async def test_ws_transport_control_priority_under_telemetry_backpressure() -> None:
    received: list[dict] = []

    async def handler(ws):
        async for raw in ws:
            msg = json.loads(raw)
            received.append(msg)
            if msg.get("type") == "hello":
                await ws.send(
                    json.dumps(
                        build_envelope(
                            "hello_ack",
                            {
                                "accepted": True,
                                "app_version": "1.0.0",
                                "mqtt_connected": True,
                                "mock_mode_requested": False,
                                "server_time": "2026-12-13T03:30:00.000000Z",
                            },
                            1,
                        )
                    )
                )

    def hello_provider() -> dict:
        return {
            "bridge_version": "1.0.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = WebSocketTransport(
            f"ws://127.0.0.1:{port}/ws",
            hello_provider=hello_provider,
            ping_interval=10.0,
            max_queue_size=4,
        )
        await client.start()
        assert await client.wait_connected(timeout=2.0)

        # Flood telemetry beyond max_queue_size=4, then enqueue control frames before yielding
        for idx in range(12):
            await client.send_telemetry(
                {
                    "source_mode": "mock",
                    "patch_mode": "5.x",
                    "frame_seq": idx + 1,
                    "game_spawned": True,
                    "changed_groups": ["actor.state"],
                    "vehicle": None,
                    "weapons": None,
                    "events": None,
                    "actor": None,
                    "force_feedback": None,
                    "turret": None,
                    "raw": None,
                }
            )
        await client.send_status(
            {
                "game_connected": True,
                "game_spawned": True,
                "patch_mode": "5.x",
                "actions_supported": True,
                "reconnect_attempt": 0,
                "next_retry_seconds": None,
                "error_code": None,
                "message": None,
            }
        )
        await client.send_command_ack(
            {
                "request_id": "prio-1",
                "kind": "game_action",
                "action_name": "v_lights",
                "accepted": True,
                "status": "OK",
                "message": "ok",
            }
        )
        await client.send_envelope("pong", {"nonce": "prio-nonce"})

        for _ in range(40):
            types = {m["type"] for m in received}
            if {"hello", "status", "command_ack", "pong", "telemetry"}.issubset(types):
                break
            await asyncio.sleep(0.02)

        await client.stop()

    after_hello = [m["type"] for m in received[1:]]
    assert "status" in after_hello
    assert "command_ack" in after_hello
    assert "pong" in after_hello
    # Control frames drain ahead of queued telemetry frames
    first_telem_idx = after_hello.index("telemetry")
    assert after_hello.index("status") < first_telem_idx
    assert after_hello.index("command_ack") < first_telem_idx
    assert after_hello.index("pong") < first_telem_idx
    # Only the newest 4 telemetry frames survived eviction
    telem_seqs = [m["payload"]["frame_seq"] for m in received if m["type"] == "telemetry"]
    assert len(telem_seqs) <= 4
    assert telem_seqs[-1] == 12


@pytest.mark.asyncio
async def test_ws_transport_dead_peer_timeout_triggers_reconnect() -> None:
    hello_count = 0

    async def handler(ws):
        nonlocal hello_count
        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("type") == "hello":
                hello_count += 1
                await ws.send(
                    json.dumps(
                        build_envelope(
                            "hello_ack",
                            {
                                "accepted": True,
                                "app_version": "1.0.0",
                                "mqtt_connected": True,
                                "mock_mode_requested": False,
                                "server_time": "2026-12-13T03:30:00.000000Z",
                            },
                            1,
                        )
                    )
                )
            # Intentionally ignore "ping" so dead_timeout triggers client-side close & reconnect

    def hello_provider() -> dict:
        return {
            "bridge_version": "1.0.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = WebSocketTransport(
            f"ws://127.0.0.1:{port}/ws",
            hello_provider=hello_provider,
            ping_interval=0.04,
            dead_timeout=0.10,
            reconnect_min=0.05,
            reconnect_max=0.05,
        )
        await client.start()
        for _ in range(40):
            if hello_count >= 2:
                break
            await asyncio.sleep(0.05)
        await client.stop()

    assert hello_count >= 2
