"""Safety allowlist, hard denylist, and hold_ms validation for 5.0 actions."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

_DEFAULT_DENYLIST_PATTERNS = (r"(?:^|_)(self_destruct|eject|attack[0-9]*|fire_weapon)(?:_|$)",)
MQTT_SEGMENT_RE = re.compile(r"^[a-z0-9_]+$")


def validate_mqtt_segment(segment: str, label: str = "segment") -> str:
    """Validate an MQTT topic segment or entity ID against ^[a-z0-9_]+$."""
    if not isinstance(segment, str) or not MQTT_SEGMENT_RE.fullmatch(segment):
        raise ValueError(f"Invalid MQTT {label} {segment!r}: must match ^[a-z0-9_]+$")
    return segment


def validate_topic_prefix(prefix: str, label: str = "topic_prefix") -> str:
    """Validate all segments of a slash-delimited MQTT topic prefix."""
    cleaned = str(prefix).strip("/")
    if not cleaned:
        raise ValueError(f"Invalid MQTT {label}: cannot be empty")
    for seg in cleaned.split("/"):
        validate_mqtt_segment(seg, label=label)
    return cleaned


class ActionRateLimiter:
    """Per-entity sliding-window rate limiter to block runaway HA automation loops."""

    def __init__(
        self,
        *,
        max_calls: int = 5,
        window_seconds: float = 1.0,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_calls = max(1, int(max_calls))
        self.window_seconds = max(0.05, float(window_seconds))
        self._time_fn = time_fn
        self._history: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, action_name: str) -> bool:
        now = self._time_fn()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._history.setdefault(action_name, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_calls:
                return False
            dq.append(now)
            return True


def resolve_contract_dir(explicit_dir: Path | None = None) -> Path:
    """Locate shared/contract directory across repo, env, or container layouts."""
    candidates: list[Path] = []
    if explicit_dir is not None:
        candidates.append(Path(explicit_dir))
    env_dir = os.environ.get("SC_CONTRACT_DIR")
    if env_dir:
        candidates.append(Path(env_dir))

    # PyInstaller frozen bundle layouts (--onedir / _internal / _MEIPASS)
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "shared" / "contract")
            candidates.append(Path(meipass) / "contract")
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "shared" / "contract")
        candidates.append(exe_dir / "contract")
        candidates.append(exe_dir.parent / "contract")
        candidates.append(exe_dir / "_internal" / "shared" / "contract")

    module_path = Path(__file__).resolve()
    # Repo layout: pc-bridge/sc_bridge/allowlist.py -> parents[2]/shared/contract
    if len(module_path.parents) >= 3:
        candidates.append(module_path.parents[2] / "shared" / "contract")
    # Package root sibling layout
    if len(module_path.parents) >= 2:
        candidates.append(module_path.parents[1] / "shared" / "contract")
    candidates.append(Path.cwd() / "shared" / "contract")
    candidates.append(Path("/app/shared/contract"))

    for candidate in candidates:
        if (candidate / "actions_allowlist.json").is_file():
            return candidate

    searched = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Unable to locate actions_allowlist.json in any candidate path: {searched}"
    )


@dataclass(frozen=True, slots=True)
class AllowlistEntry:
    action_name: str
    category: str
    holdable: bool
    hold_ms_min: int | None
    hold_ms_max: int | None
    hold_ms_default: int | None
    description: str


@dataclass(frozen=True, slots=True)
class AllowlistDecision:
    accepted: bool
    status: str
    message: str
    action_name: str
    hold_ms: int | None = None


class ActionAllowlist:
    """Validates 5.0 triggerable actions against shared/contract/actions_allowlist.json."""

    def __init__(self, allowlist_path: Path | None = None) -> None:
        if allowlist_path is None:
            allowlist_path = resolve_contract_dir() / "actions_allowlist.json"
        self.allowlist_path = Path(allowlist_path)
        raw = json.loads(self.allowlist_path.read_text(encoding="utf-8"))

        patterns = raw.get("denylist_patterns") or list(_DEFAULT_DENYLIST_PATTERNS)
        self._denylist_regexes = [
            re.compile(pattern, re.IGNORECASE) for pattern in patterns
        ]
        # Ensure the hard non-overridable denylist is always active even if JSON is customized.
        for mandatory in _DEFAULT_DENYLIST_PATTERNS:
            if mandatory not in patterns:
                self._denylist_regexes.append(re.compile(mandatory, re.IGNORECASE))

        bounds = raw.get("hold_ms_bounds") or {}
        self.default_hold_min: int = int(bounds.get("min", 50))
        self.default_hold_max: int = int(bounds.get("max", 5000))
        self.default_hold_ms: int = int(bounds.get("default", 500))

        self.actions: dict[str, AllowlistEntry] = {}
        self.entity_id_by_action: dict[str, str] = {}
        self.action_by_entity_id: dict[str, str] = {}
        for action_name, meta in (raw.get("actions") or {}).items():
            validate_mqtt_segment(action_name, label="action_name")
            ha_meta = meta.get("ha_entity") or {}
            eid = str(ha_meta.get("entity_id") or "").strip()
            if eid:
                validate_mqtt_segment(eid, label="entity_id")
                self.entity_id_by_action[action_name] = eid
                self.action_by_entity_id[eid] = action_name
            self.actions[action_name] = AllowlistEntry(
                action_name=action_name,
                category=str(meta.get("category", "")),
                holdable=bool(meta.get("holdable", False)),
                hold_ms_min=(
                    int(meta["hold_ms_min"]) if meta.get("hold_ms_min") is not None else None
                ),
                hold_ms_max=(
                    int(meta["hold_ms_max"]) if meta.get("hold_ms_max") is not None else None
                ),
                hold_ms_default=(
                    int(meta["hold_ms_default"])
                    if meta.get("hold_ms_default") is not None
                    else None
                ),
                description=str(meta.get("description", "")),
            )

    def is_denylisted(self, action_name: str | None) -> bool:
        if not action_name:
            return False
        candidate = action_name.strip()
        return any(regex.search(candidate) for regex in self._denylist_regexes)

    def is_allowlisted(self, action_name: str | None) -> bool:
        if not action_name or self.is_denylisted(action_name):
            return False
        return action_name in self.actions

    def get(self, action_name: str) -> AllowlistEntry | None:
        if self.is_denylisted(action_name):
            return None
        return self.actions.get(action_name)

    def annotate_action(
        self,
        action_name: str,
        category: str = "",
        holdable: bool = False,
    ) -> dict[str, Any]:
        """Return a schema-compliant TriggerableActionInfo dictionary."""
        if self.is_denylisted(action_name):
            return {
                "action_name": action_name,
                "category": category,
                "holdable": bool(holdable),
                "allowlisted": False,
                "blocked_reason": "REJECTED_BLOCKED: Destructive action blocked by safety denylist",
            }
        entry = self.actions.get(action_name)
        if entry is None:
            return {
                "action_name": action_name,
                "category": category,
                "holdable": bool(holdable),
                "allowlisted": False,
                "blocked_reason": "REJECTED_NOT_ALLOWLISTED: Action is not in safety allowlist",
            }
        return {
            "action_name": action_name,
            "category": category or entry.category,
            "holdable": bool(holdable) if category else entry.holdable,
            "allowlisted": True,
            "blocked_reason": None,
        }

    def validate_action(
        self,
        action_name: str | None,
        hold_ms: Any = None,
        *,
        game_connected: bool = True,
        patch_mode: str = "5.0",
        actions_supported: bool = True,
        runtime_actions: Iterable[str] | None = None,
        disabled_controls: Iterable[str] | None = None,
    ) -> AllowlistDecision:
        """Validate action name, safety denylist, allowlist membership, hold_ms, user filters, and runtime state."""
        normalized_name = (action_name or "").strip()

        if not normalized_name:
            return AllowlistDecision(
                accepted=False,
                status="REJECTED_NOT_ALLOWLISTED",
                message="Action name is empty or missing",
                action_name=normalized_name,
                hold_ms=None,
            )

        if self.is_denylisted(normalized_name):
            return AllowlistDecision(
                accepted=False,
                status="REJECTED_BLOCKED",
                message=f"Action '{normalized_name}' is unconditionally blocked by safety denylist",
                action_name=normalized_name,
                hold_ms=None,
            )

        entry = self.actions.get(normalized_name)
        if entry is None:
            return AllowlistDecision(
                accepted=False,
                status="REJECTED_NOT_ALLOWLISTED",
                message=f"Action '{normalized_name}' is not on the safety allowlist",
                action_name=normalized_name,
                hold_ms=None,
            )

        resolved_hold_ms: int | None = None
        if not entry.holdable:
            if hold_ms is not None:
                return AllowlistDecision(
                    accepted=False,
                    status="HOLD_NOT_ALLOWED",
                    message=f"Action '{normalized_name}' does not accept hold_ms",
                    action_name=normalized_name,
                    hold_ms=None,
                )
        else:
            min_ms = (
                entry.hold_ms_min
                if entry.hold_ms_min is not None
                else self.default_hold_min
            )
            max_ms = (
                entry.hold_ms_max
                if entry.hold_ms_max is not None
                else self.default_hold_max
            )
            default_ms = (
                entry.hold_ms_default
                if entry.hold_ms_default is not None
                else self.default_hold_ms
            )
            if hold_ms is None:
                resolved_hold_ms = default_ms
            else:
                if isinstance(hold_ms, bool) or not isinstance(hold_ms, int):
                    return AllowlistDecision(
                        accepted=False,
                        status="HOLD_NOT_ALLOWED",
                        message=f"hold_ms must be an integer between {min_ms} and {max_ms}",
                        action_name=normalized_name,
                        hold_ms=None,
                    )
                if hold_ms < min_ms or hold_ms > max_ms:
                    return AllowlistDecision(
                        accepted=False,
                        status="HOLD_NOT_ALLOWED",
                        message=(
                            f"hold_ms={hold_ms} out of allowed bounds "
                            f"[{min_ms}, {max_ms}] for '{normalized_name}'"
                        ),
                        action_name=normalized_name,
                        hold_ms=None,
                    )
                resolved_hold_ms = hold_ms

        if disabled_controls:
            disabled_set = {str(item).strip() for item in disabled_controls if str(item).strip()}
            mapped_eid = self.entity_id_by_action.get(normalized_name)
            if normalized_name in disabled_set or (mapped_eid is not None and mapped_eid in disabled_set):
                return AllowlistDecision(
                    accepted=False,
                    status="REJECTED_DISABLED_BY_USER",
                    message=f"Control '{normalized_name}' is disabled by user configuration",
                    action_name=normalized_name,
                    hold_ms=None,
                )

        if not game_connected:
            return AllowlistDecision(
                accepted=False,
                status="GAME_DISCONNECTED",
                message="Star Citizen gRPC telemetry server is disconnected",
                action_name=normalized_name,
                hold_ms=resolved_hold_ms,
            )

        if not actions_supported:
            return AllowlistDecision(
                accepted=False,
                status="ACTIONS_DISABLED",
                message=(
                    "Game telemetry actions are unavailable. Enable Game Telemetry Actions "
                    "in Star Citizen Options > Comms, FOIP, VR & Head Tracking."
                ),
                action_name=normalized_name,
                hold_ms=resolved_hold_ms,
            )

        if runtime_actions is not None:
            runtime_set = set(runtime_actions)
            if runtime_set and normalized_name not in runtime_set:
                return AllowlistDecision(
                    accepted=False,
                    status="UNKNOWN_ACTION",
                    message=f"Action '{normalized_name}' not reported by game client",
                    action_name=normalized_name,
                    hold_ms=resolved_hold_ms,
                )

        return AllowlistDecision(
            accepted=True,
            status="OK",
            message=f"Action '{normalized_name}' permitted",
            action_name=normalized_name,
            hold_ms=resolved_hold_ms,
        )
