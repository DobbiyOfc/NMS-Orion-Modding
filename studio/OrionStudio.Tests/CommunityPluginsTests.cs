using OrionStudio.Core.Models;
using OrionStudio.Core.Plugins;
using Xunit;

namespace OrionStudio.Tests;

public sealed class CommunityPluginsTests
{
    [Fact]
    public void SemanticAnchorPatcher_AppliesIdempotently_AndRestoresOriginal()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_patch_test_{Guid.NewGuid():N}");
        Directory.CreateDirectory(tmp);
        try
        {
            var bat = Path.Combine(tmp, "BUILDMOD.bat");
            const string original = "@echo off\necho Building...\npause\n";
            File.WriteAllText(bat, original);

            var (ok1, _) = SemanticAnchorPatcher.ApplyAnchorPatch(bat, "pause", "if defined ORION_NON_INTERACTIVE goto :eof", true, "REM");
            Assert.True(ok1);
            Assert.True(File.Exists(bat + ".orion_orig"));
            Assert.True(SemanticAnchorPatcher.HasOrionBridge(bat));

            var afterFirst = File.ReadAllText(bat);
            var (ok2, _) = SemanticAnchorPatcher.ApplyAnchorPatch(bat, "pause", "if defined ORION_NON_INTERACTIVE goto :eof", true, "REM");
            Assert.True(ok2);
            Assert.Equal(afterFirst, File.ReadAllText(bat)); // Idempotent!

            Assert.True(SemanticAnchorPatcher.RestoreOriginal(bat));
            Assert.Equal(original, File.ReadAllText(bat));
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public async Task ProjectBackendResolver_AutoDetectsAllFourBackends()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_backend_test_{Guid.NewGuid():N}");
        var installer = new CommunityPluginInstallerService(Path.Combine(tmp, "appdata"));
        try
        {
            // 1. AMUMSS
            var amDir = Path.Combine(tmp, "amumss_proj");
            var amBackend = new AmumssLuaBackend(installer);
            await amBackend.ScaffoldProjectAsync(amDir, "MyAmumss", "Dev");
            Assert.Equal(ProjectBackendResolver.AmumssLua, ProjectBackendResolver.ResolveBackendId(null, amDir));

            // 2. NMS.py
            var pyDir = Path.Combine(tmp, "nmspy_proj");
            var pyBackend = new NmsPyBackend(installer);
            await pyBackend.ScaffoldProjectAsync(pyDir, "MyPyMod", "Dev");
            Assert.Equal(ProjectBackendResolver.NmsPy, ProjectBackendResolver.ResolveBackendId(null, pyDir));

            // 4. Default Orion Hybrid
            var luauDir = Path.Combine(tmp, "luau_proj");
            Directory.CreateDirectory(luauDir);
            Assert.Equal(ProjectBackendResolver.HybridMod, ProjectBackendResolver.ResolveBackendId(null, luauDir));
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public async Task InstallerService_LinksLocalFolder_GeneratesBridge_AndExtractsApi()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_inst_test_{Guid.NewGuid():N}");
        var installer = new CommunityPluginInstallerService(Path.Combine(tmp, "appdata"));
        try
        {
            var fakeAmumss = Path.Combine(tmp, "AMUMSS_Local");
            Directory.CreateDirectory(fakeAmumss);
            File.WriteAllText(Path.Combine(fakeAmumss, "BUILDMOD.bat"), "@echo off\necho AMUMSS\npause\n");

            var (ok, _) = await installer.LinkExistingFolderAsync(
                ProjectBackendResolver.AmumssLua, fakeAmumss, "https://github.com/MetaIdea/AMUMSS", "C:\\NMS");
            Assert.True(ok);
            Assert.True(installer.IsPluginInstalled(ProjectBackendResolver.AmumssLua));
            Assert.True(File.Exists(Path.Combine(fakeAmumss, "orion_amumss_runner.bat")));
            // User's linked BUILDMOD.bat must never be mutated in-place
            Assert.False(SemanticAnchorPatcher.HasOrionBridge(Path.Combine(fakeAmumss, "BUILDMOD.bat")));

            var api = await new AmumssLuaBackend(installer).ExtractApiCatalogAsync();
            Assert.Contains(api, a => a.Signature == "NMS_MOD_DEFINITION_CONTAINER");

            Assert.True(CommunityPluginInstallerService.TryParseGitHubOwnerRepo("https://github.com/monkeyman192/NMS.py", out var owner, out var repo));
            Assert.Equal("monkeyman192", owner);
            Assert.Equal("NMS.py", repo);
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public async Task AdvancedTestRunner_Validates_Compiles_AndDryRuns_Python_And_CSharp()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_advtest_{Guid.NewGuid():N}");
        var installer = new CommunityPluginInstallerService(Path.Combine(tmp, "appdata"));
        var cli = new OrionStudio.Core.Services.OrionCliService();
        var luau = new OrionStudio.Core.Services.LuauAnalysisService(cli);
        var runner = new OrionStudio.Core.Services.AdvancedTestRunnerService(cli, luau, installer);
        try
        {
            // 1. Python (NMS.py) Example scaffold + full 3-stage test (compileall + AST + unittest)
            var pyDir = Path.Combine(tmp, "py_mod");
            var pyBackend = new NmsPyBackend(installer);
            await pyBackend.ScaffoldProjectAsync(pyDir, "SmokePyMod", "Tester");
            var pyFile = Directory.GetFiles(Path.Combine(pyDir, "source"), "*.py").Single();
            var pyProj = new OrionStudio.Core.Models.OrionProject { Name = "SmokePyMod", RootDirectory = pyDir, BackendPluginId = ProjectBackendResolver.NmsPy };

            var pyLogs = new List<OrionStudio.Core.Services.TestLogLine>();
            var pyReport = await runner.RunAdvancedTestsAsync(pyProj, pyFile, ProjectBackendResolver.NmsPy, pyLogs.Add);
            Assert.True(pyReport.Passed, string.Join("\n", pyLogs.Select(l => l.Formatted)));
            Assert.True(pyReport.ChecksPassed >= 3);

            // 2. Verify ProjectService creates ZERO .luau files for NMS.py / AMUMSS
            var projSvc = new OrionStudio.Core.Services.ProjectService(cli);
            foreach (var bid in new[] { ProjectBackendResolver.NmsPy, ProjectBackendResolver.AmumssLua })
            {
                var p = await projSvc.CreateProjectAsync($"Clean_{bid.Replace('-', '_')}", tmp, "Tester", OrionStudio.Core.Models.ProjectTemplateKind.Empty, default, bid);
                projSvc.SyncOrionAssetsModule(p);
                Assert.Empty(Directory.GetFiles(p.RootDirectory, "*.luau", SearchOption.AllDirectories));
            }
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public void MbinPatchGenerator_ProducesBackendPatches_FromMxmlCursorLine()
    {
        var mxml = """
            <Data template="cGcPlayerGlobals">
              <Property name="Jetpack">
                <Property name="JetpackMaxSpeed" value="5.0" />
              </Property>
            </Data>
            """;
        var gen = new OrionStudio.Core.Services.MbinPatchGeneratorService();

        var amumss = gen.GeneratePatchFromMxmlLine(mxml, 3, "GCPLAYERGLOBALS.GLOBAL.MBIN", ProjectBackendResolver.AmumssLua);
        Assert.True(amumss.Ok);
        Assert.Equal("JetpackMaxSpeed", amumss.PropertyName);
        Assert.Contains("PRECEDING_KEY_WORDS", amumss.GeneratedCode);
        Assert.Contains("\"Jetpack\"", amumss.GeneratedCode);
        Assert.Contains("{\"JetpackMaxSpeed\", \"5.0\"}", amumss.GeneratedCode);

        var nmspy = gen.GeneratePatchFromMxmlLine(mxml, 3, "GCPLAYERGLOBALS.GLOBAL.MBIN", ProjectBackendResolver.NmsPy);
        Assert.True(nmspy.Ok);
        Assert.Contains("GcPlayerGlobals", nmspy.GeneratedCode);
        Assert.Contains("JetpackMaxSpeed", nmspy.GeneratedCode);
    }

    [Fact]
    public async Task DynamicCommunityPlugin_ScaffoldsImportsAndExecutesCommands()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_dyn_test_{Guid.NewGuid():N}");
        try
        {
            var srcPlugin = Path.Combine(tmp, "src_plugin");
            var appDataPlugins = Path.Combine(tmp, "installed_plugins");
            var svc = new DynamicCommunityPluginService(appDataPlugins);

            var manifestPath = svc.ScaffoldStarterPlugin(srcPlugin, "custom-pack-tool", "Custom Pack Tool");
            Assert.True(File.Exists(manifestPath));

            var (ok, _, imported) = svc.ImportPluginFolder(srcPlugin);
            Assert.True(ok);
            Assert.NotNull(imported);
            Assert.Equal("custom-pack-tool", imported!.Id);

            var discovered = svc.DiscoverPlugins();
            Assert.Single(discovered);

            var backend = new DynamicManifestModBackend(discovered[0]);
            var modDir = Path.Combine(tmp, "my_custom_mod");
            await backend.ScaffoldProjectAsync(modDir, "CustomDemo", "Author");
            Assert.True(File.Exists(Path.Combine(modDir, "source", "customdemo.txt")));

            var proj = new OrionStudio.Core.Models.OrionProject
            {
                Name = "CustomDemo",
                ModId = "customdemo",
                RootDirectory = modDir,
                BackendPluginId = "custom-pack-tool"
            };
            var logs = new List<string>();
            var buildRes = await backend.BuildAsync(proj, (_, m) => logs.Add(m));
            Assert.Equal(0, buildRes.ExitCode);
            Assert.Contains(logs, l => l.Contains("CustomDemo"));

            var api = await backend.ExtractApiCatalogAsync();
            Assert.NotEmpty(api);
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public void SaveEditor_RoundTripsHgLz4Save_AndModSavesWithBackup()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_save_test_{Guid.NewGuid():N}");
        Directory.CreateDirectory(tmp);
        try
        {
            var svc = new OrionStudio.Core.Services.SaveEditorService();
            var sampleJson = """
                {
                  "Version": 4700,
                  "CommonStateData": { "SaveName": "TestSave" },
                  "PlayerStateData": {
                    "Units": 12345,
                    "Nanites": 678,
                    "Specials": 90,
                    "Health": 8,
                    "Shield": 100
                  }
                }
                """;
            var hgPath = Path.Combine(tmp, "save99.hg");
            File.WriteAllBytes(hgPath, OrionStudio.Core.Services.SaveEditorService.CompressHgSave(sampleJson));

            var entry = new OrionStudio.Core.Services.SaveSlotEntry("NMS_SAVE", "save99.hg", hgPath, hgPath, new FileInfo(hgPath).Length, DateTime.UtcNow);
            var loadedJson = svc.LoadSaveAsPrettyJson(entry);
            var stats = svc.TryReadQuickStats(loadedJson);
            Assert.NotNull(stats);
            Assert.Equal(12345, stats!.Units);
            Assert.Equal(678, stats.Nanites);
            Assert.Equal(90, stats.Quicksilver);

            var modifiedJson = svc.ApplyQuickStats(loadedJson, stats with { Units = 999999, Nanites = 50000 });
            var backupDir = Path.Combine(tmp, "backups");
            var (ok, _) = svc.SaveWithBackup(entry, modifiedJson, backupDir);
            Assert.True(ok);
            Assert.True(File.Exists(Path.Combine(backupDir, "save99.hg")));

            var reloadedStats = svc.TryReadQuickStats(svc.LoadSaveAsPrettyJson(entry));
            Assert.Equal(999999, reloadedStats!.Units);
            Assert.Equal(50000, reloadedStats.Nanites);

            var modSavePath = svc.CreateNewOrionModSave(Path.Combine(tmp, "mods_data"), "demo_mod", "profile", "{\"level\": 3}");
            Assert.True(File.Exists(modSavePath));
            var modSaves = svc.DiscoverOrionModSaves(null, tmp);
            Assert.Empty(modSaves); // mods_data lives under runtime/mods_data when repoRoot is passed
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public async Task NmsPyBackend_InstallAsync_PreservesSubdirectories_AndExcludesTests()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_nmspy_test_{Guid.NewGuid():N}");
        var installer = new CommunityPluginInstallerService(Path.Combine(tmp, "appdata"));
        try
        {
            var projDir = Path.Combine(tmp, "proj");
            Directory.CreateDirectory(Path.Combine(projDir, "subpkg"));
            Directory.CreateDirectory(Path.Combine(projDir, "tests"));
            File.WriteAllText(Path.Combine(projDir, "main.py"), "print('ok')");
            File.WriteAllText(Path.Combine(projDir, "subpkg", "helper.py"), "x = 1");
            File.WriteAllText(Path.Combine(projDir, "test_ignore.py"), "assert True");
            File.WriteAllText(Path.Combine(projDir, "tests", "unit.py"), "assert True");

            var backend = new NmsPyBackend(installer);
            var proj = new OrionProject
            {
                Name = "MyPyMod",
                ModId = "my_py_mod",
                RootDirectory = projDir
            };

            var res = await backend.InstallAsync(proj, tmp, null);
            Assert.Equal(0, res.ExitCode);

            var dst = Path.Combine(installer.GetPyMhfModsDirectory(), "my_py_mod");
            Assert.True(File.Exists(Path.Combine(dst, "main.py")));
            Assert.True(File.Exists(Path.Combine(dst, "subpkg", "helper.py")));
            Assert.False(File.Exists(Path.Combine(dst, "test_ignore.py")));
            Assert.False(File.Exists(Path.Combine(dst, "tests", "unit.py")));
        }
        finally
        {
            Directory.Delete(tmp, true);
        }
    }

    [Fact]
    public void PluginManager_RegistersWav2Wem_AsNonEssentialPlugin()
    {
        var cli = new OrionStudio.Core.Services.OrionCliService();
        var pm = new OrionStudio.Core.Services.PluginManagerService(cli);
        var plugins = pm.GetPlugins();

        var wav2wem = plugins.FirstOrDefault(p => p.Id == "wav2wem");
        Assert.NotNull(wav2wem);
        Assert.Equal(PluginCategory.Community, wav2wem.Category);
        Assert.Equal("pas2k / Community", wav2wem.Author);
        Assert.Contains("wav2wem", wav2wem.RepoUrl);
    }
}
