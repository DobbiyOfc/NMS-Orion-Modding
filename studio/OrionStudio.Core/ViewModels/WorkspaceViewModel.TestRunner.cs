using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class WorkspaceViewModel
{
    [ObservableProperty] private bool _isWorkflowStepperVisible;
    [ObservableProperty] private string _workflowStep1Text = "✓ Save";
    [ObservableProperty] private string _workflowStep1Color = "#94A3B8";
    [ObservableProperty] private string _workflowStep2Text = "○ Validate";
    [ObservableProperty] private string _workflowStep2Color = "#94A3B8";
    [ObservableProperty] private string _workflowStep3Text = "○ Pack & Install";
    [ObservableProperty] private string _workflowStep3Color = "#94A3B8";
    [ObservableProperty] private string _workflowStep4Text = "○ Launch / Reload";
    [ObservableProperty] private string _workflowStep4Color = "#94A3B8";
    [ObservableProperty] private string _workflowStatusMessage = string.Empty;
    [ObservableProperty] private string _workflowStatusColor = "#94A3B8";

    private void AppendTestLog(TestLogLine line)
    {
        if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
            _uiContext.Post(_ => TestLogs.Add(line), null);
        else
            TestLogs.Add(line);
    }

    [RelayCommand]
    private void DismissWorkflowStepper() => IsWorkflowStepperVisible = false;

    [RelayCommand]
    private async Task ValidateProjectAsync()
    {
        if (IsRunningTests) return;
        await SaveAllAsync();
        IsRunningTests = true;
        IsBottomPanelVisible = true;
        ActiveOutputTabIndex = 1; // 🧪 Tests
        TestLogs.Clear();
        TestStatusSummary = "Validating (3-Layer)...";
        TestStatusColorHex = "#38BDF8";
        try
        {
            var report = await _testRunner.ValidateModAsync(ActiveProject, ActiveDocument?.FilePath, ActiveBackendId, AppendTestLog);
            TestStatusSummary = $"{report.BackendLabel}: {report.Summary}";
            TestStatusColorHex = report.Passed ? "#4ADE80" : "#F87171";
            AppendLog(report.Passed ? LogSeverity.Success : LogSeverity.Error, $"[Validate] {TestStatusSummary}", "Test");
        }
        catch (Exception ex)
        {
            AppendTestLog(new TestLogLine(DateTime.Now.ToString("HH:mm:ss.fff"), "ERR", ex.Message, "#F87171"));
            TestStatusSummary = $"ERROR: {ex.Message}";
            TestStatusColorHex = "#F87171";
        }
        finally
        {
            IsRunningTests = false;
        }
    }

    [RelayCommand]
    private async Task SmartTestInGameAsync()
    {
        if (IsRunningTests) return;
        IsWorkflowStepperVisible = true;
        IsBottomPanelVisible = true;
        WorkflowStep1Text = "⏳ Save"; WorkflowStep1Color = "#38BDF8";
        WorkflowStep2Text = "○ Validate"; WorkflowStep2Color = "#94A3B8";
        WorkflowStep3Text = "○ Pack & Install"; WorkflowStep3Color = "#94A3B8";
        WorkflowStep4Text = IsNmsRunning ? "○ Hot Reload" : "○ Launch NMS"; WorkflowStep4Color = "#94A3B8";
        WorkflowStatusMessage = "Running pipeline..."; WorkflowStatusColor = "#38BDF8";

        // 1. Save
        await SaveAllAsync();
        WorkflowStep1Text = "✓ Save"; WorkflowStep1Color = "#4ADE80";

        // 2. Validate (Layer 1 + Layer 2)
        if (ActiveProject is not null)
        {
            WorkflowStep2Text = "⏳ Validate"; WorkflowStep2Color = "#38BDF8";
            IsRunningTests = true;
            TestLogs.Clear();
            bool valOk = false;
            try
            {
                var report = await _testRunner.ValidateModAsync(ActiveProject, ActiveDocument?.FilePath, ActiveBackendId, AppendTestLog);
                TestStatusSummary = $"{report.BackendLabel}: {report.Summary}";
                TestStatusColorHex = report.Passed ? "#4ADE80" : "#F87171";
                valOk = report.Passed;
            }
            catch (Exception ex)
            {
                AppendTestLog(new TestLogLine(DateTime.Now.ToString("HH:mm:ss.fff"), "ERR", ex.Message, "#F87171"));
                TestStatusSummary = $"ERROR: {ex.Message}";
                TestStatusColorHex = "#F87171";
            }
            finally
            {
                IsRunningTests = false;
            }

            if (!valOk)
            {
                WorkflowStep2Text = "✕ Validate Failed"; WorkflowStep2Color = "#F87171";
                WorkflowStatusMessage = "Stopped: fix validation errors in Tests tab."; WorkflowStatusColor = "#F87171";
                ActiveOutputTabIndex = 1; // focus Tests tab on error
                return;
            }
            WorkflowStep2Text = "✓ Validate"; WorkflowStep2Color = "#4ADE80";
        }
        else
        {
            WorkflowStep2Text = "– Validate (no project)"; WorkflowStep2Color = "#94A3B8";
        }

        // 3. Pack & Install
        string modId = ActiveProject is not null && !string.IsNullOrWhiteSpace(ActiveProject.ModId)
            ? ActiveProject.ModId
            : (ActiveProject?.Name ?? string.Empty);

        if (ActiveProject is not null)
        {
            WorkflowStep3Text = "⏳ Pack & Install"; WorkflowStep3Color = "#38BDF8";
            try
            {
                await InstallModAsync();
                WorkflowStep3Text = "✓ Installed"; WorkflowStep3Color = "#4ADE80";
            }
            catch (Exception ex)
            {
                WorkflowStep3Text = "✕ Install Failed"; WorkflowStep3Color = "#F87171";
                WorkflowStatusMessage = ex.Message; WorkflowStatusColor = "#F87171";
                ActiveOutputTabIndex = 0;
                return;
            }
        }
        else
        {
            WorkflowStep3Text = "– Install (skipped)"; WorkflowStep3Color = "#94A3B8";
        }

        // 4. Smart Deploy: Hot Reload if NMS running, else Launch NMS
        bool nmsRunning = false;
        try { nmsRunning = System.Diagnostics.Process.GetProcessesByName("NMS").Length > 0; } catch { }
        IsNmsRunning = nmsRunning;
        ActiveOutputTabIndex = 0; // switch to unified Output to watch live logs!

        void OnHandshake(bool ok, string msg)
        {
            LiveHandshakeCompleted -= OnHandshake;
            if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
                _uiContext.Post(_ => ApplyHandshake(ok, msg), null);
            else
                ApplyHandshake(ok, msg);
        }

        void ApplyHandshake(bool ok, string msg)
        {
            WorkflowStep4Text = ok ? "✓ Verified Live" : "✕ Live Error";
            WorkflowStep4Color = ok ? "#4ADE80" : "#F87171";
            WorkflowStatusMessage = msg;
            WorkflowStatusColor = ok ? "#4ADE80" : "#F87171";
        }

        LiveHandshakeCompleted -= OnHandshake;
        LiveHandshakeCompleted += OnHandshake;

        if (nmsRunning)
        {
            WorkflowStep4Text = "⏳ Hot Reloading..."; WorkflowStep4Color = "#FBBF24";
            var cmd = string.IsNullOrWhiteSpace(modId) ? "reload" : $"reload {modId}";
            var ipcRes = await _ipc.SendCommandAsync(cmd, (sev, msg) => AppendLog(sev, msg, "IPC"));
            if (!string.IsNullOrWhiteSpace(modId))
                BeginLiveHandshake(modId, 10);

            if (ipcRes.ExitCode == 0)
            {
                WorkflowStep4Text = "✓ Hot Reloaded"; WorkflowStep4Color = "#4ADE80";
                WorkflowStatusMessage = $"Reloaded '{modId}' — watching live output..."; WorkflowStatusColor = "#4ADE80";
            }
            else
            {
                WorkflowStep4Text = "⚠ IPC Offline"; WorkflowStep4Color = "#FBBF24";
                WorkflowStatusMessage = "Mod installed, but OrionCore IPC was not reachable."; WorkflowStatusColor = "#FBBF24";
            }
        }
        else
        {
            WorkflowStep4Text = "⏳ Launching NMS..."; WorkflowStep4Color = "#38BDF8";
            if (!string.IsNullOrWhiteSpace(modId))
                BeginLiveHandshake(modId, 45);
            await LaunchNmsOnlyAsync(WorkflowStep4Update);
        }

        void WorkflowStep4Update(bool launched, string msg)
        {
            WorkflowStep4Text = launched ? "✓ NMS Launched" : "✕ Launch Failed";
            WorkflowStep4Color = launched ? "#4ADE80" : "#F87171";
            WorkflowStatusMessage = msg;
            WorkflowStatusColor = launched ? "#4ADE80" : "#F87171";
        }
    }

    private Task LaunchNmsOnlyAsync(Action<bool, string> onDone)
    {
        var nmsExe = ResolveNmsExecutablePath(_settings.Current.NmsGameDir);
        if (nmsExe is null)
        {
            var msg = $"NMS.exe not found (configured: '{_settings.Current.NmsGameDir}').";
            AppendLog(LogSeverity.Warning, msg, "Build");
            onDone(false, msg);
            return Task.CompletedTask;
        }

        try
        {
            if (IsSteamNmsInstall(nmsExe))
            {
                try
                {
                    System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
                    {
                        FileName = "steam://rungameid/275850",
                        UseShellExecute = true
                    });
                    AppendLog(LogSeverity.Success, $"Launched No Man's Sky via Steam ({nmsExe})", "Build");
                    onDone(true, "Launched via Steam — watching live output...");
                    _ = WatchNmsStartupForCrashAsync();
                    return Task.CompletedTask;
                }
                catch { }
            }

            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
            {
                FileName = nmsExe,
                WorkingDirectory = Path.GetDirectoryName(nmsExe)!,
                UseShellExecute = true
            });
            AppendLog(LogSeverity.Success, $"Launched {nmsExe}", "Build");
            onDone(true, $"Launched {Path.GetFileName(nmsExe)} — watching live output...");
            _ = WatchNmsStartupForCrashAsync();
        }
        catch (Exception ex)
        {
            AppendLog(LogSeverity.Error, $"Failed to launch NMS.exe: {ex.Message}", "Build");
            onDone(false, ex.Message);
        }
        return Task.CompletedTask;
    }

    [RelayCommand]
    private void ClearTestLogs()
    {
        TestLogs.Clear();
        TestStatusSummary = "Ready";
        TestStatusColorHex = "#94A3B8";
    }

    [RelayCommand]
    private Task RunAdvancedTestsAsync()
        => RunTestRunnerActionAsync("test", ActiveDocument?.FilePath);

    [RelayCommand]
    private Task RunActiveFileAsync()
        => RunTestRunnerActionAsync("run", ActiveDocument?.FilePath);

    [RelayCommand]
    private Task CheckActiveCodeAsync()
        => RunTestRunnerActionAsync("check", ActiveDocument?.FilePath);

    [RelayCommand]
    private Task BuildActiveCodeAsync()
        => RunTestRunnerActionAsync("compile", ActiveDocument?.FilePath);

    public async Task RunTestRunnerActionAsync(string action, string? filePath)
    {
        if (IsRunningTests) return;
        await SaveAllAsync();
        IsRunningTests = true;
        IsBottomPanelVisible = true;
        ActiveOutputTabIndex = 1; // 🧪 Test Runner & Logs
        TestLogs.Clear();
        TestStatusSummary = $"Running ({action})...";
        TestStatusColorHex = "#38BDF8";

        try
        {
            AdvancedTestRunReport report = action switch
            {
                "check" => await _testRunner.CheckSyntaxAsync(ActiveProject, filePath, ActiveBackendId, AppendTestLog),
                "compile" => await _testRunner.CompileOrBuildAsync(ActiveProject, filePath, ActiveBackendId, AppendTestLog),
                "run" => await _testRunner.RunActiveFileAsync(ActiveProject, filePath, ActiveBackendId, AppendTestLog),
                _ => await _testRunner.RunAdvancedTestsAsync(ActiveProject, filePath, ActiveBackendId, AppendTestLog)
            };
            TestStatusSummary = $"{report.BackendLabel}: {report.Summary}";
            TestStatusColorHex = report.Passed ? "#4ADE80" : "#F87171";
            AppendLog(report.Passed ? LogSeverity.Success : LogSeverity.Error, $"[TestRunner] {TestStatusSummary}");
        }
        catch (Exception ex)
        {
            AppendTestLog(new TestLogLine(DateTime.Now.ToString("HH:mm:ss.fff"), "ERR", ex.Message, "#F87171"));
            TestStatusSummary = $"ERROR: {ex.Message}";
            TestStatusColorHex = "#F87171";
            AppendLog(LogSeverity.Error, $"[TestRunner] {ex.Message}");
        }
        finally
        {
            IsRunningTests = false;
        }
    }

    [RelayCommand]
    private async Task PackOrionModAsync()
    {
        if (ActiveProject is null)
        {
            AppendLog(LogSeverity.Warning, "Open or create a mod project before packing.");
            return;
        }

        var op = new StudioOperationState
        {
            Title = "Pack .orionmod",
            Subtitle = $"{ActiveProject.Name} ({ActiveProject.RootDirectory})"
        };
        var stepSave = new OperationStepItem { Title = "1. Save open files", Detail = "Saving Luau & Delta buffers..." };
        var stepPack = new OperationStepItem { Title = "2. Typecheck & Pack .orionmod", Detail = "Pending..." };
        op.Steps.Add(stepSave);
        op.Steps.Add(stepPack);
        OperationFeedbackRequested?.Invoke(this, op);

        stepSave.SetRunning();
        await SaveAllAsync();
        stepSave.SetSuccess("All open files saved.");

        stepPack.SetRunning("Running --!strict check and compiling bytecode...");
        AppendLog(LogSeverity.Important, $"Packing {ActiveProject.Name}.orionmod...");
        var buildRes = await _luau.BuildProjectAsync(ActiveProject.RootDirectory, false, (sev, msg) =>
        {
            AppendLog(sev, msg);
            op.AddLog(msg);
        });

        var modId = string.IsNullOrWhiteSpace(ActiveProject.ModId) ? "orion_mod" : ActiveProject.ModId;
        var builtFile = FindBuiltOrionMod(ActiveProject.RootDirectory, modId);
        if (buildRes.ExitCode == 0 && builtFile is not null)
        {
            var kb = new FileInfo(builtFile).Length / 1024.0;
            stepPack.SetSuccess($"{Path.GetFileName(builtFile)} ({kb:0.0} KB)");
            op.Complete(true, $"Packed {Path.GetFileName(builtFile)} ({kb:0.0} KB) successfully.", builtFile);
        }
        else if (builtFile is not null)
        {
            stepPack.SetWarning("Packed with warnings.");
            op.Complete(true, $"Packed {Path.GetFileName(builtFile)} with warnings.", builtFile, warning: true);
        }
        else
        {
            stepPack.SetError("Pack failed. See log output above.");
            op.Complete(false, "Failed to pack .orionmod. Check the error log.");
        }
    }

    [RelayCommand]
    private async Task InstallModAsync()
    {
        if (ActiveProject is null) return;
        await SaveAllAsync();
        var activeBackend = OrionStudio.Core.Plugins.ProjectBackendResolver.CreateBackend(ActiveBackendId, _communityInstaller);
        if (activeBackend is not null)
        {
            var gameRootForBackend = ResolveGameRoot(_settings.Current.NmsGameDir);
            await activeBackend.InstallAsync(ActiveProject, gameRootForBackend, AppendLog);
            return;
        }
        var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
        var modsDir = Path.Combine(gameRoot, "GAMEDATA", "MODS");
        Directory.CreateDirectory(modsDir);

        // If project uses Mod Workspace (assets_manifest.json), run `orion asset build --mode loose --install`
        // so workspace .MXML files are compiled to .MBIN and placed at their exact NMS vpath (e.g. LANGUAGE/...)
        var workspaceManifestPath = Path.Combine(ActiveProject.RootDirectory, "assets_manifest.json");
        if (File.Exists(workspaceManifestPath))
        {
            AppendLog(LogSeverity.Important, $"Building & installing Mod Workspace assets for '{ActiveProject.Name}'...");
            var buildArgs = new List<string>
            {
                "asset", "build", ActiveProject.RootDirectory,
                "--mode", "loose",
                "--install",
                "--game-dir", gameRoot
            };
            var wsRes = await _cli.RunOrionAsync(buildArgs.ToArray(), AppendLog);
            if (wsRes.ExitCode != 0)
                AppendLog(LogSeverity.Warning, $"Workspace asset build warning: {wsRes.StdErr.Trim()}");
        }

        // Auto-compile any loose .MXML files outside assets/workspace to .MBIN before deploying
        var mxmlFiles = Directory.EnumerateFiles(ActiveProject.RootDirectory, "*.MXML", SearchOption.AllDirectories)
            .Where(f => !Path.GetFileName(f).Equals("LocTable.MXML", StringComparison.OrdinalIgnoreCase) &&
                        !f.Contains("_mxml_tmp", StringComparison.OrdinalIgnoreCase) &&
                        !f.Contains(".orion_trash", StringComparison.OrdinalIgnoreCase) &&
                        !f.Contains($"{Path.DirectorySeparatorChar}assets{Path.DirectorySeparatorChar}", StringComparison.OrdinalIgnoreCase))
            .ToList();
        if (mxmlFiles.Count > 0)
        {
            AppendLog(LogSeverity.Important, $"Compiling {mxmlFiles.Count} XML (.MXML) file(s) to .MBIN...");
            var regenRes = await _converter.RegenerateMbinsAsync(ActiveProject.RootDirectory, AppendLog);
            if (regenRes.ExitCode != 0)
                AppendLog(LogSeverity.Warning, $"XML -> MBIN compile warning: {regenRes.StdErr.Trim()}");
        }

        if (IsZeroRuntimeProject(ActiveProject))
        {
            var dstFolder = Path.Combine(modsDir, ActiveProject.Name);
            InstallLooseModFolder(ActiveProject.RootDirectory, dstFolder);
            AppendLog(LogSeverity.Success, $"Installed Standard NMS mod -> {dstFolder}");
            return;
        }

        // Hybrid / Orion project: also deploy any loose NMS files (.MBIN, .EXML, GLOBALS/, MODELS/, TEXTURES/, AUDIO/, LocTable.MXML)
        if (HasLooseNmsAssets(ActiveProject.RootDirectory))
        {
            var dstFolder = Path.Combine(modsDir, ActiveProject.Name);
            InstallLooseModFolder(ActiveProject.RootDirectory, dstFolder);
            AppendLog(LogSeverity.Success, $"Deployed NMS loose files (.MBIN/.EXML/Assets) -> {dstFolder}");
        }

        var hasLuauScripts = Directory.EnumerateFiles(ActiveProject.RootDirectory, "*.luau", SearchOption.AllDirectories)
            .Any(f => !f.Contains(".orion", StringComparison.OrdinalIgnoreCase));
        if (!hasLuauScripts)
            return;

        AppendLog(LogSeverity.Important, $"Packing {ActiveProject.Name}.orionmod...");
        await _luau.BuildProjectAsync(ActiveProject.RootDirectory, false, AppendLog);

        var modId = string.IsNullOrWhiteSpace(ActiveProject.ModId) ? "orion_mod" : ActiveProject.ModId;
        var builtFile = FindBuiltOrionMod(ActiveProject.RootDirectory, modId);
        if (builtFile is null)
        {
            AppendLog(LogSeverity.Warning, $"Built {modId}.orionmod not found after pack.");
            return;
        }

        var destPath = Path.Combine(modsDir, $"{modId}.orionmod");
        File.Copy(builtFile, destPath, overwrite: true);
        AppendLog(LogSeverity.Success, $"Installed {modId}.orionmod -> {destPath}");
    }

    private static readonly string[] NmsAssetRootFolders =
    [
        "GLOBALS", "MODELS", "TEXTURES", "AUDIO", "METADATA", "LANGUAGE"
    ];

    private static bool HasLooseNmsAssets(string rootDir)
    {
        if (NmsAssetRootFolders.Any(d => Directory.Exists(Path.Combine(rootDir, d))))
            return true;
        var rawModelsDir = Path.Combine(rootDir, "raw", "models");
        if (Directory.Exists(rawModelsDir) &&
            NmsAssetRootFolders.Any(d => Directory.Exists(Path.Combine(rawModelsDir, d))))
            return true;
        return Directory.EnumerateFiles(rootDir, "*.*", SearchOption.AllDirectories)
            .Any(f => !f.Contains(".orion", StringComparison.OrdinalIgnoreCase) &&
                      !f.Contains(".build", StringComparison.OrdinalIgnoreCase) &&
                      (f.EndsWith(".mbin", StringComparison.OrdinalIgnoreCase) ||
                       f.EndsWith(".exml", StringComparison.OrdinalIgnoreCase) ||
                       Path.GetFileName(f).Equals("LocTable.MXML", StringComparison.OrdinalIgnoreCase)));
    }

    private static bool IsZeroRuntimeProject(OrionProject proj)
        => string.Equals(proj.BackendPluginId, OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPatch, StringComparison.OrdinalIgnoreCase)
           || string.Equals(proj.BackendPluginId, OrionStudio.Core.Plugins.ProjectBackendResolver.NmsAsset, StringComparison.OrdinalIgnoreCase)
           || string.Equals(proj.Profile, "patch", StringComparison.OrdinalIgnoreCase)
           || string.Equals(proj.Profile, "asset", StringComparison.OrdinalIgnoreCase);

    public static void InstallLooseModFolder(string srcDir, string dstDir, bool isRoot = true)
    {
        Directory.CreateDirectory(dstDir);
        foreach (var file in Directory.GetFiles(srcDir))
        {
            var name = Path.GetFileName(file);
            if (name.Equals("orion_mod.json", StringComparison.OrdinalIgnoreCase) ||
                name.Equals("project.orionproj", StringComparison.OrdinalIgnoreCase) ||
                name.Equals("assets_manifest.json", StringComparison.OrdinalIgnoreCase) ||
                name.Equals(".luaurc", StringComparison.OrdinalIgnoreCase) ||
                name.Equals("README.md", StringComparison.OrdinalIgnoreCase))
                continue;
            File.Copy(file, Path.Combine(dstDir, name), overwrite: true);
        }
        foreach (var sub in Directory.GetDirectories(srcDir))
        {
            var dname = Path.GetFileName(sub);
            if (dname.StartsWith('.')) continue;
            if (isRoot && (dname.Equals("assets", StringComparison.OrdinalIgnoreCase) ||
                           dname.Equals("build", StringComparison.OrdinalIgnoreCase) ||
                           dname.Equals("dist", StringComparison.OrdinalIgnoreCase) ||
                           dname.Equals("raw", StringComparison.OrdinalIgnoreCase) ||
                           dname.Equals("source", StringComparison.OrdinalIgnoreCase) ||
                           dname.Equals("src", StringComparison.OrdinalIgnoreCase)))
                continue;
            InstallLooseModFolder(sub, Path.Combine(dstDir, dname), isRoot: false);
        }

        // Promote converted 3D/asset folders from raw/models/{MODELS,TEXTURES,AUDIO,METADATA,LANGUAGE,GLOBALS}
        // directly to the mod root so No Man's Sky can load them.
        if (isRoot)
        {
            var rawModelsDir = Path.Combine(srcDir, "raw", "models");
            if (Directory.Exists(rawModelsDir))
            {
                foreach (var sub in Directory.GetDirectories(rawModelsDir))
                {
                    var dname = Path.GetFileName(sub);
                    if (NmsAssetRootFolders.Any(f => f.Equals(dname, StringComparison.OrdinalIgnoreCase)))
                    {
                        InstallLooseModFolder(sub, Path.Combine(dstDir, dname), isRoot: false);
                    }
                }
            }
        }
    }

    [RelayCommand]
    private async Task InstallAndLaunchAsync()
    {
        var op = new StudioOperationState
        {
            Title = "Install & Launch No Man's Sky",
            Subtitle = ActiveProject is not null ? $"Mod: {ActiveProject.Name}" : "Launching game directly"
        };
        var stepPack = new OperationStepItem { Title = "1. Pack & Install Mod", Detail = ActiveProject is not null ? "Waiting..." : "No active mod (skipped)" };
        var stepLaunch = new OperationStepItem { Title = "2. Launch No Man's Sky", Detail = "Waiting..." };
        op.Steps.Add(stepPack);
        op.Steps.Add(stepLaunch);
        OperationFeedbackRequested?.Invoke(this, op);

        string? installedPath = null;
        var activeBackend = ActiveProject is not null
            ? OrionStudio.Core.Plugins.ProjectBackendResolver.CreateBackend(ActiveBackendId, _communityInstaller)
            : null;

        if (ActiveProject is not null && activeBackend is not null)
        {
            stepPack.SetRunning($"Installing {ActiveProject.Name} via {activeBackend.DisplayName}...");
            try
            {
                await SaveAllAsync();
                var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
                var res = await activeBackend.InstallAsync(ActiveProject, gameRoot, (sev, msg) =>
                {
                    AppendLog(sev, msg);
                    op.AddLog(msg);
                });
                installedPath = string.IsNullOrWhiteSpace(res.StdOut) ? ActiveProject.RootDirectory : res.StdOut.Trim();
                if (res.ExitCode == 0)
                {
                    stepPack.SetSuccess($"Installed via {activeBackend.DisplayName}");
                }
                else
                {
                    stepPack.SetError($"{activeBackend.DisplayName} install failed (exit {res.ExitCode}).");
                    op.Complete(false, $"{activeBackend.DisplayName} install failed. Check the log above.", installedPath);
                    return;
                }
            }
            catch (Exception ex)
            {
                stepPack.SetError(ex.Message);
                AppendLog(LogSeverity.Error, $"Install failed: {ex.Message}");
                op.AddLog($"Error: {ex.Message}");
                op.Complete(false, $"Install failed: {ex.Message}");
                return;
            }

            if (string.Equals(ActiveBackendId, OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPy, StringComparison.OrdinalIgnoreCase))
            {
                stepLaunch.SetRunning("Configuring pyMHF & launching NMS.py...");
                var modsDir = _communityInstaller.GetPyMhfModsDirectory();
                _communityInstaller.EnsurePyMhfLocalConfig(modsDir, ResolveGameRoot(_settings.Current.NmsGameDir));
                var py = _communityInstaller.FindPythonExecutable();
                var pluginDir = _communityInstaller.ResolveInstallDir(OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPy);
                var launcher = Path.Combine(pluginDir, "orion_nmspy_launcher.py");
                if (!string.IsNullOrEmpty(py) && File.Exists(launcher))
                {
                    try
                    {
                        var proc = System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(py, $"\"{launcher}\"")
                        {
                            WorkingDirectory = pluginDir,
                            UseShellExecute = true
                        });
                        // Wait briefly to see if launcher immediately crashed (e.g., missing pymhf)
                        if (proc is not null)
                        {
                            await Task.Delay(1200);
                            if (proc.HasExited && proc.ExitCode != 0)
                            {
                                stepLaunch.SetWarning($"pyMHF launcher exited (code {proc.ExitCode}); falling back to NMS.exe...");
                                op.AddLog($"pyMHF exited early (code {proc.ExitCode}); launching NMS.exe directly...");
                            }
                            else
                            {
                                stepLaunch.SetSuccess("pyMHF / NMS.py launcher started.");
                                op.AddLog($"Started: {py} \"{launcher}\"");
                                op.Complete(true, $"{ActiveProject.Name} synced and pyMHF launcher started.", installedPath);
                                _ = WatchNmsStartupForCrashAsync();
                                return;
                            }
                        }
                    }
                    catch (Exception ex)
                    {
                        stepLaunch.SetWarning($"Could not start pyMHF launcher ({ex.Message}); falling back to NMS.exe...");
                        op.AddLog($"Launcher note: {ex.Message}");
                    }
                }
                else
                {
                    op.AddLog("pyMHF launcher not found; launching No Man's Sky directly...");
                }
            }
        }
        else if (ActiveProject is not null)
        {
            stepPack.SetRunning(IsZeroRuntimeProject(ActiveProject)
                ? $"Installing Zero-Runtime mod {ActiveProject.Name} to GAMEDATA\\MODS..."
                : "Packing and copying .orionmod to GAMEDATA\\MODS...");
            try
            {
                await SaveAllAsync();
                var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
                var modsDir = Path.Combine(gameRoot, "GAMEDATA", "MODS");
                Directory.CreateDirectory(modsDir);

                if (IsZeroRuntimeProject(ActiveProject))
                {
                    installedPath = Path.Combine(modsDir, ActiveProject.Name);
                    InstallLooseModFolder(ActiveProject.RootDirectory, installedPath);
                    AppendLog(LogSeverity.Success, $"Installed Zero-Runtime mod -> {installedPath}");
                    op.AddLog($"Installed -> {installedPath}");
                    stepPack.SetSuccess($"Installed {ActiveProject.Name} (Zero-Runtime)");
                }
                else
                {
                    if (HasLooseNmsAssets(ActiveProject.RootDirectory))
                    {
                        var dstFolder = Path.Combine(modsDir, ActiveProject.Name);
                        InstallLooseModFolder(ActiveProject.RootDirectory, dstFolder);
                        AppendLog(LogSeverity.Success, $"Deployed NMS loose files (.MBIN/.EXML/Assets) -> {dstFolder}");
                        op.AddLog($"Deployed assets -> {dstFolder}");
                        installedPath = dstFolder;
                    }

                    await _luau.BuildProjectAsync(ActiveProject.RootDirectory, false, (sev, msg) =>
                    {
                        AppendLog(sev, msg);
                        op.AddLog(msg);
                    });
                    var modId = string.IsNullOrWhiteSpace(ActiveProject.ModId) ? "orion_mod" : ActiveProject.ModId;
                    var builtFile = FindBuiltOrionMod(ActiveProject.RootDirectory, modId);
                    if (builtFile is not null)
                    {
                        installedPath = Path.Combine(modsDir, $"{modId}.orionmod");
                        File.Copy(builtFile, installedPath, overwrite: true);
                        AppendLog(LogSeverity.Success, $"Installed {modId}.orionmod -> {installedPath}");
                        op.AddLog($"Installed -> {installedPath}");
                        stepPack.SetSuccess($"Installed {modId}.orionmod");
                    }
                    else
                    {
                        stepPack.SetWarning("Built .orionmod not found; continuing to launch.");
                        op.AddLog($"Warning: {modId}.orionmod not found after build.");
                    }
                }
            }
            catch (Exception ex)
            {
                stepPack.SetWarning(ex.Message);
                AppendLog(LogSeverity.Warning, $"Mod install step failed ({ex.Message}); continuing to launch NMS.");
                op.AddLog($"Warning: {ex.Message}");
            }
        }
        else
        {
            stepPack.SetSuccess("No active mod project (launch only).");
        }

        stepLaunch.SetRunning("Locating NMS.exe...");
        var nmsExe = ResolveNmsExecutablePath(_settings.Current.NmsGameDir);
        if (nmsExe is null)
        {
            var msg = $"NMS.exe not found (configured: '{_settings.Current.NmsGameDir}'). Configure your game folder in Settings.";
            AppendLog(LogSeverity.Warning, msg);
            op.AddLog(msg);
            stepLaunch.SetError("NMS.exe not found.");
            op.Complete(false, msg, installedPath);
            return;
        }

        try
        {
            if (System.Diagnostics.Process.GetProcessesByName("NMS").Length > 0)
            {
                AppendLog(LogSeverity.Important, "No Man's Sky is already running.");
                op.AddLog("NMS.exe process is already active.");
                stepLaunch.SetSuccess("No Man's Sky is already running.");
                op.Complete(true, "Mod installed; No Man's Sky is already running.", installedPath ?? nmsExe);
                return;
            }

            if (IsSteamNmsInstall(nmsExe))
            {
                try
                {
                    System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
                    {
                        FileName = "steam://rungameid/275850",
                        UseShellExecute = true
                    });
                    AppendLog(LogSeverity.Success, $"Launched No Man's Sky via Steam ({nmsExe})");
                    op.AddLog($"Started Steam App 275850 ({nmsExe})");
                    stepLaunch.SetSuccess("Launched via Steam (App 275850)");
                    op.Complete(true, "No Man's Sky launched via Steam!", installedPath ?? nmsExe);
                    _ = WatchNmsStartupForCrashAsync();
                    return;
                }
                catch (Exception steamEx)
                {
                    AppendLog(LogSeverity.Important, $"Steam URI launch unavailable ({steamEx.Message}); launching NMS.exe directly...");
                    op.AddLog($"Steam URI unavailable ({steamEx.Message}); falling back to direct NMS.exe...");
                }
            }

            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
            {
                FileName = nmsExe,
                WorkingDirectory = Path.GetDirectoryName(nmsExe)!,
                UseShellExecute = true
            });
            AppendLog(LogSeverity.Success, $"Launched {nmsExe}");
            op.AddLog($"Started {nmsExe}");
            stepLaunch.SetSuccess($"Launched {Path.GetFileName(nmsExe)}");
            op.Complete(true, $"Launched {nmsExe}", installedPath ?? nmsExe);
            _ = WatchNmsStartupForCrashAsync();
        }
        catch (Exception ex)
        {
            AppendLog(LogSeverity.Error, $"Failed to launch NMS.exe: {ex.Message}");
            op.AddLog($"Error: {ex.Message}");
            stepLaunch.SetError(ex.Message);
            op.Complete(false, $"Failed to launch NMS.exe: {ex.Message}", installedPath);
        }
    }

}
