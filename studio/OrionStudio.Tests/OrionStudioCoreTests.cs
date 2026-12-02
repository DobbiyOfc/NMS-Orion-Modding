using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public class OrionStudioCoreTests
{
    [Fact]
    public void HudCodeParser_DetectsAndExtractsOrionUiCalls()
    {
        var parser = new HudCodeParserService();
        const string code = """
            local nms = require("@orion/v1")
            local HudService = nms:GetService("HudService")
            local screen = HudService:CreateScreen("HUD_TEST", { x = 0.1, y = 0.1, width = 0.3, height = 0.4 })
            screen:addPanel("MAIN", 0.1, 0.1, 0.3, 0.4)
            screen:addLabel("TITLE_TXT", "ORION SCANNER", 0.12, 0.14)
            screen:addActionButton("SCAN_BTN", "SCAN", 0.3, 0.5, 0.2, 0.1, function() end)
            """;

        Assert.True(parser.IsHudScript(code));
        var parsed = parser.ParseFromLuau(code, "HUD_Test.luau");
        Assert.Equal("HUD_TEST", parsed.Title);
        Assert.Contains("TITLE_TXT (label)", parsed.ElementIds);
        Assert.Contains("SCAN_BTN (button)", parsed.ElementIds);
    }

    [Fact]
    public void ProjectService_ClassifiesDomainFilesCorrectly()
    {
        var (k1, i1, _, _) = ProjectService.ClassifyFile("main.luau");
        var (k2, i2, _, _) = ProjectService.ClassifyFile("HUD_Terminal.luau");
        var (k3, i3, _, _) = ProjectService.ClassifyFile("R2_CustomDroid.glb");
        var (k4, i4, _, _) = ProjectService.ClassifyFile("DROID_R2_DIFFUSE.DDS");
        var (k5, i5, _, _) = ProjectService.ClassifyFile("cel_shading.glsl");

        Assert.Equal(AssetDomainKind.Luau, k1);
        Assert.Equal("file-luau", i1);
        Assert.Equal(AssetDomainKind.HudLuau, k2);
        Assert.Equal("file-ngui", i2);
        Assert.Equal(AssetDomainKind.ModelConvert, k3);
        Assert.Equal("file-3d-convert", i3);
        Assert.Equal(AssetDomainKind.Dds, k4);
        Assert.Equal("file-dds", i4);
        Assert.Equal(AssetDomainKind.Shader, k5);
        Assert.Equal("file-shader", i5);
    }

    [Fact]
    public void LuauAnalysisService_LoadsOrionV1CatalogFromRepo()
    {
        var cli = new OrionCliService();
        var svc = new LuauAnalysisService(cli);
        var catalog = svc.LoadApiCatalog();
        Assert.NotEmpty(catalog);
        Assert.Contains(catalog, item => item.Namespace.StartsWith("Exosuit:"));
        Assert.Contains(catalog, item => item.Namespace.StartsWith("HudService:"));
    }

    [Fact]
    public void PakBrowserService_BuildsDefaultFolderTreeIncludingNmsUi()
    {
        var cli = new OrionCliService();
        var pak = new PakBrowserService(cli, new StudioSettingsService());
        var tree = pak.BuildDefaultFolderTree();
        Assert.Single(tree);
        Assert.Contains(tree[0].Children, c => c.Id == "ui");
    }

    [Fact]
    public void WorkspaceViewModel_ResolvesNmsExecutableFromRootBinariesOrFallback()
    {
        var tempRoot = Path.Combine(Path.GetTempPath(), "OrionNmsLaunchTest_" + Guid.NewGuid().ToString("N"));
        try
        {
            var binDir = Path.Combine(tempRoot, "Binaries");
            Directory.CreateDirectory(binDir);
            var exePath = Path.Combine(binDir, "NMS.exe");
            File.WriteAllText(exePath, "");
            File.WriteAllText(Path.Combine(binDir, "steam_api64.dll"), "");

            Assert.Equal(Path.GetFullPath(exePath), OrionStudio.Core.ViewModels.WorkspaceViewModel.ResolveNmsExecutablePath(tempRoot));
            Assert.Equal(Path.GetFullPath(exePath), OrionStudio.Core.ViewModels.WorkspaceViewModel.ResolveNmsExecutablePath(binDir));
            Assert.Equal(Path.GetFullPath(exePath), OrionStudio.Core.ViewModels.WorkspaceViewModel.ResolveNmsExecutablePath(@"Z:\NonExistentNmsPath", () => tempRoot));
            Assert.True(OrionStudio.Core.ViewModels.WorkspaceViewModel.IsSteamNmsInstall(exePath));
        }
        finally
        {
            if (Directory.Exists(tempRoot)) Directory.Delete(tempRoot, recursive: true);
        }
    }

    [Fact]
    public void HudCodeParserService_ParsesOrionScreenWidgetsAndNativeLayout()
    {
        var parser = new HudCodeParserService();
        const string code = """
            local ui = OrionScreen.new("my_hud")
            ui:addPanel("WIN_MAIN", 10, 12, 35, 50)
            ui:addLabel("LBL_HDR", "ORION MONITOR", 12, 14)
            ui:addSlider("SL_RT", "RT Reflexos", 0, 2, 1.25, 12, 22, 28, 4.5)
            ui:addActionButton("BTN_APPLY", "APLICAR", 12, 30, 14, 4.5)
            orion.overlay.drawRect(5, 5, 20, 8, 0x102030CC)
            """;

        var model = parser.ParseFromLuau(code, "main.luau");
        Assert.Equal("my_hud", model.LayerName);
        Assert.True(model.Widgets.Count >= 5);
        Assert.Contains(model.Widgets, w => w.Id == "WIN_MAIN" && w.Kind == "panel");
        Assert.Contains(model.Widgets, w => w.Id == "SL_RT" && w.Kind == "slider");
        Assert.Contains(model.Widgets, w => w.Id == "BTN_APPLY" && w.Kind == "button");

        var previewVm = new OrionStudio.Core.ViewModels.AssetPreviewViewModel();
        previewVm.LoadFromHudModel(model);
        Assert.Equal("UI", previewVm.PreviewMode);
        Assert.Single(previewVm.UiTree);
        Assert.Equal(model.Widgets.Count, previewVm.UiTree[0].Children.Count);
    }

    [Fact]
    public void ModelConverterViewModel_LoadsRigAndAppliesTurretPreset()
    {
        var conv = new ModelConverterService(new OrionCliService());
        var vm = new OrionStudio.Core.ViewModels.ModelConverterViewModel(Path.GetTempPath(), conv, (_, _) => { });

        vm.LoadRigFromMeshMetadata(
            ["JNT_root", "JNT_turret", "JNT_gun", "JNT_radar"],
            [
                ("BASE_LOW", 100, 50, "JNT_root"),
                ("BODY_LOW", 120, 60, "JNT_turret"),
                ("GUNS_LOW", 200, 100, "JNT_gun"),
                ("RADAR_LOW", 60, 30, "JNT_radar"),
            ]);

        Assert.Equal(4, vm.SubmeshBindings.Count);
        Assert.Equal("JNT_gun", vm.SubmeshBindings[2].AssignedBone);
        Assert.All(vm.BoneAnimations, b => Assert.Equal("none", b.AnimMode));

        vm.AutoRigPerSubmeshCommand.Execute(null);
        Assert.Equal("BASE_LOW_JNT", vm.SubmeshBindings[0].AssignedBone);
        Assert.Equal("RADAR_LOW_JNT", vm.SubmeshBindings[3].AssignedBone);

        vm.AutoBindTurretRigCommand.Execute(null);
        Assert.Equal("Defense Turret (Auto-Aim + Fire)", vm.TargetRole);
        Assert.Equal(90.0, vm.RotateYDeg);
        Assert.Equal("J_Root", vm.SubmeshBindings[0].AssignedBone);
        Assert.Equal("JointBase", vm.SubmeshBindings[1].AssignedBone);
        Assert.Equal("JointBarrel", vm.SubmeshBindings[2].AssignedBone);
        Assert.Equal("JNT_radar", vm.SubmeshBindings[3].AssignedBone);
        Assert.Contains(vm.BoneAnimations, b => b.BoneName == "JNT_radar" && b.AnimMode == "spin_y");

        vm.AutoBindAllRootCommand.Execute(null);
        Assert.All(vm.SubmeshBindings, sb => Assert.Equal("J_Root", sb.AssignedBone));

        int beforeTracks = vm.BoneAnimations.Count;
        vm.AddAnimTrackCommand.Execute(null);
        Assert.Equal(beforeTracks + 1, vm.BoneAnimations.Count);
        var added = vm.BoneAnimations[^1];
        Assert.Equal("DEPLOY", added.ClipName);
        Assert.Equal("OneShot", added.AnimType);
        vm.RemoveAnimTrackCommand.Execute(added);
        Assert.Equal(beforeTracks, vm.BoneAnimations.Count);

        vm.DiffuseTexturePath = "diff.png";
        vm.ClearTextureSlotCommand.Execute("diffuse");
        Assert.Equal(string.Empty, vm.DiffuseTexturePath);
    }

    [Fact]
    public void InstallLooseModFolder_PromotesRawModelsNmsAssetsToModRoot()
    {
        var tempRoot = Path.Combine(Path.GetTempPath(), $"orion_install_test_{Guid.NewGuid():N}");
        var srcDir = Path.Combine(tempRoot, "MyTurretMod");
        var dstDir = Path.Combine(tempRoot, "GAMEDATA", "MODS", "MyTurretMod");

        try
        {
            Directory.CreateDirectory(Path.Combine(srcDir, "src"));
            File.WriteAllText(Path.Combine(srcDir, "src", "main.luau"), "-- code");
            File.WriteAllText(Path.Combine(srcDir, "project.orionproj"), "{}");

            var rawModels = Path.Combine(srcDir, "raw", "models");
            Directory.CreateDirectory(Path.Combine(rawModels, "MODELS", "ORION", "TURRET"));
            Directory.CreateDirectory(Path.Combine(rawModels, "TEXTURES", "ORION", "TURRET"));
            Directory.CreateDirectory(Path.Combine(rawModels, "metadata", "reality", "tables"));
            File.WriteAllText(Path.Combine(rawModels, "MODELS", "ORION", "TURRET", "TURRET.SCENE.MBIN"), "scene");
            File.WriteAllText(Path.Combine(rawModels, "TEXTURES", "ORION", "TURRET", "DIFFUSE.DDS"), "dds");
            File.WriteAllText(Path.Combine(rawModels, "metadata", "reality", "tables", "NMS_REALITY_GCBASEBUILDINGTABLE.MBIN"), "table");

            OrionStudio.Core.ViewModels.WorkspaceViewModel.InstallLooseModFolder(srcDir, dstDir);

            Assert.False(Directory.Exists(Path.Combine(dstDir, "raw")));
            Assert.False(Directory.Exists(Path.Combine(dstDir, "src")));
            Assert.False(File.Exists(Path.Combine(dstDir, "project.orionproj")));
            Assert.True(File.Exists(Path.Combine(dstDir, "MODELS", "ORION", "TURRET", "TURRET.SCENE.MBIN")));
            Assert.True(File.Exists(Path.Combine(dstDir, "TEXTURES", "ORION", "TURRET", "DIFFUSE.DDS")));
            Assert.True(File.Exists(Path.Combine(dstDir, "metadata", "reality", "tables", "NMS_REALITY_GCBASEBUILDINGTABLE.MBIN")));
        }
        finally
        {
            if (Directory.Exists(tempRoot))
                Directory.Delete(tempRoot, recursive: true);
        }
    }

    [Fact]
    public void AnimationEditor_MoveKeyframe_MovesBoneAndSummaryKeyframes()
    {
        var converter = new ModelConverterService(new OrionCliService());
        var vm = new OrionStudio.Core.ViewModels.AnimationEditorViewModel(converter, (_, _) => { });
        vm.TimelineMaxFrames = 120;
        vm.Tracks.Add(new OrionStudio.Core.ViewModels.BoneAnimAssignment
        {
            BoneName = "J_Root",
            AnimMode = "keyframes",
            KeyframesText = "0:0,0,0; 30:0,45,0; 60:0,0,0"
        });
        vm.Tracks.Add(new OrionStudio.Core.ViewModels.BoneAnimAssignment
        {
            BoneName = "JointBarrel",
            AnimMode = "keyframes",
            KeyframesText = "30:15,0,0"
        });

        int movedTo = vm.MoveKeyframe("J_Root", 30, 45);
        Assert.Equal(45, movedTo);
        Assert.Equal("0:0,0,0; 45:0,45,0; 60:0,0,0", vm.Tracks[0].KeyframesText);
        Assert.Equal("30:15,0,0", vm.Tracks[1].KeyframesText);

        // Summary move (empty boneName) moves all tracks that have a keyframe at 60 -> 90
        int summaryMoved = vm.MoveKeyframe("", 60, 90);
        Assert.Equal(90, summaryMoved);
        Assert.Equal("0:0,0,0; 45:0,45,0; 90:0,0,0", vm.Tracks[0].KeyframesText);
    }

    [Fact]
    public void AnimationEditor_GetAffectedBoneNames_RespectsHierarchyToggle()
    {
        var converter = new ModelConverterService(new OrionCliService());
        var vm = new OrionStudio.Core.ViewModels.AnimationEditorViewModel(converter, (_, _) => { });
        vm.Joints.Add(new OrionStudio.Core.ViewModels.SceneJointInfo { Name = "J_Root", Parent = "" });
        vm.Joints.Add(new OrionStudio.Core.ViewModels.SceneJointInfo { Name = "JointBase", Parent = "J_Root" });
        vm.Joints.Add(new OrionStudio.Core.ViewModels.SceneJointInfo { Name = "JointBarrel", Parent = "JointBase" });
        vm.Joints.Add(new OrionStudio.Core.ViewModels.SceneJointInfo { Name = "JNT_radar", Parent = "JointBase" });

        Assert.True(vm.AffectChildBones);
        var fkSet = vm.GetAffectedBoneNames("JointBase");
        Assert.Contains("JointBase", fkSet);
        Assert.Contains("JointBarrel", fkSet);
        Assert.Contains("JNT_radar", fkSet);
        Assert.DoesNotContain("J_Root", fkSet);

        vm.AffectChildBones = false;
        var localSet = vm.GetAffectedBoneNames("JointBase");
        Assert.Single(localSet);
        Assert.Contains("JointBase", localSet);
    }
}
