using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class WorkspaceViewModel
{
    private void AppendTestLog(TestLogLine line)
    {
        if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
            _uiContext.Post(_ => TestLogs.Add(line), null);
        else
            TestLogs.Add(line);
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
        AppendLog(LogSeverity.Important, $"Packing {ActiveProject.Name}.orionmod...");
        await _luau.BuildProjectAsync(ActiveProject.RootDirectory, false, AppendLog);

        var modId = string.IsNullOrWhiteSpace(ActiveProject.ModId) ? "orion_mod" : ActiveProject.ModId;
        var builtFile = FindBuiltOrionMod(ActiveProject.RootDirectory, modId);
        if (builtFile is null)
        {
            AppendLog(LogSeverity.Warning, $"Built {modId}.orionmod not found after pack.");
            return;
        }

        var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
        var modsDir = Path.Combine(gameRoot, "GAMEDATA", "MODS");
        Directory.CreateDirectory(modsDir);
        var destPath = Path.Combine(modsDir, $"{modId}.orionmod");
        File.Copy(builtFile, destPath, overwrite: true);
        AppendLog(LogSeverity.Success, $"Installed {modId}.orionmod -> {destPath}");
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
            stepPack.SetRunning("Packing and copying .orionmod to GAMEDATA\\MODS...");
            try
            {
                await SaveAllAsync();
                await _luau.BuildProjectAsync(ActiveProject.RootDirectory, false, (sev, msg) =>
                {
                    AppendLog(sev, msg);
                    op.AddLog(msg);
                });
                var modId = string.IsNullOrWhiteSpace(ActiveProject.ModId) ? "orion_mod" : ActiveProject.ModId;
                var builtFile = FindBuiltOrionMod(ActiveProject.RootDirectory, modId);
                if (builtFile is not null)
                {
                    var gameRoot = ResolveGameRoot(_settings.Current.NmsGameDir);
                    var modsDir = Path.Combine(gameRoot, "GAMEDATA", "MODS");
                    Directory.CreateDirectory(modsDir);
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
