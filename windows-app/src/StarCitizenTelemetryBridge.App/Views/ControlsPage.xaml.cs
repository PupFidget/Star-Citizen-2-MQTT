using System.Windows.Controls;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class ControlsPage : Page
{
    public ControlsPage()
    {
        DataContext = App.SharedViewModel;
        InitializeComponent();
    }
}
