using System.IO;
using System.Windows;
using System.Windows.Controls;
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
}
