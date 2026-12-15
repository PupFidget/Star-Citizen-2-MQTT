using System.Windows.Controls;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class SettingsPage : Page
{
    public SettingsPage()
    {
        DataContext = App.SharedViewModel;
        InitializeComponent();
    }
}
