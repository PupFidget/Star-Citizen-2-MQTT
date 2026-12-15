"""Unit tests for Home Assistant MQTT Discovery payloads and Jinja2 templates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from jinja2 import Environment
from jinja2.nativetypes import NativeEnvironment

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.discovery import build_discovery_configs, load_actions_allowlist  # noqa: E402
from app.mock_simulator import LocalMockSimulator  # noqa: E402


def _build_topic_samples(telemetry: dict) -> dict[str, dict]:
    vehicle_state = telemetry["vehicle"]["state"]
    flight = vehicle_state["flight"]
    ship_state = dict(vehicle_state)
    ship_state["flight"] = {
        "state": flight["state"],
        "settings": flight["settings"],
    }

    weapons_payload = dict(telemetry["weapons"])
    weapons_payload["turret"] = telemetry["turret"]

    vitals = dict(telemetry["actor"]["vitals"])
    vitals["health_pct"] = 99.0
    vitals["oxygen_pct"] = 98.5
    vitals["hunger_pct"] = 88.0
    vitals["thirst_pct"] = 84.0
    vitals.update(telemetry["actor"]["environment"])

    return {
        "starcitizen/telemetry/ship/state": ship_state,
        "starcitizen/telemetry/ship/instruments": flight["instruments"],
        "starcitizen/telemetry/ship/weapons": weapons_payload,
        "starcitizen/telemetry/ship/force_feedback": telemetry["force_feedback"],
        "starcitizen/telemetry/pilot/vitals": vitals,
        "starcitizen/telemetry/pilot/state": telemetry["actor"]["state"],
        "starcitizen/telemetry/events": {
            "last_event": "ACTOR_ENTER_SEAT",
            "events": [{"type": "ACTOR_ENTER_SEAT"}],
            "timestamp": "2026-12-13T03:30:00Z",
        },
        "starcitizen/telemetry/bridge/state": {
            "connected": True,
            "game_connected": True,
            "patch_mode": telemetry["patch_mode"],
            "actions_supported": telemetry["patch_mode"] == "5.x",
            "source_mode": telemetry["source_mode"],
            "game_spawned": telemetry["game_spawned"],
            "frame_rate_hz": 5.0,
            "last_frame_ts": "2026-12-13T03:30:00Z",
        },
    }


def test_discovery_devices_and_identifiers() -> None:
    entities = build_discovery_configs(app_version="0.1.0")
    assert len(entities) > 80

    device_ids = set()
    unique_ids = set()
    default_ids = set()

    for ent in entities:
        assert ent.topic == f"homeassistant/{ent.domain}/sc_telemetry/{ent.entity_id}/config"
        p = ent.payload
        assert p["unique_id"] == f"telemetry_{ent.entity_id}"
        assert p["default_entity_id"] == f"{ent.domain}.{ent.entity_id}"
        assert p["availability_mode"] == "all"
        assert p["availability"]

        unique_ids.add(p["unique_id"])
        default_ids.add(p["default_entity_id"])
        for ident in p["device"]["identifiers"]:
            device_ids.add(ident)

    assert device_ids == {"sc_telemetry_active_ship", "sc_telemetry_pilot"}
    assert len(unique_ids) == len(entities)
    assert len(default_ids) == len(entities)


def test_discovery_availability_scopes() -> None:
    entities = {e.entity_id: e for e in build_discovery_configs()}

    # Diagnostics: status only
    for eid in (
        "sc_pilot_last_event",
        "sc_bridge_patch_mode",
        "sc_bridge_source_mode",
        "sc_bridge_game_connected",
        "sc_bridge_game_spawned",
    ):
        topics = [a["topic"] for a in entities[eid].payload["availability"]]
        assert topics == ["starcitizen/telemetry/status"]

    # Ship command entity
    ship_cmd_topics = [a["topic"] for a in entities["sc_cmd_ship_lights"].payload["availability"]]
    assert ship_cmd_topics == [
        "starcitizen/telemetry/status",
        "starcitizen/telemetry/bridge/availability",
        "starcitizen/telemetry/ship/availability",
        "starcitizen/telemetry/actions/availability",
    ]

    # Pilot command entity
    pilot_cmd_topics = [a["topic"] for a in entities["sc_cmd_pilot_exit_seat"].payload["availability"]]
    assert pilot_cmd_topics == [
        "starcitizen/telemetry/status",
        "starcitizen/telemetry/bridge/availability",
        "starcitizen/telemetry/pilot/availability",
        "starcitizen/telemetry/actions/availability",
    ]


def test_discovery_contains_all_allowlisted_commands() -> None:
    allowlist = load_actions_allowlist()
    entities = {e.entity_id: e for e in build_discovery_configs(allowlist=allowlist)}

    for action_name, spec in allowlist["actions"].items():
        ha = spec["ha_entity"]
        eid = ha["entity_id"]
        assert eid in entities
        ent = entities[eid]
        assert ent.domain == ha["domain"]
        assert ent.payload["command_topic"] == f"starcitizen/telemetry/command/{action_name}"

    assert entities["sc_cmd_ship_power_all"].domain == "button"
    assert entities["sc_cmd_pilot_exit_seat"].domain == "button"
    switches = [e for e in entities.values() if e.domain == "switch"]
    assert len(switches) >= 9


def test_discovery_jinja_templates_full_and_null_safe() -> None:
    native_env = NativeEnvironment()
    str_env = Environment()
    entities = build_discovery_configs()

    # 1. Full 5.x frame
    sim_5x = LocalMockSimulator(patch_mode="5.x")
    samples_5x = _build_topic_samples(sim_5x.build_frame())
    samples_5x["starcitizen/telemetry/ship/state"]["shields"] = {
        "level": 0.753,
        "faces": [0.8, 0.7, 0.75, 0.76],
    }

    rendered_by_id: dict[str, object] = {}
    for ent in entities:
        p = ent.payload
        if "value_template" in p:
            sample = samples_5x[p["state_topic"]]
            res = native_env.from_string(p["value_template"]).render(value_json=sample)
            rendered_by_id[ent.entity_id] = res
        if "json_attributes_template" in p:
            sample = samples_5x[p["json_attributes_topic"]]
            raw_attrs = str_env.from_string(p["json_attributes_template"]).render(value_json=sample)
            parsed_attrs = json.loads(raw_attrs)
            assert isinstance(parsed_attrs, dict)

    # Verify 0..1 -> % conversions
    assert rendered_by_id["sc_ship_shields_level"] == 75.3
    assert rendered_by_id["sc_ship_health"] == 98.0
    assert rendered_by_id["sc_ship_boost_reserves"] == 100.0
    assert rendered_by_id["sc_pilot_health"] == 99.0

    # 2. Sparse / 4.x / null optional subfields must evaluate cleanly without errors
    sparse_samples = {
        "starcitizen/telemetry/ship/state": {
            "name": "AEGS_Avenger_Titan",
            "raw_name": None,
            "class_name": "AEGS_Avenger_Titan",
            "manufacturer": "Aegis Dynamics",
            "type": "SPACESHIP",
            "lights_enabled": False,
            "doors": None,
            "annunciators": None,
            "flight": None,
            "power": None,
            "shields": None,
            "health": None,
            "master_mode": None,
        },
        "starcitizen/telemetry/ship/instruments": {
            "speed": 0.0,
            "hydrogen_fuel": 0.5,
            "quantum_fuel": 0.5,
            "g_meter": None,
            "boost": {"engaged": False, "output": 0.0, "reserves": 1.0, "critical": False},
            "altitude": None,
            "radar_altitude": None,
            "vertical_speed_indicator": 0.0,
            "atmospheric_density": 0.0,
            "heading": 0.0,
        },
        "starcitizen/telemetry/ship/weapons": {
            "settings": None,
            "preset_index": 0,
            "preset_name": "",
            "weapons": [],
            "countermeasures": [],
            "turret": None,
        },
        "starcitizen/telemetry/ship/force_feedback": {
            "angular": None,
            "linear": None,
            "gunfire": 0.0,
            "stick_shaker": 0.0,
        },
        "starcitizen/telemetry/pilot/vitals": {
            "health": {"current": 0.0, "max": 0.0},
            "oxygen": {"current": 0.0, "max": 0.0},
            "hunger": {"current": 0.0, "max": 0.0},
            "thirst": {"current": 0.0, "max": 0.0},
            "health_pct": None,
            "oxygen_pct": None,
            "hunger_pct": None,
            "thirst_pct": None,
            "body_temperature": {"current": 37.0, "max": 42.0},
            "heart_rate": 65.0,
            "gravity": 0.0,
            "pressure": 0.0,
            "intoxication_level": 0,
            "external_temperature": None,
            "ambient_radiation_rate": 0.0,
            "breathable_atmosphere": False,
        },
        "starcitizen/telemetry/pilot/state": {
            "locomotion": "ON_FOOT",
            "crew_role": "UNSPECIFIED",
            "seat_name": "",
            "uec_balance": None,
        },
        "starcitizen/telemetry/events": {
            "last_event": "ACTOR_SPAWN",
            "events": [{"type": "ACTOR_SPAWN"}],
            "timestamp": "2026-12-13T03:30:00Z",
        },
        "starcitizen/telemetry/bridge/state": {
            "connected": True,
            "game_connected": True,
            "patch_mode": "4.x",
            "actions_supported": False,
            "source_mode": "live",
            "game_spawned": True,
            "frame_rate_hz": 5.0,
            "last_frame_ts": "2026-12-13T03:30:00Z",
        },
    }

    sparse_rendered: dict[str, object] = {}
    for ent in entities:
        p = ent.payload
        if "value_template" in p:
            sample = sparse_samples[p["state_topic"]]
            sparse_rendered[ent.entity_id] = native_env.from_string(p["value_template"]).render(
                value_json=sample
            )
        if "json_attributes_template" in p:
            sample = sparse_samples[p["json_attributes_topic"]]
            raw_attrs = str_env.from_string(p["json_attributes_template"]).render(value_json=sample)
            assert isinstance(json.loads(raw_attrs), dict)

    assert sparse_rendered["sc_ship_shields_level"] is None
    assert sparse_rendered["sc_ship_health"] is None
    assert sparse_rendered["sc_ship_altitude"] is None
    assert sparse_rendered["sc_ship_g_force"] is None
    assert sparse_rendered["sc_ship_countermeasure_decoy"] == 0
    assert sparse_rendered["sc_pilot_health"] is None
    assert sparse_rendered["sc_pilot_external_temperature"] is None
    assert sparse_rendered["sc_pilot_uec_balance"] is None
