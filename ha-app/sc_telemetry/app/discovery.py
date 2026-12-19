"""Home Assistant MQTT Discovery payload generator for Star Citizen Telemetry."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__

CONTRACT_DIR = Path(__file__).resolve().parent / "contract"
ALLOWLIST_PATH = CONTRACT_DIR / "actions_allowlist.json"
MQTT_SEGMENT_RE = re.compile(r"^[a-z0-9_]+$")


def validate_mqtt_segment(segment: str, label: str = "segment") -> str:
    """Validate a single MQTT topic segment against ^[a-z0-9_]+$."""
    if not isinstance(segment, str) or not MQTT_SEGMENT_RE.fullmatch(segment):
        raise ValueError(f"Invalid MQTT {label} {segment!r}: must match ^[a-z0-9_]+$")
    return segment


def validate_topic_prefix(prefix: str, label: str = "topic_prefix") -> str:
    """Validate a slash-delimited MQTT topic prefix against ^[a-z0-9_]+$ per segment."""
    cleaned = str(prefix).strip("/")
    if not cleaned:
        raise ValueError(f"Invalid MQTT {label}: cannot be empty")
    for seg in cleaned.split("/"):
        validate_mqtt_segment(seg, label=label)
    return cleaned


@dataclass(frozen=True, slots=True)
class DiscoveryEntity:
    """Single Home Assistant MQTT Discovery entity specification."""

    domain: str
    entity_id: str
    topic: str
    payload: dict[str, Any]


def load_actions_allowlist(path: Path = ALLOWLIST_PATH) -> dict[str, Any]:
    """Load the vendored actions_allowlist.json contract file."""
    return json.loads(path.read_text(encoding="utf-8"))


def build_devices(app_version: str = __version__) -> dict[str, dict[str, Any]]:
    """Build the two authoritative Home Assistant device descriptors."""
    return {
        "active_ship": {
            "identifiers": ["sc_telemetry_active_ship"],
            "name": "Star Citizen Active Ship",
            "manufacturer": "Cloud Imperium Games",
            "model": "Active Vehicle",
            "sw_version": app_version,
        },
        "pilot": {
            "identifiers": ["sc_telemetry_pilot"],
            "name": "Star Citizen Pilot",
            "manufacturer": "Cloud Imperium Games",
            "model": "Pilot & Actor",
            "sw_version": app_version,
        },
    }


def _avail(topic_prefix: str, scopes: list[str]) -> list[dict[str, str]]:
    return [{"topic": f"{topic_prefix}/{scope}"} for scope in scopes]


def _make_entity(
    *,
    domain: str,
    entity_id: str,
    name: str,
    device: dict[str, Any],
    availability_topics: list[dict[str, str]],
    discovery_prefix: str,
    extra: dict[str, Any],
) -> DiscoveryEntity:
    validate_mqtt_segment(domain, label="domain")
    validate_mqtt_segment(entity_id, label="entity_id")
    validate_topic_prefix(discovery_prefix, label="discovery_prefix")
    payload: dict[str, Any] = {
        "name": name,
        "unique_id": f"telemetry_{entity_id}",
        "default_entity_id": f"{domain}.{entity_id}",
        "availability": availability_topics,
        "availability_mode": "all",
        "device": device,
    }
    payload.update(extra)
    topic = f"{discovery_prefix}/{domain}/sc_telemetry/{entity_id}/config"
    return DiscoveryEntity(domain=domain, entity_id=entity_id, topic=topic, payload=payload)


def build_discovery_configs(
    app_version: str = __version__,
    discovery_prefix: str = "homeassistant",
    topic_prefix: str = "starcitizen/telemetry",
    allowlist: dict[str, Any] | None = None,
) -> list[DiscoveryEntity]:
    """Generate all retained Home Assistant MQTT Discovery entity payloads."""
    discovery_prefix = validate_topic_prefix(discovery_prefix, label="discovery_prefix")
    topic_prefix = validate_topic_prefix(topic_prefix, label="topic_prefix")
    devices = build_devices(app_version)
    ship_dev = devices["active_ship"]
    pilot_dev = devices["pilot"]

    avail_diag = _avail(topic_prefix, ["status"])
    avail_ship = _avail(topic_prefix, ["status", "bridge/availability", "ship/availability"])
    avail_pilot = _avail(topic_prefix, ["status", "bridge/availability", "pilot/availability"])

    ship_state_topic = f"{topic_prefix}/ship/state"
    ship_instruments_topic = f"{topic_prefix}/ship/instruments"
    ship_weapons_topic = f"{topic_prefix}/ship/weapons"
    ship_ffb_topic = f"{topic_prefix}/ship/force_feedback"
    pilot_vitals_topic = f"{topic_prefix}/pilot/vitals"
    pilot_state_topic = f"{topic_prefix}/pilot/state"
    events_topic = f"{topic_prefix}/events"
    bridge_state_topic = f"{topic_prefix}/bridge/state"
    game_state_topic = f"{topic_prefix}/game/state"

    entities: list[DiscoveryEntity] = []

    def add_ship_sensor(
        entity_id: str,
        name: str,
        state_topic: str,
        value_template: str,
        *,
        icon: str | None = None,
        unit: str | None = None,
        device_class: str | None = None,
        state_class: str | None = None,
        attrs_template: str | None = None,
    ) -> None:
        extra: dict[str, Any] = {
            "state_topic": state_topic,
            "value_template": value_template,
        }
        if icon:
            extra["icon"] = icon
        if unit:
            extra["unit_of_measurement"] = unit
        if device_class:
            extra["device_class"] = device_class
        if state_class:
            extra["state_class"] = state_class
        if attrs_template:
            extra["json_attributes_topic"] = state_topic
            extra["json_attributes_template"] = attrs_template
        entities.append(
            _make_entity(
                domain="sensor",
                entity_id=entity_id,
                name=name,
                device=ship_dev,
                availability_topics=avail_ship,
                discovery_prefix=discovery_prefix,
                extra=extra,
            )
        )

    def add_ship_binary(
        entity_id: str,
        name: str,
        state_topic: str,
        value_template: str,
        *,
        icon: str | None = None,
        device_class: str | None = None,
        attrs_template: str | None = None,
    ) -> None:
        extra: dict[str, Any] = {
            "state_topic": state_topic,
            "value_template": value_template,
            "payload_on": "ON",
            "payload_off": "OFF",
        }
        if icon:
            extra["icon"] = icon
        if device_class:
            extra["device_class"] = device_class
        if attrs_template:
            extra["json_attributes_topic"] = state_topic
            extra["json_attributes_template"] = attrs_template
        entities.append(
            _make_entity(
                domain="binary_sensor",
                entity_id=entity_id,
                name=name,
                device=ship_dev,
                availability_topics=avail_ship,
                discovery_prefix=discovery_prefix,
                extra=extra,
            )
        )

    # ------------------------------------------------------------------
    # Device 1: Star Citizen Active Ship — Identity & Status (sensor)
    # ------------------------------------------------------------------
    add_ship_sensor(
        "sc_ship_name",
        "Ship Name",
        ship_state_topic,
        "{{ value_json.name if (value_json.name is defined and value_json.name) else None }}",
        icon="mdi:rocket",
    )
    add_ship_sensor(
        "sc_ship_class",
        "Ship Class",
        ship_state_topic,
        "{{ value_json.class_name if (value_json.class_name is defined and value_json.class_name) else None }}",
        icon="mdi:tag-outline",
    )
    add_ship_sensor(
        "sc_ship_manufacturer",
        "Ship Manufacturer",
        ship_state_topic,
        "{{ value_json.manufacturer if (value_json.manufacturer is defined and value_json.manufacturer) else None }}",
        icon="mdi:factory",
    )
    add_ship_sensor(
        "sc_ship_type",
        "Ship Type",
        ship_state_topic,
        "{{ value_json.type if (value_json.type is defined and value_json.type is not none) else None }}",
        icon="mdi:space-station",
    )
    add_ship_sensor(
        "sc_ship_doors_open",
        "Doors Open State",
        ship_state_topic,
        "{{ value_json.doors.open_state if (value_json.doors is defined and value_json.doors is mapping and value_json.doors.open_state is not none) else None }}",
        icon="mdi:door-open",
    )
    add_ship_sensor(
        "sc_ship_doors_lock",
        "Doors Lock State",
        ship_state_topic,
        "{{ value_json.doors.lock_state if (value_json.doors is defined and value_json.doors is mapping and value_json.doors.lock_state is not none) else None }}",
        icon="mdi:lock",
    )
    add_ship_sensor(
        "sc_ship_gear_state",
        "Landing Gear State",
        ship_state_topic,
        "{{ value_json.flight.state.gear if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.state is mapping and value_json.flight.state.gear is not none) else None }}",
        icon="mdi:airplane-landing",
    )
    add_ship_sensor(
        "sc_ship_vtol_state",
        "VTOL State",
        ship_state_topic,
        "{{ value_json.flight.state.vtol if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.state is mapping and value_json.flight.state.vtol is not none) else None }}",
        icon="mdi:helicopter",
    )
    add_ship_sensor(
        "sc_ship_transformation_state",
        "Transformation State",
        ship_state_topic,
        "{{ value_json.flight.state.transformation if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.state is mapping and value_json.flight.state.transformation is not none) else None }}",
        icon="mdi:axis-z-rotate-clockwise",
    )
    add_ship_sensor(
        "sc_ship_master_mode",
        "Master Mode",
        ship_state_topic,
        "{{ value_json.master_mode.mode if (value_json.master_mode is defined and value_json.master_mode is mapping and value_json.master_mode.mode is not none) else None }}",
        icon="mdi:swap-horizontal-bold",
    )
    add_ship_sensor(
        "sc_ship_weapon_preset",
        "Weapon Preset",
        ship_weapons_topic,
        "{{ value_json.preset_name if (value_json.preset_name is defined and value_json.preset_name) else None }}",
        icon="mdi:crosshairs-gps",
    )
    add_ship_sensor(
        "sc_ship_countermeasure_decoy",
        "Decoy Countermeasures",
        ship_weapons_topic,
        "{{ ((value_json.countermeasures | selectattr('type', 'equalto', 'DECOY') | map(attribute='amount') | list)[0]) if (value_json.countermeasures is defined and value_json.countermeasures is sequence and value_json.countermeasures is not string and (value_json.countermeasures | selectattr('type', 'equalto', 'DECOY') | list | length) > 0) else (0 if (value_json.countermeasures is defined and value_json.countermeasures is sequence and value_json.countermeasures is not string) else None) }}",
        icon="mdi:flare",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_countermeasure_noise",
        "Noise Countermeasures",
        ship_weapons_topic,
        "{{ ((value_json.countermeasures | selectattr('type', 'equalto', 'NOISE') | map(attribute='amount') | list)[0]) if (value_json.countermeasures is defined and value_json.countermeasures is sequence and value_json.countermeasures is not string and (value_json.countermeasures | selectattr('type', 'equalto', 'NOISE') | list | length) > 0) else (0 if (value_json.countermeasures is defined and value_json.countermeasures is sequence and value_json.countermeasures is not string) else None) }}",
        icon="mdi:blur",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_weapons_summary",
        "Weapons Summary",
        ship_weapons_topic,
        "{{ ((value_json.weapons | selectattr('ready_to_fire', 'equalto', true) | list | length) ~ '/' ~ (value_json.weapons | length) ~ ' ready') if (value_json.weapons is defined and value_json.weapons is sequence and value_json.weapons is not string) else None }}",
        icon="mdi:ammunition",
        attrs_template="{{ ({'weapons': value_json.weapons, 'preset_index': value_json.preset_index, 'preset_name': value_json.preset_name, 'powered_count': (value_json.weapons | selectattr('is_powered', 'equalto', true) | list | length), 'ready_count': (value_json.weapons | selectattr('ready_to_fire', 'equalto', true) | list | length)} | tojson) if (value_json.weapons is defined and value_json.weapons is sequence and value_json.weapons is not string) else ({} | tojson) }}",
    )

    # ------------------------------------------------------------------
    # Device 1: Numeric Instruments & Gauges (sensor, state_class: measurement)
    # ------------------------------------------------------------------
    add_ship_sensor(
        "sc_ship_speed",
        "Ship Speed",
        ship_instruments_topic,
        "{{ (value_json.speed | round(1)) if (value_json.speed is defined and value_json.speed is not none) else None }}",
        unit="m/s",
        device_class="speed",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_vertical_speed",
        "Vertical Speed",
        ship_instruments_topic,
        "{{ (value_json.vertical_speed_indicator | round(1)) if (value_json.vertical_speed_indicator is defined and value_json.vertical_speed_indicator is not none) else None }}",
        unit="m/s",
        device_class="speed",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_altitude",
        "Altitude",
        ship_instruments_topic,
        "{{ (value_json.altitude | round(1)) if (value_json.altitude is defined and value_json.altitude is not none) else None }}",
        unit="m",
        device_class="distance",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_radar_altitude",
        "Radar Altitude",
        ship_instruments_topic,
        "{{ (value_json.radar_altitude | round(1)) if (value_json.radar_altitude is defined and value_json.radar_altitude is not none) else None }}",
        unit="m",
        device_class="distance",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_heading",
        "Heading",
        ship_instruments_topic,
        "{{ (value_json.heading | round(1)) if (value_json.heading is defined and value_json.heading is not none) else None }}",
        icon="mdi:compass",
        unit="°",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_atmospheric_density",
        "Atmospheric Density",
        ship_instruments_topic,
        "{{ (value_json.atmospheric_density | round(4)) if (value_json.atmospheric_density is defined and value_json.atmospheric_density is not none) else None }}",
        icon="mdi:weather-windy",
        unit="kg/m³",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_hydrogen_fuel",
        "Hydrogen Fuel",
        ship_instruments_topic,
        "{{ ((value_json.hydrogen_fuel * 100) | round(1)) if (value_json.hydrogen_fuel is defined and value_json.hydrogen_fuel is not none) else None }}",
        icon="mdi:gas-station",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_quantum_fuel",
        "Quantum Fuel",
        ship_instruments_topic,
        "{{ ((value_json.quantum_fuel * 100) | round(1)) if (value_json.quantum_fuel is defined and value_json.quantum_fuel is not none) else None }}",
        icon="mdi:atom",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_g_force",
        "G-Force",
        ship_instruments_topic,
        "{{ (value_json.g_meter.current | round(2)) if (value_json.g_meter is defined and value_json.g_meter is mapping and value_json.g_meter.current is not none) else None }}",
        icon="mdi:axis-arrow",
        unit="G",
        state_class="measurement",
        attrs_template="{{ ({'max': value_json.g_meter.max} | tojson) if (value_json.g_meter is defined and value_json.g_meter is mapping) else ({} | tojson) }}",
    )
    add_ship_sensor(
        "sc_ship_boost_output",
        "Boost Output",
        ship_instruments_topic,
        "{{ ((value_json.boost.output * 100) | round(1)) if (value_json.boost is defined and value_json.boost is mapping and value_json.boost.output is not none) else None }}",
        icon="mdi:fire",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_boost_reserves",
        "Boost Reserves",
        ship_instruments_topic,
        "{{ ((value_json.boost.reserves * 100) | round(1)) if (value_json.boost is defined and value_json.boost is mapping and value_json.boost.reserves is not none) else None }}",
        icon="mdi:battery-high",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_shields_level",
        "Shields Level",
        ship_state_topic,
        "{{ ((value_json.shields.level * 100) | round(1)) if (value_json.shields is defined and value_json.shields is mapping and value_json.shields.level is not none) else None }}",
        icon="mdi:shield",
        unit="%",
        state_class="measurement",
        attrs_template="{{ ({'faces': value_json.shields.faces} | tojson) if (value_json.shields is defined and value_json.shields is mapping and value_json.shields.faces is defined) else ({} | tojson) }}",
    )
    for face_idx, (face_key, face_label) in enumerate(
        [("front", "Front Shield"), ("back", "Back Shield"), ("left", "Left Shield"), ("right", "Right Shield")]
    ):
        add_ship_sensor(
            f"sc_ship_shield_{face_key}",
            face_label,
            ship_state_topic,
            f"{{{{ ((value_json.shields.faces[{face_idx}] * 100) | round(1)) if (value_json.shields is defined and value_json.shields is mapping and value_json.shields.faces is sequence and (value_json.shields.faces | length) > {face_idx}) else None }}}}",
            icon="mdi:shield-half-full",
            unit="%",
            state_class="measurement",
        )
    add_ship_sensor(
        "sc_ship_health",
        "Ship Hull Health",
        ship_state_topic,
        "{{ ((value_json.health * 100) | round(1)) if (value_json.health is defined and value_json.health is not none) else None }}",
        icon="mdi:heart-pulse",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_qt_state",
        "Quantum Travel State",
        ship_state_topic,
        "{{ value_json.quantum_travel.state if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.state is not none) else None }}",
        icon="mdi:transit-connection-variant",
    )
    add_ship_sensor(
        "sc_ship_qt_spool",
        "Quantum Spool",
        ship_state_topic,
        "{{ ((value_json.quantum_travel.spool_ratio * 100) | round(1)) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.spool_ratio is not none) else None }}",
        icon="mdi:atom",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_qt_calibration",
        "Quantum Calibration",
        ship_state_topic,
        "{{ ((value_json.quantum_travel.calibration_ratio * 100) | round(1)) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.calibration_ratio is not none) else None }}",
        icon="mdi:crosshairs-gps",
        unit="%",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_qt_destination",
        "Quantum Destination",
        ship_state_topic,
        "{{ value_json.quantum_travel.destination.display_name if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.destination is mapping and value_json.quantum_travel.destination.display_name) else None }}",
        icon="mdi:map-marker-distance",
    )
    add_ship_sensor(
        "sc_ship_qt_eta",
        "Quantum ETA",
        ship_state_topic,
        "{{ (value_json.quantum_travel.eta_seconds | round(0) | int) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.eta_seconds is not none) else None }}",
        icon="mdi:timer-outline",
        unit="s",
        device_class="duration",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_qt_remaining_distance",
        "Quantum Distance Remaining",
        ship_state_topic,
        "{{ (value_json.quantum_travel.remaining_distance_m | round(0)) if (value_json.quantum_travel is defined and value_json.quantum_travel is mapping and value_json.quantum_travel.remaining_distance_m is not none) else None }}",
        icon="mdi:map-marker-path",
        unit="m",
        device_class="distance",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_ffb_gunfire",
        "Force Feedback Gunfire",
        ship_ffb_topic,
        "{{ (value_json.gunfire | round(3)) if (value_json.gunfire is defined and value_json.gunfire is not none) else None }}",
        icon="mdi:vibrate",
        state_class="measurement",
    )
    add_ship_sensor(
        "sc_ship_ffb_stick_shaker",
        "Force Feedback Stick Shaker",
        ship_ffb_topic,
        "{{ (value_json.stick_shaker | round(3)) if (value_json.stick_shaker is defined and value_json.stick_shaker is not none) else None }}",
        icon="mdi:vibrate",
        state_class="measurement",
        attrs_template="{{ ({'angular': value_json.angular, 'linear': value_json.linear} | tojson) if (value_json is mapping and value_json.angular is defined and value_json.linear is defined) else ({} | tojson) }}",
    )

    # ------------------------------------------------------------------
    # Device 1: Annunciators (sensor)
    # ------------------------------------------------------------------
    annunciators = [
        ("pwr", "Annunciator Power", "mdi:flash-alert"),
        ("wpn", "Annunciator Weapons", "mdi:pistol"),
        ("thr", "Annunciator Thrusters", "mdi:engine"),
        ("shld", "Annunciator Shields", "mdi:shield-alert"),
        ("cool", "Annunciator Coolers", "mdi:snowflake-alert"),
        ("qdrv", "Annunciator Quantum Drive", "mdi:rocket"),
        ("radr", "Annunciator Radar", "mdi:radar"),
        ("prox", "Annunciator Proximity", "mdi:alert-octagon"),
        ("hit", "Annunciator Hit", "mdi:target"),
        ("misl", "Annunciator Missile", "mdi:missile"),
    ]
    for key, label, icon in annunciators:
        add_ship_sensor(
            f"sc_ship_annunciator_{key}",
            label,
            ship_state_topic,
            f"{{{{ value_json.annunciators.{key} if (value_json.annunciators is defined and value_json.annunciators is mapping and value_json.annunciators.{key} is not none) else None }}}}",
            icon=icon,
        )

    # ------------------------------------------------------------------
    # Device 1: Binary States (binary_sensor)
    # ------------------------------------------------------------------
    add_ship_binary(
        "sc_ship_landed",
        "Ship Landed",
        ship_state_topic,
        "{{ ('ON' if value_json.flight.state.is_landed else 'OFF') if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.state is mapping and value_json.flight.state.is_landed is not none) else None }}",
        icon="mdi:airplane-landing",
    )
    add_ship_binary(
        "sc_ship_lights",
        "Ship Lights State",
        ship_state_topic,
        "{{ ('ON' if value_json.lights_enabled else 'OFF') if (value_json.lights_enabled is defined and value_json.lights_enabled is not none) else None }}",
        device_class="light",
        icon="mdi:car-light-high",
    )
    add_ship_binary(
        "sc_ship_boost_engaged",
        "Boost Engaged",
        ship_instruments_topic,
        "{{ ('ON' if value_json.boost.engaged else 'OFF') if (value_json.boost is defined and value_json.boost is mapping and value_json.boost.engaged is not none) else None }}",
        icon="mdi:fire",
    )
    add_ship_binary(
        "sc_ship_boost_critical",
        "Boost Critical",
        ship_instruments_topic,
        "{{ ('ON' if value_json.boost.critical else 'OFF') if (value_json.boost is defined and value_json.boost is mapping and value_json.boost.critical is not none) else None }}",
        device_class="problem",
    )
    add_ship_binary(
        "sc_ship_master_mode_spooled",
        "Master Mode Spooled",
        ship_state_topic,
        "{{ ('ON' if value_json.master_mode.spooled else 'OFF') if (value_json.master_mode is defined and value_json.master_mode is mapping and value_json.master_mode.spooled is not none) else None }}",
        icon="mdi:flash",
    )
    add_ship_binary(
        "sc_ship_turret_light_amp",
        "Turret Light Amplification",
        ship_weapons_topic,
        "{{ ('ON' if value_json.turret.light_amplification else 'OFF') if (value_json.turret is defined and value_json.turret is mapping and value_json.turret.light_amplification is not none) else None }}",
        icon="mdi:brightness-6",
    )
    add_ship_binary(
        "sc_ship_flight_light_amp",
        "Flight Light Amplification",
        ship_state_topic,
        "{{ ('ON' if value_json.flight.settings.flight_light_amplification else 'OFF') if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.settings is mapping and value_json.flight.settings.flight_light_amplification is not none) else None }}",
        icon="mdi:brightness-6",
    )

    # Power subsystems (9 booleans)
    power_fields = [
        ("powerplants", "Powerplants Power"),
        ("engines", "Engines Power State"),
        ("weapons", "Weapons Power State"),
        ("coolers", "Coolers Power"),
        ("life_support", "Life Support Power"),
        ("gravity_generators", "Gravity Generators Power"),
        ("sensors", "Sensors Power"),
        ("shield_generators", "Shield Generators Power State"),
        ("shield_emitters", "Shield Emitters Power"),
    ]
    for field, label in power_fields:
        add_ship_binary(
            f"sc_ship_power_{field}",
            label,
            ship_state_topic,
            f"{{{{ ('ON' if value_json.power.{field} else 'OFF') if (value_json.power is defined and value_json.power is mapping and value_json.power.{field} is not none) else None }}}}",
            device_class="power",
        )

    # Flight settings: Availability objects ({enabled, active})
    availability_flight_settings = [
        ("sc_ship_ifcs_coupled", "IFCS Coupled", "ifcs_coupled", "mdi:axis-arrow"),
        ("sc_ship_ifcs_esp", "IFCS ESP State", "ifcs_esp", "mdi:crosshairs"),
        ("sc_ship_ifcs_gravity_comp", "IFCS Gravity Compensation", "ifcs_gravity_compensation", "mdi:earth"),
        ("sc_ship_ifcs_g_safe", "IFCS G-Safe State", "ifcs_g_safe", "mdi:shield-check"),
        ("sc_ship_ifcs_cruise_mode", "IFCS Cruise Mode", "ifcs_cruise_mode", "mdi:speedometer"),
        ("sc_ship_ifcs_speed_limiter", "IFCS Speed Limiter State", "ifcs_speed_limiter", "mdi:gauge"),
        ("sc_ship_ifcs_proximity_assist", "IFCS Proximity Assist", "ifcs_proximity_assist", "mdi:radar"),
        ("sc_ship_ifcs_proximity_assist_landing", "IFCS Proximity Assist Landing", "ifcs_proximity_assist_landing", "mdi:airplane-landing"),
        ("sc_ship_ifcs_stability", "IFCS Stability", "ifcs_stability", "mdi:scale-balance"),
        ("sc_ship_ifcs_core", "IFCS Core", "ifcs_core", "mdi:chip"),
        ("sc_ship_ifcs_wind_comp", "IFCS Wind Compensation", "ifcs_wind_compensation", "mdi:weather-windy"),
        ("sc_ship_ifcs_command_behaviour", "IFCS Command Behaviour", "ifcs_command_behaviour", "mdi:gamepad-variant"),
    ]
    for entity_id, label, field, icon in availability_flight_settings:
        add_ship_binary(
            entity_id,
            label,
            ship_state_topic,
            f"{{{{ ('ON' if value_json.flight.settings.{field}.active else 'OFF') if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.settings is mapping and value_json.flight.settings.{field} is mapping and value_json.flight.settings.{field}.active is not none) else None }}}}",
            icon=icon,
            attrs_template=f"{{{{ ({{'enabled': value_json.flight.settings.{field}.enabled}} | tojson) if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.settings is mapping and value_json.flight.settings.{field} is mapping) else ({{}} | tojson) }}}}",
        )

    # Flight settings: plain booleans
    bool_flight_settings = [
        ("sc_ship_spacebreak_boost", "Spacebrake Enables Boost", "ifcs_spacebreak_enables_boost", "mdi:car-brake-abs"),
        ("sc_ship_g_safe_disabled_by_boost", "G-Safe Disabled by Boost", "ifcs_g_safe_disabled_by_boost", "mdi:shield-off"),
        ("sc_ship_adv_hud_scm", "Advanced HUD SCM", "advanced_hud_enabled_scm", "mdi:monitor-dashboard"),
        ("sc_ship_adv_hud_nav", "Advanced HUD NAV", "advanced_hud_enabled_nav", "mdi:navigation"),
        ("sc_ship_adv_hud_labels", "Advanced HUD Labels", "advanced_hud_labels", "mdi:label"),
        ("sc_ship_course_prediction", "Course Prediction", "course_prediction", "mdi:vector-curve"),
    ]
    for entity_id, label, field, icon in bool_flight_settings:
        add_ship_binary(
            entity_id,
            label,
            ship_state_topic,
            f"{{{{ ('ON' if value_json.flight.settings.{field} else 'OFF') if (value_json.flight is defined and value_json.flight is mapping and value_json.flight.settings is mapping and value_json.flight.settings.{field} is not none) else None }}}}",
            icon=icon,
        )

    # Weapons settings (8 booleans under weapons.settings)
    weapon_settings = [
        ("sc_ship_weapons_gimbals_locked", "Gimbals Locked", "gimbals_locked", "mdi:lock"),
        ("sc_ship_weapons_staggered_fire", "Staggered Fire", "staggered_fire", "mdi:dots-horizontal"),
        ("sc_ship_weapons_precision_lines", "Precision Lines", "precision_lines", "mdi:crosshairs"),
        ("sc_ship_weapons_magnified_ui", "Magnified Weapons UI", "magnified_ui", "mdi:magnify-plus"),
        ("sc_ship_weapons_lag_pips", "Lag Pips", "use_lag_pips", "mdi:target-variant"),
        ("sc_ship_weapons_single_pips", "Single Pips", "use_single_pips", "mdi:target"),
        ("sc_ship_weapons_fading_pips", "Fading Pips", "use_fading_pips", "mdi:blur"),
        ("sc_ship_weapons_fallback_convergence", "Fallback Convergence Distance", "fallback_convergence_distance", "mdi:ruler"),
    ]
    for entity_id, label, field, icon in weapon_settings:
        add_ship_binary(
            entity_id,
            label,
            ship_weapons_topic,
            f"{{{{ ('ON' if value_json.settings.{field} else 'OFF') if (value_json.settings is defined and value_json.settings is mapping and value_json.settings.{field} is not none) else None }}}}",
            icon=icon,
        )

    # ------------------------------------------------------------------
    # Device 2: Star Citizen Pilot — Vitals & Environment
    # ------------------------------------------------------------------
    def add_pilot_sensor(
        entity_id: str,
        name: str,
        state_topic: str,
        value_template: str,
        *,
        availability_topics: list[dict[str, str]] = avail_pilot,
        icon: str | None = None,
        unit: str | None = None,
        device_class: str | None = None,
        state_class: str | None = None,
        entity_category: str | None = None,
        attrs_template: str | None = None,
    ) -> None:
        extra: dict[str, Any] = {
            "state_topic": state_topic,
            "value_template": value_template,
        }
        if icon:
            extra["icon"] = icon
        if unit:
            extra["unit_of_measurement"] = unit
        if device_class:
            extra["device_class"] = device_class
        if state_class:
            extra["state_class"] = state_class
        if entity_category:
            extra["entity_category"] = entity_category
        if attrs_template:
            extra["json_attributes_topic"] = state_topic
            extra["json_attributes_template"] = attrs_template
        entities.append(
            _make_entity(
                domain="sensor",
                entity_id=entity_id,
                name=name,
                device=pilot_dev,
                availability_topics=availability_topics,
                discovery_prefix=discovery_prefix,
                extra=extra,
            )
        )

    def add_pilot_binary(
        entity_id: str,
        name: str,
        state_topic: str,
        value_template: str,
        *,
        availability_topics: list[dict[str, str]] = avail_pilot,
        icon: str | None = None,
        device_class: str | None = None,
        entity_category: str | None = None,
    ) -> None:
        extra: dict[str, Any] = {
            "state_topic": state_topic,
            "value_template": value_template,
            "payload_on": "ON",
            "payload_off": "OFF",
        }
        if icon:
            extra["icon"] = icon
        if device_class:
            extra["device_class"] = device_class
        if entity_category:
            extra["entity_category"] = entity_category
        entities.append(
            _make_entity(
                domain="binary_sensor",
                entity_id=entity_id,
                name=name,
                device=pilot_dev,
                availability_topics=availability_topics,
                discovery_prefix=discovery_prefix,
                extra=extra,
            )
        )

    for vital_key, label, icon in [
        ("health", "Pilot Health", "mdi:heart-pulse"),
        ("oxygen", "Pilot Oxygen", "mdi:lungs"),
        ("hunger", "Pilot Hunger", "mdi:food-apple"),
        ("thirst", "Pilot Thirst", "mdi:cup-water"),
    ]:
        pct_key = f"{vital_key}_pct"
        add_pilot_sensor(
            f"sc_pilot_{vital_key}",
            label,
            pilot_vitals_topic,
            f"{{{{ (value_json.{pct_key} | round(1)) if (value_json.{pct_key} is defined and value_json.{pct_key} is not none) else None }}}}",
            icon=icon,
            unit="%",
            state_class="measurement",
            attrs_template=f"{{{{ ({{'current': value_json.{vital_key}.current, 'max': value_json.{vital_key}.max}} | tojson) if (value_json.{vital_key} is defined and value_json.{vital_key} is mapping) else ({{}} | tojson) }}}}",
        )

    add_pilot_sensor(
        "sc_pilot_body_temperature",
        "Pilot Body Temperature",
        pilot_vitals_topic,
        "{{ (value_json.body_temperature.current | round(1)) if (value_json.body_temperature is defined and value_json.body_temperature is mapping and value_json.body_temperature.current is not none) else None }}",
        unit="°C",
        device_class="temperature",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_heart_rate",
        "Pilot Heart Rate",
        pilot_vitals_topic,
        "{{ (value_json.heart_rate | round(0) | int) if (value_json.heart_rate is defined and value_json.heart_rate is not none) else None }}",
        icon="mdi:heart",
        unit="bpm",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_gravity",
        "Local Gravity",
        pilot_vitals_topic,
        "{{ (value_json.gravity | round(3)) if (value_json.gravity is defined and value_json.gravity is not none) else None }}",
        icon="mdi:earth",
        unit="G",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_pressure",
        "Ambient Pressure",
        pilot_vitals_topic,
        "{{ (value_json.pressure | round(2)) if (value_json.pressure is defined and value_json.pressure is not none) else None }}",
        icon="mdi:gauge",
        unit="atm",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_intoxication_level",
        "Intoxication Level",
        pilot_vitals_topic,
        "{{ value_json.intoxication_level if (value_json.intoxication_level is defined and value_json.intoxication_level is not none) else None }}",
        icon="mdi:glass-mug-variant",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_external_temperature",
        "External Temperature",
        pilot_vitals_topic,
        "{{ (value_json.external_temperature | round(1)) if (value_json.external_temperature is defined and value_json.external_temperature is not none) else None }}",
        unit="°C",
        device_class="temperature",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_ambient_radiation_rate",
        "Ambient Radiation Rate",
        pilot_vitals_topic,
        "{{ (value_json.ambient_radiation_rate | round(3)) if (value_json.ambient_radiation_rate is defined and value_json.ambient_radiation_rate is not none) else None }}",
        icon="mdi:radioactive",
        unit="rad/s",
        state_class="measurement",
    )

    # Pilot State & Environment
    add_pilot_binary(
        "sc_pilot_breathable_atmosphere",
        "Breathable Atmosphere",
        pilot_vitals_topic,
        "{{ ('ON' if value_json.breathable_atmosphere else 'OFF') if (value_json.breathable_atmosphere is defined and value_json.breathable_atmosphere is not none) else None }}",
        icon="mdi:air-filter",
    )
    add_pilot_sensor(
        "sc_pilot_locomotion",
        "Pilot Locomotion",
        pilot_state_topic,
        "{{ value_json.locomotion if (value_json.locomotion is defined and value_json.locomotion is not none) else None }}",
        icon="mdi:walk",
    )
    add_pilot_sensor(
        "sc_pilot_crew_role",
        "Pilot Crew Role",
        pilot_state_topic,
        "{{ value_json.crew_role if (value_json.crew_role is defined and value_json.crew_role is not none) else None }}",
        icon="mdi:account-hard-hat",
    )
    add_pilot_sensor(
        "sc_pilot_seat_name",
        "Pilot Seat Name",
        pilot_state_topic,
        "{{ value_json.seat_name if (value_json.seat_name is defined and value_json.seat_name) else None }}",
        icon="mdi:seat",
    )
    add_pilot_sensor(
        "sc_pilot_uec_balance",
        "aUEC Balance",
        pilot_state_topic,
        "{{ value_json.uec_balance if (value_json.uec_balance is defined and value_json.uec_balance is not none) else None }}",
        icon="mdi:cash",
        unit="aUEC",
    )
    add_pilot_sensor(
        "sc_pilot_operator_mode",
        "Operator Mode",
        pilot_state_topic,
        "{{ value_json.operator_mode if (value_json.operator_mode is defined and value_json.operator_mode is not none) else None }}",
        icon="mdi:gamepad-variant",
    )
    add_pilot_sensor(
        "sc_pilot_location",
        "Location",
        pilot_state_topic,
        "{{ value_json.location.hierarchy[-1].display_name if (value_json.location is defined and value_json.location is mapping and value_json.location.hierarchy is sequence and (value_json.location.hierarchy | length) > 0) else None }}",
        icon="mdi:map-marker",
    )
    add_pilot_sensor(
        "sc_pilot_star_system",
        "Star System",
        pilot_state_topic,
        "{{ value_json.location.hierarchy[0].display_name if (value_json.location is defined and value_json.location is mapping and value_json.location.hierarchy is sequence and (value_json.location.hierarchy | length) > 0) else None }}",
        icon="mdi:orbit",
    )
    add_pilot_sensor(
        "sc_pilot_jurisdiction",
        "Jurisdiction",
        pilot_state_topic,
        "{{ value_json.location.jurisdiction.display_name if (value_json.location is defined and value_json.location is mapping and value_json.location.jurisdiction is mapping and value_json.location.jurisdiction.display_name) else None }}",
        icon="mdi:scale-balance",
    )
    add_pilot_binary(
        "sc_pilot_armistice_zone",
        "Armistice Zone",
        pilot_state_topic,
        "{{ ('ON' if value_json.location.armistice_zone else 'OFF') if (value_json.location is defined and value_json.location is mapping and value_json.location.armistice_zone is not none) else None }}",
        icon="mdi:shield-lock-outline",
    )
    add_pilot_sensor(
        "sc_pilot_tracked_contract",
        "Tracked Contract",
        pilot_state_topic,
        "{{ value_json.tracked_contract.details.title if (value_json.tracked_contract is defined and value_json.tracked_contract is mapping and value_json.tracked_contract.details is mapping and value_json.tracked_contract.details.title) else None }}",
        icon="mdi:clipboard-text",
        attrs_template="{{ ({'giver_name': value_json.tracked_contract.details.giver_name, 'objectives_completed': value_json.tracked_contract.details.objectives_completed, 'objectives_total': value_json.tracked_contract.details.objectives_total, 'contract_id': value_json.tracked_contract.details.contract_id} | tojson) if (value_json.tracked_contract is defined and value_json.tracked_contract is mapping and value_json.tracked_contract.details is mapping) else ({} | tojson) }}",
    )
    add_pilot_sensor(
        "sc_pilot_contract_objective",
        "Contract Objective",
        pilot_state_topic,
        "{{ value_json.tracked_contract.details.current_objective if (value_json.tracked_contract is defined and value_json.tracked_contract is mapping and value_json.tracked_contract.details is mapping and value_json.tracked_contract.details.current_objective) else None }}",
        icon="mdi:checkbox-marked-circle-outline",
    )
    add_pilot_sensor(
        "sc_pilot_crime_stat",
        "CrimeStat",
        pilot_state_topic,
        "{{ value_json.crime_stat if (value_json.crime_stat is defined and value_json.crime_stat is not none) else None }}",
        icon="mdi:alert-decagram",
        state_class="measurement",
    )
    add_pilot_sensor(
        "sc_pilot_player_name",
        "Player Handle",
        pilot_state_topic,
        "{{ value_json.player_name if (value_json.player_name is defined and value_json.player_name) else None }}",
        icon="mdi:account",
    )

    # Game Session & Debug Stats (status-only availability so visible in menus)
    add_pilot_sensor(
        "sc_game_state",
        "Game State",
        game_state_topic,
        "{{ value_json.state if (value_json.state is defined and value_json.state is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:controller",
        entity_category="diagnostic",
    )
    add_pilot_binary(
        "sc_game_menu_open",
        "Pause Menu Open",
        game_state_topic,
        "{{ ('ON' if value_json.menu_open else 'OFF') if (value_json.menu_open is defined and value_json.menu_open is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:menu",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_mode",
        "Game Mode",
        game_state_topic,
        "{{ value_json.game_mode if (value_json.game_mode is defined and value_json.game_mode) else None }}",
        availability_topics=avail_diag,
        icon="mdi:gamepad-variant-outline",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_fps",
        "Game FPS",
        game_state_topic,
        "{{ (value_json.debug.fps | round(0) | int) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.fps is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:speedometer",
        unit="fps",
        state_class="measurement",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_frame_time",
        "Game Frame Time",
        game_state_topic,
        "{{ (value_json.debug.frame_time_ms | round(1)) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.frame_time_ms is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:timer",
        unit="ms",
        state_class="measurement",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_vram_used",
        "Game VRAM Used",
        game_state_topic,
        "{{ value_json.debug.vram.used_mb if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.vram is mapping and value_json.debug.vram.used_mb is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:memory",
        unit="MiB",
        state_class="measurement",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_ping",
        "Game Ping",
        game_state_topic,
        "{{ (value_json.debug.network.ping_ms | round(0) | int) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.network is mapping and value_json.debug.network.ping_ms is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:lan-pending",
        unit="ms",
        state_class="measurement",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_packet_loss",
        "Packet Loss",
        game_state_topic,
        "{{ (value_json.debug.network.packet_loss_percent | round(1)) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.network is mapping and value_json.debug.network.packet_loss_percent is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:network-off-outline",
        unit="%",
        state_class="measurement",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_server_fps",
        "Server FPS",
        game_state_topic,
        "{{ (value_json.debug.server.fps | round(1)) if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.server is mapping and value_json.debug.server.fps is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:server",
        unit="fps",
        state_class="measurement",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_game_shard_name",
        "Shard Name",
        game_state_topic,
        "{{ value_json.debug.shard_name if (value_json.debug is defined and value_json.debug is mapping and value_json.debug.shard_name) else None }}",
        availability_topics=avail_diag,
        icon="mdi:server-network",
        entity_category="diagnostic",
    )

    # Events & Bridge Diagnostics (status-only availability so visible in menus)
    add_pilot_sensor(
        "sc_pilot_last_event",
        "Pilot Last Event",
        events_topic,
        "{{ value_json.last_event if (value_json.last_event is defined and value_json.last_event is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:bell-ring",
        attrs_template="{{ ({'events': value_json.events, 'timestamp': value_json.timestamp} | tojson) if (value_json is mapping and value_json.events is defined) else ({} | tojson) }}",
    )
    add_pilot_sensor(
        "sc_bridge_connection_state",
        "Bridge Connection State",
        bridge_state_topic,
        "{{ value_json.connection_state if (value_json.connection_state is defined and value_json.connection_state is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:connection",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_bridge_sdk_version",
        "Bridge SDK Version",
        bridge_state_topic,
        "{{ value_json.sdk_version if (value_json.sdk_version is defined and value_json.sdk_version is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:tag",
        entity_category="diagnostic",
    )
    add_pilot_sensor(
        "sc_bridge_source_mode",
        "Bridge Source Mode",
        bridge_state_topic,
        "{{ value_json.source_mode if (value_json.source_mode is defined and value_json.source_mode is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:source-branch",
        entity_category="diagnostic",
    )
    add_pilot_binary(
        "sc_bridge_game_connected",
        "Game Connected",
        bridge_state_topic,
        "{{ ('ON' if value_json.game_connected else 'OFF') if (value_json.game_connected is defined and value_json.game_connected is not none) else (('ON' if value_json.connected else 'OFF') if (value_json.connected is defined and value_json.connected is not none) else None) }}",
        availability_topics=avail_diag,
        device_class="connectivity",
        entity_category="diagnostic",
    )
    add_pilot_binary(
        "sc_bridge_game_spawned",
        "Game Spawned",
        bridge_state_topic,
        "{{ ('ON' if value_json.game_spawned else 'OFF') if (value_json.game_spawned is defined and value_json.game_spawned is not none) else None }}",
        availability_topics=avail_diag,
        icon="mdi:account-check",
        entity_category="diagnostic",
    )

    # ------------------------------------------------------------------
    # 5.0 Command Entities (authoritatively driven by actions_allowlist.json)
    # ------------------------------------------------------------------
    allowlist_data = allowlist if allowlist is not None else load_actions_allowlist()
    for action_name, action_spec in allowlist_data.get("actions", {}).items():
        validate_mqtt_segment(action_name, label="action_name")
        ha = action_spec["ha_entity"]
        domain = ha["domain"]
        device = ship_dev if ha["device"] == "active_ship" else pilot_dev
        avail = _avail(topic_prefix, list(ha["availability_scope"]))
        command_topic = f"{topic_prefix}/command/{action_name}"

        if domain == "switch":
            extra = {
                "icon": ha["icon"],
                "command_topic": command_topic,
                "state_topic": ship_state_topic,
                "value_template": ha["state_template"],
                "payload_on": "ON",
                "payload_off": "OFF",
                "state_on": "ON",
                "state_off": "OFF",
            }
        elif domain == "button":
            extra = {
                "icon": ha["icon"],
                "command_topic": command_topic,
                "payload_press": ha.get("payload_press") or "PRESS",
            }
        else:
            raise ValueError(f"Unsupported HA entity domain {domain!r} in actions_allowlist.json")

        entities.append(
            _make_entity(
                domain=domain,
                entity_id=ha["entity_id"],
                name=ha["name"],
                device=device,
                availability_topics=avail,
                discovery_prefix=discovery_prefix,
                extra=extra,
            )
        )

    return entities
