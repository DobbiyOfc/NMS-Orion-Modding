using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using Xunit;

namespace OrionStudio.Tests;

public sealed class NmsAssetReplacerAndRecipeTests
{
    [Fact]
    public void ModelConverter_SupportsDynamicBuildMaterialsAndCustomIds()
    {
        var cli = new OrionCliService();
        var svc = new ModelConverterService(cli);
        var vm = new ModelConverterViewModel(Path.GetTempPath(), svc, (_, _) => { });

        Assert.Single(vm.BuildRequirements);
        Assert.Equal("FUEL1", ModelConverterViewModel.ExtractNmsItemId(vm.BuildRequirements[0].ResourceText));

        vm.AddBuildRequirementCommand.Execute(null);
        Assert.Equal(2, vm.BuildRequirements.Count);

        vm.BuildRequirements[1].ResourceText = "MICROCHIP";
        Assert.Equal("MICROCHIP", ModelConverterViewModel.ExtractNmsItemId(vm.BuildRequirements[1].ResourceText));
        Assert.Equal("Product", vm.BuildRequirements[1].InventoryType);

        vm.RemoveBuildRequirementCommand.Execute(vm.BuildRequirements[1]);
        Assert.Single(vm.BuildRequirements);
    }

    [Fact]
    public async Task AssetReplacer_DetectsKindsReplacesAndReverts()
    {
        Assert.Equal(NmsReplacementKind.Audio, NmsAssetReplacerService.DetectKind("AUDIO/WINDOWS/12345.WEM"));
        Assert.Equal(NmsReplacementKind.TextureOrDecal, NmsAssetReplacerService.DetectKind("TEXTURES/UI/DECALS/LOGO.DDS"));
        Assert.Equal(NmsReplacementKind.Model3D, NmsAssetReplacerService.DetectKind("MODELS/PLANETS/BIOMES/PROP.SCENE.MBIN"));
        Assert.Equal("normal", NmsAssetReplacerService.InferDdsKind("TEXTURES/PROP_NORMAL.DDS"));
        Assert.Contains("Wwise .WEM", NmsAssetReplacerService.DescribePlan("AUDIO/WINDOWS/123.WEM", "music.mp3"));

        var tempDir = Directory.CreateTempSubdirectory("orion_replacer_test_");
        try
        {
            var projDir = Path.Combine(tempDir.FullName, "MyMod");
            Directory.CreateDirectory(projDir);
            var srcWem = Path.Combine(tempDir.FullName, "custom.wem");
            await File.WriteAllBytesAsync(srcWem, [0x52, 0x49, 0x46, 0x46]);

            var cli = new OrionCliService();
            var replacer = new NmsAssetReplacerService(new AudioConversionService(), new ModelConverterService(cli));

            var res = await replacer.ReplaceAssetAsync(projDir, "AUDIO/WINDOWS/99999.WEM", srcWem);
            Assert.True(res.Success);
            Assert.True(File.Exists(Path.Combine(projDir, "AUDIO", "WINDOWS", "99999.WEM")));

            var active = replacer.LoadReplacements(projDir);
            Assert.Single(active);
            Assert.Equal("AUDIO/WINDOWS/99999.WEM", active[0].TargetVPath);

            Assert.True(replacer.RevertReplacement(projDir, "AUDIO/WINDOWS/99999.WEM"));
            Assert.False(File.Exists(Path.Combine(projDir, "AUDIO", "WINDOWS", "99999.WEM")));
            Assert.Empty(replacer.LoadReplacements(projDir));
        }
        finally
        {
            try { tempDir.Delete(recursive: true); } catch { }
        }
    }
}
