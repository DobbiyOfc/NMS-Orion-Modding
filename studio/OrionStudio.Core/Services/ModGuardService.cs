using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using CommunityToolkit.Mvvm.ComponentModel;
using OrionStudio.Core.Plugins;

namespace OrionStudio.Core.Services;

public sealed partial class UniversalModEntry : ObservableObject
{
    public string Id { get; init; } = string.Empty;
    public string Name { get; init; } = string.Empty;
    public string Backend { get; init; } = string.Empty; // "Orion Luau", "NMS.py (Python)", "NMS Mod Folder", "PAK Mod"
    public string FullPath { get; set; } = string.Empty;
    public string BadgeColorHex { get; init; } = "#38BDF8";
    public string LocationHint { get; init; } = string.Empty;

    [ObservableProperty] private bool _isEnabled = true;
    [ObservableProperty] private int _conflictCount;

    public string StatusLabel => IsEnabled ? "ENABLED" : "DISABLED";
    public string StatusColorHex => IsEnabled ? "#4ADE80" : "#94A3B8";
    public string ConflictBadge => ConflictCount > 0 ? $"⚠ {ConflictCount} conflict(s)" : "Clean";

    partial void OnIsEnabledChanged(bool value)
    {
        OnPropertyChanged(nameof(StatusLabel));
        OnPropertyChanged(nameof(StatusColorHex));
    }

    partial void OnConflictCountChanged(int value)
    {
        OnPropertyChanged(nameof(ConflictBadge));
    }
}

public sealed record ModAuditIssue(
    string Severity,   // "ERROR", "WARN", "INFO"
    string Category,   // "CRASH", "CONFLICT", "LOADER", "BACKEND"
    string Title,
    string Details,
    string ColorHex)
{
    public string Formatted => $"[{Severity}][{Category}] {Title} — {Details}";
}

public sealed record ModGuardAuditReport(
    List<UniversalModEntry> Mods,
    List<ModAuditIssue> Issues,
    List<string> LogLines,
    bool HasErrorsOrConflicts);

/// <summary>
/// Universal Mod Manager, Crash Diagnostics & Conflict Auditor for No Man's Sky.
/// Works across ALL mod backends: Orion (.orionmod), NMS.py/pyMHF (.py), AMUMSS (.pak), NMSMB & loose GAMEDATA\MODS folders.
/// </summary>
public sealed class ModGuardService
{
    private readonly CommunityPluginInstallerService _installer = new();

    public List<UniversalModEntry> ScanAllMods(string nmsGameDir)
    {
        var result = new List<UniversalModEntry>();
        var gameRoot = NormalizeGameRoot(nmsGameDir);
        var gcModStates = ReadGcModSettingsEnabledMap(gameRoot);

        // 1. GAMEDATA\MODS (Folders, AMUMSS .pak, NMSMB loose mods, Nexus mods)
        var modsRoot = Path.Combine(gameRoot, "GAMEDATA", "MODS");
        if (Directory.Exists(modsRoot))
        {
            foreach (var dir in Directory.GetDirectories(modsRoot).OrderBy(d => d))
            {
                var name = Path.GetFileName(dir);
                var isDisabledPrefix = name.StartsWith("_DISABLED_", StringComparison.OrdinalIgnoreCase);
                var cleanName = isDisabledPrefix ? name["_DISABLED_".Length..] : name;
                bool enabled = !isDisabledPrefix;
                if (gcModStates.TryGetValue(cleanName.ToUpperInvariant(), out var gcEnabled))
                    enabled = enabled && gcEnabled;

                result.Add(new UniversalModEntry
                {
                    Id = $"folder:{cleanName}",
                    Name = cleanName,
                    Backend = "NMS Mod Folder (AMUMSS/NMSMB/Nexus)",
                    FullPath = dir,
                    BadgeColorHex = "#FBBF24",
                    LocationHint = "GAMEDATA\\MODS",
                    IsEnabled = enabled
                });
            }

            foreach (var file in Directory.GetFiles(modsRoot).OrderBy(f => f))
            {
                var name = Path.GetFileName(file);
                var lower = name.ToLowerInvariant();
                if (lower.EndsWith(".pak") || lower.EndsWith(".pak.disabled"))
                {
                    bool enabled = lower.EndsWith(".pak");
                    var cleanName = enabled ? name : name[..^".disabled".Length];
                    result.Add(new UniversalModEntry
                    {
                        Id = $"pak:{cleanName}",
                        Name = cleanName,
                        Backend = "AMUMSS / PAK",
                        FullPath = file,
                        BadgeColorHex = "#60A5FA",
                        LocationHint = "GAMEDATA\\MODS",
                        IsEnabled = enabled
                    });
                }
                else if (lower.EndsWith(".orionmod") || lower.EndsWith(".orionmod.disabled"))
                {
                    bool enabled = lower.EndsWith(".orionmod");
                    var cleanName = enabled ? name : name[..^".disabled".Length];
                    result.Add(new UniversalModEntry
                    {
                        Id = $"orion:{cleanName}",
                        Name = cleanName,
                        Backend = "Orion Luau",
                        FullPath = file,
                        BadgeColorHex = "#38BDF8",
                        LocationHint = "GAMEDATA\\MODS",
                        IsEnabled = enabled
                    });
                }
            }
        }

        // 3. NMS.py / pyMHF Python mods (%AppData%\OrionStudio\plugins\nms-py\mods)
        var nmsPyModsDir = Path.Combine(_installer.ResolveInstallDir(ProjectBackendResolver.NmsPy), "mods");
        if (Directory.Exists(nmsPyModsDir))
        {
            foreach (var file in Directory.EnumerateFiles(nmsPyModsDir, "*.*", SearchOption.AllDirectories).OrderBy(f => f))
            {
                var name = Path.GetFileName(file);
                var lower = name.ToLowerInvariant();
                if (!lower.EndsWith(".py") && !lower.EndsWith(".py.disabled")) continue;
                bool enabled = lower.EndsWith(".py");
                var cleanName = enabled ? name : name[..^".disabled".Length];
                var rel = Path.GetRelativePath(nmsPyModsDir, file);
                result.Add(new UniversalModEntry
                {
                    Id = $"nmspy:{rel}",
                    Name = cleanName,
                    Backend = "NMS.py (Python / pyMHF)",
                    FullPath = file,
                    BadgeColorHex = "#A78BFA",
                    LocationHint = $"nms-py\\mods\\{Path.GetDirectoryName(rel)}",
                    IsEnabled = enabled
                });
            }
        }

        return result;
    }

    public (bool Ok, string Message) SetModEnabled(UniversalModEntry mod, bool enable, string nmsGameDir)
    {
        var gameRoot = NormalizeGameRoot(nmsGameDir);
        try
        {
            if (Directory.Exists(mod.FullPath))
            {
                // First update GCMODSETTINGS.MXML if present, AND toggle _DISABLED_ folder prefix for guaranteed isolation
                UpdateGcModSettings(gameRoot, mod.Name, enable);

                var parent = Path.GetDirectoryName(mod.FullPath)!;
                var curName = Path.GetFileName(mod.FullPath);
                var targetName = enable
                    ? (curName.StartsWith("_DISABLED_", StringComparison.OrdinalIgnoreCase) ? curName["_DISABLED_".Length..] : curName)
                    : (curName.StartsWith("_DISABLED_", StringComparison.OrdinalIgnoreCase) ? curName : "_DISABLED_" + curName);
                var targetPath = Path.Combine(parent, targetName);
                if (!string.Equals(mod.FullPath, targetPath, StringComparison.OrdinalIgnoreCase))
                {
                    Directory.Move(mod.FullPath, targetPath);
                    mod.FullPath = targetPath;
                }
                mod.IsEnabled = enable;
                return (true, $"{mod.Name} {(enable ? "enabled" : "disabled")}.");
            }

            if (File.Exists(mod.FullPath))
            {
                var lower = mod.FullPath.ToLowerInvariant();
                var targetPath = enable
                    ? (lower.EndsWith(".disabled") ? mod.FullPath[..^".disabled".Length] : mod.FullPath)
                    : (lower.EndsWith(".disabled") ? mod.FullPath : mod.FullPath + ".disabled");
                if (!string.Equals(mod.FullPath, targetPath, StringComparison.OrdinalIgnoreCase))
                {
                    File.Move(mod.FullPath, targetPath, overwrite: true);
                    mod.FullPath = targetPath;
                }
                mod.IsEnabled = enable;
                return (true, $"{mod.Name} {(enable ? "enabled" : "disabled")}.");
            }

            return (false, $"Mod path not found: {mod.FullPath}");
        }
        catch (Exception ex)
        {
            return (false, $"Failed to toggle {mod.Name}: {ex.Message}");
        }
    }

    public ModGuardAuditReport RunFullAudit(string nmsGameDir, string? orionRepoRoot)
    {
        var gameRoot = NormalizeGameRoot(nmsGameDir);
        var mods = ScanAllMods(gameRoot);
        var issues = new List<ModAuditIssue>();
        var logs = new List<string>();

        // 1. Audit file collisions across enabled GAMEDATA\MODS folders
        var fileOwners = new Dictionary<string, List<UniversalModEntry>>(StringComparer.OrdinalIgnoreCase);
        foreach (var m in mods.Where(x => x.IsEnabled && Directory.Exists(x.FullPath)))
        {
            try
            {
                foreach (var f in Directory.EnumerateFiles(m.FullPath, "*.*", SearchOption.AllDirectories))
                {
                    var rel = Path.GetRelativePath(m.FullPath, f).Replace('\\', '/');
                    if (rel.StartsWith(".") || rel.EndsWith(".txt", StringComparison.OrdinalIgnoreCase)) continue;
                    if (!fileOwners.TryGetValue(rel, out var list))
                    {
                        list = [];
                        fileOwners[rel] = list;
                    }
                    list.Add(m);
                }
            }
            catch { }
        }

        foreach (var kv in fileOwners.Where(k => k.Value.Count > 1).Take(40))
        {
            var names = string.Join(", ", kv.Value.Select(m => m.Name));
            foreach (var m in kv.Value) m.ConflictCount++;

            string detail = $"Modified by multiple enabled mods: {names}. Disable one or merge.";
            if (kv.Key.EndsWith(".EXML", StringComparison.OrdinalIgnoreCase))
            {
                var propSets = kv.Value
                    .Select(m => ExtractExmlPropertyNames(Path.Combine(m.FullPath, kv.Key)))
                    .ToList();
                var overlappingProps = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                for (int i = 0; i < propSets.Count; i++)
                {
                    for (int j = i + 1; j < propSets.Count; j++)
                    {
                        foreach (var p in propSets[i])
                            if (propSets[j].Contains(p)) overlappingProps.Add(p);
                    }
                }
                if (overlappingProps.Count > 0)
                {
                    var sample = string.Join(", ", overlappingProps.Take(8));
                    detail = $"Overlapping EXML properties ({overlappingProps.Count}): {sample}. Mods: {names} (NMS loads in reverse alphabetical order).";
                }
            }

            issues.Add(new ModAuditIssue(
                "WARN",
                "CONFLICT",
                $"File collision: {kv.Key}",
                detail,
                "#FBBF24"));
        }

        // 2. Audit Loader / DLL / pyMHF health
        var binariesDir = Path.Combine(gameRoot, "Binaries");
        var winmmPath = Path.Combine(binariesDir, "winmm.dll");
        var cfgPath = Path.Combine(binariesDir, "orion_install.cfg");
        if (File.Exists(winmmPath) && !File.Exists(cfgPath) && !File.Exists(Path.Combine(binariesDir, "OrionCore.dll")))
        {
            issues.Add(new ModAuditIssue(
                "ERROR",
                "LOADER",
                "winmm.dll present without orion_install.cfg or OrionCore.dll",
                "Run 'orion sync' or reinstall Auto-Loader so winmm.dll can locate OrionCore.dll.",
                "#F87171"));
        }
        if (File.Exists(cfgPath))
        {
            var cfgLines = File.ReadAllLines(cfgPath);
            var rootLine = cfgLines.FirstOrDefault(l => l.StartsWith("orion_root=", StringComparison.OrdinalIgnoreCase));
            if (rootLine is not null)
            {
                var targetDll = Path.Combine(rootLine["orion_root=".Length..].Trim(), "runtime", "OrionCore.dll");
                if (!File.Exists(targetDll))
                {
                    issues.Add(new ModAuditIssue(
                        "ERROR",
                        "LOADER",
                        "orion_install.cfg points to missing OrionCore.dll",
                        $"Expected: {targetDll}",
                        "#F87171"));
                }
            }
        }

        // Check nms-py venv & NMS.exe build match if nms-py mods exist
        if (mods.Any(m => m.Backend.Contains("NMS.py", StringComparison.OrdinalIgnoreCase) && m.IsEnabled))
        {
            var nmsPyDir = _installer.ResolveInstallDir(ProjectBackendResolver.NmsPy);
            var venvPy = Path.Combine(nmsPyDir, ".venv", "Scripts", "python.exe");
            if (!File.Exists(venvPy))
            {
                issues.Add(new ModAuditIssue(
                    "WARN",
                    "BACKEND",
                    "NMS.py plugin virtualenv missing",
                    "Reinstall NMS.py in Plugins -> Community Plugins to auto-install pyMHF + nmspy.",
                    "#FBBF24"));
            }
            else
            {
                CheckNmsPyBuildMatch(nmsGameDir, nmsPyDir, issues, logs);
            }
        }

        // Game Update Health Check for all active backends
        RunGameUpdateHealthCheck(nmsGameDir, orionRepoRoot, issues, logs);

        // 3. Audit recent NMS.exe crash events from Windows Event Viewer (last 24h)
        var crashes = ReadRecentNmsCrashes();
        foreach (var c in crashes)
        {
            var hint = c.ExceptionCode.Equals("0xc0000374", StringComparison.OrdinalIgnoreCase)
                ? "Heap Corruption — often caused by incompatible/outdated MBIN patch, DLL hook conflict, or memory corruption."
                : c.ExceptionCode.Equals("0xc0000005", StringComparison.OrdinalIgnoreCase)
                    ? "Access Violation — often caused by outdated mod MBIN schema, invalid pointer/offset, or conflicting mod."
                    : "Application crash recorded by Windows.";
            issues.Add(new ModAuditIssue(
                "ERROR",
                "CRASH",
                $"NMS.exe crashed ({c.Timestamp}) in {c.FaultingModule} [{c.ExceptionCode}]",
                hint,
                "#F87171"));
            logs.Add($"[CRASH] {c.Timestamp} | Module: {c.FaultingModule} | Code: {c.ExceptionCode} | Offset: {c.FaultOffset}");
        }

        // 4. Collect unified runtime logs
        var candidateLogs = new List<string>();
        if (!string.IsNullOrWhiteSpace(orionRepoRoot))
            candidateLogs.Add(Path.Combine(orionRepoRoot, "runtime", "telemetry", "orion_luau.log"));
        if (!string.IsNullOrWhiteSpace(nmsGameDir))
        {
            candidateLogs.Add(Path.Combine(nmsGameDir, "Binaries", "OrionData", "orion_luau.log"));
        }

        foreach (var orionLog in candidateLogs.Distinct(StringComparer.OrdinalIgnoreCase))
        {
            if (!File.Exists(orionLog)) continue;
            logs.Add($"=== Orion Runtime Log ({orionLog}) ===");
            foreach (var l in File.ReadLines(orionLog).TakeLast(80))
                logs.Add(l);
            break;
        }

        // Collect logs from declarative community plugins (orion_plugin.json)
        foreach (var dyn in new DynamicCommunityPluginService(_installer.PluginsRoot).DiscoverPlugins())
        {
            var rawLog = dyn.Telemetry?.LogFile;
            if (string.IsNullOrWhiteSpace(rawLog)) continue;
            var resolved = rawLog.Replace("{plugin_dir}", dyn.InstallDirectory, StringComparison.OrdinalIgnoreCase);
            if (!File.Exists(resolved)) continue;
            logs.Add($"=== Plugin Log ({dyn.Name}) ===");
            foreach (var l in File.ReadLines(resolved).TakeLast(40))
                logs.Add(l);
        }

        if (issues.Count == 0)
        {
            issues.Add(new ModAuditIssue(
                "INFO",
                "AUDIT",
                $"All {mods.Count} mod(s) look clean",
                "No file conflicts, loader issues, or recent NMS.exe crashes detected.",
                "#4ADE80"));
        }

        bool hasProblems = issues.Any(i => i.Severity is "ERROR" or "WARN");
        return new ModGuardAuditReport(mods, issues, logs, hasProblems);
    }

    private static void CheckNmsPyBuildMatch(string nmsGameDir, string nmsPyDir, List<ModAuditIssue> issues, List<string> logs)
    {
        try
        {
            var exePath = Path.Combine(nmsGameDir, "Binaries", "NMS.exe");
            if (!File.Exists(exePath)) return;
            var nmsBuild = FileVersionInfo.GetVersionInfo(exePath).FileVersion?.Trim() ?? "";
            var sitePkgs = Path.Combine(nmsPyDir, ".venv", "Lib", "site-packages");
            if (!Directory.Exists(sitePkgs) || string.IsNullOrEmpty(nmsBuild)) return;
            var distInfo = Directory.GetDirectories(sitePkgs, "nmspy-*.dist-info").FirstOrDefault();
            if (distInfo is null) return;
            var installedVer = Path.GetFileName(distInfo).Replace("nmspy-", "").Replace(".dist-info", "");
            logs.Add($"[UpdateCheck] NMS.exe build={nmsBuild} | installed nmspy={installedVer}");
            if (!installedVer.StartsWith(nmsBuild, StringComparison.OrdinalIgnoreCase))
            {
                issues.Add(new ModAuditIssue(
                    "WARN",
                    "UPDATE",
                    $"NMS.py build mismatch: NMS.exe is {nmsBuild}, installed nmspy is {installedVer}",
                    "Re-run Install / Setup on NMS.py in Plugins -> Community Plugins to match the current game build.",
                    "#FBBF24"));
            }
        }
        catch { }
    }

    private void RunGameUpdateHealthCheck(string nmsGameDir, string? orionRepoRoot, List<ModAuditIssue> issues, List<string> logs)
    {
        try
        {
            var exePath = Path.Combine(nmsGameDir, "Binaries", "NMS.exe");
            if (File.Exists(exePath))
            {
                var nmsVer = FileVersionInfo.GetVersionInfo(exePath).FileVersion?.Trim() ?? "unknown";
                logs.Add($"[UpdateCheck] NMS.exe FileVersion: {nmsVer}");
            }
            if (!string.IsNullOrWhiteSpace(orionRepoRoot))
            {
                var offsetsIni = Path.Combine(orionRepoRoot, "mods", "orion_offsets.ini");
                if (File.Exists(offsetsIni))
                    logs.Add($"[UpdateCheck] Orion offsets hotfix present ({new FileInfo(offsetsIni).LastWriteTime:yyyy-MM-dd})");
            }
        }
        catch { }
    }

    private sealed record CrashEventSummary(string Timestamp, string FaultingModule, string ExceptionCode, string FaultOffset);

    private static List<CrashEventSummary> ReadRecentNmsCrashes()
    {
        var list = new List<CrashEventSummary>();
        try
        {
            using var p = Process.Start(new ProcessStartInfo("powershell.exe",
                "-NoProfile -Command \"Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000; StartTime=(Get-Date).AddHours(-24)} -MaxEvents 15 -ErrorAction SilentlyContinue | Where-Object { $_.Message -match 'NMS\\.exe' } | ForEach-Object { ($_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')) + '||' + ($_.Message -replace '\\r?\\n', ' ') }\"")
            {
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
                StandardOutputEncoding = Encoding.UTF8
            });
            if (p is null) return list;
            var output = p.StandardOutput.ReadToEnd();
            p.WaitForExit(3500);

            foreach (var raw in output.Split('\n', StringSplitOptions.RemoveEmptyEntries))
            {
                var parts = raw.Split("||", 2);
                if (parts.Length < 2) continue;
                var ts = parts[0].Trim();
                var msg = parts[1];
                var modMatch = Regex.Match(msg, @"(?:m.dulo com falha|Faulting module name):\s*([^\s,]+)", RegexOptions.IgnoreCase);
                var codeMatch = Regex.Match(msg, @"(?:C.digo de exce..o|Exception code):\s*(0x[0-9a-fA-F]+)", RegexOptions.IgnoreCase);
                var offMatch = Regex.Match(msg, @"(?:Deslocamento da falha|Fault offset):\s*(0x[0-9a-fA-F]+)", RegexOptions.IgnoreCase);
                list.Add(new CrashEventSummary(
                    ts,
                    modMatch.Success ? modMatch.Groups[1].Value : "unknown",
                    codeMatch.Success ? codeMatch.Groups[1].Value : "unknown",
                    offMatch.Success ? offMatch.Groups[1].Value : "0x0"));
            }
        }
        catch { }
        return list;
    }

    private static Dictionary<string, bool> ReadGcModSettingsEnabledMap(string gameRoot)
    {
        var map = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);
        var path = Path.Combine(gameRoot, "Binaries", "SETTINGS", "GCMODSETTINGS.MXML");
        if (!File.Exists(path)) return map;
        try
        {
            var doc = XDocument.Load(path);
            foreach (var item in doc.Descendants("Property").Where(e => (string?)e.Attribute("value") == "GcModSettingsInfo"))
            {
                var name = item.Elements("Property").FirstOrDefault(e => (string?)e.Attribute("name") == "Name")?.Attribute("value")?.Value;
                var enabled = item.Elements("Property").FirstOrDefault(e => (string?)e.Attribute("name") == "Enabled")?.Attribute("value")?.Value;
                if (!string.IsNullOrWhiteSpace(name) && bool.TryParse(enabled, out var b))
                    map[name.ToUpperInvariant()] = b;
            }
        }
        catch { }
        return map;
    }

    private static void UpdateGcModSettings(string gameRoot, string modName, bool enabled)
    {
        var path = Path.Combine(gameRoot, "Binaries", "SETTINGS", "GCMODSETTINGS.MXML");
        if (!File.Exists(path)) return;
        try
        {
            var doc = XDocument.Load(path);
            bool changed = false;
            foreach (var item in doc.Descendants("Property").Where(e => (string?)e.Attribute("value") == "GcModSettingsInfo"))
            {
                var name = item.Elements("Property").FirstOrDefault(e => (string?)e.Attribute("name") == "Name")?.Attribute("value")?.Value;
                if (string.Equals(name, modName, StringComparison.OrdinalIgnoreCase))
                {
                    var enProp = item.Elements("Property").FirstOrDefault(e => (string?)e.Attribute("name") == "Enabled");
                    if (enProp is not null)
                    {
                        enProp.SetAttributeValue("value", enabled ? "true" : "false");
                        changed = true;
                    }
                }
            }
            if (changed) doc.Save(path);
        }
        catch { }
    }

    private static HashSet<string> ExtractExmlPropertyNames(string exmlPath)
    {
        var props = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            if (!File.Exists(exmlPath)) return props;
            var doc = System.Xml.Linq.XDocument.Load(exmlPath);
            foreach (var el in doc.Descendants("Property"))
            {
                var nameAttr = el.Attribute("name")?.Value;
                if (!string.IsNullOrWhiteSpace(nameAttr))
                    props.Add(nameAttr);
            }
        }
        catch { /* ignore malformed EXML */ }
        return props;
    }

    private static string NormalizeGameRoot(string nmsGameDir)
    {
        if (string.IsNullOrWhiteSpace(nmsGameDir)) return string.Empty;
        var d = nmsGameDir.Trim().TrimEnd('\\', '/');
        if (File.Exists(d)) d = Path.GetDirectoryName(d) ?? d;
        if (Path.GetFileName(d).Equals("Binaries", StringComparison.OrdinalIgnoreCase))
            d = Path.GetDirectoryName(d) ?? d;
        return d;
    }
}
