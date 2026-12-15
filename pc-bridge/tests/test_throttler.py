"""Unit tests for sc_bridge.throttler."""

from __future__ import annotations

import copy

from sc_bridge.mock_source import MockTelemetrySource
from sc_bridge.normalizer import TelemetryNormalizer
from sc_bridge.throttler import TelemetryThrottler


def _make_base_payload(*, seq: int = 1) -> dict:
    src = MockTelemetrySource("5x_cycle")
    # Advance to seated flight frame
    for _ in range(4):
        raw = src.next_frame()
    raw["events"] = None
    norm = TelemetryNormalizer()
    return norm.normalize(raw, source_mode="mock", patch_mode="5.x", frame_seq=seq)


def test_first_frame_and_rate_limit_and_delta_thresholds() -> None:
    throttler = TelemetryThrottler(max_hz=5.0)  # min_interval = 0.2s
    p1 = _make_base_payload(seq=1)
    emitted1 = throttler.filter(p1, now=1.00)
    assert emitted1 is not None

    # Big speed jump, but within 200ms rate window -> suppressed
    p2 = copy.deepcopy(p1)
    p2["frame_seq"] = 2
    p2["vehicle"]["state"]["flight"]["instruments"]["speed"] += 50.0
    assert throttler.filter(p2, now=1.05) is None

    # After 200ms, small sub-threshold speed delta (0.4 < 1.0) -> still suppressed
    p3 = copy.deepcopy(p1)
    p3["frame_seq"] = 3
    p3["vehicle"]["state"]["flight"]["instruments"]["speed"] += 0.4
    assert throttler.filter(p3, now=1.25) is None

    # Cumulative delta crosses >= 1.0 after 200ms -> emitted
    p4 = copy.deepcopy(p1)
    p4["frame_seq"] = 4
    p4["vehicle"]["state"]["flight"]["instruments"]["speed"] += 1.2
    emitted4 = throttler.filter(p4, now=1.30)
    assert emitted4 is not None
    assert "vehicle.instruments" in emitted4["changed_groups"]


def test_immediate_bypass_on_binary_enum_event_and_presence() -> None:
    throttler = TelemetryThrottler(max_hz=5.0)
    p1 = _make_base_payload(seq=1)
    assert throttler.filter(p1, now=10.00) is not None

    # 10ms later (well inside 200ms rate limit): lights_enabled flips -> immediate bypass
    p2 = copy.deepcopy(p1)
    p2["frame_seq"] = 2
    p2["vehicle"]["state"]["lights_enabled"] = not p1["vehicle"]["state"]["lights_enabled"]
    e2 = throttler.filter(p2, now=10.01)
    assert e2 is not None
    assert "vehicle.state" in e2["changed_groups"]

    # 10ms later: boost.engaged flips -> immediate bypass on vehicle.instruments
    p3 = copy.deepcopy(p2)
    p3["frame_seq"] = 3
    p3["vehicle"]["state"]["flight"]["instruments"]["boost"]["engaged"] = True
    e3 = throttler.filter(p3, now=10.02)
    assert e3 is not None
    assert "vehicle.instruments" in e3["changed_groups"]

    # 10ms later: non-empty event -> immediate bypass
    p4 = copy.deepcopy(p3)
    p4["frame_seq"] = 4
    p4["events"] = {"events": [{"type": "ACTOR_LEAVE_SEAT"}]}
    p4["vehicle"] = None
    e4 = throttler.filter(p4, now=10.03)
    assert e4 is not None
    assert "events" in e4["changed_groups"]
    assert "vehicle.state" in e4["changed_groups"]


def test_immediate_bypass_on_pilot_vitals_alert_crossings() -> None:
    throttler = TelemetryThrottler(max_hz=5.0)
    p1 = _make_base_payload(seq=1)
    assert throttler.filter(p1, now=20.00) is not None

    # Health drops below 30% -> immediate bypass at +10ms
    p2 = copy.deepcopy(p1)
    p2["actor"]["vitals"]["health"] = {"current": 28.0, "max": 100.0}
    e2 = throttler.filter(p2, now=20.01)
    assert e2 is not None
    assert "actor.vitals" in e2["changed_groups"]

    # Oxygen drops below 25% -> immediate bypass at +20ms
    p3 = copy.deepcopy(p2)
    p3["actor"]["vitals"]["oxygen"] = {"current": 20.0, "max": 100.0}
    e3 = throttler.filter(p3, now=20.02)
    assert e3 is not None
    assert "actor.vitals" in e3["changed_groups"]

    # Heart rate > 140 -> immediate bypass at +30ms
    p4 = copy.deepcopy(p3)
    p4["actor"]["vitals"]["heart_rate"] = 145.0
    e4 = throttler.filter(p4, now=20.03)
    assert e4 is not None
    assert "actor.vitals" in e4["changed_groups"]

    # Ambient radiation > 0 -> immediate bypass at +40ms
    p5 = copy.deepcopy(p4)
    p5["actor"]["environment"]["ambient_radiation_rate"] = 0.1
    e5 = throttler.filter(p5, now=20.04)
    assert e5 is not None
    assert "actor.environment" in e5["changed_groups"]
