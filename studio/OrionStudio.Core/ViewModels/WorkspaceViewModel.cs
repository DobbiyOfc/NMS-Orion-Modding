using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class WorkspaceViewModel : ObservableObject
{
    private readonly ProjectService _projects;
    private readonly PakBrowserService _pakBrowser;
    private readonly LuauAnalysisService _luau;
    private readonly HudCodeParserService _hudParser;
    private readonly ModelConverterService _converter;
    private readonly RuntimeIpcService _ipc;
    private readonly OrionCliService _cli;
    private readonly StudioSettingsService _settings;
    private readonly StudioToolsService _benchmark;
    private readonly AdvancedTestRunnerService _testRunner;
    private readonly ModConflictsWatcherService _conflictsWatcher = new();
    private FileSystemWatcher? _projectWatcher;
    private System.Timers.Timer? _autoSaveTimer;
    private System.Timers.Timer? _watcherDebounceTimer;
    private readonly object _watcherSync = new();
    private readonly HashSet<string> _pendingChangedFiles = new(StringComparer.OrdinalIgnoreCase);
    private bool _pendingTreeRefresh;
    private readonly Dictionary<string, DateTime> _recentSelfWrites = new(StringComparer.OrdinalIgnoreCase);

    [ObservableProperty] private bool _autoSaveEnabled = true;

    private List<PakFileEntry> _allPakEntries = [];
    private readonly List<string> _pakHistory = [""];
    private int _pakHistoryIndex;
    private List<ApiNamespaceItem> _allApiItems = [];
    private readonly List<LogEntry> _allLogs = [];
    private readonly SynchronizationContext? _uiContext = SynchronizationContext.Current;

    public ObservableCollection<DocumentViewModelBase> OpenDocuments { get; } = [];
    public ObservableCollection<ProjectTreeNode> ProjectTree { get; } = [];
    public ObservableCollection<PakFolderNode> PakFolders { get; } = [];
    [ObservableProperty] private ObservableCollection<PakFileEntry> _filteredPakFiles = [];
    public ObservableCollection<ApiNamespaceItem> ApiCatalog { get; } = [];
    [ObservableProperty] private string _apiSearchQuery = string.Empty;
    [ObservableProperty] private string _apiSummary = string.Empty;
    public ObservableCollection<LogEntry> VisibleLogs { get; } = [];

    [ObservableProperty] private OrionProject? _activeProject;
    [ObservableProperty] private DocumentViewModelBase? _activeDocument;
    [ObservableProperty] private FileMetadataInfo _selectedFileInfo = new();

    // Project Explorer starts COLLAPSED by default (WolvenKit clean workspace)
    [ObservableProperty] private bool _isProjectExplorerVisible;
    [ObservableProperty] private bool _isAssetBrowserVisible = true;
    [ObservableProperty] private bool _isApiBrowserVisible;
    [ObservableProperty] private bool _isBottomPanelVisible = true;

    [ObservableProperty] private string _projectFilter = "ALL";
    [ObservableProperty] private string _pakSearchQuery = string.Empty;
    [ObservableProperty] private string _selectedPakPrefix = string.Empty;
    [ObservableProperty] private string _pakBreadcrumbPath = "PCBANKS /";
    [ObservableProperty] private string _pakFilterSummary = "Loading PCBANKS index...";
    [ObservableProperty] private bool _modBrowserOnly;
    [ObservableProperty] private int _liveConflictCount;
    [ObservableProperty] private int _activeOutputTabIndex; // 0 = Output (Unified), 1 = Tests, 2 = Console / REPL
    [ObservableProperty] private LiveTelemetrySnapshot _liveTelemetry = new();
    [ObservableProperty] private string _replInput = "return nms:GetService(\"Player\"):GetUnits()";
    public ObservableCollection<string> ReplHistory { get; } = [];
    public ObservableCollection<TestLogLine> TestLogs { get; } = [];
    [ObservableProperty] private string _testStatusSummary = "Ready";
    [ObservableProperty] private string _testStatusColorHex = "#94A3B8";
    [ObservableProperty] private bool _isRunningTests;

    // Unified Real-Time Output & NMS Live State
    [ObservableProperty] private string _outputSourceFilter = "ALL"; // ALL | Build | Test | Live
    [ObservableProperty] private string _outputSearchQuery = string.Empty;
    [ObservableProperty] private int _outputErrorCount;
    [ObservableProperty] private bool _isNmsRunning;
    [ObservableProperty] private bool _isLiveLogConnected;
    [ObservableProperty] private bool _isDevLogPaused;
    [ObservableProperty] private bool _devAutoScroll = true;

    // Dev-only Real-Time Logs & Console (legacy props kept for compatibility)
    [ObservableProperty] private bool _isDeveloperMode;
    [ObservableProperty] private bool _devFilterErrorsOnly;
    [ObservableProperty] private string _devFilterQuery = string.Empty;
    [ObservableProperty] private string _devConsoleInput = string.Empty;
    public ObservableCollection<DevConsoleLine> FilteredDevConsoleLines { get; } = [];

    public bool HasLiveConflicts => LiveConflictCount > 0;
    public string ConflictsBadgeText => LiveConflictCount > 0 ? $"Conflicts ({LiveConflictCount})" : "Conflicts";
    public bool CanPakNavigateBack => _pakHistoryIndex > 0;
    public bool CanPakNavigateForward => _pakHistoryIndex < _pakHistory.Count - 1;

    partial void OnLiveConflictCountChanged(int value)
    {
        OnPropertyChanged(nameof(HasLiveConflicts));
        OnPropertyChanged(nameof(ConflictsBadgeText));
    }

    partial void OnActiveDocumentChanged(DocumentViewModelBase? value)
    {
        if (value is ModelConverterViewModel or AnimationEditorViewModel)
        {
            IsApiBrowserVisible = false;
            IsBottomPanelVisible = false;
            IsAssetBrowserVisible = false;
            IsProjectExplorerVisible = false;
        }
    }

    [ObservableProperty] private bool _showErrors = true;
    [ObservableProperty] private bool _showWarnings = true;
    [ObservableProperty] private bool _showSuccess = true;
    [ObservableProperty] private bool _showImportant = true;
    [ObservableProperty] private bool _showDebug = true;

    public bool HasOpenDocuments => OpenDocuments.Count > 0;

    public event EventHandler? ReturnHomeRequested;
    public event EventHandler<AssetPreviewRequest>? AssetPreviewRequested;
    public event EventHandler<StudioOperationState>? OperationFeedbackRequested;
    public event EventHandler<string?>? ModGuardRequested;
    public event EventHandler? ModManifestEditorRequested;

    [RelayCommand]
    private void OpenModManifestEditor() => ModManifestEditorRequested?.Invoke(this, EventArgs.Empty);

    public ModManifestEditorViewModel? CreateModManifestEditorViewModel()
    {
        if (ActiveProject is null || string.IsNullOrWhiteSpace(ActiveProject.RootDirectory))
            return null;
        return new ModManifestEditorViewModel(_projects, ActiveProject.RootDirectory, ActiveProject);
    }

    public void OnModManifestSaved(string savedPath)
    {
        if (ActiveProject is not null)
        {
            var manifest = _projects.LoadModManifest(ActiveProject.RootDirectory, ActiveProject);
            if (!string.IsNullOrWhiteSpace(manifest.Name))
                ActiveProject.Name = manifest.Name;
            if (!string.IsNullOrWhiteSpace(manifest.Id))
                ActiveProject.ModId = manifest.Id;
            if (!string.IsNullOrWhiteSpace(manifest.Profile))
                ActiveProject.Profile = manifest.Profile;
            RefreshProjectTree();
        }
        AppendLog(LogSeverity.Success, $"Saved orion_mod.json -> {savedPath}");
    }

    [RelayCommand]
    private void ToggleBottomPanel() => IsBottomPanelVisible = !IsBottomPanelVisible;

    public WorkspaceViewModel(
        ProjectService projects,
        PakBrowserService pakBrowser,
        LuauAnalysisService luau,
        HudCodeParserService hudParser,
        ModelConverterService converter,
        RuntimeIpcService ipc,
        OrionCliService cli,
        StudioSettingsService settings)
    {
        _projects = projects;
        _pakBrowser = pakBrowser;
        _luau = luau;
        _hudParser = hudParser;
        _converter = converter;
        _ipc = ipc;
        _cli = cli;
        _settings = settings;
        _benchmark = new StudioToolsService(cli);
        _testRunner = new AdvancedTestRunnerService(cli, luau, _communityInstaller);

        OpenDocuments.CollectionChanged += (_, _) => OnPropertyChanged(nameof(HasOpenDocuments));
        foreach (var f in _pakBrowser.BuildDefaultFolderTree())
            PakFolders.Add(f);
        _allApiItems = _luau.LoadApiCatalog();
        ApplyApiFilter();

        _conflictsWatcher.ModsFolderChanged += (_, _) => _ = RefreshLiveConflictsCountAsync();
        _conflictsWatcher.Watch(_settings.Load().NmsGameDir);
        _ = RefreshLiveConflictsCountAsync();

        _ = LoadPakIndexAsync();
        IsDeveloperMode = _settings.Current.DeveloperMode;
        StartLiveLogWatcher();
        AppendLog(LogSeverity.Success, $"Orion Studio workspace initialized ({_allApiItems.Count} @orion/v1 API symbols loaded).");
    }

    public void OpenDiffTab(string filePath, string mode = "vanilla", string? compareFile = null)
    {
        if (string.IsNullOrWhiteSpace(filePath) || !File.Exists(filePath)) return;
        var cid = $"diff::{mode}::{filePath}";
        var existing = OpenDocuments.OfType<DiffDocumentViewModel>().FirstOrDefault(d => d.ContentId == cid);
        if (existing is not null)
        {
            ActiveDocument = existing;
            _ = existing.RefreshAsync();
            return;
        }
        var vm = new DiffDocumentViewModel(filePath, mode, compareFile, _benchmark, () => _settings.Load().NmsGameDir, AppendLog);
        OpenDocuments.Add(vm);
        ActiveDocument = vm;
        _ = vm.RefreshAsync();
    }

    [RelayCommand]
    private void DiffActiveDocumentVanilla()
    {
        if (ActiveDocument is not null && !string.IsNullOrWhiteSpace(ActiveDocument.FilePath) && File.Exists(ActiveDocument.FilePath))
            OpenDiffTab(ActiveDocument.FilePath, "vanilla");
        else
            AppendLog(LogSeverity.Warning, "Open a project file first to run Diff vs Vanilla.");
    }

    [RelayCommand]
    private void DiffActiveDocumentBackup()
    {
        if (ActiveDocument is not null && !string.IsNullOrWhiteSpace(ActiveDocument.FilePath) && File.Exists(ActiveDocument.FilePath))
            OpenDiffTab(ActiveDocument.FilePath, "backup");
        else
            AppendLog(LogSeverity.Warning, "Open a project file first to run Diff vs Backup.");
    }

    [RelayCommand]
    public void OpenDiagnosticsWorkbench(int subTab = 0)
    {
        var existing = OpenDocuments.OfType<DiagnosticsWorkbenchViewModel>().FirstOrDefault();
        if (existing is null)
        {
            existing = new DiagnosticsWorkbenchViewModel(
                _benchmark,
                () => _settings.Load().NmsGameDir,
                () => ActiveProject?.RootDirectory,
                (fp, mode) => OpenDiffTab(fp, mode),
                AppendLog);
            existing.ConflictCountUpdated += (_, cnt) => LiveConflictCount = cnt;
            OpenDocuments.Add(existing);
        }
        existing.SelectedSubTabIndex = subTab;
        ActiveDocument = existing;
        if (subTab == 0) _ = existing.RefreshConflictsAsync();
        else if (subTab == 1) _ = existing.ScanOodAsync();
        else _ = existing.RunDryRunAsync();
    }

    [RelayCommand]
    public void OpenRttiExplorer()
    {
        var existing = OpenDocuments.OfType<RttiExplorerViewModel>().FirstOrDefault();
        if (existing is null)
        {
            existing = new RttiExplorerViewModel(_benchmark, () => _settings.Load().NmsGameDir, OpenPakEntryByVPath, AppendLog);
            OpenDocuments.Add(existing);
            _ = existing.RefreshAsync();
        }
        ActiveDocument = existing;
    }

    [RelayCommand]
    public void OpenGameResearch()
    {
        var existing = OpenDocuments.OfType<GameResearchViewModel>().FirstOrDefault();
        if (existing is null)
        {
            existing = new GameResearchViewModel(_benchmark, () => _settings.Load().NmsGameDir, OpenPakEntryByVPath, AppendLog);
            OpenDocuments.Add(existing);
        }
        ActiveDocument = existing;
    }

    [RelayCommand]
    public void OpenQueryRunner()
    {
        var existing = OpenDocuments.OfType<QueryRunnerViewModel>().FirstOrDefault();
        if (existing is null)
        {
            existing = new QueryRunnerViewModel(_benchmark, () => _settings.Load().NmsGameDir, AppendLog);
            OpenDocuments.Add(existing);
        }
        ActiveDocument = existing;
    }

    [ObservableProperty] private string _activeBackendId = "orion-luau";
    [ObservableProperty] private string _activeBackendLabel = "Orion NMS Luau";
    private readonly OrionStudio.Core.Plugins.CommunityPluginInstallerService _communityInstaller = new();

    public bool IsOrionBackend =>
        string.Equals(ActiveBackendId, OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau, StringComparison.OrdinalIgnoreCase) ||
        string.Equals(ActiveBackendId, OrionStudio.Core.Plugins.ProjectBackendResolver.HybridMod, StringComparison.OrdinalIgnoreCase);

    public bool IsNmsPyBackend =>
        string.Equals(ActiveBackendId, OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPy, StringComparison.OrdinalIgnoreCase);

    public string ApiPanelTitle => IsOrionBackend ? "API @orion/v1" : $"API ({ActiveBackendLabel})";
    public string InsertAssetButtonLabel => IsOrionBackend ? "⚡ Insert in Luau" : $"⚡ Insert ({ActiveBackendLabel})";

    partial void OnActiveBackendIdChanged(string value)
    {
        OnPropertyChanged(nameof(IsOrionBackend));
        OnPropertyChanged(nameof(IsNmsPyBackend));
        OnPropertyChanged(nameof(ApiPanelTitle));
        OnPropertyChanged(nameof(InsertAssetButtonLabel));
        if (!IsOrionBackend && ActiveOutputTabIndex >= 2)
            ActiveOutputTabIndex = 0;
    }

    public void SetPyMhfModsFolder(string folderPath)
    {
        if (string.IsNullOrWhiteSpace(folderPath)) return;
        _communityInstaller.EnsurePyMhfLocalConfig(folderPath, _settings.Current.NmsGameDir);
        AppendLog(LogSeverity.Success, $"[NMS.py] pyMHF mods folder set to: {folderPath}");
    }

    public string GetPyMhfModsFolder() => _communityInstaller.GetPyMhfModsDirectory();

    partial void OnActiveBackendLabelChanged(string value)
    {
        OnPropertyChanged(nameof(ApiPanelTitle));
        OnPropertyChanged(nameof(InsertAssetButtonLabel));
    }

    public void LoadProject(OrionProject project)
    {
        ActiveProject = project;
        ActiveBackendId = OrionStudio.Core.Plugins.ProjectBackendResolver.ResolveBackendId(project);
        project.BackendPluginId = ActiveBackendId;
        var backend = OrionStudio.Core.Plugins.ProjectBackendResolver.CreateBackend(ActiveBackendId, _communityInstaller);
        ActiveBackendLabel = backend?.DisplayName ?? "Orion NMS Luau";

        var (manifestCreated, manifestPath) = _projects.EnsureOrionManifestForPath(project.RootDirectory, project);
        if (manifestCreated)
            AppendLog(LogSeverity.Important, $"Auto-created missing orion_mod.json -> {manifestPath}");

        RefreshProjectTree();
        RefreshAssetBrowserTree();
        OpenDocuments.Clear();

        string? entryFile = null;
        if (backend is not null)
        {
            entryFile = Directory.GetFiles(project.RootDirectory, $"*{backend.PrimaryFileExtension}", SearchOption.AllDirectories)
                .FirstOrDefault();
            _ = LoadBackendApiCatalogAsync(backend);
        }
        else
        {
            var mainLuau = Path.Combine(project.RootDirectory, project.SourceRoot, "scripts", "main.luau");
            entryFile = File.Exists(mainLuau)
                ? mainLuau
                : Directory.GetFiles(project.RootDirectory, "*.luau", SearchOption.AllDirectories).FirstOrDefault();
            _allApiItems = _luau.LoadApiCatalog();
            ApplyApiFilter();
        }

        if (!string.IsNullOrWhiteSpace(entryFile) && File.Exists(entryFile))
            OpenFile(entryFile);

        StartProjectWatcher(project.RootDirectory);
        AppendLog(LogSeverity.Important, $"Loaded project '{project.Name}' [{ActiveBackendLabel}] ({project.RootDirectory}).");
    }

    [RelayCommand]
    private async Task OpenSelectedInBlenderAsync()
    {
        var target = !string.IsNullOrWhiteSpace(SelectedFileInfo.ParentScenePath)
            ? SelectedFileInfo.ParentScenePath
            : SelectedFileInfo.FullPath;
        if (string.IsNullOrWhiteSpace(target) || !File.Exists(target))
        {
            AppendLog(LogSeverity.Warning, "Select a 3D model or .SCENE.MBIN before opening in Blender.");
            return;
        }
        var (ok, msg) = await _communityInstaller.LaunchInBlenderAsync(target);
        AppendLog(ok ? LogSeverity.Success : LogSeverity.Warning, msg);
    }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsObjectsExplorerMode))]
    [NotifyPropertyChangedFor(nameof(IsFilesExplorerMode))]
    [NotifyPropertyChangedFor(nameof(IsWorkspaceExplorerMode))]
    private string _explorerMode = "Objects";

    public bool IsObjectsExplorerMode
    {
        get => string.Equals(ExplorerMode, "Objects", StringComparison.OrdinalIgnoreCase);
        set
        {
            if (value) ExplorerMode = "Objects";
            else if (IsObjectsExplorerMode) ExplorerMode = "Files";
        }
    }

    public bool IsFilesExplorerMode => string.Equals(ExplorerMode, "Files", StringComparison.OrdinalIgnoreCase);
    public bool IsWorkspaceExplorerMode => string.Equals(ExplorerMode, "Workspace", StringComparison.OrdinalIgnoreCase);

    public ObservableCollection<ModWorkspaceAssetItem> WorkspaceAssets { get; } = [];
    public ObservableCollection<ModWorkspaceNode> WorkspaceTree { get; } = [];
    [ObservableProperty] private string _workspaceSummaryText = "0 assets";
    [ObservableProperty] private string _workspaceBuildStatusText = "No modified assets";
    [ObservableProperty] private string _workspacePackageMode = "loose";
    [ObservableProperty] private bool _isBuildingWorkspace;

    public bool IsLoosePackageMode
    {
        get => string.Equals(WorkspacePackageMode, "loose", StringComparison.OrdinalIgnoreCase);
        set { if (value) { WorkspacePackageMode = "loose"; OnPropertyChanged(nameof(IsLoosePackageMode)); OnPropertyChanged(nameof(IsPakPackageMode)); } }
    }

    public bool IsPakPackageMode
    {
        get => string.Equals(WorkspacePackageMode, "pak", StringComparison.OrdinalIgnoreCase);
        set { if (value) { WorkspacePackageMode = "pak"; OnPropertyChanged(nameof(IsLoosePackageMode)); OnPropertyChanged(nameof(IsPakPackageMode)); } }
    }

    [RelayCommand]
    private void SetExplorerMode(string? mode)
    {
        if (string.Equals(mode, "Files", StringComparison.OrdinalIgnoreCase))
            ExplorerMode = "Files";
        else if (string.Equals(mode, "Workspace", StringComparison.OrdinalIgnoreCase))
            ExplorerMode = "Workspace";
        else
            ExplorerMode = "Objects";

        if (IsWorkspaceExplorerMode)
            ReloadWorkspaceAssetsFromManifest();
        else
            RefreshProjectTree();
    }

    [RelayCommand]
    private void SetWorkspacePackageMode(string? mode)
    {
        WorkspacePackageMode = string.Equals(mode, "pak", StringComparison.OrdinalIgnoreCase) ? "pak" : "loose";
        if (WorkspacePackageMode == "pak")
            AppendLog(LogSeverity.Warning, "[Legacy] .pak archives are ignored by NMS 5.50+ in GAMEDATA/MODS. Loose Files is recommended.");
        OnPropertyChanged(nameof(IsLoosePackageMode));
        OnPropertyChanged(nameof(IsPakPackageMode));
    }

    public void RefreshProjectTree()
    {
        ProjectTree.Clear();
        if (ActiveProject is null)
        {
            WorkspaceAssets.Clear();
            WorkspaceTree.Clear();
            WorkspaceSummaryText = "0 assets";
            WorkspaceBuildStatusText = "No project open";
            return;
        }
        if (IsOrionBackend)
            _projects.SyncOrionAssetsModule(ActiveProject);
        var nodes = IsObjectsExplorerMode
            ? _projects.BuildEngineObjectTree(ActiveProject)
            : _projects.BuildProjectTree(ActiveProject, ProjectFilter);
        foreach (var node in nodes)
            ProjectTree.Add(node);
        ReloadWorkspaceAssetsFromManifest();
    }

    public void ReloadWorkspaceAssetsFromManifest()
    {
        WorkspaceAssets.Clear();
        WorkspaceTree.Clear();
        if (ActiveProject is null)
        {
            WorkspaceSummaryText = "0 assets";
            WorkspaceBuildStatusText = "No project open";
            return;
        }

        var manifestPath = Path.Combine(ActiveProject.RootDirectory, "assets_manifest.json");
        if (!File.Exists(manifestPath))
        {
            WorkspaceSummaryText = "0 assets";
            WorkspaceBuildStatusText = "Use Asset Browser → Add to Project";
            return;
        }

        try
        {
            using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(manifestPath));
            if (!doc.RootElement.TryGetProperty("assets", out var arr) || arr.ValueKind != System.Text.Json.JsonValueKind.Array)
                return;

            int modifiedCount = 0;
            int errorCount = 0;
            foreach (var el in arr.EnumerateArray())
            {
                var vpath = el.TryGetProperty("vpath", out var vp) ? vp.GetString() ?? "" : "";
                var wsRel = el.TryGetProperty("workspace_rel", out var wr) ? wr.GetString() ?? "" : "";
                var baseSha = el.TryGetProperty("workspace_base_sha256", out var bsh) ? bsh.GetString() ?? "" : "";
                var status = el.TryGetProperty("status", out var st) ? st.GetString() ?? "extracted" : "extracted";
                var converted = el.TryGetProperty("converted", out var cv) && cv.ValueKind == System.Text.Json.JsonValueKind.True;
                var gameUpdated = el.TryGetProperty("game_updated", out var gu) && gu.ValueKind == System.Text.Json.JsonValueKind.True;
                var wsFull = string.IsNullOrEmpty(wsRel) ? "" : Path.Combine(ActiveProject.RootDirectory, wsRel.Replace('/', Path.DirectorySeparatorChar));

                bool isModified = false;
                if (!string.IsNullOrEmpty(wsFull) && File.Exists(wsFull) && !string.IsNullOrEmpty(baseSha))
                {
                    using var sha = System.Security.Cryptography.SHA256.Create();
                    using var fs = File.OpenRead(wsFull);
                    var curSha = Convert.ToHexString(sha.ComputeHash(fs)).ToLowerInvariant();
                    isModified = !string.Equals(curSha, baseSha, StringComparison.OrdinalIgnoreCase);
                    if (isModified && status != "compiled" && status != "error")
                        status = "modified";
                }
                else if (!string.IsNullOrEmpty(wsFull) && !File.Exists(wsFull))
                {
                    status = "missing";
                }

                if (isModified) modifiedCount++;
                if (status == "error") errorCount++;

                WorkspaceAssets.Add(new ModWorkspaceAssetItem
                {
                    Name = Path.GetFileName(string.IsNullOrEmpty(wsRel) ? vpath : wsRel),
                    VPath = vpath,
                    AssetType = el.TryGetProperty("type", out var tp) ? tp.GetString() ?? "asset" : "asset",
                    Status = status,
                    PakSource = el.TryGetProperty("pak_source", out var ps) ? ps.GetString() ?? "" : "",
                    SourceRel = el.TryGetProperty("source_rel", out var sr) ? sr.GetString() ?? "" : "",
                    WorkspaceRel = wsRel,
                    WorkspaceFullPath = wsFull,
                    CompiledRel = el.TryGetProperty("compiled_rel", out var cr) && cr.ValueKind == System.Text.Json.JsonValueKind.String ? cr.GetString() ?? "" : "",
                    LastError = el.TryGetProperty("last_error", out var le) && le.ValueKind == System.Text.Json.JsonValueKind.String ? le.GetString() ?? "" : "",
                    Modified = isModified,
                    Converted = converted,
                    GameUpdated = gameUpdated,
                    Origin = el.TryGetProperty("origin", out var og) && og.ValueKind == System.Text.Json.JsonValueKind.String ? og.GetString() ?? "selected" : "selected",
                    RequiredBySummary = el.TryGetProperty("required_by", out var rb) && rb.ValueKind == System.Text.Json.JsonValueKind.Array
                        ? string.Join(", ", rb.EnumerateArray().Select(x => Path.GetFileName(x.GetString() ?? "")).Take(3))
                        : string.Empty
                });
            }

            // Selected assets first, then their dependencies (stable order inside each group)
            var ordered = WorkspaceAssets.OrderBy(a => a.IsDependency).ThenBy(a => a.VPath, StringComparer.OrdinalIgnoreCase).ToList();
            WorkspaceAssets.Clear();
            foreach (var a in ordered) WorkspaceAssets.Add(a);

            var depCount = WorkspaceAssets.Count(a => a.IsDependency);
            WorkspaceSummaryText = depCount > 0
                ? $"{WorkspaceAssets.Count - depCount} selected + {depCount} dependencies"
                : $"{WorkspaceAssets.Count} asset{(WorkspaceAssets.Count == 1 ? "" : "s")}";
            WorkspaceBuildStatusText = errorCount > 0
                ? $"{errorCount} error(s) · {modifiedCount} modified"
                : modifiedCount > 0
                    ? $"{modifiedCount} modified asset{(modifiedCount == 1 ? "" : "s")}"
                    : "All assets up to date";
        }
        catch (Exception ex)
        {
            AppendLog(LogSeverity.Warning, $"Failed to read assets_manifest.json: {ex.Message}");
        }
        finally
        {
            BuildWorkspaceTree();
        }
    }

    public void BuildWorkspaceTree()
    {
        WorkspaceTree.Clear();
        if (WorkspaceAssets.Count == 0) return;

        var selectedItems = WorkspaceAssets.Where(a => !a.IsDependency).ToList();
        var depItems = WorkspaceAssets.Where(a => a.IsDependency).ToList();

        // 1. Selected Assets Group (expanded)
        if (selectedItems.Count > 0)
        {
            var projGroup = new ModWorkspaceNode
            {
                Name = $"⭐ Project Assets ({selectedItems.Count})",
                IsFolder = true,
                IsExpanded = true,
                IconKey = "folder-source",
                StatusBrushHex = selectedItems.Any(a => a.Modified) ? "#FBBF24" : "#38BDF8",
                CountText = selectedItems.Count(a => a.Modified) > 0 ? $"{selectedItems.Count(a => a.Modified)} modified" : ""
            };

            PopulateAssetTreeBranch(projGroup, selectedItems);
            WorkspaceTree.Add(projGroup);
        }

        // 2. Dependencies Group (collapsed by default to keep workspace organized)
        if (depItems.Count > 0)
        {
            var depGroup = new ModWorkspaceNode
            {
                Name = $"📦 Dependencies ({depItems.Count:N0})",
                IsFolder = true,
                IsExpanded = false,
                IconKey = "folder-resources",
                StatusBrushHex = depItems.Any(a => a.Modified) ? "#FBBF24" : "#6B7280",
                CountText = depItems.Count(a => a.Modified) > 0 ? $"{depItems.Count(a => a.Modified)} modified" : $"{depItems.Count:N0} files"
            };

            var catOrder = new[] { "material", "texture", "geometry", "animation", "scene", "entity", "shader", "audio", "mbin", "asset" };
            var grouped = depItems.GroupBy(a => (a.AssetType ?? "asset").ToLowerInvariant())
                                  .OrderBy(g => {
                                      var idx = Array.IndexOf(catOrder, g.Key);
                                      return idx >= 0 ? idx : 999;
                                  });

            foreach (var grp in grouped)
            {
                var catName = grp.Key switch
                {
                    "material" => "Materials",
                    "texture" => "Textures (.dds)",
                    "geometry" => "Geometry (.pc)",
                    "animation" => "Animations",
                    "scene" => "Scenes",
                    "entity" => "Entities",
                    "shader" => "Shaders",
                    "audio" => "Audio",
                    _ => char.ToUpperInvariant(grp.Key[0]) + grp.Key[1..]
                };

                var catNode = new ModWorkspaceNode
                {
                    Name = $"{catName} ({grp.Count():N0})",
                    IsFolder = true,
                    IsExpanded = false,
                    IconKey = "folder-yellow",
                    StatusBrushHex = grp.Any(a => a.Modified) ? "#FBBF24" : "#6B7280",
                    CountText = grp.Count(a => a.Modified) > 0 ? $"{grp.Count(a => a.Modified)} modified" : ""
                };

                foreach (var item in grp.OrderBy(a => a.Name, StringComparer.OrdinalIgnoreCase))
                {
                    catNode.Children.Add(new ModWorkspaceNode
                    {
                        Name = item.Name,
                        IsFolder = false,
                        Item = item,
                        StatusBrushHex = item.StatusBrushHex,
                        CountText = item.StatusLabel,
                        IconKey = GetAssetIconKey(item)
                    });
                }

                depGroup.Children.Add(catNode);
            }

            WorkspaceTree.Add(depGroup);
        }
    }

    private static void PopulateAssetTreeBranch(ModWorkspaceNode root, IReadOnlyList<ModWorkspaceAssetItem> items)
    {
        if (items.Count <= 8)
        {
            foreach (var item in items)
            {
                root.Children.Add(new ModWorkspaceNode
                {
                    Name = item.Name,
                    IsFolder = false,
                    Item = item,
                    StatusBrushHex = item.StatusBrushHex,
                    CountText = item.StatusLabel,
                    IconKey = GetAssetIconKey(item)
                });
            }
            return;
        }

        var folderGroups = items.GroupBy(a => {
            var p = string.IsNullOrEmpty(a.WorkspaceRel) ? a.VPath : a.WorkspaceRel;
            var dir = Path.GetDirectoryName(p)?.Replace('\\', '/') ?? "";
            return dir;
        }).OrderBy(g => g.Key);

        foreach (var grp in folderGroups)
        {
            var folderName = string.IsNullOrEmpty(grp.Key) ? "Root" : grp.Key;
            var folderNode = new ModWorkspaceNode
            {
                Name = $"{folderName} ({grp.Count()})",
                IsFolder = true,
                IsExpanded = true,
                IconKey = "folder-yellow",
                StatusBrushHex = grp.Any(a => a.Modified) ? "#FBBF24" : "#38BDF8"
            };
            foreach (var item in grp.OrderBy(a => a.Name, StringComparer.OrdinalIgnoreCase))
            {
                folderNode.Children.Add(new ModWorkspaceNode
                {
                    Name = item.Name,
                    IsFolder = false,
                    Item = item,
                    StatusBrushHex = item.StatusBrushHex,
                    CountText = item.StatusLabel,
                    IconKey = GetAssetIconKey(item)
                });
            }
            root.Children.Add(folderNode);
        }
    }

    private static string GetAssetIconKey(ModWorkspaceAssetItem item)
    {
        var type = (item.AssetType ?? "").ToLowerInvariant();
        return type switch
        {
            "texture" => "file-dds",
            "scene" => "file-mbin",
            "geometry" => "file-mbin",
            "animation" => "file-anim",
            "audio" => "file-audio",
            "shader" => "file-shader",
            _ => "file-mbin"
        };
    }

    public async Task<(bool Ok, string Message)> AddPakFolderToProjectAsync(string folderPrefix, bool recursive)
    {
        if (ActiveProject is null)
        {
            const string msg = "Abra ou crie um projeto antes de adicionar assets.";
            AppendLog(LogSeverity.Warning, msg);
            return (false, msg);
        }
        if (string.IsNullOrWhiteSpace(folderPrefix))
        {
            const string msg = "Selecione uma pasta válida do PCBANKS.";
            AppendLog(LogSeverity.Warning, msg);
            return (false, msg);
        }

        IsProjectExplorerVisible = true;
        var normPrefix = folderPrefix.Replace('\\', '/').TrimStart('/');
        AppendLog(LogSeverity.Important, $"Adding PCBANKS folder '{normPrefix}' {(recursive ? "(with subfolders)" : "(flat)")} to Mod Workspace...");

        var args = new List<string> { "asset", "add", ActiveProject.RootDirectory, "--folder", normPrefix };
        if (!recursive) args.Add("--no-recursive");
        if (!string.IsNullOrWhiteSpace(_settings.Current.NmsGameDir))
        {
            args.Add("--game-dir");
            args.Add(_settings.Current.NmsGameDir);
        }

        var res = await _cli.RunOrionAsync(args.ToArray(), AppendLog);
        if (res.ExitCode == 0)
        {
            RefreshProjectTree();
            SetExplorerMode("Workspace");
            var okMsg = $"Pasta '{normPrefix}' adicionada ao Mod Workspace de '{ActiveProject.Name}'.";
            AppendLog(LogSeverity.Success, okMsg);
            return (true, okMsg);
        }
        var errMsg = $"Falha ao extrair pasta: {res.StdErr.Trim()}";
        return (false, errMsg);
    }

    [RelayCommand]
    private void OpenWorkspaceAsset(ModWorkspaceAssetItem? item)
    {
        if (item is null) return;
        if (!string.IsNullOrWhiteSpace(item.WorkspaceFullPath) && File.Exists(item.WorkspaceFullPath))
            OpenFile(item.WorkspaceFullPath);
        else
            AppendLog(LogSeverity.Warning, $"Workspace file not found: {item.WorkspaceRel}");
    }

    [RelayCommand]
    private async Task RefreshWorkspaceStatusAsync()
    {
        if (ActiveProject is null) return;
        var args = new List<string> { "asset", "status", ActiveProject.RootDirectory, "--check-game" };
        if (!string.IsNullOrWhiteSpace(_settings.Current.NmsGameDir))
        {
            args.Add("--game-dir");
            args.Add(_settings.Current.NmsGameDir);
        }
        await _cli.RunOrionAsync(args.ToArray(), AppendLog);
        ReloadWorkspaceAssetsFromManifest();
    }

    [RelayCommand]
    private async Task SyncWorkspaceUpdatesAsync()
    {
        if (ActiveProject is null) return;
        AppendLog(LogSeverity.Important, "Checking for NMS game updates on Mod Workspace assets...");
        var args = new List<string> { "asset", "sync", ActiveProject.RootDirectory };
        if (!string.IsNullOrWhiteSpace(_settings.Current.NmsGameDir))
        {
            args.Add("--game-dir");
            args.Add(_settings.Current.NmsGameDir);
        }
        var res = await _cli.RunOrionAsync(args.ToArray(), AppendLog);
        ReloadWorkspaceAssetsFromManifest();
        AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Warning,
            res.ExitCode == 0 ? "Mod Workspace synced with latest NMS files." : $"Sync finished with warnings: {res.StdErr.Trim()}");
    }

    [RelayCommand]
    private async Task BuildWorkspaceAssetsAsync() => await RunWorkspaceBuildInternalAsync(install: false);

    [RelayCommand]
    private async Task BuildAndInstallWorkspaceAssetsAsync() => await RunWorkspaceBuildInternalAsync(install: true);

    private async Task RunWorkspaceBuildInternalAsync(bool install)
    {
        if (ActiveProject is null)
        {
            AppendLog(LogSeverity.Warning, "Open or create a project first.");
            return;
        }
        IsBuildingWorkspace = true;
        try
        {
            await SaveAllAsync();
            AppendLog(LogSeverity.Important, $"Building Mod Workspace ({WorkspacePackageMode}{(install ? " + install" : "")})...");
            var args = new List<string>
            {
                "asset", "build", ActiveProject.RootDirectory,
                "--mode", WorkspacePackageMode
            };
            if (install) args.Add("--install");
            if (!string.IsNullOrWhiteSpace(_settings.Current.NmsGameDir))
            {
                args.Add("--game-dir");
                args.Add(_settings.Current.NmsGameDir);
            }
            var res = await _cli.RunOrionAsync(args.ToArray(), AppendLog);
            ReloadWorkspaceAssetsFromManifest();
            RefreshProjectTree();
            AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
                res.ExitCode == 0
                    ? (install ? "Mod Workspace built & installed to GAMEDATA/MODS." : "Mod Workspace build completed.")
                    : $"Workspace build failed: {res.StdErr.Trim()}");
        }
        finally
        {
            IsBuildingWorkspace = false;
        }
    }

    public void SelectProjectNode(ProjectTreeNode? node)
    {
        if (node is null) return;
        var hasPreview = !node.IsFolder && node.Kind is AssetDomainKind.Model3D or AssetDomainKind.Dds or AssetDomainKind.Audio or AssetDomainKind.Anim;
        var isModelOrAnim = node.EngineClass is "NmsModelPrefab" or "AnimationController" or "AnimationClip" ||
                            node.Kind is AssetDomainKind.Model3D or AssetDomainKind.Anim;
        SelectedFileInfo = new FileMetadataInfo
        {
            FileName = node.Name,
            FullPath = node.FullPath,
            RelativePath = string.IsNullOrWhiteSpace(node.NmsVPath) ? node.RelativePath : node.NmsVPath,
            FolderName = node.Bucket,
            KindLabel = node.KindLabel,
            RuntimeInfo = string.IsNullOrWhiteSpace(node.LuauSymbol) ? node.InfoSummary : node.LuauSymbol,
            IconKey = node.IconKey,
            EngineClass = string.IsNullOrWhiteSpace(node.EngineClass) ? "File" : node.EngineClass,
            NmsVPath = node.NmsVPath,
            LuauSymbol = node.LuauSymbol,
            ParentScenePath = string.IsNullOrWhiteSpace(node.ParentScenePath) ? node.FullPath : node.ParentScenePath,
            IsModelOrAnim = isModelOrAnim && !string.IsNullOrWhiteSpace(node.FullPath),
            HasPreview = hasPreview && !string.IsNullOrWhiteSpace(node.FullPath),
            HasLuauBinding = !string.IsNullOrWhiteSpace(node.LuauSymbol)
        };
    }

    public void OpenProjectNode(ProjectTreeNode node)
    {
        SelectProjectNode(node);
        if (node.EngineClass is "AnimationController" or "AnimationClip" && !string.IsNullOrWhiteSpace(node.ParentScenePath))
        {
            OpenAnimationEditor(node.ParentScenePath);
            return;
        }
        if (!string.IsNullOrWhiteSpace(node.FullPath) && File.Exists(node.FullPath))
            OpenFile(node.FullPath);
    }

    [RelayCommand]
    private void InsertSelectedAssetInScript()
    {
        if (string.IsNullOrWhiteSpace(SelectedFileInfo.LuauSymbol))
        {
            AppendLog(LogSeverity.Warning, "Select a 3D Model, Animation, Audio, or Texture in Explorer to insert into Luau.");
            return;
        }
        var backend = OrionStudio.Core.Plugins.ProjectBackendResolver.CreateBackend(ActiveBackendId, _communityInstaller);
        if (backend is not null)
        {
            var customSnippet = backend.GenerateAssetSnippet(SelectedFileInfo, ActiveProject);
            InsertSnippetIntoLuau(customSnippet);
            AppendLog(LogSeverity.Success, $"Inserted {backend.DisplayName} reference for '{SelectedFileInfo.FileName}'.");
            return;
        }
        var sym = SelectedFileInfo.LuauSymbol;
        string snippet;
        if (SelectedFileInfo.EngineClass == "NmsModelPrefab")
        {
            snippet =
                $"\n-- Spawn {SelectedFileInfo.FileName} via Explorer Registry\n" +
                $"local Assets = require(\"orion_assets\")\n" +
                $"local nodeId = {sym}.SpawnNearPlayer(4, 0, 4, 1.0)\n" +
                $"{sym}.PlayAnim(nodeId, \"IDLE\", true, 1.0)\n";
        }
        else if (SelectedFileInfo.EngineClass == "AnimationClip")
        {
            snippet = $"\n-- Play Animation '{SelectedFileInfo.FileName}'\nlocal Assets = require(\"orion_assets\")\n{sym}\n";
        }
        else if (SelectedFileInfo.EngineClass == "AudioAsset")
        {
            snippet = $"\n-- Play Audio '{SelectedFileInfo.FileName}'\nlocal nms = require(\"@orion/v1\")\nlocal Assets = require(\"orion_assets\")\nnms:GetService(\"SoundService\"):PlayAsset({sym})\n";
        }
        else
        {
            snippet = $"\nlocal Assets = require(\"orion_assets\")\nlocal assetPath = {sym}\n";
        }
        InsertSnippetIntoLuau(snippet);
        AppendLog(LogSeverity.Success, $"Inserted {SelectedFileInfo.EngineClass} '{SelectedFileInfo.FileName}' into active Luau script.");
    }

    [RelayCommand]
    private void OpenSelectedInAnimEditor()
    {
        var target = !string.IsNullOrWhiteSpace(SelectedFileInfo.ParentScenePath) ? SelectedFileInfo.ParentScenePath : SelectedFileInfo.FullPath;
        if (!string.IsNullOrWhiteSpace(target) && File.Exists(target))
            OpenAnimationEditor(target);
    }

    [RelayCommand]
    private void PreviewSelectedAsset()
    {
        if (!string.IsNullOrWhiteSpace(SelectedFileInfo.FullPath) && File.Exists(SelectedFileInfo.FullPath))
            PreviewLocalFile(SelectedFileInfo.FullPath);
    }

    partial void OnProjectFilterChanged(string value) => RefreshProjectTree();
    partial void OnPakSearchQueryChanged(string value) => ApplyPakFilter();
    partial void OnSelectedPakPrefixChanged(string value) => ApplyPakFilter();
    partial void OnApiSearchQueryChanged(string value) => ApplyApiFilter();

    public void OpenFile(string fullPath)
    {
        var (manifestCreated, manifestPath) = _projects.EnsureOrionManifestForPath(fullPath, ActiveProject);
        if (manifestCreated)
        {
            AppendLog(LogSeverity.Important, $"Auto-created missing orion_mod.json -> {manifestPath}");
            RefreshProjectTree();
        }

        var existing = OpenDocuments.FirstOrDefault(d => string.Equals(d.FilePath, fullPath, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            ActiveDocument = existing;
            return;
        }

        var name = Path.GetFileName(fullPath);
        var (kind, icon, label, _) = ProjectService.ClassifyFile(name);
        SelectedFileInfo = new FileMetadataInfo
        {
            FileName = name,
            RelativePath = ActiveProject is not null ? Path.GetRelativePath(ActiveProject.RootDirectory, fullPath) : name,
            FolderName = Path.GetFileName(Path.GetDirectoryName(fullPath) ?? ""),
            KindLabel = label,
            IconKey = icon,
            RuntimeInfo = kind is AssetDomainKind.Luau or AssetDomainKind.HudLuau ? "Luau @orion/v1" : "NMS Asset"
        };

        var isXmlData = fullPath.EndsWith(".exml", StringComparison.OrdinalIgnoreCase) ||
                        fullPath.EndsWith(".mxml", StringComparison.OrdinalIgnoreCase) ||
                        fullPath.EndsWith(".xml", StringComparison.OrdinalIgnoreCase);

        if (kind is AssetDomainKind.Luau or AssetDomainKind.HudLuau || isXmlData)
        {
            var code = File.Exists(fullPath) ? File.ReadAllText(fullPath) : "";
            var doc = new LuauDocumentViewModel(
                name,
                fullPath,
                code,
                _luau,
                _hudParser,
                AppendLog,
                onCheck: fp => RunTestRunnerActionAsync("check", fp),
                onCompile: fp => RunTestRunnerActionAsync("compile", fp),
                onAdvancedTest: fp => RunTestRunnerActionAsync("test", fp),
                onRunFile: fp => RunTestRunnerActionAsync("run", fp));
            doc.PreviewHudRequested += (_, hudModel) =>
                AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(null, hudModel));
            doc.PropertyChanged += OnOpenDocumentPropertyChanged;
            OpenDocuments.Add(doc);
            ActiveDocument = doc;
        }
        else if (kind == AssetDomainKind.ModelConvert)
        {
            OpenConverterTab(fullPath);
        }
        else if (kind is AssetDomainKind.Model3D or AssetDomainKind.Dds or AssetDomainKind.Audio ||
                 (kind == AssetDomainKind.Mbin && fullPath.EndsWith(".mbin", StringComparison.OrdinalIgnoreCase)))
        {
            PreviewLocalFile(fullPath);
        }
        else if (kind is AssetDomainKind.Delta or AssetDomainKind.Mbin)
        {
            var text = File.Exists(fullPath) ? File.ReadAllText(fullPath) : "{}";
            var doc = new DataDeltaDocumentViewModel(name, fullPath, text, AppendLog);
            doc.PropertyChanged += OnOpenDocumentPropertyChanged;
            OpenDocuments.Add(doc);
            ActiveDocument = doc;
        }
        else if (kind == AssetDomainKind.Shader)
        {
            var text = File.Exists(fullPath) ? File.ReadAllText(fullPath) : "";
            var doc = new ShaderLabDocumentViewModel(name, fullPath, text, _converter, AppendLog);
            doc.WireShaderRequested += (_, snippet) => InsertSnippetIntoLuau(snippet);
            doc.PropertyChanged += OnOpenDocumentPropertyChanged;
            OpenDocuments.Add(doc);
            ActiveDocument = doc;
        }
    }

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsInstallAndLaunchMode))]
    private string _selectedInstallMode = "Install Mod";
    public bool IsInstallAndLaunchMode => SelectedInstallMode == "Install & Launch";

    [RelayCommand]
    private void SetInstallMode(string? mode)
    {
        if (!string.IsNullOrWhiteSpace(mode))
            SelectedInstallMode = mode;
    }

    [RelayCommand]
    private Task ExecuteSelectedInstallAsync()
        => IsInstallAndLaunchMode ? InstallAndLaunchAsync() : InstallModAsync();

    [RelayCommand]
    private void OpenConverterShortcut() => OpenConverterTab();

    [RelayCommand]
    private void OpenAnimationEditor(string? scenePath = null)
    {
        var targetScene = scenePath;
        if (string.IsNullOrWhiteSpace(targetScene))
        {
            var conv = OpenDocuments.OfType<ModelConverterViewModel>().FirstOrDefault(c => c.HasCompiledScene);
            targetScene = conv?.CompiledScenePath;
        }
        var existing = OpenDocuments.OfType<AnimationEditorViewModel>().FirstOrDefault();
        if (existing is not null)
        {
            existing.RefreshProjectModels(ActiveProject?.RootDirectory);
            ActiveDocument = existing;
            if (!string.IsNullOrWhiteSpace(targetScene))
                _ = existing.LoadSceneAsync(targetScene);
            return;
        }
        var vm = new AnimationEditorViewModel(_converter, AppendLog);
        vm.WireAnimToLuauRequested += (_, snippet) => InsertSnippetIntoLuau(snippet);
        vm.OpenModelConverterRequested += (_, rawPath) => OpenConverterTab(rawPath);
        vm.RefreshProjectModels(ActiveProject?.RootDirectory);
        OpenDocuments.Add(vm);
        ActiveDocument = vm;
        if (!string.IsNullOrWhiteSpace(targetScene))
            _ = vm.LoadSceneAsync(targetScene);
    }

    public void OpenConverterTab(string? modelPath = null)
    {
        var existing = OpenDocuments.OfType<ModelConverterViewModel>().FirstOrDefault();
        if (existing is not null)
        {
            if (!string.IsNullOrEmpty(modelPath)) existing.SourceModelPath = modelPath;
            ActiveDocument = existing;
            return;
        }
        var outDir = ActiveProject is not null
            ? (IsZeroRuntimeProject(ActiveProject)
                ? ActiveProject.RootDirectory
                : Path.Combine(ActiveProject.RootDirectory, ActiveProject.RawRoot, "models"))
            : _cli.RepoRoot;
        var vm = new ModelConverterViewModel(outDir, _converter, AppendLog);
        vm.ConversionCompleted += (_, _) => RefreshProjectTree();
        vm.WireSceneToLuauRequested += (_, snippet) => InsertSnippetIntoLuau(snippet);
        vm.OpenAnimationEditorRequested += (_, scPath) => OpenAnimationEditor(scPath);
        if (!string.IsNullOrEmpty(modelPath)) vm.SourceModelPath = modelPath;
        OpenDocuments.Add(vm);
        ActiveDocument = vm;
    }

    private readonly Stack<(string OriginalPath, string TrashPath)> _removedFilesStack = new();

    public bool CanRestoreRemovedFile => _removedFilesStack.Count > 0;

    [RelayCommand]
    private async Task RegenerateProjectMbinsAsync()
    {
        if (ActiveProject is null)
        {
            AppendLog(LogSeverity.Warning, "Open or create a mod project before regenerating MBINs.");
            return;
        }
        AppendLog(LogSeverity.Important, $"Regenerating MBINs in '{ActiveProject.Name}'...");
        var res = await _converter.RegenerateMbinsAsync(ActiveProject.RootDirectory, AppendLog);
        RefreshProjectTree();
        AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0 ? "All project MBINs regenerated successfully." : $"MBIN regeneration failed: {res.StdErr.Trim()}");
    }

    public async Task DecompileMbinFileAsync(string mbinPath)
    {
        if (string.IsNullOrWhiteSpace(mbinPath) || !File.Exists(mbinPath)) return;
        var outMxml = Path.ChangeExtension(mbinPath, ".MXML");
        AppendLog(LogSeverity.Important, $"Decompiling {Path.GetFileName(mbinPath)} -> {Path.GetFileName(outMxml)}...");
        var res = await _converter.DecompileMbinAsync(mbinPath, outMxml, AppendLog);
        if (res.ExitCode == 0 && File.Exists(outMxml))
        {
            RefreshProjectTree();
            OpenFile(outMxml);
            AppendLog(LogSeverity.Success, $"Decompiled -> {Path.GetFileName(outMxml)}");
        }
        else
        {
            AppendLog(LogSeverity.Error, $"Decompile failed: {res.StdErr.Trim()}");
        }
    }

    public async Task CompileMxmlFileAsync(string mxmlPath)
    {
        if (string.IsNullOrWhiteSpace(mxmlPath) || !File.Exists(mxmlPath)) return;
        await SaveAllAsync();
        var outMbin = Path.ChangeExtension(mxmlPath, ".MBIN");
        AppendLog(LogSeverity.Important, $"Compiling {Path.GetFileName(mxmlPath)} -> {Path.GetFileName(outMbin)}...");
        var res = await _converter.CompileMxmlAsync(mxmlPath, outMbin, AppendLog);
        if (res.ExitCode == 0)
        {
            RefreshProjectTree();
            AppendLog(LogSeverity.Success, $"Compiled -> {Path.GetFileName(outMbin)}");
        }
        else
        {
            AppendLog(LogSeverity.Error, $"Compile failed: {res.StdErr.Trim()}");
        }
    }

    public async Task CreateNewMbinFromTemplateAsync(string templateName, string fileName)
    {
        if (ActiveProject is null)
        {
            AppendLog(LogSeverity.Warning, "Open or create a mod project first.");
            return;
        }
        var cleanName = fileName.EndsWith(".MBIN", StringComparison.OrdinalIgnoreCase) ? fileName : fileName + ".MBIN";
        var outDir = Path.Combine(ActiveProject.RootDirectory, "assets", "mbin");
        Directory.CreateDirectory(outDir);
        var outMbin = Path.Combine(outDir, cleanName);
        AppendLog(LogSeverity.Important, $"Creating MBIN '{cleanName}' from template '{templateName}'...");
        var res = await _converter.CreateMbinFromTemplateAsync(templateName, outMbin, AppendLog);
        if (res.ExitCode == 0)
        {
            RefreshProjectTree();
            var mxml = Path.ChangeExtension(outMbin, ".MXML");
            if (File.Exists(mxml)) OpenFile(mxml);
            AppendLog(LogSeverity.Success, $"Created {cleanName} (+ .MXML) from {templateName}.");
        }
        else
        {
            AppendLog(LogSeverity.Error, $"Create MBIN failed: {res.StdErr.Trim()}");
        }
    }

    public async Task ImportTextureToProjectAsync(string imagePath, string kind = "diffuse", int size = 1024)
    {
        if (ActiveProject is null || !File.Exists(imagePath)) return;
        var texDir = Path.Combine(ActiveProject.RootDirectory, "assets", "textures");
        Directory.CreateDirectory(texDir);
        var outDds = Path.Combine(texDir, Path.GetFileNameWithoutExtension(imagePath).ToUpperInvariant() + ".DDS");
        AppendLog(LogSeverity.Important, $"Converting {Path.GetFileName(imagePath)} -> {Path.GetFileName(outDds)} ({kind}, {size}px)...");
        var res = await _converter.ConvertTextureToDdsAsync(imagePath, outDds, kind, size, AppendLog);
        if (res.ExitCode == 0)
        {
            RefreshProjectTree();
            AppendLog(LogSeverity.Success, $"Imported NMS texture -> {Path.GetFileName(outDds)}");
        }
        else
        {
            AppendLog(LogSeverity.Error, $"Texture import failed: {res.StdErr.Trim()}");
        }
    }

    public async Task ReplaceProjectFileAsync(string targetPath, string replacementPath)
    {
        if (ActiveProject is null || !File.Exists(targetPath) || !File.Exists(replacementPath)) return;
        var backupDir = Path.Combine(ActiveProject.RootDirectory, ".orion_backups");
        Directory.CreateDirectory(backupDir);
        var rel = Path.GetRelativePath(ActiveProject.RootDirectory, targetPath).Replace('\\', '_').Replace('/', '_');
        var backupPath = Path.Combine(backupDir, rel + ".bak");
        if (!File.Exists(backupPath))
            File.Copy(targetPath, backupPath, overwrite: false);

        // If replacing a .DDS with PNG/JPG/TGA, auto-convert to valid NMS .DDS!
        var tgtExt = Path.GetExtension(targetPath).ToLowerInvariant();
        var srcExt = Path.GetExtension(replacementPath).ToLowerInvariant();
        if (tgtExt == ".dds" && srcExt is ".png" or ".jpg" or ".jpeg" or ".tga" or ".bmp" or ".webp")
        {
            var kind = Path.GetFileName(targetPath).Contains("NORMAL", StringComparison.OrdinalIgnoreCase) ? "normal" : "diffuse";
            var res = await _converter.ConvertTextureToDdsAsync(replacementPath, targetPath, kind, 1024, AppendLog);
            if (res.ExitCode == 0)
                AppendLog(LogSeverity.Success, $"Replaced {Path.GetFileName(targetPath)} (auto-converted {srcExt} -> .DDS; backup saved).");
            else
                AppendLog(LogSeverity.Error, $"Texture replace failed: {res.StdErr.Trim()}");
        }
        else
        {
            File.Copy(replacementPath, targetPath, overwrite: true);
            AppendLog(LogSeverity.Success, $"Replaced {Path.GetFileName(targetPath)} (backup saved in .orion_backups).");
        }
        RefreshProjectTree();
    }

    public async Task RevertProjectFileAsync(string targetPath)
    {
        if (ActiveProject is null || string.IsNullOrWhiteSpace(targetPath)) return;
        var backupDir = Path.Combine(ActiveProject.RootDirectory, ".orion_backups");
        var rel = Path.GetRelativePath(ActiveProject.RootDirectory, targetPath).Replace('\\', '_').Replace('/', '_');
        var backupPath = Path.Combine(backupDir, rel + ".bak");
        if (File.Exists(backupPath))
        {
            File.Copy(backupPath, targetPath, overwrite: true);
            RefreshProjectTree();
            AppendLog(LogSeverity.Success, $"Reverted {Path.GetFileName(targetPath)} to previous backup.");
            return;
        }

        // If file is inside assets/pcbanks, re-extract vanilla copy directly from NMS PCBANKS!
        var pcbanksRoot = Path.Combine(ActiveProject.RootDirectory, "assets", "pcbanks");
        if (targetPath.StartsWith(pcbanksRoot, StringComparison.OrdinalIgnoreCase))
        {
            var vpath = Path.GetRelativePath(pcbanksRoot, targetPath).Replace('\\', '/');
            var args = new List<string> { "extract-pak", vpath, "--out-dir", pcbanksRoot };
            if (!string.IsNullOrWhiteSpace(_settings.Current.NmsGameDir))
            {
                args.Add("--game-dir");
                args.Add(_settings.Current.NmsGameDir);
            }
            var res = await _cli.RunOrionAsync(args.ToArray(), AppendLog);
            if (res.ExitCode == 0)
            {
                RefreshProjectTree();
                AppendLog(LogSeverity.Success, $"Restored vanilla NMS copy of {vpath} from PCBANKS.");
                return;
            }
        }
        AppendLog(LogSeverity.Warning, $"No backup or vanilla PCBANKS source found for {Path.GetFileName(targetPath)}.");
    }

    public void RemoveProjectFile(string targetPath)
    {
        if (ActiveProject is null || !File.Exists(targetPath)) return;
        var trashDir = Path.Combine(ActiveProject.RootDirectory, ".orion_trash");
        Directory.CreateDirectory(trashDir);
        var trashPath = Path.Combine(trashDir, $"{DateTime.Now:yyyyMMddHHmmss}_{Path.GetFileName(targetPath)}");
        File.Move(targetPath, trashPath, overwrite: true);
        _removedFilesStack.Push((targetPath, trashPath));
        OnPropertyChanged(nameof(CanRestoreRemovedFile));
        var openDoc = OpenDocuments.FirstOrDefault(d => string.Equals(d.FilePath, targetPath, StringComparison.OrdinalIgnoreCase));
        if (openDoc is not null) CloseDocument(openDoc);
        RefreshProjectTree();
        AppendLog(LogSeverity.Important, $"Removed {Path.GetFileName(targetPath)} (moved to .orion_trash — click Restore to undo).");
    }

    [RelayCommand]
    private void RestoreLastRemovedFile()
    {
        if (_removedFilesStack.Count == 0)
        {
            AppendLog(LogSeverity.Warning, "No removed files to restore.");
            return;
        }
        var (orig, trash) = _removedFilesStack.Pop();
        OnPropertyChanged(nameof(CanRestoreRemovedFile));
        if (!File.Exists(trash)) return;
        var parent = Path.GetDirectoryName(orig);
        if (!string.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
        File.Move(trash, orig, overwrite: true);
        RefreshProjectTree();
        AppendLog(LogSeverity.Success, $"Restored {Path.GetFileName(orig)} -> {orig}");
    }

    [RelayCommand]
    private void CloseDocument(DocumentViewModelBase? doc)
    {
        if (doc is null) return;
        doc.PropertyChanged -= OnOpenDocumentPropertyChanged;
        var idx = OpenDocuments.IndexOf(doc);
        OpenDocuments.Remove(doc);
        if (ActiveDocument == doc)
            ActiveDocument = OpenDocuments.Count > 0 ? OpenDocuments[Math.Clamp(idx - 1, 0, OpenDocuments.Count - 1)] : null;
    }

    [RelayCommand]
    private void CloseAllDocuments()
    {
        foreach (var doc in OpenDocuments)
            doc.PropertyChanged -= OnOpenDocumentPropertyChanged;
        OpenDocuments.Clear();
        ActiveDocument = null;
    }

    [RelayCommand]
    private void ReturnHome() => ReturnHomeRequested?.Invoke(this, EventArgs.Empty);

    [RelayCommand]
    private void ToggleProjectExplorer() => IsProjectExplorerVisible = !IsProjectExplorerVisible;

    [RelayCommand]
    private void ToggleAssetBrowser()
    {
        IsAssetBrowserVisible = !IsAssetBrowserVisible;
        if (IsAssetBrowserVisible) IsApiBrowserVisible = false;
    }

    [RelayCommand]
    private void ToggleApiBrowser()
    {
        IsApiBrowserVisible = !IsApiBrowserVisible;
        if (IsApiBrowserVisible) IsAssetBrowserVisible = false;
    }

    [RelayCommand]
    private void SetProjectFilter(string filter) => ProjectFilter = filter;

    public async Task<(bool Ok, string Message)> AddPakEntriesWithFeedbackAsync(IReadOnlyList<PakFileEntry> entries)
    {
        if (ActiveProject is null)
        {
            const string msg = "Abra ou crie um projeto antes de adicionar assets.";
            AppendLog(LogSeverity.Warning, msg);
            return (false, msg);
        }
        if (entries.Count == 0)
        {
            const string msg = "Select one or more files first.";
            AppendLog(LogSeverity.Warning, msg);
            return (false, msg);
        }

        IsProjectExplorerVisible = true;
        AppendLog(LogSeverity.Important, $"Adding {entries.Count} PCBANKS asset(s) to Mod Workspace...");

        var args = new List<string> { "asset", "add", ActiveProject.RootDirectory };
        args.AddRange(entries.Select(e => e.ArchivePath));
        if (!string.IsNullOrWhiteSpace(_settings.Current.NmsGameDir))
        {
            args.Add("--game-dir");
            args.Add(_settings.Current.NmsGameDir);
        }

        var res = await _cli.RunOrionAsync(args.ToArray(), AppendLog);
        if (res.ExitCode == 0)
        {
            RefreshProjectTree();
            SetExplorerMode("Workspace");
            if (entries.Count == 1)
            {
                var norm = entries[0].ArchivePath.Replace('\\', '/').TrimStart('/');
                var match = WorkspaceAssets.FirstOrDefault(a => a.VPath.Equals(norm, StringComparison.OrdinalIgnoreCase));
                if (match is not null && !string.IsNullOrEmpty(match.WorkspaceFullPath) && File.Exists(match.WorkspaceFullPath))
                    OpenFile(match.WorkspaceFullPath);
            }
            var okMsg = $"Adicionado ao Mod Workspace de '{ActiveProject.Name}'.";
            AppendLog(LogSeverity.Success, okMsg);
            return (true, okMsg);
        }
        var errMsg = $"Falha ao extrair: {res.StdErr.Trim()}";
        return (false, errMsg);
    }

    public async Task CreateNewSourceFileAsync(string fullPath, string? initialContent = null)
    {
        if (string.IsNullOrWhiteSpace(fullPath)) return;
        var dir = Path.GetDirectoryName(fullPath);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

        var stem = System.Text.RegularExpressions.Regex.Replace(Path.GetFileNameWithoutExtension(fullPath), @"[^A-Za-z0-9_]", "_");
        if (string.IsNullOrEmpty(stem)) stem = "NewScript";
        var ext = Path.GetExtension(fullPath).ToLowerInvariant();
        var content = initialContent ?? ext switch
        {
            ".py" => $$"""
                # {{stem}}.py — NMS.py Mod Script
                from pymhf import Mod
                from pymhf.gui.decorators import gui_button


                class {{stem}}(Mod):
                    __author__ = "Developer"
                    __description__ = "{{stem}}"
                    __version__ = "1.0.0"

                    @gui_button("Run {{stem}}")
                    def on_run(self):
                        print("[{{stem}}] Executed!")
                """,
            ".cs" => $$"""
                using System;

                namespace {{ActiveProject?.Name.Replace(" ", "_") ?? "NmsMod"}}
                {
                    public class {{stem}}
                    {
                        public void Execute()
                        {
                            Console.WriteLine("[{{stem}}] Executed!");
                        }
                    }
                }
                """,
            ".lua" => $$"""
                -- {{stem}}.lua — AMUMSS ModScript
                NMS_MOD_DEFINITION_CONTAINER = {
                    ["MOD_FILENAME"] = "{{stem}}.pak",
                    ["MOD_AUTHOR"] = "Developer",
                    ["NMS_VERSION"] = "5.x",
                    ["MODIFICATIONS"] = {}
                }
                """,
            _ => $$"""
                --!strict
                local nms = require("@orion/v1")
                local HudService = nms:GetService("HudService")

                HudService:Notify("{{stem}}", "Loaded", "info", 3)
                """
        };

        await File.WriteAllTextAsync(fullPath, content);
        var (manifestCreated, manifestPath) = _projects.EnsureOrionManifestForPath(fullPath, ActiveProject);
        if (manifestCreated)
            AppendLog(LogSeverity.Important, $"Auto-created missing orion_mod.json -> {manifestPath}");
        RefreshProjectTree();
        OpenFile(fullPath);
        AppendLog(LogSeverity.Success, $"Created {Path.GetFileName(fullPath)}");
    }

    public void UpdateOpenTabsPathPrefix(string oldPath, string newPath)
    {
        var oldNorm = Path.GetFullPath(oldPath);
        var newNorm = Path.GetFullPath(newPath);
        var oldPrefix = oldNorm.TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
        var newPrefix = newNorm.TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
        foreach (var doc in OpenDocuments)
        {
            if (string.IsNullOrEmpty(doc.FilePath)) continue;
            if (string.Equals(doc.FilePath, oldNorm, StringComparison.OrdinalIgnoreCase))
            {
                doc.FilePath = newNorm;
                doc.ContentId = newNorm;
                doc.Title = Path.GetFileName(newNorm);
            }
            else if (doc.FilePath.StartsWith(oldPrefix, StringComparison.OrdinalIgnoreCase))
            {
                doc.FilePath = newPrefix + doc.FilePath[oldPrefix.Length..];
                doc.ContentId = doc.FilePath;
            }
        }
    }

    public void RenameProjectNode(ProjectTreeNode node, string newName)
    {
        if (ActiveProject is null || string.IsNullOrWhiteSpace(node.FullPath) || string.IsNullOrWhiteSpace(newName))
            return;
        var clean = newName.Trim();
        if (clean.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
        {
            AppendLog(LogSeverity.Error, $"Invalid file/folder name: '{clean}'");
            return;
        }

        try
        {
            var srcFull = Path.GetFullPath(node.FullPath);
            var parentDir = Path.GetDirectoryName(srcFull);
            if (string.IsNullOrEmpty(parentDir)) return;
            var dstFull = Path.Combine(parentDir, clean);
            if (string.Equals(srcFull, dstFull, StringComparison.OrdinalIgnoreCase)) return;

            if (Directory.Exists(srcFull))
            {
                if (Directory.Exists(dstFull))
                {
                    AppendLog(LogSeverity.Warning, $"A folder named '{clean}' already exists.");
                    return;
                }
                Directory.Move(srcFull, dstFull);
                var oldPrefix = srcFull.TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
                var newPrefix = dstFull.TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
                foreach (var doc in OpenDocuments)
                {
                    if (!string.IsNullOrEmpty(doc.FilePath) && doc.FilePath.StartsWith(oldPrefix, StringComparison.OrdinalIgnoreCase))
                    {
                        doc.FilePath = newPrefix + doc.FilePath[oldPrefix.Length..];
                        doc.ContentId = doc.FilePath;
                    }
                }
                AppendLog(LogSeverity.Success, $"Renamed folder '{Path.GetFileName(srcFull)}' → '{clean}'");
            }
            else if (File.Exists(srcFull))
            {
                if (File.Exists(dstFull))
                {
                    AppendLog(LogSeverity.Warning, $"A file named '{clean}' already exists.");
                    return;
                }
                File.Move(srcFull, dstFull);
                foreach (var doc in OpenDocuments)
                {
                    if (string.Equals(doc.FilePath, srcFull, StringComparison.OrdinalIgnoreCase))
                    {
                        doc.FilePath = dstFull;
                        doc.ContentId = dstFull;
                        doc.Title = clean;
                    }
                }
                AppendLog(LogSeverity.Success, $"Renamed '{Path.GetFileName(srcFull)}' → '{clean}'");
            }
            else
            {
                AppendLog(LogSeverity.Warning, $"Cannot rename virtual group '{node.Name}'.");
                return;
            }

            RefreshProjectTree();
        }
        catch (Exception ex)
        {
            AppendLog(LogSeverity.Error, $"Rename failed: {ex.Message}");
        }
    }

    public string GetDefaultNewFileDirectory()
    {
        if (ActiveProject is null) return Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        if (string.Equals(ActiveBackendId, OrionStudio.Core.Plugins.ProjectBackendResolver.AmumssLua, StringComparison.OrdinalIgnoreCase))
            return Path.Combine(ActiveProject.RootDirectory, "ModScript");
        if (IsOrionBackend)
            return Path.Combine(ActiveProject.RootDirectory, ActiveProject.SourceRoot, "scripts");
        return Path.Combine(ActiveProject.RootDirectory, "source");
    }

    public string GetPrimaryFileExtension()
        => ActiveBackendId.ToLowerInvariant() switch
        {
            OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPy => ".py",
            OrionStudio.Core.Plugins.ProjectBackendResolver.AmumssLua => ".lua",
            _ => ".luau"
        };

    [RelayCommand]
    private async Task SaveAllAsync()
    {
        await SaveDirtyDocumentsAsync(quiet: false);
    }

    private void OnOpenDocumentPropertyChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e)
    {
        if (!AutoSaveEnabled || sender is not DocumentViewModelBase doc) return;
        if (e.PropertyName is nameof(LuauDocumentViewModel.CodeText)
            or nameof(DataDeltaDocumentViewModel.DocumentText)
            or nameof(ShaderLabDocumentViewModel.GlslCode))
        {
            if (doc.IsDirty)
                ScheduleAutoSave();
        }
    }

    private void ScheduleAutoSave()
    {
        if (_autoSaveTimer is null)
        {
            _autoSaveTimer = new System.Timers.Timer(1200) { AutoReset = false };
            _autoSaveTimer.Elapsed += (_, _) =>
            {
                if (_uiContext is not null)
                    _uiContext.Post(_ => _ = SaveDirtyDocumentsAsync(quiet: true), null);
                else
                    _ = SaveDirtyDocumentsAsync(quiet: true);
            };
        }
        _autoSaveTimer.Stop();
        _autoSaveTimer.Start();
    }

    private async Task SaveDirtyDocumentsAsync(bool quiet)
    {
        foreach (var doc in OpenDocuments.ToList())
        {
            if (quiet && !doc.IsDirty) continue;
            if (!string.IsNullOrWhiteSpace(doc.FilePath))
            {
                lock (_watcherSync)
                    _recentSelfWrites[doc.FilePath] = DateTime.UtcNow;
            }
            if (doc is LuauDocumentViewModel l) await l.SaveAsync(quiet);
            else if (doc is DataDeltaDocumentViewModel d) await d.SaveAsync(quiet);
            else if (doc is ShaderLabDocumentViewModel s) await s.SaveAsync(quiet);
        }
    }

    private void StartProjectWatcher(string rootDir)
    {
        _projectWatcher?.Dispose();
        _projectWatcher = null;
        if (string.IsNullOrWhiteSpace(rootDir) || !Directory.Exists(rootDir)) return;

        var watcher = new FileSystemWatcher(rootDir)
        {
            IncludeSubdirectories = true,
            NotifyFilter = NotifyFilters.FileName | NotifyFilters.DirectoryName | NotifyFilters.LastWrite | NotifyFilters.CreationTime | NotifyFilters.Size,
            EnableRaisingEvents = true
        };

        void QueueEvent(string? fullPath, bool treeChanged, bool fileChanged)
        {
            if (IsIgnoredWatchPath(fullPath)) return;
            lock (_watcherSync)
            {
                if (treeChanged) _pendingTreeRefresh = true;
                if (fileChanged && !string.IsNullOrWhiteSpace(fullPath))
                    _pendingChangedFiles.Add(fullPath);
            }
            ScheduleWatcherFlush();
        }

        watcher.Created += (_, e) => QueueEvent(e.FullPath, treeChanged: true, fileChanged: true);
        watcher.Deleted += (_, e) => QueueEvent(e.FullPath, treeChanged: true, fileChanged: true);
        watcher.Changed += (_, e) => QueueEvent(e.FullPath, treeChanged: false, fileChanged: true);
        watcher.Renamed += (_, e) =>
        {
            if (IsIgnoredWatchPath(e.FullPath) && IsIgnoredWatchPath(e.OldFullPath)) return;
            if (_uiContext is not null)
                _uiContext.Post(_ => HandleExternalRename(e.OldFullPath, e.FullPath), null);
            else
                HandleExternalRename(e.OldFullPath, e.FullPath);
            QueueEvent(e.FullPath, treeChanged: true, fileChanged: true);
        };
        _projectWatcher = watcher;
    }

    private static bool IsIgnoredWatchPath(string? path)
    {
        if (string.IsNullOrWhiteSpace(path)) return true;
        return path.Contains("\\.orion_backups\\", StringComparison.OrdinalIgnoreCase)
            || path.Contains("\\.git\\", StringComparison.OrdinalIgnoreCase)
            || path.Contains("\\.build\\", StringComparison.OrdinalIgnoreCase)
            || path.EndsWith("orion_assets.luau", StringComparison.OrdinalIgnoreCase);
    }

    private void ScheduleWatcherFlush()
    {
        if (_watcherDebounceTimer is null)
        {
            _watcherDebounceTimer = new System.Timers.Timer(200) { AutoReset = false };
            _watcherDebounceTimer.Elapsed += (_, _) =>
            {
                if (_uiContext is not null)
                    _uiContext.Post(_ => FlushWatcherEvents(), null);
                else
                    FlushWatcherEvents();
            };
        }
        _watcherDebounceTimer.Stop();
        _watcherDebounceTimer.Start();
    }

    private void HandleExternalRename(string oldPath, string newPath)
    {
        var open = OpenDocuments.FirstOrDefault(d => string.Equals(d.FilePath, oldPath, StringComparison.OrdinalIgnoreCase));
        if (open is not null)
        {
            open.FilePath = newPath;
            open.Title = Path.GetFileName(newPath);
            open.ContentId = newPath;
        }
    }

    private void FlushWatcherEvents()
    {
        bool refreshTree;
        List<string> changedFiles;
        lock (_watcherSync)
        {
            refreshTree = _pendingTreeRefresh;
            _pendingTreeRefresh = false;
            changedFiles = _pendingChangedFiles.ToList();
            _pendingChangedFiles.Clear();
        }

        if (refreshTree)
            RefreshProjectTree();

        foreach (var path in changedFiles)
        {
            bool isSelfWrite;
            lock (_watcherSync)
            {
                isSelfWrite = _recentSelfWrites.TryGetValue(path, out var ts)
                    && (DateTime.UtcNow - ts).TotalMilliseconds < 1000;
            }
            if (isSelfWrite) continue;

            var doc = OpenDocuments.FirstOrDefault(d => string.Equals(d.FilePath, path, StringComparison.OrdinalIgnoreCase));
            if (doc is null) continue;

            if (!File.Exists(path))
            {
                if (!doc.IsDirty)
                    CloseDocument(doc);
                continue;
            }

            if (doc.IsDirty) continue;

            try
            {
                string diskText;
                using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (var sr = new StreamReader(fs))
                {
                    diskText = sr.ReadToEnd();
                }

                bool reloaded = false;
                if (doc is LuauDocumentViewModel l && l.CodeText != diskText)
                {
                    l.ReloadFromDisk(diskText);
                    reloaded = true;
                }
                else if (doc is DataDeltaDocumentViewModel d && d.DocumentText != diskText)
                {
                    d.ReloadFromDisk(diskText);
                    reloaded = true;
                }
                else if (doc is ShaderLabDocumentViewModel s && s.GlslCode != diskText)
                {
                    s.ReloadFromDisk(diskText);
                    reloaded = true;
                }

                if (reloaded)
                {
                    AppendLog(LogSeverity.Debug, $"[LiveSync] Reloaded {Path.GetFileName(path)} from disk.");
                }
            }
            catch (IOException)
            {
                // File may be mid-write by an external tool/AI; re-queue once so the update is never dropped.
                lock (_watcherSync) { _pendingChangedFiles.Add(path); }
                ScheduleWatcherFlush();
            }
            catch
            {
            }
        }
    }

    public static string? ResolveNmsExecutablePath(string? configuredGameDir, Func<string>? fallbackDetector = null)
    {
        static string? CheckDir(string? dir)
        {
            if (string.IsNullOrWhiteSpace(dir)) return null;
            var trimmed = dir.Trim().TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            var inBinaries = Path.Combine(trimmed, "Binaries", "NMS.exe");
            if (File.Exists(inBinaries)) return Path.GetFullPath(inBinaries);
            var direct = Path.Combine(trimmed, "NMS.exe");
            if (File.Exists(direct)) return Path.GetFullPath(direct);
            return null;
        }

        return CheckDir(configuredGameDir)
            ?? CheckDir(fallbackDetector?.Invoke() ?? StudioSettingsService.DetectNmsGameDir());
    }

    public static bool IsSteamNmsInstall(string nmsExePath)
    {
        var binDir = Path.GetDirectoryName(nmsExePath);
        return !string.IsNullOrWhiteSpace(binDir)
            && File.Exists(Path.Combine(binDir, "steam_api64.dll"));
    }

    private static string ResolveGameRoot(string? configuredGameDir)
    {
        var exe = ResolveNmsExecutablePath(configuredGameDir);
        if (exe is not null)
        {
            var binDir = Path.GetDirectoryName(exe);
            var parent = binDir is not null ? Directory.GetParent(binDir)?.FullName : null;
            if (!string.IsNullOrWhiteSpace(parent)) return parent;
        }
        return string.IsNullOrWhiteSpace(configuredGameDir)
            ? StudioSettingsService.DetectNmsGameDir()
            : configuredGameDir;
    }

    [RelayCommand]
    private async Task EnableLiveHotReloadAsync(bool enable = true)
    {
        var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
        var args = new List<string> { "hot-reload", "--game-dir", gameRoot };
        if (!enable) args.Add("--disable");
        var res = await _cli.RunOrionAsync(args.ToArray(), AppendLog);
        AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0
                ? $"HotReloadModGlobals {(enable ? "ENABLED" : "DISABLED")} in GAMEDATA\\MODS\\OrionHotReload."
                : $"HotReload toggle failed: {res.StdErr}");
    }

    [RelayCommand]
    private async Task SaveAsExmlPatchAsync()
    {
        if (ActiveProject is null || ActiveDocument is null || string.IsNullOrWhiteSpace(ActiveDocument.FilePath))
        {
            AppendLog(LogSeverity.Warning, "Open a modified .MXML/.EXML document first.");
            return;
        }
        await SaveAllAsync();
        var fileName = Path.GetFileName(ActiveDocument.FilePath);
        var outExmlName = fileName.EndsWith(".MXML", StringComparison.OrdinalIgnoreCase)
            ? fileName[..^5] + ".EXML"
            : (fileName.EndsWith(".EXML", StringComparison.OrdinalIgnoreCase) ? fileName : fileName + ".EXML");
        var routedRel = outExmlName.EndsWith(".GLOBAL.EXML", StringComparison.OrdinalIgnoreCase)
            ? Path.Combine("GLOBALS", outExmlName)
            : outExmlName;
        var outPath = Path.Combine(ActiveProject.RootDirectory, routedRel);
        Directory.CreateDirectory(Path.GetDirectoryName(outPath)!);

        var origBackup = ActiveDocument.FilePath + ".orig";
        if (File.Exists(origBackup))
        {
            var res = await _cli.RunOrionAsync(
                ["exml-patch", origBackup, ActiveDocument.FilePath, "--out", outPath, "--project-dir", ActiveProject.RootDirectory],
                AppendLog);
            if (res.ExitCode == 0)
            {
                RefreshProjectTree();
                AppendLog(LogSeverity.Success, $"Saved minimal EXML patch -> {routedRel}");
                return;
            }
        }
        File.Copy(ActiveDocument.FilePath, outPath, overwrite: true);
        RefreshProjectTree();
        AppendLog(LogSeverity.Success, $"Saved EXML patch (routed) -> {routedRel}");
    }

    [RelayCommand]
    private async Task ExportLiveTweaksAsExmlAsync()
    {
        if (ActiveProject is null)
        {
            AppendLog(LogSeverity.Warning, "Open or create a project first.");
            return;
        }
        var diffJson = Path.Combine(ActiveProject.RootDirectory, "globals_diff.json");
        if (!File.Exists(diffJson))
        {
            AppendLog(LogSeverity.Important, "No globals_diff.json found in project; place live globals diffs in globals_diff.json to export as Zero-Runtime EXML.");
            return;
        }
        var outDir = Path.Combine(ActiveProject.RootDirectory, "dist_exml", ActiveProject.Name);
        var res = await _cli.RunOrionAsync(["export-exml", diffJson, outDir], AppendLog);
        AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0 ? $"Exported Zero-Runtime .EXML mod -> {outDir}" : $"EXML export failed: {res.StdErr}");
    }

    [RelayCommand]
    private async Task ValidateDepotAssetsAsync()
    {
        if (ActiveProject is null) return;
        var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
        var res = await _cli.RunOrionAsync(["validate-assets", ActiveProject.RootDirectory, "--game-dir", gameRoot], AppendLog);
        AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Warning,
            res.ExitCode == 0
                ? "Depot Asset Validator: All MODELS/TEXTURES/AUDIO references verified!"
                : "Depot Asset Validator found missing asset references (see log above).");
    }

    [RelayCommand]
    private async Task FindReferencesInGameAsync(string? query)
    {
        var q = string.IsNullOrWhiteSpace(query)
            ? (ActiveDocument is not null && !string.IsNullOrWhiteSpace(ActiveDocument.FilePath) ? Path.GetFileNameWithoutExtension(ActiveDocument.FilePath) : "")
            : query;
        if (string.IsNullOrWhiteSpace(q)) return;
        var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
        AppendLog(LogSeverity.Important, $"Searching inverse references in PCBANKS for '{q}'...");
        await _cli.RunOrionAsync(["find-refs", q, "--game-dir", gameRoot], AppendLog);
    }

    [RelayCommand]
    private void OpenInBlender(string? filePath)
    {
        var target = filePath;
        if (string.IsNullOrWhiteSpace(target) && ActiveProject is not null)
        {
            target = Directory.EnumerateFiles(ActiveProject.RootDirectory, "*.*", SearchOption.AllDirectories)
                .FirstOrDefault(f => f.EndsWith(".blend", StringComparison.OrdinalIgnoreCase)
                                  || f.EndsWith(".glb", StringComparison.OrdinalIgnoreCase)
                                  || f.EndsWith(".fbx", StringComparison.OrdinalIgnoreCase));
        }
        if (string.IsNullOrWhiteSpace(target) || !File.Exists(target))
        {
            AppendLog(LogSeverity.Warning, "No .blend/.glb/.fbx file found in project to open in Blender.");
            return;
        }
        var blenderExe = FindBlenderExecutable();
        if (blenderExe is null)
        {
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(target) { UseShellExecute = true });
            return;
        }
        System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(blenderExe, $"\"{target}\"") { UseShellExecute = false });
        AppendLog(LogSeverity.Success, $"Opened in Blender: {Path.GetFileName(target)}");
    }

    [RelayCommand]
    private async Task RunAutomationMacroAsync(string? scriptPath)
    {
        if (ActiveProject is null || string.IsNullOrWhiteSpace(scriptPath) || !File.Exists(scriptPath)) return;
        AppendLog(LogSeverity.Important, $"Running Studio Automation Macro: {Path.GetFileName(scriptPath)}...");
        var res = await _cli.RunOrionAsync(["query", "--script", scriptPath], AppendLog);
        RefreshProjectTree();
        AppendLog(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0 ? "Automation macro completed." : $"Macro failed: {res.StdErr}");
    }

    private static string? FindBlenderExecutable()
    {
        var bfDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Blender Foundation");
        if (Directory.Exists(bfDir))
        {
            var exe = Directory.EnumerateFiles(bfDir, "blender.exe", SearchOption.AllDirectories)
                .OrderByDescending(p => p)
                .FirstOrDefault();
            if (exe is not null) return exe;
        }
        return null;
    }

    private string? FindBuiltOrionMod(string projectRoot, string modId)
    {
        string[] candidates =
        [
            Path.Combine(projectRoot, "dist", $"{modId}.orionmod"),
            Path.Combine(projectRoot, $"{modId}.orionmod"),
            string.IsNullOrEmpty(_cli.RepoRoot) ? string.Empty : Path.Combine(_cli.RepoRoot, "mods", $"{modId}.orionmod")
        ];
        return candidates.FirstOrDefault(p => !string.IsNullOrEmpty(p) && File.Exists(p));
    }

}

public sealed record AssetPreviewRequest(PakFileEntry? PakEntry, HudPreviewModel? HudModel, string? LocalFilePath = null);
