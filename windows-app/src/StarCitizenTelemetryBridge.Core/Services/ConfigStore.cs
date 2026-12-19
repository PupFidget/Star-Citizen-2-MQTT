using System.Text.Json;
using StarCitizenTelemetryBridge.Core.Models;
using StarCitizenTelemetryBridge.Core.Security;

namespace StarCitizenTelemetryBridge.Core.Services;

public sealed class ConfigStore
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
    };

    private readonly string _configPath;

    public ConfigStore(string? configPath = null)
    {
        _configPath = string.IsNullOrWhiteSpace(configPath)
            ? GetDefaultConfigPath()
            : Path.GetFullPath(configPath);
    }

    public string ConfigPath => _configPath;

    public static string GetDefaultAppDataDirectory()
    {
        return Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "StarCitizenTelemetryBridge");
    }

    public static string GetDefaultConfigPath() => Path.Combine(GetDefaultAppDataDirectory(), "config.json");

    public AppSettings Load()
    {
        if (!File.Exists(_configPath))
        {
            return new AppSettings();
        }

        var info = new FileInfo(_configPath);
        if (info.Attributes.HasFlag(FileAttributes.ReparsePoint))
        {
            throw new IOException($"Refusing to load config from symlink/reparse point '{_configPath}'.");
        }

        var json = File.ReadAllText(_configPath);
        var settings = JsonSerializer.Deserialize<AppSettings>(json, JsonOptions) ?? new AppSettings();

        settings.WsToken = TryUnprotect(settings.WsTokenProtected);
        settings.MqttPassword = TryUnprotect(settings.MqttPasswordProtected);
        settings.TelemetryPassphrase = TryUnprotect(settings.TelemetryPassphraseProtected);
        return settings;
    }

    public void Save(AppSettings settings)
    {
        ArgumentNullException.ThrowIfNull(settings);

        var dir = Path.GetDirectoryName(_configPath)
            ?? throw new InvalidOperationException("Invalid config path.");
        DirectoryAclHelper.EnsureCurrentUserOnlyAcl(dir);

        if (File.Exists(_configPath))
        {
            var existingInfo = new FileInfo(_configPath);
            if (existingInfo.Attributes.HasFlag(FileAttributes.ReparsePoint))
            {
                throw new IOException($"Refusing to overwrite symlink/reparse point '{_configPath}'.");
            }
        }

        var toPersist = settings.Clone();
        toPersist.WsTokenProtected = DpapiSecretProtector.Protect(settings.WsToken);
        toPersist.MqttPasswordProtected = DpapiSecretProtector.Protect(settings.MqttPassword);
        toPersist.TelemetryPassphraseProtected = DpapiSecretProtector.Protect(settings.TelemetryPassphrase);

        var json = JsonSerializer.Serialize(toPersist, JsonOptions);
        var tempPath = Path.Combine(dir, $"config.{Guid.NewGuid():N}.tmp");
        File.WriteAllText(tempPath, json);
        File.Move(tempPath, _configPath, overwrite: true);
    }

    public static string ExportRedactedJson(AppSettings settings)
    {
        ArgumentNullException.ThrowIfNull(settings);
        var copy = settings.Clone();
        copy.WsToken = string.Empty;
        copy.MqttPassword = string.Empty;
        copy.TelemetryPassphrase = string.Empty;
        copy.WsTokenProtected = string.Empty;
        copy.MqttPasswordProtected = string.Empty;
        copy.TelemetryPassphraseProtected = string.Empty;
        copy.RecordPath = string.IsNullOrWhiteSpace(copy.RecordPath) ? "" : PrivacyScrubber.Scrub(copy.RecordPath);
        copy.ReplayPath = string.IsNullOrWhiteSpace(copy.ReplayPath) ? "" : PrivacyScrubber.Scrub(copy.ReplayPath);
        copy.WsCaCertPath = string.IsNullOrWhiteSpace(copy.WsCaCertPath) ? "" : PrivacyScrubber.Scrub(copy.WsCaCertPath);
        return JsonSerializer.Serialize(copy, JsonOptions);
    }

    public static AppSettings ImportJson(string json, AppSettings? preserveSecretsFrom = null)
    {
        var imported = JsonSerializer.Deserialize<AppSettings>(json, JsonOptions)
            ?? throw new InvalidDataException("Imported configuration JSON is empty or invalid.");

        // Never import encrypted blobs from another machine/export.
        imported.WsTokenProtected = string.Empty;
        imported.MqttPasswordProtected = string.Empty;
        imported.TelemetryPassphraseProtected = string.Empty;
        if (preserveSecretsFrom is not null)
        {
            imported.WsToken = preserveSecretsFrom.WsToken;
            imported.MqttPassword = preserveSecretsFrom.MqttPassword;
            imported.TelemetryPassphrase = preserveSecretsFrom.TelemetryPassphrase;
        }
        return imported;
    }

    private static string TryUnprotect(string protectedValue)
    {
        if (string.IsNullOrWhiteSpace(protectedValue))
        {
            return string.Empty;
        }

        try
        {
            return DpapiSecretProtector.Unprotect(protectedValue);
        }
        catch
        {
            return string.Empty;
        }
    }
}
