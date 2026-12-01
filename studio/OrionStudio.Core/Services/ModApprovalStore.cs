using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace OrionStudio.Core.Services;

public sealed record ModApprovalRecord(
    [property: JsonPropertyName("mod_id")] string ModId,
    [property: JsonPropertyName("package_sha256")] string PackageSha256,
    [property: JsonPropertyName("api_version")] string ApiVersion,
    [property: JsonPropertyName("approved_capabilities")] List<string> ApprovedCapabilities,
    [property: JsonPropertyName("approved_at_utc")] string ApprovedAtUtc);

public sealed record ModApprovalsFile(
    [property: JsonPropertyName("schema_version")] string SchemaVersion,
    [property: JsonPropertyName("approvals")] List<ModApprovalRecord> Approvals);

public sealed record ModGuardPackageInspection(
    string ModId,
    string PackageSha256,
    string ApiVersion,
    string Category, // "Data-Only (Zero Runtime)", "Orion Luau (Requires OrionCore)", "Hybrid (Data + OrionCore)"
    List<string> RequestedPermissions,
    bool IsSigned,
    string PublisherPubKey,
    bool IsApprovedForCurrentHash,
    string SandboxWarningBanner);

/// <summary>
/// Manages hash-bound capability approvals and explicit native-process sandbox warnings
/// for Mod Guard in Orion Studio (S2, S4, S7, K2).
/// </summary>
public sealed class ModApprovalStore
{
    private static readonly JsonSerializerOptions JsonOpts = new() { WriteIndented = true };

    public static string ResolveApprovalsPath(string? overridePath = null)
    {
        if (!string.IsNullOrWhiteSpace(overridePath))
            return overridePath;
        var envPath = Environment.GetEnvironmentVariable("ORION_APPROVALS_PATH");
        if (!string.IsNullOrWhiteSpace(envPath))
            return envPath;
        var localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        return Path.Combine(localApp, "OrionNLM", "mod_approvals.json");
    }

    public static string ComputeFileSha256(string filePath)
    {
        using var stream = File.OpenRead(filePath);
        var hash = SHA256.HashData(stream);
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    public static string BuildSandboxWarning(IEnumerable<string> permissions)
    {
        var perms = permissions.ToHashSet(StringComparer.OrdinalIgnoreCase);
        if (perms.Contains("native.extension"))
        {
            return "CRITICAL SANDBOX NOTICE: 'native.extension' grants full native NMS.exe process access with no VM isolation. Only approve signed or trusted packages.";
        }
        if (perms.Contains("unsafe.memory") || perms.Contains("unsafe.hooks"))
        {
            return "SANDBOX WARNING: 'unsafe.memory' / 'unsafe.hooks' operate directly on live NMS.exe memory and hooks outside the standard Luau sandbox.";
        }
        return "Standard Luau Sandbox: memory-bounded, CPU-budgeted, no raw process memory or native DLL access.";
    }

    public static string ClassifyModCategory(string? profile, bool hasLuauEntry, bool hasDataFiles)
    {
        var p = (profile ?? string.Empty).Trim().ToLowerInvariant();
        if (p is "patch" or "asset" or "data" or "data-only" || (!hasLuauEntry && hasDataFiles))
            return "Data-Only (Zero Runtime)";
        if (p == "hybrid" || (hasLuauEntry && hasDataFiles))
            return "Hybrid (Data + OrionCore)";
        return "Orion Luau (Requires OrionCore)";
    }

    public ModApprovalsFile Load(string? approvalsPath = null)
    {
        var path = ResolveApprovalsPath(approvalsPath);
        if (!File.Exists(path))
            return new ModApprovalsFile("1.0.0", new List<ModApprovalRecord>());

        var json = File.ReadAllText(path, Encoding.UTF8);
        return JsonSerializer.Deserialize<ModApprovalsFile>(json)
               ?? new ModApprovalsFile("1.0.0", new List<ModApprovalRecord>());
    }

    public void SaveApproval(
        string modId,
        string packageSha256,
        string apiVersion,
        IEnumerable<string> capabilities,
        string? approvalsPath = null)
    {
        var path = ResolveApprovalsPath(approvalsPath);
        var dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(dir))
            Directory.CreateDirectory(dir);

        var file = Load(path);
        var caps = capabilities.Distinct(StringComparer.Ordinal).OrderBy(c => c, StringComparer.Ordinal).ToList();
        var updated = file.Approvals
            .Where(a => !string.Equals(a.ModId, modId, StringComparison.Ordinal))
            .ToList();

        updated.Add(new ModApprovalRecord(
            modId,
            packageSha256.ToLowerInvariant(),
            apiVersion,
            caps,
            DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")));

        var next = new ModApprovalsFile("1.0.0", updated);
        File.WriteAllText(path, JsonSerializer.Serialize(next, JsonOpts) + "\n", Encoding.UTF8);
    }

    public bool IsApproved(string modId, string packageSha256, string apiVersion, IEnumerable<string> requiredCapabilities, string? approvalsPath = null)
    {
        var req = requiredCapabilities.ToList();
        if (req.Count == 0)
            return true;

        var file = Load(approvalsPath);
        var rec = file.Approvals.FirstOrDefault(a =>
            string.Equals(a.ModId, modId, StringComparison.Ordinal) &&
            string.Equals(a.PackageSha256, packageSha256, StringComparison.OrdinalIgnoreCase) &&
            string.Equals(a.ApiVersion, apiVersion, StringComparison.Ordinal));

        if (rec is null)
            return false;

        return req.All(r => rec.ApprovedCapabilities.Contains(r, StringComparer.Ordinal));
    }

    public ModGuardPackageInspection InspectPackage(string orionModPath, string? approvalsPath = null)
    {
        var sha = ComputeFileSha256(orionModPath);
        using var zip = ZipFile.OpenRead(orionModPath);
        var manifestEntry = zip.GetEntry("manifest.json")
                            ?? throw new InvalidDataException($"Missing manifest.json in {orionModPath}");
        using var reader = new StreamReader(manifestEntry.Open(), Encoding.UTF8);
        using var doc = JsonDocument.Parse(reader.ReadToEnd());
        var root = doc.RootElement;

        var modId = root.TryGetProperty("id", out var idEl) ? idEl.GetString() ?? "" : "";
        var apiVer = root.TryGetProperty("api_version", out var avEl) ? avEl.GetString() ?? "1.0" : "1.0";
        var profile = root.TryGetProperty("profile", out var prEl) ? prEl.GetString() : "luau";
        var pubKey = root.TryGetProperty("publisher_pubkey", out var pkEl) ? pkEl.GetString() ?? "" : "";
        var sig = root.TryGetProperty("signature", out var sgEl) ? sgEl.GetString() ?? "" : "";

        var perms = new List<string>();
        if (root.TryGetProperty("permissions", out var permsEl) && permsEl.ValueKind == JsonValueKind.Array)
        {
            foreach (var p in permsEl.EnumerateArray())
            {
                if (p.ValueKind == JsonValueKind.String && p.GetString() is { } s)
                    perms.Add(s);
            }
        }

        bool hasLuau = zip.Entries.Any(e => e.FullName.EndsWith(".luauc", StringComparison.OrdinalIgnoreCase));
        bool hasData = zip.Entries.Any(e => e.FullName.StartsWith("assets/", StringComparison.OrdinalIgnoreCase));
        var category = ClassifyModCategory(profile, hasLuau, hasData);
        var approved = IsApproved(modId, sha, apiVer, perms, approvalsPath);

        return new ModGuardPackageInspection(
            modId,
            sha,
            apiVer,
            category,
            perms,
            !string.IsNullOrEmpty(pubKey) && !string.IsNullOrEmpty(sig),
            pubKey,
            approved,
            BuildSandboxWarning(perms));
    }
}
