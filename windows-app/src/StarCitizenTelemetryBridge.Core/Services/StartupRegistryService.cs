using Microsoft.Win32;

namespace StarCitizenTelemetryBridge.Core.Services;

public sealed class StartupRegistryService
{
    public const string DefaultRunSubKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    public const string AppValueName = "StarCitizenTelemetryBridge";

    private readonly string _runSubKey;

    public StartupRegistryService(string runSubKey = DefaultRunSubKey)
    {
        _runSubKey = runSubKey;
    }

    public bool IsEnabled()
    {
        using var key = Registry.CurrentUser.OpenSubKey(_runSubKey, writable: false);
        var val = key?.GetValue(AppValueName) as string;
        return !string.IsNullOrWhiteSpace(val);
    }

    public string? GetCommandLine()
    {
        using var key = Registry.CurrentUser.OpenSubKey(_runSubKey, writable: false);
        return key?.GetValue(AppValueName) as string;
    }

    public void SetEnabled(bool enabled, string? executablePath = null)
    {
        using var key = Registry.CurrentUser.CreateSubKey(_runSubKey, writable: true)
            ?? throw new InvalidOperationException($"Unable to open HKCU\\{_runSubKey}.");

        if (!enabled)
        {
            key.DeleteValue(AppValueName, throwOnMissingValue: false);
            return;
        }

        var exe = string.IsNullOrWhiteSpace(executablePath)
            ? Environment.ProcessPath ?? throw new InvalidOperationException("Unable to determine executable path.")
            : Path.GetFullPath(executablePath);
        key.SetValue(AppValueName, $"\"{exe}\" --minimized", RegistryValueKind.String);
    }
}
