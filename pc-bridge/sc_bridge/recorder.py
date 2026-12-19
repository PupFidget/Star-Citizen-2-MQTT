"""Telemetry JSONL recorder and deterministic replay source for pc-bridge."""

from __future__ import annotations

import asyncio
import copy
import inspect
import json
import logging
import math
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

from .capability import CapabilityDetector
from .normalizer import strip_entity_id
from .ws_transport import utc_iso_now

logger = logging.getLogger(__name__)

CapabilityCallback = Callable[[], Awaitable[None] | None]
StatusCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


async def _maybe_await(cb: Callable[..., Any] | None, *args: Any) -> None:
    if cb is None:
        return
    res = cb(*args)
    if inspect.isawaitable(res):
        await res


def _fallback_to_jsonable(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _fallback_to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_fallback_to_jsonable(v) for v in obj]
    if is_dataclass(obj) and not isinstance(obj, type):
        return _fallback_to_jsonable(asdict(obj))
    if hasattr(obj, "__dict__"):
        return {
            str(k): _fallback_to_jsonable(v)
            for k, v in vars(obj).items()
            if not str(k).startswith("_")
        }
    return str(obj)


def frame_to_dict(frame: Any) -> dict[str, Any]:
    """Convert a raw dict or protobuf TelemetryStreamResponse to a JSON-serializable dict."""
    if isinstance(frame, dict):
        return copy.deepcopy(frame)
    if hasattr(frame, "DESCRIPTOR"):
        from google.protobuf.json_format import MessageToDict

        return MessageToDict(frame, preserving_proto_field_name=True)
    converted = _fallback_to_jsonable(frame)
    if not isinstance(converted, dict):
        raise TypeError(f"Expected frame to convert to dict, got {type(converted).__name__}")
    return converted


def redact_frame_pii(frame: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of `frame` with UEC balance masked and entity IDs stripped."""
    redacted = copy.deepcopy(frame)

    actor = redacted.get("actor")
    if isinstance(actor, dict):
        astate = actor.get("state")
        if isinstance(astate, dict):
            if "uec_balance" in astate:
                astate["uec_balance"] = None
            if "player_name" in astate:
                astate["player_name"] = ""

    vehicle = redacted.get("vehicle")
    if isinstance(vehicle, dict):
        vstate = vehicle.get("state")
        if isinstance(vstate, dict):
            if isinstance(vstate.get("name"), str):
                vstate["name"] = strip_entity_id(vstate["name"])
            if "raw_name" in vstate and vstate["raw_name"] is not None:
                vstate["raw_name"] = None

    weapons = redacted.get("weapons")
    if isinstance(weapons, dict):
        weapon_list = weapons.get("weapons")
        if isinstance(weapon_list, list):
            for weapon in weapon_list:
                if isinstance(weapon, dict):
                    if isinstance(weapon.get("name"), str):
                        weapon["name"] = strip_entity_id(weapon["name"])
                    if "raw_name" in weapon and weapon["raw_name"] is not None:
                        weapon["raw_name"] = None

    return redacted


class TelemetryRecorder:
    """Records raw telemetry frames + session metadata to JSONL."""

    def __init__(
        self,
        path: str | Path,
        *,
        redact_pii: bool = False,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self.path = Path(path)
        self.redact_pii = bool(redact_pii)
        self._time_fn = time_fn or time.monotonic
        self._start_ts: float | None = None
        self._last_actions_sig: tuple[bool, str, str] | None = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("w", encoding="utf-8", buffering=1)
        self.frames_written = 0

    def __enter__(self) -> TelemetryRecorder:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def record_frame(
        self,
        frame: Any,
        *,
        patch_mode: str = "unknown",
        actions_supported: bool = False,
        triggerable_actions: list[dict[str, Any]] | None = None,
        timestamp: str | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Serialize, optionally redact PII, and append one frame record to JSONL."""
        if self._fh.closed:
            raise RuntimeError("Cannot record to closed TelemetryRecorder")

        ts_now = self._time_fn() if now is None else float(now)
        if self._start_ts is None:
            self._start_ts = ts_now
        offset_ms = max(0, int(round((ts_now - self._start_ts) * 1000.0)))

        frame_dict = frame_to_dict(frame)
        if self.redact_pii:
            frame_dict = redact_frame_pii(frame_dict)

        record: dict[str, Any] = {
            "timestamp": timestamp or utc_iso_now(),
            "offset_ms": offset_ms,
            "patch_mode": str(patch_mode or "unknown"),
            "actions_supported": bool(actions_supported),
            "frame": frame_dict,
        }

        actions_sig = (
            bool(actions_supported),
            str(patch_mode or "unknown"),
            json.dumps(triggerable_actions or [], sort_keys=True),
        )
        if triggerable_actions and actions_sig != self._last_actions_sig:
            record["triggerable_actions"] = copy.deepcopy(triggerable_actions)
        self._last_actions_sig = actions_sig

        self._fh.write(json.dumps(record, separators=(",", ":")) + "\n")
        self._fh.flush()
        self.frames_written += 1
        return record

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.flush()
            self._fh.close()


class ReplaySourceAdapter:
    """Replays recorded JSONL telemetry preserving inter-frame timing scaled by replay speed."""

    source_mode = "replay"

    def __init__(
        self,
        path: str | Path,
        *,
        speed: float = 1.0,
        loop: bool = False,
        on_capability_change: CapabilityCallback | None = None,
        on_status: StatusCallback | None = None,
    ) -> None:
        self.path = Path(path)
        self.speed = max(0.0, float(speed))
        self.loop = bool(loop)
        self._on_capability_change = on_capability_change
        self._on_status = on_status

        self._capability: CapabilityDetector | None = None
        self._records: list[dict[str, Any]] = []
        self._running = False
        self._stop_event = asyncio.Event()
        self._connected = False
        self._spawned = False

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

    def _load_records(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            raise FileNotFoundError(f"Replay JSONL file not found: {self.path}")

        records: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid JSON in replay file {self.path}:{line_no}: {exc}"
                    ) from exc
                if not isinstance(item, dict):
                    raise ValueError(
                        f"Invalid JSONL record at {self.path}:{line_no}: expected JSON object"
                    )
                if not isinstance(item.get("frame"), dict):
                    raise ValueError(
                        f"Invalid JSONL record at {self.path}:{line_no}: 'frame' must be a JSON object"
                    )
                raw_offset = item.get("offset_ms", 0.0)
                if isinstance(raw_offset, bool):
                    raise ValueError(
                        f"Invalid offset_ms at {self.path}:{line_no}: expected number, got bool"
                    )
                try:
                    offset_ms = float(raw_offset)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Invalid offset_ms at {self.path}:{line_no}: {raw_offset!r}"
                    ) from exc
                if not math.isfinite(offset_ms) or offset_ms < 0.0:
                    raise ValueError(
                        f"Invalid offset_ms at {self.path}:{line_no}: must be finite and >= 0, got {offset_ms!r}"
                    )
                item["offset_ms"] = offset_ms
                records.append(item)

        if not records:
            raise ValueError(f"Replay JSONL file contains no telemetry frames: {self.path}")
        return records

    def _apply_record_capabilities(self, record: dict[str, Any]) -> bool:
        if self._capability is None:
            return False
        patch_mode = str(record.get("patch_mode") or "unknown")
        actions_supported = bool(record.get("actions_supported", False))
        raw_actions = record.get("triggerable_actions")
        prev_sig = (self._capability.patch_mode, self._capability.actions_supported)
        new_sig = (patch_mode, actions_supported)
        if prev_sig != new_sig or not self._capability.state.probe_completed:
            self._capability.set_mock_capabilities(
                patch_mode=patch_mode,
                actions_supported=actions_supported,
                raw_actions=raw_actions if isinstance(raw_actions, list) else None,
            )
            return True
        return False

    async def start(self, capability: CapabilityDetector) -> None:
        self._capability = capability
        self._records = self._load_records()
        self._running = True
        self._stop_event.clear()
        self._connected = True
        self._spawned = True
        self._apply_record_capabilities(self._records[0])

    async def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        self._connected = False
        self._spawned = False

    async def _sleep_interruptible(self, delay_s: float) -> bool:
        if delay_s <= 0.0:
            await asyncio.sleep(0)
            return self._stop_event.is_set() or not self._running
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=delay_s)
            return True
        except asyncio.TimeoutError:
            return not self._running

    async def frames(self) -> AsyncIterator[Any]:
        if not self._records:
            return

        while self._running and not self._stop_event.is_set():
            prev_offset_ms: float | None = None
            pass_sleep_s = 0.0
            for record in self._records:
                if not self._running or self._stop_event.is_set():
                    return

                curr_offset_ms = float(record.get("offset_ms", 0.0))
                if prev_offset_ms is None:
                    delay_s = 0.0
                else:
                    delta_ms = max(0.0, curr_offset_ms - prev_offset_ms)
                    delay_s = (delta_ms / 1000.0) / self.speed if self.speed > 0.0 else 0.0
                prev_offset_ms = curr_offset_ms

                if delay_s > 0.0:
                    pass_sleep_s += delay_s
                    if await self._sleep_interruptible(delay_s):
                        return
                elif self.speed <= 0.0:
                    if await self._sleep_interruptible(0.0):
                        return

                if self._apply_record_capabilities(record):
                    await _maybe_await(self._on_capability_change)

                yield copy.deepcopy(record["frame"])

            if not self.loop:
                break
            # Prevent tight CPU spin if looping a single-frame or zero-delay recording
            if self.speed > 0.0 and pass_sleep_s <= 0.0:
                if await self._sleep_interruptible(0.01):
                    return

    async def trigger_action(
        self, action_name: str, hold_ms: int | None = None
    ) -> tuple[str, str]:
        return "FAILED", "Game actions are not supported in replay mode"
