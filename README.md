# Star Citizen 2 MQTT (SC2M)

<p>
  <a href="https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT">
    <img src="assets/sc2m-icon.svg" alt="Star Citizen 2 MQTT (SC2M)" width="96" height="96">
  </a>
</p>

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-Telemetry-MQTT)

## Overview and Key Features

**Star Citizen 2 MQTT** (**SC2M**) streams Star Citizen local telemetry to Home Assistant through MQTT Discovery.
It runs as two decoupled components: **Windows Telemetry Bridge** and **Home Assistant App**.

- Collects live flight, ship, shield, power, and pilot telemetry from local gRPC port `127.0.0.1:2942`.
- Publishes 125 entities (`102` sensors and `23` safe controls) under two devices: **Star Citizen Active Ship** and **Star Citizen Pilot**.
- Supports read-only **LIVE 4.x** telemetry and bidirectional **5.0 / 5.1 PTU** ship controls.
- Ships a native Windows 11 GUI, system tray icon, and per-user `.msi` installer (`Star Citizen 2 MQTT`).
- Provides an offline Mock Simulator and JSONL record/replay mode for testing without the game.
- Serves an Ingress status page (**SC2M**) inside Home Assistant.

### Architecture

```text
+---------------------------+     gRPC (127.0.0.1:2942)     +-------------------------------------------+
| Star Citizen Game Client  | ----------------------------> | Windows Telemetry Bridge (GUI + Tray)     |
| LIVE 4.x / 5.0-5.1 PTU    | <---------------------------- | + sc-bridge-worker.exe (Bundled Worker)   |
+---------------------------+   Safe 5.0/5.1 Actions Only   +-------------------------------------------+
                                                                           |
                                                            WebSocket (ws:// or wss://)
                                                              + Bearer Token (port 8765)
                                                                           v
+---------------------------+     MQTT Discovery / LWT      +-------------------------------------------+
| Home Assistant Dashboards | <---------------------------- | Home Assistant App (SC2M / sc_telemetry)  |
| & Entities (HAOS / Pi)    | <===========================> | + Mosquitto MQTT Broker + Ingress (:8099) |
+---------------------------+   Switch / Button Commands    +-------------------------------------------+
```

## Compatibility Matrix

| Component or Mode | Support Status | Notes |
| --- | --- | --- |
| Star Citizen **LIVE 4.x** | Supported (Read-Only) | Uses `GRPC_CLIENT_SERVER_ENABLED=true`. Game sends `Unimplemented` for control actions. |
| Star Citizen **5.0 / 5.1 PTU** | Supported (Two-Way) | Uses `USER.cfg` flags. Exposes 23 allowlisted ship controls (11 switches, 12 buttons). |
| CIG PTU Endpoint Toggle | Handled Safely | CIG can disable the PTU endpoint at any time. Mock Mode works offline. |
| **Windows Telemetry Bridge** OS | Windows 11 (x64) | The `.msi` installer includes .NET 9 and Python. Install zero runtimes manually. |
| **Home Assistant App** Arch | `amd64`, `aarch64` | Tested on Home Assistant OS, including Raspberry Pi 4 and Raspberry Pi 5. |
| Home Assistant MQTT | Required | Uses MQTT Discovery (`homeassistant/<domain>/sc_telemetry/...`) and LWT (`offline`). |

## Requirements and Prerequisites

- **Gaming PC:** Windows 11 (64-bit), Star Citizen installed, and LAN access to Home Assistant.
- **Home Assistant:** Home Assistant OS (or Supervised) with the **Mosquitto broker** add-on running.
- **Home Assistant Integration:** The built-in MQTT integration enabled and connected to your **MQTT Broker**.
- **Network:** TCP port `8765` (or your custom `ws_port`) open from the gaming PC to Home Assistant.

## Security, Privacy, and Anti-Cheat (EAC) Safety

**NOTE:** This software does not touch protected game memory or Anti-Cheat components.

- **Official Local Endpoint Only:** The bridge connects only to Cloud Imperium Games local gRPC server `127.0.0.1:2942`.
- **Zero Forbidden Techniques:** It never reads game memory, injects DLLs, hooks graphics APIs, or simulates keyboard/mouse input.
- **Encrypted Credential Storage:** **Windows Telemetry Bridge** encrypts your **Bearer Token** with Windows DPAPI (`CurrentUser`) and uses stdin IPC.
- **Transport Hardening:** Use optional `wss://` TLS with custom CA verification, constant-time token checks, and `64 KB` WebSocket frame limits.
- **Privacy Controls:** Enable PII scrubbing on JSONL logs/recordings and optionally hide `aUEC` balance or numeric ship IDs.
- **Least-Privilege Container:** **Home Assistant App** runs as non-root user `sc_telemetry` without `host_network` or `privileged` flags.
- **Immutable Safety Lock:** The allowlist permanently blocks `self_destruct`, `eject`, and weapon fire actions in both the bridge and UI.

## Home Assistant App Store

Add this repository to your Home Assistant instance with one click or by URL.

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-Telemetry-MQTT)

Repository URL:

```text
https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT
```

1. Open Home Assistant and select **Settings** > **Apps**.
2. Select **Install app**.
3. Open the top-right three-dot menu and select **Repositories**.
4. Paste `https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT` and click **Add**.

## Quick Start

1. Install **Home Assistant App** (**Star Citizen 2 MQTT**) and configure `ws_token` in Home Assistant. See [Installation Guide](docs/INSTALL.md).
2. Download and run the **Windows Telemetry Bridge** `.msi` installer on Windows 11. See [Installation Guide](docs/INSTALL.md).
3. Enable Star Citizen telemetry and test your WebSocket **Bearer Token** connection. See [Configuration and Setup Guide](docs/SETUP.md).
4. Import a Lovelace dashboard into Home Assistant. See [Configuration and Setup Guide](docs/SETUP.md).

## Documentation Index

| Document or Artifact | Purpose |
| --- | --- |
| [Installation Guide](docs/INSTALL.md) | Install and cleanly remove **Home Assistant App** and **Windows Telemetry Bridge**. |
| [Configuration and Setup Guide](docs/SETUP.md) | Enable game telemetry, connect WebSocket, tune rates, test Mock Mode, and import dashboards. |
| [Material Dashboard](dashboards/sc_telemetry_dashboard.yaml) | Primary Lovelace Sections dashboard using Material cards and `m3r:` / `m3rf:` icons. |
| [Native Dashboard](dashboards/sc_telemetry_dashboard_native.yaml) | Zero-dependency Lovelace Sections dashboard using standard Home Assistant cards and `mdi:` icons. |
| [Installer Build Script](windows-installer/build-installer.ps1) | Developer script to compile protobuf stubs, PyInstaller worker, and the per-user `.msi`. |

## Troubleshooting Summary

- **Stuck waiting on `127.0.0.1:2942`:** Enable telemetry in **Server & gRPC** and restart both RSI Launcher and Star Citizen.
- **`401 Unauthorized` on WebSocket:** Copy the exact **Bearer Token** from **Windows Telemetry Bridge** into `ws_token` in **Home Assistant App**.
- **Slow Raspberry Pi or high Recorder writes:** Keep the publish rate at `5 Hz` or lower and disable unused sensors.
- **Controls show `Unavailable`:** 5.0 / 5.1 control entities stay unavailable during **LIVE 4.x** sessions or while on foot.

## Disclaimer and License

This is an unofficial community project.
It has no affiliation with Cloud Imperium Games or Home Assistant.

Licensed under the MIT License. See [LICENSE](LICENSE).
