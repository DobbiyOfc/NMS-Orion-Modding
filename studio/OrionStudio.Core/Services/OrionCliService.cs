using System.Diagnostics;
using System.Text;
using System.Text.Json;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public sealed record CliExecutionResult(int ExitCode, string StdOut, string StdErr, TimeSpan Elapsed);

public sealed class OrionCliService
{
    public string RepoRoot { get; private set; } = string.Empty;
    public string SdkRoot { get; private set; } = string.Empty;
    public bool UseSdkIntegration { get; set; } = true;

    public string OrionBatPath => string.IsNullOrEmpty(RepoRoot) ? string.Empty : Path.Combine(RepoRoot, "orion.bat");
    public string OrionCliPyPath => string.IsNullOrEmpty(SdkRoot) ? string.Empty : Path.Combine(SdkRoot, "cli", "orion_cli.py");
    public string VenvPythonPath => string.IsNullOrEmpty(RepoRoot) ? string.Empty : Path.Combine(RepoRoot, ".venv", "Scripts", "python.exe");

    public bool IsSdkAvailable =>
        UseSdkIntegration &&
        !string.IsNullOrWhiteSpace(SdkRoot) &&
        (File.Exists(OrionCliPyPath) || File.Exists(OrionBatPath));

    public OrionCliService()
    {
        var detected = TryDetectSdkRoot();
        if (!string.IsNullOrWhiteSpace(detected))
            SetSdkLocation(detected);
    }

    public void Configure(string? sdkOrRepoPath, bool useSdkIntegration)
    {
        UseSdkIntegration = useSdkIntegration;
        if (string.IsNullOrWhiteSpace(sdkOrRepoPath))
        {
            RepoRoot = string.Empty;
            SdkRoot = string.Empty;
            return;
        }
        SetSdkLocation(sdkOrRepoPath.Trim());
    }

    public void SetRepoRoot(string root) => SetSdkLocation(root);

    public void SetSdkLocation(string path)
    {
        if (string.IsNullOrWhiteSpace(path) || !Directory.Exists(path))
        {
            RepoRoot = string.Empty;
            SdkRoot = string.Empty;
            return;
        }

        var full = Path.GetFullPath(path);
        // User can point either to the "sdk" folder itself OR to the parent repo folder containing "sdk/"
        if (File.Exists(Path.Combine(full, "cli", "orion_cli.py")) || Directory.Exists(Path.Combine(full, "luau")))
        {
            SdkRoot = full;
            RepoRoot = Directory.GetParent(full)?.FullName ?? full;
        }
        else if (Directory.Exists(Path.Combine(full, "sdk")))
        {
            RepoRoot = full;
            SdkRoot = Path.Combine(full, "sdk");
        }
        else
        {
            RepoRoot = full;
            SdkRoot = Path.Combine(full, "sdk");
        }
    }

    public static string? TryDetectSdkRoot()
    {
        foreach (var envName in new[] { "ORION_SDK_ROOT", "ORION_REPO_ROOT" })
        {
            var envVal = Environment.GetEnvironmentVariable(envName);
            if (!string.IsNullOrWhiteSpace(envVal) && Directory.Exists(envVal))
            {
                var envSdk = Path.Combine(envVal, "sdk");
                if (File.Exists(Path.Combine(envSdk, "cli", "orion_cli.py")))
                    return envSdk;
                if (File.Exists(Path.Combine(envVal, "cli", "orion_cli.py")))
                    return envVal;
            }
        }

        string[] candidates =
        [
            AppContext.BaseDirectory,
            Directory.GetCurrentDirectory()
        ];

        foreach (var start in candidates)
        {
            var dir = new DirectoryInfo(start);
            while (dir is not null)
            {
                var sdkCandidate = Path.Combine(dir.FullName, "sdk");
                if (File.Exists(Path.Combine(sdkCandidate, "cli", "orion_cli.py")))
                    return sdkCandidate;
                if (File.Exists(Path.Combine(dir.FullName, "cli", "orion_cli.py")))
                    return dir.FullName;
                dir = dir.Parent;
            }
        }
        return null;
    }

    public string ResolvePythonExecutable()
        => !string.IsNullOrEmpty(VenvPythonPath) && File.Exists(VenvPythonPath) ? VenvPythonPath : "python";

    public async Task<CliExecutionResult> RunOrionAsync(
        string[] args,
        Action<LogSeverity, string>? onLog = null,
        CancellationToken ct = default)
    {
        if (!IsSdkAvailable)
        {
            var msg = "Orion SDK is not linked (running in Standalone mode).";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return new CliExecutionResult(1, "", msg, TimeSpan.Zero);
        }

        ProcessStartInfo psi;
        if (File.Exists(OrionBatPath))
        {
            psi = new ProcessStartInfo
            {
                FileName = "cmd.exe",
                Arguments = "/c \"\"" + OrionBatPath + "\" " + string.Join(" ", args.Select(QuoteArg)) + "\"",
                WorkingDirectory = RepoRoot,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
        }
        else
        {
            psi = new ProcessStartInfo
            {
                FileName = ResolvePythonExecutable(),
                Arguments = QuoteArg(OrionCliPyPath) + " " + string.Join(" ", args.Select(QuoteArg)),
                WorkingDirectory = RepoRoot,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            psi.Environment["PYTHONPATH"] = RepoRoot;
        }

        return await ExecuteProcessAsync(psi, onLog, ct);
    }

    public async Task<CliExecutionResult> RunPythonScriptAsync(
        string relativeScriptPath,
        string[] args,
        Action<LogSeverity, string>? onLog = null,
        CancellationToken ct = default)
    {
        var script = Path.Combine(RepoRoot, relativeScriptPath);
        if (!File.Exists(script))
        {
            var msg = $"Script not found: {script}";
            onLog?.Invoke(LogSeverity.Warning, msg);
            return new CliExecutionResult(1, "", msg, TimeSpan.Zero);
        }

        var psi = new ProcessStartInfo
        {
            FileName = ResolvePythonExecutable(),
            Arguments = QuoteArg(script) + " " + string.Join(" ", args.Select(QuoteArg)),
            WorkingDirectory = RepoRoot,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        psi.Environment["PYTHONPATH"] = RepoRoot;
        return await ExecuteProcessAsync(psi, onLog, ct);
    }

    public async Task<int> RunOrionStreamingAsync(
        string[] args,
        Func<string, Task> onStdoutLineAsync,
        CancellationToken ct = default)
    {
        if (!IsSdkAvailable) return 1;

        var psi = new ProcessStartInfo
        {
            FileName = ResolvePythonExecutable(),
            Arguments = QuoteArg(OrionCliPyPath) + " " + string.Join(" ", args.Select(QuoteArg)),
            WorkingDirectory = RepoRoot,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        psi.Environment["PYTHONPATH"] = RepoRoot;

        using var proc = new Process { StartInfo = psi };
        proc.Start();

        using var reg = ct.Register(() =>
        {
            try { if (!proc.HasExited) proc.Kill(entireProcessTree: true); } catch { }
        });

        while (!ct.IsCancellationRequested)
        {
            var line = await proc.StandardOutput.ReadLineAsync(ct);
            if (line is null) break;
            if (!string.IsNullOrWhiteSpace(line))
                await onStdoutLineAsync(line);
        }

        await proc.WaitForExitAsync(ct);
        return proc.ExitCode;
    }

    public async Task<T?> RunOrionJsonAsync<T>(string[] args, CancellationToken ct = default)
    {
        var res = await RunOrionAsync(args, null, ct);
        if (string.IsNullOrWhiteSpace(res.StdOut)) return default;
        var idx = res.StdOut.IndexOfAny(['{', '[']);
        if (idx < 0) return default;
        return JsonSerializer.Deserialize<T>(res.StdOut[idx..]);
    }

    private static async Task<CliExecutionResult> ExecuteProcessAsync(
        ProcessStartInfo psi,
        Action<LogSeverity, string>? onLog,
        CancellationToken ct)
    {
        var sw = Stopwatch.StartNew();
        var stdout = new StringBuilder();
        var stderr = new StringBuilder();

        using var proc = new Process { StartInfo = psi };
        proc.OutputDataReceived += (_, e) =>
        {
            if (e.Data is null) return;
            stdout.AppendLine(e.Data);
            onLog?.Invoke(ClassifyLog(e.Data), e.Data);
        };
        proc.ErrorDataReceived += (_, e) =>
        {
            if (e.Data is null) return;
            stderr.AppendLine(e.Data);
            onLog?.Invoke(LogSeverity.Error, e.Data);
        };

        proc.Start();
        proc.BeginOutputReadLine();
        proc.BeginErrorReadLine();
        await proc.WaitForExitAsync(ct);
        sw.Stop();

        return new CliExecutionResult(proc.ExitCode, stdout.ToString(), stderr.ToString(), sw.Elapsed);
    }

    private static LogSeverity ClassifyLog(string line)
    {
        if (line.Contains("ERROR", StringComparison.OrdinalIgnoreCase) || line.Contains("FAIL", StringComparison.OrdinalIgnoreCase))
            return LogSeverity.Error;
        if (line.Contains("WARN", StringComparison.OrdinalIgnoreCase))
            return LogSeverity.Warning;
        if (line.Contains("Success", StringComparison.OrdinalIgnoreCase) || line.Contains("[OK]", StringComparison.OrdinalIgnoreCase))
            return LogSeverity.Success;
        return LogSeverity.Important;
    }

    private static string QuoteArg(string a) =>
        a.Length == 0 ? "\"\"" : a.IndexOfAny([' ', '\t', '"']) >= 0 ? $"\"{a.Replace("\"", "\\\"")}\"" : a;
}
