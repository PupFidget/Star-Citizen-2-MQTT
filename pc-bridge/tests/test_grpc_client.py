"""Unit tests for sc_bridge.grpc_client."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import grpc

from sc_bridge.capability import CapabilityDetector
from sc_bridge.grpc_client import GrpcTelemetrySource
from sc_bridge.mock_source import MockTelemetrySource


class _FakeRpcError(grpc.RpcError):
    def __init__(self, code: grpc.StatusCode, details: str = "") -> None:
        super().__init__()
        self._code = code
        self._details = details

    def code(self) -> grpc.StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


@dataclass
class _ActionItem:
    action_name: str
    category: str
    holdable: bool


@dataclass
class _ListResponse:
    actions: list[_ActionItem]


@dataclass
class _TriggerResponse:
    status: int
    message: str


class _QueueStream:
    """Async stream backed by an asyncio.Queue that never tears down on read waits."""

    def __init__(self, queue: asyncio.Queue[Any]) -> None:
        self._queue = queue
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def __aiter__(self):
        return self

    async def __anext__(self):
        item = await self._queue.get()
        if item is StopAsyncIteration:
            raise StopAsyncIteration
        if isinstance(item, BaseException):
            raise item
        return item


def test_grpc_backoff_progression_and_jitter() -> None:
    src = GrpcTelemetrySource(
        "127.0.0.1:2942",
        reconnect_min=1.0,
        reconnect_max=30.0,
        rng_fn=lambda _lo, hi: hi,  # deterministic max jitter
    )
    assert src.target == "127.0.0.1:2942"
    assert src.spawn_timeout_seconds == 15.0

    b = src.reconnect_min
    sleeps: list[float] = []
    for _ in range(7):
        sleep_for, b = src._compute_backoff(b)
        sleeps.append(sleep_for)

    # Base progression: 1 -> 2 -> 4 -> 8 -> 16 -> 30 -> 30 (plus bounded jitter <= 1.0)
    assert sleeps[0] == 1.2
    assert sleeps[1] == 2.4
    assert sleeps[2] == 4.8
    assert sleeps[3] == 9.0
    assert sleeps[4] == 17.0
    assert sleeps[5] == 31.0
    assert sleeps[6] == 31.0


def test_grpc_reconnect_across_unavailability_and_stream_errors() -> None:
    async def _run() -> None:
        mock = MockTelemetrySource("5x_cycle")
        sample_frame = mock.next_frame()
        statuses: list[dict[str, Any]] = []
        cap_changes = 0
        connect_attempts = 0
        closed_channels = 0

        class _FakeChannel:
            async def close(self) -> None:
                nonlocal closed_channels
                closed_channels += 1

        class _FlakyStub:
            def __init__(self, attempt_num: int) -> None:
                self._attempt = attempt_num

            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                if self._attempt == 1:
                    raise _FakeRpcError(grpc.StatusCode.UNAVAILABLE, "server starting")
                if self._attempt == 2:
                    raise _FakeRpcError(grpc.StatusCode.DEADLINE_EXCEEDED, "probe timeout")
                return _ListResponse(
                    actions=[_ActionItem("v_lights", "lights_controller", False)]
                )

            def TelemetryStream(self, _req):
                q: asyncio.Queue[Any] = asyncio.Queue()
                if self._attempt == 1:
                    q.put_nowait(_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "connection refused"))
                elif self._attempt == 2:
                    q.put_nowait(_FakeRpcError(grpc.StatusCode.DEADLINE_EXCEEDED, "deadline"))
                elif self._attempt == 3:
                    q.put_nowait(sample_frame)
                    q.put_nowait(_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "game restarted"))
                else:
                    q.put_nowait(sample_frame)
                    q.put_nowait(sample_frame)
                return _QueueStream(q)

        def channel_factory(_target: str):
            return _FakeChannel()

        def stub_factory(_channel: Any):
            nonlocal connect_attempts
            connect_attempts += 1
            return _FlakyStub(connect_attempts)

        async def on_cap() -> None:
            nonlocal cap_changes
            cap_changes += 1

        src = GrpcTelemetrySource(
            "127.0.0.1:2942",
            reconnect_min=0.01,
            reconnect_max=0.04,
            on_status=lambda st: statuses.append(st),
            on_capability_change=on_cap,
            channel_factory=channel_factory,
            stub_factory=stub_factory,
            rng_fn=lambda lo, hi: (lo + hi) / 2.0,
        )
        cap = CapabilityDetector()
        await src.start(cap)

        received: list[Any] = []
        async for frame in src.frames():
            received.append(frame)
            if len(received) >= 3:
                await src.stop()
                break

        assert connect_attempts == 4
        assert len(received) == 3
        assert closed_channels >= 4
        assert cap_changes >= 2

        disconnect_statuses = [s for s in statuses if s["game_connected"] is False]
        assert len(disconnect_statuses) >= 3
        assert disconnect_statuses[0]["reconnect_attempt"] == 1
        assert disconnect_statuses[0]["error_code"] == "UNAVAILABLE"
        assert disconnect_statuses[1]["reconnect_attempt"] == 2
        assert disconnect_statuses[1]["error_code"] == "DEADLINE_EXCEEDED"
        # After successful frame on attempt 3, reconnect_attempt resets to 1 on next drop
        assert disconnect_statuses[2]["reconnect_attempt"] == 1

    asyncio.run(_run())


def test_grpc_spawn_guard_emits_not_spawned_without_tearing_down_stream() -> None:
    async def _run() -> None:
        mock = MockTelemetrySource("5x_cycle")
        f1 = mock.next_frame()
        f2 = mock.next_frame()

        stream_queue: asyncio.Queue[Any] = asyncio.Queue()
        created_streams: list[_QueueStream] = []
        statuses: list[dict[str, Any]] = []
        now = 100.0

        def fake_time() -> float:
            return now

        class _Stub:
            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                return _ListResponse(
                    actions=[_ActionItem("v_lights", "lights_controller", False)]
                )

            def TelemetryStream(self, _req):
                stream = _QueueStream(stream_queue)
                created_streams.append(stream)
                return stream

        src = GrpcTelemetrySource(
            "127.0.0.1:2942",
            spawn_timeout_seconds=15.0,
            spawn_check_interval=0.01,
            on_status=lambda st: statuses.append(st),
            channel_factory=lambda _t: SimpleNamespace(close=lambda: None),
            stub_factory=lambda _c: _Stub(),
            time_fn=fake_time,
        )
        cap = CapabilityDetector()
        await src.start(cap)

        received: list[Any] = []

        async def consume() -> None:
            async for frame in src.frames():
                received.append(frame)
                if len(received) >= 2:
                    await src.stop()
                    break

        task = asyncio.create_task(consume())

        # Wait briefly with 0 frames (< 15s virtual clock) -> no NOT_SPAWNED yet
        await asyncio.sleep(0.03)
        assert len(created_streams) == 1
        assert src.game_connected is True
        assert src.game_spawned is False
        assert not any(s.get("error_code") == "NOT_SPAWNED" for s in statuses)

        # Advance virtual clock past >15s with 0 frames -> NOT_SPAWNED emitted, stream NOT torn down
        now = 115.5
        await asyncio.sleep(0.04)
        assert len(created_streams) == 1
        assert created_streams[0].cancelled is False
        assert src.game_connected is True
        assert src.game_spawned is False
        assert any(
            s["game_connected"] is True
            and s["game_spawned"] is False
            and s.get("error_code") == "NOT_SPAWNED"
            for s in statuses
        )

        # Push first frame on the SAME stream -> resumes game_spawned=True
        await stream_queue.put(f1)
        await asyncio.sleep(0.03)
        assert len(received) == 1
        assert src.game_connected is True
        assert src.game_spawned is True
        assert any(s["game_connected"] is True and s["game_spawned"] is True for s in statuses)

        # Mid-stream silence > 15s (e.g., returned to menu) -> transitions back to game_spawned=False
        now = 132.0
        await asyncio.sleep(0.04)
        assert len(created_streams) == 1
        assert created_streams[0].cancelled is False
        assert src.game_connected is True
        assert src.game_spawned is False

        # Second frame arrives -> resumes game_spawned=True and finishes cleanly
        await stream_queue.put(f2)
        await asyncio.wait_for(task, timeout=2.0)
        assert len(received) == 2
        assert len(created_streams) == 1

    asyncio.run(_run())


def test_grpc_capability_detection_4x_vs_5x_and_action_allowlist_enforcement() -> None:
    async def _run() -> None:
        mock = MockTelemetrySource("5x_cycle")
        sample_frame = mock.next_frame()

        # 1. 5.x server: ListTriggerableActions populates annotated actions & TriggerGameAction enforces allowlist BEFORE RPC
        trigger_calls: list[tuple[str, int | None]] = []

        class _Stub5x:
            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                return _ListResponse(
                    actions=[
                        _ActionItem("v_lights", "lights_controller", False),
                        _ActionItem("v_invoke_ping", "spaceship_radar", True),
                        _ActionItem("v_self_destruct", "spaceship_general", False),
                        _ActionItem("v_fire_weapon_group_1", "spaceship_movement", False),
                    ]
                )

            def TelemetryStream(self, _req):
                q: asyncio.Queue[Any] = asyncio.Queue()
                q.put_nowait(sample_frame)
                return _QueueStream(q)

            async def TriggerGameAction(self, req, timeout: float = 2.0):
                if hasattr(req, "HasField"):
                    hold = req.hold_ms if req.HasField("hold_ms") else None
                else:
                    hold = getattr(req, "hold_ms", None)
                trigger_calls.append((req.action_name, hold))
                if req.action_name == "v_invoke_ping" and hold == 777:
                    return _TriggerResponse(status=4, message="Rate limited")
                return _TriggerResponse(status=1, message="Action triggered")

        src5 = GrpcTelemetrySource(
            "127.0.0.1:2942",
            channel_factory=lambda _t: SimpleNamespace(close=lambda: None),
            stub_factory=lambda _c: _Stub5x(),
        )
        cap5 = CapabilityDetector()
        await src5.start(cap5)

        # Before connection, allowlist still rejects disconnected and denylisted with 0 RPCs
        st_disc, _ = await src5.trigger_action("v_lights")
        assert st_disc == "GAME_DISCONNECTED"
        st_deny_disc, _ = await src5.trigger_action("v_self_destruct")
        assert st_deny_disc == "REJECTED_BLOCKED"
        assert trigger_calls == []

        async def run_one_frame() -> None:
            async for _frame in src5.frames():
                # While connected in 5.x session:
                assert cap5.patch_mode == "5.x"
                assert cap5.actions_supported is True
                by_name = {a["action_name"]: a for a in cap5.triggerable_actions}
                assert by_name["v_lights"]["allowlisted"] is True
                assert by_name["v_self_destruct"]["allowlisted"] is False
                assert "REJECTED_BLOCKED" in by_name["v_self_destruct"]["blocked_reason"]
                assert by_name["v_fire_weapon_group_1"]["allowlisted"] is False

                # Blocked / non-allowlisted / invalid hold_ms NEVER invoke RPC
                for bad_action, bad_hold, expected_status in (
                    ("v_self_destruct", None, "REJECTED_BLOCKED"),
                    ("eject", None, "REJECTED_BLOCKED"),
                    ("seat_eject", None, "REJECTED_BLOCKED"),
                    ("v_fire_weapon_group_1", None, "REJECTED_NOT_ALLOWLISTED"),
                    ("v_unknown_action", None, "REJECTED_NOT_ALLOWLISTED"),
                    ("v_lights", 500, "HOLD_NOT_ALLOWED"),
                    ("v_invoke_ping", 49, "HOLD_NOT_ALLOWED"),
                    ("v_invoke_ping", 5001, "HOLD_NOT_ALLOWED"),
                ):
                    s, _ = await src5.trigger_action(bad_action, bad_hold)
                    assert s == expected_status
                assert trigger_calls == []

                # Valid actions DO invoke TriggerGameAction RPC
                s1, m1 = await src5.trigger_action("v_lights")
                assert (s1, m1) == ("OK", "Action triggered")
                s2, _ = await src5.trigger_action("v_invoke_ping")
                assert s2 == "OK"
                s3, _ = await src5.trigger_action("v_invoke_ping", 777)
                assert s3 == "RATE_LIMITED"
                assert trigger_calls == [
                    ("v_lights", None),
                    ("v_invoke_ping", 500),
                    ("v_invoke_ping", 777),
                ]
                await src5.stop()
                break

        await run_one_frame()

        # 2. 4.x server: ListTriggerableActions raises UNIMPLEMENTED -> read-only mode
        stub4_trigger_calls: list[Any] = []

        class _Stub4x:
            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                raise _FakeRpcError(grpc.StatusCode.UNIMPLEMENTED, "4.x read-only")

            def TelemetryStream(self, _req):
                q: asyncio.Queue[Any] = asyncio.Queue()
                q.put_nowait(MockTelemetrySource("4x_cycle").next_frame())
                return _QueueStream(q)

            async def TriggerGameAction(self, req, timeout: float = 2.0):
                stub4_trigger_calls.append(req)
                return _TriggerResponse(status=1, message="unexpected")

        src4 = GrpcTelemetrySource(
            "127.0.0.1:2942",
            channel_factory=lambda _t: SimpleNamespace(close=lambda: None),
            stub_factory=lambda _c: _Stub4x(),
        )
        cap4 = CapabilityDetector()
        await src4.start(cap4)
        async for _frame in src4.frames():
            assert cap4.patch_mode == "4.x"
            assert cap4.actions_supported is False
            assert cap4.triggerable_actions == []
            s4, _ = await src4.trigger_action("v_lights")
            assert s4 == "UNSUPPORTED_PATCH_MODE"
            assert stub4_trigger_calls == []
            await src4.stop()
            break

    asyncio.run(_run())


def test_grpc_rapid_stop_start_with_slow_channel_close_does_not_reopen_old_stream() -> None:
    async def _run() -> None:
        mock = MockTelemetrySource("5x_cycle")
        sample_frame = mock.next_frame()
        opened_channels: list[int] = []
        stream_queues: list[asyncio.Queue[Any]] = []
        close_started = asyncio.Event()

        class _SlowCloseChannel:
            def __init__(self, idx: int) -> None:
                self.idx = idx
                self.closed = False

            async def close(self) -> None:
                if self.idx == 1:
                    close_started.set()
                    await asyncio.sleep(0.06)
                self.closed = True

        class _Stub:
            def __init__(self, channel: _SlowCloseChannel) -> None:
                self._channel = channel

            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                return _ListResponse(
                    actions=[_ActionItem("v_lights", "lights_controller", False)]
                )

            def TelemetryStream(self, _req):
                q: asyncio.Queue[Any] = asyncio.Queue()
                stream_queues.append(q)
                if self._channel.idx == 1:
                    # Old stream errors shortly after close begins so old frames() would try to reconnect if stale
                    q.put_nowait(sample_frame)
                else:
                    q.put_nowait(sample_frame)
                return _QueueStream(q)

        def channel_factory(_target: str) -> _SlowCloseChannel:
            idx = len(opened_channels) + 1
            opened_channels.append(idx)
            return _SlowCloseChannel(idx)

        src = GrpcTelemetrySource(
            "127.0.0.1:2942",
            reconnect_min=0.01,
            reconnect_max=0.02,
            spawn_check_interval=0.01,
            channel_factory=channel_factory,
            stub_factory=lambda ch: _Stub(ch),
        )
        cap = CapabilityDetector()
        await src.start(cap)

        gen1_frames: list[Any] = []

        async def consume_gen1() -> None:
            async for frame in src.frames():
                gen1_frames.append(frame)

        t1 = asyncio.create_task(consume_gen1())
        for _ in range(40):
            if gen1_frames:
                break
            await asyncio.sleep(0.005)
        assert len(gen1_frames) == 1

        # Trigger rapid stop (slow close) + immediate restart (gen 2)
        stop_task = asyncio.create_task(src.stop())
        await close_started.wait()
        await src.start(cap)

        gen2_frames: list[Any] = []

        async def consume_gen2() -> None:
            async for frame in src.frames():
                gen2_frames.append(frame)
                await src.stop()
                break

        t2 = asyncio.create_task(consume_gen2())
        await asyncio.wait_for(asyncio.gather(stop_task, t1, t2), timeout=3.0)

        # Exactly 2 channels opened (gen 1 and gen 2); gen 1 never reopened a 3rd channel
        assert opened_channels == [1, 2]
        assert len(gen2_frames) == 1

    asyncio.run(_run())


def test_grpc_cancelled_next_task_leaves_no_unretrieved_exception() -> None:
    async def _run() -> None:
        loop = asyncio.get_running_loop()
        loop_errors: list[dict[str, Any]] = []
        orig_handler = loop.get_exception_handler()

        def _capture_handler(_loop, context: dict[str, Any]) -> None:
            loop_errors.append(context)

        loop.set_exception_handler(_capture_handler)
        try:
            q: asyncio.Queue[Any] = asyncio.Queue()

            class _Stub:
                async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                    return _ListResponse(actions=[])

                def TelemetryStream(self, _req):
                    return _QueueStream(q)

            src = GrpcTelemetrySource(
                "127.0.0.1:2942",
                spawn_check_interval=0.05,
                channel_factory=lambda _t: SimpleNamespace(close=lambda: None),
                stub_factory=lambda _c: _Stub(),
            )
            await src.start(CapabilityDetector())

            async def consume() -> None:
                async for _ in src.frames():
                    pass

            task = asyncio.create_task(consume())
            await asyncio.sleep(0.02)

            # Put an exception into the stream queue AND immediately stop in the same event-loop turn
            q.put_nowait(_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "simultaneous stop"))
            await src.stop()
            await asyncio.wait_for(task, timeout=2.0)

            # Force GC / loop turn to flush any pending "Task exception was never retrieved" warnings
            await asyncio.sleep(0.01)
            assert loop_errors == []
        finally:
            loop.set_exception_handler(orig_handler)

    asyncio.run(_run())


def test_grpc_probe_deadline_exceeded_still_triggers_not_spawned_spawn_guard() -> None:
    async def _run() -> None:
        mock = MockTelemetrySource("5x_cycle")
        sample_frame = mock.next_frame()
        stream_queue: asyncio.Queue[Any] = asyncio.Queue()
        statuses: list[dict[str, Any]] = []
        now = 200.0

        class _TimeoutProbeStub:
            async def ListTriggerableActions(self, _req, timeout: float = 2.0):
                raise _FakeRpcError(grpc.StatusCode.DEADLINE_EXCEEDED, "probe timed out")

            def TelemetryStream(self, _req):
                return _QueueStream(stream_queue)

        src = GrpcTelemetrySource(
            "127.0.0.1:2942",
            spawn_timeout_seconds=15.0,
            spawn_check_interval=0.01,
            on_status=lambda st: statuses.append(st),
            channel_factory=lambda _t: SimpleNamespace(close=lambda: None),
            stub_factory=lambda _c: _TimeoutProbeStub(),
            time_fn=lambda: now,
        )
        await src.start(CapabilityDetector())

        received: list[Any] = []

        async def consume() -> None:
            async for frame in src.frames():
                received.append(frame)
                await src.stop()
                break

        task = asyncio.create_task(consume())
        # First check tick confirms stream is open even though probe timed out
        await asyncio.sleep(0.03)
        assert src.game_connected is True
        assert src.game_spawned is False

        # Advance virtual clock >15s with 0 frames -> NOT_SPAWNED emitted
        now = 216.0
        await asyncio.sleep(0.03)
        assert any(
            s["game_connected"] is True
            and s["game_spawned"] is False
            and s.get("error_code") == "NOT_SPAWNED"
            for s in statuses
        )

        # Frame arrives -> game_spawned resumes True
        await stream_queue.put(sample_frame)
        await asyncio.wait_for(task, timeout=2.0)
        assert len(received) == 1
        assert any(s["game_connected"] is True and s["game_spawned"] is True for s in statuses)

    asyncio.run(_run())
