"""WebSocket client transport connecting pc-bridge to ha-app."""

from __future__ import annotations

import asyncio
import inspect
import ipaddress
import json
import logging
import random
import ssl
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import websockets
from websockets.exceptions import ConnectionClosed

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "1.1.0"
DEFAULT_MAX_WS_MSG_SIZE = 65536


def is_non_loopback_ws_url(ws_url: str) -> bool:
    """Return True when ws_url uses unencrypted ws:// to a non-loopback host."""
    parsed = urlparse(ws_url.strip())
    if parsed.scheme.lower() != "ws":
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "::1"):
        return False
    try:
        addr = ipaddress.ip_address(host)
        return not addr.is_loopback
    except ValueError:
        return True


def utc_iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_envelope(
    msg_type: str,
    payload: dict[str, Any],
    seq: int,
    timestamp: str | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "type": msg_type,
        "seq": int(seq),
        "timestamp": timestamp or utc_iso_now(),
        "payload": payload,
    }


CommandHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
HelloProvider = Callable[[], dict[str, Any]]
HelloAckCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


class WebSocketTransport:
    """Persistent WebSocket client with Bearer auth, heartbeat, and reconnect backoff."""

    def __init__(
        self,
        ws_url: str,
        *,
        token: str = "",
        ca_cert_path: str | None = None,
        max_size: int = DEFAULT_MAX_WS_MSG_SIZE,
        hello_provider: HelloProvider,
        on_command: CommandHandler | None = None,
        on_hello_ack: HelloAckCallback | None = None,
        ping_interval: float = 10.0,
        dead_timeout: float | None = None,
        reconnect_min: float = 1.0,
        reconnect_max: float = 30.0,
        max_queue_size: int = 128,
    ) -> None:
        self.ws_url = ws_url
        self.token = token
        self.ca_cert_path = ca_cert_path or None
        self.max_size = max(1024, int(max_size))
        self._hello_provider = hello_provider
        self._on_command = on_command
        self._on_hello_ack = on_hello_ack
        self.ping_interval = float(ping_interval)
        self.dead_timeout = (
            float(dead_timeout)
            if dead_timeout is not None
            else max(30.0, self.ping_interval * 3.0)
        )
        self.reconnect_min = max(0.05, float(reconnect_min))
        self.reconnect_max = max(self.reconnect_min, float(reconnect_max))
        self._max_queue_size = max_queue_size

        self._seq = 0
        self._ws: Any = None
        self._connected_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._send_wakeup = asyncio.Event()
        self._control_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=max_queue_size)
        self._telemetry_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=max_queue_size)
        self._runner_task: asyncio.Task[None] | None = None
        self._last_pong_ts: float = 0.0

    @property
    def is_connected(self) -> bool:
        return self._connected_event.is_set() and self._ws is not None

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    async def start(self) -> None:
        if self._runner_task is not None and not self._runner_task.done():
            return
        self._stop_event.clear()
        self._runner_task = asyncio.create_task(self._run_loop(), name="sc-ws-transport")

    async def stop(self) -> None:
        self._stop_event.set()
        self._connected_event.clear()
        self._send_wakeup.set()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._runner_task is not None:
            self._runner_task.cancel()
            try:
                await self._runner_task
            except asyncio.CancelledError:
                pass
            self._runner_task = None

    async def wait_connected(self, timeout: float | None = None) -> bool:
        try:
            await asyncio.wait_for(self._connected_event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    def _enqueue_raw(self, msg_type: str, text: str) -> bool:
        if not self.is_connected:
            return False
        if msg_type == "telemetry":
            if self._telemetry_queue.full():
                try:
                    self._telemetry_queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                self._telemetry_queue.put_nowait(text)
            except asyncio.QueueFull:
                return False
        else:
            try:
                self._control_queue.put_nowait(text)
            except asyncio.QueueFull:
                logger.warning("Control send queue full; dropping %s frame", msg_type)
                return False

        self._send_wakeup.set()
        return True

    async def send_envelope(self, msg_type: str, payload: dict[str, Any]) -> bool:
        env = build_envelope(msg_type, payload, self._next_seq())
        return self._enqueue_raw(msg_type, json.dumps(env, separators=(",", ":")))

    async def send_hello(self) -> bool:
        return await self.send_envelope("hello", self._hello_provider())

    async def send_telemetry(self, payload: dict[str, Any]) -> bool:
        return await self.send_envelope("telemetry", payload)

    async def send_status(self, payload: dict[str, Any]) -> bool:
        return await self.send_envelope("status", payload)

    async def send_config_update(self, payload: dict[str, Any]) -> bool:
        return await self.send_envelope("config_update", payload)

    async def send_command_ack(self, payload: dict[str, Any]) -> bool:
        return await self.send_envelope("command_ack", payload)

    def _build_ssl_context(self) -> ssl.SSLContext | None:
        if not self.ws_url.strip().lower().startswith("wss://"):
            return None
        ctx = ssl.create_default_context(cafile=self.ca_cert_path or None)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        return ctx

    def _connect_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "ping_interval": None,  # Managed explicitly via JSON ping/pong contract envelopes
            "open_timeout": 10.0,
            "close_timeout": 5.0,
            "max_size": self.max_size,
        }
        ssl_ctx = self._build_ssl_context()
        if ssl_ctx is not None:
            kwargs["ssl"] = ssl_ctx
        if self.token:
            headers = {"Authorization": f"Bearer {self.token}"}
            sig = inspect.signature(websockets.connect)
            if "additional_headers" in sig.parameters:
                kwargs["additional_headers"] = headers
            else:
                kwargs["extra_headers"] = headers
        return kwargs

    @staticmethod
    def _drain_queue(q: asyncio.Queue[str]) -> None:
        while not q.empty():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def _run_loop(self) -> None:
        if is_non_loopback_ws_url(self.ws_url):
            logger.warning(
                "Using unencrypted ws:// WebSocket to non-loopback host (%s); "
                "enable wss:// on ha-app if running over an untrusted network.",
                self.ws_url,
            )
        backoff = self.reconnect_min
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(self.ws_url, **self._connect_kwargs()) as ws:
                    self._ws = ws
                    self._drain_queue(self._control_queue)
                    self._drain_queue(self._telemetry_queue)
                    self._send_wakeup.clear()

                    self._connected_event.set()
                    backoff = self.reconnect_min
                    logger.info("Connected WebSocket transport to %s", self.ws_url)

                    # Send initial hello immediately on connect
                    hello_env = build_envelope("hello", self._hello_provider(), self._next_seq())
                    await ws.send(json.dumps(hello_env, separators=(",", ":")))

                    await self._run_session(ws)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("WebSocket transport disconnected/error (%s): %s", self.ws_url, exc)
            finally:
                self._connected_event.clear()
                self._send_wakeup.set()
                self._ws = None

            if self._stop_event.is_set():
                break

            jitter = random.uniform(0.0, min(0.5, backoff * 0.15))
            sleep_for = backoff + jitter
            logger.info("Reconnecting WebSocket in %.2fs", sleep_for)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=sleep_for)
                break
            except asyncio.TimeoutError:
                pass
            backoff = min(self.reconnect_max, backoff * 2.0)

    async def _run_session(self, ws: Any) -> None:
        self._last_pong_ts = asyncio.get_running_loop().time()
        sender_task = asyncio.create_task(self._sender_loop(ws), name="sc-ws-sender")
        receiver_task = asyncio.create_task(self._receiver_loop(ws), name="sc-ws-receiver")
        ping_task = asyncio.create_task(self._ping_loop(ws), name="sc-ws-ping")
        tasks = {sender_task, receiver_task, ping_task}
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                exc = task.exception()
                if exc is not None and not isinstance(exc, ConnectionClosed):
                    raise exc
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()

    async def _sender_loop(self, ws: Any) -> None:
        while not self._stop_event.is_set():
            if not self._control_queue.empty():
                msg = self._control_queue.get_nowait()
                await ws.send(msg)
                continue
            if not self._telemetry_queue.empty():
                msg = self._telemetry_queue.get_nowait()
                await ws.send(msg)
                continue
            self._send_wakeup.clear()
            if not self._control_queue.empty() or not self._telemetry_queue.empty():
                continue
            await self._send_wakeup.wait()

    async def _ping_loop(self, ws: Any) -> None:
        while not self._stop_event.is_set():
            await asyncio.sleep(self.ping_interval)
            if not self.is_connected:
                break
            now = asyncio.get_running_loop().time()
            if self.dead_timeout > 0 and (now - self._last_pong_ts) > self.dead_timeout:
                logger.warning(
                    "WebSocket dead-peer timeout exceeded (%.2fs > %.2fs); closing connection",
                    now - self._last_pong_ts,
                    self.dead_timeout,
                )
                try:
                    await ws.close()
                except Exception:
                    pass
                break
            nonce = uuid.uuid4().hex[:12]
            await self.send_envelope("ping", {"nonce": nonce})

    async def _receiver_loop(self, ws: Any) -> None:
        async for raw in ws:
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("Ignoring malformed JSON frame from server")
                continue

            msg_type = msg.get("type")
            payload = msg.get("payload") or {}

            if msg_type == "hello_ack":
                self._last_pong_ts = asyncio.get_running_loop().time()
                if self._on_hello_ack is not None:
                    res = self._on_hello_ack(payload)
                    if inspect.isawaitable(res):
                        await res
            elif msg_type == "ping":
                nonce = str(payload.get("nonce") or uuid.uuid4().hex[:8])
                await self.send_envelope("pong", {"nonce": nonce})
            elif msg_type == "pong":
                self._last_pong_ts = asyncio.get_running_loop().time()
            elif msg_type == "command":
                await self._handle_command(payload)

    async def _handle_command(self, payload: dict[str, Any]) -> None:
        request_id = str(payload.get("request_id") or uuid.uuid4())
        kind = str(payload.get("kind") or "game_action")
        action_name = payload.get("action_name")

        if self._on_command is None:
            ack = {
                "request_id": request_id,
                "kind": kind,
                "action_name": action_name,
                "accepted": False,
                "status": "FAILED",
                "message": "No command handler registered on pc-bridge",
            }
        else:
            try:
                ack = await self._on_command(payload)
            except Exception as exc:
                logger.exception("Command handler error for request_id=%s", request_id)
                ack = {
                    "request_id": request_id,
                    "kind": kind,
                    "action_name": action_name,
                    "accepted": False,
                    "status": "FAILED",
                    "message": str(exc),
                }

        await self.send_command_ack(ack)
