using System.Collections.Concurrent;
using System.Security.Cryptography;
using System.Text;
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
    private readonly OrionCliService? _cli;
    private readonly StudioSettingsService? _settings;
    private readonly ConcurrentDictionary<string, WemAudioSpec?> _wemProbeCache = new(StringComparer.OrdinalIgnoreCase);

    public NmsAssetReplacerService(
        AudioConversionService audio,
        ModelConverterService model,
        OrionCliService? cli = null,
        StudioSettingsService? settings = null)
    {
        _audio = audio;
        _model = model;
        _cli = cli;
        _settings = settings;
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

    public static string DescribePlan(
        string targetVPath,
        string sourceFilePath,
        WemAudioSpec? targetAudioSpec = null,
        WemAudioSpec? sourceAudioSpec = null)
    {
        var vpath = NormalizeVPath(targetVPath);
        if (string.IsNullOrWhiteSpace(vpath))
            return "Step 1: Pick any No Man's Sky asset from PCBANKS (or enter its virtual path).";

        var kind = DetectKind(vpath);
        var srcName = string.IsNullOrWhiteSpace(sourceFilePath) ? "<your file>" : Path.GetFileName(sourceFilePath);
        var srcExt = Path.GetExtension(sourceFilePath ?? string.Empty).ToLowerInvariant();

        if (kind == NmsReplacementKind.Audio)
        {
            if (vpath.EndsWith(".bnk", StringComparison.OrdinalIgnoreCase))
            {
                return srcExt == ".bnk"
                    ? $"'{srcName}' (.BNK SoundBank) will be validated (BKHD header) and copied to {vpath}."
                    : $"⚠ '{vpath}' is a Wwise .BNK SoundBank container, not a single .WEM stream. Replace individual .WEM files instead (or provide a .BNK file).";
            }

            if (targetAudioSpec is { IsValidRiff: true })
            {
                var targetDesc = $"{targetAudioSpec.ChannelLabel}, {targetAudioSpec.SampleRate:N0} Hz" +
                                 (targetAudioSpec.HasLoopPoints ? ", Looping" : string.Empty);

                if (srcExt == ".wem")
                {
                    if (sourceAudioSpec is { IsValidRiff: true } &&
                        (sourceAudioSpec.Channels != targetAudioSpec.Channels || sourceAudioSpec.SampleRate != targetAudioSpec.SampleRate))
                    {
                        return $"⚠ Auto-fix: '{srcName}' ({sourceAudioSpec.ChannelLabel}, {sourceAudioSpec.SampleRate:N0} Hz) differs from original NMS WEM ({targetDesc}) and will be re-encoded to match & prevent crashes.";
                    }
                    return $"'{srcName}' (.WEM) will be validated against original NMS WEM ({targetDesc}) and placed at {vpath}.";
                }

                return $"'{srcName}' ({srcExt}) will be converted into Wwise .WEM auto-matched to {targetDesc} and placed at {vpath}.";
            }

            return srcExt == ".wem"
                ? $"'{srcName}' is already .WEM; its RIFF/Wwise header will be validated and placed at {vpath}."
                : $"'{srcName}' ({srcExt}) will be converted via FFmpeg + wav2wem into Wwise .WEM and placed at {vpath}.";
        }

        return kind switch
        {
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

    public async Task<WemAudioSpec?> ProbeTargetWemAsync(string targetVPath, CancellationToken ct = default)
    {
        var norm = NormalizeVPath(targetVPath);
        if (!norm.EndsWith(".wem", StringComparison.OrdinalIgnoreCase))
            return null;

        if (_wemProbeCache.TryGetValue(norm, out var cached))
            return cached;

        if (_cli is null || !_cli.IsSdkAvailable || _settings is null)
            return null;

        var gameDir = _settings.Load().NmsGameDir;
        if (string.IsNullOrWhiteSpace(gameDir) || !Directory.Exists(gameDir))
            return null;

        try
        {
            var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(norm.ToLowerInvariant())))[..12];
            var cacheDir = Path.Combine(Path.GetTempPath(), "OrionStudioWemProbeCache", hash);
            var expectedPath = Path.Combine(cacheDir, norm.Replace('/', Path.DirectorySeparatorChar));

            if (!File.Exists(expectedPath))
            {
                Directory.CreateDirectory(cacheDir);
                var res = await _cli.RunOrionAsync(["preview-pak", norm, "--out-dir", cacheDir, "--game-dir", gameDir], null, ct)
                    .ConfigureAwait(false);
                if (res.ExitCode != 0 && !File.Exists(expectedPath))
                {
                    _wemProbeCache[norm] = null;
                    return null;
                }
            }

            if (File.Exists(expectedPath))
            {
                var spec = AudioConversionService.InspectWemOrWavHeader(expectedPath);
                if (spec.IsValidRiff)
                {
                    _wemProbeCache[norm] = spec;
                    return spec;
                }
            }
        }
        catch
        {
            // Probe é best-effort; não deve travar o fluxo
        }

        _wemProbeCache[norm] = null;
        return null;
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
        CancellationToken ct = default,
        WemAudioSpec? targetAudioSpec = null)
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
                var audioResult = await ReplaceAudioAssetAsync(normVPath, sourceFilePath, srcExt, destPath, targetAudioSpec, onLog, ct);
                if (!audioResult.Success)
                    return audioResult;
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

    private async Task<NmsAssetReplacementResult> ReplaceAudioAssetAsync(
        string normVPath,
        string sourceFilePath,
        string srcExt,
        string destPath,
        WemAudioSpec? targetAudioSpec,
        Action<LogSeverity, string>? onLog,
        CancellationToken ct)
    {
        if (normVPath.EndsWith(".bnk", StringComparison.OrdinalIgnoreCase))
        {
            if (srcExt != ".bnk")
            {
                return new(false, string.Empty,
                    $"'{normVPath}' is a Wwise .BNK SoundBank container, not a single audio stream. " +
                    "Replacing a .BNK with a .WAV/.MP3/.WEM will crash No Man's Sky. Replace individual .WEM files instead.");
            }

            var hdr = new byte[4];
            using (var fs = new FileStream(sourceFilePath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            {
                if (fs.Read(hdr, 0, 4) < 4 || hdr[0] != 'B' || hdr[1] != 'K' || hdr[2] != 'H' || hdr[3] != 'D')
                {
                    return new(false, string.Empty,
                        $"'{Path.GetFileName(sourceFilePath)}' does not have a valid Wwise SoundBank (BKHD) header.");
                }
            }

            File.Copy(sourceFilePath, destPath, overwrite: true);
            return new(true, destPath, "SoundBank (.BNK) validated and copied.");
        }

        var targetSpec = targetAudioSpec ?? await ProbeTargetWemAsync(normVPath, ct).ConfigureAwait(false);
        WemTargetOptions? targetOptions = null;

        if (targetSpec is { IsValidRiff: true })
        {
            var loopNote = targetSpec.HasLoopPoints ? ", Looping" : string.Empty;
            onLog?.Invoke(LogSeverity.Important,
                $"[Replacer] Original NMS WEM profile: {targetSpec.ChannelLabel}, {targetSpec.SampleRate:N0} Hz, {targetSpec.FormatName} ({targetSpec.DurationFormatted}{loopNote}).");

            targetOptions = new WemTargetOptions(
                TargetChannels: targetSpec.Channels,
                TargetSampleRate: targetSpec.SampleRate,
                TargetFormatTag: targetSpec.FormatTag,
                PreserveLoopPoints: targetSpec.HasLoopPoints,
                LoopStartSample: targetSpec.LoopStartSample,
                LoopEndSample: targetSpec.LoopEndSample);
        }

        if (srcExt == ".wem")
        {
            var srcSpec = AudioConversionService.InspectWemOrWavHeader(sourceFilePath);
            if (!srcSpec.IsValidRiff)
            {
                return new(false, string.Empty,
                    $"'{Path.GetFileName(sourceFilePath)}' is not a valid RIFF/WAVE Wwise .WEM file. Replacing with an invalid .WEM will crash No Man's Sky.");
            }

            bool channelMismatch = targetSpec is { IsValidRiff: true } && srcSpec.Channels != targetSpec.Channels;
            bool rateMismatch = targetSpec is { IsValidRiff: true } && srcSpec.SampleRate != targetSpec.SampleRate;

            if (channelMismatch || rateMismatch)
            {
                var safeTarget = targetSpec!;
                onLog?.Invoke(LogSeverity.Warning,
                    $"[Replacer] Audio mismatch detected: source is {srcSpec.ChannelLabel} @ {srcSpec.SampleRate:N0} Hz, " +
                    $"but original NMS WEM is {safeTarget.ChannelLabel} @ {safeTarget.SampleRate:N0} Hz. Auto-converting to prevent crash...");

                string? decodedWav = null;
                bool tempWavCreated = false;
                try
                {
                    if (_audio.CanDecodeWem)
                    {
                        decodedWav = await _audio.DecodeWemToWavAsync(sourceFilePath, ct: ct).ConfigureAwait(false);
                        tempWavCreated = decodedWav != null;
                    }
                    else if (srcSpec.FormatTag == 1)
                    {
                        // PCM WEM já é um RIFF/WAVE PCM válido: basta copiar com extensão .wav temporária
                        var tempDir = Path.Combine(Path.GetTempPath(), "OrionStudioAudioStaging");
                        Directory.CreateDirectory(tempDir);
                        decodedWav = Path.Combine(tempDir, $"{Guid.NewGuid():N}_pcm.wav");
                        File.Copy(sourceFilePath, decodedWav, overwrite: true);
                        tempWavCreated = true;
                    }

                    if (string.IsNullOrEmpty(decodedWav) || !File.Exists(decodedWav))
                    {
                        return new(false, string.Empty,
                            $"Cannot auto-convert mismatched .WEM ({srcSpec.ChannelLabel} @ {srcSpec.SampleRate:N0} Hz -> {safeTarget.ChannelLabel} @ {safeTarget.SampleRate:N0} Hz). " +
                            "Provide a .WAV/.MP3/.OGG source or install vgmstream-cli.exe so Orion can re-encode it safely.");
                    }

                    var convRes = await _audio.ConvertAudioToWemAsync(decodedWav, destPath, quality: 4, targetOptions, ct).ConfigureAwait(false);
                    if (!convRes.Success)
                        return new(false, string.Empty, convRes.Message);
                }
                finally
                {
                    if (tempWavCreated && decodedWav != null && File.Exists(decodedWav))
                    {
                        try { File.Delete(decodedWav); } catch { }
                    }
                }
            }
            else
            {
                File.Copy(sourceFilePath, destPath, overwrite: true);
            }
        }
        else
        {
            var res = await _audio.ConvertAudioToWemAsync(sourceFilePath, destPath, quality: 4, targetOptions, ct).ConfigureAwait(false);
            if (!res.Success)
                return new(false, string.Empty, res.Message);
        }

        var outSpec = AudioConversionService.InspectWemOrWavHeader(destPath);
        if (!outSpec.IsValidRiff)
        {
            return new(false, string.Empty, "Generated .WEM failed RIFF/Wwise header validation.");
        }

        onLog?.Invoke(LogSeverity.Success,
            $"[Replacer] Output WEM verified: {outSpec.ChannelLabel}, {outSpec.SampleRate:N0} Hz, {outSpec.FormatName} ({outSpec.DurationFormatted}).");
        return new(true, destPath, "Audio validated and replaced safely.");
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
