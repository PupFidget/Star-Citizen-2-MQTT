"""Unit tests for sc_bridge.normalizer."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

from sc_bridge.normalizer import TelemetryNormalizer


def _get_pb2():
    from sc_bridge import proto_gen

    if proto_gen.sc_telemetry_v1_pb2 is None:
        scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        from generate_proto import generate_proto

        generate_proto()
        importlib.reload(proto_gen)
    return proto_gen.sc_telemetry_v1_pb2


def test_normalize_protobuf_4x_presence_and_health_null() -> None:
    pb2 = _get_pb2()
    resp = pb2.TelemetryStreamResponse()
    resp.vehicle.state.name = "AEGS_Avenger_Titan_1234567890"
    resp.vehicle.state.class_name = "AEGS_Avenger_Titan"
    resp.vehicle.state.manufacturer = "Aegis Dynamics"
    resp.vehicle.state.type = pb2.VEHICLE_TYPE_SPACESHIP
    resp.vehicle.state.lights_enabled = True
    resp.vehicle.state.health = 0.0
    # Leave doors, annunciators, power, shields, master_mode unset; set flight.state.gear
    resp.vehicle.state.flight.state.is_landed = False
    resp.vehicle.state.flight.state.gear = pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED
    resp.vehicle.state.flight.instruments.speed = 142.5
    resp.vehicle.state.flight.instruments.hydrogen_fuel = 0.75
    resp.vehicle.state.flight.instruments.quantum_fuel = 0.5
    resp.vehicle.state.flight.instruments.altitude = 3.4028235e38
    resp.vehicle.state.flight.instruments.radar_altitude = 3.5e38

    resp.actor.vitals.health.current = 95.0
    resp.actor.vitals.health.max = 100.0
    resp.actor.vitals.gravity = 1.0
    resp.actor.state.locomotion = pb2.ACTOR_LOCOMOTION_STATE_SEATED
    resp.actor.state.crew_role = pb2.ACTOR_CREW_ROLE_PILOT
    resp.actor.state.uec_balance = 500000
    resp.actor.environment.external_temperature = -273.15
    resp.actor.environment.breathable_atmosphere = True

    normalizer = TelemetryNormalizer()
    out = normalizer.normalize(resp, source_mode="live", patch_mode="4.x", frame_seq=1)

    vstate = out["vehicle"]["state"]
    assert vstate["name"] == "AEGS_Avenger_Titan"
    assert vstate["raw_name"] is None
    assert vstate["type"] == "SPACESHIP"
    assert vstate["lights_enabled"] is True
    assert vstate["doors"] is None
    assert vstate["annunciators"] is None
    assert vstate["power"] is None
    assert vstate["shields"] is None
    assert vstate["master_mode"] is None
    assert vstate["health"] is None  # 4.x must always emit null for non-optional health

    fstate = vstate["flight"]["state"]
    assert fstate["gear"] == "DEPLOYED"
    assert fstate["vtol"] is None
    assert fstate["transformation"] is None

    inst = vstate["flight"]["instruments"]
    assert inst["altitude"] is None
    assert inst["radar_altitude"] is None
    assert inst["g_meter"] is None
    assert inst["hydrogen_fuel"] == 0.75

    assert out["actor"]["environment"]["external_temperature"] is None
    assert out["actor"]["state"]["locomotion"] == "SEATED"
    assert out["actor"]["state"]["crew_role"] == "PILOT"
    assert out["actor"]["state"]["uec_balance"] == 500000
    assert out["weapons"] is None
    assert out["force_feedback"] is None
    assert out["turret"] is None


def test_normalize_protobuf_5x_fields_and_ratios() -> None:
    pb2 = _get_pb2()
    resp = pb2.TelemetryStreamResponse()
    resp.vehicle.state.name = "RSI_Zeus_CL_999888777"
    resp.vehicle.state.type = pb2.VEHICLE_TYPE_SPACESHIP
    resp.vehicle.state.health = 0.88
    resp.vehicle.state.shields.level = 0.92
    resp.vehicle.state.shields.faces.extend([0.9, 0.95, 0.91, 0.92])
    resp.vehicle.state.master_mode.mode = pb2.VEHICLE_MASTER_MODE_SCM
    resp.vehicle.state.master_mode.spooled = True
    resp.vehicle.state.doors.open_state = pb2.VehicleDoorState.DOOR_OPEN_STATE_OPENED
    resp.vehicle.state.doors.lock_state = pb2.VehicleDoorState.DOOR_LOCK_STATE_LOCKED
    resp.vehicle.state.annunciators.pwr = pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_NOMINAL
    resp.vehicle.state.flight.instruments.boost.engaged = True
    resp.vehicle.state.flight.instruments.boost.output = 1.05  # clamped to 1.0
    resp.vehicle.state.flight.instruments.boost.reserves = -0.1  # clamped to 0.0
    cm = resp.weapons.countermeasures.add()
    cm.type = pb2.Countermeasures.COUNTERMEASURE_TYPE_DECOY
    cm.amount = 10
    resp.events.events.add(type=pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_ENTER_SEAT)

    normalizer = TelemetryNormalizer()
    out = normalizer.normalize(resp, source_mode="live", patch_mode="5.x", frame_seq=2)

    vstate = out["vehicle"]["state"]
    assert vstate["health"] == pytest.approx(0.88, rel=1e-6)
    assert vstate["shields"]["level"] == pytest.approx(0.92, rel=1e-6)
    assert vstate["shields"]["faces"] == pytest.approx([0.9, 0.95, 0.91, 0.92], rel=1e-6)
    assert vstate["master_mode"] == {"mode": "SCM", "spooled": True}
    assert vstate["doors"] == {"open_state": "OPENED", "lock_state": "LOCKED"}
    assert vstate["annunciators"]["pwr"] == "NOMINAL"
    assert vstate["flight"]["instruments"]["boost"]["output"] == 1.0
    assert vstate["flight"]["instruments"]["boost"]["reserves"] == 0.0
    assert out["weapons"]["countermeasures"] == [{"type": "DECOY", "amount": 10}]
    assert out["events"] == {"events": [{"type": "ACTOR_ENTER_SEAT"}]}


def test_gravity_deadband_and_privacy_options() -> None:
    normalizer = TelemetryNormalizer(
        expose_uec_balance=False,
        strip_entity_ids=False,
        gravity_deadband=0.0005,
    )

    frame1 = {
        "vehicle": {
            "state": {
                "name": "ORIG_325a-123456",
                "class_name": "ORIG_325a",
                "manufacturer": "Origin",
                "type": "SPACESHIP",
                "lights_enabled": False,
                "health": 0.5,
            }
        },
        "weapons": {
            "settings": None,
            "preset_index": 0,
            "preset_name": "P1",
            "weapons": [
                {
                    "name": "KLWE_Laser-7654321",
                    "is_powered": True,
                    "ready_to_fire": True,
                    "contained_in_preset": True,
                }
            ],
            "countermeasures": [],
        },
        "actor": {
            "vitals": {
                "health": {"current": 100.0, "max": 100.0},
                "oxygen": {"current": 100.0, "max": 100.0},
                "hunger": {"current": 100.0, "max": 100.0},
                "thirst": {"current": 100.0, "max": 100.0},
                "body_temperature": {"current": 37.0, "max": 42.0},
                "heart_rate": 70.0,
                "gravity": 1.0000,
                "pressure": 1.0,
                "intoxication_level": 0,
            },
            "state": {
                "locomotion": "SEATED",
                "crew_role": "PILOT",
                "seat_name": "Seat",
                "uec_balance": 999999,
            },
            "environment": {
                "external_temperature": 22.0,
                "ambient_radiation_rate": 0.0,
                "breathable_atmosphere": True,
            },
        },
    }

    out1 = normalizer.normalize(frame1, source_mode="mock", patch_mode="5.x", frame_seq=1)
    assert out1["vehicle"]["state"]["name"] == "ORIG_325a-123456"
    assert out1["vehicle"]["state"]["raw_name"] == "ORIG_325a-123456"
    assert out1["weapons"]["weapons"][0]["name"] == "KLWE_Laser-7654321"
    assert out1["weapons"]["weapons"][0]["raw_name"] == "KLWE_Laser-7654321"
    assert out1["actor"]["state"]["uec_balance"] is None
    assert out1["actor"]["vitals"]["gravity"] == 1.0

    # Small jitter < 0.0005 should stay locked at 1.0
    frame2 = {"actor": {"vitals": dict(frame1["actor"]["vitals"], gravity=1.0003)}}
    out2 = normalizer.normalize(frame2, source_mode="mock", patch_mode="5.x", frame_seq=2)
    assert out2["actor"]["vitals"]["gravity"] == 1.0

    # Larger change >= 0.0005 should update gravity
    frame3 = {"actor": {"vitals": dict(frame1["actor"]["vitals"], gravity=1.0010)}}
    out3 = normalizer.normalize(frame3, source_mode="mock", patch_mode="5.x", frame_seq=3)
    assert out3["actor"]["vitals"]["gravity"] == 1.0010
