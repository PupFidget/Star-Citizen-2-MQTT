"""LIVE 4.x vs 5.0/5.1 PTU capability detector."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import grpc

from .allowlist import ActionAllowlist


def _has_field(obj: Any, field_name: str) -> bool:
    if obj is None:
        return False
    if isinstance(obj, dict):
        return obj.get(field_name) is not None
    has_field_fn = getattr(obj, "HasField", None)
    if callable(has_field_fn):
        try:
            return bool(has_field_fn(field_name))
        except ValueError:
            return getattr(obj, field_name, None) is not None
    return getattr(obj, field_name, None) is not None


def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


@dataclass
class CapabilityState:
    patch_mode: str = "unknown"
    actions_supported: bool = False
    triggerable_actions: list[dict[str, Any]] = field(default_factory=list)
    probe_completed: bool = False
    probe_error: str | None = None


class CapabilityDetector:
    """Detects Star Citizen 4.x read-only vs 5.0/5.1 action-capable sessions."""

    def __init__(
        self,
        allowlist: ActionAllowlist | None = None,
        initial_patch_mode: str = "unknown",
    ) -> None:
        self._allowlist = allowlist or ActionAllowlist()
        self.state = CapabilityState(patch_mode=initial_patch_mode)

    @property
    def patch_mode(self) -> str:
        return self.state.patch_mode

    @property
    def actions_supported(self) -> bool:
        return self.state.actions_supported

    @property
    def triggerable_actions(self) -> list[dict[str, Any]]:
        return list(self.state.triggerable_actions)

    def reset(self) -> None:
        self.state = CapabilityState()

    def set_mock_capabilities(
        self,
        *,
        patch_mode: str,
        actions_supported: bool,
        raw_actions: list[dict[str, Any]] | None = None,
    ) -> CapabilityState:
        """Configure capabilities directly for mock or replay sources."""
        annotated: list[dict[str, Any]] = []
        if actions_supported and raw_actions:
            for item in raw_actions:
                annotated.append(
                    self._allowlist.annotate_action(
                        action_name=str(item.get("action_name", "")),
                        category=str(item.get("category", "")),
                        holdable=bool(item.get("holdable", False)),
                    )
                )
        elif actions_supported:
            for entry in self._allowlist.actions.values():
                annotated.append(
                    self._allowlist.annotate_action(
                        action_name=entry.action_name,
                        category=entry.category,
                        holdable=entry.holdable,
                    )
                )

        self.state = CapabilityState(
            patch_mode=patch_mode,
            actions_supported=actions_supported,
            triggerable_actions=annotated,
            probe_completed=True,
            probe_error=None,
        )
        return self.state

    def probe_actions(
        self,
        stub: Any,
        request_factory: Any | None = None,
        timeout: float = 2.0,
    ) -> CapabilityState:
        """Probe ListTriggerableActions on a synchronous gRPC stub."""
        req = request_factory() if callable(request_factory) else {}
        try:
            response = stub.ListTriggerableActions(req, timeout=timeout)
        except grpc.RpcError as exc:
            return self._handle_rpc_error(exc)

        return self._apply_list_response(response)

    async def probe_actions_async(
        self,
        stub: Any,
        request_factory: Any | None = None,
        timeout: float = 2.0,
    ) -> CapabilityState:
        """Probe ListTriggerableActions on an async grpc.aio stub."""
        req = request_factory() if callable(request_factory) else {}
        try:
            response = await stub.ListTriggerableActions(req, timeout=timeout)
        except grpc.RpcError as exc:
            return self._handle_rpc_error(exc)

        return self._apply_list_response(response)

    def _handle_rpc_error(self, exc: grpc.RpcError) -> CapabilityState:
        code = exc.code() if hasattr(exc, "code") else None
        if code == grpc.StatusCode.UNIMPLEMENTED:
            self.state = CapabilityState(
                patch_mode="4.x",
                actions_supported=False,
                triggerable_actions=[],
                probe_completed=True,
                probe_error=None,
            )
            return self.state

        details = exc.details() if hasattr(exc, "details") else str(exc)
        self.state.actions_supported = False
        self.state.triggerable_actions = []
        self.state.probe_completed = True
        self.state.probe_error = f"{code}: {details}"
        return self.state

    def _apply_list_response(self, response: Any) -> CapabilityState:
        raw_actions = _get_attr_or_key(response, "actions", []) or []
        annotated = [
            self._allowlist.annotate_action(
                action_name=str(_get_attr_or_key(item, "action_name", "")),
                category=str(_get_attr_or_key(item, "category", "")),
                holdable=bool(_get_attr_or_key(item, "holdable", False)),
            )
            for item in raw_actions
        ]
        self.state = CapabilityState(
            patch_mode="5.x",
            actions_supported=True,
            triggerable_actions=annotated,
            probe_completed=True,
            probe_error=None,
        )
        return self.state

    def observe_telemetry(self, frame: Any) -> bool:
        """Secondary fallback: upgrade patch_mode to '5.x' if 5.0-only VehicleState fields appear.

        Returns True if patch_mode changed.
        """
        if self.state.patch_mode == "5.x":
            return False

        if not _has_field(frame, "vehicle"):
            return False

        vehicle = _get_attr_or_key(frame, "vehicle")
        if not _has_field(vehicle, "state"):
            return False

        vstate = _get_attr_or_key(vehicle, "state")
        has_shields = _has_field(vstate, "shields")
        has_master_mode = _has_field(vstate, "master_mode")
        health_val = _get_attr_or_key(vstate, "health", 0.0)
        has_positive_health = isinstance(health_val, (int, float)) and float(health_val) > 0.0

        if has_shields or has_master_mode or has_positive_health:
            self.state.patch_mode = "5.x"
            # Do NOT flip actions_supported to True unless ListTriggerableActions succeeded.
            return True

        return False
