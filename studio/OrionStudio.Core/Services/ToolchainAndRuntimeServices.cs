using System.IO.Compression;
using System.Text.Json;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public sealed class PakBrowserService
{
    private readonly OrionCliService _cli;
    private readonly StudioSettingsService _settings;

    public PakBrowserService(OrionCliService cli, StudioSettingsService settings)
    {
        _cli = cli;
        _settings = settings;
    }

    public List<PakFolderNode> BuildDefaultFolderTree() =>
    [
        new PakFolderNode
        {
            Id = "all",
            Name = "PCBANKS (All Archives)",
            Prefix = "",
            IconKey = "folder-archive",
            Children =
            {
                new PakFolderNode { Id = "globals", Name = "GLOBALS (*.GLOBAL.MBIN)", Prefix = "__GLOBALS__" },
                new PakFolderNode { Id = "metadata", Name = "METADATA / REALITY", Prefix = "METADATA/" },
                new PakFolderNode { Id = "models", Name = "MODELS", Prefix = "MODELS/" },
                new PakFolderNode { Id = "textures", Name = "TEXTURES", Prefix = "TEXTURES/" },
                new PakFolderNode { Id = "ui", Name = "UI / HUD (NGUI)", Prefix = "UI/" },
                new PakFolderNode { Id = "audio", Name = "AUDIO / WWISE", Prefix = "AUDIO/" },
                new PakFolderNode { Id = "shaders", Name = "SHADERS", Prefix = "SHADERS/" },
                new PakFolderNode { Id = "materials", Name = "MATERIALS", Prefix = "MATERIALS/" },
                new PakFolderNode { Id = "language", Name = "LANGUAGE", Prefix = "LANGUAGE/" },
                new PakFolderNode { Id = "music", Name = "MUSIC", Prefix = "MUSIC/" }
            }
        }
    ];

    /// <summary>Builds the full-depth PCBANKS folder tree (every subfolder, with recursive file counts).</summary>
    public List<PakFolderNode> BuildFolderTreeFromEntries(IReadOnlyList<PakFileEntry> entries)
    {
        if (entries.Count == 0)
            return BuildDefaultFolderTree();

        var root = new PakFolderNode
        {
            Id = "all",
            Name = $"PCBANKS ({entries.Count:N0} files)",
            Prefix = string.Empty,
            IconKey = "folder-archive",
            IsExpanded = true,
            FileCount = entries.Count
        };

        int globalsCount = entries.Count(e => e.ArchivePath.EndsWith(".GLOBAL.MBIN", StringComparison.OrdinalIgnoreCase));
        if (globalsCount > 0)
        {
            root.Children.Add(new PakFolderNode
            {
                Id = "globals",
                Name = $"GLOBALS ({globalsCount:N0})",
                Prefix = "__GLOBALS__",
                IsExpanded = false,
                FileCount = globalsCount
            });
        }

        // Categorized Audio virtual folder tree (uses real Wwise hierarchy from AudioAlias + fallback buckets)
        var audioEntries = entries.Where(IsAudioBrowserEntry).ToList();
        if (audioEntries.Count > 0)
        {
            var audioCatRoot = new PakFolderNode
            {
                Id = "audio-categorized",
                Name = $"AUDIO (By Category) ({audioEntries.Count:N0})",
                Prefix = "__AUDIO_PATH__:",
                IconKey = "file-audio",
                IsExpanded = false,
                FileCount = audioEntries.Count
            };

            var audioNodes = new Dictionary<string, PakFolderNode>(StringComparer.OrdinalIgnoreCase);
            var audioCounts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            var audioChildren = new Dictionary<string, SortedDictionary<string, string>>(StringComparer.OrdinalIgnoreCase);

            foreach (var ae in audioEntries)
            {
                var vfolder = GetAudioVirtualFolder(ae);
                if (string.IsNullOrEmpty(vfolder)) continue;

                var segs = vfolder.Split('/', StringSplitOptions.RemoveEmptyEntries);
                var running = string.Empty;
                for (int i = 0; i < segs.Length; i++)
                {
                    var parent = running;
                    running = i == 0 ? segs[i] : $"{running}/{segs[i]}";
                    audioCounts[running] = audioCounts.TryGetValue(running, out var c) ? c + 1 : 1;

                    if (!audioNodes.ContainsKey(running))
                    {
                        audioNodes[running] = new PakFolderNode
                        {
                            Id = $"audio-cat-{running.ToLowerInvariant().Replace('/', '-').Replace(' ', '-')}",
                            Name = segs[i],
                            Prefix = $"__AUDIO_PATH__:{running}",
                            IconKey = "file-audio",
                            IsExpanded = false
                        };
                        if (!audioChildren.TryGetValue(parent, out var sib))
                            audioChildren[parent] = sib = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                        sib[segs[i]] = running;
                    }
                }
            }

            foreach (var (folder, node) in audioNodes)
            {
                node.FileCount = audioCounts[folder];
                node.Name = $"{node.Name} ({node.FileCount:N0})";
            }

            void AttachAudio(string parentPath, PakFolderNode parentNode)
            {
                if (!audioChildren.TryGetValue(parentPath, out var kids)) return;
                var ordered = parentPath.Length == 0
                    ? kids.Values.OrderBy(f => f, StringComparer.OrdinalIgnoreCase)
                    : kids.Values.AsEnumerable();
                foreach (var f in ordered)
                {
                    var n = audioNodes[f];
                    parentNode.Children.Add(n);
                    AttachAudio(f, n);
                }
            }

            AttachAudio(string.Empty, audioCatRoot);
            root.Children.Add(audioCatRoot);
        }

        // path (lower-case, no trailing slash) -> node ; counts are accumulated for every ancestor folder
        var nodes = new Dictionary<string, PakFolderNode>(StringComparer.OrdinalIgnoreCase);
        var counts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var childNames = new Dictionary<string, SortedDictionary<string, string>>(StringComparer.OrdinalIgnoreCase);

        foreach (var e in entries)
        {
            var path = e.ArchivePath;
            var pos = 0;
            while (true)
            {
                var slash = path.IndexOf('/', pos);
                if (slash < 0) break;
                var folder = path[..slash];
                counts[folder] = counts.TryGetValue(folder, out var c) ? c + 1 : 1;
                if (!nodes.ContainsKey(folder))
                {
                    var parent = pos == 0 ? string.Empty : path[..(pos - 1)];
                    var segName = path[pos..slash];
                    nodes[folder] = new PakFolderNode
                    {
                        Id = folder.ToLowerInvariant(),
                        Prefix = folder + "/",
                        IsExpanded = false
                    };
                    nodes[folder].Name = segName;
                    if (!childNames.TryGetValue(parent, out var sib))
                        childNames[parent] = sib = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                    sib[segName] = folder;
                }
                pos = slash + 1;
            }
        }

        foreach (var (folder, node) in nodes)
        {
            node.FileCount = counts[folder];
            node.Name = $"{node.Name} ({node.FileCount:N0})";
        }

        void Attach(string parentPath, PakFolderNode parentNode)
        {
            if (!childNames.TryGetValue(parentPath, out var kids)) return;
            var ordered = parentPath.Length == 0
                ? kids.Values.OrderByDescending(f => nodes[f].FileCount)
                : kids.Values.AsEnumerable();
            foreach (var f in ordered)
            {
                var n = nodes[f];
                parentNode.Children.Add(n);
                Attach(f, n);
            }
        }

        Attach(string.Empty, root);
        return [root];
    }

    public static bool IsAudioBrowserEntry(PakFileEntry entry)
    {
        var p = entry.ArchivePath;
        return p.EndsWith(".wem", StringComparison.OrdinalIgnoreCase) ||
               p.EndsWith(".bnk", StringComparison.OrdinalIgnoreCase) ||
               p.EndsWith(".ogg", StringComparison.OrdinalIgnoreCase) ||
               p.EndsWith(".wav", StringComparison.OrdinalIgnoreCase) ||
               p.StartsWith("AUDIO/", StringComparison.OrdinalIgnoreCase) ||
               p.StartsWith("MUSIC/", StringComparison.OrdinalIgnoreCase);
    }

    public static string GetAudioVirtualFolder(PakFileEntry entry)
    {
        var alias = (entry.AudioAlias ?? string.Empty).Replace('\\', '/').Trim('/');
        if (!string.IsNullOrEmpty(alias))
        {
            var lastSlash = alias.LastIndexOf('/');
            if (lastSlash > 0)
                return alias[..lastSlash];

            var upperAlias = alias.ToUpperInvariant();
            if (upperAlias.StartsWith("VO_"))
                return "Voiceovers (Flat)";
            if (upperAlias.StartsWith("MUS_") || upperAlias.Contains("MUSIC"))
                return "Music (Flat)";
            if (upperAlias.StartsWith("UI_"))
                return "UI (Flat)";
            return "Named Aliases (Flat)";
        }

        var path = (entry.ArchivePath ?? string.Empty).ToUpperInvariant();
        if (path.EndsWith(".BNK"))
            return "SoundBanks (.BNK)";
        if (path.EndsWith(".XML") || path.Contains("AUDIOTABLE") || path.Contains("SOUNDBANK"))
            return "Audio Tables & Metadata (.XML)";
        return "Uncategorized WEMs";
    }

    public static string CategorizeAudioEntry(PakFileEntry entry)
    {
        var path = (entry.ArchivePath ?? string.Empty).ToUpperInvariant();
        var key = $"{path} {(entry.AudioAlias ?? string.Empty).ToUpperInvariant()}";

        if (path.EndsWith(".BNK"))
            return "SoundBanks (.BNK)";
        if (path.EndsWith(".XML") || path.Contains("AUDIOTABLE") || path.Contains("SOUNDBANK"))
            return "Audio Tables & Metadata";
        if (ContainsAny(key, "MUSIC", "MUS_", "SOUNDTRACK", "BYTEBEAT", "OST_", "EXPLORE_THEME", "COMBAT_THEME", "AMBIENT_MUS"))
            return "Music & Soundtracks";
        if (ContainsAny(key, "UI_", "MENU", "HUD_", "CLICK", "HOVER", "CONFIRM", "NOTIFY", "ALERT", "PING", "SCANNER", "VISOR"))
            return "UI & Menu";
        if (ContainsAny(key, "WEAPON", "LASER", "BOLTCASTER", "PLASMA", "EXPLOSION", "BLAST", "SHOT", "FIRE", "IMPACT", "SENTINEL", "COMBAT", "SHIELD", "GRENADE"))
            return "Weapons & Combat";
        if (ContainsAny(key, "SHIP", "STARSHIP", "FREIGHTER", "EXOCRAFT", "ENGINE", "THRUSTER", "WARP", "HYPERDRIVE", "LANDING", "TAKEOFF", "COCKPIT", "PULSE_DRIVE"))
            return "Ships & Vehicles";
        if (ContainsAny(key, "CREATURE", "FAUNA", "VOCAL", "VOICE", "DIALOG", "SPEECH", "NPC", "ATLAS", "TRAVELLER", "GEK", "VYKEEN", "KORVAX", "ROAR", "GROWL"))
            return "Creatures & Voices";
        if (ContainsAny(key, "AMB_", "AMBIENT", "WIND", "STORM", "RAIN", "WATER", "UNDERWATER", "CAVE", "FOOTSTEP", "FOLEY", "WEATHER", "THUNDER", "FLORA"))
            return "Environment & Weather";

        return "Other WEMs";
    }

    private static bool ContainsAny(string haystack, params string[] needles)
    {
        foreach (var n in needles)
        {
            if (haystack.Contains(n, StringComparison.Ordinal))
                return true;
        }
        return false;
    }

    private List<PakFolderNode> BuildFolderTreeFromEntriesTwoLevel(IReadOnlyList<PakFileEntry> entries)
    {
        if (entries.Count == 0)
            return BuildDefaultFolderTree();

        var root = new PakFolderNode
        {
            Id = "all",
            Name = $"PCBANKS ({entries.Count:N0} files)",
            Prefix = "",
            IconKey = "folder-archive",
            IsExpanded = true
        };

        int globalsCount = entries.Count(e => e.ArchivePath.EndsWith(".GLOBAL.MBIN", StringComparison.OrdinalIgnoreCase));
        if (globalsCount > 0)
        {
            root.Children.Add(new PakFolderNode
            {
                Id = "globals",
                Name = $"GLOBALS ({globalsCount:N0})",
                Prefix = "__GLOBALS__"
            });
        }

        var topGroups = new Dictionary<string, List<PakFileEntry>>(StringComparer.OrdinalIgnoreCase);
        foreach (var e in entries)
        {
            var slash = e.ArchivePath.IndexOf('/');
            if (slash <= 0) continue;
            var top = e.ArchivePath[..slash].ToUpperInvariant();
            if (!topGroups.TryGetValue(top, out var list))
            {
                list = [];
                topGroups[top] = list;
            }
            list.Add(e);
        }

        foreach (var (top, list) in topGroups.OrderByDescending(kv => kv.Value.Count))
        {
            var topNode = new PakFolderNode
            {
                Id = top.ToLowerInvariant(),
                Name = $"{top} ({list.Count:N0})",
                Prefix = $"{top}/"
            };

            var subGroups = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            foreach (var e in list)
            {
                var rest = e.ArchivePath[(top.Length + 1)..];
                var slash2 = rest.IndexOf('/');
                if (slash2 <= 0) continue;
                var sub = rest[..slash2].ToUpperInvariant();
                subGroups[sub] = subGroups.TryGetValue(sub, out var c) ? c + 1 : 1;
            }

            foreach (var (sub, cnt) in subGroups.OrderBy(kv => kv.Key))
            {
                topNode.Children.Add(new PakFolderNode
                {
                    Id = $"{top}_{sub}".ToLowerInvariant(),
                    Name = $"{sub} ({cnt:N0})",
                    Prefix = $"{top}/{sub}/"
                });
            }

            root.Children.Add(topNode);
        }

        return [root];
    }

    public bool IsIndexStale()
    {
        var pcbanksDir = Path.Combine(_settings.Current.NmsGameDir, "GAMEDATA", "PCBANKS");
        if (!Directory.Exists(pcbanksDir) || string.IsNullOrEmpty(_cli.RepoRoot))
            return false;

        var cachePath = Path.Combine(_cli.RepoRoot, "runtime", "cache", "pcbanks_index.json");
        if (!File.Exists(cachePath))
            return true;

        try
        {
            var livePaks = Directory.GetFiles(pcbanksDir, "*.pak");
            using var doc = JsonDocument.Parse(File.ReadAllText(cachePath));
            if (!doc.RootElement.TryGetProperty("paks", out var paksEl) || paksEl.ValueKind != JsonValueKind.Object)
                return true;

            int cachedCount = 0;
            foreach (var _ in paksEl.EnumerateObject()) cachedCount++;
            if (cachedCount != livePaks.Length)
                return true;

            foreach (var pak in livePaks)
            {
                var name = Path.GetFileName(pak);
                if (!paksEl.TryGetProperty(name, out var arr) || arr.ValueKind != JsonValueKind.Array || arr.GetArrayLength() < 1)
                    return true;
                if (arr[0].GetInt64() != new FileInfo(pak).Length)
                    return true;
            }
            return false;
        }
        catch
        {
            return true;
        }
    }

    public async Task<List<PakFileEntry>> LoadIndexAsync(CancellationToken ct = default)
    {
        var entries = new List<PakFileEntry>();
        var cachePath = string.IsNullOrEmpty(_cli.RepoRoot)
            ? string.Empty
            : Path.Combine(_cli.RepoRoot, "runtime", "cache", "pcbanks_index.json");

        if (!string.IsNullOrEmpty(cachePath) && File.Exists(cachePath))
        {
            try
            {
                using var doc = JsonDocument.Parse(await File.ReadAllTextAsync(cachePath, ct));
                var targetObj = doc.RootElement.TryGetProperty("index", out var indexEl) && indexEl.ValueKind == JsonValueKind.Object
                    ? indexEl
                    : doc.RootElement;
                if (targetObj.ValueKind == JsonValueKind.Object)
                {
                    Dictionary<string, string>? wemNames = null;
                    var wemNamesPath = Path.Combine(_cli.RepoRoot, "runtime", "cache", "wem_names.json");
                    if (File.Exists(wemNamesPath))
                    {
                        try
                        {
                            wemNames = JsonSerializer.Deserialize<Dictionary<string, string>>(await File.ReadAllTextAsync(wemNamesPath, ct));
                        }
                        catch { /* ignore */ }
                    }

                    foreach (var prop in targetObj.EnumerateObject())
                    {
                        var entry = CreateEntry(prop.Name, prop.Value.ToString());
                        if (wemNames is not null && entry.Kind == "wem")
                        {
                            var id = Path.GetFileNameWithoutExtension(entry.Name);
                            if (wemNames.TryGetValue(id, out var alias))
                                entry.AudioAlias = alias;
                        }
                        entries.Add(entry);
                    }
                    entries.Sort((a, b) => string.Compare(a.ArchivePath, b.ArchivePath, StringComparison.OrdinalIgnoreCase));
                }
            }
            catch { /* fallback below */ }
        }

        // Also scan real PCBANKS/*.pak in Standalone or SDK mode if index is empty
        var pcbanksDir = Path.Combine(_settings.Current.NmsGameDir, "GAMEDATA", "PCBANKS");
        if (entries.Count == 0 && Directory.Exists(pcbanksDir))
        {
            foreach (var pak in Directory.GetFiles(pcbanksDir, "*.pak").OrderBy(p => p).Take(120))
            {
                var name = Path.GetFileName(pak);
                entries.Add(new PakFileEntry
                {
                    Name = name,
                    ArchivePath = $"PCBANKS/{name}",
                    FolderPath = "PCBANKS",
                    PakArchiveName = name,
                    Kind = "hgpak",
                    Category = "PAK",
                    IconKey = "folder-archive"
                });
            }
        }

        if (entries.Count == 0)
        {
            entries.AddRange([
                CreateEntry("METADATA/REALITY/TABLES/NMS_REALITY_GCPRODUCTTABLE.MBIN", "NMSARC.MetadataEtc.pak"),
                CreateEntry("METADATA/REALITY/TABLES/NMS_REALITY_GCTECHNOLOGYTABLE.MBIN", "NMSARC.MetadataEtc.pak"),
                CreateEntry("GLOBALS/GCPLAYERGLOBALS.GLOBAL.MBIN", "NMSARC.Globals.pak"),
                CreateEntry("GLOBALS/GCSPACESHIPGLOBALS.GLOBAL.MBIN", "NMSARC.Globals.pak"),
                CreateEntry("MODELS/COMMON/ROBOTS/DROID_R2.GEOMETRY.MBIN.PC", "NMSARC.Entity.pak"),
                CreateEntry("MODELS/COMMON/ROBOTS/DROID_R2.SCENE.MBIN", "NMSARC.Entity.pak"),
                CreateEntry("TEXTURES/COMMON/ROBOTS/DROID_R2_DIFFUSE.DDS", "NMSARC.TexBase.pak"),
                CreateEntry("TEXTURES/COMMON/ROBOTS/DROID_R2_NORMAL.DDS", "NMSARC.TexBase.pak"),
                CreateEntry("UI/QUICKMENU.MBIN", "NMSARC.MetadataEtc.pak"),
                CreateEntry("UI/HUD/HUDHEALTHBAR.MBIN", "NMSARC.MetadataEtc.pak"),
                CreateEntry("UI/INVENTORY/INVENTORYPAGE.MBIN", "NMSARC.MetadataEtc.pak"),
                CreateEntry("AUDIO/WWISE/NMS_MUSIC_SPACE_01.WEM", "NMSARC.Audio.pak"),
                CreateEntry("AUDIO/WWISE/SFX_ORION_PULSE.WEM", "NMSARC.Audio.pak")
            ]);
        }

        return entries;
    }

    public async Task<CliExecutionResult> RefreshIndexAsync(Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        if (_cli.IsSdkAvailable)
        {
            var cachePath = Path.Combine(_cli.RepoRoot, "runtime", "cache", "pcbanks_index.json");
            if (File.Exists(cachePath))
            {
                try { File.Delete(cachePath); } catch { /* ignore */ }
            }
            return await _cli.RunOrionAsync(["pak", "search", "*", "--limit", "1"], onLog, ct);
        }

        var list = await LoadIndexAsync(ct);
        var msg = $"[Standalone] Indexed {list.Count} PCBANKS entries from {_settings.Current.NmsGameDir}.";
        onLog?.Invoke(LogSeverity.Success, msg);
        return new CliExecutionResult(0, msg, "", TimeSpan.Zero);
    }

    private static PakFileEntry CreateEntry(string archivePath, string pakName)
    {
        var norm = archivePath.Replace('\\', '/');
        var name = Path.GetFileName(norm);
        var folder = Path.GetDirectoryName(norm)?.Replace('\\', '/') ?? "";
        var lower = name.ToLowerInvariant();

        string cat = "MBIN", kind = "mbin", icon = "file-mbin";
        if (norm.StartsWith("UI/", StringComparison.OrdinalIgnoreCase) && lower.EndsWith(".mbin"))
        { cat = "UI"; kind = "ngui.mbin"; icon = "file-ngui"; }
        else if (lower.EndsWith(".dds"))
        { cat = "DDS"; kind = lower.Contains("normal") ? "dds (ati2)" : "dds (bc1)"; icon = "file-dds"; }
        else if (lower.EndsWith(".anim.mbin"))
        { cat = "3D"; kind = "anim"; icon = "file-anim"; }
        else if (lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.mbin") || lower.EndsWith(".scene.mbin"))
        { cat = "3D"; kind = lower.Contains("scene") ? "scene" : "geometry"; icon = "file-3d"; }
        else if (lower.EndsWith(".wem") || lower.EndsWith(".ogg"))
        { cat = "AUDIO"; kind = "wem"; icon = "file-audio"; }

        return new PakFileEntry
        {
            Name = name,
            ArchivePath = norm,
            FolderPath = folder,
            PakArchiveName = pakName,
            Kind = kind,
            Category = cat,
            IconKey = icon
        };
    }
}

public sealed class ModelConverterService
{
    private readonly OrionCliService _cli;

    public ModelConverterService(OrionCliService cli) => _cli = cli;

    public Task<CliExecutionResult> ConvertToNmsAsync(
        ModelConversionJob job,
        string outputDir,
        Action<LogSeverity, string>? onLog,
        CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable)
        {
            const string msg = "3D & Anim -> NMS Converter requires the Orion SDK toolchain. Link your SDK folder in Settings.";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return Task.FromResult(new CliExecutionResult(1, "", msg, TimeSpan.Zero));
        }

        var roleSlug = job.TargetRole switch
        {
            var r when r.Contains("Turret", StringComparison.OrdinalIgnoreCase) => "turret",
            var r when r.Contains("Droid", StringComparison.OrdinalIgnoreCase) => "droid",
            var r when r.Contains("Static", StringComparison.OrdinalIgnoreCase) => "static",
            _ => "prop"
        };

        var args = new List<string>
        {
            "convert", job.SourceModelPath,
            "--id", job.ModelId,
            "--out", outputDir,
            "--height", job.TargetHeightMeters.ToString(System.Globalization.CultureInfo.InvariantCulture),
            "--rotate-x", job.RotateXDeg.ToString(System.Globalization.CultureInfo.InvariantCulture),
            "--rotate-y", job.RotateYDeg.ToString(System.Globalization.CultureInfo.InvariantCulture),
            "--texture-size", job.TextureSize.ToString(System.Globalization.CultureInfo.InvariantCulture),
            "--animate", string.IsNullOrWhiteSpace(job.AnimationMode) ? "auto" : job.AnimationMode,
            "--collision", string.IsNullOrWhiteSpace(job.CollisionMode) ? "box" : job.CollisionMode.ToLowerInvariant(),
            "--role", roleSlug
        };

        if (!string.IsNullOrWhiteSpace(job.DisplayName))
        {
            args.Add("--display-name");
            args.Add(job.DisplayName);
        }
        if (!string.IsNullOrWhiteSpace(job.TexturesDirectory))
        {
            args.Add("--textures-dir");
            args.Add(job.TexturesDirectory);
        }
        if (!string.IsNullOrWhiteSpace(job.DiffuseTexturePath))
        {
            args.Add("--diffuse");
            args.Add(job.DiffuseTexturePath);
        }
        if (!string.IsNullOrWhiteSpace(job.NormalTexturePath))
        {
            args.Add("--normal");
            args.Add(job.NormalTexturePath);
        }
        if (!string.IsNullOrWhiteSpace(job.MasksTexturePath))
        {
            args.Add("--masks");
            args.Add(job.MasksTexturePath);
        }
        if (!string.IsNullOrWhiteSpace(job.BoneMapJson))
        {
            var bmPath = Path.Combine(Path.GetTempPath(), $"orion_bonemap_{Guid.NewGuid():N}.json");
            File.WriteAllText(bmPath, job.BoneMapJson);
            args.Add("--bone-map");
            args.Add(bmPath);
        }
        if (!string.IsNullOrWhiteSpace(job.AnimSpecsJson))
        {
            var asPath = Path.Combine(Path.GetTempPath(), $"orion_animspecs_{Guid.NewGuid():N}.json");
            File.WriteAllText(asPath, job.AnimSpecsJson);
            args.Add("--anim-specs");
            args.Add(asPath);
        }
        foreach (var animFile in job.AttachedAnimFiles)
        {
            if (!string.IsNullOrWhiteSpace(animFile) && File.Exists(animFile))
            {
                args.Add("--attach-anim");
                args.Add(animFile);
            }
        }
        if (job.MakeBuildable)
        {
            args.Add("--build-group");
            args.Add(string.IsNullOrWhiteSpace(job.BuildGroup) ? "PLANET_TECH" : job.BuildGroup);
            if (!string.IsNullOrWhiteSpace(job.BuildSubtitle))
            {
                args.Add("--build-subtitle");
                args.Add(job.BuildSubtitle);
            }
            args.Add("--build-cost-id");
            args.Add(string.IsNullOrWhiteSpace(job.BuildCostId) ? "FUEL1" : job.BuildCostId);
            args.Add("--build-cost-amount");
            args.Add(Math.Max(1, job.BuildCostAmount).ToString());
            if (!string.IsNullOrWhiteSpace(job.BuildRecipeJson))
            {
                args.Add("--build-recipe-json");
                args.Add(job.BuildRecipeJson);
            }
            if (!job.BuildableOnPlanet) args.Add("--no-build-planet");
            if (!job.BuildableOnBase) args.Add("--no-build-base");
            if (!job.BuildableOnFreighter) args.Add("--no-build-freighter");
            if (!job.CanPickUp) args.Add("--no-pickup");
        }
        if (!string.IsNullOrWhiteSpace(job.PreviewImagePath))
        {
            args.Add("--preview");
            args.Add(job.PreviewImagePath);
        }
        if (!job.MakeBuildable)
        {
            args.Add("--no-buildable");
        }

        return _cli.RunOrionAsync(args.ToArray(), onLog, ct);
    }

    public Task<CliExecutionResult> DecompileMbinAsync(string mbinPath, string? outMxml, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        var args = new List<string> { "mbin", "decompile", mbinPath };
        if (!string.IsNullOrWhiteSpace(outMxml)) { args.Add("--out"); args.Add(outMxml); }
        return _cli.RunOrionAsync(args.ToArray(), onLog, ct);
    }

    public Task<CliExecutionResult> CompileMxmlAsync(string mxmlPath, string? outMbin, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        var args = new List<string> { "mbin", "compile", mxmlPath };
        if (!string.IsNullOrWhiteSpace(outMbin)) { args.Add("--out"); args.Add(outMbin); }
        return _cli.RunOrionAsync(args.ToArray(), onLog, ct);
    }

    public Task<CliExecutionResult> RegenerateMbinsAsync(string targetPath, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
        => _cli.RunOrionAsync(["mbin", "regenerate", targetPath], onLog, ct);

    public Task<CliExecutionResult> CreateMbinFromTemplateAsync(string templateName, string outMbinPath, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
        => _cli.RunOrionAsync(["mbin", "create", "--template", templateName, "--out", outMbinPath], onLog, ct);

    public Task<CliExecutionResult> ConvertTextureToDdsAsync(string imagePath, string outDdsPath, string kind, int size, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
        => _cli.RunOrionAsync(["mbin", "convert-tex", imagePath, "--out", outDdsPath, "--kind", kind, "--size", size.ToString()], onLog, ct);

    public Task<CliExecutionResult> InspectNmsSceneAsync(string scenePath, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
        => _cli.RunOrionAsync(["scene-inspect", scenePath], onLog, ct);

    public Task<CliExecutionResult> InspectNmsSceneAsync(string scenePath, IEnumerable<string> extraArgs, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        var args = new List<string> { "scene-inspect", scenePath };
        args.AddRange(extraArgs);
        return _cli.RunOrionAsync(args.ToArray(), onLog, ct);
    }

    public Task<CliExecutionResult> InspectSourceModelAsync(string modelPath, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
        => _cli.RunOrionAsync(["inspect-model", modelPath], onLog, ct);

    public Task<CliExecutionResult> EditNmsSceneAsync(string scenePath, IEnumerable<string> editArgs, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        var args = new List<string> { "scene-edit", scenePath };
        args.AddRange(editArgs);
        return _cli.RunOrionAsync(args.ToArray(), onLog, ct);
    }

    public Task<CliExecutionResult> CompileShaderAsync(string glslPath, string spvPath, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable)
        {
            const string msg = "SPIR-V Shader compilation requires glslang in the Orion SDK. Link your SDK folder in Settings.";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return Task.FromResult(new CliExecutionResult(1, "", msg, TimeSpan.Zero));
        }
        return _cli.RunOrionAsync(["compile-shader", glslPath, spvPath], onLog, ct);
    }
}

public sealed class RuntimeIpcService
{
    private readonly OrionCliService _cli;
    private readonly StudioSettingsService _settings;

    public RuntimeIpcService(OrionCliService cli, StudioSettingsService settings)
    {
        _cli = cli;
        _settings = settings;
    }

    public async Task<LiveTelemetrySnapshot> ReadLiveSnapshotAsync(CancellationToken ct = default)
    {
        var candidates = new List<string>();
        if (!string.IsNullOrEmpty(_cli.RepoRoot))
            candidates.Add(Path.Combine(_cli.RepoRoot, "runtime", "telemetry", "live_inspector.json"));
        var nmsDir = _settings.Current.NmsGameDir;
        if (!string.IsNullOrWhiteSpace(nmsDir))
        {
            candidates.Add(Path.Combine(nmsDir, "Binaries", "telemetry", "live_inspector.json"));
            candidates.Add(Path.Combine(nmsDir, "Binaries", "OrionData", "telemetry", "live_inspector.json"));
            candidates.Add(Path.Combine(nmsDir, "Binaries", "OrionRuntime", "live_inspector.json"));
        }

        var snapPath = candidates
            .Where(File.Exists)
            .OrderByDescending(File.GetLastWriteTimeUtc)
            .FirstOrDefault();
        if (snapPath is null)
            return new LiveTelemetrySnapshot { Connected = false };

        // Reject stale telemetry files older than 6 seconds so closed sessions never appear "LIVE"
        if ((DateTime.UtcNow - File.GetLastWriteTimeUtc(snapPath)) > TimeSpan.FromSeconds(6))
            return new LiveTelemetrySnapshot { Connected = false };

        try
        {
            using var fs = new FileStream(snapPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            using var doc = await JsonDocument.ParseAsync(fs, cancellationToken: ct);
            var root = doc.RootElement;
            return new LiveTelemetrySnapshot
            {
                Connected = true,
                SchedulerFrameMs = root.TryGetProperty("lastFrameMs", out var f) ? f.GetDouble() : 0.0,
                SandboxRamMb = root.TryGetProperty("allocatedMb", out var m) ? m.GetDouble() : 0.0,
                OverlayFps = root.TryGetProperty("fps", out var fps) ? fps.GetDouble() : 0.0,
                CompatibilityStatus = root.TryGetProperty("compatibility", out var c) && c.TryGetProperty("status", out var s)
                    ? s.GetString() ?? "VERIFIED"
                    : "VERIFIED"
            };
        }
        catch
        {
            return new LiveTelemetrySnapshot { Connected = false };
        }
    }

    public async Task<CliExecutionResult> SendCommandAsync(string cmd, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        if (_cli.IsSdkAvailable)
            return await _cli.RunOrionAsync(["inspect", "--cmd", cmd], onLog, ct);

        var ipcDir = Path.Combine(_settings.Current.NmsGameDir, "Binaries", "OrionRuntime");
        if (!Directory.Exists(ipcDir))
        {
            var msg = $"OrionRuntime not detected at {ipcDir}.";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return new CliExecutionResult(1, "", msg, TimeSpan.Zero);
        }

        var cmdFile = Path.Combine(ipcDir, "ipc_cmd.txt");
        await File.WriteAllTextAsync(cmdFile, cmd + Environment.NewLine, ct);
        onLog?.Invoke(LogSeverity.Success, $"[Standalone IPC] Queued '{cmd}' to {cmdFile}.");
        return new CliExecutionResult(0, cmd, "", TimeSpan.Zero);
    }
}

public sealed class ReflectAutopilotService
{
    private readonly OrionCliService _cli;
    private readonly StudioSettingsService _settings;

    public ReflectAutopilotService(OrionCliService cli, StudioSettingsService settings)
    {
        _cli = cli;
        _settings = settings;
    }

    public ReflectStatusInfo CheckStatus()
    {
        if (!string.IsNullOrEmpty(_cli.RepoRoot))
        {
            var fp = Path.Combine(_cli.RepoRoot, "runtime", "cache", "last_nms_fingerprint.json");
            if (File.Exists(fp))
                return new ReflectStatusInfo { State = ReflectCompatibilityState.Verified, Confidence = 98 };
        }

        var nmsExe = Path.Combine(_settings.Current.NmsGameDir, "Binaries", "NMS.exe");
        return File.Exists(nmsExe)
            ? new ReflectStatusInfo { State = ReflectCompatibilityState.Verified, Confidence = 95 }
            : new ReflectStatusInfo { State = ReflectCompatibilityState.Cautious, Confidence = 80 };
    }

    public Task<CliExecutionResult> RunAutoSyncAsync(bool force, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable)
        {
            const string msg = "OrionAutoSync requires the Orion SDK. Link your SDK folder in Settings.";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return Task.FromResult(new CliExecutionResult(1, "", msg, TimeSpan.Zero));
        }
        return _cli.RunOrionAsync(force ? ["sync", "--force"] : ["sync"], onLog, ct);
    }
}

public sealed class SaveGuardService
{
    private static readonly JsonSerializerOptions JsonPretty = new() { WriteIndented = true };
    private readonly OrionCliService _cli;

    public SaveGuardService(OrionCliService cli) => _cli = cli;

    public string GetSaveDirectory()
        => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "HelloGames", "NMS");

    public string GetBackupRoot()
    {
        if (_cli.IsSdkAvailable && !string.IsNullOrEmpty(_cli.RepoRoot))
        {
            var sdkBackups = Path.Combine(_cli.RepoRoot, "runtime", "save_backups");
            if (Directory.Exists(sdkBackups))
                return sdkBackups;
        }
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio", "save_backups");
    }

    public Task<List<SaveBackupRecord>> ListBackupsAsync(CancellationToken ct = default)
    {
        var root = GetBackupRoot();
        var records = new List<SaveBackupRecord>();
        if (!Directory.Exists(root))
            return Task.FromResult(records);

        foreach (var zipPath in Directory.GetFiles(root, "*.zip").OrderByDescending(File.GetCreationTimeUtc))
        {
            var fi = new FileInfo(zipPath);
            records.Add(new SaveBackupRecord
            {
                BackupId = Path.GetFileNameWithoutExtension(zipPath),
                Path = zipPath,
                TotalBytes = fi.Length
            });
        }
        return Task.FromResult(records);
    }

    public Task<CliExecutionResult> CreateBackupAsync(string tag, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        var saveDir = GetSaveDirectory();
        if (!Directory.Exists(saveDir))
        {
            var msg = $"NMS save directory not found: {saveDir}";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return Task.FromResult(new CliExecutionResult(1, "", msg, TimeSpan.Zero));
        }

        var root = GetBackupRoot();
        Directory.CreateDirectory(root);
        var safeTag = string.IsNullOrWhiteSpace(tag) ? "manual" : tag.Trim();
        var backupId = $"{DateTime.UtcNow:yyyyMMdd_HHmmss}_{safeTag}";
        var zipPath = Path.Combine(root, $"{backupId}.zip");
        if (File.Exists(zipPath)) File.Delete(zipPath);

        ZipFile.CreateFromDirectory(saveDir, zipPath, CompressionLevel.Optimal, includeBaseDirectory: false);
        var okMsg = $"SaveGuard snapshot created: {backupId}.zip";
        onLog?.Invoke(LogSeverity.Success, okMsg);
        return Task.FromResult(new CliExecutionResult(0, okMsg, "", TimeSpan.Zero));
    }

    public async Task<CliExecutionResult> RestoreBackupAsync(string backupId, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        var root = GetBackupRoot();
        var zipPath = Path.Combine(root, $"{backupId}.zip");
        if (!File.Exists(zipPath))
        {
            var msg = $"Backup not found: {zipPath}";
            onLog?.Invoke(LogSeverity.Error, msg);
            return new CliExecutionResult(1, "", msg, TimeSpan.Zero);
        }

        var saveDir = GetSaveDirectory();
        if (Directory.Exists(saveDir))
            await CreateBackupAsync("pre_restore_safety", onLog, ct);

        Directory.CreateDirectory(saveDir);
        ZipFile.ExtractToDirectory(zipPath, saveDir, overwriteFiles: true);
        var okMsg = $"Restored SaveGuard snapshot: {backupId}";
        onLog?.Invoke(LogSeverity.Success, okMsg);
        return new CliExecutionResult(0, okMsg, "", TimeSpan.Zero);
    }
}

public sealed class PluginManagerService
{
    private readonly OrionCliService _cli;
    private readonly string _statePath;

    public PluginManagerService(OrionCliService cli)
    {
        _cli = cli;
        var appData = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio");
        Directory.CreateDirectory(appData);
        _statePath = Path.Combine(appData, "plugins_state.json");
    }

    public List<PluginEntry> GetPlugins()
    {
        var repo = _cli.RepoRoot;
        var sdk = _cli.SdkRoot;
        var hasRepo = !string.IsNullOrEmpty(repo) && Directory.Exists(repo);
        var hasSdk = _cli.IsSdkAvailable;

        var communityRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio", "plugins");
        Directory.CreateDirectory(communityRoot);

        var list = new List<PluginEntry>
        {
            // === ESSENTIAL PLUGINS (Built-in Core) ===
            new()
            {
                Id = "orioncore", Name = "OrionCore Runtime (winmm.dll + Luau VM)",
                Description = "Native C++17 runtime with embedded Luau VM, frame scheduler, and sandboxed mod execution.",
                Version = hasRepo && File.Exists(Path.Combine(repo, "runtime", "OrionCore.dll")) ? "5.0.0" : "—",
                Author = "Orion Core", CapabilityBadge = "Runtime", Category = PluginCategory.Essential,
                IsInstalled = hasRepo && File.Exists(Path.Combine(repo, "runtime", "OrionCore.dll")),
                InstallFolder = hasRepo ? Path.Combine(repo, "runtime") : ""
            },
            new()
            {
                Id = "luauc", Name = "Orion Luau Compiler (orion_luauc.exe)",
                Description = "Ahead-of-time Luau bytecode compiler and .orionmod packager from the Orion SDK.",
                Version = hasSdk && File.Exists(Path.Combine(sdk, "compiler", "orion_luauc.exe")) ? "5.0.0" : "—",
                Author = "Orion Core", CapabilityBadge = "Compiler", Category = PluginCategory.Essential,
                IsInstalled = hasSdk && File.Exists(Path.Combine(sdk, "compiler", "orion_luauc.exe")),
                InstallFolder = hasSdk ? Path.Combine(sdk, "compiler") : ""
            },
            new()
            {
                Id = "mcp", Name = "Orion SDK MCP Server (stdio)",
                Description = "Model Context Protocol server exposing Orion SDK tools and @orion/v1 docs to AI clients.",
                Version = hasSdk && File.Exists(Path.Combine(sdk, "mcp", "orion_mcp_server.py")) ? "5.0.0" : "—",
                Author = "Orion Core", CapabilityBadge = "AI / MCP", Category = PluginCategory.Essential,
                IsInstalled = hasSdk && File.Exists(Path.Combine(sdk, "mcp", "orion_mcp_server.py")),
                InstallFolder = hasSdk ? Path.Combine(sdk, "mcp") : ""
            },
            new()
            {
                Id = "reflect", Name = "OrionReflect Autopilot",
                Description = "Offline PE/AOB analyzer and offset sync tool for No Man's Sky updates.",
                Version = hasRepo && Directory.Exists(Path.Combine(repo, "toolchain", "reflect")) ? "2.0.4" : "—",
                Author = "Orion Core", CapabilityBadge = "Offsets", Category = PluginCategory.Essential,
                IsInstalled = hasRepo && Directory.Exists(Path.Combine(repo, "toolchain", "reflect")),
                InstallFolder = hasRepo ? Path.Combine(repo, "toolchain", "reflect") : ""
            },
            new()
            {
                Id = "model3d", Name = "Orion 3D, Animation & PBR Pipeline",
                Description = "Converts 3D models (GLB/FBX/OBJ) and textures to NMS .SCENE, .GEOMETRY, .ANIM.MBIN, and .DDS.",
                Version = hasRepo && Directory.Exists(Path.Combine(repo, "toolchain", "platform")) ? "1.9.0" : "—",
                Author = "Orion Core", CapabilityBadge = "3D / Anim", Category = PluginCategory.Essential,
                IsInstalled = hasRepo && Directory.Exists(Path.Combine(repo, "toolchain", "platform")),
                InstallFolder = hasRepo ? Path.Combine(repo, "toolchain", "platform") : ""
            },
            new()
            {
                Id = "shaders", Name = "Vulkan Shader Lab (glslang + SPIR-V)",
                Description = "Compiles GLSL #version 450 shaders to Vulkan SPIR-V for custom post-processing overrides.",
                Version = hasRepo && File.Exists(Path.Combine(repo, "toolchain", "shaders", "glslang.exe")) ? "1.4.1" : "—",
                Author = "Khronos Group (integrated via Orion)", CapabilityBadge = "Shaders", Category = PluginCategory.Essential,
                IsInstalled = hasRepo && File.Exists(Path.Combine(repo, "toolchain", "shaders", "glslang.exe")),
                InstallFolder = hasRepo ? Path.Combine(repo, "toolchain", "shaders") : ""
            },
            new()
            {
                Id = "saveguard", Name = "SaveGuard Backup",
                Description = "Creates automatic snapshots of your No Man's Sky save folder with safe restore backups.",
                Version = "1.2.0",
                Author = "Orion Core", CapabilityBadge = "Safety", Category = PluginCategory.Essential,
                IsInstalled = true,
                InstallFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio", "save_backups")
            },

            // === COMMUNITY PLUGINS (Modular External Integrations) ===
            new()
            {
                Id = "nmsdk-blender", Name = "NMSDK (Blender Add-on Bridge)",
                Description = "Open models directly in Blender with NMSDK export/import integration via guided GitHub installer.",
                Version = Directory.Exists(Path.Combine(communityRoot, "nmsdk-blender")) ? "Installed" : "GitHub",
                Author = "monkeyman192 / Community",
                RepoUrl = "https://github.com/monkeyman192/NMSDK",
                CapabilityBadge = "3D Bridge",
                Category = PluginCategory.Community,
                IsInstalled = Directory.Exists(Path.Combine(communityRoot, "nmsdk-blender")),
                IsEnabled = false,
                InstallFolder = Path.Combine(communityRoot, "nmsdk-blender")
            },
            new()
            {
                Id = "amumss-lua", Name = "AMUMSS (Lua ModScript Backend)",
                Description = "Switches primary mod build/pack pipeline to AMUMSS Lua ModScripts without modifying AMUMSS core.",
                Version = Directory.Exists(Path.Combine(communityRoot, "amumss-lua")) ? "Installed" : "GitHub",
                Author = "Wbertro / AMUMSS Community",
                RepoUrl = "https://github.com/HolterPhylo/AMUMSS",
                CapabilityBadge = "Mod Backend",
                Category = PluginCategory.Community,
                SwitchesModBackend = true,
                IsInstalled = Directory.Exists(Path.Combine(communityRoot, "amumss-lua")),
                IsEnabled = false,
                InstallFolder = Path.Combine(communityRoot, "amumss-lua")
            },
            new()
            {
                Id = "nms-py", Name = "NMS.py (Python Modding Backend)",
                Description = "Switches primary mod runtime/build pipeline to NMS.py Python mods with isolated plugin host adapter.",
                Version = Directory.Exists(Path.Combine(communityRoot, "nms-py")) ? "Installed" : "GitHub",
                Author = "monkeyman192 / NMS.py Community",
                RepoUrl = "https://github.com/monkeyman192/NMS.py",
                CapabilityBadge = "Mod Backend",
                Category = PluginCategory.Community,
                SwitchesModBackend = true,
                IsInstalled = Directory.Exists(Path.Combine(communityRoot, "nms-py")),
                IsEnabled = false,
                InstallFolder = Path.Combine(communityRoot, "nms-py")
            },
            new()
            {
                Id = "wav2wem", Name = "wav2wem (Wwise WEM Audio Encoder)",
                Description = "Encodes WAV/PCM audio to Wwise Vorbis .WEM format for custom No Man's Sky music and sound effects.",
                Version = (hasRepo && File.Exists(Path.Combine(repo, "toolchain", "audio", "wav2wem.exe"))) ||
                          File.Exists(Path.Combine(communityRoot, "wav2wem", "wav2wem.exe")) ? "v0.1" : "GitHub",
                Author = "pas2k / Community",
                RepoUrl = "https://github.com/pas2k/wav2wem",
                CapabilityBadge = "Audio Tool",
                Category = PluginCategory.Community,
                IsInstalled = (hasRepo && File.Exists(Path.Combine(repo, "toolchain", "audio", "wav2wem.exe"))) ||
                              File.Exists(Path.Combine(communityRoot, "wav2wem", "wav2wem.exe")),
                IsEnabled = true,
                InstallFolder = Path.Combine(communityRoot, "wav2wem")
            }
        };

        // Discover declarative community plugins (orion_plugin.json)
        var dynSvc = new OrionStudio.Core.Plugins.DynamicCommunityPluginService(communityRoot);
        foreach (var dyn in dynSvc.DiscoverPlugins())
        {
            list.Add(new PluginEntry
            {
                Id = dyn.Id,
                Name = dyn.Name,
                Description = dyn.Description,
                Version = dyn.Version,
                Author = dyn.Author,
                RepoUrl = dyn.RepoUrl,
                CapabilityBadge = string.IsNullOrWhiteSpace(dyn.CapabilityBadge) ? "Community Extension" : dyn.CapabilityBadge,
                Category = PluginCategory.Community,
                SwitchesModBackend = dyn.SwitchesModBackend,
                IsInstalled = true,
                IsEnabled = false,
                InstallFolder = dyn.InstallDirectory
            });
        }

        // Discover external ./Plugins/*.dll extensions via StudioPluginHostService
        var pluginHost = new OrionStudio.Core.Plugins.StudioPluginHostService();
        foreach (var ext in pluginHost.DiscoverAndLoad())
        {
            list.Add(new PluginEntry
            {
                Id = $"ext_{ext.Id}",
                Name = ext.Name,
                Description = $"{ext.Description} [{ext.StatusMessage}]",
                Version = ext.Version,
                Author = ext.Author,
                CapabilityBadge = "DLL Plugin",
                Category = PluginCategory.Community,
                IsInstalled = ext.IsLoaded,
                IsEnabled = ext.IsLoaded,
                InstallFolder = pluginHost.PluginsDirectory
            });
        }

        if (File.Exists(_statePath))
        {
            try
            {
                var raw = File.ReadAllText(_statePath);
                if (raw.TrimStart().StartsWith("{"))
                {
                    using var doc = JsonDocument.Parse(raw);
                    foreach (var p in list)
                    {
                        if (doc.RootElement.TryGetProperty(p.Id, out var el))
                        {
                            if (el.ValueKind is JsonValueKind.True or JsonValueKind.False)
                                p.IsInstalled = el.GetBoolean();
                            else if (el.ValueKind == JsonValueKind.Object)
                            {
                                if (el.TryGetProperty("installed", out var ins)) p.IsInstalled = ins.GetBoolean();
                                if (el.TryGetProperty("enabled", out var en)) p.IsEnabled = en.GetBoolean();
                            }
                        }
                    }
                }
            }
            catch { /* ignore malformed state */ }
        }

        return list;
    }

    public void SavePluginState(IEnumerable<PluginEntry> plugins)
    {
        var map = plugins.ToDictionary(
            p => p.Id,
            p => new { installed = p.IsInstalled, enabled = p.IsEnabled });
        File.WriteAllText(_statePath, JsonSerializer.Serialize(map, new JsonSerializerOptions { WriteIndented = true }));
    }
}
