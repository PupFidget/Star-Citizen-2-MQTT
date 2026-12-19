using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;

namespace StarCitizenTelemetryBridge.Core.Services;

public sealed record UserCfgStatus(
    bool DirectoryValid,
    bool Exists,
    bool TelemetryEnabled,
    bool TriggerActionsEnabled,
    string FilePath,
    string? Error = null,
    bool DebugDisplayInfoEnabled = false);

public static partial class UserCfgService
{
    public const string TelemetryKey = "server.game.telemetry.enabled";
    public const string TriggerActionsKey = "server.game.telemetry.trigger.actions.enabled";
    public const string DebugDisplayInfoKey = "server.game.telemetry.debug.displayinfo";
    private static readonly string[] Channels = ["LIVE", "PTU", "EPTU", "TECH-PREVIEW"];

    [GeneratedRegex(@"^\s*([A-Za-z0-9_.-]+)\s*=\s*(.+?)\s*(?:#.*)?$", RegexOptions.Compiled)]
    private static partial Regex CfgLineRegex();

    public static IReadOnlyList<string> DetectChannelDirectories(IEnumerable<string>? extraSearchRoots = null)
    {
        var found = new List<string>();
        var roots = new List<string>();

        if (extraSearchRoots is not null)
        {
            roots.AddRange(extraSearchRoots.Where(r => !string.IsNullOrWhiteSpace(r)));
        }
        else
        {
            foreach (var drive in DriveInfo.GetDrives())
            {
                if (drive.DriveType != DriveType.Fixed || !drive.IsReady)
                {
                    continue;
                }

                var root = drive.RootDirectory.FullName;
                roots.Add(Path.Combine(root, "Program Files", "Roberts Space Industries", "StarCitizen"));
                roots.Add(Path.Combine(root, "Roberts Space Industries", "StarCitizen"));
                roots.Add(Path.Combine(root, "Games", "StarCitizen"));
            }
        }

        foreach (var root in roots.Distinct(StringComparer.OrdinalIgnoreCase))
        {
            if (!Directory.Exists(root))
            {
                continue;
            }

            foreach (var channel in Channels)
            {
                var candidate = Path.Combine(root, channel);
                if (Directory.Exists(candidate) && !IsReparsePoint(candidate))
                {
                    found.Add(Path.GetFullPath(candidate));
                }
            }
        }

        return found;
    }

    public static UserCfgStatus ReadStatus(string? channelDir)
    {
        if (string.IsNullOrWhiteSpace(channelDir))
        {
            return new UserCfgStatus(false, false, false, false, "", "No Star Citizen channel directory selected.");
        }

        var fullDir = Path.GetFullPath(channelDir.Trim());
        if (!Directory.Exists(fullDir))
        {
            return new UserCfgStatus(false, false, false, false, Path.Combine(fullDir, "USER.cfg"), "Selected channel directory does not exist.");
        }

        if (IsReparsePoint(fullDir))
        {
            return new UserCfgStatus(false, false, false, false, Path.Combine(fullDir, "USER.cfg"), "Refusing symlink/reparse point directory for safety.");
        }

        var cfgPath = ResolveSafeUserCfgPath(fullDir, "USER.cfg");
        if (!File.Exists(cfgPath))
        {
            return new UserCfgStatus(true, false, false, false, cfgPath);
        }

        if (IsReparsePoint(cfgPath))
        {
            return new UserCfgStatus(false, true, false, false, cfgPath, "Refusing symlink/reparse point USER.cfg file.");
        }

        var telemetryEnabled = false;
        var actionsEnabled = false;
        var debugDisplayInfoEnabled = false;
        foreach (var line in File.ReadAllLines(cfgPath))
        {
            var match = CfgLineRegex().Match(line);
            if (!match.Success)
            {
                continue;
            }

            var key = match.Groups[1].Value;
            var val = match.Groups[2].Value.Trim();
            if (string.Equals(key, TelemetryKey, StringComparison.OrdinalIgnoreCase))
            {
                telemetryEnabled = val is "1" or "true";
            }
            else if (string.Equals(key, TriggerActionsKey, StringComparison.OrdinalIgnoreCase))
            {
                actionsEnabled = val is "1" or "true";
            }
            else if (string.Equals(key, DebugDisplayInfoKey, StringComparison.OrdinalIgnoreCase))
            {
                debugDisplayInfoEnabled = val is "1" or "true";
            }
        }

        return new UserCfgStatus(true, true, telemetryEnabled, actionsEnabled, cfgPath, DebugDisplayInfoEnabled: debugDisplayInfoEnabled);
    }

    public static UserCfgStatus ApplyTelemetrySettings(
        string channelDir,
        bool telemetryEnabled,
        bool triggerActionsEnabled,
        bool debugDisplayInfoEnabled = false)
    {
        if (string.IsNullOrWhiteSpace(channelDir))
        {
            throw new ArgumentException("Channel directory cannot be empty.", nameof(channelDir));
        }

        var fullDir = Path.GetFullPath(channelDir.Trim());
        if (!Directory.Exists(fullDir))
        {
            throw new DirectoryNotFoundException($"Star Citizen channel directory not found: '{fullDir}'.");
        }
        if (IsReparsePoint(fullDir))
        {
            throw new IOException($"Refusing symlink/reparse point channel directory '{fullDir}'.");
        }

        var cfgPath = ResolveSafeUserCfgPath(fullDir, "USER.cfg");
        var bakPath = ResolveSafeUserCfgPath(fullDir, "USER.cfg.bak");

        var lines = new List<string>();
        if (File.Exists(cfgPath))
        {
            if (IsReparsePoint(cfgPath))
            {
                throw new IOException($"Refusing symlink/reparse point '{cfgPath}'.");
            }

            if (File.Exists(bakPath) && IsReparsePoint(bakPath))
            {
                throw new IOException($"Refusing symlink/reparse point '{bakPath}'.");
            }

            File.Copy(cfgPath, bakPath, overwrite: true);
            lines.AddRange(File.ReadAllLines(cfgPath));
        }

        var telemetryValue = telemetryEnabled ? "1" : "0";
        var actionsValue = triggerActionsEnabled ? "1" : "0";
        var debugValue = debugDisplayInfoEnabled ? "1" : "0";
        var sawTelemetry = false;
        var sawActions = false;
        var sawDebug = false;

        for (var i = 0; i < lines.Count; i++)
        {
            var match = CfgLineRegex().Match(lines[i]);
            if (!match.Success)
            {
                continue;
            }

            var key = match.Groups[1].Value;
            if (string.Equals(key, TelemetryKey, StringComparison.OrdinalIgnoreCase))
            {
                lines[i] = $"{TelemetryKey} = {telemetryValue}";
                sawTelemetry = true;
            }
            else if (string.Equals(key, TriggerActionsKey, StringComparison.OrdinalIgnoreCase))
            {
                lines[i] = $"{TriggerActionsKey} = {actionsValue}";
                sawActions = true;
            }
            else if (string.Equals(key, DebugDisplayInfoKey, StringComparison.OrdinalIgnoreCase))
            {
                lines[i] = $"{DebugDisplayInfoKey} = {debugValue}";
                sawDebug = true;
            }
        }

        if (!sawTelemetry)
        {
            lines.Add($"{TelemetryKey} = {telemetryValue}");
        }
        if (!sawActions)
        {
            lines.Add($"{TriggerActionsKey} = {actionsValue}");
        }
        if (!sawDebug)
        {
            lines.Add($"{DebugDisplayInfoKey} = {debugValue}");
        }

        var tempPath = Path.Combine(fullDir, $"USER.cfg.{Guid.NewGuid():N}.tmp");
        File.WriteAllLines(tempPath, lines, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        File.Move(tempPath, cfgPath, overwrite: true);

        return ReadStatus(fullDir);
    }

    public static IReadOnlyList<string> GetRunningStarCitizenProcesses()
    {
        var running = new List<string>();
        foreach (var procName in new[] { "StarCitizen", "RSI Launcher" })
        {
            try
            {
                var procs = Process.GetProcessesByName(procName);
                if (procs.Length > 0)
                {
                    running.Add($"{procName}.exe");
                }
                foreach (var p in procs)
                {
                    p.Dispose();
                }
            }
            catch
            {
                // Ignore transient process inspection errors
            }
        }
        return running;
    }

    private static string ResolveSafeUserCfgPath(string fullDir, string fileName)
    {
        if (fileName is not ("USER.cfg" or "USER.cfg.bak"))
        {
            throw new ArgumentException($"Invalid config filename '{fileName}'.", nameof(fileName));
        }

        var combined = Path.GetFullPath(Path.Combine(fullDir, fileName));
        var normalizedDir = fullDir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;
        if (!combined.StartsWith(normalizedDir, StringComparison.OrdinalIgnoreCase))
        {
            throw new IOException($"Resolved path '{combined}' escaped channel directory '{fullDir}'.");
        }
        return combined;
    }

    private static bool IsReparsePoint(string path)
    {
        var attrs = File.GetAttributes(path);
        return attrs.HasFlag(FileAttributes.ReparsePoint);
    }
}
