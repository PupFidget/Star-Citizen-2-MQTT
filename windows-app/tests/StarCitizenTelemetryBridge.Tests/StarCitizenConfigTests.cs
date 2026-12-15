using System.IO;
using Microsoft.Win32;
using StarCitizenTelemetryBridge.Core.Services;
using Xunit;

namespace StarCitizenTelemetryBridge.Tests;

public sealed class StarCitizenConfigTests : IDisposable
{
    private readonly string _tempDir;
    private readonly string _testRegKey;

    public StarCitizenConfigTests()
    {
        _tempDir = Path.Combine(Path.GetTempPath(), $"sc_cfg_test_{Guid.NewGuid():N}");
        Directory.CreateDirectory(_tempDir);
        _testRegKey = $@"Software\StarCitizenTelemetryBridge_UnitTest_{Guid.NewGuid():N}";
    }

    public void Dispose()
    {
        if (Directory.Exists(_tempDir))
        {
            Directory.Delete(_tempDir, recursive: true);
        }
        Registry.CurrentUser.DeleteSubKeyTree(_testRegKey, throwOnMissingSubKey: false);
    }

    [Fact]
    public void UserCfgService_PreservesSettings_CreatesBackup_And_DetectsChannels()
    {
        var scRoot = Path.Combine(_tempDir, "Roberts Space Industries", "StarCitizen");
        var ptuDir = Path.Combine(scRoot, "PTU");
        var liveDir = Path.Combine(scRoot, "LIVE");
        Directory.CreateDirectory(ptuDir);
        Directory.CreateDirectory(liveDir);

        var detected = UserCfgService.DetectChannelDirectories([scRoot]);
        Assert.Contains(Path.GetFullPath(ptuDir), detected);
        Assert.Contains(Path.GetFullPath(liveDir), detected);

        var cfgPath = Path.Combine(ptuDir, "USER.cfg");
        File.WriteAllText(cfgPath, "r_VSync = 0\nCon_Restricted = 0\n");

        var updated = UserCfgService.ApplyTelemetrySettings(ptuDir, telemetryEnabled: true, triggerActionsEnabled: true);
        Assert.True(updated.Exists);
        Assert.True(updated.TelemetryEnabled);
        Assert.True(updated.TriggerActionsEnabled);
        Assert.True(File.Exists(Path.Combine(ptuDir, "USER.cfg.bak")));

        var content = File.ReadAllText(cfgPath);
        Assert.Contains("r_VSync = 0", content);
        Assert.Contains("Con_Restricted = 0", content);
        Assert.Contains("server.game.telemetry.enabled = 1", content);
        Assert.Contains("server.game.telemetry.trigger.actions.enabled = 1", content);

        // Toggle actions off without losing r_VSync
        var updated2 = UserCfgService.ApplyTelemetrySettings(ptuDir, telemetryEnabled: true, triggerActionsEnabled: false);
        Assert.True(updated2.TelemetryEnabled);
        Assert.False(updated2.TriggerActionsEnabled);
        Assert.Contains("r_VSync = 0", File.ReadAllText(cfgPath));
        Assert.False(File.Exists(Path.Combine(ptuDir, "USER.cfg.txt")));
    }

    [Fact]
    public void LiveEnvVarService_TogglesIsolatedHkcuKey()
    {
        var svc = new LiveEnvVarService(registrySubKey: _testRegKey, broadcastChanges: false);
        Assert.False(svc.IsEnabled());

        svc.SetEnabled(true);
        Assert.True(svc.IsEnabled());
        Assert.Equal("true", svc.GetRawValue());

        svc.SetEnabled(false);
        Assert.False(svc.IsEnabled());
        Assert.Null(svc.GetRawValue());
    }

    [Fact]
    public void StartupRegistryService_TogglesIsolatedHkcuKey()
    {
        var svc = new StartupRegistryService(runSubKey: _testRegKey);
        Assert.False(svc.IsEnabled());

        svc.SetEnabled(true, @"C:\Apps\StarCitizenTelemetryBridge.exe");
        Assert.True(svc.IsEnabled());
        Assert.Equal("\"C:\\Apps\\StarCitizenTelemetryBridge.exe\" --minimized", svc.GetCommandLine());

        svc.SetEnabled(false);
        Assert.False(svc.IsEnabled());
        Assert.Null(svc.GetCommandLine());
    }
}
