"""Unit tests for sc_bridge.mock_source."""

from __future__ import annotations

from sc_bridge.mock_source import MockTelemetrySource
from sc_bridge.normalizer import TelemetryNormalizer


def test_5x_cycle_transitions_on_foot_to_seated_and_back() -> None:
    src = MockTelemetrySource("5x_cycle")
    norm = TelemetryNormalizer()

    frames = [
        norm.normalize(
            src.next_frame(),
            source_mode="mock",
            patch_mode=src.patch_mode,
            frame_seq=i + 1,
        )
        for i in range(25)
    ]

    assert frames[0]["events"]["events"][0]["type"] == "ACTOR_SPAWN"
    assert frames[0]["vehicle"] is None
    assert frames[1]["actor"]["environment"]["external_temperature"] is None  # -273.15 sentinel

    assert frames[2]["events"]["events"][0]["type"] == "ACTOR_ENTER_SEAT"
    assert frames[2]["vehicle"]["state"]["name"] == "AEGS_Avenger_Titan"
    assert frames[2]["vehicle"]["state"]["health"] == 1.0
    assert frames[2]["vehicle"]["state"]["shields"] is not None

    # Frames 12..13 hit 3.4e38 altitude sentinel -> normalized to None
    assert any(
        f["vehicle"] is not None
        and f["vehicle"]["state"]["flight"]["instruments"]["altitude"] is None
        for f in frames[3:20]
    )

    assert frames[20]["events"]["events"][0]["type"] == "ACTOR_LEAVE_SEAT"
    assert frames[20]["vehicle"] is None


def test_4x_cycle_nulls_vehicle_health_and_omits_5x_blocks() -> None:
    src = MockTelemetrySource("4x_cycle")
    norm = TelemetryNormalizer()
    assert src.patch_mode == "4.x"
    assert src.actions_supported is False

    # Advance to seated frame (index 2)
    for _ in range(2):
        src.next_frame()
    seated = norm.normalize(
        src.next_frame(),
        source_mode="mock",
        patch_mode=src.patch_mode,
        frame_seq=3,
    )
    assert seated["vehicle"]["state"]["health"] is None
    assert seated["vehicle"]["state"]["shields"] is None
    assert seated["vehicle"]["state"]["master_mode"] is None


def test_mock_trigger_action_mutates_state() -> None:
    src = MockTelemetrySource("5x_cycle")
    for _ in range(3):
        src.next_frame()

    status, _ = src.trigger_action("v_lights")
    assert status == "OK"
    frame = src.next_frame()
    assert frame["vehicle"]["state"]["lights_enabled"] is True

    status, _ = src.trigger_action("v_master_mode_cycle")
    assert status == "OK"
    frame2 = src.next_frame()
    assert frame2["vehicle"]["state"]["master_mode"]["mode"] == "VEHICLE_MASTER_MODE_NAVIGATION"

    status, _ = src.trigger_action("v_weapon_countermeasure_decoy_launch")
    assert status == "OK"
    frame3 = src.next_frame()
    assert frame3["weapons"]["countermeasures"][0]["amount"] == 11


def test_vitals_alert_and_high_rate_scenarios() -> None:
    alert_src = MockTelemetrySource("vitals_alert")
    norm = TelemetryNormalizer()
    alerts = [
        norm.normalize(alert_src.next_frame(), source_mode="mock", patch_mode="5.x", frame_seq=i + 1)
        for i in range(6)
    ]
    assert alerts[1]["actor"]["vitals"]["health"]["current"] < 30.0
    assert alerts[2]["actor"]["vitals"]["oxygen"]["current"] < 25.0
    assert alerts[3]["actor"]["vitals"]["heart_rate"] > 140.0
    assert alerts[4]["actor"]["environment"]["ambient_radiation_rate"] > 0.0

    hr_src = MockTelemetrySource("high_rate")
    hr_frame = norm.normalize(hr_src.next_frame(), source_mode="mock", patch_mode="5.x", frame_seq=1)
    assert hr_frame["vehicle"] is not None
