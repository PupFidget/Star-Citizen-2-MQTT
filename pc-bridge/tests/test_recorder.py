"""Unit tests for sc_bridge.recorder and CLI/bridge_control M2 wiring."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import websockets

from sc_bridge.capability import CapabilityDetector
from sc_bridge.cli import BridgeConfig, BridgeRunner, build_arg_parser, config_from_args
from sc_bridge.grpc_client import GrpcTelemetrySource
from sc_bridge.mock_source import MockTelemetrySource
from sc_bridge.recorder import ReplaySourceAdapter, TelemetryRecorder
from sc_bridge.ws_transport import build_envelope


def test_recorder_writes_jsonl_and_redacts_pii(tmp_path: Path) -> None:
    src = MockTelemetrySource("5x_cycle")
    # Advance to seated frame (index 2) which has vehicle name + weapons + uec_balance
    frames = [src.next_frame() for _ in range(4)]

    plain_path = tmp_path / "plain.jsonl"
    redacted_path = tmp_path / "redacted.jsonl"

    clock_vals = iter([10.00, 10.05, 10.25, 10.50])
    with TelemetryRecorder(plain_path, redact_pii=False, time_fn=lambda: next(clock_vals)) as rec:
        for f in frames:
            rec.record_frame(
                f,
                patch_mode="5.x",
                actions_supported=True,
                triggerable_actions=[{"action_name": "v_lights", "category": "lights", "holdable": False}],
            )

    clock_vals_2 = iter([20.00, 20.10, 20.20, 20.30])
    with TelemetryRecorder(redacted_path, redact_pii=True, time_fn=lambda: next(clock_vals_2)) as rec:
        for f in frames:
            rec.record_frame(f, patch_mode="5.x", actions_supported=True)

    plain_rows = [json.loads(line) for line in plain_path.read_text(encoding="utf-8").splitlines()]
    assert len(plain_rows) == 4
    assert [r["offset_ms"] for r in plain_rows] == [0, 50, 250, 500]
    assert all(r["patch_mode"] == "5.x" and r["actions_supported"] is True for r in plain_rows)
    assert all("timestamp" in r and "frame" in r for r in plain_rows)
    # Triggerable actions stored on first frame only to keep JSONL compact
    assert "triggerable_actions" in plain_rows[0]
    assert "triggerable_actions" not in plain_rows[1]

    seated_plain = plain_rows[2]["frame"]
    assert seated_plain["actor"]["state"]["uec_balance"] == 125000
    assert seated_plain["vehicle"]["state"]["name"] == "AEGS_Avenger_Titan_9876543210123"
    assert seated_plain["weapons"]["weapons"][0]["name"] == "KLWE_LaserRepeater_S3_1122334455667"

    redacted_rows = [json.loads(line) for line in redacted_path.read_text(encoding="utf-8").splitlines()]
    seated_redacted = redacted_rows[2]["frame"]
    assert seated_redacted["actor"]["state"]["uec_balance"] is None
    assert seated_redacted["vehicle"]["state"]["name"] == "AEGS_Avenger_Titan"
    assert seated_redacted["weapons"]["weapons"][0]["name"] == "KLWE_LaserRepeater_S3"
    assert seated_redacted["weapons"]["weapons"][1]["name"] == "BEHR_BallisticGatling_S4"


def test_replay_timing_speed_scaling_and_loop(tmp_path: Path) -> None:
    async def _run() -> None:
        src = MockTelemetrySource("4x_cycle")
        rec_path = tmp_path / "session_4x.jsonl"
        times = iter([100.00, 100.08, 100.16])
        with TelemetryRecorder(rec_path, time_fn=lambda: next(times)) as rec:
            for _ in range(3):
                rec.record_frame(src.next_frame(), patch_mode="4.x", actions_supported=False)

        # 1. Unpaced replay (speed=0.0) stops cleanly after 3 frames and sets 4.x capability
        cap_fast = CapabilityDetector()
        fast_adapter = ReplaySourceAdapter(rec_path, speed=0.0, loop=False)
        await fast_adapter.start(cap_fast)
        assert cap_fast.patch_mode == "4.x"
        assert cap_fast.actions_supported is False
        fast_frames = [f async for f in fast_adapter.frames()]
        assert len(fast_frames) == 3
        st, _ = await fast_adapter.trigger_action("v_lights")
        assert st == "FAILED"
        await fast_adapter.stop()

        # 2. Paced replay (speed=2.0 -> 160ms recording plays in ~80ms)
        paced_adapter = ReplaySourceAdapter(rec_path, speed=2.0, loop=False)
        await paced_adapter.start(CapabilityDetector())
        t0 = time.monotonic()
        paced_frames = [f async for f in paced_adapter.frames()]
        elapsed = time.monotonic() - t0
        assert len(paced_frames) == 3
        assert elapsed >= 0.055  # ~0.08s expected at 2x speed

        # 3. Looping replay repeats until stop()
        loop_adapter = ReplaySourceAdapter(rec_path, speed=0.0, loop=True)
        await loop_adapter.start(CapabilityDetector())
        collected: list[dict[str, Any]] = []
        async for f in loop_adapter.frames():
            collected.append(f)
            if len(collected) >= 7:
                await loop_adapter.stop()
                break
        assert len(collected) == 7

    asyncio.run(_run())


def test_cli_defaults_and_live_mode_wiring(tmp_path: Path) -> None:
    parser = build_arg_parser()
    args = parser.parse_args([])
    cfg = config_from_args(args)

    assert cfg.mock is False
    assert cfg.replay_path is None
    assert cfg.grpc_target == "127.0.0.1:2942"
    assert cfg.spawn_timeout_seconds == 15.0
    assert cfg.expose_uec_balance is True
    assert cfg.strip_entity_ids is True
    assert cfg.replay_speed == 1.0
    assert cfg.replay_loop is False
    assert cfg.redact_pii is False

    # Default (no --mock, no --replay) selects GrpcTelemetrySource
    runner = BridgeRunner(cfg)
    assert isinstance(runner.source, GrpcTelemetrySource)
    assert runner.source.source_mode == "live"
    assert runner.source.target == "127.0.0.1:2942"

    # --record + --replay wiring
    rec_file = tmp_path / "rec.jsonl"
    rec_file.write_text(
        json.dumps(
            {
                "timestamp": "2026-12-13T00:00:00Z",
                "offset_ms": 0,
                "patch_mode": "5.x",
                "actions_supported": True,
                "frame": MockTelemetrySource("5x_cycle").next_frame(),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    args_r = parser.parse_args(
        [
            "--replay",
            str(rec_file),
            "--replay-speed",
            "0",
            "--replay-loop",
            "--record",
            str(tmp_path / "out.jsonl"),
            "--redact-pii",
            "--spawn-timeout",
            "20",
        ]
    )
    cfg_r = config_from_args(args_r)
    assert cfg_r.replay_speed == 0.0
    assert cfg_r.replay_loop is True
    assert cfg_r.redact_pii is True
    assert cfg_r.spawn_timeout_seconds == 20.0
    runner_r = BridgeRunner(cfg_r)
    assert isinstance(runner_r.source, ReplaySourceAdapter)
    if runner_r._recorder is not None:
        runner_r._recorder.close()


def test_bridge_control_mock_mode_hot_switching_over_websocket(
    tmp_path: Path, monkeypatch: Any
) -> None:
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")

    async def _run() -> None:
        # Prepare a 4.x replay file so switching to mock clearly changes source_mode & patch_mode
        src_4x = MockTelemetrySource("4x_cycle")
        replay_file = tmp_path / "replay_4x.jsonl"
        with TelemetryRecorder(replay_file) as rec:
            for i in range(4):
                rec.record_frame(
                    src_4x.next_frame(),
                    patch_mode="4.x",
                    actions_supported=False,
                    now=float(i) * 0.01,
                )

        received: list[dict[str, Any]] = []
        ws_holder: list[Any] = []

        async def handler(ws):
            ws_holder.append(ws)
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

        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            ws_url = f"ws://127.0.0.1:{port}/ws"

            # 1. Start in looping replay mode (4.x), hot-switch to mock (5.x), then restore replay
            cfg = BridgeConfig(
                replay_path=str(replay_file),
                replay_speed=0.0,
                replay_loop=True,
                mock_hz=20.0,
                max_hz=20.0,
                transport="ws",
                ws_url=ws_url,
                record_path=str(tmp_path / "captured.jsonl"),
                redact_pii=True,
            )
            runner = BridgeRunner(cfg)
            run_task = asyncio.create_task(runner.run())

            # Wait for initial replay hello & telemetry
            for _ in range(50):
                if any(m["type"] == "telemetry" for m in received) and ws_holder:
                    break
                await asyncio.sleep(0.02)
            assert any(
                m["type"] == "hello" and m["payload"]["source_mode"] == "replay"
                for m in received
            )

            ws_conn = ws_holder[0]
            # Hot-switch mock_mode: true
            await ws_conn.send(
                json.dumps(
                    build_envelope(
                        "command",
                        {
                            "request_id": "hot-1",
                            "kind": "bridge_control",
                            "action_name": None,
                            "hold_ms": None,
                            "control": {"mock_mode": True},
                            "source_entity": "ingress_ui",
                        },
                        10,
                    )
                )
            )
            for _ in range(60):
                has_mock_hello = any(
                    m["type"] == "hello"
                    and m["payload"]["source_mode"] == "mock"
                    and m["payload"]["patch_mode"] == "5.x"
                    and m["payload"]["actions_supported"] is True
                    for m in received
                )
                has_mock_telem = any(
                    m["type"] == "telemetry" and m["payload"]["source_mode"] == "mock"
                    for m in received
                )
                has_ack = any(
                    m["type"] == "command_ack" and m["payload"]["request_id"] == "hot-1"
                    for m in received
                )
                if has_mock_hello and has_mock_telem and has_ack:
                    break
                await asyncio.sleep(0.02)

            acks = {
                m["payload"]["request_id"]: m["payload"]
                for m in received
                if m["type"] == "command_ack"
            }
            assert acks["hot-1"]["accepted"] is True
            assert acks["hot-1"]["status"] == "OK"
            assert any(
                m["type"] == "hello"
                and m["payload"]["source_mode"] == "mock"
                and m["payload"]["patch_mode"] == "5.x"
                and m["payload"]["actions_supported"] is True
                for m in received
            )
            assert any(
                m["type"] == "telemetry" and m["payload"]["source_mode"] == "mock"
                for m in received
            )

            # Restore primary replay source with mock_mode: false
            prev_len = len(received)
            await ws_conn.send(
                json.dumps(
                    build_envelope(
                        "command",
                        {
                            "request_id": "hot-2",
                            "kind": "bridge_control",
                            "action_name": None,
                            "hold_ms": None,
                            "control": {"mock_mode": False},
                            "source_entity": "ingress_ui",
                        },
                        11,
                    )
                )
            )
            for _ in range(60):
                tail = received[prev_len:]
                if any(
                    m["type"] == "hello" and m["payload"]["source_mode"] == "replay"
                    for m in tail
                ) and any(
                    m["type"] == "command_ack" and m["payload"]["request_id"] == "hot-2"
                    for m in tail
                ):
                    break
                await asyncio.sleep(0.02)

            tail = received[prev_len:]
            assert any(
                m["type"] == "hello" and m["payload"]["source_mode"] == "replay"
                for m in tail
            )
            ack2 = next(
                m["payload"]
                for m in tail
                if m["type"] == "command_ack" and m["payload"]["request_id"] == "hot-2"
            )
            assert ack2["accepted"] is True
            assert ack2["status"] == "OK"

            runner.request_stop()
            await asyncio.wait_for(run_task, timeout=3.0)

        # Verify --record captured frames with PII redacted
        captured_lines = (tmp_path / "captured.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(captured_lines) >= 2

        # 2. Started in --mock: mock_mode=false pauses, mock_mode=true resumes
        runner_mock = BridgeRunner(BridgeConfig(mock=True, mock_hz=20.0, transport="ws"))
        await runner_mock.source.start(runner_mock.capability)
        sent_hellos: list[dict[str, Any]] = []

        class _MockWs:
            is_connected = True

            async def send_hello(self) -> bool:
                sent_hellos.append(runner_mock.build_hello_payload())
                return True

            async def send_status(self, _st: dict[str, Any]) -> bool:
                return True

        runner_mock._ws = _MockWs()  # type: ignore[assignment]
        ack_pause = await runner_mock.handle_command(
            {
                "request_id": "m-pause",
                "kind": "bridge_control",
                "action_name": None,
                "hold_ms": None,
                "control": {"mock_mode": False},
                "source_entity": "ingress_ui",
            }
        )
        assert ack_pause["accepted"] is True
        assert ack_pause["status"] == "OK"
        assert sent_hellos[-1]["game_connected"] is False
        assert sent_hellos[-1]["game_spawned"] is False

        ack_resume = await runner_mock.handle_command(
            {
                "request_id": "m-resume",
                "kind": "bridge_control",
                "action_name": None,
                "hold_ms": None,
                "control": {"mock_mode": True},
                "source_entity": "ingress_ui",
            }
        )
        assert ack_resume["accepted"] is True
        assert ack_resume["status"] == "OK"
        assert sent_hellos[-1]["source_mode"] == "mock"
        assert sent_hellos[-1]["patch_mode"] == "5.x"
        assert sent_hellos[-1]["actions_supported"] is True
        assert sent_hellos[-1]["game_connected"] is True
        assert sent_hellos[-1]["game_spawned"] is True
        await runner_mock.source.stop()

    asyncio.run(_run())


def test_bridge_control_live_to_mock_and_back_validates_against_schema(
    tmp_path: Path, monkeypatch: Any
) -> None:
    import jsonschema
    from sc_bridge.allowlist import resolve_contract_dir

    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")

    schema = json.loads((resolve_contract_dir() / "sc_telemetry_contract.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    )

    async def _run() -> None:
        from types import SimpleNamespace

        mock_4x_frame = MockTelemetrySource("4x_cycle").next_frame()
        live_queue: asyncio.Queue[Any] = asyncio.Queue()

        class _Stub4x:
            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                import grpc

                class _Unimpl(grpc.RpcError):
                    def code(self):
                        return grpc.StatusCode.UNIMPLEMENTED

                    def details(self):
                        return "4.x"

                raise _Unimpl()

            def TelemetryStream(self, _req):
                class _Stream:
                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        return await live_queue.get()

                    def cancel(self):
                        pass

                return _Stream()

        live_src = GrpcTelemetrySource(
            "127.0.0.1:2942",
            reconnect_min=0.01,
            reconnect_max=0.02,
            spawn_timeout_seconds=10.0,
            spawn_check_interval=0.02,
            channel_factory=lambda _t: SimpleNamespace(close=lambda: None),
            stub_factory=lambda _c: _Stub4x(),
        )

        received: list[dict[str, Any]] = []
        ws_holder: list[Any] = []

        async def handler(ws):
            ws_holder.append(ws)
            async for raw in ws:
                msg = json.loads(raw)
                validator.validate(msg)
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

        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            runner = BridgeRunner(
                BridgeConfig(
                    mock=False,
                    mock_hz=20.0,
                    max_hz=20.0,
                    transport="ws",
                    ws_url=f"ws://127.0.0.1:{port}/ws",
                ),
                source=live_src,
            )
            run_task = asyncio.create_task(runner.run())
            await live_queue.put(mock_4x_frame)

            for _ in range(60):
                if any(
                    m["type"] == "telemetry" and m["payload"]["source_mode"] == "live"
                    for m in received
                ) and ws_holder:
                    break
                await asyncio.sleep(0.02)

            assert any(
                m["type"] == "hello"
                and m["payload"]["source_mode"] == "live"
                and m["payload"]["patch_mode"] == "4.x"
                for m in received
            )

            # Switch live -> mock
            ws_conn = ws_holder[0]
            await ws_conn.send(
                json.dumps(
                    build_envelope(
                        "command",
                        {
                            "request_id": "live-to-mock",
                            "kind": "bridge_control",
                            "action_name": None,
                            "hold_ms": None,
                            "control": {"mock_mode": True},
                            "source_entity": "ingress_ui",
                        },
                        2,
                    )
                )
            )
            for _ in range(60):
                if any(
                    m["type"] == "telemetry" and m["payload"]["source_mode"] == "mock"
                    for m in received
                ):
                    break
                await asyncio.sleep(0.02)

            assert any(
                m["type"] == "hello"
                and m["payload"]["source_mode"] == "mock"
                and m["payload"]["patch_mode"] == "5.x"
                and m["payload"]["actions_supported"] is True
                for m in received
            )

            # Switch mock -> live
            prev_len = len(received)
            await live_queue.put(mock_4x_frame)
            await ws_conn.send(
                json.dumps(
                    build_envelope(
                        "command",
                        {
                            "request_id": "mock-to-live",
                            "kind": "bridge_control",
                            "action_name": None,
                            "hold_ms": None,
                            "control": {"mock_mode": False},
                            "source_entity": "ingress_ui",
                        },
                        3,
                    )
                )
            )
            for _ in range(60):
                tail = received[prev_len:]
                if any(
                    m["type"] == "hello" and m["payload"]["source_mode"] == "live"
                    for m in tail
                ) and any(
                    m["type"] == "telemetry" and m["payload"]["source_mode"] == "live"
                    for m in tail
                ):
                    break
                await asyncio.sleep(0.02)

            tail = received[prev_len:]
            assert any(
                m["type"] == "hello" and m["payload"]["source_mode"] == "live"
                for m in tail
            )
            assert any(
                m["type"] == "telemetry" and m["payload"]["source_mode"] == "live"
                for m in tail
            )

            runner.request_stop()
            await asyncio.wait_for(run_task, timeout=3.0)

    asyncio.run(_run())


def test_mock_pause_resume_and_scenario_switching_during_run(monkeypatch: Any) -> None:
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")

    async def _run() -> None:
        runner = BridgeRunner(
            BridgeConfig(
                mock=True,
                mock_scenario="5x_cycle",
                mock_hz=30.0,
                max_hz=30.0,
                transport="ws",
            )
        )
        sent_hellos: list[dict[str, Any]] = []
        sent_statuses: list[dict[str, Any]] = []
        sent_telemetry: list[dict[str, Any]] = []

        class _CaptureWs:
            is_connected = True

            async def start(self) -> None:
                pass

            async def wait_connected(self, timeout: float | None = None) -> bool:
                return True

            async def stop(self) -> None:
                pass

            async def send_hello(self) -> bool:
                sent_hellos.append(runner.build_hello_payload())
                return True

            async def send_status(self, st: dict[str, Any]) -> bool:
                sent_statuses.append(st)
                return True

            async def send_telemetry(self, payload: dict[str, Any]) -> bool:
                sent_telemetry.append(payload)
                return True

        runner._ws = _CaptureWs()  # type: ignore[assignment]
        run_task = asyncio.create_task(runner.run())

        for _ in range(40):
            if sent_telemetry:
                break
            await asyncio.sleep(0.01)
        assert sent_telemetry[0]["patch_mode"] == "5.x"

        # Pause mock streaming
        ack_pause = await runner.handle_command(
            {
                "request_id": "pause-1",
                "kind": "bridge_control",
                "action_name": None,
                "hold_ms": None,
                "control": {"mock_mode": False},
                "source_entity": "ingress_ui",
            }
        )
        assert ack_pause["accepted"] is True
        assert ack_pause["status"] == "OK"
        assert sent_hellos[-1]["game_connected"] is False
        assert sent_hellos[-1]["game_spawned"] is False
        assert sent_statuses[-1]["game_connected"] is False
        assert sent_statuses[-1]["game_spawned"] is False

        count_while_paused = len(sent_telemetry)
        await asyncio.sleep(0.06)
        assert len(sent_telemetry) == count_while_paused

        # Resume with scenario="4x_cycle"
        ack_resume = await runner.handle_command(
            {
                "request_id": "resume-4x",
                "kind": "bridge_control",
                "action_name": None,
                "hold_ms": None,
                "control": {"mock_mode": True, "scenario": "4x_cycle"},
                "source_entity": "ingress_ui",
            }
        )
        assert ack_resume["accepted"] is True
        assert ack_resume["status"] == "OK"
        assert sent_hellos[-1]["source_mode"] == "mock"
        assert sent_hellos[-1]["patch_mode"] == "4.x"
        assert sent_hellos[-1]["game_connected"] is True
        assert sent_hellos[-1]["game_spawned"] is True
        assert sent_statuses[-1]["game_connected"] is True
        assert sent_statuses[-1]["game_spawned"] is True

        for _ in range(40):
            if any(t["patch_mode"] == "4.x" for t in sent_telemetry[count_while_paused:]):
                break
            await asyncio.sleep(0.01)
        assert any(t["patch_mode"] == "4.x" for t in sent_telemetry[count_while_paused:])

        # Invalid scenario rejected cleanly
        ack_bad = await runner.handle_command(
            {
                "request_id": "bad-scen",
                "kind": "bridge_control",
                "action_name": None,
                "hold_ms": None,
                "control": {"mock_mode": True, "scenario": "nonexistent_mode"},
                "source_entity": "ingress_ui",
            }
        )
        assert ack_bad["accepted"] is False
        assert ack_bad["status"] == "FAILED"

        runner.request_stop()
        await asyncio.wait_for(run_task, timeout=2.0)

    asyncio.run(_run())


def test_replay_malformed_jsonl_raises_contextual_value_errors(tmp_path: Path) -> None:
    import pytest

    async def _expect_error(path: Path, expected_substr: str) -> None:
        adapter = ReplaySourceAdapter(path, speed=0.0)
        with pytest.raises(ValueError) as exc_info:
            await adapter.start(CapabilityDetector())
        msg = str(exc_info.value)
        assert str(path) in msg
        assert expected_substr in msg

    async def _run() -> None:
        # 1. Invalid JSON on line 2
        bad_json = tmp_path / "bad_json.jsonl"
        bad_json.write_text(
            json.dumps({"offset_ms": 0, "frame": {}}) + "\n{not-json\n",
            encoding="utf-8",
        )
        await _expect_error(bad_json, ":2:")

        # 2. Non-dict record
        non_obj = tmp_path / "non_obj.jsonl"
        non_obj.write_text("[1, 2, 3]\n", encoding="utf-8")
        await _expect_error(non_obj, ":1:")

        # 3. Missing / non-dict frame
        bad_frame = tmp_path / "bad_frame.jsonl"
        bad_frame.write_text(
            json.dumps({"offset_ms": 0, "frame": "not-a-dict"}) + "\n",
            encoding="utf-8",
        )
        await _expect_error(bad_frame, "'frame'")

        # 4. Bad offset_ms (non-numeric, bool, negative)
        bad_offset = tmp_path / "bad_offset.jsonl"
        bad_offset.write_text(
            json.dumps({"offset_ms": "fast", "frame": {}}) + "\n",
            encoding="utf-8",
        )
        await _expect_error(bad_offset, "offset_ms")

        bool_offset = tmp_path / "bool_offset.jsonl"
        bool_offset.write_text(
            json.dumps({"offset_ms": True, "frame": {}}) + "\n",
            encoding="utf-8",
        )
        await _expect_error(bool_offset, "offset_ms")

        neg_offset = tmp_path / "neg_offset.jsonl"
        neg_offset.write_text(
            json.dumps({"offset_ms": -5, "frame": {}}) + "\n",
            encoding="utf-8",
        )
        await _expect_error(neg_offset, "offset_ms")

    asyncio.run(_run())
