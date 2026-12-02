using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using Xunit;

namespace OrionStudio.Tests;

public sealed class ModManifestEditorTests
{
    [Fact]
    public void ManifestEditor_LoadsSavesPresetsAndPreservesExtraFields()
    {
        var tempDir = Directory.CreateTempSubdirectory("orion_manifest_test_");
        try
        {
            var jsonPath = Path.Combine(tempDir.FullName, "orion_mod.json");
            File.WriteAllText(jsonPath, """
            {
              "id": "star_wars_music",
              "name": "Star Wars Dynamic Music",
              "version": "2.0.0",
              "author": "DevAuthor",
              "api_version": "1.0",
              "entry": "main",
              "max_frame_budget_ms": 0.5,
              "max_memory_mb": 32,
              "permissions": [],
              "codegen": [],
              "custom_music_pack": true
            }
            """);

            var cli = new OrionCliService();
            var projects = new ProjectService(cli);
            var vm = new ModManifestEditorViewModel(projects, tempDir.FullName);

            Assert.Equal("star_wars_music", vm.Id);
            Assert.Equal(32, vm.MaxMemoryMb);
            Assert.False(vm.HasValidationError);

            vm.ApplyProfilePresetCommand.Execute("audio");
            Assert.Equal(256, vm.MaxMemoryMb);
            Assert.Equal(10.0, vm.MaxFrameBudgetMs);
            Assert.True(vm.PermUnsafeMemory);

            vm.ApplyMemoryPresetCommand.Execute("512");
            Assert.Equal(512, vm.MaxMemoryMb);

            vm.CodegenText = "audio_dsp, stream_loader";
            vm.NativeExtensionsText = "orion_audio_ext";

            var savedPath = vm.Save();
            Assert.Equal(jsonPath, savedPath);

            var savedJson = File.ReadAllText(jsonPath);
            Assert.Contains("\"max_memory_mb\": 512", savedJson);
            Assert.Contains("\"max_frame_budget_ms\": 10", savedJson);
            Assert.Contains("\"unsafe.memory\"", savedJson);
            Assert.Contains("\"audio_dsp\"", savedJson);
            Assert.Contains("\"orion_audio_ext\"", savedJson);
            Assert.Contains("\"custom_music_pack\": true", savedJson);
        }
        finally
        {
            tempDir.Delete(true);
        }
    }

    [Fact]
    public void ManifestEditor_ValidatesInvalidIdAndSanitizes()
    {
        var tempDir = Directory.CreateTempSubdirectory("orion_manifest_val_");
        try
        {
            var cli = new OrionCliService();
            var projects = new ProjectService(cli);
            var vm = new ModManifestEditorViewModel(projects, tempDir.FullName);

            vm.Id = "My Invalid Mod-ID!";
            Assert.True(vm.HasValidationError);

            vm.SanitizeIdCommand.Execute(null);
            Assert.Equal("my_invalid_mod_id", vm.Id);
            Assert.False(vm.HasValidationError);
        }
        finally
        {
            tempDir.Delete(true);
        }
    }
}
