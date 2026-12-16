# Star Citizen 2 MQTT (SC2M) — Home Assistant App

Receives Star Citizen telemetry from **Windows Telemetry Bridge** over an authenticated WebSocket (`8765/tcp`).
Publishes Home Assistant MQTT Discovery entities and serves an Ingress status UI (`8099/tcp`).

Repository URL:

```text
https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT
```

## Features

- **Supervisor MQTT Auto-Discovery:** Declares `services: ["mqtt:need"]` to discover **Mosquitto broker** credentials automatically.
- **Two Home Assistant Devices:** Groups `125` entities (`102` sensors and `23` safe controls) under **Star Citizen Active Ship** and **Star Citizen Pilot**.
- **Dynamic Availability:** Marks ship entities `unavailable` when on foot and disables 5.0 / 5.1 controls during **LIVE 4.x** sessions.
- **Safety Allowlist:** Enforces the 5.0 / 5.1 action allowlist and blocks `self_destruct` and `eject`.
- **Ingress Web UI:** Displays connection health, detected patch mode (`4.x` vs `5.x`), live JSON telemetry, and a Mock Simulator toggle.

## Configuration

Set these options under **Settings > Apps > Star Citizen 2 MQTT > Configuration**:

| Option | Description | Default |
| --- | --- | --- |
| `ws_port` | LAN WebSocket port for **Windows Telemetry Bridge** | `8765` |
| `ws_token` | Shared **Bearer Token** (required for LAN connections) | `""` |
| `ws_ssl` | Enable TLS (`wss://`) on the WebSocket endpoint | `false` |
| `ws_certfile` | TLS certificate filename in `/ssl` when `ws_ssl` is `true` | `""` |
| `ws_keyfile` | TLS private key filename in `/ssl` when `ws_ssl` is `true` | `""` |
| `mqtt_host` | Optional manual **MQTT Broker** host override | `""` |
| `mqtt_port` | Optional manual **MQTT Broker** port override | `1883` |
| `mqtt_username` | Optional manual **MQTT Broker** username override | `""` |
| `mqtt_password` | Optional manual **MQTT Broker** password override | `""` |
| `mqtt_ssl` | Enable TLS for manual **MQTT Broker** connections | `false` |
| `log_level` | Log verbosity (`debug`, `info`, `warning`, `error`) | `"info"` |

## Local `/addons` Testing

1. Copy the `sc_telemetry/` folder into `/addons/sc_telemetry/` on your Home Assistant OS host.
2. Open **Settings > Apps > Install app**, click the top-right menu, and select **Check for updates**.
3. Install **Star Citizen 2 MQTT** from the **Local Apps** section.
