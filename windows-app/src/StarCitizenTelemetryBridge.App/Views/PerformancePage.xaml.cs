using System.Windows;
using System.Windows.Controls;
using StarCitizenTelemetryBridge.App.ViewModels;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class PerformancePage : Page
{
    private readonly MainViewModel _vm;

    public PerformancePage()
    {
        _vm = App.SharedViewModel;
        DataContext = _vm;
        InitializeComponent();
    }

    private void Preset1Hz_Click(object sender, RoutedEventArgs e) => _vm.SetPresetRate(1.0);
    private void Preset5Hz_Click(object sender, RoutedEventArgs e) => _vm.SetPresetRate(5.0);
    private void Preset10Hz_Click(object sender, RoutedEventArgs e) => _vm.SetPresetRate(10.0);
    private void Preset20Hz_Click(object sender, RoutedEventArgs e) => _vm.SetPresetRate(20.0);
}
