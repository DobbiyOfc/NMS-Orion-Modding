using System.Text.Json.Serialization;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.Plugins;

public sealed class PluginInstallManifest
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("repo_url")]
    public string RepoUrl { get; set; } = string.Empty;

    [JsonPropertyName("installed_tag")]
    public string InstalledTag { get; set; } = string.Empty;

    [JsonPropertyName("installed_sha")]
    public string InstalledSha { get; set; } = string.Empty;

    [JsonPropertyName("bridge_version")]
    public string BridgeVersion { get; set; } = "1.0";

    [JsonPropertyName("linked_path")]
    public string LinkedPath { get; set; } = string.Empty;

    [JsonPropertyName("last_checked_utc")]
    public DateTime LastCheckedUtc { get; set; } = DateTime.UtcNow;
}

public sealed class PluginPrerequisiteStatus
{
    public string Name { get; init; } = string.Empty;
    public bool IsSatisfied { get; init; }
    public string Details { get; init; } = string.Empty;
    public string AutoInstallHint { get; init; } = string.Empty;
    public string StatusBadge => IsSatisfied ? "✓ Installed" : "⬇ Missing (Auto-Install)";
}

public sealed record GitHubUpdateCheckResult(
    bool HasUpdate,
    string LatestTag,
    string DownloadUrl,
    string Message);

public interface IModBackendPlugin
{
    string Id { get; }
    string DisplayName { get; }
    string PrimaryFileExtension { get; }
    string SyntaxHighlightingName { get; }
    string BuildButtonLabel { get; }

    Task ScaffoldProjectAsync(string projectDir, string modName, string author, CancellationToken ct = default, ProjectTemplateKind template = ProjectTemplateKind.Example);
    Task<CliExecutionResult> BuildAsync(OrionProject project, Action<LogSeverity, string>? log, CancellationToken ct = default);
    Task<CliExecutionResult> InstallAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default);
    Task<CliExecutionResult> LaunchAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default);
    string GenerateAssetSnippet(FileMetadataInfo asset, OrionProject? project);
    Task<List<ApiNamespaceItem>> ExtractApiCatalogAsync(CancellationToken ct = default);
}

/// <summary>
/// Non-destructive semantic anchor patcher that saves a .orion_orig backup
/// and injects idempotent ORION_BRIDGE_START / ORION_BRIDGE_END hooks so
/// community plugins can be safely re-integrated after GitHub updates.
/// </summary>
public static class SemanticAnchorPatcher
{
    public const string StartMarker = "ORION_BRIDGE_START";
    public const string EndMarker = "ORION_BRIDGE_END";

    public static bool HasOrionBridge(string filePath)
    {
        if (!File.Exists(filePath)) return false;
        var text = File.ReadAllText(filePath);
        return text.Contains(StartMarker, StringComparison.Ordinal) &&
               text.Contains(EndMarker, StringComparison.Ordinal);
    }

    public static (bool Applied, string Message) ApplyAnchorPatch(
        string filePath,
        string anchorText,
        string patchBody,
        bool insertBefore = true,
        string commentPrefix = "#")
    {
        if (!File.Exists(filePath))
            return (false, $"Target file not found: {filePath}");

        var origBackup = filePath + ".orion_orig";
        var content = File.ReadAllText(filePath);

        if (!File.Exists(origBackup) && !content.Contains(StartMarker, StringComparison.Ordinal))
            File.Copy(filePath, origBackup, overwrite: false);

        // Strip existing Orion bridge block if re-applying
        content = StripExistingBridge(content);

        var idx = content.IndexOf(anchorText, StringComparison.OrdinalIgnoreCase);
        if (idx < 0)
            return (false, $"Anchor '{anchorText}' not found in {Path.GetFileName(filePath)} (wrapper fallback active).");

        var block = $"{commentPrefix} {StartMarker}\n{patchBody.TrimEnd()}\n{commentPrefix} {EndMarker}\n";
        var updated = insertBefore
            ? content[..idx] + block + content[idx..]
            : content[..(idx + anchorText.Length)] + "\n" + block + content[(idx + anchorText.Length)..];

        File.WriteAllText(filePath, updated);
        return (true, $"Applied reversible Orion bridge patch to {Path.GetFileName(filePath)}.");
    }

    public static bool RestoreOriginal(string filePath)
    {
        var origBackup = filePath + ".orion_orig";
        if (!File.Exists(origBackup)) return false;
        File.Copy(origBackup, filePath, overwrite: true);
        return true;
    }

    private static string StripExistingBridge(string content)
    {
        var startIdx = content.IndexOf(StartMarker, StringComparison.Ordinal);
        if (startIdx < 0) return content;
        var lineStart = content.LastIndexOf('\n', startIdx);
        lineStart = lineStart < 0 ? 0 : lineStart + 1;

        var endIdx = content.IndexOf(EndMarker, startIdx, StringComparison.Ordinal);
        if (endIdx < 0) return content;
        var lineEnd = content.IndexOf('\n', endIdx);
        lineEnd = lineEnd < 0 ? content.Length : lineEnd + 1;

        return content[..lineStart] + content[lineEnd..];
    }
}
