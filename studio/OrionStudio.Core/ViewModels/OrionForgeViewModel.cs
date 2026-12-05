using System.Collections.Concurrent;
using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class OrionForgeViewModel : ObservableObject
{
    public static string SessionTempRoot { get; } =
        Path.Combine(Path.GetTempPath(), $"OrionForgeSession_{Environment.ProcessId}");

    private static readonly ConcurrentDictionary<string, string> SessionMxmlCache =
        new(StringComparer.OrdinalIgnoreCase);

    private static readonly ConcurrentDictionary<string, IReadOnlyList<MeshSubmeshData>> SessionSubmeshCache =
        new(StringComparer.OrdinalIgnoreCase);

    public static void ClearSessionCache()
    {
        SessionMxmlCache.Clear();
        SessionSubmeshCache.Clear();
        try
        {
            if (Directory.Exists(SessionTempRoot))
                Directory.Delete(SessionTempRoot, recursive: true);
        }
        catch { /* ignore cleanup errors on exit */ }
    }

    private readonly OrionCatalogService _catalog = new();
    private readonly ProceduralDescriptorService _descriptor = new();
    private readonly IReadOnlyList<PakFileEntry> _allPakEntries;
    private readonly OrionCliService _cli;
    private readonly string? _gameDir;
    private readonly OrionProject? _activeProject;

    public ObservableCollection<AssetBrowserItem> HangarItems { get; } = [];
    public ObservableCollection<ProceduralSlotGroup> Slots { get; } = [];
    public ObservableCollection<ForgeBlueprint> Blueprints { get; } = [];
    public ObservableCollection<EntityComponentCard> EntityComponents { get; } = [];

    [ObservableProperty] private string _hangarFilter = "ships";
    [ObservableProperty] private string _hangarSearch = string.Empty;
    [ObservableProperty] private AssetBrowserItem? _selectedHangarItem;
    [ObservableProperty] private ProceduralSlotGroup? _selectedSlot;

    [ObservableProperty] private string _activeTitle = "Select a Ship, Multi-Tool or Entity";
    [ObservableProperty] private string _activeVPath = string.Empty;
    [ObservableProperty] private string _seedHex = "0x4A9F1C20";
    [ObservableProperty] private string _statusText = "Ready â€¢ Select an item in the Hangar to forge.";
    [ObservableProperty] private string _decompileSummary = "Not loaded";
    [ObservableProperty] private string _loadingDetailText = "Extracting & decompiling 3D Scene, Descriptor & Entity...";
    [ObservableProperty] private string _sceneMxml = string.Empty;
    [ObservableProperty] private string _descriptorMxml = string.Empty;
    [ObservableProperty] private string _entityMxml = string.Empty;
    [ObservableProperty] private bool _isLoading;
    [ObservableProperty] private bool _isBackgroundPreloading;
    [ObservableProperty] private string _backgroundPreloadText = string.Empty;
    [ObservableProperty] private bool _hasEntityComponents;

    private CancellationTokenSource? _preloadCts;

    // Whole-model & Paint controls
    [ObservableProperty] private double _wholeScale = 1.0;
    [ObservableProperty] private double _wholeRotY;
    [ObservableProperty] private double _explodeFactor;
    [ObservableProperty] private string _primaryHex = string.Empty;
    [ObservableProperty] private string _secondaryHex = string.Empty;
    [ObservableProperty] private string _accentHex = string.Empty;
    [ObservableProperty] private string _emissionHex = string.Empty;
    [ObservableProperty] private PaintFinishMode _finishMode = PaintFinishMode.Standard;

    public IReadOnlyList<MeshSubmeshData> LoadedSubmeshes { get; private set; } = [];
    public event EventHandler? SceneLoaded;
    public event EventHandler? AssemblyVisualChanged;

    public OrionForgeViewModel(
        IReadOnlyList<PakFileEntry> allPakEntries,
        OrionCliService cli,
        string? gameDir,
        OrionProject? activeProject)
    {
        _allPakEntries = allPakEntries;
        _cli = cli;
        _gameDir = gameDir;
        _activeProject = activeProject;

        RefreshHangar();
        RefreshBlueprints();
    }

    partial void OnHangarFilterChanged(string value) => RefreshHangar();
    partial void OnHangarSearchChanged(string value) => RefreshHangar();
    partial void OnWholeScaleChanged(double value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnWholeRotYChanged(double value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnExplodeFactorChanged(double value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnPrimaryHexChanged(string value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnSecondaryHexChanged(string value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnAccentHexChanged(string value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnEmissionHexChanged(string value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    partial void OnFinishModeChanged(PaintFinishMode value) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);

    public void RefreshHangar()
    {
        var items = _catalog.BuildCatalogItems(HangarFilter, _allPakEntries, new HashSet<string>(StringComparer.OrdinalIgnoreCase));
        var q = (HangarSearch ?? string.Empty).Trim();
        if (!string.IsNullOrEmpty(q))
        {
            items = items.Where(i =>
                i.Name.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                i.GroupFolder.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                i.SubPath.Contains(q, StringComparison.OrdinalIgnoreCase)).ToList();
        }

        HangarItems.Clear();
        foreach (var item in items)
            HangarItems.Add(item);
    }

    public void RefreshBlueprints()
    {
        Blueprints.Clear();
        foreach (var bp in _descriptor.LoadBlueprints())
            Blueprints.Add(bp);
    }

    public async Task LoadHangarItemAsync(AssetBrowserItem item)
    {
        if (item.PrimaryPakEntry is null) return;
        _preloadCts?.Cancel();
        _preloadCts?.Dispose();
        _preloadCts = new CancellationTokenSource();
        var preloadCt = _preloadCts.Token;

        IsLoading = true;
        IsBackgroundPreloading = false;
        BackgroundPreloadText = string.Empty;
        ActiveTitle = item.Name;
        ActiveVPath = item.PrimaryPakEntry.ArchivePath;
        StatusText = $"Decompiling 3D Scene, Descriptor & Entity for {item.Name}...";
        LoadingDetailText = $"1/2 • Decompiling {item.Name} (Scene, Descriptor & Entity)...";
        DecompileSummary = "Decompiling...";

        try
        {
            var gameDir = _gameDir ?? string.Empty;
            var stem = AssetCuratedOrganizerService.ExtractObjectStem(item.PrimaryPakEntry.ArchivePath);

            // Locate sibling .descriptor.mbin and .entity.mbin (in ConnectedFiles or full PCBANKS index)
            var descEntry = item.ConnectedFiles.FirstOrDefault(f =>
                    f.ArchivePath.EndsWith(".descriptor.mbin", StringComparison.OrdinalIgnoreCase) ||
                    f.ArchivePath.EndsWith(".descriptor.mbin.pc", StringComparison.OrdinalIgnoreCase))
                ?? _allPakEntries.FirstOrDefault(f =>
                    (f.ArchivePath.EndsWith(".descriptor.mbin", StringComparison.OrdinalIgnoreCase) ||
                     f.ArchivePath.EndsWith(".descriptor.mbin.pc", StringComparison.OrdinalIgnoreCase)) &&
                    AssetCuratedOrganizerService.ExtractObjectStem(f.ArchivePath).Equals(stem, StringComparison.OrdinalIgnoreCase));

            var entEntry = item.ConnectedFiles.FirstOrDefault(f =>
                    f.ArchivePath.EndsWith(".entity.mbin", StringComparison.OrdinalIgnoreCase))
                ?? _allPakEntries.FirstOrDefault(f =>
                    f.ArchivePath.EndsWith(".entity.mbin", StringComparison.OrdinalIgnoreCase) &&
                    AssetCuratedOrganizerService.ExtractObjectStem(f.ArchivePath).Equals(stem, StringComparison.OrdinalIgnoreCase));

            var previewVm = new AssetPreviewViewModel();
            var sceneTask = TryDecompilePakMbinAsync(item.PrimaryPakEntry.ArchivePath, gameDir);
            var descTask = descEntry is not null
                ? TryDecompilePakMbinAsync(descEntry.ArchivePath, gameDir)
                : Task.FromResult(string.Empty);
            var entTask = entEntry is not null
                ? TryDecompilePakMbinAsync(entEntry.ArchivePath, gameDir)
                : Task.FromResult(string.Empty);

            // Run parent SCENE.MBIN decompile + DESCRIPTOR.MBIN decompile + ENTITY.MBIN decompile in parallel
            await Task.WhenAll(sceneTask, descTask, entTask);

            SceneMxml = await sceneTask;
            DescriptorMxml = await descTask;
            EntityMxml = await entTask;

            EntityComponents.Clear();
            if (!string.IsNullOrWhiteSpace(EntityMxml))
            {
                var entVm = new AssetPreviewViewModel { MxmlText = EntityMxml };
                foreach (var c in entVm.EntityComponents)
                    EntityComponents.Add(c);
            }
            HasEntityComponents = EntityComponents.Count > 0;

            Slots.Clear();
            LoadedSubmeshes = Array.Empty<MeshSubmeshData>();

            if (!string.IsNullOrWhiteSpace(DescriptorMxml))
            {
                LoadingDetailText = $"2/2 • Loading & assembling all NMS parts for {item.Name}...";
                var lazySlots = _descriptor.BuildSlotTreeForLazyAssembly(DescriptorMxml, SceneMxml);
                foreach (var slot in lazySlots)
                {
                    if (slot.Options.Count > 0)
                        slot.Options[0].IsSelectedInSlot = true;
                    slot.PropertyChanged += (_, e) =>
                    {
                        if (e.PropertyName == nameof(ProceduralSlotGroup.SelectedIndex))
                            UpdateChildSlotActivation();
                        AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
                    };
                    Slots.Add(slot);
                }
                UpdateChildSlotActivation();

                // Phase 1 (Blocking Loading): Load active options first (Body/Cockpit + Nose + Wings + Engine + Acc)
                // so the complete ship appears fast with zero timeout contention.
                var activeOptions = Slots
                    .Where(s => s.IsActiveForParent && s.SelectedOption is { IsLoaded: false } opt && !string.IsNullOrWhiteSpace(opt.ReferencePath))
                    .Select(s => (Slot: s, Opt: s.SelectedOption!))
                    .GroupBy(x => x.Opt.ReferencePath, StringComparer.OrdinalIgnoreCase)
                    .ToList();

                int activeDone = 0;
                LoadingDetailText = $"2/2 • Loading active ship parts (0 / {activeOptions.Count})...";
                await Task.WhenAll(activeOptions.Select(async grp =>
                {
                    var first = grp.First();
                    await EnsureOptionLoadedAsync(first.Slot, first.Opt, notifyScene: false);
                    ShareLoadedSubmeshesWithDuplicates(first.Opt, grp.Skip(1).Select(x => x.Opt));
                    int cur = Interlocked.Increment(ref activeDone);
                    LoadingDetailText = $"2/2 • Loading active ship parts ({cur} / {activeOptions.Count})...";
                }));

                // Phase 2 (Background): Pre-decompile all remaining slot possibilities into session cache
                _ = PreloadRemainingOptionsAsync(item.Name, preloadCt);
            }
            else
            {
                await previewVm.LoadFromPakEntryAsync(item.PrimaryPakEntry, _cli, gameDir);
                LoadedSubmeshes = previewVm.Submeshes;
                if (LoadedSubmeshes.Count > 0)
                {
                    var builtSlots = _descriptor.BuildSlots(LoadedSubmeshes, DescriptorMxml);
                    foreach (var slot in builtSlots)
                    {
                        slot.PropertyChanged += (_, _) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
                        Slots.Add(slot);
                    }
                }
                else
                {
                    LoadingDetailText = $"2/2 • Assembling procedural parts for {item.Name}...";
                    var (assembledSubmeshes, assembledSlots) = await AssembleProceduralChildScenesAsync(
                        item.PrimaryPakEntry.ArchivePath, SceneMxml, DescriptorMxml, gameDir);
                    LoadedSubmeshes = assembledSubmeshes;
                    foreach (var slot in assembledSlots)
                    {
                        slot.PropertyChanged += (_, _) => AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
                        Slots.Add(slot);
                    }
                }
            }
            SelectedSlot = Slots.FirstOrDefault(s => s.IsActiveForParent) ?? Slots.FirstOrDefault();

            WholeScale = 1.0;
            WholeRotY = 0.0;
            ExplodeFactor = 0.0;

            var sOk = LoadedSubmeshes.Count > 0 ? "âœ“ 3D Scene" : "âš  No 3D";
            var dOk = !string.IsNullOrWhiteSpace(DescriptorMxml) ? "âœ“ Descriptor" : "â€¢ Auto-Slots";
            var eOk = HasEntityComponents ? $"âœ“ Entity ({EntityComponents.Count})" : "â€¢ No Entity";
            DecompileSummary = $"{sOk}  â€¢  {dOk}  â€¢  {eOk}";
            StatusText = $"Ready â€¢ {item.Name} ({DecompileSummary}) â€¢ {Slots.Count} slots â€¢ {LoadedSubmeshes.Count} submeshes";
            SceneLoaded?.Invoke(this, EventArgs.Empty);
        }
        catch (Exception ex)
        {
            StatusText = $"âš  Error loading {item.Name}: {ex.Message}";
        }
        finally
        {
            IsLoading = false;
        }
    }

    private async Task<string> TryDecompilePakMbinAsync(string vpath, string gameDir)
    {
        if (string.IsNullOrWhiteSpace(vpath)) return string.Empty;
        if (SessionMxmlCache.TryGetValue(vpath, out var cachedMxml))
            return cachedMxml;

        if (!_cli.IsSdkAvailable) return string.Empty;
        try
        {
            var hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(vpath.ToLowerInvariant())))[..12];
            var tmpDir = Path.Combine(SessionTempRoot, "mxml", hash);

            var existingMxml = Directory.Exists(tmpDir)
                ? Directory.EnumerateFiles(tmpDir, "*.MXML", SearchOption.AllDirectories).FirstOrDefault()
                : null;
            if (existingMxml is not null)
            {
                var fromDisk = await File.ReadAllTextAsync(existingMxml);
                SessionMxmlCache[vpath] = fromDisk;
                return fromDisk;
            }

            Directory.CreateDirectory(tmpDir);
            var args = new List<string> { "export-asset", vpath, "--out-dir", tmpDir, "--no-geometry", "--no-materials", "--no-animations", "--to-mxml" };
            if (!string.IsNullOrWhiteSpace(gameDir))
            {
                args.Add("--game-dir");
                args.Add(gameDir);
            }
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(25));
            var expRes = await _cli.RunOrionAsync(args.ToArray(), null, cts.Token);
            if (expRes.ExitCode != 0) return string.Empty;

            var targetName = Path.GetFileName(vpath);
            var targetStem = Path.GetFileNameWithoutExtension(vpath);
            var mxmlFile = Directory.EnumerateFiles(tmpDir, targetName + ".mxml", SearchOption.AllDirectories).FirstOrDefault()
                ?? Directory.EnumerateFiles(tmpDir, targetStem + ".MXML", SearchOption.AllDirectories).FirstOrDefault()
                ?? Directory.EnumerateFiles(tmpDir, "*.MXML", SearchOption.AllDirectories).FirstOrDefault();
            if (mxmlFile is not null)
            {
                var mxmlText = await File.ReadAllTextAsync(mxmlFile, cts.Token);
                SessionMxmlCache[vpath] = mxmlText;
                return mxmlText;
            }

            var mbinFile = Directory.EnumerateFiles(tmpDir, targetName, SearchOption.AllDirectories).FirstOrDefault()
                ?? Directory.EnumerateFiles(tmpDir, "*.scene.mbin", SearchOption.AllDirectories).FirstOrDefault()
                ?? Directory.EnumerateFiles(tmpDir, "*.mbin", SearchOption.AllDirectories).FirstOrDefault();
            if (mbinFile is null) return string.Empty;

            var outMxml = mbinFile + ".MXML";
            var decRes = await _cli.RunOrionAsync(["mbin", "decompile", mbinFile, "--out", outMxml], null, cts.Token);
            var text = decRes.ExitCode == 0 && File.Exists(outMxml)
                ? await File.ReadAllTextAsync(outMxml, cts.Token)
                : string.Empty;
            if (!string.IsNullOrWhiteSpace(text))
                SessionMxmlCache[vpath] = text;
            return text;
        }
        catch
        {
            return string.Empty;
        }
    }

    private async Task<(IReadOnlyList<MeshSubmeshData> Submeshes, IReadOnlyList<ProceduralSlotGroup> Slots)> AssembleProceduralChildScenesAsync(
        string rootSceneVPath,
        string sceneMxml,
        string descriptorMxml,
        string gameDir)
    {
        var allSubmeshes = new List<MeshSubmeshData>();
        var slotGroups = new List<ProceduralSlotGroup>();

        // 1. Collect candidate child .scene.mbin entries + their parent SceneReferenceNode transforms
        var slotCandidates = new Dictionary<string, (string Title, string Layer, List<(PakFileEntry Entry, SceneReferenceNode? RefTransform)> Entries)>(StringComparer.OrdinalIgnoreCase);

        if (!string.IsNullOrWhiteSpace(sceneMxml))
        {
            var refs = _descriptor.ParseSceneReferences(sceneMxml);
            foreach (var r in refs)
            {
                if (!r.SceneGraphPath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase)) continue;
                var normRef = r.SceneGraphPath.ToLowerInvariant();
                if (normRef.Contains("wreck") || normRef.Contains("debris") || normRef.Contains("_lod")) continue;

                var match = _allPakEntries.FirstOrDefault(e => e.ArchivePath.Equals(normRef, StringComparison.OrdinalIgnoreCase));
                if (match is null) continue;

                var (slotId, title, layer) = ClassifyChildSceneSlot(string.IsNullOrWhiteSpace(r.Name) ? match.ArchivePath : $"{r.Name}_{match.ArchivePath}");
                if (!slotCandidates.TryGetValue(slotId, out var bucket))
                {
                    bucket = (title, layer, new List<(PakFileEntry, SceneReferenceNode?)>());
                    slotCandidates[slotId] = bucket;
                }
                if (bucket.Entries.All(x => !x.Entry.ArchivePath.Equals(match.ArchivePath, StringComparison.OrdinalIgnoreCase)))
                    bucket.Entries.Add((match, r));
            }
        }

        if (slotCandidates.Count == 0 && !string.IsNullOrWhiteSpace(descriptorMxml))
        {
            var parsed = _descriptor.ParseDescriptorMxml(descriptorMxml);
            foreach (var (typeId, items) in parsed)
            {
                var title = AssetCuratedOrganizerService.FormatPrettyObjectName(typeId.Trim('_'));
                var layer = InferLayerFromTitle(title);
                var list = new List<(PakFileEntry Entry, SceneReferenceNode? RefTransform)>();
                foreach (var (_, _, refPath) in items)
                {
                    if (string.IsNullOrWhiteSpace(refPath)) continue;
                    var normRef = refPath.Replace('\\', '/').TrimStart('/').ToLowerInvariant();
                    var match = _allPakEntries.FirstOrDefault(e => e.ArchivePath.Equals(normRef, StringComparison.OrdinalIgnoreCase));
                    if (match is not null && list.All(x => !x.Entry.ArchivePath.Equals(match.ArchivePath, StringComparison.OrdinalIgnoreCase)))
                        list.Add((match, null));
                }
                if (list.Count > 0)
                    slotCandidates[typeId] = (title, layer, list);
            }
        }

        // 2. Fallback: scan sibling/child .scene.mbin files in the same model folder
        if (slotCandidates.Count == 0)
        {
            var baseDir = Path.GetDirectoryName(rootSceneVPath.Replace('\\', '/'))?.Replace('\\', '/') ?? string.Empty;
            if (!string.IsNullOrWhiteSpace(baseDir))
            {
                var prefix = baseDir.TrimEnd('/') + "/";
                var childScenes = _allPakEntries.Where(e =>
                    e.ArchivePath.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) &&
                    e.ArchivePath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase) &&
                    !e.ArchivePath.Equals(rootSceneVPath, StringComparison.OrdinalIgnoreCase) &&
                    !e.ArchivePath.Contains("wreck", StringComparison.OrdinalIgnoreCase) &&
                    !e.ArchivePath.Contains("debris", StringComparison.OrdinalIgnoreCase) &&
                    !e.ArchivePath.Contains("_lod", StringComparison.OrdinalIgnoreCase))
                    .DistinctBy(e => e.ArchivePath, StringComparer.OrdinalIgnoreCase)
                    .ToList();

                foreach (var child in childScenes)
                {
                    var (slotId, title, layer) = ClassifyChildSceneSlot(child.ArchivePath);
                    if (!slotCandidates.TryGetValue(slotId, out var bucket))
                    {
                        bucket = (title, layer, new List<(PakFileEntry, SceneReferenceNode?)>());
                        slotCandidates[slotId] = bucket;
                    }
                    bucket.Entries.Add((child, null));
                }
            }
        }

        // 3. Build ALL slot options immediately (zero cost), then preload option[0] of each slot in parallel
        using var gate = new SemaphoreSlim(4, 4);
        var orderedSlots = slotCandidates
            .OrderBy(kv => kv.Key == "_COCKPIT_" || kv.Key == "_BODY_" ? 0 : 1)
            .ThenBy(kv => kv.Value.Title, StringComparer.OrdinalIgnoreCase)
            .Take(8)
            .ToList();

        var initialLoads = new List<(ProceduralSlotOption Opt, PakFileEntry Entry, SceneReferenceNode? RefTf)>();
        foreach (var kv in orderedSlots)
        {
            var slot = new ProceduralSlotGroup
            {
                SlotId = kv.Key,
                DisplayName = kv.Value.Title,
                PaintLayer = kv.Value.Layer
            };

            foreach (var (entry, refTf) in kv.Value.Entries.OrderBy(x => x.Entry.Name, StringComparer.OrdinalIgnoreCase))
            {
                var stem = Path.GetFileName(AssetCuratedOrganizerService.ExtractObjectStem(entry.ArchivePath));
                var opt = new ProceduralSlotOption
                {
                    Id = entry.Name,
                    DisplayName = AssetCuratedOrganizerService.FormatPrettyObjectName(stem),
                    ReferencePath = entry.ArchivePath,
                    RefTransform = refTf,
                    IsLoaded = false
                };
                slot.Options.Add(opt);
            }

            if (slot.Options.Count > 0)
            {
                slotGroups.Add(slot);
                var firstOpt = slot.Options[0];
                var firstEntry = kv.Value.Entries.First(x => x.Entry.ArchivePath.Equals(firstOpt.ReferencePath, StringComparison.OrdinalIgnoreCase));
                initialLoads.Add((firstOpt, firstEntry.Entry, firstEntry.RefTransform));
            }
        }

        var sync = new object();
        var loadTasks = initialLoads.Select(item => Task.Run(async () =>
        {
            await gate.WaitAsync();
            try
            {
                var vm = new AssetPreviewViewModel();
                await vm.LoadFromPakEntryAsync(item.Entry, _cli, gameDir);
                if (vm.Submeshes.Count > 0)
                {
                    lock (sync)
                    {
                        foreach (var sm in vm.Submeshes)
                        {
                            var transformedSm = item.RefTf is not null
                                ? sm with { Positions = ProceduralDescriptorService.TransformPositions(sm.Positions, item.RefTf) }
                                : sm;
                            int newIdx = allSubmeshes.Count;
                            allSubmeshes.Add(transformedSm);
                            item.Opt.SubmeshIndices.Add(newIdx);
                        }
                        item.Opt.IsLoaded = true;
                    }
                }
            }
            catch { /* skip unloadable child part */ }
            finally { gate.Release(); }
        })).ToList();

        await Task.WhenAll(loadTasks);
        return (allSubmeshes, slotGroups);
    }

    private readonly SemaphoreSlim _slotLoadGate = new(2, 2);
    private readonly object _submeshLock = new();

    private static void ShareLoadedSubmeshesWithDuplicates(ProceduralSlotOption source, IEnumerable<ProceduralSlotOption> duplicates)
    {
        if (!source.IsLoaded || source.SubmeshIndices.Count == 0) return;
        foreach (var dup in duplicates)
        {
            dup.SubmeshIndices.Clear();
            dup.SubmeshIndices.AddRange(source.SubmeshIndices);
            dup.IsLoaded = true;
        }
    }

    private async Task PreloadRemainingOptionsAsync(string itemName, CancellationToken ct)
    {
        var remaining = Slots
            .SelectMany(s => s.Options.Select(o => (Slot: s, Opt: o)))
            .Where(x => !x.Opt.IsLoaded && !string.IsNullOrWhiteSpace(x.Opt.ReferencePath))
            .GroupBy(x => x.Opt.ReferencePath, StringComparer.OrdinalIgnoreCase)
            .ToList();
        if (remaining.Count == 0)
        {
            IsBackgroundPreloading = false;
            BackgroundPreloadText = "✓ All parts ready";
            return;
        }

        IsBackgroundPreloading = true;
        int done = 0;
        int total = remaining.Count;
        BackgroundPreloadText = $"Background: 0 / {total} parts";

        try
        {
            await Task.WhenAll(remaining.Select(async grp =>
            {
                if (ct.IsCancellationRequested || !string.Equals(ActiveTitle, itemName, StringComparison.Ordinal))
                    return;
                var first = grp.First();
                await EnsureOptionLoadedAsync(first.Slot, first.Opt, notifyScene: false);
                ShareLoadedSubmeshesWithDuplicates(first.Opt, grp.Skip(1).Select(x => x.Opt));
                int cur = Interlocked.Increment(ref done);
                if (!ct.IsCancellationRequested && string.Equals(ActiveTitle, itemName, StringComparison.Ordinal))
                    BackgroundPreloadText = $"Background: {cur} / {total} parts";
            }));

            if (!ct.IsCancellationRequested && string.Equals(ActiveTitle, itemName, StringComparison.Ordinal))
            {
                BackgroundPreloadText = $"✓ All {total} extra parts ready";
                StatusText = $"Ready • {itemName} • All {Slots.Count} slots & variants cached!";
            }
        }
        finally
        {
            IsBackgroundPreloading = false;
        }
    }

    public Task EnsureSlotOptionLoadedAsync(ProceduralSlotGroup slot)
        => slot.SelectedOption is { } opt ? EnsureOptionLoadedAsync(slot, opt, notifyScene: true) : Task.CompletedTask;

    public async Task EnsureOptionLoadedAsync(ProceduralSlotGroup slot, ProceduralSlotOption opt, bool notifyScene = true)
    {
        if (opt.IsLoaded || string.IsNullOrWhiteSpace(opt.ReferencePath)) return;

        if (SessionSubmeshCache.TryGetValue(opt.ReferencePath, out var cachedMeshes) && cachedMeshes.Count > 0)
        {
            AttachSubmeshesToOption(opt, cachedMeshes);
            if (notifyScene) SceneLoaded?.Invoke(this, EventArgs.Empty);
            return;
        }

        var entry = _allPakEntries.FirstOrDefault(e => e.ArchivePath.Equals(opt.ReferencePath, StringComparison.OrdinalIgnoreCase));
        if (entry is null) return;

        StatusText = $"Loading part {opt.DisplayName}...";
        await _slotLoadGate.WaitAsync();
        try
        {
            if (opt.IsLoaded) return;
            if (SessionSubmeshCache.TryGetValue(opt.ReferencePath, out cachedMeshes) && cachedMeshes.Count > 0)
            {
                AttachSubmeshesToOption(opt, cachedMeshes);
                if (notifyScene) SceneLoaded?.Invoke(this, EventArgs.Empty);
                return;
            }

            var vm = new AssetPreviewViewModel();
            await vm.LoadFromPakEntryAsync(entry, _cli, _gameDir ?? string.Empty);
            if (vm.Submeshes.Count > 0)
            {
                var lod0 = vm.Submeshes.Where(sm =>
                {
                    var n = sm.Name ?? string.Empty;
                    return !n.Contains("LOD1", StringComparison.OrdinalIgnoreCase) &&
                           !n.Contains("LOD2", StringComparison.OrdinalIgnoreCase) &&
                           !n.Contains("LOD3", StringComparison.OrdinalIgnoreCase);
                }).ToList();

                SessionSubmeshCache[opt.ReferencePath] = lod0;
                AttachSubmeshesToOption(opt, lod0);
                if (notifyScene)
                    SceneLoaded?.Invoke(this, EventArgs.Empty);
            }
            StatusText = $"Ready • {slot.DisplayName}: {opt.DisplayName} ({slot.OptionCounterText})";
        }
        catch (Exception ex)
        {
            StatusText = $"⚠ Could not load {opt.DisplayName}: {ex.Message}";
        }
        finally
        {
            _slotLoadGate.Release();
        }
    }

    private void AttachSubmeshesToOption(ProceduralSlotOption opt, IReadOnlyList<MeshSubmeshData> sourceMeshes)
    {
        lock (_submeshLock)
        {
            if (opt.IsLoaded) return;
            var list = LoadedSubmeshes.ToList();
            foreach (var sm in sourceMeshes)
            {
                var transformedSm = opt.RefTransform is not null
                    ? sm with { Positions = ProceduralDescriptorService.TransformPositions(sm.Positions, opt.RefTransform) }
                    : sm;
                int newIdx = list.Count;
                list.Add(transformedSm);
                opt.SubmeshIndices.Add(newIdx);
            }
            opt.IsLoaded = true;
            LoadedSubmeshes = list;
        }
    }

    private static (string SlotId, string Title, string Layer) ClassifyChildSceneSlot(string archivePath)
    {
        var p = archivePath.ToLowerInvariant();
        if (p.Contains("nose") || p.Contains("fuselage")) return ("_NOSE_", "Nose & Hull", "Primary");
        if (p.Contains("cockpit") || p.Contains("canopy")) return ("_COCKPIT_", "Cockpit & Canopy", "Secondary");
        if (p.Contains("subwing")) return ("_SUBWINGS_", "Sub-Wings", "Accent");
        if (p.Contains("wing") || p.Contains("sail")) return ("_WINGS_", "Wings & Sails", "Primary");
        if (p.Contains("engine") || p.Contains("thruster") || p.Contains("turbine")) return ("_ENGINE_", "Engines & Thrusters", "Accent");
        if (p.Contains("nose") || p.Contains("fuselage") || p.Contains("hull") || p.Contains("body")) return ("_BODY_", "Nose & Hull", "Primary");
        if (p.Contains("barrel") || p.Contains("muzzle")) return ("_BARREL_", "Barrel & Muzzle", "Accent");
        if (p.Contains("stock") || p.Contains("grip") || p.Contains("pole")) return ("_STOCK_", "Stock & Grip", "Secondary");
        if (p.Contains("head") || p.Contains("core")) return ("_HEAD_", "Head & Core", "Emission");
        return ("_ACCESSORIES_", "Accessories & Trim", "Accent");
    }

    private static string InferLayerFromTitle(string title)
    {
        var t = title.ToLowerInvariant();
        if (t.Contains("cockpit") || t.Contains("stock") || t.Contains("grip")) return "Secondary";
        if (t.Contains("engine") || t.Contains("subwing") || t.Contains("weapon") || t.Contains("barrel")) return "Accent";
        if (t.Contains("glow") || t.Contains("core") || t.Contains("head")) return "Emission";
        return "Primary";
    }

    private void UpdateChildSlotActivation()
    {
        foreach (var slot in Slots)
        {
            if (string.IsNullOrWhiteSpace(slot.ParentSlotId) || string.IsNullOrWhiteSpace(slot.ParentOptionId))
            {
                slot.IsActiveForParent = true;
                continue;
            }
            var parent = Slots.FirstOrDefault(s => string.Equals(s.SlotId, slot.ParentSlotId, StringComparison.OrdinalIgnoreCase));
            bool active = parent is not null &&
                          parent.IsActiveForParent &&
                          string.Equals(parent.SelectedOption?.Id, slot.ParentOptionId, StringComparison.OrdinalIgnoreCase);
            slot.IsActiveForParent = active;
            if (active && slot.SelectedOption is { IsLoaded: false })
                _ = EnsureSlotOptionLoadedAsync(slot);
        }
    }

    [RelayCommand]
    private void SetHangarFilter(string filter) => HangarFilter = filter;


    [RelayCommand]
    private async Task RollSeedAsync()
    {
        var rng = new Random();
        SeedHex = $"0x{rng.Next(0x10000000, int.MaxValue):X8}";
        foreach (var slot in Slots)
        {
            if (slot.IsLocked || slot.Options.Count <= 1) continue;
            slot.SelectedIndex = rng.Next(slot.Options.Count);
        }
        UpdateChildSlotActivation();
        await Task.WhenAll(Slots.Where(s => s.IsActiveForParent).Select(EnsureSlotOptionLoadedAsync));
        StatusText = $"🎲 Rolled Seed {SeedHex} (locked slots preserved).";
        AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    }


    [RelayCommand]
    private void UnlockAllSlots()
    {
        foreach (var s in Slots) s.IsLocked = false;
        StatusText = "🔓 Unlocked all procedural slots.";
    }

    [RelayCommand]
    private void ResetSelectedSlotTransform()
    {
        if (SelectedSlot is null) return;
        SelectedSlot.Scale = 1.0;
        SelectedSlot.OffsetX = 0;
        SelectedSlot.OffsetY = 0;
        SelectedSlot.OffsetZ = 0;
        AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
        StatusText = $"↺ Reset transform for {SelectedSlot.DisplayName}.";
    }


    [RelayCommand]
    private void ResetAllForge()
    {
        WholeScale = 1.0;
        WholeRotY = 0.0;
        ExplodeFactor = 0.0;
        PrimaryHex = string.Empty;
        SecondaryHex = string.Empty;
        AccentHex = string.Empty;
        EmissionHex = string.Empty;
        FinishMode = PaintFinishMode.Standard;
        foreach (var s in Slots)
        {
            s.IsLocked = false;
            s.SelectedIndex = 0;
            s.OffsetX = 0;
            s.OffsetY = 0;
            s.OffsetZ = 0;
            s.Scale = 1.0;
        }
        StatusText = "Reset Forge to vanilla assembly.";
        AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    }


    [RelayCommand]
    private void ApplyPaintPreset(string presetKey)
    {
        switch (presetKey)
        {
            case "sentinel":
                PrimaryHex = "#1E222B"; SecondaryHex = "#333A48"; AccentHex = "#EF4444"; EmissionHex = "#FF2E2E";
                FinishMode = PaintFinishMode.Matte;
                break;
            case "royal":
                PrimaryHex = "#F8FAFC"; SecondaryHex = "#E2E8F0"; AccentHex = "#F59E0B"; EmissionHex = "#38BDF8";
                FinishMode = PaintFinishMode.Metallic;
                break;
            case "atlas":
                PrimaryHex = "#991B1B"; SecondaryHex = "#18181B"; AccentHex = "#FBBF24"; EmissionHex = "#FF4500";
                FinishMode = PaintFinishMode.Metallic;
                break;
            case "solar":
                PrimaryHex = "#1D4ED8"; SecondaryHex = "#0F172A"; AccentHex = "#38BDF8"; EmissionHex = "#22D3EE";
                FinishMode = PaintFinishMode.Metallic;
                break;
            case "stealth":
                PrimaryHex = "#111827"; SecondaryHex = "#1F2937"; AccentHex = "#4B5563"; EmissionHex = "#10B981";
                FinishMode = PaintFinishMode.Stealth;
                break;
            default:
                PrimaryHex = string.Empty; SecondaryHex = string.Empty; AccentHex = string.Empty; EmissionHex = string.Empty;
                FinishMode = PaintFinishMode.Standard;
                break;
        }
        StatusText = $"ðŸŽ¨ Applied paint preset: {presetKey}";
    }

    public string SaveCurrentBlueprint()
    {
        var bp = new ForgeBlueprint
        {
            Name = $"{ActiveTitle}_{SeedHex}",
            TargetVPath = ActiveVPath,
            SeedHex = SeedHex,
            PrimaryHex = PrimaryHex,
            SecondaryHex = SecondaryHex,
            AccentHex = AccentHex,
            EmissionHex = EmissionHex,
            FinishMode = FinishMode,
            WholeScale = WholeScale,
            WholeRotY = WholeRotY
        };
        foreach (var s in Slots)
        {
            if (s.SelectedOption is { } opt)
                bp.SelectedSlotOptions[s.SlotId] = opt.Id;
            bp.SlotTransforms[s.SlotId] = [s.OffsetX, s.OffsetY, s.OffsetZ, s.Scale];
        }
        var path = _descriptor.SaveBlueprint(bp);
        RefreshBlueprints();
        StatusText = $"â­ Saved blueprint: {Path.GetFileName(path)}";
        return path;
    }

    public void ApplyBlueprint(ForgeBlueprint bp)
    {
        SeedHex = bp.SeedHex;
        PrimaryHex = bp.PrimaryHex;
        SecondaryHex = bp.SecondaryHex;
        AccentHex = bp.AccentHex;
        EmissionHex = bp.EmissionHex;
        FinishMode = bp.FinishMode;
        WholeScale = bp.WholeScale;
        WholeRotY = bp.WholeRotY;

        foreach (var s in Slots)
        {
            if (bp.SelectedSlotOptions.TryGetValue(s.SlotId, out var optId))
            {
                var idx = s.Options.FindIndex(o => string.Equals(o.Id, optId, StringComparison.OrdinalIgnoreCase));
                if (idx >= 0) s.SelectedIndex = idx;
            }
            if (bp.SlotTransforms.TryGetValue(s.SlotId, out var tf) && tf.Length >= 4)
            {
                s.OffsetX = tf[0];
                s.OffsetY = tf[1];
                s.OffsetZ = tf[2];
                s.Scale = tf[3];
            }
        }
        StatusText = $"â­ Loaded blueprint: {bp.Name}";
        AssemblyVisualChanged?.Invoke(this, EventArgs.Empty);
    }

    public (bool SavedToProject, string PathOrCode) ExportAsNmsMod()
    {
        var code = _descriptor.GenerateForgeModLuauScript(
            ActiveVPath, SeedHex, Slots, PrimaryHex, SecondaryHex, AccentHex, EmissionHex, FinishMode, WholeScale, WholeRotY);

        if (_activeProject is not null && !string.IsNullOrWhiteSpace(_activeProject.RootDirectory) && Directory.Exists(_activeProject.RootDirectory))
        {
            var scriptsDir = Path.Combine(_activeProject.RootDirectory, "scripts");
            Directory.CreateDirectory(scriptsDir);
            var safe = Path.GetFileNameWithoutExtension(string.IsNullOrWhiteSpace(ActiveTitle) ? "forge" : ActiveTitle);
            foreach (var c in Path.GetInvalidFileNameChars()) safe = safe.Replace(c, '_');
            var path = Path.Combine(scriptsDir, $"forge_{safe.ToLowerInvariant()}_{SeedHex.ToLowerInvariant()}.luau");
            File.WriteAllText(path, code);
            StatusText = $"ðŸš€ Exported NMS Mod script: scripts/{Path.GetFileName(path)}";
            return (true, path);
        }

        StatusText = "ðŸ“‹ Mod script generated (copied to clipboard â€” open a project to save directly).";
        return (false, code);
    }
}
