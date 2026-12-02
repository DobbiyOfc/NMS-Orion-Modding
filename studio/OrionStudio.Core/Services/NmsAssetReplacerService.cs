using System.Text.Json;
using System.Text.Json.Serialization;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public enum NmsReplacementKind
{
    Audio,
    TextureOrDecal,
    Model3D,
    DataOrMbin
}

public sealed class NmsAssetReplacementEntry
{
    [JsonPropertyName("target_vpath")]
    public string TargetVPath { get; set; } = string.Empty;

    [JsonPropertyName("source_file")]
    public string SourceFileName { get; set; } = string.Empty;

    [JsonPropertyName("kind")]
    public string Kind { get; set; } = "Asset";

    [JsonPropertyName("updated_utc")]
    public DateTime UpdatedUtc { get; set; } = DateTime.UtcNow;
}

public sealed record NmsAssetReplacementResult(
    bool Success,
    string OutputPath,
    string Message);

public sealed class NmsAssetReplacerService
{
    private static readonly JsonSerializerOptions JsonOpts = new() { WriteIndented = true };
    private readonly AudioConversionService _audio;
    private readonly ModelConverterService _model;

    public NmsAssetReplacerService(AudioConversionService audio, ModelConverterService model)
    {
        _audio = audio;
        _model = model;
    }

    public static NmsReplacementKind DetectKind(string targetVPath)
    {
        var norm = (targetVPath ?? string.Empty).Replace('\\', '/').Trim().ToLowerInvariant();
        if (norm.EndsWith(".wem") || norm.EndsWith(".bnk"))
            return NmsReplacementKind.Audio;
        if (norm.EndsWith(".dds"))
            return NmsReplacementKind.TextureOrDecal;
        if (norm.EndsWith(".scene.mbin") || norm.EndsWith(".geometry.mbin.pc") || norm.EndsWith(".material.mbin"))
            return NmsReplacementKind.Model3D;
        return NmsReplacementKind.DataOrMbin;
    }

    public static string NormalizeVPath(string targetVPath)
        => (targetVPath ?? string.Empty).Replace('\\', '/').Trim().TrimStart('/');

    public static string DescribePlan(string targetVPath, string sourceFilePath)
    {
        var vpath = NormalizeVPath(targetVPath);
        if (string.IsNullOrWhiteSpace(vpath))
            return "Step 1: Pick any No Man's Sky asset from PCBANKS (or enter its virtual path).";

        var kind = DetectKind(vpath);
        var srcName = string.IsNullOrWhiteSpace(sourceFilePath) ? "<your file>" : Path.GetFileName(sourceFilePath);
        var srcExt = Path.GetExtension(sourceFilePath ?? string.Empty).ToLowerInvariant();

        return kind switch
        {
            NmsReplacementKind.Audio => srcExt == ".wem"
                ? $"'{srcName}' is already .WEM and will be copied to {vpath} inside your mod."
                : $"'{srcName}' ({srcExt}) will be converted via FFmpeg + wav2wem into Wwise .WEM and placed at {vpath}.",

            NmsReplacementKind.TextureOrDecal => srcExt == ".dds"
                ? $"'{srcName}' is already .DDS and will be copied to {vpath} inside your mod."
                : $"'{srcName}' ({srcExt}) will be converted to NMS .DDS ({InferDdsKind(vpath)}) and placed at {vpath}.",

            NmsReplacementKind.Model3D => srcExt is ".mbin" or ".pc"
                ? $"'{srcName}' will be copied directly to {vpath} inside your mod."
                : $"'{srcName}' ({srcExt}) will be converted to NMS 3D (.SCENE.MBIN + Geometry + Material + DDS) and mapped to {vpath}.",

            _ => srcExt is ".exml" or ".mxml"
                ? $"'{srcName}' will be compiled to .MBIN via OrionMBIN and placed at {vpath}."
                : $"'{srcName}' will be copied directly to {vpath} inside your mod."
        };
    }

    public static string InferDdsKind(string targetVPath)
    {
        var upper = (targetVPath ?? string.Empty).ToUpperInvariant();
        if (upper.Contains("NORMAL") || upper.Contains("_N.")) return "normal";
        if (upper.Contains("MASKS") || upper.Contains("_M.")) return "masks";
        return "diffuse";
    }

    public List<NmsAssetReplacementEntry> LoadReplacements(string projectRoot)
    {
        if (string.IsNullOrWhiteSpace(projectRoot) || !Directory.Exists(projectRoot))
            return [];

        var regPath = Path.Combine(projectRoot, "orion_replacements.json");
        if (!File.Exists(regPath)) return [];
        try
        {
            return JsonSerializer.Deserialize<List<NmsAssetReplacementEntry>>(File.ReadAllText(regPath)) ?? [];
        }
        catch
        {
            return [];
        }
    }

    public void SaveReplacements(string projectRoot, IEnumerable<NmsAssetReplacementEntry> entries)
    {
        var regPath = Path.Combine(projectRoot, "orion_replacements.json");
        File.WriteAllText(regPath, JsonSerializer.Serialize(entries.ToList(), JsonOpts));
    }

    public async Task<NmsAssetReplacementResult> ReplaceAssetAsync(
        string projectRoot,
        string targetVPath,
        string sourceFilePath,
        int textureSize = 1024,
        Action<LogSeverity, string>? onLog = null,
        CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(projectRoot) || !Directory.Exists(projectRoot))
            return new(false, string.Empty, "Open or create a mod project first.");

        var normVPath = NormalizeVPath(targetVPath);
        if (string.IsNullOrWhiteSpace(normVPath))
            return new(false, string.Empty, "Target NMS asset path is required.");

        if (string.IsNullOrWhiteSpace(sourceFilePath) || !File.Exists(sourceFilePath))
            return new(false, string.Empty, $"Source file not found: {sourceFilePath}");

        var destPath = Path.Combine(projectRoot, normVPath.Replace('/', Path.DirectorySeparatorChar));
        var destDir = Path.GetDirectoryName(destPath);
        if (!string.IsNullOrWhiteSpace(destDir))
            Directory.CreateDirectory(destDir);

        var kind = DetectKind(normVPath);
        var srcExt = Path.GetExtension(sourceFilePath).ToLowerInvariant();
        onLog?.Invoke(LogSeverity.Important, $"[Replacer] Replacing {normVPath} with {Path.GetFileName(sourceFilePath)}...");

        switch (kind)
        {
            case NmsReplacementKind.Audio:
                if (srcExt == ".wem" || srcExt == ".bnk")
                {
                    File.Copy(sourceFilePath, destPath, overwrite: true);
                }
                else
                {
                    var res = await _audio.ConvertAudioToWemAsync(sourceFilePath, destPath, quality: 4, ct: ct);
                    if (!res.Success)
                        return new(false, string.Empty, res.Message);
                }
                break;

            case NmsReplacementKind.TextureOrDecal:
                if (srcExt == ".dds")
                {
                    File.Copy(sourceFilePath, destPath, overwrite: true);
                }
                else
                {
                    var ddsKind = InferDdsKind(normVPath);
                    var res = await _model.ConvertTextureToDdsAsync(sourceFilePath, destPath, ddsKind, textureSize, onLog, ct);
                    if (res.ExitCode != 0 || !File.Exists(destPath))
                        return new(false, string.Empty, $"Texture conversion failed: {res.StdErr}".Trim());
                }
                break;

            case NmsReplacementKind.Model3D:
                if (srcExt is ".mbin" or ".pc")
                {
                    File.Copy(sourceFilePath, destPath, overwrite: true);
                }
                else
                {
                    var stageDir = Path.Combine(Path.GetTempPath(), "orion_replace_3d_" + Guid.NewGuid().ToString("N")[..8]);
                    Directory.CreateDirectory(stageDir);
                    try
                    {
                        var modelSlug = Path.GetFileNameWithoutExtension(normVPath).Replace(".SCENE", "", StringComparison.OrdinalIgnoreCase);
                        var job = new ModelConversionJob
                        {
                            SourceModelPath = sourceFilePath,
                            ModelId = modelSlug,
                            DisplayName = modelSlug,
                            TextureSize = textureSize,
                            MakeBuildable = false
                        };
                        var res = await _model.ConvertToNmsAsync(job, stageDir, onLog, ct);
                        if (res.ExitCode != 0)
                            return new(false, string.Empty, $"3D conversion failed: {res.StdErr}".Trim());

                        // Copy generated TEXTURES/ into project root so material texture refs resolve
                        var stageTex = Path.Combine(stageDir, "TEXTURES");
                        if (Directory.Exists(stageTex))
                            CopyDirectoryContents(stageTex, Path.Combine(projectRoot, "TEXTURES"));

                        var stageScene = Directory.GetFiles(stageDir, "*.SCENE.MBIN", SearchOption.AllDirectories).FirstOrDefault();
                        if (string.IsNullOrEmpty(stageScene))
                            return new(false, string.Empty, "3D conversion succeeded but no .SCENE.MBIN was produced.");

                        File.Copy(stageScene, destPath, overwrite: true);
                        var stageSceneDir = Path.GetDirectoryName(stageScene)!;
                        var targetSceneDir = Path.GetDirectoryName(destPath)!;
                        foreach (var companion in Directory.GetFiles(stageSceneDir, "*.*", SearchOption.AllDirectories))
                        {
                            if (companion.Equals(stageScene, StringComparison.OrdinalIgnoreCase)) continue;
                            var rel = Path.GetRelativePath(stageSceneDir, companion);
                            var dst = Path.Combine(targetSceneDir, rel);
                            Directory.CreateDirectory(Path.GetDirectoryName(dst)!);
                            File.Copy(companion, dst, overwrite: true);
                        }
                    }
                    finally
                    {
                        try { Directory.Delete(stageDir, recursive: true); } catch { }
                    }
                }
                break;

            default:
                if ((srcExt is ".exml" or ".mxml") && normVPath.EndsWith(".mbin", StringComparison.OrdinalIgnoreCase))
                {
                    var res = await _model.CompileMxmlAsync(sourceFilePath, destPath, onLog, ct);
                    if (res.ExitCode != 0 || !File.Exists(destPath))
                        return new(false, string.Empty, $"MXML compile failed: {res.StdErr}".Trim());
                }
                else
                {
                    File.Copy(sourceFilePath, destPath, overwrite: true);
                }
                break;
        }

        var entries = LoadReplacements(projectRoot)
            .Where(e => !e.TargetVPath.Equals(normVPath, StringComparison.OrdinalIgnoreCase))
            .ToList();
        entries.Add(new NmsAssetReplacementEntry
        {
            TargetVPath = normVPath,
            SourceFileName = Path.GetFileName(sourceFilePath),
            Kind = kind.ToString(),
            UpdatedUtc = DateTime.UtcNow
        });
        SaveReplacements(projectRoot, entries);

        onLog?.Invoke(LogSeverity.Success, $"[Replacer] Replaced {normVPath} -> {destPath}");
        return new(true, destPath, $"Replaced {normVPath} successfully! Ready to test/install.");
    }

    public bool RevertReplacement(string projectRoot, string targetVPath)
    {
        if (string.IsNullOrWhiteSpace(projectRoot) || !Directory.Exists(projectRoot))
            return false;

        var normVPath = NormalizeVPath(targetVPath);
        var destPath = Path.Combine(projectRoot, normVPath.Replace('/', Path.DirectorySeparatorChar));
        if (File.Exists(destPath))
        {
            try { File.Delete(destPath); } catch { return false; }
        }

        var entries = LoadReplacements(projectRoot)
            .Where(e => !e.TargetVPath.Equals(normVPath, StringComparison.OrdinalIgnoreCase))
            .ToList();
        SaveReplacements(projectRoot, entries);
        return true;
    }

    private static void CopyDirectoryContents(string srcDir, string dstDir)
    {
        Directory.CreateDirectory(dstDir);
        foreach (var file in Directory.GetFiles(srcDir))
            File.Copy(file, Path.Combine(dstDir, Path.GetFileName(file)), overwrite: true);
        foreach (var sub in Directory.GetDirectories(srcDir))
            CopyDirectoryContents(sub, Path.Combine(dstDir, Path.GetFileName(sub)));
    }
}
