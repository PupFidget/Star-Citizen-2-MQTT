"""Unit tests for sc_bridge.capability."""

from __future__ import annotations

from dataclasses import dataclass

import grpc

from sc_bridge.capability import CapabilityDetector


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


class _Stub5x:
    def ListTriggerableActions(self, _req, timeout: float = 2.0):
        return _ListResponse(
            actions=[
                _ActionItem("v_lights", "lights_controller", False),
                _ActionItem("v_invoke_ping", "spaceship_radar", True),
                _ActionItem("v_self_destruct", "spaceship_general", False),
                _ActionItem("v_fire_weapon_group_1", "spaceship_movement", False),
            ]
        )


class _Stub4x:
    def ListTriggerableActions(self, _req, timeout: float = 2.0):
        raise _FakeRpcError(grpc.StatusCode.UNIMPLEMENTED, "not implemented")


class _StubTimeout:
    def ListTriggerableActions(self, _req, timeout: float = 2.0):
        raise _FakeRpcError(grpc.StatusCode.DEADLINE_EXCEEDED, "timeout")


def test_probe_5x_populates_annotated_actions() -> None:
    detector = CapabilityDetector()
    state = detector.probe_actions(_Stub5x())
    assert state.patch_mode == "5.x"
    assert state.actions_supported is True
    by_name = {a["action_name"]: a for a in state.triggerable_actions}
    assert by_name["v_lights"]["allowlisted"] is True
    assert by_name["v_lights"]["blocked_reason"] is None
    assert by_name["v_invoke_ping"]["holdable"] is True
    assert by_name["v_self_destruct"]["allowlisted"] is False
    assert "REJECTED_BLOCKED" in by_name["v_self_destruct"]["blocked_reason"]
    assert by_name["v_fire_weapon_group_1"]["allowlisted"] is False
    assert "REJECTED_NOT_ALLOWLISTED" in by_name["v_fire_weapon_group_1"]["blocked_reason"]


def test_probe_4x_unimplemented() -> None:
    detector = CapabilityDetector()
    state = detector.probe_actions(_Stub4x())
    assert state.patch_mode == "4.x"
    assert state.actions_supported is False
    assert state.triggerable_actions == []


def test_telemetry_fallback_upgrades_patch_mode_without_enabling_actions() -> None:
    detector = CapabilityDetector()
    state = detector.probe_actions(_StubTimeout())
    assert state.patch_mode == "unknown"
    assert state.actions_supported is False

    # Frame with no 5.x fields does not upgrade
    changed = detector.observe_telemetry(
        {"vehicle": {"state": {"health": 0.0, "shields": None, "master_mode": None}}}
    )
    assert changed is False
    assert detector.patch_mode == "unknown"

    # Frame with shields / master_mode / health > 0 upgrades patch_mode to 5.x
    changed = detector.observe_telemetry(
        {
            "vehicle": {
                "state": {
                    "health": 1.0,
                    "shields": {"level": 0.9, "faces": [0.9, 0.9, 0.9, 0.9]},
                    "master_mode": {"mode": "SCM", "spooled": False},
                }
            }
        }
    )
    assert changed is True
    assert detector.patch_mode == "5.x"
    assert detector.actions_supported is False
