using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.Plugins;

public sealed class DynamicPluginCommandSpec
{
    [JsonPropertyName("exe")]
    public string Exe { get; set; } = string.Empty;

    [JsonPropertyName("args")]
    public string Args { get; set; } = string.Empty;

    [JsonPropertyName("cwd")]
    public string Cwd { get; set; } = string.Empty;

    [JsonPropertyName("detached")]
    public bool Detached { get; set; }
}

public sealed class DynamicPluginCommands
{
    [JsonPropertyName("check")]
    public DynamicPluginCommandSpec? Check { get; set; }

    [JsonPropertyName("build")]
    public DynamicPluginCommandSpec? Build { get; set; }

    [JsonPropertyName("install")]
    public DynamicPluginCommandSpec? Install { get; set; }

    [JsonPropertyName("launch")]
    public DynamicPluginCommandSpec? Launch { get; set; }

    [JsonPropertyName("test")]
    public DynamicPluginCommandSpec? Test { get; set; }
}

public sealed class DynamicPluginTemplate
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = "example";

    [JsonPropertyName("label")]
    public string Label { get; set; } = "Example Mod";

    [JsonPropertyName("relative_path")]
    public string RelativePath { get; set; } = "source/main.txt";

    [JsonPropertyName("content")]
    public string Content { get; set; } = string.Empty;
}

public sealed class DynamicPluginApiItem
{
    [JsonPropertyName("namespace")]
    public string Namespace { get; set; } = "Plugin";

    [JsonPropertyName("signature")]
    public string Signature { get; set; } = string.Empty;

    [JsonPropertyName("snippet")]
    public string Snippet { get; set; } = string.Empty;
}

public sealed class DynamicPluginTelemetry
{
    [JsonPropertyName("log_file")]
    public string LogFile { get; set; } = string.Empty;

    [JsonPropertyName("modified_vpaths_glob")]
    public string ModifiedVPathsGlob { get; set; } = string.Empty;
}

public sealed class CommunityPluginManifest
{
    [JsonPropertyName("schema_version")]
    public string SchemaVersion { get; set; } = "1.0";

    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("version")]
    public string Version { get; set; } = "1.0.0";

    [JsonPropertyName("author")]
    public string Author { get; set; } = "Community";

    [JsonPropertyName("description")]
    public string Description { get; set; } = string.Empty;

    [JsonPropertyName("repo_url")]
    public string RepoUrl { get; set; } = string.Empty;

    [JsonPropertyName("capability_badge")]
    public string CapabilityBadge { get; set; } = "Community Extension";

    [JsonPropertyName("switches_mod_backend")]
    public bool SwitchesModBackend { get; set; }

    [JsonPropertyName("primary_extension")]
    public string PrimaryExtension { get; set; } = ".txt";

    [JsonPropertyName("syntax_highlighting")]
    public string SyntaxHighlighting { get; set; } = "Luau";

    [JsonPropertyName("build_button_label")]
    public string BuildButtonLabel { get; set; } = "Build Plugin Mod";

    [JsonPropertyName("asset_snippet_template")]
    public string AssetSnippetTemplate { get; set; } = "// {engine_class}: {vpath}\n";

    [JsonPropertyName("commands")]
    public DynamicPluginCommands Commands { get; set; } = new();

    [JsonPropertyName("templates")]
    public List<DynamicPluginTemplate> Templates { get; set; } = [];

    [JsonPropertyName("api_catalog")]
    public List<DynamicPluginApiItem> ApiCatalog { get; set; } = [];

    [JsonPropertyName("telemetry")]
    public DynamicPluginTelemetry? Telemetry { get; set; }

    [JsonIgnore]
    public string InstallDirectory { get; set; } = string.Empty;
}

/// <summary>
/// Discovers, validates, imports, and scaffolds declarative community plugins (orion_plugin.json)
/// without requiring Studio recompilation or GPL code coupling.
/// </summary>
public sealed class DynamicCommunityPluginService
{
    private static readonly HashSet<string> BuiltInIds = new(StringComparer.OrdinalIgnoreCase)
    {
        ProjectBackendResolver.OrionLuau,
        ProjectBackendResolver.AmumssLua,
        ProjectBackendResolver.NmsPy,
        "nmsdk-blender"
    };

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = true,
        PropertyNameCaseInsensitive = true
    };

    public string DefaultPluginsRoot { get; }

    public DynamicCommunityPluginService(string? customPluginsRoot = null)
    {
        DefaultPluginsRoot = customPluginsRoot ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "OrionStudio", "plugins");
    }

    public List<CommunityPluginManifest> DiscoverPlugins()
    {
        var result = new List<CommunityPluginManifest>();
        if (!Directory.Exists(DefaultPluginsRoot)) return result;

        foreach (var dir in Directory.GetDirectories(DefaultPluginsRoot).OrderBy(d => d))
        {
            var manifestPath = Path.Combine(dir, "orion_plugin.json");
            if (!File.Exists(manifestPath)) continue;
            try
            {
                var manifest = JsonSerializer.Deserialize<CommunityPluginManifest>(File.ReadAllText(manifestPath), JsonOpts);
                if (manifest is null || string.IsNullOrWhiteSpace(manifest.Id) || BuiltInIds.Contains(manifest.Id))
                    continue;
                manifest.InstallDirectory = dir;
                result.Add(manifest);
            }
            catch { /* skip malformed third-party manifest */ }
        }
        return result;
    }

    public CommunityPluginManifest? FindById(string? id)
    {
        if (string.IsNullOrWhiteSpace(id)) return null;
        return DiscoverPlugins().FirstOrDefault(p => string.Equals(p.Id, id, StringComparison.OrdinalIgnoreCase));
    }

    public (bool Ok, string Message, CommunityPluginManifest? Manifest) ImportPluginFolder(string sourceFolder)
    {
        var manifestPath = Path.Combine(sourceFolder, "orion_plugin.json");
        if (!File.Exists(manifestPath))
            return (false, "Selected folder does not contain an orion_plugin.json manifest.", null);

        CommunityPluginManifest? manifest;
        try
        {
            manifest = JsonSerializer.Deserialize<CommunityPluginManifest>(File.ReadAllText(manifestPath), JsonOpts);
        }
        catch (Exception ex)
        {
            return (false, $"Invalid orion_plugin.json: {ex.Message}", null);
        }

        if (manifest is null || string.IsNullOrWhiteSpace(manifest.Id))
            return (false, "Manifest is missing a valid 'id' field.", null);

        var safeId = Regex.Replace(manifest.Id.Trim().ToLowerInvariant(), @"[^a-z0-9\-_]", "_");
        if (BuiltInIds.Contains(safeId))
            return (false, $"Plugin id '{safeId}' is reserved for a built-in backend.", null);

        var dst = Path.Combine(DefaultPluginsRoot, safeId);
        Directory.CreateDirectory(dst);
        CopyDirRecursive(sourceFolder, dst);
        manifest.Id = safeId;
        manifest.InstallDirectory = dst;
        return (true, $"Imported community plugin '{manifest.Name}' ({safeId}).", manifest);
    }

    public string ScaffoldStarterPlugin(string targetFolder, string pluginId = "my-community-tool", string pluginName = "My Community Plugin")
    {
        Directory.CreateDirectory(targetFolder);
        var manifest = new CommunityPluginManifest
        {
            SchemaVersion = "1.0",
            Id = pluginId,
            Name = pluginName,
            Version = "1.0.0",
            Author = "Community Author",
            Description = "Custom community plugin extending Orion Studio via orion_plugin.json.",
            CapabilityBadge = "Tool",
            SwitchesModBackend = true,
            PrimaryExtension = ".txt",
            SyntaxHighlighting = "Luau",
            BuildButtonLabel = $"Run {pluginName}",
            AssetSnippetTemplate = "// Asset: {vpath} ({engine_class})\n",
            Commands = new DynamicPluginCommands
            {
                Check = new DynamicPluginCommandSpec { Exe = "cmd.exe", Args = "/c echo [Check] Validating {project_dir}", Cwd = "{project_dir}" },
                Build = new DynamicPluginCommandSpec { Exe = "cmd.exe", Args = "/c echo [Build] Building {mod_name} in {project_dir}", Cwd = "{project_dir}" },
                Test = new DynamicPluginCommandSpec { Exe = "cmd.exe", Args = "/c echo [Test] Running tests for {mod_id}", Cwd = "{project_dir}" }
            },
            Templates =
            [
                new DynamicPluginTemplate
                {
                    Id = "example",
                    Label = "Starter Mod",
                    RelativePath = "source/{mod_id}.txt",
                    Content = "# {mod_name} by {author}\n# Created with {plugin_dir}\n"
                }
            ],
            ApiCatalog =
            [
                new DynamicPluginApiItem
                {
                    Namespace = pluginName,
                    Signature = "sample_helper(vpath)",
                    Snippet = "sample_helper(\"GCPLAYERGLOBALS.GLOBAL.MBIN\")"
                }
            ],
            Telemetry = new DynamicPluginTelemetry
            {
                LogFile = "{plugin_dir}/plugin.log"
            }
        };

        var outPath = Path.Combine(targetFolder, "orion_plugin.json");
        File.WriteAllText(outPath, JsonSerializer.Serialize(manifest, JsonOpts));
        return outPath;
    }

    private static void CopyDirRecursive(string src, string dst)
    {
        Directory.CreateDirectory(dst);
        foreach (var file in Directory.GetFiles(src))
            File.Copy(file, Path.Combine(dst, Path.GetFileName(file)), overwrite: true);
        foreach (var sub in Directory.GetDirectories(src))
            CopyDirRecursive(sub, Path.Combine(dst, Path.GetFileName(sub)));
    }
}

/// <summary>
/// Runtime adapter exposing any declarative orion_plugin.json as a first-class Orion Studio backend.
/// </summary>
public sealed class DynamicManifestModBackend(CommunityPluginManifest manifest) : IModBackendPlugin
{
    public string Id => manifest.Id;
    public string DisplayName => manifest.Name;
    public string PrimaryFileExtension => string.IsNullOrWhiteSpace(manifest.PrimaryExtension) ? ".txt" : manifest.PrimaryExtension;
    public string SyntaxHighlightingName => string.IsNullOrWhiteSpace(manifest.SyntaxHighlighting) ? "Luau" : manifest.SyntaxHighlighting;
    public string BuildButtonLabel => string.IsNullOrWhiteSpace(manifest.BuildButtonLabel) ? $"Build ({manifest.Name})" : manifest.BuildButtonLabel;

    public async Task ScaffoldProjectAsync(string projectDir, string modName, string author, CancellationToken ct = default, ProjectTemplateKind template = ProjectTemplateKind.Example)
    {
        Directory.CreateDirectory(projectDir);
        var modId = Regex.Replace(modName.ToLowerInvariant(), @"[^a-z0-9_]", "_").Trim('_');
        if (string.IsNullOrEmpty(modId)) modId = "mod";

        var tpl = manifest.Templates.FirstOrDefault(t =>
                      string.Equals(t.Id, template.ToString(), StringComparison.OrdinalIgnoreCase))
                  ?? manifest.Templates.FirstOrDefault();

        if (tpl is null)
        {
            var srcDir = Path.Combine(projectDir, "source");
            Directory.CreateDirectory(srcDir);
            await File.WriteAllTextAsync(Path.Combine(srcDir, $"{modId}{PrimaryFileExtension}"), $"// {modName} by {author}\n", ct);
            return;
        }

        var rel = Expand(tpl.RelativePath, projectDir, "", "", modId, modName, author).TrimStart('/', '\\');
        var rootFull = Path.GetFullPath(projectDir);
        if (!rootFull.EndsWith(Path.DirectorySeparatorChar)) rootFull += Path.DirectorySeparatorChar;
        var dst = Path.GetFullPath(Path.Combine(rootFull, rel));
        if (!dst.StartsWith(rootFull, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException($"Plugin template path '{rel}' escapes project directory.");
        Directory.CreateDirectory(Path.GetDirectoryName(dst)!);
        var body = Expand(tpl.Content, projectDir, dst, "", modId, modName, author);
        await File.WriteAllTextAsync(dst, body, ct);
    }

    public Task<CliExecutionResult> CheckAsync(OrionProject project, string? activeFilePath, Action<LogSeverity, string>? log, CancellationToken ct = default)
        => RunSpecAsync(manifest.Commands.Check, project, activeFilePath, "", log, ct);

    public Task<CliExecutionResult> TestAsync(OrionProject project, string? activeFilePath, Action<LogSeverity, string>? log, CancellationToken ct = default)
        => RunSpecAsync(manifest.Commands.Test ?? manifest.Commands.Check, project, activeFilePath, "", log, ct);

    public Task<CliExecutionResult> BuildAsync(OrionProject project, Action<LogSeverity, string>? log, CancellationToken ct = default)
        => RunSpecAsync(manifest.Commands.Build, project, null, "", log, ct);

    public Task<CliExecutionResult> InstallAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default)
        => RunSpecAsync(manifest.Commands.Install ?? manifest.Commands.Build, project, null, nmsGameDir, log, ct);

    public Task<CliExecutionResult> LaunchAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default)
        => RunSpecAsync(manifest.Commands.Launch ?? manifest.Commands.Install ?? manifest.Commands.Build, project, null, nmsGameDir, log, ct);

    public string GenerateAssetSnippet(FileMetadataInfo asset, OrionProject? project)
    {
        var raw = string.IsNullOrWhiteSpace(manifest.AssetSnippetTemplate)
            ? "// {engine_class}: {vpath}\n"
            : manifest.AssetSnippetTemplate;
        return raw
            .Replace("{vpath}", asset.NmsVPath, StringComparison.OrdinalIgnoreCase)
            .Replace("{file_name}", asset.FileName, StringComparison.OrdinalIgnoreCase)
            .Replace("{full_path}", asset.FullPath, StringComparison.OrdinalIgnoreCase)
            .Replace("{engine_class}", asset.EngineClass, StringComparison.OrdinalIgnoreCase)
            .Replace("{symbol}", Regex.Replace(asset.FileName, @"[^A-Za-z0-9_]", "_").ToUpperInvariant(), StringComparison.OrdinalIgnoreCase);
    }

    public Task<List<ApiNamespaceItem>> ExtractApiCatalogAsync(CancellationToken ct = default)
    {
        var items = manifest.ApiCatalog.Select(a => new ApiNamespaceItem
        {
            Namespace = string.IsNullOrWhiteSpace(a.Namespace) ? manifest.Name : a.Namespace,
            Signature = a.Signature,
            Snippet = a.Snippet
        }).ToList();
        return Task.FromResult(items);
    }

    private async Task<CliExecutionResult> RunSpecAsync(
        DynamicPluginCommandSpec? spec,
        OrionProject project,
        string? activeFile,
        string nmsGameDir,
        Action<LogSeverity, string>? log,
        CancellationToken ct)
    {
        if (spec is null || string.IsNullOrWhiteSpace(spec.Exe))
            return new CliExecutionResult(0, $"[{manifest.Name}] No command configured for this stage.", "", TimeSpan.Zero);

        var exe = Expand(spec.Exe, project.RootDirectory, activeFile ?? "", nmsGameDir, project.ModId, project.Name, "");
        var args = Expand(spec.Args, project.RootDirectory, activeFile ?? "", nmsGameDir, project.ModId, project.Name, "");
        var cwd = string.IsNullOrWhiteSpace(spec.Cwd)
            ? project.RootDirectory
            : Expand(spec.Cwd, project.RootDirectory, activeFile ?? "", nmsGameDir, project.ModId, project.Name, "");

        log?.Invoke(LogSeverity.Important, $"[{manifest.Name}] Running: {exe} {args}");

        if (spec.Detached)
        {
            var proc = Process.Start(new ProcessStartInfo(exe, args)
            {
                WorkingDirectory = Directory.Exists(cwd) ? cwd : project.RootDirectory,
                UseShellExecute = true,
                CreateNoWindow = false
            });
            return proc is null
                ? new CliExecutionResult(1, "", $"Failed to launch {exe}", TimeSpan.Zero)
                : new CliExecutionResult(0, $"PID {proc.Id}", "", TimeSpan.Zero);
        }

        return await BackendProcessRunner.RunCmdAsync(exe, args, Directory.Exists(cwd) ? cwd : project.RootDirectory, log, ct);
    }

    private string Expand(string input, string projectDir, string activeFile, string nmsDir, string modId, string modName, string author)
    {
        static string SanitizeArg(string val)
            => string.IsNullOrEmpty(val) ? string.Empty : Regex.Replace(val, "[\\r\\n&|<>^;]", "");

        return (input ?? string.Empty)
            .Replace("{project_dir}", SanitizeArg(projectDir), StringComparison.OrdinalIgnoreCase)
            .Replace("{active_file}", SanitizeArg(activeFile), StringComparison.OrdinalIgnoreCase)
            .Replace("{plugin_dir}", manifest.InstallDirectory, StringComparison.OrdinalIgnoreCase)
            .Replace("{nms_dir}", nmsDir, StringComparison.OrdinalIgnoreCase)
            .Replace("{mod_id}", modId, StringComparison.OrdinalIgnoreCase)
            .Replace("{mod_name}", modName, StringComparison.OrdinalIgnoreCase)
            .Replace("{author}", author, StringComparison.OrdinalIgnoreCase);
    }
}
