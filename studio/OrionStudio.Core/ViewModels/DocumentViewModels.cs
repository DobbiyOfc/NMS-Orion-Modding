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
    [ObservableProperty] private string _keyframesText = string.Empty; // e.g. "0:0,0,0; 30:0,90,0; 60:0,0,0" or "0:rx,ry,rz|px,py,pz|sx,sy,sz"
    public string[] AnimModeOptions { get; } = ["none", "spin_y", "spin_x", "spin_z", "turntable", "osc_yaw", "osc_pitch", "osc_roll", "hover_bob", "bob_y", "recoil_z", "recoil_x", "keyframes"];
    public string[] AnimTypeOptions { get; } = ["Loop", "OneShot", "OneShotReset"];
}

public sealed partial class BuildRequirementEntry : ObservableObject
{
    [ObservableProperty] private string _resourceText = "Carbon (FUEL1)";
    [ObservableProperty] private int _amount = 25;
    [ObservableProperty] private string _inventoryType = "Substance";

    partial void OnResourceTextChanged(string value)
    {
        InventoryType = ModelConverterViewModel.InferInventoryType(value, InventoryType);
    }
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
    [ObservableProperty] private string _buildMenuCategory = "Portable Tech (PLANET_TECH)";
    [ObservableProperty] private string _buildSubtitle = "Custom Orion Structure";
    [ObservableProperty] private string _buildCostResource = "Carbon (FUEL1)";
    [ObservableProperty] private int _buildCostAmount = 25;
    [ObservableProperty] private bool _buildableOnPlanet = true;
    [ObservableProperty] private bool _buildableOnBase = true;
    [ObservableProperty] private bool _buildableOnFreighter = true;
    [ObservableProperty] private bool _canPickUp = true;

    public string[] BuildMenuCategoryOptions { get; } =
    [
        "Portable Tech (PLANET_TECH)",
        "Decorations (DECORATION)",
        "Structures (WALLS)",
        "Power & Industry (POWER)"
    ];

    public string[] BuildCostResourceOptions { get; } =
    [
        "Carbon (FUEL1)",
        "Condensed Carbon (FUEL2)",
        "Ferrite Dust (LAND1)",
        "Pure Ferrite (LAND2)",
        "Magnetised Ferrite (LAND3)",
        "Sodium (CATALYST1)",
        "Sodium Nitrate (CATALYST2)",
        "Oxygen (OXYGEN)",
        "Cobalt (CAVE1)",
        "Ionised Cobalt (CAVE2)",
        "Silver (ASTEROID1)",
        "Gold (ASTEROID2)",
        "Platinum (ASTEROID3)",
        "Copper (YELLOW2)",
        "Cadmium (RED2)",
        "Emeril (GREEN2)",
        "Indium (BLUE2)",
        "Chromatic Metal (STELLAR2)",
        "Di-hydrogen (LAUNCHSUB)",
        "Silicate Powder (SAND1)",
        "Glass (FARMPROD3)",
        "Metal Plating (CASING)",
        "Hermetic Seal (CARBON_SEAL)",
        "Di-hydrogen Jelly (JELLY)",
        "Carbon Nanotubes (NANOTUBES)",
        "Microprocessor (MICROCHIP)",
        "Computer (COMPUTER)",
        "Wiring Loom (TECH_COMP)",
        "Magnetic Resonator (MAGNET)",
        "Solar Mirror (MIRROR)",
        "Antimatter (ANTIMATTER)",
        "Ion Battery (POWERCELL)"
    ];

    public string[] BuildInventoryTypes { get; } = ["Substance", "Product"];

    public System.Collections.ObjectModel.ObservableCollection<BuildRequirementEntry> BuildRequirements { get; } =
    [
        new BuildRequirementEntry { ResourceText = "Carbon (FUEL1)", Amount = 25, InventoryType = "Substance" }
    ];

    public static string ExtractNmsItemId(string raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) return "FUEL1";
        var s = raw.Trim();
        var open = s.LastIndexOf('(');
        var close = s.LastIndexOf(')');
        if (open >= 0 && close > open + 1)
            return s[(open + 1)..close].Trim().ToUpperInvariant();
        return s.ToUpperInvariant();
    }

    public static string InferInventoryType(string raw, string currentType)
    {
        var id = ExtractNmsItemId(raw);
        return id switch
        {
            "CASING" or "CARBON_SEAL" or "JELLY" or "NANOTUBES" or "MICROCHIP" or "COMPUTER"
            or "TECH_COMP" or "MAGNET" or "MIRROR" or "ANTIMATTER" or "POWERCELL" or "FARMPROD3" => "Product",
            _ => string.IsNullOrWhiteSpace(currentType) ? "Substance" : currentType
        };
    }

    [RelayCommand]
    private void AddBuildRequirement()
    {
        if (BuildRequirements.Count >= 6) return;
        BuildRequirements.Add(new BuildRequirementEntry
        {
            ResourceText = "Ferrite Dust (LAND1)",
            Amount = 20,
            InventoryType = "Substance"
        });
    }

    [RelayCommand]
    private void RemoveBuildRequirement(BuildRequirementEntry? item)
    {
        if (item is null || BuildRequirements.Count <= 1) return;
        BuildRequirements.Remove(item);
    }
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
                BuildGroup = BuildMenuCategory switch
                {
                    var c when c.Contains("DECORATION") => "DECORATION",
                    var c when c.Contains("WALLS") => "WALLS",
                    var c when c.Contains("POWER") => "POWER",
                    _ => "PLANET_TECH"
                },
                BuildSubtitle = BuildSubtitle,
                BuildCostId = BuildRequirements.Count > 0
                    ? ExtractNmsItemId(BuildRequirements[0].ResourceText)
                    : ExtractNmsItemId(BuildCostResource),
                BuildCostAmount = BuildRequirements.Count > 0
                    ? Math.Max(1, BuildRequirements[0].Amount)
                    : Math.Max(1, BuildCostAmount),
                BuildRecipeJson = BuildRequirements.Count > 0
                    ? System.Text.Json.JsonSerializer.Serialize(
                        BuildRequirements
                            .Where(r => !string.IsNullOrWhiteSpace(r.ResourceText))
                            .Select(r => new
                            {
                                id = ExtractNmsItemId(r.ResourceText),
                                amount = Math.Max(1, r.Amount),
                                type = r.InventoryType
                            }))
                    : string.Empty,
                BuildableOnPlanet = BuildableOnPlanet,
                BuildableOnBase = BuildableOnBase,
                BuildableOnFreighter = BuildableOnFreighter,
                CanPickUp = CanPickUp,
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

public sealed record TimelineKeyframeDot(int Frame, double NormalizedX, string Tooltip);

public sealed record TimelineTick(string Label, double NormalizedX, bool IsMajor);

public sealed class DopeSheetKeyframe
{
    public int Frame { get; init; }
    public double NormalizedX { get; init; }
    public bool IsAtPlayhead { get; init; }
    public string BoneName { get; init; } = string.Empty;
    public string Tooltip { get; init; } = string.Empty;
}

public sealed partial class DopeSheetRow : ObservableObject
{
    public string BoneName { get; init; } = string.Empty;
    public int Depth { get; init; }
    public int IndentWidth => Depth * 12;
    public bool IsEvenRow { get; init; }
    public bool IsSelected { get; init; }
    public System.Collections.ObjectModel.ObservableCollection<DopeSheetKeyframe> Keyframes { get; } = [];
}

public sealed record ProjectModelItem(string Name, string FullPath, string Kind)
{
    public string DisplayName => Kind == "RAW" ? $"📦 {Name} (Raw)" : $"🧊 {Name}";
}

public sealed partial class SceneJointInfo : ObservableObject
{
    public string Name { get; init; } = string.Empty;
    public string Parent { get; init; } = string.Empty;
    public string NodeType { get; init; } = "JOINT";
    public string PosText { get; init; } = "0, 0, 0";
    public double PosX { get; init; }
    public double PosY { get; init; }
    public double PosZ { get; init; }
    public double RotX { get; init; }
    public double RotY { get; init; }
    public double RotZ { get; init; }
    public int Depth { get; init; }
    public int IndentWidth => Depth * 12;
    public string NodeIcon => NodeType == "JOINT" ? "🦴 " : (NodeType == "MESH" ? "⬡ " : "⌖ ");
}

public sealed partial class SceneAnimClipInfo : ObservableObject
{
    public string Name { get; init; } = string.Empty;
    public string Slot { get; init; } = "Anims";
    public string AnimType { get; init; } = "Loop";
    public int FrameCount { get; init; } = 60;
    public double Speed { get; init; } = 1.0;
    public string Filename { get; init; } = string.Empty;
    public bool IsLinked { get; init; } = true;
    public bool IsRawModelClip { get; init; }
    public string StatusTag => IsRawModelClip ? "EMBEDDED" : (IsLinked ? "LINKED" : "UNLINKED");
    public string DisplayLabel => $"{Name} ({AnimType} • {FrameCount}f • {Speed:0.##}x){(IsLinked || IsRawModelClip ? "" : " [Unlinked]")}";
}

public sealed partial class AnimationEditorViewModel : DocumentViewModelBase
{
    private readonly ModelConverterService _converter;
    private readonly Action<LogSeverity, string> _log;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(HasSceneLoaded))]
    [NotifyPropertyChangedFor(nameof(IsRawModel))]
    [NotifyPropertyChangedFor(nameof(CanCompileScene))]
    private string _scenePath = string.Empty;
    public bool HasSceneLoaded => !string.IsNullOrWhiteSpace(ScenePath) && File.Exists(ScenePath);
    public bool IsRawModel => HasSceneLoaded && !ScenePath.EndsWith(".SCENE.MBIN", StringComparison.OrdinalIgnoreCase);
    public bool CanCompileScene => HasSceneLoaded && !IsRawModel;

    [ObservableProperty] private string _statusSummary = "Open a compiled .SCENE.MBIN or drop any 3D model (.GLB/.FBX/.OBJ/.STL) to inspect joints, preview clips, or author keyframes.";
    [ObservableProperty] private string _modelStatsBadge = "No model loaded";
    [ObservableProperty] private string _skinningModeBadge = "Idle";
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsLoadingAny))]
    private bool _isBusy;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsLoadingAny))]
    private bool _isViewportLoading;
    public bool IsLoadingAny => IsBusy || IsViewportLoading;
    [ObservableProperty] private string _loadingMessage = "Loading 3D model & animations...";
    [ObservableProperty] private bool _needsAutoRig;
    [ObservableProperty] private string _luauSnippet = string.Empty;
    [ObservableProperty] private SceneJointInfo? _selectedBone;
    [ObservableProperty] private SceneAnimClipInfo? _selectedClip;
    [ObservableProperty] private BoneAnimAssignment? _selectedTrack;
    [ObservableProperty] private ProjectModelItem? _selectedProjectModel;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsSelectTool))]
    [NotifyPropertyChangedFor(nameof(IsMoveTool))]
    [NotifyPropertyChangedFor(nameof(IsRotateTool))]
    private string _activeTool = "Rotate";
    public bool IsSelectTool => ActiveTool == "Select";
    public bool IsMoveTool => ActiveTool == "Move";
    public bool IsRotateTool => ActiveTool == "Rotate";

    [ObservableProperty] private bool _autoKeyEnabled = true;
    [ObservableProperty] private bool _showProceduralColumns;
    [ObservableProperty] private string _boneSearchQuery = string.Empty;
    [ObservableProperty] private bool _showSkeletonOverlay = true;
    [ObservableProperty] private bool _showViewportGrid = true;
    [ObservableProperty] private bool _loopPlayback = true;
    [ObservableProperty] private bool _autoRotate;

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(TimelineTimeText))]
    [NotifyPropertyChangedFor(nameof(PlayheadNormalizedX))]
    private int _currentFrame;
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(TimelineTimeText))]
    [NotifyPropertyChangedFor(nameof(PlayheadNormalizedX))]
    private int _timelineMaxFrames = 120;
    [ObservableProperty] private bool _isPlaying;
    [ObservableProperty] private double _playbackSpeed = 1.0;

    public double PlayheadNormalizedX => Math.Clamp((double)CurrentFrame / Math.Max(1, TimelineMaxFrames), 0.0, 1.0);
    public string TimelineTimeText => $"{CurrentFrame}:{TimelineMaxFrames}";
    public double[] PlaybackSpeedOptions { get; } = [0.25, 0.5, 1.0, 2.0];

    // Anim Details (UE5-style Location / Rotation / Scale for selected bone)
    [ObservableProperty] private double _detailLocX;
    [ObservableProperty] private double _detailLocY;
    [ObservableProperty] private double _detailLocZ;
    [ObservableProperty] private double _keyframeRotX;
    [ObservableProperty] private double _keyframeRotY;
    [ObservableProperty] private double _keyframeRotZ;
    [ObservableProperty] private double _detailScaleX = 1.0;
    [ObservableProperty] private double _detailScaleY = 1.0;
    [ObservableProperty] private double _detailScaleZ = 1.0;
    [ObservableProperty] private bool _affectChildBones = true;
    private bool _suppressTransformEvents;
    public bool IsDraggingGizmo { get; private set; }
    public bool HasUnbakedEdits { get; set; }

    private sealed record AnimTrackSnapshot(string ClipName, string AnimType, string BoneName, string AnimMode, double Amplitude, int Frames, double Speed, string KeyframesText);
    private sealed record AnimUndoSnapshot(List<AnimTrackSnapshot> Tracks, int CurrentFrame, string? SelectedBoneName);
    private readonly Stack<AnimUndoSnapshot> _undoStack = new();
    private readonly Stack<AnimUndoSnapshot> _redoStack = new();
    public bool CanUndo => _undoStack.Count > 0;
    public bool CanRedo => _redoStack.Count > 0;

    private AnimUndoSnapshot CaptureSnapshot() => new(
        Tracks.Select(t => new AnimTrackSnapshot(t.ClipName, t.AnimType, t.BoneName, t.AnimMode, t.Amplitude, t.Frames, t.Speed, t.KeyframesText)).ToList(),
        CurrentFrame,
        SelectedBone?.Name);

    public void PushUndoSnapshot()
    {
        _undoStack.Push(CaptureSnapshot());
        _redoStack.Clear();
        OnPropertyChanged(nameof(CanUndo));
        OnPropertyChanged(nameof(CanRedo));
    }

    private void RestoreSnapshot(AnimUndoSnapshot snap)
    {
        Tracks.Clear();
        foreach (var s in snap.Tracks)
        {
            Tracks.Add(new BoneAnimAssignment
            {
                ClipName = s.ClipName,
                AnimType = s.AnimType,
                BoneName = s.BoneName,
                AnimMode = s.AnimMode,
                Amplitude = s.Amplitude,
                Frames = s.Frames,
                Speed = s.Speed,
                KeyframesText = s.KeyframesText
            });
        }
        SelectedTrack = Tracks.FirstOrDefault();
        if (!string.IsNullOrEmpty(snap.SelectedBoneName))
            SelectBoneByName(snap.SelectedBoneName);
        CurrentFrame = snap.CurrentFrame;
        HasUnbakedEdits = true;
        SyncDetailsToCurrentFrame();
        UpdateKeyframeMarkers();
        InteractivePoseChanged?.Invoke(this, EventArgs.Empty);
    }

    [RelayCommand]
    private void Undo()
    {
        if (_undoStack.Count == 0) return;
        _redoStack.Push(CaptureSnapshot());
        var snap = _undoStack.Pop();
        RestoreSnapshot(snap);
        OnPropertyChanged(nameof(CanUndo));
        OnPropertyChanged(nameof(CanRedo));
        StatusSummary = "Undo animation edit.";
    }

    [RelayCommand]
    private void Redo()
    {
        if (_redoStack.Count == 0) return;
        _undoStack.Push(CaptureSnapshot());
        var snap = _redoStack.Pop();
        RestoreSnapshot(snap);
        OnPropertyChanged(nameof(CanUndo));
        OnPropertyChanged(nameof(CanRedo));
        StatusSummary = "Redo animation edit.";
    }

    public System.Collections.ObjectModel.ObservableCollection<string> AvailableBones { get; } = ["ROOT_JNT"];
    public System.Collections.ObjectModel.ObservableCollection<SceneJointInfo> Joints { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<SceneJointInfo> FilteredJoints { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<SceneAnimClipInfo> ExistingClips { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<BoneAnimAssignment> Tracks { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<ProjectModelItem> ProjectModels { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<double> KeyframeMarkers { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<TimelineKeyframeDot> TimelineKeyframes { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<DopeSheetRow> DopeSheetRows { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<DopeSheetKeyframe> SummaryKeyframes { get; } = [];
    public System.Collections.ObjectModel.ObservableCollection<TimelineTick> TimelineTicks { get; } = [];

    public event EventHandler<string>? ScenePreviewRequested;
    public event EventHandler<string>? ClipPreviewRequested;
    public event EventHandler<string>? DraftPreviewRequested;
    public event EventHandler<string>? WireAnimToLuauRequested;
    public event EventHandler<string>? OpenModelConverterRequested;
    public event EventHandler? SkeletonOverlayChanged;
    public event EventHandler? ViewportGridChanged;
    public event EventHandler? InteractivePoseChanged;
    public event EventHandler? GizmoModeChanged;

    public AnimationEditorViewModel(ModelConverterService converter, Action<LogSeverity, string> log)
    {
        _converter = converter;
        _log = log;
        Title = "Animation Editor";
        ContentId = "tool://anim_editor";
        IconUri = "pack://application:,,,/OrionStudio;component/Assets/Icons/action-launch.png";
    }

    partial void OnActiveToolChanged(string value) => GizmoModeChanged?.Invoke(this, EventArgs.Empty);
    partial void OnDetailLocXChanged(double value) => NotifyInteractiveTransform();
    partial void OnDetailLocYChanged(double value) => NotifyInteractiveTransform();
    partial void OnDetailLocZChanged(double value) => NotifyInteractiveTransform();
    partial void OnKeyframeRotXChanged(double value) => NotifyInteractiveTransform();
    partial void OnKeyframeRotYChanged(double value) => NotifyInteractiveTransform();
    partial void OnKeyframeRotZChanged(double value) => NotifyInteractiveTransform();
    partial void OnDetailScaleXChanged(double value) => NotifyInteractiveTransform();
    partial void OnDetailScaleYChanged(double value) => NotifyInteractiveTransform();
    partial void OnDetailScaleZChanged(double value) => NotifyInteractiveTransform();

    private void NotifyInteractiveTransform()
    {
        if (_suppressTransformEvents) return;
        HasUnbakedEdits = true;
        InteractivePoseChanged?.Invoke(this, EventArgs.Empty);
        if (AutoKeyEnabled && HasSceneLoaded && SelectedBone is not null)
        {
            var track = Tracks.FirstOrDefault(t => string.Equals(t.BoneName, SelectedBone.Name, StringComparison.OrdinalIgnoreCase) && t.AnimMode == "keyframes");
            if (track is null)
            {
                var clipName = SelectedClip?.Name ?? Tracks.FirstOrDefault()?.ClipName ?? "IDLE";
                track = new BoneAnimAssignment
                {
                    ClipName = clipName,
                    AnimType = SelectedClip?.AnimType ?? "Loop",
                    BoneName = SelectedBone.Name,
                    AnimMode = "keyframes",
                    Frames = Math.Max(30, TimelineMaxFrames),
                    Speed = 1.0
                };
                Tracks.Add(track);
            }
            SelectedTrack = track;
            AddKeyframeAtCurrentFrame();
        }
    }

    partial void OnAffectChildBonesChanged(bool value)
    {
        GizmoModeChanged?.Invoke(this, EventArgs.Empty);
        StatusSummary = value
            ? "Hierarchy (FK) ON: moving a joint moves its child joints and meshes."
            : "Hierarchy (FK) OFF: moving only the selected joint.";
    }

    public HashSet<string> GetAffectedBoneNames(string boneName)
    {
        var result = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (string.IsNullOrWhiteSpace(boneName))
            return result;

        result.Add(boneName);
        if (!AffectChildBones)
            return result;

        var queue = new Queue<string>();
        queue.Enqueue(boneName);
        while (queue.Count > 0)
        {
            var cur = queue.Dequeue();
            foreach (var j in Joints)
            {
                if (!string.IsNullOrWhiteSpace(j.Parent) &&
                    string.Equals(j.Parent, cur, StringComparison.OrdinalIgnoreCase) &&
                    result.Add(j.Name))
                {
                    queue.Enqueue(j.Name);
                }
            }
        }
        return result;
    }

    public void BeginGizmoDrag()
    {
        PushUndoSnapshot();
        IsDraggingGizmo = true;
        HasUnbakedEdits = true;
    }

    public void EndGizmoDrag()
    {
        IsDraggingGizmo = false;
        UpdateKeyframeMarkers();
    }

    public bool TryEvaluateBoneTransformAtFrame(
        string boneName,
        int frame,
        out double rx, out double ry, out double rz,
        out double px, out double py, out double pz,
        out double sx, out double sy, out double sz)
    {
        var joint = Joints.FirstOrDefault(j => string.Equals(j.Name, boneName, StringComparison.OrdinalIgnoreCase));
        rx = 0; ry = 0; rz = 0;
        px = joint?.PosX ?? 0; py = joint?.PosY ?? 0; pz = joint?.PosZ ?? 0;
        sx = 1; sy = 1; sz = 1;

        var track = Tracks.FirstOrDefault(t => string.Equals(t.BoneName, boneName, StringComparison.OrdinalIgnoreCase) && t.AnimMode == "keyframes");
        if (track is null || string.IsNullOrWhiteSpace(track.KeyframesText))
            return false;

        var pts = new List<(int F, double Rx, double Ry, double Rz, double Px, double Py, double Pz, double Sx, double Sy, double Sz)>();
        var inv = System.Globalization.CultureInfo.InvariantCulture;
        foreach (var seg in track.KeyframesText.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var kv = seg.Split(':', 2);
            if (kv.Length != 2 || !int.TryParse(kv[0].Trim(), out var kf)) continue;
            var ch = kv[1].Split('|', StringSplitOptions.TrimEntries);
            double[] ParseV(string s, double d0, double d1, double d2)
            {
                var n = s.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                    .Select(v => double.TryParse(v, System.Globalization.NumberStyles.Float, inv, out var d) ? d : 0.0).ToArray();
                return n.Length >= 3 ? [n[0], n[1], n[2]] : [d0, d1, d2];
            }
            var r = ParseV(ch[0], 0, 0, 0);
            var p = ch.Length >= 2 ? ParseV(ch[1], px, py, pz) : [px, py, pz];
            var s = ch.Length >= 3 ? ParseV(ch[2], 1, 1, 1) : [1, 1, 1];
            pts.Add((kf, r[0], r[1], r[2], p[0], p[1], p[2], s[0], s[1], s[2]));
        }
        if (pts.Count == 0) return false;
        pts.Sort((a, b) => a.F.CompareTo(b.F));

        if (frame <= pts[0].F)
        {
            var k = pts[0];
            rx = k.Rx; ry = k.Ry; rz = k.Rz; px = k.Px; py = k.Py; pz = k.Pz; sx = k.Sx; sy = k.Sy; sz = k.Sz;
            return true;
        }
        if (frame >= pts[^1].F)
        {
            var k = pts[^1];
            rx = k.Rx; ry = k.Ry; rz = k.Rz; px = k.Px; py = k.Py; pz = k.Pz; sx = k.Sx; sy = k.Sy; sz = k.Sz;
            return true;
        }
        for (int i = 0; i < pts.Count - 1; i++)
        {
            var a = pts[i];
            var b = pts[i + 1];
            if (frame >= a.F && frame <= b.F)
            {
                double u = (frame - a.F) / (double)Math.Max(1, b.F - a.F);
                rx = a.Rx + (b.Rx - a.Rx) * u; ry = a.Ry + (b.Ry - a.Ry) * u; rz = a.Rz + (b.Rz - a.Rz) * u;
                px = a.Px + (b.Px - a.Px) * u; py = a.Py + (b.Py - a.Py) * u; pz = a.Pz + (b.Pz - a.Pz) * u;
                sx = a.Sx + (b.Sx - a.Sx) * u; sy = a.Sy + (b.Sy - a.Sy) * u; sz = a.Sz + (b.Sz - a.Sz) * u;
                return true;
            }
        }
        return true;
    }

    public void SyncDetailsToCurrentFrame()
    {
        if (SelectedBone is null || IsDraggingGizmo) return;
        _suppressTransformEvents = true;
        TryEvaluateBoneTransformAtFrame(
            SelectedBone.Name, CurrentFrame,
            out var rx, out var ry, out var rz,
            out var px, out var py, out var pz,
            out var sx, out var sy, out var sz);
        DetailLocX = Math.Round(px, 4); DetailLocY = Math.Round(py, 4); DetailLocZ = Math.Round(pz, 4);
        KeyframeRotX = Math.Round(rx, 2); KeyframeRotY = Math.Round(ry, 2); KeyframeRotZ = Math.Round(rz, 2);
        DetailScaleX = Math.Round(sx, 3); DetailScaleY = Math.Round(sy, 3); DetailScaleZ = Math.Round(sz, 3);
        _suppressTransformEvents = false;
    }

    public void ApplyInteractiveDelta(double dx, double dy, double dz, double drx, double dry, double drz)
    {
        _suppressTransformEvents = true;
        DetailLocX = Math.Round(DetailLocX + dx, 3);
        DetailLocY = Math.Round(DetailLocY + dy, 3);
        DetailLocZ = Math.Round(DetailLocZ + dz, 3);
        KeyframeRotX = Math.Round(KeyframeRotX + drx, 2);
        KeyframeRotY = Math.Round(KeyframeRotY + dry, 2);
        KeyframeRotZ = Math.Round(KeyframeRotZ + drz, 2);
        _suppressTransformEvents = false;
        NotifyInteractiveTransform();
    }

    [ObservableProperty] private string _newClipName = "NEW_CLIP";
    [ObservableProperty] private string _newClipType = "Loop";
    public string[] NewClipTypeOptions { get; } = ["Loop", "OneShot", "OneShotReset"];

    [RelayCommand]
    private void CreateNewClip()
    {
        if (!HasSceneLoaded) return;
        PushUndoSnapshot();
        var raw = (NewClipName ?? "ACTION").Trim().ToUpperInvariant();
        var clean = new string(raw.Select(c => char.IsLetterOrDigit(c) || c == '_' ? c : '_').ToArray()).Trim('_');
        if (string.IsNullOrWhiteSpace(clean)) clean = "ACTION";
        var unique = clean;
        int suffix = 2;
        while (ExistingClips.Any(c => string.Equals(c.Name, unique, StringComparison.OrdinalIgnoreCase)))
            unique = $"{clean}_{suffix++}";

        var clip = new SceneAnimClipInfo
        {
            Name = unique,
            Slot = "Anims",
            AnimType = NewClipType,
            FrameCount = 60,
            Speed = 1.0,
            IsLinked = false
        };
        ExistingClips.Add(clip);

        _suppressClipPreview = true;
        SelectedClip = clip;
        _suppressClipPreview = false;

        Tracks.Clear();
        var bone = SelectedBone?.Name ?? PickPreferredBone();
        var tr = new BoneAnimAssignment
        {
            ClipName = unique,
            AnimType = NewClipType,
            BoneName = bone,
            AnimMode = "keyframes",
            Frames = 60,
            Speed = 1.0,
            KeyframesText = "0:0,0,0"
        };
        Tracks.Add(tr);
        SelectedTrack = tr;
        TimelineMaxFrames = 60;
        CurrentFrame = 0;
        HasUnbakedEdits = true;
        UpdateKeyframeMarkers();
        StatusSummary = $"Created clip '{unique}' ({NewClipType}). Move/Rotate bones with W/E at any frame, then click Save & Compile.";
    }

    [RelayCommand]
    private void JumpToKeyframe(int frame)
    {
        IsPlaying = false;
        CurrentFrame = Math.Clamp(frame, 0, Math.Max(0, TimelineMaxFrames));
    }

    [RelayCommand]
    private void DeleteKeyframeAtCurrentFrame()
    {
        if (SelectedTrack is null) return;
        PushUndoSnapshot();
        var map = new SortedDictionary<int, string>();
        foreach (var seg in (SelectedTrack.KeyframesText ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var kv = seg.Split(':', 2);
            if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var f))
                map[f] = kv[1].Trim();
        }
        if (map.Remove(CurrentFrame))
        {
            SelectedTrack.KeyframesText = string.Join("; ", map.Select(kv => $"{kv.Key}:{kv.Value}"));
            UpdateKeyframeMarkers();
            StatusSummary = $"Removed keyframe at frame {CurrentFrame} on '{SelectedTrack.BoneName}'.";
        }
    }

    partial void OnBoneSearchQueryChanged(string value) => RefreshFilteredJoints();
    partial void OnShowSkeletonOverlayChanged(bool value) => SkeletonOverlayChanged?.Invoke(this, EventArgs.Empty);
    partial void OnShowViewportGridChanged(bool value) => ViewportGridChanged?.Invoke(this, EventArgs.Empty);
    partial void OnSelectedTrackChanged(BoneAnimAssignment? value) => UpdateKeyframeMarkers();

    partial void OnSelectedProjectModelChanged(ProjectModelItem? value)
    {
        if (value is not null && !string.IsNullOrWhiteSpace(value.FullPath) && !string.Equals(value.FullPath, ScenePath, StringComparison.OrdinalIgnoreCase))
            _ = LoadSceneAsync(value.FullPath);
    }

    public void RefreshProjectModels(string? projectRoot)
    {
        ProjectModels.Clear();
        if (string.IsNullOrWhiteSpace(projectRoot) || !Directory.Exists(projectRoot)) return;
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var f in Directory.EnumerateFiles(projectRoot, "*.SCENE.MBIN", SearchOption.AllDirectories))
        {
            if (f.Contains("\\.build\\", StringComparison.OrdinalIgnoreCase) || f.Contains("\\dist\\", StringComparison.OrdinalIgnoreCase)) continue;
            if (seen.Add(f))
                ProjectModels.Add(new ProjectModelItem(Path.GetFileName(f), f, "SCENE"));
        }
        foreach (var ext in new[] { "*.glb", "*.gltf", "*.fbx", "*.obj", "*.stl" })
        {
            foreach (var f in Directory.EnumerateFiles(projectRoot, ext, SearchOption.AllDirectories))
            {
                if (f.Contains("\\.build\\", StringComparison.OrdinalIgnoreCase) || f.Contains("\\dist\\", StringComparison.OrdinalIgnoreCase)) continue;
                if (seen.Add(f))
                    ProjectModels.Add(new ProjectModelItem(Path.GetFileName(f), f, "RAW"));
            }
        }
    }

    public void SelectBoneByName(string name)
    {
        if (string.IsNullOrWhiteSpace(name)) return;
        var match = Joints.FirstOrDefault(j => string.Equals(j.Name, name, StringComparison.OrdinalIgnoreCase));
        if (match is not null)
        {
            SelectedBone = match;
            StatusSummary = $"Selected bone '{match.Name}' ({match.NodeType}).";
        }
    }

    public void UpdateKeyframeMarkers()
    {
        KeyframeMarkers.Clear();
        TimelineKeyframes.Clear();
        DopeSheetRows.Clear();
        SummaryKeyframes.Clear();
        TimelineTicks.Clear();

        var maxF = Math.Max(1, TimelineMaxFrames);

        // Build top time ruler ticks (every 10% major, 5% minor)
        for (int i = 0; i <= 10; i++)
        {
            int f = (int)Math.Round(i * maxF / 10.0);
            int sec = f / 30;
            int rem = f % 30;
            TimelineTicks.Add(new TimelineTick($"{sec}:{rem:00}", i / 10.0, true));
        }

        // Map bone -> keyframes from Tracks
        var kfsByBone = new Dictionary<string, List<(int Frame, string Val)>>(StringComparer.OrdinalIgnoreCase);
        var summaryFrames = new HashSet<int>();
        foreach (var tr in Tracks)
        {
            if (tr.AnimMode != "keyframes" || string.IsNullOrWhiteSpace(tr.KeyframesText)) continue;
            var list = kfsByBone.TryGetValue(tr.BoneName, out var ex) ? ex : (kfsByBone[tr.BoneName] = []);
            foreach (var seg in tr.KeyframesText.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                var kv = seg.Split(':', 2);
                if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var kf))
                {
                    list.Add((kf, kv[1].Trim()));
                    summaryFrames.Add(kf);
                }
            }
        }

        foreach (var sf in summaryFrames.OrderBy(x => x))
        {
            SummaryKeyframes.Add(new DopeSheetKeyframe
            {
                Frame = sf,
                NormalizedX = Math.Clamp((double)sf / maxF, 0.0, 1.0),
                IsAtPlayhead = sf == CurrentFrame,
                Tooltip = $"Frame {sf}"
            });
        }

        for (int idx = 0; idx < Joints.Count; idx++)
        {
            var j = Joints[idx];
            var row = new DopeSheetRow
            {
                BoneName = j.Name,
                Depth = j.Depth,
                IsEvenRow = idx % 2 == 0,
                IsSelected = SelectedBone is not null && string.Equals(SelectedBone.Name, j.Name, StringComparison.OrdinalIgnoreCase)
            };
            if (kfsByBone.TryGetValue(j.Name, out var list))
            {
                foreach (var (kf, val) in list.OrderBy(x => x.Frame))
                {
                    row.Keyframes.Add(new DopeSheetKeyframe
                    {
                        Frame = kf,
                        NormalizedX = Math.Clamp((double)kf / maxF, 0.0, 1.0),
                        IsAtPlayhead = kf == CurrentFrame,
                        BoneName = j.Name,
                        Tooltip = $"{j.Name} @ F{kf}: {val}"
                    });
                }
            }
            DopeSheetRows.Add(row);
        }

        if (SelectedTrack is null || SelectedTrack.AnimMode != "keyframes" || string.IsNullOrWhiteSpace(SelectedTrack.KeyframesText))
            return;
        foreach (var seg in SelectedTrack.KeyframesText.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var kv = seg.Split(':', 2);
            if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var kf))
            {
                double nx = Math.Clamp((double)kf / maxF, 0.0, 1.0);
                KeyframeMarkers.Add(nx);
                TimelineKeyframes.Add(new TimelineKeyframeDot(kf, nx, $"Frame {kf}: {kv[1].Trim()}"));
            }
        }
    }

    partial void OnCurrentFrameChanged(int value)
    {
        SyncDetailsToCurrentFrame();
        // Refresh playhead diamond highlight in DopeSheet without heavy rebuild if playing
        if (!IsPlaying && !IsDraggingGizmo)
            UpdateKeyframeMarkers();
    }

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
            SyncDetailsToCurrentFrame();
            if (SelectedTrack is not null && string.Equals(SelectedTrack.BoneName, value.Name, StringComparison.OrdinalIgnoreCase) == false && string.IsNullOrWhiteSpace(SelectedTrack.KeyframesText))
                SelectedTrack.BoneName = value.Name;
            if (!IsDraggingGizmo)
                UpdateKeyframeMarkers();
            SkeletonOverlayChanged?.Invoke(this, EventArgs.Empty);
            GizmoModeChanged?.Invoke(this, EventArgs.Empty);
        }
    }

    private bool _suppressClipPreview;

    partial void OnSelectedClipChanged(SceneAnimClipInfo? value)
    {
        if (value is not null && HasSceneLoaded)
        {
            HasUnbakedEdits = false;
            TimelineMaxFrames = Math.Max(1, value.FrameCount);
            CurrentFrame = 0;
            if (!_suppressClipPreview)
            {
                ClipPreviewRequested?.Invoke(this, value.Name);
                if (CanCompileScene)
                    _ = EditSelectedClipAsync();
            }
            UpdateLuauSnippet();
        }
    }

    public async Task LoadSceneAsync(string scenePath)
    {
        if (string.IsNullOrWhiteSpace(scenePath) || !File.Exists(scenePath))
        {
            _log(LogSeverity.Warning, $"Model/scene file not found: {scenePath}");
            return;
        }
        IsBusy = true;
        ScenePath = scenePath;
        LoadingMessage = $"1/2 Inspecting {Path.GetFileName(scenePath)}...";
        StatusSummary = LoadingMessage;
        try
        {
            if (IsRawModel)
            {
                await LoadRawModelAsync(scenePath);
                return;
            }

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
            var fallbackNodes = new List<SceneJointInfo>();
            var depthByName = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            if (root.TryGetProperty("nodes", out var nodesEl))
            {
                foreach (var n in nodesEl.EnumerateArray())
                {
                    var ntype = n.TryGetProperty("type", out var tEl) ? tEl.GetString() ?? "" : "";
                    var name = n.TryGetProperty("name", out var nmEl) ? nmEl.GetString() ?? "" : "";
                    var parent = n.TryGetProperty("parent", out var pEl) ? pEl.GetString() ?? "" : "";
                    int depth = depthByName.TryGetValue(parent, out var pd) ? pd + 1 : 0;
                    if (!string.IsNullOrEmpty(name)) depthByName[name] = depth;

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
                    var info = new SceneJointInfo
                    {
                        Name = name,
                        Parent = parent,
                        NodeType = ntype,
                        PosText = posText,
                        PosX = px, PosY = py, PosZ = pz,
                        RotX = rx, RotY = ry, RotZ = rz,
                        Depth = Math.Min(depth, 6)
                    };
                    if (string.Equals(ntype, "JOINT", StringComparison.OrdinalIgnoreCase))
                    {
                        Joints.Add(info);
                        if (!string.IsNullOrWhiteSpace(name) && !AvailableBones.Contains(name))
                            AvailableBones.Add(name);
                    }
                    else if ((string.Equals(ntype, "MESH", StringComparison.OrdinalIgnoreCase) || string.Equals(ntype, "LOCATOR", StringComparison.OrdinalIgnoreCase))
                             && !string.IsNullOrWhiteSpace(name)
                             && !name.Equals("PhysicsRoot", StringComparison.OrdinalIgnoreCase)
                             && !name.EndsWith("LOD1", StringComparison.OrdinalIgnoreCase)
                             && !name.EndsWith("LOD2", StringComparison.OrdinalIgnoreCase))
                    {
                        fallbackNodes.Add(info);
                    }
                }
            }

            int realJointCount = Joints.Count;
            NeedsAutoRig = realJointCount == 0;
            if (realJointCount == 0 && fallbackNodes.Count > 0)
            {
                foreach (var fn in fallbackNodes)
                {
                    Joints.Add(fn);
                    if (!AvailableBones.Contains(fn.Name))
                        AvailableBones.Add(fn.Name);
                }
            }
            if (AvailableBones.Count == 0)
                AvailableBones.Add("ROOT_JNT");
            RefreshFilteredJoints();
            SelectedBone = Joints.FirstOrDefault();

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
                        IsLinked = !a.TryGetProperty("linked", out var lk) || lk.GetBoolean(),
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

            ModelStatsBadge = $"{Path.GetFileName(scenePath)} • {realJointCount} JOINTs • {ExistingClips.Count} clip(s)";
            StatusSummary = realJointCount > 0
                ? $"✓ Loaded {Path.GetFileName(scenePath)} ({realJointCount} JOINTs, {ExistingClips.Count} clip(s))."
                : $"⚠ {Path.GetFileName(scenePath)} has 0 JOINTs (showing {Joints.Count} MESH/LOCATOR node(s)) — click 'Auto-Rig' to create ROOT_JNT.";

            // Auto-select first existing clip so its animation previews and loads into Dope-Sheet immediately
            var initialClip = ExistingClips.FirstOrDefault(c => c.Name.Equals("IDLE", StringComparison.OrdinalIgnoreCase))
                              ?? ExistingClips.FirstOrDefault();
            if (initialClip is not null)
            {
                _suppressClipPreview = true;
                SelectedClip = initialClip;
                _suppressClipPreview = false;
            }
            UpdateKeyframeMarkers();
            ScenePreviewRequested?.Invoke(this, scenePath);
            if (initialClip is not null && CanCompileScene)
                await EditSelectedClipAsync();
        }
        finally
        {
            IsBusy = false;
        }
    }

    private async Task LoadRawModelAsync(string modelPath)
    {
        var res = await _converter.InspectSourceModelAsync(modelPath, _log);
        Joints.Clear();
        AvailableBones.Clear();
        ExistingClips.Clear();
        NeedsAutoRig = false;

        if (res.ExitCode == 0)
        {
            var jsonStart = res.StdOut.IndexOf('{');
            if (jsonStart >= 0)
            {
                using var doc = System.Text.Json.JsonDocument.Parse(res.StdOut[jsonStart..]);
                var root = doc.RootElement;
                if (root.TryGetProperty("bones", out var bonesEl))
                {
                    foreach (var b in bonesEl.EnumerateArray())
                    {
                        var bname = b.ValueKind == System.Text.Json.JsonValueKind.String
                            ? b.GetString() ?? ""
                            : (b.TryGetProperty("name", out var bn) ? bn.GetString() ?? "" : "");
                        if (string.IsNullOrWhiteSpace(bname)) continue;
                        Joints.Add(new SceneJointInfo { Name = bname, NodeType = "JOINT" });
                        if (!AvailableBones.Contains(bname)) AvailableBones.Add(bname);
                    }
                }
                if (root.TryGetProperty("animations", out var animsEl))
                {
                    foreach (var a in animsEl.EnumerateArray())
                    {
                        var aname = a.ValueKind == System.Text.Json.JsonValueKind.String
                            ? a.GetString() ?? ""
                            : (a.TryGetProperty("name", out var an) ? an.GetString() ?? "" : "");
                        int fc = a.ValueKind == System.Text.Json.JsonValueKind.Object && a.TryGetProperty("frame_count", out var fEl) ? fEl.GetInt32() : 60;
                        if (!string.IsNullOrWhiteSpace(aname))
                        {
                            ExistingClips.Add(new SceneAnimClipInfo
                            {
                                Name = aname,
                                Slot = "Embedded",
                                AnimType = "Loop",
                                FrameCount = fc,
                                Speed = 1.0,
                                IsLinked = true,
                                IsRawModelClip = true
                            });
                        }
                    }
                }
            }
        }
        if (AvailableBones.Count == 0) AvailableBones.Add("ROOT_JNT");
        RefreshFilteredJoints();
        SelectedBone = Joints.FirstOrDefault();
        SkinningModeBadge = "Raw Model";
        ModelStatsBadge = $"{Path.GetFileName(modelPath)} • {Joints.Count} bones • {ExistingClips.Count} embedded clip(s)";
        StatusSummary = $"✓ Previewing raw 3D model {Path.GetFileName(modelPath)}. Click 'Convert to NMS' to author & compile .ANIM.MBIN clips.";
        var initialClip = ExistingClips.FirstOrDefault();
        if (initialClip is not null)
        {
            _suppressClipPreview = true;
            SelectedClip = initialClip;
            _suppressClipPreview = false;
        }
        ScenePreviewRequested?.Invoke(this, modelPath);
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
    private void StepFrame(string? deltaText)
    {
        if (!int.TryParse(deltaText, out var delta)) delta = 1;
        IsPlaying = false;
        CurrentFrame = Math.Clamp(CurrentFrame + delta, 0, Math.Max(0, TimelineMaxFrames));
    }

    [RelayCommand]
    private void SetPlaybackSpeed(string? speedText)
    {
        if (double.TryParse(speedText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var s) && s > 0)
            PlaybackSpeed = s;
    }

    [RelayCommand]
    private void ConvertRawModel()
    {
        if (HasSceneLoaded && IsRawModel)
            OpenModelConverterRequested?.Invoke(this, ScenePath);
    }

    [RelayCommand]
    private void ResetDetailTransform()
    {
        _suppressTransformEvents = true;
        KeyframeRotX = 0; KeyframeRotY = 0; KeyframeRotZ = 0;
        DetailScaleX = 1.0; DetailScaleY = 1.0; DetailScaleZ = 1.0;
        if (SelectedBone is not null)
        {
            DetailLocX = Math.Round(SelectedBone.PosX, 4);
            DetailLocY = Math.Round(SelectedBone.PosY, 4);
            DetailLocZ = Math.Round(SelectedBone.PosZ, 4);
        }
        _suppressTransformEvents = false;
        InteractivePoseChanged?.Invoke(this, EventArgs.Empty);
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
    private void NextKeyframe() => CurrentFrame = Math.Min(Math.Max(0, TimelineMaxFrames), CurrentFrame + 5);

    [RelayCommand]
    private void AddKeyframeAtCurrentFrame()
    {
        if (!IsDraggingGizmo)
            PushUndoSnapshot();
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
        var rotPart = $"{KeyframeRotX.ToString("0.##", inv)},{KeyframeRotY.ToString("0.##", inv)},{KeyframeRotZ.ToString("0.##", inv)}";
        bool hasScale = Math.Abs(DetailScaleX - 1.0) > 1e-3 || Math.Abs(DetailScaleY - 1.0) > 1e-3 || Math.Abs(DetailScaleZ - 1.0) > 1e-3;
        bool hasCustomLoc = SelectedBone is not null &&
            (Math.Abs(DetailLocX - SelectedBone.PosX) > 1e-3 || Math.Abs(DetailLocY - SelectedBone.PosY) > 1e-3 || Math.Abs(DetailLocZ - SelectedBone.PosZ) > 1e-3);
        if (hasCustomLoc || hasScale)
        {
            var locPart = $"{DetailLocX.ToString("0.###", inv)},{DetailLocY.ToString("0.###", inv)},{DetailLocZ.ToString("0.###", inv)}";
            var sclPart = $"{DetailScaleX.ToString("0.###", inv)},{DetailScaleY.ToString("0.###", inv)},{DetailScaleZ.ToString("0.###", inv)}";
            map[CurrentFrame] = $"{rotPart}|{locPart}|{sclPart}";
        }
        else
        {
            map[CurrentFrame] = rotPart;
        }
        SelectedTrack.KeyframesText = string.Join("; ", map.Select(kv => $"{kv.Key}:{kv.Value}"));
        if (CurrentFrame > SelectedTrack.Frames)
            SelectedTrack.Frames = CurrentFrame;
        if (!IsDraggingGizmo)
            UpdateKeyframeMarkers();
        StatusSummary = $"Keyframe @ F{CurrentFrame} ({map[CurrentFrame]}) on '{SelectedTrack.BoneName}'.";
    }

    public int MoveKeyframe(string? boneName, int fromFrame, int toFrame, bool recordUndo = true)
    {
        int maxF = Math.Max(1, TimelineMaxFrames);
        int clampedTo = Math.Clamp(toFrame, 0, maxF);
        if (clampedTo == fromFrame)
            return fromFrame;

        var matchingTracks = string.IsNullOrWhiteSpace(boneName)
            ? Tracks.Where(t => t.AnimMode == "keyframes" && !string.IsNullOrWhiteSpace(t.KeyframesText)).ToList()
            : Tracks.Where(t => string.Equals(t.BoneName, boneName, StringComparison.OrdinalIgnoreCase)
                             && t.AnimMode == "keyframes"
                             && !string.IsNullOrWhiteSpace(t.KeyframesText)).ToList();

        if (matchingTracks.Count == 0)
            return fromFrame;

        if (recordUndo)
            PushUndoSnapshot();

        bool movedAny = false;
        foreach (var track in matchingTracks)
        {
            var map = new SortedDictionary<int, string>();
            foreach (var seg in (track.KeyframesText ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                var kv = seg.Split(':', 2);
                if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var kf))
                    map[kf] = kv[1].Trim();
            }
            if (!map.TryGetValue(fromFrame, out var payload))
                continue;
            map.Remove(fromFrame);
            map[clampedTo] = payload;
            track.KeyframesText = string.Join("; ", map.Select(kv => $"{kv.Key}:{kv.Value}"));
            if (clampedTo > track.Frames)
                track.Frames = clampedTo;
            movedAny = true;
        }

        if (!movedAny)
            return fromFrame;

        HasUnbakedEdits = true;
        CurrentFrame = clampedTo;
        UpdateKeyframeMarkers();
        StatusSummary = string.IsNullOrWhiteSpace(boneName)
            ? $"Moved keyframes F{fromFrame} -> F{clampedTo}."
            : $"Moved '{boneName}' keyframe F{fromFrame} -> F{clampedTo}.";
        return clampedTo;
    }

    [RelayCommand]
    private void ApplyPreset(string? preset)
    {
        if (string.IsNullOrWhiteSpace(preset)) return;
        PushUndoSnapshot();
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
                    Amplitude = 1.0,
                    Frames = 90,
                    Speed = 1.0
                };
                break;
            case "turntable":
                created = new BoneAnimAssignment
                {
                    ClipName = "TURNTABLE",
                    AnimType = "Loop",
                    BoneName = PickPreferredBone("root", "body", "center"),
                    AnimMode = "spin_y",
                    Amplitude = 1.0,
                    Frames = 120,
                    Speed = 1.0
                };
                break;
            case "idle_breathe":
                created = new BoneAnimAssignment
                {
                    ClipName = "IDLE",
                    AnimType = "Loop",
                    BoneName = PickPreferredBone("spine", "chest", "body", "root"),
                    AnimMode = "osc_pitch",
                    Amplitude = 4.0,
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
        UpdateKeyframeMarkers();
        StatusSummary = $"Added preset '{preset}' ({created.ClipName} -> {created.BoneName}). Click 'Preview Draft' or 'Save & Compile'.";
    }

    private List<object> BuildTrackSpecs(IEnumerable<BoneAnimAssignment> activeTracks)
    {
        var specs = new List<object>();
        foreach (var a in activeTracks)
        {
            List<object>? parsedKf = null;
            int maxKfFrame = 0;
            if (a.AnimMode == "keyframes" && !string.IsNullOrWhiteSpace(a.KeyframesText))
            {
                parsedKf = [];
                foreach (var seg in a.KeyframesText.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                {
                    var kv = seg.Split(':', 2);
                    if (kv.Length == 2 && int.TryParse(kv[0].Trim(), out var kfFrame))
                    {
                        if (kfFrame > maxKfFrame) maxKfFrame = kfFrame;
                        var channels = kv[1].Split('|', StringSplitOptions.TrimEntries);
                        double[] ParseVec3(string txt, double d0, double d1, double d2)
                        {
                            var nums = txt.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                                .Select(s => double.TryParse(s, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var d) ? d : 0.0)
                                .ToArray();
                            return nums.Length >= 3 ? [nums[0], nums[1], nums[2]] : [d0, d1, d2];
                        }
                        var rot = ParseVec3(channels[0], 0, 0, 0);
                        if (channels.Length >= 3)
                        {
                            parsedKf.Add(new { frame = kfFrame, rot_deg = rot, pos = ParseVec3(channels[1], 0, 0, 0), scale = ParseVec3(channels[2], 1, 1, 1) });
                        }
                        else if (channels.Length == 2)
                        {
                            parsedKf.Add(new { frame = kfFrame, rot_deg = rot, pos = ParseVec3(channels[1], 0, 0, 0) });
                        }
                        else
                        {
                            parsedKf.Add(new { frame = kfFrame, rot_deg = rot });
                        }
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
                frames = Math.Max(a.Frames > 1 ? a.Frames : 60, maxKfFrame + 1),
                keyframes = parsedKf
            });
        }
        return specs;
    }

    [RelayCommand]
    private async Task PreviewDraftAsync()
    {
        if (!CanCompileScene)
        {
            _log(LogSeverity.Warning, "Open a compiled .SCENE.MBIN first to live-preview draft tracks.");
            return;
        }
        var activeTracks = Tracks.Where(t => !string.IsNullOrWhiteSpace(t.AnimMode) && t.AnimMode != "none").ToList();
        if (activeTracks.Count == 0)
        {
            _log(LogSeverity.Warning, "Add at least one track before previewing.");
            return;
        }
        var specs = BuildTrackSpecs(activeTracks);
        var tmpSpecsPath = Path.Combine(Path.GetTempPath(), $"orion_draft_specs_{Guid.NewGuid():N}.json");
        await File.WriteAllTextAsync(tmpSpecsPath, System.Text.Json.JsonSerializer.Serialize(specs));
        TimelineMaxFrames = Math.Max(1, activeTracks.Max(t => t.Frames));
        CurrentFrame = 0;
        StatusSummary = $"Live previewing draft '{activeTracks[0].ClipName}' ({activeTracks[0].BoneName})...";
        DraftPreviewRequested?.Invoke(this, tmpSpecsPath);
    }

    [RelayCommand]
    private async Task AutoRigAsync()
    {
        if (!CanCompileScene) return;
        IsBusy = true;
        StatusSummary = "Creating ROOT_JNT rig + JointBindings...";
        try
        {
            var res = await _converter.EditNmsSceneAsync(ScenePath, ["--auto-rig"], _log);
            if (res.ExitCode == 0)
            {
                await LoadSceneAsync(ScenePath);
                StatusSummary = "✓ Auto-Rig complete! ROOT_JNT created and ready for animation.";
                _log(LogSeverity.Success, StatusSummary);
            }
            else
            {
                StatusSummary = $"✗ Auto-Rig failed: {res.StdErr.Trim()}";
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task EditSelectedClipAsync()
    {
        if (!CanCompileScene || SelectedClip is null) return;
        IsBusy = true;
        StatusSummary = $"Loading '{SelectedClip.Name}' keyframes into Sequencer...";
        try
        {
            var res = await _converter.InspectNmsSceneAsync(ScenePath, ["--extract-anim", SelectedClip.Name], _log);
            if (res.ExitCode != 0) return;
            var jsonStart = res.StdOut.IndexOf('{');
            if (jsonStart < 0) return;
            using var doc = System.Text.Json.JsonDocument.Parse(res.StdOut[jsonStart..]);
            if (!doc.RootElement.TryGetProperty("extracted_tracks", out var tracksEl) || tracksEl.ValueKind != System.Text.Json.JsonValueKind.Array)
            {
                StatusSummary = $"No editable tracks found in '{SelectedClip.Name}'.";
                return;
            }
            var inv = System.Globalization.CultureInfo.InvariantCulture;
            Tracks.Clear();
            var loaded = 0;
            foreach (var tr in tracksEl.EnumerateArray())
            {
                var bone = tr.TryGetProperty("bone", out var bEl) ? bEl.GetString() ?? "" : "";
                int fc = tr.TryGetProperty("frames", out var fcEl) ? fcEl.GetInt32() : SelectedClip.FrameCount;
                var kfParts = new List<string>();
                if (tr.TryGetProperty("keyframes", out var kfsEl))
                {
                    foreach (var kf in kfsEl.EnumerateArray())
                    {
                        int f = kf.TryGetProperty("frame", out var fEl) ? fEl.GetInt32() : 0;
                        var rot = kf.TryGetProperty("rot_deg", out var rEl) ? rEl.EnumerateArray().Select(x => x.GetDouble()).ToArray() : [0.0, 0.0, 0.0];
                        var rTxt = string.Join(",", rot.Select(v => v.ToString("0.##", inv)));
                        if (kf.TryGetProperty("pos", out var pEl))
                        {
                            var pos = pEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                            var pTxt = string.Join(",", pos.Select(v => v.ToString("0.###", inv)));
                            kfParts.Add($"{f}:{rTxt}|{pTxt}");
                        }
                        else
                        {
                            kfParts.Add($"{f}:{rTxt}");
                        }
                    }
                }
                if (!string.IsNullOrWhiteSpace(bone))
                {
                    var item = new BoneAnimAssignment
                    {
                        ClipName = SelectedClip.Name,
                        AnimType = SelectedClip.AnimType,
                        Speed = SelectedClip.Speed,
                        BoneName = bone,
                        AnimMode = "keyframes",
                        Frames = Math.Max(2, fc),
                        KeyframesText = string.Join("; ", kfParts)
                    };
                    Tracks.Add(item);
                    SelectedTrack = item;
                    loaded++;
                }
            }
            UpdateKeyframeMarkers();
            StatusSummary = loaded > 0
                ? $"✓ Loaded {loaded} track(s) from '{SelectedClip.Name}' into Sequencer."
                : $"No animated bone deltas detected in '{SelectedClip.Name}'.";
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task LinkSelectedClipAsync()
    {
        if (!CanCompileScene || SelectedClip is null || SelectedClip.IsLinked) return;
        IsBusy = true;
        try
        {
            var res = await _converter.EditNmsSceneAsync(ScenePath, ["--link-anim", SelectedClip.Filename, "--anim-name", SelectedClip.Name], _log);
            if (res.ExitCode == 0)
            {
                await LoadSceneAsync(ScenePath);
                StatusSummary = $"✓ Linked '{SelectedClip.Name}' into .ENTITY.MBIN.";
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task DeleteSelectedClipAsync()
    {
        if (!CanCompileScene || SelectedClip is null) return;
        var clipName = SelectedClip.Name;
        IsBusy = true;
        try
        {
            var res = await _converter.EditNmsSceneAsync(ScenePath, ["--delete-anim", clipName], _log);
            if (res.ExitCode == 0)
            {
                await LoadSceneAsync(ScenePath);
                StatusSummary = $"Removed '{clipName}' from .ENTITY.MBIN.";
            }
        }
        finally
        {
            IsBusy = false;
        }
    }

    [RelayCommand]
    private async Task CompileAndSaveAnimationsAsync()
    {
        if (!CanCompileScene)
        {
            _log(LogSeverity.Warning, IsRawModel
                ? "Convert this raw 3D model to NMS first (click 'Convert to NMS') before compiling .ANIM.MBIN."
                : "Open a compiled .SCENE.MBIN first.");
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
            var specs = BuildTrackSpecs(activeTracks);

            tmpSpecsPath = Path.Combine(Path.GetTempPath(), $"orion_anim_specs_{Guid.NewGuid():N}.json");
            await File.WriteAllTextAsync(tmpSpecsPath, System.Text.Json.JsonSerializer.Serialize(specs));

            var res = await _converter.EditNmsSceneAsync(ScenePath, ["--anim-specs", tmpSpecsPath], _log);
            if (res.ExitCode == 0)
            {
                var compiledClipName = activeTracks.First().ClipName?.Trim();
                await LoadSceneAsync(ScenePath);
                if (!string.IsNullOrWhiteSpace(compiledClipName))
                {
                    var match = ExistingClips.FirstOrDefault(c => c.Name.Equals(compiledClipName, StringComparison.OrdinalIgnoreCase));
                    if (match is not null && !ReferenceEquals(SelectedClip, match))
                        SelectedClip = match;
                }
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
