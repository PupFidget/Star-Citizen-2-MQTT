using System.Diagnostics;
using System.Text;
using System.Text.Json;
using StarCitizenTelemetryBridge.Core.Models;
using StarCitizenTelemetryBridge.Core.Security;

namespace StarCitizenTelemetryBridge.Core.Services;

public sealed record WorkerLaunchSpec(
    string ExecutablePath,
    IReadOnlyList<string> Arguments,
    string WorkingDirectory,
    bool IsBundledWorker);

public sealed record WorkerStatusEvent(
    bool Running,
    bool GameConnected,
    bool GameSpawned,
    string PatchMode,
    bool ActionsSupported,
    string SourceMode,
    bool WsConnected,
    bool MqttConnected,
    double FrameRateHz,
    bool WsTlsWarning,
    string? Error,
    string ConnectionState = "disconnected",
    string SdkVersion = "sc-5.0.4",
    string? AuthError = null);

public sealed record WorkerLogEvent(
    string Level,
    string Logger,
    string Message);

public sealed class BridgeWorkerClient : IAsyncDisposable
{
    private readonly string _baseDir;
    private readonly SemaphoreSlim _writeLock = new(1, 1);
    private Process? _process;
    private CancellationTokenSource? _readCts;
    private Task? _stdoutTask;
    private Task? _stderrTask;
    private string[] _activeSecrets = [];
    private bool _scrubLanIps;
    private readonly object _lanMapLock = new();
    private readonly Dictionary<string, string> _lanIpMap = new(StringComparer.OrdinalIgnoreCase);

    public BridgeWorkerClient(string? baseDir = null)
    {
        _baseDir = string.IsNullOrWhiteSpace(baseDir) ? AppContext.BaseDirectory : Path.GetFullPath(baseDir);
    }

    public bool IsRunning => _process is { HasExited: false };

    public event Action<WorkerStatusEvent>? StatusReceived;
    public event Action<WorkerLogEvent>? LogReceived;
    public event Action<int>? WorkerExited;

    /// <summary>
    /// Resolves the bundled worker strictly under AppContext.BaseDirectory (rejecting symlinks/path escape),
    /// or falls back to the repo's pc-bridge Python venv in local developer builds.
    /// </summary>
    public static WorkerLaunchSpec ResolveLaunchSpec(string? baseDir = null)
    {
        var root = Path.GetFullPath(string.IsNullOrWhiteSpace(baseDir) ? AppContext.BaseDirectory : baseDir);
        var normalizedRoot = root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;

        var bundledExe = Path.GetFullPath(Path.Combine(root, "bridge", "sc-bridge-worker.exe"));
        EnsureSafeChildBinary(bundledExe, normalizedRoot);
        if (File.Exists(bundledExe))
        {
            return new WorkerLaunchSpec(
                bundledExe,
                ["--ipc-stdio"],
                Path.GetDirectoryName(bundledExe)!,
                IsBundledWorker: true);
        }

        // Local development fallback when running directly from windows-app/src/.../bin/...
        var dir = new DirectoryInfo(root);
        while (dir is not null)
        {
            var bridgeDir = Path.Combine(dir.FullName, "pc-bridge");
            var venvPy = Path.Combine(bridgeDir, ".venv", "Scripts", "python.exe");
            if (Directory.Exists(bridgeDir) && File.Exists(venvPy))
            {
                if (File.GetAttributes(venvPy).HasFlag(FileAttributes.ReparsePoint))
                {
                    throw new IOException($"Refusing symlinked Python executable '{venvPy}'.");
                }
                return new WorkerLaunchSpec(
                    Path.GetFullPath(venvPy),
                    ["-m", "sc_bridge.cli", "--ipc-stdio"],
                    Path.GetFullPath(bridgeDir),
                    IsBundledWorker: false);
            }
            dir = dir.Parent;
        }

        throw new FileNotFoundException(
            $"Bundled worker not found at '{bundledExe}' and no development pc-bridge/.venv was found.");
    }

    public static void EnsureSafeChildBinary(string candidatePath, string allowedRootPrefix)
    {
        var full = Path.GetFullPath(candidatePath);
        if (!full.StartsWith(allowedRootPrefix, StringComparison.OrdinalIgnoreCase))
        {
            throw new UnauthorizedAccessException($"Worker path '{full}' escapes allowed directory '{allowedRootPrefix}'.");
        }

        if (File.Exists(full) && File.GetAttributes(full).HasFlag(FileAttributes.ReparsePoint))
        {
            throw new IOException($"Refusing symlink/reparse point worker binary '{full}'.");
        }
    }

    public async Task StartAsync(AppSettings settings, CancellationToken ct = default)
    {
        ArgumentNullException.ThrowIfNull(settings);
        _activeSecrets = [settings.WsToken, settings.MqttPassword, settings.TelemetryPassphrase];
        _scrubLanIps = settings.ScrubLanIpsInLogs;

        if (!IsRunning)
        {
            var spec = ResolveLaunchSpec(_baseDir);
            var psi = new ProcessStartInfo
            {
                FileName = spec.ExecutablePath,
                WorkingDirectory = spec.WorkingDirectory,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardInputEncoding = new UTF8Encoding(false),
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            psi.Environment["PYTHONUNBUFFERED"] = "1";
            psi.Environment["PYTHONUTF8"] = "1";
            foreach (var arg in spec.Arguments)
            {
                psi.ArgumentList.Add(arg);
            }

            var proc = new Process { StartInfo = psi, EnableRaisingEvents = true };
            proc.Exited += (_, _) =>
            {
                var exitCode = 0;
                try { exitCode = proc.ExitCode; } catch { }
                WorkerExited?.Invoke(exitCode);
            };

            if (!proc.Start())
            {
                throw new InvalidOperationException("Failed to start pc-bridge worker process.");
            }

            _process = proc;
            _readCts = new CancellationTokenSource();
            _stdoutTask = Task.Run(() => ReadStdoutLoopAsync(proc, _readCts.Token));
            _stderrTask = Task.Run(() => ReadStderrLoopAsync(proc, _readCts.Token));
        }

        await SendCommandAsync("start", BuildWorkerConfigDict(settings), ct);
    }

    public async Task UpdateConfigAsync(AppSettings settings, CancellationToken ct = default)
    {
        ArgumentNullException.ThrowIfNull(settings);
        _activeSecrets = [settings.WsToken, settings.MqttPassword, settings.TelemetryPassphrase];
        _scrubLanIps = settings.ScrubLanIpsInLogs;
        if (!IsRunning)
        {
            return;
        }
        await SendCommandAsync("update_config", BuildWorkerConfigDict(settings), ct);
    }

    public async Task StopBridgeAsync(CancellationToken ct = default)
    {
        if (!IsRunning)
        {
            return;
        }
        await SendCommandAsync("stop_bridge", null, ct);
    }

    public async Task StopWorkerAsync()
    {
        var proc = _process;
        _process = null;
        if (proc is null)
        {
            return;
        }

        try
        {
            if (!proc.HasExited)
            {
                try
                {
                    await SendCommandAsync("stop", null, CancellationToken.None);
                }
                catch
                {
                    // Ignore write failures during shutdown
                }

                using var waitCts = new CancellationTokenSource(TimeSpan.FromSeconds(4));
                try
                {
                    await proc.WaitForExitAsync(waitCts.Token);
                }
                catch (OperationCanceledException)
                {
                    try { proc.Kill(entireProcessTree: true); } catch { }
                }
            }
        }
        finally
        {
            _readCts?.Cancel();
            if (_stdoutTask is not null)
            {
                try { await _stdoutTask; } catch { }
            }
            if (_stderrTask is not null)
            {
                try { await _stderrTask; } catch { }
            }
            _readCts?.Dispose();
            _readCts = null;
            proc.Dispose();
        }
    }

    public static Dictionary<string, object?> BuildWorkerConfigDict(AppSettings s)
    {
        return new Dictionary<string, object?>
        {
            ["mock"] = s.MockMode,
            ["mock_hz"] = s.MockHz,
            ["mock_scenario"] = s.MockScenario,
            ["transport"] = s.Transport,
            ["ws_url"] = s.BuildWsUrl(),
            ["ws_token"] = s.WsToken,
            ["ws_ca_cert"] = string.IsNullOrWhiteSpace(s.WsCaCertPath) ? null : s.WsCaCertPath,
            ["max_hz"] = s.MaxHz,
            ["expose_uec_balance"] = s.ExposeUecBalance,
            ["expose_player_name"] = s.ExposePlayerName,
            ["strip_entity_ids"] = s.StripEntityIds,
            ["gravity_deadband"] = s.GravityDeadband,
            ["mqtt_host"] = s.MqttHost,
            ["mqtt_port"] = s.MqttPort,
            ["mqtt_user"] = s.MqttUser,
            ["mqtt_password"] = s.MqttPassword,
            ["mqtt_ssl"] = s.MqttSsl,
            ["grpc_target"] = s.GrpcTarget,
            ["telemetry_passphrase"] = s.TelemetryPassphrase,
            ["spawn_timeout_seconds"] = s.SpawnTimeoutSeconds,
            ["record_path"] = string.IsNullOrWhiteSpace(s.RecordPath) ? null : s.RecordPath,
            ["replay_path"] = string.IsNullOrWhiteSpace(s.ReplayPath) ? null : s.ReplayPath,
            ["replay_speed"] = s.ReplaySpeed,
            ["redact_pii"] = s.RedactPii,
            ["disabled_sensors"] = s.DisabledSensors,
            ["disabled_controls"] = s.DisabledControls,
            ["scrub_lan_ips"] = s.ScrubLanIpsInLogs,
            ["log_level"] = s.LogLevel,
        };
    }

    private async Task SendCommandAsync(string cmd, Dictionary<string, object?>? config, CancellationToken ct)
    {
        var proc = _process;
        if (proc is null || proc.HasExited)
        {
            throw new InvalidOperationException("Worker process is not running.");
        }

        var payload = new Dictionary<string, object?> { ["cmd"] = cmd };
        if (config is not null)
        {
            payload["config"] = config;
        }

        var jsonLine = JsonSerializer.Serialize(payload);
        await _writeLock.WaitAsync(ct);
        try
        {
            await proc.StandardInput.WriteLineAsync(jsonLine.AsMemory(), ct);
            await proc.StandardInput.FlushAsync(ct);
        }
        finally
        {
            _writeLock.Release();
        }
    }

    private async Task ReadStdoutLoopAsync(Process proc, CancellationToken ct)
    {
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var line = await proc.StandardOutput.ReadLineAsync(ct);
                if (line is null)
                {
                    break;
                }
                if (string.IsNullOrWhiteSpace(line))
                {
                    continue;
                }
                HandleStdoutJsonLine(line);
            }
        }
        catch (OperationCanceledException)
        {
            // Expected on shutdown
        }
        catch (Exception ex)
        {
            LogReceived?.Invoke(new WorkerLogEvent("ERROR", "BridgeWorkerClient", ScrubWorkerText(ex.Message)));
        }
    }

    private string ScrubWorkerText(string? text)
    {
        lock (_lanMapLock)
        {
            return PrivacyScrubber.Scrub(
                text,
                _activeSecrets,
                scrubLanIps: _scrubLanIps,
                lanIpMap: _lanIpMap);
        }
    }

    private async Task ReadStderrLoopAsync(Process proc, CancellationToken ct)
    {
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var line = await proc.StandardError.ReadLineAsync(ct);
                if (line is null)
                {
                    break;
                }
                if (!string.IsNullOrWhiteSpace(line))
                {
                    LogReceived?.Invoke(new WorkerLogEvent("WARNING", "pc-bridge.stderr", ScrubWorkerText(line)));
                }
            }
        }
        catch (OperationCanceledException)
        {
            // Expected on shutdown
        }
        catch
        {
            // Ignore shutdown stream exceptions
        }
    }

    private void HandleStdoutJsonLine(string line)
    {
        try
        {
            using var doc = JsonDocument.Parse(line);
            var root = doc.RootElement;
            var evType = root.TryGetProperty("event", out var evProp) ? evProp.GetString() : null;

            if (evType == "status")
            {
                var status = new WorkerStatusEvent(
                    Running: root.TryGetProperty("running", out var p1) && p1.GetBoolean(),
                    GameConnected: root.TryGetProperty("game_connected", out var p2) && p2.GetBoolean(),
                    GameSpawned: root.TryGetProperty("game_spawned", out var p3) && p3.GetBoolean(),
                    PatchMode: root.TryGetProperty("patch_mode", out var p4) ? (p4.GetString() ?? "unknown") : "unknown",
                    ActionsSupported: root.TryGetProperty("actions_supported", out var p5) && p5.GetBoolean(),
                    SourceMode: root.TryGetProperty("source_mode", out var p6) ? (p6.GetString() ?? "live") : "live",
                    WsConnected: root.TryGetProperty("ws_connected", out var p7) && p7.GetBoolean(),
                    MqttConnected: root.TryGetProperty("mqtt_connected", out var p8) && p8.GetBoolean(),
                    FrameRateHz: root.TryGetProperty("frame_rate_hz", out var p9) ? p9.GetDouble() : 0.0,
                    WsTlsWarning: root.TryGetProperty("ws_tls_warning", out var p10) && p10.GetBoolean(),
                    Error: root.TryGetProperty("error", out var p11) && p11.ValueKind == JsonValueKind.String
                        ? ScrubWorkerText(p11.GetString())
                        : null,
                    ConnectionState: root.TryGetProperty("connection_state", out var p12) && p12.ValueKind == JsonValueKind.String
                        ? (p12.GetString() ?? "disconnected")
                        : "disconnected",
                    SdkVersion: root.TryGetProperty("sdk_version", out var p13) && p13.ValueKind == JsonValueKind.String
                        ? (p13.GetString() ?? "sc-5.0.4")
                        : "sc-5.0.4",
                    AuthError: root.TryGetProperty("auth_error", out var p14) && p14.ValueKind == JsonValueKind.String
                        ? ScrubWorkerText(p14.GetString())
                        : null);
                StatusReceived?.Invoke(status);
            }
            else if (evType == "log")
            {
                var level = root.TryGetProperty("level", out var l1) ? (l1.GetString() ?? "INFO") : "INFO";
                var logger = root.TryGetProperty("logger", out var l2) ? (l2.GetString() ?? "pc-bridge") : "pc-bridge";
                var msg = root.TryGetProperty("message", out var l3) ? (l3.GetString() ?? "") : "";
                LogReceived?.Invoke(new WorkerLogEvent(level, logger, ScrubWorkerText(msg)));
            }
            else if (evType == "error")
            {
                var msg = root.TryGetProperty("message", out var e1) ? (e1.GetString() ?? "") : "";
                LogReceived?.Invoke(new WorkerLogEvent("ERROR", "pc-bridge.ipc", ScrubWorkerText(msg)));
            }
        }
        catch
        {
            LogReceived?.Invoke(new WorkerLogEvent("INFO", "pc-bridge.raw", ScrubWorkerText(line)));
        }
    }

    public async ValueTask DisposeAsync()
    {
        await StopWorkerAsync();
        _writeLock.Dispose();
    }
}
