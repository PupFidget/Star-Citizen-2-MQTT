using System.Windows.Controls;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class SensorsPage : Page
{
    public SensorsPage()
    {
        DataContext = App.SharedViewModel;
        InitializeComponent();
    }
}
