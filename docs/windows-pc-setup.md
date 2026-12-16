# Star Citizen 2 MQTT (SC2M) — PC Bridge CLI & Developer Setup

**NOTE:** Standard Windows 11 users should install the pre-built **Star Citizen 2 MQTT** `.msi` app, which bundles Python and the Fluent configuration GUI. See [Installation Guide](INSTALL.md).

Use this guide to run `pc-bridge` from Python source on Windows 11 for development, CLI automation, record/replay testing, or standalone direct-to-MQTT mode.

**WARNING:** Never commit or hardcode real LAN IP addresses, **Bearer Token** values, or **MQTT Broker** passwords. Examples below use `<HA_HOST>`, `<BEARER_TOKEN>`, and `<MQTT_BROKER_HOST>`.

---

## 1. Prerequisites

- **OS:** Windows 11 (x64)
- **Python:** Python 3.12+ installed with the Windows `py` launcher (`py -3.12 --version`)
- **Star Citizen:** LIVE (`4.x`) or PTU (`5.0`) installed via the RSI Launcher
- **Home Assistant App:** **Star Citizen 2 MQTT** installed and running on Home Assistant OS (see [Installation Guide](INSTALL.md)) with `ws_token` configured

---

## 2. Enable Star Citizen Local Telemetry

Star Citizen's local gRPC server listens on `127.0.0.1:2942` only while you are spawned in the game.

### Option A: LIVE `4.x` (Read-Only Telemetry)

Set the `GRPC_CLIENT_SERVER_ENABLED` user environment variable, then **quit and restart both RSI Launcher and Star Citizen**:

```powershell
setx GRPC_CLIENT_SERVER_ENABLED true
```

### Option B: `5.0` PTU (Telemetry + Safe Action Triggering)

Create or edit `USER.cfg` inside your game channel folder (for example `<STAR_CITIZEN_INSTALL_DIR>\PTU\USER.cfg`):

```ini
server.game.telemetry.enabled = 1
server.game.telemetry.trigger.actions.enabled = 1
```

---

## 3. Install `pc-bridge` and Generate Protobuf Stubs

Open PowerShell inside `<REPO_ROOT>\pc-bridge`:

```powershell
cd "<REPO_ROOT>\pc-bridge"

# 1. Create and activate a Python 3.12 virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime dependencies and editable package
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

# 3. Generate protobuf/gRPC stubs from proto/sc_telemetry_v1.proto
.\scripts\generate_proto.ps1
```

**NOTE:** `generate_proto.ps1` invokes `.venv\Scripts\python.exe` automatically when present, avoiding conflicts with global `py -3.12`.

---

## 4. Generate a Bearer Token and Configure Options

You can click **Generate** in the Windows GUI (**Server & gRPC**) or generate a cryptographically random 256-bit URL-safe **Bearer Token** in PowerShell, then paste the exact value into `ws_token` in **Star Citizen 2 MQTT**:

```powershell
$bytes = [byte[]]::new(32)
[System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
$token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$token
```

Configure `pc-bridge` via environment variables or CLI flags:

| Environment Variable | CLI Flag | Default | Description |
| --- | --- | --- | --- |
| `SC_WS_URL` | `--ws-url` | `ws://127.0.0.1:8765/ws` | HA App WebSocket URL (`ws://` or `wss://<HA_HOST>:8765/ws`) |
| `SC_WS_TOKEN` | `--ws-token` | `""` | Shared **Bearer Token** matching the HA App `ws_token` option |
| `SC_WS_CA_CERT` | `--ws-ca-cert` | `None` | Optional PEM CA certificate path for `wss://` TLS verification |
| `SC_TRANSPORT` | `--transport` | `ws` | Output transport mode: `ws`, `mqtt`, or `both` |
| `SC_GRPC_TARGET` | `--grpc-target` | `127.0.0.1:2942` | Local Star Citizen gRPC endpoint |
| `SC_MAX_HZ` | `--max-hz` | `5.0` | Max publish rate (Hz) for high-frequency numeric telemetry |
| `SC_EXPOSE_UEC` | `--expose-uec` / `--no-expose-uec` | `true` | Expose `actor.state.uec_balance` to Home Assistant |
| `SC_STRIP_ENTITY_IDS` | `--strip-entity-ids` / `--no-strip-entity-ids` | `true` | Strip numeric entity ID suffixes from ship and weapon names |
| `SC_DISABLED_SENSORS` | `--disabled-sensors` | `""` | Comma-separated sensor IDs to hide from HA Discovery |
| `SC_DISABLED_CONTROLS` | `--disabled-controls` | `""` | Comma-separated 5.0 control IDs to disable |
| `SC_SCRUB_LAN_IPS` | `--scrub-lan-ips` / `--no-scrub-lan-ips` | `false` | Mask private RFC 1918 and LAN IPs as `<LAN_IP_1>` in live logs |
| — | `--ipc-stdio` | `false` | Run managed stdin/stdout JSON-lines IPC mode (used by the Windows GUI) |

---

## 5. Run the Bridge

### Using the PowerShell Launcher (`Start-PCBridge.ps1`)

```powershell
# Live Star Citizen -> Home Assistant App over TLS WebSocket (or ws:// on trusted LAN)
.\scripts\Start-PCBridge.ps1 `
  -WsUrl "wss://<HA_HOST>:8765/ws" `
  -WsToken "<BEARER_TOKEN>"
```

### Mock Mode (Test Without Launching Star Citizen)

```powershell
.\scripts\Start-PCBridge.ps1 `
  -Mock `
  -MockScenario "5x_cycle" `
  -WsUrl "ws://<HA_HOST>:8765/ws" `
  -WsToken "<BEARER_TOKEN>"
```

Available mock scenarios: `5x_cycle`, `4x_cycle`, `on_foot`, `vitals_alert`, `high_rate`.

### Record and Replay Telemetry Sessions

```powershell
# Record a live session with PII redaction enabled
python -m sc_bridge.cli `
  --ws-url "wss://<HA_HOST>:8765/ws" `
  --ws-token "<BEARER_TOKEN>" `
  --record ".\captures\flight_session.jsonl" `
  --redact-pii

# Replay a recorded session at 2x speed
python -m sc_bridge.cli `
  --replay ".\captures\flight_session.jsonl" `
  --replay-speed 2.0 `
  --ws-url "wss://<HA_HOST>:8765/ws" `
  --ws-token "<BEARER_TOKEN>"
```

### Standalone Direct-to-MQTT Mode (`--transport mqtt|both`)

```powershell
python -m sc_bridge.cli `
  --transport mqtt `
  --mqtt-host "<MQTT_BROKER_HOST>" `
  --mqtt-port 1883 `
  --mqtt-user "<MQTT_USERNAME>" `
  --mqtt-password "<MQTT_PASSWORD>"
```

---

## 6. Reconnect and Safety Behavior

- **Automatic Reconnect:** If Star Citizen closes or restarts, `pc-bridge` reconnects to `127.0.0.1:2942` with exponential backoff (`1s` to `30s` plus jitter).
- **Menu / Loading Spawn Guard:** After `15s` with zero frames on an open gRPC stream, `pc-bridge` emits `game_spawned: false` so ship and pilot entities show `unavailable`.
- **Automatic Log Sanitization:** CLI and IPC logs automatically redact **Bearer Token** values, **MQTT Broker** passwords, Windows usernames, local profile paths, and public IPs (`<PUBLIC_IP_REDACTED>`), while preserving `127.0.0.1:2942`.
- **5.0 Safety Allowlist:** Only the 23 allowlisted actions in [actions_allowlist.json](../shared/contract/actions_allowlist.json) are permitted. Destructive commands (`self_destruct`, `eject`, and weapon fire) are permanently blocked (`REJECTED_BLOCKED` / `REJECTED_NOT_ALLOWLISTED`).
