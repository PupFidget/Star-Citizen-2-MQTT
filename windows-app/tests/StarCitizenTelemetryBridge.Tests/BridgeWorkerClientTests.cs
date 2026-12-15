using System.IO;
using StarCitizenTelemetryBridge.Core.Models;
using StarCitizenTelemetryBridge.Core.Services;
using Xunit;

namespace StarCitizenTelemetryBridge.Tests;

public sealed class BridgeWorkerClientTests
{
    [Fact]
    public void EnsureSafeChildBinary_RejectsPathEscape()
    {
        var root = Path.GetFullPath(@"C:\Apps\StarCitizenTelemetryBridge\");
        Assert.Throws<UnauthorizedAccessException>(() =>
            BridgeWorkerClient.EnsureSafeChildBinary(@"C:\Temp\evil.exe", root));
    }

    [Fact]
    public async Task BridgeWorkerClient_EndToEnd_IpcLifecycle_And_NoSecretLeak()
    {
        var spec = BridgeWorkerClient.ResolveLaunchSpec();
        Assert.True(File.Exists(spec.ExecutablePath));

        await using var client = new BridgeWorkerClient();
        var statuses = new List<WorkerStatusEvent>();
        var logs = new List<WorkerLogEvent>();
        var runningTcs = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);

        client.StatusReceived += ev =>
        {
            lock (statuses) statuses.Add(ev);
            if (ev.Running)
            {
                runningTcs.TrySetResult(true);
            }
        };
        client.LogReceived += ev =>
        {
            lock (logs) logs.Add(ev);
        };

        var settings = new AppSettings
        {
            MockMode = true,
            MockScenario = "5x_cycle",
            Transport = "ws",
            HaHost = "127.0.0.1",
            WsPort = 19999,
            WsToken = "secret-ipc-test-token",
            MaxHz = 5.0,
            DisabledSensors = ["sc_ship_ffb_gunfire"],
            DisabledControls = ["sc_cmd_ship_lights"],
        };

        await client.StartAsync(settings);
        var started = await Task.WhenAny(runningTcs.Task, Task.Delay(TimeSpan.FromSeconds(10)));
        Assert.Same(runningTcs.Task, started);

        settings.MaxHz = 3.0;
        await client.UpdateConfigAsync(settings);
        await Task.Delay(150);
        await client.StopWorkerAsync();

        Assert.False(client.IsRunning);
        lock (logs)
        {
            Assert.All(logs, l => Assert.DoesNotContain("secret-ipc-test-token", l.Message));
        }
    }
}
