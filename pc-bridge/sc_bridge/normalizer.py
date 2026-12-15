"""Telemetry normalizer converting protobuf or dict frames into contract JSON."""

from __future__ import annotations

import math
import re
from typing import Any

_ENTITY_ID_SUFFIX_RE = re.compile(r"[_-]\d{6,}$")

_ALTITUDE_SENTINEL = 3.4e38
_EXTERNAL_TEMP_SENTINEL = -273.14

_VEHICLE_TYPE_MAP = {
    0: "UNSPECIFIED",
    1: "SPACESHIP",
    2: "GROUND",
    3: "GRAVLEV",
    4: "BOAT",
}

_DEPLOYMENT_STATE_MAP = {
    0: "UNSPECIFIED",
    1: "RETRACTED",
    2: "DEPLOYING",
    3: "DEPLOYED",
    4: "RETRACTING",
}

_MASTER_MODE_MAP = {
    0: "UNSPECIFIED",
    1: "NAVIGATION",
    2: "SCM",
    3: "STEALTH",
}

_DOOR_OPEN_MAP = {
    0: "UNSPECIFIED",
    1: "OPENED",
    2: "CLOSED",
}

_DOOR_LOCK_MAP = {
    0: "UNSPECIFIED",
    1: "UNLOCKED",
    2: "LOCKED",
}

_ANNUNCIATOR_MAP = {
    0: "UNSPECIFIED",
    1: "NOMINAL",
    2: "OFF",
    3: "MINOR_FLASHING",
    4: "MINOR_ON",
    5: "MAJOR_FLASHING",
    6: "MAJOR_ON",
}

_COUNTERMEASURE_MAP = {
    0: "UNSPECIFIED",
    1: "DECOY",
    2: "NOISE",
}

_GAME_EVENT_MAP = {
    0: "UNSPECIFIED",
    1: "ACTOR_SPAWN",
    2: "ACTOR_DEAD",
    3: "ACTOR_ENTER_SEAT",
    4: "ACTOR_LEAVE_SEAT",
    5: "ACTOR_RESPAWN",
    6: "ACTOR_DOWNED",
}

_LOCOMOTION_MAP = {
    0: "UNSPECIFIED",
    1: "ON_FOOT",
    2: "EVA",
    3: "SEATED",
}

_CREW_ROLE_MAP = {
    0: "UNSPECIFIED",
    1: "PILOT",
    2: "GUNNER",
    3: "CREW",
}

_ANNUNCIATOR_FIELDS = (
    "pwr",
    "wpn",
    "thr",
    "shld",
    "cool",
    "qdrv",
    "radr",
    "prox",
    "hit",
    "misl",
)

_POWER_FIELDS = (
    "powerplants",
    "engines",
    "weapons",
    "coolers",
    "life_support",
    "gravity_generators",
    "sensors",
    "shield_generators",
    "shield_emitters",
)

_IFCS_AVAILABILITY_FIELDS = (
    "ifcs_coupled",
    "ifcs_esp",
    "ifcs_gravity_compensation",
    "ifcs_g_safe",
    "ifcs_cruise_mode",
    "ifcs_speed_limiter",
    "ifcs_proximity_assist",
    "ifcs_proximity_assist_landing",
    "ifcs_stability",
    "ifcs_core",
    "ifcs_wind_compensation",
    "ifcs_command_behaviour",
)

_FLIGHT_SETTINGS_BOOL_FIELDS = (
    "ifcs_spacebreak_enables_boost",
    "advanced_hud_enabled_scm",
    "advanced_hud_enabled_nav",
    "advanced_hud_labels",
    "course_prediction",
    "ifcs_g_safe_disabled_by_boost",
    "flight_light_amplification",
)

_WEAPONS_SETTINGS_FIELDS = (
    "fallback_convergence_distance",
    "magnified_ui",
    "precision_lines",
    "staggered_fire",
    "use_lag_pips",
    "use_single_pips",
    "use_fading_pips",
    "gimbals_locked",
)


def _is_dict(obj: Any) -> bool:
    return isinstance(obj, dict)


def _has_field(obj: Any, name: str) -> bool:
    if obj is None:
        return False
    if isinstance(obj, dict):
        return name in obj and obj[name] is not None
    has_fn = getattr(obj, "HasField", None)
    if callable(has_fn):
        try:
            return bool(has_fn(name))
        except ValueError:
            return getattr(obj, name, None) is not None
    return getattr(obj, name, None) is not None


def _get_val(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        val = obj.get(name, default)
        return default if val is None else val
    val = getattr(obj, name, default)
    return default if val is None else val


def _normalize_enum(value: Any, prefix: str, int_map: dict[int, str]) -> str:
    if value is None:
        return "UNSPECIFIED"
    if isinstance(value, bool):
        return "UNSPECIFIED"
    if isinstance(value, int):
        return int_map.get(value, "UNSPECIFIED")
    text = str(value).strip()
    if not text:
        return "UNSPECIFIED"
    if text.startswith(prefix):
        text = text[len(prefix) :]
    return text if text in int_map.values() else "UNSPECIFIED"


def _clean_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    f = float(value)
    if not math.isfinite(f):
        return default
    return f


def _clamp_ratio(value: Any) -> float:
    f = _clean_float(value, 0.0)
    if f <= 0.0:
        return 0.0
    if f >= 1.0:
        return 1.0
    return f


def _normalize_altitude(value: Any) -> float | None:
    if value is None:
        return None
    f = float(value)
    if not math.isfinite(f) or f >= _ALTITUDE_SENTINEL:
        return None
    return f


def _normalize_external_temp(value: Any) -> float | None:
    if value is None:
        return None
    f = float(value)
    if not math.isfinite(f) or f <= _EXTERNAL_TEMP_SENTINEL:
        return None
    return f


def _normalize_gauge(obj: Any) -> dict[str, float]:
    return {
        "current": _clean_float(_get_val(obj, "current", 0.0)),
        "max": _clean_float(_get_val(obj, "max", 0.0)),
    }


def _normalize_availability(obj: Any) -> dict[str, bool]:
    if obj is None:
        return {"enabled": False, "active": False}
    return {
        "enabled": bool(_get_val(obj, "enabled", False)),
        "active": bool(_get_val(obj, "active", False)),
    }


def _normalize_axes(obj: Any) -> dict[str, dict[str, float]]:
    axes: dict[str, dict[str, float]] = {}
    for axis in ("x", "y", "z"):
        axis_obj = _get_val(obj, axis, None)
        axes[axis] = {
            "resistance": _clean_float(_get_val(axis_obj, "resistance", 0.0)),
            "damping": _clean_float(_get_val(axis_obj, "damping", 0.0)),
        }
    return axes


def strip_entity_id(name: str) -> str:
    """Strip trailing Star Citizen entity ID suffixes like '_1234567890123'."""
    return _ENTITY_ID_SUFFIX_RE.sub("", name)


class TelemetryNormalizer:
    """Normalizes TelemetryStreamResponse protobuf or dict frames into contract payloads."""

    def __init__(
        self,
        *,
        expose_uec_balance: bool = True,
        strip_entity_ids: bool = True,
        gravity_deadband: float = 0.0005,
        include_raw: bool = False,
    ) -> None:
        self.expose_uec_balance = expose_uec_balance
        self.strip_entity_ids = strip_entity_ids
        self.gravity_deadband = float(gravity_deadband)
        self.include_raw = include_raw
        self._last_gravity: float | None = None

    def reset_state(self) -> None:
        self._last_gravity = None

    def _normalize_name(self, raw_value: str) -> tuple[str, str | None]:
        if self.strip_entity_ids:
            return strip_entity_id(raw_value), None
        return raw_value, raw_value

    def _apply_gravity_deadband(self, value: float) -> float:
        cleaned = _clean_float(value, 0.0)
        if self._last_gravity is not None and abs(cleaned - self._last_gravity) < self.gravity_deadband:
            return self._last_gravity
        self._last_gravity = cleaned
        return cleaned

    def normalize(
        self,
        frame: Any,
        *,
        source_mode: str,
        patch_mode: str,
        frame_seq: int,
        game_spawned: bool = True,
    ) -> dict[str, Any]:
        """Convert a raw protobuf/dict frame into a contract-compliant TelemetryPayload."""
        changed_groups: list[str] = []

        vehicle_out: dict[str, Any] | None = None
        if _has_field(frame, "vehicle"):
            vehicle_raw = _get_val(frame, "vehicle")
            vehicle_out = self._normalize_vehicle_frame(vehicle_raw, patch_mode=patch_mode)
            if vehicle_out["state"] is not None:
                changed_groups.append("vehicle.state")
                if (
                    vehicle_out["state"]["flight"] is not None
                    and vehicle_out["state"]["flight"]["instruments"] is not None
                ):
                    changed_groups.append("vehicle.instruments")

        weapons_out: dict[str, Any] | None = None
        if _has_field(frame, "weapons"):
            weapons_out = self._normalize_weapons_frame(_get_val(frame, "weapons"))
            changed_groups.append("weapons")

        events_out: dict[str, Any] | None = None
        if _has_field(frame, "events"):
            events_out = self._normalize_events_frame(_get_val(frame, "events"))
            if events_out["events"]:
                changed_groups.append("events")

        actor_out: dict[str, Any] | None = None
        if _has_field(frame, "actor"):
            actor_out = self._normalize_actor_frame(_get_val(frame, "actor"))
            if actor_out["vitals"] is not None:
                changed_groups.append("actor.vitals")
            if actor_out["state"] is not None:
                changed_groups.append("actor.state")
            if actor_out["environment"] is not None:
                changed_groups.append("actor.environment")

        ffb_out: dict[str, Any] | None = None
        if _has_field(frame, "force_feedback"):
            ffb_out = self._normalize_force_feedback_frame(_get_val(frame, "force_feedback"))
            changed_groups.append("force_feedback")

        turret_out: dict[str, Any] | None = None
        if _has_field(frame, "turret"):
            turret_out = self._normalize_turret_frame(_get_val(frame, "turret"))
            changed_groups.append("turret")

        raw_out: dict[str, Any] | None = None
        if self.include_raw:
            raw_out = self._extract_raw(frame)

        return {
            "source_mode": source_mode,
            "patch_mode": patch_mode,
            "frame_seq": int(frame_seq),
            "game_spawned": bool(game_spawned),
            "changed_groups": changed_groups,
            "vehicle": vehicle_out,
            "weapons": weapons_out,
            "events": events_out,
            "actor": actor_out,
            "force_feedback": ffb_out,
            "turret": turret_out,
            "raw": raw_out,
        }

    def _normalize_vehicle_frame(self, vehicle: Any, *, patch_mode: str) -> dict[str, Any]:
        if not _has_field(vehicle, "state"):
            return {"state": None}
        vstate = _get_val(vehicle, "state")

        raw_name = str(_get_val(vstate, "name", ""))
        norm_name, preserved_raw_name = self._normalize_name(raw_name)

        doors_out = None
        if _has_field(vstate, "doors"):
            doors = _get_val(vstate, "doors")
            doors_out = {
                "open_state": _normalize_enum(
                    _get_val(doors, "open_state", 0), "DOOR_OPEN_STATE_", _DOOR_OPEN_MAP
                ),
                "lock_state": _normalize_enum(
                    _get_val(doors, "lock_state", 0), "DOOR_LOCK_STATE_", _DOOR_LOCK_MAP
                ),
            }

        annunciators_out = None
        if _has_field(vstate, "annunciators"):
            ann = _get_val(vstate, "annunciators")
            annunciators_out = {
                field: _normalize_enum(
                    _get_val(ann, field, 0), "ANNUNCIATOR_STATE_", _ANNUNCIATOR_MAP
                )
                for field in _ANNUNCIATOR_FIELDS
            }

        flight_out = None
        if _has_field(vstate, "flight"):
            flight_out = self._normalize_flight(_get_val(vstate, "flight"))

        power_out = None
        if _has_field(vstate, "power"):
            pwr = _get_val(vstate, "power")
            power_out = {field: bool(_get_val(pwr, field, False)) for field in _POWER_FIELDS}

        shields_out = None
        if _has_field(vstate, "shields"):
            shields = _get_val(vstate, "shields")
            faces_raw = _get_val(shields, "faces", []) or []
            shields_out = {
                "level": _clamp_ratio(_get_val(shields, "level", 0.0)),
                "faces": [_clamp_ratio(f) for f in faces_raw],
            }

        health_out: float | None
        if patch_mode == "5.x":
            health_val = _get_val(vstate, "health", 0.0)
            health_out = _clamp_ratio(health_val)
        else:
            health_out = None

        master_mode_out = None
        if _has_field(vstate, "master_mode"):
            mm = _get_val(vstate, "master_mode")
            master_mode_out = {
                "mode": _normalize_enum(
                    _get_val(mm, "mode", 0), "VEHICLE_MASTER_MODE_", _MASTER_MODE_MAP
                ),
                "spooled": bool(_get_val(mm, "spooled", False)),
            }

        return {
            "state": {
                "name": norm_name,
                "raw_name": preserved_raw_name,
                "class_name": str(_get_val(vstate, "class_name", "")),
                "manufacturer": str(_get_val(vstate, "manufacturer", "")),
                "type": _normalize_enum(
                    _get_val(vstate, "type", 0), "VEHICLE_TYPE_", _VEHICLE_TYPE_MAP
                ),
                "lights_enabled": bool(_get_val(vstate, "lights_enabled", False)),
                "doors": doors_out,
                "annunciators": annunciators_out,
                "flight": flight_out,
                "power": power_out,
                "shields": shields_out,
                "health": health_out,
                "master_mode": master_mode_out,
            }
        }

    def _normalize_flight(self, flight: Any) -> dict[str, Any]:
        state_out = None
        if _has_field(flight, "state"):
            fstate = _get_val(flight, "state")
            state_out = {
                "is_landed": bool(_get_val(fstate, "is_landed", False)),
                "gear": (
                    _normalize_enum(
                        _get_val(fstate, "gear", 0),
                        "VEHICLE_COMPONENT_DEPLOYMENT_STATE_",
                        _DEPLOYMENT_STATE_MAP,
                    )
                    if _has_field(fstate, "gear")
                    else None
                ),
                "vtol": (
                    _normalize_enum(
                        _get_val(fstate, "vtol", 0),
                        "VEHICLE_COMPONENT_DEPLOYMENT_STATE_",
                        _DEPLOYMENT_STATE_MAP,
                    )
                    if _has_field(fstate, "vtol")
                    else None
                ),
                "transformation": (
                    _normalize_enum(
                        _get_val(fstate, "transformation", 0),
                        "VEHICLE_COMPONENT_DEPLOYMENT_STATE_",
                        _DEPLOYMENT_STATE_MAP,
                    )
                    if _has_field(fstate, "transformation")
                    else None
                ),
            }

        settings_out = None
        if _has_field(flight, "settings"):
            fsettings = _get_val(flight, "settings")
            settings_out = {}
            for field in _IFCS_AVAILABILITY_FIELDS:
                settings_out[field] = _normalize_availability(_get_val(fsettings, field, None))
            for field in _FLIGHT_SETTINGS_BOOL_FIELDS:
                settings_out[field] = bool(_get_val(fsettings, field, False))

        instruments_out = None
        if _has_field(flight, "instruments"):
            inst = _get_val(flight, "instruments")
            g_meter_out = None
            if _has_field(inst, "g_meter"):
                g_meter_out = _normalize_gauge(_get_val(inst, "g_meter"))

            boost_raw = _get_val(inst, "boost", None)
            boost_out = {
                "engaged": bool(_get_val(boost_raw, "engaged", False)),
                "output": _clamp_ratio(_get_val(boost_raw, "output", 0.0)),
                "reserves": _clamp_ratio(_get_val(boost_raw, "reserves", 0.0)),
                "critical": bool(_get_val(boost_raw, "critical", False)),
            }

            instruments_out = {
                "speed": _clean_float(_get_val(inst, "speed", 0.0)),
                "hydrogen_fuel": _clamp_ratio(_get_val(inst, "hydrogen_fuel", 0.0)),
                "quantum_fuel": _clamp_ratio(_get_val(inst, "quantum_fuel", 0.0)),
                "g_meter": g_meter_out,
                "boost": boost_out,
                "altitude": _normalize_altitude(_get_val(inst, "altitude", None)),
                "radar_altitude": _normalize_altitude(_get_val(inst, "radar_altitude", None)),
                "vertical_speed_indicator": _clean_float(
                    _get_val(inst, "vertical_speed_indicator", 0.0)
                ),
                "atmospheric_density": _clean_float(_get_val(inst, "atmospheric_density", 0.0)),
                "heading": _clean_float(_get_val(inst, "heading", 0.0)),
            }

        return {
            "state": state_out,
            "settings": settings_out,
            "instruments": instruments_out,
        }

    def _normalize_weapons_frame(self, weapons_frame: Any) -> dict[str, Any]:
        settings_out = None
        if _has_field(weapons_frame, "settings"):
            wsettings = _get_val(weapons_frame, "settings")
            settings_out = {
                field: bool(_get_val(wsettings, field, False))
                for field in _WEAPONS_SETTINGS_FIELDS
            }

        weapons_list: list[dict[str, Any]] = []
        for item in _get_val(weapons_frame, "weapons", []) or []:
            raw_wname = str(_get_val(item, "name", ""))
            wname, wraw = self._normalize_name(raw_wname)
            weapons_list.append(
                {
                    "name": wname,
                    "raw_name": wraw,
                    "is_powered": bool(_get_val(item, "is_powered", False)),
                    "ready_to_fire": bool(_get_val(item, "ready_to_fire", False)),
                    "contained_in_preset": bool(_get_val(item, "contained_in_preset", False)),
                }
            )

        cm_list: list[dict[str, Any]] = []
        for cm in _get_val(weapons_frame, "countermeasures", []) or []:
            cm_list.append(
                {
                    "type": _normalize_enum(
                        _get_val(cm, "type", 0), "COUNTERMEASURE_TYPE_", _COUNTERMEASURE_MAP
                    ),
                    "amount": max(0, int(_get_val(cm, "amount", 0))),
                }
            )

        return {
            "settings": settings_out,
            "preset_index": max(0, int(_get_val(weapons_frame, "preset_index", 0))),
            "preset_name": str(_get_val(weapons_frame, "preset_name", "")),
            "weapons": weapons_list,
            "countermeasures": cm_list,
        }

    def _normalize_events_frame(self, events_frame: Any) -> dict[str, Any]:
        items: list[dict[str, str]] = []
        for ev in _get_val(events_frame, "events", []) or []:
            items.append(
                {
                    "type": _normalize_enum(
                        _get_val(ev, "type", 0), "GAME_EVENT_TYPE_", _GAME_EVENT_MAP
                    )
                }
            )
        return {"events": items}

    def _normalize_actor_frame(self, actor: Any) -> dict[str, Any]:
        vitals_out = None
        if _has_field(actor, "vitals"):
            vitals = _get_val(actor, "vitals")
            raw_gravity = _clean_float(_get_val(vitals, "gravity", 0.0))
            vitals_out = {
                "health": _normalize_gauge(_get_val(vitals, "health", None)),
                "oxygen": _normalize_gauge(_get_val(vitals, "oxygen", None)),
                "hunger": _normalize_gauge(_get_val(vitals, "hunger", None)),
                "thirst": _normalize_gauge(_get_val(vitals, "thirst", None)),
                "body_temperature": _normalize_gauge(_get_val(vitals, "body_temperature", None)),
                "heart_rate": _clean_float(_get_val(vitals, "heart_rate", 0.0)),
                "gravity": self._apply_gravity_deadband(raw_gravity),
                "pressure": _clean_float(_get_val(vitals, "pressure", 0.0)),
                "intoxication_level": int(_get_val(vitals, "intoxication_level", 0)),
            }

        state_out = None
        if _has_field(actor, "state"):
            astate = _get_val(actor, "state")
            uec_val = _get_val(astate, "uec_balance", 0)
            state_out = {
                "locomotion": _normalize_enum(
                    _get_val(astate, "locomotion", 0),
                    "ACTOR_LOCOMOTION_STATE_",
                    _LOCOMOTION_MAP,
                ),
                "crew_role": _normalize_enum(
                    _get_val(astate, "crew_role", 0), "ACTOR_CREW_ROLE_", _CREW_ROLE_MAP
                ),
                "seat_name": str(_get_val(astate, "seat_name", "")),
                "uec_balance": int(uec_val) if self.expose_uec_balance else None,
            }

        env_out = None
        if _has_field(actor, "environment"):
            env = _get_val(actor, "environment")
            env_out = {
                "external_temperature": _normalize_external_temp(
                    _get_val(env, "external_temperature", None)
                ),
                "ambient_radiation_rate": _clean_float(
                    _get_val(env, "ambient_radiation_rate", 0.0)
                ),
                "breathable_atmosphere": bool(_get_val(env, "breathable_atmosphere", False)),
            }

        return {
            "vitals": vitals_out,
            "state": state_out,
            "environment": env_out,
        }

    def _normalize_force_feedback_frame(self, ffb: Any) -> dict[str, Any]:
        return {
            "angular": _normalize_axes(_get_val(ffb, "angular")) if _has_field(ffb, "angular") else None,
            "linear": _normalize_axes(_get_val(ffb, "linear")) if _has_field(ffb, "linear") else None,
            "gunfire": _clean_float(_get_val(ffb, "gunfire", 0.0)),
            "stick_shaker": _clean_float(_get_val(ffb, "stick_shaker", 0.0)),
        }

    def _normalize_turret_frame(self, turret: Any) -> dict[str, Any]:
        return {
            "light_amplification": bool(_get_val(turret, "light_amplification", False))
        }

    def _extract_raw(self, frame: Any) -> dict[str, Any] | None:
        if _is_dict(frame):
            return dict(frame)
        try:
            from google.protobuf.json_format import MessageToDict

            return MessageToDict(frame, preserving_proto_field_name=True)
        except Exception:
            return None
