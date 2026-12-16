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
        const string raw = @"Authorization: Bearer tok-abc-999 path=C:\Users\TestUser\AppData\Roaming\cfg json=C:\\Users\\JsonUser\\cfg fwd=c:/Users/ForwardUser/log --ws-token cli-secret ?token=qry-secret login=WORKSTATION\PilotHandle mqtt_password=pw123 /home/bob/data status=user";
        var scrubbed = PrivacyScrubber.Scrub(raw, ["tok-abc-999", "pw123"], ["PilotHandle", "user"]);
        Assert.DoesNotContain("tok-abc-999", scrubbed);
        Assert.DoesNotContain("pw123", scrubbed);
        Assert.DoesNotContain("cli-secret", scrubbed);
        Assert.DoesNotContain("qry-secret", scrubbed);
        Assert.DoesNotContain("TestUser", scrubbed);
        Assert.DoesNotContain("JsonUser", scrubbed);
        Assert.DoesNotContain("ForwardUser", scrubbed);
        Assert.DoesNotContain("PilotHandle", scrubbed);
        Assert.DoesNotContain("bob", scrubbed);
        Assert.Contains("status=user", scrubbed); // Generic system word is preserved outside paths
        Assert.Contains("[REDACTED]", scrubbed);
        Assert.Contains("<REDACTED>", scrubbed);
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
        Assert.False(imported.ScrubLanIpsInLogs);
    }

    [Fact]
    public void PrivacyScrubber_TieredSmartIpSanitization_And_SettingsRoundtrip()
    {
        var lanPi = "192." + "168.1.50";
        var lanDocker = "172." + "30.32.2";
        var lanPc = "10." + "0.0.9";
        var tailscaleIp = "100." + "64.12.34";
        var sample =
            $"grpc=127.0.0.1:2942 v6loop=[::1]:8765 bind=0.0.0.0:8765 :: " +
            $"pub4=8.8.8.8:8765 pub4b=93.184.216.34 pub6=[2001:4860:4860::8888]:8765 bare6=2001:4860:4860::8844 " +
            $"pi={lanPi}:8765 docker={lanDocker} pc={lanPc} pi2={lanPi}:8123 ts={tailscaleIp} ll6=fe80::1%eth0 " +
            $"ver=v1.0.6 ver4=v1.2.3.4 time=12:34:56 mac=aa:bb:cc:dd:ee:ff";

        // Default live mode: loopback & LAN visible; public ALWAYS redacted
        var liveDefault = PrivacyScrubber.Scrub(sample, scrubLanIps: false);
        Assert.Contains("127.0.0.1:2942", liveDefault);
        Assert.Contains("[::1]:8765", liveDefault);
        Assert.Contains("0.0.0.0:8765", liveDefault);
        Assert.Contains($"{lanPi}:8765", liveDefault);
        Assert.Contains(lanDocker, liveDefault);
        Assert.Contains(lanPc, liveDefault);
        Assert.Contains(tailscaleIp, liveDefault);
        Assert.Contains("fe80::1%eth0", liveDefault);
        Assert.DoesNotContain("8.8.8.8", liveDefault);
        Assert.DoesNotContain("93.184.216.34", liveDefault);
        Assert.DoesNotContain("2001:4860:4860::8888", liveDefault);
        Assert.DoesNotContain("2001:4860:4860::8844", liveDefault);
        Assert.Contains("<PUBLIC_IP_REDACTED>:8765", liveDefault);
        Assert.Contains("[<PUBLIC_IP_REDACTED>]:8765", liveDefault);
        Assert.Contains("v1.0.6", liveDefault);
        Assert.Contains("v1.2.3.4", liveDefault);
        Assert.Contains("12:34:56", liveDefault);
        Assert.Contains("aa:bb:cc:dd:ee:ff", liveDefault);

        // Diagnostic export / scrubbed LAN mode: consistent <LAN_IP_N> across lines, loopback still preserved
        // Note: IPv6 passes run before IPv4 pass, so fe80::1 receives <LAN_IP_1>, then IPv4 LAN IPs receive <LAN_IP_2>..5
        var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var masked = PrivacyScrubber.Scrub(sample, scrubLanIps: true, lanIpMap: map);
        Assert.Contains("127.0.0.1:2942", masked);
        Assert.Contains("[::1]:8765", masked);
        Assert.Contains("0.0.0.0:8765", masked);
        Assert.DoesNotContain(lanPi, masked);
        Assert.DoesNotContain(lanDocker, masked);
        Assert.DoesNotContain(lanPc, masked);
        Assert.DoesNotContain(tailscaleIp, masked);
        Assert.DoesNotContain("fe80::1", masked);
        Assert.Contains("<LAN_IP_1>", masked);
        Assert.Contains("<LAN_IP_2>:8765", masked);
        Assert.Contains("<LAN_IP_2>:8123", masked);
        Assert.Contains("<LAN_IP_3>", masked);
        Assert.Contains("<LAN_IP_4>", masked);
        Assert.Contains("<LAN_IP_5>", masked);
        Assert.Contains("v1.2.3.4", masked);

        // AppSettings + ConfigStore + BridgeWorkerClient wiring
        var appDir = Path.Combine(_tempDir, "appdata_ip");
        var store = new ConfigStore(Path.Combine(appDir, "config.json"));
        var cfg = new AppSettings { ScrubLanIpsInLogs = true };
        store.Save(cfg);
        var reloaded = store.Load();
        Assert.True(reloaded.ScrubLanIpsInLogs);
        var workerDict = BridgeWorkerClient.BuildWorkerConfigDict(reloaded);
        Assert.Equal(true, workerDict["scrub_lan_ips"]);
    }
}
