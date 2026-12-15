using System.Windows.Controls;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class HomePage : Page
{
    public HomePage()
    {
        DataContext = App.SharedViewModel;
        InitializeComponent();
    }
}
