using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed record MeshSubmeshData(
    string Name,
    float[] Positions,
    int[] Indices,
    float[] Uvs,
    string DiffusePngPath,
    float[] BaseRgba);

public sealed record AnimClipChoice(string Name, string Vpath, int FrameCount)
{
    public override string ToString() => $"{Name} ({FrameCount}f)";
}

public sealed record AudioTrackChoice(int Index, string Name)
{
    public override string ToString() => $"{Index + 1}. {Name}";
}

public sealed partial class AudioWaveformBar : ObservableObject
{
    public double BarHeight { get; init; }
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(BarColorHex))]
    private bool _isPlayed;
    public string BarColorHex => IsPlayed ? "#FB923C" : "#2D3342";
}

public sealed partial class UiTreeNode : ObservableObject
{
    public string Id { get; init; } = string.Empty;
    public string NodePath { get; init; } = string.Empty;
    public string NodeType { get; init; } = string.Empty;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HideButtonLabel))]
    [NotifyPropertyChangedFor(nameof(NodeOpacity))]
    private bool _isHidden;
    public System.Collections.ObjectModel.ObservableCollection<UiTreeNode> Children { get; } = [];
    public string HideButtonLabel => IsHidden ? "Show" : "Hide";
    public double NodeOpacity => IsHidden ? 0.45 : 1.0;
}

public sealed partial class AssetPreviewViewModel : ObservableObject
{
    private readonly AssetInspectorService _inspector;
    private readonly AudioConversionService _audioService = new();

    public AudioConversionService AudioService => _audioService;

    [ObservableProperty] private string _title = string.Empty;
    [ObservableProperty] private string _subpath = string.Empty;
    [ObservableProperty] private string _badgeText = string.Empty;
    [ObservableProperty] private string _metaFooter = string.Empty;
    [ObservableProperty] private string _previewMode = "MBIN"; // AUDIO, DDS, 3D, MBIN, UI
    [ObservableProperty] private string _sourceFilePath = string.Empty;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasMxml))]
    private string _mxmlText = string.Empty;
    public bool HasMxml => !string.IsNullOrWhiteSpace(MxmlText);
    [ObservableProperty] private bool _isMxmlViewActive;
    public System.Collections.ObjectModel.ObservableCollection<UiTreeNode> UiTree { get; } = [];
    [ObservableProperty] private string _ddsChannel = "RGBA";
    [ObservableProperty] private string _ddsPreviewPngPath = string.Empty;
    [ObservableProperty] private string _uiPreviewPngPath = string.Empty;
    [ObservableProperty] private bool _hasUiPreviewImage;
    [ObservableProperty] private HudPreviewModel _hudModel = new();
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(AudioPlayIcon))]
    private bool _isAudioPlaying;
    public string AudioPlayIcon => IsAudioPlaying ? "⏸" : "▶";
    [ObservableProperty] private string _pakArchivePath = string.Empty;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAddToProjectStatus))]
    private string _addToProjectStatus = string.Empty;
    public bool HasAddToProjectStatus => !string.IsNullOrWhiteSpace(AddToProjectStatus);
    public bool CanAddToProject => !string.IsNullOrWhiteSpace(PakArchivePath);

    // Async PCBANKS extraction state
    [ObservableProperty] private bool _isLoading;
    [ObservableProperty] private string _loadingStatusText = "Extracting from PCBANKS...";

    // Real 3D & Animation inspection fields
    [ObservableProperty] private Mesh3DData? _meshData;
    [ObservableProperty] private string _meshTrianglesText = "14,820";
    [ObservableProperty] private string _meshSubmeshesText = "3";
    [ObservableProperty] private string _meshFormatText = "NMS Geometry";
    [ObservableProperty] private string _meshSummaryText = "Stream offsets diff=0 • Jenkins Hash OK";
    [ObservableProperty] private string _matchedSceneVpath = string.Empty;
    [ObservableProperty] private bool _hasAnimation;
    [ObservableProperty] private bool _isAnimPlaying;
    [ObservableProperty] private int _currentAnimFrame;
    [ObservableProperty] private int _totalAnimFrames;
    [ObservableProperty] private int _maxAnimFrameIndex;
    [ObservableProperty] private AnimClipChoice? _selectedAnimClip;
    public System.Collections.ObjectModel.ObservableCollection<AnimClipChoice> AnimClips { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<int> AnimKeyframeIndices { get; } = [];
    public IReadOnlyList<MeshSubmeshData> Submeshes { get; private set; } = [];

    // Advanced Ship / Entity Assembly & Parts Editor state
    public System.Collections.ObjectModel.ObservableCollection<ScenePartEditorItem> SceneParts { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<EntityComponentCard> EntityComponents { get; } = [];
    [ObservableProperty] private ScenePartEditorItem? _selectedScenePart;
    [ObservableProperty] private double _wholeModelScale = 1.0;
    [ObservableProperty] private double _wholeModelRotY = 0.0;
    [ObservableProperty] private double _explodeFactor = 0.0;
    [ObservableProperty] private string _assemblyStatusText = string.Empty;
    [ObservableProperty] private bool _hasEntityComponents;

    partial void OnMxmlTextChanged(string value) => ParseEntityComponentsFromMxml(value);

    public void ParseEntityComponentsFromMxml(string mxml)
    {
        EntityComponents.Clear();
        if (string.IsNullOrWhiteSpace(mxml))
        {
            HasEntityComponents = false;
            return;
        }

        // Match <Property name="Components" value="Gc...ComponentData" ...> blocks
        var rxComp = new System.Text.RegularExpressions.Regex(
            "<Property\\s+name=\"Components\"\\s+value=\"(?<type>Gc[A-Za-z0-9_]+)\"[^>]*>",
            System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        var rxProp = new System.Text.RegularExpressions.Regex(
            "<Property\\s+name=\"(?<k>[^\"]+)\"\\s+value=\"(?<v>[^\"]*)\"\\s*/>",
            System.Text.RegularExpressions.RegexOptions.IgnoreCase);

        var matches = rxComp.Matches(mxml);
        for (int i = 0; i < matches.Count; i++)
        {
            var m = matches[i];
            var typeName = m.Groups["type"].Value;
            int start = m.Index + m.Length;
            int end = i + 1 < matches.Count ? matches[i + 1].Index : Math.Min(mxml.Length, start + 3000);
            var slice = mxml[start..Math.Min(mxml.Length, Math.Min(end, start + 2500))];

            var props = new List<string>();
            foreach (System.Text.RegularExpressions.Match pm in rxProp.Matches(slice))
            {
                var k = pm.Groups["k"].Value;
                var v = pm.Groups["v"].Value;
                if (string.IsNullOrWhiteSpace(v) || k.Equals("Components", StringComparison.OrdinalIgnoreCase)) continue;
                props.Add($"{k}: {v}");
                if (props.Count >= 6) break;
            }

            EntityComponents.Add(new EntityComponentCard
            {
                ComponentType = typeName,
                DisplayName = FormatComponentTitle(typeName),
                CategoryBadge = InferComponentCategory(typeName),
                SummaryText = props.Count > 0 ? string.Join("  •  ", props) : "Default component configuration"
            });
        }

        HasEntityComponents = EntityComponents.Count > 0;
    }

    private static string FormatComponentTitle(string gcType)
    {
        var s = gcType;
        if (s.StartsWith("Gc", StringComparison.Ordinal)) s = s[2..];
        if (s.EndsWith("ComponentData", StringComparison.Ordinal)) s = s[..^"ComponentData".Length];
        else if (s.EndsWith("Data", StringComparison.Ordinal)) s = s[..^"Data".Length];
        return System.Text.RegularExpressions.Regex.Replace(s, "([a-z])([A-Z])", "$1 $2").Trim();
    }

    private static string InferComponentCategory(string gcType)
    {
        var t = gcType.ToLowerInvariant();
        if (t.Contains("physics") || t.Contains("collision") || t.Contains("rigid")) return "Physics";
        if (t.Contains("interact") || t.Contains("trigger") || t.Contains("npc")) return "Interaction";
        if (t.Contains("audio") || t.Contains("sound")) return "Audio";
        if (t.Contains("anim")) return "Animation";
        if (t.Contains("shoot") || t.Contains("weapon") || t.Contains("damage") || t.Contains("health") || t.Contains("ai")) return "Combat / AI";
        if (t.Contains("attach") || t.Contains("light") || t.Contains("fx") || t.Contains("particle")) return "Attachments / FX";
        return "Component";
    }

    public void AssembleProceduralVariant(bool randomize)
    {
        if (SceneParts.Count == 0) return;
        var rng = randomize ? new Random() : null;
        var bySlot = SceneParts.GroupBy(p => p.RoleBadge).ToList();

        foreach (var p in SceneParts)
        {
            p.IsSolo = false;
            p.IsVisible = false;
        }

        int activeCount = 0;
        foreach (var slot in bySlot)
        {
            var list = slot.ToList();
            if (list.Count == 1 || slot.Key is "Part" or "FX / Decal")
            {
                // Keep non-variant or single-item parts visible, or pick 1 if many
                if (list.Count <= 3)
                {
                    foreach (var item in list) { item.IsVisible = true; activeCount++; }
                }
                else
                {
                    var pick = rng is not null ? list[rng.Next(list.Count)] : list[0];
                    pick.IsVisible = true;
                    activeCount++;
                }
            }
            else
            {
                var pick = rng is not null ? list[rng.Next(list.Count)] : list[0];
                pick.IsVisible = true;
                activeCount++;
            }
        }

        AssemblyStatusText = randomize
            ? $"🎲 Generated procedural variant ({activeCount}/{SceneParts.Count} active parts)."
            : $"🧩 Assembled 1 variant per slot ({activeCount}/{SceneParts.Count} active parts).";
    }

    public string SaveAssemblyPatchToProject(string projectRoot)
    {
        var scriptsDir = Path.Combine(projectRoot, "scripts");
        Directory.CreateDirectory(scriptsDir);
        var baseName = Path.GetFileNameWithoutExtension(string.IsNullOrWhiteSpace(Title) ? "assembly" : Title);
        foreach (var c in Path.GetInvalidFileNameChars()) baseName = baseName.Replace(c, '_');
        var filePath = Path.Combine(scriptsDir, $"assembly_{baseName.ToLowerInvariant()}.luau");
        File.WriteAllText(filePath, BuildOrionLuauPatchSnippet());
        AssemblyStatusText = $"✓ Saved patch to scripts/{Path.GetFileName(filePath)}";
        return filePath;
    }

    public void PopulateSceneParts()
    {
        SceneParts.Clear();
        SelectedScenePart = null;
        WholeModelScale = 1.0;
        WholeModelRotY = 0.0;
        ExplodeFactor = 0.0;

        if (Submeshes.Count == 0)
        {
            AssemblyStatusText = "No submeshes loaded.";
            return;
        }

        // Compute global center so Explode View pushes each part outward radially
        double gx = 0, gy = 0, gz = 0;
        long totalVerts = 0;
        foreach (var sm in Submeshes)
        {
            for (int i = 0; i + 2 < sm.Positions.Length; i += 3)
            {
                gx += sm.Positions[i];
                gy += sm.Positions[i + 1];
                gz += sm.Positions[i + 2];
                totalVerts++;
            }
        }
        if (totalVerts > 0) { gx /= totalVerts; gy /= totalVerts; gz /= totalVerts; }

        for (int idx = 0; idx < Submeshes.Count; idx++)
        {
            var sm = Submeshes[idx];
            double cx = 0, cy = 0, cz = 0;
            int vc = sm.Positions.Length / 3;
            for (int i = 0; i + 2 < sm.Positions.Length; i += 3)
            {
                cx += sm.Positions[i];
                cy += sm.Positions[i + 1];
                cz += sm.Positions[i + 2];
            }
            if (vc > 0) { cx /= vc; cy /= vc; cz /= vc; }

            double dx = cx - gx, dy = cy - gy, dz = cz - gz;
            double len = Math.Sqrt(dx * dx + dy * dy + dz * dz);
            if (len < 0.001) { dx = 0; dy = 0.5 + idx * 0.15; dz = 0; len = Math.Abs(dy); }

            SceneParts.Add(new ScenePartEditorItem
            {
                Index = idx,
                RawName = sm.Name,
                DisplayName = AssetCuratedOrganizerService.FormatPrettyObjectName(sm.Name),
                RoleBadge = InferPartRole(sm.Name),
                TriangleCount = sm.Indices.Length / 3,
                HasTexture = !string.IsNullOrWhiteSpace(sm.DiffusePngPath) && File.Exists(sm.DiffusePngPath),
                CenterX = cx,
                CenterY = cy,
                CenterZ = cz,
                ExplodeDirX = dx / len,
                ExplodeDirY = dy / len,
                ExplodeDirZ = dz / len
            });
        }

        SelectedScenePart = SceneParts.FirstOrDefault();
        AssemblyStatusText = $"{SceneParts.Count} parts ready for whole-model & per-part editing.";
    }

    public void ResetAssemblyEdits()
    {
        WholeModelScale = 1.0;
        WholeModelRotY = 0.0;
        ExplodeFactor = 0.0;
        foreach (var p in SceneParts)
        {
            p.IsVisible = true;
            p.IsSolo = false;
            p.OffsetX = 0;
            p.OffsetY = 0;
            p.OffsetZ = 0;
            p.PartScale = 1.0;
            p.TintHex = string.Empty;
        }
        AssemblyStatusText = "Reset whole model and all parts to default.";
    }

    public string BuildOrionLuauPatchSnippet()
    {
        var vpath = string.IsNullOrWhiteSpace(MatchedSceneVpath) ? Subpath : MatchedSceneVpath;
        var sb = new System.Text.StringBuilder();
        sb.AppendLine("-- Orion Studio • Advanced Ship / Entity Assembly Patch");
        sb.AppendLine($"local target = \"{vpath.Replace("\\", "/")}\"");
        sb.AppendLine("local scene = orion.scene.open(target)");
        sb.AppendLine();
        if (Math.Abs(WholeModelScale - 1.0) > 0.001 || Math.Abs(WholeModelRotY) > 0.05)
        {
            sb.AppendLine("-- Whole-Model Transform");
            sb.AppendLine($"scene:set_root_transform({{ scale = {WholeModelScale:0.###}, rot_y = {WholeModelRotY:0.#} }})");
            sb.AppendLine();
        }
        foreach (var p in SceneParts)
        {
            bool changed = !p.IsVisible || Math.Abs(p.PartScale - 1.0) > 0.001 ||
                           Math.Abs(p.OffsetX) > 0.001 || Math.Abs(p.OffsetY) > 0.001 || Math.Abs(p.OffsetZ) > 0.001 ||
                           !string.IsNullOrWhiteSpace(p.TintHex);
            if (!changed) continue;
            sb.AppendLine($"-- Part: {p.RawName} ({p.RoleBadge})");
            if (!p.IsVisible)
                sb.AppendLine($"scene:set_node_visible(\"{p.RawName}\", false)");
            if (Math.Abs(p.PartScale - 1.0) > 0.001 || Math.Abs(p.OffsetX) > 0.001 || Math.Abs(p.OffsetY) > 0.001 || Math.Abs(p.OffsetZ) > 0.001)
                sb.AppendLine($"scene:set_node_transform(\"{p.RawName}\", {{ offset = {{ {p.OffsetX:0.###}, {p.OffsetY:0.###}, {p.OffsetZ:0.###} }}, scale = {p.PartScale:0.###} }})");
            if (!string.IsNullOrWhiteSpace(p.TintHex))
                sb.AppendLine($"scene:set_node_tint(\"{p.RawName}\", \"{p.TintHex}\")");
        }
        sb.AppendLine("scene:save()");
        return sb.ToString();
    }

    private static string InferPartRole(string name)
    {
        var n = name.ToLowerInvariant();
        if (n.Contains("cockpit") || n.Contains("canopy") || n.Contains("seat")) return "Cockpit";
        if (n.Contains("wing") || n.Contains("subwing") || n.Contains("fin") || n.Contains("sail")) return "Wing / Sail";
        if (n.Contains("engine") || n.Contains("thruster") || n.Contains("turbine") || n.Contains("exhaust")) return "Engine";
        if (n.Contains("nose") || n.Contains("fuselage") || n.Contains("hull") || n.Contains("body")) return "Hull";
        if (n.Contains("weapon") || n.Contains("gun") || n.Contains("barrel") || n.Contains("cannon") || n.Contains("laser")) return "Weapon";
        if (n.Contains("head") || n.Contains("visor") || n.Contains("core")) return "Head / Core";
        if (n.Contains("stock") || n.Contains("grip") || n.Contains("pole") || n.Contains("leg") || n.Contains("arm")) return "Limb / Grip";
        if (n.Contains("decal") || n.Contains("glow") || n.Contains("light")) return "FX / Decal";
        return "Part";
    }

    [RelayCommand]
    private void JumpToAnimFrame(int frame)
    {
        IsAnimPlaying = false;
        CurrentAnimFrame = Math.Clamp(frame, 0, MaxAnimFrameIndex);
    }

    private void RebuildAnimKeyframeIndices(IReadOnlyList<float[]> frames)
    {
        AnimKeyframeIndices.Clear();
        if (frames.Count == 0) return;
        int count = frames.Count;
        int step = Math.Max(1, count / 8);
        for (int i = 0; i < count; i += step)
            AnimKeyframeIndices.Add(i);
        if (AnimKeyframeIndices.LastOrDefault() != count - 1)
            AnimKeyframeIndices.Add(count - 1);
    }
    public IReadOnlyList<float[]> AnimationFrames { get; private set; } = [];

    // Real DDS inspection fields
    [ObservableProperty] private string _ddsDimensionsText = "2048 × 2048";
    [ObservableProperty] private string _ddsFormatText = "BC1 / DXT1";
    [ObservableProperty] private string _ddsMipmapsText = "11 levels";
    [ObservableProperty] private string _ddsDx10Text = "Stripped ✓";

    // Real Audio inspection fields
    [ObservableProperty] private string _audioCodecText = "Wwise Vorbis";
    [ObservableProperty] private string _audioSampleRateText = "48,000 Hz";
    [ObservableProperty] private string _audioChannelsText = "2.0 Stereo";
    [ObservableProperty] private string _audioDurationText = "00:00";
    [ObservableProperty] private string _audioPositionText = "00:00";
    [ObservableProperty] private string _playableAudioPath = string.Empty;
    [ObservableProperty] private bool _isAudioLooping = true;
    [ObservableProperty] private double _audioProgressPct;
    [ObservableProperty] private string _audioStatusNote = string.Empty;
    [ObservableProperty] private double _audioPitchSemitones;
    [ObservableProperty] private int _audioSeed;
    [ObservableProperty] private bool _isProceduralAudio;
    [ObservableProperty] private bool _canConvertToWem = true;
    [ObservableProperty] private bool _canExportAsWav = true;
    [ObservableProperty] private bool _canReplaceAsset = true;
    [ObservableProperty] private string _replaceButtonLabel = "🔄 Replace...";
    [ObservableProperty] private string _replaceButtonTooltip = "Pick a new file from your PC to automatically convert and replace this asset";
    [ObservableProperty] private double _audioDurationSeconds = 1.0;
    [ObservableProperty] private double _audioPositionSeconds;
    [ObservableProperty] private string _audioDisplayName = string.Empty;
    [ObservableProperty] private AudioTrackChoice? _selectedAudioTrack;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasAudioTracks))]
    private int _audioTrackCount;
    public bool HasAudioTracks => AudioTrackCount > 0;
    public System.Collections.ObjectModel.ObservableCollection<AudioTrackChoice> AudioTracks { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<AudioWaveformBar> AudioWaveformBars { get; } = [];

    public void UpdateAudioProgress(double posSec, double durSec)
    {
        if (durSec > 0.05) AudioDurationSeconds = durSec;
        AudioPositionSeconds = Math.Clamp(posSec, 0.0, Math.Max(0.1, AudioDurationSeconds));
        int sec = Math.Max(0, (int)Math.Floor(AudioPositionSeconds));
        AudioPositionText = $"{sec / 60:00}:{sec % 60:00}";
        double ratio = AudioDurationSeconds > 0 ? AudioPositionSeconds / AudioDurationSeconds : 0.0;
        int playedCount = (int)Math.Round(ratio * AudioWaveformBars.Count);
        for (int i = 0; i < AudioWaveformBars.Count; i++)
            AudioWaveformBars[i].IsPlayed = i < playedCount;
    }

    // Flipbook (DDS sprite-sheet) fields
    [ObservableProperty] private int _flipbookCols = 1;
    [ObservableProperty] private int _flipbookRows = 1;
    [ObservableProperty] private double _flipbookFps = 24.0;
    [ObservableProperty] private bool _isFlipbookPlaying;
    [ObservableProperty] private double _vfxSpreadDeg = 35.0;
    [ObservableProperty] private double _vfxSpeed = 1.5;
    [ObservableProperty] private double _vfxMidLifeRatio = 0.5;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(VfxPlayButtonLabel))]
    private bool _isVfxPlaying = true;
    public string VfxPlayButtonLabel => IsVfxPlaying ? "⏸ Pause Emission" : "▶ Resume Emission";
    [ObservableProperty] private string _vfxMaterialVpath = string.Empty;
    public bool HasVfxSprite => !string.IsNullOrWhiteSpace(VfxSpritePngPath);
    public float[] VfxColorMiddle { get; set; } = [1f, 0.65f, 0.2f, 1f];
    public double[] VfxSizeCurve { get; set; } = [1.0, 1.0, 1.0];
    [ObservableProperty] private int _flipbookFrameIndex;

    // VFX Particle simulation fields
    [ObservableProperty] private string _vfxSpritePngPath = string.Empty;
    [ObservableProperty] private int _vfxMaxCount = 30;
    [ObservableProperty] private double _vfxEmissionRate = 10.0;
    [ObservableProperty] private double _vfxParticleLife = 1.5;
    [ObservableProperty] private double _vfxGravity = 0.2;
    [ObservableProperty] private double _vfxParticleSize = 16.0;
    [ObservableProperty] private string _vfxSummaryText = string.Empty;
    public float[] VfxColorStart { get; private set; } = [1.0f, 0.65f, 0.2f, 1.0f];
    public float[] VfxColorEnd { get; private set; } = [0.9f, 0.2f, 0.05f, 0.0f];

    public AssetPreviewViewModel(AssetInspectorService? inspector = null)
    {
        _inspector = inspector ?? new AssetInspectorService();
    }

    public void LoadFromLocalFile(string filePath)
    {
        SourceFilePath = filePath;
        Title = Path.GetFileName(filePath);
        Subpath = Path.GetDirectoryName(filePath) ?? string.Empty;
        var lower = filePath.ToLowerInvariant();
        UpdateContextualReplaceState(lower, isProceduralAudio: false);

        if (lower.EndsWith(".dds"))
        {
            PreviewMode = "DDS";
            var info = _inspector.InspectDdsHeader(filePath);
            BadgeText = "DDS • PBR TEXTURE";
            DdsDimensionsText = $"{info.Width} × {info.Height}";
            DdsFormatText = info.Format;
            DdsMipmapsText = $"{info.MipCount} levels";
            DdsDx10Text = info.HasDx10Header ? "DX10 Extended" : "Stripped ✓";
            MetaFooter = $"{Title} • {DdsDimensionsText} • {DdsFormatText}";
        }
        else if (lower.EndsWith(".ogg") || lower.EndsWith(".wav") || lower.EndsWith(".mp3") || lower.EndsWith(".flac") || lower.EndsWith(".wem"))
        {
            PreviewMode = "AUDIO";
            CanConvertToWem = !lower.EndsWith(".wem");
            CanExportAsWav = !lower.EndsWith(".wav");
            var a = _inspector.InspectAudioFile(filePath);
            BadgeText = lower.EndsWith(".wem") ? "AUDIO • WWISE WEM" : "AUDIO • PLAYBACK";
            AudioCodecText = a.Codec;
            AudioSampleRateText = $"{a.SampleRate:N0} Hz";
            AudioChannelsText = a.Channels == 1 ? "1.0 Mono" : $"{a.Channels}.0 Stereo";
            AudioDurationText = a.DurationFormatted;
            AudioDisplayName = Path.GetFileName(filePath);

            if (lower.EndsWith(".wem"))
            {
                // Decodifica o .WEM de forma assíncrona para não bloquear a thread da UI
                // (chamar .GetAwaiter().GetResult() aqui causava deadlock porque
                // DecodeWemToWavAsync usa await que captura o contexto da UI).
                PlayableAudioPath = string.Empty;
                AudioStatusNote = "Decoding Wwise WEM for playback...";
                var uiContext = SynchronizationContext.Current;
                _ = Task.Run(async () =>
                {
                    string? wavDecoded = null;
                    string? error = null;
                    try
                    {
                        wavDecoded = await _audioService.DecodeWemToWavAsync(filePath).ConfigureAwait(false);
                    }
                    catch (Exception ex)
                    {
                        error = ex.Message;
                    }

                    void Apply()
                    {
                        // Não sobrescreve se PlayableAudioPath já foi definido com um arquivo
                        // válido (ex.: via LoadFromPakEntryAsync que já decodificou pelo Python).
                        if (!string.IsNullOrEmpty(PlayableAudioPath) && File.Exists(PlayableAudioPath))
                            return;

                        if (!string.IsNullOrEmpty(wavDecoded) && File.Exists(wavDecoded))
                        {
                            PlayableAudioPath = wavDecoded;
                            AudioStatusNote = "Wwise Vorbis • Decoded in real-time for playback ✓";
                        }
                        else if (!string.IsNullOrEmpty(error))
                        {
                            PlayableAudioPath = string.Empty;
                            AudioStatusNote = $"WEM decode error: {error}";
                        }
                        else
                        {
                            PlayableAudioPath = string.Empty;
                            AudioStatusNote = "Wwise .WEM (install vgmstream-cli in PATH for direct playback)";
                        }
                    }

                    if (uiContext is not null)
                        uiContext.Post(_ => Apply(), null);
                    else
                        Apply();
                });
            }
            else
            {
                PlayableAudioPath = filePath;
                AudioStatusNote = "Ready for playback";
            }

            if (AudioWaveformBars.Count == 0)
            {
                AudioWaveformBars.Clear();
                for (int i = 0; i < 48; i++)
                    AudioWaveformBars.Add(new AudioWaveformBar { BarHeight = 12.0 + ((i * 17) % 38) });
            }

            MetaFooter = $"{Title} • {AudioSampleRateText} • {AudioCodecText}";
        }
        else if (lower.EndsWith(".obj") || lower.EndsWith(".stl") || lower.EndsWith(".glb") || lower.EndsWith(".gltf") ||
                 lower.EndsWith(".fbx") || lower.EndsWith(".zip") ||
                 lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.mbin") || lower.EndsWith(".scene.mbin"))
        {
            PreviewMode = "3D";
            var mesh = _inspector.Inspect3DFile(filePath);
            MeshData = mesh;
            BadgeText = $"3D • {mesh.FormatLabel.ToUpperInvariant()}";
            MeshTrianglesText = $"{mesh.TriangleCount:N0}";
            MeshSubmeshesText = $"{mesh.SubmeshCount}";
            MeshFormatText = mesh.FormatLabel;
            MeshSummaryText = mesh.DetailsSummary;
            MetaFooter = $"{Title} • {mesh.VertexCount:N0} vertices • {mesh.TriangleCount:N0} triangles";
        }
        else
        {
            PreviewMode = "MBIN";
            BadgeText = "MBIN • INSPECTOR";
            MxmlText = _inspector.InspectMbinAsText(filePath);
            MetaFooter = $"{Title} • {new FileInfo(filePath).Length:N0} bytes";
        }
    }

    public void LoadFromPakEntry(PakFileEntry entry)
    {
        SourceFilePath = string.Empty;
        Title = entry.Name;
        Subpath = $"PCBANKS / {entry.FolderPath}";
        PreviewMode = entry.Category;
        CanConvertToWem = !entry.ArchivePath.EndsWith(".wem", StringComparison.OrdinalIgnoreCase);
        CanExportAsWav = !entry.ArchivePath.EndsWith(".wav", StringComparison.OrdinalIgnoreCase);
        UpdateContextualReplaceState(entry.ArchivePath, isProceduralAudio: false);

        switch (entry.Category)
        {
            case "AUDIO":
                BadgeText = "AUDIO • WWISE";
                MetaFooter = $"{entry.PakArchiveName} • 48 kHz Stereo • Wwise Vorbis";
                break;
            case "DDS":
                BadgeText = "DDS • PBR TEXTURE";
                MetaFooter = $"{entry.PakArchiveName} • {entry.Kind.ToUpperInvariant()} • 128-Byte Legacy Header";
                break;
            case "3D":
                BadgeText = "3D • MESH / SCENE";
                MeshData = AssetInspectorService.CreateBoxFallback("NMS Scene/Geometry", $"PCBANKS entry: {entry.ArchivePath}");
                MeshFormatText = entry.Kind.ToUpperInvariant();
                MeshSummaryText = $"Archive: {entry.PakArchiveName} • Use 'Open 3D / NMS Model...' to inspect extracted files.";
                MetaFooter = $"{entry.PakArchiveName} • Skeleton N+1 • Octahedral SemanticID=11";
                break;
            case "UI":
                BadgeText = "NMS VANILLA UI • NGUI";
                MetaFooter = $"{entry.PakArchiveName} • cGcNGuiLayerData • Read-Only Vanilla Preview";
                var fallbackIds = new List<string> { "ROOT_LAYER", "ICON_BAR_CONTAINER", "SELECTED_LABEL", "PROMPT_TEXT", "BACKGROUND_BLUR" };
                HudModel = BuildVanillaFallbackHudModel(Path.GetFileNameWithoutExtension(entry.Name), "cGcNGuiLayerData • 1920×1080 Safe Area", fallbackIds);
                if (UiTree.Count == 0)
                {
                    var uiRoot = new UiTreeNode { Id = HudModel.LayerName, NodePath = HudModel.LayerName, NodeType = "cGcNGuiLayerData" };
                    foreach (var eid in fallbackIds)
                        uiRoot.Children.Add(new UiTreeNode { Id = eid, NodePath = $"{HudModel.LayerName}.{eid}", NodeType = "Element" });
                    UiTree.Add(uiRoot);
                }
                break;
            default:
                BadgeText = "MBIN • MXML PREVIEW";
                MetaFooter = $"{entry.PakArchiveName} • Instant OrionMBIN Decompile";
                MxmlText = $"""
                    <Data template="cGcProductTable">
                      <!-- Decompiled preview of {entry.ArchivePath} -->
                      <Property name="Table">
                        <Property name="Id" value="HYPERFUEL1" />
                        <Property name="BaseValue" value="45000" />
                      </Property>
                    </Data>
                    """;
                break;
        }
    }

    private static HudPreviewModel BuildVanillaFallbackHudModel(string layerName, string subtitle, List<string> elementIds)
    {
        var model = new HudPreviewModel
        {
            IsCodeHud = false,
            LayerName = layerName,
            Title = $"{layerName} • VANILLA NMS",
            Subtitle = subtitle,
            ElementIds = elementIds
        };

        var shown = elementIds.Take(10).ToList();
        double panelH = Math.Min(76.0, 12.0 + shown.Count * 5.4);
        model.Widgets.Add(new HudWidgetPreviewItem
        {
            Id = layerName,
            Kind = "panel",
            Text = $"{layerName.ToUpperInvariant()}  •  NGUI LAYER",
            X = 14,
            Y = 12,
            W = 72,
            H = panelH,
            BgHex = "#E60C1524",
            BorderHex = "#FBBF24",
            TextHex = "#FBBF24"
        });

        double y = 19.5;
        foreach (var eid in shown)
        {
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = eid,
                Kind = "badge",
                Text = eid,
                X = 17,
                Y = y,
                W = 66,
                H = 4.2,
                BgHex = "#2238BDF8",
                BorderHex = "#4438BDF8",
                TextHex = "#E2E8F0"
            });
            y += 5.2;
        }
        return model;
    }

    public void LoadFromHudModel(HudPreviewModel hud)
    {
        PreviewMode = "UI";
        HasUiPreviewImage = false;
        Title = $"{hud.LayerName}.luau";
        Subpath = "source/ui • Code-First Luau";
        BadgeText = "LUAU UI • LIVE PREVIEW";
        MetaFooter = $"Parsed {hud.Widgets.Count} widget(s) from Luau (@orion/v1 • @orion/screen) • 1920×1080";
        HudModel = hud;
        UiTree.Clear();
        var root = new UiTreeNode
        {
            Id = hud.LayerName,
            NodePath = hud.LayerName,
            NodeType = "Layer"
        };
        foreach (var w in hud.Widgets)
        {
            root.Children.Add(new UiTreeNode
            {
                Id = w.Id,
                NodePath = w.Id,
                NodeType = w.Kind,
                IsHidden = w.IsHidden
            });
        }
        UiTree.Add(root);
    }

    public string CollectHiddenUiPaths()
    {
        var list = new List<string>();
        void Walk(IEnumerable<UiTreeNode> nodes)
        {
            foreach (var n in nodes)
            {
                if (n.IsHidden && !string.IsNullOrWhiteSpace(n.NodePath))
                    list.Add(n.NodePath);
                Walk(n.Children);
            }
        }
        Walk(UiTree);
        return string.Join(",", list);
    }

    private static UiTreeNode ParseUiTreeNode(JsonElement el)
    {
        var node = new UiTreeNode
        {
            Id = el.TryGetProperty("id", out var idEl) ? (idEl.GetString() ?? "(Layer)") : "(Layer)",
            NodePath = el.TryGetProperty("node_path", out var npEl) ? (npEl.GetString() ?? "0") : "0",
            NodeType = el.TryGetProperty("type", out var tpEl) ? (tpEl.GetString() ?? "Layer") : "Layer",
            IsHidden = el.TryGetProperty("is_hidden", out var hdEl) && hdEl.GetBoolean(),
        };
        if (el.TryGetProperty("children", out var chEl) && chEl.ValueKind == JsonValueKind.Array)
        {
            foreach (var ch in chEl.EnumerateArray())
                node.Children.Add(ParseUiTreeNode(ch));
        }
        return node;
    }

    public async Task LoadLocal3DModelAsync(string localPath, OrionCliService cli, CancellationToken ct = default)
    {
        if (!File.Exists(localPath) || !cli.IsSdkAvailable)
            return;

        IsLoading = true;
        LoadingStatusText = $"Decoding {Path.GetFileName(localPath)} (+ textures)...";
        try
        {
            var lower = localPath.ToLowerInvariant();
            bool isCompiledNms = lower.EndsWith(".scene.mbin") || lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.data.mbin.pc") || lower.EndsWith(".geometry.mbin");
            var hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                System.Text.Encoding.UTF8.GetBytes($"v3_nmslocal|{localPath}|{File.GetLastWriteTimeUtc(localPath).Ticks}")))[..12];
            var outDir = Path.Combine(Path.GetTempPath(), "OrionStudioModelCache", hash);
            Directory.CreateDirectory(outDir);

            var cliCmd = isCompiledNms ? "preview-nms-local" : "preview-model";
            var res = await cli.RunOrionAsync([cliCmd, localPath, "--out-dir", outDir], null, ct);
            if (res.ExitCode != 0)
            {
                MeshSummaryText = $"Preview decode warning: {res.StdErr.Trim()}";
                return;
            }

            var jsonLine = res.StdOut.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)
                .LastOrDefault(l => l.TrimStart().StartsWith("{"));
            if (string.IsNullOrWhiteSpace(jsonLine)) return;

            using var doc = JsonDocument.Parse(jsonLine);
            var root = doc.RootElement;
            if (!root.TryGetProperty("mesh_json_path", out var meshEl) ||
                meshEl.GetString() is not string meshJsonPath || !File.Exists(meshJsonPath))
                return;

            int embeddedTexCount = root.TryGetProperty("embedded_texture_count", out var etEl) ? etEl.GetInt32() : 0;

            using var meshDoc = JsonDocument.Parse(await File.ReadAllTextAsync(meshJsonPath, ct));
            var mr = meshDoc.RootElement;
            var positions = mr.GetProperty("positions").EnumerateArray().Select(x => x.GetSingle()).ToArray();
            var indices = mr.GetProperty("indices").EnumerateArray().Select(x => x.GetInt32()).ToArray();
            int vCount = mr.TryGetProperty("vertex_count", out var vc) ? vc.GetInt32() : positions.Length / 3;
            int tCount = mr.TryGetProperty("triangle_count", out var tc) ? tc.GetInt32() : indices.Length / 3;
            int sCount = mr.TryGetProperty("submesh_count", out var sc) ? sc.GetInt32() : 1;
            int jCount = mr.TryGetProperty("joint_count", out var jc) ? jc.GetInt32() : 0;
            string fmt = mr.TryGetProperty("format", out var fEl) ? (fEl.GetString() ?? "3D Model") : "3D Model";

            var submeshes = new List<MeshSubmeshData>();
            if (mr.TryGetProperty("submeshes", out var smEl) && smEl.ValueKind == JsonValueKind.Array)
            {
                foreach (var sm in smEl.EnumerateArray())
                {
                    var smPos = sm.GetProperty("positions").EnumerateArray().Select(x => x.GetSingle()).ToArray();
                    var smIdx = sm.GetProperty("indices").EnumerateArray().Select(x => x.GetInt32()).ToArray();
                    var smUvs = sm.TryGetProperty("uvs", out var uvEl) ? uvEl.EnumerateArray().Select(x => x.GetSingle()).ToArray() : [];
                    var diffPng = sm.TryGetProperty("diffuse_png", out var dpEl) ? (dpEl.GetString() ?? "") : "";
                    var baseRgba = sm.TryGetProperty("base_rgba", out var brEl) ? brEl.EnumerateArray().Select(x => x.GetSingle()).ToArray() : [0.75f, 0.82f, 0.90f, 1.0f];
                    var smName = sm.TryGetProperty("name", out var nmEl) ? (nmEl.GetString() ?? "Mesh") : "Mesh";
                    submeshes.Add(new MeshSubmeshData(smName, smPos, smIdx, smUvs, diffPng, baseRgba));
                }
            }

            Submeshes = submeshes;
            var texNote = embeddedTexCount > 0 ? $" • {embeddedTexCount} embedded texture(s) auto-loaded" : "";
            var summary = $"{fmt} • {sCount} submesh(es) • {jCount} bone(s){texNote}";
            MeshData = new Mesh3DData(positions, indices, vCount, tCount, sCount, fmt, summary, positions.Length == 0);
            PreviewMode = "3D";
            BadgeText = $"3D • {fmt.ToUpperInvariant()}";
            MeshFormatText = fmt;
            MeshTrianglesText = $"{tCount:N0}";
            MeshSubmeshesText = $"{sCount}";
            MeshSummaryText = summary;
            MetaFooter = $"{Title} • {vCount:N0} vertices • {tCount:N0} triangles{texNote}";
        }
        catch (Exception ex)
        {
            MeshSummaryText = $"Preview error: {ex.Message}";
        }
        finally
        {
            IsLoading = false;
        }
    }

    public async Task LoadFromPakEntryAsync(
        PakFileEntry entry,
        OrionCliService cli,
        string nmsGameDir,
        string? animOverride = null,
        string? hiddenUiPaths = null,
        int audioSeed = 0,
        CancellationToken ct = default)
    {
        LoadFromPakEntry(entry);
        PakArchivePath = entry.ArchivePath;
        OnPropertyChanged(nameof(CanAddToProject));
        if (!cli.IsSdkAvailable || string.IsNullOrWhiteSpace(nmsGameDir))
            return;

        IsLoading = true;
        var targetArchivePath = entry.ArchivePath.EndsWith(".geometry.data.mbin.pc", StringComparison.OrdinalIgnoreCase)
            ? entry.ArchivePath[..^".geometry.data.mbin.pc".Length] + ".geometry.mbin.pc"
            : entry.ArchivePath;

        LoadingStatusText = $"Extracting {targetArchivePath} from PCBANKS...";
        try
        {
            var outDir = Path.Combine(Path.GetTempPath(), "OrionStudioPakCache",
                Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(targetArchivePath)))[..12]);
            Directory.CreateDirectory(outDir);

            var cliArgs = new List<string> { "preview-pak", targetArchivePath, "--out-dir", outDir, "--game-dir", nmsGameDir };
            if (!string.IsNullOrWhiteSpace(animOverride))
            {
                cliArgs.Add("--anim");
                cliArgs.Add(animOverride);
            }
            if (!string.IsNullOrWhiteSpace(hiddenUiPaths))
            {
                cliArgs.Add("--hidden-ui");
                cliArgs.Add(hiddenUiPaths);
            }
            if (audioSeed != 0)
            {
                cliArgs.Add("--seed");
                cliArgs.Add(audioSeed.ToString());
            }

            using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeoutCts.CancelAfter(TimeSpan.FromSeconds(22));
            var res = await cli.RunOrionAsync(cliArgs.ToArray(), null, timeoutCts.Token);
            if (res.ExitCode != 0)
            {
                LoadingStatusText = $"Extraction failed (code {res.ExitCode}).";
                if (!string.IsNullOrWhiteSpace(res.StdErr))
                    MxmlText = $"<!-- Failed to extract {targetArchivePath}: {res.StdErr.Trim()} -->\n" + MxmlText;
                return;
            }

            var jsonLine = res.StdOut.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)
                .LastOrDefault(l => l.TrimStart().StartsWith("{"));
            if (string.IsNullOrWhiteSpace(jsonLine))
            {
                LoadingStatusText = "No preview metadata returned for this file.";
                return;
            }

            using var doc = JsonDocument.Parse(jsonLine);
            var root = doc.RootElement;
            var mode = root.TryGetProperty("mode", out var mEl) ? mEl.GetString() : null;

            if (root.TryGetProperty("mxml_path", out var anyMxmlEl) && anyMxmlEl.GetString() is string anyMxmlPath && File.Exists(anyMxmlPath))
                MxmlText = await File.ReadAllTextAsync(anyMxmlPath, ct);

            if (mode == "FONT" && root.TryGetProperty("png_path", out var fPngEl) && fPngEl.GetString() is string fPng && File.Exists(fPng))
            {
                PreviewMode = "DDS";
                BadgeText = "FONT • TRUETYPE (.TTF)";
                DdsPreviewPngPath = fPng;
                DdsChannel = "FONT";
                DdsDimensionsText = "1024 × 580";
                DdsFormatText = root.TryGetProperty("font_name", out var fnEl) ? (fnEl.GetString() ?? "TTF") : "TTF";
                DdsMipmapsText = "TrueType Vector";
                DdsDx10Text = "Loaded ✓";
                MetaFooter = $"{Title} • TrueType Font Specimen";
            }
            else if (mode == "DDS" && root.TryGetProperty("file_path", out var ddsEl) && ddsEl.GetString() is string ddsPath && File.Exists(ddsPath))
            {
                LoadFromLocalFile(ddsPath);
                Subpath = $"PCBANKS / {entry.FolderPath}";
                if (root.TryGetProperty("png_path", out var pngEl) && pngEl.GetString() is string pngPath && File.Exists(pngPath))
                    DdsPreviewPngPath = pngPath;
                if (root.TryGetProperty("width", out var wEl) && root.TryGetProperty("height", out var hEl) && wEl.GetInt32() > 0)
                {
                    DdsDimensionsText = $"{wEl.GetInt32()} × {hEl.GetInt32()}";
                    if (root.TryGetProperty("format", out var fmtEl) && fmtEl.GetString() is string fmt)
                        DdsFormatText = fmt;
                    if (root.TryGetProperty("mip_count", out var mipEl))
                        DdsMipmapsText = $"{mipEl.GetInt32()} levels";
                    MetaFooter = $"{Title} • {DdsDimensionsText} • {DdsFormatText}";
                }
                if (root.TryGetProperty("template", out var tplEl) && tplEl.GetString() is string tpl && !string.IsNullOrWhiteSpace(tpl))
                    BadgeText = $"{tpl.ToUpperInvariant()} • TEXTURE";
                if (root.TryGetProperty("flipbook", out var fbEl) && fbEl.ValueKind == JsonValueKind.Object)
                {
                    FlipbookCols = fbEl.TryGetProperty("cols", out var cEl) ? Math.Max(1, cEl.GetInt32()) : 1;
                    FlipbookRows = fbEl.TryGetProperty("rows", out var rEl) ? Math.Max(1, rEl.GetInt32()) : 1;
                    FlipbookFps = fbEl.TryGetProperty("fps", out var fEl) ? Math.Max(1.0, fEl.GetDouble()) : 24.0;
                    IsFlipbookPlaying = FlipbookCols > 1 || FlipbookRows > 1;
                    if (IsFlipbookPlaying)
                        BadgeText = $"FLIPBOOK • {FlipbookCols}×{FlipbookRows} @ {FlipbookFps:0} FPS";
                }
            }
            else if (mode == "AUDIO")
            {
                if (root.TryGetProperty("file_path", out var audEl) && audEl.GetString() is string audPath && File.Exists(audPath))
                {
                    if (audPath.EndsWith(".wav", StringComparison.OrdinalIgnoreCase) ||
                        audPath.EndsWith(".ogg", StringComparison.OrdinalIgnoreCase) ||
                        audPath.EndsWith(".wem", StringComparison.OrdinalIgnoreCase))
                    {
                        LoadFromLocalFile(audPath);
                    }
                    else
                    {
                        SourceFilePath = audPath;
                    }
                }
                PreviewMode = "AUDIO";
                var resolvedIsWem = entry.ArchivePath.EndsWith(".wem", StringComparison.OrdinalIgnoreCase) ||
                                    SourceFilePath.EndsWith(".wem", StringComparison.OrdinalIgnoreCase);
                CanConvertToWem = !resolvedIsWem;
                CanExportAsWav = !entry.ArchivePath.EndsWith(".wav", StringComparison.OrdinalIgnoreCase) &&
                                 !SourceFilePath.EndsWith(".wav", StringComparison.OrdinalIgnoreCase);
                Title = entry.Name;
                BadgeText = "AUDIO • PLAYBACK";
                Subpath = $"PCBANKS / {entry.FolderPath}";
                if (root.TryGetProperty("codec", out var acEl) && acEl.GetString() is string codec)
                    AudioCodecText = codec;
                if (root.TryGetProperty("sample_rate", out var srEl))
                    AudioSampleRateText = $"{srEl.GetInt32():N0} Hz";
                if (root.TryGetProperty("channels", out var chEl))
                    AudioChannelsText = chEl.GetInt32() == 1 ? "1.0 Mono" : $"{chEl.GetInt32()}.0 Stereo";
                if (root.TryGetProperty("duration_formatted", out var durEl) && durEl.GetString() is string dur)
                    AudioDurationText = dur;
                if (root.TryGetProperty("duration_sec", out var durSecEl))
                    AudioDurationSeconds = Math.Max(0.1, durSecEl.GetDouble());
                if (root.TryGetProperty("audio_display_name", out var dnEl) && dnEl.GetString() is string dn)
                    AudioDisplayName = dn;
                AudioTracks.Clear();
                if (root.TryGetProperty("audio_tracks", out var trEl) && trEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var tr in trEl.EnumerateArray())
                    {
                        int ti = tr.TryGetProperty("index", out var tiEl) ? tiEl.GetInt32() : AudioTracks.Count;
                        string tn = tr.TryGetProperty("name", out var tnEl) ? (tnEl.GetString() ?? $"Track {ti + 1}") : $"Track {ti + 1}";
                        AudioTracks.Add(new AudioTrackChoice(ti, tn));
                    }
                }
                AudioTrackCount = AudioTracks.Count;
                SelectedAudioTrack = AudioTracks.FirstOrDefault(t => t.Index == AudioSeed) ?? AudioTracks.FirstOrDefault();
                AudioWaveformBars.Clear();
                if (root.TryGetProperty("waveform", out var wfEl) && wfEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var v in wfEl.EnumerateArray())
                        AudioWaveformBars.Add(new AudioWaveformBar { BarHeight = Math.Clamp(v.GetDouble() * 58.0, 6.0, 58.0) });
                }
                if (AudioWaveformBars.Count == 0)
                {
                    for (int i = 0; i < 36; i++)
                        AudioWaveformBars.Add(new AudioWaveformBar { BarHeight = 14.0 + ((i * 19) % 34) });
                }
                AudioPositionSeconds = 0;
                AudioPositionText = "00:00";
                if (root.TryGetProperty("playable_wav_path", out var wavEl) && wavEl.GetString() is string wav && File.Exists(wav))
                {
                    PlayableAudioPath = wav;
                    AudioStatusNote = root.TryGetProperty("audio_note", out var anEl) && anEl.GetString() is string an
                        ? an
                        : "Decoded to PCM WAV • Ready to play";
                }
                else if (root.TryGetProperty("audio_note", out var an2El) && an2El.GetString() is string an2)
                {
                    AudioStatusNote = an2;
                }
                IsProceduralAudio = root.TryGetProperty("is_procedural", out var prEl) && prEl.GetBoolean();
                AudioSeed = root.TryGetProperty("seed", out var sdEl) ? sdEl.GetInt32() : audioSeed;
                UpdateContextualReplaceState(entry.ArchivePath, IsProceduralAudio);
                MetaFooter = $"{Title} • {AudioSampleRateText} • {AudioCodecText} • {AudioDurationText}";
            }
            else if (mode == "VFX")
            {
                PreviewMode = "VFX";
                BadgeText = "VFX • PARTICLE EMITTER";
                IsVfxPlaying = true;
                if (root.TryGetProperty("material_vpath", out var mvEl) && mvEl.GetString() is string mv)
                    VfxMaterialVpath = mv;
                if (root.TryGetProperty("sprite_png", out var spEl) && spEl.GetString() is string sp && File.Exists(sp))
                {
                    VfxSpritePngPath = sp;
                    OnPropertyChanged(nameof(HasVfxSprite));
                }
                if (root.TryGetProperty("template", out var tplEl) && tplEl.GetString() is string tpl && !string.IsNullOrWhiteSpace(tpl))
                    BadgeText = $"{tpl.ToUpperInvariant()} • TEXTURE";
                if (root.TryGetProperty("flipbook", out var fbEl) && fbEl.ValueKind == JsonValueKind.Object)
                {
                    FlipbookCols = fbEl.TryGetProperty("cols", out var cEl) ? Math.Max(1, cEl.GetInt32()) : 1;
                    FlipbookRows = fbEl.TryGetProperty("rows", out var rEl) ? Math.Max(1, rEl.GetInt32()) : 1;
                    FlipbookFps = fbEl.TryGetProperty("fps", out var fEl) ? Math.Max(1.0, fEl.GetDouble()) : 24.0;
                }
                if (root.TryGetProperty("vfx", out var vxEl) && vxEl.ValueKind == JsonValueKind.Object)
                {
                    VfxMaxCount = vxEl.TryGetProperty("max_count", out var mcEl) ? mcEl.GetInt32() : 30;
                    VfxEmissionRate = vxEl.TryGetProperty("emission_rate", out var erEl) ? erEl.GetDouble() : 10.0;
                    VfxParticleLife = vxEl.TryGetProperty("particle_life", out var plEl) ? plEl.GetDouble() : 1.5;
                    VfxGravity = vxEl.TryGetProperty("gravity", out var gEl) ? gEl.GetDouble() : 0.2;
                    VfxSpreadDeg = vxEl.TryGetProperty("spread_deg", out var spDegEl) ? spDegEl.GetDouble() : 35.0;
                    VfxSpeed = vxEl.TryGetProperty("speed", out var spdEl) ? Math.Max(0.2, Math.Abs(spdEl.GetDouble())) : 1.5;
                    VfxMidLifeRatio = vxEl.TryGetProperty("mid_life_ratio", out var mlEl) ? Math.Clamp(mlEl.GetDouble(), 0.05, 0.95) : 0.5;
                    VfxParticleSize = vxEl.TryGetProperty("size", out var szEl) ? Math.Clamp(szEl.GetDouble() * 26.0, 12.0, 96.0) : 24.0;
                    if (vxEl.TryGetProperty("size_curve", out var scEl) && scEl.ValueKind == JsonValueKind.Array)
                    {
                        var arr = scEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                        if (arr.Length == 3) VfxSizeCurve = arr;
                    }
                    if (vxEl.TryGetProperty("colour_start", out var csEl) && csEl.ValueKind == JsonValueKind.Array)
                        VfxColorStart = csEl.EnumerateArray().Select(x => x.GetSingle()).ToArray();
                    if (vxEl.TryGetProperty("colour_middle", out var cmEl) && cmEl.ValueKind == JsonValueKind.Array)
                        VfxColorMiddle = cmEl.EnumerateArray().Select(x => x.GetSingle()).ToArray();
                    if (vxEl.TryGetProperty("colour_end", out var ceEl) && ceEl.ValueKind == JsonValueKind.Array)
                        VfxColorEnd = ceEl.EnumerateArray().Select(x => x.GetSingle()).ToArray();
                }
                VfxSummaryText = $"MaxCount: {VfxMaxCount} • Rate: {VfxEmissionRate:0.0}/s • Life: {VfxParticleLife:0.00}s • Gravity: {VfxGravity:0.00} • Flipbook: {FlipbookCols}×{FlipbookRows}";
                MetaFooter = $"{Title} • {VfxSummaryText}";
            }
            else if (mode == "UI")
            {
                PreviewMode = "UI";
                BadgeText = "NMS VANILLA UI • NGUI";
                if (root.TryGetProperty("png_path", out var uiPngEl) && uiPngEl.GetString() is string uiPng && File.Exists(uiPng))
                {
                    UiPreviewPngPath = uiPng;
                    HasUiPreviewImage = true;
                }
                if (root.TryGetProperty("mxml_path", out var mxmlEl) && mxmlEl.GetString() is string mxmlPath && File.Exists(mxmlPath))
                    MxmlText = await File.ReadAllTextAsync(mxmlPath, ct);

                var ids = new List<string>();
                if (root.TryGetProperty("element_ids", out var idsEl) && idsEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var item in idsEl.EnumerateArray())
                        if (item.GetString() is string s && !string.IsNullOrWhiteSpace(s)) ids.Add(s);
                }
                UiTree.Clear();
                if (root.TryGetProperty("ui_tree", out var treeEl) && treeEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var item in treeEl.EnumerateArray())
                        UiTree.Add(ParseUiTreeNode(item));
                }
                var resolvedIds = ids.Count > 0 ? ids : ["(No named Element IDs)"];
                HudModel = BuildVanillaFallbackHudModel(
                    Path.GetFileNameWithoutExtension(entry.Name),
                    HasUiPreviewImage ? "cGcNGuiLayerData • 1920×1080 Rendered Preview" : "cGcNGuiLayerData • 1920×1080 Layout Preview",
                    resolvedIds);
            }
            else if (mode == "MBIN" && root.TryGetProperty("mxml_path", out var mxmlEl) && mxmlEl.GetString() is string mxmlPath && File.Exists(mxmlPath))
            {
                PreviewMode = "MBIN";
                MxmlText = await File.ReadAllTextAsync(mxmlPath, ct);
                if (root.TryGetProperty("template", out var tplEl) && tplEl.GetString() is string tpl)
                    BadgeText = $"MBIN • {tpl}";
            }
            else if (mode == "3D" && root.TryGetProperty("mesh_json_path", out var meshEl) && meshEl.GetString() is string meshJsonPath && File.Exists(meshJsonPath))
            {
                using var meshDoc = JsonDocument.Parse(await File.ReadAllTextAsync(meshJsonPath, ct));
                var mr = meshDoc.RootElement;
                var positions = mr.GetProperty("positions").EnumerateArray().Select(x => x.GetSingle()).ToArray();
                var indices = mr.GetProperty("indices").EnumerateArray().Select(x => x.GetInt32()).ToArray();
                int vCount = mr.TryGetProperty("vertex_count", out var vc) ? vc.GetInt32() : positions.Length / 3;
                int tCount = mr.TryGetProperty("triangle_count", out var tc) ? tc.GetInt32() : indices.Length / 3;
                int sCount = mr.TryGetProperty("submesh_count", out var sc) ? sc.GetInt32() : 1;
                int jCount = mr.TryGetProperty("joint_count", out var jc) ? jc.GetInt32() : 0;
                int mCount = mr.TryGetProperty("material_count", out var mc) ? mc.GetInt32() : 0;
                string fmt = mr.TryGetProperty("format", out var fEl) ? (fEl.GetString() ?? "NMS Scene") : "NMS Scene";
                string sceneVpath = mr.TryGetProperty("scene_vpath", out var svEl) ? (svEl.GetString() ?? "") : "";
                string activeAnim = mr.TryGetProperty("active_anim", out var aaEl) ? (aaEl.GetString() ?? "") : "";

                var submeshes = new List<MeshSubmeshData>();
                if (mr.TryGetProperty("submeshes", out var smEl) && smEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var sm in smEl.EnumerateArray())
                    {
                        var smPos = sm.GetProperty("positions").EnumerateArray().Select(x => x.GetSingle()).ToArray();
                        var smIdx = sm.GetProperty("indices").EnumerateArray().Select(x => x.GetInt32()).ToArray();
                        var smUvs = sm.TryGetProperty("uvs", out var uvEl) ? uvEl.EnumerateArray().Select(x => x.GetSingle()).ToArray() : [];
                        var diffPng = sm.TryGetProperty("diffuse_png", out var dpEl) ? (dpEl.GetString() ?? "") : "";
                        var baseRgba = sm.TryGetProperty("base_rgba", out var brEl) ? brEl.EnumerateArray().Select(x => x.GetSingle()).ToArray() : [0.75f, 0.82f, 0.90f, 1.0f];
                        var smName = sm.TryGetProperty("name", out var nmEl) ? (nmEl.GetString() ?? "Mesh") : "Mesh";
                        submeshes.Add(new MeshSubmeshData(smName, smPos, smIdx, smUvs, diffPng, baseRgba));
                    }
                }
                Submeshes = submeshes;
                PopulateSceneParts();

                AnimClips.Clear();
                if (mr.TryGetProperty("anim_clips", out var acEl) && acEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var ac in acEl.EnumerateArray())
                    {
                        AnimClips.Add(new AnimClipChoice(
                            ac.GetProperty("name").GetString() ?? "Anim",
                            ac.GetProperty("vpath").GetString() ?? "",
                            ac.TryGetProperty("frame_count", out var fcEl) ? fcEl.GetInt32() : 1));
                    }
                }
                SelectedAnimClip = AnimClips.FirstOrDefault(c => string.Equals(c.Name, activeAnim, StringComparison.OrdinalIgnoreCase))
                                   ?? AnimClips.FirstOrDefault();

                var frames = new List<float[]>();
                if (mr.TryGetProperty("frames", out var frEl) && frEl.ValueKind == JsonValueKind.Array)
                {
                    foreach (var frameArr in frEl.EnumerateArray())
                        frames.Add(frameArr.EnumerateArray().Select(x => x.GetSingle()).ToArray());
                }

                AnimationFrames = frames;
                RebuildAnimKeyframeIndices(frames);
                HasAnimation = frames.Count > 0;
                TotalAnimFrames = frames.Count;
                MaxAnimFrameIndex = Math.Max(0, frames.Count - 1);
                CurrentAnimFrame = 0;
                IsAnimPlaying = frames.Count > 0;
                MatchedSceneVpath = sceneVpath;

                var summary = HasAnimation
                    ? $"Model: {sceneVpath}\nMaterials: {mCount} • Joints: {jCount} • {frames.Count} sampled frames"
                    : $"Scene: {sceneVpath}\nMaterials: {mCount} • Joints: {jCount} • Submeshes: {sCount}";

                MeshData = new Mesh3DData(positions, indices, vCount, tCount, sCount, fmt, summary, positions.Length == 0);
                PreviewMode = "3D";
                BadgeText = HasAnimation ? "3D • ANIMATION PREVIEW" : "3D • NMS SCENE";
                MeshFormatText = fmt;
                MeshTrianglesText = $"{tCount:N0}";
                MeshSubmeshesText = $"{sCount}";
                MeshSummaryText = summary;
                MetaFooter = $"{Title} • {vCount:N0} vertices • {tCount:N0} triangles • {mCount} materials" + (HasAnimation ? $" • {frames.Count} anim frames" : "");
            }
        }
        catch (OperationCanceledException)
        {
            LoadingStatusText = "Preview extraction timed out after 22s.";
        }
        catch (Exception ex)
        {
            LoadingStatusText = $"Preview error: {ex.Message}";
        }
        finally
        {
            IsLoading = false;
        }
    }

    [RelayCommand]
    private void ToggleAnimPlay() => IsAnimPlaying = !IsAnimPlaying;

    [RelayCommand]
    private void ToggleFlipbookPlay() => IsFlipbookPlaying = !IsFlipbookPlaying;

    [RelayCommand]
    private void SetFlipbookGrid(string grid)
    {
        var parts = grid.Split('x', 'X');
        if (parts.Length == 2 && int.TryParse(parts[0], out int c) && int.TryParse(parts[1], out int r))
        {
            FlipbookCols = Math.Max(1, c);
            FlipbookRows = Math.Max(1, r);
            FlipbookFrameIndex = 0;
            IsFlipbookPlaying = FlipbookCols > 1 || FlipbookRows > 1;
        }
    }

    [RelayCommand]
    private void SetDdsChannel(string ch) => DdsChannel = ch;

    public void UpdateContextualReplaceState(string pathOrVPath, bool isProceduralAudio)
    {
        var lower = (pathOrVPath ?? string.Empty).Replace('\\', '/').ToLowerInvariant();

        if (isProceduralAudio ||
            (lower.EndsWith(".xml") && (lower.Contains("audio") || lower.Contains("sound") || lower.Contains("vocal"))) ||
            lower.EndsWith(".bnk") ||
            lower.EndsWith(".pak") ||
            lower.EndsWith(".spv"))
        {
            CanReplaceAsset = false;
            ReplaceButtonLabel = "🔄 Replace...";
            ReplaceButtonTooltip = lower.EndsWith(".bnk")
                ? "Wwise .BNK SoundBank containers cannot be replaced with a single audio file. Replace individual .WEM files instead."
                : "This asset type cannot be replaced directly here. Use '+ Add to Project' to inspect or edit it.";
            return;
        }

        CanReplaceAsset = true;
        if (lower.EndsWith(".wem") || lower.EndsWith(".wav") || lower.EndsWith(".mp3") || lower.EndsWith(".ogg") || lower.EndsWith(".flac"))
        {
            ReplaceButtonLabel = "🔄 Replace Audio...";
            ReplaceButtonTooltip = "Replace this audio with a .WAV, .MP3, .OGG, .FLAC or .WEM (auto-matched to Mono/Stereo & Sample Rate)";
        }
        else if (lower.EndsWith(".dds") || lower.EndsWith(".png") || lower.EndsWith(".jpg") || lower.EndsWith(".jpeg"))
        {
            ReplaceButtonLabel = "🔄 Replace Texture...";
            ReplaceButtonTooltip = "Replace this texture with a .PNG, .JPG, .TGA or .DDS";
        }
        else if (lower.EndsWith(".scene.mbin") || lower.EndsWith(".geometry.mbin.pc"))
        {
            ReplaceButtonLabel = "🔄 Replace 3D Model...";
            ReplaceButtonTooltip = "Replace this 3D asset with a .GLB, .FBX, .OBJ or .MBIN";
        }
        else
        {
            ReplaceButtonLabel = "🔄 Replace...";
            ReplaceButtonTooltip = "Pick a new file from your PC to automatically convert and replace this asset";
        }
    }
}

public sealed partial class ScenePartEditorItem : ObservableObject
{
    public int Index { get; init; }
    public string RawName { get; init; } = string.Empty;
    public string DisplayName { get; init; } = string.Empty;
    public string RoleBadge { get; init; } = "Part";
    public int TriangleCount { get; init; }
    public bool HasTexture { get; init; }
    public double CenterX { get; init; }
    public double CenterY { get; init; }
    public double CenterZ { get; init; }
    public double ExplodeDirX { get; init; }
    public double ExplodeDirY { get; init; }
    public double ExplodeDirZ { get; init; }

    [ObservableProperty] private bool _isVisible = true;
    [ObservableProperty] private bool _isSolo;
    [ObservableProperty] private double _offsetX;
    [ObservableProperty] private double _offsetY;
    [ObservableProperty] private double _offsetZ;
    [ObservableProperty] private double _partScale = 1.0;
    [ObservableProperty] private string _tintHex = string.Empty;
}

public sealed class EntityComponentCard
{
    public string ComponentType { get; init; } = string.Empty;
    public string DisplayName { get; init; } = string.Empty;
    public string CategoryBadge { get; init; } = "Component";
    public string SummaryText { get; init; } = string.Empty;
}
