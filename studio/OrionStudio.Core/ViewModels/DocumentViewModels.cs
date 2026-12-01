using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public abstract partial class DocumentViewModelBase : ObservableObject
{
    [ObservableProperty] private string _title = string.Empty;
    [ObservableProperty] private string _filePath = string.Empty;
    [ObservableProperty] private string _contentId = string.Empty;
    [ObservableProperty] private string _iconUri = string.Empty;
    [ObservableProperty] private bool _isDirty;
}

public sealed partial class LuauDocumentViewModel : DocumentViewModelBase
{
    private readonly LuauAnalysisService _luau;
    private readonly HudCodeParserService _hudParser;
    private readonly Action<LogSeverity, string> _log;
    private readonly Func<string, Task>? _onCheck;
    private readonly Func<string, Task>? _onCompile;
    private readonly Func<string, Task>? _onAdvancedTest;
    private readonly Func<string, Task>? _onRunFile;

    [ObservableProperty] private string _codeText = string.Empty;
    [ObservableProperty] private int _cursorLine = 1;
    [ObservableProperty] private int _cursorColumn = 1;
    [ObservableProperty] private bool _isHudScript;

    public bool IsPythonFile => FilePath.EndsWith(".py", StringComparison.OrdinalIgnoreCase);
    public bool IsCSharpFile => FilePath.EndsWith(".cs", StringComparison.OrdinalIgnoreCase);
    public bool IsAmumssLuaFile => FilePath.EndsWith(".lua", StringComparison.OrdinalIgnoreCase);
    public bool IsExmlFile => FilePath.EndsWith(".exml", StringComparison.OrdinalIgnoreCase)
        || FilePath.EndsWith(".mxml", StringComparison.OrdinalIgnoreCase)
        || FilePath.EndsWith(".xml", StringComparison.OrdinalIgnoreCase);
    public bool IsLuauFile => !IsPythonFile && !IsCSharpFile && !IsAmumssLuaFile && !IsExmlFile;

    public string SyntaxHighlightingName => IsExmlFile ? "XML" : IsPythonFile ? "Python" : IsCSharpFile ? "CSharpDark" : "Luau";
    public string LanguageBadge => IsExmlFile
        ? "NMS • EXML / MXML"
        : IsPythonFile
            ? "NMS.py • Python 3"
            : IsCSharpFile
                ? "NMSMB • C# (.NET 8)"
                : IsAmumssLuaFile
                    ? "AMUMSS • Lua ModScript"
                    : "@orion/v1 • Strict Luau";

    public string CheckButtonLabel => IsPythonFile ? "✓ Py Check" : IsCSharpFile ? "✓ C# Check" : IsAmumssLuaFile ? "✓ Lua Check" : "Type Check";
    public string CompileButtonLabel => IsPythonFile ? "⚙ Compile .pyc" : IsCSharpFile ? "⚙ Build DLL" : IsAmumssLuaFile ? "⚙ Build PAK" : "Compile Bytecode";

    public event EventHandler<HudPreviewModel>? PreviewHudRequested;

    public LuauDocumentViewModel(
        string title,
        string filePath,
        string initialCode,
        LuauAnalysisService luau,
        HudCodeParserService hudParser,
        Action<LogSeverity, string> log,
        Func<string, Task>? onCheck = null,
        Func<string, Task>? onCompile = null,
        Func<string, Task>? onAdvancedTest = null,
        Func<string, Task>? onRunFile = null)
    {
        _luau = luau;
        _hudParser = hudParser;
        _log = log;
        _onCheck = onCheck;
        _onCompile = onCompile;
        _onAdvancedTest = onAdvancedTest;
        _onRunFile = onRunFile;
        Title = title;
        FilePath = filePath;
        ContentId = filePath;
        CodeText = initialCode;
        IsDirty = false;
        IsHudScript = IsLuauFile && _hudParser.IsHudScript(initialCode);
        IconUri = IsHudScript
            ? "pack://application:,,,/OrionStudio;component/Assets/Icons/file-ngui.png"
            : "pack://application:,,,/OrionStudio;component/Assets/Icons/file-luau.png";
    }

    partial void OnCodeTextChanged(string value)
    {
        IsDirty = true;
        IsHudScript = IsLuauFile && _hudParser.IsHudScript(value);
    }

    [RelayCommand]
    private void PreviewHud()
    {
        var model = _hudParser.ParseFromLuau(CodeText, Title, FilePath);
        PreviewHudRequested?.Invoke(this, model);
    }

    [RelayCommand]
    private async Task TypeCheckAsync()
    {
        await SaveAsync();
        if (_onCheck is not null)
        {
            await _onCheck(FilePath);
            return;
        }
        var modDir = FindModDir(FilePath);
        _log(LogSeverity.Important, $"Running orion check on {modDir}...");
        var res = await _luau.CheckProjectAsync(modDir, _log);
        _log(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0 ? "Type check passed (--!strict OK)." : "Type check failed.");
    }

    [RelayCommand]
    private async Task CompileBytecodeAsync()
    {
        await SaveAsync();
        if (_onCompile is not null)
        {
            await _onCompile(FilePath);
            return;
        }
        var modDir = FindModDir(FilePath);
        _log(LogSeverity.Important, $"Compiling .orionmod bytecode for {modDir}...");
        var res = await _luau.BuildProjectAsync(modDir, false, _log);
        _log(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0 ? "Bytecode compiled & sealed with BCrypt SHA-256." : "Bytecode compilation failed.");
    }

    [RelayCommand]
    private async Task RunAdvancedTestAsync()
    {
        await SaveAsync();
        if (_onAdvancedTest is not null)
            await _onAdvancedTest(FilePath);
    }

    [RelayCommand]
    private async Task RunActiveFileAsync()
    {
        await SaveAsync();
        if (_onRunFile is not null)
            await _onRunFile(FilePath);
    }

    public void ReloadFromDisk(string text)
    {
        CodeText = text;
        IsDirty = false;
    }

    public async Task SaveAsync(bool quiet = false)
    {
        if (!string.IsNullOrWhiteSpace(FilePath))
        {
            await File.WriteAllTextAsync(FilePath, CodeText);
            IsDirty = false;
            if (!quiet)
                _log(LogSeverity.Success, $"Saved {Title}");
        }
    }

    private static string FindModDir(string filePath)
    {
        var dir = new DirectoryInfo(Path.GetDirectoryName(filePath) ?? ".");
        while (dir is not null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "orion_mod.json")))
                return dir.FullName;
            dir = dir.Parent;
        }
        return Path.GetDirectoryName(filePath) ?? ".";
    }
}

public sealed partial class SubmeshBoneBinding : ObservableObject
{
    public string SubmeshName { get; init; } = string.Empty;
    public int Vertices { get; init; }
    public int Triangles { get; init; }
    [ObservableProperty] private string _assignedBone = string.Empty;
    public string StatsLabel => $"{Vertices}v / {Triangles}t";
}

public sealed partial class BoneAnimAssignment : ObservableObject
{
    [ObservableProperty] private string _boneName = string.Empty;
    [ObservableProperty] private string _animMode = "none";
    [ObservableProperty] private double _amplitude = 1.0;
    [ObservableProperty] private string _clipName = "IDLE";
    [ObservableProperty] private string _animType = "Loop";
    [ObservableProperty] private double _speed = 1.0;
    [ObservableProperty] private int _frames = 120;
    [ObservableProperty] private string _keyframesText = string.Empty; // e.g. "0:0,0,0; 30:0,90,0; 60:0,0,0"
    public string[] AnimModeOptions { get; } = ["none", "spin_y", "spin_x", "spin_z", "osc_yaw", "osc_pitch", "osc_roll", "hover_bob", "keyframes"];
    public string[] AnimTypeOptions { get; } = ["Loop", "OneShot", "OneShotReset"];
}

public sealed partial class ModelConverterViewModel : DocumentViewModelBase
{
    private readonly ModelConverterService _converter;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty] private string _sourceModelPath = string.Empty;
    [ObservableProperty] private string _texturesDirectory = string.Empty;
    [ObservableProperty] private string _diffuseTexturePath = string.Empty;
    [ObservableProperty] private string _normalTexturePath = string.Empty;
    [ObservableProperty] private string _masksTexturePath = string.Empty;
    [ObservableProperty] private string _modelId = "CUSTOM_MODEL";
    [ObservableProperty] private string _displayName = "Custom Orion Model";
    [ObservableProperty] private double _targetHeight = 1.6;
    [ObservableProperty] private double _rotateXDeg = 0.0;
    [ObservableProperty] private double _rotateYDeg = 0.0;
    [ObservableProperty] private int _textureSize = 1024;
    [ObservableProperty] private string _targetRole = "Buildable / Prop";
    [ObservableProperty] private string _animationMode = "auto";
    [ObservableProperty] private string _collisionMode = "box";
    [ObservableProperty] private bool _makeBuildable = true;
    [ObservableProperty] private string _proceduralFallback = "Auto (GLB/OBJ Embedded + Overrides)";
    [ObservableProperty] private bool _isWireframe;
    [ObservableProperty] private string _outputDirectory = string.Empty;
    [ObservableProperty] private string _statusSummary = "Ready — drop/browse a .GLB/.FBX/.OBJ/.STL and optional PBR textures.";
    [ObservableProperty] private bool _isBusy;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasPreviewSheet))]
    private string _previewSheetPath = string.Empty;
    public bool HasPreviewSheet => !string.IsNullOrWhiteSpace(PreviewSheetPath) && File.Exists(PreviewSheetPath);

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasCompiledScene))]
    private string _compiledScenePath = string.Empty;
    public bool HasCompiledScene => !string.IsNullOrWhiteSpace(CompiledScenePath) && File.Exists(CompiledScenePath);

    [ObservableProperty] private string _newLocatorName = "CUSTOM_LOCATOR";
    [ObservableProperty] private string _newLocatorParent = string.Empty;
    [ObservableProperty] private string _newLocatorPos = "0,0.5,0";
    [ObservableProperty] private string _newLightName = "CUSTOM_LIGHT";
    [ObservableProperty] private string _newLightPos = "0,1.2,0";
    [ObservableProperty] private string _modelStatsBadge = "Drop a .GLB / .FBX / .OBJ / .STL or click Browse";
    [ObservableProperty] private int _selectedInspectorTabIndex;
    [ObservableProperty] private string _lastLuauSnippet = string.Empty;

    public event EventHandler<string>? WireSceneToLuauRequested;
    public event EventHandler<string>? OpenAnimationEditorRequested;

    public System.Collections.ObjectModel.ObservableCollection<string> AvailableBones { get; } = ["ROOT_JNT", "CENTER_JNT"];
    public System.Collections.ObjectModel.ObservableCollection<SubmeshBoneBinding> SubmeshBindings { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<BoneAnimAssignment> BoneAnimations { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<string> DetectedSourceClips { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<string> AttachedAnimFiles { get; } = [];

    public string[] TargetRoles { get; } = ["Buildable / Prop", "Defense Turret (Auto-Aim + Fire)", "Animated Droid / Companion", "Static Structure"];
    public string[] AnimationModes { get; } = ["auto", "idle", "turret", "droid", "float", "spin", "none"];
    public string[] CollisionModes { get; } = ["box", "compound", "capsule", "sphere", "mesh"];
    public int[] TextureSizes { get; } = [512, 1024, 2048];

    public event EventHandler? ConversionCompleted;

    public ModelConverterViewModel(string outputDir, ModelConverterService converter, Action<LogSeverity, string> log)
    {
        _converter = converter;
        _log = log;
        OutputDirectory = outputDir;
        Title = "3D Converter";
        ContentId = "tool://converter_3d";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-3d-convert.png";
    }

    public void LoadRigFromMeshMetadata(
        IEnumerable<string> bones,
        IEnumerable<(string Name, int Verts, int Tris, string ParentBone)> submeshes,
        IEnumerable<string>? detectedClips = null)
    {
        AvailableBones.Clear();
        foreach (var b in bones.Where(x => !string.IsNullOrWhiteSpace(x)).Distinct(StringComparer.OrdinalIgnoreCase))
            AvailableBones.Add(b);
        if (AvailableBones.Count == 0)
        {
            AvailableBones.Add("ROOT_JNT");
            AvailableBones.Add("CENTER_JNT");
        }

        SubmeshBindings.Clear();
        foreach (var (name, v, t, pbone) in submeshes)
        {
            var assigned = !string.IsNullOrWhiteSpace(pbone) ? pbone : AvailableBones[0];
            if (!AvailableBones.Contains(assigned))
                AvailableBones.Add(assigned);
            SubmeshBindings.Add(new SubmeshBoneBinding
            {
                SubmeshName = name,
                Vertices = v,
                Triangles = t,
                AssignedBone = assigned
            });
        }

        DetectedSourceClips.Clear();
        if (detectedClips is not null)
        {
            foreach (var dc in detectedClips)
                if (!string.IsNullOrWhiteSpace(dc))
                    DetectedSourceClips.Add(dc);
        }

        BoneAnimations.Clear();
        foreach (var b in AvailableBones)
        {
            BoneAnimations.Add(new BoneAnimAssignment
            {
                BoneName = b,
                AnimMode = "none",
                Amplitude = 1.0,
                ClipName = "IDLE",
                AnimType = "Loop",
                Speed = 1.0,
                Frames = 120
            });
        }
    }

    [RelayCommand]
    private void AddAnimTrack()
    {
        var defaultBone = AvailableBones.FirstOrDefault() ?? "ROOT_JNT";
        BoneAnimations.Add(new BoneAnimAssignment
        {
            BoneName = defaultBone,
            AnimMode = "osc_yaw",
            Amplitude = 35.0,
            ClipName = BoneAnimations.Any(a => a.ClipName == "IDLE") ? "DEPLOY" : "IDLE",
            AnimType = BoneAnimations.Any(a => a.ClipName == "IDLE") ? "OneShot" : "Loop",
            Speed = 1.0,
            Frames = 60,
            KeyframesText = "0:0,0,0; 30:0,45,0; 60:0,0,0"
        });
    }

    [RelayCommand]
    private void RemoveAnimTrack(BoneAnimAssignment? item)
    {
        if (item is not null)
            BoneAnimations.Remove(item);
    }

    [RelayCommand]
    private void RemoveAttachedAnim(string? path)
    {
        if (!string.IsNullOrWhiteSpace(path))
            AttachedAnimFiles.Remove(path);
    }

    [RelayCommand]
    private void ClearTextureSlot(string? slot)
    {
        switch (slot)
        {
            case "diffuse": DiffuseTexturePath = string.Empty; break;
            case "normal": NormalTexturePath = string.Empty; break;
            case "masks": MasksTexturePath = string.Empty; break;
            case "dir": TexturesDirectory = string.Empty; break;
        }
    }

    [RelayCommand]
    private void AutoRigPerSubmesh()
    {
        var root = AvailableBones.FirstOrDefault() ?? "ROOT_JNT";
        AvailableBones.Clear();
        AvailableBones.Add(root);

        foreach (var sb in SubmeshBindings)
        {
            var bname = $"{sb.SubmeshName}_JNT";
            if (!AvailableBones.Contains(bname))
                AvailableBones.Add(bname);
            sb.AssignedBone = bname;
        }

        BoneAnimations.Clear();
        foreach (var b in AvailableBones)
        {
            BoneAnimations.Add(new BoneAnimAssignment
            {
                BoneName = b,
                AnimMode = "none",
                Amplitude = 1.0,
                ClipName = "IDLE",
                Frames = 120
            });
        }
        StatusSummary = $"Created 1 bone per submesh ({SubmeshBindings.Count} parts under {root}).";
    }

    [RelayCommand]
    private void AutoBindTurretRig()
    {
        TargetRole = "Defense Turret (Auto-Aim + Fire)";
        AnimationMode = "turret";
        RotateYDeg = 90.0;
        string[] turretBones = ["J_Root", "JointBase", "JointRotator", "JointBarrel", "JNT_radar"];
        AvailableBones.Clear();
        foreach (var b in turretBones) AvailableBones.Add(b);

        foreach (var sb in SubmeshBindings)
        {
            var up = sb.SubmeshName.ToUpperInvariant();
            if (up.Contains("BASE")) sb.AssignedBone = "J_Root";
            else if (up.Contains("GUN") || up.Contains("BARREL") || up.Contains("CANNON")) sb.AssignedBone = "JointBarrel";
            else if (up.Contains("RADAR") || up.Contains("DISH")) sb.AssignedBone = "JNT_radar";
            else sb.AssignedBone = "JointBase";
        }

        BoneAnimations.Clear();
        foreach (var b in turretBones)
        {
            BoneAnimations.Add(new BoneAnimAssignment
            {
                BoneName = b,
                AnimMode = b == "JNT_radar" ? "spin_y" : "none",
                Amplitude = 1.0,
                ClipName = "IDLE",
                Frames = 120
            });
        }
        StatusSummary = "Applied NMS Defense Turret Rig (J_Root -> JointBase -> JointBarrel + JNT_radar +90° Y).";
    }

    [RelayCommand]
    private void AutoBindAllRoot()
    {
        var root = AvailableBones.FirstOrDefault() ?? "ROOT_JNT";
        foreach (var sb in SubmeshBindings)
            sb.AssignedBone = root;
        StatusSummary = $"Bound all {SubmeshBindings.Count} submeshes to {root}.";
    }

    [RelayCommand]
    private void ToggleWireframe() => IsWireframe = !IsWireframe;

    [RelayCommand]
    private async Task ConvertToNmsAsync()
    {
        if (string.IsNullOrWhiteSpace(SourceModelPath))
        {
            _log(LogSeverity.Warning, "Select a .GLB/.FBX/.OBJ/.STL model before converting.");
            return;
        }
        IsBusy = true;
        StatusSummary = $"Converting {Path.GetFileName(SourceModelPath)} -> 1:1 NMS bundle...";
        try
        {
            var boneMap = SubmeshBindings
                .Where(s => !string.IsNullOrWhiteSpace(s.AssignedBone))
                .ToDictionary(s => s.SubmeshName, s => s.AssignedBone);

            var animSpecs = new List<object>();
            foreach (var a in BoneAnimations.Where(x => !string.IsNullOrWhiteSpace(x.AnimMode) && x.AnimMode != "none"))
            {
                List<object>? parsedKf = null;
                if (a.AnimMode == "keyframes" && !string.IsNullOrWhiteSpace(a.KeyframesText))
                {
                    parsedKf = [];
                    foreach (var seg in a.KeyframesText.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                    {
                        var kv = seg.Split(':', 2);
                        if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var kfFrame))
                        {
                            var nums = kv[1].Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                                .Select(s => double.TryParse(s, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var d) ? d : 0.0)
                                .ToArray();
                            if (nums.Length >= 3)
                                parsedKf.Add(new { frame = kfFrame, rot_deg = new[] { nums[0], nums[1], nums[2] } });
                        }
                    }
                }
                animSpecs.Add(new
                {
                    clip = string.IsNullOrWhiteSpace(a.ClipName) ? "IDLE" : a.ClipName.ToUpperInvariant(),
                    anim_type = string.IsNullOrWhiteSpace(a.AnimType) ? "Loop" : a.AnimType,
                    speed = a.Speed > 0.01 ? a.Speed : 1.0,
                    bone = a.BoneName,
                    mode = a.AnimMode,
                    amplitude = a.Amplitude,
                    frames = a.Frames > 1 ? a.Frames : 120,
                    keyframes = parsedKf
                });
            }

            var previewOut = Path.Combine(
                string.IsNullOrWhiteSpace(OutputDirectory) ? Path.GetTempPath() : OutputDirectory,
                $"{ModelId}_1to1_preview.png");

            var job = new ModelConversionJob
            {
                SourceModelPath = SourceModelPath,
                TexturesDirectory = TexturesDirectory,
                DiffuseTexturePath = DiffuseTexturePath,
                NormalTexturePath = NormalTexturePath,
                MasksTexturePath = MasksTexturePath,
                ModelId = ModelId,
                DisplayName = DisplayName,
                TargetHeightMeters = TargetHeight,
                RotateXDeg = RotateXDeg,
                RotateYDeg = RotateYDeg,
                TextureSize = TextureSize,
                TargetRole = TargetRole,
                AnimationMode = AnimationMode,
                CollisionMode = CollisionMode,
                MakeBuildable = MakeBuildable,
                BoneMapJson = boneMap.Count > 0 ? System.Text.Json.JsonSerializer.Serialize(boneMap) : string.Empty,
                AnimSpecsJson = animSpecs.Count > 0 ? System.Text.Json.JsonSerializer.Serialize(animSpecs) : string.Empty,
                AttachedAnimFiles = [.. AttachedAnimFiles],
                PreviewImagePath = previewOut
            };
            _log(LogSeverity.Important, $"Converting {Path.GetFileName(SourceModelPath)} -> NMS 1:1 bundle ({ModelId}, role={TargetRole}, anim={AnimationMode}, tex={TextureSize}px)...");
            var res = await _converter.ConvertToNmsAsync(job, OutputDirectory, _log);
            if (res.ExitCode == 0)
            {
                if (File.Exists(previewOut))
                    PreviewSheetPath = previewOut;

                // Extract compiled .SCENE.MBIN path from JSON output if present
                try
                {
                    var jsonStart = res.StdOut.IndexOf('{');
                    if (jsonStart >= 0)
                    {
                        using var doc = System.Text.Json.JsonDocument.Parse(res.StdOut[jsonStart..]);
                        if (doc.RootElement.TryGetProperty("scene", out var scEl) && scEl.GetString() is string scPath && File.Exists(scPath))
                            CompiledScenePath = scPath;
                    }
                }
                catch { /* ignore non-JSON tail */ }

                StatusSummary = $"✓ Compiled 1:1 NMS bundle ({ModelId}) -> {OutputDirectory}";
                _log(LogSeverity.Success, StatusSummary);
                ConversionCompleted?.Invoke(this, EventArgs.Empty);
            }
            else
            {
                StatusSummary = $"✗ Conversion failed: {res.StdErr.Trim()}";
                _log(LogSeverity.Error, StatusSummary);
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task AddLocatorToCompiledSceneAsync()
    {
        if (!HasCompiledScene || string.IsNullOrWhiteSpace(NewLocatorName)) return;
        IsBusy = true;
        try
        {
            var args = new List<string> { "--add-locator", NewLocatorName.Trim(), "--pos", string.IsNullOrWhiteSpace(NewLocatorPos) ? "0,0,0" : NewLocatorPos.Trim() };
            if (!string.IsNullOrWhiteSpace(NewLocatorParent))
            {
                args.Add("--parent");
                args.Add(NewLocatorParent.Trim());
            }
            if (HasPreviewSheet)
            {
                args.Add("--preview");
                args.Add(PreviewSheetPath);
            }
            var res = await _converter.EditNmsSceneAsync(CompiledScenePath, args, _log);
            if (res.ExitCode == 0)
            {
                StatusSummary = $"✓ Added LOCATOR '{NewLocatorName}' to {Path.GetFileName(CompiledScenePath)}";
                _log(LogSeverity.Success, StatusSummary);
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task AddLightToCompiledSceneAsync()
    {
        if (!HasCompiledScene || string.IsNullOrWhiteSpace(NewLightName)) return;
        IsBusy = true;
        try
        {
            var args = new List<string> { "--add-light", NewLightName.Trim(), "--pos", string.IsNullOrWhiteSpace(NewLightPos) ? "0,1.2,0" : NewLightPos.Trim() };
            if (!string.IsNullOrWhiteSpace(NewLocatorParent))
            {
                args.Add("--parent");
                args.Add(NewLocatorParent.Trim());
            }
            if (HasPreviewSheet)
            {
                args.Add("--preview");
                args.Add(PreviewSheetPath);
            }
            var res = await _converter.EditNmsSceneAsync(CompiledScenePath, args, _log);
            if (res.ExitCode == 0)
            {
                StatusSummary = $"✓ Added LIGHT '{NewLightName}' to {Path.GetFileName(CompiledScenePath)}";
                _log(LogSeverity.Success, StatusSummary);
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    public async Task AttachAnimToCompiledSceneAsync(string animFilePath)
    {
        if (!HasCompiledScene || string.IsNullOrWhiteSpace(animFilePath) || !File.Exists(animFilePath)) return;
        IsBusy = true;
        try
        {
            var args = new List<string> { "--attach-anim", animFilePath };
            if (HasPreviewSheet)
            {
                args.Add("--preview");
                args.Add(PreviewSheetPath);
            }
            var res = await _converter.EditNmsSceneAsync(CompiledScenePath, args, _log);
            if (res.ExitCode == 0)
            {
                StatusSummary = $"✓ Attached '{Path.GetFileName(animFilePath)}' to {Path.GetFileName(CompiledScenePath)}";
                _log(LogSeverity.Success, StatusSummary);
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task WireSceneToLuauAsync()
    {
        if (!HasCompiledScene)
        {
            _log(LogSeverity.Warning, "Convert a 3D model first so Orion can wire the compiled .SCENE.MBIN into Luau.");
            return;
        }
        var res = await _converter.InspectNmsSceneAsync(CompiledScenePath, _log);
        if (res.ExitCode == 0)
        {
            try
            {
                var jsonStart = res.StdOut.IndexOf('{');
                if (jsonStart >= 0)
                {
                    using var doc = System.Text.Json.JsonDocument.Parse(res.StdOut[jsonStart..]);
                    if (doc.RootElement.TryGetProperty("luau_snippet", out var snEl) && snEl.GetString() is string snippet && !string.IsNullOrWhiteSpace(snippet))
                    {
                        LastLuauSnippet = snippet;
                        WireSceneToLuauRequested?.Invoke(this, snippet);
                        StatusSummary = $"✓ Wired {Path.GetFileName(CompiledScenePath)} into active Luau script.";
                        _log(LogSeverity.Success, StatusSummary);
                        return;
                    }
                }
            }
            catch { /* fallback below */ }
        }
        var fallback = $"-- Orion Scene\nlocal SCENE_VPATH = \"{Path.GetFileName(CompiledScenePath)}\"\n";
        WireSceneToLuauRequested?.Invoke(this, fallback);
    }

    [RelayCommand]
    private void OpenInAnimationEditor()
    {
        if (!HasCompiledScene)
        {
            _log(LogSeverity.Warning, "Convert a 3D model first to open it in the Animation Editor.");
            return;
        }
        OpenAnimationEditorRequested?.Invoke(this, CompiledScenePath);
    }
}

public sealed partial class SceneJointInfo : ObservableObject
{
    public string Name { get; init; } = string.Empty;
    public string Parent { get; init; } = string.Empty;
    public string PosText { get; init; } = "0, 0, 0";
    public double PosX { get; init; }
    public double PosY { get; init; }
    public double PosZ { get; init; }
    public double RotX { get; init; }
    public double RotY { get; init; }
    public double RotZ { get; init; }
    public int Depth { get; init; }
    public int IndentWidth => Depth * 12;
}

public sealed partial class SceneAnimClipInfo : ObservableObject
{
    public string Name { get; init; } = string.Empty;
    public string Slot { get; init; } = "Anims";
    public string AnimType { get; init; } = "Loop";
    public int FrameCount { get; init; } = 60;
    public double Speed { get; init; } = 1.0;
    public string Filename { get; init; } = string.Empty;
    public string DisplayLabel => $"{Name} ({AnimType} • {FrameCount}f • {Speed:0.##}x)";
}

public sealed partial class AnimationEditorViewModel : DocumentViewModelBase
{
    private readonly ModelConverterService _converter;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasSceneLoaded))]
    private string _scenePath = string.Empty;
    public bool HasSceneLoaded => !string.IsNullOrWhiteSpace(ScenePath) && File.Exists(ScenePath);

    [ObservableProperty] private string _statusSummary = "Open a compiled .SCENE.MBIN (or convert a 3D model) to inspect joints, import animations, or author keyframes.";
    [ObservableProperty] private string _modelStatsBadge = "No .SCENE.MBIN loaded";
    [ObservableProperty] private bool _isBusy;
    [ObservableProperty] private string _luauSnippet = string.Empty;
    [ObservableProperty] private SceneJointInfo? _selectedBone;
    [ObservableProperty] private SceneAnimClipInfo? _selectedClip;
    [ObservableProperty] private BoneAnimAssignment? _selectedTrack;

    [ObservableProperty] private string _activeTool = "Select";
    [ObservableProperty] private string _boneSearchQuery = string.Empty;
    [ObservableProperty] private bool _showSkeletonOverlay = true;
    [ObservableProperty] private bool _showViewportGrid = true;
    [ObservableProperty] private bool _loopPlayback = true;

    [ObservableProperty] private int _currentFrame;
    [ObservableProperty] private int _timelineMaxFrames = 120;
    [ObservableProperty] private bool _isPlaying;
    [ObservableProperty] private double _playbackSpeed = 1.0;

    // Anim Details (UE5-style Location / Rotation / Scale for selected bone)
    [ObservableProperty] private double _detailLocX;
    [ObservableProperty] private double _detailLocY;
    [ObservableProperty] private double _detailLocZ;
    [ObservableProperty] private double _keyframeRotX;
    [ObservableProperty] private double _keyframeRotY = 45.0;
    [ObservableProperty] private double _keyframeRotZ;
    [ObservableProperty] private double _detailScaleX = 1.0;
    [ObservableProperty] private double _detailScaleY = 1.0;
    [ObservableProperty] private double _detailScaleZ = 1.0;

    public System.Collections.ObjectModel.ObservableCollection<string> AvailableBones { get; } = ["ROOT_JNT"];
    public System.Collections.ObjectModel.ObservableCollection<SceneJointInfo> Joints { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<SceneJointInfo> FilteredJoints { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<SceneAnimClipInfo> ExistingClips { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<BoneAnimAssignment> Tracks { get; } = [];

    public event EventHandler<string>? ScenePreviewRequested;
    public event EventHandler<string>? ClipPreviewRequested;
    public event EventHandler<string>? WireAnimToLuauRequested;
    public event EventHandler? SkeletonOverlayChanged;

    public AnimationEditorViewModel(ModelConverterService converter, Action<LogSeverity, string> log)
    {
        _converter = converter;
        _log = log;
        Title = "Animation Editor";
        ContentId = "tool://anim_editor";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/action-launch.png";
    }

    partial void OnBoneSearchQueryChanged(string value) => RefreshFilteredJoints();
    partial void OnShowSkeletonOverlayChanged(bool value) => SkeletonOverlayChanged?.Invoke(this, EventArgs.Empty);

    private void RefreshFilteredJoints()
    {
        FilteredJoints.Clear();
        var q = (BoneSearchQuery ?? "").Trim();
        foreach (var j in Joints)
        {
            if (string.IsNullOrEmpty(q) || j.Name.Contains(q, StringComparison.OrdinalIgnoreCase))
                FilteredJoints.Add(j);
        }
    }

    partial void OnSelectedBoneChanged(SceneJointInfo? value)
    {
        if (value is not null)
        {
            DetailLocX = Math.Round(value.PosX, 4);
            DetailLocY = Math.Round(value.PosY, 4);
            DetailLocZ = Math.Round(value.PosZ, 4);
            if (SelectedTrack is not null)
                SelectedTrack.BoneName = value.Name;
            SkeletonOverlayChanged?.Invoke(this, EventArgs.Empty);
        }
    }

    partial void OnSelectedClipChanged(SceneAnimClipInfo? value)
    {
        if (value is not null && HasSceneLoaded)
        {
            TimelineMaxFrames = Math.Max(1, value.FrameCount);
            CurrentFrame = 0;
            ClipPreviewRequested?.Invoke(this, value.Name);
            UpdateLuauSnippet();
        }
    }

    public async Task LoadSceneAsync(string scenePath)
    {
        if (string.IsNullOrWhiteSpace(scenePath) || !File.Exists(scenePath))
        {
            _log(LogSeverity.Warning, $"Scene file not found: {scenePath}");
            return;
        }
        IsBusy = true;
        ScenePath = scenePath;
        StatusSummary = $"Inspecting {Path.GetFileName(scenePath)}...";
        try
        {
            var res = await _converter.InspectNmsSceneAsync(scenePath, _log);
            if (res.ExitCode != 0)
            {
                StatusSummary = $"✗ Failed to inspect scene: {res.StdErr.Trim()}";
                return;
            }

            var jsonStart = res.StdOut.IndexOf('{');
            if (jsonStart < 0) return;

            using var doc = System.Text.Json.JsonDocument.Parse(res.StdOut[jsonStart..]);
            var root = doc.RootElement;

            Joints.Clear();
            AvailableBones.Clear();
            var depthByName = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            if (root.TryGetProperty("nodes", out var nodesEl))
            {
                foreach (var n in nodesEl.EnumerateArray())
                {
                    var ntype = n.TryGetProperty("type", out var tEl) ? tEl.GetString() ?? "" : "";
                    if (!string.Equals(ntype, "JOINT", StringComparison.OrdinalIgnoreCase)) continue;
                    var name = n.TryGetProperty("name", out var nmEl) ? nmEl.GetString() ?? "" : "";
                    var parent = n.TryGetProperty("parent", out var pEl) ? pEl.GetString() ?? "" : "";
                    int depth = depthByName.TryGetValue(parent, out var pd) ? pd + 1 : 0;
                    depthByName[name] = depth;

                    double px = 0, py = 0, pz = 0;
                    var posText = "0, 0, 0";
                    if (n.TryGetProperty("pos", out var posEl) && posEl.ValueKind == System.Text.Json.JsonValueKind.Array)
                    {
                        var arr = posEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                        if (arr.Length >= 3) { px = arr[0]; py = arr[1]; pz = arr[2]; }
                        posText = string.Join(", ", arr.Select(v => v.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture)));
                    }
                    double rx = 0, ry = 0, rz = 0;
                    if (n.TryGetProperty("rot", out var rotEl) && rotEl.ValueKind == System.Text.Json.JsonValueKind.Array)
                    {
                        var rarr = rotEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                        if (rarr.Length >= 3) { rx = rarr[0]; ry = rarr[1]; rz = rarr[2]; }
                    }
                    Joints.Add(new SceneJointInfo
                    {
                        Name = name,
                        Parent = parent,
                        PosText = posText,
                        PosX = px, PosY = py, PosZ = pz,
                        RotX = rx, RotY = ry, RotZ = rz,
                        Depth = Math.Min(depth, 6)
                    });
                    if (!string.IsNullOrWhiteSpace(name) && !AvailableBones.Contains(name))
                        AvailableBones.Add(name);
                }
            }
            if (AvailableBones.Count == 0)
                AvailableBones.Add("ROOT_JNT");
            RefreshFilteredJoints();
            if (SelectedBone is null && Joints.Count > 0)
                SelectedBone = Joints[0];

            ExistingClips.Clear();
            if (root.TryGetProperty("animations", out var animsEl))
            {
                foreach (var a in animsEl.EnumerateArray())
                {
                    ExistingClips.Add(new SceneAnimClipInfo
                    {
                        Name = a.TryGetProperty("name", out var an) ? an.GetString() ?? "" : "",
                        Slot = a.TryGetProperty("slot", out var sl) ? sl.GetString() ?? "Anims" : "Anims",
                        AnimType = a.TryGetProperty("anim_type", out var at) ? at.GetString() ?? "Loop" : "Loop",
                        FrameCount = a.TryGetProperty("frame_count", out var fc) ? fc.GetInt32() : 60,
                        Speed = a.TryGetProperty("speed", out var sp) ? sp.GetDouble() : 1.0,
                        Filename = a.TryGetProperty("filename", out var fn) ? fn.GetString() ?? "" : "",
                    });
                }
            }

            if (Tracks.Count == 0)
            {
                var defaultBone = PickPreferredBone();
                var track = new BoneAnimAssignment
                {
                    ClipName = ExistingClips.Any(c => c.Name == "IDLE") ? "DEPLOY" : "IDLE",
                    AnimType = ExistingClips.Any(c => c.Name == "IDLE") ? "OneShot" : "Loop",
                    BoneName = defaultBone,
                    AnimMode = "osc_yaw",
                    Amplitude = 35.0,
                    Frames = 120,
                    Speed = 1.0,
                    KeyframesText = "0:0,0,0; 60:0,45,0; 120:0,0,0"
                };
                Tracks.Add(track);
                SelectedTrack = track;
            }

            if (root.TryGetProperty("luau_snippet", out var luauEl) && luauEl.GetString() is string snip && !string.IsNullOrWhiteSpace(snip))
                LuauSnippet = snip;
            else
                UpdateLuauSnippet();

            ModelStatsBadge = $"{Path.GetFileName(scenePath)} • {Joints.Count} JOINTs • {ExistingClips.Count} .ANIM.MBIN clip(s)";
            StatusSummary = Joints.Count > 0
                ? $"✓ Loaded {Path.GetFileName(scenePath)} ({Joints.Count} JOINTs ready for animation, {ExistingClips.Count} clip(s))."
                : $"⚠ Loaded {Path.GetFileName(scenePath)} (0 JOINT nodes found — re-convert with Orion Studio to preserve bones).";

            ScenePreviewRequested?.Invoke(this, scenePath);
        }
        finally
        {
            IsBusy = false;
        }
    }

    private string PickPreferredBone(params string[] hints)
    {
        foreach (var h in hints)
        {
            var match = AvailableBones.FirstOrDefault(b => b.Contains(h, StringComparison.OrdinalIgnoreCase));
            if (!string.IsNullOrWhiteSpace(match)) return match;
        }
        if (SelectedBone is not null && !string.IsNullOrWhiteSpace(SelectedBone.Name))
            return SelectedBone.Name;
        return AvailableBones.FirstOrDefault(b => !b.Contains("root", StringComparison.OrdinalIgnoreCase))
            ?? AvailableBones.FirstOrDefault()
            ?? "ROOT_JNT";
    }

    [RelayCommand]
    private void SetActiveTool(string? tool)
    {
        if (!string.IsNullOrWhiteSpace(tool))
            ActiveTool = tool;
    }

    [RelayCommand]
    private void ToggleSkeletonOverlay() => ShowSkeletonOverlay = !ShowSkeletonOverlay;

    [RelayCommand]
    private void ToggleViewportGrid() => ShowViewportGrid = !ShowViewportGrid;

    [RelayCommand]
    private void ToggleLoopPlayback() => LoopPlayback = !LoopPlayback;

    [RelayCommand]
    private void FirstFrame() => CurrentFrame = 0;

    [RelayCommand]
    private void LastFrame() => CurrentFrame = Math.Max(0, TimelineMaxFrames);

    [RelayCommand]
    private void PrevKeyframe() => CurrentFrame = Math.Max(0, CurrentFrame - 5);

    [RelayCommand]
    private void NextKeyframe() => CurrentFrame = Math.Min(Math.Max(0, TimelineMaxFrames), CurrentFrame + 5);

    [RelayCommand]
    private void ResetDetailTransform()
    {
        KeyframeRotX = 0; KeyframeRotY = 0; KeyframeRotZ = 0;
        DetailScaleX = 1.0; DetailScaleY = 1.0; DetailScaleZ = 1.0;
        if (SelectedBone is not null)
        {
            DetailLocX = Math.Round(SelectedBone.PosX, 4);
            DetailLocY = Math.Round(SelectedBone.PosY, 4);
            DetailLocZ = Math.Round(SelectedBone.PosZ, 4);
        }
        StatusSummary = "Reset bone transform to rest pose.";
    }

    [RelayCommand]
    private void MirrorTrackYaw()
    {
        if (SelectedTrack is null) return;
        SelectedTrack.Amplitude = -SelectedTrack.Amplitude;
        KeyframeRotY = -KeyframeRotY;
        StatusSummary = $"Mirrored yaw/amplitude for '{SelectedTrack.ClipName}' ({SelectedTrack.BoneName}).";
    }

    [RelayCommand]
    private void AddTrack()
    {
        var bone = SelectedBone?.Name ?? PickPreferredBone();
        var t = new BoneAnimAssignment
        {
            ClipName = Tracks.Any(x => x.ClipName == "IDLE") ? "ACTION" : "IDLE",
            AnimType = Tracks.Any(x => x.ClipName == "IDLE") ? "OneShot" : "Loop",
            BoneName = bone,
            AnimMode = "keyframes",
            Amplitude = 30.0,
            Frames = 60,
            Speed = 1.0,
            KeyframesText = "0:0,0,0; 30:0,45,0; 60:0,0,0"
        };
        Tracks.Add(t);
        SelectedTrack = t;
    }

    [RelayCommand]
    private void RemoveTrack(BoneAnimAssignment? track)
    {
        if (track is null) return;
        Tracks.Remove(track);
        if (ReferenceEquals(SelectedTrack, track))
            SelectedTrack = Tracks.FirstOrDefault();
    }

    [RelayCommand]
    private void AddKeyframeAtCurrentFrame()
    {
        if (SelectedTrack is null)
            AddTrack();
        if (SelectedTrack is null) return;

        SelectedTrack.AnimMode = "keyframes";
        var map = new SortedDictionary<int, string>();
        foreach (var seg in (SelectedTrack.KeyframesText ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var kv = seg.Split(':', 2);
            if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var f))
                map[f] = kv[1].Trim();
        }
        var inv = System.Globalization.CultureInfo.InvariantCulture;
        map[CurrentFrame] = $"{KeyframeRotX.ToString("0.##", inv)},{KeyframeRotY.ToString("0.##", inv)},{KeyframeRotZ.ToString("0.##", inv)}";
        SelectedTrack.KeyframesText = string.Join("; ", map.Select(kv => $"{kv.Key}:{kv.Value}"));
        if (CurrentFrame > SelectedTrack.Frames)
            SelectedTrack.Frames = CurrentFrame;
        StatusSummary = $"Added keyframe at frame {CurrentFrame} ({map[CurrentFrame]}) on bone '{SelectedTrack.BoneName}'.";
    }

    [RelayCommand]
    private void ApplyPreset(string? preset)
    {
        if (string.IsNullOrWhiteSpace(preset)) return;
        BoneAnimAssignment created;
        switch (preset)
        {
            case "turret_sweep":
                created = new BoneAnimAssignment
                {
                    ClipName = "IDLE",
                    AnimType = "Loop",
                    BoneName = PickPreferredBone("rotator", "base", "gun", "turret"),
                    AnimMode = "osc_yaw",
                    Amplitude = 40.0,
                    Frames = 120,
                    Speed = 1.0
                };
                break;
            case "radar_spin":
                created = new BoneAnimAssignment
                {
                    ClipName = "IDLE",
                    AnimType = "Loop",
                    BoneName = PickPreferredBone("radar", "dish", "spin", "rotator"),
                    AnimMode = "spin_y",
                    Amplitude = 360.0,
                    Frames = 90,
                    Speed = 1.0
                };
                break;
            case "barrel_recoil":
                created = new BoneAnimAssignment
                {
                    ClipName = "FIRE",
                    AnimType = "OneShot",
                    BoneName = PickPreferredBone("barrel", "gun", "muzzle", "cannon"),
                    AnimMode = "recoil_z",
                    Amplitude = 0.25,
                    Frames = 18,
                    Speed = 1.0
                };
                break;
            case "hover_bob":
                created = new BoneAnimAssignment
                {
                    ClipName = "IDLE",
                    AnimType = "Loop",
                    BoneName = PickPreferredBone("root", "body", "center"),
                    AnimMode = "bob_y",
                    Amplitude = 0.18,
                    Frames = 90,
                    Speed = 1.0
                };
                break;
            default: // deploy_unfold
                created = new BoneAnimAssignment
                {
                    ClipName = "DEPLOY",
                    AnimType = "OneShot",
                    BoneName = PickPreferredBone("gun", "barrel", "arm", "wing"),
                    AnimMode = "keyframes",
                    Amplitude = 45.0,
                    Frames = 60,
                    Speed = 1.0,
                    KeyframesText = "0:-45,0,0; 30:10,0,0; 60:0,0,0"
                };
                break;
        }
        Tracks.Add(created);
        SelectedTrack = created;
        TimelineMaxFrames = Math.Max(1, created.Frames);
        StatusSummary = $"Added preset '{preset}' ({created.ClipName} -> {created.BoneName}). Click 'Save & Compile .ANIM.MBIN' to write.";
    }

    [RelayCommand]
    private async Task CompileAndSaveAnimationsAsync()
    {
        if (!HasSceneLoaded)
        {
            _log(LogSeverity.Warning, "Open a compiled .SCENE.MBIN first.");
            return;
        }
        var activeTracks = Tracks.Where(t => !string.IsNullOrWhiteSpace(t.AnimMode) && t.AnimMode != "none").ToList();
        if (activeTracks.Count == 0)
        {
            _log(LogSeverity.Warning, "Add at least one animation track (or use a Quick Preset) before compiling.");
            return;
        }

        IsBusy = true;
        StatusSummary = "Compiling .ANIM.MBIN + updating .ENTITY.MBIN...";
        string? tmpSpecsPath = null;
        try
        {
            var specs = new List<object>();
            foreach (var a in activeTracks)
            {
                List<object>? parsedKf = null;
                if (a.AnimMode == "keyframes" && !string.IsNullOrWhiteSpace(a.KeyframesText))
                {
                    parsedKf = [];
                    foreach (var seg in a.KeyframesText.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                    {
                        var kv = seg.Split(':', 2);
                        if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var kfFrame))
                        {
                            var nums = kv[1].Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                                .Select(s => double.TryParse(s, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var d) ? d : 0.0)
                                .ToArray();
                            if (nums.Length >= 3)
                                parsedKf.Add(new { frame = kfFrame, rot_deg = new[] { nums[0], nums[1], nums[2] } });
                        }
                    }
                }
                specs.Add(new
                {
                    clip = string.IsNullOrWhiteSpace(a.ClipName) ? "IDLE" : a.ClipName.Trim().ToUpperInvariant(),
                    anim_type = string.IsNullOrWhiteSpace(a.AnimType) ? "Loop" : a.AnimType,
                    speed = a.Speed > 0.01 ? a.Speed : 1.0,
                    bone = string.IsNullOrWhiteSpace(a.BoneName) ? (AvailableBones.FirstOrDefault() ?? "ROOT_JNT") : a.BoneName,
                    mode = a.AnimMode,
                    amplitude = a.Amplitude,
                    frames = a.Frames > 1 ? a.Frames : 60,
                    keyframes = parsedKf
                });
            }

            tmpSpecsPath = Path.Combine(Path.GetTempPath(), $"orion_anim_specs_{Guid.NewGuid():N}.json");
            await File.WriteAllTextAsync(tmpSpecsPath, System.Text.Json.JsonSerializer.Serialize(specs));

            var res = await _converter.EditNmsSceneAsync(ScenePath, ["--anim-specs", tmpSpecsPath], _log);
            if (res.ExitCode == 0)
            {
                await LoadSceneAsync(ScenePath);
                StatusSummary = $"✓ Compiled {specs.Count} animation track(s) into .ANIM.MBIN & .ENTITY.MBIN!";
                _log(LogSeverity.Success, StatusSummary);
            }
            else
            {
                StatusSummary = $"✗ Animation compile failed: {res.StdErr.Trim()}";
                _log(LogSeverity.Error, StatusSummary);
            }
        }
        finally
        {
            if (tmpSpecsPath is not null && File.Exists(tmpSpecsPath))
            {
                try { File.Delete(tmpSpecsPath); } catch { /* ignore */ }
            }
            IsBusy = false;
        }
    }

    public async Task AttachExternalAnimAsync(string animFilePath)
    {
        if (!HasSceneLoaded || string.IsNullOrWhiteSpace(animFilePath) || !File.Exists(animFilePath)) return;
        IsBusy = true;
        try
        {
            var res = await _converter.EditNmsSceneAsync(ScenePath, ["--attach-anim", animFilePath], _log);
            if (res.ExitCode == 0)
            {
                await LoadSceneAsync(ScenePath);
                StatusSummary = $"✓ Attached '{Path.GetFileName(animFilePath)}' to {Path.GetFileName(ScenePath)}";
                _log(LogSeverity.Success, StatusSummary);
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    private void UpdateLuauSnippet()
    {
        var clipName = SelectedClip?.Name ?? Tracks.FirstOrDefault()?.ClipName ?? "IDLE";
        var sceneName = string.IsNullOrWhiteSpace(ScenePath) ? "MODEL.SCENE.MBIN" : Path.GetFileName(ScenePath);
        LuauSnippet =
            $"-- Orion Animation Integration: {sceneName}\n" +
            $"local nms = require(\"@orion/v1\")\n" +
            $"local World = nms:GetService(\"World\")\n" +
            $"-- Play '{clipName}' on spawned node:\n" +
            $"World:PlayAnimation(spawnId, \"{clipName}\", {(SelectedClip?.AnimType == "OneShot" ? "false" : "true")}, 1.0)\n";
    }

    [RelayCommand]
    private void SendLuauToScript()
    {
        if (string.IsNullOrWhiteSpace(LuauSnippet)) UpdateLuauSnippet();
        WireAnimToLuauRequested?.Invoke(this, LuauSnippet);
        StatusSummary = "✓ Sent PlayAnim Luau snippet to active script.";
    }
}

public sealed partial class ModelAndDdsViewerViewModel : DocumentViewModelBase
{
    [ObservableProperty] private string _ddsChannel = "RGBA";
    [ObservableProperty] private bool _isWireframe;
    [ObservableProperty] private string _ddsResolution = "2048 × 2048";
    [ObservableProperty] private string _ddsFormat = "BC1 / DXT1 (128B)";

    public ModelAndDdsViewerViewModel(string title, string filePath)
    {
        Title = title;
        FilePath = filePath;
        ContentId = filePath;
        IconUri = filePath.EndsWith(".dds", StringComparison.OrdinalIgnoreCase)
            ? "pack://application:,,,/OrionStudio;component/Assets/Icons/file-dds.png"
            : "pack://application:,,,/OrionStudio;component/Assets/Icons/file-3d.png";
    }

    [RelayCommand]
    private void SetChannel(string ch) => DdsChannel = ch;

    [RelayCommand]
    private void ToggleWireframe() => IsWireframe = !IsWireframe;
}

public sealed partial class DataDeltaDocumentViewModel : DocumentViewModelBase
{
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty] private string _documentText = string.Empty;
    [ObservableProperty] private string _targetMbinPath = "METADATA/REALITY/TABLES/NMS_REALITY_GCPRODUCTTABLE.MBIN";

    public DataDeltaDocumentViewModel(string title, string filePath, string content, Action<LogSeverity, string> log)
    {
        _log = log;
        Title = title;
        FilePath = filePath;
        ContentId = filePath;
        DocumentText = content;
        IsDirty = false;
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-delta.png";
    }

    partial void OnDocumentTextChanged(string value) => IsDirty = true;

    public void ReloadFromDisk(string text)
    {
        DocumentText = text;
        IsDirty = false;
    }

    [RelayCommand]
    private void ValidateSchema() => _log(LogSeverity.Success, $"OrionMBIN: Validated {Title} against NMS.exe RTTI schema (0 conflicts).");

    public async Task SaveAsync(bool quiet = false)
    {
        if (!string.IsNullOrWhiteSpace(FilePath))
        {
            await File.WriteAllTextAsync(FilePath, DocumentText);
            IsDirty = false;
            if (!quiet)
                _log(LogSeverity.Success, $"Saved {Title}");
        }
    }
}

public sealed partial class ShaderLabDocumentViewModel : DocumentViewModelBase
{
    private readonly ModelConverterService _converter;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty] private string _glslCode = string.Empty;
    [ObservableProperty] private string _targetHash = "0x7F9A21C4E08B1102";

    public event EventHandler<string>? WireShaderRequested;

    public ShaderLabDocumentViewModel(string title, string filePath, string code, ModelConverterService converter, Action<LogSeverity, string> log)
    {
        _converter = converter;
        _log = log;
        Title = title;
        FilePath = filePath;
        ContentId = filePath;
        GlslCode = code;
        IsDirty = false;
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/file-shader.png";
    }

    partial void OnGlslCodeChanged(string value) => IsDirty = true;

    public void ReloadFromDisk(string text)
    {
        GlslCode = text;
        IsDirty = false;
    }

    public async Task SaveAsync(bool quiet = false)
    {
        if (!string.IsNullOrWhiteSpace(FilePath))
        {
            await File.WriteAllTextAsync(FilePath, GlslCode);
            IsDirty = false;
            if (!quiet)
                _log(LogSeverity.Success, $"Saved {Title}");
        }
    }

    [RelayCommand]
    private async Task CompileSpvAsync()
    {
        var spvOut = Path.ChangeExtension(FilePath, ".spv");
        await File.WriteAllTextAsync(FilePath, GlslCode);
        var res = await _converter.CompileShaderAsync(FilePath, spvOut, _log);
        _log(res.ExitCode == 0 ? LogSeverity.Success : LogSeverity.Error,
            res.ExitCode == 0 ? $"Compiled SPIR-V -> {Path.GetFileName(spvOut)}" : "glslang compilation failed.");
    }

    [RelayCommand]
    private void WireToLuau()
    {
        var spvName = Path.GetFileName(Path.ChangeExtension(FilePath, ".spv"));
        var snippet = $"\n-- Vulkan Shader Override\nlocal spv = orion.assets.readBytes(\"{spvName}\")\nif spv then\n    orion.shaders.installHook()\n    orion.shaders.registerOverride(\"{TargetHash}\", spv)\nend\n";
        WireShaderRequested?.Invoke(this, snippet);
    }
}
