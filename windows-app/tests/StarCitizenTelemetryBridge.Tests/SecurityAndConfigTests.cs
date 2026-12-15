using System.IO;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using StarCitizenTelemetryBridge.Core.Models;
using StarCitizenTelemetryBridge.Core.Security;
using StarCitizenTelemetryBridge.Core.Services;
using Xunit;

namespace StarCitizenTelemetryBridge.Tests;

public sealed class SecurityAndConfigTests : IDisposable
{
    private readonly string _tempDir;

    public SecurityAndConfigTests()
    {
        _tempDir = Path.Combine(Path.GetTempPath(), $"sc_bridge_sec_test_{Guid.NewGuid():N}");
        Directory.CreateDirectory(_tempDir);
    }

    public void Dispose()
    {
        if (Directory.Exists(_tempDir))
        {
            Directory.Delete(_tempDir, recursive: true);
        }
    }

    [Fact]
    public void Dpapi_Roundtrip_And_WrongEntropy_Fails()
    {
        const string secret = "super-secret-ws-token-123";
        var protectedText = DpapiSecretProtector.Protect(secret);
        Assert.NotEqual(secret, protectedText);
        Assert.Equal(secret, DpapiSecretProtector.Unprotect(protectedText));

        var wrongEntropy = Encoding.UTF8.GetBytes("wrong-entropy");
        Assert.ThrowsAny<CryptographicException>(() => DpapiSecretProtector.Unprotect(protectedText, wrongEntropy));
    }

    [Fact]
    public void GenerateBearerToken_And_FixedTimeEquals()
    {
        var t1 = SecurityHelpers.GenerateBearerToken(32);
        var t2 = SecurityHelpers.GenerateBearerToken(32);
        Assert.NotEqual(t1, t2);
        Assert.True(t1.Length >= 40);
        Assert.True(SecurityHelpers.FixedTimeEquals(t1, t1));
        Assert.False(SecurityHelpers.FixedTimeEquals(t1, t2));
    }

    [Fact]
    public void PrivacyScrubber_RedactsSecretsAndUserPaths()
    {
        const string raw = @"Authorization: Bearer tok-abc-999 path=C:\Users\TestUser\AppData\Roaming\cfg mqtt_password=pw123 /home/bob/data";
        var scrubbed = PrivacyScrubber.Scrub(raw, ["tok-abc-999", "pw123"]);
        Assert.DoesNotContain("tok-abc-999", scrubbed);
        Assert.DoesNotContain("pw123", scrubbed);
        Assert.DoesNotContain("TestUser", scrubbed);
        Assert.DoesNotContain("bob", scrubbed);
        Assert.Contains("[REDACTED]", scrubbed);
    }

    [Fact]
    public void ConfigStore_SavesWithRestrictiveAcl_And_ExportRedactsSecrets()
    {
        var appDir = Path.Combine(_tempDir, "appdata");
        var cfgPath = Path.Combine(appDir, "config.json");
        var store = new ConfigStore(cfgPath);

        var settings = new AppSettings
        {
            WsScheme = "wss",
            HaHost = "ha-pi.local",
            WsPort = 8765,
            WsToken = "secret-bearer-token-value",
            MqttPassword = "secret-mqtt-password",
            MaxHz = 7.5,
            DisabledSensors = ["sc_ship_ffb_gunfire"],
            DisabledControls = ["sc_cmd_ship_lights"],
        };
        store.Save(settings);

        // Plaintext secrets must not appear in saved JSON on disk
        var rawDisk = File.ReadAllText(cfgPath);
        Assert.DoesNotContain("secret-bearer-token-value", rawDisk);
        Assert.DoesNotContain("secret-mqtt-password", rawDisk);

        // Verify restrictive NTFS ACL on appDir
        var dirInfo = new DirectoryInfo(appDir);
        var acl = dirInfo.GetAccessControl();
        var rules = acl.GetAccessRules(includeExplicit: true, includeInherited: false, typeof(SecurityIdentifier))
            .Cast<FileSystemAccessRule>()
            .ToList();
        var currentSid = WindowsIdentity.GetCurrent().User!;
        Assert.Contains(rules, r => r.IdentityReference.Equals(currentSid) && r.AccessControlType == AccessControlType.Allow);
        Assert.DoesNotContain(rules, r => r.IdentityReference.Value == "S-1-1-0"); // Never Everyone

        // Reload roundtrips secrets via DPAPI
        var loaded = store.Load();
        Assert.Equal("secret-bearer-token-value", loaded.WsToken);
        Assert.Equal("secret-mqtt-password", loaded.MqttPassword);
        Assert.Equal(7.5, loaded.MaxHz);
        Assert.Equal(["sc_ship_ffb_gunfire"], loaded.DisabledSensors);

        // Export strips secrets and protected blobs
        var exportedJson = ConfigStore.ExportRedactedJson(loaded);
        Assert.DoesNotContain("secret-bearer-token-value", exportedJson);
        Assert.DoesNotContain("secret-mqtt-password", exportedJson);
        Assert.DoesNotContain(loaded.WsTokenProtected, exportedJson);

        var imported = ConfigStore.ImportJson(exportedJson, loaded);
        Assert.Equal("secret-bearer-token-value", imported.WsToken);
        Assert.Equal(7.5, imported.MaxHz);
    }
}
