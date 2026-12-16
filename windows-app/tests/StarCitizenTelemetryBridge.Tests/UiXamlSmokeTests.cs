using System.IO;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using StarCitizenTelemetryBridge.App.Converters;
using StarCitizenTelemetryBridge.App.ViewModels;
using StarCitizenTelemetryBridge.App.Views;
using Wpf.Ui.Controls;
using Wpf.Ui.Markup;
using Xunit;
using AppEntry = StarCitizenTelemetryBridge.App.App;

namespace StarCitizenTelemetryBridge.Tests;

public sealed partial class UiXamlSmokeTests
{
    [GeneratedRegex(@"SymbolIcon\s+([A-Za-z0-9_]+)")]
    private static partial Regex SymbolIconRegex();

    [GeneratedRegex(@"Appearance=""([^""]+)""")]
    private static partial Regex AppearanceRegex();

    private static string FindAppProjectDir()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null)
        {
            var candidate = Path.Combine(dir.FullName, "windows-app", "src", "StarCitizenTelemetryBridge.App");
            if (Directory.Exists(candidate))
            {
                return candidate;
            }
            dir = dir.Parent;
        }
        throw new DirectoryNotFoundException("Could not locate windows-app/src/StarCitizenTelemetryBridge.App directory.");
    }

    [Fact]
    public void AllXamlFiles_UseValidWpfUiSymbolsAppearancesAndThemeForeground()
    {
        var appDir = FindAppProjectDir();
        var validSymbols = Enum.GetNames<SymbolRegular>().ToHashSet(StringComparer.Ordinal);
        var validAppearances = Enum.GetNames<ControlAppearance>().ToHashSet(StringComparer.Ordinal);

        var xamlFiles = Directory.GetFiles(appDir, "*.xaml", SearchOption.AllDirectories);
        Assert.NotEmpty(xamlFiles);

        foreach (var file in xamlFiles)
        {
            var content = File.ReadAllText(file);
            var fileName = Path.GetFileName(file);

            foreach (Match m in SymbolIconRegex().Matches(content))
            {
                var symbol = m.Groups[1].Value;
                Assert.True(validSymbols.Contains(symbol), $"Invalid SymbolRegular '{symbol}' in {fileName}.");
            }

            foreach (Match m in AppearanceRegex().Matches(content))
            {
                var appearance = m.Groups[1].Value;
                Assert.True(validAppearances.Contains(appearance), $"Invalid ControlAppearance '{appearance}' in {fileName}.");
            }

            if (content.TrimStart().StartsWith("<Page", StringComparison.Ordinal))
            {
                Assert.True(content.Contains("TextFillColorPrimaryBrush", StringComparison.Ordinal), $"{fileName} missing TextFillColorPrimaryBrush.");
                Assert.True(content.Contains("VerticalScrollBarVisibility=\"Auto\"", StringComparison.Ordinal), $"{fileName} missing VerticalScrollBarVisibility=\"Auto\".");
            }
        }
    }

    [Fact]
    public void AllNavigationPages_LoadAndMeasure_WithoutXamlExceptions()
    {
        Exception? failure = null;
        var thread = new Thread(() =>
        {
            try
            {
                if (Application.Current is null)
                {
                    _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
                }

                var app = Application.Current!;
                app.Resources.MergedDictionaries.Add(new ThemesDictionary { Theme = Wpf.Ui.Appearance.ApplicationTheme.Dark });
                app.Resources.MergedDictionaries.Add(new ControlsDictionary());
                app.Resources["BoolToVis"] = new BoolToVisibilityConverter();
                app.Resources["InvertBool"] = new InvertBoolConverter();
                app.Resources["RateSeverityConverter"] = new RateSeverityToInfoBarSeverityConverter();

                var vm = new MainViewModel();
                try
                {
                    AppEntry.SharedViewModel = vm;

                    var pages = new Page[]
                    {
                        new HomePage(),
                        new ServerPage(),
                        new SensorsPage(),
                        new ControlsPage(),
                        new PerformancePage(),
                        new ToolsPage(),
                        new SettingsPage(),
                    };

                    foreach (var page in pages)
                    {
                        page.DataContext = vm;
                        page.Measure(new Size(1000, 700));
                        page.Arrange(new Rect(0, 0, 1000, 700));
                        page.UpdateLayout();
                    }
                }
                finally
                {
                    vm.DisposeAsync().AsTask().GetAwaiter().GetResult();
                }
            }
            catch (Exception ex)
            {
                failure = ex;
            }
        });

        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        thread.Join();

        Assert.Null(failure);
    }
}
