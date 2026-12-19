# Third-Party Licenses

## Star Citizen 2 MQTT (SC2M)

SC2M's original source code, Home Assistant App, Windows 11 desktop app,
installer scripts, documentation, and custom geometric SVG icons are licensed
under the **MIT License**. See [LICENSE](LICENSE).

## Official Star Citizen SDK Schemas (`sc-5.0.4`)

The unmodified Protocol Buffers schema files under `proto/sc/game/telemetry/v1/`
(`api.proto`, `types.proto`) and `proto/SDK_VERSION.md` are redistributed from
[`cig-oss/starcitizen-sdk`](https://github.com/cig-oss/starcitizen-sdk) at tag
`sc-5.0.4` (`6142464dc436238ea2b69ba714de5605272742ea`).

- **License:** Star Citizen Developer Terms and Licence — see
  [LICENSES/LicenseRef-StarCitizen-Developer-Terms.txt](LICENSES/LicenseRef-StarCitizen-Developer-Terms.txt).
- **Notice:** See [NOTICE](NOTICE).
- **Modifications:** None. The `.proto` files are kept unmodified.
- **Generated bindings:** `pc-bridge/sc_bridge/proto_gen/sc/game/telemetry/v1/`
  contains stubs generated directly from these unmodified schemas via
  `grpc_tools.protoc`.
- **Assets:** No artwork or icon files from the upstream SDK `/assets` directory
  are included in this repository.

## Runtime Dependencies

- **Python (`pc-bridge/`, `ha-app/`):** `grpcio`, `protobuf`, `websockets`,
  `paho-mqtt`, `aiohttp`, `PyYAML`, `jsonschema` (see `requirements.txt` files).
- **.NET (`windows-app/`):** `WPF-UI`, `WPF-UI.Tray`, `CommunityToolkit.Mvvm`
  (see `.csproj` files).
