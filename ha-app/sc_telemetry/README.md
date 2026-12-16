# Star Citizen 2 MQTT (SC2M)

<p>
  <a href="https://github.com/PupFidget/Star-Citizen-2-MQTT">
    <img src="https://raw.githubusercontent.com/PupFidget/Star-Citizen-2-MQTT/main/assets/sc2m-logo.svg" alt="Star Citizen 2 MQTT (SC2M)" width="360">
  </a>
</p>

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-2-MQTT)

## Table of Contents

- [Overview and Key Features](#overview-and-key-features)
  - [Architecture](#architecture)
- [Notable Supported Sensors and Controls](#notable-supported-sensors-and-controls)
- [Compatibility Matrix](#compatibility-matrix)
- [Requirements and Prerequisites](#requirements-and-prerequisites)
- [Security, Privacy, and Anti-Cheat (EAC) Safety](#security-privacy-and-anti-cheat-eac-safety)
- [Home Assistant App Store](#home-assistant-app-store)
- [Quick Start](#quick-start)
- [Documentation Index](#documentation-index)
- [Troubleshooting Summary](#troubleshooting-summary)
- [Acknowledgements](#acknowledgements)
- [Disclaimer and License](#disclaimer-and-license)
- [AI-Assisted Development](#ai-assisted-development)

## Overview and Key Features

**Star Citizen 2 MQTT** (**SC2M**) streams Star Citizen local telemetry to Home Assistant through MQTT Discovery.
It runs as two decoupled components: **Windows Telemetry Bridge** and **Home Assistant App**.

- Collects live flight, ship, shield, power, and pilot telemetry from local gRPC port `127.0.0.1:2942`.
- Publishes 125 entities (`102` sensors and `23` safe controls) under two devices: **Star Citizen Active Ship** and **Star Citizen Pilot**.
- Supports read-only **LIVE 4.x** telemetry and bidirectional **5.0 PTU** ship controls.
- Ships a native Windows 11 GUI, system tray icon, and per-user `.msi` installer (`Star Citizen 2 MQTT`).
- Provides an offline Mock Simulator and JSONL record/replay mode for testing without the game.
- Serves an Ingress status page (**SC2M**) inside Home Assistant.

### Architecture

![Star Citizen 2 MQTT (SC2M) Architecture Flowchart](https://raw.githubusercontent.com/PupFidget/Star-Citizen-2-MQTT/main/assets/architecture-flowchart.png)

The system runs across two devices on your local network: your Windows PC and your Home Assistant (HAOS) host.

1. **Windows PC (Game to Bridge):** The Star Citizen game client (LIVE 4.x or 5.0 PTU) streams local telemetry over gRPC (`127.0.0.1:2942`) to **Windows Telemetry Bridge** (GUI, System Tray, and bundled worker).
2. **LAN Link (Bridge to Home Assistant):** **Windows Telemetry Bridge** sends normalized telemetry to **Home Assistant App** (**SC2M**) over WebSocket (`ws://` or `wss://`) on port `8765`, authenticated with a **Bearer Token**.
3. **Home Assistant (App to Dashboards):** **Home Assistant App** (**SC2M**) publishes MQTT Discovery entities and Last Will and Testament (LWT) availability through the **Mosquitto MQTT Broker** to Home Assistant dashboards and entities, and serves an Ingress status UI on port `8099`.
4. **Return Path (5.0 Controls):** Switch and button commands from Home Assistant dashboards travel back through **Home Assistant App** and **Windows Telemetry Bridge**, which forwards only allowlisted safe 5.0 actions to the Star Citizen game client.

## Notable Supported Sensors and Controls

- **Flight & Ship State:** Ship model/manufacturer, speed, altitude, heading, G-force, Master Mode, landing gear, VTOL, and exterior doors/locks.
- **Fuel, Shields & Power:** Hydrogen and quantum fuel, boost output/reserves, hull health, shield faces, subsystem power status, and cockpit annunciator warnings.
- **IFCS, Weapons & Countermeasures:** Coupled mode, cruise, speed limiter, weapon preset/ready status, decoy/noise countermeasures, and optional force-feedback sensors.
- **Pilot Vitals & Environment:** Health, oxygen, hunger, thirst, heart rate, body/external temperature, local gravity, ambient radiation, locomotion state, and optional aUEC balance.
- **5.0 PTU Safe Controls:** 23 allowlisted ship and pilot controls (lights, landing gear, VTOL, doors, locks, shields, engines, weapons, power toggle, radar ping, landing request, and exit seat).

[View all 125 supported sensors and controls](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/SUPPORTED_FEATURES.md)

## Compatibility Matrix

| Component or Mode | Support Status | Notes |
| --- | --- | --- |
| Star Citizen **LIVE 4.x** | Supported (Read-Only) | Uses `GRPC_CLIENT_SERVER_ENABLED=true`. Game sends `Unimplemented` for control actions. |
| Star Citizen **5.0 PTU** | Supported (Two-Way) | Uses `USER.cfg` flags. Exposes 23 allowlisted ship controls (11 switches, 12 buttons). |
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
- **Built-In Token Generator & Encryption:** Generate 256-bit cryptographically random **Bearer Token** secrets in the GUI; stored encrypted with Windows DPAPI (`CurrentUser`) and passed over stdin IPC.
- **Transport Hardening:** Use optional `wss://` TLS 1.2+ with custom CA verification, constant-time token checks, failed-auth rate limiting, and `64 KB` WebSocket frame limits.
- **Privacy Controls:** Enable PII scrubbing on JSONL recordings and optionally hide `aUEC` balance or numeric ship IDs.
- **Automatic Log Sanitization:** Bridge and App logs automatically redact **Bearer Token** secrets, **MQTT Broker** passwords, Windows usernames, and public IPs (`<PUBLIC_IP_REDACTED>`).
- **Tiered LAN IP Protection:** Loopback `127.0.0.1:2942` stays visible, live logs can mask private LAN IPs, and **Copy Diagnostics** always masks them as `<LAN_IP_1>`.
- **Least-Privilege Container:** **Home Assistant App** runs as non-root user `sc_telemetry` without `host_network` or `privileged` flags.
- **Immutable Safety Lock:** The allowlist permanently blocks `self_destruct`, `eject`, and weapon fire actions in both the bridge and UI.

## Home Assistant App Store

Add this repository to your Home Assistant instance with one click or by URL.

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-2-MQTT)

Repository URL:

```text
https://github.com/PupFidget/Star-Citizen-2-MQTT
```

1. Open Home Assistant and select **Settings** > **Apps**.
2. Select **Install app**.
3. Open the top-right three-dot menu and select **Repositories**.
4. Paste `https://github.com/PupFidget/Star-Citizen-2-MQTT` and click **Add**.

## Quick Start

1. Install **Home Assistant App** (**Star Citizen 2 MQTT**) and configure `ws_token` in Home Assistant. See [Installation Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/INSTALL.md).
2. Download and run the **Windows Telemetry Bridge** `.msi` installer on Windows 11. See [Installation Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/INSTALL.md).
3. Enable Star Citizen telemetry and test your WebSocket **Bearer Token** connection. See [Configuration and Setup Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/SETUP.md).
4. Import a Lovelace dashboard into Home Assistant. See [Configuration and Setup Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/SETUP.md).

## Documentation Index

| Document or Artifact | Purpose |
| --- | --- |
| [Installation Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/INSTALL.md) | Install and cleanly remove **Home Assistant App** and **Windows Telemetry Bridge**. |
| [Configuration and Setup Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/SETUP.md) | Enable game telemetry, connect WebSocket, tune rates, test Mock Mode, and import dashboards. |
| [Supported Features](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/SUPPORTED_FEATURES.md) | Complete table of all `125` Home Assistant sensors, diagnostic entities, and safe `5.0` controls. |
| [HA App Documentation](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/ha-app/sc_telemetry/DOCS.md) | App options, YAML configuration examples, external prerequisites, limitations, and bug reporting. |
| [Changelog](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/CHANGELOG.md) | Version history and release notes in Keep a Changelog `1.1.0` format. |
| [HAOS Raspberry Pi 5 Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/haos-pi5-deployment.md) | Local `/addons` Samba deployment, Ingress verification, and dashboard import on HAOS. |
| [PC Bridge CLI & Developer Guide](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/docs/windows-pc-setup.md) | Run `pc-bridge` from source, generate protobuf stubs, and use record/replay or direct MQTT. |
| [Shared Contract Specification](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/shared/contract/README.md) | WebSocket envelope schema, MQTT topic map, availability lifecycle, and 5.0 allowlist rules. |
| [Material Dashboard](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/dashboards/sc_telemetry_dashboard.yaml) | Primary Lovelace Sections dashboard using Material cards and `m3r:` / `m3rf:` icons. |
| [Native Dashboard](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/dashboards/sc_telemetry_dashboard_native.yaml) | Zero-dependency Lovelace Sections dashboard using standard Home Assistant cards and `mdi:` icons. |
| [Installer Build Script](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/windows-installer/build-installer.ps1) | Developer script to compile protobuf stubs, PyInstaller worker, and the per-user `.msi`. |

## Troubleshooting Summary

- **Stuck waiting on `127.0.0.1:2942`:** Enable telemetry in **Server & gRPC** and restart both RSI Launcher and Star Citizen.
- **`401 Unauthorized` on WebSocket:** Copy the exact **Bearer Token** from **Windows Telemetry Bridge** into `ws_token` in **Home Assistant App**.
- **Slow Raspberry Pi or high Recorder writes:** Keep the publish rate at `5 Hz` or lower and disable unused sensors.
- **Controls show `Unavailable`:** 5.0 control entities stay unavailable during **LIVE 4.x** sessions or while on foot.

## Acknowledgements

Thank you to the community contributors whose open documentation and reference projects helped make **Star Citizen 2 MQTT (SC2M)** possible:

- **[SpartanWolf723/sc-telemetry-api](https://github.com/SpartanWolf723/sc-telemetry-api)** — Star Citizen Local Telemetry API protocol documentation and schema reference.
- **[citizenspooner/SpoonerSystems-Beta](https://github.com/citizenspooner/SpoonerSystems-Beta/)** — Community Star Citizen telemetry consumer reference and inspiration.

## Disclaimer and License

This is an unofficial community project.
It has no affiliation with Cloud Imperium Games or Home Assistant.

Licensed under the MIT License. See [LICENSE](https://github.com/PupFidget/Star-Citizen-2-MQTT/blob/main/LICENSE).

## AI-Assisted Development

Star Citizen 2 MQTT (SC2M) was developed with the assistance of large language models (LLMs) to help write, refactor, and document the Windows Bridge, Home Assistant App, and installer.

- **Human-in-the-loop:** Architecture decisions, security boundaries, and live testing against Star Citizen and Home Assistant are handled manually.
- **No AI at runtime:** The installed software runs completely locally with zero AI services, cloud telemetry, or external API calls.
- **Contributions welcome:** If you spot a bug, edge case, or cleaner way to implement something, feel free to open an issue or pull request.
