using System.ComponentModel;
using System.Windows;
using StarCitizenTelemetryBridge.App.ViewModels;
using StarCitizenTelemetryBridge.App.Views;
using Wpf.Ui.Appearance;
using Wpf.Ui.Controls;

namespace StarCitizenTelemetryBridge.App;

public partial class MainWindow : FluentWindow
{
    private readonly MainViewModel _vm;
    private bool _allowExit;

    public MainWindow(MainViewModel viewModel, bool startMinimized = false)
    {
        _vm = viewModel;
        DataContext = _vm;
        InitializeComponent();

        SystemThemeWatcher.Watch(this);
        Loaded += (_, _) =>
        {
            RootNavigation.Navigate(typeof(HomePage));
            if (startMinimized)
            {
                Hide();
            }
        };
    }

    public void RestoreFromTray()
    {
        Show();
        if (WindowState == WindowState.Minimized)
        {
            WindowState = WindowState.Normal;
        }
        Activate();
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        if (!_allowExit && _vm.MinimizeToTrayOnClose)
        {
            e.Cancel = true;
            Hide();
            return;
        }
        base.OnClosing(e);
    }

    private void TrayIcon_LeftClick(Wpf.Ui.Tray.Controls.NotifyIcon sender, RoutedEventArgs e)
        => RestoreFromTray();

    private void TrayOpen_Click(object sender, RoutedEventArgs e)
        => RestoreFromTray();

    private async void TrayToggleBridge_Click(object sender, RoutedEventArgs e)
        => await _vm.ToggleBridgeAsync();

    private async void TrayToggleMock_Click(object sender, RoutedEventArgs e)
        => await _vm.ToggleMockModeAsync();

    private void TrayExit_Click(object sender, RoutedEventArgs e)
    {
        _allowExit = true;
        Close();
        Application.Current.Shutdown();
    }
}
