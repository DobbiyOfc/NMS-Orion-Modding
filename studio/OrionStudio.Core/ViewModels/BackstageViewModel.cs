using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public enum BackstagePage
{
    Welcome,
    Plugins,
    Mcp,
    Settings
}

public sealed partial class BackstageViewModel : ObservableObject
{
    private readonly ProjectService _projects;
    private readonly PluginManagerService _plugins;
    private readonly SaveGuardService _saveGuard;
    private readonly OrionCliService _cli;
    private readonly McpService _mcp;
    private readonly StudioSettingsService _settings;

    public ObservableCollection<RecentProjectEntry> RecentProjects { get; } = [];
    public ObservableCollection<PluginEntry> Plugins { get; } = [];
    public ObservableCollection<PluginEntry> EssentialPlugins { get; } = [];
    public ObservableCollection<PluginEntry> CommunityPlugins { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsEssentialPluginsTab))]
    [NotifyPropertyChangedFor(nameof(IsCommunityPluginsTab))]
    private int _selectedPluginTabIndex;
    public bool IsEssentialPluginsTab => SelectedPluginTabIndex == 0;
    public bool IsCommunityPluginsTab => SelectedPluginTabIndex == 1;

    [ObservableProperty] private string _activeModBackendId = OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau;
    [ObservableProperty] private string _activeModBackendLabel = "Orion Luau (Default)";
    [ObservableProperty] private string _pluginsStatusMessage = string.Empty;
    public ObservableCollection<SaveBackupRecord> SaveBackups { get; } = [];
    public ObservableCollection<McpToolOption> McpTools { get; } = [];

    [ObservableProperty] private BackstagePage _selectedPage = BackstagePage.Welcome;
    [ObservableProperty] private PluginEntry? _selectedPlugin;
    [ObservableProperty] private string _nmsGameDir = string.Empty;
    [ObservableProperty] private string _previewCacheDir = string.Empty;
    [ObservableProperty] private string _orionSdkRoot = string.Empty;
    [ObservableProperty] private bool _useSdkIntegration = true;
    [ObservableProperty] private string _editorTheme = "Orion Dark";
    [ObservableProperty] private string _editorFontFamily = "Cascadia Code";
    [ObservableProperty] private int _editorFontSize = 13;
    [ObservableProperty] private int _editorTabSize = 4;
    [ObservableProperty] private bool _enableAutocomplete = true;
    [ObservableProperty] private bool _enableAutoCloseBrackets = true;
    [ObservableProperty] private bool _showLineNumbers = true;
    [ObservableProperty] private bool _highlightCurrentLine = true;
    [ObservableProperty] private bool _wordWrap = false;

    public string[] EditorThemes { get; } = ["Orion Dark", "VS Code Dark+", "Monokai"];
    public string[] EditorFontFamilies { get; } = ["Cascadia Code", "Consolas", "JetBrains Mono", "Courier New"];
    public int[] EditorTabSizes { get; } = [2, 4];
    [ObservableProperty] private string _sdkModeBadge = "Standalone Mode";
    [ObservableProperty] private string _statusMessage = string.Empty;

    [ObservableProperty] private string _mcpServerName = "orion-studio";
    [ObservableProperty] private string _mcpTargetProjectDir = string.Empty;
    [ObservableProperty] private bool _mcpReadOnly;
    [ObservableProperty] private bool _mcpAllowLiveIpc;
    [ObservableProperty] private bool _mcpNotifyUi = true;
    [ObservableProperty] private string _mcpSelectedClient = "antigravity";
    [ObservableProperty] private string _mcpClientConfigPath = string.Empty;
    [ObservableProperty] private string _mcpGeneratedJson = string.Empty;
    [ObservableProperty] private string _mcpTestOutput = "Click 'Test MCP Server (stdio)' to verify initialize + tools/list handshake.";
    [ObservableProperty] private string _mcpStatusMessage = "Configure tools, save orion_mcp.json, and copy or auto-write the client config.";
    [ObservableProperty] private bool _isMcpVerified;

    public bool IsWelcomePage => SelectedPage == BackstagePage.Welcome;
    public bool IsPluginsPage => SelectedPage == BackstagePage.Plugins;
    public bool IsMcpPage => SelectedPage == BackstagePage.Mcp;
    public bool IsSettingsPage => SelectedPage == BackstagePage.Settings;

    public bool IsClientAntigravity => McpSelectedClient == "antigravity";
    public bool IsClientTrae => McpSelectedClient == "trae";
    public bool IsClientClaude => McpSelectedClient == "claude";
    public bool IsClientCursor => McpSelectedClient == "cursor";
    public bool IsClientVscode => McpSelectedClient == "vscode";
    public bool IsClientGeneric => McpSelectedClient == "generic";
    public bool HasNoRecentProjects => RecentProjects.Count == 0;

    public event EventHandler<OrionProject>? ProjectOpened;
    public event EventHandler? ContinueToEditorRequested;
    public event EventHandler? OpenAssetBrowserRequested;
    public event EventHandler? OpenConverterRequested;
    public event EventHandler? NewProjectDialogRequested;

    public BackstageViewModel(
        ProjectService projects,
        PluginManagerService plugins,
        SaveGuardService saveGuard,
        OrionCliService cli,
        McpService mcp,
        StudioSettingsService settings)
    {
        _projects = projects;
        _plugins = plugins;
        _saveGuard = saveGuard;
        _cli = cli;
        _mcp = mcp;
        _settings = settings;

        _nmsGameDir = settings.Current.NmsGameDir;
        _previewCacheDir = settings.Current.GetEffectivePreviewCacheDir();
        _orionSdkRoot = settings.Current.OrionSdkRoot;
        _useSdkIntegration = settings.Current.UseSdkIntegration;
        _editorTheme = settings.Current.EditorTheme;
        _editorFontFamily = settings.Current.EditorFontFamily;
        _editorFontSize = settings.Current.EditorFontSize;
        _editorTabSize = settings.Current.EditorTabSize;
        _enableAutocomplete = settings.Current.EnableAutocomplete;
        _enableAutoCloseBrackets = settings.Current.EnableAutoCloseBrackets;
        _showLineNumbers = settings.Current.ShowLineNumbers;
        _highlightCurrentLine = settings.Current.HighlightCurrentLine;
        _wordWrap = settings.Current.WordWrap;
        _cli.Configure(_orionSdkRoot, _useSdkIntegration);
        UpdateSdkModeBadge();

        RefreshRecentProjects();
        RecentProjects.CollectionChanged += (_, _) => OnPropertyChanged(nameof(HasNoRecentProjects));
        OnPropertyChanged(nameof(HasNoRecentProjects));
        RefreshPlugins();
        LoadMcpConfig(RecentProjects.FirstOrDefault()?.RootDirectory);
    }

    private void UpdateSdkModeBadge()
    {
        SdkModeBadge = _cli.IsSdkAvailable
            ? $"SDK Integrated ({_cli.SdkRoot})"
            : "Standalone Mode (No SDK required)";
    }

    partial void OnSelectedPageChanged(BackstagePage value)
    {
        OnPropertyChanged(nameof(IsWelcomePage));
        OnPropertyChanged(nameof(IsPluginsPage));
        OnPropertyChanged(nameof(IsMcpPage));
        OnPropertyChanged(nameof(IsSettingsPage));
        if (value == BackstagePage.Settings)
            _ = RefreshSavesAsync();
        else if (value == BackstagePage.Mcp)
            RefreshMcpPreview();
    }

    partial void OnMcpServerNameChanged(string value) => RefreshMcpPreview();
    partial void OnMcpTargetProjectDirChanged(string value) => RefreshMcpPreview();
    partial void OnMcpReadOnlyChanged(bool value) => RefreshMcpPreview();
    partial void OnMcpAllowLiveIpcChanged(bool value) => RefreshMcpPreview();
    partial void OnMcpNotifyUiChanged(bool value) => RefreshMcpPreview();
    partial void OnNmsGameDirChanged(string value) => RefreshMcpPreview();
    partial void OnMcpSelectedClientChanged(string value)
    {
        OnPropertyChanged(nameof(IsClientAntigravity));
        OnPropertyChanged(nameof(IsClientTrae));
        OnPropertyChanged(nameof(IsClientClaude));
        OnPropertyChanged(nameof(IsClientCursor));
        OnPropertyChanged(nameof(IsClientVscode));
        OnPropertyChanged(nameof(IsClientGeneric));
        RefreshMcpPreview();
    }

    public void RefreshRecentProjects()
    {
        RecentProjects.Clear();
        foreach (var p in _projects.LoadRecentProjects())
            RecentProjects.Add(p);
    }

    public void RefreshPlugins()
    {
        Plugins.Clear();
        EssentialPlugins.Clear();
        CommunityPlugins.Clear();
        foreach (var p in _plugins.GetPlugins())
        {
            if (p.Category == PluginCategory.Essential && p.IsInstalled)
                p.IsEnabled = true;
            Plugins.Add(p);
            if (p.Category == PluginCategory.Essential)
                EssentialPlugins.Add(p);
            else
                CommunityPlugins.Add(p);
        }
        var activeBackend = CommunityPlugins.FirstOrDefault(p => p.SwitchesModBackend && p.IsInstalled && p.IsEnabled);
        ActiveModBackendId = activeBackend is not null ? activeBackend.Id : OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau;
        ActiveModBackendLabel = activeBackend is not null ? activeBackend.Name : "Orion Luau (Default)";
        SelectedPlugin = EssentialPlugins.FirstOrDefault() ?? Plugins.FirstOrDefault();
    }

    [RelayCommand]
    private void SelectPluginTab(string? indexStr)
    {
        if (int.TryParse(indexStr, out var idx))
            SelectedPluginTabIndex = idx;
    }

    [RelayCommand]
    private void SelectPage(string page)
    {
        if (Enum.TryParse<BackstagePage>(page, true, out var p))
            SelectedPage = p;
    }

    [RelayCommand]
    private void RequestNewProject() => NewProjectDialogRequested?.Invoke(this, EventArgs.Empty);

    [RelayCommand]
    private void RequestContinue() => ContinueToEditorRequested?.Invoke(this, EventArgs.Empty);

    [RelayCommand]
    private void RequestAssetBrowser() => OpenAssetBrowserRequested?.Invoke(this, EventArgs.Empty);

    [RelayCommand]
    private void RequestConverter() => OpenConverterRequested?.Invoke(this, EventArgs.Empty);

    [RelayCommand]
    private async Task OpenRecentProjectAsync(RecentProjectEntry? entry)
    {
        if (entry is null) return;
        if (!Directory.Exists(entry.RootDirectory))
        {
            RemoveRecentProject(entry);
            StatusMessage = $"Project folder not found: {entry.RootDirectory}";
            return;
        }
        try
        {
            var proj = await _projects.OpenProjectAsync(entry.RootDirectory);
            RefreshRecentProjects();
            ProjectOpened?.Invoke(this, proj);
        }
        catch (Exception ex)
        {
            StatusMessage = $"Failed to open project: {ex.Message}";
        }
    }

    [RelayCommand]
    private void RemoveRecentProject(RecentProjectEntry? entry)
    {
        if (entry is null) return;
        RecentProjects.Remove(entry);
        _projects.SaveRecentProjects(RecentProjects);
    }

    public async Task CreateProjectAsync(string name, string parentDir, string author, ProjectTemplateKind template, string backendPluginId = "orion-luau")
    {
        var proj = await _projects.CreateProjectAsync(name, parentDir, author, template, default, backendPluginId);
        RefreshRecentProjects();
        ProjectOpened?.Invoke(this, proj);
    }

    public async Task OpenProjectPathAsync(string path)
    {
        var proj = await _projects.OpenProjectAsync(path);
        RefreshRecentProjects();
        ProjectOpened?.Invoke(this, proj);
    }

    [RelayCommand]
    private async Task RefreshSavesAsync()
    {
        var list = await _saveGuard.ListBackupsAsync();
        SaveBackups.Clear();
        foreach (var item in list)
            SaveBackups.Add(item);
    }

    [RelayCommand]
    private async Task CreateSaveBackupAsync()
    {
        await _saveGuard.CreateBackupAsync("studio_manual", (_, msg) => StatusMessage = msg);
        await RefreshSavesAsync();
    }

    [RelayCommand]
    private async Task RestoreSaveBackupAsync(SaveBackupRecord? rec)
    {
        if (rec is null) return;
        await _saveGuard.RestoreBackupAsync(rec.BackupId, (_, msg) => StatusMessage = msg);
        StatusMessage = $"Restored {rec.BackupId}";
    }

    [RelayCommand]
    private void AutoDetectNms()
    {
        NmsGameDir = StudioSettingsService.DetectNmsGameDir();
        SaveSettings();
    }

    [RelayCommand]
    private void SaveSettings()
    {
        _settings.Save(new StudioSettings
        {
            NmsGameDir = NmsGameDir.Trim(),
            PreviewCacheDir = PreviewCacheDir.Trim(),
            OrionSdkRoot = OrionSdkRoot.Trim(),
            UseSdkIntegration = UseSdkIntegration,
            EditorTheme = EditorTheme,
            EditorFontFamily = EditorFontFamily,
            EditorFontSize = Math.Clamp(EditorFontSize, 10, 24),
            EditorTabSize = EditorTabSize is 2 or 4 ? EditorTabSize : 4,
            EnableAutocomplete = EnableAutocomplete,
            EnableAutoCloseBrackets = EnableAutoCloseBrackets,
            ShowLineNumbers = ShowLineNumbers,
            HighlightCurrentLine = HighlightCurrentLine,
            WordWrap = WordWrap
        });
        _cli.Configure(OrionSdkRoot, UseSdkIntegration);
        UpdateSdkModeBadge();
        RefreshRecentProjects();
        RefreshPlugins();
        RefreshMcpPreview();
        StatusMessage = $"Settings saved • {SdkModeBadge}";
    }

    [RelayCommand]
    private async Task InstallAutoLoaderAsync()
    {
        SaveSettings();
        if (!_cli.IsSdkAvailable)
        {
            StatusMessage = "Auto-loader (winmm.dll) install requires the Orion SDK folder. Running in Standalone mode.";
            return;
        }
        var res = await _cli.RunOrionAsync(["install", "--game-dir", NmsGameDir], (_, msg) => StatusMessage = msg);
        StatusMessage = res.ExitCode == 0 ? "Auto-loader installed (winmm.dll -> OrionCore.dll)." : "Auto-loader install failed.";
    }

    [RelayCommand]
    private void EditOffsets()
    {
        var candidates = new List<string>();
        if (!string.IsNullOrWhiteSpace(NmsGameDir))
            candidates.Add(Path.Combine(NmsGameDir.Trim(), "GAMEDATA", "MODS", "orion_offsets.ini"));
        var sdkRoot = OrionSdkRoot.Trim();
        if (string.IsNullOrWhiteSpace(sdkRoot))
            sdkRoot = _cli.SdkRoot ?? string.Empty;
        if (!string.IsNullOrWhiteSpace(sdkRoot))
        {
            candidates.Add(Path.Combine(sdkRoot, "mods", "orion_offsets.ini"));
            candidates.Add(Path.Combine(sdkRoot, "runtime", "orion_offsets.ini"));
        }

        var target = candidates.FirstOrDefault(File.Exists);
        if (target is null)
        {
            StatusMessage = "orion_offsets.ini not found. Launch NMS once or set the Orion SDK folder.";
            return;
        }

        System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(target) { UseShellExecute = true });
        StatusMessage = $"Opened {target}";
    }

    [RelayCommand]
    private async Task RebuildRuntimeDllAsync()
    {
        SaveSettings();
        var sdkRoot = !string.IsNullOrWhiteSpace(OrionSdkRoot) ? OrionSdkRoot.Trim() : (_cli.SdkRoot ?? string.Empty);
        if (string.IsNullOrWhiteSpace(sdkRoot) || !File.Exists(Path.Combine(sdkRoot, "build.bat")))
        {
            StatusMessage = "Rebuild Runtime DLL requires the Orion SDK folder with build.bat.";
            return;
        }

        var gameOffsets = string.IsNullOrWhiteSpace(NmsGameDir)
            ? string.Empty
            : Path.Combine(NmsGameDir.Trim(), "GAMEDATA", "MODS", "orion_offsets.ini");
        var sdkOffsets = Path.Combine(sdkRoot, "mods", "orion_offsets.ini");
        if (!string.IsNullOrWhiteSpace(gameOffsets) && File.Exists(gameOffsets))
        {
            Directory.CreateDirectory(Path.GetDirectoryName(sdkOffsets)!);
            File.Copy(gameOffsets, sdkOffsets, overwrite: true);
        }

        StatusMessage = "Rebuilding OrionCore.dll + winmm.dll...";
        var exitCode = await Task.Run(() =>
        {
            var psi = new System.Diagnostics.ProcessStartInfo("cmd.exe", "/c build.bat")
            {
                WorkingDirectory = sdkRoot,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            using var proc = System.Diagnostics.Process.Start(psi);
            proc?.WaitForExit();
            return proc?.ExitCode ?? 1;
        });

        StatusMessage = exitCode == 0
            ? "OrionCore.dll rebuilt & offsets synced for all new mod exports."
            : $"Runtime DLL rebuild failed (exit code {exitCode}).";
    }

    [RelayCommand]
    private void TogglePluginInstall(PluginEntry? plugin)
    {
        if (plugin is null || plugin.Category == PluginCategory.Essential) return;
        plugin.IsInstalled = !plugin.IsInstalled;
        if (plugin.IsInstalled)
        {
            plugin.IsEnabled = true;
            if (plugin.Version is "—" or "GitHub") plugin.Version = "1.0.0";
        }
        else
        {
            plugin.IsEnabled = false;
        }
        _plugins.SavePluginState(Plugins);
        RefreshPlugins();
    }

    [RelayCommand]
    private void TogglePluginEnabled(PluginEntry? plugin)
    {
        if (plugin is null || !plugin.IsInstalled || plugin.Category == PluginCategory.Essential) return;
        var nextState = !plugin.IsEnabled;
        if (nextState && plugin.SwitchesModBackend)
        {
            foreach (var other in Plugins.Where(p => p.SwitchesModBackend && p.Id != plugin.Id))
                other.IsEnabled = false;
        }
        plugin.IsEnabled = nextState;
        _plugins.SavePluginState(Plugins);
        RefreshPlugins();
    }

    [RelayCommand]
    private void OpenPluginRepoUrl(PluginEntry? plugin)
    {
        if (plugin is null || string.IsNullOrWhiteSpace(plugin.RepoUrl)) return;
        try
        {
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(plugin.RepoUrl) { UseShellExecute = true });
        }
        catch { /* ignore */ }
    }

    [RelayCommand]
    private async Task DownloadWav2WemAsync()
    {
        PluginsStatusMessage = "Connecting to GitHub for wav2wem...";
        var installer = new OrionStudio.Core.Plugins.CommunityPluginInstallerService();
        var (ok, msg) = await installer.AutoDownloadFromGitHubAsync(
            "wav2wem",
            "https://github.com/pas2k/wav2wem",
            NmsGameDir,
            s => PluginsStatusMessage = s);
        PluginsStatusMessage = ok ? "✓ wav2wem downloaded & ready for WEM audio encoding!" : $"Failed to download wav2wem: {msg}";
        RefreshPlugins();
    }

    [RelayCommand]
    private async Task CheckCommunityUpdatesAsync()
    {
        var installer = new OrionStudio.Core.Plugins.CommunityPluginInstallerService();
        int updatesFound = 0;
        foreach (var p in CommunityPlugins.Where(x => !string.IsNullOrWhiteSpace(x.RepoUrl)))
        {
            var res = await installer.CheckGitHubUpdateAsync(p.Id, p.RepoUrl);
            p.HasUpdateAvailable = res.HasUpdate;
            p.LatestVersionTag = res.LatestTag;
            if (res.HasUpdate) updatesFound++;
        }
        PluginsStatusMessage = updatesFound > 0
            ? $"{updatesFound} non-essential plugin update(s) available on GitHub!"
            : "All non-essential plugins checked — up to date.";
        RefreshPlugins();
    }

    [RelayCommand]
    private async Task UpdateCommunityPluginAsync(PluginEntry? plugin)
    {
        if (plugin is null || string.IsNullOrWhiteSpace(plugin.RepoUrl)) return;
        var installer = new OrionStudio.Core.Plugins.CommunityPluginInstallerService();
        var (ok, msg) = await installer.AutoDownloadFromGitHubAsync(
            plugin.Id,
            plugin.RepoUrl,
            NmsGameDir,
            s => PluginsStatusMessage = s);
        if (ok)
        {
            plugin.IsInstalled = true;
            plugin.IsEnabled = true;
            plugin.HasUpdateAvailable = false;
            var manifest = installer.LoadManifest(plugin.Id);
            if (manifest is not null && !string.IsNullOrWhiteSpace(manifest.InstalledTag))
                plugin.Version = manifest.InstalledTag;
            _plugins.SavePluginState(Plugins);
            RefreshPlugins();
        }
        PluginsStatusMessage = msg;
    }

    public void LoadMcpConfig(string? projectDir)
    {
        var cfg = _mcp.LoadConfig(projectDir, NmsGameDir);
        McpServerName = cfg.ServerName;
        McpTargetProjectDir = cfg.TargetProjectDir;
        McpReadOnly = cfg.ReadOnly;
        McpAllowLiveIpc = cfg.AllowLiveIpc;
        McpNotifyUi = cfg.NotifyUi;

        McpTools.Clear();
        var enabledSet = cfg.EnabledTools.Count > 0 ? new HashSet<string>(cfg.EnabledTools) : null;
        foreach (var tool in _mcp.CreateDefaultTools())
        {
            if (enabledSet is not null)
                tool.IsEnabled = enabledSet.Contains(tool.Id);
            tool.PropertyChanged += (_, _) => RefreshMcpPreview();
            McpTools.Add(tool);
        }
        RefreshMcpPreview();
    }

    public McpProjectConfig BuildMcpConfig() => new()
    {
        ServerName = string.IsNullOrWhiteSpace(McpServerName) ? "orion-studio" : McpServerName.Trim(),
        TargetProjectDir = McpTargetProjectDir.Trim(),
        NmsGameDir = NmsGameDir.Trim(),
        ReadOnly = McpReadOnly,
        AllowLiveIpc = McpAllowLiveIpc,
        NotifyUi = McpNotifyUi,
        EnabledTools = McpTools.Where(t => t.IsEnabled).Select(t => t.Id).ToList()
    };

    public void RefreshMcpPreview()
    {
        if (_mcp is null) return;
        var cfg = BuildMcpConfig();
        McpClientConfigPath = _mcp.GetClientTargetPath(McpSelectedClient, cfg.TargetProjectDir);
        McpGeneratedJson = _mcp.GenerateClientJson(McpSelectedClient, cfg);
    }

    [RelayCommand]
    private void SelectMcpClient(string client) => McpSelectedClient = client;

    [RelayCommand]
    private void SaveMcpConfig()
    {
        var path = _mcp.SaveConfig(BuildMcpConfig());
        McpStatusMessage = $"Saved project MCP policy: {path}";
    }

    [RelayCommand]
    private async Task WriteMcpClientConfigAsync()
    {
        var cfg = BuildMcpConfig();
        _mcp.SaveConfig(cfg);
        var path = await _mcp.WriteClientConfigAsync(McpSelectedClient, cfg);
        McpStatusMessage = $"Updated {McpSelectedClient} config at: {path}";
    }

    [RelayCommand]
    private async Task TestMcpServerAsync()
    {
        McpStatusMessage = "Running stdio JSON-RPC handshake (initialize + tools/list)...";
        var res = await _mcp.TestHandshakeAsync(BuildMcpConfig());
        IsMcpVerified = res.Success;
        McpStatusMessage = res.Summary;
        McpTestOutput = string.IsNullOrWhiteSpace(res.RawOutput) ? res.Summary : res.RawOutput;
    }
}
