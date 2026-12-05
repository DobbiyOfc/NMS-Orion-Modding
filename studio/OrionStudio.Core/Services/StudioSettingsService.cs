using System.Text.Json;
using System.Text.Json.Serialization;

namespace OrionStudio.Core.Services;

public sealed class StudioSettings
{
    [JsonPropertyName("nms_game_dir")]
    public string NmsGameDir { get; set; } = string.Empty;

    [JsonPropertyName("orion_sdk_root")]
    public string OrionSdkRoot { get; set; } = string.Empty;

    [JsonPropertyName("use_sdk_integration")]
    public bool UseSdkIntegration { get; set; } = true;

    [JsonPropertyName("editor_theme")]
    public string EditorTheme { get; set; } = "Orion Dark";

    [JsonPropertyName("editor_font_family")]
    public string EditorFontFamily { get; set; } = "Cascadia Code";

    [JsonPropertyName("editor_font_size")]
    public int EditorFontSize { get; set; } = 13;

    [JsonPropertyName("editor_tab_size")]
    public int EditorTabSize { get; set; } = 4;

    [JsonPropertyName("editor_autocomplete")]
    public bool EnableAutocomplete { get; set; } = true;

    [JsonPropertyName("editor_autoclose_brackets")]
    public bool EnableAutoCloseBrackets { get; set; } = true;

    [JsonPropertyName("editor_line_numbers")]
    public bool ShowLineNumbers { get; set; } = true;

    [JsonPropertyName("editor_highlight_current_line")]
    public bool HighlightCurrentLine { get; set; } = true;

    [JsonPropertyName("editor_word_wrap")]
    public bool WordWrap { get; set; } = false;

    [JsonPropertyName("developer_mode")]
    public bool DeveloperMode { get; set; } = false;

    [JsonPropertyName("onboarding_completed")]
    public bool OnboardingCompleted { get; set; } = false;

    [JsonPropertyName("preview_cache_dir")]
    public string PreviewCacheDir { get; set; } = string.Empty;

    public string GetEffectivePreviewCacheDir() =>
        string.IsNullOrWhiteSpace(PreviewCacheDir)
            ? Path.Combine(AppContext.BaseDirectory, "PreviewCache")
            : PreviewCacheDir.Trim();
}

public sealed class StudioSettingsService
{
    private static readonly JsonSerializerOptions JsonPretty = new() { WriteIndented = true };
    private readonly string _settingsPath;

    public StudioSettings Current { get; private set; }
    public event EventHandler? SettingsChanged;

    public StudioSettingsService()
    {
        var appData = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio");
        Directory.CreateDirectory(appData);
        _settingsPath = Path.Combine(appData, "studio_settings.json");
        Current = Load();
    }

    public StudioSettings Load()
    {
        StudioSettings? loaded = null;
        if (File.Exists(_settingsPath))
        {
            try
            {
                loaded = JsonSerializer.Deserialize<StudioSettings>(File.ReadAllText(_settingsPath));
            }
            catch
            {
                loaded = null;
            }
        }

        loaded ??= new StudioSettings();

        if (string.IsNullOrWhiteSpace(loaded.NmsGameDir))
            loaded.NmsGameDir = DetectNmsGameDir();

        if (string.IsNullOrWhiteSpace(loaded.OrionSdkRoot))
            loaded.OrionSdkRoot = OrionCliService.TryDetectSdkRoot() ?? string.Empty;

        if (Environment.GetEnvironmentVariable("ORION_DEV_MODE") == "1")
            loaded.DeveloperMode = true;

        Current = loaded;
        return loaded;
    }

    public void Save(StudioSettings settings)
    {
        Current = settings;
        File.WriteAllText(_settingsPath, JsonSerializer.Serialize(settings, JsonPretty) + Environment.NewLine);
        SettingsChanged?.Invoke(this, EventArgs.Empty);
    }

    public static string DetectNmsGameDir()
    {
        foreach (var path in EnumerateCandidateGameDirs())
        {
            if (!string.IsNullOrWhiteSpace(path) && File.Exists(Path.Combine(path, "Binaries", "NMS.exe")))
                return path;
        }
        return string.Empty;
    }

    public static IEnumerable<string> EnumerateCandidateGameDirs()
    {
        var candidates = new List<string>();
        var env = Environment.GetEnvironmentVariable("NMS_GAME_DIR");
        if (!string.IsNullOrWhiteSpace(env))
            candidates.Add(env.Trim());

        // 1. Windows Registry (Steam App 275850, SteamPath, InstallPath, GOG Galaxy)
        if (OperatingSystem.IsWindows())
        {
            TryAddRegistryPath(candidates, Microsoft.Win32.RegistryHive.LocalMachine,
                @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 275850", "InstallLocation");
            TryAddRegistryPath(candidates, Microsoft.Win32.RegistryHive.CurrentUser,
                @"SOFTWARE\Valve\Steam", "SteamPath", Path.Combine("steamapps", "common", "No Man's Sky"));
            TryAddRegistryPath(candidates, Microsoft.Win32.RegistryHive.LocalMachine,
                @"SOFTWARE\Valve\Steam", "InstallPath", Path.Combine("steamapps", "common", "No Man's Sky"));
            TryAddRegistryPath(candidates, Microsoft.Win32.RegistryHive.LocalMachine,
                @"SOFTWARE\GOG.com\Games\1446213994", "path");

            // Parse libraryfolders.vdf from detected Steam roots
            foreach (var vdf in new[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Steam", "steamapps", "libraryfolders.vdf"),
            })
            {
                AddSteamLibraryCandidates(vdf, candidates);
            }
        }

        // 2. Scan fixed drives C..Z for common Steam / Game Pass / GOG locations
        string[] relPaths =
        [
            @"Program Files (x86)\Steam\steamapps\common\No Man's Sky",
            @"Program Files\Steam\steamapps\common\No Man's Sky",
            @"SteamLibrary\steamapps\common\No Man's Sky",
            @"Steam\steamapps\common\No Man's Sky",
            @"Games\SteamLibrary\steamapps\common\No Man's Sky",
            @"XboxGames\No Man's Sky\Content",
            @"XboxGames\HelloGames.NoMansSky\Content",
            @"GOG Games\No Man's Sky",
            @"Program Files (x86)\GOG Galaxy\Games\No Man's Sky"
        ];
        foreach (var drive in DriveInfo.GetDrives())
        {
            if (drive.DriveType != DriveType.Fixed || !drive.IsReady) continue;
            foreach (var rel in relPaths)
                candidates.Add(Path.Combine(drive.RootDirectory.FullName, rel));
        }

        return candidates.Where(c => !string.IsNullOrWhiteSpace(c)).Distinct(StringComparer.OrdinalIgnoreCase);
    }

    private static void TryAddRegistryPath(
        List<string> candidates,
        Microsoft.Win32.RegistryHive hive,
        string subkey,
        string valueName,
        string? appendSubpath = null)
    {
        if (!OperatingSystem.IsWindows()) return;
        foreach (var view in new[] { Microsoft.Win32.RegistryView.Registry64, Microsoft.Win32.RegistryView.Registry32 })
        {
            try
            {
                using var baseKey = Microsoft.Win32.RegistryKey.OpenBaseKey(hive, view);
                using var key = baseKey.OpenSubKey(subkey);
                if (key?.GetValue(valueName) is string raw && !string.IsNullOrWhiteSpace(raw))
                {
                    var p = raw.Trim();
                    candidates.Add(appendSubpath is null ? p : Path.Combine(p, appendSubpath));
                }
            }
            catch
            {
                // Ignore inaccessible registry hives
            }
        }
    }

    private static void AddSteamLibraryCandidates(string vdfPath, List<string> candidates)
    {
        if (!File.Exists(vdfPath)) return;
        try
        {
            var text = File.ReadAllText(vdfPath);
            foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(text, "\"path\"\\s+\"([^\"]+)\""))
            {
                var lib = m.Groups[1].Value.Replace(@"\\", @"\");
                candidates.Add(Path.Combine(lib, "steamapps", "common", "No Man's Sky"));
            }
        }
        catch
        {
            // Ignore unreadable VDF
        }
    }
}
