using System.Buffers.Binary;
using System.Diagnostics;
using System.Text.RegularExpressions;

namespace OrionStudio.Core.Services;

public enum HealthLevel
{
    Green,
    Yellow,
    Red
}

public sealed record DetectedGameInstall(
    string Platform,
    string GameDir,
    string ExePath,
    uint PeTimestamp);

public sealed record GameHealthReport(
    HealthLevel Level,
    string Platform,
    string SummaryText,
    string TooltipDetails,
    string GameDir,
    uint LivePeTimestamp,
    bool HasAutoLoader,
    bool OffsetsAligned,
    bool HasRttiCache);

public sealed class MultiPlatformHealthService
{
    public IReadOnlyList<DetectedGameInstall> DetectAllInstalls()
    {
        var results = new List<DetectedGameInstall>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        void TryAdd(string platform, string dir)
        {
            if (string.IsNullOrWhiteSpace(dir)) return;
            var full = Path.GetFullPath(dir);
            if (!seen.Add(full)) return;
            var exe = Path.Combine(full, "Binaries", "NMS.exe");
            if (File.Exists(exe))
            {
                results.Add(new DetectedGameInstall(platform, full, exe, ReadPeTimestamp(exe)));
            }
        }

        // 1. Steam (standard paths + libraryfolders.vdf parsing)
        var steamRoots = new[]
        {
            @"C:\Program Files (x86)\Steam",
            @"C:\Program Files\Steam",
            @"D:\Steam",
            @"D:\SteamLibrary",
            @"E:\SteamLibrary"
        };
        foreach (var sr in steamRoots)
        {
            TryAdd("Steam", Path.Combine(sr, "steamapps", "common", "No Man's Sky"));
            var vdf = Path.Combine(sr, "steamapps", "libraryfolders.vdf");
            if (File.Exists(vdf))
            {
                try
                {
                    var txt = File.ReadAllText(vdf);
                    foreach (Match m in Regex.Matches(txt, @"""path""\s+""([^""]+)"""))
                    {
                        var lib = m.Groups[1].Value.Replace(@"\\", @"\");
                        TryAdd("Steam", Path.Combine(lib, "steamapps", "common", "No Man's Sky"));
                    }
                }
                catch { }
            }
        }

        // 2. GOG Galaxy (standard paths)
        foreach (var gog in new[]
        {
            @"C:\GOG Games\No Man's Sky",
            @"D:\GOG Games\No Man's Sky",
            @"C:\Program Files (x86)\GOG Galaxy\Games\No Man's Sky"
        })
        {
            TryAdd("GOG", gog);
        }

        // 3. Xbox Game Pass / Microsoft Store
        foreach (var drive in new[] { "C:", "D:", "E:" })
        {
            TryAdd("Game Pass", Path.Combine(drive + @"\", "XboxGames", "No Man's Sky", "Content"));
            TryAdd("Game Pass", Path.Combine(drive + @"\", "XboxGames", "HelloGames.NoMansSky", "Content"));
        }

        return results;
    }

    public GameHealthReport EvaluateHealth(string? configuredGameDir, string? sdkRoot)
    {
        var gameDir = configuredGameDir?.Trim() ?? string.Empty;
        string platform = "Custom";

        var detected = DetectAllInstalls();
        if (string.IsNullOrWhiteSpace(gameDir) || !Directory.Exists(gameDir))
        {
            var first = detected.FirstOrDefault();
            if (first is not null)
            {
                gameDir = first.GameDir;
                platform = first.Platform;
            }
        }
        else
        {
            var match = detected.FirstOrDefault(d => string.Equals(Path.GetFullPath(d.GameDir), Path.GetFullPath(gameDir), StringComparison.OrdinalIgnoreCase));
            if (match is not null) platform = match.Platform;
            else if (gameDir.Contains("steamapps", StringComparison.OrdinalIgnoreCase)) platform = "Steam";
            else if (gameDir.Contains("GOG", StringComparison.OrdinalIgnoreCase)) platform = "GOG";
            else if (gameDir.Contains("XboxGames", StringComparison.OrdinalIgnoreCase)) platform = "Game Pass";
        }

        var exePath = string.IsNullOrWhiteSpace(gameDir) ? string.Empty : Path.Combine(gameDir, "Binaries", "NMS.exe");
        if (string.IsNullOrWhiteSpace(exePath) || !File.Exists(exePath))
        {
            return new GameHealthReport(
                HealthLevel.Red,
                "Not Found",
                "NMS: Not Detected",
                "NMS.exe not found. Click to configure Steam / GOG / Game Pass directory.",
                gameDir,
                0,
                false,
                false,
                false);
        }

        uint liveTs = ReadPeTimestamp(exePath);
        bool hasAutoLoader = File.Exists(Path.Combine(gameDir, "Binaries", "winmm.dll")) &&
                             File.Exists(Path.Combine(gameDir, "Binaries", "OrionCore.dll"));

        bool offsetsAligned = false;
        var offsetsPath = Path.Combine(gameDir, "GAMEDATA", "MODS", "orion_offsets.ini");
        if (File.Exists(offsetsPath))
        {
            try
            {
                var content = File.ReadAllText(offsetsPath);
                var m = Regex.Match(content, @"target_pe_timestamp\s*=\s*(0x[0-9A-Fa-f]+|\d+)");
                if (m.Success)
                {
                    var rawVal = m.Groups[1].Value;
                    uint parsed = rawVal.StartsWith("0x", StringComparison.OrdinalIgnoreCase)
                        ? Convert.ToUInt32(rawVal[2..], 16)
                        : Convert.ToUInt32(rawVal, 10);
                    offsetsAligned = parsed == 0 || parsed == liveTs;
                }
            }
            catch { }
        }

        bool hasRtti = !string.IsNullOrWhiteSpace(sdkRoot) &&
                       File.Exists(Path.Combine(sdkRoot, "toolchain", "mbin", "cache", "mbin_schemas.json"));

        HealthLevel level;
        string summary;
        if (hasAutoLoader && offsetsAligned)
        {
            level = HealthLevel.Green;
            summary = $"NMS: {platform} • Ready";
        }
        else if (hasAutoLoader || hasRtti)
        {
            level = HealthLevel.Yellow;
            summary = $"NMS: {platform} • Sync Recommended";
        }
        else
        {
            level = HealthLevel.Red;
            summary = $"NMS: {platform} • Runtime Missing";
        }

        var details = $"Platform: {platform}\n" +
                      $"Directory: {gameDir}\n" +
                      $"NMS.exe PE Timestamp: 0x{liveTs:X8}\n" +
                      $"Auto-Loader (winmm.dll + OrionCore.dll): {(hasAutoLoader ? "Installed" : "Not Installed")}\n" +
                      $"MODS/orion_offsets.ini: {(offsetsAligned ? "Aligned" : "Out-of-Sync / Missing")}\n" +
                      $"RTTI Schema Cache: {(hasRtti ? "Ready" : "Will extract on demand")}";

        return new GameHealthReport(level, platform, summary, details, gameDir, liveTs, hasAutoLoader, offsetsAligned, hasRtti);
    }

    public bool LaunchNms(string gameDir, string platform = "Steam")
    {
        if (string.IsNullOrWhiteSpace(gameDir)) return false;
        if (string.Equals(platform, "Steam", StringComparison.OrdinalIgnoreCase))
        {
            try
            {
                Process.Start(new ProcessStartInfo("steam://rungameid/275850") { UseShellExecute = true });
                return true;
            }
            catch { }
        }
        var exe = Path.Combine(gameDir, "Binaries", "NMS.exe");
        if (!File.Exists(exe)) return false;
        Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = Path.GetDirectoryName(exe)!, UseShellExecute = true });
        return true;
    }

    public static uint ReadPeTimestamp(string exePath)
    {
        try
        {
            using var fs = File.OpenRead(exePath);
            var buf = new byte[4096];
            int read = fs.Read(buf, 0, buf.Length);
            if (read < 0x40 || buf[0] != 'M' || buf[1] != 'Z') return 0;
            int peOff = BinaryPrimitives.ReadInt32LittleEndian(buf.AsSpan(0x3C, 4));
            if (peOff <= 0 || peOff + 12 > read) return 0;
            if (buf[peOff] != 'P' || buf[peOff + 1] != 'E') return 0;
            return BinaryPrimitives.ReadUInt32LittleEndian(buf.AsSpan(peOff + 8, 4));
        }
        catch
        {
            return 0;
        }
    }
}
