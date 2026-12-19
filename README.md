# Star Citizen 2 MQTT (SC2M)

<p>
  <a>
    <img src="assets/sc2m-logo.svg" alt="Star Citizen 2 MQTT (SC2M)" width="360">
  </a>
</p>

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-2-MQTT)

**Star Citizen 2 MQTT** (**SC2M**) streams Star Citizen 5.0 LIVE telemetry to Home Assistant through MQTT Discovery.
It runs as two components: **Windows Telemetry Bridge** and **Home Assistant App**.
SC2M uses the official Cloud Imperium Games Telemetry SDK (`sc-5.0.4`, schema `sc.game.telemetry.v1`).

## Quick Start

1. Add this repository to Home Assistant and install **Star Citizen 2 MQTT**. See [Installation Guide](docs/INSTALL.md).
2. Generate a 256-bit **Bearer Token** and save it in the **Home Assistant App** `ws_token` option.
3. Download and install the **Windows Telemetry Bridge** `.msi` on Windows 11.
4. Start Star Citizen 5.0 LIVE and open **Options** > **Comms, FOIP, VR & Head Tracking**.
5. Set **Game Telemetry** to **Yes** and copy the **Game Telemetry Passphrase**.
6. Open **Windows Telemetry Bridge** and select **Server & gRPC**.
7. Paste the **Game Telemetry Passphrase** into the passphrase field for `127.0.0.1:2942`.
8. Enter your Home Assistant host, port, and **Bearer Token**.
9. Click **Save & Apply** and then click **Start**.
10. Import a Lovelace dashboard from `dashboards/`. See [Configuration and Setup Guide](docs/SETUP.md).

## Table of Contents

- [Quick Start](#quick-start)
- [Overview and Key Features](#overview-and-key-features)
  - [Architecture](#architecture)
- [Notable Supported Sensors and Controls](#notable-supported-sensors-and-controls)
- [Compatibility Matrix](#compatibility-matrix)
- [Requirements and Prerequisites](#requirements-and-prerequisites)
- [Security and Privacy](#security-and-privacy)
- [Home Assistant App Store](#home-assistant-app-store)
- [Documentation Index](#documentation-index)
- [Troubleshooting Summary](#troubleshooting-summary)
- [Legal and License](#legal-and-license)
- [AI-Assisted Development](#ai-assisted-development)

## Overview and Key Features

- Connects to the official Star Citizen 5.0 LIVE gRPC server at `127.0.0.1:2942` with **Game Telemetry Passphrase** authentication.
- Publishes `158` Home Assistant entities (`132` sensors and `26` controls) under **Star Citizen Active Ship** and **Star Citizen Pilot**.
- Streams flight instruments, shield faces, quantum travel state, pilot vitals, location hierarchy, tracked contracts, and optional game debug stats.
- Forwards `26` allowlisted ship and pilot controls triggered by deliberate player input.
- Packages a Windows 11 Fluent GUI, system tray icon, and per-user `.msi` installer.
- Includes a Mock Simulator and JSONL record/replay mode for testing at any time.
- Serves the **SC2M** Ingress status page inside Home Assistant.

### Architecture

<p>
  <a>
    <img src="assets/architecture-flowchart.png" alt="Star Citizen 2 MQTT (SC2M) Architecture Flowchart">
  </a>
</p>

The system runs across two devices on your local network: your Windows PC and your Home Assistant host.

1. **Windows PC (Game to Bridge):** Star Citizen 5.0 LIVE streams authenticated gRPC telemetry on `127.0.0.1:2942` to **Windows Telemetry Bridge** (GUI, system tray, and bundled worker).
2. **LAN Link (Bridge to Home Assistant):** **Windows Telemetry Bridge** sends normalized telemetry to **Home Assistant App** (**SC2M**) over WebSocket (`ws://` or `wss://`) on port `8765`, authenticated with a **Bearer Token**.
3. **Home Assistant (App to Dashboards):** **Home Assistant App** (**SC2M**) publishes MQTT Discovery entities and Last Will and Testament (LWT) availability through the **MQTT Broker** to dashboards, and serves the Ingress UI on port `8099`.
4. **Return Path (Ship Controls):** Switch and button commands from deliberate player input travel from Home Assistant back through **Home Assistant App** and **Windows Telemetry Bridge** to Star Citizen.

## Notable Supported Sensors and Controls

- **Flight and Ship State:** Ship model, manufacturer, speed, altitude, heading, G-force, Master Mode, landing gear, VTOL, doors, and door locks.
- **Fuel, Shields, and Quantum Travel:** Hydrogen fuel, quantum fuel, hull health, overall and 4-face shields, boost output, spool ratio, calibration ratio, destination, and ETA.
- **IFCS, Weapons, and Diagnostics:** Coupled mode, cruise, speed limiter, weapon presets, countermeasures, game state, FPS, VRAM, ping, server FPS, and shard name.
- **Pilot Vitals, Location, and Contracts:** Health, oxygen, hunger, thirst, heart rate, temperature, gravity, star system, jurisdiction, armistice zone, CrimeStat, and tracked contract details.
- **Ship and Pilot Controls:** `26` allowlisted controls (`18` switches and `8` buttons) for lights, gear, VTOL, IFCS modes, power subsystems, doors, locks, Master Modes, operator mode, peak G-meter reset, radar ping, and hull transformation.

[View all 158 supported sensors and controls](docs/SUPPORTED_FEATURES.md)

## Compatibility Matrix

| Component | Target | Details |
| --- | --- | --- |
| Star Citizen | **5.0 LIVE** | Official CIG Telemetry SDK `sc-5.0.4` (`sc.game.telemetry.v1`). |
| Game Authentication | Required | Uses the in-game **Game Telemetry Passphrase** via `Bearer` metadata. |
| Controls | Two-Way (`26` actions) | Active when **Game Telemetry Actions** is enabled in Star Citizen. |
| **Windows Telemetry Bridge** | Windows 11 (x64) | The `.msi` installer bundles .NET 9 and the worker executable. |
| **Home Assistant App** | `amd64`, `aarch64` | Runs on Home Assistant OS and Supervised installations. |
| Home Assistant MQTT | Required | Uses MQTT Discovery (`homeassistant/<domain>/sc_telemetry/...`) and LWT (`offline`). |

## Requirements and Prerequisites

- **Gaming PC:** Windows 11 (64-bit), Star Citizen 5.0 LIVE, and LAN access to Home Assistant.
- **Home Assistant:** Home Assistant OS (or Supervised) with the **Mosquitto broker** App running.
- **Home Assistant Integration:** Built-in **MQTT** integration connected to your **MQTT Broker**.
- **Network:** TCP port `8765` (or your configured `ws_port`) reachable from the gaming PC to Home Assistant.

## Security and Privacy

- **Official Local API:** Connects directly to CIG's official local gRPC endpoint at `127.0.0.1:2942`.
- **Encrypted Local Secrets:** Encrypts the **Bearer Token**, **MQTT Broker** password, and **Game Telemetry Passphrase** with Windows DPAPI (`CurrentUser`).
- **Local Passphrase Scope:** Keeps the **Game Telemetry Passphrase** strictly on your Windows PC and sends it to the worker over private standard input.
- **Transport Hardening:** Supports `wss://` TLS 1.2+ with custom CA verification, constant-time token checks, auth rate limiting, and `64 KB` WebSocket frame caps.
- **Log Sanitization:** Automatically redacts tokens, passwords, passphrases, Windows usernames, and public IP addresses (`<PUBLIC_IP_REDACTED>`), with optional live LAN IP masking.
- **Privacy Defaults:** Keeps your Star Citizen player handle hidden by default (`ExposePlayerName = false`), strips numeric entity IDs from ship and weapon names, and supports PII redaction for JSONL recordings.
- **Least-Privilege Container:** Runs **Home Assistant App** as non-root user `sc_telemetry`.
- **Player Control Compliance:** Applies a `26`-action allowlist with rate limiting for deliberate player input per Cloud Imperium Games Developer Terms Section 4.

## Home Assistant App Store

Add this repository to Home Assistant with one click or by URL.

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-2-MQTT)

Repository URL:

```text
https://github.com/PupFidget/Star-Citizen-2-MQTT
```

1. Open Home Assistant and select **Settings** > **Apps**.
2. Select **Install app**.
3. Open the top-right three-dot menu and select **Repositories**.
4. Paste `https://github.com/PupFidget/Star-Citizen-2-MQTT` and click **Add**.

## Documentation Index

| Document or File | Purpose |
| --- | --- |
| [Installation Guide](docs/INSTALL.md) | Install and remove **Home Assistant App** and **Windows Telemetry Bridge**. |
| [Configuration and Setup Guide](docs/SETUP.md) | Enable telemetry, paste the passphrase, connect WebSocket, tune rates, and import dashboards. |
| [Supported Features](docs/SUPPORTED_FEATURES.md) | Complete table of all `158` sensors, diagnostics, and controls. |
| [HA App Documentation](ha-app/sc_telemetry/DOCS.md) | App options, YAML examples, MQTT setup, troubleshooting, and license details. |
| [Changelog](CHANGELOG.md) | Release history and migration notes. |
| [HAOS Deployment Guide](docs/haos-pi5-deployment.md) | Local `/addons` deployment, Ingress checks, and dashboard import on HAOS. |
| [PC Bridge CLI Guide](docs/windows-pc-setup.md) | Run `pc-bridge` from Python source, generate proto stubs, and use record/replay or direct MQTT. |
| [Shared Contract Specification](shared/contract/README.md) | WebSocket envelope schema (`2.0.0`), MQTT topics, availability lifecycle, and allowlist rules. |
| [Material Dashboard](dashboards/sc_telemetry_dashboard.yaml) | Lovelace Sections dashboard using Material cards and `m3r:` / `m3rf:` icons. |
| [Native Dashboard](dashboards/sc_telemetry_dashboard_native.yaml) | Lovelace Sections dashboard using standard Home Assistant cards and `mdi:` icons. |
| [Installer Build Script](windows-installer/build-installer.ps1) | Script to generate proto stubs, build the worker, and package the per-user `.msi`. |

## Troubleshooting Summary

- **Waiting on `127.0.0.1:2942`:** Confirm Star Citizen 5.0 LIVE is running and **Game Telemetry** is set to **Yes**.
- **Authentication Failed:** Copy the current **Game Telemetry Passphrase** from **Options** > **Comms, FOIP, VR & Head Tracking**, paste it in **Server & gRPC**, and click **Save & Apply**.
- **`401 Unauthorized` on WebSocket:** Match the exact **Bearer Token** in **Windows Telemetry Bridge** and the **Home Assistant App** `ws_token` option.
- **High Home Assistant Recorder load:** Set the numeric publish rate to `5 Hz` or lower and disable unused sensors.
- **Controls show `Unavailable`:** Enable **Game Telemetry Actions** in Star Citizen and sit in an active ship seat.

## Legal and License

This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.

- **SC2M Code:** Licensed under the MIT License. See [LICENSE](LICENSE).
- **Official CIG SDK (`sc-5.0.4`):** Unmodified `.proto` schemas under `proto/sc/game/telemetry/v1/` are governed by the Star Citizen Developer Terms and Licence. See [LICENSES/LicenseRef-StarCitizen-Developer-Terms.txt](LICENSES/LicenseRef-StarCitizen-Developer-Terms.txt), [NOTICE](NOTICE), and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## AI-Assisted Development

Star Citizen 2 MQTT (SC2M) was developed with the assistance of large language models (LLMs) to help write, refactor, and document the Windows Bridge, Home Assistant App, and installer.

- **Human-in-the-loop:** Architecture decisions, security boundaries, and live testing against Star Citizen and Home Assistant are handled manually.
- **No AI at runtime:** The installed software runs completely locally with zero AI services, cloud telemetry, or external API calls.
- **Contributions welcome:** If you spot a bug, edge case, or cleaner way to implement something, feel free to open an issue or pull request.
