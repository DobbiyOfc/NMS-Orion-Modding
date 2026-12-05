using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public sealed class AssetCuratedOrganizerService
{
    private static readonly string[] ModAssetDirs =
    [
        "assets", "GLOBALS", "AUDIO", "MODELS", "TEXTURES", "UI", "METADATA", "SHADERS"
    ];

    public IReadOnlyList<AssetBrowserNavNode> BuildSidebarTree(
        OrionProject? activeProject,
        IReadOnlyList<PakFileEntry> pakEntries,
        IReadOnlyList<PakFolderNode> pakFolderTree,
        out int replacedCount)
    {
        var roots = new List<AssetBrowserNavNode>();

        // 1. WORKSPACE SECTION (All Mod Assets: New + Replaced)
        roots.Add(new AssetBrowserNavNode
        {
            Id = "hdr_workspace",
            Name = "WORKSPACE",
            IsHeader = true,
            ScopeKind = AssetBrowserScopeKind.Header
        });

        var recipes = new ReplaceRecipeService().LoadRecipes(activeProject?.RootDirectory);
        var modAssetFiles = ScanAllModAssets(activeProject);
        replacedCount = recipes.Count;

        var modAssetsRoot = new AssetBrowserNavNode
        {
            Id = "ws_mod_assets",
            Name = "Mod Assets",
            IconGlyph = "✨",
            AccentHex = "#38BDF8",
            ScopeKind = AssetBrowserScopeKind.ProjectRoot,
            ScopePath = "all",
            BadgeText = (modAssetFiles.Count + recipes.Count) > 0 ? $"{Math.Max(modAssetFiles.Count, recipes.Count)}" : string.Empty,
            IsExpanded = true
        };
        modAssetsRoot.Children.Add(MakeCurated("ws_mod_tex", "Textures", "🖼", "#7DD3FC", AssetBrowserScopeKind.ProjectRoot, "textures"));
        modAssetsRoot.Children.Add(MakeCurated("ws_mod_3d", "3D & Models", "🧊", "#7DD3FC", AssetBrowserScopeKind.ProjectRoot, "3d"));
        modAssetsRoot.Children.Add(MakeCurated("ws_mod_audio", "Audio", "🔊", "#7DD3FC", AssetBrowserScopeKind.ProjectRoot, "audio"));
        modAssetsRoot.Children.Add(MakeCurated("ws_mod_gui", "GUIs & HUD", "🖥", "#7DD3FC", AssetBrowserScopeKind.ProjectRoot, "gui"));
        modAssetsRoot.Children.Add(MakeCurated("ws_mod_data", "Data & GLOBALS", "📄", "#7DD3FC", AssetBrowserScopeKind.ProjectRoot, "data"));
        roots.Add(modAssetsRoot);

        roots.Add(new AssetBrowserNavNode
        {
            Id = "ws_replaced",
            Name = "Replaced Only",
            IconGlyph = "🔄",
            AccentHex = "#4ADE80",
            ScopeKind = AssetBrowserScopeKind.ReplacedAssets,
            ScopePath = "all",
            BadgeText = replacedCount > 0 ? replacedCount.ToString() : string.Empty
        });

        // 2. NO MAN'S SKY SECTION
        roots.Add(new AssetBrowserNavNode
        {
            Id = "hdr_nms",
            Name = "NO MAN'S SKY",
            IsHeader = true,
            ScopeKind = AssetBrowserScopeKind.Header
        });

        // 2a. PCBANKS (raw tree)
        var pcbanksNode = new AssetBrowserNavNode
        {
            Id = "nms_pcbanks",
            Name = "PCBANKS",
            IconGlyph = "🗄",
            AccentHex = "#93C5FD",
            ScopeKind = AssetBrowserScopeKind.NmsPcBanksRoot,
            ScopePath = string.Empty,
            BadgeText = pakEntries.Count > 0 ? $"{pakEntries.Count:N0}" : string.Empty
        };
        foreach (var pf in pakFolderTree)
            pcbanksNode.Children.Add(ConvertPakNode(pf));
        roots.Add(pcbanksNode);

        // 2b. Audios (curated)
        var audioNode = new AssetBrowserNavNode
        {
            Id = "nms_audios",
            Name = "Audios",
            IconGlyph = "🔊",
            AccentHex = "#F472B6",
            ScopeKind = AssetBrowserScopeKind.NmsAudios,
            ScopePath = "all"
        };
        audioNode.Children.Add(MakeCurated("aud_music", "Music & Biomes", "🎵", "#F472B6", AssetBrowserScopeKind.NmsAudios, "music"));
        audioNode.Children.Add(MakeCurated("aud_space", "Space & Stations", "🌌", "#F472B6", AssetBrowserScopeKind.NmsAudios, "space"));
        audioNode.Children.Add(MakeCurated("aud_combat", "Combat & Weapons", "⚔", "#F472B6", AssetBrowserScopeKind.NmsAudios, "combat"));
        audioNode.Children.Add(MakeCurated("aud_ui", "UI & Menu Stingers", "🔔", "#F472B6", AssetBrowserScopeKind.NmsAudios, "ui"));
        audioNode.Children.Add(MakeCurated("aud_ships", "Ships & Engines", "🚀", "#F472B6", AssetBrowserScopeKind.NmsAudios, "ships"));
        audioNode.Children.Add(MakeCurated("aud_exocraft", "Exocraft", "🛞", "#F472B6", AssetBrowserScopeKind.NmsAudios, "exocraft"));
        audioNode.Children.Add(MakeCurated("aud_ambient", "Creatures & Ambient", "🌿", "#F472B6", AssetBrowserScopeKind.NmsAudios, "ambient"));
        roots.Add(audioNode);

        // 2c. 3D Objects (curated)
        var objNode = new AssetBrowserNavNode
        {
            Id = "nms_3d",
            Name = "3D Objects",
            IconGlyph = "🧊",
            AccentHex = "#38BDF8",
            ScopeKind = AssetBrowserScopeKind.Nms3DObjects,
            ScopePath = "all",
            IsExpanded = true
        };

        var shipsNode = MakeCurated("3d_ships", "Ships", "🚀", "#38BDF8", AssetBrowserScopeKind.Nms3DObjects, "ships");
        shipsNode.Children.Add(MakeCurated("3d_ships_fighters", "Fighter Class", "✈", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/fighters"));
        shipsNode.Children.Add(MakeCurated("3d_ships_haulers", "Hauler Class", "🛸", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/haulers"));
        shipsNode.Children.Add(MakeCurated("3d_ships_explorers", "Explorer Class", "🛰", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/explorers"));
        shipsNode.Children.Add(MakeCurated("3d_ships_shuttles", "Shuttle Class", "🚐", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/shuttles"));
        shipsNode.Children.Add(MakeCurated("3d_ships_solar", "Solar Class", "☀", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/solar"));
        shipsNode.Children.Add(MakeCurated("3d_ships_exotics", "Exotic / Royal Class", "✨", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/exotics"));
        shipsNode.Children.Add(MakeCurated("3d_ships_living", "Living Ship Class", "🧬", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/living"));
        shipsNode.Children.Add(MakeCurated("3d_ships_sentinel", "Sentinel Interceptor", "🛡", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/sentinel"));
        shipsNode.Children.Add(MakeCurated("3d_ships_freighters", "Freighters & Frigates", "🚢", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/freighters"));
        shipsNode.Children.Add(MakeCurated("3d_ships_cockpits", "Cockpits & Interiors", "🕹", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "ships/cockpits"));
        objNode.Children.Add(shipsNode);

        var weaponsNode = MakeCurated("3d_weapons", "Weapons & Multi-Tools", "🔫", "#38BDF8", AssetBrowserScopeKind.Nms3DObjects, "weapons");
        weaponsNode.Children.Add(MakeCurated("3d_wep_rifles", "Rifles & Pistols", "🎯", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "weapons/rifles"));
        weaponsNode.Children.Add(MakeCurated("3d_wep_royal", "Experimentals & Royals", "💎", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "weapons/royal"));
        weaponsNode.Children.Add(MakeCurated("3d_wep_staffs", "Staffs & Atlantid", "🪄", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "weapons/staffs"));
        weaponsNode.Children.Add(MakeCurated("3d_wep_alien", "Alien Multi-Tools", "👾", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "weapons/alien"));
        objNode.Children.Add(weaponsNode);

        var skinsNode = MakeCurated("3d_skins", "Skins & Suits", "🧥", "#38BDF8", AssetBrowserScopeKind.Nms3DObjects, "skins");
        skinsNode.Children.Add(MakeCurated("3d_skin_armor", "Exosuit Armor", "🦾", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "skins/armor"));
        skinsNode.Children.Add(MakeCurated("3d_skin_helmets", "Helmets & Visors", "🪖", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "skins/helmets"));
        skinsNode.Children.Add(MakeCurated("3d_skin_packs", "Backpacks & Jetpacks", "🎒", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "skins/backpacks"));
        skinsNode.Children.Add(MakeCurated("3d_skin_capes", "Capes & Cloaks", "🧣", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "skins/capes"));
        objNode.Children.Add(skinsNode);

        var charsNode = MakeCurated("3d_chars", "Characters & Companions", "🤖", "#38BDF8", AssetBrowserScopeKind.Nms3DObjects, "characters");
        charsNode.Children.Add(MakeCurated("3d_char_races", "Travelers & Races", "👽", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "characters/races"));
        charsNode.Children.Add(MakeCurated("3d_char_droids", "Droids & Sentinels", "🛸", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "characters/droids"));
        charsNode.Children.Add(MakeCurated("3d_char_pets", "Companions & Creatures", "🐾", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "characters/creatures"));
        objNode.Children.Add(charsNode);

        var exocraftNode = MakeCurated("3d_exocraft", "Exocrafts", "🚜", "#38BDF8", AssetBrowserScopeKind.Nms3DObjects, "props/exocraft");
        objNode.Children.Add(exocraftNode);

        var propsNode = MakeCurated("3d_props", "Base & Props", "🏗", "#38BDF8", AssetBrowserScopeKind.Nms3DObjects, "props");
        propsNode.Children.Add(MakeCurated("3d_prop_base", "Base Building", "🏠", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "props/base"));
        propsNode.Children.Add(MakeCurated("3d_prop_tech", "Tech & Modules", "⚙", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "props/tech"));
        propsNode.Children.Add(MakeCurated("3d_prop_flora", "Flora & Minerals", "🌿", "#7DD3FC", AssetBrowserScopeKind.Nms3DObjects, "props/flora"));
        objNode.Children.Add(propsNode);

        roots.Add(objNode);

        // 2c-2. Entities (curated .entity.mbin & gameplay entities)
        var entNode = new AssetBrowserNavNode
        {
            Id = "nms_entities",
            Name = "Entities",
            IconGlyph = "🧬",
            AccentHex = "#34D399",
            ScopeKind = AssetBrowserScopeKind.NmsEntities,
            ScopePath = "all"
        };
        entNode.Children.Add(MakeCurated("ent_ships", "Ships & Freighters", "🚀", "#34D399", AssetBrowserScopeKind.NmsEntities, "ships"));
        entNode.Children.Add(MakeCurated("ent_creatures", "Creatures & Fauna", "🐾", "#34D399", AssetBrowserScopeKind.NmsEntities, "creatures"));
        entNode.Children.Add(MakeCurated("ent_npcs", "NPCs & Races", "👽", "#34D399", AssetBrowserScopeKind.NmsEntities, "npcs"));
        entNode.Children.Add(MakeCurated("ent_sentinels", "Sentinels & Droids", "🤖", "#34D399", AssetBrowserScopeKind.NmsEntities, "sentinels"));
        entNode.Children.Add(MakeCurated("ent_world", "Base, Tech & World", "🏗", "#34D399", AssetBrowserScopeKind.NmsEntities, "world"));
        roots.Add(entNode);

        // 2d. GUIs (curated by context)
        var guiNode = new AssetBrowserNavNode
        {
            Id = "nms_guis",
            Name = "GUIs",
            IconGlyph = "🖥",
            AccentHex = "#A78BFA",
            ScopeKind = AssetBrowserScopeKind.NmsGuis,
            ScopePath = "all"
        };
        guiNode.Children.Add(MakeCurated("gui_hud", "HUD & Visor", "🎯", "#A78BFA", AssetBrowserScopeKind.NmsGuis, "hud"));
        guiNode.Children.Add(MakeCurated("gui_inv", "Inventory & Slots", "🎒", "#A78BFA", AssetBrowserScopeKind.NmsGuis, "inventory"));
        guiNode.Children.Add(MakeCurated("gui_menus", "Menus & Popups", "📋", "#A78BFA", AssetBrowserScopeKind.NmsGuis, "menus"));
        guiNode.Children.Add(MakeCurated("gui_cockpit", "Starship Cockpit", "🕹", "#A78BFA", AssetBrowserScopeKind.NmsGuis, "cockpit"));
        guiNode.Children.Add(MakeCurated("gui_galaxy", "Galaxy Map & Discoveries", "🗺", "#A78BFA", AssetBrowserScopeKind.NmsGuis, "galaxy"));
        guiNode.Children.Add(MakeCurated("gui_icons", "Icons & Badges", "🏷", "#A78BFA", AssetBrowserScopeKind.NmsGuis, "icons"));
        roots.Add(guiNode);

        return roots;
    }

    public IReadOnlyList<AssetBrowserItem> BuildItems(
        AssetBrowserScopeKind scopeKind,
        string scopePath,
        OrionProject? activeProject,
        IReadOnlyList<PakFileEntry> allPakEntries,
        AssetBrowserGroupingMode groupingMode,
        string searchQuery,
        AssetBrowserFilterType filterType,
        AssetBrowserSortMode sortMode,
        AssetBrowserItem? drillDownObject = null,
        int maxItems = 1500,
        bool mainModelsOnly = false)
    {
        var replacedPaths = BuildReplacedLookup(activeProject);
        IEnumerable<AssetBrowserItem> items;

        if (scopeKind == AssetBrowserScopeKind.ObjectDrillDown && drillDownObject is not null)
        {
            items = drillDownObject.ConnectedFiles.Select(e => FromPakEntry(e, "Object Asset", replacedPaths));
        }
        else if (scopeKind == AssetBrowserScopeKind.ProjectRoot || scopeKind == AssetBrowserScopeKind.ProjectFolder || scopeKind == AssetBrowserScopeKind.ReplacedAssets)
        {
            var recipes = new ReplaceRecipeService().LoadRecipes(activeProject?.RootDirectory);
            var recipeFiles = new HashSet<string>(
                recipes.SelectMany(r => r.GeneratedFiles)
                       .Select(f => Path.GetFullPath(Path.Combine(activeProject!.RootDirectory, f))),
                StringComparer.OrdinalIgnoreCase);

            var recipeItems = recipes.Select(r => new AssetBrowserItem
            {
                Id = "recipe:" + r.Id,
                Name = string.IsNullOrWhiteSpace(r.DisplayName) ? Path.GetFileName(r.TargetVPath) : r.DisplayName,
                SubPath = r.Hardpoints.Count > 0
                    ? $"Replaces {r.TargetVPath} • {r.Hardpoints.Count} sockets"
                    : $"Replaces {r.TargetVPath}",
                GroupFolder = "Replaced Assets",
                ContextLabel = r.CategoryTag,
                TypeLabel = r.CategoryTag == "SHIP" || r.CategoryTag == "WEAPON" || r.CategoryTag == "3D" ? "3D Replace" : $"{r.CategoryTag} Replace",
                StatusLabel = r.IsEnabled ? "Replaced" : "Disabled",
                Extension = Path.GetExtension(r.SourceFilePath),
                IsReplaced = true,
                IsLocalProjectFile = File.Exists(r.SourceFilePath),
                LocalFilePath = r.SourceFilePath,
                ReplaceRecipeId = r.Id,
                IsRecipeEnabled = r.IsEnabled,
                PreviewKey = File.Exists(r.SourceFilePath) ? r.SourceFilePath : r.TargetVPath,
                PreviewKind = InferPreviewKind(string.IsNullOrWhiteSpace(r.SourceFilePath) ? r.TargetVPath : r.SourceFilePath)
            });

            IEnumerable<AssetBrowserItem> allWorkspace;
            if (scopeKind == AssetBrowserScopeKind.ReplacedAssets)
            {
                var looseReplaced = ScanProjectReplacedFiles(activeProject)
                    .Where(f => !recipeFiles.Contains(Path.GetFullPath(f)) && !f.EndsWith(".disabled", StringComparison.OrdinalIgnoreCase))
                    .Select(f => FromLocalFile(f, activeProject!.RootDirectory, isReplaced: true));
                allWorkspace = recipeItems.Concat(looseReplaced);
            }
            else
            {
                var allLocal = ScanAllModAssets(activeProject)
                    .Where(f => !recipeFiles.Contains(Path.GetFullPath(f)) && !f.EndsWith(".disabled", StringComparison.OrdinalIgnoreCase))
                    .Select(f =>
                    {
                        var rel = Path.GetRelativePath(activeProject!.RootDirectory, f).Replace('\\', '/');
                        var isRep = rel.StartsWith("GLOBALS/", StringComparison.OrdinalIgnoreCase) ||
                                    rel.StartsWith("assets/pcbanks/", StringComparison.OrdinalIgnoreCase) ||
                                    replacedPaths.Contains(rel.ToLowerInvariant());
                        return FromLocalFile(f, activeProject.RootDirectory, isReplaced: isRep);
                    });
                allWorkspace = recipeItems.Concat(allLocal);
            }

            items = scopePath switch
            {
                "textures" => allWorkspace.Where(i => i.PreviewKind == FastPreviewKind.Dds),
                "3d" => allWorkspace.Where(i => i.PreviewKind is FastPreviewKind.Model3D or FastPreviewKind.Object3D),
                "audio" => allWorkspace.Where(i => i.PreviewKind == FastPreviewKind.Audio),
                "gui" => allWorkspace.Where(i => i.PreviewKind == FastPreviewKind.Gui),
                "data" => allWorkspace.Where(i => i.PreviewKind == FastPreviewKind.Data),
                _ => allWorkspace
            };
        }
        else
        {
            var scopedEntries = FilterByNmsScope(allPakEntries, scopeKind, scopePath);
            if (groupingMode == AssetBrowserGroupingMode.Objects)
                items = GroupIntoObjects(scopedEntries, scopeKind, scopePath, replacedPaths);
            else
                items = scopedEntries.Select(e => FromPakEntry(e, ResolveContextLabel(e.ArchivePath), replacedPaths));
        }

        // Apply Search
        var q = (searchQuery ?? string.Empty).Trim();
        if (!string.IsNullOrEmpty(q))
        {
            items = items.Where(i =>
                i.Name.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                i.SubPath.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                i.ContextLabel.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                i.TypeLabel.Contains(q, StringComparison.OrdinalIgnoreCase));
        }

        // Apply Filter
        items = filterType switch
        {
            AssetBrowserFilterType.Textures => items.Where(i => i.PreviewKind == FastPreviewKind.Dds),
            AssetBrowserFilterType.Models3D => items.Where(i => i.PreviewKind is FastPreviewKind.Model3D or FastPreviewKind.Object3D),
            AssetBrowserFilterType.Audio => items.Where(i => i.PreviewKind == FastPreviewKind.Audio),
            AssetBrowserFilterType.Gui => items.Where(i => i.PreviewKind == FastPreviewKind.Gui),
            AssetBrowserFilterType.Data => items.Where(i => i.PreviewKind == FastPreviewKind.Data),
            AssetBrowserFilterType.ReplacedOnly => items.Where(i => i.IsReplaced),
            _ => items
        };

        // Apply Main-Only filter if enabled
        if (mainModelsOnly)
        {
            items = items.Where(i =>
                i.GroupFolder.Contains('★') ||
                (i.SubPath.Contains("_proc", StringComparison.OrdinalIgnoreCase) &&
                 i.PreviewKind is FastPreviewKind.Object3D or FastPreviewKind.Model3D));
        }

        // Apply Sort
        items = sortMode switch
        {
            AssetBrowserSortMode.NameDesc => items.OrderByDescending(i => i.Name, StringComparer.OrdinalIgnoreCase),
            AssetBrowserSortMode.Type => items.OrderBy(i => i.TypeLabel, StringComparer.OrdinalIgnoreCase).ThenBy(i => i.Name, StringComparer.OrdinalIgnoreCase),
            AssetBrowserSortMode.Status => items.OrderByDescending(i => i.IsReplaced).ThenBy(i => i.Name, StringComparer.OrdinalIgnoreCase),
            AssetBrowserSortMode.FileCount => items.OrderByDescending(i => i.FileCount).ThenBy(i => i.Name, StringComparer.OrdinalIgnoreCase),
            _ => items.OrderBy(i => i.GroupFolder.Contains('★') ? 0 : 1)
                      .ThenBy(i => i.GroupFolder, StringComparer.OrdinalIgnoreCase)
                      .ThenByDescending(i => i.IsObjectGroup)
                      .ThenBy(i => i.Name, StringComparer.OrdinalIgnoreCase)
        };

        return items.Take(maxItems).ToList();
    }

    private static IEnumerable<PakFileEntry> FilterByNmsScope(
        IReadOnlyList<PakFileEntry> all,
        AssetBrowserScopeKind scopeKind,
        string scopePath)
    {
        return scopeKind switch
        {
            AssetBrowserScopeKind.NmsPcBanksRoot => all,
            AssetBrowserScopeKind.NmsPcBanksFolder => string.IsNullOrEmpty(scopePath)
                ? all
                : all.Where(e => e.ArchivePath.StartsWith(scopePath.TrimEnd('/') + "/", StringComparison.OrdinalIgnoreCase)),
            AssetBrowserScopeKind.NmsAudios => all.Where(e => MatchesAudioSubScope(e.ArchivePath, scopePath)),
            AssetBrowserScopeKind.Nms3DObjects => all.Where(e => Matches3DSubScope(e.ArchivePath, scopePath)),
            AssetBrowserScopeKind.NmsEntities => all.Where(e => MatchesEntitySubScope(e.ArchivePath, scopePath)),
            AssetBrowserScopeKind.NmsGuis => all.Where(e => MatchesGuiSubScope(e.ArchivePath, scopePath)),
            _ => Enumerable.Empty<PakFileEntry>()
        };
    }

    private static bool Has(string s, string needle) => s.Contains(needle, StringComparison.OrdinalIgnoreCase);
    private static bool Starts(string s, string prefix) => s.StartsWith(prefix, StringComparison.OrdinalIgnoreCase);
    private static bool Ends(string s, string suffix) => s.EndsWith(suffix, StringComparison.OrdinalIgnoreCase);

    public static bool MatchesAudioSubScope(string archivePath, string subScope)
    {
        if (!Ends(archivePath, ".wem") && !Ends(archivePath, ".ogg") && !Ends(archivePath, ".wav") && !Starts(archivePath, "audio/"))
            return false;

        return subScope switch
        {
            "music" => Has(archivePath, "music") || Has(archivePath, "soundtrack") || Has(archivePath, "biome") || Has(archivePath, "planet"),
            "space" => Has(archivePath, "space") || Has(archivePath, "station") || Has(archivePath, "anomaly") || Has(archivePath, "freighter") || Has(archivePath, "warp"),
            "combat" => Has(archivePath, "combat") || Has(archivePath, "weapon") || Has(archivePath, "sentinel") || Has(archivePath, "laser") || Has(archivePath, "explosion"),
            "ui" => Has(archivePath, "ui_") || Has(archivePath, "/ui/") || Has(archivePath, "menu") || Has(archivePath, "hud") || Has(archivePath, "stinger") || Has(archivePath, "notification"),
            "ships" => Has(archivePath, "ship") || Has(archivePath, "engine") || Has(archivePath, "thruster") || Has(archivePath, "cockpit"),
            "exocraft" => Has(archivePath, "exocraft") || Has(archivePath, "vehicle") || Has(archivePath, "buggy") || Has(archivePath, "mech") || Has(archivePath, "nautilon"),
            "ambient" => Has(archivePath, "ambient") || Has(archivePath, "creature") || Has(archivePath, "weather") || Has(archivePath, "storm") || Has(archivePath, "wind"),
            _ => true
        };
    }

    public static bool Matches3DSubScope(string archivePath, string subScope)
    {
        var is3dOrTexture = Starts(archivePath, "models/") || Has(archivePath, ".scene.mbin") || Has(archivePath, ".geometry.mbin") ||
                            Has(archivePath, ".material.mbin") || Has(archivePath, ".descriptor.mbin");
        if (!is3dOrTexture && !(Starts(archivePath, "textures/common/spacecraft") || Starts(archivePath, "textures/common/weapons") || Starts(archivePath, "textures/common/player")))
            return false;

        return subScope switch
        {
            "ships" => (Has(archivePath, "spacecraft") || Has(archivePath, "ships/") || Has(archivePath, "fighter") || Has(archivePath, "hauler") || Has(archivePath, "dropship") || Has(archivePath, "shuttle") || Has(archivePath, "scientific") || Has(archivePath, "sailship") || Has(archivePath, "royal") || Has(archivePath, "bioship") || Has(archivePath, "sentinelship") || Has(archivePath, "freighter"))
                       && !Has(archivePath, "multitool") && !Has(archivePath, "weapon"),
            "ships/fighters" => Has(archivePath, "fighter") && !Has(archivePath, "multitool"),
            "ships/haulers" => Has(archivePath, "dropship") || Has(archivePath, "hauler"),
            "ships/explorers" => Has(archivePath, "scientific") || Has(archivePath, "explorer"),
            "ships/shuttles" => Has(archivePath, "shuttle"),
            "ships/solar" => Has(archivePath, "sailship") || (Has(archivePath, "solar") && (Has(archivePath, "ship") || Has(archivePath, "spacecraft"))),
            "ships/exotics" => (Has(archivePath, "royal") || Has(archivePath, "exotic")) && !Has(archivePath, "multitool") && !Has(archivePath, "weapon"),
            "ships/living" => Has(archivePath, "bioship") || Has(archivePath, "living"),
            "ships/sentinel" => (Has(archivePath, "sentinel") || Has(archivePath, "interceptor")) && (Has(archivePath, "ship") || Has(archivePath, "spacecraft")),
            "ships/freighters" => Has(archivePath, "freighter") || Has(archivePath, "frigate") || Has(archivePath, "capitalship"),
            "ships/cockpits" => Has(archivePath, "cockpit") && (Has(archivePath, "spacecraft") || Has(archivePath, "ship")),
            "weapons" => Has(archivePath, "weapon") || Has(archivePath, "multitool") || Has(archivePath, "staff") || Has(archivePath, "rifle") || Has(archivePath, "pistol"),
            "weapons/rifles" => (Has(archivePath, "weapon") || Has(archivePath, "multitool")) && (Has(archivePath, "rifle") || Has(archivePath, "pistol") || Has(archivePath, "gun")),
            "weapons/royal" => (Has(archivePath, "weapon") || Has(archivePath, "multitool")) && (Has(archivePath, "royal") || Has(archivePath, "experimental")),
            "weapons/staffs" => Has(archivePath, "staff") || Has(archivePath, "atlantid"),
            "weapons/alien" => (Has(archivePath, "weapon") || Has(archivePath, "multitool")) && Has(archivePath, "alien"),
            "skins" => Has(archivePath, "player/suit") || Has(archivePath, "exosuit") || Has(archivePath, "helmet") || Has(archivePath, "backpack") || Has(archivePath, "cape") || Has(archivePath, "armour") || Has(archivePath, "character/player"),
            "skins/armor" => Has(archivePath, "armour") || Has(archivePath, "exosuit") || Has(archivePath, "torso") || Has(archivePath, "glove"),
            "skins/helmets" => Has(archivePath, "helmet") || Has(archivePath, "visor") || Has(archivePath, "head"),
            "skins/backpacks" => Has(archivePath, "backpack") || Has(archivePath, "jetpack"),
            "skins/capes" => Has(archivePath, "cape") || Has(archivePath, "cloak"),
            "characters" => Has(archivePath, "characters/") || Has(archivePath, "npc") || Has(archivePath, "gek") || Has(archivePath, "vykeen") || Has(archivePath, "korvax") || Has(archivePath, "autophage") || Has(archivePath, "creature") || Has(archivePath, "pet") || Has(archivePath, "droid"),
            "characters/races" => Has(archivePath, "gek") || Has(archivePath, "vykeen") || Has(archivePath, "korvax") || Has(archivePath, "autophage") || Has(archivePath, "traveller"),
            "characters/droids" => Has(archivePath, "droid") || (Has(archivePath, "sentinel") && !Has(archivePath, "ship")),
            "characters/creatures" => Has(archivePath, "creature") || Has(archivePath, "pet") || Has(archivePath, "fiend") || Has(archivePath, "fauna"),
            "props" => Has(archivePath, "planets/biomes/common/buildings") || Has(archivePath, "basebuilding") || Has(archivePath, "props/") || Has(archivePath, "flora") || Has(archivePath, "rock") || Has(archivePath, "crystal") || Has(archivePath, "vehicle"),
            "props/base" => Has(archivePath, "basebuilding") || Has(archivePath, "buildings/parts"),
            "props/tech" => Has(archivePath, "tech") || Has(archivePath, "station") || Has(archivePath, "terminal") || Has(archivePath, "portal"),
            "props/flora" => Has(archivePath, "flora") || Has(archivePath, "tree") || Has(archivePath, "plant") || Has(archivePath, "crystal") || Has(archivePath, "rock"),
            "props/exocraft" => Has(archivePath, "vehicle") || Has(archivePath, "exocraft") || Has(archivePath, "buggy") || Has(archivePath, "mech") || Has(archivePath, "sub"),
            _ => true
        };
    }

    public static bool MatchesEntitySubScope(string archivePath, string subScope)
    {
        if (!Ends(archivePath, ".entity.mbin") && !Has(archivePath, "/entities/"))
            return false;

        return subScope switch
        {
            "ships" => Has(archivePath, "spacecraft") || Has(archivePath, "ship") || Has(archivePath, "freighter") || Has(archivePath, "frigate") || Has(archivePath, "vehicle") || Has(archivePath, "exocraft"),
            "creatures" => Has(archivePath, "creature") || Has(archivePath, "pet") || Has(archivePath, "fauna") || Has(archivePath, "fiend"),
            "npcs" => Has(archivePath, "npc") || Has(archivePath, "gek") || Has(archivePath, "vykeen") || Has(archivePath, "korvax") || Has(archivePath, "autophage") || Has(archivePath, "traveller") || Has(archivePath, "player"),
            "sentinels" => Has(archivePath, "sentinel") || Has(archivePath, "droid") || Has(archivePath, "quad") || Has(archivePath, "mech"),
            "world" => Has(archivePath, "base") || Has(archivePath, "building") || Has(archivePath, "tech") || Has(archivePath, "terminal") || Has(archivePath, "portal") || Has(archivePath, "flora") || Has(archivePath, "crystal") || Has(archivePath, "planet"),
            _ => true
        };
    }

    public static bool MatchesGuiSubScope(string archivePath, string subScope)
    {
        if (!Starts(archivePath, "ui/") && !Starts(archivePath, "textures/ui/"))
            return false;

        return subScope switch
        {
            "hud" => Has(archivePath, "hud") || Has(archivePath, "visor") || Has(archivePath, "reticle") || Has(archivePath, "scanner") || Has(archivePath, "compass"),
            "inventory" => Has(archivePath, "inventory") || Has(archivePath, "slot") || Has(archivePath, "cargo") || Has(archivePath, "tech"),
            "menus" => Has(archivePath, "menu") || Has(archivePath, "frontend") || Has(archivePath, "popup") || Has(archivePath, "options") || Has(archivePath, "pause"),
            "cockpit" => Has(archivePath, "cockpit") || Has(archivePath, "radar") || Has(archivePath, "shiphud"),
            "galaxy" => Has(archivePath, "galaxy") || Has(archivePath, "discovery") || Has(archivePath, "teleport") || Has(archivePath, "nexus"),
            "icons" => Has(archivePath, "icons/") || Has(archivePath, "badge") || Has(archivePath, "product") || Has(archivePath, "substance"),
            _ => true
        };
    }

    private IEnumerable<AssetBrowserItem> GroupIntoObjects(
        IEnumerable<PakFileEntry> entries,
        AssetBrowserScopeKind scopeKind,
        string scopePath,
        HashSet<string> replacedPaths)
    {
        var groups = new Dictionary<string, List<PakFileEntry>>(StringComparer.OrdinalIgnoreCase);
        foreach (var entry in entries)
        {
            var key = ExtractObjectStem(entry.ArchivePath);
            if (!groups.TryGetValue(key, out var list))
            {
                list = new List<PakFileEntry>();
                groups[key] = list;
            }
            list.Add(entry);
        }

        foreach (var kv in groups)
        {
            var files = kv.Value;
            var has3DOrScene = files.Any(f =>
                f.ArchivePath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase) ||
                f.ArchivePath.EndsWith(".geometry.mbin.pc", StringComparison.OrdinalIgnoreCase) ||
                f.ArchivePath.EndsWith(".geometry.mbin", StringComparison.OrdinalIgnoreCase));

            if (files.Count >= 2)
            {
                var primary = files.FirstOrDefault(f => f.ArchivePath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase))
                    ?? files.FirstOrDefault(f => f.ArchivePath.EndsWith(".geometry.mbin.pc", StringComparison.OrdinalIgnoreCase))
                    ?? files.FirstOrDefault(f => f.ArchivePath.EndsWith(".geometry.mbin", StringComparison.OrdinalIgnoreCase))
                    ?? files.FirstOrDefault(f => f.ArchivePath.EndsWith(".dds", StringComparison.OrdinalIgnoreCase))
                    ?? files[0];

                var isReplaced = files.Any(f => replacedPaths.Contains(f.ArchivePath.ToLowerInvariant()));
                var objName = Path.GetFileName(kv.Key);
                if (string.IsNullOrWhiteSpace(objName)) objName = primary.Name;

                yield return new AssetBrowserItem
                {
                    Id = "obj:" + kv.Key,
                    Name = FormatPrettyObjectName(objName),
                    SubPath = kv.Key,
                    GroupFolder = ResolveSemanticGroupFolder(primary.ArchivePath),
                    ContextLabel = ResolveContextLabel(primary.ArchivePath),
                    TypeLabel = has3DOrScene ? "3D Object" : "Asset Bundle",
                    StatusLabel = isReplaced ? "Replaced" : $"{files.Count} files",
                    Extension = Path.GetExtension(primary.Name),
                    IsObjectGroup = true,
                    IsReplaced = isReplaced,
                    PrimaryPakEntry = primary,
                    ConnectedFiles = files,
                    PreviewKey = primary.ArchivePath,
                    PreviewKind = has3DOrScene ? FastPreviewKind.Object3D : InferPreviewKind(primary.ArchivePath)
                };
            }
            else
            {
                yield return FromPakEntry(files[0], ResolveContextLabel(files[0].ArchivePath), replacedPaths);
            }
        }
    }

    public static string ExtractObjectStem(string archivePath)
    {
        var norm = archivePath.Replace('\\', '/').ToLowerInvariant();
        var dir = Path.GetDirectoryName(norm)?.Replace('\\', '/') ?? string.Empty;
        var file = Path.GetFileName(norm);

        string[] compoundExts =
        [
            ".geometry.mbin.pc", ".geometry.data.mbin.pc", ".scene.mbin", ".material.mbin",
            ".descriptor.mbin", ".entity.mbin", ".anim.mbin", ".mbin.pc", ".mbin", ".exml", ".dds", ".wem"
        ];
        foreach (var ext in compoundExts)
        {
            if (file.EndsWith(ext, StringComparison.Ordinal))
            {
                file = file[..^ext.Length];
                break;
            }
        }

        string[] textureSuffixes = ["_diff", "_norm", "_mask", "_emi", "_sub", "_rough", "_metal", "_ao"];
        foreach (var sfx in textureSuffixes)
        {
            if (file.EndsWith(sfx, StringComparison.Ordinal) && file.Length > sfx.Length + 2)
            {
                file = file[..^sfx.Length];
                break;
            }
        }

        return string.IsNullOrEmpty(dir) ? file : $"{dir}/{file}";
    }

    private static IEnumerable<AssetBrowserItem> BuildProjectItems(
        OrionProject? project,
        string folderPath,
        HashSet<string> replacedPaths)
    {
        if (project is null || string.IsNullOrWhiteSpace(project.RootDirectory) || !Directory.Exists(project.RootDirectory))
            yield break;

        var targetDir = string.IsNullOrWhiteSpace(folderPath) || !Directory.Exists(folderPath)
            ? project.RootDirectory
            : folderPath;

        foreach (var file in Directory.EnumerateFiles(targetDir, "*.*", SearchOption.AllDirectories)
                     .Where(f => !f.Contains("\\build\\", StringComparison.OrdinalIgnoreCase) &&
                                 !f.Contains("\\dist\\", StringComparison.OrdinalIgnoreCase) &&
                                 !f.Contains("\\.git\\", StringComparison.OrdinalIgnoreCase))
                     .Take(500))
        {
            var rel = Path.GetRelativePath(project.RootDirectory, file).Replace('\\', '/');
            var isReplaced = ModAssetDirs.Any(d => rel.StartsWith(d + "/", StringComparison.OrdinalIgnoreCase)) ||
                             replacedPaths.Contains(rel.ToLowerInvariant());
            yield return FromLocalFile(file, project.RootDirectory, isReplaced);
        }
    }

    private static List<string> ScanAllModAssets(OrionProject? project)
    {
        var list = new List<string>();
        if (project is null || !Directory.Exists(project.RootDirectory)) return list;

        HashSet<string> assetExts = new(StringComparer.OrdinalIgnoreCase)
        {
            ".dds", ".png", ".jpg", ".jpeg", ".bmp",
            ".wem", ".ogg", ".wav", ".mp3", ".flac",
            ".glb", ".gltf", ".fbx", ".obj", ".stl",
            ".mbin", ".pc", ".exml", ".mxml", ".glsl", ".spv"
        };

        foreach (var file in Directory.EnumerateFiles(project.RootDirectory, "*.*", SearchOption.AllDirectories))
        {
            var rel = Path.GetRelativePath(project.RootDirectory, file).Replace('\\', '/');
            if (rel.StartsWith("build/", StringComparison.OrdinalIgnoreCase) ||
                rel.StartsWith("dist/", StringComparison.OrdinalIgnoreCase) ||
                rel.StartsWith(".git/", StringComparison.OrdinalIgnoreCase) ||
                rel.StartsWith("tools/", StringComparison.OrdinalIgnoreCase) ||
                rel.StartsWith("obj/", StringComparison.OrdinalIgnoreCase) ||
                rel.StartsWith("bin/", StringComparison.OrdinalIgnoreCase))
                continue;

            var ext = Path.GetExtension(file);
            if (assetExts.Contains(ext) || file.EndsWith(".mbin_delta.json", StringComparison.OrdinalIgnoreCase))
                list.Add(file);

            if (list.Count >= 800) break;
        }
        return list;
    }

    private static List<string> ScanProjectReplacedFiles(OrionProject? project)
    {
        var list = new List<string>();
        if (project is null || !Directory.Exists(project.RootDirectory)) return list;

        foreach (var dirName in ModAssetDirs)
        {
            var full = Path.Combine(project.RootDirectory, dirName);
            if (!Directory.Exists(full)) continue;
            list.AddRange(Directory.EnumerateFiles(full, "*.*", SearchOption.AllDirectories).Take(400));
        }
        return list;
    }

    private static HashSet<string> BuildReplacedLookup(OrionProject? project)
    {
        var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (project is null || !Directory.Exists(project.RootDirectory)) return set;

        var assetsRoot = Path.Combine(project.RootDirectory, "assets");
        if (Directory.Exists(assetsRoot))
        {
            foreach (var f in Directory.EnumerateFiles(assetsRoot, "*.*", SearchOption.AllDirectories).Take(500))
                set.Add(Path.GetRelativePath(assetsRoot, f).Replace('\\', '/').ToLowerInvariant());
        }
        return set;
    }

    private static AssetBrowserItem FromLocalFile(string fullPath, string projectRoot, bool isReplaced)
    {
        var rel = Path.GetRelativePath(projectRoot, fullPath).Replace('\\', '/');
        var ext = Path.GetExtension(fullPath).ToLowerInvariant();
        return new AssetBrowserItem
        {
            Id = "local:" + rel,
            Name = Path.GetFileName(fullPath),
            SubPath = rel,
            GroupFolder = ResolveGroupFolder(rel),
            ContextLabel = Path.GetDirectoryName(rel)?.Replace('\\', '/') ?? "Project",
            TypeLabel = ext.TrimStart('.').ToUpperInvariant(),
            StatusLabel = isReplaced ? "Replaced" : "New",
            Extension = ext,
            IsReplaced = isReplaced,
            IsLocalProjectFile = true,
            LocalFilePath = fullPath,
            PreviewKey = fullPath,
            PreviewKind = InferPreviewKind(fullPath)
        };
    }

    private static AssetBrowserItem FromPakEntry(PakFileEntry entry, string contextLabel, HashSet<string> replacedPaths)
    {
        var isReplaced = replacedPaths.Contains(entry.ArchivePath.ToLowerInvariant());
        return new AssetBrowserItem
        {
            Id = "pak:" + entry.ArchivePath,
            Name = entry.Name,
            SubPath = entry.ArchivePath,
            GroupFolder = ResolveSemanticGroupFolder(entry.ArchivePath),
            ContextLabel = contextLabel,
            TypeLabel = string.IsNullOrWhiteSpace(entry.Kind) ? entry.Category : entry.Kind.ToUpperInvariant(),
            StatusLabel = isReplaced ? "Replaced" : "Vanilla",
            Extension = Path.GetExtension(entry.Name).ToLowerInvariant(),
            IsReplaced = isReplaced,
            PrimaryPakEntry = entry,
            ConnectedFiles = [entry],
            PreviewKey = entry.ArchivePath,
            PreviewKind = InferPreviewKind(entry.ArchivePath)
        };
    }

    public static string ResolveGroupFolder(string archivePath)
    {
        var dir = Path.GetDirectoryName(archivePath.Replace('\\', '/'))?.Replace('\\', '/') ?? string.Empty;
        if (string.IsNullOrWhiteSpace(dir)) return "General";
        var parts = dir.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length <= 2)
            return string.Join(" / ", parts.Select(ToTitleCase));
        return $"{ToTitleCase(parts[^2])} / {ToTitleCase(parts[^1])}";
    }

    private static string ToTitleCase(string s)
    {
        if (string.IsNullOrWhiteSpace(s)) return s;
        return char.ToUpperInvariant(s[0]) + s[1..].ToLowerInvariant();
    }

    public static string FormatPrettyObjectName(string rawName)
    {
        if (string.IsNullOrWhiteSpace(rawName)) return "Object";
        var tokens = rawName.Replace('-', '_').Split('_', StringSplitOptions.RemoveEmptyEntries);
        if (tokens.Length == 0) return rawName;

        for (int i = 0; i < tokens.Length; i++)
        {
            var t = tokens[i];
            if (t.Equals("mt", StringComparison.OrdinalIgnoreCase) || t.Equals("multitool", StringComparison.OrdinalIgnoreCase))
                tokens[i] = "Multi-Tool";
            else if (t.Equals("npc", StringComparison.OrdinalIgnoreCase) || t.Equals("ui", StringComparison.OrdinalIgnoreCase) ||
                     t.Equals("hud", StringComparison.OrdinalIgnoreCase) || t.Equals("vfx", StringComparison.OrdinalIgnoreCase) ||
                     t.Equals("hq", StringComparison.OrdinalIgnoreCase) || t.Equals("lod", StringComparison.OrdinalIgnoreCase))
                tokens[i] = t.ToUpperInvariant();
            else if (t.Length == 1 && char.IsLetter(t[0]))
                tokens[i] = t.ToUpperInvariant();
            else
                tokens[i] = ToTitleCase(t);
        }
        return string.Join(" ", tokens);
    }

    public static string ResolveSemanticGroupFolder(string archivePath)
    {
        var file = Path.GetFileName(archivePath);
        var isMainScene = Ends(archivePath, ".scene.mbin") &&
                          (Has(file, "_proc") ||
                           Has(file, "multitool.") ||
                           Has(file, "royalmultitool") ||
                           Has(file, "atlasstaff") ||
                           Has(file, "staff.") ||
                           Has(file, "sentinelship") ||
                           Has(file, "bioship") ||
                           Has(file, "royalship") ||
                           Has(file, "freighter") ||
                           Has(file, "frigate"));

        if (Has(archivePath, "spacecraft") || Has(archivePath, "ships/") || Has(archivePath, "freighter") || Has(archivePath, "frigate"))
        {
            var shipClass = "Ships";
            if (Has(archivePath, "cockpit")) shipClass = "Cockpits";
            else if (Has(archivePath, "fighter")) shipClass = "Fighters";
            else if (Has(archivePath, "dropship") || Has(archivePath, "hauler")) shipClass = "Haulers";
            else if (Has(archivePath, "scientific") || Has(archivePath, "explorer")) shipClass = "Explorers";
            else if (Has(archivePath, "shuttle")) shipClass = "Shuttles";
            else if (Has(archivePath, "sailship") || (Has(archivePath, "solar") && Has(archivePath, "ship"))) shipClass = "Solar Ships";
            else if (Has(archivePath, "bioship") || Has(archivePath, "living")) shipClass = "Living Ships";
            else if (Has(archivePath, "royal") || Has(archivePath, "exotic")) shipClass = "Exotics";
            else if (Has(archivePath, "sentinel") || Has(archivePath, "interceptor")) shipClass = "Sentinel Interceptors";
            else if (Has(archivePath, "freighter") || Has(archivePath, "frigate") || Has(archivePath, "capitalship")) shipClass = "Freighters & Frigates";

            if (Ends(archivePath, ".entity.mbin")) return $"Entities • {shipClass}";
            if (isMainScene) return $"{shipClass} — ★ Main Ships";
            if (Has(archivePath, "cockpit")) return $"{shipClass} — Cockpits";
            if (Has(archivePath, "subwing") || Has(archivePath, "wing")) return $"{shipClass} — Wings & Subwings";
            if (Has(archivePath, "engine") || Has(archivePath, "thruster") || Has(archivePath, "turbine")) return $"{shipClass} — Engines & Thrusters";
            if (Has(archivePath, "nose") || Has(archivePath, "fuselage") || Has(archivePath, "hull") || Has(archivePath, "body")) return $"{shipClass} — Nose & Fuselage";
            if (Has(archivePath, "accessor") || Has(archivePath, "decal") || Has(archivePath, "fin") || Has(archivePath, "antenna")) return $"{shipClass} — Accessories";
            return $"{shipClass} — Parts & Assets";
        }

        if (Has(archivePath, "weapon") || Has(archivePath, "multitool") || Has(archivePath, "staff") || Has(archivePath, "atlantid"))
        {
            var toolClass = "Multi-Tools";
            if (Has(archivePath, "staff") || Has(archivePath, "atlantid")) toolClass = "Staffs & Atlantid";
            else if (Has(archivePath, "royal") || Has(archivePath, "experimental")) toolClass = "Experimentals & Royals";
            else if (Has(archivePath, "alien")) toolClass = "Alien Multi-Tools";
            else if (Has(archivePath, "rifle") || Has(archivePath, "pistol") || Has(archivePath, "gun")) toolClass = "Rifles & Pistols";

            if (isMainScene) return $"{toolClass} — ★ Main Multi-Tools";
            if (Has(archivePath, "barrel") || Has(archivePath, "muzzle") || Has(archivePath, "front")) return $"{toolClass} — Barrels & Muzzles";
            if (Has(archivePath, "head") || Has(archivePath, "core") || Has(archivePath, "crystal") || Has(archivePath, "orb")) return $"{toolClass} — Heads & Cores";
            if (Has(archivePath, "stock") || Has(archivePath, "grip") || Has(archivePath, "handle") || Has(archivePath, "pole") || Has(archivePath, "shaft")) return $"{toolClass} — Stocks, Grips & Poles";
            if (Has(archivePath, "scope") || Has(archivePath, "sight") || Has(archivePath, "visor")) return $"{toolClass} — Scopes & Sights";
            if (Has(archivePath, "mag") || Has(archivePath, "clip") || Has(archivePath, "accessor")) return $"{toolClass} — Accessories";
            return $"{toolClass} — Parts & Assets";
        }

        if (Has(archivePath, "vehicle") || Has(archivePath, "exocraft") || Has(archivePath, "buggy") || Has(archivePath, "mech") || Has(archivePath, "nautilon"))
        {
            if (Has(archivePath, "mech") || Has(archivePath, "minotaur")) return "Exocrafts — Minotaur (Mech)";
            if (Has(archivePath, "sub") || Has(archivePath, "nautilon")) return "Exocrafts — Nautilon (Sub)";
            if (Has(archivePath, "roamer") || Has(archivePath, "buggy")) return "Exocrafts — Roamer (Buggy)";
            if (Has(archivePath, "nomad") || Has(archivePath, "hover")) return "Exocrafts — Nomad (Hover)";
            if (Has(archivePath, "colossus") || Has(archivePath, "truck")) return "Exocrafts — Colossus (Truck)";
            if (Has(archivePath, "pilgrim") || Has(archivePath, "bike")) return "Exocrafts — Pilgrim (Bike)";
            return "Exocrafts — Vehicles & Parts";
        }

        if (Has(archivePath, "player/suit") || Has(archivePath, "exosuit") || Has(archivePath, "armour") || Has(archivePath, "helmet") || Has(archivePath, "backpack") || Has(archivePath, "cape"))
        {
            if (Has(archivePath, "helmet") || Has(archivePath, "visor")) return "Suits — Helmets & Visors";
            if (Has(archivePath, "backpack") || Has(archivePath, "jetpack")) return "Suits — Backpacks & Jetpacks";
            if (Has(archivePath, "cape") || Has(archivePath, "cloak")) return "Suits — Capes & Cloaks";
            return "Suits — Exosuit Armor";
        }

        if (Has(archivePath, "characters/") || Has(archivePath, "creature") || Has(archivePath, "pet") || Has(archivePath, "droid") || Has(archivePath, "gek") || Has(archivePath, "vykeen") || Has(archivePath, "korvax"))
        {
            if (Has(archivePath, "creature") || Has(archivePath, "pet") || Has(archivePath, "fauna")) return "Characters — Creatures & Pets";
            if (Has(archivePath, "droid") || Has(archivePath, "sentinel")) return "Characters — Droids & Sentinels";
            return "Characters — Races & NPCs";
        }

        if (Has(archivePath, "basebuilding") || Has(archivePath, "buildings/parts"))
            return "Base — Building Parts";
        if (Has(archivePath, "flora") || Has(archivePath, "tree") || Has(archivePath, "plant") || Has(archivePath, "crystal") || Has(archivePath, "rock"))
            return "World — Flora & Minerals";

        return ResolveGroupFolder(archivePath);
    }

    public static FastPreviewKind InferPreviewKind(string path)
    {
        var p = path.ToLowerInvariant();
        if (p.EndsWith(".dds") || p.EndsWith(".png") || p.EndsWith(".jpg")) return FastPreviewKind.Dds;
        if (p.EndsWith(".scene.mbin") || p.EndsWith(".geometry.mbin.pc") || p.EndsWith(".geometry.mbin") || p.EndsWith(".geometry.data.mbin.pc") || p.EndsWith(".glb") || p.EndsWith(".obj")) return FastPreviewKind.Model3D;
        if (p.EndsWith(".wem") || p.EndsWith(".ogg") || p.EndsWith(".wav") || p.EndsWith(".mp3")) return FastPreviewKind.Audio;
        if (p.StartsWith("ui/") || p.StartsWith("textures/ui/")) return FastPreviewKind.Gui;
        return FastPreviewKind.Data;
    }

    private static string ResolveContextLabel(string archivePath)
    {
        var p = archivePath.ToLowerInvariant();
        if (p.Contains("spacecraft") || p.Contains("fighter") || p.Contains("hauler")) return "Starships";
        if (p.Contains("weapon") || p.Contains("multitool")) return "Weapons";
        if (p.Contains("player") || p.Contains("exosuit")) return "Suits & Skins";
        if (p.Contains("character") || p.Contains("creature") || p.Contains("npc")) return "Characters";
        if (p.StartsWith("ui/") || p.StartsWith("textures/ui/")) return "GUI / HUD";
        if (p.EndsWith(".wem") || p.StartsWith("audio/")) return "Audio";
        if (p.StartsWith("metadata/")) return "Metadata";
        return "Game Data";
    }

    private static void PopulateProjectFolders(AssetBrowserNavNode parent, string currentDir, string rootDir, int maxDepth)
    {
        if (maxDepth <= 0) return;
        foreach (var dir in Directory.EnumerateDirectories(currentDir).OrderBy(d => d))
        {
            var name = Path.GetFileName(dir);
            if (name.StartsWith('.') || name.Equals("build", StringComparison.OrdinalIgnoreCase) || name.Equals("dist", StringComparison.OrdinalIgnoreCase))
                continue;
            var child = new AssetBrowserNavNode
            {
                Id = "projdir:" + Path.GetRelativePath(rootDir, dir),
                Name = name,
                IconGlyph = "📁",
                AccentHex = "#7DD3FC",
                ScopeKind = AssetBrowserScopeKind.ProjectFolder,
                ScopePath = dir
            };
            PopulateProjectFolders(child, dir, rootDir, maxDepth - 1);
            parent.Children.Add(child);
        }
    }

    private static AssetBrowserNavNode ConvertPakNode(PakFolderNode pf)
    {
        var node = new AssetBrowserNavNode
        {
            Id = "pakdir:" + pf.Prefix,
            Name = pf.Name,
            IconGlyph = "📂",
            AccentHex = "#93C5FD",
            ScopeKind = AssetBrowserScopeKind.NmsPcBanksFolder,
            ScopePath = pf.Prefix
        };
        foreach (var c in pf.Children)
            node.Children.Add(ConvertPakNode(c));
        return node;
    }

    private static AssetBrowserNavNode MakeCurated(
        string id, string name, string glyph, string hex,
        AssetBrowserScopeKind kind, string scopePath) => new()
        {
            Id = id,
            Name = name,
            IconGlyph = glyph,
            AccentHex = hex,
            ScopeKind = kind,
            ScopePath = scopePath
        };
}
