"""Async gRPC client for Star Citizen local telemetry API (sc.game.telemetry.v1)."""

from __future__ import annotations

import asyncio
import inspect
import logging
import random
import time
from types import SimpleNamespace
from typing import Any, AsyncIterator, Awaitable, Callable

import grpc

from .allowlist import ActionAllowlist
from .capability import CapabilityDetector

logger = logging.getLogger(__name__)

StatusCallback = Callable[[dict[str, Any]], Awaitable[None] | None]
CapabilityCallback = Callable[[], Awaitable[None] | None]

_ACTION_STATUS_INT_MAP = {
    0: "FAILED",
    1: "OK",
    2: "UNKNOWN_ACTION",
    3: "MAP_INACTIVE",
    4: "RATE_LIMITED",
    5: "FAILED",
    6: "HOLD_NOT_ALLOWED",
    7: "FILTERED",
}


def _normalize_action_status(raw_status: Any) -> str:
    if isinstance(raw_status, int) and not isinstance(raw_status, bool):
        return _ACTION_STATUS_INT_MAP.get(raw_status, "FAILED")
    text = str(raw_status or "").strip()
    if text.startswith("TRIGGER_GAME_ACTION_STATUS_"):
        text = text[len("TRIGGER_GAME_ACTION_STATUS_") :]
    if text in {
        "OK",
        "UNKNOWN_ACTION",
        "MAP_INACTIVE",
        "RATE_LIMITED",
        "FAILED",
        "HOLD_NOT_ALLOWED",
        "FILTERED",
    }:
        return text
    return "FAILED"


async def _maybe_await(cb: Callable[..., Any] | None, *args: Any) -> None:
    if cb is None:
        return
    res = cb(*args)
    if inspect.isawaitable(res):
        await res


class GrpcTelemetrySource:
    """Live gRPC telemetry source with exponential backoff, spawn guard, and safe action RPCs."""

    source_mode = "live"

    def __init__(
        self,
        target: str = "127.0.0.1:2942",
        *,
        allowlist: ActionAllowlist | None = None,
        reconnect_min: float = 1.0,
        reconnect_max: float = 30.0,
        spawn_timeout_seconds: float = 15.0,
        probe_timeout_seconds: float = 2.0,
        action_timeout_seconds: float = 2.0,
        spawn_check_interval: float | None = None,
        on_status: StatusCallback | None = None,
        on_capability_change: CapabilityCallback | None = None,
        channel_factory: Callable[[str], Any] | None = None,
        stub_factory: Callable[[Any], Any] | None = None,
        pb2_module: Any | None = None,
        pb2_grpc_module: Any | None = None,
        time_fn: Callable[[], float] | None = None,
        rng_fn: Callable[[float, float], float] | None = None,
    ) -> None:
        self.target = str(target)
        self._allowlist = allowlist or ActionAllowlist()
        self.reconnect_min = max(0.01, float(reconnect_min))
        self.reconnect_max = max(self.reconnect_min, float(reconnect_max))
        self.spawn_timeout_seconds = max(0.01, float(spawn_timeout_seconds))
        self.probe_timeout_seconds = max(0.05, float(probe_timeout_seconds))
        self.action_timeout_seconds = max(0.05, float(action_timeout_seconds))
        self._spawn_check_interval = (
            float(spawn_check_interval)
            if spawn_check_interval is not None
            else min(1.0, max(0.01, self.spawn_timeout_seconds / 4.0))
        )

        self._on_status = on_status
        self._on_capability_change = on_capability_change
        self._channel_factory = channel_factory
        self._stub_factory = stub_factory
        self._pb2_override = pb2_module
        self._pb2_grpc_override = pb2_grpc_module
        self._time_fn = time_fn or time.monotonic
        self._rng_fn = rng_fn or random.uniform

        self._capability: CapabilityDetector | None = None
        self._running = False
        self._run_generation = 0
        self._stop_event = asyncio.Event()
        self._connected = False
        self._spawned = False
        self._channel: Any = None
        self._stub: Any = None
        self._active_stream: Any = None

    def _is_stale(self, my_gen: int) -> bool:
        return (
            my_gen != self._run_generation
            or not self._running
            or self._stop_event.is_set()
        )

    @property
    def game_connected(self) -> bool:
        return self._connected

    @property
    def game_spawned(self) -> bool:
        return self._spawned

    def set_callbacks(
        self,
        *,
        on_status: StatusCallback | None = None,
        on_capability_change: CapabilityCallback | None = None,
    ) -> None:
        if on_status is not None:
            self._on_status = on_status
        if on_capability_change is not None:
            self._on_capability_change = on_capability_change

    def _resolve_pb2(self) -> Any | None:
        if self._pb2_override is not None:
            return self._pb2_override
        try:
            from . import proto_gen

            return proto_gen.sc_telemetry_v1_pb2
        except Exception:
            if self._stub_factory is not None:
                return None
            raise

    def _resolve_pb2_grpc(self) -> Any | None:
        if self._pb2_grpc_override is not None:
            return self._pb2_grpc_override
        from . import proto_gen

        if proto_gen.sc_telemetry_v1_pb2_grpc is None:
            raise RuntimeError(
                "Protobuf gRPC stubs are not generated; run pc-bridge/scripts/generate_proto.py"
            )
        return proto_gen.sc_telemetry_v1_pb2_grpc

    def _make_request(self, pb2: Any | None, cls_name: str, **kwargs: Any) -> Any:
        if pb2 is not None and hasattr(pb2, cls_name):
            return getattr(pb2, cls_name)(**kwargs)
        return SimpleNamespace(**kwargs)

    def _build_status_payload(
        self,
        *,
        reconnect_attempt: int = 0,
        next_retry_seconds: float | None = None,
        error_code: str | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        cap = self._capability
        return {
            "game_connected": self._connected,
            "game_spawned": self._spawned,
            "patch_mode": cap.patch_mode if cap is not None else "unknown",
            "actions_supported": cap.actions_supported if cap is not None else False,
            "reconnect_attempt": int(reconnect_attempt),
            "next_retry_seconds": next_retry_seconds,
            "error_code": error_code,
            "message": message,
        }

    async def _emit_status(
        self,
        *,
        reconnect_attempt: int = 0,
        next_retry_seconds: float | None = None,
        error_code: str | None = None,
        message: str | None = None,
    ) -> None:
        await _maybe_await(
            self._on_status,
            self._build_status_payload(
                reconnect_attempt=reconnect_attempt,
                next_retry_seconds=next_retry_seconds,
                error_code=error_code,
                message=message,
            ),
        )

    async def _close_resources(self, channel: Any, stream: Any) -> None:
        if stream is not None:
            cancel_fn = getattr(stream, "cancel", None)
            if callable(cancel_fn):
                try:
                    cancel_fn()
                except Exception:
                    pass

        if channel is not None:
            close_fn = getattr(channel, "close", None)
            if callable(close_fn):
                try:
                    res = close_fn()
                    if inspect.isawaitable(res):
                        await res
                except Exception:
                    pass

    async def _close_channel(self) -> None:
        stream = self._active_stream
        self._active_stream = None
        channel = self._channel
        self._channel = None
        self._stub = None
        await self._close_resources(channel, stream)

    async def start(self, capability: CapabilityDetector) -> None:
        self._run_generation += 1
        self._capability = capability
        self._running = True
        self._stop_event.clear()
        self._connected = False
        self._spawned = False

    async def stop(self) -> None:
        self._run_generation += 1
        self._running = False
        self._stop_event.set()
        self._connected = False
        self._spawned = False
        await self._close_channel()

    async def _probe_capabilities(self, stub: Any, pb2: Any | None) -> None:
        if self._capability is None:
            return
        req_factory = lambda: self._make_request(pb2, "ListTriggerableActionsRequest")
        if hasattr(stub, "ListTriggerableActions"):
            # Support both async (grpc.aio) and sync mock stubs cleanly
            try:
                sig_call = stub.ListTriggerableActions
                req = req_factory()
                maybe_awaitable = sig_call(req, timeout=self.probe_timeout_seconds)
                if inspect.isawaitable(maybe_awaitable):
                    resp = await maybe_awaitable
                else:
                    resp = maybe_awaitable
            except grpc.RpcError as exc:
                self._capability._handle_rpc_error(exc)
            except Exception as exc:
                self._capability.state.actions_supported = False
                self._capability.state.triggerable_actions = []
                self._capability.state.probe_completed = True
                self._capability.state.probe_error = str(exc)
            else:
                self._capability._apply_list_response(resp)

    async def _sleep_backoff(self, sleep_for: float) -> bool:
        """Sleep for `sleep_for` seconds unless stopped early. Returns True if stopped."""
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=sleep_for)
            return True
        except asyncio.TimeoutError:
            return False

    def _compute_backoff(self, current_backoff: float) -> tuple[float, float]:
        base = min(self.reconnect_max, max(self.reconnect_min, current_backoff))
        jitter = max(0.0, float(self._rng_fn(0.0, min(1.0, base * 0.2))))
        sleep_for = round(base + jitter, 3)
        next_backoff = min(self.reconnect_max, base * 2.0)
        return sleep_for, next_backoff

    async def frames(self) -> AsyncIterator[Any]:
        """Connect to Star Citizen gRPC TelemetryStream with reconnect backoff and spawn guard."""
        my_gen = self._run_generation
        backoff = self.reconnect_min
        attempt = 0

        while not self._is_stale(my_gen):
            pb2: Any | None = None
            stream_error_code: str | None = None
            stream_error_msg: str | None = None
            local_channel: Any = None
            local_stub: Any = None
            local_stream: Any = None

            try:
                pb2 = self._resolve_pb2()
                if self._channel_factory is not None:
                    local_channel = self._channel_factory(self.target)
                elif self._stub_factory is None:
                    local_channel = grpc.aio.insecure_channel(self.target)

                if self._stub_factory is not None:
                    local_stub = self._stub_factory(local_channel)
                else:
                    pb2_grpc = self._resolve_pb2_grpc()
                    local_stub = pb2_grpc.GameTelemetryServiceStub(local_channel)

                if self._is_stale(my_gen):
                    break

                self._channel = local_channel
                self._stub = local_stub

                # Probe ListTriggerableActions (4.x UNIMPLEMENTED vs 5.x OK)
                if self._capability is not None:
                    self._capability.reset()
                await self._probe_capabilities(local_stub, pb2)
                if self._is_stale(my_gen):
                    break

                probe_err = (
                    self._capability.state.probe_error
                    if self._capability is not None
                    else None
                )
                probe_succeeded = (
                    self._capability is not None
                    and self._capability.state.probe_completed
                    and probe_err is None
                )

                stream_req = self._make_request(pb2, "TelemetryStreamRequest")
                local_stream = local_stub.TelemetryStream(stream_req)
                if self._is_stale(my_gen):
                    break
                self._active_stream = local_stream
                stream_iter = local_stream.__aiter__()

                if not probe_succeeded and hasattr(local_stream, "wait_for_connection"):
                    await local_stream.wait_for_connection()
                    if self._is_stale(my_gen):
                        break

                if probe_succeeded or hasattr(local_stream, "wait_for_connection"):
                    self._connected = True
                    self._spawned = False
                    backoff = self.reconnect_min
                    attempt = 0
                    await _maybe_await(self._on_capability_change)
                    if self._is_stale(my_gen):
                        break
                    await self._emit_status(
                        reconnect_attempt=0,
                        next_retry_seconds=None,
                        error_code=None,
                        message=f"Connected to Star Citizen gRPC ({self.target})",
                    )
                    if self._is_stale(my_gen):
                        break

                last_frame_ts = self._time_fn()
                spawn_guard_emitted = False

                next_task: asyncio.Task[Any] | None = None
                stop_task = asyncio.create_task(self._stop_event.wait())
                try:
                    while not self._is_stale(my_gen):
                        if next_task is None:
                            next_task = asyncio.create_task(stream_iter.__anext__())

                        done, _ = await asyncio.wait(
                            {next_task, stop_task},
                            timeout=self._spawn_check_interval,
                            return_when=asyncio.FIRST_COMPLETED,
                        )

                        if stop_task in done or self._is_stale(my_gen):
                            if next_task in done and not next_task.cancelled():
                                try:
                                    _ = next_task.exception()
                                except BaseException:
                                    pass
                            break

                        if next_task not in done:
                            # Stream is still open and awaiting frames; do NOT cancel next_task
                            if not self._connected:
                                self._connected = True
                                self._spawned = False
                                backoff = self.reconnect_min
                                attempt = 0
                                await _maybe_await(self._on_capability_change)
                                if self._is_stale(my_gen):
                                    break
                                await self._emit_status(
                                    reconnect_attempt=0,
                                    next_retry_seconds=None,
                                    error_code=None,
                                    message=f"Connected to Star Citizen gRPC ({self.target})",
                                )
                                if self._is_stale(my_gen):
                                    break

                            elapsed = self._time_fn() - last_frame_ts
                            if self._connected and elapsed > self.spawn_timeout_seconds:
                                if self._spawned or not spawn_guard_emitted:
                                    self._spawned = False
                                    spawn_guard_emitted = True
                                    logger.info(
                                        "No telemetry frames for %.1fs (>%.1fs); marking game_spawned=false",
                                        elapsed,
                                        self.spawn_timeout_seconds,
                                    )
                                    await self._emit_status(
                                        reconnect_attempt=0,
                                        next_retry_seconds=None,
                                        error_code="NOT_SPAWNED",
                                        message="Connected to Star Citizen gRPC; waiting for spawn frames",
                                    )
                                    if self._is_stale(my_gen):
                                        break
                            continue

                        try:
                            frame = next_task.result()
                        except StopAsyncIteration:
                            stream_error_code = "STREAM_ENDED"
                            stream_error_msg = "Star Citizen telemetry stream ended"
                            break
                        finally:
                            next_task = None

                        if self._is_stale(my_gen):
                            break

                        last_frame_ts = self._time_fn()
                        spawn_guard_emitted = False
                        backoff = self.reconnect_min
                        attempt = 0

                        was_connected = self._connected
                        was_spawned = self._spawned
                        self._connected = True
                        self._spawned = True

                        if not was_connected:
                            await _maybe_await(self._on_capability_change)
                            if self._is_stale(my_gen):
                                break
                        if not was_connected or not was_spawned:
                            await self._emit_status(
                                reconnect_attempt=0,
                                next_retry_seconds=None,
                                error_code=None,
                                message="Receiving telemetry frames from Star Citizen",
                            )
                            if self._is_stale(my_gen):
                                break

                        yield frame
                finally:
                    if next_task is not None:
                        if not next_task.done():
                            next_task.cancel()
                            await asyncio.gather(next_task, return_exceptions=True)
                        elif not next_task.cancelled():
                            try:
                                _ = next_task.exception()
                            except BaseException:
                                pass
                    if not stop_task.done():
                        stop_task.cancel()
                        await asyncio.gather(stop_task, return_exceptions=True)

            except asyncio.CancelledError:
                raise
            except grpc.RpcError as exc:
                code = exc.code() if hasattr(exc, "code") else None
                details = exc.details() if hasattr(exc, "details") else str(exc)
                stream_error_code = getattr(code, "name", None) or str(code or "RPC_ERROR")
                stream_error_msg = f"gRPC stream error ({stream_error_code}): {details}"
                logger.warning("%s", stream_error_msg)
            except Exception as exc:
                stream_error_code = "STREAM_ERROR"
                stream_error_msg = f"gRPC client error: {exc}"
                logger.warning("%s", stream_error_msg)
            finally:
                was_conn = self._connected and my_gen == self._run_generation
                if my_gen == self._run_generation:
                    self._connected = False
                    self._spawned = False
                    if self._active_stream is local_stream:
                        self._active_stream = None
                    if self._channel is local_channel:
                        self._channel = None
                        self._stub = None
                await self._close_resources(local_channel, local_stream)
                if was_conn and not self._is_stale(my_gen):
                    await _maybe_await(self._on_capability_change)

            if self._is_stale(my_gen):
                break

            attempt += 1
            sleep_for, backoff = self._compute_backoff(backoff)
            logger.info(
                "Reconnecting gRPC (%s) attempt=%d in %.2fs",
                self.target,
                attempt,
                sleep_for,
            )
            await self._emit_status(
                reconnect_attempt=attempt,
                next_retry_seconds=sleep_for,
                error_code=stream_error_code or "UNAVAILABLE",
                message=stream_error_msg or "Waiting for Star Citizen gRPC server",
            )
            if self._is_stale(my_gen):
                break
            if await self._sleep_backoff(sleep_for) or self._is_stale(my_gen):
                break

    async def trigger_action(
        self, action_name: str, hold_ms: int | None = None
    ) -> tuple[str, str]:
        """Validate action against ActionAllowlist BEFORE any RPC, then invoke TriggerGameAction."""
        cap = self._capability
        runtime_actions = (
            [item["action_name"] for item in cap.triggerable_actions]
            if cap is not None and cap.triggerable_actions
            else None
        )
        decision = self._allowlist.validate_action(
            action_name,
            hold_ms,
            game_connected=self.game_connected,
            patch_mode=cap.patch_mode if cap is not None else "unknown",
            actions_supported=cap.actions_supported if cap is not None else False,
            runtime_actions=runtime_actions,
        )
        if not decision.accepted:
            return decision.status, decision.message

        if self._stub is None:
            return "GAME_DISCONNECTED", "Star Citizen gRPC stub is not connected"

        pb2 = self._resolve_pb2()
        req_kwargs: dict[str, Any] = {"action_name": decision.action_name}
        if decision.hold_ms is not None:
            req_kwargs["hold_ms"] = decision.hold_ms
        req = self._make_request(pb2, "TriggerGameActionRequest", **req_kwargs)

        try:
            call = self._stub.TriggerGameAction(req, timeout=self.action_timeout_seconds)
            resp = await call if inspect.isawaitable(call) else call
        except grpc.RpcError as exc:
            code = exc.code() if hasattr(exc, "code") else None
            details = exc.details() if hasattr(exc, "details") else str(exc)
            if code == grpc.StatusCode.UNIMPLEMENTED:
                return "UNSUPPORTED_PATCH_MODE", f"TriggerGameAction unimplemented: {details}"
            if code == grpc.StatusCode.UNAVAILABLE:
                return "GAME_DISCONNECTED", f"Star Citizen gRPC unavailable: {details}"
            return "FAILED", f"TriggerGameAction failed ({code}): {details}"

        raw_status = getattr(resp, "status", 0)
        status_str = _normalize_action_status(raw_status)
        msg = str(getattr(resp, "message", "") or status_str)
        return status_str, msg
