using System.Text.Json.Serialization;

namespace StarCitizenTelemetryBridge.Core.Models;

/// <summary>
/// Persisted application settings. Secrets are stored DPAPI-encrypted in *Protected properties
/// and never serialized in plaintext.
/// </summary>
public sealed class AppSettings
{
    public int ConfigVersion { get; set; } = 1;

    // Server & Transport
    public string WsScheme { get; set; } = "ws";
    public string HaHost { get; set; } = "";
    public int WsPort { get; set; } = 8765;
    public string WsCaCertPath { get; set; } = "";
    public string WsTokenProtected { get; set; } = "";

    public string Transport { get; set; } = "ws"; // ws | mqtt | both
    public string MqttHost { get; set; } = "";
    public int MqttPort { get; set; } = 1883;
    public string MqttUser { get; set; } = "";
    public string MqttPasswordProtected { get; set; } = "";
    public bool MqttSsl { get; set; } = false;

    // Star Citizen local gRPC & USER.cfg
    public string GrpcTarget { get; set; } = "127.0.0.1:2942";
    public string TelemetryPassphraseProtected { get; set; } = "";
    public double SpawnTimeoutSeconds { get; set; } = 15.0;
    public string SelectedStarCitizenChannelDir { get; set; } = "";

    // Telemetry rate & privacy
    public double MaxHz { get; set; } = 5.0;
    public double GravityDeadband { get; set; } = 0.0005;
    public bool ExposeUecBalance { get; set; } = true;
    public bool ExposePlayerName { get; set; } = false;
    public bool StripEntityIds { get; set; } = true;
    public bool ScrubLanIpsInLogs { get; set; } = false;

    // Entity filters
    public List<string> DisabledSensors { get; set; } = new();
    public List<string> DisabledControls { get; set; } = new();

    // Testing & diagnostics
    public bool MockMode { get; set; } = false;
    public string MockScenario { get; set; } = "flight_cycle";
    public double MockHz { get; set; } = 10.0;
    public string RecordPath { get; set; } = "";
    public string ReplayPath { get; set; } = "";
    public double ReplaySpeed { get; set; } = 1.0;
    public bool RedactPii { get; set; } = true;
    public string LogLevel { get; set; } = "INFO";

    // App shell
    public bool StartWithWindows { get; set; } = false;
    public bool MinimizeToTrayOnClose { get; set; } = true;
    public string ThemePreference { get; set; } = "System"; // System | Light | Dark

    // Runtime-only decrypted secrets (never written to disk)
    [JsonIgnore]
    public string WsToken { get; set; } = "";

    [JsonIgnore]
    public string MqttPassword { get; set; } = "";

    [JsonIgnore]
    public string TelemetryPassphrase { get; set; } = "";

    public string BuildWsUrl()
    {
        var scheme = string.Equals(WsScheme, "wss", StringComparison.OrdinalIgnoreCase) ? "wss" : "ws";
        var host = string.IsNullOrWhiteSpace(HaHost) ? "127.0.0.1" : HaHost.Trim();
        var port = WsPort is >= 1 and <= 65535 ? WsPort : 8765;
        return $"{scheme}://{host}:{port}/ws";
    }

    public bool IsConfigured()
    {
        if (string.Equals(Transport, "mqtt", StringComparison.OrdinalIgnoreCase))
        {
            return !string.IsNullOrWhiteSpace(MqttHost);
        }

        return !string.IsNullOrWhiteSpace(HaHost) && !string.IsNullOrWhiteSpace(WsToken);
    }

    public AppSettings Clone()
    {
        return new AppSettings
        {
            ConfigVersion = ConfigVersion,
            WsScheme = WsScheme,
            HaHost = HaHost,
            WsPort = WsPort,
            WsCaCertPath = WsCaCertPath,
            WsTokenProtected = WsTokenProtected,
            Transport = Transport,
            MqttHost = MqttHost,
            MqttPort = MqttPort,
            MqttUser = MqttUser,
            MqttPasswordProtected = MqttPasswordProtected,
            MqttSsl = MqttSsl,
            GrpcTarget = GrpcTarget,
            TelemetryPassphraseProtected = TelemetryPassphraseProtected,
            SpawnTimeoutSeconds = SpawnTimeoutSeconds,
            SelectedStarCitizenChannelDir = SelectedStarCitizenChannelDir,
            MaxHz = MaxHz,
            GravityDeadband = GravityDeadband,
            ExposeUecBalance = ExposeUecBalance,
            ExposePlayerName = ExposePlayerName,
            StripEntityIds = StripEntityIds,
            ScrubLanIpsInLogs = ScrubLanIpsInLogs,
            DisabledSensors = new List<string>(DisabledSensors),
            DisabledControls = new List<string>(DisabledControls),
            MockMode = MockMode,
            MockScenario = MockScenario,
            MockHz = MockHz,
            RecordPath = RecordPath,
            ReplayPath = ReplayPath,
            ReplaySpeed = ReplaySpeed,
            RedactPii = RedactPii,
            LogLevel = LogLevel,
            StartWithWindows = StartWithWindows,
            MinimizeToTrayOnClose = MinimizeToTrayOnClose,
            ThemePreference = ThemePreference,
            WsToken = WsToken,
            MqttPassword = MqttPassword,
            TelemetryPassphrase = TelemetryPassphrase,
        };
    }
}
