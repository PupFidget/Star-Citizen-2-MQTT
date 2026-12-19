"""Per-group rate limiting, delta-threshold filtering, and immediate bypass rules."""

from __future__ import annotations

import copy
import time
from typing import Any

DEFAULT_MAX_HZ: float = 5.0

DEFAULT_DELTA_THRESHOLDS: dict[str, float] = {
    "speed": 1.0,
    "vertical_speed_indicator": 0.5,
    "altitude": 5.0,
    "radar_altitude": 1.0,
    "heading": 1.0,
    "atmospheric_density": 0.01,
    "hydrogen_fuel": 0.005,
    "quantum_fuel": 0.005,
    "shields.level": 0.005,
    "shields.faces": 0.005,
    "vehicle.state.health": 0.005,
    "qt.ratio": 0.01,
    "qt.eta": 1.0,
    "qt.distance": 100.0,
    "game.fps": 1.0,
    "boost.output": 0.005,
    "boost.reserves": 0.005,
    "g_meter.current": 0.1,
    "g_meter.max": 0.1,
    "health_pct": 0.5,
    "oxygen_pct": 0.5,
    "hunger_pct": 0.5,
    "thirst_pct": 0.5,
    "heart_rate": 1.0,
    "body_temperature": 0.2,
    "external_temperature": 0.2,
    "gravity": 0.0005,
    "pressure": 0.01,
    "ambient_radiation_rate": 0.01,
    "force_feedback": 0.02,
}


def _gauge_pct(gauge: dict[str, Any] | None) -> float | None:
    if not isinstance(gauge, dict):
        return None
    max_val = gauge.get("max", 0.0)
    cur_val = gauge.get("current", 0.0)
    if not isinstance(max_val, (int, float)) or max_val <= 0:
        return None
    return (float(cur_val) / float(max_val)) * 100.0


def _num_exceeds(
    new_val: float | int | None,
    old_val: float | int | None,
    threshold: float,
    *,
    is_angle: bool = False,
) -> bool:
    if new_val is None and old_val is None:
        return False
    if new_val is None or old_val is None:
        return True
    nf = float(new_val)
    of = float(old_val)
    diff = abs(nf - of)
    if is_angle and 0.0 <= nf <= 360.0 and 0.0 <= of <= 360.0:
        diff = min(diff, 360.0 - diff)
    return diff >= threshold


def _extract_alerts(payload: dict[str, Any]) -> dict[str, bool]:
    actor = payload.get("actor") or {}
    vitals = actor.get("vitals") or {}
    env = actor.get("environment") or {}

    h_pct = _gauge_pct(vitals.get("health"))
    o_pct = _gauge_pct(vitals.get("oxygen"))
    hu_pct = _gauge_pct(vitals.get("hunger"))
    th_pct = _gauge_pct(vitals.get("thirst"))
    hr = vitals.get("heart_rate")
    bt = (vitals.get("body_temperature") or {}).get("current")
    intox = vitals.get("intoxication_level")
    rad = env.get("ambient_radiation_rate")

    return {
        "health_low": h_pct is not None and h_pct < 30.0,
        "oxygen_low": o_pct is not None and o_pct < 25.0,
        "hunger_low": hu_pct is not None and hu_pct < 20.0,
        "thirst_low": th_pct is not None and th_pct < 20.0,
        "heart_rate_high": isinstance(hr, (int, float)) and hr > 140.0,
        "body_temp_alert": isinstance(bt, (int, float)) and (bt < 35.0 or bt > 38.5),
        "intoxicated": isinstance(intox, int) and intox > 0,
        "radiation": isinstance(rad, (int, float)) and rad > 0.0,
    }


def _vehicle_non_numeric_snapshot(vehicle: dict[str, Any] | None) -> Any:
    if not vehicle or not vehicle.get("state"):
        return None
    st = vehicle["state"]
    flight = st.get("flight") or {}
    fstate = flight.get("state")
    fsettings = flight.get("settings")
    inst = flight.get("instruments") or {}
    boost = inst.get("boost") or {}
    mm = st.get("master_mode")
    qt = st.get("quantum_travel") or {}
    return {
        "name": st.get("name"),
        "raw_name": st.get("raw_name"),
        "class_name": st.get("class_name"),
        "manufacturer": st.get("manufacturer"),
        "type": st.get("type"),
        "lights_enabled": st.get("lights_enabled"),
        "doors": st.get("doors"),
        "annunciators": st.get("annunciators"),
        "flight_state": fstate,
        "flight_settings": fsettings,
        "power": st.get("power"),
        "master_mode": mm,
        "qt_state": qt.get("state"),
        "qt_destination": qt.get("destination"),
        "boost_engaged": boost.get("engaged") if inst else None,
        "boost_critical": boost.get("critical") if inst else None,
    }


class TelemetryThrottler:
    """Rate-limits numeric telemetry groups while bypassing binary/state/event changes."""

    def __init__(
        self,
        *,
        max_hz: float = DEFAULT_MAX_HZ,
        thresholds: dict[str, float] | None = None,
    ) -> None:
        self.max_hz = float(max_hz)
        self.min_interval_s = (1.0 / self.max_hz) if self.max_hz > 0.0 else 0.0
        self.thresholds = dict(DEFAULT_DELTA_THRESHOLDS)
        if thresholds:
            self.thresholds.update(thresholds)

        self._last_emitted: dict[str, Any] | None = None
        self._last_alerts: dict[str, bool] = {}
        self._group_last_emit_ts: dict[str, float] = {}

    def reset(self) -> None:
        self._last_emitted = None
        self._last_alerts = {}
        self._group_last_emit_ts.clear()

    def _rate_allows(self, rate_group: str, now: float) -> bool:
        if self.min_interval_s <= 0.0:
            return True
        last_ts = self._group_last_emit_ts.get(rate_group)
        if last_ts is None:
            return True
        return (now - last_ts) >= self.min_interval_s

    def _mark_rate(self, rate_group: str, now: float) -> None:
        self._group_last_emit_ts[rate_group] = now

    def filter(
        self,
        payload: dict[str, Any],
        *,
        now: float | None = None,
    ) -> dict[str, Any] | None:
        """Filter a normalized TelemetryPayload.

        Returns a payload dict with updated `changed_groups` when emission is warranted,
        or `None` if all changes were suppressed by rate limits / delta thresholds.
        """
        ts = time.monotonic() if now is None else float(now)
        curr_alerts = _extract_alerts(payload)

        # First frame or spawn / mode transition -> immediate full bypass
        if self._last_emitted is None or (
            payload.get("game_spawned") != self._last_emitted.get("game_spawned")
            or payload.get("patch_mode") != self._last_emitted.get("patch_mode")
            or payload.get("source_mode") != self._last_emitted.get("source_mode")
        ):
            out = copy.deepcopy(payload)
            self._last_emitted = copy.deepcopy(out)
            self._last_alerts = curr_alerts
            for rg in (
                "game.debug",
                "ship.instruments",
                "ship.shields_health",
                "ship.force_feedback",
                "pilot.vitals",
            ):
                self._mark_rate(rg, ts)
            return out

        prev = self._last_emitted
        out = copy.deepcopy(payload)
        changed_groups: list[str] = []

        # 0. GameFrame (state/menu_open/game_mode bypass; debug rate-limited at 1 Hz or max_hz)
        curr_game = payload.get("game")
        prev_game = prev.get("game")
        if (curr_game is None) != (prev_game is None):
            changed_groups.append("game")
            self._mark_rate("game.debug", ts)
        elif curr_game is not None and prev_game is not None:
            game_discrete_changed = (
                curr_game.get("state") != prev_game.get("state")
                or curr_game.get("menu_open") != prev_game.get("menu_open")
                or curr_game.get("game_mode") != prev_game.get("game_mode")
            )
            dbg_changed = curr_game.get("debug") != prev_game.get("debug")
            if game_discrete_changed:
                changed_groups.append("game")
                self._mark_rate("game.debug", ts)
            elif dbg_changed and self._rate_allows("game.debug", ts):
                changed_groups.append("game")
                self._mark_rate("game.debug", ts)
            elif dbg_changed:
                out["game"]["debug"] = copy.deepcopy(prev_game.get("debug"))

        # 1. Events: non-empty events always bypass
        curr_events = payload.get("events")
        if curr_events and curr_events.get("events"):
            changed_groups.append("events")

        # 2. Weapons & Turret: binary/string/enum/list changes bypass immediately
        if payload.get("weapons") != prev.get("weapons"):
            changed_groups.append("weapons")
        if payload.get("turret") != prev.get("turret"):
            changed_groups.append("turret")

        # 3. Vehicle state & shields/health
        curr_veh = payload.get("vehicle")
        prev_veh = prev.get("vehicle")
        curr_vstate = (curr_veh or {}).get("state")
        prev_vstate = (prev_veh or {}).get("state")

        curr_v_snap = _vehicle_non_numeric_snapshot(curr_veh)
        prev_v_snap = _vehicle_non_numeric_snapshot(prev_veh)

        # Presence or discrete state transitions bypass immediately
        veh_discrete_changed = False
        inst_discrete_changed = False
        if (curr_veh is None) != (prev_veh is None) or (curr_vstate is None) != (prev_vstate is None):
            veh_discrete_changed = True
            if curr_vstate and (curr_vstate.get("flight") or {}).get("instruments"):
                inst_discrete_changed = True
        elif curr_v_snap != prev_v_snap:
            # Separate boost discrete flags vs vehicle state discrete fields
            prev_no_boost = dict(prev_v_snap)
            curr_no_boost = dict(curr_v_snap)
            prev_boost_flags = (
                prev_no_boost.pop("boost_engaged", None),
                prev_no_boost.pop("boost_critical", None),
            )
            curr_boost_flags = (
                curr_no_boost.pop("boost_engaged", None),
                curr_no_boost.pop("boost_critical", None),
            )
            if curr_no_boost != prev_no_boost:
                veh_discrete_changed = True
            if curr_boost_flags != prev_boost_flags:
                inst_discrete_changed = True

        # Check shields, health & quantum numeric deltas (rate group: ship.shields_health)
        shields_health_delta = self._shields_health_changed(curr_vstate, prev_vstate)
        if veh_discrete_changed:
            changed_groups.append("vehicle.state")
            self._mark_rate("ship.shields_health", ts)
        elif shields_health_delta and self._rate_allows("ship.shields_health", ts):
            changed_groups.append("vehicle.state")
            self._mark_rate("ship.shields_health", ts)
        elif curr_vstate is not None and prev_vstate is not None:
            # Keep previous numeric shields/health/quantum so throttled deltas accumulate cleanly
            out["vehicle"]["state"]["shields"] = copy.deepcopy(prev_vstate.get("shields"))
            out["vehicle"]["state"]["health"] = prev_vstate.get("health")
            out["vehicle"]["state"]["quantum_travel"] = copy.deepcopy(prev_vstate.get("quantum_travel"))

        # 4. Vehicle instruments (rate group: ship.instruments)
        curr_inst = ((curr_vstate or {}).get("flight") or {}).get("instruments")
        prev_inst = ((prev_vstate or {}).get("flight") or {}).get("instruments")
        if (curr_inst is None) != (prev_inst is None) or inst_discrete_changed:
            changed_groups.append("vehicle.instruments")
            self._mark_rate("ship.instruments", ts)
        elif curr_inst is not None and prev_inst is not None:
            if self._instruments_delta(curr_inst, prev_inst) and self._rate_allows(
                "ship.instruments", ts
            ):
                changed_groups.append("vehicle.instruments")
                self._mark_rate("ship.instruments", ts)
            else:
                out["vehicle"]["state"]["flight"]["instruments"] = copy.deepcopy(prev_inst)

        # 5. Actor state (discrete -> immediate bypass)
        curr_actor = payload.get("actor")
        prev_actor = prev.get("actor")
        if (curr_actor or {}).get("state") != (prev_actor or {}).get("state"):
            changed_groups.append("actor.state")

        # 6. Actor environment (breathable_atmosphere / radiation alert -> bypass; external_temp / rad -> throttled)
        curr_env = (curr_actor or {}).get("environment")
        prev_env = (prev_actor or {}).get("environment")
        env_discrete_changed = (curr_env is None) != (prev_env is None) or (
            curr_env is not None
            and prev_env is not None
            and curr_env.get("breathable_atmosphere") != prev_env.get("breathable_atmosphere")
        ) or (curr_alerts.get("radiation") != self._last_alerts.get("radiation"))

        env_numeric_emitted = False
        if env_discrete_changed:
            changed_groups.append("actor.environment")
        elif curr_env is not None and prev_env is not None:
            if self._env_delta(curr_env, prev_env) and self._rate_allows("pilot.vitals", ts):
                changed_groups.append("actor.environment")
                env_numeric_emitted = True
            else:
                out["actor"]["environment"] = copy.deepcopy(prev_env)

        # 7. Actor vitals (alert crossing or intoxication_level change -> bypass; numerics -> throttled)
        curr_vitals = (curr_actor or {}).get("vitals")
        prev_vitals = (prev_actor or {}).get("vitals")
        vitals_alert_changed = any(
            curr_alerts.get(k) != self._last_alerts.get(k)
            for k in (
                "health_low",
                "oxygen_low",
                "hunger_low",
                "thirst_low",
                "heart_rate_high",
                "body_temp_alert",
                "intoxicated",
            )
        )
        intox_changed = (
            curr_vitals is not None
            and prev_vitals is not None
            and curr_vitals.get("intoxication_level") != prev_vitals.get("intoxication_level")
        )
        vitals_presence_changed = (curr_vitals is None) != (prev_vitals is None)

        if vitals_presence_changed or vitals_alert_changed or intox_changed:
            changed_groups.append("actor.vitals")
            self._mark_rate("pilot.vitals", ts)
        elif curr_vitals is not None and prev_vitals is not None:
            if self._vitals_delta(curr_vitals, prev_vitals) and self._rate_allows(
                "pilot.vitals", ts
            ):
                changed_groups.append("actor.vitals")
                self._mark_rate("pilot.vitals", ts)
            else:
                out["actor"]["vitals"] = copy.deepcopy(prev_vitals)
        if env_numeric_emitted and "actor.vitals" not in changed_groups:
            self._mark_rate("pilot.vitals", ts)

        # 8. Force feedback (rate group: ship.force_feedback)
        curr_ffb = payload.get("force_feedback")
        prev_ffb = prev.get("force_feedback")
        if (curr_ffb is None) != (prev_ffb is None):
            changed_groups.append("force_feedback")
            self._mark_rate("ship.force_feedback", ts)
        elif curr_ffb is not None and prev_ffb is not None:
            if self._ffb_delta(curr_ffb, prev_ffb) and self._rate_allows(
                "ship.force_feedback", ts
            ):
                changed_groups.append("force_feedback")
                self._mark_rate("ship.force_feedback", ts)
            else:
                out["force_feedback"] = copy.deepcopy(prev_ffb)

        if not changed_groups:
            return None

        out["changed_groups"] = changed_groups
        self._last_emitted = copy.deepcopy(out)
        self._last_alerts = curr_alerts
        return out

    def _shields_health_changed(
        self, curr_vstate: dict[str, Any] | None, prev_vstate: dict[str, Any] | None
    ) -> bool:
        if curr_vstate is None or prev_vstate is None:
            return False
        if _num_exceeds(
            curr_vstate.get("health"),
            prev_vstate.get("health"),
            self.thresholds["vehicle.state.health"],
        ):
            return True
        c_sh = curr_vstate.get("shields")
        p_sh = prev_vstate.get("shields")
        if (c_sh is None) != (p_sh is None):
            return True
        if c_sh is not None and p_sh is not None:
            if _num_exceeds(c_sh.get("level"), p_sh.get("level"), self.thresholds["shields.level"]):
                return True
            c_faces = c_sh.get("faces") or []
            p_faces = p_sh.get("faces") or []
            if len(c_faces) != len(p_faces):
                return True
            for cf, pf in zip(c_faces, p_faces):
                if _num_exceeds(cf, pf, self.thresholds["shields.faces"]):
                    return True
        c_qt = curr_vstate.get("quantum_travel")
        p_qt = prev_vstate.get("quantum_travel")
        if (c_qt is None) != (p_qt is None):
            return True
        if c_qt is not None and p_qt is not None:
            if _num_exceeds(c_qt.get("spool_ratio"), p_qt.get("spool_ratio"), self.thresholds["qt.ratio"]):
                return True
            if _num_exceeds(c_qt.get("calibration_ratio"), p_qt.get("calibration_ratio"), self.thresholds["qt.ratio"]):
                return True
            if _num_exceeds(c_qt.get("eta_seconds"), p_qt.get("eta_seconds"), self.thresholds["qt.eta"]):
                return True
            if _num_exceeds(c_qt.get("remaining_distance_m"), p_qt.get("remaining_distance_m"), self.thresholds["qt.distance"]):
                return True
        return False

    def _instruments_delta(self, curr: dict[str, Any], prev: dict[str, Any]) -> bool:
        checks = (
            ("speed", "speed", False),
            ("vertical_speed_indicator", "vertical_speed_indicator", False),
            ("altitude", "altitude", False),
            ("radar_altitude", "radar_altitude", False),
            ("heading", "heading", True),
            ("atmospheric_density", "atmospheric_density", False),
            ("hydrogen_fuel", "hydrogen_fuel", False),
            ("quantum_fuel", "quantum_fuel", False),
        )
        for field_name, thresh_key, is_angle in checks:
            if _num_exceeds(
                curr.get(field_name),
                prev.get(field_name),
                self.thresholds[thresh_key],
                is_angle=is_angle,
            ):
                return True

        c_gm = curr.get("g_meter")
        p_gm = prev.get("g_meter")
        if (c_gm is None) != (p_gm is None):
            return True
        if c_gm is not None and p_gm is not None:
            if _num_exceeds(
                c_gm.get("current"), p_gm.get("current"), self.thresholds["g_meter.current"]
            ):
                return True
            if _num_exceeds(c_gm.get("max"), p_gm.get("max"), self.thresholds["g_meter.max"]):
                return True

        c_boost = curr.get("boost") or {}
        p_boost = prev.get("boost") or {}
        if _num_exceeds(
            c_boost.get("output"), p_boost.get("output"), self.thresholds["boost.output"]
        ):
            return True
        if _num_exceeds(
            c_boost.get("reserves"), p_boost.get("reserves"), self.thresholds["boost.reserves"]
        ):
            return True

        return False

    def _vitals_delta(self, curr: dict[str, Any], prev: dict[str, Any]) -> bool:
        for gauge_field, thresh_key in (
            ("health", "health_pct"),
            ("oxygen", "oxygen_pct"),
            ("hunger", "hunger_pct"),
            ("thirst", "thirst_pct"),
        ):
            if _num_exceeds(
                _gauge_pct(curr.get(gauge_field)),
                _gauge_pct(prev.get(gauge_field)),
                self.thresholds[thresh_key],
            ):
                return True

        c_bt = (curr.get("body_temperature") or {}).get("current")
        p_bt = (prev.get("body_temperature") or {}).get("current")
        if _num_exceeds(c_bt, p_bt, self.thresholds["body_temperature"]):
            return True

        for scalar_field in ("heart_rate", "gravity", "pressure"):
            if _num_exceeds(
                curr.get(scalar_field), prev.get(scalar_field), self.thresholds[scalar_field]
            ):
                return True

        return False

    def _env_delta(self, curr: dict[str, Any], prev: dict[str, Any]) -> bool:
        if _num_exceeds(
            curr.get("external_temperature"),
            prev.get("external_temperature"),
            self.thresholds["external_temperature"],
        ):
            return True
        if _num_exceeds(
            curr.get("ambient_radiation_rate"),
            prev.get("ambient_radiation_rate"),
            self.thresholds["ambient_radiation_rate"],
        ):
            return True
        return False

    def _ffb_delta(self, curr: dict[str, Any], prev: dict[str, Any]) -> bool:
        thresh = self.thresholds["force_feedback"]
        if _num_exceeds(curr.get("gunfire"), prev.get("gunfire"), thresh):
            return True
        if _num_exceeds(curr.get("stick_shaker"), prev.get("stick_shaker"), thresh):
            return True
        for group in ("angular", "linear"):
            ca = curr.get(group)
            pa = prev.get(group)
            if (ca is None) != (pa is None):
                return True
            if ca is not None and pa is not None:
                for axis in ("x", "y", "z"):
                    c_axis = ca.get(axis) or {}
                    p_axis = pa.get(axis) or {}
                    if _num_exceeds(c_axis.get("resistance"), p_axis.get("resistance"), thresh):
                        return True
                    if _num_exceeds(c_axis.get("damping"), p_axis.get("damping"), thresh):
                        return True
        return False
