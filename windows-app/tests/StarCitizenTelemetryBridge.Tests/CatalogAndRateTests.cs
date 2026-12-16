using System.IO;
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

        using var serverCts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        var serverReady = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);

        var serverTask = Task.Run(async () =>
        {
            serverReady.TrySetResult();
            while (!serverCts.IsCancellationRequested)
            {
                TcpClient client;
                try
                {
                    client = await listener.AcceptTcpClientAsync(serverCts.Token);
                }
                catch (OperationCanceledException)
                {
                    break;
                }
                catch (ObjectDisposedException)
                {
                    break;
                }
                catch (SocketException) when (serverCts.IsCancellationRequested)
                {
                    break;
                }

                using (client)
                {
                    using var stream = client.GetStream();
                    var reqText = await ReadHttpRequestHeadersAsync(stream, serverCts.Token);
                    if (string.IsNullOrEmpty(reqText))
                    {
                        continue;
                    }

                    var lines = reqText.Split("\r\n");
                    var keyLine = lines.FirstOrDefault(l => l.StartsWith("Sec-WebSocket-Key:", StringComparison.OrdinalIgnoreCase));
                    var authLine = lines.FirstOrDefault(l => l.StartsWith("Authorization:", StringComparison.OrdinalIgnoreCase));

                    if (authLine is null || !authLine.Contains($"Bearer {expectedToken}", StringComparison.Ordinal))
                    {
                        var resp401 = Encoding.ASCII.GetBytes(
                            "HTTP/1.1 401 Unauthorized\r\n" +
                            "Connection: close\r\n" +
                            "Content-Length: 0\r\n\r\n");
                        await stream.WriteAsync(resp401, serverCts.Token);
                        await stream.FlushAsync(serverCts.Token);
                        try { client.Client.Shutdown(SocketShutdown.Send); } catch { }
                        continue;
                    }

                    if (keyLine is null)
                    {
                        var resp400 = Encoding.ASCII.GetBytes(
                            "HTTP/1.1 400 Bad Request\r\n" +
                            "Connection: close\r\n" +
                            "Content-Length: 0\r\n\r\n");
                        await stream.WriteAsync(resp400, serverCts.Token);
                        await stream.FlushAsync(serverCts.Token);
                        continue;
                    }

                    var wsKey = keyLine.Split(':', 2)[1].Trim();
                    var acceptRaw = SHA1.HashData(Encoding.ASCII.GetBytes(wsKey + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"));
                    var accept = Convert.ToBase64String(acceptRaw);
                    var resp101 = Encoding.ASCII.GetBytes(
                        "HTTP/1.1 101 Switching Protocols\r\n" +
                        "Upgrade: websocket\r\n" +
                        "Connection: Upgrade\r\n" +
                        $"Sec-WebSocket-Accept: {accept}\r\n\r\n");
                    await stream.WriteAsync(resp101, serverCts.Token);
                    await stream.FlushAsync(serverCts.Token);

                    // Wait for client close/EOF instead of a fixed sleep so slow CI runners never race.
                    var drainBuf = new byte[256];
                    try
                    {
                        while (await stream.ReadAsync(drainBuf, serverCts.Token) > 0)
                        {
                        }
                    }
                    catch (OperationCanceledException)
                    {
                    }
                    catch (IOException)
                    {
                    }
                }
            }
        });

        try
        {
            await serverReady.Task.WaitAsync(serverCts.Token);
            var url = $"ws://127.0.0.1:{port}/ws";
            var timeout = TimeSpan.FromSeconds(15);

            var bad = await NetworkDiagnosticsService.TestHomeAssistantWsAsync(url, "wrong-token", ct: serverCts.Token, timeout: timeout);
            Assert.False(bad.Success, $"{bad.Summary}: {bad.Detail} (HTTP {bad.HttpStatus})");
            Assert.Equal(401, bad.HttpStatus);

            var ok = await NetworkDiagnosticsService.TestHomeAssistantWsAsync(url, expectedToken, ct: serverCts.Token, timeout: timeout);
            Assert.True(ok.Success, $"{ok.Summary}: {ok.Detail} (HTTP {ok.HttpStatus})");
            Assert.Equal(101, ok.HttpStatus);
        }
        finally
        {
            serverCts.Cancel();
            listener.Stop();
            await serverTask;
        }
    }

    private static async Task<string> ReadHttpRequestHeadersAsync(NetworkStream stream, CancellationToken ct)
    {
        var buffer = new byte[16384];
        var total = 0;
        while (total < buffer.Length)
        {
            var read = await stream.ReadAsync(buffer.AsMemory(total, buffer.Length - total), ct);
            if (read == 0)
            {
                break;
            }
            total += read;
            var text = Encoding.ASCII.GetString(buffer, 0, total);
            if (text.Contains("\r\n\r\n", StringComparison.Ordinal))
            {
                return text;
            }
        }
        return Encoding.ASCII.GetString(buffer, 0, total);
    }
}
