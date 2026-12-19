using System.Collections.ObjectModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using StarCitizenTelemetryBridge.Core.Models;
using StarCitizenTelemetryBridge.Core.Security;
using StarCitizenTelemetryBridge.Core.Services;
using Wpf.Ui.Appearance;
using Wpf.Ui.Controls;

namespace StarCitizenTelemetryBridge.App.ViewModels;

public sealed partial class EntityToggleViewModel : ObservableObject
{
    private readonly Action _onChanged;

    public EntityToggleViewModel(EntityCatalogItem item, bool isEnabled, Action onChanged)
    {
        Item = item;
        _isEnabled = isEnabled;
        _onChanged = onChanged;
    }

    public EntityCatalogItem Item { get; }
    public string EntityId => Item.EntityId;
    public string DefaultEntityId => Item.DefaultEntityId;
    public string Name => Item.Name;
    public string Domain => Item.Domain;
    public string DeviceLabel => Item.Device == "active_ship" ? "Active Ship" : "Pilot";
    public string Category => Item.Category;
    public string Description => Item.Description;
    public string? ActionName => Item.ActionName;
    public bool PresetEssential => Item.PresetEssential;
    public bool PresetMinimal => Item.PresetMinimal;

    [ObservableProperty]
    private bool _isEnabled;

    partial void OnIsEnabledChanged(bool value) => _onChanged();
}

public sealed partial class EntityCategoryGroupViewModel : ObservableObject
{
    private readonly Action<EntityCategoryGroupViewModel, bool> _onGroupToggle;

    public EntityCategoryGroupViewModel(
        string name,
        string description,
        IEnumerable<EntityToggleViewModel> items,
        Action<EntityCategoryGroupViewModel, bool> onGroupToggle)
    {
        Name = name;
        Description = description;
        Items = new ObservableCollection<EntityToggleViewModel>(items);
        VisibleItems = new ObservableCollection<EntityToggleViewModel>(Items);
        _onGroupToggle = onGroupToggle;
        RefreshCounts();
    }

    public string Name { get; }
    public string Description { get; }
    public ObservableCollection<EntityToggleViewModel> Items { get; }
    public ObservableCollection<EntityToggleViewModel> VisibleItems { get; }

    [ObservableProperty]
    private string _summaryBadge = "";

    [ObservableProperty]
    private bool _hasVisibleItems = true;

    public void ApplySearchFilter(string? query)
    {
        var q = (query ?? "").Trim();
        VisibleItems.Clear();
        foreach (var item in Items)
        {
            if (string.IsNullOrEmpty(q)
                || item.Name.Contains(q, StringComparison.OrdinalIgnoreCase)
                || item.EntityId.Contains(q, StringComparison.OrdinalIgnoreCase)
                || item.Description.Contains(q, StringComparison.OrdinalIgnoreCase))
            {
                VisibleItems.Add(item);
            }
        }
        HasVisibleItems = VisibleItems.Count > 0;
        RefreshCounts();
    }

    public void RefreshCounts()
    {
        var enabledCount = Items.Count(i => i.IsEnabled);
        SummaryBadge = $"{enabledCount} / {Items.Count} enabled";
    }

    [RelayCommand]
    private void EnableAll() => _onGroupToggle(this, true);

    [RelayCommand]
    private void DisableAll() => _onGroupToggle(this, false);
}

public sealed record LogEntryViewModel(string Timestamp, string Level, string Logger, string Message)
{
    public string FormattedLine => $"[{Timestamp}] [{Level}] {Logger}: {Message}";
}

public enum ChecklistItemState
{
    Pending,
    Completed,
    Error,
}

public sealed partial class MainViewModel : ObservableObject, IAsyncDisposable
{
    private const int MaxLogEntries = 500;
    private readonly ConfigStore _configStore;
    private readonly StartupRegistryService _startupService;
    private readonly BridgeWorkerClient _worker;
    private readonly EntityCatalog _catalog;
    private readonly CancellationTokenSource _bgCts = new();
    private readonly object _liveLanMapLock = new();
    private readonly Dictionary<string, string> _liveLanIpMap = new(StringComparer.OrdinalIgnoreCase);
    private bool _suppressEntityChange;

    public MainViewModel()
    {
        _configStore = new ConfigStore();
        _startupService = new StartupRegistryService();
        _worker = new BridgeWorkerClient();
        _catalog = EntityCatalogLoader.LoadFromBaseDirectory();

        _worker.StatusReceived += OnWorkerStatusReceived;
        _worker.LogReceived += OnWorkerLogReceived;
        _worker.WorkerExited += OnWorkerExited;

        Settings = _configStore.Load();
        SyncPropertiesFromSettings(Settings);
        BuildEntityCollections();
        RefreshStarCitizenStatus();
        EvaluateRateWarning();
        EvaluatePlainWsWarning();
        ApplyTheme(ThemePreference);

        _ = StartBackgroundProbeLoopAsync(_bgCts.Token);
    }

    public AppSettings Settings { get; private set; }

    public IReadOnlyList<string> WsSchemes { get; } = ["ws", "wss"];
    public IReadOnlyList<string> TransportModes { get; } = ["ws", "mqtt", "both"];
    public IReadOnlyList<string> MockScenarios { get; } = ["flight_cycle", "on_foot", "vitals_alert", "high_rate"];
    public IReadOnlyList<string> LogLevels { get; } = ["DEBUG", "INFO", "WARNING", "ERROR"];
    public IReadOnlyList<string> ThemeOptions { get; } = ["System", "Light", "Dark"];

    public ObservableCollection<string> DetectedChannelDirectories { get; } = new();
    public ObservableCollection<EntityCategoryGroupViewModel> SensorCategories { get; } = new();
    public ObservableCollection<EntityToggleViewModel> ControlEntities { get; } = new();
    public ObservableCollection<EntityToggleViewModel> VisibleControlEntities { get; } = new();
    public ObservableCollection<LogEntryViewModel> LogEntries { get; } = new();

    // Server & Transport properties
    [ObservableProperty] private string _wsScheme = "ws";
    [ObservableProperty] private string _haHost = "";
    [ObservableProperty] private int _wsPort = 8765;
    [ObservableProperty] private string _wsCaCertPath = "";
    [ObservableProperty] private string _wsToken = "";
    [ObservableProperty] private bool _revealToken;
    [ObservableProperty] private string _wsPreviewUrl = "ws://127.0.0.1:8765/ws";
    [ObservableProperty] private bool _showPlaintextWsWarning;
    [ObservableProperty] private string _transport = "ws";
    [ObservableProperty] private string _mqttHost = "";
    [ObservableProperty] private int _mqttPort = 1883;
    [ObservableProperty] private string _mqttUser = "";
    [ObservableProperty] private string _mqttPassword = "";
    [ObservableProperty] private bool _mqttSsl;
    [ObservableProperty] private string _grpcTarget = "127.0.0.1:2942";
    [ObservableProperty] private double _spawnTimeoutSeconds = 15.0;

    // Star Citizen 5.0 LIVE telemetry passphrase & optional USER.cfg status
    [ObservableProperty] private string _telemetryPassphrase = "";
    [ObservableProperty] private bool _revealPassphrase;
    [ObservableProperty] private string _passphraseValidationError = "";
    [ObservableProperty] private bool _hasPassphraseValidationError;
    [ObservableProperty] private bool _hasAuthError;
    [ObservableProperty] private string _authErrorMessage = "";
    [ObservableProperty] private string _connectionState = "disconnected";
    [ObservableProperty] private string _sdkVersion = "sc-5.0.4";
    [ObservableProperty] private string _selectedChannelDir = "";
    [ObservableProperty] private bool _userCfgTelemetryEnabled;
    [ObservableProperty] private bool _userCfgActionsEnabled;
    [ObservableProperty] private bool _userCfgDebugDisplayInfoEnabled;
    [ObservableProperty] private bool _hasSelectedChannelDir;
    [ObservableProperty] private string _grpcConfigStatusLine = "";
    [ObservableProperty] private bool _showStarCitizenRestartWarning;
    [ObservableProperty] private string _starCitizenRestartWarningText = "";
    [ObservableProperty] private bool _isGrpcPortListening;
    [ObservableProperty] private string _trayTooltipText = "Star Citizen 2 MQTT (SC2M) — Stopped";

    // Live worker telemetry status
    [ObservableProperty] private bool _isBridgeRunning;
    [ObservableProperty] private string _bridgeStateLabel = "Stopped";
    [ObservableProperty] private string _gameStateLabel = "Waiting for Star Citizen (:2942)";
    [ObservableProperty] private string _patchModeLabel = "Unknown";
    [ObservableProperty] private string _haConnectionLabel = "Disconnected";
    [ObservableProperty] private double _frameRateHz;
    [ObservableProperty] private string _lastWorkerError = "";
    [ObservableProperty] private bool _hasWorkerError;
    [ObservableProperty] private bool _hasChecklistPending = true;
    [ObservableProperty] private string _checklistSummary = "";
    [ObservableProperty] private ChecklistItemState _checklistOverallState = ChecklistItemState.Pending;
    [ObservableProperty] private ChecklistItemState _checklistStarCitizenState = ChecklistItemState.Pending;
    [ObservableProperty] private ChecklistItemState _checklistHaConfigState = ChecklistItemState.Pending;
    [ObservableProperty] private ChecklistItemState _checklistBridgeState = ChecklistItemState.Pending;

    // Connection test feedback
    [ObservableProperty] private bool _isTestingConnection;
    [ObservableProperty] private bool _hasConnectionTestResult;
    [ObservableProperty] private InfoBarSeverity _connectionTestSeverity = InfoBarSeverity.Informational;
    [ObservableProperty] private string _connectionTestTitle = "";
    [ObservableProperty] private string _connectionTestMessage = "";

    // Sensors & Controls filter properties
    [ObservableProperty] private string _sensorSearchQuery = "";
    [ObservableProperty] private string _sensorCountSummary = "132 / 132 sensors enabled";
    [ObservableProperty] private string _controlSearchQuery = "";
    [ObservableProperty] private string _controlCountSummary = "26 / 26 controls enabled";

    // Performance & Privacy
    [ObservableProperty] private double _maxHz = 5.0;
    [ObservableProperty] private double _gravityDeadband = 0.0005;
    [ObservableProperty] private RateSeverity _rateWarningSeverity = RateSeverity.Recommended;
    [ObservableProperty] private string _rateWarningTitle = "";
    [ObservableProperty] private string _rateWarningMessage = "";
    [ObservableProperty] private bool _exposeUecBalance = true;
    [ObservableProperty] private bool _exposePlayerName;
    [ObservableProperty] private bool _stripEntityIds = true;
    [ObservableProperty] private bool _scrubLanIpsInLogs;

    // Testing & Logs
    [ObservableProperty] private bool _mockMode;
    [ObservableProperty] private string _mockScenario = "flight_cycle";
    [ObservableProperty] private string _recordPath = "";
    [ObservableProperty] private string _replayPath = "";
    [ObservableProperty] private double _replaySpeed = 1.0;
    [ObservableProperty] private bool _redactPii = true;
    [ObservableProperty] private string _logLevel = "INFO";
    [ObservableProperty] private string _logFilterLevel = "ALL";
    [ObservableProperty] private bool _autoScrollLogs = true;

    // App Shell Settings
    [ObservableProperty] private bool _startWithWindows;
    [ObservableProperty] private bool _minimizeToTrayOnClose = true;
    [ObservableProperty] private string _themePreference = "System";
    [ObservableProperty] private string _saveFeedbackMessage = "";

    partial void OnLastWorkerErrorChanged(string value)
    {
        HasWorkerError = !string.IsNullOrWhiteSpace(value);
        RefreshChecklist();
    }

    partial void OnTelemetryPassphraseChanged(string value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            PassphraseValidationError = "";
            HasPassphraseValidationError = false;
        }
        else
        {
            var (isValid, _, err) = SecurityHelpers.ValidateTelemetryPassphrase(value);
            PassphraseValidationError = isValid ? "" : (err ?? "Invalid passphrase.");
            HasPassphraseValidationError = !isValid;
        }
        HasAuthError = false;
        AuthErrorMessage = "";
        RefreshChecklist();
    }

    partial void OnWsSchemeChanged(string value) => UpdateConnectionPreviews();
    partial void OnHaHostChanged(string value) => UpdateConnectionPreviews();
    partial void OnWsPortChanged(int value) => UpdateConnectionPreviews();
    partial void OnWsTokenChanged(string value) => RefreshChecklist();
    partial void OnTransportChanged(string value) => RefreshChecklist();
    partial void OnMqttHostChanged(string value) => RefreshChecklist();
    partial void OnMaxHzChanged(double value) => EvaluateRateWarning();
    partial void OnSensorSearchQueryChanged(string value)
    {
        foreach (var cat in SensorCategories)
        {
            cat.ApplySearchFilter(value);
        }
    }
    partial void OnControlSearchQueryChanged(string value) => FilterControlEntities();
    partial void OnSelectedChannelDirChanged(string value) => RefreshUserCfgStatusOnly();
    partial void OnThemePreferenceChanged(string value) => ApplyTheme(value);

    private void UpdateConnectionPreviews()
    {
        var scheme = string.Equals(WsScheme, "wss", StringComparison.OrdinalIgnoreCase) ? "wss" : "ws";
        var host = string.IsNullOrWhiteSpace(HaHost) ? "<HA_HOST>" : HaHost.Trim();
        var port = WsPort is >= 1 and <= 65535 ? WsPort : 8765;
        WsPreviewUrl = $"{scheme}://{host}:{port}/ws";
        EvaluatePlainWsWarning();
        RefreshChecklist();
    }

    private void EvaluatePlainWsWarning()
    {
        ShowPlaintextWsWarning = NetworkDiagnosticsService.IsNonLoopbackPlainWs(WsScheme, HaHost);
    }

    private void EvaluateRateWarning()
    {
        var info = RateWarningEvaluator.Evaluate(MaxHz);
        RateWarningSeverity = info.Severity;
        RateWarningTitle = info.Title;
        RateWarningMessage = info.Message;
    }

    private void SyncPropertiesFromSettings(AppSettings s)
    {
        WsScheme = s.WsScheme;
        HaHost = s.HaHost;
        WsPort = s.WsPort;
        WsCaCertPath = s.WsCaCertPath;
        WsToken = s.WsToken;
        Transport = s.Transport;
        MqttHost = s.MqttHost;
        MqttPort = s.MqttPort;
        MqttUser = s.MqttUser;
        MqttPassword = s.MqttPassword;
        MqttSsl = s.MqttSsl;
        GrpcTarget = s.GrpcTarget;
        TelemetryPassphrase = s.TelemetryPassphrase;
        SpawnTimeoutSeconds = s.SpawnTimeoutSeconds;
        SelectedChannelDir = s.SelectedStarCitizenChannelDir;
        MaxHz = s.MaxHz;
        GravityDeadband = s.GravityDeadband;
        ExposeUecBalance = s.ExposeUecBalance;
        ExposePlayerName = s.ExposePlayerName;
        StripEntityIds = s.StripEntityIds;
        ScrubLanIpsInLogs = s.ScrubLanIpsInLogs;
        MockMode = s.MockMode;
        MockScenario = s.MockScenario is "5x_cycle" or "4x_cycle" or "" ? "flight_cycle" : s.MockScenario;
        RecordPath = s.RecordPath;
        ReplayPath = s.ReplayPath;
        ReplaySpeed = s.ReplaySpeed;
        RedactPii = s.RedactPii;
        LogLevel = s.LogLevel;
        StartWithWindows = _startupService.IsEnabled() || s.StartWithWindows;
        MinimizeToTrayOnClose = s.MinimizeToTrayOnClose;
        ThemePreference = s.ThemePreference;
        UpdateConnectionPreviews();
    }

    private AppSettings CollectSettings()
    {
        var disabledSensors = SensorCategories
            .SelectMany(c => c.Items)
            .Where(i => !i.IsEnabled)
            .Select(i => i.EntityId)
            .OrderBy(x => x, StringComparer.Ordinal)
            .ToList();

        var disabledControls = ControlEntities
            .Where(c => !c.IsEnabled)
            .Select(c => c.EntityId)
            .OrderBy(x => x, StringComparer.Ordinal)
            .ToList();

        return new AppSettings
        {
            WsScheme = WsScheme,
            HaHost = HaHost.Trim(),
            WsPort = WsPort is >= 1 and <= 65535 ? WsPort : 8765,
            WsCaCertPath = WsCaCertPath.Trim(),
            WsToken = WsToken,
            Transport = Transport,
            MqttHost = MqttHost.Trim(),
            MqttPort = MqttPort is >= 1 and <= 65535 ? MqttPort : 1883,
            MqttUser = MqttUser.Trim(),
            MqttPassword = MqttPassword,
            MqttSsl = MqttSsl,
            GrpcTarget = string.IsNullOrWhiteSpace(GrpcTarget) ? "127.0.0.1:2942" : GrpcTarget.Trim(),
            TelemetryPassphrase = TelemetryPassphrase.Trim(),
            SpawnTimeoutSeconds = Math.Clamp(SpawnTimeoutSeconds, 3.0, 120.0),
            SelectedStarCitizenChannelDir = SelectedChannelDir.Trim(),
            MaxHz = Math.Clamp(MaxHz, 0.5, 20.0),
            GravityDeadband = Math.Clamp(GravityDeadband, 0.0, 0.1),
            ExposeUecBalance = ExposeUecBalance,
            ExposePlayerName = ExposePlayerName,
            StripEntityIds = StripEntityIds,
            ScrubLanIpsInLogs = ScrubLanIpsInLogs,
            DisabledSensors = disabledSensors,
            DisabledControls = disabledControls,
            MockMode = MockMode,
            MockScenario = MockScenario,
            MockHz = 10.0,
            RecordPath = RecordPath.Trim(),
            ReplayPath = ReplayPath.Trim(),
            ReplaySpeed = Math.Clamp(ReplaySpeed, 0.0, 10.0),
            RedactPii = RedactPii,
            LogLevel = LogLevel,
            StartWithWindows = StartWithWindows,
            MinimizeToTrayOnClose = MinimizeToTrayOnClose,
            ThemePreference = ThemePreference,
        };
    }

    private void BuildEntityCollections()
    {
        SensorCategories.Clear();
        ControlEntities.Clear();

        var disabledSensors = new HashSet<string>(Settings.DisabledSensors, StringComparer.Ordinal);
        var disabledControls = new HashSet<string>(Settings.DisabledControls, StringComparer.Ordinal);

        var sensorItems = _catalog.Entities.Where(e => e.Kind == "sensor").ToList();
        foreach (var cat in _catalog.Categories.Where(c => c.Id != "ship_controls"))
        {
            var items = sensorItems
                .Where(e => string.Equals(e.Category, cat.Name, StringComparison.OrdinalIgnoreCase))
                .Select(e => new EntityToggleViewModel(e, !disabledSensors.Contains(e.EntityId), OnSensorItemToggled))
                .ToList();
            if (items.Count > 0)
            {
                SensorCategories.Add(new EntityCategoryGroupViewModel(cat.Name, cat.Description, items, OnSensorGroupToggle));
            }
        }

        foreach (var item in _catalog.Entities.Where(e => e.Kind == "control"))
        {
            ControlEntities.Add(new EntityToggleViewModel(item, !disabledControls.Contains(item.EntityId), OnControlItemToggled));
        }

        FilterControlEntities();
        UpdateEntitySummaries();
    }

    private void OnSensorItemToggled()
    {
        if (_suppressEntityChange) return;
        foreach (var cat in SensorCategories) cat.RefreshCounts();
        UpdateEntitySummaries();
    }

    private void OnControlItemToggled()
    {
        if (_suppressEntityChange) return;
        UpdateEntitySummaries();
    }

    private void OnSensorGroupToggle(EntityCategoryGroupViewModel group, bool enable)
    {
        _suppressEntityChange = true;
        try
        {
            foreach (var item in group.Items) item.IsEnabled = enable;
        }
        finally
        {
            _suppressEntityChange = false;
        }
        group.RefreshCounts();
        UpdateEntitySummaries();
    }

    private void FilterControlEntities()
    {
        var q = (ControlSearchQuery ?? "").Trim();
        VisibleControlEntities.Clear();
        foreach (var item in ControlEntities)
        {
            if (string.IsNullOrEmpty(q)
                || item.Name.Contains(q, StringComparison.OrdinalIgnoreCase)
                || item.EntityId.Contains(q, StringComparison.OrdinalIgnoreCase)
                || (item.ActionName?.Contains(q, StringComparison.OrdinalIgnoreCase) ?? false))
            {
                VisibleControlEntities.Add(item);
            }
        }
    }

    private void UpdateEntitySummaries()
    {
        var allSensors = SensorCategories.SelectMany(c => c.Items).ToList();
        SensorCountSummary = $"{allSensors.Count(i => i.IsEnabled)} / {allSensors.Count} sensors enabled";
        ControlCountSummary = $"{ControlEntities.Count(c => c.IsEnabled)} / {ControlEntities.Count} controls enabled";
    }

    [RelayCommand]
    private void ApplySensorPreset(string preset)
    {
        _suppressEntityChange = true;
        try
        {
            foreach (var item in SensorCategories.SelectMany(c => c.Items))
            {
                item.IsEnabled = preset switch
                {
                    "Minimal" => item.PresetMinimal,
                    "Essential" => item.PresetEssential,
                    _ => true,
                };
            }
        }
        finally
        {
            _suppressEntityChange = false;
        }
        foreach (var cat in SensorCategories) cat.RefreshCounts();
        UpdateEntitySummaries();
    }

    [RelayCommand]
    private void SetAllControls(bool enable)
    {
        _suppressEntityChange = true;
        try
        {
            foreach (var ctrl in ControlEntities) ctrl.IsEnabled = enable;
        }
        finally
        {
            _suppressEntityChange = false;
        }
        UpdateEntitySummaries();
    }

    [RelayCommand]
    private void ResetRateDefaults()
    {
        MaxHz = 5.0;
        GravityDeadband = 0.0005;
    }

    [RelayCommand]
    private void GenerateBearerToken()
    {
        WsToken = SecurityHelpers.GenerateBearerToken(32);
        RevealToken = true;
        SaveFeedbackMessage = "Generated new 256-bit Bearer Token. Paste the exact same token into your HA App 'ws_token' option and click Save & Apply.";
    }

    private static bool TrySetClipboardText(string text)
    {
        for (var attempt = 0; attempt < 10; attempt++)
        {
            try
            {
                Clipboard.SetDataObject(text, copy: true);
                return true;
            }
            catch (COMException)
            {
                Thread.Sleep(30);
            }
            catch (ExternalException)
            {
                Thread.Sleep(30);
            }
        }

        // Fall back without flushing if a clipboard monitor immediately locks after WM_CLIPBOARDUPDATE.
        try
        {
            Clipboard.SetDataObject(text, copy: false);
            return true;
        }
        catch (COMException)
        {
            return false;
        }
        catch (ExternalException)
        {
            return false;
        }
    }

    [RelayCommand]
    private void CopyBearerToken()
    {
        if (!string.IsNullOrEmpty(WsToken))
        {
            SaveFeedbackMessage = TrySetClipboardText(WsToken)
                ? "Bearer Token copied to clipboard."
                : "Windows clipboard is busy (locked by another app). Please click Copy again.";
        }
    }

    private static string? TryGetClipboardText()
    {
        for (var attempt = 0; attempt < 10; attempt++)
        {
            try
            {
                return Clipboard.ContainsText() ? Clipboard.GetText() : string.Empty;
            }
            catch (COMException)
            {
                Thread.Sleep(30);
            }
            catch (ExternalException)
            {
                Thread.Sleep(30);
            }
        }
        return null;
    }

    [RelayCommand]
    private void PasteTelemetryPassphrase()
    {
        var text = TryGetClipboardText();
        if (text is null)
        {
            SaveFeedbackMessage = "Windows clipboard is busy (locked by another app). Please click Paste again.";
            return;
        }
        var trimmed = text.Trim();
        if (string.IsNullOrEmpty(trimmed))
        {
            SaveFeedbackMessage = "Clipboard does not contain text. Copy the Game Telemetry Passphrase in Star Citizen first.";
            return;
        }
        TelemetryPassphrase = trimmed;
        SaveFeedbackMessage = HasPassphraseValidationError
            ? PassphraseValidationError
            : "Game Telemetry Passphrase pasted. Click Save & Apply.";
    }

    [RelayCommand]
    private void ApplyUserCfg()
    {
        if (string.IsNullOrWhiteSpace(SelectedChannelDir))
        {
            GrpcConfigStatusLine = "Select or browse to a Star Citizen channel folder (e.g. LIVE) first.";
            return;
        }

        try
        {
            var status = UserCfgService.ApplyTelemetrySettings(
                SelectedChannelDir,
                UserCfgTelemetryEnabled,
                UserCfgActionsEnabled,
                UserCfgDebugDisplayInfoEnabled);
            UserCfgTelemetryEnabled = status.TelemetryEnabled;
            UserCfgActionsEnabled = status.TriggerActionsEnabled;
            UserCfgDebugDisplayInfoEnabled = status.DebugDisplayInfoEnabled;
            HasSelectedChannelDir = status.DirectoryValid;
            RefreshStarCitizenStatus();
            CheckRunningProcessesWarning();
            SaveFeedbackMessage = "Updated USER.cfg safely (backup saved as USER.cfg.bak).";
        }
        catch (Exception ex)
        {
            GrpcConfigStatusLine = $"Failed updating USER.cfg: {ex.Message}";
        }
    }

    [RelayCommand]
    private void RefreshStarCitizenStatus()
    {
        DetectedChannelDirectories.Clear();
        foreach (var dir in UserCfgService.DetectChannelDirectories())
        {
            DetectedChannelDirectories.Add(dir);
        }

        if (string.IsNullOrWhiteSpace(SelectedChannelDir) && DetectedChannelDirectories.Count > 0)
        {
            SelectedChannelDir = DetectedChannelDirectories.FirstOrDefault(d => d.EndsWith("LIVE", StringComparison.OrdinalIgnoreCase))
                ?? DetectedChannelDirectories[0];
        }

        RefreshUserCfgStatusOnly();
        RefreshChecklist();
    }

    private void RefreshUserCfgStatusOnly()
    {
        var cfgStatus = UserCfgService.ReadStatus(SelectedChannelDir);
        HasSelectedChannelDir = cfgStatus.DirectoryValid;
        if (cfgStatus.DirectoryValid && cfgStatus.Exists)
        {
            UserCfgTelemetryEnabled = cfgStatus.TelemetryEnabled;
            UserCfgActionsEnabled = cfgStatus.TriggerActionsEnabled;
            UserCfgDebugDisplayInfoEnabled = cfgStatus.DebugDisplayInfoEnabled;
        }

        var cfgLabel = !cfgStatus.DirectoryValid
            ? "No channel folder selected"
            : cfgStatus.Exists
                ? $"telemetry={(cfgStatus.TelemetryEnabled ? "1" : "0")}, actions={(cfgStatus.TriggerActionsEnabled ? "1" : "0")}, debug={(cfgStatus.DebugDisplayInfoEnabled ? "1" : "0")}"
                : "USER.cfg not created yet";
        var portLabel = IsGrpcPortListening ? "Listening on :2942" : "Waiting for Star Citizen (:2942)";
        GrpcConfigStatusLine = $"Star Citizen 5.0 LIVE ({SdkVersion})  •  USER.cfg: {cfgLabel}  •  Local gRPC: {portLabel}";
    }

    private void CheckRunningProcessesWarning()
    {
        var procs = UserCfgService.GetRunningStarCitizenProcesses();
        if (procs.Count > 0)
        {
            ShowStarCitizenRestartWarning = true;
            StarCitizenRestartWarningText = $"Detected running process(es): {string.Join(", ", procs)}. Completely quit and restart the RSI Launcher / Star Citizen so the updated USER.cfg settings take effect.";
        }
        else
        {
            ShowStarCitizenRestartWarning = false;
            StarCitizenRestartWarningText = "";
        }
    }

    private void RefreshChecklist()
    {
        var scConfigured = !string.IsNullOrWhiteSpace(TelemetryPassphrase) && !HasPassphraseValidationError;
        var haConfigured = string.Equals(Transport, "mqtt", StringComparison.OrdinalIgnoreCase)
            ? !string.IsNullOrWhiteSpace(MqttHost)
            : !string.IsNullOrWhiteSpace(HaHost) && !string.IsNullOrWhiteSpace(WsToken);

        ChecklistStarCitizenState = HasAuthError || HasPassphraseValidationError
            ? ChecklistItemState.Error
            : scConfigured
                ? ChecklistItemState.Completed
                : ChecklistItemState.Pending;
        ChecklistHaConfigState = haConfigured ? ChecklistItemState.Completed : ChecklistItemState.Pending;
        ChecklistBridgeState = HasWorkerError && !IsBridgeRunning
            ? ChecklistItemState.Error
            : IsBridgeRunning
                ? ChecklistItemState.Completed
                : ChecklistItemState.Pending;

        ChecklistOverallState = ChecklistStarCitizenState == ChecklistItemState.Error || ChecklistBridgeState == ChecklistItemState.Error || HasWorkerError
            ? ChecklistItemState.Error
            : (scConfigured && haConfigured && IsBridgeRunning)
                ? ChecklistItemState.Completed
                : ChecklistItemState.Pending;

        HasChecklistPending = !(scConfigured && haConfigured && IsBridgeRunning);
        ChecklistSummary =
            $"[{(scConfigured && !HasAuthError ? "✓" : "1")}] Star Citizen 5.0 passphrase set   " +
            $"[{(haConfigured ? "✓" : "2")}] HA host & bearer token set   " +
            $"[{(IsBridgeRunning ? "✓" : "3")}] Bridge running";
    }

    [RelayCommand]
    private async Task TestConnectionAsync()
    {
        IsTestingConnection = true;
        HasConnectionTestResult = false;
        try
        {
            var settings = CollectSettings();
            var result = await NetworkDiagnosticsService.TestHomeAssistantWsAsync(
                settings.BuildWsUrl(),
                settings.WsToken,
                settings.WsCaCertPath);
            ConnectionTestSeverity = result.Success ? InfoBarSeverity.Success : InfoBarSeverity.Error;
            ConnectionTestTitle = result.Summary;
            ConnectionTestMessage = result.Detail;
            HasConnectionTestResult = true;
        }
        finally
        {
            IsTestingConnection = false;
        }
    }

    [RelayCommand]
    public async Task SaveAndApplyAsync()
    {
        var updated = CollectSettings();
        _configStore.Save(updated);
        _startupService.SetEnabled(updated.StartWithWindows);
        Settings = updated;

        if (_worker.IsRunning)
        {
            await _worker.UpdateConfigAsync(updated);
            SaveFeedbackMessage = "Settings saved (DPAPI-encrypted) and applied live to the bridge + Home Assistant.";
        }
        else
        {
            SaveFeedbackMessage = "Settings saved (DPAPI-encrypted). Click Start Bridge when ready.";
        }
        RefreshChecklist();
    }

    [RelayCommand]
    public async Task StartBridgeAsync()
    {
        var updated = CollectSettings();
        _configStore.Save(updated);
        _startupService.SetEnabled(updated.StartWithWindows);
        Settings = updated;

        try
        {
            LastWorkerError = "";
            await _worker.StartAsync(updated);
            SaveFeedbackMessage = "Bridge started.";
        }
        catch (Exception ex)
        {
            LastWorkerError = ScrubLive(ex.Message, [updated.WsToken, updated.MqttPassword, updated.TelemetryPassphrase]);
            SaveFeedbackMessage = $"Failed to start bridge: {LastWorkerError}";
        }
        RefreshChecklist();
    }

    [RelayCommand]
    public async Task StopBridgeAsync()
    {
        await _worker.StopBridgeAsync();
        IsBridgeRunning = false;
        BridgeStateLabel = "Stopped";
        HaConnectionLabel = "Disconnected";
        TrayTooltipText = "SC2M — Stopped";
        SaveFeedbackMessage = "Bridge stopped.";
        RefreshChecklist();
    }

    [RelayCommand]
    public async Task ToggleBridgeAsync()
    {
        if (IsBridgeRunning)
        {
            await StopBridgeAsync();
        }
        else
        {
            await StartBridgeAsync();
        }
    }

    [RelayCommand]
    public async Task ToggleMockModeAsync()
    {
        MockMode = !MockMode;
        await SaveAndApplyAsync();
    }

    [RelayCommand]
    private void OpenHomeAssistantUi()
    {
        if (string.IsNullOrWhiteSpace(HaHost))
        {
            SaveFeedbackMessage = "Enter your Home Assistant host first.";
            return;
        }
        var url = $"http://{HaHost.Trim()}:8123";
        Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
    }

    [RelayCommand]
    private void CopyDiagnostics()
    {
        var secrets = new[] { WsToken, MqttPassword, TelemetryPassphrase };
        var exportLanMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var sb = new StringBuilder();
        sb.AppendLine("=== Star Citizen 2 MQTT (SC2M) Diagnostics (Redacted) ===");
        sb.AppendLine($"Bridge: {BridgeStateLabel} | SDK: {SdkVersion} | State: {ConnectionState} | Game: {GameStateLabel} | HA WS: {HaConnectionLabel} ({FrameRateHz:0.0} Hz)");
        sb.AppendLine($"gRPC Status: {GrpcConfigStatusLine}");
        sb.AppendLine($"Config: {ConfigStore.ExportRedactedJson(CollectSettings())}");
        sb.AppendLine("=== Recent Logs ===");
        foreach (var entry in LogEntries.TakeLast(100))
        {
            sb.AppendLine(entry.FormattedLine);
        }
        var scrubbed = PrivacyScrubber.Scrub(sb.ToString(), secrets, scrubLanIps: true, lanIpMap: exportLanMap);
        SaveFeedbackMessage = TrySetClipboardText(scrubbed)
            ? "Redacted diagnostics copied to clipboard (secrets, usernames, and IPs masked)."
            : "Windows clipboard is busy (locked by another app). Please click Copy again.";
    }

    [RelayCommand]
    private void ClearLogs() => LogEntries.Clear();

    public string ExportRedactedSettingsJson() => ConfigStore.ExportRedactedJson(CollectSettings());

    public void ImportSettingsFromJson(string json)
    {
        var imported = ConfigStore.ImportJson(json, CollectSettings());
        Settings = imported;
        SyncPropertiesFromSettings(imported);
        BuildEntityCollections();
        SaveFeedbackMessage = "Imported configuration (existing Bearer/MQTT secrets preserved). Click Save & Apply to persist.";
    }

    public void SetPresetRate(double hz) => MaxHz = hz;

    private async Task StartBackgroundProbeLoopAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                var listening = await NetworkDiagnosticsService.ProbeLocalGrpcAsync(GrpcTarget, 400, ct);
                Application.Current?.Dispatcher.Invoke(() =>
                {
                    if (IsGrpcPortListening != listening)
                    {
                        IsGrpcPortListening = listening;
                        RefreshUserCfgStatusOnly();
                    }
                });
                await Task.Delay(TimeSpan.FromSeconds(2.5), ct);
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch
            {
                await Task.Delay(TimeSpan.FromSeconds(3), ct);
            }
        }
    }

    private void OnWorkerStatusReceived(WorkerStatusEvent ev)
    {
        Application.Current?.Dispatcher.Invoke(() =>
        {
            var secrets = new[] { WsToken, MqttPassword, TelemetryPassphrase };
            IsBridgeRunning = ev.Running;
            ConnectionState = ev.ConnectionState;
            SdkVersion = string.IsNullOrWhiteSpace(ev.SdkVersion) ? "sc-5.0.4" : ev.SdkVersion;
            BridgeStateLabel = ev.Running ? (ev.SourceMode == "mock" ? "Running (Mock)" : "Running") : "Stopped";
            PatchModeLabel = ev.GameConnected
                ? (ev.ActionsSupported ? $"5.0 LIVE ({SdkVersion}) · Controls On" : $"5.0 LIVE ({SdkVersion}) · Telemetry Only")
                : $"5.0 LIVE ({SdkVersion})";

            if (ev.ConnectionState == "auth_failed")
            {
                GameStateLabel = "Authentication Failed — Invalid Passphrase";
                HasAuthError = true;
                AuthErrorMessage = string.IsNullOrWhiteSpace(ev.AuthError)
                    ? "Star Citizen rejected the Game Telemetry Passphrase. Copy the current passphrase from Options → Comms, FOIP, VR & Head Tracking and click Save & Apply."
                    : ScrubLive(ev.AuthError, secrets);
                TrayTooltipText = "SC2M — Auth Failed (Check Passphrase)";
            }
            else
            {
                HasAuthError = false;
                AuthErrorMessage = "";
                GameStateLabel = ev.ConnectionState switch
                {
                    "rate_limited" => "Rate Limited — Retrying shortly",
                    "telemetry_disabled" => "Telemetry Disabled In-Game",
                    "connected" => ev.GameSpawned ? "Connected & Spawned (5.0 LIVE)" : "Connected — In Menu (5.0 LIVE)",
                    _ => ev.GameConnected
                        ? (ev.GameSpawned ? "Connected & Spawned (5.0 LIVE)" : "Connected — In Menu (5.0 LIVE)")
                        : "Waiting for Star Citizen (:2942)",
                };
                TrayTooltipText = !ev.Running
                    ? "SC2M — Stopped"
                    : ev.GameConnected
                        ? "SC2M — Connected (5.0 LIVE)"
                        : ev.ConnectionState == "telemetry_disabled"
                            ? "SC2M — Telemetry Disabled In-Game"
                            : "SC2M — Waiting for Star Citizen";
            }

            HaConnectionLabel = ev.WsConnected ? "Connected (Authenticated)" : (ev.MqttConnected ? "Connected (MQTT)" : "Connecting / Offline");
            FrameRateHz = ev.FrameRateHz;
            LastWorkerError = ScrubLive(ev.Error, secrets);
            RefreshChecklist();
        });
    }

    private void OnWorkerLogReceived(WorkerLogEvent ev)
    {
        var secrets = new[] { WsToken, MqttPassword, TelemetryPassphrase };
        var cleanLogger = ScrubLive(ev.Logger, secrets);
        var cleanMessage = ScrubLive(ev.Message, secrets);
        Application.Current?.Dispatcher.Invoke(() =>
        {
            var timestamp = DateTime.Now.ToString("HH:mm:ss");
            LogEntries.Add(new LogEntryViewModel(timestamp, ev.Level, cleanLogger, cleanMessage));
            while (LogEntries.Count > MaxLogEntries)
            {
                LogEntries.RemoveAt(0);
            }
        });
    }

    private string ScrubLive(string? text, string[] secrets)
    {
        lock (_liveLanMapLock)
        {
            return PrivacyScrubber.Scrub(
                text,
                secrets,
                scrubLanIps: ScrubLanIpsInLogs,
                lanIpMap: _liveLanIpMap);
        }
    }

    private void OnWorkerExited(int exitCode)
    {
        Application.Current?.Dispatcher.Invoke(() =>
        {
            IsBridgeRunning = false;
            BridgeStateLabel = exitCode == 0 ? "Stopped" : $"Exited ({exitCode})";
            HaConnectionLabel = "Disconnected";
            TrayTooltipText = exitCode == 0 ? "SC2M — Stopped" : $"SC2M — Exited ({exitCode})";
            RefreshChecklist();
        });
    }

    private static void ApplyTheme(string preference)
    {
        if (Application.Current is null) return;
        var theme = preference switch
        {
            "Light" => ApplicationTheme.Light,
            "Dark" => ApplicationTheme.Dark,
            _ => ApplicationThemeManager.GetAppTheme(),
        };

        if (string.Equals(preference, "System", StringComparison.OrdinalIgnoreCase))
        {
            SystemThemeManager.UpdateSystemThemeCache();
            ApplicationThemeManager.ApplySystemTheme(updateAccent: true);
        }
        else
        {
            ApplicationThemeManager.Apply(theme, WindowBackdropType.Mica, updateAccent: true);
        }
    }

    public async ValueTask DisposeAsync()
    {
        _bgCts.Cancel();
        _bgCts.Dispose();
        await _worker.DisposeAsync();
    }
}
