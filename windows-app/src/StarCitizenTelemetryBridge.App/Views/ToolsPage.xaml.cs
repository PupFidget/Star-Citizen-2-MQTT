using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Win32;
using StarCitizenTelemetryBridge.App.ViewModels;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class ToolsPage : Page
{
    private readonly MainViewModel _vm;

    public ToolsPage()
    {
        _vm = App.SharedViewModel;
        DataContext = _vm;
        InitializeComponent();
    }

    private void BrowseRecord_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new SaveFileDialog
        {
            Title = "Save Telemetry Capture (.jsonl)",
            Filter = "JSON Lines (*.jsonl)|*.jsonl",
            FileName = $"sc_telemetry_{DateTime.Now:yyyyMMdd_HHmmss}.jsonl",
        };
        if (dlg.ShowDialog() == true)
        {
            _vm.RecordPath = dlg.FileName;
        }
    }

    private void BrowseReplay_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Select Recorded Telemetry Capture (.jsonl)",
            Filter = "JSON Lines (*.jsonl)|*.jsonl|All files (*.*)|*.*",
        };
        if (dlg.ShowDialog() == true)
        {
            _vm.ReplayPath = dlg.FileName;
        }
    }

    private void ExportConfig_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new SaveFileDialog
        {
            Title = "Export Redacted Settings",
            Filter = "JSON files (*.json)|*.json",
            FileName = "sc_telemetry_bridge_settings.json",
        };
        if (dlg.ShowDialog() == true)
        {
            File.WriteAllText(dlg.FileName, _vm.ExportRedactedSettingsJson());
            _vm.SaveFeedbackMessage = "Exported redacted settings JSON (secrets stripped).";
        }
    }

    private void ImportConfig_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Import Settings JSON",
            Filter = "JSON files (*.json)|*.json",
        };
        if (dlg.ShowDialog() == true)
        {
            _vm.ImportSettingsFromJson(File.ReadAllText(dlg.FileName));
        }
    }

    private void LogListBox_PreviewMouseWheel(object sender, MouseWheelEventArgs e)
    {
        var innerScroll = FindScrollViewer(LogListBox);
        var atBoundary = innerScroll is null
            || innerScroll.ScrollableHeight <= 0
            || (e.Delta > 0 && innerScroll.VerticalOffset <= 0)
            || (e.Delta < 0 && innerScroll.VerticalOffset >= innerScroll.ScrollableHeight);

        if (atBoundary)
        {
            e.Handled = true;
            PageScrollViewer.ScrollToVerticalOffset(PageScrollViewer.VerticalOffset - e.Delta);
        }
    }

    private static ScrollViewer? FindScrollViewer(DependencyObject root)
    {
        var count = VisualTreeHelper.GetChildrenCount(root);
        for (var i = 0; i < count; i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is ScrollViewer sv)
            {
                return sv;
            }
            var nested = FindScrollViewer(child);
            if (nested is not null)
            {
                return nested;
            }
        }
        return null;
    }
}
