using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Threading;
using StarCitizenTelemetryBridge.App.ViewModels;
using StarCitizenTelemetryBridge.Core.Security;

namespace StarCitizenTelemetryBridge.App;

public partial class App : Application
{
    private const string MutexName = @"Local\StarCitizenTelemetryBridge_SingleInstance";
    private const string ActivateEventName = @"Local\StarCitizenTelemetryBridge_ActivateWindow";

    private Mutex? _instanceMutex;
    private EventWaitHandle? _activateEvent;
    private CancellationTokenSource? _activationListenerCts;

    public static MainViewModel SharedViewModel { get; internal set; } = null!;

    private void RegisterCrashHandlers()
    {
        DispatcherUnhandledException += OnDispatcherUnhandledException;
        AppDomain.CurrentDomain.UnhandledException += OnDomainUnhandledException;
        TaskScheduler.UnobservedTaskException += OnUnobservedTaskException;
    }

    private void OnDispatcherUnhandledException(object sender, DispatcherUnhandledExceptionEventArgs e)
    {
        _ = WriteRedactedCrashLog("UI DispatcherUnhandledException", e.Exception);
        MessageBox.Show(
            $"An unexpected error occurred:\n{PrivacyScrubber.Scrub(e.Exception.Message, GetActiveSecrets(), scrubLanIps: true)}\n\nDetails were saved to:\n%APPDATA%\\StarCitizenTelemetryBridge\\crash.log",
            "Star Citizen 2 MQTT (SC2M) Error",
            MessageBoxButton.OK,
            MessageBoxImage.Error);
    }

    private void OnDomainUnhandledException(object sender, UnhandledExceptionEventArgs e)
    {
        if (e.ExceptionObject is Exception ex)
        {
            WriteRedactedCrashLog("AppDomain UnhandledException", ex);
        }
    }

    private void OnUnobservedTaskException(object? sender, UnobservedTaskExceptionEventArgs e)
    {
        WriteRedactedCrashLog("TaskScheduler UnobservedTaskException", e.Exception);
    }

    private static string[] GetActiveSecrets()
    {
        var vm = SharedViewModel;
        return vm is null ? [] : [vm.WsToken, vm.MqttPassword];
    }

    internal static string WriteRedactedCrashLog(string source, Exception ex)
    {
        var dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "StarCitizenTelemetryBridge");
        Directory.CreateDirectory(dir);
        var path = Path.Combine(dir, "crash.log");
        var scrubbed = PrivacyScrubber.Scrub(ex.ToString(), GetActiveSecrets(), scrubLanIps: true);
        var entry = $"[{DateTimeOffset.Now:O}] [{source}]\n{scrubbed}\n\n";
        File.AppendAllText(path, entry);
        return path;
    }

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        RegisterCrashHandlers();

        _instanceMutex = new Mutex(initiallyOwned: true, MutexName, out var createdNew);
        if (!createdNew)
        {
            try
            {
                using var ev = EventWaitHandle.OpenExisting(ActivateEventName);
                ev.Set();
            }
            catch
            {
                // Ignore if primary instance is still initializing
            }
            Shutdown(0);
            return;
        }

        _activateEvent = new EventWaitHandle(false, EventResetMode.AutoReset, ActivateEventName);
        SharedViewModel = new MainViewModel();

        var startMinimized = e.Args.Any(a => string.Equals(a, "--minimized", StringComparison.OrdinalIgnoreCase));
        var mainWindow = new MainWindow(SharedViewModel, startMinimized);
        MainWindow = mainWindow;

        _activationListenerCts = new CancellationTokenSource();
        _ = ListenForActivationAsync(mainWindow, _activationListenerCts.Token);

        if (!startMinimized)
        {
            mainWindow.Show();
        }
        else if (SharedViewModel.Settings.IsConfigured())
        {
            await SharedViewModel.StartBridgeAsync();
        }
    }

    private async Task ListenForActivationAsync(MainWindow mainWindow, CancellationToken ct)
    {
        while (!ct.IsCancellationRequested && _activateEvent is not null)
        {
            var signaled = await Task.Run(() => _activateEvent.WaitOne(500), ct);
            if (signaled && !ct.IsCancellationRequested)
            {
                Dispatcher.Invoke(mainWindow.RestoreFromTray);
            }
        }
    }

    protected override async void OnExit(ExitEventArgs e)
    {
        _activationListenerCts?.Cancel();
        if (SharedViewModel is not null)
        {
            await SharedViewModel.DisposeAsync();
        }
        _activateEvent?.Dispose();
        _instanceMutex?.ReleaseMutex();
        _instanceMutex?.Dispose();
        base.OnExit(e);
    }
}
