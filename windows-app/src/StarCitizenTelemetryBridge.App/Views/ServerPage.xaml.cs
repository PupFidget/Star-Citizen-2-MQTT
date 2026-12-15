using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;
using StarCitizenTelemetryBridge.App.ViewModels;

namespace StarCitizenTelemetryBridge.App.Views;

public partial class ServerPage : Page
{
    private readonly MainViewModel _vm;

    public ServerPage()
    {
        _vm = App.SharedViewModel;
        DataContext = _vm;
        InitializeComponent();
    }

    private void BrowseChannelDir_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog
        {
            Title = "Select Star Citizen Channel Folder (e.g. LIVE, PTU, EPTU)",
        };
        if (dlg.ShowDialog() == true)
        {
            _vm.SelectedChannelDir = dlg.FolderName;
        }
    }

    private void BrowseCaCert_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Select Custom CA Certificate (PEM)",
            Filter = "PEM Certificates (*.pem;*.crt;*.cer)|*.pem;*.crt;*.cer|All files (*.*)|*.*",
        };
        if (dlg.ShowDialog() == true)
        {
            _vm.WsCaCertPath = dlg.FileName;
        }
    }
}
