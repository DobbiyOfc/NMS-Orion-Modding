using System.Text.Json;
using System.Text.Json.Serialization;

namespace OrionStudio.Core.Models;

public enum ProjectTemplateKind
{
    Empty,
    Example,
    Actor3D,
    NguiHud,
    DynamicAudio,
    VulkanShader,
    DataDelta,
    GlobalsTweaker,
    TableEditor,
    AssetReplacement,
    GuiMenuMod,
    RuntimeHookMod,
    ZeroRuntimePatch,
    ZeroRuntimeAsset,
    HybridMod,
    CustomMusicOverhaul
}

public sealed class OrionProject
{
    [JsonPropertyName("schema_version")]
    public string SchemaVersion { get; set; } = "1.0";

    [JsonPropertyName("profile")]
    public string Profile { get; set; } = "luau";

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("mod_id")]
    public string ModId { get; set; } = string.Empty;

    [JsonPropertyName("root_directory")]
    public string RootDirectory { get; set; } = string.Empty;

    [JsonPropertyName("template")]
    public ProjectTemplateKind Template { get; set; } = ProjectTemplateKind.Empty;

    [JsonPropertyName("accent_color")]
    public string AccentColorHex { get; set; } = "#D9383A";

    [JsonPropertyName("last_opened_utc")]
    public DateTime LastOpenedUtc { get; set; } = DateTime.UtcNow;

    [JsonPropertyName("open_tabs")]
    public List<string> OpenTabs { get; set; } = [];

    [JsonPropertyName("source_root")]
    public string SourceRoot { get; set; } = "source";

    [JsonPropertyName("raw_root")]
    public string RawRoot { get; set; } = "raw";

    [JsonPropertyName("backend_plugin_id")]
    public string BackendPluginId { get; set; } = "orion-luau";
}

public sealed class RecentProjectEntry
{
    public string Name { get; set; } = string.Empty;
    public string ProjectFilePath { get; set; } = string.Empty;
    public string RootDirectory { get; set; } = string.Empty;
    public string AccentColorHex { get; set; } = "#D9383A";
    public DateTime LastOpenedUtc { get; set; }
    public string FormattedDate => LastOpenedUtc.ToLocalTime().ToString("dd/MM/yyyy HH:mm");
}

public sealed class OrionModManifest
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("version")]
    public string Version { get; set; } = "1.0.0";

    [JsonPropertyName("author")]
    public string Author { get; set; } = "Developer";

    [JsonPropertyName("api_version")]
    public string ApiVersion { get; set; } = "1.0";

    [JsonPropertyName("entry")]
    public string Entry { get; set; } = "main";

    [JsonPropertyName("profile")]
    public string Profile { get; set; } = "luau";

    [JsonPropertyName("max_frame_budget_ms")]
    public double MaxFrameBudgetMs { get; set; } = 0.5;

    [JsonPropertyName("max_memory_mb")]
    public int MaxMemoryMb { get; set; } = 32;

    [JsonPropertyName("permissions")]
    public List<string> Permissions { get; set; } = [];

    [JsonPropertyName("codegen")]
    public List<string> Codegen { get; set; } = [];

    [JsonPropertyName("native_extensions")]
    public List<string> NativeExtensions { get; set; } = [];

    [JsonPropertyName("package_mode")]
    public string? PackageMode { get; set; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? ExtraFields { get; set; }
}
