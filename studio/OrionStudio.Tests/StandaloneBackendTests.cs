using System.IO.Compression;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public class StandaloneBackendTests
{
    [Fact]
    public void OrionCliService_SupportsStandaloneAndSdkFolderDirectly()
    {
        var cli = new OrionCliService();
        var detectedSdk = OrionCliService.TryDetectSdkRoot();
        Assert.False(string.IsNullOrWhiteSpace(detectedSdk));

        // Standalone toggle disables SDK even if path is set
        cli.Configure(detectedSdk, useSdkIntegration: false);
        Assert.False(cli.IsSdkAvailable);

        // Passing sdk/ folder directly enables SDK integration
        cli.Configure(detectedSdk, useSdkIntegration: true);
        Assert.True(cli.IsSdkAvailable);
    }

    [Fact]
    public async Task StandaloneProject_CheckAndBuild_CreatesRealOrionModPackage()
    {
        var cli = new OrionCliService();
        cli.Configure(string.Empty, useSdkIntegration: false); // Force standalone mode

        var projects = new ProjectService(cli);
        var luau = new LuauAnalysisService(cli);

        var tempRoot = Directory.CreateTempSubdirectory("orion_standalone_");
        try
        {
            Assert.NotEmpty(luau.LoadApiCatalog());

            var proj = await projects.CreateProjectAsync("StandaloneTestMod", tempRoot.FullName, "Tester", ProjectTemplateKind.NguiHud);
            Assert.True(File.Exists(Path.Combine(proj.RootDirectory, ".orion", "orion.v1.d.luau")));
            Assert.True(File.Exists(Path.Combine(proj.RootDirectory, "orion_mod.json")));

            var check = await luau.CheckProjectAsync(proj.RootDirectory, null);
            Assert.Equal(0, check.ExitCode);

            var build = await luau.BuildProjectAsync(proj.RootDirectory, false, null);
            Assert.Equal(0, build.ExitCode);

            var orionModPath = Path.Combine(proj.RootDirectory, "dist", $"{proj.ModId}.orionmod");
            Assert.True(File.Exists(orionModPath));

            using var zip = ZipFile.OpenRead(orionModPath);
            Assert.Contains(zip.Entries, e => e.FullName == "orion_mod.json");
            Assert.Contains(zip.Entries, e => e.FullName.EndsWith("main.luau"));
        }
        finally
        {
            tempRoot.Delete(true);
        }
    }

    [Fact]
    public void AssetInspectorService_ParsesObjAndNmsGeometry()
    {
        var inspector = new AssetInspectorService();
        var tempRoot = Directory.CreateTempSubdirectory("orion_asset_test_");
        try
        {
            var objPath = Path.Combine(tempRoot.FullName, "ship.obj");
            File.WriteAllText(objPath, "o Ship\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n");
            var objMesh = inspector.Inspect3DFile(objPath);
            Assert.False(objMesh.IsWireframeFallback);
            Assert.Equal(3, objMesh.VertexCount);
            Assert.Equal(1, objMesh.TriangleCount);

            var nmsPath = Path.Combine(tempRoot.FullName, "DROID.GEOMETRY.MBIN.PC");
            File.WriteAllBytes(nmsPath, System.Text.Encoding.ASCII.GetBytes("MBIN_cTkGeometryData_ROOT_JNT_MATERIAL_01"));
            var nmsMesh = inspector.Inspect3DFile(nmsPath);
            Assert.Contains("cTkGeometryData", nmsMesh.FormatLabel);
        }
        finally
        {
            tempRoot.Delete(true);
        }
    }

    [Fact]
    public async Task AudioConversionService_EncodesWem_AndDecodesWav()
    {
        var service = new AudioConversionService();
        if (!service.CanEncodeWem)
        {
            // wav2wem.exe (GPL-2.0) is not bundled; verify graceful failure when absent.
            var missingRes = await service.ConvertAudioToWemAsync("nonexistent.wav", Path.Combine(Path.GetTempPath(), "out.wem"));
            Assert.False(missingRes.Success);
            return;
        }

        var tempRoot = Directory.CreateTempSubdirectory("orion_audio_test_");
        try
        {
            var wavPath = Path.Combine(tempRoot.FullName, "laser_sound.wav");
            // Gera um header WAV PCM padrão com 100ms de áudio
            using (var fs = File.Create(wavPath))
            using (var bw = new BinaryWriter(fs))
            {
                int sampleRate = 48000;
                short channels = 1;
                short bitsPerSample = 16;
                int dataSize = sampleRate * channels * (bitsPerSample / 8) / 10; // 0.1s
                
                bw.Write(System.Text.Encoding.ASCII.GetBytes("RIFF"));
                bw.Write(36 + dataSize);
                bw.Write(System.Text.Encoding.ASCII.GetBytes("WAVE"));
                bw.Write(System.Text.Encoding.ASCII.GetBytes("fmt "));
                bw.Write(16); // subchunk1 size
                bw.Write((short)1); // PCM
                bw.Write(channels);
                bw.Write(sampleRate);
                bw.Write(sampleRate * channels * (bitsPerSample / 8)); // byte rate
                bw.Write((short)(channels * (bitsPerSample / 8))); // block align
                bw.Write(bitsPerSample);
                bw.Write(System.Text.Encoding.ASCII.GetBytes("data"));
                bw.Write(dataSize);
                for (int i = 0; i < dataSize / 2; i++)
                {
                    short sample = (short)(Math.Sin(2 * Math.PI * 440.0 * i / sampleRate) * 16000);
                    bw.Write(sample);
                }
            }

            var wemPath = Path.Combine(tempRoot.FullName, "6076461.wem");
            var encodeResult = await service.ConvertAudioToWemAsync(wavPath, wemPath);
            Assert.True(encodeResult.Success);
            Assert.True(File.Exists(wemPath));
            Assert.True(new FileInfo(wemPath).Length > 0);

            // Se o decodificador opcional vgmstream estiver disponível no ambiente, testa o decode
            if (service.CanDecodeWem)
            {
                var decodedWav = await service.DecodeWemToWavAsync(wemPath);
                Assert.NotNull(decodedWav);
                Assert.True(File.Exists(decodedWav));
                Assert.True(new FileInfo(decodedWav).Length > 0);
            }
            else
            {
                // Quando vgmstream não está instalado, DecodeWemToWavAsync retorna null com segurança
                var decodedWav = await service.DecodeWemToWavAsync(wemPath);
                Assert.Null(decodedWav);
            }
        }
        finally
        {
            tempRoot.Delete(true);
        }
    }
}
