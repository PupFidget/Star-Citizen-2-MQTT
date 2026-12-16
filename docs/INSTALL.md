# Star Citizen 2 MQTT (SC2M) — Installation and Removal Guide

This guide explains how to install and remove **Star Citizen 2 MQTT** (**SC2M**) components.

---

## 1. Install the Home Assistant App

**NOTE:** Make sure the **Mosquitto broker** App is installed and running in Home Assistant first.

**NOTE:** Public repositories let Home Assistant Supervisor clone without Git credentials. If Supervisor reports `exit code 128`, verify that the repository is public on GitHub.

### Add the Repository with One Click

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPupFidget%2FStar-Citizen-Telemetry-MQTT)

1. Click the **Add Repository** badge above.
2. Confirm your Home Assistant instance URL when prompted.
3. Click **Add** in the Home Assistant dialog.

### Add the Repository Manually

Copy this exact repository URL:

```text
https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT
```

1. Open Home Assistant in your web browser.
2. Select **Settings** > **Apps**.
3. Select **Install app**.
4. Open the top-right three-dot menu and select **Repositories**.
5. Paste `https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT` and click **Add**.

### Install and Configure the App

1. Refresh the App Store page if needed.
2. Find the **Star Citizen 2 MQTT** repository and open **Star Citizen 2 MQTT**.
3. Click **Install** and wait for the container image build to finish.
4. Open the **Configuration** tab of **Star Citizen 2 MQTT**.

**WARNING:** Never leave `ws_token` empty when your Home Assistant host is reachable on a local network.

5. Enter a strong random secret in `ws_token` (or generate one in **Windows Telemetry Bridge** later).
6. Leave `ws_port` at `8765`, or change it if port `8765` is already in use.
7. Set `ws_ssl` to `true` and set `ws_certfile` and `ws_keyfile` if you want `wss://` TLS encryption.
8. Click **Save**.
9. Open the **Info** tab and click **Start**.
10. Enable **Show in sidebar** if you want quick access to **SC2M**.
11. Click **Open Web UI** to verify that the Ingress status page loads without errors.

---

## 2. Install the Windows 11 App

The `.msi` package installs **Windows Telemetry Bridge** and the bundled worker `sc-bridge-worker.exe`.
It installs per user under `%LocalAppData%\Programs\StarCitizenTelemetryBridge\` and needs no administrator prompt.

1. Open the GitHub Releases page for this project.
2. Download `StarCitizenTelemetryBridge-<version>-win-x64.msi` and `SHA256SUMS.txt`.
3. Open Windows PowerShell in your Downloads folder.
4. Run this command to verify the installer checksum:

```powershell
Get-FileHash .\StarCitizenTelemetryBridge-*-win-x64.msi -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

**WARNING:** Stop and delete the `.msi` file if the two SHA-256 hashes do not match.

5. Compare the hash output from `Get-FileHash` with the hash inside `SHA256SUMS.txt`.
6. Double-click the `.msi` file to launch the installation wizard.

**NOTE:** Windows SmartScreen can show an unrecognized app warning if the `.msi` is unsigned. Click **More info** and then click **Run anyway** after verifying the SHA-256 hash.

7. Follow the wizard steps and accept the default per-user install folder.
8. Keep **Launch Star Citizen 2 MQTT** selected on the final screen and click **Finish**.
9. Verify that the **Star Citizen 2 MQTT (SC2M)** window opens and its icon appears in the Windows System Tray.

---

## 3. Uninstall Cleanly

### Remove Windows Telemetry Bridge

1. Right-click the **Star Citizen 2 MQTT (SC2M)** icon in the System Tray and click **Exit**.
2. Open Windows **Settings** > **Apps** > **Installed apps**.
3. Search for `Star Citizen 2 MQTT`.
4. Click the three-dot menu and select **Uninstall**.
5. Confirm removal when prompted.

**NOTE:** The uninstaller preserves your saved configuration folder and game flags so upgrades keep your **Bearer Token**.

6. Delete `%APPDATA%\StarCitizenTelemetryBridge\` in File Explorer if you want to erase local settings and tokens.
7. Remove `GRPC_CLIENT_SERVER_ENABLED` under Windows User Environment Variables if you want to disable game telemetry.

### Remove Home Assistant App

1. Open Home Assistant and go to **Settings** > **Apps** > **Star Citizen 2 MQTT**.
2. Click **Stop**.
3. Click **Uninstall**.
4. Open **Settings** > **Devices & services** > **MQTT** and delete **Star Citizen Active Ship** and **Star Citizen Pilot** if desired.

---

## 4. Create a My Link and Badge

Use the Home Assistant My link creator (`https://my.home-assistant.io/create-link/`) to build redirect links and Markdown badges.

**NOTE:** My Home Assistant uses `supervisor_add_addon_repository` as the technical link name for app repositories.

1. Open `https://my.home-assistant.io/create-link/` in your web browser.
2. Select **Supervisor: Add app repository** (`supervisor_add_addon_repository`).
3. Enter `https://github.com/PupFidget/Star-Citizen-Telemetry-MQTT` in the repository URL field.
4. Copy the generated redirect URL (`https://my.home-assistant.io/redirect/<name>/`).
5. Copy the generated Markdown badge snippet using `https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg`.
6. Paste the Markdown badge into your repository `README.md` or community post.

**NOTE:** Supervisor generates a repository ID from the first 8 characters of the lowercase URL SHA-1 hash. Use that ID with `supervisor_app` links (`https://my.home-assistant.io/redirect/supervisor_app/?app=<repo_id>_sc_telemetry`) and keep the repository URL stable.
