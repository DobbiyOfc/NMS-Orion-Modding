using System.Diagnostics;
using System.Reflection;
using System.Text.RegularExpressions;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.Plugins;

public static class ProjectBackendResolver
{
    public const string OrionLuau = "orion-luau";
    public const string NmsPatch = "nms-patch";
    public const string NmsAsset = "nms-asset";
    public const string HybridMod = "orion-hybrid";
    public const string AmumssLua = "amumss-lua";
    public const string NmsPy = "nms-py";

    public static string ResolveBackendId(OrionProject? project, string? rootDir = null)
    {
        if (project is not null && !string.IsNullOrWhiteSpace(project.BackendPluginId) &&
            !string.Equals(project.BackendPluginId, OrionLuau, StringComparison.OrdinalIgnoreCase))
            return project.BackendPluginId;

        var dir = rootDir ?? project?.RootDirectory ?? string.Empty;
        if (string.IsNullOrWhiteSpace(dir) || !Directory.Exists(dir))
            return HybridMod;

        if (Directory.EnumerateFiles(dir, "*.lua", SearchOption.AllDirectories)
            .Any(f => File.ReadAllText(f).Contains("NMS_MOD_DEFINITION_CONTAINER", StringComparison.Ordinal)))
            return AmumssLua;

        if (Directory.EnumerateFiles(dir, "*.py", SearchOption.AllDirectories)
            .Any(f =>
            {
                var t = File.ReadAllText(f);
                return t.Contains("import nmspy", StringComparison.Ordinal) ||
                       t.Contains("from nmspy", StringComparison.Ordinal) ||
                       t.Contains("import pymhf", StringComparison.Ordinal) ||
                       t.Contains("from pymhf", StringComparison.Ordinal);
            }))
            return NmsPy;

        return HybridMod;
    }

    public static IModBackendPlugin? CreateBackend(string backendId, CommunityPluginInstallerService installer)
    {
        switch (backendId.ToLowerInvariant())
        {
            case AmumssLua: return new AmumssLuaBackend(installer);
            case NmsPy: return new NmsPyBackend(installer);
            default:
                var dyn = new DynamicCommunityPluginService(installer.PluginsRoot).FindById(backendId);
                return dyn is not null ? new DynamicManifestModBackend(dyn) : null;
        }
    }
}

internal static class BackendProcessRunner
{
    internal static async Task<CliExecutionResult> RunCmdAsync(string exe, string args, string cwd, Action<LogSeverity, string>? log, CancellationToken ct)
    {
        var sw = Stopwatch.StartNew();
        using var p = Process.Start(new ProcessStartInfo(exe, args)
        {
            WorkingDirectory = cwd,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true
        });
        if (p is null) return new CliExecutionResult(1, "", $"Failed to start {exe}", sw.Elapsed);
        var stdoutTask = p.StandardOutput.ReadToEndAsync(ct);
        var stderrTask = p.StandardError.ReadToEndAsync(ct);
        try
        {
            await Task.WhenAll(stdoutTask, stderrTask);
            await p.WaitForExitAsync(ct);
        }
        catch (OperationCanceledException)
        {
            try { if (!p.HasExited) p.Kill(entireProcessTree: true); } catch { }
            throw;
        }
        var stdout = stdoutTask.Result;
        var stderr = stderrTask.Result;
        if (!string.IsNullOrWhiteSpace(stdout)) log?.Invoke(LogSeverity.Debug, stdout.Trim());
        if (!string.IsNullOrWhiteSpace(stderr)) log?.Invoke(LogSeverity.Error, stderr.Trim());
        return new CliExecutionResult(p.ExitCode, stdout, stderr, sw.Elapsed);
    }
}

public sealed class AmumssLuaBackend(CommunityPluginInstallerService installer) : IModBackendPlugin
{
    public string Id => ProjectBackendResolver.AmumssLua;
    public string DisplayName => "AMUMSS (Lua ModScript)";
    public string PrimaryFileExtension => ".lua";
    public string SyntaxHighlightingName => "Luau";
    public string BuildButtonLabel => "Build AMUMSS .PAK";

    public async Task ScaffoldProjectAsync(string projectDir, string modName, string author, CancellationToken ct = default, ProjectTemplateKind template = ProjectTemplateKind.Example)
    {
        var msDir = Path.Combine(projectDir, "ModScript");
        Directory.CreateDirectory(msDir);
        var safe = Regex.Replace(modName, @"[^A-Za-z0-9_]", "_");
        var luaBody = template switch
        {
            ProjectTemplateKind.Empty => $$"""
                -- {{modName}} (AMUMSS Lua ModScript)
                NMS_MOD_DEFINITION_CONTAINER = {
                    ["MOD_FILENAME"] = "{{safe}}.pak",
                    ["MOD_AUTHOR"] = "{{author}}",
                    ["NMS_VERSION"] = "7.x",
                    ["MODIFICATIONS"] = {}
                }
                """,
            ProjectTemplateKind.TableEditor => $$"""
                -- {{modName}} (AMUMSS Lua Table Editor)
                NMS_MOD_DEFINITION_CONTAINER = {
                    ["MOD_FILENAME"] = "{{safe}}.pak",
                    ["MOD_AUTHOR"] = "{{author}}",
                    ["NMS_VERSION"] = "7.x",
                    ["MODIFICATIONS"] = {
                        {
                            ["MBIN_CHANGE_TABLE"] = {
                                {
                                    ["MBIN_FILE_SOURCE"] = "METADATA/REALITY/TABLES/NMS_REALITY_GCPRODUCTTABLE.MBIN",
                                    ["EXML_CHANGE_TABLE"] = {
                                        {
                                            ["SPECIAL_KEY_WORDS"] = {"ID", "FUEL1"},
                                            ["VALUE_CHANGE_TABLE"] = {
                                                {"StackMultiplier", "5"}
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                """,
            ProjectTemplateKind.AssetReplacement => $$"""
                -- {{modName}} (AMUMSS Lua Asset Replacement via ADD_FILES)
                NMS_MOD_DEFINITION_CONTAINER = {
                    ["MOD_FILENAME"] = "{{safe}}.pak",
                    ["MOD_AUTHOR"] = "{{author}}",
                    ["NMS_VERSION"] = "7.x",
                    ["ADD_FILES"] = {
                        -- Use PCBANKS Browser -> Insert Reference to populate FILE_DESTINATION & EXTERNAL_FILE_SOURCE
                    },
                    ["MODIFICATIONS"] = {}
                }
                """,
            _ => $$"""
                -- {{modName}} (AMUMSS Lua Globals Tweaker)
                NMS_MOD_DEFINITION_CONTAINER = {
                    ["MOD_FILENAME"] = "{{safe}}.pak",
                    ["MOD_AUTHOR"] = "{{author}}",
                    ["NMS_VERSION"] = "7.x",
                    ["MODIFICATIONS"] = {
                        {
                            ["MBIN_CHANGE_TABLE"] = {
                                {
                                    ["MBIN_FILE_SOURCE"] = "GCPLAYERGLOBALS.GLOBAL.MBIN",
                                    ["EXML_CHANGE_TABLE"] = {
                                        {
                                            ["VALUE_CHANGE_TABLE"] = {
                                                {"JetpackMaxSpeed", "10"},
                                                {"JetpackFillRate", "1.5"}
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                """
        };
        await File.WriteAllTextAsync(Path.Combine(msDir, $"{safe}.lua"), luaBody, ct);
    }

    private string ResolveAmumssRoot(string pluginDir)
    {
        var buildMod = Directory.Exists(pluginDir)
            ? Directory.GetFiles(pluginDir, "BUILDMOD.bat", SearchOption.AllDirectories).FirstOrDefault()
            : null;
        return !string.IsNullOrEmpty(buildMod) ? (Path.GetDirectoryName(buildMod) ?? pluginDir) : pluginDir;
    }

    public async Task<CliExecutionResult> BuildAsync(OrionProject project, Action<LogSeverity, string>? log, CancellationToken ct = default)
    {
        var pluginDir = installer.ResolveInstallDir(Id);
        var runner = Path.Combine(pluginDir, "orion_amumss_runner.bat");
        if (!File.Exists(runner))
            return new CliExecutionResult(1, "", "AMUMSS runner not configured. Install/Link AMUMSS in Plugins -> Community Plugins.", TimeSpan.Zero);

        var amumssDir = ResolveAmumssRoot(pluginDir);
        var modScriptDst = Path.Combine(amumssDir, "ModScript");
        Directory.CreateDirectory(modScriptDst);
        foreach (var lua in Directory.EnumerateFiles(project.RootDirectory, "*.lua", SearchOption.AllDirectories))
            File.Copy(lua, Path.Combine(modScriptDst, Path.GetFileName(lua)), overwrite: true);

        log?.Invoke(LogSeverity.Important, "[AMUMSS] Running non-interactive BUILDMOD...");
        return await BackendProcessRunner.RunCmdAsync("cmd.exe", $"/c \"{runner}\"", amumssDir, log, ct);
    }

    public async Task<CliExecutionResult> InstallAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default)
    {
        var buildStartedUtc = DateTime.UtcNow.AddSeconds(-2);
        var res = await BuildAsync(project, log, ct);
        if (res.ExitCode != 0) return res;
        var amumssDir = ResolveAmumssRoot(installer.ResolveInstallDir(Id));
        var createdPaks = Path.Combine(amumssDir, "CreatedModPAKs");
        var modsDir = Path.Combine(nmsGameDir, "GAMEDATA", "MODS");
        Directory.CreateDirectory(modsDir);
        int copiedCount = 0;
        if (Directory.Exists(createdPaks))
        {
            // Only deploy outputs produced during this build or matching the current project name
            foreach (var dir in Directory.GetDirectories(createdPaks))
            {
                var dirName = Path.GetFileName(dir);
                bool matchesProject = dirName.Contains(project.Name, StringComparison.OrdinalIgnoreCase);
                bool recentlyBuilt = Directory.GetLastWriteTimeUtc(dir) >= buildStartedUtc;
                if (!matchesProject && !recentlyBuilt) continue;
                var dstDir = Path.Combine(modsDir, dirName);
                CopyDirectoryRecursive(dir, dstDir);
                copiedCount++;
            }
            foreach (var pak in Directory.GetFiles(createdPaks, "*.pak"))
            {
                var pakName = Path.GetFileName(pak);
                bool matchesProject = pakName.Contains(project.Name, StringComparison.OrdinalIgnoreCase);
                bool recentlyBuilt = File.GetLastWriteTimeUtc(pak) >= buildStartedUtc;
                if (!matchesProject && !recentlyBuilt) continue;
                File.Copy(pak, Path.Combine(modsDir, pakName), overwrite: true);
                copiedCount++;
            }
        }
        log?.Invoke(LogSeverity.Success, $"[AMUMSS] Installed {copiedCount} output(s) to {modsDir}");
        return res;
    }

    private static void CopyDirectoryRecursive(string srcDir, string dstDir)
    {
        Directory.CreateDirectory(dstDir);
        foreach (var file in Directory.GetFiles(srcDir))
            File.Copy(file, Path.Combine(dstDir, Path.GetFileName(file)), overwrite: true);
        foreach (var sub in Directory.GetDirectories(srcDir))
            CopyDirectoryRecursive(sub, Path.Combine(dstDir, Path.GetFileName(sub)));
    }

    public Task<CliExecutionResult> LaunchAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default)
        => InstallAsync(project, nmsGameDir, log, ct);

    public string GenerateAssetSnippet(FileMetadataInfo asset, OrionProject? project)
        => $"\n-- AMUMSS Asset Reference ({asset.EngineClass})\n-- Add inside NMS_MOD_DEFINITION_CONTAINER[\"ADD_FILES\"]:\n{{\n    [\"FILE_DESTINATION\"] = \"{asset.NmsVPath}\",\n    [\"EXTERNAL_FILE_SOURCE\"] = [[{asset.FullPath}]],\n}},\n";

    public Task<List<ApiNamespaceItem>> ExtractApiCatalogAsync(CancellationToken ct = default)
    {
        return Task.FromResult(new List<ApiNamespaceItem>
        {
            new() { Namespace = "AMUMSS", Signature = "NMS_MOD_DEFINITION_CONTAINER", Snippet = "NMS_MOD_DEFINITION_CONTAINER = {\n    [\"MOD_FILENAME\"] = \"MyMod.pak\",\n    [\"MODIFICATIONS\"] = {}\n}" },
            new() { Namespace = "AMUMSS", Signature = "MBIN_CHANGE_TABLE", Snippet = "[\"MBIN_CHANGE_TABLE\"] = {\n    { [\"MBIN_FILE_SOURCE\"] = \"...\", [\"EXML_CHANGE_TABLE\"] = {} }\n}" },
            new() { Namespace = "AMUMSS", Signature = "EXML_CHANGE_TABLE", Snippet = "[\"EXML_CHANGE_TABLE\"] = {\n    { [\"VALUE_CHANGE_TABLE\"] = { {\"Key\", \"Value\"} } }\n}" },
            new() { Namespace = "AMUMSS", Signature = "PRECEDING_KEY_WORDS", Snippet = "[\"PRECEDING_KEY_WORDS\"] = {\"Property\"}" },
            new() { Namespace = "AMUMSS", Signature = "ADD_FILES", Snippet = "[\"ADD_FILES\"] = {\n    { [\"FILE_DESTINATION\"] = \"MODELS/...\", [\"EXTERNAL_FILE_SOURCE\"] = [[...]] }\n}" }
        });
    }
}

public sealed class NmsPyBackend(CommunityPluginInstallerService installer) : IModBackendPlugin
{
    public string Id => ProjectBackendResolver.NmsPy;
    public string DisplayName => "NMS.py (Python Modding)";
    public string PrimaryFileExtension => ".py";
    public string SyntaxHighlightingName => "Python";
    public string BuildButtonLabel => "Sync NMS.py Mod";

    public async Task ScaffoldProjectAsync(string projectDir, string modName, string author, CancellationToken ct = default, ProjectTemplateKind template = ProjectTemplateKind.Example)
    {
        var safe = Regex.Replace(modName, @"[^A-Za-z0-9_]", "_");
        var stem = safe.ToLowerInvariant();
        var srcDir = Path.Combine(projectDir, "source");
        Directory.CreateDirectory(srcDir);

        if (template == ProjectTemplateKind.Empty)
        {
            await File.WriteAllTextAsync(Path.Combine(srcDir, $"{stem}.py"), $"""
                # {modName} by {author}
                from pymhf import Mod


                class {safe}(Mod):
                    __author__ = "{author}"
                    __description__ = "{modName}"
                    __version__ = "1.0.0"
                """, ct);
            return;
        }

        var pyBody = template switch
        {
            ProjectTemplateKind.GuiMenuMod => $$"""
                # {{modName}} by {{author}} (NMS.py + pyMHF GUI Menu Mod)
                from pymhf import Mod
                from pymhf.gui.decorators import gui_button, gui_variable


                def compute_boosted_jetpack_speed(base_speed: float, multiplier: float = 1.5) -> float:
                    if base_speed < 0 or multiplier <= 0:
                        raise ValueError("base_speed must be >= 0 and multiplier > 0")
                    return round(base_speed * multiplier, 2)


                class {{safe}}(Mod):
                    __author__ = "{{author}}"
                    __description__ = "{{modName}} (GUI Controls)"
                    __version__ = "1.0.0"

                    def __init__(self):
                        super().__init__()
                        self._multiplier = 1.5
                        self.tick_count = 0

                    @property
                    @gui_variable.FLOAT("Jetpack Multiplier", is_slider=True, min_value=0.5, max_value=5.0)
                    def multiplier(self) -> float:
                        return self._multiplier

                    @multiplier.setter
                    def multiplier(self, value: float):
                        self._multiplier = float(value)

                    @gui_button("Test Jetpack Calculation")
                    def on_hello(self):
                        result = compute_boosted_jetpack_speed(10.0, self._multiplier)
                        print(f"[{{safe}}] Boosted speed ({self._multiplier}x): {result}")
                        return result

                    def on_main_loop(self):
                        self.tick_count += 1
                """,
            ProjectTemplateKind.RuntimeHookMod => $$"""
                # {{modName}} by {{author}} (NMS.py Runtime Hook Mod)
                from pymhf import Mod
                from pymhf.gui.decorators import gui_button
                from nmspy.decorators import main_loop


                def compute_boosted_jetpack_speed(base_speed: float, multiplier: float = 1.5) -> float:
                    return round(base_speed * multiplier, 2)


                class {{safe}}(Mod):
                    __author__ = "{{author}}"
                    __description__ = "{{modName}} (Main Loop Hook)"
                    __version__ = "1.0.0"

                    def __init__(self):
                        super().__init__()
                        self.tick_count = 0

                    @gui_button("Print Hook Status")
                    def on_hello(self):
                        print(f"[{{safe}}] Hooked ticks so far: {self.tick_count}")
                        return compute_boosted_jetpack_speed(10.0, 1.5)

                    @main_loop.before
                    def on_main_loop(self):
                        self.tick_count += 1
                        if self.tick_count == 1:
                            print("[{{safe}}] First game loop tick hooked via nmspy!")
                """,
            _ => $$"""
                # {{modName}} by {{author}} (NMS.py + pyMHF Example Mod)
                from pymhf import Mod
                from pymhf.gui.decorators import gui_button
                from nmspy.decorators import main_loop


                def compute_boosted_jetpack_speed(base_speed: float, multiplier: float = 1.5) -> float:
                    if base_speed < 0 or multiplier <= 0:
                        raise ValueError("base_speed must be >= 0 and multiplier > 0")
                    return round(base_speed * multiplier, 2)


                class {{safe}}(Mod):
                    __author__ = "{{author}}"
                    __description__ = "{{modName}}"
                    __version__ = "1.0.0"

                    def __init__(self):
                        super().__init__()
                        self.tick_count = 0

                    @gui_button("Test Jetpack Calculation")
                    def on_hello(self):
                        result = compute_boosted_jetpack_speed(10.0, 1.5)
                        print(f"[{{safe}}] Boosted speed: {result}")
                        return result

                    @main_loop.before
                    def on_main_loop(self):
                        self.tick_count += 1
                        if self.tick_count == 1:
                            print("[{{safe}}] First game loop tick hooked via nmspy!")
                """
        };
        await File.WriteAllTextAsync(Path.Combine(srcDir, $"{stem}.py"), pyBody, ct);

        var testsDir = Path.Combine(projectDir, "tests");
        Directory.CreateDirectory(testsDir);
        await File.WriteAllTextAsync(Path.Combine(testsDir, $"test_{stem}.py"), $$"""
            import sys
            import types
            import unittest
            from pathlib import Path

            if "pymhf" not in sys.modules:
                class _Mod:
                    pass
                def _dec(*a, **k):
                    return a[0] if len(a) == 1 and callable(a[0]) and not k else (lambda fn: fn)
                class _Hook:
                    before = staticmethod(_dec)
                    after = staticmethod(_dec)
                sys.modules["pymhf"] = types.SimpleNamespace(Mod=_Mod)
                sys.modules["pymhf.gui"] = types.SimpleNamespace()
                sys.modules["pymhf.gui.decorators"] = types.SimpleNamespace(gui_button=_dec)
                sys.modules["nmspy"] = types.SimpleNamespace(main_loop=_Hook())
                sys.modules["nmspy.decorators"] = types.SimpleNamespace(main_loop=_Hook())

            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
            import {{stem}}


            class Test{{safe}}(unittest.TestCase):
                def test_jetpack_calc(self):
                    self.assertEqual({{stem}}.compute_boosted_jetpack_speed(10.0, 1.5), 15.0)

                def test_mod_hooks(self):
                    m = {{stem}}.{{safe}}()
                    self.assertEqual(m.on_hello(), 15.0)
                    m.on_main_loop()
                    self.assertEqual(m.tick_count, 1)


            if __name__ == "__main__":
                unittest.main()
            """, ct);
    }

    public async Task<CliExecutionResult> BuildAsync(OrionProject project, Action<LogSeverity, string>? log, CancellationToken ct = default)
    {
        var py = installer.FindPythonExecutable();
        if (string.IsNullOrEmpty(py))
            return new CliExecutionResult(1, "", "Python not found. Install NMS.py via Plugins -> Community Plugins.", TimeSpan.Zero);
        var pyFiles = Directory.EnumerateFiles(project.RootDirectory, "*.py", SearchOption.AllDirectories).ToList();
        log?.Invoke(LogSeverity.Important, $"[NMS.py] Compiling {pyFiles.Count} Python file(s) with compileall...");
        var res = await BackendProcessRunner.RunCmdAsync(py, $"-m compileall -f -q \"{project.RootDirectory}\"", project.RootDirectory, log, ct);
        if (res.ExitCode == 0)
            log?.Invoke(LogSeverity.Success, $"[NMS.py] Compiled & validated {pyFiles.Count} Python mod file(s).");
        return res;
    }

    public async Task<CliExecutionResult> InstallAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default)
    {
        var modsRoot = installer.GetPyMhfModsDirectory();
        var modsDst = Path.Combine(modsRoot, project.ModId);
        Directory.CreateDirectory(modsDst);
        int copied = 0;
        foreach (var f in Directory.EnumerateFiles(project.RootDirectory, "*.py", SearchOption.AllDirectories))
        {
            var fn = Path.GetFileName(f);
            var rel = Path.GetRelativePath(project.RootDirectory, f);
            // Skip unit test files so mock stubs are never loaded into NMS.exe
            if (fn.StartsWith("test_", StringComparison.OrdinalIgnoreCase) ||
                fn.EndsWith("_test.py", StringComparison.OrdinalIgnoreCase) ||
                rel.StartsWith("tests" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                continue;
            var dstPath = Path.Combine(modsDst, rel);
            var dstDir = Path.GetDirectoryName(dstPath);
            if (!string.IsNullOrEmpty(dstDir))
                Directory.CreateDirectory(dstDir);
            File.Copy(f, dstPath, overwrite: true);
            copied++;
        }
        log?.Invoke(LogSeverity.Success, $"[NMS.py] Synced {copied} Python mod file(s) -> {modsDst}");
        await Task.CompletedTask;
        return new CliExecutionResult(0, modsDst, "", TimeSpan.Zero);
    }

    public async Task<CliExecutionResult> LaunchAsync(OrionProject project, string nmsGameDir, Action<LogSeverity, string>? log, CancellationToken ct = default)
    {
        await InstallAsync(project, nmsGameDir, log, ct);
        var py = installer.FindPythonExecutable();
        var launcher = Path.Combine(installer.ResolveInstallDir(Id), "orion_nmspy_launcher.py");
        if (string.IsNullOrEmpty(py) || !File.Exists(launcher))
            return new CliExecutionResult(1, "", "NMS.py launcher not ready.", TimeSpan.Zero);

        log?.Invoke(LogSeverity.Important, "[NMS.py] Launching pyMHF console window (nmspy)...");
        // pyMHF requires an attached Windows console (prompt_toolkit/Win32Output + live log viewer)
        // and stays running until NMS.exe exits, so launch it detached with UseShellExecute = true.
        var psi = new ProcessStartInfo(py, $"\"{launcher}\"")
        {
            WorkingDirectory = installer.ResolveInstallDir(Id),
            UseShellExecute = true,
            CreateNoWindow = false
        };
        var proc = Process.Start(psi);
        if (proc is null)
            return new CliExecutionResult(1, "", "Failed to start pyMHF console.", TimeSpan.Zero);

        log?.Invoke(LogSeverity.Success, $"[NMS.py] pyMHF started (PID {proc.Id}). Check the pyMHF console window for live mod logs.");
        return new CliExecutionResult(0, $"PID {proc.Id}", "", TimeSpan.Zero);
    }

    public string GenerateAssetSnippet(FileMetadataInfo asset, OrionProject? project)
        => $"\n# NMS.py Asset Reference ({asset.EngineClass})\n{Regex.Replace(asset.FileName, @"[^A-Za-z0-9_]", "_").ToUpperInvariant()}_VPATH = \"{asset.NmsVPath}\"\n";

    public Task<List<ApiNamespaceItem>> ExtractApiCatalogAsync(CancellationToken ct = default)
    {
        var items = new List<ApiNamespaceItem>
        {
            new() { Namespace = "pymhf", Signature = "class MyMod(Mod)", Snippet = "class MyMod(Mod):\n    __author__ = \"Dev\"\n" },
            new() { Namespace = "pymhf.gui", Signature = "@gui_button(label)", Snippet = "@gui_button(\"Run\")\ndef on_run(self):\n    pass" },
            new() { Namespace = "nmspy", Signature = "@main_loop.before", Snippet = "@main_loop.before\ndef on_tick(self):\n    pass" }
        };
        var pluginDir = installer.ResolveInstallDir(Id);
        if (Directory.Exists(pluginDir))
        {
            foreach (var pyFile in Directory.EnumerateFiles(pluginDir, "*.py", SearchOption.AllDirectories).Take(40))
            {
                var content = File.ReadAllText(pyFile);
                foreach (Match m in Regex.Matches(content, @"^(?:class|def)\s+([A-Za-z_][A-Za-z0-9_]*)", RegexOptions.Multiline))
                {
                    items.Add(new ApiNamespaceItem
                    {
                        Namespace = Path.GetFileNameWithoutExtension(pyFile),
                        Signature = m.Groups[1].Value,
                        Snippet = m.Groups[1].Value
                    });
                    if (items.Count >= 180) break;
                }
                if (items.Count >= 180) break;
            }
        }
        return Task.FromResult(items);
    }
}
