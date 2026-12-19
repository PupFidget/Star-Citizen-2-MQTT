"""Star Citizen 5.0 LIVE action capability tracker (official SDK sc-5.0.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import grpc

from . import PATCH_MODE, SDK_VERSION
from .allowlist import ActionAllowlist


def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


@dataclass
class CapabilityState:
    patch_mode: str = PATCH_MODE
    sdk_version: str = SDK_VERSION
    actions_supported: bool = False
    triggerable_actions: list[dict[str, Any]] = field(default_factory=list)
    probe_completed: bool = False
    probe_error: str | None = None
    auth_rejected: bool = False
    rate_limited: bool = False


class CapabilityDetector:
    """Tracks triggerable actions reported by Star Citizen 5.0 LIVE GameTelemetryService."""

    def __init__(
        self,
        allowlist: ActionAllowlist | None = None,
    ) -> None:
        self._allowlist = allowlist or ActionAllowlist()
        self.state = CapabilityState()

    @property
    def patch_mode(self) -> str:
        return self.state.patch_mode

    @property
    def sdk_version(self) -> str:
        return self.state.sdk_version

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
        actions_supported: bool = True,
        raw_actions: list[dict[str, Any]] | None = None,
        patch_mode: str = PATCH_MODE,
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
            patch_mode=PATCH_MODE if patch_mode in ("", "unknown", "5.x", "5.0") else str(patch_mode),
            sdk_version=SDK_VERSION,
            actions_supported=actions_supported,
            triggerable_actions=annotated,
            probe_completed=True,
            probe_error=None,
            auth_rejected=False,
            rate_limited=False,
        )
        return self.state

    def probe_actions(
        self,
        stub: Any,
        request_factory: Any | None = None,
        timeout: float = 2.0,
        metadata: tuple[tuple[str, str], ...] = (),
    ) -> CapabilityState:
        """Probe ListTriggerableActions on a synchronous gRPC stub."""
        req = request_factory() if callable(request_factory) else {}
        try:
            if metadata:
                response = stub.ListTriggerableActions(req, timeout=timeout, metadata=metadata)
            else:
                response = stub.ListTriggerableActions(req, timeout=timeout)
        except grpc.RpcError as exc:
            return self._handle_rpc_error(exc)

        return self._apply_list_response(response)

    async def probe_actions_async(
        self,
        stub: Any,
        request_factory: Any | None = None,
        timeout: float = 2.0,
        metadata: tuple[tuple[str, str], ...] = (),
    ) -> CapabilityState:
        """Probe ListTriggerableActions on an async grpc.aio stub."""
        req = request_factory() if callable(request_factory) else {}
        try:
            if metadata:
                response = await stub.ListTriggerableActions(req, timeout=timeout, metadata=metadata)
            else:
                response = await stub.ListTriggerableActions(req, timeout=timeout)
        except grpc.RpcError as exc:
            return self._handle_rpc_error(exc)

        return self._apply_list_response(response)

    def _handle_rpc_error(self, exc: grpc.RpcError) -> CapabilityState:
        code = exc.code() if hasattr(exc, "code") else None
        details = exc.details() if hasattr(exc, "details") else str(exc)
        self.state = CapabilityState(
            patch_mode=PATCH_MODE,
            sdk_version=SDK_VERSION,
            actions_supported=False,
            triggerable_actions=[],
            probe_completed=True,
            probe_error=f"{code}: {details}",
            auth_rejected=(code == grpc.StatusCode.UNAUTHENTICATED),
            rate_limited=(code == grpc.StatusCode.RESOURCE_EXHAUSTED),
        )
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
            patch_mode=PATCH_MODE,
            sdk_version=SDK_VERSION,
            actions_supported=len(annotated) > 0,
            triggerable_actions=annotated,
            probe_completed=True,
            probe_error=None,
            auth_rejected=False,
            rate_limited=False,
        )
        return self.state
