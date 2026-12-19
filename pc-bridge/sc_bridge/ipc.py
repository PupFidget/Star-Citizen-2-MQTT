"""Managed stdin/stdout JSON-lines IPC controller for the Windows 11 desktop app."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
import traceback
from typing import Any, TextIO

from . import PATCH_MODE, SDK_VERSION, __version__
from .cli import BridgeConfig, BridgeRunner
from .privacy import RedactingLogFilter

MAX_IPC_LINE_BYTES = 65536


class _JsonStdoutLogHandler(logging.Handler):
    """Forwards scrubbed log records as JSON lines to stdout."""

    def __init__(self, emit_fn: Any, redactor: RedactingLogFilter) -> None:
        super().__init__()
        self._emit_fn = emit_fn
        self._redactor = redactor
        self.addFilter(redactor)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info:
                tb = "".join(traceback.format_exception(*record.exc_info)).rstrip()
                msg = f"{msg}\n{tb}" if msg else tb
            elif record.exc_text:
                msg = f"{msg}\n{record.exc_text}" if msg else record.exc_text
            msg = self._redactor.scrub(msg)
            self._emit_fn(
                {
                    "event": "log",
                    "level": record.levelname,
                    "logger": record.name,
                    "message": msg,
                }
            )
        except Exception:
            pass


def _config_from_dict(data: dict[str, Any]) -> BridgeConfig:
    return BridgeConfig(
        mock=bool(data.get("mock", False)),
        mock_hz=float(data.get("mock_hz", 10.0)),
        mock_scenario=str(data.get("mock_scenario", "flight_cycle")),
        transport=str(data.get("transport", "ws")),
        ws_url=str(data.get("ws_url", "ws://127.0.0.1:8765/ws")),
        ws_token=str(data.get("ws_token", "")),
        ws_ca_cert=data.get("ws_ca_cert") or None,
        ws_reconnect_min=float(data.get("ws_reconnect_min", 1.0)),
        ws_reconnect_max=float(data.get("ws_reconnect_max", 30.0)),
        ping_interval=float(data.get("ping_interval", 10.0)),
        max_hz=float(data.get("max_hz", 5.0)),
        expose_uec_balance=bool(data.get("expose_uec_balance", True)),
        expose_player_name=bool(data.get("expose_player_name", False)),
        strip_entity_ids=bool(data.get("strip_entity_ids", True)),
        gravity_deadband=float(data.get("gravity_deadband", 0.0005)),
        mqtt_host=str(data.get("mqtt_host", "127.0.0.1")),
        mqtt_port=int(data.get("mqtt_port", 1883)),
        mqtt_user=str(data.get("mqtt_user", "")),
        mqtt_password=str(data.get("mqtt_password", "")),
        mqtt_ssl=bool(data.get("mqtt_ssl", False)),
        grpc_target=str(data.get("grpc_target", "127.0.0.1:2942")),
        telemetry_passphrase=str(data.get("telemetry_passphrase", "")),
        spawn_timeout_seconds=float(data.get("spawn_timeout_seconds", 15.0)),
        record_path=data.get("record_path") or None,
        replay_path=data.get("replay_path") or None,
        replay_speed=float(data.get("replay_speed", 1.0)),
        replay_loop=bool(data.get("replay_loop", False)),
        redact_pii=bool(data.get("redact_pii", False)),
        disabled_sensors=list(data.get("disabled_sensors") or []),
        disabled_controls=list(data.get("disabled_controls") or []),
        command_rate_limit_per_sec=int(data.get("command_rate_limit_per_sec", 5)),
        scrub_lan_ips=bool(data.get("scrub_lan_ips", False)),
        log_level=str(data.get("log_level", "INFO")).upper(),
    )


class IpcWorkerController:
    """Reads JSONL commands from stdin and manages a BridgeRunner lifecycle cleanly."""

    def __init__(
        self,
        stdin_stream: TextIO | None = None,
        stdout_stream: TextIO | None = None,
        *,
        status_interval: float = 0.5,
    ) -> None:
        self._stdin = stdin_stream or sys.stdin
        self._stdout = stdout_stream or sys.stdout
        self._status_interval = max(0.05, float(status_interval))
        self._write_lock = threading.Lock()
        self._redactor = RedactingLogFilter()
        self._runner: BridgeRunner | None = None
        self._runner_task: asyncio.Task[None] | None = None
        self._last_error: str | None = None
        self._stop_event = asyncio.Event()

    def emit_event(self, event: dict[str, Any]) -> None:
        line = json.dumps(event, separators=(",", ":"))
        with self._write_lock:
            self._stdout.write(line + "\n")
            self._stdout.flush()

    def _current_status_event(self) -> dict[str, Any]:
        running = self._runner_task is not None and not self._runner_task.done()
        if self._runner is not None:
            snap = self._runner.get_status_snapshot()
        else:
            snap = {
                "game_connected": False,
                "game_spawned": False,
                "patch_mode": PATCH_MODE,
                "sdk_version": SDK_VERSION,
                "connection_state": "disconnected",
                "auth_error": None,
                "actions_supported": False,
                "source_mode": "live",
                "ws_connected": False,
                "mqtt_connected": False,
                "frame_rate_hz": 0.0,
                "ws_tls_warning": False,
                "entity_filters": {"disabled_sensors": [], "disabled_controls": []},
            }
        return {
            "event": "status",
            "running": running,
            "error": self._last_error,
            **snap,
        }

    async def _stop_runner(self) -> None:
        if self._runner is not None:
            self._runner.request_stop()
        if self._runner_task is not None:
            try:
                await asyncio.wait_for(self._runner_task, timeout=5.0)
            except asyncio.TimeoutError:
                self._runner_task.cancel()
                await asyncio.gather(self._runner_task, return_exceptions=True)
            except Exception:
                pass
        self._runner_task = None
        self._runner = None

    async def _start_runner(self, cfg_dict: dict[str, Any]) -> None:
        await self._stop_runner()
        self._last_error = None
        cfg = _config_from_dict(cfg_dict)
        self._redactor.update_secrets([cfg.ws_token, cfg.mqtt_password, cfg.telemetry_passphrase])
        self._redactor.update_scrub_lan_ips(cfg.scrub_lan_ips)
        logging.getLogger().setLevel(getattr(logging, cfg.log_level, logging.INFO))
        self._runner = BridgeRunner(cfg)

        async def _run_wrapped() -> None:
            assert self._runner is not None
            try:
                await self._runner.run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_error = self._redactor.scrub(str(exc))
                self.emit_event(
                    {
                        "event": "log",
                        "level": "ERROR",
                        "logger": "sc_bridge.ipc",
                        "message": f"Bridge runner exited with error: {self._last_error}",
                    }
                )

        self._runner_task = asyncio.create_task(_run_wrapped(), name="sc-bridge-ipc-runner")

    async def handle_command_dict(self, cmd_obj: dict[str, Any]) -> bool:
        """Process one JSON command dict. Returns False when controller should exit."""
        cmd = str(cmd_obj.get("cmd") or "").strip().lower()
        if cmd == "start":
            cfg = cmd_obj.get("config")
            if not isinstance(cfg, dict):
                self.emit_event({"event": "error", "message": "start requires 'config' object"})
                return True
            await self._start_runner(cfg)
            self.emit_event(self._current_status_event())
            return True

        if cmd == "update_config":
            cfg = cmd_obj.get("config")
            if not isinstance(cfg, dict):
                self.emit_event({"event": "error", "message": "update_config requires 'config' object"})
                return True
            if self._runner is None or self._runner_task is None or self._runner_task.done():
                self.emit_event(self._current_status_event())
                return True

            cur = self._runner.config
            needs_restart = any(
                [
                    str(cfg.get("transport", cur.transport)) != cur.transport,
                    str(cfg.get("ws_url", cur.ws_url)) != cur.ws_url,
                    str(cfg.get("ws_token", cur.ws_token)) != cur.ws_token,
                    (cfg.get("ws_ca_cert") or None) != cur.ws_ca_cert,
                    bool(cfg.get("mock", cur.mock)) != cur.mock,
                    str(cfg.get("mock_scenario", cur.mock_scenario)) != cur.mock_scenario,
                    str(cfg.get("grpc_target", cur.grpc_target)) != cur.grpc_target,
                    str(cfg.get("telemetry_passphrase", cur.telemetry_passphrase)) != cur.telemetry_passphrase,
                    str(cfg.get("mqtt_host", cur.mqtt_host)) != cur.mqtt_host,
                    int(cfg.get("mqtt_port", cur.mqtt_port)) != cur.mqtt_port,
                    str(cfg.get("mqtt_user", cur.mqtt_user)) != cur.mqtt_user,
                    str(cfg.get("mqtt_password", cur.mqtt_password)) != cur.mqtt_password,
                    bool(cfg.get("mqtt_ssl", cur.mqtt_ssl)) != cur.mqtt_ssl,
                    (cfg.get("record_path") or None) != cur.record_path,
                    (cfg.get("replay_path") or None) != cur.replay_path,
                ]
            )
            if needs_restart:
                await self._start_runner(cfg)
            else:
                scrub_lan = bool(cfg.get("scrub_lan_ips", cur.scrub_lan_ips))
                self._redactor.update_scrub_lan_ips(scrub_lan)
                cur.scrub_lan_ips = scrub_lan
                await self._runner.update_runtime_config(
                    max_hz=cfg.get("max_hz"),
                    expose_uec_balance=cfg.get("expose_uec_balance"),
                    expose_player_name=cfg.get("expose_player_name"),
                    strip_entity_ids=cfg.get("strip_entity_ids"),
                    disabled_sensors=cfg.get("disabled_sensors"),
                    disabled_controls=cfg.get("disabled_controls"),
                )
            self.emit_event(self._current_status_event())
            return True

        if cmd == "stop_bridge":
            await self._stop_runner()
            self.emit_event(self._current_status_event())
            return True

        if cmd == "ping":
            self.emit_event({"event": "pong", "version": __version__})
            self.emit_event(self._current_status_event())
            return True

        if cmd in ("stop", "shutdown", "exit"):
            await self._stop_runner()
            self._stop_event.set()
            return False

        self.emit_event({"event": "error", "message": f"Unknown IPC command: {cmd!r}"})
        return True

    async def run(self, *, attach_log_handler: bool = True) -> int:
        root_logger = logging.getLogger()
        handler: _JsonStdoutLogHandler | None = None
        if attach_log_handler:
            handler = _JsonStdoutLogHandler(self.emit_event, self._redactor)
            root_logger.addHandler(handler)

        self.emit_event({"event": "ready", "version": __version__})

        loop = asyncio.get_running_loop()
        cmd_queue: asyncio.Queue[str | None] = asyncio.Queue()

        def _stdin_reader() -> None:
            try:
                while True:
                    line = self._stdin.readline()
                    if not line:
                        break
                    loop.call_soon_threadsafe(cmd_queue.put_nowait, line)
            finally:
                loop.call_soon_threadsafe(cmd_queue.put_nowait, None)

        reader_thread = threading.Thread(target=_stdin_reader, name="sc-ipc-stdin", daemon=True)
        reader_thread.start()

        async def _status_loop() -> None:
            while not self._stop_event.is_set():
                await asyncio.sleep(self._status_interval)
                if not self._stop_event.is_set():
                    self.emit_event(self._current_status_event())

        status_task = asyncio.create_task(_status_loop(), name="sc-ipc-status")
        try:
            while not self._stop_event.is_set():
                raw_line = await cmd_queue.get()
                if raw_line is None:
                    break
                if len(raw_line.encode("utf-8", errors="ignore")) > MAX_IPC_LINE_BYTES:
                    self.emit_event({"event": "error", "message": "IPC command exceeded 64 KB limit"})
                    continue
                stripped = raw_line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    self.emit_event({"event": "error", "message": f"Invalid IPC JSON: {exc}"})
                    continue
                if not isinstance(obj, dict):
                    self.emit_event({"event": "error", "message": "IPC command must be a JSON object"})
                    continue
                should_continue = await self.handle_command_dict(obj)
                if not should_continue:
                    break
        finally:
            self._stop_event.set()
            status_task.cancel()
            await asyncio.gather(status_task, return_exceptions=True)
            await self._stop_runner()
            if handler is not None:
                root_logger.removeHandler(handler)
        return 0


def run_ipc_stdio() -> int:
    controller = IpcWorkerController()
    try:
        return asyncio.run(controller.run(attach_log_handler=True))
    except KeyboardInterrupt:
        return 0
