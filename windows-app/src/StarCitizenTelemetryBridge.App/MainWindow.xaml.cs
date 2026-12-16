using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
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
            DisableOuterNavigationScrollViewer();
            RootNavigation.Navigate(typeof(HomePage));
            if (startMinimized)
            {
                Hide();
            }
        };
        RootNavigation.Navigated += (_, _) => Dispatcher.BeginInvoke(DisableOuterNavigationScrollViewer);
    }

    internal void DisableOuterNavigationScrollViewer()
    {
        var presenter = FindDescendant<NavigationViewContentPresenter>(RootNavigation);
        if (presenter is null)
        {
            return;
        }

        // Disable any outer ScrollViewer/DynamicScrollViewer wrapping NavigationViewContentPresenter
        // so each Page's own ScrollViewer receives bounded viewport height and mouse-wheel events.
        DependencyObject? current = VisualTreeHelper.GetParent(presenter);
        while (current is not null && !ReferenceEquals(current, RootNavigation))
        {
            if (current is ScrollViewer outerSv)
            {
                outerSv.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;
                outerSv.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled;
            }
            current = VisualTreeHelper.GetParent(current);
        }

        // Also guard against a DynamicScrollViewer generated inside the presenter's own template.
        var innerDyn = FindDescendant<DynamicScrollViewer>(presenter);
        if (innerDyn is not null && !IsInsidePage(innerDyn))
        {
            innerDyn.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;
            innerDyn.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled;
        }
    }

    private static bool IsInsidePage(DependencyObject obj)
    {
        DependencyObject? cur = VisualTreeHelper.GetParent(obj);
        while (cur is not null)
        {
            if (cur is Page)
            {
                return true;
            }
            cur = VisualTreeHelper.GetParent(cur);
        }
        return false;
    }

    private static T? FindDescendant<T>(DependencyObject root) where T : DependencyObject
    {
        var count = VisualTreeHelper.GetChildrenCount(root);
        for (var i = 0; i < count; i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is T match)
            {
                return match;
            }
            var nested = FindDescendant<T>(child);
            if (nested is not null)
            {
                return nested;
            }
        }
        return null;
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
