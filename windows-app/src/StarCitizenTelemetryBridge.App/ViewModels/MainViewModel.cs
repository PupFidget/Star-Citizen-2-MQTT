using System.Collections.ObjectModel;
using System.Diagnostics;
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
    private readonly LiveEnvVarService _liveEnvService;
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
        _liveEnvService = new LiveEnvVarService();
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
    public IReadOnlyList<string> MockScenarios { get; } = ["5x_cycle", "4x_cycle", "on_foot", "vitals_alert", "high_rate"];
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

    // Star Citizen gRPC & USER.cfg status
    [ObservableProperty] private bool _liveEnvVarEnabled;
    [ObservableProperty] private string _selectedChannelDir = "";
    [ObservableProperty] private bool _ptuTelemetryEnabled;
    [ObservableProperty] private bool _ptuActionsEnabled;
    [ObservableProperty] private bool _hasSelectedChannelDir;
    [ObservableProperty] private string _grpcConfigStatusLine = "";
    [ObservableProperty] private bool _showStarCitizenRestartWarning;
    [ObservableProperty] private string _starCitizenRestartWarningText = "";
    [ObservableProperty] private bool _isGrpcPortListening;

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
    [ObservableProperty] private string _sensorCountSummary = "102 / 102 sensors enabled";
    [ObservableProperty] private string _controlSearchQuery = "";
    [ObservableProperty] private string _controlCountSummary = "23 / 23 controls enabled";

    // Performance & Privacy
    [ObservableProperty] private double _maxHz = 5.0;
    [ObservableProperty] private double _gravityDeadband = 0.0005;
    [ObservableProperty] private RateSeverity _rateWarningSeverity = RateSeverity.Recommended;
    [ObservableProperty] private string _rateWarningTitle = "";
    [ObservableProperty] private string _rateWarningMessage = "";
    [ObservableProperty] private bool _exposeUecBalance = true;
    [ObservableProperty] private bool _stripEntityIds = true;
    [ObservableProperty] private bool _scrubLanIpsInLogs;

    // Testing & Logs
    [ObservableProperty] private bool _mockMode;
    [ObservableProperty] private string _mockScenario = "5x_cycle";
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
        var host = string.IsNullOrWhiteSpace(HaHost) ? "<HA_PI_HOST>" : HaHost.Trim();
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
        SpawnTimeoutSeconds = s.SpawnTimeoutSeconds;
        SelectedChannelDir = s.SelectedStarCitizenChannelDir;
        MaxHz = s.MaxHz;
        GravityDeadband = s.GravityDeadband;
        ExposeUecBalance = s.ExposeUecBalance;
        StripEntityIds = s.StripEntityIds;
        ScrubLanIpsInLogs = s.ScrubLanIpsInLogs;
        MockMode = s.MockMode;
        MockScenario = s.MockScenario;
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
            SpawnTimeoutSeconds = Math.Clamp(SpawnTimeoutSeconds, 3.0, 120.0),
            SelectedStarCitizenChannelDir = SelectedChannelDir.Trim(),
            MaxHz = Math.Clamp(MaxHz, 0.5, 20.0),
            GravityDeadband = Math.Clamp(GravityDeadband, 0.0, 0.1),
            ExposeUecBalance = ExposeUecBalance,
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
        foreach (var cat in _catalog.Categories.Where(c => c.Id != "controls_5x"))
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

    [RelayCommand]
    private void CopyBearerToken()
    {
        if (!string.IsNullOrEmpty(WsToken))
        {
            Clipboard.SetText(WsToken);
            SaveFeedbackMessage = "Bearer Token copied to clipboard.";
        }
    }

    [RelayCommand]
    private void ToggleLiveEnvVar()
    {
        var target = !LiveEnvVarEnabled;
        _liveEnvService.SetEnabled(target);
        RefreshStarCitizenStatus();
        CheckRunningProcessesWarning();
    }

    [RelayCommand]
    private void ApplyUserCfg()
    {
        if (string.IsNullOrWhiteSpace(SelectedChannelDir))
        {
            GrpcConfigStatusLine = "Select or browse to a Star Citizen channel folder (e.g. PTU or LIVE) first.";
            return;
        }

        try
        {
            var status = UserCfgService.ApplyTelemetrySettings(SelectedChannelDir, PtuTelemetryEnabled, PtuActionsEnabled);
            PtuTelemetryEnabled = status.TelemetryEnabled;
            PtuActionsEnabled = status.TriggerActionsEnabled;
            HasSelectedChannelDir = status.DirectoryValid;
            RefreshStarCitizenStatus();
            CheckRunningProcessesWarning();
            SaveFeedbackMessage = $"Updated USER.cfg safely (backup saved as USER.cfg.bak).";
        }
        catch (Exception ex)
        {
            GrpcConfigStatusLine = $"Failed updating USER.cfg: {ex.Message}";
        }
    }

    [RelayCommand]
    private void RefreshStarCitizenStatus()
    {
        LiveEnvVarEnabled = _liveEnvService.IsEnabled();

        DetectedChannelDirectories.Clear();
        foreach (var dir in UserCfgService.DetectChannelDirectories())
        {
            DetectedChannelDirectories.Add(dir);
        }

        if (string.IsNullOrWhiteSpace(SelectedChannelDir) && DetectedChannelDirectories.Count > 0)
        {
            SelectedChannelDir = DetectedChannelDirectories.FirstOrDefault(d => d.EndsWith("PTU", StringComparison.OrdinalIgnoreCase))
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
            PtuTelemetryEnabled = cfgStatus.TelemetryEnabled;
            PtuActionsEnabled = cfgStatus.TriggerActionsEnabled;
        }

        var envLabel = LiveEnvVarEnabled ? "Enabled (HKCU)" : "Disabled";
        var ptuLabel = !cfgStatus.DirectoryValid
            ? "No channel folder selected"
            : cfgStatus.Exists
                ? $"telemetry={(cfgStatus.TelemetryEnabled ? "1" : "0")}, actions={(cfgStatus.TriggerActionsEnabled ? "1" : "0")}"
                : "USER.cfg not created yet";
        var portLabel = IsGrpcPortListening ? "Listening on :2942" : "Waiting for Star Citizen (:2942)";
        GrpcConfigStatusLine = $"LIVE 4.x env var: {envLabel}  •  PTU USER.cfg: {ptuLabel}  •  Local gRPC: {portLabel}";
    }

    private void CheckRunningProcessesWarning()
    {
        var procs = LiveEnvVarService.GetRunningStarCitizenProcesses();
        if (procs.Count > 0)
        {
            ShowStarCitizenRestartWarning = true;
            StarCitizenRestartWarningText = $"Detected running process(es): {string.Join(", ", procs)}. Completely quit and restart the RSI Launcher / Star Citizen so the updated telemetry configuration takes effect.";
        }
        else
        {
            ShowStarCitizenRestartWarning = false;
            StarCitizenRestartWarningText = "";
        }
    }

    private void RefreshChecklist()
    {
        var scConfigured = LiveEnvVarEnabled || (HasSelectedChannelDir && PtuTelemetryEnabled);
        var haConfigured = string.Equals(Transport, "mqtt", StringComparison.OrdinalIgnoreCase)
            ? !string.IsNullOrWhiteSpace(MqttHost)
            : !string.IsNullOrWhiteSpace(HaHost) && !string.IsNullOrWhiteSpace(WsToken);

        ChecklistStarCitizenState = scConfigured ? ChecklistItemState.Completed : ChecklistItemState.Pending;
        ChecklistHaConfigState = haConfigured ? ChecklistItemState.Completed : ChecklistItemState.Pending;
        ChecklistBridgeState = HasWorkerError && !IsBridgeRunning
            ? ChecklistItemState.Error
            : IsBridgeRunning
                ? ChecklistItemState.Completed
                : ChecklistItemState.Pending;

        ChecklistOverallState = ChecklistBridgeState == ChecklistItemState.Error || HasWorkerError
            ? ChecklistItemState.Error
            : (scConfigured && haConfigured && IsBridgeRunning)
                ? ChecklistItemState.Completed
                : ChecklistItemState.Pending;

        HasChecklistPending = !(scConfigured && haConfigured && IsBridgeRunning);
        ChecklistSummary =
            $"[{(scConfigured ? "✓" : "1")}] Star Citizen telemetry enabled   " +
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
            LastWorkerError = ScrubLive(ex.Message, [updated.WsToken, updated.MqttPassword]);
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
        var secrets = new[] { WsToken, MqttPassword };
        var exportLanMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var sb = new StringBuilder();
        sb.AppendLine("=== Star Citizen 2 MQTT (SC2M) Diagnostics (Redacted) ===");
        sb.AppendLine($"Bridge: {BridgeStateLabel} | Patch: {PatchModeLabel} | Game: {GameStateLabel} | HA WS: {HaConnectionLabel} ({FrameRateHz:0.0} Hz)");
        sb.AppendLine($"gRPC Status: {GrpcConfigStatusLine}");
        sb.AppendLine($"Config: {ConfigStore.ExportRedactedJson(CollectSettings())}");
        sb.AppendLine("=== Recent Logs ===");
        foreach (var entry in LogEntries.TakeLast(100))
        {
            sb.AppendLine(entry.FormattedLine);
        }
        Clipboard.SetText(PrivacyScrubber.Scrub(sb.ToString(), secrets, scrubLanIps: true, lanIpMap: exportLanMap));
        SaveFeedbackMessage = "Redacted diagnostics copied to clipboard (secrets, usernames, and IPs masked).";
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
            IsBridgeRunning = ev.Running;
            BridgeStateLabel = ev.Running ? (ev.SourceMode == "mock" ? "Running (Mock)" : "Running") : "Stopped";
            PatchModeLabel = ev.PatchMode switch
            {
                "5.x" => ev.ActionsSupported ? "5.0 PTU (Actions Enabled)" : "5.x (Read-Only)",
                "4.x" => "LIVE 4.x (Read-Only)",
                _ => "Waiting for Telemetry",
            };
            GameStateLabel = ev.GameConnected
                ? (ev.GameSpawned ? "Connected & Spawned" : "Connected (In Menu)")
                : "Waiting for Star Citizen (:2942)";
            HaConnectionLabel = ev.WsConnected ? "Connected (Authenticated)" : (ev.MqttConnected ? "Connected (MQTT)" : "Connecting / Offline");
            FrameRateHz = ev.FrameRateHz;
            LastWorkerError = ScrubLive(ev.Error, [WsToken, MqttPassword]);
            RefreshChecklist();
        });
    }

    private void OnWorkerLogReceived(WorkerLogEvent ev)
    {
        var secrets = new[] { WsToken, MqttPassword };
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
