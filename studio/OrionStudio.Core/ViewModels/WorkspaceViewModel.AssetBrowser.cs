using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class WorkspaceViewModel
{
    public IReadOnlyList<PakFileEntry> AllPakEntries => _allPakEntries;

    public void NavigatePakPrefix(string prefix, bool recordHistory = true)
    {
        var norm = (prefix ?? string.Empty).Trim().Trim('/');
        if (recordHistory && !string.Equals(SelectedPakPrefix, norm, StringComparison.OrdinalIgnoreCase))
        {
            if (_pakHistoryIndex < _pakHistory.Count - 1)
                _pakHistory.RemoveRange(_pakHistoryIndex + 1, _pakHistory.Count - _pakHistoryIndex - 1);
            _pakHistory.Add(norm);
            _pakHistoryIndex = _pakHistory.Count - 1;
        }
        SelectedPakPrefix = norm;
        PakBreadcrumbPath = string.IsNullOrEmpty(norm) ? "PCBANKS /" : $"PCBANKS / {norm.Replace("/", " / ")}";
        OnPropertyChanged(nameof(CanPakNavigateBack));
        OnPropertyChanged(nameof(CanPakNavigateForward));
        ApplyPakFilter();
    }

    [RelayCommand]
    private void PakNavigateBack()
    {
        if (_pakHistoryIndex <= 0) return;
        _pakHistoryIndex--;
        NavigatePakPrefix(_pakHistory[_pakHistoryIndex], recordHistory: false);
    }

    [RelayCommand]
    private void PakNavigateForward()
    {
        if (_pakHistoryIndex >= _pakHistory.Count - 1) return;
        _pakHistoryIndex++;
        NavigatePakPrefix(_pakHistory[_pakHistoryIndex], recordHistory: false);
    }

    [RelayCommand]
    private void PakNavigateRoot() => NavigatePakPrefix(string.Empty);

    public void OpenPakEntryByVPath(string vpath)
    {
        var norm = vpath.Replace('\\', '/').TrimStart('/').ToLowerInvariant();
        var match = _allPakEntries.FirstOrDefault(e => e.ArchivePath.Equals(norm, StringComparison.OrdinalIgnoreCase));
        if (match is not null)
        {
            AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(match, null));
            return;
        }
        var synthetic = new PakFileEntry
        {
            Name = Path.GetFileName(norm),
            ArchivePath = norm,
            FolderPath = Path.GetDirectoryName(norm)?.Replace('\\', '/') ?? "",
            Category = norm.EndsWith(".dds") ? "DDS" : (norm.EndsWith(".scene.mbin") || norm.EndsWith(".geometry.mbin.pc") ? "3D" : "MBIN"),
            Kind = Path.GetExtension(norm).TrimStart('.'),
            PakArchiveName = "PCBANKS"
        };
        AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(synthetic, null));
    }

    public async Task LoadPakIndexAsync()
    {
        if (_pakBrowser.IsIndexStale() && _cli.IsSdkAvailable)
        {
            PakFilterSummary = "Indexing PCBANKS from No Man's Sky...";
            await _pakBrowser.RefreshIndexAsync(AppendLog);
        }
        _allPakEntries = await _pakBrowser.LoadIndexAsync();
        PakFolders.Clear();
        foreach (var node in _pakBrowser.BuildFolderTreeFromEntries(_allPakEntries))
            PakFolders.Add(node);
        ApplyPakFilter();
        RefreshAssetBrowserTree();
    }

    public void ApplyPakFilter()
    {
        var q = PakSearchQuery.Trim();
        var matches = new List<PakFileEntry>();

        foreach (var entry in _allPakEntries)
        {
            if (SelectedPakPrefix == "__GLOBALS__")
            {
                if (!entry.ArchivePath.EndsWith(".GLOBAL.MBIN", StringComparison.OrdinalIgnoreCase))
                    continue;
            }
            else if (SelectedPakPrefix.StartsWith("__AUDIO_PATH__:", StringComparison.Ordinal))
            {
                if (!PakBrowserService.IsAudioBrowserEntry(entry))
                    continue;
                var targetFolder = SelectedPakPrefix["__AUDIO_PATH__:".Length..];
                if (!string.IsNullOrEmpty(targetFolder))
                {
                    var vfolder = PakBrowserService.GetAudioVirtualFolder(entry);
                    if (!vfolder.Equals(targetFolder, StringComparison.OrdinalIgnoreCase) &&
                        !vfolder.StartsWith(targetFolder + "/", StringComparison.OrdinalIgnoreCase))
                    {
                        continue;
                    }
                }
            }
            else if (SelectedPakPrefix.StartsWith("__AUDIO_CAT__:", StringComparison.Ordinal))
            {
                if (!PakBrowserService.IsAudioBrowserEntry(entry))
                    continue;
                var targetCat = SelectedPakPrefix["__AUDIO_CAT__:".Length..];
                if (!string.IsNullOrEmpty(targetCat) &&
                    !string.Equals(PakBrowserService.CategorizeAudioEntry(entry), targetCat, StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }
            }
            else if (!string.IsNullOrEmpty(SelectedPakPrefix) &&
                     !entry.ArchivePath.StartsWith(SelectedPakPrefix, StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            if (!string.IsNullOrEmpty(q) &&
                !entry.ArchivePath.Contains(q, StringComparison.OrdinalIgnoreCase) &&
                !entry.Kind.Contains(q, StringComparison.OrdinalIgnoreCase) &&
                !entry.AudioAlias.Contains(q, StringComparison.OrdinalIgnoreCase))
                continue;

            matches.Add(entry);
        }

        FilteredPakFiles = new ObservableCollection<PakFileEntry>(matches);
        PakFilterSummary = $"Showing {matches.Count:N0} of {_allPakEntries.Count:N0} files";
    }

    [RelayCommand]
    private async Task RefreshPakIndexAsync()
    {
        AppendLog(LogSeverity.Important, "Refreshing PCBANKS index...");
        await _pakBrowser.RefreshIndexAsync(AppendLog);
        await LoadPakIndexAsync();
        AppendLog(LogSeverity.Success, $"Asset Browser indexed {_allPakEntries.Count:N0} PCBANKS entries.");
    }

    [RelayCommand]
    private async Task AddPakEntriesToProjectAsync(IReadOnlyList<PakFileEntry> entries)
        => await AddPakEntriesWithFeedbackAsync(entries);

    [RelayCommand]
    private void SelectPakFolder(PakFolderNode? node)
    {
        if (node is not null) SelectedPakPrefix = node.Prefix;
    }

    public void PreviewLocalFile(string fullPath)
    {
        if (string.IsNullOrWhiteSpace(fullPath) || !File.Exists(fullPath)) return;
        AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(null, null, fullPath));
    }

    [RelayCommand]
    private void PreviewPakFile(PakFileEntry? entry)
    {
        if (entry is null) return;
        AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(entry, null));
    }

    // -------------------------------------------------------------------------
    // Redesigned Asset Browser (Workspace + Curated NMS + Objects/Files + Fast Preview)
    // -------------------------------------------------------------------------

    private readonly AssetCuratedOrganizerService _assetOrganizer = new();
    private readonly List<(AssetBrowserScopeKind Kind, string Path, string Label, AssetBrowserItem? DrillObj)> _assetNavHistory = [];
    private int _assetNavHistoryIndex = -1;
    private AssetBrowserScopeKind _currentAssetScopeKind = AssetBrowserScopeKind.ProjectRoot;
    private string _currentAssetScopePath = string.Empty;
    private AssetBrowserItem? _currentDrillDownObject;

    public ObservableCollection<AssetBrowserNavNode> AssetNavNodes { get; } = [];

    [ObservableProperty] private ObservableCollection<AssetBrowserItem> _assetBrowserItems = [];
    [ObservableProperty] private AssetBrowserViewMode _assetViewMode = AssetBrowserViewMode.List;
    [ObservableProperty] private AssetBrowserGroupingMode _assetGroupingMode = AssetBrowserGroupingMode.Objects;
    [ObservableProperty] private AssetBrowserSortMode _assetSortMode = AssetBrowserSortMode.NameAsc;
    [ObservableProperty] private AssetBrowserFilterType _assetFilterType = AssetBrowserFilterType.All;
    [ObservableProperty] private bool _isMainModelsOnly;
    [ObservableProperty] private bool _isAssetSidebarVisible = true;
    [ObservableProperty] private string _assetSearchQuery = string.Empty;
    [ObservableProperty] private string _assetBreadcrumb = "Workspace / Replaced Assets";
    [ObservableProperty] private string _assetStatusSummary = "Ready";

    public bool CanAssetNavigateBack => _assetNavHistoryIndex > 0;
    public bool CanAssetNavigateForward => _assetNavHistoryIndex >= 0 && _assetNavHistoryIndex < _assetNavHistory.Count - 1;
    public bool IsAssetListView => AssetViewMode == AssetBrowserViewMode.List;
    public bool IsAssetGridView => AssetViewMode == AssetBrowserViewMode.Grid;
    public bool IsAssetObjectsMode => AssetGroupingMode == AssetBrowserGroupingMode.Objects;

    partial void OnAssetViewModeChanged(AssetBrowserViewMode value)
    {
        OnPropertyChanged(nameof(IsAssetListView));
        OnPropertyChanged(nameof(IsAssetGridView));
        SyncExpandedChildrenForViewMode();
    }

    private void SyncExpandedChildrenForViewMode()
    {
        if (AssetBrowserItems.Count == 0) return;

        // Remove any inline child cards first
        for (int i = AssetBrowserItems.Count - 1; i >= 0; i--)
        {
            if (AssetBrowserItems[i].IsExpandedChild)
                AssetBrowserItems.RemoveAt(i);
        }

        if (AssetViewMode == AssetBrowserViewMode.Grid)
        {
            for (int i = 0; i < AssetBrowserItems.Count; i++)
            {
                var parent = AssetBrowserItems[i];
                if (parent.IsObjectGroup && parent.IsObjectExpanded)
                {
                    EnsureExpandedChildrenPopulated(parent);
                    foreach (var child in parent.ExpandedChildItems)
                    {
                        i++;
                        AssetBrowserItems.Insert(i, child);
                    }
                }
            }
        }
    }

    partial void OnAssetGroupingModeChanged(AssetBrowserGroupingMode value)
    {
        OnPropertyChanged(nameof(IsAssetObjectsMode));
        ApplyAssetBrowserQuery();
    }

    partial void OnAssetSortModeChanged(AssetBrowserSortMode value) => ApplyAssetBrowserQuery();
    partial void OnAssetFilterTypeChanged(AssetBrowserFilterType value) => ApplyAssetBrowserQuery();
    partial void OnIsMainModelsOnlyChanged(bool value) => ApplyAssetBrowserQuery();

    private CancellationTokenSource? _assetSearchDebounceCts;

    partial void OnAssetSearchQueryChanged(string value)
    {
        _assetSearchDebounceCts?.Cancel();
        _assetSearchDebounceCts?.Dispose();
        var cts = _assetSearchDebounceCts = new CancellationTokenSource();
        _ = DebouncedApplyAssetQueryAsync(cts.Token);
    }

    private async Task DebouncedApplyAssetQueryAsync(CancellationToken ct)
    {
        try
        {
            await Task.Delay(160, ct);
            if (ct.IsCancellationRequested) return;
            await ApplyAssetBrowserQueryAsync(ct);
        }
        catch (OperationCanceledException)
        {
            // Superseded by newer keystroke
        }
    }

    public void RefreshAssetBrowserTree()
    {
        var nodes = _assetOrganizer.BuildSidebarTree(ActiveProject, _allPakEntries, PakFolders.ToList(), out _);
        AssetNavNodes.Clear();
        foreach (var n in nodes)
            AssetNavNodes.Add(n);

        if (_assetNavHistory.Count == 0)
        {
            NavigateAssetScope(AssetBrowserScopeKind.ProjectRoot, "all", "Workspace / Mod Assets", null, recordHistory: true);
        }
        else
        {
            ApplyAssetBrowserQuery();
        }
    }

    public void SelectAssetNavNode(AssetBrowserNavNode? node)
    {
        if (node is null || node.IsHeader) return;
        var label = node.ScopeKind switch
        {
            AssetBrowserScopeKind.ProjectRoot => node.ScopePath == "all" ? "Workspace / Mod Assets" : $"Workspace / Mod Assets / {node.Name}",
            AssetBrowserScopeKind.ReplacedAssets => "Workspace / Replaced Only",
            AssetBrowserScopeKind.NmsPcBanksRoot => "No Man's Sky / PCBANKS",
            AssetBrowserScopeKind.NmsPcBanksFolder => $"No Man's Sky / PCBANKS / {node.ScopePath}",
            AssetBrowserScopeKind.NmsAudios => $"No Man's Sky / Audios / {node.Name}",
            AssetBrowserScopeKind.Nms3DObjects => $"No Man's Sky / 3D Objects / {node.Name}",
            AssetBrowserScopeKind.NmsEntities => $"No Man's Sky / Entities / {node.Name}",
            AssetBrowserScopeKind.NmsGuis => $"No Man's Sky / GUIs / {node.Name}",
            _ => node.Name
        };
        NavigateAssetScope(node.ScopeKind, node.ScopePath, label, null, recordHistory: true);
    }

    private static void EnsureExpandedChildrenPopulated(AssetBrowserItem item)
    {
        if (item.ExpandedChildItems.Count > 0 || item.ConnectedFiles.Count == 0) return;
        foreach (var entry in item.ConnectedFiles)
        {
            item.ExpandedChildItems.Add(new AssetBrowserItem
            {
                Id = "child:" + entry.ArchivePath,
                Name = entry.Name,
                SubPath = entry.ArchivePath,
                GroupFolder = item.GroupFolder,
                ContextLabel = "Connected Asset",
                TypeLabel = string.IsNullOrWhiteSpace(entry.Kind) ? entry.Category : entry.Kind.ToUpperInvariant(),
                StatusLabel = "Part",
                Extension = Path.GetExtension(entry.Name).ToLowerInvariant(),
                IsExpandedChild = true,
                ParentObjectId = item.Id,
                PrimaryPakEntry = entry,
                ConnectedFiles = [entry],
                PreviewKey = entry.ArchivePath,
                PreviewKind = AssetCuratedOrganizerService.InferPreviewKind(entry.ArchivePath)
            });
        }
    }

    public void DrillIntoAssetObject(AssetBrowserItem? item)
    {
        if (item is null) return;
        if (item.IsObjectGroup)
        {
            EnsureExpandedChildrenPopulated(item);
            item.IsObjectExpanded = !item.IsObjectExpanded;

            if (AssetViewMode == AssetBrowserViewMode.Grid)
            {
                if (item.IsObjectExpanded)
                {
                    var idx = AssetBrowserItems.IndexOf(item);
                    if (idx >= 0)
                    {
                        for (int c = 0; c < item.ExpandedChildItems.Count; c++)
                            AssetBrowserItems.Insert(idx + 1 + c, item.ExpandedChildItems[c]);
                    }
                }
                else
                {
                    for (int i = AssetBrowserItems.Count - 1; i >= 0; i--)
                    {
                        if (string.Equals(AssetBrowserItems[i].ParentObjectId, item.Id, StringComparison.Ordinal))
                            AssetBrowserItems.RemoveAt(i);
                    }
                }
            }
            return;
        }

        if (item.IsLocalProjectFile && !string.IsNullOrWhiteSpace(item.LocalFilePath))
            PreviewLocalFile(item.LocalFilePath);
        else if (item.PrimaryPakEntry is not null)
            PreviewPakFile(item.PrimaryPakEntry);
    }

    private void NavigateAssetScope(
        AssetBrowserScopeKind kind,
        string path,
        string breadcrumb,
        AssetBrowserItem? drillObj,
        bool recordHistory)
    {
        if (recordHistory)
        {
            if (_assetNavHistoryIndex < _assetNavHistory.Count - 1)
                _assetNavHistory.RemoveRange(_assetNavHistoryIndex + 1, _assetNavHistory.Count - _assetNavHistoryIndex - 1);
            _assetNavHistory.Add((kind, path, breadcrumb, drillObj));
            _assetNavHistoryIndex = _assetNavHistory.Count - 1;
        }

        _currentAssetScopeKind = kind;
        _currentAssetScopePath = path;
        _currentDrillDownObject = drillObj;
        AssetBreadcrumb = breadcrumb;

        OnPropertyChanged(nameof(CanAssetNavigateBack));
        OnPropertyChanged(nameof(CanAssetNavigateForward));
        ApplyAssetBrowserQuery();
    }

    public void ApplyAssetBrowserQuery()
    {
        var items = _assetOrganizer.BuildItems(
            _currentAssetScopeKind,
            _currentAssetScopePath,
            ActiveProject,
            _allPakEntries,
            AssetGroupingMode,
            AssetSearchQuery,
            AssetFilterType,
            AssetSortMode,
            _currentDrillDownObject,
            1500,
            IsMainModelsOnly);

        AssetBrowserItems = new ObservableCollection<AssetBrowserItem>(items);
        var modeLabel = AssetGroupingMode == AssetBrowserGroupingMode.Objects ? "Objects" : "Files";
        AssetStatusSummary = $"{items.Count:N0} items • {modeLabel} • {AssetViewMode} View";
    }

    private async Task ApplyAssetBrowserQueryAsync(CancellationToken ct)
    {
        var scopeKind = _currentAssetScopeKind;
        var scopePath = _currentAssetScopePath;
        var proj = ActiveProject;
        var pakEntries = _allPakEntries;
        var grouping = AssetGroupingMode;
        var query = AssetSearchQuery;
        var filter = AssetFilterType;
        var sort = AssetSortMode;
        var drill = _currentDrillDownObject;
        var mainOnly = IsMainModelsOnly;

        var items = await Task.Run(() => _assetOrganizer.BuildItems(
            scopeKind, scopePath, proj, pakEntries, grouping, query, filter, sort, drill, 1500, mainOnly), ct);

        if (ct.IsCancellationRequested) return;
        AssetBrowserItems = new ObservableCollection<AssetBrowserItem>(items);
        var modeLabel = grouping == AssetBrowserGroupingMode.Objects ? "Objects" : "Files";
        AssetStatusSummary = $"{items.Count:N0} items • {modeLabel} • {AssetViewMode} View";
    }

    [RelayCommand]
    private void AssetNavigateBack()
    {
        if (!CanAssetNavigateBack) return;
        _assetNavHistoryIndex--;
        var h = _assetNavHistory[_assetNavHistoryIndex];
        NavigateAssetScope(h.Kind, h.Path, h.Label, h.DrillObj, recordHistory: false);
    }

    [RelayCommand]
    private void AssetNavigateForward()
    {
        if (!CanAssetNavigateForward) return;
        _assetNavHistoryIndex++;
        var h = _assetNavHistory[_assetNavHistoryIndex];
        NavigateAssetScope(h.Kind, h.Path, h.Label, h.DrillObj, recordHistory: false);
    }

    [RelayCommand]
    private void ToggleAssetSidebar() => IsAssetSidebarVisible = !IsAssetSidebarVisible;

    [RelayCommand]
    private void ToggleAssetViewMode()
        => AssetViewMode = AssetViewMode == AssetBrowserViewMode.List ? AssetBrowserViewMode.Grid : AssetBrowserViewMode.List;

    [RelayCommand]
    private void ToggleAssetGroupingMode()
        => AssetGroupingMode = AssetGroupingMode == AssetBrowserGroupingMode.Objects ? AssetBrowserGroupingMode.Files : AssetBrowserGroupingMode.Objects;

    [RelayCommand]
    private void ToggleMainModelsOnly() => IsMainModelsOnly = !IsMainModelsOnly;

    [RelayCommand]
    private async Task InsertAssetItemToProjectAsync(AssetBrowserItem? item)
    {
        if (item is null) return;
        if (item.ConnectedFiles.Count > 0)
            await AddPakEntriesWithFeedbackAsync(item.ConnectedFiles.ToList());
        else if (item.PrimaryPakEntry is not null)
            await AddPakEntriesWithFeedbackAsync([item.PrimaryPakEntry]);
    }

    [RelayCommand]
    private async Task RefreshAssetBrowserAsync()
    {
        await RefreshPakIndexAsync();
        RefreshAssetBrowserTree();
    }

    [RelayCommand]
    private void ToggleReplaceRecipeEnabled(AssetBrowserItem? item)
    {
        if (item?.ReplaceRecipeId is null || ActiveProject is null) return;
        var svc = new ReplaceRecipeService();
        if (svc.ToggleRecipeEnabled(ActiveProject.RootDirectory, item.ReplaceRecipeId))
        {
            RefreshProjectTree();
            RefreshAssetBrowserTree();
        }
    }

    [RelayCommand]
    private void RevertReplaceRecipe(AssetBrowserItem? item)
    {
        if (item?.ReplaceRecipeId is null || ActiveProject is null) return;
        var svc = new ReplaceRecipeService();
        if (svc.RevertRecipe(ActiveProject.RootDirectory, item.ReplaceRecipeId))
        {
            AppendLog(LogSeverity.Important, $"Reverted replacement: {item.Name}");
            RefreshProjectTree();
            RefreshAssetBrowserTree();
        }
    }
}
