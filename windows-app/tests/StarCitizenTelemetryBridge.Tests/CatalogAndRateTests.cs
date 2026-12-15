using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using StarCitizenTelemetryBridge.Core.Models;
using StarCitizenTelemetryBridge.Core.Services;
using Xunit;

namespace StarCitizenTelemetryBridge.Tests;

public sealed class CatalogAndRateTests
{
    [Fact]
    public void EntityCatalogLoader_LoadsAll125EntitiesAndPresets()
    {
        var catalog = EntityCatalogLoader.LoadFromBaseDirectory();
        Assert.Equal(125, catalog.Entities.Count);
        Assert.Equal(102, catalog.Entities.Count(e => e.Kind == "sensor"));
        Assert.Equal(23, catalog.Entities.Count(e => e.Kind == "control"));
        Assert.True(catalog.Entities.Count(e => e.PresetMinimal) < catalog.Entities.Count(e => e.PresetEssential));
        Assert.All(catalog.Entities, item =>
        {
            Assert.False(string.IsNullOrWhiteSpace(item.Description));
            Assert.Matches("^[a-z0-9_]+$", item.EntityId);
        });
    }

    [Fact]
    public void RateWarningEvaluator_ThreeSeverityTiers()
    {
        Assert.Equal(RateSeverity.Recommended, RateWarningEvaluator.Evaluate(5.0).Severity);
        Assert.Equal(RateSeverity.Warning, RateWarningEvaluator.Evaluate(7.5).Severity);
        Assert.Equal(RateSeverity.Critical, RateWarningEvaluator.Evaluate(12.0).Severity);
    }

    [Fact]
    public void NonLoopbackPlainWs_WarningDetection()
    {
        Assert.False(NetworkDiagnosticsService.IsNonLoopbackPlainWs("ws", "127.0.0.1"));
        Assert.False(NetworkDiagnosticsService.IsNonLoopbackPlainWs("ws", "localhost"));
        Assert.False(NetworkDiagnosticsService.IsNonLoopbackPlainWs("ws", "::1"));
        Assert.True(NetworkDiagnosticsService.IsNonLoopbackPlainWs("ws", "homeassistant.local"));
        Assert.False(NetworkDiagnosticsService.IsNonLoopbackPlainWs("wss", "homeassistant.local"));
    }

    [Fact]
    public async Task TestHomeAssistantWsAsync_VerifiesAuthSuccessAndRejection()
    {
        const string expectedToken = "unit-test-bearer-tok";
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;

        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        var serverTask = Task.Run(async () =>
        {
            for (var i = 0; i < 2; i++)
            {
                using var client = await listener.AcceptTcpClientAsync(cts.Token);
                using var stream = client.GetStream();
                var buffer = new byte[4096];
                var read = await stream.ReadAsync(buffer, cts.Token);
                var reqText = Encoding.ASCII.GetString(buffer, 0, read);

                var keyLine = reqText.Split("\r\n").FirstOrDefault(l => l.StartsWith("Sec-WebSocket-Key:", StringComparison.OrdinalIgnoreCase));
                var authLine = reqText.Split("\r\n").FirstOrDefault(l => l.StartsWith("Authorization:", StringComparison.OrdinalIgnoreCase));

                if (authLine is null || !authLine.Contains($"Bearer {expectedToken}", StringComparison.Ordinal))
                {
                    var resp401 = Encoding.ASCII.GetBytes("HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\n\r\n");
                    await stream.WriteAsync(resp401, cts.Token);
                    continue;
                }

                var wsKey = keyLine!.Split(':', 2)[1].Trim();
                var acceptRaw = SHA1.HashData(Encoding.ASCII.GetBytes(wsKey + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"));
                var accept = Convert.ToBase64String(acceptRaw);
                var resp101 = Encoding.ASCII.GetBytes(
                    "HTTP/1.1 101 Switching Protocols\r\n" +
                    "Upgrade: websocket\r\n" +
                    "Connection: Upgrade\r\n" +
                    $"Sec-WebSocket-Accept: {accept}\r\n\r\n");
                await stream.WriteAsync(resp101, cts.Token);
                await Task.Delay(150, cts.Token);
            }
        }, cts.Token);

        var url = $"ws://127.0.0.1:{port}/ws";
        var bad = await NetworkDiagnosticsService.TestHomeAssistantWsAsync(url, "wrong-token", ct: cts.Token);
        Assert.False(bad.Success);
        Assert.Equal(401, bad.HttpStatus);

        var ok = await NetworkDiagnosticsService.TestHomeAssistantWsAsync(url, expectedToken, ct: cts.Token);
        Assert.True(ok.Success);
        Assert.Equal(101, ok.HttpStatus);

        await serverTask;
    }
}
