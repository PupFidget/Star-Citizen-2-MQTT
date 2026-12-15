using System.Net;
using System.Net.Sockets;
using System.Net.WebSockets;
using System.Security.Cryptography.X509Certificates;

namespace StarCitizenTelemetryBridge.Core.Services;

public sealed record ConnectionTestResult(
    bool Success,
    int? HttpStatus,
    string Summary,
    string Detail);

public static class NetworkDiagnosticsService
{
    public static bool IsLoopbackHost(string? host)
    {
        if (string.IsNullOrWhiteSpace(host))
        {
            return false;
        }

        var trimmed = host.Trim().Trim('[', ']');
        if (string.Equals(trimmed, "localhost", StringComparison.OrdinalIgnoreCase))
        {
            return true;
        }

        return IPAddress.TryParse(trimmed, out var ip) && IPAddress.IsLoopback(ip);
    }

    public static bool IsNonLoopbackPlainWs(string? scheme, string? host)
    {
        if (!string.Equals(scheme?.Trim(), "ws", StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        if (string.IsNullOrWhiteSpace(host))
        {
            return false;
        }

        return !IsLoopbackHost(host);
    }

    public static async Task<bool> ProbeLocalGrpcAsync(string target = "127.0.0.1:2942", int timeoutMs = 450, CancellationToken ct = default)
    {
        var (host, port) = ParseHostPort(target, "127.0.0.1", 2942);
        try
        {
            using var client = new TcpClient();
            using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            linkedCts.CancelAfter(Math.Clamp(timeoutMs, 100, 5000));
            await client.ConnectAsync(host, port, linkedCts.Token);
            return client.Connected;
        }
        catch
        {
            return false;
        }
    }

    public static async Task<ConnectionTestResult> TestHomeAssistantWsAsync(
        string wsUrl,
        string? bearerToken,
        string? caCertPath = null,
        CancellationToken ct = default,
        TimeSpan? timeout = null)
    {
        if (!Uri.TryCreate(wsUrl, UriKind.Absolute, out var uri) ||
            (uri.Scheme != "ws" && uri.Scheme != "wss"))
        {
            return new ConnectionTestResult(false, null, "Invalid WebSocket URL", $"Expected ws:// or wss:// URL, got '{wsUrl}'.");
        }

        X509Certificate2Collection? customRoots = null;
        if (uri.Scheme == "wss" && !string.IsNullOrWhiteSpace(caCertPath))
        {
            if (!File.Exists(caCertPath))
            {
                return new ConnectionTestResult(false, null, "CA certificate missing", $"Custom CA file not found: '{caCertPath}'.");
            }

            try
            {
                customRoots = new X509Certificate2Collection();
                customRoots.ImportFromPemFile(caCertPath);
                if (customRoots.Count == 0)
                {
                    return new ConnectionTestResult(false, null, "Invalid CA certificate", "No certificates found in PEM file.");
                }
            }
            catch (Exception ex)
            {
                return new ConnectionTestResult(false, null, "Invalid CA certificate", ex.Message);
            }
        }

        using var ws = new ClientWebSocket();
        ws.Options.KeepAliveInterval = TimeSpan.FromSeconds(5);
        ws.Options.CollectHttpResponseDetails = true;
        if (IsLoopbackHost(uri.Host))
        {
            ws.Options.Proxy = null;
        }
        if (!string.IsNullOrWhiteSpace(bearerToken))
        {
            ws.Options.SetRequestHeader("Authorization", $"Bearer {bearerToken}");
        }

        if (customRoots is not null)
        {
            ws.Options.RemoteCertificateValidationCallback = (_, certificate, _, _) =>
            {
                if (certificate is null)
                {
                    return false;
                }

                using var leaf = X509CertificateLoader.LoadCertificate(certificate.GetRawCertData());
                using var chain = new X509Chain();
                chain.ChainPolicy.TrustMode = X509ChainTrustMode.CustomRootTrust;
                chain.ChainPolicy.CustomTrustStore.AddRange(customRoots);
                chain.ChainPolicy.RevocationMode = X509RevocationMode.NoCheck;
                return chain.Build(leaf);
            };
        }

        using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        linkedCts.CancelAfter(timeout ?? TimeSpan.FromSeconds(10));
        try
        {
            await ws.ConnectAsync(uri, linkedCts.Token);
            if (ws.State == WebSocketState.Open)
            {
                try
                {
                    using var closeCts = new CancellationTokenSource(TimeSpan.FromSeconds(2));
                    await ws.CloseOutputAsync(WebSocketCloseStatus.NormalClosure, "Connection test OK", closeCts.Token);
                }
                catch
                {
                    // Handshake already succeeded; ignore clean-close race from peer.
                }
            }
            return new ConnectionTestResult(true, 101, "Connected and authenticated", $"Successfully completed WebSocket handshake with {uri.Host}:{uri.Port}.");
        }
        catch (WebSocketException ex)
        {
            var statusCode = ws.HttpStatusCode != 0 ? (int?)ws.HttpStatusCode : null;
            var fullText = ex.ToString();
            if (statusCode == 401 || fullText.Contains("401", StringComparison.Ordinal))
            {
                return new ConnectionTestResult(false, 401, "Authentication rejected (HTTP 401)", "Bearer token does not match the ws_token configured in the Home Assistant App.");
            }
            if (statusCode == 429 || fullText.Contains("429", StringComparison.Ordinal))
            {
                return new ConnectionTestResult(false, 429, "Rate limited (HTTP 429)", "Too many failed token attempts; wait a few seconds before retrying.");
            }
            return new ConnectionTestResult(false, statusCode, "WebSocket handshake failed", ex.InnerException?.Message ?? ex.Message);
        }
        catch (Exception ex)
        {
            return new ConnectionTestResult(false, null, "Unable to reach Home Assistant App", ex.Message);
        }
    }

    private static (string Host, int Port) ParseHostPort(string target, string defaultHost, int defaultPort)
    {
        if (string.IsNullOrWhiteSpace(target))
        {
            return (defaultHost, defaultPort);
        }

        var idx = target.LastIndexOf(':');
        if (idx > 0 && int.TryParse(target[(idx + 1)..], out var port) && port is >= 1 and <= 65535)
        {
            return (target[..idx].Trim('[', ']'), port);
        }

        return (target.Trim('[', ']'), defaultPort);
    }
}
