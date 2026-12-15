"""Authenticated WebSocket server receiving pc-bridge telemetry and dispatching commands."""

from __future__ import annotations

import asyncio
import hmac
import inspect
import ipaddress
import json
import logging
import ssl
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from aiohttp import WSMsgType, web

from .config import AppConfig

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "1.1.0"

Callback = Callable[..., Any | Awaitable[Any]]


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO-8601 with trailing Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def is_loopback_remote(remote: str | None) -> bool:
    """Return True if remote IP string represents a loopback address."""
    if not remote:
        return False
    if remote.lower() == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(remote)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            return addr.ipv4_mapped.is_loopback
        return addr.is_loopback
    except ValueError:
        return False


def verify_bearer_auth(
    auth_header: str | None,
    remote: str | None,
    ws_token: str,
    allow_insecure_no_token: bool = False,
) -> tuple[bool, str]:
    """Verify HTTP Upgrade Bearer authorization according to contract rules."""
    if ws_token:
        if not auth_header:
            return False, "Missing Authorization header"
        parts = auth_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return False, "Invalid Authorization scheme"
        if not hmac.compare_digest(parts[1], ws_token):
            return False, "Invalid bearer token"
        return True, "OK"

    if allow_insecure_no_token:
        return True, "OK (insecure no-token mode)"

    if is_loopback_remote(remote):
        return True, "OK (loopback without token)"

    return False, "Unauthorized: ws_token is not configured for non-loopback access"


async def _maybe_await(cb: Callback | None, *args: Any) -> Any:
    if cb is None:
        return None
    result = cb(*args)
    if inspect.isawaitable(result):
        return await result
    return result


class _AuthRateLimiter:
    """Tracks per-IP failed auth attempts and enforces exponential backoff."""

    def __init__(
        self,
        *,
        max_failures: int = 3,
        max_backoff_seconds: float = 60.0,
        max_tracked_ips: int = 1024,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_failures = max_failures
        self._max_backoff = max_backoff_seconds
        self._max_tracked = max_tracked_ips
        self._time_fn = time_fn
        self._state: OrderedDict[str, tuple[int, float]] = OrderedDict()

    def check_blocked(self, remote: str | None) -> float | None:
        key = (remote or "unknown").strip() or "unknown"
        entry = self._state.get(key)
        if entry is None:
            return None
        failures, blocked_until = entry
        now = self._time_fn()
        if blocked_until > now:
            self._state.move_to_end(key)
            return max(0.0, blocked_until - now)
        return None

    def record_failure(self, remote: str | None) -> float | None:
        key = (remote or "unknown").strip() or "unknown"
        now = self._time_fn()
        failures, _ = self._state.get(key, (0, 0.0))
        failures += 1
        blocked_for: float | None = None
        blocked_until = 0.0
        if failures >= self._max_failures:
            exponent = failures - self._max_failures
            blocked_for = min(self._max_backoff, float(2**exponent))
            blocked_until = now + blocked_for
        self._state[key] = (failures, blocked_until)
        self._state.move_to_end(key)
        while len(self._state) > self._max_tracked:
            self._state.popitem(last=False)
        return blocked_for

    def record_success(self, remote: str | None) -> None:
        key = (remote or "unknown").strip() or "unknown"
        self._state.pop(key, None)


class TelemetryWsServer:
    """aiohttp WebSocket server for pc-bridge connections."""

    def __init__(
        self,
        config: AppConfig,
        *,
        on_hello: Callback | None = None,
        on_telemetry: Callback | None = None,
        on_status: Callback | None = None,
        on_config_update: Callback | None = None,
        on_command_ack: Callback | None = None,
        on_disconnect: Callback | None = None,
        mqtt_connected_fn: Callable[[], bool] | None = None,
        mock_mode_requested_fn: Callable[[], bool] | None = None,
    ) -> None:
        self._config = config
        self._on_hello = on_hello
        self._on_telemetry = on_telemetry
        self._on_status = on_status
        self._on_config_update = on_config_update
        self._on_command_ack = on_command_ack
        self._on_disconnect = on_disconnect
        self._mqtt_connected_fn = mqtt_connected_fn or (lambda: False)
        self._mock_mode_requested_fn = mock_mode_requested_fn or (lambda: False)

        self._app = web.Application(client_max_size=config.ws_max_msg_size)
        self._app.router.add_get("/ws", self._handle_ws)
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

        self._active_ws: web.WebSocketResponse | None = None
        self._active_lock = asyncio.Lock()
        self._open_connections: int = 0
        self._auth_limiter = _AuthRateLimiter()
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._last_rx: float = 0.0
        self._seq_out: int = 0
        self._send_lock = asyncio.Lock()
        self._last_hello: dict[str, Any] | None = None

    @property
    def app(self) -> web.Application:
        """Expose aiohttp Application (useful for TestServer)."""
        return self._app

    @property
    def is_connected(self) -> bool:
        """Return True if an authenticated bridge WebSocket is currently active."""
        return self._active_ws is not None and not self._active_ws.closed

    @property
    def bound_port(self) -> int | None:
        """Return actual bound TCP port once started."""
        if self._site is None or not getattr(self._site, "_server", None):
            return None
        sockets = self._site._server.sockets
        if not sockets:
            return None
        return int(sockets[0].getsockname()[1])

    def _next_seq(self) -> int:
        self._seq_out += 1
        return self._seq_out

    def make_envelope(self, msg_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Wrap payload in standard schema_version 1.0.0 WebSocket envelope."""
        return {
            "schema_version": SCHEMA_VERSION,
            "type": msg_type,
            "seq": self._next_seq(),
            "timestamp": utc_now_iso(),
            "payload": payload,
        }

    async def start(self) -> None:
        """Start the WebSocket HTTP server."""
        if not self._config.ws_token:
            if self._config.allow_insecure_no_token:
                logger.warning(
                    "ws_token is empty and allow_insecure_no_token=True; "
                    "unauthenticated WebSocket connections are permitted (test mode only)"
                )
            else:
                logger.error(
                    "ws_token is empty; refusing non-loopback WebSocket connections "
                    "until ws_token is configured"
                )

        ssl_context: ssl.SSLContext | None = None
        if self._config.ws_ssl:
            cert_path = Path(self._config.ws_certfile)
            key_path = Path(self._config.ws_keyfile)
            if not self._config.ws_certfile or not cert_path.is_file():
                raise FileNotFoundError(f"ws_ssl enabled but ws_certfile not found: {self._config.ws_certfile!r}")
            if not self._config.ws_keyfile or not key_path.is_file():
                raise FileNotFoundError(f"ws_ssl enabled but ws_keyfile not found: {self._config.ws_keyfile!r}")
            ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
            ssl_context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))

        self._runner = web.AppRunner(self._app, access_log=None)
        await self._runner.setup()
        self._site = web.TCPSite(
            self._runner,
            self._config.ws_host,
            self._config.ws_port,
            ssl_context=ssl_context,
        )
        await self._site.start()
        scheme = "wss" if self._config.ws_ssl else "ws"
        logger.info(
            "WebSocket server listening on %s://%s:%s/ws",
            scheme,
            self._config.ws_host,
            self.bound_port or self._config.ws_port,
        )

    async def stop(self) -> None:
        """Stop the WebSocket server and close any active client."""
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None

        ws = self._active_ws
        self._active_ws = None
        if ws is not None and not ws.closed:
            try:
                await asyncio.wait_for(ws.close(code=1001, message=b"Server shutdown"), timeout=1.0)
            except Exception:
                pass

        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            self._site = None

    async def _send_envelope(self, ws: web.WebSocketResponse, msg_type: str, payload: dict[str, Any]) -> bool:
        if ws.closed:
            return False
        envelope = self.make_envelope(msg_type, payload)
        async with self._send_lock:
            if ws.closed:
                return False
            try:
                await ws.send_json(envelope)
                return True
            except Exception as exc:
                logger.warning("Failed sending WS %s message: %s", msg_type, exc)
                return False

    async def send_command(self, command_payload: dict[str, Any]) -> bool:
        """Send a command payload to the active pc-bridge client."""
        ws = self._active_ws
        if ws is None or ws.closed:
            return False
        return await self._send_envelope(ws, "command", command_payload)

    async def _disconnect_active(self, ws: web.WebSocketResponse, reason: str) -> None:
        should_notify = False
        async with self._active_lock:
            if self._active_ws is ws:
                self._active_ws = None
                if self._heartbeat_task is not None and self._heartbeat_task is not asyncio.current_task():
                    self._heartbeat_task.cancel()
                self._heartbeat_task = None
                should_notify = True
        if should_notify:
            logger.info("Bridge WebSocket disconnected (%s)", reason)
            await _maybe_await(self._on_disconnect, reason)

    async def _heartbeat_loop(self, ws: web.WebSocketResponse, transport: Any) -> None:
        ping_interval = self._config.ws_ping_interval
        dead_timeout = self._config.ws_dead_timeout
        sleep_step = max(0.02, min(ping_interval / 2.0, dead_timeout / 4.0, 1.0))
        last_ping = time.monotonic()

        try:
            while self._active_ws is ws and not ws.closed:
                await asyncio.sleep(sleep_step)
                if self._active_ws is not ws or ws.closed:
                    break
                now = time.monotonic()
                if now - self._last_rx >= dead_timeout:
                    logger.warning("Bridge WebSocket dead timeout exceeded (%.1fs)", dead_timeout)
                    await self._disconnect_active(ws, "dead_timeout")
                    try:
                        await asyncio.wait_for(ws.close(code=1001, message=b"Heartbeat timeout"), timeout=0.5)
                    except Exception:
                        pass
                    if transport is not None:
                        try:
                            transport.close()
                        except Exception:
                            pass
                    break

                if now - last_ping >= ping_interval:
                    last_ping = now
                    nonce = uuid.uuid4().hex[:12]
                    await self._send_envelope(ws, "ping", {"nonce": nonce})
        except asyncio.CancelledError:
            return

    async def _handle_ws(self, request: web.Request) -> web.StreamResponse:
        retry_after = self._auth_limiter.check_blocked(request.remote)
        if retry_after is not None:
            retry_secs = max(1, int(retry_after + 0.99))
            logger.warning("Rate-limited WebSocket auth attempt from %s (retry in %ss)", request.remote, retry_secs)
            return web.Response(
                status=429,
                text="Too many failed authentication attempts",
                headers={"Retry-After": str(retry_secs)},
            )

        auth_ok, reason = verify_bearer_auth(
            request.headers.get("Authorization"),
            request.remote,
            self._config.ws_token,
            self._config.allow_insecure_no_token,
        )
        if not auth_ok:
            blocked_for = self._auth_limiter.record_failure(request.remote)
            logger.warning("Rejected unauthorized WebSocket upgrade from %s: %s", request.remote, reason)
            if blocked_for is not None:
                retry_secs = max(1, int(blocked_for + 0.99))
                return web.Response(
                    status=429,
                    text="Too many failed authentication attempts",
                    headers={"Retry-After": str(retry_secs)},
                )
            return web.Response(status=401, text=reason)

        self._auth_limiter.record_success(request.remote)

        async with self._active_lock:
            if self._open_connections >= self._config.ws_max_connections:
                logger.warning(
                    "Rejecting WebSocket from %s: max concurrent connections (%d) reached",
                    request.remote,
                    self._config.ws_max_connections,
                )
                return web.Response(status=503, text="Too many concurrent WebSocket connections")
            self._open_connections += 1

        try:
            ws = web.WebSocketResponse(
                heartbeat=None,
                autoping=True,
                max_msg_size=self._config.ws_max_msg_size,
            )
            await ws.prepare(request)

            old_ws: web.WebSocketResponse | None = None
            old_task: asyncio.Task[None] | None = None
            async with self._active_lock:
                old_ws = self._active_ws
                old_task = self._heartbeat_task
                self._active_ws = ws
                self._last_rx = time.monotonic()
                self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(ws, request.transport))

            if old_task is not None:
                old_task.cancel()
            if old_ws is not None and not old_ws.closed:
                logger.info("Closing previous bridge WebSocket due to replacement connection")
                try:
                    await asyncio.wait_for(
                        old_ws.close(code=1000, message=b"Replaced by new bridge connection"),
                        timeout=1.0,
                    )
                except Exception:
                    pass

            logger.info("Authenticated bridge WebSocket connected from %s", request.remote)

            try:
                async for msg in ws:
                    self._last_rx = time.monotonic()
                    if msg.type == WSMsgType.TEXT:
                        try:
                            await self._dispatch_text_message(ws, msg.data)
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:
                            logger.exception("Error processing WebSocket text frame: %s", exc)
                    elif msg.type == WSMsgType.ERROR:
                        logger.warning("Bridge WebSocket error: %s", ws.exception())
                        break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Bridge WebSocket receive loop exception: %s", exc)
            finally:
                await self._disconnect_active(ws, "closed")

            return ws
        finally:
            async with self._active_lock:
                self._open_connections = max(0, self._open_connections - 1)

    async def _dispatch_text_message(self, ws: web.WebSocketResponse, raw_text: str) -> None:
        try:
            envelope = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            logger.warning("Ignoring malformed JSON frame from bridge: %s", exc)
            return

        if not isinstance(envelope, dict):
            return

        msg_type = envelope.get("type")
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            payload = {}

        if msg_type == "hello":
            self._last_hello = payload
            await _maybe_await(self._on_hello, payload)
            ack = {
                "accepted": True,
                "app_version": self._config.app_version,
                "mqtt_connected": bool(self._mqtt_connected_fn()),
                "mock_mode_requested": bool(self._mock_mode_requested_fn()),
                "server_time": utc_now_iso(),
            }
            await self._send_envelope(ws, "hello_ack", ack)
        elif msg_type == "telemetry":
            await _maybe_await(self._on_telemetry, payload)
        elif msg_type == "status":
            await _maybe_await(self._on_status, payload)
        elif msg_type == "config_update":
            await _maybe_await(self._on_config_update, payload)
        elif msg_type == "command_ack":
            await _maybe_await(self._on_command_ack, payload)
        elif msg_type == "ping":
            nonce = str(payload.get("nonce") or "ping")
            await self._send_envelope(ws, "pong", {"nonce": nonce})
        elif msg_type == "pong":
            # last_rx already updated above
            pass
        else:
            logger.debug("Ignoring unknown WS message type: %r", msg_type)
