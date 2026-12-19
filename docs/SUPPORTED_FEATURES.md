# Star Citizen 2 MQTT (SC2M) — Supported Sensors and Controls

SC2M exposes **158** Home Assistant entities (**132** sensors and diagnostics + **26** allowlisted controls) derived from the official Cloud Imperium Games Telemetry SDK (`sc-5.0.4`, schema `sc.game.telemetry.v1`).

Entities are grouped under two Home Assistant devices: **Star Citizen Active Ship** and **Star Citizen Pilot**.

For setup instructions, see [README.md](../README.md) and [Configuration and Setup Guide](SETUP.md).

## Ship Identity & Flight (20)

Ship model, doors, landing gear, VTOL, speed, altitude, heading, and G-force.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_ship_name` | Active Ship | Current active ship name (normalized without trailing entity ID when stripping is enabled). |
| `sensor.sc_ship_class` | Active Ship | Internal Star Citizen ship class identifier. |
| `sensor.sc_ship_manufacturer` | Active Ship | Ship manufacturer name (e.g. Aegis Dynamics, Anvil Aerospace). |
| `sensor.sc_ship_type` | Active Ship | Vehicle category (SPACESHIP, GROUND, GRAVLEV, or BOAT). |
| `sensor.sc_ship_doors_open` | Active Ship | Whether ship exterior doors are OPENED or CLOSED. |
| `sensor.sc_ship_doors_lock` | Active Ship | Whether ship doors are LOCKED or UNLOCKED. |
| `sensor.sc_ship_gear_state` | Active Ship | Landing gear deployment state (RETRACTED, DEPLOYING, DEPLOYED, RETRACTING). |
| `sensor.sc_ship_vtol_state` | Active Ship | VTOL thruster deployment state. |
| `sensor.sc_ship_transformation_state` | Active Ship | Ship hull transformation state (e.g. Scorpius/Corsair wing fold). |
| `sensor.sc_ship_master_mode` | Active Ship | Active Master Mode (NAVIGATION, SCM, or STEALTH). |
| `sensor.sc_ship_speed` | Active Ship | Current ship speed in meters per second (m/s). |
| `sensor.sc_ship_vertical_speed` | Active Ship | Vertical climb or descent rate in m/s. |
| `sensor.sc_ship_altitude` | Active Ship | Sea-level altitude in meters (unavailable in deep space). |
| `sensor.sc_ship_radar_altitude` | Active Ship | Ground-proximity radar altitude in meters. |
| `sensor.sc_ship_heading` | Active Ship | Compass heading in degrees (0-360). |
| `sensor.sc_ship_atmospheric_density` | Active Ship | Local atmospheric air density in kg/m3. |
| `sensor.sc_ship_g_force` | Active Ship | Current experienced G-force (with max G attribute). |
| `binary_sensor.sc_ship_landed` | Active Ship | Indicates whether the ship is currently landed on a surface or pad. |
| `binary_sensor.sc_ship_lights` | Active Ship | Indicates whether exterior ship headlights are turned on. |
| `binary_sensor.sc_ship_master_mode_spooled` | Active Ship | Indicates whether the selected Master Mode / Quantum spool is ready. |

## Fuel, Boost & Shields (12)

Hydrogen/quantum fuel, boost output/reserves, shields (overall + 4 faces), and hull health.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_ship_hydrogen_fuel` | Active Ship | Remaining hydrogen thruster fuel percentage (0-100%). |
| `sensor.sc_ship_quantum_fuel` | Active Ship | Remaining quantum drive fuel percentage (0-100%). |
| `sensor.sc_ship_boost_output` | Active Ship | Current boost thruster output level (0-100%). |
| `sensor.sc_ship_boost_reserves` | Active Ship | Remaining boost capacitor reserves (0-100%). |
| `sensor.sc_ship_shields_level` | Active Ship | Overall shield health percentage. |
| `sensor.sc_ship_health` | Active Ship | Overall ship hull integrity percentage. |
| `binary_sensor.sc_ship_boost_engaged` | Active Ship | Indicates whether afterburner/boost is actively firing. |
| `binary_sensor.sc_ship_boost_critical` | Active Ship | Problem alert indicating boost reserves are critically low. |
| `sensor.sc_ship_shield_front` | Active Ship | Front shield face health percentage (quadrant/front-back/bubble layouts). |
| `sensor.sc_ship_shield_back` | Active Ship | Back shield face health percentage. |
| `sensor.sc_ship_shield_left` | Active Ship | Left shield face health percentage. |
| `sensor.sc_ship_shield_right` | Active Ship | Right shield face health percentage. |

## Quantum Travel (6)

Quantum drive state, spool, calibration, destination, ETA, and remaining distance.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_ship_qt_state` | Active Ship | Quantum drive state (OFF, IDLE, ALIGNING, TRAVELING, COOLDOWN). |
| `sensor.sc_ship_qt_spool` | Active Ship | Quantum drive spool progress percentage (0-100%). |
| `sensor.sc_ship_qt_calibration` | Active Ship | Quantum drive calibration progress percentage (0-100%). |
| `sensor.sc_ship_qt_destination` | Active Ship | Active quantum travel target display name. |
| `sensor.sc_ship_qt_eta` | Active Ship | Seconds until planned quantum arrival. |
| `sensor.sc_ship_qt_remaining_distance` | Active Ship | Remaining distance along the quantum travel path in meters. |

## Power Subsystems (9)

Power status of engines, weapons, shields, coolers, life support, and sensors.

| Entity | Device | Description |
| --- | --- | --- |
| `binary_sensor.sc_ship_power_powerplants` | Active Ship | Indicates whether ship powerplants power subsystem is turned on. |
| `binary_sensor.sc_ship_power_engines` | Active Ship | Indicates whether ship engines power subsystem is turned on. |
| `binary_sensor.sc_ship_power_weapons` | Active Ship | Indicates whether ship weapons power subsystem is turned on. |
| `binary_sensor.sc_ship_power_coolers` | Active Ship | Indicates whether ship coolers power subsystem is turned on. |
| `binary_sensor.sc_ship_power_life_support` | Active Ship | Indicates whether ship life support power subsystem is turned on. |
| `binary_sensor.sc_ship_power_gravity_generators` | Active Ship | Indicates whether ship gravity generators power subsystem is turned on. |
| `binary_sensor.sc_ship_power_sensors` | Active Ship | Indicates whether ship sensors power subsystem is turned on. |
| `binary_sensor.sc_ship_power_shield_generators` | Active Ship | Indicates whether ship shield generators power subsystem is turned on. |
| `binary_sensor.sc_ship_power_shield_emitters` | Active Ship | Indicates whether ship shield emitters power subsystem is turned on. |

## Annunciators (10)

Cockpit warning and status annunciator indicators (PWR, WPN, THR, SHLD, MISL, etc.).

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_ship_annunciator_pwr` | Active Ship | Cockpit warning annunciator for Power (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_wpn` | Active Ship | Cockpit warning annunciator for Weapons (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_thr` | Active Ship | Cockpit warning annunciator for Thrusters (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_shld` | Active Ship | Cockpit warning annunciator for Shields (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_cool` | Active Ship | Cockpit warning annunciator for Coolers (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_qdrv` | Active Ship | Cockpit warning annunciator for Quantum Drive (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_radr` | Active Ship | Cockpit warning annunciator for Radar (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_prox` | Active Ship | Cockpit warning annunciator for Proximity (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_hit` | Active Ship | Cockpit warning annunciator for Hit (NOMINAL, OFF, MINOR, or MAJOR alert). |
| `sensor.sc_ship_annunciator_misl` | Active Ship | Cockpit warning annunciator for Missile (NOMINAL, OFF, MINOR, or MAJOR alert). |

## IFCS & Flight Settings (19)

Coupled mode, ESP, G-Safe, cruise, speed limiter, proximity assist, and HUD flags.

| Entity | Device | Description |
| --- | --- | --- |
| `binary_sensor.sc_ship_flight_light_amp` | Active Ship | Indicates whether cockpit night-vision / light amplification is active. |
| `binary_sensor.sc_ship_ifcs_coupled` | Active Ship | Flight computer setting: IFCS Coupled (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_esp` | Active Ship | Flight computer setting: IFCS ESP (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_gravity_comp` | Active Ship | Flight computer setting: IFCS Gravity Compensation (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_g_safe` | Active Ship | Flight computer setting: IFCS G-Safe (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_cruise_mode` | Active Ship | Flight computer setting: IFCS Cruise Mode (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_speed_limiter` | Active Ship | Flight computer setting: IFCS Speed Limiter (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_proximity_assist` | Active Ship | Flight computer setting: IFCS Proximity Assist (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_proximity_assist_landing` | Active Ship | Flight computer setting: IFCS Proximity Assist Landing (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_stability` | Active Ship | Flight computer setting: IFCS Stability (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_core` | Active Ship | Flight computer setting: IFCS Core (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_wind_comp` | Active Ship | Flight computer setting: IFCS Wind Compensation (enabled/active state in attributes). |
| `binary_sensor.sc_ship_ifcs_command_behaviour` | Active Ship | Flight computer setting: IFCS Command Behaviour (enabled/active state in attributes). |
| `binary_sensor.sc_ship_spacebreak_boost` | Active Ship | Star Citizen telemetry metric: Spacebrake Enables Boost. |
| `binary_sensor.sc_ship_g_safe_disabled_by_boost` | Active Ship | Star Citizen telemetry metric: G-Safe Disabled by Boost. |
| `binary_sensor.sc_ship_adv_hud_scm` | Active Ship | Star Citizen telemetry metric: Advanced HUD SCM. |
| `binary_sensor.sc_ship_adv_hud_nav` | Active Ship | Star Citizen telemetry metric: Advanced HUD NAV. |
| `binary_sensor.sc_ship_adv_hud_labels` | Active Ship | Star Citizen telemetry metric: Advanced HUD Labels. |
| `binary_sensor.sc_ship_course_prediction` | Active Ship | Star Citizen telemetry metric: Course Prediction. |

## Weapons & Countermeasures (13)

Weapon preset, ready status, decoy/noise countermeasures, and targeting/pip settings.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_ship_weapon_preset` | Active Ship | Currently selected weapon group preset name. |
| `sensor.sc_ship_countermeasure_decoy` | Active Ship | Remaining decoy countermeasure charges. |
| `sensor.sc_ship_countermeasure_noise` | Active Ship | Remaining noise field countermeasure charges. |
| `sensor.sc_ship_weapons_summary` | Active Ship | Summary count of ship weapons ready to fire (with per-weapon attributes). |
| `binary_sensor.sc_ship_turret_light_amp` | Active Ship | Indicates whether turret low-light amplification is active. |
| `binary_sensor.sc_ship_weapons_gimbals_locked` | Active Ship | Targeting/weapons HUD preference: Gimbals Locked. |
| `binary_sensor.sc_ship_weapons_staggered_fire` | Active Ship | Targeting/weapons HUD preference: Staggered Fire. |
| `binary_sensor.sc_ship_weapons_precision_lines` | Active Ship | Targeting/weapons HUD preference: Precision Lines. |
| `binary_sensor.sc_ship_weapons_magnified_ui` | Active Ship | Targeting/weapons HUD preference: Magnified Weapons UI. |
| `binary_sensor.sc_ship_weapons_lag_pips` | Active Ship | Targeting/weapons HUD preference: Lag Pips. |
| `binary_sensor.sc_ship_weapons_single_pips` | Active Ship | Targeting/weapons HUD preference: Single Pips. |
| `binary_sensor.sc_ship_weapons_fading_pips` | Active Ship | Targeting/weapons HUD preference: Fading Pips. |
| `binary_sensor.sc_ship_weapons_fallback_convergence` | Active Ship | Targeting/weapons HUD preference: Fallback Convergence Distance. |

## Force Feedback (2)

High-frequency gunfire and stick-shaker telemetry (disable to save bandwidth if unused).

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_ship_ffb_gunfire` | Active Ship | High-frequency weapon gunfire force-feedback intensity. |
| `sensor.sc_ship_ffb_stick_shaker` | Active Ship | High-frequency stall/stick-shaker force-feedback intensity. |

## Pilot Vitals & Environment (25)

Pilot health, oxygen, hunger, thirst, heart rate, temperature, gravity, radiation, locomotion, location, contract, crime stat, and optional aUEC/player name.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_pilot_health` | Pilot | Pilot physical health percentage (0-100%). |
| `sensor.sc_pilot_oxygen` | Pilot | Pilot suit/blood oxygen level percentage (0-100%). |
| `sensor.sc_pilot_hunger` | Pilot | Pilot nutrition / hunger level percentage (0-100%). |
| `sensor.sc_pilot_thirst` | Pilot | Pilot hydration / thirst level percentage (0-100%). |
| `sensor.sc_pilot_body_temperature` | Pilot | Pilot core body temperature in degrees Celsius. |
| `sensor.sc_pilot_heart_rate` | Pilot | Pilot heart rate in beats per minute (bpm). |
| `sensor.sc_pilot_gravity` | Pilot | Local gravity experienced by the pilot in G. |
| `sensor.sc_pilot_pressure` | Pilot | Local ambient pressure in atmospheres (atm). |
| `sensor.sc_pilot_intoxication_level` | Pilot | Pilot blood alcohol / intoxication level. |
| `sensor.sc_pilot_external_temperature` | Pilot | External ambient temperature outside the suit in degrees Celsius. |
| `sensor.sc_pilot_ambient_radiation_rate` | Pilot | Local ambient radiation rate in rad/s. |
| `binary_sensor.sc_pilot_breathable_atmosphere` | Pilot | Indicates whether the local atmosphere is breathable without a helmet. |
| `sensor.sc_pilot_locomotion` | Pilot | Pilot movement state (ON_FOOT, EVA, or SEATED). |
| `sensor.sc_pilot_crew_role` | Pilot | Assigned seat role when inside a vehicle (PILOT, GUNNER, CREW). |
| `sensor.sc_pilot_seat_name` | Pilot | Internal identifier of the seat currently occupied by the pilot. |
| `sensor.sc_pilot_uec_balance` | Pilot | Pilot aUEC wallet balance (masked when Expose aUEC Balance is disabled). |
| `sensor.sc_pilot_operator_mode` | Pilot | Current seated operator mode (FLIGHT, COMBAT, MINING, SALVAGE, etc.). |
| `sensor.sc_pilot_location` | Pilot | Innermost named star-map location of the pilot. |
| `sensor.sc_pilot_star_system` | Pilot | Outermost star system name of the pilot. |
| `sensor.sc_pilot_jurisdiction` | Pilot | Active law jurisdiction name. |
| `binary_sensor.sc_pilot_armistice_zone` | Pilot | Indicates whether the pilot is inside an armistice zone. |
| `sensor.sc_pilot_tracked_contract` | Pilot | Title of the currently tracked contract (with giver and objective count attributes). |
| `sensor.sc_pilot_contract_objective` | Pilot | Top visible objective text for the tracked contract. |
| `sensor.sc_pilot_crime_stat` | Pilot | CrimeStat level in the current jurisdiction (0 when clean). |
| `sensor.sc_pilot_player_name` | Pilot | Player handle (hidden by default until enabled in Windows Bridge Privacy settings). |

## Game Session & Debug Stats (10)

Game state, pause menu, game mode, and optional debug stats (FPS, VRAM, ping, server FPS, shard) when enabled.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_game_state` | Pilot | Coarse game session state (FRONT_END, LOADING, IN_GAME). |
| `binary_sensor.sc_game_menu_open` | Pilot | Indicates whether the pause menu is currently open. |
| `sensor.sc_game_mode` | Pilot | Active game mode identifier (e.g. SC_Default). |
| `sensor.sc_game_fps` | Pilot | Client frame rate in FPS (requires debug telemetry option in-game). |
| `sensor.sc_game_frame_time` | Pilot | Averaged client frame time in milliseconds (requires debug telemetry option). |
| `sensor.sc_game_vram_used` | Pilot | Dedicated video memory used by Star Citizen in MiB (requires debug telemetry option). |
| `sensor.sc_game_ping` | Pilot | Game server round-trip latency in ms (requires debug telemetry option). |
| `sensor.sc_game_packet_loss` | Pilot | Lost sent packets in percent (requires debug telemetry option). |
| `sensor.sc_game_server_fps` | Pilot | Mean game server frame rate in FPS (requires debug telemetry option). |
| `sensor.sc_game_shard_name` | Pilot | Display name of the connected game shard (requires debug telemetry option). |

## Bridge Diagnostics (6)

Last game event, connection state, SDK version, source mode, and connectivity status.

| Entity | Device | Description |
| --- | --- | --- |
| `sensor.sc_pilot_last_event` | Pilot | Most recent game lifecycle event (SPAWN, ENTER_SEAT, LEAVE_SEAT, DEAD, DOWNED, RESPAWN). |
| `sensor.sc_bridge_source_mode` | Pilot | Active PC bridge source mode (live, mock, or replay). |
| `binary_sensor.sc_bridge_game_connected` | Pilot | Connectivity sensor showing whether the Star Citizen gRPC endpoint (:2942) is reachable. |
| `binary_sensor.sc_bridge_game_spawned` | Pilot | Indicates whether the pilot is actively spawned in-world (false while in menus). |
| `sensor.sc_bridge_connection_state` | Pilot | Current Star Citizen 5.0 LIVE link state (waiting_for_game, auth_failed, rate_limited, connected). |
| `sensor.sc_bridge_sdk_version` | Pilot | Pinned official Star Citizen SDK schema version (sc-5.0.4). |

## Ship Controls (26)

Official Star Citizen 5.0 LIVE triggerable ship and pilot controls (deliberate player input only).

| Entity | Device | Action ID | Description |
| --- | --- | --- | --- |
| `switch.sc_cmd_ship_lights` | Active Ship | `v_lights` | Toggle exterior ship lights |
| `switch.sc_cmd_ship_gear` | Active Ship | `v_toggle_landing_system` | Deploy or retract ship landing gear |
| `switch.sc_cmd_ship_vtol` | Active Ship | `v_vtol_toggle` | Toggle VTOL thruster configuration |
| `switch.sc_cmd_ship_coupled` | Active Ship | `v_ifcs_vector_decoupling_toggle` | Toggle IFCS coupled / decoupled flight mode |
| `switch.sc_cmd_ship_esp` | Active Ship | `v_ifcs_toggle_esp` | Toggle IFCS Enhanced Stick Precision (ESP) |
| `switch.sc_cmd_ship_gravity_comp` | Active Ship | `v_ifcs_gravity_compensation_toggle` | Toggle IFCS gravity compensation |
| `switch.sc_cmd_ship_gsafe` | Active Ship | `v_ifcs_toggle_gforce_safety` | Toggle IFCS G-Safe limiter |
| `switch.sc_cmd_ship_cruise` | Active Ship | `v_ifcs_throttle_swap_mode` | Toggle IFCS cruise control |
| `switch.sc_cmd_ship_speed_limiter` | Active Ship | `v_ifcs_speed_limiter_toggle` | Toggle IFCS speed limiter |
| `switch.sc_cmd_ship_proximity_assist` | Active Ship | `v_ifcs_proximity_assist_toggle` | Toggle IFCS proximity assist |
| `switch.sc_cmd_ship_stability` | Active Ship | `v_ifcs_stability_toggle` | Toggle IFCS stability assist |
| `switch.sc_cmd_ship_wind_comp` | Active Ship | `v_ifcs_wind_compensation_toggle` | Toggle IFCS wind compensation |
| `switch.sc_cmd_ship_power_engines` | Active Ship | `v_power_toggle_thrusters` | Toggle engines / thrusters power |
| `switch.sc_cmd_ship_power_weapons` | Active Ship | `v_power_toggle_weapons` | Toggle weapons power |
| `switch.sc_cmd_ship_power_shields` | Active Ship | `v_power_toggle_shields` | Toggle shield generators power |
| `switch.sc_cmd_ship_doors` | Active Ship | `v_toggle_all_doors` | Toggle all exterior ship doors open or closed |
| `switch.sc_cmd_ship_door_locks` | Active Ship | `v_toggle_all_doorlocks` | Toggle all ship door locks locked or unlocked |
| `switch.sc_cmd_ship_light_amp` | Active Ship | `v_light_amplification_toggle` | Toggle cockpit or turret light amplification (night vision) |
| `button.sc_cmd_ship_power_all` | Active Ship | `v_power_toggle` | Toggle main ship power across all subsystems |
| `button.sc_cmd_ship_master_mode_scm` | Active Ship | `v_master_mode_set_scm` | Switch ship master mode to SCM |
| `button.sc_cmd_ship_master_mode_stealth` | Active Ship | `v_master_mode_set_stealth` | Switch ship master mode to Stealth |
| `button.sc_cmd_pilot_operator_mode_cycle` | Pilot | `v_operator_mode_cycle_forward` | Cycle seat operator mode forward |
| `button.sc_cmd_ship_reset_gmeter` | Active Ship | `v_ifcs_reset_gmeter_max` | Reset peak G-force meter reading |
| `button.sc_cmd_ship_radar_ping` | Active Ship | `v_invoke_ping` | Emit radar scanning ping (holdable) |
| `button.sc_cmd_ship_transform_deploy` | Active Ship | `v_transform_deploy` | Deploy ship hull transformation |
| `button.sc_cmd_ship_transform_retract` | Active Ship | `v_transform_retract` | Retract ship hull transformation |

## Safety Policy

Per Cloud Imperium Games Developer Terms Section 4, controls must only be triggered by deliberate player input. Destructive and combat actions (`self_destruct`, `eject`, `attack`, `fire_weapon`) are blocked.
