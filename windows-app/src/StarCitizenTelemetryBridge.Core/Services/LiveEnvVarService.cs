using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace StarCitizenTelemetryBridge.Core.Services;

public sealed class LiveEnvVarService
{
    public const string VarName = "GRPC_CLIENT_SERVER_ENABLED";
    private const string DefaultRegistrySubKey = @"Environment";

    private readonly string _registrySubKey;
    private readonly bool _broadcastChanges;

    public LiveEnvVarService(string registrySubKey = DefaultRegistrySubKey, bool broadcastChanges = true)
    {
        _registrySubKey = registrySubKey;
        _broadcastChanges = broadcastChanges;
    }

    public bool IsEnabled()
    {
        using var key = Registry.CurrentUser.OpenSubKey(_registrySubKey, writable: false);
        var raw = key?.GetValue(VarName) as string;
        if (string.IsNullOrWhiteSpace(raw))
        {
            return false;
        }

        return raw.Trim().ToLowerInvariant() is "1" or "true" or "yes" or "on";
    }

    public string? GetRawValue()
    {
        using var key = Registry.CurrentUser.OpenSubKey(_registrySubKey, writable: false);
        return key?.GetValue(VarName) as string;
    }

    public void SetEnabled(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(_registrySubKey, writable: true)
            ?? throw new InvalidOperationException($"Unable to open HKCU\\{_registrySubKey}.");

        if (enabled)
        {
            key.SetValue(VarName, "true", RegistryValueKind.String);
        }
        else
        {
            key.DeleteValue(VarName, throwOnMissingValue: false);
        }

        if (_broadcastChanges)
        {
            BroadcastEnvironmentChange();
        }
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

    private static void BroadcastEnvironmentChange()
    {
        const nint hwndBroadcast = 0xFFFF;
        const uint wmSettingChange = 0x001A;
        const uint smtoAbortIfHung = 0x0002;
        SendMessageTimeoutW(hwndBroadcast, wmSettingChange, 0, "Environment", smtoAbortIfHung, 1000, out _);
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern nint SendMessageTimeoutW(
        nint hWnd,
        uint msg,
        nuint wParam,
        string lParam,
        uint fuFlags,
        uint uTimeout,
        out nuint lpdwResult);
}
