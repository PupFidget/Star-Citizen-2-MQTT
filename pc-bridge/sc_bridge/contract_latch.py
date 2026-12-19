"""Stateful latch for ActorContract details across frames (mirrors sc-telemetry-client)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _has_field(obj: Any, name: str) -> bool:
    if obj is None:
        return False
    if isinstance(obj, dict):
        return name in obj and obj[name] is not None
    has_fn = getattr(obj, "HasField", None)
    if callable(has_fn):
        try:
            return bool(has_fn(name))
        except ValueError:
            return getattr(obj, name, None) is not None
    return getattr(obj, name, None) is not None


def _get_val(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        val = obj.get(name, default)
        return default if val is None else val
    val = getattr(obj, name, default)
    return default if val is None else val


def _extract_details(details: Any) -> dict[str, Any]:
    cur_obj = None
    if _has_field(details, "current_objective"):
        obj = _get_val(details, "current_objective")
        text = str(_get_val(obj, "text", ""))
        cur_obj = text if text else None
    ends_at = _get_val(details, "ends_at_unix_ms", None) if _has_field(details, "ends_at_unix_ms") else None
    return {
        "contract_id": str(_get_val(details, "contract_id", "")),
        "title": str(_get_val(details, "title", "")),
        "giver_name": str(_get_val(details, "giver_name", "")),
        "current_objective": cur_obj,
        "objectives_completed": max(0, int(_get_val(details, "objectives_completed", 0))),
        "objectives_total": max(0, int(_get_val(details, "objectives_total", 0))),
        "ends_at_unix_ms": int(ends_at) if ends_at is not None else None,
    }


@dataclass
class ContractLatch:
    """Retains the last ContractDetails for a revision while frames omit details."""

    revision: int = 0
    details: dict[str, Any] | None = None
    details_revision: int = 0

    def clear(self) -> None:
        self.revision = 0
        self.details = None
        self.details_revision = 0

    def absorb(self, tracked_contract: Any | None) -> dict[str, Any] | None:
        """Fold a frame's ActorContract into the latched state and return normalized dict or None."""
        if tracked_contract is None:
            self.clear()
            return None
        rev = int(_get_val(tracked_contract, "revision", 0) or 0)
        if rev == 0:
            self.clear()
            return None

        has_details = _has_field(tracked_contract, "details")
        if has_details:
            raw_details = _get_val(tracked_contract, "details")
            self.revision = rev
            self.details = _extract_details(raw_details)
            self.details_revision = rev
        elif rev != self.details_revision:
            self.revision = rev
            self.details = None
        else:
            self.revision = rev

        return {
            "revision": self.revision,
            "details": dict(self.details) if self.details is not None else None,
            "pending": self.details_revision != self.revision,
        }
