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
            WriteTestPcmWav(srcWem, channels: 2, sampleRate: 48000, frames: 4);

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

    [Fact]
    public async Task AudioConversion_BuiltInOpenSourceWemEncoderProducesValidRiffWem()
    {
        var tempDir = Directory.CreateTempSubdirectory("orion_wav2wem_test_");
        try
        {
            var wavPath = Path.Combine(tempDir.FullName, "tone.wav");
            var wemPath = Path.Combine(tempDir.FullName, "tone.wem");

            // Write a minimal valid 48kHz stereo 16-bit PCM WAV (4 frames = 16 bytes)
            using (var fs = new FileStream(wavPath, FileMode.Create, FileAccess.Write))
            using (var bw = new BinaryWriter(fs))
            {
                bw.Write("RIFF"u8);
                bw.Write(36 + 16);
                bw.Write("WAVE"u8);
                bw.Write("fmt "u8);
                bw.Write(16);
                bw.Write((ushort)1);
                bw.Write((ushort)2);
                bw.Write(48000u);
                bw.Write(192000u);
                bw.Write((ushort)4);
                bw.Write((ushort)16);
                bw.Write("data"u8);
                bw.Write(16);
                bw.Write(new byte[16]);
            }

            var svc = new AudioConversionService(customWav2Wem: Path.Combine(tempDir.FullName, "nonexistent_wav2wem.exe"));
            Assert.True(svc.CanEncodeWem);

            var res = await svc.ConvertAudioToWemAsync(wavPath, wemPath);
            Assert.True(res.Success, res.Message);
            Assert.True(File.Exists(wemPath));

            var bytes = await File.ReadAllBytesAsync(wemPath);
            Assert.Equal("RIFF", System.Text.Encoding.ASCII.GetString(bytes, 0, 4));
            Assert.Equal("WAVE", System.Text.Encoding.ASCII.GetString(bytes, 8, 4));
            Assert.Equal(60, bytes.Length);
        }
        finally
        {
            try { tempDir.Delete(recursive: true); } catch { }
        }
    }

    [Fact]
    public async Task AssetReplacer_AutoMatchesMonoAndSampleRateAndRejectsInvalidAudio()
    {
        var tempDir = Directory.CreateTempSubdirectory("orion_wem_match_test_");
        try
        {
            var projDir = Path.Combine(tempDir.FullName, "AudioMod");
            Directory.CreateDirectory(projDir);

            // 1. Cria WAV Stereo 44100 Hz
            var stereoWav = Path.Combine(tempDir.FullName, "stereo_44k.wav");
            WriteTestPcmWav(stereoWav, channels: 2, sampleRate: 44100, frames: 441);

            var audioSvc = new AudioConversionService(customWav2Wem: Path.Combine(tempDir.FullName, "nonexistent_wav2wem.exe"));
            var replacer = new NmsAssetReplacerService(audioSvc, new ModelConverterService(new OrionCliService()));

            // Alvo original NMS é Mono 48000 Hz com loop
            var targetMonoSpec = new WemAudioSpec(
                IsValidRiff: true,
                Channels: 1,
                SampleRate: 48000,
                FormatTag: 0xFFFF,
                BitsPerSample: 0,
                ChannelMask: 4,
                AvgBytesPerSec: 12000,
                DataSize: 24000,
                DurationSeconds: 2.0,
                HasLoopPoints: true,
                LoopStartSample: 0,
                LoopEndSample: 479,
                FormatName: "Wwise Vorbis");

            var res = await replacer.ReplaceAssetAsync(
                projDir,
                "AUDIO/WINDOWS/MEDIA/123456.WEM",
                stereoWav,
                targetAudioSpec: targetMonoSpec);

            Assert.True(res.Success, res.Message);
            var outSpec = AudioConversionService.InspectWemOrWavHeader(res.OutputPath);
            Assert.True(outSpec.IsValidRiff);
            Assert.Equal(1, outSpec.Channels);
            Assert.Equal(48000, outSpec.SampleRate);
            Assert.True(outSpec.HasLoopPoints);

            // 2. Rejeita .WEM corrompido (sem cabeçalho RIFF)
            var badWem = Path.Combine(tempDir.FullName, "corrupt.wem");
            await File.WriteAllBytesAsync(badWem, [0x00, 0x01, 0x02, 0x03]);
            var badRes = await replacer.ReplaceAssetAsync(projDir, "AUDIO/WINDOWS/MEDIA/999.WEM", badWem, targetAudioSpec: targetMonoSpec);
            Assert.False(badRes.Success);
            Assert.Contains("RIFF", badRes.Message);

            // 3. Bloqueia substituição de .BNK por .WAV/.WEM
            var bnkRes = await replacer.ReplaceAssetAsync(projDir, "AUDIO/WINDOWS/NMS_SFX.BNK", stereoWav);
            Assert.False(bnkRes.Success);
            Assert.Contains("SoundBank", bnkRes.Message);

            // 4. Auto-converte .WEM PCM Stereo 44.1kHz para Mono 48kHz quando há mismatch
            var stereoPcmWem = Path.Combine(tempDir.FullName, "stereo_pcm.wem");
            WriteTestPcmWav(stereoPcmWem, channels: 2, sampleRate: 44100, frames: 441);
            var mismatchRes = await replacer.ReplaceAssetAsync(
                projDir,
                "AUDIO/WINDOWS/MEDIA/777.WEM",
                stereoPcmWem,
                targetAudioSpec: targetMonoSpec);
            Assert.True(mismatchRes.Success, mismatchRes.Message);
            var fixedSpec = AudioConversionService.InspectWemOrWavHeader(mismatchRes.OutputPath);
            Assert.Equal(1, fixedSpec.Channels);
            Assert.Equal(48000, fixedSpec.SampleRate);
        }
        finally
        {
            try { tempDir.Delete(recursive: true); } catch { }
        }
    }

    [Fact]
    public void PakBrowser_CategorizesAudioEntriesAndPreviewHidesRedundantWemButton()
    {
        var cli = new OrionCliService();
        var settings = new StudioSettingsService();
        var browser = new PakBrowserService(cli, settings);

        var entries = new List<OrionStudio.Core.Models.PakFileEntry>
        {
            new() { Name = "1001.WEM", ArchivePath = "AUDIO/WINDOWS/MEDIA/1001.WEM", Kind = "wem", Category = "AUDIO", AudioAlias = @"Weapons\GravityGun\Pl_Weapon_01.wav" },
            new() { Name = "1002.WEM", ArchivePath = "AUDIO/WINDOWS/MEDIA/1002.WEM", Kind = "wem", Category = "AUDIO", AudioAlias = @"Loading\Intro_Warp.wav" },
            new() { Name = "1003.WEM", ArchivePath = "AUDIO/WINDOWS/MEDIA/1003.WEM", Kind = "wem", Category = "AUDIO", AudioAlias = @"Ambient\Planets\Gas\AMB_GasGiant_01.wav" },
            new() { Name = "SFX.BNK", ArchivePath = "AUDIO/WINDOWS/SFX.BNK", Kind = "bnk", Category = "AUDIO" },
        };

        var tree = browser.BuildFolderTreeFromEntries(entries);
        var root = Assert.Single(tree);
        var audioCatRoot = root.Children.FirstOrDefault(c => c.Prefix == "__AUDIO_PATH__:");
        Assert.NotNull(audioCatRoot);
        Assert.Contains(audioCatRoot!.Children, c => c.Prefix == "__AUDIO_PATH__:Loading");
        Assert.Contains(audioCatRoot.Children, c => c.Prefix == "__AUDIO_PATH__:SoundBanks (.BNK)");
        var ambientNode = audioCatRoot.Children.FirstOrDefault(c => c.Prefix == "__AUDIO_PATH__:Ambient");
        Assert.NotNull(ambientNode);
        var planetsNode = ambientNode!.Children.FirstOrDefault(c => c.Prefix == "__AUDIO_PATH__:Ambient/Planets");
        Assert.NotNull(planetsNode);
        Assert.Contains(planetsNode!.Children, c => c.Prefix == "__AUDIO_PATH__:Ambient/Planets/Gas");

        // Preview contextual: .wem não mostra Convert to .WEM; .wav mostra
        var tempDir = Directory.CreateTempSubdirectory("orion_ctx_audio_");
        try
        {
            var wemFile = Path.Combine(tempDir.FullName, "test.wem");
            var wavFile = Path.Combine(tempDir.FullName, "test.wav");
            WriteTestPcmWav(wemFile, 1, 48000, 10);
            WriteTestPcmWav(wavFile, 2, 48000, 10);

            var vm = new AssetPreviewViewModel(new AssetInspectorService());
            vm.LoadFromLocalFile(wemFile);
            Assert.False(vm.CanConvertToWem);
            Assert.True(vm.CanExportAsWav);
            Assert.True(vm.CanReplaceAsset);
            Assert.Equal("🔄 Replace Audio...", vm.ReplaceButtonLabel);

            vm.UpdateContextualReplaceState("AUDIO/WINDOWS/SOUNDSCAPES/PLANET_DAY.XML", isProceduralAudio: true);
            Assert.False(vm.CanReplaceAsset);

            vm.UpdateContextualReplaceState("AUDIO/WINDOWS/SFX.BNK", isProceduralAudio: false);
            Assert.False(vm.CanReplaceAsset);

            vm.LoadFromLocalFile(wavFile);
            Assert.True(vm.CanConvertToWem);
            Assert.False(vm.CanExportAsWav);
            Assert.True(vm.CanReplaceAsset);
        }
        finally
        {
            try { tempDir.Delete(recursive: true); } catch { }
        }
    }

    private static void WriteTestPcmWav(string path, ushort channels, uint sampleRate, int frames)
    {
        int dataBytes = frames * channels * 2;
        using var fs = new FileStream(path, FileMode.Create, FileAccess.Write);
        using var bw = new BinaryWriter(fs);
        bw.Write("RIFF"u8);
        bw.Write(36 + dataBytes);
        bw.Write("WAVE"u8);
        bw.Write("fmt "u8);
        bw.Write(16);
        bw.Write((ushort)1);
        bw.Write(channels);
        bw.Write(sampleRate);
        bw.Write(sampleRate * channels * 2);
        bw.Write((ushort)(channels * 2));
        bw.Write((ushort)16);
        bw.Write("data"u8);
        bw.Write(dataBytes);
        bw.Write(new byte[dataBytes]);
    }
}
