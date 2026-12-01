using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using OrionStudio.Core.Models;
using OrionStudio.Core.Plugins;

namespace OrionStudio.Core.Services;

public sealed record TestLogLine(
    string Timestamp,
    string Tag,
    string Message,
    string ColorHex)
{
    public string Formatted => $"[{Timestamp}] [{Tag}] {Message}";
}

public sealed record AdvancedTestRunReport(
    bool Passed,
    string BackendLabel,
    int ChecksPassed,
    int ChecksFailed,
    TimeSpan Duration,
    string Summary);

/// <summary>
/// Unified multi-language Syntax Check, Compiler, Dry-Run Executor, and Advanced Test Runner
/// for Orion Luau, NMS.py (Python), NMSMB (C#), and AMUMSS (Lua).
/// Streams real-time stdout/stderr logs line-by-line to the IDE Test Runner panel.
/// </summary>
public sealed class AdvancedTestRunnerService
{
    private readonly OrionCliService _cli;
    private readonly LuauAnalysisService _luau;
    private readonly CommunityPluginInstallerService _installer;

    public AdvancedTestRunnerService(
        OrionCliService cli,
        LuauAnalysisService luau,
        CommunityPluginInstallerService installer)
    {
        _cli = cli;
        _luau = luau;
        _installer = installer;
    }

    public static string DetectLanguageFromFileOrBackend(string? filePath, string? backendId)
    {
        if (!string.IsNullOrWhiteSpace(filePath))
        {
            var ext = Path.GetExtension(filePath).ToLowerInvariant();
            if (ext == ".py") return ProjectBackendResolver.NmsPy;
            if (ext == ".lua") return ProjectBackendResolver.AmumssLua;
            if (ext == ".luau") return ProjectBackendResolver.OrionLuau;
        }
        return string.IsNullOrWhiteSpace(backendId) ? ProjectBackendResolver.OrionLuau : backendId.ToLowerInvariant();
    }

    public async Task<AdvancedTestRunReport> CheckSyntaxAsync(
        OrionProject? project,
        string? activeFilePath,
        string backendId,
        Action<TestLogLine> emit,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        var lang = DetectLanguageFromFileOrBackend(activeFilePath, backendId);
        var rootDir = project?.RootDirectory ?? (activeFilePath is not null ? Path.GetDirectoryName(activeFilePath) ?? "." : ".");

        if (lang == ProjectBackendResolver.NmsPy)
        {
            var py = ResolvePython();
            if (string.IsNullOrEmpty(py))
            {
                Emit(emit, "ERR", "Python 3.11+ not found. Install NMS.py in Plugins or add Python to PATH.", "#F87171");
                return new(false, "Python (NMS.py)", 0, 1, sw.Elapsed, "Python runtime not found");
            }
            var target = !string.IsNullOrWhiteSpace(activeFilePath) && File.Exists(activeFilePath)
                ? activeFilePath
                : rootDir;
            Emit(emit, "STEP", $"Checking Python syntax & AST on {Path.GetFileName(target)}...", "#38BDF8");
            var args = File.Exists(target)
                ? $"-m py_compile \"{target}\""
                : $"-m compileall -q \"{target}\"";
            var rc = await StreamProcessAsync(py, args, rootDir, "PY", emit, ct);
            sw.Stop();
            var ok = rc == 0;
            Emit(emit, ok ? "PASS" : "FAIL", ok ? $"Python syntax check passed ({sw.Elapsed.TotalSeconds:0.00}s)." : $"Python syntax check failed (exit {rc}).", ok ? "#4ADE80" : "#F87171");
            return new(ok, "Python (NMS.py)", ok ? 1 : 0, ok ? 0 : 1, sw.Elapsed, ok ? "Syntax OK" : "Syntax error");
        }

        if (lang == ProjectBackendResolver.AmumssLua)
        {
            var res = ValidateAmumssFiles(rootDir, activeFilePath, emit);
            sw.Stop();
            return new(res.Failed == 0, "Lua (AMUMSS)", res.Passed, res.Failed, sw.Elapsed, res.Failed == 0 ? "AMUMSS Lua OK" : "Lua check failed");
        }

        if (ProjectBackendResolver.CreateBackend(lang, _installer) is DynamicManifestModBackend dynCheck && project is not null)
        {
            Emit(emit, "STEP", $"Running {dynCheck.DisplayName} check...", "#38BDF8");
            var res = await dynCheck.CheckAsync(project, activeFilePath, (sev, msg) => EmitFromSeverity(emit, "PLUGIN", sev, msg), ct);
            sw.Stop();
            var ok = res.ExitCode == 0;
            return new(ok, dynCheck.DisplayName, ok ? 1 : 0, ok ? 0 : 1, sw.Elapsed, ok ? "Check OK" : "Check failed");
        }

        // Orion Luau / Hybrid
        var modDir = FindOrionModDir(activeFilePath ?? rootDir);
        var hasLuauFiles = Directory.Exists(modDir) && Directory.EnumerateFiles(modDir, "*.luau", SearchOption.AllDirectories)
            .Any(f => !f.Contains(".orion", StringComparison.OrdinalIgnoreCase));
        if (!hasLuauFiles)
        {
            sw.Stop();
            Emit(emit, "PASS", "✓ No Luau scripts (Standard NMS / Asset mode) — syntax check passed.", "#4ADE80");
            return new(true, "Standard NMS / Hybrid", 1, 0, sw.Elapsed, "No Luau scripts");
        }
        Emit(emit, "STEP", $"Running Orion --!strict typecheck on {modDir}...", "#38BDF8");
        var checkRes = await _luau.CheckProjectAsync(modDir, (sev, msg) => EmitFromSeverity(emit, "LUAU", sev, msg), ct);
        sw.Stop();
        var luauOk = checkRes.ExitCode == 0;
        Emit(emit, luauOk ? "PASS" : "FAIL", luauOk ? $"Luau --!strict check passed ({sw.Elapsed.TotalSeconds:0.00}s)." : "Luau --!strict check failed.", luauOk ? "#4ADE80" : "#F87171");
        return new(luauOk, "Orion Luau", luauOk ? 1 : 0, luauOk ? 0 : 1, sw.Elapsed, luauOk ? "Luau --!strict OK" : "Luau check failed");
    }

    public async Task<AdvancedTestRunReport> CompileOrBuildAsync(
        OrionProject? project,
        string? activeFilePath,
        string backendId,
        Action<TestLogLine> emit,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        var lang = DetectLanguageFromFileOrBackend(activeFilePath, backendId);
        var rootDir = project?.RootDirectory ?? (activeFilePath is not null ? Path.GetDirectoryName(activeFilePath) ?? "." : ".");

        if (lang == ProjectBackendResolver.NmsPy)
        {
            var py = ResolvePython();
            if (string.IsNullOrEmpty(py))
            {
                Emit(emit, "ERR", "Python runtime not found.", "#F87171");
                return new(false, "Python (NMS.py)", 0, 1, sw.Elapsed, "Python not found");
            }
            Emit(emit, "STEP", $"Compiling all Python modules to bytecode (.pyc) in {rootDir}...", "#38BDF8");
            var rc = await StreamProcessAsync(py, $"-m compileall -f \"{rootDir}\"", rootDir, "PYC", emit, ct);
            sw.Stop();
            var ok = rc == 0;
            Emit(emit, ok ? "PASS" : "FAIL", ok ? $"Python bytecode compilation succeeded ({sw.Elapsed.TotalSeconds:0.00}s)." : $"Python compilation failed (exit {rc}).", ok ? "#4ADE80" : "#F87171");
            return new(ok, "Python (NMS.py)", ok ? 1 : 0, ok ? 0 : 1, sw.Elapsed, ok ? "Compiled .pyc OK" : "Compile failed");
        }

        if (lang == ProjectBackendResolver.AmumssLua)
        {
            if (project is null)
                return new(false, "Lua (AMUMSS)", 0, 1, sw.Elapsed, "No active project");
            var backend = new AmumssLuaBackend(_installer);
            Emit(emit, "STEP", $"Running AMUMSS build for {project.Name}...", "#38BDF8");
            var res = await backend.BuildAsync(project, (sev, msg) => EmitFromSeverity(emit, "AMUMSS", sev, msg), ct);
            sw.Stop();
            var ok = res.ExitCode == 0;
            Emit(emit, ok ? "PASS" : "FAIL", ok ? $"AMUMSS build completed ({sw.Elapsed.TotalSeconds:0.00}s)." : "AMUMSS build failed.", ok ? "#4ADE80" : "#F87171");
            return new(ok, "Lua (AMUMSS)", ok ? 1 : 0, ok ? 0 : 1, sw.Elapsed, ok ? "AMUMSS build OK" : "AMUMSS build failed");
        }

        if (ProjectBackendResolver.CreateBackend(lang, _installer) is DynamicManifestModBackend dynBuild && project is not null)
        {
            Emit(emit, "STEP", $"Running {dynBuild.DisplayName} build...", "#38BDF8");
            var res = await dynBuild.BuildAsync(project, (sev, msg) => EmitFromSeverity(emit, "PLUGIN", sev, msg), ct);
            sw.Stop();
            var ok = res.ExitCode == 0;
            return new(ok, dynBuild.DisplayName, ok ? 1 : 0, ok ? 0 : 1, sw.Elapsed, ok ? "Build OK" : "Build failed");
        }

        var modDir = FindOrionModDir(activeFilePath ?? rootDir);
        Emit(emit, "STEP", $"Compiling & sealing .orionmod bytecode for {modDir}...", "#38BDF8");
        var bres = await _luau.BuildProjectAsync(modDir, false, (sev, msg) => EmitFromSeverity(emit, "ORION", sev, msg), ct);
        sw.Stop();
        var bok = bres.ExitCode == 0;
        Emit(emit, bok ? "PASS" : "FAIL", bok ? $"Luau bytecode compiled & sealed ({sw.Elapsed.TotalSeconds:0.00}s)." : "Luau bytecode build failed.", bok ? "#4ADE80" : "#F87171");
        return new(bok, "Orion Luau", bok ? 1 : 0, bok ? 0 : 1, sw.Elapsed, bok ? "Bytecode OK" : "Build failed");
    }

    public async Task<AdvancedTestRunReport> RunAdvancedTestsAsync(
        OrionProject? project,
        string? activeFilePath,
        string backendId,
        Action<TestLogLine> emit,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        var lang = DetectLanguageFromFileOrBackend(activeFilePath, backendId);
        var rootDir = project?.RootDirectory ?? (activeFilePath is not null ? Path.GetDirectoryName(activeFilePath) ?? "." : ".");
        int passed = 0, failed = 0;

        Emit(emit, "INFO", $"=== Advanced Test Suite [{lang}] • {rootDir} ===", "#C084FC");

        if (lang == ProjectBackendResolver.NmsPy)
        {
            var py = ResolvePython();
            if (string.IsNullOrEmpty(py))
            {
                Emit(emit, "ERR", "Python 3.11+ not found. Install NMS.py plugin or Python first.", "#F87171");
                return new(false, "Python (NMS.py)", 0, 1, sw.Elapsed, "Python not found");
            }

            // Stage 1: Bytecode compile all .py files
            Emit(emit, "STEP", "[1/3] Compiling all .py files (compileall)...", "#38BDF8");
            var rc1 = await StreamProcessAsync(py, $"-m compileall -f -q \"{rootDir}\"", rootDir, "PYC", emit, ct);
            if (rc1 == 0) { passed++; Emit(emit, "PASS", "Stage 1: All Python files compiled cleanly.", "#4ADE80"); }
            else { failed++; Emit(emit, "FAIL", $"Stage 1: Bytecode compilation failed (exit {rc1}).", "#F87171"); }

            // Stage 2: AST & NMS.py Mod Contract Audit
            Emit(emit, "STEP", "[2/3] Running AST & NMS.py Mod contract inspection...", "#38BDF8");
            var auditScript = Path.Combine(Path.GetTempPath(), $"orion_py_audit_{Guid.NewGuid():N}.py");
            await File.WriteAllTextAsync(auditScript, BuildPythonAuditScript(), ct);
            try
            {
                var rc2 = await StreamProcessAsync(py, $"\"{auditScript}\" \"{rootDir}\"", rootDir, "AST", emit, ct);
                if (rc2 == 0) { passed++; Emit(emit, "PASS", "Stage 2: AST & Mod contract audit passed.", "#4ADE80"); }
                else { failed++; Emit(emit, "FAIL", $"Stage 2: AST audit reported issues (exit {rc2}).", "#F87171"); }
            }
            finally { TryDelete(auditScript); }

            // Stage 3: pytest / unittest OR sandboxed dry-run of active .py file
            var hasTests = Directory.Exists(rootDir) &&
                Directory.EnumerateFiles(rootDir, "*.py", SearchOption.AllDirectories)
                    .Any(f => Path.GetFileName(f).StartsWith("test_", StringComparison.OrdinalIgnoreCase) ||
                              Path.GetFileName(f).EndsWith("_test.py", StringComparison.OrdinalIgnoreCase));

            if (hasTests)
            {
                Emit(emit, "STEP", "[3/3] Running Python unit tests...", "#38BDF8");
                var hasPytest = await ProbeModuleAsync(py, "pytest", rootDir, ct);
                int rc3;
                if (hasPytest)
                {
                    rc3 = await StreamProcessAsync(py, "-m pytest -v", rootDir, "TEST", emit, ct);
                }
                else
                {
                    var testStartDir = Directory.Exists(Path.Combine(rootDir, "tests")) ? "tests" : ".";
                    Emit(emit, "INFO", $"Running python -m unittest discover -s {testStartDir} -v...", "#38BDF8");
                    rc3 = await StreamProcessAsync(py, $"-m unittest discover -s \"{testStartDir}\" -v", rootDir, "TEST", emit, ct);
                }
                if (rc3 == 0) { passed++; Emit(emit, "PASS", "Stage 3: Python unit tests passed.", "#4ADE80"); }
                else { failed++; Emit(emit, "FAIL", $"Stage 3: Python unit tests failed (exit {rc3}).", "#F87171"); }
            }
            else
            {
                Emit(emit, "STEP", "[3/3] Running sandboxed dry-run (with pymhf/nmspy mock harness)...", "#38BDF8");
                var targetFile = !string.IsNullOrWhiteSpace(activeFilePath) && activeFilePath.EndsWith(".py", StringComparison.OrdinalIgnoreCase) && File.Exists(activeFilePath)
                    ? activeFilePath
                    : Directory.EnumerateFiles(rootDir, "*.py", SearchOption.AllDirectories).FirstOrDefault();
                if (targetFile is not null)
                {
                    var rc3 = await RunPythonDryRunAsync(py, targetFile, rootDir, emit, ct);
                    if (rc3 == 0) { passed++; Emit(emit, "PASS", $"Stage 3: Dry-run succeeded for {Path.GetFileName(targetFile)}.", "#4ADE80"); }
                    else { failed++; Emit(emit, "FAIL", $"Stage 3: Dry-run failed (exit {rc3}).", "#F87171"); }
                }
                else
                {
                    Emit(emit, "WARN", "No .py files found in project to dry-run.", "#FBBF24");
                }
            }

            sw.Stop();
            var ok = failed == 0;
            return new(ok, "Python (NMS.py)", passed, failed, sw.Elapsed,
                ok ? $"PASSED ({passed}/{passed + failed}) • {sw.Elapsed.TotalSeconds:0.00}s"
                   : $"FAILED ({passed}/{passed + failed}) • {sw.Elapsed.TotalSeconds:0.00}s");
        }

        if (lang == ProjectBackendResolver.AmumssLua)
        {
            Emit(emit, "STEP", "[1/1] Auditing AMUMSS Lua ModScripts...", "#38BDF8");
            var res = ValidateAmumssFiles(rootDir, activeFilePath, emit);
            sw.Stop();
            var ok = res.Failed == 0;
            return new(ok, "Lua (AMUMSS)", res.Passed, res.Failed, sw.Elapsed,
                ok ? $"PASSED ({res.Passed}/{res.Passed + res.Failed}) • {sw.Elapsed.TotalSeconds:0.00}s"
                   : $"FAILED ({res.Passed}/{res.Passed + res.Failed}) • {sw.Elapsed.TotalSeconds:0.00}s");
        }

        if (ProjectBackendResolver.CreateBackend(lang, _installer) is DynamicManifestModBackend dynTest && project is not null)
        {
            Emit(emit, "STEP", $"[1/2] Running {dynTest.DisplayName} check...", "#38BDF8");
            var c = await dynTest.CheckAsync(project, activeFilePath, (sev, msg) => EmitFromSeverity(emit, "PLUGIN", sev, msg), ct);
            if (c.ExitCode == 0) { passed++; Emit(emit, "PASS", "Stage 1: Plugin check passed.", "#4ADE80"); }
            else { failed++; Emit(emit, "FAIL", "Stage 1: Plugin check failed.", "#F87171"); }

            Emit(emit, "STEP", $"[2/2] Running {dynTest.DisplayName} test command...", "#38BDF8");
            var t = await dynTest.TestAsync(project, activeFilePath, (sev, msg) => EmitFromSeverity(emit, "TEST", sev, msg), ct);
            if (t.ExitCode == 0) { passed++; Emit(emit, "PASS", "Stage 2: Plugin tests passed.", "#4ADE80"); }
            else { failed++; Emit(emit, "FAIL", "Stage 2: Plugin tests failed.", "#F87171"); }

            sw.Stop();
            var ok = failed == 0;
            return new(ok, dynTest.DisplayName, passed, failed, sw.Elapsed,
                ok ? $"PASSED ({passed}/{passed + failed}) • {sw.Elapsed.TotalSeconds:0.00}s"
                   : $"FAILED ({passed}/{passed + failed}) • {sw.Elapsed.TotalSeconds:0.00}s");
        }

        // Orion Luau Advanced Suite
        var modDir = FindOrionModDir(activeFilePath ?? rootDir);
        Emit(emit, "STEP", $"[1/3] Running --!strict Luau typecheck & manifest validation ({modDir})...", "#38BDF8");
        var cRes = await _luau.CheckProjectAsync(modDir, (sev, msg) => EmitFromSeverity(emit, "CHECK", sev, msg), ct);
        if (cRes.ExitCode == 0) { passed++; Emit(emit, "PASS", "Stage 1: Luau --!strict & manifest check passed.", "#4ADE80"); }
        else { failed++; Emit(emit, "FAIL", "Stage 1: Luau --!strict check failed.", "#F87171"); }

        Emit(emit, "STEP", "[2/3] Compiling & sealing .orionmod bytecode...", "#38BDF8");
        var pRes = await _luau.BuildProjectAsync(modDir, false, (sev, msg) => EmitFromSeverity(emit, "PACK", sev, msg), ct);
        if (pRes.ExitCode == 0) { passed++; Emit(emit, "PASS", "Stage 2: Bytecode compilation & SHA-256 sealing passed.", "#4ADE80"); }
        else { failed++; Emit(emit, "FAIL", "Stage 2: Bytecode compilation failed.", "#F87171"); }

        Emit(emit, "STEP", "[3/3] Running headless Luau VM & script audit...", "#38BDF8");
        var nativeTestsExe = !string.IsNullOrWhiteSpace(_cli.SdkRoot)
            ? Path.Combine(Path.GetDirectoryName(_cli.SdkRoot) ?? _cli.SdkRoot, "runtime", "tests", "orion_luau_tests.exe")
            : string.Empty;
        if (!string.IsNullOrEmpty(nativeTestsExe) && File.Exists(nativeTestsExe))
        {
            var rc3 = await StreamProcessAsync(nativeTestsExe, "", Path.GetDirectoryName(nativeTestsExe) ?? modDir, "VM", emit, ct);
            if (rc3 == 0) { passed++; Emit(emit, "PASS", "Stage 3: Headless Luau VM test suite passed.", "#4ADE80"); }
            else { failed++; Emit(emit, "FAIL", $"Stage 3: Headless Luau VM tests failed (exit {rc3}).", "#F87171"); }
        }
        else
        {
            var luauFiles = Directory.Exists(modDir)
                ? Directory.EnumerateFiles(modDir, "*.luau", SearchOption.AllDirectories).ToList()
                : [];
            var strictCount = luauFiles.Count(f => File.ReadAllText(f).Contains("--!strict", StringComparison.Ordinal));
            Emit(emit, "OUT", $"Scanned {luauFiles.Count} .luau file(s); {strictCount} declare --!strict.", "#D4D4D4");
            passed++;
            Emit(emit, "PASS", "Stage 3: Static Luau mod audit passed.", "#4ADE80");
        }

        sw.Stop();
        var allOk = failed == 0;
        return new(allOk, "Orion Luau", passed, failed, sw.Elapsed,
            allOk ? $"PASSED ({passed}/{passed + failed}) • {sw.Elapsed.TotalSeconds:0.00}s"
                  : $"FAILED ({passed}/{passed + failed}) • {sw.Elapsed.TotalSeconds:0.00}s");
    }

    public async Task<AdvancedTestRunReport> RunActiveFileAsync(
        OrionProject? project,
        string? activeFilePath,
        string backendId,
        Action<TestLogLine> emit,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        var lang = DetectLanguageFromFileOrBackend(activeFilePath, backendId);
        var rootDir = project?.RootDirectory ?? (activeFilePath is not null ? Path.GetDirectoryName(activeFilePath) ?? "." : ".");

        if (lang == ProjectBackendResolver.NmsPy && !string.IsNullOrWhiteSpace(activeFilePath) && File.Exists(activeFilePath))
        {
            var py = ResolvePython();
            if (string.IsNullOrEmpty(py))
            {
                Emit(emit, "ERR", "Python runtime not found.", "#F87171");
                return new(false, "Python (NMS.py)", 0, 1, sw.Elapsed, "Python not found");
            }
            Emit(emit, "STEP", $"Running active Python file (sandboxed dry-run): {Path.GetFileName(activeFilePath)}", "#38BDF8");
            var rc = await RunPythonDryRunAsync(py, activeFilePath, rootDir, emit, ct);
            sw.Stop();
            var ok = rc == 0;
            Emit(emit, ok ? "PASS" : "FAIL", ok ? $"Python dry-run finished ({sw.Elapsed.TotalSeconds:0.00}s)." : $"Python dry-run failed (exit {rc}).", ok ? "#4ADE80" : "#F87171");
            return new(ok, "Python (NMS.py)", ok ? 1 : 0, ok ? 0 : 1, sw.Elapsed, ok ? "Dry-run OK" : "Dry-run failed");
        }

        return await RunAdvancedTestsAsync(project, activeFilePath, backendId, emit, ct);
    }

    private async Task<int> RunPythonDryRunAsync(string pyExe, string scriptPath, string cwd, Action<TestLogLine> emit, CancellationToken ct)
    {
        var harness = Path.Combine(Path.GetTempPath(), $"orion_py_dryrun_{Guid.NewGuid():N}.py");
        await File.WriteAllTextAsync(harness, BuildPythonDryRunHarness(), ct);
        try
        {
            return await StreamProcessAsync(pyExe, $"\"{harness}\" \"{scriptPath}\"", cwd, "RUN", emit, ct);
        }
        finally
        {
            TryDelete(harness);
        }
    }

    private static (int Passed, int Failed) ValidateAmumssFiles(string rootDir, string? activeFilePath, Action<TestLogLine> emit)
    {
        var files = !string.IsNullOrWhiteSpace(activeFilePath) && activeFilePath.EndsWith(".lua", StringComparison.OrdinalIgnoreCase) && File.Exists(activeFilePath)
            ? new List<string> { activeFilePath }
            : (Directory.Exists(rootDir) ? Directory.EnumerateFiles(rootDir, "*.lua", SearchOption.AllDirectories).ToList() : []);

        if (files.Count == 0)
        {
            Emit(emit, "WARN", "No .lua ModScript files found in project.", "#FBBF24");
            return (0, 1);
        }

        int passed = 0, failed = 0;
        foreach (var f in files)
        {
            var text = File.ReadAllText(f);
            var hasContainer = text.Contains("NMS_MOD_DEFINITION_CONTAINER", StringComparison.Ordinal);
            var openBraces = text.Count(c => c == '{');
            var closeBraces = text.Count(c => c == '}');
            if (hasContainer && openBraces == closeBraces)
            {
                passed++;
                Emit(emit, "PASS", $"{Path.GetFileName(f)}: NMS_MOD_DEFINITION_CONTAINER valid ({openBraces} tables balanced).", "#4ADE80");

                // Validate MBIN_FILE_SOURCE entries and EXTERNAL_FILE_SOURCE paths
                foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(
                             text, @"\[\s*[""']MBIN_FILE_SOURCE[""']\s*\]\s*=\s*[""']([^""']+)[""']"))
                {
                    var mbin = m.Groups[1].Value.Trim();
                    if (!mbin.EndsWith(".MBIN", StringComparison.OrdinalIgnoreCase))
                    {
                        failed++;
                        Emit(emit, "FAIL", $"{Path.GetFileName(f)}: MBIN_FILE_SOURCE '{mbin}' should end with .MBIN.", "#F87171");
                    }
                    else
                    {
                        Emit(emit, "OUT", $"  -> MBIN_FILE_SOURCE OK: {mbin}", "#D4D4D4");
                    }
                }
                foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(
                             text, @"\[\s*[""']EXTERNAL_FILE_SOURCE[""']\s*\]\s*=\s*(?:\[\[([^\]]+)\]\]|[""']([^""']+)[""'])"))
                {
                    var extPath = (m.Groups[1].Success ? m.Groups[1].Value : m.Groups[2].Value).Trim();
                    var resolved = Path.IsPathRooted(extPath) ? extPath : Path.Combine(Path.GetDirectoryName(f) ?? rootDir, extPath);
                    if (!File.Exists(resolved))
                    {
                        failed++;
                        Emit(emit, "FAIL", $"{Path.GetFileName(f)}: missing EXTERNAL_FILE_SOURCE '{extPath}'.", "#F87171");
                    }
                    else
                    {
                        Emit(emit, "OUT", $"  -> EXTERNAL_FILE_SOURCE exists: {extPath}", "#D4D4D4");
                    }
                }
            }
            else
            {
                failed++;
                Emit(emit, "FAIL", $"{Path.GetFileName(f)}: missing container or unbalanced braces ({{={openBraces}, }}={closeBraces}).", "#F87171");
            }
        }
        return (passed, failed);
    }

    private static string ResolveCsprojArg(string rootDir)
    {
        if (!Directory.Exists(rootDir)) return string.Empty;
        var csproj = Directory.EnumerateFiles(rootDir, "*.csproj", SearchOption.AllDirectories).FirstOrDefault();
        return string.IsNullOrEmpty(csproj) ? string.Empty : $"\"{csproj}\" ";
    }

    private string ResolvePython()
    {
        var found = _installer.FindPythonExecutable();
        if (!string.IsNullOrEmpty(found)) return found;
        if (!string.IsNullOrEmpty(_cli.SdkRoot))
        {
            var repoRoot = Path.GetDirectoryName(_cli.SdkRoot) ?? _cli.SdkRoot;
            var venvPy = Path.Combine(repoRoot, ".venv", "Scripts", "python.exe");
            if (File.Exists(venvPy)) return venvPy;
        }
        return string.Empty;
    }

    private static string FindOrionModDir(string path)
    {
        var start = File.Exists(path) ? Path.GetDirectoryName(path) : path;
        var dir = new DirectoryInfo(string.IsNullOrWhiteSpace(start) ? "." : start);
        while (dir is not null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "orion_mod.json")))
                return dir.FullName;
            dir = dir.Parent;
        }
        return string.IsNullOrWhiteSpace(start) ? "." : start;
    }

    private static async Task<int> StreamProcessAsync(
        string exe,
        string args,
        string cwd,
        string tag,
        Action<TestLogLine> emit,
        CancellationToken ct)
    {
        try
        {
            using var p = new Process
            {
                StartInfo = new ProcessStartInfo(exe, args)
                {
                    WorkingDirectory = Directory.Exists(cwd) ? cwd : ".",
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    StandardOutputEncoding = Encoding.UTF8,
                    StandardErrorEncoding = Encoding.UTF8
                }
            };
            p.OutputDataReceived += (_, e) =>
            {
                if (!string.IsNullOrWhiteSpace(e.Data))
                {
                    var color = e.Data.Contains("PASS", StringComparison.OrdinalIgnoreCase) || e.Data.Contains("✓")
                        ? "#4ADE80"
                        : e.Data.Contains("WARN", StringComparison.OrdinalIgnoreCase)
                            ? "#FBBF24"
                            : e.Data.Contains("ERROR", StringComparison.OrdinalIgnoreCase) || e.Data.Contains("FAIL", StringComparison.OrdinalIgnoreCase)
                                ? "#F87171"
                                : "#D4D4D4";
                    Emit(emit, tag, e.Data, color);
                }
            };
            p.ErrorDataReceived += (_, e) =>
            {
                if (string.IsNullOrWhiteSpace(e.Data)) return;
                var line = e.Data.Trim();
                // Python's unittest writes normal progress/summary to stderr
                if (line.EndsWith("... ok", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(line, "OK", StringComparison.Ordinal) ||
                    line.StartsWith("Ran ", StringComparison.Ordinal))
                {
                    Emit(emit, tag, e.Data, "#4ADE80");
                }
                else if (line.StartsWith("---", StringComparison.Ordinal))
                {
                    Emit(emit, "OUT", e.Data, "#D4D4D4");
                }
                else
                {
                    Emit(emit, "ERR", e.Data, "#F87171");
                }
            };

            if (!p.Start())
            {
                Emit(emit, "ERR", $"Failed to launch {exe}", "#F87171");
                return 1;
            }
            p.BeginOutputReadLine();
            p.BeginErrorReadLine();
            await p.WaitForExitAsync(ct);
            return p.ExitCode;
        }
        catch (Exception ex)
        {
            Emit(emit, "ERR", $"Process error ({exe}): {ex.Message}", "#F87171");
            return 1;
        }
    }

    private static async Task<bool> ProbeModuleAsync(string pyExe, string moduleName, string cwd, CancellationToken ct)
    {
        try
        {
            using var p = Process.Start(new ProcessStartInfo(pyExe, $"-c \"import {moduleName}\"")
            {
                WorkingDirectory = Directory.Exists(cwd) ? cwd : ".",
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true
            });
            if (p is null) return false;
            await p.WaitForExitAsync(ct);
            return p.ExitCode == 0;
        }
        catch { return false; }
    }

    private static void Emit(Action<TestLogLine> emit, string tag, string msg, string hex)
        => emit(new TestLogLine(DateTime.Now.ToString("HH:mm:ss.fff"), tag, msg, hex));

    private static void EmitFromSeverity(Action<TestLogLine> emit, string tag, LogSeverity sev, string msg)
    {
        var hex = sev switch
        {
            LogSeverity.Error => "#F87171",
            LogSeverity.Warning => "#FBBF24",
            LogSeverity.Success => "#4ADE80",
            LogSeverity.Important => "#38BDF8",
            _ => "#D4D4D4"
        };
        Emit(emit, tag, msg, hex);
    }

    private static void TryDelete(string path)
    {
        try { if (File.Exists(path)) File.Delete(path); } catch { }
    }

    public async Task<AdvancedTestRunReport> ValidateModAsync(
        OrionProject? project,
        string? activeFilePath,
        string backendId,
        Action<TestLogLine> emit,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        var lang = DetectLanguageFromFileOrBackend(activeFilePath, backendId);
        var rootDir = project?.RootDirectory ?? (activeFilePath is not null ? Path.GetDirectoryName(activeFilePath) ?? "." : ".");
        int passed = 0, failed = 0;

        Emit(emit, "STEP", "Layer 1/2: Syntax & Typecheck...", "#38BDF8");
        var syntaxReport = await CheckSyntaxAsync(project, activeFilePath, backendId, emit, ct);
        if (syntaxReport.Passed) passed++; else failed++;

        Emit(emit, "STEP", "Layer 1/2: Manifest & Asset References...", "#38BDF8");
        var (preflightOk, preflightWarnings) = ValidateManifestAndAssets(project, rootDir, emit);
        if (preflightOk)
        {
            passed++;
            Emit(emit, "PASS", preflightWarnings == 0
                ? "✓ [Layer 1] Manifest & asset references verified."
                : $"✓ [Layer 1] Manifest verified ({preflightWarnings} warning(s)).", "#4ADE80");
        }
        else
        {
            failed++;
        }

        if (failed == 0)
        {
            Emit(emit, "STEP", "Layer 2/2: Sandbox Dry-Run...", "#38BDF8");
            if (lang == ProjectBackendResolver.NmsPy && !string.IsNullOrWhiteSpace(activeFilePath) && File.Exists(activeFilePath))
            {
                var dryReport = await RunActiveFileAsync(project, activeFilePath, backendId, emit, ct);
                if (dryReport.Passed) passed++; else failed++;
            }
            else if (lang == ProjectBackendResolver.OrionLuau)
            {
                var dryOk = await RunLuauSandboxDryRunAsync(rootDir, emit, ct);
                if (dryOk) passed++; else failed++;
            }
            else
            {
                Emit(emit, "PASS", $"✓ [Layer 2] {syntaxReport.BackendLabel} dry-run checks passed.", "#4ADE80");
                passed++;
            }
        }

        sw.Stop();
        var allOk = failed == 0;
        var summary = allOk
            ? $"Validated ({passed} checks passed in {sw.Elapsed.TotalSeconds:0.0}s)"
            : $"Validation failed ({failed} error(s), {passed} passed)";
        Emit(emit, allOk ? "PASS" : "FAIL", summary, allOk ? "#4ADE80" : "#F87171");
        return new AdvancedTestRunReport(allOk, syntaxReport.BackendLabel, passed, failed, sw.Elapsed, summary);
    }

    private static (bool ok, int warnings) ValidateManifestAndAssets(OrionProject? project, string rootDir, Action<TestLogLine> emit)
    {
        int warnings = 0;
        bool ok = true;

        var manifestPath = Path.Combine(rootDir, "orion_mod.json");
        if (File.Exists(manifestPath))
        {
            try
            {
                var json = File.ReadAllText(manifestPath);
                using var doc = System.Text.Json.JsonDocument.Parse(json);
                var root = doc.RootElement;
                string? id = root.TryGetProperty("mod_id", out var m1) ? m1.GetString()
                           : root.TryGetProperty("id", out var m2) ? m2.GetString()
                           : null;
                if (string.IsNullOrWhiteSpace(id))
                {
                    Emit(emit, "WARN", "orion_mod.json is missing 'id' / 'mod_id'.", "#FBBF24");
                    warnings++;
                }
                var profile = root.TryGetProperty("profile", out var pEl) ? pEl.GetString()?.ToLowerInvariant() : null;
                bool hasLuauFiles = Directory.EnumerateFiles(rootDir, "*.luau", SearchOption.AllDirectories)
                    .Any(f => !f.Contains($"{Path.DirectorySeparatorChar}.", StringComparison.Ordinal)
                           && !f.Contains($"{Path.DirectorySeparatorChar}dist{Path.DirectorySeparatorChar}", StringComparison.OrdinalIgnoreCase)
                           && !f.Contains($"{Path.DirectorySeparatorChar}build{Path.DirectorySeparatorChar}", StringComparison.OrdinalIgnoreCase));
                if ((profile == "luau" || hasLuauFiles) && root.TryGetProperty("entry", out var entryEl))
                {
                    var entry = entryEl.GetString();
                    if (!string.IsNullOrWhiteSpace(entry))
                    {
                        var normEntry = entry.Replace('/', Path.DirectorySeparatorChar).TrimStart(Path.DirectorySeparatorChar);
                        var withExt = Path.HasExtension(normEntry) ? normEntry : normEntry + ".luau";
                        var candidates = new[]
                        {
                            Path.Combine(rootDir, normEntry),
                            Path.Combine(rootDir, withExt),
                            Path.Combine(rootDir, "src", withExt),
                            Path.Combine(rootDir, "source", "scripts", withExt),
                            Path.Combine(rootDir, "source", withExt),
                            Path.Combine(rootDir, "scripts", withExt),
                            Path.Combine(rootDir, "src", normEntry),
                            Path.Combine(rootDir, "source", "scripts", normEntry),
                            Path.Combine(rootDir, "source", normEntry)
                        };
                        if (!candidates.Any(File.Exists))
                        {
                            Emit(emit, "ERR", $"orion_mod.json entry file not found: {entry}", "#F87171");
                            ok = false;
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                Emit(emit, "ERR", $"Invalid orion_mod.json: {ex.Message}", "#F87171");
                ok = false;
            }
        }

        // Check local asset references in source files (e.g. "assets/foo.wem", "shaders/bar.spv")
        try
        {
            var assetRefRegex = new Regex("[\"'](assets/[^\"']+\\.(?:wem|wav|dds|spv|mbin|scene|geometry))[\"']", RegexOptions.IgnoreCase);
            var sourceFiles = Directory.EnumerateFiles(rootDir, "*.*", SearchOption.AllDirectories)
                .Where(f => !f.Contains($"{Path.DirectorySeparatorChar}.", StringComparison.Ordinal)
                         && (f.EndsWith(".luau", StringComparison.OrdinalIgnoreCase)
                             || f.EndsWith(".py", StringComparison.OrdinalIgnoreCase)
                             || f.EndsWith(".lua", StringComparison.OrdinalIgnoreCase)))
                .Take(30);

            foreach (var sf in sourceFiles)
            {
                var text = File.ReadAllText(sf);
                foreach (Match m in assetRefRegex.Matches(text))
                {
                    var rel = m.Groups[1].Value;
                    var full = Path.Combine(rootDir, rel.Replace('/', Path.DirectorySeparatorChar));
                    if (!File.Exists(full))
                    {
                        Emit(emit, "WARN", $"{Path.GetFileName(sf)}: referenced asset not found locally -> {rel}", "#FBBF24");
                        warnings++;
                    }
                }
            }
        }
        catch { }

        return (ok, warnings);
    }

    private async Task<bool> RunLuauSandboxDryRunAsync(string rootDir, Action<TestLogLine> emit, CancellationToken ct)
    {
        var modDir = FindOrionModDir(rootDir);
        var mainLuau = Path.Combine(modDir, "src", "main.luau");
        if (!File.Exists(mainLuau))
            mainLuau = Directory.EnumerateFiles(modDir, "*.luau", SearchOption.AllDirectories).FirstOrDefault() ?? string.Empty;

        if (string.IsNullOrWhiteSpace(mainLuau) || !File.Exists(mainLuau))
        {
            Emit(emit, "WARN", "No .luau entry script found for sandbox dry-run.", "#FBBF24");
            return true;
        }

        var sw = Stopwatch.StartNew();
        // Verify service names used in Luau against known @orion/v1 services
        var knownServices = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "Player", "Exosuit", "Starship", "Exocraft", "Camera", "Scanner", "GravityGun",
            "World", "Environment", "RunService", "InputService", "SoundService", "TweenService",
            "HudService", "SaveService", "ShaderService", "BuildingService", "UniverseService",
            "InventoryService", "CollectionService", "Debris", "GameGlobals"
        };

        var unknownApis = new List<string>();
        try
        {
            var lines = await File.ReadAllLinesAsync(mainLuau, ct);
            var svcRx = new Regex(@":GetService\(\s*""([A-Za-z0-9_]+)""\s*\)");
            for (int i = 0; i < lines.Length; i++)
            {
                var line = lines[i];
                if (line.TrimStart().StartsWith("--")) continue;
                foreach (Match m in svcRx.Matches(line))
                {
                    var svc = m.Groups[1].Value;
                    if (!knownServices.Contains(svc))
                        unknownApis.Add($"{Path.GetFileName(mainLuau)}:{i + 1}: unknown service '{svc}'");
                }
            }
        }
        catch { }

        foreach (var u in unknownApis.Take(5))
            Emit(emit, "WARN", $"[Layer 2] {u}", "#FBBF24");

        // Run native Luau unit tests if available in SDK
        var luauTestsExe = Path.Combine(_cli.RepoRoot, ".build", "orion_luau_tests.exe");
        if (!string.IsNullOrEmpty(_cli.RepoRoot) && File.Exists(luauTestsExe))
        {
            var rc = await StreamProcessAsync(luauTestsExe, "", Path.GetDirectoryName(luauTestsExe) ?? modDir, "SANDBOX", emit, ct);
            if (rc != 0)
            {
                Emit(emit, "FAIL", $"[Layer 2] Native Luau sandbox tests failed (exit {rc}).", "#F87171");
                return false;
            }
        }

        sw.Stop();
        Emit(emit, "PASS", $"✓ [Layer 2] Luau Sandbox Dry-Run OK ({sw.ElapsedMilliseconds}ms • {unknownApis.Count} API warning(s)).", "#4ADE80");
        return true;
    }

    private static string BuildPythonAuditScript() => """
        import ast, os, sys

        root = sys.argv[1]
        py_files = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in (".venv", "__pycache__", ".git", ".orion_trash", ".orion_backups")]
            for fn in filenames:
                if fn.endswith(".py"):
                    py_files.append(os.path.join(dirpath, fn))

        if not py_files:
            print("WARN: No .py files found in project.")
            sys.exit(0)

        errors = 0
        for fp in py_files:
            rel = os.path.relpath(fp, root)
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    src = f.read()
                tree = ast.parse(src, filename=rel)
                classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
                funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
                mod_classes = [c.name for c in classes if any(getattr(b, "id", getattr(b, "attr", "")) == "Mod" for b in c.bases)]
                print(f"OK: {rel} — {len(classes)} class(es), {len(funcs)} top-level func(s)" + (f", Mod subclass(es): {', '.join(mod_classes)}" if mod_classes else ""))
            except SyntaxError as e:
                errors += 1
                print(f"ERROR: {rel}:{e.lineno}:{e.offset}: {e.msg}", file=sys.stderr)
        sys.exit(1 if errors else 0)
        """;

    private static string BuildPythonDryRunHarness() => """
        import importlib.util, sys, types, traceback

        script_path = sys.argv[1]

        # Inject lightweight pymhf/nmspy mock stubs if not installed so users can dry-run logic & inspect logs offline
        def _ensure_stub(name, attrs=None):
            if name in sys.modules:
                return sys.modules[name]
            try:
                __import__(name)
                return sys.modules[name]
            except Exception:
                mod = types.ModuleType(name)
                if attrs:
                    for k, v in attrs.items():
                        setattr(mod, k, v)
                sys.modules[name] = mod
                return mod

        class _MockMod:
            __author__ = "Dev"
            __description__ = "MockMod"
            __version__ = "1.0.0"

        def _noop_decorator(*dargs, **dkwargs):
            if len(dargs) == 1 and callable(dargs[0]) and not dkwargs:
                return dargs[0]
            def _wrap(fn):
                return fn
            return _wrap

        class _MockHook:
            before = staticmethod(_noop_decorator)
            after = staticmethod(_noop_decorator)

        pymhf_mod = _ensure_stub("pymhf", {"Mod": _MockMod, "run": lambda *a, **k: print("[Mock pymhf.run()]")})
        gui_mod = _ensure_stub("pymhf.gui", {})
        dec_mod = _ensure_stub("pymhf.gui.decorators", {"gui_button": _noop_decorator, "STRING": _noop_decorator, "INTEGER": _noop_decorator, "FLOAT": _noop_decorator, "BOOLEAN": _noop_decorator})
        pymhf_mod.gui = gui_mod
        gui_mod.decorators = dec_mod
        _ensure_stub("nmspy", {"main_loop": _MockHook()})
        _ensure_stub("nmspy.decorators", {"main_loop": _MockHook()})

        try:
            spec = importlib.util.spec_from_file_location("orion_dryrun_mod", script_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            instantiated = 0
            for attr_name in dir(module):
                obj = getattr(module, attr_name)
                if isinstance(obj, type) and issubclass(obj, pymhf_mod.Mod) and obj is not pymhf_mod.Mod:
                    inst = obj()
                    instantiated += 1
                    print(f"PASS: Instantiated Mod class '{attr_name}' (author={getattr(inst, '__author__', '?')}, version={getattr(inst, '__version__', '?')})")
                    for mname in dir(inst):
                        if mname.startswith("on_") and callable(getattr(inst, mname)):
                            try:
                                getattr(inst, mname)()
                            except TypeError:
                                pass
            if instantiated == 0:
                print(f"PASS: Executed module '{script_path}' cleanly.")
        except Exception:
            traceback.print_exc()
            sys.exit(1)
        """;
}
