"""Deterministic & scenario-driven synthetic Star Citizen telemetry generator."""

from __future__ import annotations

import copy
import math
from typing import Any

_SCENARIO_ALIASES = {
    "default": "5x_cycle",
    "flight_cycle": "5x_cycle",
    "5x": "5x_cycle",
    "5x_cycle": "5x_cycle",
    "4x": "4x_cycle",
    "patch_4x": "4x_cycle",
    "4x_cycle": "4x_cycle",
    "on_foot": "on_foot",
    "vitals_alert": "vitals_alert",
    "high_rate": "high_rate",
}


class MockTelemetrySource:
    """Generates raw TelemetryStreamResponse-shaped dictionaries for testing and --mock mode."""

    def __init__(self, scenario: str = "5x_cycle") -> None:
        canonical = _SCENARIO_ALIASES.get(scenario.lower(), scenario.lower())
        if canonical not in {
            "5x_cycle",
            "4x_cycle",
            "on_foot",
            "vitals_alert",
            "high_rate",
        }:
            raise ValueError(f"Unknown mock scenario: {scenario}")
        self.scenario = canonical
        self._tick = 0
        self._state: dict[str, Any] = {
            "lights_enabled": False,
            "gear": "DEPLOYED",
            "vtol": "RETRACTED",
            "doors_open": "CLOSED",
            "doors_lock": "UNLOCKED",
            "ifcs_coupled": True,
            "ifcs_cruise_mode": False,
            "ifcs_speed_limiter": True,
            "ifcs_esp": True,
            "ifcs_g_safe": True,
            "power_engines": True,
            "power_weapons": True,
            "power_shields": True,
            "master_mode": "SCM",
            "decoy_count": 12,
            "noise_count": 8,
            "seated_override": None,
            "last_ping_hold_ms": None,
        }

    @property
    def patch_mode(self) -> str:
        return "4.x" if self.scenario == "4x_cycle" else "5.x"

    @property
    def actions_supported(self) -> bool:
        return self.patch_mode == "5.x"

    def list_triggerable_actions(self) -> list[dict[str, Any]]:
        if not self.actions_supported:
            return []
        return [
            {"action_name": "v_lights", "category": "lights_controller", "holdable": False},
            {"action_name": "v_flightready", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_open_all_doors", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_close_all_doors", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_lock_all_doors", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_unlock_all_doors", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_toggle_landing_system", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_toggle_vtol", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_coupled", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_cruise_mode", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_speed_limiter", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_esp", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_gsafe", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_toggle_qdrive_engagement", "category": "spaceship_quantum", "holdable": False},
            {"action_name": "v_invoke_ping", "category": "spaceship_radar", "holdable": True},
            {"action_name": "v_power_toggle_all", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_power_toggle_thrusters", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_power_toggle_weapons", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_power_toggle_shields", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_master_mode_cycle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_weapon_countermeasure_decoy_launch", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_weapon_countermeasure_noise_launch", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_exit_seat", "category": "seat_general", "holdable": False},
            {"action_name": "v_fire_weapon_group_1", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_self_destruct", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_eject", "category": "seat_general", "holdable": False},
        ]

    def trigger_action(self, action_name: str, hold_ms: int | None = None) -> tuple[str, str]:
        """Mutate mock state to simulate executing an allowlisted 5.0+ game action."""
        if not self.actions_supported:
            return "FAILED", "Actions not supported in 4.x mock mode"

        s = self._state
        if action_name == "v_lights":
            s["lights_enabled"] = not s["lights_enabled"]
        elif action_name == "v_toggle_landing_system":
            s["gear"] = "RETRACTED" if s["gear"] in ("DEPLOYED", "DEPLOYING") else "DEPLOYED"
        elif action_name == "v_toggle_vtol":
            s["vtol"] = "RETRACTED" if s["vtol"] in ("DEPLOYED", "DEPLOYING") else "DEPLOYED"
        elif action_name == "v_ifcs_toggle_coupled":
            s["ifcs_coupled"] = not s["ifcs_coupled"]
        elif action_name == "v_ifcs_toggle_cruise_mode":
            s["ifcs_cruise_mode"] = not s["ifcs_cruise_mode"]
        elif action_name == "v_ifcs_toggle_speed_limiter":
            s["ifcs_speed_limiter"] = not s["ifcs_speed_limiter"]
        elif action_name == "v_ifcs_toggle_esp":
            s["ifcs_esp"] = not s["ifcs_esp"]
        elif action_name == "v_ifcs_toggle_gsafe":
            s["ifcs_g_safe"] = not s["ifcs_g_safe"]
        elif action_name == "v_power_toggle_thrusters":
            s["power_engines"] = not s["power_engines"]
        elif action_name == "v_power_toggle_weapons":
            s["power_weapons"] = not s["power_weapons"]
        elif action_name == "v_power_toggle_shields":
            s["power_shields"] = not s["power_shields"]
        elif action_name == "v_power_toggle_all":
            new_val = not (s["power_engines"] and s["power_weapons"] and s["power_shields"])
            s["power_engines"] = new_val
            s["power_weapons"] = new_val
            s["power_shields"] = new_val
        elif action_name == "v_flightready":
            s["power_engines"] = True
            s["power_weapons"] = True
            s["power_shields"] = True
        elif action_name == "v_open_all_doors":
            s["doors_open"] = "OPENED"
        elif action_name == "v_close_all_doors":
            s["doors_open"] = "CLOSED"
        elif action_name == "v_lock_all_doors":
            s["doors_lock"] = "LOCKED"
        elif action_name == "v_unlock_all_doors":
            s["doors_lock"] = "UNLOCKED"
        elif action_name == "v_master_mode_cycle":
            modes = ["SCM", "NAVIGATION", "STEALTH"]
            idx = modes.index(s["master_mode"]) if s["master_mode"] in modes else 0
            s["master_mode"] = modes[(idx + 1) % len(modes)]
        elif action_name == "v_weapon_countermeasure_decoy_launch":
            s["decoy_count"] = max(0, int(s["decoy_count"]) - 1)
        elif action_name == "v_weapon_countermeasure_noise_launch":
            s["noise_count"] = max(0, int(s["noise_count"]) - 1)
        elif action_name == "v_exit_seat":
            s["seated_override"] = False
        elif action_name == "v_invoke_ping":
            s["last_ping_hold_ms"] = hold_ms

        return "OK", f"Mock executed {action_name}"

    def next_frame(self) -> dict[str, Any]:
        """Generate the next synthetic raw frame (advancing internal tick)."""
        idx = self._tick
        self._tick += 1

        if self.scenario == "on_foot":
            return self._build_on_foot_frame(idx)
        if self.scenario == "vitals_alert":
            return self._build_vitals_alert_frame(idx)
        if self.scenario == "high_rate":
            return self._build_high_rate_frame(idx)
        if self.scenario == "4x_cycle":
            return self._build_cycle_frame(idx, is_5x=False)
        return self._build_cycle_frame(idx, is_5x=True)

    def _build_cycle_frame(self, idx: int, *, is_5x: bool) -> dict[str, Any]:
        phase = idx % 24
        events: list[dict[str, str]] = []

        if idx == 0:
            events.append({"type": "GAME_EVENT_TYPE_ACTOR_SPAWN"})

        # Phases:
        # 0..1: on foot before boarding (unless seated_override is True)
        # 2: enter seat
        # 3..19: seated flight
        # 20..23: leave seat -> on foot
        if self._state["seated_override"] is False:
            seated = False
        else:
            seated = 2 <= phase <= 19

        if phase == 2 and self._state["seated_override"] is not False:
            events.append({"type": "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"})
        elif phase == 20 and self._state["seated_override"] is not False:
            events.append({"type": "GAME_EVENT_TYPE_ACTOR_LEAVE_SEAT"})

        if not seated:
            frame = self._base_actor_only_frame(
                idx,
                locomotion="ACTOR_LOCOMOTION_STATE_ON_FOOT",
                external_temp=21.5 if phase != 1 else -273.15,
            )
            if events:
                frame["events"] = {"events": events}
            return frame

        # Flight progression during seated phase
        flight_step = max(0, phase - 2)
        is_landed = flight_step < 2 or flight_step > 15
        speed = 0.0 if is_landed else round(45.0 + 18.0 * math.sin(flight_step * 0.45), 2)
        altitude = 3.4028235e38 if flight_step in (10, 11) else round(120.0 + flight_step * 35.0, 2)
        radar_alt = 3.4028235e38 if is_landed is False and flight_step > 8 else round(15.0 + flight_step * 5.0, 2)
        gear = self._state["gear"] if is_landed else "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"
        if flight_step == 3:
            gear = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTING"
        elif flight_step == 15:
            gear = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING"

        boost_engaged = flight_step in (6, 7)
        boost_critical = flight_step == 7
        lights = self._state["lights_enabled"] or (flight_step in (4, 5, 14))

        frame = self._base_seated_frame(
            idx=idx,
            is_5x=is_5x,
            is_landed=is_landed,
            gear=gear,
            lights_enabled=lights,
            speed=speed,
            altitude=altitude,
            radar_altitude=radar_alt,
            boost_engaged=boost_engaged,
            boost_critical=boost_critical,
        )
        if events:
            frame["events"] = {"events": events}
        return frame

    def _build_on_foot_frame(self, idx: int) -> dict[str, Any]:
        eva = (idx % 6) >= 3
        locomotion = "ACTOR_LOCOMOTION_STATE_EVA" if eva else "ACTOR_LOCOMOTION_STATE_ON_FOOT"
        ext_temp = -273.15 if eva else 20.5 + (idx % 3) * 0.5
        frame = self._base_actor_only_frame(idx, locomotion=locomotion, external_temp=ext_temp)
        frame["actor"]["environment"]["breathable_atmosphere"] = not eva
        if idx == 0:
            frame["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_SPAWN"}]}
        return frame

    def _build_vitals_alert_frame(self, idx: int) -> dict[str, Any]:
        frame = self._base_actor_only_frame(idx, locomotion="ACTOR_LOCOMOTION_STATE_ON_FOOT", external_temp=48.0)
        step = idx % 6
        vitals = frame["actor"]["vitals"]
        env = frame["actor"]["environment"]
        if step == 1:
            vitals["health"] = {"current": 24.0, "max": 100.0}
        elif step == 2:
            vitals["oxygen"] = {"current": 18.0, "max": 100.0}
        elif step == 3:
            vitals["heart_rate"] = 152.0
            vitals["body_temperature"] = {"current": 39.1, "max": 42.0}
        elif step == 4:
            vitals["intoxication_level"] = 2
            env["ambient_radiation_rate"] = 0.45
        elif step == 5:
            vitals["hunger"] = {"current": 15.0, "max": 100.0}
            vitals["thirst"] = {"current": 12.0, "max": 100.0}
        return frame

    def _build_high_rate_frame(self, idx: int) -> dict[str, Any]:
        # Tiny oscillations below delta thresholds interspersed with discrete switches
        frame = self._base_seated_frame(
            idx=idx,
            is_5x=True,
            is_landed=False,
            gear="VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
            lights_enabled=(idx % 20) >= 10,
            speed=180.0 + (idx % 5) * 0.15,
            altitude=500.0 + (idx % 4) * 0.5,
            radar_altitude=150.0 + (idx % 4) * 0.1,
            boost_engaged=False,
            boost_critical=False,
        )
        if idx % 25 == 5:
            frame["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"}]}
        return frame

    def _base_actor_only_frame(
        self, idx: int, *, locomotion: str, external_temp: float
    ) -> dict[str, Any]:
        return {
            "vehicle": None,
            "weapons": None,
            "events": None,
            "actor": {
                "vitals": {
                    "health": {"current": 100.0, "max": 100.0},
                    "oxygen": {"current": 99.5 - (idx % 4) * 0.1, "max": 100.0},
                    "hunger": {"current": 92.0, "max": 100.0},
                    "thirst": {"current": 90.0, "max": 100.0},
                    "body_temperature": {"current": 37.0, "max": 42.0},
                    "heart_rate": 68.0 + (idx % 3) * 0.2,
                    "gravity": 1.0 + (0.0001 if idx % 2 else 0.0),
                    "pressure": 1.0,
                    "intoxication_level": 0,
                },
                "state": {
                    "locomotion": locomotion,
                    "crew_role": "ACTOR_CREW_ROLE_UNSPECIFIED",
                    "seat_name": "",
                    "uec_balance": 125000,
                },
                "environment": {
                    "external_temperature": external_temp,
                    "ambient_radiation_rate": 0.0,
                    "breathable_atmosphere": True,
                },
            },
            "force_feedback": None,
            "turret": None,
        }

    def _base_seated_frame(
        self,
        *,
        idx: int,
        is_5x: bool,
        is_landed: bool,
        gear: str,
        lights_enabled: bool,
        speed: float,
        altitude: float,
        radar_altitude: float,
        boost_engaged: bool,
        boost_critical: bool,
    ) -> dict[str, Any]:
        s = self._state
        vstate: dict[str, Any] = {
            "name": "AEGS_Avenger_Titan_9876543210123",
            "class_name": "AEGS_Avenger_Titan",
            "manufacturer": "Aegis Dynamics",
            "type": "VEHICLE_TYPE_SPACESHIP",
            "lights_enabled": lights_enabled,
            "doors": {
                "open_state": f"DOOR_OPEN_STATE_{s['doors_open']}",
                "lock_state": f"DOOR_LOCK_STATE_{s['doors_lock']}",
            },
            "annunciators": {
                "pwr": "ANNUNCIATOR_STATE_NOMINAL",
                "wpn": "ANNUNCIATOR_STATE_NOMINAL",
                "thr": "ANNUNCIATOR_STATE_MAJOR_ON" if boost_critical else "ANNUNCIATOR_STATE_NOMINAL",
                "shld": "ANNUNCIATOR_STATE_NOMINAL" if is_5x else "ANNUNCIATOR_STATE_OFF",
                "cool": "ANNUNCIATOR_STATE_NOMINAL",
                "qdrv": "ANNUNCIATOR_STATE_NOMINAL",
                "radr": "ANNUNCIATOR_STATE_NOMINAL",
                "prox": "ANNUNCIATOR_STATE_MINOR_FLASHING" if is_landed else "ANNUNCIATOR_STATE_OFF",
                "hit": "ANNUNCIATOR_STATE_OFF",
                "misl": "ANNUNCIATOR_STATE_OFF",
            },
            "flight": {
                "state": {
                    "is_landed": is_landed,
                    "gear": gear,
                    "vtol": f"VEHICLE_COMPONENT_DEPLOYMENT_STATE_{s['vtol']}",
                    "transformation": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
                },
                "settings": {
                    "ifcs_coupled": {"enabled": s["ifcs_coupled"], "active": s["ifcs_coupled"]},
                    "ifcs_esp": {"enabled": s["ifcs_esp"], "active": s["ifcs_esp"]},
                    "ifcs_gravity_compensation": {"enabled": True, "active": not is_landed},
                    "ifcs_g_safe": {"enabled": s["ifcs_g_safe"], "active": not boost_engaged},
                    "ifcs_cruise_mode": {"enabled": s["ifcs_cruise_mode"], "active": s["ifcs_cruise_mode"]},
                    "ifcs_spacebreak_enables_boost": False,
                    "ifcs_speed_limiter": {"enabled": s["ifcs_speed_limiter"], "active": s["ifcs_speed_limiter"]},
                    "ifcs_proximity_assist": {"enabled": False, "active": False},
                    "ifcs_proximity_assist_landing": {"enabled": True, "active": is_landed},
                    "ifcs_stability": {"enabled": True, "active": True},
                    "ifcs_core": {"enabled": True, "active": True},
                    "advanced_hud_enabled_scm": s["master_mode"] == "SCM",
                    "advanced_hud_enabled_nav": s["master_mode"] == "NAVIGATION",
                    "advanced_hud_labels": True,
                    "course_prediction": True,
                    "ifcs_wind_compensation": {"enabled": True, "active": not is_landed},
                    "ifcs_g_safe_disabled_by_boost": boost_engaged,
                    "ifcs_command_behaviour": {"enabled": False, "active": False},
                    "flight_light_amplification": False,
                },
                "instruments": {
                    "speed": speed,
                    "hydrogen_fuel": max(0.0, 0.94 - (idx % 20) * 0.002),
                    "quantum_fuel": 0.88,
                    "g_meter": {"current": 1.0 + (2.4 if boost_engaged else 0.1), "max": 8.5},
                    "boost": {
                        "engaged": boost_engaged,
                        "output": 0.85 if boost_engaged else 0.0,
                        "reserves": 0.22 if boost_critical else 0.95,
                        "critical": boost_critical,
                    },
                    "altitude": altitude,
                    "radar_altitude": radar_altitude,
                    "vertical_speed_indicator": 0.0 if is_landed else round(8.5 * math.cos(idx * 0.3), 2),
                    "atmospheric_density": 0.82 if altitude < 1000.0 else 0.02,
                    "heading": float((idx * 7) % 360),
                },
            },
            "power": {
                "powerplants": True,
                "engines": s["power_engines"],
                "weapons": s["power_weapons"],
                "coolers": True,
                "life_support": True,
                "gravity_generators": True,
                "sensors": True,
                "shield_generators": s["power_shields"],
                "shield_emitters": s["power_shields"],
            },
            "shields": (
                {
                    "level": 0.96 if s["power_shields"] else 0.0,
                    "faces": (
                        [0.98, 0.95, 0.96, 0.95]
                        if s["power_shields"]
                        else [0.0, 0.0, 0.0, 0.0]
                    ),
                }
                if is_5x
                else None
            ),
            "health": 1.0 if is_5x else 0.0,
            "master_mode": (
                {
                    "mode": f"VEHICLE_MASTER_MODE_{s['master_mode']}",
                    "spooled": s["master_mode"] == "NAVIGATION",
                }
                if is_5x
                else None
            ),
        }

        return copy.deepcopy(
            {
                "vehicle": {"state": vstate},
                "weapons": {
                    "settings": {
                        "fallback_convergence_distance": False,
                        "magnified_ui": False,
                        "precision_lines": False,
                        "staggered_fire": False,
                        "use_lag_pips": True,
                        "use_single_pips": False,
                        "use_fading_pips": False,
                        "gimbals_locked": False,
                    },
                    "preset_index": 0,
                    "preset_name": "Default",
                    "weapons": [
                        {
                            "name": "KLWE_LaserRepeater_S3_1122334455667",
                            "is_powered": s["power_weapons"],
                            "ready_to_fire": s["power_weapons"],
                            "contained_in_preset": True,
                        },
                        {
                            "name": "BEHR_BallisticGatling_S4_7654321098765",
                            "is_powered": s["power_weapons"],
                            "ready_to_fire": s["power_weapons"],
                            "contained_in_preset": True,
                        },
                    ],
                    "countermeasures": [
                        {"type": "COUNTERMEASURE_TYPE_DECOY", "amount": s["decoy_count"]},
                        {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": s["noise_count"]},
                    ],
                },
                "events": None,
                "actor": {
                    "vitals": {
                        "health": {"current": 100.0, "max": 100.0},
                        "oxygen": {"current": 100.0, "max": 100.0},
                        "hunger": {"current": 95.0, "max": 100.0},
                        "thirst": {"current": 93.0, "max": 100.0},
                        "body_temperature": {"current": 37.0, "max": 42.0},
                        "heart_rate": 74.0 if not boost_engaged else 108.0,
                        "gravity": 1.0,
                        "pressure": 1.0,
                        "intoxication_level": 0,
                    },
                    "state": {
                        "locomotion": "ACTOR_LOCOMOTION_STATE_SEATED",
                        "crew_role": "ACTOR_CREW_ROLE_PILOT",
                        "seat_name": "SeatDriver",
                        "uec_balance": 125000,
                    },
                    "environment": {
                        "external_temperature": 21.0,
                        "ambient_radiation_rate": 0.0,
                        "breathable_atmosphere": True,
                    },
                },
                "force_feedback": {
                    "angular": {
                        "x": {"resistance": 0.12 if not is_landed else 0.0, "damping": 0.05},
                        "y": {"resistance": 0.12 if not is_landed else 0.0, "damping": 0.05},
                        "z": {"resistance": 0.08 if not is_landed else 0.0, "damping": 0.04},
                    },
                    "linear": {
                        "x": {"resistance": 0.05, "damping": 0.02},
                        "y": {"resistance": 0.05, "damping": 0.02},
                        "z": {"resistance": 0.05, "damping": 0.02},
                    },
                    "gunfire": 0.0,
                    "stick_shaker": 0.35 if boost_critical else 0.0,
                },
                "turret": {"light_amplification": False},
            }
        )
