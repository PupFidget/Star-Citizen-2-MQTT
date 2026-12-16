# Star Citizen 2 MQTT (SC2M) — Supported Sensors and Controls

**Star Citizen 2 MQTT (SC2M)** exposes **125** Home Assistant entities across two devices: **Star Citizen Active Ship** and **Star Citizen Pilot**.
The catalog includes **102** sensors and diagnostics (available in **LIVE 4.x** and **5.0 PTU**) and **23** safe controls (requires **5.0 PTU**).

## Contents

- [Ship Identity & Flight (20)](#ship-identity-flight-20) — Ship model, doors, landing gear, VTOL, speed, altitude, heading, and G-force.
- [Fuel, Boost & Shields (8)](#fuel-boost-shields-8) — Hydrogen/quantum fuel, boost output/reserves, shields, and hull health.
- [Power Subsystems (9)](#power-subsystems-9) — Power status of engines, weapons, shields, coolers, life support, and sensors.
- [Annunciators (10)](#annunciators-10) — Cockpit warning and status annunciator indicators (PWR, WPN, THR, SHLD, MISL, etc.).
- [IFCS & Flight Settings (19)](#ifcs-flight-settings-19) — Coupled mode, ESP, G-Safe, cruise, speed limiter, proximity assist, and HUD flags.
- [Weapons & Countermeasures (13)](#weapons-countermeasures-13) — Weapon preset, ready status, decoy/noise countermeasures, and targeting/pip settings.
- [Force Feedback (2)](#force-feedback-2) — High-frequency gunfire and stick-shaker telemetry (disable to save bandwidth if unused).
- [Pilot Vitals & Environment (16)](#pilot-vitals-environment-16) — Pilot health, oxygen, hunger, thirst, heart rate, temperature, gravity, radiation, locomotion, and aUEC.
- [Bridge Diagnostics (5)](#bridge-diagnostics-5) — Last game event, detected Star Citizen patch mode, source mode, and connection state.
- [5.0 Controls (23)](#50-controls-23) — Safe bidirectional ship and pilot controls available on Star Citizen 5.0 PTU.

---

## Ship Identity & Flight (20)

Ship model, doors, landing gear, VTOL, speed, altitude, heading, and G-force.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_ship_name` | Ship Name | Active Ship | Current active ship name (normalized without trailing entity ID when stripping is enabled). |
| `sensor.sc_ship_class` | Ship Class | Active Ship | Internal Star Citizen ship class identifier. |
| `sensor.sc_ship_manufacturer` | Ship Manufacturer | Active Ship | Ship manufacturer name (e.g. Aegis Dynamics, Anvil Aerospace). |
| `sensor.sc_ship_type` | Ship Type | Active Ship | Vehicle category (SPACESHIP, GROUND, GRAVLEV, or BOAT). |
| `sensor.sc_ship_doors_open` | Doors Open State | Active Ship | Whether ship exterior doors are OPENED or CLOSED. |
| `sensor.sc_ship_doors_lock` | Doors Lock State | Active Ship | Whether ship doors are LOCKED or UNLOCKED. |
| `sensor.sc_ship_gear_state` | Landing Gear State | Active Ship | Landing gear deployment state (RETRACTED, DEPLOYING, DEPLOYED, RETRACTING). |
| `sensor.sc_ship_vtol_state` | VTOL State | Active Ship | VTOL thruster deployment state. |
| `sensor.sc_ship_transformation_state` | Transformation State | Active Ship | Ship hull transformation state (e.g. Scorpius/Corsair wing fold). |
| `sensor.sc_ship_master_mode` | Master Mode | Active Ship | Active 5.0 Master Mode (NAVIGATION, SCM, or STEALTH). |
| `sensor.sc_ship_speed` | Ship Speed | Active Ship | Current ship speed in meters per second (m/s). |
| `sensor.sc_ship_vertical_speed` | Vertical Speed | Active Ship | Vertical climb or descent rate in m/s. |
| `sensor.sc_ship_altitude` | Altitude | Active Ship | Sea-level altitude in meters (unavailable in deep space). |
| `sensor.sc_ship_radar_altitude` | Radar Altitude | Active Ship | Ground-proximity radar altitude in meters. |
| `sensor.sc_ship_heading` | Heading | Active Ship | Compass heading in degrees (0-360). |
| `sensor.sc_ship_atmospheric_density` | Atmospheric Density | Active Ship | Local atmospheric air density in kg/m3. |
| `sensor.sc_ship_g_force` | G-Force | Active Ship | Current experienced G-force (with max G attribute). |
| `binary_sensor.sc_ship_landed` | Ship Landed | Active Ship | Indicates whether the ship is currently landed on a surface or pad. |
| `binary_sensor.sc_ship_lights` | Ship Lights State | Active Ship | Indicates whether exterior ship headlights are turned on. |
| `binary_sensor.sc_ship_master_mode_spooled` | Master Mode Spooled | Active Ship | Indicates whether the selected Master Mode / Quantum spool is ready. |

---

## Fuel, Boost & Shields (8)

Hydrogen/quantum fuel, boost output/reserves, shields, and hull health.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_ship_hydrogen_fuel` | Hydrogen Fuel | Active Ship | Remaining hydrogen thruster fuel percentage (0-100%). |
| `sensor.sc_ship_quantum_fuel` | Quantum Fuel | Active Ship | Remaining quantum drive fuel percentage (0-100%). |
| `sensor.sc_ship_boost_output` | Boost Output | Active Ship | Current boost thruster output level (0-100%). |
| `sensor.sc_ship_boost_reserves` | Boost Reserves | Active Ship | Remaining boost capacitor reserves (0-100%). |
| `sensor.sc_ship_shields_level` | Shields Level | Active Ship | Overall shield health percentage (5.0+). |
| `sensor.sc_ship_health` | Ship Hull Health | Active Ship | Overall ship hull integrity percentage (5.0+). |
| `binary_sensor.sc_ship_boost_engaged` | Boost Engaged | Active Ship | Indicates whether afterburner/boost is actively firing. |
| `binary_sensor.sc_ship_boost_critical` | Boost Critical | Active Ship | Problem alert indicating boost reserves are critically low. |

---

## Power Subsystems (9)

Power status of engines, weapons, shields, coolers, life support, and sensors.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `binary_sensor.sc_ship_power_powerplants` | Powerplants Power | Active Ship | Indicates whether ship powerplants power subsystem is turned on. |
| `binary_sensor.sc_ship_power_engines` | Engines Power State | Active Ship | Indicates whether ship engines power subsystem is turned on. |
| `binary_sensor.sc_ship_power_weapons` | Weapons Power State | Active Ship | Indicates whether ship weapons power subsystem is turned on. |
| `binary_sensor.sc_ship_power_coolers` | Coolers Power | Active Ship | Indicates whether ship coolers power subsystem is turned on. |
| `binary_sensor.sc_ship_power_life_support` | Life Support Power | Active Ship | Indicates whether ship life support power subsystem is turned on. |
| `binary_sensor.sc_ship_power_gravity_generators` | Gravity Generators Power | Active Ship | Indicates whether ship gravity generators power subsystem is turned on. |
| `binary_sensor.sc_ship_power_sensors` | Sensors Power | Active Ship | Indicates whether ship sensors power subsystem is turned on. |
| `binary_sensor.sc_ship_power_shield_generators` | Shield Generators Power State | Active Ship | Indicates whether ship shield generators power subsystem is turned on. |
| `binary_sensor.sc_ship_power_shield_emitters` | Shield Emitters Power | Active Ship | Indicates whether ship shield emitters power subsystem is turned on. |

---

## Annunciators (10)

Cockpit warning and status annunciator indicators (PWR, WPN, THR, SHLD, MISL, etc.).

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_ship_annunciator_pwr` | Annunciator Power | Active Ship | Cockpit warning annunciator for Power (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_wpn` | Annunciator Weapons | Active Ship | Cockpit warning annunciator for Weapons (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_thr` | Annunciator Thrusters | Active Ship | Cockpit warning annunciator for Thrusters (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_shld` | Annunciator Shields | Active Ship | Cockpit warning annunciator for Shields (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_cool` | Annunciator Coolers | Active Ship | Cockpit warning annunciator for Coolers (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_qdrv` | Annunciator Quantum Drive | Active Ship | Cockpit warning annunciator for Quantum Drive (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_radr` | Annunciator Radar | Active Ship | Cockpit warning annunciator for Radar (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_prox` | Annunciator Proximity | Active Ship | Cockpit warning annunciator for Proximity (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_hit` | Annunciator Hit | Active Ship | Cockpit warning annunciator for Hit (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_misl` | Annunciator Missile | Active Ship | Cockpit warning annunciator for Missile (NOMINAL, OFF, MINOR, or MAJOR alert). |

---

## IFCS & Flight Settings (19)

Coupled mode, ESP, G-Safe, cruise, speed limiter, proximity assist, and HUD flags.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `binary_sensor.sc_ship_flight_light_amp` | Flight Light Amplification | Active Ship | Indicates whether cockpit night-vision / light amplification is active. |
| `binary_sensor.sc_ship_ifcs_coupled` | IFCS Coupled | Active Ship | Flight computer setting: IFCS Coupled (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_esp` | IFCS ESP State | Active Ship | Flight computer setting: IFCS ESP (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_gravity_comp` | IFCS Gravity Compensation | Active Ship | Flight computer setting: IFCS Gravity Compensation (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_g_safe` | IFCS G-Safe State | Active Ship | Flight computer setting: IFCS G-Safe (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_cruise_mode` | IFCS Cruise Mode | Active Ship | Flight computer setting: IFCS Cruise Mode (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_speed_limiter` | IFCS Speed Limiter State | Active Ship | Flight computer setting: IFCS Speed Limiter (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_proximity_assist` | IFCS Proximity Assist | Active Ship | Flight computer setting: IFCS Proximity Assist (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_proximity_assist_landing` | IFCS Proximity Assist Landing | Active Ship | Flight computer setting: IFCS Proximity Assist Landing (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_stability` | IFCS Stability | Active Ship | Flight computer setting: IFCS Stability (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_core` | IFCS Core | Active Ship | Flight computer setting: IFCS Core (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_wind_comp` | IFCS Wind Compensation | Active Ship | Flight computer setting: IFCS Wind Compensation (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_command_behaviour` | IFCS Command Behaviour | Active Ship | Flight computer setting: IFCS Command Behaviour (enabled/active state in attributes). |
| `binary_sensor.sc_ship_spacebreak_boost` | Spacebrake Enables Boost | Active Ship | Star Citizen telemetry metric: Spacebrake Enables Boost. |
| `binary_sensor.sc_ship_g_safe_disabled_by_boost` | G-Safe Disabled by Boost | Active Ship | Star Citizen telemetry metric: G-Safe Disabled by Boost. |
| `binary_sensor.sc_ship_adv_hud_scm` | Advanced HUD SCM | Active Ship | Star Citizen telemetry metric: Advanced HUD SCM. |
| `binary_sensor.sc_ship_adv_hud_nav` | Advanced HUD NAV | Active Ship | Star Citizen telemetry metric: Advanced HUD NAV. |
| `binary_sensor.sc_ship_adv_hud_labels` | Advanced HUD Labels | Active Ship | Star Citizen telemetry metric: Advanced HUD Labels. |
| `binary_sensor.sc_ship_course_prediction` | Course Prediction | Active Ship | Star Citizen telemetry metric: Course Prediction. |

---

## Weapons & Countermeasures (13)

Weapon preset, ready status, decoy/noise countermeasures, and targeting/pip settings.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_ship_weapon_preset` | Weapon Preset | Active Ship | Currently selected weapon group preset name. |
| `sensor.sc_ship_countermeasure_decoy` | Decoy Countermeasures | Active Ship | Remaining decoy countermeasure charges. |
| `sensor.sc_ship_countermeasure_noise` | Noise Countermeasures | Active Ship | Remaining noise field countermeasure charges. |
| `sensor.sc_ship_weapons_summary` | Weapons Summary | Active Ship | Summary count of ship weapons ready to fire (with per-weapon attributes). |
| `binary_sensor.sc_ship_turret_light_amp` | Turret Light Amplification | Active Ship | Indicates whether turret low-light amplification is active. |
| `binary_sensor.sc_ship_weapons_gimbals_locked` | Gimbals Locked | Active Ship | Targeting/weapons HUD preference: Gimbals Locked. |
| `binary_sensor.sc_ship_weapons_staggered_fire` | Staggered Fire | Active Ship | Targeting/weapons HUD preference: Staggered Fire. |
| `binary_sensor.sc_ship_weapons_precision_lines` | Precision Lines | Active Ship | Targeting/weapons HUD preference: Precision Lines. |
| `binary_sensor.sc_ship_weapons_magnified_ui` | Magnified Weapons UI | Active Ship | Targeting/weapons HUD preference: Magnified Weapons UI. |
| `binary_sensor.sc_ship_weapons_lag_pips` | Lag Pips | Active Ship | Targeting/weapons HUD preference: Lag Pips. |
| `binary_sensor.sc_ship_weapons_single_pips` | Single Pips | Active Ship | Targeting/weapons HUD preference: Single Pips. |
| `binary_sensor.sc_ship_weapons_fading_pips` | Fading Pips | Active Ship | Targeting/weapons HUD preference: Fading Pips. |
| `binary_sensor.sc_ship_weapons_fallback_convergence` | Fallback Convergence Distance | Active Ship | Targeting/weapons HUD preference: Fallback Convergence Distance. |

---

## Force Feedback (2)

High-frequency gunfire and stick-shaker telemetry (disable to save bandwidth if unused).

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_ship_ffb_gunfire` | Force Feedback Gunfire | Active Ship | High-frequency weapon gunfire force-feedback intensity. |
| `sensor.sc_ship_ffb_stick_shaker` | Force Feedback Stick Shaker | Active Ship | High-frequency stall/stick-shaker force-feedback intensity. |

---

## Pilot Vitals & Environment (16)

Pilot health, oxygen, hunger, thirst, heart rate, temperature, gravity, radiation, locomotion, and aUEC.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_pilot_health` | Pilot Health | Pilot | Pilot physical health percentage (0-100%). |
| `sensor.sc_pilot_oxygen` | Pilot Oxygen | Pilot | Pilot suit/blood oxygen level percentage (0-100%). |
| `sensor.sc_pilot_hunger` | Pilot Hunger | Pilot | Pilot nutrition / hunger level percentage (0-100%). |
| `sensor.sc_pilot_thirst` | Pilot Thirst | Pilot | Pilot hydration / thirst level percentage (0-100%). |
| `sensor.sc_pilot_body_temperature` | Pilot Body Temperature | Pilot | Pilot core body temperature in degrees Celsius. |
| `sensor.sc_pilot_heart_rate` | Pilot Heart Rate | Pilot | Pilot heart rate in beats per minute (bpm). |
| `sensor.sc_pilot_gravity` | Local Gravity | Pilot | Local gravity experienced by the pilot in G. |
| `sensor.sc_pilot_pressure` | Ambient Pressure | Pilot | Local ambient pressure in atmospheres (atm). |
| `sensor.sc_pilot_intoxication_level` | Intoxication Level | Pilot | Pilot blood alcohol / intoxication level. |
| `sensor.sc_pilot_external_temperature` | External Temperature | Pilot | External ambient temperature outside the suit in degrees Celsius. |
| `sensor.sc_pilot_ambient_radiation_rate` | Ambient Radiation Rate | Pilot | Local ambient radiation rate in rad/s. |
| `binary_sensor.sc_pilot_breathable_atmosphere` | Breathable Atmosphere | Pilot | Indicates whether the local atmosphere is breathable without a helmet. |
| `sensor.sc_pilot_locomotion` | Pilot Locomotion | Pilot | Pilot movement state (ON_FOOT, EVA, or SEATED). |
| `sensor.sc_pilot_crew_role` | Pilot Crew Role | Pilot | Assigned seat role when inside a vehicle (PILOT, GUNNER, CREW). |
| `sensor.sc_pilot_seat_name` | Pilot Seat Name | Pilot | Internal identifier of the seat currently occupied by the pilot. |
| `sensor.sc_pilot_uec_balance` | aUEC Balance | Pilot | Pilot aUEC wallet balance (masked when Expose aUEC Balance is disabled). |

---

## Bridge Diagnostics (5)

Last game event, detected Star Citizen patch mode, source mode, and connection state.

| Sensor | Name | Device | Description |
| --- | --- | --- | --- |
| `sensor.sc_pilot_last_event` | Pilot Last Event | Pilot | Most recent game lifecycle event (SPAWN, ENTER_SEAT, LEAVE_SEAT, DEAD, DOWNED, RESPAWN). |
| `sensor.sc_bridge_patch_mode` | Bridge Patch Mode | Pilot | Detected Star Citizen telemetry mode (4.x read-only vs 5.x actions-capable). |
| `sensor.sc_bridge_source_mode` | Bridge Source Mode | Pilot | Active PC bridge source mode (live, mock, or replay). |
| `binary_sensor.sc_bridge_game_connected` | Game Connected | Pilot | Connectivity sensor showing whether the Star Citizen gRPC endpoint (:2942) is reachable. |
| `binary_sensor.sc_bridge_game_spawned` | Game Spawned | Pilot | Indicates whether the pilot is actively spawned in-world (false while in menus). |

---

## 5.0 Controls (23)

Safe bidirectional ship and pilot controls available on Star Citizen 5.0 PTU.

**NOTE:** All `5.0 Controls` require **Star Citizen 5.0 PTU** with `server.game.telemetry.trigger.actions.enabled = 1`. Destructive actions (`self_destruct`, `eject`, and weapon fire) are permanently blocked by the safety allowlist.

| Control | Name | Type | Description |
| --- | --- | --- | --- |
| `switch.sc_cmd_ship_lights` | Ship Lights | Switch | Toggle exterior ship lights (5.0 PTU action: v_lights). |
| `button.sc_cmd_ship_flight_ready` | Flight Ready | Button | Power on ship systems and prepare for flight (5.0 PTU action: v_flightready). |
| `button.sc_cmd_ship_doors_open` | Open All Doors | Button | Open all exterior ship doors (5.0 PTU action: v_open_all_doors). |
| `button.sc_cmd_ship_doors_close` | Close All Doors | Button | Close all exterior ship doors (5.0 PTU action: v_close_all_doors). |
| `button.sc_cmd_ship_doors_lock` | Lock All Doors | Button | Lock all ship doors (5.0 PTU action: v_lock_all_doors). |
| `button.sc_cmd_ship_doors_unlock` | Unlock All Doors | Button | Unlock all ship doors (5.0 PTU action: v_unlock_all_doors). |
| `switch.sc_cmd_ship_gear` | Landing Gear | Switch | Deploy or retract ship landing gear (5.0 PTU action: v_toggle_landing_system). |
| `switch.sc_cmd_ship_vtol` | VTOL | Switch | Toggle VTOL thruster configuration (5.0 PTU action: v_toggle_vtol). |
| `switch.sc_cmd_ship_coupled` | Coupled Mode | Switch | Toggle IFCS coupled flight mode (5.0 PTU action: v_ifcs_toggle_coupled). |
| `switch.sc_cmd_ship_cruise` | Cruise Mode | Switch | Toggle IFCS cruise control (5.0 PTU action: v_ifcs_toggle_cruise_mode). |
| `switch.sc_cmd_ship_speed_limiter` | Speed Limiter | Switch | Toggle IFCS speed limiter (5.0 PTU action: v_ifcs_toggle_speed_limiter). |
| `switch.sc_cmd_ship_esp` | IFCS ESP | Switch | Toggle IFCS Enhanced Stick Precision (ESP) (5.0 PTU action: v_ifcs_toggle_esp). |
| `switch.sc_cmd_ship_gsafe` | G-Safe | Switch | Toggle IFCS G-Safe limiter (5.0 PTU action: v_ifcs_toggle_gsafe). |
| `button.sc_cmd_ship_quantum_engage` | Quantum Engage | Button | Engage or disengage quantum drive (5.0 PTU action: v_toggle_qdrive_engagement). |
| `button.sc_cmd_ship_radar_ping` | Radar Ping | Button | Emit radar scanning ping (holdable) (5.0 PTU action: v_invoke_ping). |
| `button.sc_cmd_ship_power_all` | Toggle All Power | Button | Toggle main ship power (button because VehiclePowerState has 9 independent booleans) (5.0 PTU action: v_power_toggle_all). |
| `switch.sc_cmd_ship_power_engines` | Engines Power | Switch | Toggle engines / thrusters power (5.0 PTU action: v_power_toggle_thrusters). |
| `switch.sc_cmd_ship_power_weapons` | Weapons Power | Switch | Toggle weapons power (5.0 PTU action: v_power_toggle_weapons). |
| `switch.sc_cmd_ship_power_shields` | Shields Power | Switch | Toggle shield generators power (5.0 PTU action: v_power_toggle_shields). |
| `button.sc_cmd_ship_master_mode_cycle` | Cycle Master Mode | Button | Cycle ship master mode (SCM / NAV) (5.0 PTU action: v_master_mode_cycle). |
| `button.sc_cmd_ship_decoy` | Launch Decoy | Button | Launch decoy countermeasure (5.0 PTU action: v_weapon_countermeasure_decoy_launch). |
| `button.sc_cmd_ship_noise` | Launch Noise | Button | Launch noise countermeasure (5.0 PTU action: v_weapon_countermeasure_noise_launch). |
| `button.sc_cmd_pilot_exit_seat` | Exit Seat | Button | Exit current seat safely (5.0 PTU action: v_exit_seat). |
