"""Unit tests for sc_bridge.allowlist."""

from __future__ import annotations

import pytest

from sc_bridge.allowlist import ActionAllowlist


def test_denylist_unconditionally_blocks_destructive_actions() -> None:
    allowlist = ActionAllowlist()
    for blocked in (
        "self_destruct",
        "v_self_destruct",
        "SELF_DESTRUCT",
        "eject",
        "v_eject",
        "seat_eject",
        "ship_eject_pod",
    ):
        dec = allowlist.validate_action(
            blocked,
            game_connected=False,
            patch_mode="4.x",
            actions_supported=False,
        )
        assert dec.accepted is False
        assert dec.status == "REJECTED_BLOCKED"


def test_non_allowlisted_actions_rejected() -> None:
    allowlist = ActionAllowlist()
    for unknown in ("v_fire_weapon_group_1", "v_unknown_action", "emote_dance", ""):
        dec = allowlist.validate_action(unknown)
        assert dec.accepted is False
        assert dec.status == "REJECTED_NOT_ALLOWLISTED"


def test_all_23_allowlisted_actions_accepted() -> None:
    allowlist = ActionAllowlist()
    assert len(allowlist.actions) == 23
    for action_name in allowlist.actions:
        dec = allowlist.validate_action(action_name)
        assert dec.accepted is True
        assert dec.status == "OK"


@pytest.mark.parametrize(
    ("action_name", "hold_ms", "expected_accepted", "expected_status", "expected_hold"),
    [
        ("v_lights", None, True, "OK", None),
        ("v_lights", 500, False, "HOLD_NOT_ALLOWED", None),
        ("v_lights", 0, False, "HOLD_NOT_ALLOWED", None),
        ("v_invoke_ping", None, True, "OK", 500),
        ("v_invoke_ping", 50, True, "OK", 50),
        ("v_invoke_ping", 5000, True, "OK", 5000),
        ("v_invoke_ping", 1250, True, "OK", 1250),
        ("v_invoke_ping", 49, False, "HOLD_NOT_ALLOWED", None),
        ("v_invoke_ping", 5001, False, "HOLD_NOT_ALLOWED", None),
        ("v_invoke_ping", True, False, "HOLD_NOT_ALLOWED", None),
        ("v_invoke_ping", "500", False, "HOLD_NOT_ALLOWED", None),
    ],
)
def test_hold_ms_bounds_and_validation(
    action_name: str,
    hold_ms: object,
    expected_accepted: bool,
    expected_status: str,
    expected_hold: int | None,
) -> None:
    allowlist = ActionAllowlist()
    dec = allowlist.validate_action(action_name, hold_ms)
    assert dec.accepted is expected_accepted
    assert dec.status == expected_status
    assert dec.hold_ms == expected_hold


def test_runtime_gates_after_safety_checks() -> None:
    allowlist = ActionAllowlist()
    d_disc = allowlist.validate_action("v_lights", game_connected=False)
    assert d_disc.status == "GAME_DISCONNECTED"

    d_4x = allowlist.validate_action("v_lights", patch_mode="4.x", actions_supported=False)
    assert d_4x.status == "UNSUPPORTED_PATCH_MODE"

    d_unk = allowlist.validate_action("v_lights", runtime_actions=["v_exit_seat"])
    assert d_unk.status == "UNKNOWN_ACTION"
