"""Built-in local fallback mock telemetry simulator for Ingress UI testing."""

from __future__ import annotations

import asyncio
import copy
import inspect
import logging
import math
import time
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

FrameCallback = Callable[[dict[str, Any]], Any | Awaitable[Any]]


class LocalMockSimulator:
    """Generates schema-valid Star Citizen 5.x mock telemetry when no PC bridge is connected."""

    def __init__(
        self,
        *,
        on_frame: FrameCallback | None = None,
        on_state_change: Callable[[bool], Any] | None = None,
        interval_seconds: float = 0.5,
        patch_mode: str = "5.x",
    ) -> None:
        self._on_frame = on_frame
        self._on_state_change = on_state_change
        self._interval = max(0.1, float(interval_seconds))
        self._patch_mode = patch_mode
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._seq = 0

        # Mutable mock state for interactive HA command testing
        self._lights_enabled = False
        self._gear = "RETRACTED"
        self._vtol = "RETRACTED"
        self._doors_open = "CLOSED"
        self._doors_lock = "LOCKED"
        self._master_mode = "SCM"
        self._ifcs_coupled = True
        self._ifcs_cruise = False
        self._ifcs_speed_limiter = True
        self._ifcs_esp = True
        self._ifcs_gsafe = True
        self._power: dict[str, bool] = {
            "powerplants": True,
            "engines": True,
            "weapons": True,
            "coolers": True,
            "life_support": True,
            "gravity_generators": True,
            "sensors": True,
            "shield_generators": True,
            "shield_emitters": True,
        }
        self._decoy_count = 12
        self._noise_count = 6
        self._qdrive_spooled = False
        self._seated = True
        self._ping_count = 0
        self._last_ping_ts: float | None = None

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def ping_count(self) -> int:
        return self._ping_count

    @property
    def last_ping_ts(self) -> float | None:
        return self._last_ping_ts

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._seated = True
        logger.info("Starting local mock telemetry simulator (patch_mode=%s)", self._patch_mode)
        if self._on_state_change is not None:
            res = self._on_state_change(True)
            if inspect.isawaitable(res):
                await res
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        if not self._running and self._task is None:
            return
        self._running = False
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if self._on_state_change is not None:
            res = self._on_state_change(False)
            if inspect.isawaitable(res):
                await res
        logger.info("Stopped local mock telemetry simulator")

    async def toggle(self, enabled: bool | None = None) -> bool:
        target = (not self._running) if enabled is None else bool(enabled)
        if target:
            await self.start()
        else:
            await self.stop()
        return self._running

    def build_frame(self, events: list[dict[str, str]] | None = None) -> dict[str, Any]:
        """Build a single normalized TelemetryPayload dict conforming to the shared contract."""
        self._seq += 1
        t = self._seq * self._interval
        speed = round(140.0 + 45.0 * math.sin(t * 0.4), 2)
        altitude = round(1250.0 + 120.0 * math.cos(t * 0.25), 2)
        radar_altitude = round(max(5.0, altitude - 800.0), 2)
        heading = round((self._seq * 4.5) % 360.0, 2)
        h_fuel = round(max(0.05, 0.92 - (self._seq % 200) * 0.001), 4)
        q_fuel = round(max(0.05, 0.85 - (self._seq % 200) * 0.0005), 4)
        shield_lvl = 0.96 if self._power["shield_generators"] else 0.0

        changed_groups = [
            "vehicle.state",
            "vehicle.instruments",
            "weapons",
            "actor.vitals",
            "actor.state",
            "actor.environment",
            "force_feedback",
            "turret",
        ]
        if events:
            changed_groups.append("events")

        return {
            "source_mode": "mock",
            "patch_mode": self._patch_mode,
            "frame_seq": self._seq,
            "game_spawned": True,
            "changed_groups": changed_groups,
            "vehicle": {
                "state": {
                    "name": "AEGS_Avenger_Titan",
                    "raw_name": None,
                    "class_name": "AEGS_Avenger_Titan",
                    "manufacturer": "Aegis Dynamics",
                    "type": "SPACESHIP",
                    "lights_enabled": self._lights_enabled,
                    "doors": {
                        "open_state": self._doors_open,
                        "lock_state": self._doors_lock,
                    },
                    "annunciators": {
                        "pwr": "NOMINAL" if self._power["powerplants"] else "OFF",
                        "wpn": "NOMINAL" if self._power["weapons"] else "OFF",
                        "thr": "NOMINAL" if self._power["engines"] else "OFF",
                        "shld": "NOMINAL" if self._power["shield_generators"] else "OFF",
                        "cool": "NOMINAL",
                        "qdrv": "NOMINAL",
                        "radr": "NOMINAL",
                        "prox": "OFF",
                        "hit": "OFF",
                        "misl": "OFF",
                    },
                    "flight": {
                        "state": {
                            "is_landed": self._gear == "DEPLOYED" and radar_altitude < 20.0,
                            "gear": self._gear,
                            "vtol": self._vtol,
                            "transformation": "RETRACTED",
                        },
                        "settings": {
                            "ifcs_coupled": {"enabled": self._ifcs_coupled, "active": self._ifcs_coupled},
                            "ifcs_esp": {"enabled": self._ifcs_esp, "active": self._ifcs_esp},
                            "ifcs_gravity_compensation": {"enabled": True, "active": True},
                            "ifcs_g_safe": {"enabled": self._ifcs_gsafe, "active": self._ifcs_gsafe},
                            "ifcs_cruise_mode": {"enabled": self._ifcs_cruise, "active": self._ifcs_cruise},
                            "ifcs_spacebreak_enables_boost": False,
                            "ifcs_speed_limiter": {"enabled": self._ifcs_speed_limiter, "active": self._ifcs_speed_limiter},
                            "ifcs_proximity_assist": {"enabled": False, "active": False},
                            "ifcs_proximity_assist_landing": {"enabled": True, "active": False},
                            "ifcs_stability": {"enabled": True, "active": True},
                            "ifcs_core": {"enabled": True, "active": True},
                            "advanced_hud_enabled_scm": True,
                            "advanced_hud_enabled_nav": True,
                            "advanced_hud_labels": True,
                            "course_prediction": True,
                            "ifcs_wind_compensation": {"enabled": True, "active": False},
                            "ifcs_g_safe_disabled_by_boost": False,
                            "ifcs_command_behaviour": {"enabled": False, "active": False},
                            "flight_light_amplification": False,
                        },
                        "instruments": {
                            "speed": speed,
                            "hydrogen_fuel": h_fuel,
                            "quantum_fuel": q_fuel,
                            "g_meter": {"current": round(1.0 + 0.35 * math.sin(t * 0.7), 2), "max": 8.5},
                            "boost": {
                                "engaged": False,
                                "output": 0.0,
                                "reserves": 1.0,
                                "critical": False,
                            },
                            "altitude": altitude,
                            "radar_altitude": radar_altitude,
                            "vertical_speed_indicator": round(8.5 * math.cos(t * 0.25), 2),
                            "atmospheric_density": 0.42,
                            "heading": heading,
                        },
                    },
                    "power": copy.copy(self._power),
                    "shields": {"level": shield_lvl, "faces": [shield_lvl, shield_lvl, shield_lvl, shield_lvl]}
                    if self._patch_mode == "5.x"
                    else None,
                    "health": 0.98 if self._patch_mode == "5.x" else None,
                    "master_mode": {"mode": self._master_mode, "spooled": self._qdrive_spooled}
                    if self._patch_mode == "5.x"
                    else None,
                }
            }
            if self._seated
            else None,
            "weapons": {
                "settings": {
                    "fallback_convergence_distance": False,
                    "magnified_ui": False,
                    "precision_lines": True,
                    "staggered_fire": False,
                    "use_lag_pips": False,
                    "use_single_pips": True,
                    "use_fading_pips": False,
                    "gimbals_locked": False,
                },
                "preset_index": 0,
                "preset_name": "Primary Repeaters",
                "weapons": [
                    {
                        "name": "KLWE_LaserRepeater_S3",
                        "raw_name": None,
                        "is_powered": self._power["weapons"],
                        "ready_to_fire": self._power["weapons"],
                        "contained_in_preset": True,
                    }
                ],
                "countermeasures": [
                    {"type": "DECOY", "amount": self._decoy_count},
                    {"type": "NOISE", "amount": self._noise_count},
                ],
            },
            "events": {"events": events or []},
            "actor": {
                "vitals": {
                    "health": {"current": 99.0, "max": 100.0},
                    "oxygen": {"current": 98.5, "max": 100.0},
                    "hunger": {"current": 88.0, "max": 100.0},
                    "thirst": {"current": 84.0, "max": 100.0},
                    "body_temperature": {"current": 37.0, "max": 42.0},
                    "heart_rate": round(68.0 + 4.0 * math.sin(t * 0.3), 1),
                    "gravity": 1.0,
                    "pressure": 1.0,
                    "intoxication_level": 0,
                },
                "state": {
                    "locomotion": "SEATED" if self._seated else "ON_FOOT",
                    "crew_role": "PILOT" if self._seated else "UNSPECIFIED",
                    "seat_name": "Pilot Seat" if self._seated else "",
                    "uec_balance": 125000,
                },
                "environment": {
                    "external_temperature": 21.5,
                    "ambient_radiation_rate": 0.0,
                    "breathable_atmosphere": True,
                },
            },
            "force_feedback": {
                "angular": {
                    "x": {"resistance": 0.1, "damping": 0.05},
                    "y": {"resistance": 0.1, "damping": 0.05},
                    "z": {"resistance": 0.1, "damping": 0.05},
                },
                "linear": {
                    "x": {"resistance": 0.0, "damping": 0.0},
                    "y": {"resistance": 0.0, "damping": 0.0},
                    "z": {"resistance": 0.0, "damping": 0.0},
                },
                "gunfire": 0.0,
                "stick_shaker": 0.0,
            },
            "turret": {"light_amplification": False},
            "raw": None,
        }

    async def apply_action(self, command_payload: dict[str, Any]) -> dict[str, Any]:
        """Apply an allowlisted 5.x action to the local mock state and emit an updated frame."""
        action = str(command_payload.get("action_name") or "")
        request_id = str(command_payload.get("request_id") or "")

        if action == "v_lights":
            self._lights_enabled = not self._lights_enabled
        elif action == "v_toggle_landing_system":
            self._gear = "RETRACTED" if self._gear == "DEPLOYED" else "DEPLOYED"
        elif action == "v_toggle_vtol":
            self._vtol = "RETRACTED" if self._vtol == "DEPLOYED" else "DEPLOYED"
        elif action == "v_ifcs_toggle_coupled":
            self._ifcs_coupled = not self._ifcs_coupled
        elif action == "v_ifcs_toggle_cruise_mode":
            self._ifcs_cruise = not self._ifcs_cruise
        elif action == "v_ifcs_toggle_speed_limiter":
            self._ifcs_speed_limiter = not self._ifcs_speed_limiter
        elif action == "v_ifcs_toggle_esp":
            self._ifcs_esp = not self._ifcs_esp
        elif action == "v_ifcs_toggle_gsafe":
            self._ifcs_gsafe = not self._ifcs_gsafe
        elif action == "v_power_toggle_thrusters":
            self._power["engines"] = not self._power["engines"]
        elif action == "v_power_toggle_weapons":
            self._power["weapons"] = not self._power["weapons"]
        elif action == "v_power_toggle_shields":
            self._power["shield_generators"] = not self._power["shield_generators"]
        elif action == "v_power_toggle_all":
            new_val = not all(self._power.values())
            for k in self._power:
                self._power[k] = new_val
        elif action == "v_flightready":
            for k in self._power:
                self._power[k] = True
        elif action == "v_toggle_qdrive_engagement":
            self._qdrive_spooled = not self._qdrive_spooled
        elif action == "v_invoke_ping":
            self._ping_count += 1
            self._last_ping_ts = time.time()
        elif action == "v_exit_seat":
            self._seated = False
        elif action == "v_open_all_doors":
            self._doors_open = "OPENED"
        elif action == "v_close_all_doors":
            self._doors_open = "CLOSED"
        elif action == "v_lock_all_doors":
            self._doors_lock = "LOCKED"
        elif action == "v_unlock_all_doors":
            self._doors_lock = "UNLOCKED"
        elif action == "v_master_mode_cycle":
            self._master_mode = "NAVIGATION" if self._master_mode == "SCM" else "SCM"
        elif action == "v_weapon_countermeasure_decoy_launch":
            self._decoy_count = max(0, self._decoy_count - 1)
        elif action == "v_weapon_countermeasure_noise_launch":
            self._noise_count = max(0, self._noise_count - 1)

        emitted_events = [{"type": "ACTOR_LEAVE_SEAT"}] if action == "v_exit_seat" else None
        if self._on_frame is not None and self._running:
            frame = self.build_frame(events=emitted_events)
            res = self._on_frame(frame)
            if inspect.isawaitable(res):
                await res

        return {
            "request_id": request_id,
            "kind": "game_action",
            "action_name": action,
            "accepted": True,
            "status": "OK",
            "message": f"Mock action '{action}' applied",
        }

    async def _run_loop(self) -> None:
        try:
            first = True
            while self._running:
                events = [{"type": "ACTOR_ENTER_SEAT"}] if first else None
                first = False
                frame = self.build_frame(events=events)
                if self._on_frame is not None:
                    res = self._on_frame(frame)
                    if inspect.isawaitable(res):
                        await res
                await asyncio.sleep(self._interval)
        except asyncio.CancelledError:
            return
