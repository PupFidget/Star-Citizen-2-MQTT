# Star Citizen 2 MQTT (SC2M) — Documentation

This **Home Assistant App** receives telemetry from **Windows Telemetry Bridge** over WebSocket.
It publishes `125` MQTT Discovery entities under two Home Assistant devices: **Star Citizen Active Ship** and **Star Citizen Pilot**.

## Prerequisites

- Install and start the **Mosquitto broker** App in Home Assistant.
- Enable the built-in **MQTT** integration in **Settings > Devices & services**.
- Install **Windows Telemetry Bridge** (per-user `.msi` from GitHub Releases) on your Windows 11 gaming PC.

## Installation

1. Open **Settings > Apps > Install app** in Home Assistant.
2. Open the top-right three-dot menu and select **Repositories**.
3. Enter `https://github.com/PupFidget/Star-Citizen-2-MQTT` and click **Add**.
4. Open **Star Citizen 2 MQTT** in the App Store and click **Install**.

## Configuration Options

Configure options on the **Configuration** tab before you start the App.

**WARNING:** Never leave `ws_token` empty when Home Assistant is reachable on a local network.

| Option | Purpose | Default |
| --- | --- | --- |
| `ws_port` | WebSocket port that listens for **Windows Telemetry Bridge** | `8765` |
| `ws_token` | Shared **Bearer Token** matching **Windows Telemetry Bridge** | `""` |
| `ws_ssl` | Enable TLS (`wss://`) on the WebSocket server | `false` |
| `ws_certfile` | Certificate filename inside `/ssl` when `ws_ssl` is `true` | `""` |
| `ws_keyfile` | Private key filename inside `/ssl` when `ws_ssl` is `true` | `""` |
| `mqtt_host` | Optional manual **MQTT Broker** host override | `""` |
| `mqtt_port` | Optional manual **MQTT Broker** port override | `1883` |
| `mqtt_username` | Optional manual **MQTT Broker** username override | `""` |
| `mqtt_password` | Optional manual **MQTT Broker** password override | `""` |
| `mqtt_ssl` | Enable TLS for manual **MQTT Broker** connections | `false` |
| `log_level` | Log verbosity (`debug`, `info`, `warning`, or `error`) | `"info"` |

**NOTE:** Leave `mqtt_host` empty on Home Assistant OS to auto-discover **Mosquitto broker** credentials.

## Connect Windows Telemetry Bridge

1. In **Windows Telemetry Bridge** (**Server & gRPC**), click **Generate** and **Copy** to create a 256-bit **Bearer Token**.
2. Paste that exact secret into `ws_token` and click **Save**.
3. Open the **Info** tab and click **Start**.
4. Return to **Windows Telemetry Bridge**, click **Test Connection**, and click **Save & Apply**.

## Use the Ingress Status UI

1. Enable **Show in sidebar** on the **Info** tab, or click **SC2M** / **Open Web UI**.
2. Inspect WebSocket connectivity, detected Star Citizen patch mode (`4.x` or `5.x`), and live normalized JSON.
3. Toggle the built-in **Mock Simulator** if you want test telemetry without Star Citizen running.

## Troubleshooting

- **`401 Unauthorized` in logs:** Verify that `ws_token` matches the **Bearer Token** in **Windows Telemetry Bridge**.
- **Entities show `Unavailable`:** Check that the **Mosquitto broker** App is running and the bridge is connected.
- **Controls stay `Unavailable`:** Safe 5.0 / 5.1 ship controls require a `5.x` session while seated in a ship.

For full Windows setup and Lovelace dashboards, see `https://github.com/PupFidget/Star-Citizen-2-MQTT`.
