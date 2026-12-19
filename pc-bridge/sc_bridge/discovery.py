"""Self-contained Home Assistant MQTT Discovery payload builder for pc-bridge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import __version__
from .allowlist import resolve_contract_dir, validate_mqtt_segment, validate_topic_prefix

TOPIC_PREFIX = validate_topic_prefix("starcitizen/telemetry")

_SHIP_AVAILABILITY = ("status", "bridge/availability", "ship/availability")
_PILOT_AVAILABILITY = ("status", "bridge/availability", "pilot/availability")
_DIAG_AVAILABILITY = ("status",)


def _device_active_ship(app_version: str) -> dict[str, Any]:
    return {
        "identifiers": ["sc_telemetry_active_ship"],
        "name": "Star Citizen Active Ship",
        "manufacturer": "Cloud Imperium Games",
        "model": "Active Vehicle",
        "sw_version": app_version,
    }


def _device_pilot(app_version: str) -> dict[str, Any]:
    return {
        "identifiers": ["sc_telemetry_pilot"],
        "name": "Star Citizen Pilot",
        "manufacturer": "Cloud Imperium Games",
        "model": "Pilot & Actor",
        "sw_version": app_version,
    }


def _availability_block(scopes: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    return [
        {
            "topic": f"{TOPIC_PREFIX}/{scope}",
            "payload_available": "online",
            "payload_not_available": "offline",
        }
        for scope in scopes
    ]


def _make_config(
    *,
    domain: str,
    entity_id: str,
    name: str,
    device: dict[str, Any],
    availability_scopes: tuple[str, ...] | list[str],
    state_topic: str | None = None,
    value_template: str | None = None,
    icon: str | None = None,
    unit_of_measurement: str | None = None,
    device_class: str | None = None,
    state_class: str | None = None,
    entity_category: str | None = None,
    json_attributes_topic: str | None = None,
    json_attributes_template: str | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    validate_mqtt_segment(domain, label="domain")
    validate_mqtt_segment(entity_id, label="entity_id")
    topic = f"homeassistant/{domain}/sc_telemetry/{entity_id}/config"
    payload: dict[str, Any] = {
        "name": name,
        "unique_id": f"telemetry_{entity_id}",
        "default_entity_id": f"{domain}.{entity_id}",
        "device": device,
        "availability_mode": "all",
        "availability": _availability_block(availability_scopes),
    }
    if state_topic is not None:
        payload["state_topic"] = state_topic
    if value_template is not None:
        payload["value_template"] = value_template
    if icon is not None:
        payload["icon"] = icon
    if unit_of_measurement is not None:
        payload["unit_of_measurement"] = unit_of_measurement
    if device_class is not None:
        payload["device_class"] = device_class
    if state_class is not None:
        payload["state_class"] = state_class
    if entity_category is not None:
        payload["entity_category"] = entity_category
    if json_attributes_topic is not None:
        payload["json_attributes_topic"] = json_attributes_topic
    if json_attributes_template is not None:
        payload["json_attributes_template"] = json_attributes_template
    if domain == "binary_sensor":
        payload["payload_on"] = "ON"
        payload["payload_off"] = "OFF"
    if extra:
        payload.update(extra)
    return topic, payload


def build_discovery_configs(
    *,
    app_version: str = __version__,
    allowlist_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Build retained Home Assistant MQTT Discovery payloads keyed by config topic."""
    ship_dev = _device_active_ship(app_version)
    pilot_dev = _device_pilot(app_version)

    ship_state_topic = f"{TOPIC_PREFIX}/ship/state"
    ship_inst_topic = f"{TOPIC_PREFIX}/ship/instruments"
    ship_weapons_topic = f"{TOPIC_PREFIX}/ship/weapons"
    ship_ffb_topic = f"{TOPIC_PREFIX}/ship/force_feedback"
    pilot_vitals_topic = f"{TOPIC_PREFIX}/pilot/vitals"
    pilot_state_topic = f"{TOPIC_PREFIX}/pilot/state"
    events_topic = f"{TOPIC_PREFIX}/events"
    bridge_state_topic = f"{TOPIC_PREFIX}/bridge/state"
    game_state_topic = f"{TOPIC_PREFIX}/game/state"

    configs: dict[str, dict[str, Any]] = {}

    def add(topic: str, cfg: dict[str, Any]) -> None:
        configs[topic] = cfg

    # --- Ship Identity & Status ---
    for entity_id, name, field_name, icon in (
        ("sc_ship_name", "Ship Name", "name", "mdi:rocket"),
        ("sc_ship_class", "Ship Class", "class_name", "mdi:tag"),
        ("sc_ship_manufacturer", "Ship Manufacturer", "manufacturer", "mdi:factory"),
        ("sc_ship_type", "Ship Type", "type", "mdi:shape"),
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=entity_id,
                name=name,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ value_json.{field_name} if "
                    f"(value_json.{field_name} is defined and value_json.{field_name} is not none) "
                    f"else None }}}}"
                ),
                icon=icon,
            )
        )

    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_doors_open",
            name="Doors Open State",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_state_topic,
            value_template=(
                "{{ value_json.doors.open_state if "
                "(value_json.doors is defined and value_json.doors is mapping "
                "and value_json.doors.open_state is defined and value_json.doors.open_state is not none) "
                "else None }}"
            ),
            icon="mdi:door",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_doors_lock",
            name="Doors Lock State",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_state_topic,
            value_template=(
                "{{ value_json.doors.lock_state if "
                "(value_json.doors is defined and value_json.doors is mapping "
                "and value_json.doors.lock_state is defined and value_json.doors.lock_state is not none) "
                "else None }}"
            ),
            icon="mdi:lock",
        )
    )
    for eid, name, key, icon in (
        ("sc_ship_gear_state", "Landing Gear State", "gear", "mdi:airplane-landing"),
        ("sc_ship_vtol_state", "VTOL State", "vtol", "mdi:helicopter"),
        ("sc_ship_transformation_state", "Transformation State", "transformation", "mdi:swap-horizontal"),
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=eid,
                name=name,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ value_json.flight.state.{key} if "
                    f"(value_json.flight is defined and value_json.flight is mapping "
                    f"and value_json.flight.state is defined and value_json.flight.state is mapping "
                    f"and value_json.flight.state.{key} is defined and value_json.flight.state.{key} is not none) "
                    f"else None }}}}"
                ),
                icon=icon,
            )
        )

    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_master_mode",
            name="Master Mode",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_state_topic,
            value_template=(
                "{{ value_json.master_mode.mode if "
                "(value_json.master_mode is defined and value_json.master_mode is mapping "
                "and value_json.master_mode.mode is defined and value_json.master_mode.mode is not none) "
                "else None }}"
            ),
            icon="mdi:compass",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_weapon_preset",
            name="Weapon Preset",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_weapons_topic,
            value_template=(
                "{{ value_json.preset_name if "
                "(value_json.preset_name is defined and value_json.preset_name is not none) "
                "else None }}"
            ),
            icon="mdi:target",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_countermeasure_decoy",
            name="Countermeasure Decoys",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_weapons_topic,
            value_template=(
                "{{ (value_json.countermeasures | selectattr('type', 'equalto', 'DECOY') | map(attribute='amount') | sum) "
                "if (value_json.countermeasures is defined and value_json.countermeasures is sequence "
                "and value_json.countermeasures is not string) else None }}"
            ),
            icon="mdi:flare",
            state_class="measurement",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_countermeasure_noise",
            name="Countermeasure Noise",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_weapons_topic,
            value_template=(
                "{{ (value_json.countermeasures | selectattr('type', 'equalto', 'NOISE') | map(attribute='amount') | sum) "
                "if (value_json.countermeasures is defined and value_json.countermeasures is sequence "
                "and value_json.countermeasures is not string) else None }}"
            ),
            icon="mdi:blur",
            state_class="measurement",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_weapons_summary",
            name="Weapons Summary",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_weapons_topic,
            value_template=(
                "{{ ((value_json.weapons | selectattr('ready_to_fire', 'equalto', true) | list | length) "
                "~ '/' ~ (value_json.weapons | length)) "
                "if (value_json.weapons is defined and value_json.weapons is sequence "
                "and value_json.weapons is not string) else None }}"
            ),
            icon="mdi:ammunition",
            json_attributes_topic=ship_weapons_topic,
            json_attributes_template=(
                "{{ ({'weapons': value_json.weapons, "
                "'preset_index': (value_json.preset_index if value_json.preset_index is defined else None)} | tojson) "
                "if (value_json.weapons is defined and value_json.weapons is sequence "
                "and value_json.weapons is not string) else ({} | tojson) }}"
            ),
        )
    )

    # --- Ship Numeric Instruments & Gauges ---
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_speed",
            name="Ship Speed",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template="{{ (value_json.speed | round(1)) if (value_json.speed is defined and value_json.speed is not none) else None }}",
            unit_of_measurement="m/s",
            device_class="speed",
            state_class="measurement",
            icon="mdi:speedometer",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_vertical_speed",
            name="Vertical Speed",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template=(
                "{{ (value_json.vertical_speed_indicator | round(1)) if "
                "(value_json.vertical_speed_indicator is defined and value_json.vertical_speed_indicator is not none) "
                "else None }}"
            ),
            unit_of_measurement="m/s",
            device_class="speed",
            state_class="measurement",
            icon="mdi:altimeter",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_altitude",
            name="Altitude",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template="{{ (value_json.altitude | round(1)) if (value_json.altitude is defined and value_json.altitude is not none) else None }}",
            unit_of_measurement="m",
            device_class="distance",
            state_class="measurement",
            icon="mdi:elevation-rise",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_radar_altitude",
            name="Radar Altitude",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template="{{ (value_json.radar_altitude | round(1)) if (value_json.radar_altitude is defined and value_json.radar_altitude is not none) else None }}",
            unit_of_measurement="m",
            device_class="distance",
            state_class="measurement",
            icon="mdi:radar",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_heading",
            name="Heading",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template="{{ (value_json.heading | round(1)) if (value_json.heading is defined and value_json.heading is not none) else None }}",
            unit_of_measurement="°",
            state_class="measurement",
            icon="mdi:compass-outline",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_atmospheric_density",
            name="Atmospheric Density",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template=(
                "{{ (value_json.atmospheric_density | round(3)) if "
                "(value_json.atmospheric_density is defined and value_json.atmospheric_density is not none) "
                "else None }}"
            ),
            unit_of_measurement="kg/m³",
            state_class="measurement",
            icon="mdi:weather-windy",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_hydrogen_fuel",
            name="Hydrogen Fuel",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template="{{ ((value_json.hydrogen_fuel * 100) | round(1)) if (value_json.hydrogen_fuel is defined and value_json.hydrogen_fuel is not none) else None }}",
            unit_of_measurement="%",
            state_class="measurement",
            icon="mdi:gas-cylinder",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_quantum_fuel",
            name="Quantum Fuel",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template="{{ ((value_json.quantum_fuel * 100) | round(1)) if (value_json.quantum_fuel is defined and value_json.quantum_fuel is not none) else None }}",
            unit_of_measurement="%",
            state_class="measurement",
            icon="mdi:atom",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_g_force",
            name="G-Force",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template=(
                "{{ (value_json.g_meter.current | round(2)) if "
                "(value_json.g_meter is defined and value_json.g_meter is mapping "
                "and value_json.g_meter.current is defined and value_json.g_meter.current is not none) "
                "else None }}"
            ),
            unit_of_measurement="G",
            state_class="measurement",
            icon="mdi:gauge",
            json_attributes_topic=ship_inst_topic,
            json_attributes_template=(
                "{{ ({'max': value_json.g_meter.max} | tojson) if "
                "(value_json.g_meter is defined and value_json.g_meter is mapping and value_json.g_meter.max is defined) "
                "else ({} | tojson) }}"
            ),
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_boost_output",
            name="Boost Output",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template=(
                "{{ ((value_json.boost.output * 100) | round(1)) if "
                "(value_json.boost is defined and value_json.boost is mapping "
                "and value_json.boost.output is defined and value_json.boost.output is not none) "
                "else None }}"
            ),
            unit_of_measurement="%",
            state_class="measurement",
            icon="mdi:rocket",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_boost_reserves",
            name="Boost Reserves",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_inst_topic,
            value_template=(
                "{{ ((value_json.boost.reserves * 100) | round(1)) if "
                "(value_json.boost is defined and value_json.boost is mapping "
                "and value_json.boost.reserves is defined and value_json.boost.reserves is not none) "
                "else None }}"
            ),
            unit_of_measurement="%",
            state_class="measurement",
            icon="mdi:battery-high",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_shields_level",
            name="Shields Level",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_state_topic,
            value_template=(
                "{{ ((value_json.shields.level * 100) | round(1)) if "
                "(value_json.shields is defined and value_json.shields is mapping "
                "and value_json.shields.level is defined and value_json.shields.level is not none) "
                "else None }}"
            ),
            unit_of_measurement="%",
            state_class="measurement",
            icon="mdi:shield",
            json_attributes_topic=ship_state_topic,
            json_attributes_template=(
                "{{ ({'faces': value_json.shields.faces} | tojson) if "
                "(value_json.shields is defined and value_json.shields is mapping and value_json.shields.faces is defined) "
                "else ({} | tojson) }}"
            ),
        )
    )
    for face_idx, (face_key, face_label) in enumerate(
        (("front", "Front Shield"), ("back", "Back Shield"), ("left", "Left Shield"), ("right", "Right Shield"))
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=f"sc_ship_shield_{face_key}",
                name=face_label,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ ((value_json.shields.faces[{face_idx}] * 100) | round(1)) if "
                    f"(value_json.shields is defined and value_json.shields is mapping "
                    f"and value_json.shields.faces is sequence and (value_json.shields.faces | length) > {face_idx}) "
                    f"else None }}}}"
                ),
                unit_of_measurement="%",
                state_class="measurement",
                icon="mdi:shield-half-full",
            )
        )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_health",
            name="Ship Hull Health",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_state_topic,
            value_template="{{ ((value_json.health * 100) | round(1)) if (value_json.health is defined and value_json.health is not none) else None }}",
            unit_of_measurement="%",
            state_class="measurement",
            icon="mdi:heart-pulse",
        )
    )
    for eid, name, tpl, unit, dclass, sclass, icon in (
        ("sc_ship_qt_state", "Quantum Travel State", "{{ value_json.quantum_travel.state if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.state is not none) else None }}", None, None, None, "mdi:transit-connection-variant"),
        ("sc_ship_qt_spool", "Quantum Spool", "{{ ((value_json.quantum_travel.spool_ratio * 100) | round(1)) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.spool_ratio is not none) else None }}", "%", None, "measurement", "mdi:atom"),
        ("sc_ship_qt_calibration", "Quantum Calibration", "{{ ((value_json.quantum_travel.calibration_ratio * 100) | round(1)) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.calibration_ratio is not none) else None }}", "%", None, "measurement", "mdi:crosshairs-gps"),
        ("sc_ship_qt_destination", "Quantum Destination", "{{ value_json.quantum_travel.destination.display_name if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.destination is mapping and value_json.quantum_travel.destination.display_name) else None }}", None, None, None, "mdi:map-marker-distance"),
        ("sc_ship_qt_eta", "Quantum ETA", "{{ (value_json.quantum_travel.eta_seconds | round(0) | int) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.eta_seconds is not none) else None }}", "s", "duration", "measurement", "mdi:timer-outline"),
        ("sc_ship_qt_remaining_distance", "Quantum Distance Remaining", "{{ (value_json.quantum_travel.remaining_distance_m | round(0)) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.remaining_distance_m is not none) else None }}", "m", "distance", "measurement", "mdi:map-marker-path"),
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=eid,
                name=name,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=tpl,
                unit_of_measurement=unit,
                device_class=dclass,
                state_class=sclass,
                icon=icon,
            )
        )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_ffb_gunfire",
            name="Force Feedback Gunfire",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_ffb_topic,
            value_template="{{ (value_json.gunfire | round(3)) if (value_json.gunfire is defined and value_json.gunfire is not none) else None }}",
            state_class="measurement",
            icon="mdi:vibrate",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_ship_ffb_stick_shaker",
            name="Force Feedback Stick Shaker",
            device=ship_dev,
            availability_scopes=_SHIP_AVAILABILITY,
            state_topic=ship_ffb_topic,
            value_template="{{ (value_json.stick_shaker | round(3)) if (value_json.stick_shaker is defined and value_json.stick_shaker is not none) else None }}",
            state_class="measurement",
            icon="mdi:vibrate",
            json_attributes_topic=ship_ffb_topic,
            json_attributes_template=(
                "{{ ({'angular': value_json.angular, 'linear': value_json.linear} | tojson) "
                "if (value_json is mapping and value_json.angular is defined and value_json.linear is defined) "
                "else ({} | tojson) }}"
            ),
        )
    )

    # --- Annunciators ---
    for ann in ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl"):
        add(
            *_make_config(
                domain="sensor",
                entity_id=f"sc_ship_annunciator_{ann}",
                name=f"Annunciator {ann.upper()}",
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ value_json.annunciators.{ann} if "
                    f"(value_json.annunciators is defined and value_json.annunciators is mapping "
                    f"and value_json.annunciators.{ann} is defined and value_json.annunciators.{ann} is not none) "
                    f"else None }}}}"
                ),
                icon="mdi:alarm-light",
            )
        )

    # --- Ship Binary Sensors (null-safe: return None when optional parent/field is absent or null) ---
    ship_binaries = [
        (
            "sc_ship_landed",
            "Landed",
            ship_state_topic,
            (
                "{{ ('ON' if value_json.flight.state.is_landed else 'OFF') if "
                "(value_json.flight is defined and value_json.flight is mapping "
                "and value_json.flight.state is defined and value_json.flight.state is mapping "
                "and value_json.flight.state.is_landed is defined and value_json.flight.state.is_landed is not none) "
                "else None }}"
            ),
            "mdi:airplane-landing",
            None,
        ),
        (
            "sc_ship_lights",
            "Exterior Lights",
            ship_state_topic,
            (
                "{{ ('ON' if value_json.lights_enabled else 'OFF') if "
                "(value_json.lights_enabled is defined and value_json.lights_enabled is not none) "
                "else None }}"
            ),
            "mdi:car-light-high",
            None,
        ),
        (
            "sc_ship_boost_engaged",
            "Boost Engaged",
            ship_inst_topic,
            (
                "{{ ('ON' if value_json.boost.engaged else 'OFF') if "
                "(value_json.boost is defined and value_json.boost is mapping "
                "and value_json.boost.engaged is defined and value_json.boost.engaged is not none) "
                "else None }}"
            ),
            "mdi:rocket",
            None,
        ),
        (
            "sc_ship_boost_critical",
            "Boost Critical",
            ship_inst_topic,
            (
                "{{ ('ON' if value_json.boost.critical else 'OFF') if "
                "(value_json.boost is defined and value_json.boost is mapping "
                "and value_json.boost.critical is defined and value_json.boost.critical is not none) "
                "else None }}"
            ),
            "mdi:alert",
            "problem",
        ),
        (
            "sc_ship_master_mode_spooled",
            "Master Mode Spooled",
            ship_state_topic,
            (
                "{{ ('ON' if value_json.master_mode.spooled else 'OFF') if "
                "(value_json.master_mode is defined and value_json.master_mode is mapping "
                "and value_json.master_mode.spooled is defined and value_json.master_mode.spooled is not none) "
                "else None }}"
            ),
            "mdi:flash",
            None,
        ),
        (
            "sc_ship_turret_light_amp",
            "Turret Light Amplification",
            ship_weapons_topic,
            (
                "{{ ('ON' if value_json.turret.light_amplification else 'OFF') if "
                "(value_json.turret is defined and value_json.turret is mapping "
                "and value_json.turret.light_amplification is defined and value_json.turret.light_amplification is not none) "
                "else None }}"
            ),
            "mdi:brightness-6",
            None,
        ),
        (
            "sc_ship_flight_light_amp",
            "Flight Light Amplification",
            ship_state_topic,
            (
                "{{ ('ON' if value_json.flight.settings.flight_light_amplification else 'OFF') if "
                "(value_json.flight is defined and value_json.flight is mapping "
                "and value_json.flight.settings is defined and value_json.flight.settings is mapping "
                "and value_json.flight.settings.flight_light_amplification is defined "
                "and value_json.flight.settings.flight_light_amplification is not none) "
                "else None }}"
            ),
            "mdi:brightness-6",
            None,
        ),
    ]
    for eid, name, topic, tpl, icon, dclass in ship_binaries:
        add(
            *_make_config(
                domain="binary_sensor",
                entity_id=eid,
                name=name,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=topic,
                value_template=tpl,
                icon=icon,
                device_class=dclass,
            )
        )

    # Power binary sensors
    for pkey, pname in (
        ("powerplants", "Powerplants"),
        ("engines", "Engines"),
        ("weapons", "Weapons"),
        ("coolers", "Coolers"),
        ("life_support", "Life Support"),
        ("gravity_generators", "Gravity Generators"),
        ("sensors", "Sensors"),
        ("shield_generators", "Shield Generators"),
        ("shield_emitters", "Shield Emitters"),
    ):
        add(
            *_make_config(
                domain="binary_sensor",
                entity_id=f"sc_ship_power_{pkey}",
                name=f"Power {pname}",
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ ('ON' if value_json.power.{pkey} else 'OFF') if "
                    f"(value_json.power is defined and value_json.power is mapping "
                    f"and value_json.power.{pkey} is defined and value_json.power.{pkey} is not none) "
                    f"else None }}}}"
                ),
                device_class="power",
                icon="mdi:power-plug",
            )
        )

    # IFCS Availability flight settings
    for eid, sname, fkey in (
        ("sc_ship_ifcs_coupled", "IFCS Coupled", "ifcs_coupled"),
        ("sc_ship_ifcs_esp", "IFCS ESP", "ifcs_esp"),
        ("sc_ship_ifcs_gravity_comp", "IFCS Gravity Compensation", "ifcs_gravity_compensation"),
        ("sc_ship_ifcs_g_safe", "IFCS G-Safe", "ifcs_g_safe"),
        ("sc_ship_ifcs_cruise_mode", "IFCS Cruise Mode", "ifcs_cruise_mode"),
        ("sc_ship_ifcs_speed_limiter", "IFCS Speed Limiter", "ifcs_speed_limiter"),
        ("sc_ship_ifcs_proximity_assist", "IFCS Proximity Assist", "ifcs_proximity_assist"),
        (
            "sc_ship_ifcs_proximity_assist_landing",
            "IFCS Landing Proximity Assist",
            "ifcs_proximity_assist_landing",
        ),
        ("sc_ship_ifcs_stability", "IFCS Stability", "ifcs_stability"),
        ("sc_ship_ifcs_core", "IFCS Core", "ifcs_core"),
        ("sc_ship_ifcs_wind_comp", "IFCS Wind Compensation", "ifcs_wind_compensation"),
        ("sc_ship_ifcs_command_behaviour", "IFCS Command Behaviour", "ifcs_command_behaviour"),
    ):
        add(
            *_make_config(
                domain="binary_sensor",
                entity_id=eid,
                name=sname,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ ('ON' if value_json.flight.settings.{fkey}.active else 'OFF') if "
                    f"(value_json.flight is defined and value_json.flight is mapping "
                    f"and value_json.flight.settings is defined and value_json.flight.settings is mapping "
                    f"and value_json.flight.settings.{fkey} is defined and value_json.flight.settings.{fkey} is mapping "
                    f"and value_json.flight.settings.{fkey}.active is defined "
                    f"and value_json.flight.settings.{fkey}.active is not none) else None }}}}"
                ),
                json_attributes_topic=ship_state_topic,
                json_attributes_template=(
                    f"{{{{ ({{'enabled': value_json.flight.settings.{fkey}.enabled}} | tojson) if "
                    f"(value_json.flight is defined and value_json.flight is mapping "
                    f"and value_json.flight.settings is defined and value_json.flight.settings is mapping "
                    f"and value_json.flight.settings.{fkey} is defined and value_json.flight.settings.{fkey} is mapping "
                    f"and value_json.flight.settings.{fkey}.enabled is defined) else ({{}} | tojson) }}}}"
                ),
                icon="mdi:tune",
            )
        )

    # Boolean flight settings
    for eid, sname, fkey in (
        ("sc_ship_spacebreak_boost", "Spacebrake Enables Boost", "ifcs_spacebreak_enables_boost"),
        ("sc_ship_g_safe_disabled_by_boost", "G-Safe Disabled By Boost", "ifcs_g_safe_disabled_by_boost"),
        ("sc_ship_adv_hud_scm", "Advanced HUD SCM", "advanced_hud_enabled_scm"),
        ("sc_ship_adv_hud_nav", "Advanced HUD NAV", "advanced_hud_enabled_nav"),
        ("sc_ship_adv_hud_labels", "Advanced HUD Labels", "advanced_hud_labels"),
        ("sc_ship_course_prediction", "Course Prediction", "course_prediction"),
    ):
        add(
            *_make_config(
                domain="binary_sensor",
                entity_id=eid,
                name=sname,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_state_topic,
                value_template=(
                    f"{{{{ ('ON' if value_json.flight.settings.{fkey} else 'OFF') if "
                    f"(value_json.flight is defined and value_json.flight is mapping "
                    f"and value_json.flight.settings is defined and value_json.flight.settings is mapping "
                    f"and value_json.flight.settings.{fkey} is defined "
                    f"and value_json.flight.settings.{fkey} is not none) else None }}}}"
                ),
                icon="mdi:hud",
            )
        )

    # Weapons settings binary sensors
    for eid, sname, wkey in (
        ("sc_ship_weapons_gimbals_locked", "Weapons Gimbals Locked", "gimbals_locked"),
        ("sc_ship_weapons_staggered_fire", "Weapons Staggered Fire", "staggered_fire"),
        ("sc_ship_weapons_precision_lines", "Weapons Precision Lines", "precision_lines"),
        ("sc_ship_weapons_magnified_ui", "Weapons Magnified UI", "magnified_ui"),
        ("sc_ship_weapons_lag_pips", "Weapons Lag Pips", "use_lag_pips"),
        ("sc_ship_weapons_single_pips", "Weapons Single Pips", "use_single_pips"),
        ("sc_ship_weapons_fading_pips", "Weapons Fading Pips", "use_fading_pips"),
        (
            "sc_ship_weapons_fallback_convergence",
            "Weapons Fallback Convergence",
            "fallback_convergence_distance",
        ),
    ):
        add(
            *_make_config(
                domain="binary_sensor",
                entity_id=eid,
                name=sname,
                device=ship_dev,
                availability_scopes=_SHIP_AVAILABILITY,
                state_topic=ship_weapons_topic,
                value_template=(
                    f"{{{{ ('ON' if value_json.settings.{wkey} else 'OFF') if "
                    f"(value_json.settings is defined and value_json.settings is mapping "
                    f"and value_json.settings.{wkey} is defined and value_json.settings.{wkey} is not none) "
                    f"else None }}}}"
                ),
                icon="mdi:crosshairs-gps",
            )
        )

    # --- Pilot Vitals & Environment ---
    for eid, name, pct_key, raw_key, icon in (
        ("sc_pilot_health", "Pilot Health", "health_pct", "health", "mdi:heart"),
        ("sc_pilot_oxygen", "Pilot Oxygen", "oxygen_pct", "oxygen", "mdi:lungs"),
        ("sc_pilot_hunger", "Pilot Hunger", "hunger_pct", "hunger", "mdi:food-apple"),
        ("sc_pilot_thirst", "Pilot Thirst", "thirst_pct", "thirst", "mdi:cup-water"),
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=eid,
                name=name,
                device=pilot_dev,
                availability_scopes=_PILOT_AVAILABILITY,
                state_topic=pilot_vitals_topic,
                value_template=(
                    f"{{{{ (value_json.{pct_key} | round(1)) if "
                    f"(value_json.{pct_key} is defined and value_json.{pct_key} is not none) else None }}}}"
                ),
                unit_of_measurement="%",
                state_class="measurement",
                icon=icon,
                json_attributes_topic=pilot_vitals_topic,
                json_attributes_template=(
                    f"{{{{ (value_json.{raw_key} | tojson) if "
                    f"(value_json.{raw_key} is defined and value_json.{raw_key} is mapping) else ({{}} | tojson) }}}}"
                ),
            )
        )

    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_pilot_body_temperature",
            name="Pilot Body Temperature",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_vitals_topic,
            value_template=(
                "{{ (value_json.body_temperature.current | round(2)) if "
                "(value_json.body_temperature is defined and value_json.body_temperature is mapping "
                "and value_json.body_temperature.current is defined and value_json.body_temperature.current is not none) "
                "else None }}"
            ),
            unit_of_measurement="°C",
            device_class="temperature",
            state_class="measurement",
            icon="mdi:thermometer",
        )
    )
    for eid, name, key, unit, dclass, icon in (
        ("sc_pilot_heart_rate", "Pilot Heart Rate", "heart_rate", "bpm", None, "mdi:heart-pulse"),
        ("sc_pilot_gravity", "Local Gravity", "gravity", "G", None, "mdi:earth"),
        ("sc_pilot_pressure", "Ambient Pressure", "pressure", "atm", None, "mdi:gauge"),
        ("sc_pilot_intoxication_level", "Intoxication Level", "intoxication_level", None, None, "mdi:glass-cocktail"),
        ("sc_pilot_external_temperature", "External Temperature", "external_temperature", "°C", "temperature", "mdi:thermometer-lines"),
        ("sc_pilot_ambient_radiation_rate", "Ambient Radiation Rate", "ambient_radiation_rate", "rad/s", None, "mdi:radioactive"),
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=eid,
                name=name,
                device=pilot_dev,
                availability_scopes=_PILOT_AVAILABILITY,
                state_topic=pilot_vitals_topic,
                value_template=f"{{{{ value_json.{key} if (value_json.{key} is defined and value_json.{key} is not none) else None }}}}",
                unit_of_measurement=unit,
                device_class=dclass,
                state_class="measurement",
                icon=icon,
            )
        )

    add(
        *_make_config(
            domain="binary_sensor",
            entity_id="sc_pilot_breathable_atmosphere",
            name="Breathable Atmosphere",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_vitals_topic,
            value_template=(
                "{{ ('ON' if value_json.breathable_atmosphere else 'OFF') if "
                "(value_json.breathable_atmosphere is defined and value_json.breathable_atmosphere is not none) "
                "else None }}"
            ),
            icon="mdi:air-filter",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_pilot_locomotion",
            name="Pilot Locomotion",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_state_topic,
            value_template="{{ value_json.locomotion if (value_json.locomotion is defined and value_json.locomotion is not none) else None }}",
            icon="mdi:walk",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_pilot_crew_role",
            name="Pilot Crew Role",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_state_topic,
            value_template="{{ value_json.crew_role if (value_json.crew_role is defined and value_json.crew_role is not none) else None }}",
            icon="mdi:account-hard-hat",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_pilot_seat_name",
            name="Pilot Seat Name",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_state_topic,
            value_template="{{ value_json.seat_name if (value_json.seat_name is defined and value_json.seat_name is not none) else None }}",
            icon="mdi:seat",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_pilot_uec_balance",
            name="Pilot aUEC Balance",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_state_topic,
            value_template="{{ value_json.uec_balance if (value_json.uec_balance is defined and value_json.uec_balance is not none) else None }}",
            unit_of_measurement="aUEC",
            icon="mdi:cash",
        )
    )
    for eid, name, tpl, icon, sclass in (
        ("sc_pilot_operator_mode", "Operator Mode", "{{ value_json.operator_mode if (value_json.operator_mode is defined and value_json.operator_mode is not none) else None }}", "mdi:gamepad-variant", None),
        ("sc_pilot_location", "Location", "{{ value_json.location.hierarchy[-1].display_name if (value_json.location is defined and value_json.location is mapping and value_json.location.hierarchy is sequence and (value_json.location.hierarchy | length) > 0) else None }}", "mdi:map-marker", None),
        ("sc_pilot_star_system", "Star System", "{{ value_json.location.hierarchy[0].display_name if (value_json.location is defined and value_json.location is mapping and value_json.location.hierarchy is sequence and (value_json.location.hierarchy | length) > 0) else None }}", "mdi:orbit", None),
        ("sc_pilot_jurisdiction", "Jurisdiction", "{{ value_json.location.jurisdiction.display_name if (value_json.location is defined and value_json.location is mapping and value_json.location.jurisdiction is mapping and value_json.location.jurisdiction.display_name) else None }}", "mdi:scale-balance", None),
        ("sc_pilot_tracked_contract", "Tracked Contract", "{{ value_json.tracked_contract.details.title if (value_json.tracked_contract is defined and value_json.tracked_contract is mapping and value_json.tracked_contract.details is mapping and value_json.tracked_contract.details.title) else None }}", "mdi:clipboard-text", None),
        ("sc_pilot_contract_objective", "Contract Objective", "{{ value_json.tracked_contract.details.current_objective if (value_json.tracked_contract is defined and value_json.tracked_contract is mapping and value_json.tracked_contract.details is mapping and value_json.tracked_contract.details.current_objective) else None }}", "mdi:checkbox-marked-circle-outline", None),
        ("sc_pilot_crime_stat", "CrimeStat", "{{ value_json.crime_stat if (value_json.crime_stat is defined and value_json.crime_stat is not none) else None }}", "mdi:alert-decagram", "measurement"),
        ("sc_pilot_player_name", "Player Handle", "{{ value_json.player_name if (value_json.player_name is defined and value_json.player_name) else None }}", "mdi:account", None),
    ):
        add(
            *_make_config(
                domain="sensor",
                entity_id=eid,
                name=name,
                device=pilot_dev,
                availability_scopes=_PILOT_AVAILABILITY,
                state_topic=pilot_state_topic,
                value_template=tpl,
                icon=icon,
                state_class=sclass,
            )
        )
    add(
        *_make_config(
            domain="binary_sensor",
            entity_id="sc_pilot_armistice_zone",
            name="Armistice Zone",
            device=pilot_dev,
            availability_scopes=_PILOT_AVAILABILITY,
            state_topic=pilot_state_topic,
            value_template="{{ ('ON' if value_json.location.armistice_zone else 'OFF') if (value_json.location is defined and value_json.location is mapping and value_json.location.armistice_zone is not none) else None }}",
            icon="mdi:shield-lock-outline",
        )
    )

    # --- Game Session & Debug Stats ---
    for domain, eid, name, tpl, unit, sclass, icon in (
        ("sensor", "sc_game_state", "Game State", "{{ value_json.state if (value_json.state is defined and value_json.state is not none) else None }}", None, None, "mdi:controller"),
        ("binary_sensor", "sc_game_menu_open", "Pause Menu Open", "{{ ('ON' if value_json.menu_open else 'OFF') if (value_json.menu_open is defined and value_json.menu_open is not none) else None }}", None, None, "mdi:menu"),
        ("sensor", "sc_game_mode", "Game Mode", "{{ value_json.game_mode if (value_json.game_mode is defined and value_json.game_mode) else None }}", None, None, "mdi:gamepad-variant-outline"),
        ("sensor", "sc_game_fps", "Game FPS", "{{ (value_json.debug.fps | round(0) | int) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.fps is not none) else None }}", "fps", "measurement", "mdi:speedometer"),
        ("sensor", "sc_game_frame_time", "Game Frame Time", "{{ (value_json.debug.frame_time_ms | round(1)) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.frame_time_ms is not none) else None }}", "ms", "measurement", "mdi:timer"),
        ("sensor", "sc_game_vram_used", "Game VRAM Used", "{{ value_json.debug.vram.used_mb if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.vram is mapping and value_json.debug.vram.used_mb is not none) else None }}", "MiB", "measurement", "mdi:memory"),
        ("sensor", "sc_game_ping", "Game Ping", "{{ (value_json.debug.network.ping_ms | round(0) | int) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.network is mapping and value_json.debug.network.ping_ms is not none) else None }}", "ms", "measurement", "mdi:lan-pending"),
        ("sensor", "sc_game_packet_loss", "Packet Loss", "{{ (value_json.debug.network.packet_loss_percent | round(1)) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.network is mapping and value_json.debug.network.packet_loss_percent is not none) else None }}", "%", "measurement", "mdi:network-off-outline"),
        ("sensor", "sc_game_server_fps", "Server FPS", "{{ (value_json.debug.server.fps | round(1)) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.server is mapping and value_json.debug.server.fps is not none) else None }}", "fps", "measurement", "mdi:server"),
        ("sensor", "sc_game_shard_name", "Shard Name", "{{ value_json.debug.shard_name if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.shard_name) else None }}", None, None, "mdi:server-network"),
    ):
        add(
            *_make_config(
                domain=domain,
                entity_id=eid,
                name=name,
                device=pilot_dev,
                availability_scopes=_DIAG_AVAILABILITY,
                state_topic=game_state_topic,
                value_template=tpl,
                unit_of_measurement=unit,
                state_class=sclass,
                entity_category="diagnostic",
                icon=icon,
            )
        )

    # --- Events & Bridge Diagnostics ---
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_pilot_last_event",
            name="Pilot Last Event",
            device=pilot_dev,
            availability_scopes=_DIAG_AVAILABILITY,
            state_topic=events_topic,
            value_template="{{ value_json.last_event if (value_json.last_event is defined and value_json.last_event is not none) else None }}",
            icon="mdi:bell-outline",
            json_attributes_topic=events_topic,
            json_attributes_template=(
                "{{ ({'events': value_json.events, 'timestamp': (value_json.timestamp if value_json.timestamp is defined else None)} | tojson) "
                "if (value_json is mapping and value_json.events is defined) else ({} | tojson) }}"
            ),
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_bridge_connection_state",
            name="Bridge Connection State",
            device=pilot_dev,
            availability_scopes=_DIAG_AVAILABILITY,
            state_topic=bridge_state_topic,
            value_template="{{ value_json.connection_state if (value_json.connection_state is defined and value_json.connection_state is not none) else None }}",
            entity_category="diagnostic",
            icon="mdi:connection",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_bridge_sdk_version",
            name="Bridge SDK Version",
            device=pilot_dev,
            availability_scopes=_DIAG_AVAILABILITY,
            state_topic=bridge_state_topic,
            value_template="{{ value_json.sdk_version if (value_json.sdk_version is defined and value_json.sdk_version is not none) else None }}",
            entity_category="diagnostic",
            icon="mdi:tag-outline",
        )
    )
    add(
        *_make_config(
            domain="sensor",
            entity_id="sc_bridge_source_mode",
            name="Bridge Source Mode",
            device=pilot_dev,
            availability_scopes=_DIAG_AVAILABILITY,
            state_topic=bridge_state_topic,
            value_template="{{ value_json.source_mode if (value_json.source_mode is defined and value_json.source_mode is not none) else None }}",
            entity_category="diagnostic",
            icon="mdi:source-branch",
        )
    )
    add(
        *_make_config(
            domain="binary_sensor",
            entity_id="sc_bridge_game_connected",
            name="Game Connected",
            device=pilot_dev,
            availability_scopes=_DIAG_AVAILABILITY,
            state_topic=bridge_state_topic,
            value_template=(
                "{{ ('ON' if value_json.game_connected else 'OFF') if "
                "(value_json.game_connected is defined and value_json.game_connected is not none) "
                "else (('ON' if value_json.connected else 'OFF') if "
                "(value_json.connected is defined and value_json.connected is not none) else None) }}"
            ),
            device_class="connectivity",
            entity_category="diagnostic",
            icon="mdi:lan-connect",
        )
    )
    add(
        *_make_config(
            domain="binary_sensor",
            entity_id="sc_bridge_game_spawned",
            name="Game Spawned",
            device=pilot_dev,
            availability_scopes=_DIAG_AVAILABILITY,
            state_topic=bridge_state_topic,
            value_template=(
                "{{ ('ON' if value_json.game_spawned else 'OFF') if "
                "(value_json.game_spawned is defined and value_json.game_spawned is not none) "
                "else None }}"
            ),
            entity_category="diagnostic",
            icon="mdi:account-check",
        )
    )

    # --- 5.0 Command Entities from shared/contract/actions_allowlist.json ---
    allowlist_file = allowlist_path or (resolve_contract_dir() / "actions_allowlist.json")
    allowlist_data = json.loads(Path(allowlist_file).read_text(encoding="utf-8"))
    for action_name, meta in (allowlist_data.get("actions") or {}).items():
        validate_mqtt_segment(action_name, label="action_name")
        ha_ent = meta.get("ha_entity") or {}
        domain = ha_ent["domain"]
        entity_id = ha_ent["entity_id"]
        dev = pilot_dev if ha_ent.get("device") == "pilot" else ship_dev
        scopes = ha_ent.get("availability_scope") or _SHIP_AVAILABILITY

        extra: dict[str, Any] = {"command_topic": ha_ent["command_topic"]}
        if domain == "switch":
            extra.update(
                {
                    "payload_on": "ON",
                    "payload_off": "OFF",
                    "state_on": "ON",
                    "state_off": "OFF",
                }
            )
        elif domain == "button":
            extra["payload_press"] = ha_ent.get("payload_press") or "PRESS"

        add(
            *_make_config(
                domain=domain,
                entity_id=entity_id,
                name=ha_ent["name"],
                device=dev,
                availability_scopes=scopes,
                state_topic=ha_ent.get("state_topic"),
                value_template=ha_ent.get("state_template"),
                icon=ha_ent.get("icon"),
                extra=extra,
            )
        )

    return configs
