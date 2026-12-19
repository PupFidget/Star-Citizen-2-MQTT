"""Deterministic & scenario-driven synthetic Star Citizen 5.0 LIVE telemetry generator."""

from __future__ import annotations

import copy
import math
from typing import Any

from . import PATCH_MODE

_SCENARIO_ALIASES = {
    "default": "flight_cycle",
    "flight_cycle": "flight_cycle",
    "5x": "flight_cycle",
    "5x_cycle": "flight_cycle",
    "on_foot": "on_foot",
    "vitals_alert": "vitals_alert",
    "high_rate": "high_rate",
}


class MockTelemetrySource:
    """Generates raw official sc.game.telemetry.v1 (sc-5.0.4) frames for testing and --mock mode."""

    def __init__(self, scenario: str = "flight_cycle") -> None:
        canonical = _SCENARIO_ALIASES.get(scenario.lower(), scenario.lower())
        if canonical not in {
            "flight_cycle",
            "on_foot",
            "vitals_alert",
            "high_rate",
        }:
            raise ValueError(f"Unknown mock scenario: {scenario}")
        self.scenario = canonical
        self._tick = 0
        self._contract_rev = 1
        self._last_sent_contract_rev = 0
        self._state: dict[str, Any] = {
            "lights_enabled": False,
            "gear": "DEPLOYED",
            "vtol": "RETRACTED",
            "transformation": "RETRACTED",
            "doors_open": "CLOSED",
            "doors_lock": "UNLOCKED",
            "ifcs_coupled": True,
            "ifcs_cruise_mode": False,
            "ifcs_speed_limiter": True,
            "ifcs_esp": True,
            "ifcs_g_safe": True,
            "ifcs_proximity_assist": False,
            "ifcs_stability": True,
            "ifcs_gravity_compensation": True,
            "ifcs_wind_compensation": True,
            "flight_light_amplification": False,
            "power_engines": True,
            "power_weapons": True,
            "power_shields": True,
            "master_mode": "SCM",
            "operator_mode": "FLIGHT",
            "g_max": 8.5,
            "decoy_count": 12,
            "noise_count": 8,
            "seated_override": None,
            "last_ping_hold_ms": None,
        }

    @property
    def patch_mode(self) -> str:
        return PATCH_MODE

    @property
    def actions_supported(self) -> bool:
        return True

    def list_triggerable_actions(self) -> list[dict[str, Any]]:
        """Return official sc-5.0.4 triggerable actions plus blocked examples for safety testing."""
        return [
            {"action_name": "v_lights", "category": "lights_controller", "holdable": False},
            {"action_name": "v_toggle_landing_system", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_vtol_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_vector_decoupling_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_esp", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_gravity_compensation_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_toggle_gforce_safety", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_throttle_swap_mode", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_speed_limiter_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_proximity_assist_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_stability_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_ifcs_wind_compensation_toggle", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_power_toggle", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_power_toggle_thrusters", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_power_toggle_weapons", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_power_toggle_shields", "category": "spaceship_power", "holdable": False},
            {"action_name": "v_toggle_all_doors", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_toggle_all_doorlocks", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_light_amplification_toggle", "category": "seat_general", "holdable": False},
            {"action_name": "v_master_mode_set_scm", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_master_mode_set_stealth", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_operator_mode_cycle_forward", "category": "seat_general", "holdable": False},
            {"action_name": "v_ifcs_reset_gmeter_max", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_invoke_ping", "category": "spaceship_radar", "holdable": True},
            {"action_name": "v_transform_deploy", "category": "spaceship_movement", "holdable": False},
            {"action_name": "v_transform_retract", "category": "spaceship_movement", "holdable": False},
            # Blocked by safety denylist / not allowlisted (included to mirror game responses)
            {"action_name": "v_attack1", "category": "spaceship_weapons", "holdable": False},
            {"action_name": "v_self_destruct", "category": "spaceship_general", "holdable": False},
            {"action_name": "v_eject", "category": "seat_general", "holdable": False},
        ]

    def trigger_action(self, action_name: str, hold_ms: int | None = None) -> tuple[str, str]:
        """Mutate mock state to simulate executing an allowlisted official 5.0 LIVE action."""
        s = self._state
        if action_name == "v_lights":
            s["lights_enabled"] = not s["lights_enabled"]
        elif action_name == "v_toggle_landing_system":
            s["gear"] = "RETRACTED" if s["gear"] in ("DEPLOYED", "DEPLOYING") else "DEPLOYED"
        elif action_name == "v_vtol_toggle":
            s["vtol"] = "RETRACTED" if s["vtol"] in ("DEPLOYED", "DEPLOYING") else "DEPLOYED"
        elif action_name == "v_transform_deploy":
            s["transformation"] = "DEPLOYED"
        elif action_name == "v_transform_retract":
            s["transformation"] = "RETRACTED"
        elif action_name == "v_ifcs_vector_decoupling_toggle":
            s["ifcs_coupled"] = not s["ifcs_coupled"]
        elif action_name == "v_ifcs_throttle_swap_mode":
            s["ifcs_cruise_mode"] = not s["ifcs_cruise_mode"]
        elif action_name == "v_ifcs_speed_limiter_toggle":
            s["ifcs_speed_limiter"] = not s["ifcs_speed_limiter"]
        elif action_name == "v_ifcs_toggle_esp":
            s["ifcs_esp"] = not s["ifcs_esp"]
        elif action_name == "v_ifcs_toggle_gforce_safety":
            s["ifcs_g_safe"] = not s["ifcs_g_safe"]
        elif action_name == "v_ifcs_gravity_compensation_toggle":
            s["ifcs_gravity_compensation"] = not s["ifcs_gravity_compensation"]
        elif action_name == "v_ifcs_proximity_assist_toggle":
            s["ifcs_proximity_assist"] = not s["ifcs_proximity_assist"]
        elif action_name == "v_ifcs_stability_toggle":
            s["ifcs_stability"] = not s["ifcs_stability"]
        elif action_name == "v_ifcs_wind_compensation_toggle":
            s["ifcs_wind_compensation"] = not s["ifcs_wind_compensation"]
        elif action_name == "v_light_amplification_toggle":
            s["flight_light_amplification"] = not s["flight_light_amplification"]
        elif action_name == "v_power_toggle_thrusters":
            s["power_engines"] = not s["power_engines"]
        elif action_name == "v_power_toggle_weapons":
            s["power_weapons"] = not s["power_weapons"]
        elif action_name == "v_power_toggle_shields":
            s["power_shields"] = not s["power_shields"]
        elif action_name == "v_power_toggle":
            new_val = not (s["power_engines"] and s["power_weapons"] and s["power_shields"])
            s["power_engines"] = new_val
            s["power_weapons"] = new_val
            s["power_shields"] = new_val
        elif action_name == "v_toggle_all_doors":
            s["doors_open"] = "OPENED" if s["doors_open"] != "OPENED" else "CLOSED"
        elif action_name == "v_toggle_all_doorlocks":
            s["doors_lock"] = "LOCKED" if s["doors_lock"] != "LOCKED" else "UNLOCKED"
        elif action_name == "v_master_mode_set_scm":
            s["master_mode"] = "SCM"
        elif action_name == "v_master_mode_set_stealth":
            s["master_mode"] = "STEALTH"
        elif action_name == "v_operator_mode_cycle_forward":
            modes = ["FLIGHT", "COMBAT", "SCANNING", "QUANTUM_NAVIGATION"]
            idx = modes.index(s["operator_mode"]) if s["operator_mode"] in modes else 0
            s["operator_mode"] = modes[(idx + 1) % len(modes)]
        elif action_name == "v_ifcs_reset_gmeter_max":
            s["g_max"] = 1.0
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
        return self._build_cycle_frame(idx)

    def _build_header_and_game(self, idx: int) -> dict[str, Any]:
        return {
            "header": {
                "sequence": idx + 1,
                "game_time_unix_ms": 1766000000000 + idx * 50,
            },
            "game": {
                "state": "GAME_STATE_IN_GAME",
                "menu_open": False,
                "game_mode": "SC_Default",
                "debug": {
                    "fps": round(58.0 + 4.0 * math.sin(idx * 0.2), 1),
                    "frame_time_ms": 16.8,
                    "main_thread_ms": 11.2,
                    "render_thread_ms": 9.4,
                    "gpu_ms": 14.5,
                    "vram": {"used_mb": 9840, "budget_mb": 16384},
                    "network": {
                        "ping_ms": 32.0,
                        "packet_loss_percent": 0.0,
                        "bits_per_second_in": 128000,
                        "bits_per_second_out": 42000,
                    },
                    "server": {
                        "fps": 22.5,
                        "min_frame_time_ms": 38.0,
                        "max_frame_time_ms": 58.0,
                        "hitch_count": 0,
                    },
                    "universe_time_unix_ms": 1766000000000 + idx * 50,
                    "shard_id": "pub_use1b_1001",
                    "shard_name": "USE1B-042",
                },
            },
        }

    def _build_tracked_contract(self) -> dict[str, Any]:
        include_details = self._contract_rev != self._last_sent_contract_rev
        contract: dict[str, Any] = {"revision": self._contract_rev}
        if include_details:
            self._last_sent_contract_rev = self._contract_rev
            contract["details"] = {
                "contract_id": "cargo_haul_stanton_01",
                "title": "Local Cargo Haul",
                "giver_name": "Covalex Shipping",
                "current_objective": {"text": "Deliver 3/5 boxes to Area18"},
                "objectives_completed": 3,
                "objectives_total": 5,
                "ends_at_unix_ms": None,
            }
        return contract

    def _build_cycle_frame(self, idx: int) -> dict[str, Any]:
        phase = idx % 24
        events: list[dict[str, str]] = []

        if idx == 0:
            events.append({"type": "GAME_EVENT_TYPE_ACTOR_SPAWN"})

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

        flight_step = max(0, phase - 2)
        is_landed = flight_step < 2 or flight_step > 15
        speed = 0.0 if is_landed else round(45.0 + 18.0 * math.sin(flight_step * 0.45), 2)
        altitude = None if flight_step in (10, 11) else round(120.0 + flight_step * 35.0, 2)
        radar_alt = 3.4028235e38 if (not is_landed and flight_step > 8) else round(15.0 + flight_step * 5.0, 2)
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
            is_landed=is_landed,
            gear=gear,
            lights_enabled=lights,
            speed=speed,
            altitude=altitude,
            radar_altitude=radar_alt,
            boost_engaged=boost_engaged,
            boost_critical=boost_critical,
            qt_traveling=flight_step in (10, 11),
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
            vitals["oxygen"] = {"current": 0.18, "max": 1.0}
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
        frame = self._base_seated_frame(
            idx=idx,
            is_landed=False,
            gear="VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
            lights_enabled=(idx % 20) >= 10,
            speed=180.0 + (idx % 5) * 0.15,
            altitude=500.0 + (idx % 4) * 0.5,
            radar_altitude=150.0 + (idx % 4) * 0.1,
            boost_engaged=False,
            boost_critical=False,
            qt_traveling=False,
        )
        if idx % 25 == 5:
            frame["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"}]}
        return frame

    def _base_actor_only_frame(
        self, idx: int, *, locomotion: str, external_temp: float
    ) -> dict[str, Any]:
        base = self._build_header_and_game(idx)
        base.update(
            {
                "vehicle": None,
                "weapons": None,
                "events": None,
                "actor": {
                    "vitals": {
                        "health": {"current": 100.0, "max": 100.0},
                        "oxygen": {"current": round(0.995 - (idx % 4) * 0.001, 4), "max": 1.0},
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
                        "operator_mode": None,
                        "location": {
                            "hierarchy": [
                                {"id": "stanton", "display_name": "Stanton"},
                                {"id": "arccorp", "display_name": "ArcCorp"},
                                {"id": "area18", "display_name": "Area18"},
                            ],
                            "jurisdiction": {"id": "arccorp_law", "display_name": "ArcCorp"},
                            "armistice_zone": True,
                        },
                        "tracked_contract": self._build_tracked_contract(),
                        "crime_stat": 0,
                        "player_name": "PilotExample",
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
        )
        return base

    def _base_seated_frame(
        self,
        *,
        idx: int,
        is_landed: bool,
        gear: str,
        lights_enabled: bool,
        speed: float,
        altitude: float | None,
        radar_altitude: float,
        boost_engaged: bool,
        boost_critical: bool,
        qt_traveling: bool,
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
                "shld": "ANNUNCIATOR_STATE_NOMINAL",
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
                    "transformation": f"VEHICLE_COMPONENT_DEPLOYMENT_STATE_{s['transformation']}",
                },
                "settings": {
                    "ifcs_coupled": {"enabled": True, "active": s["ifcs_coupled"]},
                    "ifcs_esp": {"enabled": True, "active": s["ifcs_esp"]},
                    "ifcs_gravity_compensation": {"enabled": True, "active": s["ifcs_gravity_compensation"] and not is_landed},
                    "ifcs_g_safe": {"enabled": True, "active": s["ifcs_g_safe"] and not boost_engaged},
                    "ifcs_cruise_mode": {"enabled": True, "active": s["ifcs_cruise_mode"]},
                    "ifcs_spacebreak_enables_boost": False,
                    "ifcs_speed_limiter": {"enabled": True, "active": s["ifcs_speed_limiter"]},
                    "ifcs_proximity_assist": {"enabled": True, "active": s["ifcs_proximity_assist"]},
                    "ifcs_proximity_assist_landing": {"enabled": True, "active": is_landed},
                    "ifcs_stability": {"enabled": True, "active": s["ifcs_stability"]},
                    "ifcs_core": {"enabled": True, "active": True},
                    "advanced_hud_enabled_scm": s["master_mode"] == "SCM",
                    "advanced_hud_enabled_nav": s["master_mode"] == "NAVIGATION",
                    "advanced_hud_labels": True,
                    "course_prediction": True,
                    "ifcs_wind_compensation": {"enabled": True, "active": s["ifcs_wind_compensation"] and not is_landed},
                    "ifcs_g_safe_disabled_by_boost": boost_engaged,
                    "ifcs_command_behaviour": {"enabled": False, "active": False},
                    "flight_light_amplification": s["flight_light_amplification"],
                },
                "instruments": {
                    "speed": speed,
                    "hydrogen_fuel": max(0.0, 0.94 - (idx % 20) * 0.002),
                    "quantum_fuel": 0.88,
                    "g_meter": {"current": 1.0 + (2.4 if boost_engaged else 0.1), "max": s["g_max"]},
                    "boost": {
                        "engaged": boost_engaged,
                        "output": 0.85 if boost_engaged else 0.0,
                        "reserves": 0.22 if boost_critical else 0.95,
                        "critical": boost_critical,
                    },
                    "altitude": altitude,
                    "radar_altitude": radar_altitude,
                    "vertical_speed_indicator": 0.0 if is_landed else round(8.5 * math.cos(idx * 0.3), 2),
                    "atmospheric_density": 0.82 if (altitude is not None and altitude < 1000.0) else 0.02,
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
            "shields": {
                "level": 0.96 if s["power_shields"] else 0.0,
                "faces": (
                    [0.98, 0.95, 0.96, 0.95]
                    if s["power_shields"]
                    else [0.0, 0.0, 0.0, 0.0]
                ),
            },
            "health": 1.0,
            "master_mode": {
                "mode": f"VEHICLE_MASTER_MODE_{s['master_mode']}",
                "spooled": s["master_mode"] == "NAVIGATION",
            },
            "quantum_travel": {
                "state": "QUANTUM_TRAVEL_STATE_TRAVELING" if qt_traveling else "QUANTUM_TRAVEL_STATE_IDLE",
                "spool_ratio": 1.0 if qt_traveling else 0.0,
                "calibration_ratio": 1.0 if qt_traveling else 0.0,
                "destination": {"id": "microtech", "display_name": "microTech"} if qt_traveling else None,
                "eta_seconds": 42.0 if qt_traveling else None,
                "remaining_distance_m": 12350000000.0 if qt_traveling else None,
            },
        }

        frame = self._build_header_and_game(idx)
        frame.update(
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
                        "oxygen": {"current": 1.0, "max": 1.0},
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
                        "operator_mode": f"ACTOR_OPERATOR_MODE_{s['operator_mode']}",
                        "location": {
                            "hierarchy": [
                                {"id": "stanton", "display_name": "Stanton"},
                                {"id": "crusader", "display_name": "Crusader"},
                            ],
                            "jurisdiction": {"id": "crusader_law", "display_name": "Crusader"},
                            "armistice_zone": False,
                        },
                        "tracked_contract": self._build_tracked_contract(),
                        "crime_stat": 0,
                        "player_name": "PilotExample",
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
        return copy.deepcopy(frame)
