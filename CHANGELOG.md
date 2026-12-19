# Changelog

## [2.0.3] - 2026-12-19

### Changed

- Redesigned the Home Assistant Ingress Web UI using Material 3 Expressive patterns: adaptive two-pane layout, borderless tonal surface hierarchy, state-driven Hero Status card with integrated Test Simulator controls, segmented System Connections list, thick linear progress indicators with stop-dots, and a dedicated Overview / Inspector view switcher.

## [2.0.2] - 2026-12-19

### Fixed

- Added version query strings (`?v=<app_version>`) to Ingress `./static/styles.css` and `./static/app.js` references and set `Cache-Control: no-cache, must-revalidate` on `/static/` responses so browsers do not pair old cached CSS with updated HTML/JS after an app upgrade.
- Added explicit intrinsic `width` and `height` attributes to all inline `<svg>` icons in the Ingress Web UI so icons remain properly sized under any load or cache condition.

## [2.0.1] - 2026-12-19

### Changed

- Redesigned the Home Assistant Ingress Web UI (`ha-app/sc_telemetry/app/static/`) using Material 3 Expressive and Home Assistant UI guidelines with automatic light/dark host theme sync, neutral surface elevation, tonal connection tile cards, linear progress meters for ship and pilot status, shape-morph simulator controls, keyboard-accessible segmented tabs, and forced-colors support.
- Rewrote Ingress Web UI labels, status messages, and empty states in clear, concise, active language.

## [2.0.0] - 2026-12-19

### Breaking Changes

- Migrated SC2M exclusively to **Star Citizen 5.0 LIVE** using Cloud Imperium Games' official Telemetry SDK (**`sc-5.0.4`**, schema `sc.game.telemetry.v1` in `proto/sc/game/telemetry/v1/{types,api}.proto`).
- Removed Star Citizen `4.x` protocol support, `GRPC_CLIENT_SERVER_ENABLED` environment-variable management (`LiveEnvVarService.cs`), `4x_cycle` mock scenario, and legacy `proto/sc_telemetry_v1.proto`.
- Added mandatory **Game Telemetry Passphrase** authentication (`authorization: Bearer <passphrase>` metadata) required by Star Citizen 5.0 LIVE on `127.0.0.1:2942`.
- Upgraded shared contract schema to `2.0.0` (`shared/contract/sc_telemetry_contract.schema.json`) and replaced `sensor.sc_bridge_patch_mode` with `sensor.sc_bridge_connection_state` and `sensor.sc_bridge_sdk_version`.
- Replaced legacy community action IDs with `26` official verified non-combat, non-destructive Star Citizen 5.0 LIVE actions (`18` switches and `8` buttons) and renamed control category ID from `controls_5x` to `ship_controls`.
- Renamed `ACTIONS_UNAVAILABLE` / `UNSUPPORTED_PATCH_MODE` rejections to `ACTIONS_DISABLED`, and renamed the default mock scenario to `flight_cycle` (keeping `5x_cycle` alias where applicable).

### Added

- DPAPI-encrypted **Game Telemetry Passphrase** input on the Windows **Server & gRPC** page with reveal toggle, resilient Paste button, ASCII/128-byte validation, and inline instructions for **Options → Comms, FOIP, VR & Head Tracking**.
- Smart `UNAUTHENTICATED` handling (pauses retries until passphrase is updated), `RESOURCE_EXHAUSTED` auth rate-limit backoff, and jittered `UNAVAILABLE` reconnect backoff in `pc-bridge`.
- New official Star Citizen 5.0 LIVE MQTT Discovery sensors (`158` total entities: `132` sensors/diagnostics + `26` controls): 4 individual shield face sensors, 6 Quantum Travel sensors (`state`, `spool`, `calibration`, `destination`, `eta`, `remaining_distance`), 9 Pilot sensors (`operator_mode`, `location`, `star_system`, `jurisdiction`, `armistice_zone`, `tracked_contract`, `contract_objective`, `crime_stat`, optional `player_name`), and 10 Game Session & Debug sensors on `starcitizen/telemetry/game/state`.
- `ContractLatch` caching `ContractDetails` by `ActorContract.revision`, and `server.game.telemetry.debug.displayinfo` toggle in the optional `USER.cfg` expander.
- Privacy toggle **Expose Player Handle** (`ExposePlayerName = false` by default) in **Tools & Logs** and automatic passphrase scrubbing across all loggers and diagnostics.
- Legal attribution files (`LICENSES/LicenseRef-StarCitizen-Developer-Terms.txt`, `NOTICE`, `THIRD_PARTY_LICENSES.md`) staged into the Windows installer under `licenses/`.

### Changed

- Updated Home Assistant Ingress UI, Lovelace dashboards (`sc_telemetry_dashboard.yaml`, `sc_telemetry_dashboard_native.yaml`), Windows app UI, installer metadata, release workflow, and all public documentation to Star Citizen 5.0 LIVE (`sc-5.0.4`) and version `2.0.0`.
- Rewrote `README.md` (and synced `ha-app/sc_telemetry/README.md`) with a top-positioned Quick Start and CIG Developer Terms attribution.
- Regenerated `docs/SUPPORTED_FEATURES.md` directly from `shared/contract/entity_catalog.json` for all `158` entities.
- Updated **Controls** page notice to reflect Cloud Imperium Games Developer Terms Section 4 (deliberate player input only).
- Switched IFCS switch state templates and idempotency checks to use `Availability.active`.

### Removed

- Removed legacy `proto/sc_telemetry_v1.proto`, old protobuf stubs, `LiveEnvVarService.cs`, and unofficial community API reference files.

### Fixed

- Added retry-based clipboard helper (`TrySetClipboardText` and `TryGetClipboardText`) in `MainViewModel.cs` to prevent `OpenClipboard Failed (0x800401D0)` crashes when clipboard monitors temporarily lock the clipboard.
- Masked user profile paths in `%APPDATA%\StarCitizenTelemetryBridge\crash.log` error dialogs.

## [1.1.4] - 2026-12-16

### Changed

- Removed Raspberry Pi-specific wording from the Windows app in favor of generic Home Assistant / compact Home Assistant hosts guidance, and updated the host placeholder to `Home Assistant IP`.
- Widened port and numeric input fields (`WsPort`, `MqttPort`, `SpawnTimeoutSeconds`, `MaxHz`, `ReplaySpeed`) and converted crowded settings rows into two-row wrapping cards so ports and descriptions never clip.
- Changed the **5.0 Controls** blocked-actions banner from a green confirmation notice to an informational notice (**Blocked Destructive & Combat Actions**) without mentioning internal allowlist details.
- Enabled `TextWrapping="Wrap"` across all 7 Windows app pages and the footer status bar so text wraps cleanly at minimum window width.

## [1.1.3] - 2026-12-16

### Changed

- Updated **First-Run Setup Checklist** on the Windows **Home** page to a hierarchical layout using Windows 11 `Segoe Fluent Icons` (`CompletedSolid`, `InfoSolid`, `StatusErrorFull`) and `SystemFillColorSuccessBrush` / `SystemFillColorCautionBrush` / `SystemFillColorCriticalBrush` state colors.
- Updated the **Performance & Rate** banner for `<= 5.0 Hz` to neutral informative **Recommended Rate Guidance** with a yellow `InfoSolid` icon instead of a green confirmation banner.
- Removed the **Security Guarantees** box from **App Settings** and simplified **About** to include a direct GitHub link (`https://github.com/PupFidget/Star-Citizen-2-MQTT`).
- Removed hyperlinks and GitHub auto-lightbox links from the SC2M logo and architecture flowchart images in `README.md` and `ha-app/sc_telemetry/README.md` (keeping the **Add Repository** badges clickable).

## [1.1.2] - 2026-12-16

### Added

- Added community **Acknowledgements** (`SpartanWolf723/sc-telemetry-api` and `citizenspooner/SpoonerSystems-Beta`) to `README.md`, `ha-app/sc_telemetry/README.md`, and `ha-app/sc_telemetry/DOCS.md`.

### Changed

- Excluded local `tests/` folders from the public repository via `.gitignore` while keeping all test suites intact locally.
- Updated `windows-app/StarCitizenTelemetryBridge.sln` and `.github/workflows/release.yml` to build, verify imports, run dependency audits, validate multi-arch HA App containers, and publish the Windows `.msi` without requiring `tests/` in public checkouts.

## [1.1.1] - 2026-12-16

### Fixed

- Fixed instant crashes when opening **Server & gRPC**, **Sensors** (replaced invalid `ControlAppearance="Subtle"` with `Secondary`), and **App Settings** (replaced invalid `SymbolRegular` icon `ArrowUpCircle24` with `ArrowCircleUp24`).
- Fixed page headers, section titles, and sensor/control summary counts ignoring Windows 11 Dark/Light theme (`TextFillColorPrimaryBrush` in `App.xaml`, `MainWindow.xaml`, and all 7 pages) and added text wrapping on page descriptions.
- Fixed temperamental scrollbars and non-working mouse-wheel scrolling across **5.0 Controls**, **Tools & Logs**, and all other pages by disabling `NavigationView`'s nested outer `DynamicScrollViewer` and forwarding `ListBox` wheel events at scroll boundaries.
- Fixed **Gravity Jitter Deadband (G)** `NumberBox` truncating `0.0005` (`Width="185"`, `ClearButtonEnabled="False"`, `MaxDecimalPlaces="4"`) and normalized `NumberBox` sizing across pages.

### Added

- Privacy-scrubbed crash logging to `%APPDATA%\StarCitizenTelemetryBridge\crash.log` with an error dialog on unhandled UI exceptions.
- Automated WPF XAML and STA-thread page layout smoke tests (`UiXamlSmokeTests.cs`) verifying every `SymbolRegular`, `ControlAppearance`, theme foreground, and all 7 navigation pages.
- Table of Contents in `README.md` and `ha-app/sc_telemetry/README.md`, notable supported sensors/controls summary, and complete 125-entity reference in `docs/SUPPORTED_FEATURES.md`.

### Changed

- Reduced installed Windows 11 app footprint from `274 MB` to `~100 MB` via compressed single-file `.NET 9` publishing (`65.9 MB`), English-only satellite resources, stripped `.pdb` symbols, and trimmed PyInstaller excludes (`34.09 MB`, `upx=False` preserved).

## [1.1.0] - 2026-12-16

### Added

- Automatic log redaction for **Bearer Token** values, **MQTT Broker** passwords, local user profile paths, and Windows usernames across `pc-bridge`, `ha-app`, and `windows-app` (including handler-level child logger and exception traceback scrubbing).
- Tiered smart IP sanitization across all three components: loopback (`127.0.0.0/8`, `::1`) and unspecified bind addresses (`0.0.0.0`, `::`) remain visible; public IPv4/IPv6 addresses are always redacted to `<PUBLIC_IP_REDACTED>` (preserving `:port`); private LAN and overlay IPs stay visible in live logs by default and map consistently to `<LAN_IP_1>`, `<LAN_IP_2>`, ... in **Copy Diagnostics**.
- Optional **Scrub LAN IPs in Live Logs** toggle in **Windows Telemetry Bridge** (**Tools & Logs** > **Privacy**), `--scrub-lan-ips` / `SC_SCRUB_LAN_IPS` in `pc-bridge`, and `SC_SCRUB_LAN_IPS` in `ha-app` with live IPC reconfiguration.

### Changed

- Removed all Star Citizen `5.1` references across code, contracts, dashboards, UI labels, and documentation to align cleanly with **LIVE 4.x** and **5.0 PTU**.
- Updated the **AI-Assisted Development** disclosure in `README.md` and `ha-app/sc_telemetry/DOCS.md`.
- Bumped `ha-app/sc_telemetry/config.yaml` App version to `1.1.0` and synchronized documentation (`README.md`, `docs/SETUP.md`, `docs/windows-pc-setup.md`, `ha-app/sc_telemetry/DOCS.md`).

## [1.0.6] - 2026-12-16

### Added

- Keep a Changelog `1.1.0` history in `CHANGELOG.md` and `ha-app/sc_telemetry/CHANGELOG.md`.
- Expanded Home Assistant Documentation tab guide (`ha-app/sc_telemetry/DOCS.md`) with install/setup steps, every option and YAML configuration examples, external MQTT integration prerequisites, troubleshooting checks, known limitations, bug-reporting guidance, and MIT License.
- Documentation Index entries for `CHANGELOG.md` and `ha-app/sc_telemetry/DOCS.md` in `README.md`.
- AI-creation disclaimer at the bottom of `README.md` and `ha-app/sc_telemetry/DOCS.md`.

## [1.0.5] - 2026-12-16

### Fixed

- Updated `ha-app/tests/test_config.py` (`test_supervisor_manifests_valid`) to read `repository.yaml` from the repository root instead of the removed `ha-app/repository.yaml`.

## [1.0.4] - 2026-12-16

### Added

- Accessible step-by-step text description of the architecture diagram in `README.md` for screen-reader users.

### Changed

- Synchronized `docs/INSTALL.md`, `docs/SETUP.md`, `docs/haos-pi5-deployment.md`, `docs/windows-pc-setup.md`, `ha-app/sc_telemetry/DOCS.md`, `ha-app/sc_telemetry/README.md`, and `shared/contract/README.md` with the **Star Citizen 2 MQTT (SC2M)** name, TLS `wss://` setup, and built-in 256-bit Bearer Token workflow.
- Replaced the Mermaid architecture block in `README.md` with `assets/architecture-flowchart.png`.

### Removed

- Removed the My Link creator section from `docs/INSTALL.md`.
- Removed duplicate `ha-app/repository.yaml` in favor of root `repository.yaml`.

## [1.0.3] - 2026-12-16

### Added

- Root `repository.yaml` so Home Assistant Supervisor can add `https://github.com/PupFidget/Star-Citizen-2-MQTT` directly in the App Store.
- Hand-crafted `64x64` geometric vector icon suite (`assets/sc2m-icon.svg`, `assets/sc2m-tray.svg`, `assets/sc2m-logo.svg`), reproducible raster builder (`scripts/build_icons.py`), 7-frame Windows `app.ico` (`16`–`256` px), and Home Assistant App Store `icon.png` / `logo.png`.
- Home Assistant `DOCS.md` and one-click My Home Assistant `Add Repository` badge in `README.md` and `docs/INSTALL.md`.

### Changed

- Renamed project display titles across Home Assistant manifests, Ingress Web UI (`SC2M`), Windows 11 GUI/Tray, WiX `.msi` installer, and documentation to **Star Citizen 2 MQTT (SC2M)**.
- Updated all repository URLs and My Home Assistant redirect links to `https://github.com/PupFidget/Star-Citizen-2-MQTT`.

### Security

- Replaced private RFC 1918 IP fixture (`10.0.0.5`) in `ha-app/tests/test_m3a_hardening.py` with RFC 5737 documentation IP `192.0.2.5`.

## [1.0.2] - 2026-12-15

### Fixed

- Hardened `BridgeWorkerClient` (`PYTHONUNBUFFERED=1`, `PYTHONUTF8=1`) and increased cold-start worker timeout in `BridgeWorkerClientTests` from `10 s` to `30 s` with exit-code and log diagnostics.
- Pre-verified `pc-bridge` imports during virtualenv setup in `.github/workflows/release.yml` before running `.NET` tests.

## [1.0.1] - 2026-12-15

### Fixed

- Eliminated partial-TCP-read and fixed-delay handshake race conditions in `CatalogAndRateTests.TestHomeAssistantWsAsync_VerifiesAuthSuccessAndRejection`.
- Added configurable handshake timeout (default `10 s`), loopback proxy bypass, and bounded `CloseOutputAsync` in `NetworkDiagnosticsService`.

## [1.0.0] - 2026-12-15

### Added

- **PC Telemetry Bridge (`pc-bridge/`):** Python 3.12 gRPC client for Star Citizen (`127.0.0.1:2942`) with exponential-backoff reconnect, LIVE `4.x` vs. `5.0` PTU capability detection, rate/delta throttling, `--mock`, `--record`/`--replay`, direct-to-MQTT mode, stdin/stdout IPC controller, and safe action allowlist (`self_destruct` and `eject` permanently blocked).
- **Home Assistant App (`ha-app/sc_telemetry/`):** Multi-arch (`amd64`/`aarch64`) Supervisor App with `mqtt:need` auto-discovery, MQTT Discovery across `125` entities (`102` sensors + `23` safe `5.0` controls) grouped under **Star Citizen Active Ship** and **Star Citizen Pilot**, dynamic availability and LWT status, non-root `sc_telemetry` execution, and **Ingress** status UI with built-in Mock Simulator.
- **Windows 11 Desktop App & Per-User Installer (`windows-app/`, `windows-installer/`):** `.NET 9` Fluent UI + System Tray configuration app, 256-bit CSPRNG Bearer Token generator with DPAPI encryption, atomic `USER.cfg` editor, PyInstaller `--onedir` (`upx=False`) bundled worker, and WiX per-user `.msi` installer.
- **Dashboards, Tests & CI (`dashboards/`, `tests/`, `.github/workflows/release.yml`):** Material Symbols and pure-native Lovelace Sections dashboards, Dockerized end-to-end integration tests, `pip-audit` and NuGet vulnerability audits, `.gitignore` hardening, and automated GitHub Releases.

[2.0.3]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v2.0.0...main
[2.0.2]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v2.0.0...main
[2.0.1]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v2.0.0...main
[2.0.0]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.1.4...v2.0.0
[1.1.4]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.1.3...v1.1.4
[1.1.3]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.6...v1.1.0
[1.0.6]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.5...v1.0.6
[1.0.5]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.3...v1.0.4
[1.0.3]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.2...v1.0.3
[1.0.2]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/PupFidget/Star-Citizen-2-MQTT/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/PupFidget/Star-Citizen-2-MQTT/releases/tag/v1.0.0
