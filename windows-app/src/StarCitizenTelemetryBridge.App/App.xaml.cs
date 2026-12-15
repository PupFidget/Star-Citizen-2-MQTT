using System.Threading;
using System.Windows;
using StarCitizenTelemetryBridge.App.ViewModels;

namespace StarCitizenTelemetryBridge.App;

public partial class App : Application
{
    private const string MutexName = @"Local\StarCitizenTelemetryBridge_SingleInstance";
    private const string ActivateEventName = @"Local\StarCitizenTelemetryBridge_ActivateWindow";

    private Mutex? _instanceMutex;
    private EventWaitHandle? _activateEvent;
    private CancellationTokenSource? _activationListenerCts;

    public static MainViewModel SharedViewModel { get; private set; } = null!;

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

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
