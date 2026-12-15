# Star Citizen Telemetry — Home Assistant App

Receives normalized Star Citizen telemetry from the Windows PC telemetry bridge over a bearer-token-authenticated WebSocket (`8765/tcp`), publishes Home Assistant MQTT Discovery entities under two devices (**Star Citizen Active Ship** and **Star Citizen Pilot**), manages availability and 5.0/5.1 safe action commands, and serves a Home Assistant Ingress status UI (`8099/tcp`).

## Features

- **Supervisor MQTT Auto-Discovery**: Declares `services: ["mqtt:need"]` and automatically discovers Mosquitto credentials via `bashio::services mqtt`, with optional manual MQTT overrides in App configuration.
- **Two Home Assistant Devices**: Groups ship vitals, instruments, annunciators, flight/power/weapon states, and 5.0/5.1 controls under **Star Citizen Active Ship**, and pilot vitals, environment, locomotion, events, and bridge diagnostics under **Star Citizen Pilot**.
- **Dynamic Availability**: Marks ship entities `unavailable` when on foot or disconnected, and marks 5.0/5.1 command entities `unavailable` during LIVE 4.x read-only sessions.
- **Safety Allowlist**: Enforces the shared 5.0/5.1 action allowlist and blocks destructive actions (`self_destruct`, `eject`).
- **Ingress Web UI & Mock Simulator**: Inspect connection status, detected patch mode (`4.x` vs `5.x`), and live telemetry directly from the Home Assistant sidebar, with a one-click Mock Simulator toggle for testing without a running game client.

## Configuration

Configure the App in **Settings → Apps → Star Citizen Telemetry → Configuration**:

| Option | Description | Default |
|---|---|---|
| `ws_port` | LAN WebSocket port for the PC bridge | `8765` |
| `ws_token` | Shared Bearer token required from the PC bridge (recommended) | `""` |
| `mqtt_host` | Optional manual MQTT broker host override | `""` |
| `mqtt_port` | Optional manual MQTT broker port override | `1883` |
| `mqtt_username` | Optional manual MQTT username override | `""` |
| `mqtt_password` | Optional manual MQTT password override | `""` |
| `mqtt_ssl` | Enable TLS for manual MQTT connection | `false` |
| `log_level` | Application log verbosity (`debug`, `info`, `warning`, `error`) | `"info"` |

## Local `/addons` Development

Copy the `sc_telemetry/` folder into `/addons/sc_telemetry/` on your Home Assistant OS host (for example via the Samba Share App), then reload the App Store and install **Star Citizen Telemetry** from **Local Apps**.
