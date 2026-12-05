using System.Text.Json;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

/// <summary>
/// Curated, game-organized catalog ("Orion Preview") that separates complete Ships, Multi-Tools,
/// Exocrafts, Entities, and Suits from raw PCBANKS sub-part folders and links them to their
/// real .scene.mbin / .entity.mbin assets and PreviewCache images next to the executable.
/// </summary>
public sealed class OrionCatalogService
{
    private static readonly string[] ExcludedPartTokens =
    [
        "subwing", "turbine", "cockpit_", "wings_", "wing_", "nose_", "engine_", "thruster_",
        "fuselage_", "barrel", "stock", "grip", "magazine", "mag_", "scope", "sight",
        "_lod", "wreck", "debris", "damaged", "destruction", "broken", "fragment",
        "collision", "hitbox", "proxy", "shadow", "decal", "trail", "vfx"
    ];

    private static readonly (string Token, string PrettyName, string Category, string Group)[] KnownArchetypes =
    [
        // Ships (8 NMS Classes + Capital)
        ("fighter_proc", "Fighter — Procedural Ship", "1. Fighter", "1. Fighter"),
        ("scientific_proc", "Explorer — Scientific Ship", "2. Explorer", "2. Explorer"),
        ("dropship_proc", "Hauler — Dropship", "3. Hauler", "3. Hauler"),
        ("shuttle_proc", "Shuttle — Procedural Ship", "4. Shuttle", "4. Shuttle"),
        ("royalship", "Exotic — Royal Guppy / Winged", "5. Exotic", "5. Exotic"),
        ("s-class", "Exotic — Squid S-Class", "5. Exotic", "5. Exotic"),
        ("sailship_proc", "Solar — Vesper Sailship", "6. Solar", "6. Solar"),
        ("sentinelship_proc", "Sentinel Interceptor", "7. Interceptor", "7. Interceptor"),
        ("bioship_proc", "Living Ship — Bioship", "8. Living Ship", "8. Living Ship"),
        ("freighter_proc", "Capital Freighter", "9. Freighters & Frigates", "9. Freighters & Frigates"),
        ("capitalship", "Capital Freighter (Dreadnought)", "9. Freighters & Frigates", "9. Freighters & Frigates"),
        ("frigate", "Fleet Frigate", "9. Freighters & Frigates", "9. Freighters & Frigates"),

        // Multi-Tools & Weapons
        ("royalmultitool", "Royal Multi-Tool", "Tool • Royal", "Experimental & Royal"),
        ("atlasstaff", "Atlas Sceptre (Staff)", "Tool • Staff", "Staffs & Atlantid"),
        ("staff", "Voltaic / Autophage Staff", "Tool • Staff", "Staffs & Atlantid"),
        ("atlantid", "Atlantid Multi-Tool", "Tool • Atlantid", "Staffs & Atlantid"),
        ("sentinelmultitool", "Sentinel Multi-Tool", "Tool • Sentinel", "Experimental & Royal"),
        ("multitool", "Standard Multi-Tool", "Tool • Rifle/Pistol", "Rifles & Pistols"),

        // Exocrafts
        ("roamer", "Roamer (4x4 Exocraft)", "Exocraft", "Exocrafts"),
        ("buggy", "Roamer Buggy", "Exocraft", "Exocrafts"),
        ("hovercraft", "Nomad (Hovercraft)", "Exocraft", "Exocrafts"),
        ("nomad", "Nomad (Hovercraft)", "Exocraft", "Exocrafts"),
        ("colossus", "Colossus (Heavy Truck)", "Exocraft", "Exocrafts"),
        ("motorbike", "Pilgrim (Exobike)", "Exocraft", "Exocrafts"),
        ("pilgrim", "Pilgrim (Exobike)", "Exocraft", "Exocrafts"),
        ("mech", "Minotaur (Hardframe Mech)", "Exocraft", "Exocrafts"),
        ("minotaur", "Minotaur (Hardframe Mech)", "Exocraft", "Exocrafts"),
        ("submarine", "Nautilon (Submarine)", "Exocraft", "Exocrafts"),
        ("nautilon", "Nautilon (Submarine)", "Exocraft", "Exocrafts")
    ];

    public IReadOnlyList<AssetBrowserItem> BuildCatalogItems(
        string scopePath,
        IReadOnlyList<PakFileEntry> allPakEntries,
        HashSet<string> replacedPaths)
    {
        if (allPakEntries.Count == 0)
            return Array.Empty<AssetBrowserItem>();

        // 1. Group all entries by object stem so we can attach geometry + textures + entity to each main scene
        var stemMap = new Dictionary<string, List<PakFileEntry>>(StringComparer.OrdinalIgnoreCase);
        foreach (var entry in allPakEntries)
        {
            var stem = AssetCuratedOrganizerService.ExtractObjectStem(entry.ArchivePath);
            if (!stemMap.TryGetValue(stem, out var list))
            {
                list = new List<PakFileEntry>();
                stemMap[stem] = list;
            }
            list.Add(entry);
        }

        var results = new List<AssetBrowserItem>();
        foreach (var kv in stemMap)
        {
            var files = kv.Value;
            var scene = files.FirstOrDefault(f => f.ArchivePath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase));
            var entity = files.FirstOrDefault(f => f.ArchivePath.EndsWith(".entity.mbin", StringComparison.OrdinalIgnoreCase));
            var primary = scene ?? entity;
            if (primary is null) continue;

            var ap = primary.ArchivePath;
            if (!MatchesCatalogScope(ap, scopePath, scene is not null, entity is not null))
                continue;

            // Skip loose sub-parts unless it's a known archetype
            var fileName = Path.GetFileName(ap).ToLowerInvariant();
            bool isKnown = KnownArchetypes.Any(a => fileName.Contains(a.Token, StringComparison.OrdinalIgnoreCase) || ap.Contains(a.Token, StringComparison.OrdinalIgnoreCase));
            if (!isKnown && ExcludedPartTokens.Any(tok => ap.Contains(tok, StringComparison.OrdinalIgnoreCase)))
                continue;

            // For Ships/Tools/Exocrafts, require .scene.mbin so we only show real 3D models
            if (!scopePath.StartsWith("entities", StringComparison.OrdinalIgnoreCase) && scene is null)
                continue;

            var (displayName, typeLabel, groupFolder) = ResolveCatalogMetadata(ap, isKnown);
            var isReplaced = files.Any(f => replacedPaths.Contains(f.ArchivePath.ToLowerInvariant()));

            results.Add(new AssetBrowserItem
            {
                Id = "orion:" + kv.Key,
                Name = displayName,
                SubPath = primary.ArchivePath,
                GroupFolder = groupFolder,
                ContextLabel = typeLabel,
                TypeLabel = typeLabel,
                StatusLabel = isReplaced ? "Replaced" : $"{files.Count} files",
                Extension = Path.GetExtension(primary.Name),
                IsObjectGroup = files.Count >= 2,
                IsReplaced = isReplaced,
                PrimaryPakEntry = primary,
                ConnectedFiles = files,
                PreviewKey = primary.ArchivePath,
                PreviewKind = scene is not null ? FastPreviewKind.Object3D : FastPreviewKind.Data
            });
        }

        return results
            .OrderBy(i => i.GroupFolder, StringComparer.OrdinalIgnoreCase)
            .ThenBy(i => i.Name, StringComparer.OrdinalIgnoreCase)
            .ToList();
    }

    public void TryWriteExeLinkedCatalogManifest(IReadOnlyList<AssetBrowserItem> items)
    {
        try
        {
            var path = Path.Combine(AppContext.BaseDirectory, "OrionCatalog.json");
            var payload = items.Take(500).Select(i => new
            {
                i.Name,
                i.GroupFolder,
                i.TypeLabel,
                TargetVPath = i.PrimaryPakEntry?.ArchivePath ?? i.SubPath,
                FileCount = i.ConnectedFiles.Count
            });
            var json = JsonSerializer.Serialize(payload, new JsonSerializerOptions { WriteIndented = true });
            File.WriteAllText(path, json);
        }
        catch
        {
            // Non-critical manifest sync next to exe
        }
    }

    private static bool MatchesCatalogScope(string ap, string scopePath, bool hasScene, bool hasEntity)
    {
        static bool Has(string s, string needle) => s.Contains(needle, StringComparison.OrdinalIgnoreCase);

        if (scopePath.StartsWith("ships", StringComparison.OrdinalIgnoreCase))
        {
            if (!hasScene) return false;
            if (Has(ap, "multitool") || Has(ap, "weapon")) return false;
            // On the Hangar left side, show only main procedural ship assemblies (not loose part sub-scenes)
            bool isMainProcShip = Has(ap, "_proc.scene.mbin") || Has(ap, "royalship") || Has(ap, "s-class") ||
                                  Has(ap, "capitalship") || Has(ap, "frigate");
            if (!isMainProcShip) return false;
            return scopePath switch
            {
                "ships/fighter" => Has(ap, "fighter"),
                "ships/hauler" => Has(ap, "dropship") || Has(ap, "hauler"),
                "ships/explorer" => Has(ap, "scientific") || Has(ap, "explorer"),
                "ships/shuttle" => Has(ap, "shuttle"),
                "ships/solar" => Has(ap, "sailship") || (Has(ap, "solar") && (Has(ap, "ship") || Has(ap, "spacecraft"))),
                "ships/exotic" => Has(ap, "royal") || Has(ap, "exotic") || Has(ap, "s-class"),
                "ships/living" => Has(ap, "bioship") || Has(ap, "living"),
                "ships/sentinel" => (Has(ap, "sentinel") || Has(ap, "interceptor")) && (Has(ap, "ship") || Has(ap, "spacecraft")),
                "ships/freighter" => Has(ap, "freighter") || Has(ap, "frigate") || Has(ap, "capitalship"),
                _ => Has(ap, "spacecraft") || Has(ap, "ships/") || Has(ap, "freighter") || Has(ap, "frigate")
            };
        }

        if (scopePath.StartsWith("tools", StringComparison.OrdinalIgnoreCase))
        {
            if (!hasScene) return false;
            return scopePath switch
            {
                "tools/rifles" => (Has(ap, "weapon") || Has(ap, "multitool")) && !Has(ap, "royal") && !Has(ap, "staff") && !Has(ap, "atlantid") && !Has(ap, "alien"),
                "tools/royal" => (Has(ap, "weapon") || Has(ap, "multitool")) && (Has(ap, "royal") || Has(ap, "experimental") || Has(ap, "sentinel")),
                "tools/staffs" => Has(ap, "staff") || Has(ap, "atlantid"),
                "tools/alien" => (Has(ap, "weapon") || Has(ap, "multitool")) && Has(ap, "alien"),
                _ => Has(ap, "weapon") || Has(ap, "multitool") || Has(ap, "staff") || Has(ap, "atlantid")
            };
        }

        if (scopePath.Equals("exocraft", StringComparison.OrdinalIgnoreCase))
            return hasScene && (Has(ap, "vehicle") || Has(ap, "exocraft") || Has(ap, "buggy") || Has(ap, "mech") || Has(ap, "nautilon") || Has(ap, "roamer") || Has(ap, "nomad") || Has(ap, "colossus") || Has(ap, "pilgrim"));

        if (scopePath.Equals("entities", StringComparison.OrdinalIgnoreCase))
            return hasEntity || (hasScene && (Has(ap, "characters/") || Has(ap, "creature") || Has(ap, "droid") || Has(ap, "npc")));

        if (scopePath.Equals("suits", StringComparison.OrdinalIgnoreCase))
            return hasScene && (Has(ap, "player/suit") || Has(ap, "exosuit") || Has(ap, "armour") || Has(ap, "helmet") || Has(ap, "backpack") || Has(ap, "cape"));

        // "all" -> Ships, Tools, Exocrafts, Suits, Entities
        return (hasScene || hasEntity) &&
               (Has(ap, "spacecraft") || Has(ap, "multitool") || Has(ap, "weapon") || Has(ap, "staff") ||
                Has(ap, "vehicle") || Has(ap, "exocraft") || Has(ap, "characters/") || Has(ap, "player/suit"));
    }

    private static (string DisplayName, string TypeLabel, string GroupFolder) ResolveCatalogMetadata(string archivePath, bool isKnown)
    {
        foreach (var (token, pretty, cat, grp) in KnownArchetypes)
        {
            if (archivePath.Contains(token, StringComparison.OrdinalIgnoreCase))
                return (pretty, cat, grp);
        }

        var stem = Path.GetFileName(AssetCuratedOrganizerService.ExtractObjectStem(archivePath));
        var cleanName = AssetCuratedOrganizerService.FormatPrettyObjectName(stem);
        var semanticGroup = AssetCuratedOrganizerService.ResolveSemanticGroupFolder(archivePath);

        if (archivePath.Contains("spacecraft", StringComparison.OrdinalIgnoreCase) || archivePath.Contains("freighter", StringComparison.OrdinalIgnoreCase) || archivePath.Contains("frigate", StringComparison.OrdinalIgnoreCase))
        {
            var ap = archivePath.ToLowerInvariant();
            string cls = ap.Contains("fighter") ? "1. Fighter"
                : (ap.Contains("scientific") || ap.Contains("explorer")) ? "2. Explorer"
                : (ap.Contains("dropship") || ap.Contains("hauler")) ? "3. Hauler"
                : ap.Contains("shuttle") ? "4. Shuttle"
                : (ap.Contains("royal") || ap.Contains("exotic") || ap.Contains("s-class")) ? "5. Exotic"
                : (ap.Contains("sailship") || ap.Contains("solar")) ? "6. Solar"
                : (ap.Contains("sentinel") || ap.Contains("interceptor")) ? "7. Interceptor"
                : (ap.Contains("bioship") || ap.Contains("living")) ? "8. Living Ship"
                : "9. Freighters & Frigates";
            return (cleanName, cls, cls);
        }
        if (archivePath.Contains("weapon", StringComparison.OrdinalIgnoreCase) || archivePath.Contains("multitool", StringComparison.OrdinalIgnoreCase))
            return (cleanName, "Multi-Tool", semanticGroup.Replace(" — ★ Main Multi-Tools", string.Empty));
        if (archivePath.EndsWith(".entity.mbin", StringComparison.OrdinalIgnoreCase))
            return (cleanName, "Entity", "Entities • Game Objects");
        return (cleanName, isKnown ? "Model" : "3D Asset", semanticGroup);
    }
}
