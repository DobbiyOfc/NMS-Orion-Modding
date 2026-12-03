using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.Json.Serialization;
using CommunityToolkit.Mvvm.ComponentModel;

namespace OrionStudio.Core.Services;

public sealed partial class McpToolOption : ObservableObject
{
    public string Id { get; init; } = string.Empty;
    public string Category { get; init; } = "READ";
    public string Description { get; init; } = string.Empty;

    [ObservableProperty]
    private bool _isEnabled = true;

    public string BadgeColorHex => Category switch
    {
        "WRITE" => "#16A34A",
        "BUILD" => "#D97706",
        "LIVE_IPC" => "#DC2626",
        _ => "#2563EB"
    };
}

public sealed class McpProjectConfig
{
    [JsonPropertyName("server_name")]
    public string ServerName { get; set; } = "orion-studio";

    [JsonPropertyName("target_project_dir")]
    public string TargetProjectDir { get; set; } = string.Empty;

    [JsonPropertyName("nms_game_dir")]
    public string NmsGameDir { get; set; } = string.Empty;

    [JsonPropertyName("read_only")]
    public bool ReadOnly { get; set; }

    [JsonPropertyName("allow_live_ipc")]
    public bool AllowLiveIpc { get; set; }

    [JsonPropertyName("notify_ui")]
    public bool NotifyUi { get; set; } = true;

    [JsonPropertyName("enabled_tools")]
    public List<string> EnabledTools { get; set; } = [];
}

public sealed record McpTestResult(bool Success, int ToolCount, long ElapsedMs, string Summary, string RawOutput);

public sealed class McpService
{
    private static readonly JsonSerializerOptions JsonPretty = new() { WriteIndented = true };
    private readonly OrionCliService _cli;

    public McpService(OrionCliService cli)
    {
        _cli = cli;
    }

    public string GetPythonExecutable()
        => _cli.ResolvePythonExecutable();

    public string GetServerScriptPath()
        => string.IsNullOrEmpty(_cli.SdkRoot) ? string.Empty : Path.Combine(_cli.SdkRoot, "mcp", "orion_mcp_server.py");

    public bool IsServerScriptAvailable =>
        _cli.IsSdkAvailable && File.Exists(GetServerScriptPath());

    public string GetConfigPath(string? projectDir)
    {
        if (!string.IsNullOrWhiteSpace(projectDir) && Directory.Exists(projectDir))
            return Path.Combine(projectDir, "orion_mcp.json");
        if (!string.IsNullOrWhiteSpace(_cli.SdkRoot))
            return Path.Combine(_cli.SdkRoot, "mcp", "orion_mcp.json");
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio", "orion_mcp.json");
    }

    public List<McpToolOption> CreateDefaultTools() =>
    [
        new() { Id = "orion_project_info", Category = "READ", Description = "Read orion_mod.json, .luaurc, and project file tree.", IsEnabled = true },
        new() { Id = "orion_list_projects", Category = "READ", Description = "List all mod projects under sdk/projects/.", IsEnabled = true },
        new() { Id = "orion_api_docs", Category = "READ", Description = "Search @orion/v1 & orion.screen Luau type definitions.", IsEnabled = true },
        new() { Id = "orion_pak_inspect", Category = "READ", Description = "Inspect, list, or search NMS HGPAK .pak archives.", IsEnabled = true },
        new() { Id = "orion_save_backups", Category = "READ", Description = "List or create SaveGuard snapshots (%AppData%\\HelloGames\\NMS).", IsEnabled = true },
        new() { Id = "orion_check_mod", Category = "READ", Description = "Validate orion_mod.json and Luau script syntax.", IsEnabled = true },
        new() { Id = "orion_build_mod", Category = "BUILD", Description = "Compile .luau -> .luauc bytecode and pack .orionmod.", IsEnabled = true },
        new() { Id = "orion_convert_3d", Category = "BUILD", Description = "Convert GLB/FBX/OBJ + PBR textures to NMS MBIN/DDS.", IsEnabled = true },
        new() { Id = "orion_compile_shader", Category = "BUILD", Description = "Compile GLSL #version 450 shaders to Vulkan SPIR-V.", IsEnabled = true },
        new() { Id = "orion_create_mod", Category = "WRITE", Description = "Create a new mod project (Orion Luau, NMS.py, NMSMB C#, AMUMSS).", IsEnabled = true },
        new() { Id = "orion_read_file", Category = "READ", Description = "Read any code, manifest, MXML, or JSON file.", IsEnabled = true },
        new() { Id = "orion_write_file", Category = "WRITE", Description = "Create or overwrite code/config files (.luau, .py, .cs, .lua, .mxml).", IsEnabled = true },
        new() { Id = "orion_edit_file", Category = "WRITE", Description = "Apply targeted search-and-replace edits to existing files.", IsEnabled = true },
        new() { Id = "orion_manage_files", Category = "WRITE", Description = "Organize folders & files (list, mkdir, move, copy, delete).", IsEnabled = true },
        new() { Id = "orion_view_image", Category = "READ", Description = "Visually inspect PNG/JPG/TGA and NMS .DDS textures (MCP image).", IsEnabled = true },
        new() { Id = "orion_preview_3d", Category = "READ", Description = "Render a 3D model/.SCENE.MBIN preview and return the PNG image.", IsEnabled = true },
        new() { Id = "orion_convert_texture", Category = "BUILD", Description = "Convert PNG/JPG/TGA images to NMS .DDS (DXT1/ATI2/BGRA8).", IsEnabled = true },
        new() { Id = "orion_mbin_tool", Category = "BUILD", Description = "Decompile .MBIN -> .MXML or compile .MXML -> .MBIN via OrionMBIN.", IsEnabled = true },
        new() { Id = "orion_run_tests", Category = "BUILD", Description = "Run multi-language checks, builds, and unit tests (Luau/Py/C#/Lua).", IsEnabled = true },
        new() { Id = "orion_install_mod", Category = "BUILD", Description = "Install/deploy a mod to GAMEDATA/MODS or nms-py/mods.", IsEnabled = true },
        new() { Id = "orion_audit_mods", Category = "READ", Description = "Audit installed mods across all backends for conflicts and logs.", IsEnabled = true },
        new() { Id = "orion_grep_search", Category = "READ", Description = "Fast regex/text code search across project files.", IsEnabled = true },
        new() { Id = "orion_find_files", Category = "READ", Description = "Find files and folders by glob/pattern across project.", IsEnabled = true },
        new() { Id = "orion_multi_edit", Category = "WRITE", Description = "Atomically apply multiple targeted edits to a file.", IsEnabled = true },
        new() { Id = "orion_launch_game", Category = "BUILD", Description = "Launch No Man's Sky via Steam, NMS.exe, or pyMHF (or check status).", IsEnabled = true },
        new() { Id = "orion_scene_tool", Category = "BUILD", Description = "Inspect/edit 3D models & .SCENE.MBIN (locators, lights, transforms, animations).", IsEnabled = true },
        new() { Id = "orion_project_assets", Category = "BUILD", Description = "Add/extract vanilla PCBANKS assets, sync updates, list/revert replacements, validate.", IsEnabled = true },
        new() { Id = "orion_config_tool", Category = "WRITE", Description = "Read or merge-patch orion_mod.json, .luaurc, orion_mcp.json, project.orionproj.", IsEnabled = true },
        new() { Id = "orion_exml_tool", Category = "BUILD", Description = "Generate 5.58+ EXML patches, patch-gen, LocTable.MXML, and additive items.", IsEnabled = true },
        new() { Id = "orion_pack_export", Category = "BUILD", Description = "Pack HGPAK v2 .pak, build-data, or export Standalone/ModManager bundles.", IsEnabled = true },
        new() { Id = "orion_logs", Category = "READ", Description = "Read orion_luau.log, selftest, mcp_activity, NMS crash logs, doctor & health.", IsEnabled = true },
        new() { Id = "orion_live_inspect", Category = "LIVE_IPC", Description = "Query live OrionCore.dll runtime or send console commands.", IsEnabled = false },
    ];

    public McpProjectConfig LoadConfig(string? projectDir, string defaultGameDir)
    {
        var path = GetConfigPath(projectDir);
        if (File.Exists(path))
        {
            try
            {
                var loaded = JsonSerializer.Deserialize<McpProjectConfig>(File.ReadAllText(path));
                if (loaded is not null)
                {
                    if (string.IsNullOrWhiteSpace(loaded.TargetProjectDir) && !string.IsNullOrWhiteSpace(projectDir))
                        loaded.TargetProjectDir = projectDir;
                    if (string.IsNullOrWhiteSpace(loaded.NmsGameDir))
                        loaded.NmsGameDir = defaultGameDir;
                    if (string.IsNullOrWhiteSpace(loaded.ServerName))
                        loaded.ServerName = "orion-studio";
                    return loaded;
                }
            }
            catch
            {
                // Fall back to default config if malformed
            }
        }

        return new McpProjectConfig
        {
            ServerName = "orion-studio",
            TargetProjectDir = !string.IsNullOrWhiteSpace(projectDir) ? projectDir : ResolveDefaultProjectDir(),
            NmsGameDir = defaultGameDir,
            ReadOnly = false,
            AllowLiveIpc = false,
            EnabledTools = CreateDefaultTools().Where(t => t.IsEnabled).Select(t => t.Id).ToList()
        };
    }

    private string ResolveDefaultProjectDir()
    {
        if (string.IsNullOrWhiteSpace(_cli.SdkRoot)) return string.Empty;
        var projectsDir = Path.Combine(_cli.SdkRoot, "projects");
        if (!Directory.Exists(projectsDir)) return string.Empty;
        var preferred = Path.Combine(projectsDir, "ActiveProbeMod");
        if (Directory.Exists(preferred)) return preferred;
        return Directory.EnumerateDirectories(projectsDir).FirstOrDefault() ?? string.Empty;
    }

    public string SaveConfig(McpProjectConfig config)
    {
        var path = GetConfigPath(config.TargetProjectDir);
        var dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrWhiteSpace(dir))
            Directory.CreateDirectory(dir);
        File.WriteAllText(path, JsonSerializer.Serialize(config, JsonPretty) + Environment.NewLine, Encoding.UTF8);
        return path;
    }

    public string GetClientTargetPath(string client, string? projectDir)
    {
        var userProfile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        var projRoot = !string.IsNullOrWhiteSpace(projectDir) && Directory.Exists(projectDir) ? projectDir : _cli.RepoRoot;

        return client.ToLowerInvariant() switch
        {
            "antigravity" => Path.Combine(userProfile, ".gemini", "antigravity", "mcp_config.json"),
            "trae" => Path.Combine(appData, "Trae", "User", "mcp.json"),
            "claude" => Path.Combine(appData, "Claude", "claude_desktop_config.json"),
            "cursor" => Path.Combine(userProfile, ".cursor", "mcp.json"),
            "vscode" => Path.Combine(projRoot, ".vscode", "mcp.json"),
            _ => Path.Combine(projRoot, "orion_mcp.client.json")
        };
    }

    public string EnsureSpaceFreeLauncher(McpProjectConfig? config = null, bool bakeProjectAndGameDir = false)
    {
        var baseDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "OrionStudio");
        try
        {
            Directory.CreateDirectory(baseDir);
        }
        catch
        {
            baseDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio");
            Directory.CreateDirectory(baseDir);
        }

        var cmdName = bakeProjectAndGameDir ? "orion_trae_mcp.cmd" : "orion_mcp.cmd";
        var cmdPath = Path.Combine(baseDir, cmdName);
        var sb = new StringBuilder();
        sb.AppendLine("@echo off");
        sb.AppendLine($"set \"PYTHONPATH={_cli.RepoRoot}\"");
        var extra = new StringBuilder();
        if (bakeProjectAndGameDir && config is not null)
        {
            if (!string.IsNullOrWhiteSpace(config.TargetProjectDir))
                extra.Append($" --project \"{config.TargetProjectDir}\"");
            if (!string.IsNullOrWhiteSpace(config.NmsGameDir))
                extra.Append($" --game-dir \"{config.NmsGameDir}\"");
        }
        sb.AppendLine($"\"{GetPythonExecutable()}\" \"{GetServerScriptPath()}\"{extra} %*");
        File.WriteAllText(cmdPath, sb.ToString(), Encoding.ASCII);
        return cmdPath;
    }

    public string GenerateClientJson(string client, McpProjectConfig config)
    {
        var serverName = string.IsNullOrWhiteSpace(config.ServerName) ? "orion-studio" : config.ServerName.Trim();
        var isTrae = client.Equals("trae", StringComparison.OrdinalIgnoreCase);
        var pyExe = GetPythonExecutable();
        var scriptPath = GetServerScriptPath();
        var useShim = isTrae || pyExe.Contains(' ') || scriptPath.Contains(' ');

        var args = new List<string>();
        string command;
        if (useShim)
        {
            command = EnsureSpaceFreeLauncher(config, bakeProjectAndGameDir: isTrae);
            if (!isTrae)
            {
                if (!string.IsNullOrWhiteSpace(config.TargetProjectDir))
                {
                    args.Add("--project");
                    args.Add(config.TargetProjectDir);
                }
                if (!string.IsNullOrWhiteSpace(config.NmsGameDir))
                {
                    args.Add("--game-dir");
                    args.Add(config.NmsGameDir);
                }
            }
        }
        else
        {
            command = pyExe;
            args.Add(scriptPath);
            if (!string.IsNullOrWhiteSpace(config.TargetProjectDir))
            {
                args.Add("--project");
                args.Add(config.TargetProjectDir);
            }
            if (!string.IsNullOrWhiteSpace(config.NmsGameDir))
            {
                args.Add("--game-dir");
                args.Add(config.NmsGameDir);
            }
        }

        if (config.ReadOnly)
            args.Add("--read-only");
        if (config.AllowLiveIpc)
            args.Add("--allow-live-ipc");
        if (!config.NotifyUi)
            args.Add("--no-notify");

        var entry = new JsonObject
        {
            ["command"] = command,
            ["args"] = new JsonArray(args.Select(a => JsonValue.Create(a)).ToArray()),
            ["env"] = new JsonObject { ["PYTHONPATH"] = _cli.RepoRoot }
        };

        if (client.Equals("vscode", StringComparison.OrdinalIgnoreCase))
        {
            var vsEntry = entry.DeepClone().AsObject();
            vsEntry["type"] = "stdio";
            var root = new JsonObject
            {
                ["servers"] = new JsonObject { [serverName] = vsEntry }
            };
            return root.ToJsonString(JsonPretty);
        }

        var stdRoot = new JsonObject
        {
            ["mcpServers"] = new JsonObject { [serverName] = entry }
        };
        return stdRoot.ToJsonString(JsonPretty);
    }

    public async Task<string> WriteClientConfigAsync(string client, McpProjectConfig config)
    {
        var targetPath = GetClientTargetPath(client, config.TargetProjectDir);
        var dir = Path.GetDirectoryName(targetPath);
        if (!string.IsNullOrWhiteSpace(dir))
            Directory.CreateDirectory(dir);

        var generatedNode = JsonNode.Parse(GenerateClientJson(client, config))!.AsObject();
        var key = client.Equals("vscode", StringComparison.OrdinalIgnoreCase) ? "servers" : "mcpServers";
        var serverName = string.IsNullOrWhiteSpace(config.ServerName) ? "orion-studio" : config.ServerName.Trim();

        JsonObject rootObj;
        if (File.Exists(targetPath))
        {
            var raw = await File.ReadAllTextAsync(targetPath);
            if (string.IsNullOrWhiteSpace(raw))
            {
                rootObj = new JsonObject();
            }
            else
            {
                var docOpts = new JsonDocumentOptions { CommentHandling = JsonCommentHandling.Skip, AllowTrailingCommas = true };
                rootObj = JsonNode.Parse(raw, null, docOpts) as JsonObject
                    ?? throw new InvalidDataException($"Existing MCP config '{targetPath}' is not a JSON object; aborting to avoid overwriting your other MCP servers.");
                File.Copy(targetPath, targetPath + ".bak", overwrite: true);
            }
        }
        else
        {
            rootObj = new JsonObject();
        }

        if (rootObj[key] is not JsonObject serversObj)
        {
            serversObj = new JsonObject();
            rootObj[key] = serversObj;
        }

        serversObj[serverName] = generatedNode[key]![serverName]!.DeepClone();
        await File.WriteAllTextAsync(targetPath, rootObj.ToJsonString(JsonPretty) + Environment.NewLine, Encoding.UTF8);
        return targetPath;
    }

    public async Task<McpTestResult> TestHandshakeAsync(McpProjectConfig config, CancellationToken ct = default)
    {
        var script = GetServerScriptPath();
        if (!File.Exists(script))
            return new McpTestResult(false, 0, 0, $"Server script not found: {script}", "");

        SaveConfig(config);

        var psi = new ProcessStartInfo
        {
            FileName = GetPythonExecutable(),
            WorkingDirectory = _cli.RepoRoot,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        psi.ArgumentList.Add(script);
        if (!string.IsNullOrWhiteSpace(config.TargetProjectDir))
        {
            psi.ArgumentList.Add("--project");
            psi.ArgumentList.Add(config.TargetProjectDir);
        }
        if (!string.IsNullOrWhiteSpace(config.NmsGameDir))
        {
            psi.ArgumentList.Add("--game-dir");
            psi.ArgumentList.Add(config.NmsGameDir);
        }
        if (config.ReadOnly)
            psi.ArgumentList.Add("--read-only");
        if (config.AllowLiveIpc)
            psi.ArgumentList.Add("--allow-live-ipc");
        psi.Environment["PYTHONPATH"] = _cli.RepoRoot;

        var sw = Stopwatch.StartNew();
        using var proc = Process.Start(psi);
        if (proc is null)
            return new McpTestResult(false, 0, 0, "Failed to start Python MCP process.", "");

        await proc.StandardInput.WriteLineAsync("{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2024-11-05\",\"clientInfo\":{\"name\":\"orion-studio-test\",\"version\":\"5.0.0\"}}}");
        await proc.StandardInput.WriteLineAsync("{\"jsonrpc\":\"2.0\",\"method\":\"notifications/initialized\"}");
        await proc.StandardInput.WriteLineAsync("{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}");
        await proc.StandardInput.WriteLineAsync("{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":\"shutdown\"}");
        proc.StandardInput.Close();

        var stdout = await proc.StandardOutput.ReadToEndAsync(ct);
        var stderr = await proc.StandardError.ReadToEndAsync(ct);
        await proc.WaitForExitAsync(ct);
        sw.Stop();

        var toolCount = 0;
        var initialized = false;
        foreach (var line in stdout.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries))
        {
            try
            {
                using var doc = JsonDocument.Parse(line);
                if (doc.RootElement.TryGetProperty("id", out var idEl) && idEl.ValueKind == JsonValueKind.Number)
                {
                    var id = idEl.GetInt32();
                    if (id == 1 && doc.RootElement.TryGetProperty("result", out _))
                        initialized = true;
                    if (id == 2 && doc.RootElement.TryGetProperty("result", out var res) && res.TryGetProperty("tools", out var toolsEl))
                        toolCount = toolsEl.GetArrayLength();
                }
            }
            catch
            {
                // Ignore non-JSON lines
            }
        }

        var raw = string.IsNullOrWhiteSpace(stderr) ? stdout : $"{stdout}\n[stderr]\n{stderr}";
        if (initialized && proc.ExitCode == 0)
            return new McpTestResult(true, toolCount, sw.ElapsedMilliseconds, $"MCP Handshake OK • {toolCount} tools active ({sw.ElapsedMilliseconds} ms)", raw);

        return new McpTestResult(false, toolCount, sw.ElapsedMilliseconds, $"MCP Handshake failed (exit {proc.ExitCode})", raw);
    }
}
