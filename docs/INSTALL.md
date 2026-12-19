# Star Citizen 2 MQTT (SC2M) — Installation and Removal Guide

This guide explains how to install and remove **Star Citizen 2 MQTT** (**SC2M**) components.

---

## 1. Install the Home Assistant App

**NOTE:** Install and start the **Mosquitto broker** App in Home Assistant first.

### Add the Repository with One Click

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-2-MQTT)

1. Click the **Add Repository** badge above.
2. Confirm your Home Assistant instance URL when prompted.
3. Click **Add** in the Home Assistant dialog.

### Add the Repository Manually

Copy this repository URL:

```text
https://github.com/PupFidget/Star-Citizen-2-MQTT
```

1. Open Home Assistant in your web browser.
2. Select **Settings** > **Apps**.
3. Select **Install app**.
4. Open the top-right three-dot menu and select **Repositories**.
5. Paste `https://github.com/PupFidget/Star-Citizen-2-MQTT` and click **Add**.

### Install and Start the App

1. Refresh the App Store page if needed.
2. Open **Star Citizen 2 MQTT** under the **Star Citizen 2 MQTT** repository section.
3. Click **Install** and wait for the container image build to finish.
4. Open the **Configuration** tab of **Star Citizen 2 MQTT**.

**WARNING:** Always set a strong 256-bit `ws_token` before exposing port `8765` on your local network.

5. Leave `ws_port` at `8765`, or change it to an available port.
6. Set `ws_token` to the 256-bit **Bearer Token** generated in **Windows Telemetry Bridge**.
7. Set `ws_ssl` to `true` and enter `ws_certfile` and `ws_keyfile` under `/ssl` to enable `wss://` TLS encryption.
8. Click **Save**.
9. Open the **Info** tab and click **Start**.
10. Enable **Show in sidebar** for quick access to **SC2M**.
11. Click **Open Web UI** to confirm that the Ingress status page loads.

---

## 2. Install the Windows 11 App

The `.msi` package installs **Windows Telemetry Bridge** and the bundled worker `sc-bridge-worker.exe` under `%LocalAppData%\Programs\StarCitizenTelemetryBridge\`.
It installs per user and bundles the required .NET 9 and Python runtimes.

1. Open the GitHub Releases page (`https://github.com/PupFidget/Star-Citizen-2-MQTT/releases`).
2. Download `StarCitizenTelemetryBridge-<version>-win-x64.msi` and `SHA256SUMS.txt`.
3. Open Windows PowerShell in your Downloads folder.
4. Run this command to verify the installer checksum:

```powershell
Get-FileHash .\StarCitizenTelemetryBridge-*-win-x64.msi -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

**WARNING:** Stop and delete the `.msi` file if the two SHA-256 hashes do not match.

5. Compare the hash output from `Get-FileHash` with the value in `SHA256SUMS.txt`.
6. Double-click the `.msi` file to launch the installation wizard.

**NOTE:** If Windows SmartScreen displays an unrecognized app prompt for an unsigned build, click **More info** and then click **Run anyway** after confirming the SHA-256 hash.

7. Follow the wizard prompts and accept the default per-user install folder.
8. Keep **Launch Star Citizen 2 MQTT** selected and click **Finish**.
9. Confirm that the **Star Citizen 2 MQTT (SC2M)** window opens and its icon appears in the Windows System Tray.
10. Continue to [Configuration and Setup Guide](SETUP.md).

---

## 3. Uninstall Cleanly

### Remove Windows Telemetry Bridge

1. Right-click the **Star Citizen 2 MQTT (SC2M)** icon in the System Tray and click **Exit**.
2. Open Windows **Settings** > **Apps** > **Installed apps**.
3. Search for `Star Citizen 2 MQTT`.
4. Click the three-dot menu and select **Uninstall**.
5. Confirm removal when prompted.

**NOTE:** Uninstalling keeps `%APPDATA%\StarCitizenTelemetryBridge\` so future upgrades preserve your settings and encrypted secrets.

6. Delete `%APPDATA%\StarCitizenTelemetryBridge\` in File Explorer if you want to remove local settings, tokens, and your saved passphrase.

### Remove Home Assistant App

1. Open Home Assistant and select **Settings** > **Apps** > **Star Citizen 2 MQTT**.
2. Click **Stop**.
3. Click **Uninstall**.
4. Open **Settings** > **Devices & services** > **MQTT** and delete **Star Citizen Active Ship** and **Star Citizen Pilot** if desired.
