using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed class DevConsoleLine
{
    public string Timestamp { get; init; } = string.Empty;
    public LogSeverity Severity { get; init; } = LogSeverity.Important;
    public string Source { get; init; } = string.Empty;
    public string Message { get; init; } = string.Empty;
    public string Formatted => string.IsNullOrEmpty(Source)
        ? $"[{Timestamp}] {Message}"
        : $"[{Timestamp}] [{Source}] {Message}";
    public string ColorHex => Severity switch
    {
        LogSeverity.Error => "#F87171",
        LogSeverity.Warning => "#FBBF24",
        LogSeverity.Success => "#4ADE80",
        LogSeverity.Debug => "#818CF8",
        _ => "#E2E8F0"
    };
}

public sealed partial class WorkspaceViewModel
{
    private readonly List<DevConsoleLine> _allDevConsoleLines = [];
    private readonly Dictionary<string, long> _liveLogOffsets = new(StringComparer.OrdinalIgnoreCase);
    private System.Timers.Timer? _liveLogTimer;
    private int _liveLogPollLock;
    private int _telemetryTickCounter;

    partial void OnDevFilterErrorsOnlyChanged(bool value) => RefreshDevConsoleFilter();
    partial void OnDevFilterQueryChanged(string value) => RefreshDevConsoleFilter();

    [RelayCommand]
    private void ToggleDeveloperMode()
    {
        IsDeveloperMode = !IsDeveloperMode;
        var cfg = _settings.Load();
        cfg.DeveloperMode = IsDeveloperMode;
        _settings.Save(cfg);

        if (IsDeveloperMode)
        {
            StartLiveLogWatcher();
            AppendDevConsoleLine(LogSeverity.Success, "DevConsole", "Developer Mode ENABLED — Real-time log stream & debug console active (devs only).");
            AppendLog(LogSeverity.Important, "[DevMode] Developer Console & Real-Time Logs enabled.");
        }
        else
        {
            StopLiveLogWatcher();
            if (ActiveOutputTabIndex >= 4) ActiveOutputTabIndex = 0;
            AppendLog(LogSeverity.Important, "[DevMode] Developer Console hidden.");
        }
    }

    public void StartLiveLogWatcher()
    {
        if (_liveLogTimer is not null) return;
        _liveLogTimer = new System.Timers.Timer(350) { AutoReset = true };
        _liveLogTimer.Elapsed += async (_, _) => await PollLiveLogsAndTelemetryAsync();
        _liveLogTimer.Start();
        _ = PollLiveLogsAndTelemetryAsync();
    }

    public void StopLiveLogWatcher()
    {
        if (_liveLogTimer is null) return;
        _liveLogTimer.Stop();
        _liveLogTimer.Dispose();
        _liveLogTimer = null;
        UpdateLiveConnectedState(false);
    }

    private void UpdateLiveConnectedState(bool connected)
    {
        if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
            _uiContext.Post(_ => IsLiveLogConnected = connected, null);
        else
            IsLiveLogConnected = connected;
    }

    private IEnumerable<string> GetDevLogCandidatePaths()
    {
        var list = new List<string>();
        if (!string.IsNullOrEmpty(_cli.RepoRoot))
        {
            list.Add(Path.Combine(_cli.RepoRoot, "runtime", "telemetry", "orion_luau.log"));
            list.Add(Path.Combine(_cli.RepoRoot, "runtime", "mods_data", "orion_luau.log"));
            list.Add(Path.Combine(_cli.RepoRoot, "live_telemetry", "orion_boot_trace.log"));
        }
        var nmsDir = _settings.Current.NmsGameDir;
        if (!string.IsNullOrWhiteSpace(nmsDir))
            list.Add(Path.Combine(nmsDir, "Binaries", "OrionData", "orion_luau.log"));
        return list.Distinct(StringComparer.OrdinalIgnoreCase);
    }

    private async Task PollLiveLogsAndTelemetryAsync()
    {
        if (!IsDeveloperMode) return;
        if (Interlocked.Exchange(ref _liveLogPollLock, 1) == 1) return;
        try
        {
            bool anyLogExists = false;
            var newEntries = new List<DevConsoleLine>();

            foreach (var path in GetDevLogCandidatePaths())
            {
                if (!File.Exists(path)) continue;
                anyLogExists = true;
                try
                {
                    using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                    long prevOffset = _liveLogOffsets.TryGetValue(path, out var off) ? off : Math.Max(0, fs.Length - 16384);
                    if (fs.Length < prevOffset) prevOffset = 0; // file truncated/rotated
                    if (fs.Length == prevOffset) continue;

                    fs.Seek(prevOffset, SeekOrigin.Begin);
                    using var sr = new StreamReader(fs);
                    string? line;
                    while ((line = await sr.ReadLineAsync()) is not null)
                    {
                        if (!string.IsNullOrWhiteSpace(line))
                            newEntries.Add(ParseRawRuntimeLogLine(line, Path.GetFileName(path)));
                    }
                    _liveLogOffsets[path] = fs.Position;
                }
                catch { }
            }

            if (newEntries.Count > 0 && !IsDevLogPaused)
            {
                Action apply = () =>
                {
                    foreach (var e in newEntries)
                    {
                        AddDevConsoleLineCore(e);
                        if (e.Severity is LogSeverity.Error or LogSeverity.Warning)
                            AppendLogCore(e.Severity, $"[{e.Source}] {e.Message}");
                    }
                };
                if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
                    _uiContext.Post(_ => apply(), null);
                else
                    apply();
            }

            _telemetryTickCounter++;
            if (_telemetryTickCounter % 3 == 0)
            {
                var snap = await _ipc.ReadLiveSnapshotAsync();
                UpdateLiveConnectedState(snap.Connected || anyLogExists);
                if (snap.Connected)
                {
                    if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
                        _uiContext.Post(_ => LiveTelemetry = snap, null);
                    else
                        LiveTelemetry = snap;
                }
            }
            else
            {
                UpdateLiveConnectedState(LiveTelemetry.Connected || anyLogExists);
            }
        }
        finally
        {
            Interlocked.Exchange(ref _liveLogPollLock, 0);
        }
    }

    private static DevConsoleLine ParseRawRuntimeLogLine(string raw, string fileName)
    {
        var sev = LogSeverity.Important;
        var ts = DateTime.Now.ToString("HH:mm:ss.fff");
        var src = fileName;
        var msg = raw;

        if (raw.Contains("[ERROR]", StringComparison.OrdinalIgnoreCase) || raw.Contains("EXCEPTION", StringComparison.OrdinalIgnoreCase) || raw.Contains("Failed to", StringComparison.OrdinalIgnoreCase))
            sev = LogSeverity.Error;
        else if (raw.Contains("[WARN]", StringComparison.OrdinalIgnoreCase))
            sev = LogSeverity.Warning;
        else if (raw.Contains("[DEBUG]", StringComparison.OrdinalIgnoreCase))
            sev = LogSeverity.Debug;

        // Parse optional [HH:MM:SS.mmm][OrionLuau][LEVEL][mod_id] message
        if (raw.StartsWith('[') && raw.Length > 14 && raw[3] == ':' && raw[6] == ':' && raw[13] == ']')
        {
            ts = raw.Substring(1, 12);
            msg = raw.Substring(14);
        }
        const string marker = "[OrionLuau]";
        int mIdx = msg.IndexOf(marker, StringComparison.Ordinal);
        if (mIdx >= 0)
        {
            var rest = msg.Substring(mIdx + marker.Length);
            if (rest.StartsWith('[') && rest.IndexOf(']') is int lvlEnd and > 0)
            {
                rest = rest.Substring(lvlEnd + 1);
                if (rest.StartsWith('[') && rest.IndexOf(']') is int modEnd and > 0)
                {
                    src = rest.Substring(1, modEnd - 1);
                    msg = rest.Substring(modEnd + 1).TrimStart();
                }
            }
        }

        return new DevConsoleLine { Timestamp = ts, Severity = sev, Source = src, Message = msg };
    }

    private void AppendDevConsoleLine(LogSeverity sev, string source, string message)
    {
        var entry = new DevConsoleLine
        {
            Timestamp = DateTime.Now.ToString("HH:mm:ss.fff"),
            Severity = sev,
            Source = source,
            Message = message
        };
        if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
            _uiContext.Post(_ => AddDevConsoleLineCore(entry), null);
        else
            AddDevConsoleLineCore(entry);
    }

    private void AddDevConsoleLineCore(DevConsoleLine entry)
    {
        _allDevConsoleLines.Add(entry);
        if (_allDevConsoleLines.Count > 2500)
        {
            _allDevConsoleLines.RemoveAt(0);
            if (FilteredDevConsoleLines.Count > 2500)
                FilteredDevConsoleLines.RemoveAt(0);
        }
        if (MatchesDevFilter(entry))
            FilteredDevConsoleLines.Add(entry);
    }

    private bool MatchesDevFilter(DevConsoleLine entry)
    {
        if (DevFilterErrorsOnly && entry.Severity != LogSeverity.Error && entry.Severity != LogSeverity.Warning)
            return false;
        if (!string.IsNullOrWhiteSpace(DevFilterQuery))
        {
            var q = DevFilterQuery.Trim();
            if (!entry.Formatted.Contains(q, StringComparison.OrdinalIgnoreCase))
                return false;
        }
        return true;
    }

    private void RefreshDevConsoleFilter()
    {
        FilteredDevConsoleLines.Clear();
        foreach (var item in _allDevConsoleLines.Where(MatchesDevFilter))
            FilteredDevConsoleLines.Add(item);
    }

    [RelayCommand]
    private void ClearDevConsole()
    {
        _allDevConsoleLines.Clear();
        FilteredDevConsoleLines.Clear();
    }

    [RelayCommand]
    private Task RunQuickDevCommandAsync(string cmd)
    {
        DevConsoleInput = cmd;
        return SendDevConsoleCommandAsync();
    }

    [RelayCommand]
    private async Task SendDevConsoleCommandAsync()
    {
        var raw = DevConsoleInput.Trim();
        if (string.IsNullOrWhiteSpace(raw)) return;
        DevConsoleInput = string.Empty;
        AppendDevConsoleLine(LogSeverity.Debug, "DEV>", raw);

        if (raw.Equals("clear", StringComparison.OrdinalIgnoreCase))
        {
            ClearDevConsole();
            return;
        }
        if (raw.Equals("help", StringComparison.OrdinalIgnoreCase))
        {
            AppendDevConsoleLine(LogSeverity.Important, "DevConsole",
                "Commands: mods | status | health | events | reload <mod_id> | globals <query> | overlay on|off | clear | <any Luau expression>");
            return;
        }

        var firstWord = raw.Split(' ', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault()?.ToLowerInvariant() ?? "";
        var knownVerbs = new HashSet<string> { "mods", "status", "health", "selftest", "events", "reload", "globals", "overlay", "eval" };
        var cmdToSend = knownVerbs.Contains(firstWord) ? raw : $"eval {raw}";

        var res = await _ipc.SendCommandAsync(cmdToSend, (sev, msg) => AppendDevConsoleLine(sev, "IPC", msg));
        var output = !string.IsNullOrWhiteSpace(res.StdOut) ? res.StdOut.Trim() : res.StdErr.Trim();
        if (!string.IsNullOrWhiteSpace(output))
        {
            var sev = output.Contains("\"ok\":false", StringComparison.OrdinalIgnoreCase) || res.ExitCode != 0
                ? LogSeverity.Error
                : LogSeverity.Success;
            AppendDevConsoleLine(sev, "OrionCore", output);
        }
    }

    public async Task RefreshLiveConflictsCountAsync()
    {
        try
        {
            var rep = await _benchmark.ScanConflictsAsync(_settings.Load().NmsGameDir);
            if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
                _uiContext.Post(_ => LiveConflictCount = rep.ConflictCount, null);
            else
                LiveConflictCount = rep.ConflictCount;
        }
        catch { }
    }

    private async Task WatchNmsStartupForCrashAsync()
    {
        try
        {
            var launchTime = DateTime.Now;
            System.Diagnostics.Process? nmsProc = null;
            for (int i = 0; i < 60; i++)
            {
                await Task.Delay(500);
                nmsProc = System.Diagnostics.Process.GetProcessesByName("NMS").FirstOrDefault();
                if (nmsProc is not null) break;
            }
            if (nmsProc is null) return;

            // Watch full lifetime of NMS.exe so even crashes after 30+ seconds trigger Mod Guard
            await nmsProc.WaitForExitAsync();
            var elapsed = (DateTime.Now - launchTime).TotalSeconds;
            int exitCode = 0;
            try { exitCode = nmsProc.ExitCode; } catch { }
            if (exitCode != 0 || elapsed < 25)
            {
                AppendLog(LogSeverity.Error, $"[ModGuard] NMS.exe exited abnormally (code 0x{exitCode:X} after {elapsed:0.0}s) — opening Mod Guard & Audit Center...");
                ModGuardRequested?.Invoke(this, $"NMS.exe crashed (exit code 0x{exitCode:X} after {elapsed:0.0}s)");
            }
        }
        catch { }
    }

    [RelayCommand]
    private async Task HotReloadAsync()
    {
        var op = new StudioOperationState
        {
            Title = "Hot Reload (OrionCore.dll)",
            Subtitle = "Live Luau VM & Telemetry IPC"
        };
        var stepIpc = new OperationStepItem { Title = "1. Send 'reload' IPC command", Detail = "Connecting to OrionCore.dll..." };
        var stepSnap = new OperationStepItem { Title = "2. Read Live Telemetry", Detail = "Waiting..." };
        op.Steps.Add(stepIpc);
        op.Steps.Add(stepSnap);
        OperationFeedbackRequested?.Invoke(this, op);

        ActiveOutputTabIndex = 2;
        stepIpc.SetRunning();
        var ipcRes = await _ipc.SendCommandAsync("reload", (sev, msg) =>
        {
            AppendLog(sev, msg);
            op.AddLog(msg);
        });
        var ipcOk = ipcRes.ExitCode == 0;
        if (ipcOk)
            stepIpc.SetSuccess("Reload acknowledged by OrionCore.dll");
        else
            stepIpc.SetWarning("OrionCore.dll IPC not connected (is NMS running with OrionCore?)");

        stepSnap.SetRunning("Querying scheduler & sandbox stats...");
        LiveTelemetry = await _ipc.ReadLiveSnapshotAsync();
        var telSummary = $"Frame: {LiveTelemetry.SchedulerFrameMs:0.00} ms | RAM: {LiveTelemetry.SandboxRamMb:0.0} MB | FPS: {LiveTelemetry.OverlayFps:0}";
        op.AddLog(telSummary);
        stepSnap.SetSuccess(telSummary);

        op.Complete(ipcOk, ipcOk ? $"Hot Reload complete — {telSummary}" : $"Hot Reload did not reach live game ({telSummary})", warning: !ipcOk);
    }

    [RelayCommand]
    private void ToggleSeverityFilter(string code)
    {
        switch (code)
        {
            case "E": ShowErrors = !ShowErrors; break;
            case "W": ShowWarnings = !ShowWarnings; break;
            case "S": ShowSuccess = !ShowSuccess; break;
            case "I": ShowImportant = !ShowImportant; break;
            case "D": ShowDebug = !ShowDebug; break;
        }
        RefreshVisibleLogs();
    }

    [RelayCommand]
    private void ClearLogs()
    {
        _allLogs.Clear();
        VisibleLogs.Clear();
    }

    [RelayCommand]
    private async Task SendReplEvalAsync()
    {
        var code = ReplInput.Trim();
        if (string.IsNullOrWhiteSpace(code)) return;
        ReplHistory.Add($"> {code}");
        var res = await _ipc.SendCommandAsync($"eval {code}", (sev, msg) => AppendLog(sev, msg));
        var output = !string.IsNullOrWhiteSpace(res.StdOut) ? res.StdOut.Trim() : res.StdErr.Trim();
        if (!string.IsNullOrWhiteSpace(output))
            ReplHistory.Add(output);
    }

    public void AppendLog(LogSeverity sev, string message)
    {
        if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
        {
            _uiContext.Post(_ => AppendLogCore(sev, message), null);
            return;
        }
        AppendLogCore(sev, message);
    }

    private void AppendLogCore(LogSeverity sev, string message)
    {
        var entry = new LogEntry { Severity = sev, Message = message };
        _allLogs.Add(entry);
        if (ShouldShow(sev)) VisibleLogs.Add(entry);
    }

    private void RefreshVisibleLogs()
    {
        VisibleLogs.Clear();
        foreach (var l in _allLogs.Where(e => ShouldShow(e.Severity)))
            VisibleLogs.Add(l);
    }

    private bool ShouldShow(LogSeverity sev) => sev switch
    {
        LogSeverity.Error => ShowErrors,
        LogSeverity.Warning => ShowWarnings,
        LogSeverity.Success => ShowSuccess,
        LogSeverity.Debug => ShowDebug,
        _ => ShowImportant
    };
}
