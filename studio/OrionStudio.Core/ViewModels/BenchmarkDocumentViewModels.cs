using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

// ============================================================================
// 1. Visual DiffCheck Document (Vanilla vs Mod / Backup vs Current / DDS)
// ============================================================================
public sealed partial class DiffDocumentViewModel : DocumentViewModelBase
{
    private readonly StudioToolsService _svc;
    private readonly Func<string> _getGameDir;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty] private string _mode = "vanilla";
    [ObservableProperty] private string? _compareFile;
    [ObservableProperty] private bool _onlyChanges;
    [ObservableProperty] private bool _isBusy;
    [ObservableProperty] private bool _isDdsMode;
    [ObservableProperty] private string _leftLabel = "Vanilla";
    [ObservableProperty] private string _rightLabel = "Current";
    [ObservableProperty] private string _leftPngPath = string.Empty;
    [ObservableProperty] private string _rightPngPath = string.Empty;
    [ObservableProperty] private string _summaryText = "Ready";

    public ObservableCollection<DiffRowModel> Rows { get; } = [];

    public DiffDocumentViewModel(
        string modFilePath,
        string mode,
        string? compareFile,
        StudioToolsService svc,
        Func<string> getGameDir,
        Action<LogSeverity, string> log)
    {
        _svc = svc;
        _getGameDir = getGameDir;
        _log = log;
        FilePath = modFilePath;
        Mode = mode;
        CompareFile = compareFile;
        Title = $"Diff: {Path.GetFileName(modFilePath)}";
        ContentId = $"diff::{mode}::{modFilePath}";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-delta.png";
    }

    partial void OnOnlyChangesChanged(bool value) => _ = RefreshAsync();

    [RelayCommand]
    public async Task RefreshAsync()
    {
        if (IsBusy) return;
        IsBusy = true;
        SummaryText = $"Computing {Mode} diff...";
        try
        {
            var res = await _svc.ComputeDiffAsync(FilePath, Mode, CompareFile, _getGameDir(), OnlyChanges);
            IsDdsMode = string.Equals(res.Kind, "dds", StringComparison.OrdinalIgnoreCase);
            LeftLabel = res.LeftLabel;
            RightLabel = res.RightLabel;
            LeftPngPath = res.LeftPng;
            RightPngPath = res.RightPng;
            Rows.Clear();
            foreach (var r in res.Rows) Rows.Add(r);
            SummaryText = IsDdsMode
                ? $"DDS Visual Compare • {res.VPath}"
                : $"+{res.AddedCount} added • -{res.RemovedCount} removed • ~{res.ChangedCount} changed • {res.SameCount} unchanged";
        }
        catch (Exception ex)
        {
            SummaryText = $"Diff error: {ex.Message}";
            _log(LogSeverity.Error, SummaryText);
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task CompareWithVanillaAsync()
    {
        Mode = "vanilla";
        CompareFile = null;
        await RefreshAsync();
    }

    [RelayCommand]
    private async Task CompareWithBackupAsync()
    {
        Mode = "backup";
        CompareFile = null;
        await RefreshAsync();
    }
}

// ============================================================================
// 2. Mod Conflicts + Out-of-Date (OOD) Checker + Build Dry-Run Workbench
// ============================================================================
public sealed partial class DiagnosticsWorkbenchViewModel : DocumentViewModelBase
{
    private readonly StudioToolsService _svc;
    private readonly Func<string> _getGameDir;
    private readonly Func<string?> _getProjectDir;
    private readonly Action<string, string> _openDiff;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty] private int _selectedSubTabIndex;
    [ObservableProperty] private bool _isBusy;
    [ObservableProperty] private string _conflictsSummary = "Click Refresh to scan GAMEDATA/MODS.";
    [ObservableProperty] private string _oodSummary = "Click Scan OOD to validate MBINs against live NMS.exe RTTI.";
    [ObservableProperty] private string _dryRunSummary = "Click Run Dry-Run to preview DataCache build output.";
    [ObservableProperty] private ConflictGroupModel? _selectedConflict;
    [ObservableProperty] private OodItemModel? _selectedOodItem;

    public ObservableCollection<ConflictGroupModel> Conflicts { get; } = [];
    public ObservableCollection<OodItemModel> OodItems { get; } = [];
    public ObservableCollection<DryRunLogEntry> DryRunEntries { get; } = [];

    public event EventHandler<int>? ConflictCountUpdated;

    public DiagnosticsWorkbenchViewModel(
        StudioToolsService svc,
        Func<string> getGameDir,
        Func<string?> getProjectDir,
        Action<string, string> openDiff,
        Action<LogSeverity, string> log)
    {
        _svc = svc;
        _getGameDir = getGameDir;
        _getProjectDir = getProjectDir;
        _openDiff = openDiff;
        _log = log;
        Title = "Conflicts & OOD Checker";
        ContentId = "tool::diagnostics_workbench";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/nav-modmanager.png";
    }

    [RelayCommand]
    public async Task RefreshConflictsAsync()
    {
        IsBusy = true;
        ConflictsSummary = "Scanning GAMEDATA/MODS...";
        try
        {
            var rep = await _svc.ScanConflictsAsync(_getGameDir());
            Conflicts.Clear();
            foreach (var c in rep.Conflicts) Conflicts.Add(c);
            ConflictsSummary = $"{rep.ModCount} mod(s) scanned • {rep.ConflictCount} file conflict(s) in {rep.ModsDir}";
            ConflictCountUpdated?.Invoke(this, rep.ConflictCount);
        }
        catch (Exception ex)
        {
            ConflictsSummary = $"Conflict scan error: {ex.Message}";
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task ResolveWithOrionMergeAsync()
    {
        IsBusy = true;
        ConflictsSummary = "Running 3-way Orion Merge...";
        try
        {
            var msg = await _svc.ResolveConflictsMergeAsync(_getGameDir());
            _log(LogSeverity.Success, $"Orion Merge: {msg}");
            await RefreshConflictsAsync();
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private void OpenConflictDiff(ConflictModOwner? owner)
    {
        if (owner is null || string.IsNullOrWhiteSpace(owner.FilePath) || !File.Exists(owner.FilePath)) return;
        _openDiff(owner.FilePath, "vanilla");
    }

    [RelayCommand]
    public async Task ScanOodAsync()
    {
        IsBusy = true;
        OodSummary = "Validating MBINs against live NMS.exe RTTI...";
        try
        {
            var target = _getProjectDir();
            var rep = await _svc.ScanOodAsync(target, _getGameDir());
            OodItems.Clear();
            foreach (var it in rep.Items) OodItems.Add(it);
            OodSummary = $"RTTI {rep.ExeFingerprint} • Red (Incompatible): {rep.RedCount} • Yellow (Vanilla Modified): {rep.YellowCount} • Green (OK): {rep.GreenCount}";
        }
        catch (Exception ex)
        {
            OodSummary = $"OOD scan error: {ex.Message}";
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task ScanGameModsOodAsync()
    {
        IsBusy = true;
        OodSummary = "Validating GAMEDATA/MODS MBINs against live NMS.exe RTTI...";
        try
        {
            var rep = await _svc.ScanOodAsync(null, _getGameDir());
            OodItems.Clear();
            foreach (var it in rep.Items) OodItems.Add(it);
            OodSummary = $"GAMEDATA/MODS • Red: {rep.RedCount} • Yellow: {rep.YellowCount} • Green: {rep.GreenCount}";
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task MigrateSelectedOodAsync()
    {
        if (SelectedOodItem is null) return;
        IsBusy = true;
        try
        {
            var msg = await _svc.MigrateOodMbinAsync(SelectedOodItem.FilePath, _getGameDir());
            _log(LogSeverity.Success, $"OOD Migrate: {msg}");
            await ScanOodAsync();
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private void OpenSelectedOodDiff()
    {
        if (SelectedOodItem is null) return;
        _openDiff(SelectedOodItem.FilePath, "vanilla");
    }

    [RelayCommand]
    public async Task RunDryRunAsync()
    {
        var proj = _getProjectDir();
        if (string.IsNullOrWhiteSpace(proj))
        {
            DryRunSummary = "Open a mod project first to run a Build Dry-Run.";
            return;
        }
        IsBusy = true;
        DryRunSummary = "Simulating build with shared DataCache...";
        try
        {
            var rep = await _svc.RunBuildDryRunAsync(proj, _getGameDir());
            DryRunEntries.Clear();
            foreach (var e in rep.Log) DryRunEntries.Add(e);
            DryRunSummary = $"Dry-Run complete • {rep.OutputCount} staged output(s) • {rep.CacheTargets} shared DataCache target(s)";
        }
        finally { IsBusy = false; }
    }
}

// ============================================================================
// 3. 3-Column RTTI / Schema Explorer
// ============================================================================
public sealed partial class RttiExplorerViewModel : DocumentViewModelBase
{
    private readonly StudioToolsService _svc;
    private readonly Func<string> _getGameDir;
    private readonly Action<string> _openPakVPath;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty] private string _searchQuery = string.Empty;
    [ObservableProperty] private bool _isBusy;
    [ObservableProperty] private string _statusText = "Click Refresh to load live NMS.exe RTTI schemas.";
    [ObservableProperty] private RttiEnumModel? _selectedEnum;
    [ObservableProperty] private RttiClassSummaryModel? _selectedClass;
    [ObservableProperty] private string _selectedClassHeader = "Select a class to inspect fields, parent references & top-level MBINs";
    [ObservableProperty] private string _luauSnippetText = string.Empty;

    public ObservableCollection<RttiEnumModel> Enums { get; } = [];
    public ObservableCollection<RttiEnumValueModel> SelectedEnumValues { get; } = [];
    public ObservableCollection<RttiClassSummaryModel> Classes { get; } = [];
    public ObservableCollection<RttiFieldModel> ClassFields { get; } = [];
    public ObservableCollection<RttiParentRefModel> ParentRefs { get; } = [];
    public ObservableCollection<string> TopLevelMbins { get; } = [];

    public RttiExplorerViewModel(
        StudioToolsService svc,
        Func<string> getGameDir,
        Action<string> openPakVPath,
        Action<LogSeverity, string> log)
    {
        _svc = svc;
        _getGameDir = getGameDir;
        _openPakVPath = openPakVPath;
        _log = log;
        Title = "RTTI / Schema Explorer";
        ContentId = "tool::rtti_explorer";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-mbin.png";
    }

    partial void OnSelectedEnumChanged(RttiEnumModel? value)
    {
        SelectedEnumValues.Clear();
        if (value is null) return;
        foreach (var v in value.Values) SelectedEnumValues.Add(v);
    }

    partial void OnSelectedClassChanged(RttiClassSummaryModel? value)
    {
        if (value is not null)
            _ = LoadClassDetailAsync(value.Name);
    }

    [RelayCommand]
    public async Task RefreshAsync()
    {
        IsBusy = true;
        StatusText = "Querying live NMS.exe RTTI schemas...";
        try
        {
            var ov = await _svc.LoadRttiOverviewAsync(SearchQuery, _getGameDir());
            Enums.Clear();
            foreach (var e in ov.Enums) Enums.Add(e);
            Classes.Clear();
            foreach (var c in ov.Classes) Classes.Add(c);
            StatusText = ov.TotalClasses == 0
                ? "No RTTI loaded. Check the Log tab: Orion SDK link, NMS game folder (Settings) and NMS.exe schema cache."
                : $"RTTI {ov.ExeFingerprint} • {ov.TotalClasses:N0} classes • {ov.TotalEnums:N0} enums";
        }
        catch (Exception ex)
        {
            StatusText = $"RTTI load failed: {ex.Message}";
            _log(LogSeverity.Warning, StatusText);
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    public async Task NavigateToClassAsync(string? className)
    {
        if (string.IsNullOrWhiteSpace(className)) return;
        await LoadClassDetailAsync(className);
    }

    [RelayCommand]
    private void OpenTopMbin(string? vpath)
    {
        if (!string.IsNullOrWhiteSpace(vpath))
            _openPakVPath(vpath);
    }

    private async Task LoadClassDetailAsync(string className)
    {
        IsBusy = true;
        try
        {
            var detail = await _svc.LoadRttiClassDetailAsync(className, _getGameDir());
            if (detail is null) return;
            SelectedClassHeader = $"{detail.Name} • Size 0x{detail.Size:X} ({detail.Size} B) • GUID {detail.Guid}";
            LuauSnippetText = detail.LuauSnippet;
            ClassFields.Clear();
            foreach (var f in detail.Fields) ClassFields.Add(f);
            ParentRefs.Clear();
            foreach (var p in detail.Parents) ParentRefs.Add(p);
            TopLevelMbins.Clear();
            foreach (var m in detail.TopMbins) TopLevelMbins.Add(m);
        }
        catch (Exception ex)
        {
            _log(LogSeverity.Warning, $"RTTI detail warning: {ex.Message}");
        }
        finally { IsBusy = false; }
    }
}

// ============================================================================
// 4. Game Research (Language, Items, Recipes) + Global SearchText / SearchDds
// ============================================================================
public sealed partial class GameResearchViewModel : DocumentViewModelBase
{
    private readonly StudioToolsService _svc;
    private readonly Func<string> _getGameDir;
    private readonly Action<string> _openPakVPath;
    private readonly Action<LogSeverity, string> _log;
    private CancellationTokenSource? _cts;

    [ObservableProperty] private int _selectedSubTabIndex;
    [ObservableProperty] private string _selectedLanguage = "ENGLISH";
    [ObservableProperty] private string _selectedItemCategory = "ALL";
    [ObservableProperty] private string _languageQuery = string.Empty;
    [ObservableProperty] private string _itemQuery = string.Empty;
    [ObservableProperty] private string _recipeQuery = string.Empty;
    [ObservableProperty] private string _searchTextPattern = string.Empty;
    [ObservableProperty] private string _searchTextGlob = "*.mbin";
    [ObservableProperty] private bool _searchTextRegex;
    [ObservableProperty] private bool _searchTextCase;
    [ObservableProperty] private bool _searchTextWholeWord;
    [ObservableProperty] private string _searchDdsPattern = "*icon*";
    [ObservableProperty] private bool _searchDdsRegex;
    [ObservableProperty] private bool _searchDdsExtractThumbs = true;
    [ObservableProperty] private int _searchDdsLimit = 60;
    [ObservableProperty] private bool _isBusy;
    [ObservableProperty] private string _statusText = "Ready — query Language, Items, Recipes, Global MBIN Text (FTS5), or Global DDS Textures.";

    public string[] AvailableLanguages { get; } = ["ENGLISH", "BRAZILIANPORTUGUESE", "SPANISH", "FRENCH", "GERMAN", "JAPANESE", "KOREAN", "RUSSIAN"];
    public string[] ItemCategories { get; } = ["ALL", "SUBSTANCE", "PRODUCT", "TECHNOLOGY"];

    public ObservableCollection<ResearchLanguageRow> LanguageRows { get; } = [];
    public ObservableCollection<ResearchItemRow> ItemRows { get; } = [];
    public ObservableCollection<ResearchRecipeRow> RecipeRows { get; } = [];
    public ObservableCollection<SearchTextHitRow> TextHits { get; } = [];
    public ObservableCollection<SearchDdsItemRow> DdsItems { get; } = [];

    public GameResearchViewModel(
        StudioToolsService svc,
        Func<string> getGameDir,
        Action<string> openPakVPath,
        Action<LogSeverity, string> log)
    {
        _svc = svc;
        _getGameDir = getGameDir;
        _openPakVPath = openPakVPath;
        _log = log;
        Title = "Game Research & Search";
        ContentId = "tool::game_research";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-dds.png";
    }

    private CancellationToken ResetCts()
    {
        _cts?.Cancel();
        _cts?.Dispose();
        _cts = new CancellationTokenSource();
        return _cts.Token;
    }

    [RelayCommand]
    private void CancelActiveSearch()
    {
        _cts?.Cancel();
        StatusText = "Search cancelled (partial results preserved).";
    }

    [RelayCommand]
    private async Task SearchLanguageAsync()
    {
        var ct = ResetCts();
        IsBusy = true;
        StatusText = $"Searching {SelectedLanguage} language table...";
        try
        {
            var rows = await _svc.SearchLanguageAsync(LanguageQuery, SelectedLanguage, _getGameDir(), ct);
            LanguageRows.Clear();
            foreach (var r in rows) LanguageRows.Add(r);
            StatusText = $"Language ({SelectedLanguage}): {rows.Count} matching entries.";
        }
        catch (OperationCanceledException) { }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task SearchItemsAsync()
    {
        var ct = ResetCts();
        IsBusy = true;
        StatusText = $"Querying {SelectedItemCategory} table ({SelectedLanguage})...";
        try
        {
            var rows = await _svc.SearchItemsAsync(SelectedItemCategory, ItemQuery, SelectedLanguage, _getGameDir(), null, ct);
            ItemRows.Clear();
            foreach (var r in rows) ItemRows.Add(r);
            StatusText = $"Items ({SelectedItemCategory}): {rows.Count} result(s). Double-click an item to preview its .DDS icon.";
        }
        catch (OperationCanceledException) { }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task ExportItemsCsvAsync()
    {
        var outPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), $"orion_items_{SelectedItemCategory.ToLowerInvariant()}.csv");
        await _svc.SearchItemsAsync(SelectedItemCategory, ItemQuery, SelectedLanguage, _getGameDir(), outPath);
        StatusText = $"Exported CSV: {outPath}";
        _log(LogSeverity.Success, StatusText);
    }

    [RelayCommand]
    private async Task SearchRecipesAsync()
    {
        var ct = ResetCts();
        IsBusy = true;
        StatusText = "Querying Refiner & Cooking recipes...";
        try
        {
            var rows = await _svc.SearchRecipesAsync(RecipeQuery, SelectedLanguage, _getGameDir(), null, ct);
            RecipeRows.Clear();
            foreach (var r in rows) RecipeRows.Add(r);
            StatusText = $"Recipes: {rows.Count} result(s).";
        }
        catch (OperationCanceledException) { }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task ExportRecipesCsvAsync()
    {
        var outPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "orion_recipes.csv");
        await _svc.SearchRecipesAsync(RecipeQuery, SelectedLanguage, _getGameDir(), outPath);
        StatusText = $"Exported CSV: {outPath}";
        _log(LogSeverity.Success, StatusText);
    }

    [RelayCommand]
    private async Task SearchTextAsync()
    {
        if (string.IsNullOrWhiteSpace(SearchTextPattern)) return;
        var ct = ResetCts();
        IsBusy = true;
        StatusText = $"Searching MBINs for '{SearchTextPattern}'...";
        try
        {
            var (engine, hits) = await _svc.SearchTextAsync(SearchTextPattern, SearchTextRegex, SearchTextCase, SearchTextWholeWord, SearchTextGlob, _getGameDir(), ct);
            TextHits.Clear();
            foreach (var h in hits) TextHits.Add(h);
            StatusText = $"SearchText ({engine}): {hits.Count} match(es).";
        }
        catch (OperationCanceledException) { }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task BuildFts5IndexAsync()
    {
        var ct = ResetCts();
        IsBusy = true;
        StatusText = "Building compact SQLite FTS5 disk index (metadata/*.mbin)...";
        try
        {
            var msg = await _svc.BuildFts5IndexAsync(_getGameDir(), ct);
            StatusText = $"FTS5 Index Ready: {msg}";
            _log(LogSeverity.Success, StatusText);
        }
        catch (OperationCanceledException) { }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task SearchDdsAsync()
    {
        var ct = ResetCts();
        IsBusy = true;
        StatusText = $"Searching .DDS textures matching '{SearchDdsPattern}'...";
        try
        {
            var (total, items) = await _svc.SearchDdsAsync(SearchDdsPattern, SearchDdsRegex, Math.Clamp(SearchDdsLimit, 10, 300), SearchDdsExtractThumbs, _getGameDir(), ct);
            DdsItems.Clear();
            foreach (var it in items) DdsItems.Add(it);
            StatusText = $"SearchDds: showing {items.Count} of {total:N0} matches. Double-click any texture to open in Preview.";
        }
        catch (OperationCanceledException) { }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private void OpenPakAsset(string? vpath)
    {
        if (!string.IsNullOrWhiteSpace(vpath))
            _openPakVPath(vpath);
    }
}

// ============================================================================
// 5. Ad-Hoc Query Runner (Read-Only Data Mining Console)
// ============================================================================
public sealed partial class QueryRunnerViewModel : DocumentViewModelBase
{
    private readonly StudioToolsService _svc;
    private readonly Func<string> _getGameDir;
    private readonly Action<LogSeverity, string> _log;
    private CancellationTokenSource? _cts;

    [ObservableProperty] private string _scriptCode =
        "# Orion Query Runner — Read-Only Data Mining over PCBANKS VFS + OrionMBIN + Language\n" +
        "# Available APIs: vfs.glob(pat), mbin.read(vpath), lang.lookup(key), emit(col=val, ...), log(msg)\n" +
        "tbl = mbin.read('metadata/reality/tables/nms_reality_gcproducttable.mbin').get('Table', [])\n" +
        "for item in tbl:\n" +
        "    val = item.get('BaseValue', 0)\n" +
        "    if val >= 50000:\n" +
        "        emit(id=item.get('ID', ''), name=lang.lookup(item.get('NameLower', '')), base_value=val)\n";

    [ObservableProperty] private bool _isBusy;
    [ObservableProperty] private string _statusText = "Ready — write a query script and click Run Query.";
    [ObservableProperty] private string _outputLogText = string.Empty;

    public ObservableCollection<string> ResultRowsFormatted { get; } = [];

    public QueryRunnerViewModel(
        StudioToolsService svc,
        Func<string> getGameDir,
        Action<LogSeverity, string> log)
    {
        _svc = svc;
        _getGameDir = getGameDir;
        _log = log;
        Title = "Query Runner";
        ContentId = "tool::query_runner";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-luau.png";
    }

    [RelayCommand]
    private void LoadTemplate(string? templateKey)
    {
        ScriptCode = templateKey switch
        {
            "scenes" =>
                "# Find all .SCENE.MBIN files matching a keyword\n" +
                "for vp in vfs.glob('models/*freighter*.scene.mbin')[:100]:\n" +
                "    emit(scene=vp)\n",
            "recipes" =>
                "# List all high-output refiner recipes\n" +
                "tbl = mbin.read('metadata/reality/tables/nms_reality_gcrecipetable.mbin').get('Table', [])\n" +
                "for r in tbl[:100]:\n" +
                "    res = r.get('Result') or {}\n" +
                "    emit(id=r.get('Id', ''), result=res.get('Id', ''), amount=res.get('Amount', 0), time=r.get('TimeToMake', 0))\n",
            _ =>
                "# List high-value products with localized English names\n" +
                "tbl = mbin.read('metadata/reality/tables/nms_reality_gcproducttable.mbin').get('Table', [])\n" +
                "for item in tbl:\n" +
                "    val = item.get('BaseValue', 0)\n" +
                "    if val >= 50000:\n" +
                "        emit(id=item.get('ID', ''), name=lang.lookup(item.get('NameLower', '')), base_value=val)\n"
        };
    }

    [RelayCommand]
    private async Task RunQueryAsync()
    {
        _cts?.Cancel();
        _cts = new CancellationTokenSource();
        IsBusy = true;
        StatusText = "Executing read-only query script...";
        try
        {
            var res = await _svc.RunQueryScriptAsync(ScriptCode, _getGameDir(), null, _cts.Token);
            ResultRowsFormatted.Clear();
            if (res.Columns.Count > 0)
            {
                ResultRowsFormatted.Add(string.Join("  |  ", res.Columns));
                ResultRowsFormatted.Add(new string('-', Math.Min(120, res.Columns.Count * 22)));
            }
            foreach (var r in res.Rows)
            {
                ResultRowsFormatted.Add(string.Join("  |  ", res.Columns.Select(c => r.TryGetValue(c, out var v) ? v : "")));
            }
            OutputLogText = string.Join(Environment.NewLine, res.Logs);
            StatusText = $"Completed in {res.ElapsedMs:0.##} ms • {res.RowCount} row(s).";
        }
        catch (Exception ex)
        {
            StatusText = $"Query error: {ex.Message}";
        }
        finally { IsBusy = false; }
    }

    [RelayCommand]
    private async Task ExportCsvAsync()
    {
        var outPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "orion_query_result.csv");
        var res = await _svc.RunQueryScriptAsync(ScriptCode, _getGameDir(), outPath);
        StatusText = $"Exported {res.RowCount} row(s) to {outPath}";
        _log(LogSeverity.Success, StatusText);
    }

    [RelayCommand]
    private void CancelQuery() => _cts?.Cancel();
}
