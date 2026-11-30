using System.Text;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using OrionStudio.Core.Models;
using OrionStudio.Core.Plugins;

namespace OrionStudio.Core.Services;

public sealed record MbinPatchResult(
    bool Ok,
    string PropertyName,
    string PropertyValue,
    string TemplateName,
    IReadOnlyList<string> PrecedingKeys,
    string GeneratedCode);

/// <summary>
/// Generates backend-specific code patches (AMUMSS Lua, NMSMB C#, NMS.py, Orion Luau)
/// from an inspected MXML/EXML document and scans projects for modified MBIN VPaths.
/// </summary>
public sealed class MbinPatchGeneratorService
{
    public MbinPatchResult GeneratePatchFromMxmlLine(
        string mxmlText,
        int oneBasedLine,
        string mbinVPath,
        string backendId)
    {
        if (string.IsNullOrWhiteSpace(mxmlText))
            return new(false, "", "", "", [], "// Empty MXML content.");

        var lines = mxmlText.Replace("\r\n", "\n").Split('\n');
        var idx = Math.Clamp(oneBasedLine - 1, 0, Math.Max(0, lines.Length - 1));
        var targetLine = lines[idx].Trim();

        // Try to find nearest <Property name="..." value="..."> on or around cursor line
        var propMatch = Regex.Match(targetLine, "<Property\\s+name=\"([^\"]+)\"(?:\\s+value=\"([^\"]*)\")?");
        if (!propMatch.Success)
        {
            return new(false, "", "", "", [],
                "// Place the cursor on a <Property name=\"...\" value=\"...\" /> line in the MBIN/EXML viewer and try again.");
        }

        var propName = propMatch.Groups[1].Value;
        var propValue = propMatch.Groups[2].Success ? propMatch.Groups[2].Value : "";
        var templateName = ExtractTemplateName(mxmlText) ?? "GcUnknown";
        var preceding = ExtractPrecedingKeys(lines, idx);

        var normVPath = (mbinVPath ?? "").Replace('\\', '/').TrimStart('/');
        if (string.IsNullOrWhiteSpace(normVPath))
            normVPath = $"{templateName.TrimStart('c').ToUpperInvariant()}.GLOBAL.MBIN";

        var code = backendId.ToLowerInvariant() switch
        {
            ProjectBackendResolver.AmumssLua => BuildAmumssSnippet(normVPath, preceding, propName, propValue),
            ProjectBackendResolver.NmsPy => BuildNmsPySnippet(normVPath, templateName, preceding, propName, propValue),
            _ => BuildOrionLuauSnippet(normVPath, propName, propValue)
        };

        return new(true, propName, propValue, templateName, preceding, code);
    }

    public HashSet<string> ScanProjectModifiedVPaths(OrionProject? project)
    {
        var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (project is null || !Directory.Exists(project.RootDirectory))
            return set;

        try
        {
            foreach (var file in Directory.EnumerateFiles(project.RootDirectory, "*.*", SearchOption.AllDirectories))
            {
                var ext = Path.GetExtension(file).ToLowerInvariant();
                if (ext is not (".lua" or ".cs" or ".py" or ".luau" or ".json")) continue;
                var text = File.ReadAllText(file);
                foreach (Match m in Regex.Matches(text, @"([A-Za-z0-9_/\\]+\.MBIN)", RegexOptions.IgnoreCase))
                    set.Add(m.Groups[1].Value.Replace('\\', '/').TrimStart('/'));
            }
        }
        catch { /* ignore unreadable files */ }

        return set;
    }

    private static string? ExtractTemplateName(string mxmlText)
    {
        var m = Regex.Match(mxmlText, "<Data\\s+template=\"([^\"]+)\"");
        return m.Success ? m.Groups[1].Value : null;
    }

    private static List<string> ExtractPrecedingKeys(string[] lines, int targetIdx)
    {
        // Track open <Property name="..."> tags by indentation/nesting up to targetIdx
        var stack = new Stack<string>();
        for (int i = 0; i < targetIdx; i++)
        {
            var trimmed = lines[i].Trim();
            if (trimmed.StartsWith("</Property>", StringComparison.Ordinal))
            {
                if (stack.Count > 0) stack.Pop();
                continue;
            }
            if (trimmed.StartsWith("<Property ", StringComparison.Ordinal) && !trimmed.EndsWith("/>", StringComparison.Ordinal))
            {
                var m = Regex.Match(trimmed, "<Property\\s+name=\"([^\"]+)\"");
                if (m.Success) stack.Push(m.Groups[1].Value);
            }
        }
        return stack.Reverse().ToList();
    }

    private static string BuildAmumssSnippet(string vpath, IReadOnlyList<string> preceding, string propName, string propValue)
    {
        var sb = new StringBuilder();
        sb.AppendLine("{");
        sb.AppendLine($"    [\"MBIN_FILE_SOURCE\"] = \"{vpath}\",");
        sb.AppendLine("    [\"EXML_CHANGE_TABLE\"] = {");
        sb.AppendLine("        {");
        if (preceding.Count > 0)
        {
            var keys = string.Join(", ", preceding.Select(k => $"\"{k}\""));
            sb.AppendLine($"            [\"PRECEDING_KEY_WORDS\"] = {{ {keys} }},");
        }
        sb.AppendLine("            [\"VALUE_CHANGE_TABLE\"] = {");
        sb.AppendLine($"                {{\"{propName}\", \"{propValue}\"}}");
        sb.AppendLine("            }");
        sb.AppendLine("        }");
        sb.AppendLine("    }");
        sb.Append('}');
        return sb.ToString();
    }

    private static string BuildNmsmbSnippet(string vpath, string templateName, IReadOnlyList<string> preceding, string propName, string propValue)
    {
        var csType = templateName.StartsWith('c') && templateName.Length > 1 ? templateName[1..] : templateName;
        var valLiteral = FormatCSharpValue(propValue);
        var pathComment = preceding.Count > 0 ? $" // path: {string.Join(" -> ", preceding)}" : "";
        return $"var mbin = ExtractMbin<{csType}>(\"{vpath}\");{pathComment}\n" +
               $"mbin.{propName} = {valLiteral};";
    }

    private static string BuildNmsPySnippet(string vpath, string templateName, IReadOnlyList<string> preceding, string propName, string propValue)
    {
        var pyType = templateName.StartsWith('c') && templateName.Length > 1 ? templateName[1..] : templateName;
        var pathComment = preceding.Count > 0 ? $" ({string.Join(" -> ", preceding)})" : "";
        return $"# NMS.py reference: {vpath}{pathComment}\n" +
               $"# Struct: {pyType} | Field: {propName} (vanilla={propValue})";
    }

    private static string BuildOrionLuauSnippet(string vpath, string propName, string propValue)
    {
        var num = double.TryParse(propValue, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out _);
        var formatted = num ? propValue : $"\"{propValue}\"";
        return $"-- Orion Data Delta ({vpath})\n" +
               $"{{\n  \"target\": \"{vpath}\",\n  \"set\": {{ \"{propName}\": {formatted} }}\n}}";
    }

    private static string FormatCSharpValue(string raw)
    {
        if (string.Equals(raw, "True", StringComparison.OrdinalIgnoreCase)) return "true";
        if (string.Equals(raw, "False", StringComparison.OrdinalIgnoreCase)) return "false";
        if (int.TryParse(raw, out _)) return raw;
        if (double.TryParse(raw, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out _))
            return $"{raw}f";
        return $"\"{raw}\"";
    }
}
