using System.Text.Json;

namespace OrionStudio.Core.Services;

public sealed record ApiCapabilityDiagnostic(
    string Name,
    string Kind,          // "Namespace" or "Service"
    string Tier,          // "stable", "experimental", "unsafe"
    string? RequiredPermission,
    bool IsAvailable,
    string Reason);

/// <summary>
/// Reads api/api-schema.json and explains why a given Orion API service or namespace
/// is available, experimental, or blocked for a mod's current permissions &amp; runtime version (API2).
/// </summary>
public sealed class CapabilityInspectorService
{
    public List<ApiCapabilityDiagnostic> Inspect(
        string schemaJsonPath,
        IEnumerable<string> approvedPermissions,
        string modApiVersion = "1.0",
        bool allowExperimental = true)
    {
        if (!File.Exists(schemaJsonPath))
            throw new FileNotFoundException("api-schema.json not found", schemaJsonPath);

        var approved = approvedPermissions.ToHashSet(StringComparer.Ordinal);
        bool apiCompatible = IsMajorOne(modApiVersion);
        var results = new List<ApiCapabilityDiagnostic>();

        using var doc = JsonDocument.Parse(File.ReadAllText(schemaJsonPath));
        var root = doc.RootElement;

        if (root.TryGetProperty("namespaces", out var nsObj))
        {
            foreach (var prop in nsObj.EnumerateObject())
            {
                var tier = prop.Value.TryGetProperty("tier", out var t) ? t.GetString() ?? "experimental" : "experimental";
                var perm = prop.Value.TryGetProperty("permission", out var p) && p.ValueKind == JsonValueKind.String
                    ? p.GetString()
                    : null;

                var (avail, reason) = EvaluateAccess(tier, perm, approved, apiCompatible, allowExperimental);
                results.Add(new ApiCapabilityDiagnostic(prop.Name, "Namespace", tier, perm, avail, reason));
            }
        }

        if (root.TryGetProperty("services", out var svcObj))
        {
            foreach (var prop in svcObj.EnumerateObject())
            {
                var tier = prop.Value.TryGetProperty("tier", out var t) ? t.GetString() ?? "experimental" : "experimental";
                var perm = prop.Value.TryGetProperty("permission", out var p) && p.ValueKind == JsonValueKind.String
                    ? p.GetString()
                    : null;

                var normalizedPerm = NormalizeServicePermission(perm);
                var (avail, reason) = EvaluateAccess(tier, normalizedPerm, approved, apiCompatible, allowExperimental);
                results.Add(new ApiCapabilityDiagnostic(prop.Name, "Service", tier, normalizedPerm, avail, reason));
            }
        }

        return results;
    }

    private static string? NormalizeServicePermission(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw) || raw.StartsWith("none", StringComparison.OrdinalIgnoreCase))
            return null;
        return raw;
    }

    private static bool IsMajorOne(string ver)
    {
        if (string.IsNullOrWhiteSpace(ver)) return false;
        var dot = ver.IndexOf('.');
        if (dot <= 0) return false;
        return int.TryParse(ver[..dot], out var major) && major == 1;
    }

    private static (bool Available, string Reason) EvaluateAccess(
        string tier,
        string? requiredPerm,
        HashSet<string> approved,
        bool apiCompatible,
        bool allowExperimental)
    {
        if (!apiCompatible)
            return (false, "Incompatible api_version (OrionCore @orion/v1 supports 1.x only).");

        if (tier == "experimental" && !allowExperimental)
            return (false, "Experimental tier is disabled; enable opt-in experimental APIs in project settings.");

        if (!string.IsNullOrWhiteSpace(requiredPerm))
        {
            // Check exact permission tokens such as unsafe.hooks / unsafe.memory
            var tokens = new[] { "unsafe.hooks", "unsafe.memory", "native.extension" }
                .Where(tok => requiredPerm.Contains(tok, StringComparison.Ordinal))
                .ToList();

            if (tokens.Count > 0 && !tokens.Any(approved.Contains))
                return (false, $"Blocked: requires manifest permission '{string.Join(" or ", tokens)}' approved in Mod Guard.");
        }

        return (true, tier == "stable"
            ? "Available (Stable tier)."
            : tier == "experimental"
                ? "Available (Experimental tier — validate after NMS updates)."
                : "Available (Unsafe tier approved).");
    }
}
