using System.Diagnostics;
using System.IO.Compression;
using System.Net.Http;
using System.Text.Json;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.Plugins;

public sealed class CommunityPluginInstallerService
{
    private static readonly HttpClient Http = CreateHttpClient();

    public string PluginsRoot { get; }
    public string RuntimesRoot { get; }

    public CommunityPluginInstallerService(string? customRoot = null)
    {
        var appData = customRoot ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "OrionStudio");
        PluginsRoot = Path.Combine(appData, "plugins");
        RuntimesRoot = Path.Combine(appData, "runtimes");
        Directory.CreateDirectory(PluginsRoot);
        Directory.CreateDirectory(RuntimesRoot);
    }

    private static HttpClient CreateHttpClient()
    {
        var c = new HttpClient { Timeout = TimeSpan.FromMinutes(10) };
        c.DefaultRequestHeaders.UserAgent.ParseAdd("OrionStudio-NMS-Luau/5.0");
        return c;
    }

    public string GetManifestPath(string pluginId) => Path.Combine(PluginsRoot, pluginId, "plugin.json");

    public PluginInstallManifest? LoadManifest(string pluginId)
    {
        var path = GetManifestPath(pluginId);
        if (!File.Exists(path)) return null;
        try { return JsonSerializer.Deserialize<PluginInstallManifest>(File.ReadAllText(path)); }
        catch { return null; }
    }

    public void SaveManifest(PluginInstallManifest manifest)
    {
        var dir = Path.Combine(PluginsRoot, manifest.Id);
        Directory.CreateDirectory(dir);
        File.WriteAllText(GetManifestPath(manifest.Id),
            JsonSerializer.Serialize(manifest, new JsonSerializerOptions { WriteIndented = true }));
    }

    public string ResolveInstallDir(string pluginId)
    {
        var m = LoadManifest(pluginId);
        if (m is not null && !string.IsNullOrWhiteSpace(m.LinkedPath) && Directory.Exists(m.LinkedPath))
            return m.LinkedPath;
        return Path.Combine(PluginsRoot, pluginId);
    }

    public bool IsPluginInstalled(string pluginId)
    {
        var dir = ResolveInstallDir(pluginId);
        if (!Directory.Exists(dir)) return false;
        return File.Exists(GetManifestPath(pluginId)) || Directory.EnumerateFileSystemEntries(dir).Any();
    }

    public List<PluginPrerequisiteStatus> CheckPrerequisites(string pluginId)
    {
        var list = new List<PluginPrerequisiteStatus>();
        switch (pluginId.ToLowerInvariant())
        {
            case "wav2wem":
                // wav2wem is a standalone binary with no external dependencies
                break;

            case "nmsdk-blender":
                var blender = FindBlenderExecutable();
                list.Add(new PluginPrerequisiteStatus
                {
                    Name = "Blender (3.6 / 4.x)",
                    IsSatisfied = !string.IsNullOrEmpty(blender),
                    Details = !string.IsNullOrEmpty(blender) ? blender : "Not found in Program Files",
                    AutoInstallHint = "winget install BlenderFoundation.Blender"
                });
                break;

            case "amumss-lua":
                list.Add(new PluginPrerequisiteStatus
                {
                    Name = "AMUMSS Bundled Lua / MODBUILDER",
                    IsSatisfied = true,
                    Details = "Included automatically inside AMUMSS GitHub release",
                    AutoInstallHint = "Auto-extracted with AMUMSS"
                });
                break;

            case "nms-py":
                var py = FindPythonExecutable();
                list.Add(new PluginPrerequisiteStatus
                {
                    Name = "Python 3.11+ Runtime",
                    IsSatisfied = !string.IsNullOrEmpty(py),
                    Details = !string.IsNullOrEmpty(py) ? py : "Will auto-download portable Python into OrionStudio/runtimes",
                    AutoInstallHint = "Auto-download Python 3.11 embeddable"
                });
                break;
        }
        return list;
    }

    public async Task<bool> EnsurePrerequisitesAsync(string pluginId, Action<string>? onProgress, CancellationToken ct = default)
    {
        var prereqs = CheckPrerequisites(pluginId);
        foreach (var pr in prereqs.Where(p => !p.IsSatisfied))
        {
            if (pluginId.Equals("nms-py", StringComparison.OrdinalIgnoreCase))
            {
                onProgress?.Invoke("Downloading portable Python 3.11 runtime...");
                var pyDir = Path.Combine(RuntimesRoot, "python311");
                Directory.CreateDirectory(pyDir);
                var zipPath = Path.Combine(RuntimesRoot, "python311.zip");
                using var resp = await Http.GetAsync("https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip", HttpCompletionOption.ResponseHeadersRead, ct);
                resp.EnsureSuccessStatusCode();
                await using (var fs = File.Create(zipPath))
                    await resp.Content.CopyToAsync(fs, ct);
                ZipFile.ExtractToDirectory(zipPath, pyDir, overwriteFiles: true);
                File.Delete(zipPath);
                onProgress?.Invoke($"✓ Portable Python installed at {pyDir}");
            }
            else if (pluginId.Equals("nmsdk-blender", StringComparison.OrdinalIgnoreCase) && CommandExists("winget", "--version", out _))
            {
                onProgress?.Invoke("Installing Blender via winget...");
                await RunProcessAsync("winget", "install -e --id BlenderFoundation.Blender --accept-package-agreements --accept-source-agreements", RuntimesRoot, ct);
            }
        }
        return true;
    }

    public async Task<GitHubUpdateCheckResult> CheckGitHubUpdateAsync(string pluginId, string repoUrl, CancellationToken ct = default)
    {
        if (!TryParseGitHubOwnerRepo(repoUrl, out var owner, out var repo))
            return new GitHubUpdateCheckResult(false, "", "", "Invalid GitHub URL");

        try
        {
            var apiUrl = $"https://api.github.com/repos/{owner}/{repo}/releases/latest";
            using var resp = await Http.GetAsync(apiUrl, ct);
            string latestTag;
            string downloadUrl;
            if (resp.IsSuccessStatusCode)
            {
                using var doc = JsonDocument.Parse(await resp.Content.ReadAsStringAsync(ct));
                var root = doc.RootElement;
                latestTag = root.TryGetProperty("tag_name", out var t) ? t.GetString() ?? "latest" : "latest";
                downloadUrl = root.TryGetProperty("zipball_url", out var z) ? z.GetString() ?? "" : "";
                if (root.TryGetProperty("assets", out var assets) && assets.ValueKind == JsonValueKind.Array)
                {
                    foreach (var a in assets.EnumerateArray())
                    {
                        var aname = a.TryGetProperty("name", out var n) ? n.GetString() ?? "" : "";
                        var aurl = a.TryGetProperty("browser_download_url", out var u) ? u.GetString() ?? "" : "";
                        if ((aname.EndsWith(".zip", StringComparison.OrdinalIgnoreCase) ||
                             aname.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) && !string.IsNullOrEmpty(aurl))
                        {
                            downloadUrl = aurl;
                            break;
                        }
                    }
                }
            }
            else
            {
                var defaultBranch = "main";
                try
                {
                    using var repoResp = await Http.GetAsync($"https://api.github.com/repos/{owner}/{repo}", ct);
                    if (repoResp.IsSuccessStatusCode)
                    {
                        using var repoDoc = JsonDocument.Parse(await repoResp.Content.ReadAsStringAsync(ct));
                        if (repoDoc.RootElement.TryGetProperty("default_branch", out var db) &&
                            !string.IsNullOrWhiteSpace(db.GetString()))
                        {
                            defaultBranch = db.GetString()!;
                        }
                    }
                }
                catch { }

                latestTag = defaultBranch;
                downloadUrl = $"https://github.com/{owner}/{repo}/archive/refs/heads/{defaultBranch}.zip";
            }

            var manifest = LoadManifest(pluginId);
            if (manifest is not null)
            {
                manifest.LastCheckedUtc = DateTime.UtcNow;
                SaveManifest(manifest);
            }

            var installedTag = manifest?.InstalledTag ?? "";
            var hasUpdate = !string.IsNullOrWhiteSpace(installedTag) &&
                            !string.Equals(installedTag, latestTag, StringComparison.OrdinalIgnoreCase);
            return new GitHubUpdateCheckResult(hasUpdate, latestTag, downloadUrl,
                hasUpdate ? $"Update available: {installedTag} -> {latestTag}" : $"Up to date ({latestTag})");
        }
        catch (Exception ex)
        {
            return new GitHubUpdateCheckResult(false, "", "", $"Update check failed: {ex.Message}");
        }
    }

    public async Task<(bool Ok, string Message)> AutoDownloadFromGitHubAsync(
        string pluginId,
        string repoUrl,
        string nmsGameDir,
        Action<string>? onProgress = null,
        CancellationToken ct = default)
    {
        onProgress?.Invoke("[1/4] Checking & installing prerequisites...");
        await EnsurePrerequisitesAsync(pluginId, onProgress, ct);

        onProgress?.Invoke("[2/4] Querying GitHub release...");
        var check = await CheckGitHubUpdateAsync(pluginId, repoUrl, ct);
        if (string.IsNullOrWhiteSpace(check.DownloadUrl))
            return (false, $"Could not resolve GitHub download URL for {repoUrl}.");

        var targetDir = Path.Combine(PluginsRoot, pluginId);
        Directory.CreateDirectory(targetDir);
        var tmpZip = Path.Combine(Path.GetTempPath(), $"orion_plugin_{pluginId}_{Guid.NewGuid():N}.zip");
        try
        {
            onProgress?.Invoke($"[2/4] Downloading {check.LatestTag} from GitHub...");
            var effectiveUrl = check.DownloadUrl;
            var effectiveTag = check.LatestTag;
            using (var resp = await Http.GetAsync(effectiveUrl, HttpCompletionOption.ResponseHeadersRead, ct))
            {
                if (resp.StatusCode == System.Net.HttpStatusCode.NotFound &&
                    (effectiveUrl.EndsWith("/refs/heads/main.zip", StringComparison.OrdinalIgnoreCase) ||
                     effectiveUrl.EndsWith("/refs/heads/master.zip", StringComparison.OrdinalIgnoreCase)))
                {
                    var altBranch = effectiveUrl.EndsWith("/refs/heads/main.zip", StringComparison.OrdinalIgnoreCase)
                        ? "master"
                        : "main";
                    var altUrl = effectiveUrl[..effectiveUrl.LastIndexOf("/refs/heads/", StringComparison.OrdinalIgnoreCase)]
                                 + $"/refs/heads/{altBranch}.zip";
                    onProgress?.Invoke($"[2/4] Branch '{effectiveTag}' not found, trying '{altBranch}'...");
                    using var altResp = await Http.GetAsync(altUrl, HttpCompletionOption.ResponseHeadersRead, ct);
                    altResp.EnsureSuccessStatusCode();
                    effectiveTag = altBranch;
                    await CopyResponseWithProgressAsync(altResp, tmpZip, onProgress, $"[2/4] Downloading {effectiveTag}", ct);
                }
                else
                {
                    resp.EnsureSuccessStatusCode();
                    await CopyResponseWithProgressAsync(resp, tmpZip, onProgress, $"[2/4] Downloading {effectiveTag}", ct);
                }
            }

            if (effectiveUrl.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) || pluginId.Equals("wav2wem", StringComparison.OrdinalIgnoreCase))
            {
                onProgress?.Invoke("[3/4] Installing executable binary...");
                var targetExeName = effectiveUrl.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)
                    ? Path.GetFileName(effectiveUrl)
                    : "wav2wem.exe";
                var destExe = Path.Combine(targetDir, targetExeName);
                File.Copy(tmpZip, destExe, overwrite: true);

                try
                {
                    // Se houver pasta toolchain/audio acessível no repositório, copia também para lá
                    string[] searchStarts = [AppContext.BaseDirectory, Directory.GetCurrentDirectory()];
                    foreach (var start in searchStarts)
                    {
                        var dir = new DirectoryInfo(start);
                        while (dir != null)
                        {
                            var candidate = Path.Combine(dir.FullName, "toolchain", "audio");
                            if (Directory.Exists(candidate))
                            {
                                File.Copy(tmpZip, Path.Combine(candidate, targetExeName), overwrite: true);
                                break;
                            }
                            dir = dir.Parent;
                        }
                    }
                }
                catch { }
            }
            else
            {
                onProgress?.Invoke("[3/4] Extracting plugin files...");
                ZipFile.ExtractToDirectory(tmpZip, targetDir, overwriteFiles: true);
            }

            SaveManifest(new PluginInstallManifest
            {
                Id = pluginId,
                RepoUrl = repoUrl,
                InstalledTag = effectiveTag,
                BridgeVersion = "1.0",
                LastCheckedUtc = DateTime.UtcNow
            });

            onProgress?.Invoke("[4/4] Applying Orion Studio bridge & re-integration...");
            var bridgeMsg = await ApplyBridgeAndIntegrateAsync(pluginId, targetDir, nmsGameDir, onProgress, ct);
            onProgress?.Invoke($"✓ {pluginId} ({effectiveTag}) ready! {bridgeMsg}");
            return (true, $"{pluginId} {effectiveTag} installed & integrated.");
        }
        finally
        {
            if (File.Exists(tmpZip)) try { File.Delete(tmpZip); } catch { }
        }
    }

    public async Task<(bool Ok, string Message)> InstallManualZipAsync(
        string pluginId,
        string zipPath,
        string repoUrl,
        string nmsGameDir,
        Action<string>? onProgress = null,
        CancellationToken ct = default)
    {
        if (!File.Exists(zipPath)) return (false, $"ZIP not found: {zipPath}");
        var targetDir = Path.Combine(PluginsRoot, pluginId);
        Directory.CreateDirectory(targetDir);
        onProgress?.Invoke($"Extracting {Path.GetFileName(zipPath)}...");
        ZipFile.ExtractToDirectory(zipPath, targetDir, overwriteFiles: true);

        SaveManifest(new PluginInstallManifest
        {
            Id = pluginId,
            RepoUrl = repoUrl,
            InstalledTag = "manual-zip",
            BridgeVersion = "1.0",
            LastCheckedUtc = DateTime.UtcNow
        });

        var bridgeMsg = await ApplyBridgeAndIntegrateAsync(pluginId, targetDir, nmsGameDir, onProgress, ct);
        onProgress?.Invoke($"✓ Installed from ZIP. {bridgeMsg}");
        return (true, $"Installed {pluginId} from ZIP.");
    }

    public async Task<(bool Ok, string Message)> LinkExistingFolderAsync(
        string pluginId,
        string folderPath,
        string repoUrl,
        string nmsGameDir,
        Action<string>? onProgress = null,
        CancellationToken ct = default)
    {
        if (!Directory.Exists(folderPath)) return (false, $"Folder not found: {folderPath}");
        SaveManifest(new PluginInstallManifest
        {
            Id = pluginId,
            RepoUrl = repoUrl,
            InstalledTag = "linked-local",
            LinkedPath = Path.GetFullPath(folderPath),
            BridgeVersion = "1.0",
            LastCheckedUtc = DateTime.UtcNow
        });

        var bridgeMsg = await ApplyBridgeAndIntegrateAsync(pluginId, folderPath, nmsGameDir, onProgress, ct);
        onProgress?.Invoke($"✓ Linked local folder. {bridgeMsg}");
        return (true, $"Linked {pluginId} -> {folderPath}");
    }

    public async Task<string> ApplyBridgeAndIntegrateAsync(
        string pluginId,
        string installDir,
        string nmsGameDir,
        Action<string>? onProgress = null,
        CancellationToken ct = default)
    {
        Directory.CreateDirectory(installDir);
        switch (pluginId.ToLowerInvariant())
        {
            case "wav2wem":
                return "wav2wem audio CLI ready for WEM encoding.";

            case "nmsdk-blender":
                var bridgePy = Path.Combine(installDir, "orion_blender_bridge.py");
                await File.WriteAllTextAsync(bridgePy, """
                    # Orion Studio <-> Blender NMSDK Bridge (Auto-generated)
                    import bpy, sys, os
                    argv = sys.argv
                    target = argv[argv.index("--") + 1] if "--" in argv and len(argv) > argv.index("--") + 1 else ""
                    if target and os.path.exists(target):
                        low = target.lower()
                        if low.endswith(".scene.mbin") and hasattr(bpy.ops, "nmsdk"):
                            bpy.ops.nmsdk.import_scene(filepath=target)
                        elif low.endswith(".fbx"):
                            bpy.ops.import_scene.fbx(filepath=target)
                        elif low.endswith((".glb", ".gltf")):
                            bpy.ops.import_scene.gltf(filepath=target)
                    """, ct);
                var blender = FindBlenderExecutable();
                if (!string.IsNullOrEmpty(blender))
                {
                    var addonZip = Directory.GetFiles(installDir, "*.zip", SearchOption.AllDirectories).FirstOrDefault();
                    if (!string.IsNullOrEmpty(addonZip))
                    {
                        onProgress?.Invoke("Installing NMSDK add-on into Blender via CLI...");
                        var expr = $"import bpy; bpy.ops.preferences.addon_install(filepath=r'{addonZip}'); bpy.ops.preferences.addon_enable(module='nmsdk'); bpy.ops.wm.save_userpref()";
                        await RunProcessAsync(blender, $"--background --python-expr \"{expr}\"", installDir, ct);
                    }
                    return "Blender bridge ready.";
                }
                return "Blender bridge written (install Blender to enable direct launch).";

            case "amumss-lua":
                var runnerBat = Path.Combine(installDir, "orion_amumss_runner.bat");
                var buildMod = Directory.GetFiles(installDir, "BUILDMOD.bat", SearchOption.AllDirectories).FirstOrDefault() ?? Path.Combine(installDir, "BUILDMOD.bat");
                var amumssDir = Path.GetDirectoryName(buildMod) ?? installDir;
                if (File.Exists(buildMod))
                {
                    SemanticAnchorPatcher.ApplyAnchorPatch(
                        buildMod,
                        "pause",
                        "if defined ORION_NON_INTERACTIVE goto :eof",
                        insertBefore: true,
                        commentPrefix: "REM");
                }
                await File.WriteAllTextAsync(runnerBat, $"""
                    @echo off
                    set ORION_NON_INTERACTIVE=1
                    cd /d "{amumssDir}"
                    if exist "BUILDMOD_AUTO.bat" (
                        call BUILDMOD_AUTO.bat < nul
                    ) else (
                        echo N | call BUILDMOD.bat < nul
                    )
                    """, ct);
                return $"AMUMSS non-interactive runner ready ({Path.GetFileName(amumssDir)}).";

            case "nms-py":
                var basePy = FindPythonExecutable();
                var venvDir = Path.Combine(installDir, ".venv");
                var venvPy = Path.Combine(venvDir, "Scripts", "python.exe");
                var pyMhfStatus = "pyMHF ready";

                if (!string.IsNullOrEmpty(basePy))
                {
                    if (!File.Exists(venvPy))
                    {
                        onProgress?.Invoke("[4/4] Creating isolated Python venv for NMS.py + pyMHF...");
                        await RunProcessAsync(basePy, $"-m venv \"{venvDir}\"", installDir, ct);
                    }
                    var pipPy = File.Exists(venvPy) ? venvPy : basePy;
                    var nmsExePath = Path.Combine(nmsGameDir ?? "", "Binaries", "NMS.exe");
                    string? nmspySpec = "nmspy";
                    if (File.Exists(nmsExePath))
                    {
                        var fv = FileVersionInfo.GetVersionInfo(nmsExePath).FileVersion?.Trim();
                        if (!string.IsNullOrWhiteSpace(fv) && fv.All(char.IsDigit))
                            nmspySpec = $"nmspy=={fv}.0";
                    }
                    onProgress?.Invoke($"[4/4] Installing pyMHF and {nmspySpec} via pip...");
                    var pipRc = await RunProcessAsync(pipPy, $"-m pip install --upgrade pymhf {nmspySpec}", installDir, ct);
                    if (pipRc != 0 && nmspySpec != "nmspy")
                        pipRc = await RunProcessAsync(pipPy, "-m pip install --upgrade pymhf nmspy", installDir, ct);
                    pyMhfStatus = pipRc == 0
                        ? $"pyMHF + {nmspySpec} installed in plugin venv."
                        : "pyMHF pip install returned non-zero (run 'pip install pymhf nmspy' manually if offline).";
                }
                else
                {
                    pyMhfStatus = "Python not found; install Python 3.11+ and run 'pip install pymhf nmspy'.";
                }

                var modsDir = Path.Combine(installDir, "mods");
                Directory.CreateDirectory(modsDir);
                EnsurePyMhfLocalConfig(modsDir, nmsGameDir);
                var tomlPath = Path.Combine(installDir, "pymhf.toml");
                if (!File.Exists(tomlPath))
                {
                    await File.WriteAllTextAsync(tomlPath, $"""
                        [pymhf]
                        mod_dir = "{modsDir.Replace("\\", "/")}"
                        game_dir = "{nmsGameDir?.Replace("\\", "/") ?? ""}"
                        """, ct);
                }

                var launcherPy = Path.Combine(installDir, "orion_nmspy_launcher.py");
                await File.WriteAllTextAsync(launcherPy, """
                    # Orion Studio <-> NMS.py + pyMHF Launcher & Live Log Bridge
                    import sys, subprocess

                    print("[Orion->NMS.py] Launching pyMHF with nmspy...")
                    sys.stdout.flush()
                    try:
                        rc = subprocess.call([sys.executable, "-m", "pymhf", "run", "nmspy"])
                        sys.exit(rc)
                    except Exception as e:
                        print(f"[Orion->NMS.py] Launch note: {e}")
                    """, ct);
                return $"NMS.py + pyMHF bridge ready ({pyMhfStatus})";

            default:
                return "Bridge configured.";
        }
    }

    private static async Task CopyResponseWithProgressAsync(
        HttpResponseMessage resp,
        string destPath,
        Action<string>? onProgress,
        string label,
        CancellationToken ct)
    {
        var total = resp.Content.Headers.ContentLength;
        await using var input = await resp.Content.ReadAsStreamAsync(ct);
        await using var output = File.Create(destPath);
        var buffer = new byte[81920];
        long downloaded = 0;
        var sw = Stopwatch.StartNew();
        long lastReportMs = 0;

        while (true)
        {
            var read = await input.ReadAsync(buffer.AsMemory(0, buffer.Length), ct);
            if (read == 0) break;
            await output.WriteAsync(buffer.AsMemory(0, read), ct);
            downloaded += read;

            if (sw.ElapsedMilliseconds - lastReportMs >= 900)
            {
                lastReportMs = sw.ElapsedMilliseconds;
                var mb = downloaded / (1024.0 * 1024.0);
                if (total is > 0)
                {
                    var totalMb = total.Value / (1024.0 * 1024.0);
                    var pct = (int)Math.Min(100, downloaded * 100L / total.Value);
                    onProgress?.Invoke($"{label}: {mb:0.0} / {totalMb:0.0} MB ({pct}%)");
                }
                else
                {
                    onProgress?.Invoke($"{label}: {mb:0.0} MB downloaded...");
                }
            }
        }
        onProgress?.Invoke($"{label}: {downloaded / (1024.0 * 1024.0):0.0} MB (100%)");
    }

    private static async Task<string?> TryDownloadLatestLibMbinAsync(string installDir, CancellationToken ct)
    {
        try
        {
            using var resp = await Http.GetAsync("https://api.github.com/repos/monkeyman192/MBINCompiler/releases/latest", ct);
            if (!resp.IsSuccessStatusCode) return null;
            using var doc = JsonDocument.Parse(await resp.Content.ReadAsStringAsync(ct));
            if (!doc.RootElement.TryGetProperty("assets", out var assets) || assets.ValueKind != JsonValueKind.Array)
                return null;
            string? dllUrl = null;
            foreach (var a in assets.EnumerateArray())
            {
                var name = a.TryGetProperty("name", out var nEl) ? nEl.GetString() ?? "" : "";
                if (name.Equals("libMBIN.dll", StringComparison.OrdinalIgnoreCase))
                {
                    dllUrl = a.TryGetProperty("browser_download_url", out var uEl) ? uEl.GetString() : null;
                    break;
                }
            }
            if (string.IsNullOrWhiteSpace(dllUrl)) return null;
            var dst = Path.Combine(installDir, "libMBIN.dll");
            using var dllResp = await Http.GetAsync(dllUrl, HttpCompletionOption.ResponseHeadersRead, ct);
            if (!dllResp.IsSuccessStatusCode) return null;
            await using (var fs = File.Create(dst))
                await dllResp.Content.CopyToAsync(fs, ct);
            return dst;
        }
        catch { return null; }
    }

    public async Task<(bool Ok, string Message)> LaunchInBlenderAsync(string modelOrScenePath)
    {
        var blender = FindBlenderExecutable();
        if (string.IsNullOrEmpty(blender))
            return (false, "Blender executable not found. Install Blender or configure nmsdk-blender.");
        var bridgePy = Path.Combine(ResolveInstallDir("nmsdk-blender"), "orion_blender_bridge.py");
        var args = File.Exists(bridgePy)
            ? $"--python \"{bridgePy}\" -- \"{modelOrScenePath}\""
            : $"\"{modelOrScenePath}\"";
        Process.Start(new ProcessStartInfo(blender, args) { UseShellExecute = true });
        await Task.CompletedTask;
        return (true, $"Opened {Path.GetFileName(modelOrScenePath)} in Blender.");
    }

    public static string FindBlenderExecutable()
    {
        var baseDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Blender Foundation");
        if (Directory.Exists(baseDir))
        {
            var found = Directory.GetFiles(baseDir, "blender.exe", SearchOption.AllDirectories)
                .OrderByDescending(x => x)
                .FirstOrDefault();
            if (!string.IsNullOrEmpty(found)) return found;
        }
        return CommandExists("blender", "--version", out _) ? "blender" : string.Empty;
    }

    public string GetPyMhfModsDirectory()
    {
        var cfgPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "pymhf", "nmspy", "pymhf.local.toml");
        if (File.Exists(cfgPath))
        {
            foreach (var line in File.ReadAllLines(cfgPath))
            {
                var trimmed = line.Trim();
                if (trimmed.StartsWith("mod_dir", StringComparison.OrdinalIgnoreCase) && trimmed.Contains('='))
                {
                    var val = trimmed[(trimmed.IndexOf('=') + 1)..].Trim().Trim('"', '\'');
                    if (!string.IsNullOrWhiteSpace(val)) return val;
                }
            }
        }
        return Path.Combine(ResolveInstallDir(ProjectBackendResolver.NmsPy), "mods");
    }

    public void EnsurePyMhfLocalConfig(string modsDir, string? nmsGameDir = null)
    {
        try
        {
            Directory.CreateDirectory(modsDir);
            var pyMhfCfgDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                "pymhf", "nmspy");
            Directory.CreateDirectory(pyMhfCfgDir);

            // Remove stale .config_in_progress so pyMHF never re-triggers the tkinter dialog
            var inProgress = Path.Combine(pyMhfCfgDir, ".config_in_progress");
            if (File.Exists(inProgress)) File.Delete(inProgress);

            var localToml = Path.Combine(pyMhfCfgDir, "pymhf.local.toml");
            var escapedMods = modsDir.Replace("\\", "/");

            // Base from nmspy's official pymhf.toml so steam_gameid, internal_mod_dir, logging & gui stay intact
            var nmspyBaseToml = Path.Combine(
                ResolveInstallDir(ProjectBackendResolver.NmsPy),
                ".venv", "Lib", "site-packages", "nmspy", "pymhf.toml");
            var baseContent = File.Exists(nmspyBaseToml)
                ? File.ReadAllText(nmspyBaseToml).TrimEnd()
                : """
                  [pymhf]
                  exe = "NMS.exe"
                  steam_gameid = 275850
                  start_paused = true
                  default_mod_save_dir = "{EXE_DIR}"

                  [pymhf.logging]
                  log_level = "info"
                  window_name_override = "NMS.py"
                  log_dir = "{EXE_DIR}"

                  [pymhf.gui]
                  shown = true
                  scale = 1
                  """;

            var sb = new System.Text.StringBuilder();
            sb.AppendLine(baseContent);
            sb.AppendLine();
            sb.AppendLine("[pymhf.local_config]");
            sb.AppendLine($"mod_dir = \"{escapedMods}\"");
            File.WriteAllText(localToml, sb.ToString());
        }
        catch { }
    }

    public string FindPythonExecutable()
    {
        var nmsPyVenv = Path.Combine(PluginsRoot, ProjectBackendResolver.NmsPy, ".venv", "Scripts", "python.exe");
        if (File.Exists(nmsPyVenv) && !IsWindowsStoreVenv(nmsPyVenv))
            return nmsPyVenv;

        var standardPy = FindStandardNonStorePython();
        if (!string.IsNullOrEmpty(standardPy))
            return standardPy;

        var portable = Path.Combine(RuntimesRoot, "python311", "python.exe");
        if (File.Exists(portable)) return portable;
        return CommandExists("python", "--version", out _) ? "python" : string.Empty;
    }

    private static bool IsWindowsStoreVenv(string venvPythonExe)
    {
        try
        {
            var cfg = Path.Combine(Path.GetDirectoryName(Path.GetDirectoryName(venvPythonExe)!)!, "pyvenv.cfg");
            if (File.Exists(cfg))
                return File.ReadAllText(cfg).Contains("WindowsApps", StringComparison.OrdinalIgnoreCase);
        }
        catch { }
        return false;
    }

    private static string FindStandardNonStorePython()
    {
        var localPrograms = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python");
        var candidates = new[]
        {
            Path.Combine(localPrograms, "Python312", "python.exe"),
            Path.Combine(localPrograms, "Python311", "python.exe"),
            Path.Combine(localPrograms, "Python313", "python.exe"),
            @"C:\Python312\python.exe",
            @"C:\Python311\python.exe",
            @"C:\Python313\python.exe"
        };
        foreach (var c in candidates)
        {
            if (File.Exists(c)) return c;
        }
        return string.Empty;
    }

    private static bool CommandExists(string exe, string args, out string output)
    {
        output = string.Empty;
        try
        {
            using var p = Process.Start(new ProcessStartInfo(exe, args)
            {
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true
            });
            if (p is null) return false;
            output = p.StandardOutput.ReadToEnd().Trim();
            p.WaitForExit(3000);
            return p.ExitCode == 0;
        }
        catch { return false; }
    }

    private static async Task<int> RunProcessAsync(string exe, string args, string cwd, CancellationToken ct)
    {
        using var p = Process.Start(new ProcessStartInfo(exe, args)
        {
            WorkingDirectory = cwd,
            UseShellExecute = false,
            CreateNoWindow = true
        });
        if (p is null) return 1;
        await p.WaitForExitAsync(ct);
        return p.ExitCode;
    }

    public static bool TryParseGitHubOwnerRepo(string url, out string owner, out string repo)
    {
        owner = string.Empty;
        repo = string.Empty;
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri)) return false;
        var segs = uri.AbsolutePath.Trim('/').Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segs.Length < 2) return false;
        owner = segs[0];
        repo = segs[1].EndsWith(".git", StringComparison.OrdinalIgnoreCase) ? segs[1][..^4] : segs[1];
        return true;
    }
}
