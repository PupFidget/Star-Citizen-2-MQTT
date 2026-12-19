# Star Citizen 2 MQTT (SC2M) Shared Contract (`v2.0.0`)

Machine-readable contract files shared between `pc-bridge/`, `ha-app/`, and `windows-app/`:

- `sc_telemetry_contract.schema.json` — JSON Schema Draft 2020-12 validating every WebSocket envelope (`hello`, `hello_ack`, `telemetry`, `command`, `command_ack`, `status`, `config_update`, `ping`, `pong`) and all normalized telemetry fields derived from CIG's official `proto/sc/game/telemetry/v1/{types,api}.proto` (`sc-5.0.4`).
- `actions_allowlist.json` — Authoritative Star Citizen 5.0 LIVE safety allowlist (`26` actions: `18` switches + `8` buttons), denylist regex (`self_destruct`, `eject`, `attack`, `fire_weapon`), `hold_ms` bounds (`50..5000`, default `500`), and Home Assistant MQTT Discovery entity bindings. Actions must only be triggered by deliberate player input (CIG Developer Terms Section 4).
- `entity_catalog.json` — Authoritative catalog of all `158` Home Assistant entities (`132` sensors/diagnostics + `26` controls) with categories, telemetry groups, presets, and tooltips.

> **Packaging Parity Rule**: `ha-app/sc_telemetry/app/contract/` holds a synced copy of `sc_telemetry_contract.schema.json`, `actions_allowlist.json`, and `entity_catalog.json`. Parity tests verify exact JSON equality with `shared/contract/`.

---

## 1. WebSocket Transport & Envelope

- **Endpoint**: `ws://<ha-app-host>:<ws_port>/ws` or `wss://<ha-app-host>:<ws_port>/ws` (default port `8765`, optional TLS 1.2+).
- **Authentication**: HTTP Upgrade header `Authorization: Bearer <token>` compared in constant time (`hmac.compare_digest`). Failed upgrades return `401 Unauthorized` (with per-IP backoff returning `429 Too Many Requests`). Star Citizen's **Game Telemetry Passphrase** stays strictly on Windows and is never sent over WebSocket.
- **Frame Limit**: Maximum WebSocket message payload `65536` bytes (`64 KiB`).
- **Envelope**:
  ```json
  {
    "schema_version": "2.0.0",
    "type": "hello | hello_ack | telemetry | command | command_ack | status | config_update | ping | pong",
    "seq": 1,
    "timestamp": "2026-12-19T00:00:00.000000Z",
    "payload": {}
  }
  ```
- **Live Filter Sync**: `entity_filters: { "disabled_sensors": [...], "disabled_controls": [...] }` (validated against `^[a-z0-9_]+$`).
- **Heartbeat**: `ping` / `pong` every `10s`; `30s` dead-peer timeout marks bridge availability `"offline"`.

---

## 2. MQTT Topic Map

| Topic | Retained | QoS | Payload |
|---|---|---|---|
| `starcitizen/telemetry/status` | `true` | `1` | `"online"` / `"offline"` (MQTT client LWT, `keepalive=10s`) |
| `starcitizen/telemetry/bridge/availability` | `true` | `1` | `"online"` / `"offline"` |
| `starcitizen/telemetry/bridge/state` | `true` | `1` | `{ connected, game_connected, patch_mode, connection_state, sdk_version, actions_supported, source_mode, game_spawned, frame_rate_hz, last_frame_ts }` |
| `starcitizen/telemetry/game/state` | `true` | `0` | Normalized `game` frame (state, menu_open, game_mode, optional debug metrics) |
| `starcitizen/telemetry/ship/availability` | `true` | `1` | `"online"` (spawned & `vehicle != null`) / `"offline"` |
| `starcitizen/telemetry/pilot/availability` | `true` | `1` | `"online"` (spawned & `actor != null`) / `"offline"` |
| `starcitizen/telemetry/actions/availability` | `true` | `1` | `"online"` (`game_connected` & `actions_supported`) / `"offline"` |
| `starcitizen/telemetry/ship/state` | `true` | `0` | Normalized `vehicle.state` non-instrument fields (incl. `quantum_travel` and `shields.faces`) |
| `starcitizen/telemetry/ship/instruments` | `false` | `0` | Normalized `vehicle.state.flight.instruments` |
| `starcitizen/telemetry/ship/weapons` | `true` | `0` | Normalized `weapons` + `turret` |
| `starcitizen/telemetry/ship/force_feedback` | `false` | `0` | Normalized `force_feedback` |
| `starcitizen/telemetry/pilot/vitals` | `true` | `0` | Normalized `actor.vitals` + derived `*_pct` + `actor.environment` |
| `starcitizen/telemetry/pilot/state` | `true` | `0` | Normalized `actor.state` (incl. `operator_mode`, `location`, `tracked_contract`, `crime_stat`, optional `player_name`) |
| `starcitizen/telemetry/events` | `false` | `1` | `{ "last_event": str, "events": [...], "timestamp": iso8601 }` |
| `starcitizen/telemetry/command/<action_id>` | `false` | `1` | `"ON"` / `"OFF"` / `"TOGGLE"` / `"PRESS"` / JSON |
| `starcitizen/telemetry/command/ack` | `false` | `1` | `command_ack` JSON |

---

## 3. Canonical Normalization Rules (`sc-5.0.4`)

- **IFCS Switch State:** Uses `Availability.active` (with `enabled` exposed as an attribute).
- **Altitude Sentinel:** Values `>= 1_000_000` m or `>= 3.4e38` normalize to `null` (space / out of range).
- **External Temperature Sentinel:** Values `<= -273.14` °C normalize to `null`.
- **`uec_balance`:** Zero (`0`) normalizes to `null` (proto3 zero sentinel).
- **`player_name`:** Defaults to `null` unless `expose_player_name` is explicitly enabled.
- **Contract Latch:** `ContractDetails` is cached per `ActorContract.revision` and cleared on disconnect or absent actor frame.
- **Command Rejections:** `REJECTED_BLOCKED` (denylist), `REJECTED_NOT_ALLOWLISTED`, `REJECTED_DISABLED_BY_USER`, `ACTIONS_DISABLED`, `GAME_DISCONNECTED`, `RATE_LIMITED`, `HOLD_NOT_ALLOWED`, `UNAUTHENTICATED`.
