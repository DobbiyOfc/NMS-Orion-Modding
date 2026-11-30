using System.Diagnostics;
using System.IO.Compression;
using System.Text.Json;
using System.Text.RegularExpressions;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public sealed partial class LuauAnalysisService
{
    private readonly OrionCliService _cli;

    public LuauAnalysisService(OrionCliService cli)
    {
        _cli = cli;
    }

    public List<ApiNamespaceItem> LoadApiCatalog()
    {
        var items = new List<ApiNamespaceItem>();
        var dLuauPath = string.IsNullOrEmpty(_cli.SdkRoot) ? string.Empty : Path.Combine(_cli.SdkRoot, "luau", "types", "orion.v1.d.luau");
        if (!string.IsNullOrEmpty(dLuauPath) && File.Exists(dLuauPath))
        {
            var lines = File.ReadAllLines(dLuauPath);
            string? currentNs = null;
            foreach (var raw in lines)
            {
                var trimmed = raw.Trim();
                var nsMatch = NamespaceRegex().Match(trimmed);
                if (nsMatch.Success && !trimmed.Contains("->"))
                {
                    currentNs = nsMatch.Groups[1].Value;
                    continue;
                }
                if (currentNs is not null && trimmed == "},")
                {
                    currentNs = null;
                    continue;
                }
                if (currentNs is not null)
                {
                    var fnMatch = MethodRegex().Match(trimmed);
                    if (fnMatch.Success)
                    {
                        var fn = fnMatch.Groups[1].Value;
                        items.Add(new ApiNamespaceItem
                        {
                            Namespace = $"orion.{currentNs}.{fn}()",
                            Signature = trimmed.TrimEnd(','),
                            Snippet = $"orion.{currentNs}.{fn}()"
                        });
                    }
                }
            }
        }

        if (items.Count == 0)
        {
            // Built-in standalone @orion/v1 catalog so Studio works without an SDK folder
            items.AddRange([
                new ApiNamespaceItem { Namespace = "orion.runtime.log()", Signature = "(level: string, message: string) -> ()", Snippet = "orion.runtime.log(\"INFO\", \"Hello NMS\")" },
                new ApiNamespaceItem { Namespace = "orion.scheduler.onFrame()", Signature = "(cb: (dt: number, tick: number) -> ()) -> ()", Snippet = "orion.scheduler.onFrame(function(dt, tick)\nend)" },
                new ApiNamespaceItem { Namespace = "orion.events.on()", Signature = "(eventName: string, cb: (ev: any) -> ()) -> ()", Snippet = "orion.events.on(\"LOCATION_CHANGED\", function(ev)\nend)" },
                new ApiNamespaceItem { Namespace = "orion.input.bindHotkey()", Signature = "(key: number, cb: () -> ()) -> ()", Snippet = "orion.input.bindHotkey(orion.input.Keys.F9, function()\nend)" },
                new ApiNamespaceItem { Namespace = "orion.ui.registerLayer()", Signature = "(id: string, mbin: string, opts: any) -> ()", Snippet = "orion.ui.registerLayer(\"HUD_CUSTOM\", \"UI/HUD_CUSTOM.MBIN\", { captureMouse = false })" },
                new ApiNamespaceItem { Namespace = "orion.ui.setText()", Signature = "(layer: string, element: string, text: string) -> ()", Snippet = "orion.ui.setText(\"HUD_CUSTOM\", \"TITLE_TXT\", \"ORION\")" },
                new ApiNamespaceItem { Namespace = "orion.ui.bindButton()", Signature = "(layer: string, id: string, rect: any, cb: () -> ()) -> ()", Snippet = "orion.ui.bindButton(\"HUD_CUSTOM\", \"BTN_1\", { x = 0.4, y = 0.5, w = 0.2, h = 0.08 }, function()\nend)" },
                new ApiNamespaceItem { Namespace = "orion.shaders.registerOverride()", Signature = "(name: string, spvPath: string) -> ()", Snippet = "orion.shaders.registerOverride(\"CEL_PASS\", \"shaders/cel.spv\")" },
                new ApiNamespaceItem { Namespace = "orion.shaders.setUniform()", Signature = "(name: string, x: number, y?: number, z?: number, w?: number) -> boolean", Snippet = "orion.shaders.setUniform(\"rt_params\", 1.25, 1.0, 0.85, 0.8)" },
                new ApiNamespaceItem { Namespace = "orion.input.isComboDown()", Signature = "(vkCodes: { number }) -> boolean", Snippet = "orion.input.isComboDown({ orion.input.Keys.CONTROL, orion.input.Keys.F6 })" },
                new ApiNamespaceItem { Namespace = "orion.input.getGamepad()", Signature = "(index?: number) -> GamepadState", Snippet = "local gp = orion.input.getGamepad(0)" },
                new ApiNamespaceItem { Namespace = "orion.camera.worldToScreen()", Signature = "(x: number, y: number, z: number) -> ScreenProjection", Snippet = "local p = orion.camera.worldToScreen(0, 2, 15)" },
                new ApiNamespaceItem { Namespace = "orion.transform.getPlayer()", Signature = "() -> TransformSnapshot", Snippet = "local tf = orion.transform.getPlayer()" },
                new ApiNamespaceItem { Namespace = "orion.notifications.show()", Signature = "(title: string, body?: string, durationSec?: number, style?: string) -> ()", Snippet = "orion.notifications.show(\"Orion\", \"Active\", 4.0, \"success\")" },
                new ApiNamespaceItem { Namespace = "orion.inventory.addItem()", Signature = "(container: string, itemId: string, amount: number) -> boolean", Snippet = "orion.inventory.addItem(\"exosuit\", \"GOLD\", 250)" },
                new ApiNamespaceItem { Namespace = "orion.ship.get()", Signature = "() -> ShipSnapshot", Snippet = "local sh = orion.ship.get()" },
                new ApiNamespaceItem { Namespace = "orion.multitool.get()", Signature = "() -> MultiToolSnapshot", Snippet = "local mt = orion.multitool.get()" },
                new ApiNamespaceItem { Namespace = "orion.entities.list()", Signature = "(kindFilter?: string, maxRange?: number) -> { WorldEntity }", Snippet = "local ents = orion.entities.list(\"sentinel\", 100)" },
                new ApiNamespaceItem { Namespace = "orion.physics.raycast()", Signature = "(ox, oy, oz, dx, dy, dz, maxDist?) -> RaycastHit", Snippet = "local hit = orion.physics.raycast(0, 1.7, 0, 0, 0, 1, 50)" },
                new ApiNamespaceItem { Namespace = "orion.environment.setTimeOfDay()", Signature = "(hour0To24: number) -> boolean", Snippet = "orion.environment.setTimeOfDay(18.5)" },
                new ApiNamespaceItem { Namespace = "orion.base.getPowerStats()", Signature = "(baseId: string) -> BasePowerStats", Snippet = "local pwr = orion.base.getPowerStats(\"base_home_01\")" },
                new ApiNamespaceItem { Namespace = "orion.render.getTargetInfo()", Signature = "() -> RenderTargetInfo", Snippet = "local rt = orion.render.getTargetInfo()" },
                new ApiNamespaceItem { Namespace = "orion.audio.play2D()", Signature = "(assetPath: string, volume: number?) -> ()", Snippet = "orion.audio.play2D(\"resources/audio/sfx.ogg\", 0.8)" },
                new ApiNamespaceItem { Namespace = "orion.storage.save()", Signature = "(key: string, data: any) -> ()", Snippet = "orion.storage.save(\"state\", { ok = true })" }
            ]);
        }

        return items;
    }

    public async Task<CliExecutionResult> CheckProjectAsync(string modDir, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        if (_cli.IsSdkAvailable)
            return await _cli.RunOrionAsync(["check", modDir], onLog, ct);

        // Pure C# standalone validation
        var sw = Stopwatch.StartNew();
        var errors = new List<string>();
        var manifestPath = Path.Combine(modDir, "orion_mod.json");
        if (!File.Exists(manifestPath))
        {
            errors.Add("Missing orion_mod.json in project root.");
        }
        else
        {
            try
            {
                using var doc = JsonDocument.Parse(await File.ReadAllTextAsync(manifestPath, ct));
                if (!doc.RootElement.TryGetProperty("id", out _))
                    errors.Add("orion_mod.json is missing required 'id' field.");
            }
            catch (Exception ex)
            {
                errors.Add($"Invalid orion_mod.json: {ex.Message}");
            }
        }

        var luauFiles = Directory.Exists(modDir)
            ? Directory.GetFiles(modDir, "*.luau", SearchOption.AllDirectories)
                .Where(f => !f.Contains($"{Path.DirectorySeparatorChar}.orion{Path.DirectorySeparatorChar}", StringComparison.OrdinalIgnoreCase))
                .ToArray()
            : [];

        if (luauFiles.Length == 0)
            errors.Add("No .luau source files found.");

        foreach (var file in luauFiles)
        {
            var text = await File.ReadAllTextAsync(file, ct);
            var openBlocks = BlockOpenRegex().Matches(text).Count;
            var closeBlocks = BlockCloseRegex().Matches(text).Count;
            if (openBlocks != closeBlocks)
                errors.Add($"{Path.GetFileName(file)}: Unbalanced block count (open={openBlocks}, end={closeBlocks}).");
        }

        sw.Stop();
        if (errors.Count > 0)
        {
            foreach (var e in errors) onLog?.Invoke(LogSeverity.Error, e);
            return new CliExecutionResult(1, "", string.Join(Environment.NewLine, errors), sw.Elapsed);
        }

        var okMsg = $"[Standalone Check] OK — validated {luauFiles.Length} Luau file(s) and orion_mod.json.";
        onLog?.Invoke(LogSeverity.Success, okMsg);
        return new CliExecutionResult(0, okMsg, "", sw.Elapsed);
    }

    public async Task<CliExecutionResult> BuildProjectAsync(string modDir, bool debug, Action<LogSeverity, string>? onLog, CancellationToken ct = default)
    {
        if (_cli.IsSdkAvailable)
        {
            var args = debug ? new[] { "build", modDir, "--debug" } : new[] { "build", modDir };
            return await _cli.RunOrionAsync(args, onLog, ct);
        }

        // Pure C# standalone .orionmod packager
        var check = await CheckProjectAsync(modDir, onLog, ct);
        if (check.ExitCode != 0)
            return check;

        var sw = Stopwatch.StartNew();
        var manifestPath = Path.Combine(modDir, "orion_mod.json");
        var manifest = JsonSerializer.Deserialize<OrionModManifest>(await File.ReadAllTextAsync(manifestPath, ct)) ?? new OrionModManifest { Id = "orion_mod" };
        var modId = string.IsNullOrWhiteSpace(manifest.Id) ? "orion_mod" : manifest.Id;

        var distDir = Path.Combine(modDir, "dist");
        Directory.CreateDirectory(distDir);
        var outFile = Path.Combine(distDir, $"{modId}.orionmod");
        if (File.Exists(outFile)) File.Delete(outFile);

        using (var zip = ZipFile.Open(outFile, ZipArchiveMode.Create))
        {
            zip.CreateEntryFromFile(manifestPath, "orion_mod.json");
            foreach (var file in Directory.GetFiles(modDir, "*.*", SearchOption.AllDirectories))
            {
                var rel = Path.GetRelativePath(modDir, file).Replace('\\', '/');
                if (rel.StartsWith("dist/", StringComparison.OrdinalIgnoreCase) || rel.StartsWith(".orion/", StringComparison.OrdinalIgnoreCase))
                    continue;
                if (rel.EndsWith(".luau", StringComparison.OrdinalIgnoreCase) ||
                    rel.StartsWith("assets/", StringComparison.OrdinalIgnoreCase) ||
                    rel.StartsWith("raw/", StringComparison.OrdinalIgnoreCase) ||
                    rel.StartsWith("resources/", StringComparison.OrdinalIgnoreCase) ||
                    rel.StartsWith("shaders/", StringComparison.OrdinalIgnoreCase))
                {
                    zip.CreateEntryFromFile(file, rel);
                }
            }
        }

        sw.Stop();
        var msg = $"[Standalone Build] Packed {outFile} ({new FileInfo(outFile).Length / 1024.0:F1} KB).";
        onLog?.Invoke(LogSeverity.Success, msg);
        return new CliExecutionResult(0, msg, "", sw.Elapsed);
    }

    [GeneratedRegex(@"^([a-z]+):\s*\{$")]
    private static partial Regex NamespaceRegex();

    [GeneratedRegex(@"^([a-zA-Z0-9_]+):\s*\(")]
    private static partial Regex MethodRegex();

    [GeneratedRegex(@"\b(function|if|for|while)\b")]
    private static partial Regex BlockOpenRegex();

    [GeneratedRegex(@"\bend\b")]
    private static partial Regex BlockCloseRegex();
}

public sealed partial class HudCodeParserService
{
    public bool IsHudScript(string? code) =>
        !string.IsNullOrWhiteSpace(code) &&
        (code.Contains("orion.ui.", StringComparison.Ordinal) ||
         code.Contains("orion.hud.", StringComparison.Ordinal) ||
         code.Contains("orion.overlay.", StringComparison.Ordinal) ||
         code.Contains("registerLayer", StringComparison.Ordinal) ||
         code.Contains("addLabel", StringComparison.Ordinal) ||
         code.Contains("addButton", StringComparison.Ordinal) ||
         code.Contains("setText(", StringComparison.Ordinal) ||
         code.Contains("OrionScreen", StringComparison.Ordinal));

    public HudPreviewModel ParseFromLuau(string code, string scriptName, string? filePath = null)
    {
        var model = new HudPreviewModel
        {
            IsCodeHud = true,
            LayerName = "HUD_TERMINAL",
            Title = Path.GetFileNameWithoutExtension(scriptName).ToUpperInvariant(),
            Subtitle = "Parsed live from Luau (@orion/v1 • @orion/screen)"
        };

        var layerMatch = LayerRegex().Match(code);
        if (layerMatch.Success) model.LayerName = layerMatch.Groups[1].Value;

        static double NormX(double v) => v > 100.0 ? (v / 1920.0) * 100.0 : (v > 0.0 && v <= 1.0 ? v * 100.0 : v);
        static double NormY(double v) => v > 100.0 ? (v / 1080.0) * 100.0 : (v > 0.0 && v <= 1.0 ? v * 100.0 : v);
        static double ParseNum(string s, double fb) =>
            double.TryParse(s.Trim(), System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var d) ? d : fb;

        static string RgbaHexToWpf(string hex)
        {
            var clean = hex.Trim();
            if (clean.StartsWith("0x", StringComparison.OrdinalIgnoreCase)) clean = clean[2..];
            if (clean.Length == 8)
                return $"#{clean[6..8]}{clean[0..6]}"; // 0xRRGGBBAA -> #AARRGGBB
            if (clean.Length == 6)
                return $"#FF{clean}";
            return "#CC162030";
        }

        // 1. Parse OrionScreen.new widgets: addPanel(id, x, y, w, h)
        foreach (Match m in AddPanelRegex().Matches(code))
        {
            var id = m.Groups[1].Value;
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "panel", Text = id,
                X = NormX(ParseNum(m.Groups[2].Value, 10)), Y = NormY(ParseNum(m.Groups[3].Value, 10)),
                W = NormX(ParseNum(m.Groups[4].Value, 35)), H = NormY(ParseNum(m.Groups[5].Value, 50)),
                BgHex = "#D80E1624", BorderHex = "#38BDF8", TextHex = "#94A3B8"
            });
            model.ElementIds.Add($"{id} (panel)");
        }

        // 2. addLabel(id, text, x, y)
        foreach (Match m in AddLabelRegex().Matches(code))
        {
            var id = m.Groups[1].Value;
            var txt = m.Groups[2].Value;
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "label", Text = txt,
                X = NormX(ParseNum(m.Groups[3].Value, 12)), Y = NormY(ParseNum(m.Groups[4].Value, 14)),
                W = 28, H = 3.6, BgHex = "#00000000", BorderHex = "#00000000", TextHex = "#F8FAFC"
            });
            model.ElementIds.Add($"{id} (label)");
        }

        // 3. addActionButton / addStatusBadge / addToggle (id, text, ..., x, y, w, h)
        foreach (Match m in AddRectWidgetRegex().Matches(code))
        {
            var fn = m.Groups[1].Value;
            var id = m.Groups[2].Value;
            var txt = m.Groups[3].Value;
            var kind = fn switch
            {
                "addStatusBadge" => "badge",
                "addToggle" => "toggle",
                _ => "button"
            };
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = kind, Text = txt,
                X = NormX(ParseNum(m.Groups[4].Value, 14)), Y = NormY(ParseNum(m.Groups[5].Value, 22)),
                W = NormX(ParseNum(m.Groups[6].Value, 18)), H = NormY(ParseNum(m.Groups[7].Value, 4.5)),
                BgHex = kind == "badge" ? "#33FBBF24" : "#3338BDF8",
                BorderHex = kind == "badge" ? "#FBBF24" : "#38BDF8",
                TextHex = "#F8FAFC"
            });
            model.ElementIds.Add($"{id} ({kind})");
        }

        // 4. addProgressBar(id, label, valueText, x, y, w, h)
        foreach (Match m in AddBarRegex().Matches(code))
        {
            var id = m.Groups[1].Value;
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "bar", Text = m.Groups[2].Value, SubText = m.Groups[3].Value,
                X = NormX(ParseNum(m.Groups[4].Value, 14)), Y = NormY(ParseNum(m.Groups[5].Value, 30)),
                W = NormX(ParseNum(m.Groups[6].Value, 24)), H = NormY(ParseNum(m.Groups[7].Value, 4.2)),
                BgHex = "#CC142030", BorderHex = "#38BDF8", TextHex = "#E2E8F0", FillPct = 0.72
            });
            model.ElementIds.Add($"{id} (bar)");
        }

        // 5. addSlider(id, label, min, max, val, x, y, w, h)
        foreach (Match m in AddSliderRegex().Matches(code))
        {
            var id = m.Groups[1].Value;
            var mn = ParseNum(m.Groups[3].Value, 0);
            var mx = ParseNum(m.Groups[4].Value, 1);
            var vl = ParseNum(m.Groups[5].Value, 0.5);
            var pct = mx > mn ? Math.Clamp((vl - mn) / (mx - mn), 0.0, 1.0) : 0.5;
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "slider", Text = m.Groups[2].Value, SubText = vl.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture),
                X = NormX(ParseNum(m.Groups[6].Value, 14)), Y = NormY(ParseNum(m.Groups[7].Value, 38)),
                W = NormX(ParseNum(m.Groups[8].Value, 26)), H = NormY(ParseNum(m.Groups[9].Value, 4.4)),
                BgHex = "#CC142030", BorderHex = "#2DD4BF", TextHex = "#E2E8F0", FillPct = pct
            });
            model.ElementIds.Add($"{id} (slider)");
        }

        // 6. orion.overlay.drawRect(x, y, w, h, 0xRRGGBBAA) & drawText(x, y, 0xRRGGBBAA, "text")
        int rectIdx = 1;
        foreach (Match m in DrawRectRegex().Matches(code))
        {
            var id = $"RECT_{rectIdx++}";
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "rect", Text = "",
                X = NormX(ParseNum(m.Groups[1].Value, 5)), Y = NormY(ParseNum(m.Groups[2].Value, 5)),
                W = NormX(ParseNum(m.Groups[3].Value, 20)), H = NormY(ParseNum(m.Groups[4].Value, 10)),
                BgHex = RgbaHexToWpf(m.Groups[5].Value), BorderHex = "#44FFFFFF", TextHex = "#FFFFFF"
            });
            model.ElementIds.Add($"{id} (drawRect)");
        }
        int txtIdx = 1;
        foreach (Match m in DrawTextRegex().Matches(code))
        {
            var id = $"TEXT_{txtIdx++}";
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "label", Text = m.Groups[4].Value,
                X = NormX(ParseNum(m.Groups[1].Value, 6)), Y = NormY(ParseNum(m.Groups[2].Value, 6)),
                W = 24, H = 3.5, BgHex = "#00000000", BorderHex = "#00000000", TextHex = RgbaHexToWpf(m.Groups[3].Value)
            });
            model.ElementIds.Add($"{id} (drawText)");
        }

        // 7. orion.ui.bindButton(layer, id, { x = ..., y = ..., w = ..., h = ... })
        foreach (Match m in BindButtonRectRegex().Matches(code))
        {
            var id = m.Groups[1].Value;
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = id, Kind = "button", Text = id,
                X = NormX(ParseNum(m.Groups[2].Value, 20)), Y = NormY(ParseNum(m.Groups[3].Value, 20)),
                W = NormX(ParseNum(m.Groups[4].Value, 14)), H = NormY(ParseNum(m.Groups[5].Value, 4.5)),
                BgHex = "#3338BDF8", BorderHex = "#38BDF8", TextHex = "#F8FAFC"
            });
            model.ElementIds.Add($"{id} (bindButton)");
        }

        // 8. Native OrionScreen layout (sibling ui_layout.luau hitboxes + OPTIONS labels)
        if (!string.IsNullOrWhiteSpace(filePath))
        {
            var dir = Path.GetDirectoryName(filePath);
            var layoutPath = dir is not null ? Path.Combine(dir, "ui_layout.luau") : null;
            if (layoutPath is not null && File.Exists(layoutPath))
            {
                var layoutCode = File.ReadAllText(layoutPath);
                var labelMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                foreach (Match om in OptionLabelRegex().Matches(code))
                    labelMap["S_" + om.Groups[1].Value] = om.Groups[2].Value;

                var nativeBoxes = new List<HudWidgetPreviewItem>();
                foreach (Match hm in LayoutHitboxRegex().Matches(layoutCode))
                {
                    var id = hm.Groups[1].Value;
                    var x = ParseNum(hm.Groups[2].Value, 50);
                    var y = ParseNum(hm.Groups[3].Value, 10);
                    var w = ParseNum(hm.Groups[4].Value, 10);
                    var h = ParseNum(hm.Groups[5].Value, 4);
                    bool isSlider = id.StartsWith("S_", StringComparison.OrdinalIgnoreCase);
                    bool isArrow = id.StartsWith("D_", StringComparison.OrdinalIgnoreCase) || id.StartsWith("U_", StringComparison.OrdinalIgnoreCase);
                    var display = labelMap.TryGetValue(id, out var lbl) ? lbl
                        : id.StartsWith("D_", StringComparison.OrdinalIgnoreCase) ? "◀"
                        : id.StartsWith("U_", StringComparison.OrdinalIgnoreCase) ? "▶"
                        : id.Replace("BTN_", "");
                    nativeBoxes.Add(new HudWidgetPreviewItem
                    {
                        Id = id,
                        Kind = isSlider ? "slider" : "button",
                        Text = display,
                        SubText = isSlider ? "100%" : "",
                        X = x, Y = y, W = w, H = h,
                        BgHex = isSlider ? "#CC142234" : (isArrow ? "#442DD4BF" : "#4438BDF8"),
                        BorderHex = isSlider ? "#2DD4BF" : "#38BDF8",
                        TextHex = "#F8FAFC",
                        FillPct = 0.68
                    });
                    model.ElementIds.Add($"{id} ({(isSlider ? "slider" : "button")})");
                }
                if (nativeBoxes.Count > 0)
                {
                    var minX = Math.Max(0, nativeBoxes.Min(b => b.X) - 1.5);
                    var minY = Math.Max(0, nativeBoxes.Min(b => b.Y) - 6.0);
                    var maxX = Math.Min(100, nativeBoxes.Max(b => b.X + b.W) + 1.5);
                    var maxY = Math.Min(100, nativeBoxes.Max(b => b.Y + b.H) + 3.0);
                    model.Widgets.Add(new HudWidgetPreviewItem
                    {
                        Id = model.LayerName.ToUpperInvariant(),
                        Kind = "panel",
                        Text = $"{model.LayerName.ToUpperInvariant()}  •  NATIVE NGUI LAYOUT",
                        X = minX, Y = minY, W = maxX - minX, H = maxY - minY,
                        BgHex = "#E60C1524", BorderHex = "#38BDF8", TextHex = "#38BDF8"
                    });
                    model.Widgets.AddRange(nativeBoxes);
                }
            }
        }

        // 9. Apply setText overrides & collect any extra element IDs
        foreach (Match m in SetTextRegex().Matches(code))
        {
            var id = m.Groups[1].Value;
            var val = m.Groups[2].Value;
            if (!model.ElementIds.Contains(id)) model.ElementIds.Add(id);
            if (id.Contains("TITLE", StringComparison.OrdinalIgnoreCase)) model.Title = val;
            else if (id.Contains("BIOME", StringComparison.OrdinalIgnoreCase) || id.Contains("SUB", StringComparison.OrdinalIgnoreCase)) model.Subtitle = val;
            var existing = model.Widgets.FirstOrDefault(w => string.Equals(w.Id, id, StringComparison.OrdinalIgnoreCase));
            if (existing is not null) existing.Text = val;
        }

        // Fallback card if script only calls setText / toast without explicit coordinates
        if (model.Widgets.Count == 0)
        {
            model.Widgets.Add(new HudWidgetPreviewItem
            {
                Id = "MAIN_PANEL", Kind = "panel", Text = model.Title,
                X = 32, Y = 28, W = 36, H = 36, BgHex = "#E60F1B2B", BorderHex = "#38BDF8", TextHex = "#38BDF8"
            });
            double y = 36;
            foreach (var eid in model.ElementIds.Take(6))
            {
                model.Widgets.Add(new HudWidgetPreviewItem
                {
                    Id = eid, Kind = "label", Text = eid,
                    X = 34, Y = y, W = 32, H = 4.2, BgHex = "#2238BDF8", BorderHex = "#3338BDF8", TextHex = "#E2E8F0"
                });
                y += 4.8;
            }
        }

        return model;
    }

    [GeneratedRegex(@"(?:registerLayer|OrionScreen\.(?:new|native))\(\s*""([^""]+)""")]
    private static partial Regex LayerRegex();

    [GeneratedRegex(@"setText\(\s*(?:""[^""]+""\s*,\s*)?""([^""]+)""\s*,\s*""([^""]+)""")]
    private static partial Regex SetTextRegex();

    [GeneratedRegex(@"addPanel\(\s*""([^""]+)""\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)")]
    private static partial Regex AddPanelRegex();

    [GeneratedRegex(@"addLabel\(\s*""([^""]+)""\s*,\s*""([^""]*)""\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)")]
    private static partial Regex AddLabelRegex();

    [GeneratedRegex(@"(addActionButton|addStatusBadge|addToggle)\(\s*""([^""]+)""\s*,\s*""([^""]*)""(?:\s*,\s*(?:true|false))?\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)")]
    private static partial Regex AddRectWidgetRegex();

    [GeneratedRegex(@"addProgressBar\(\s*""([^""]+)""\s*,\s*""([^""]*)""\s*,\s*""([^""]*)""\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)")]
    private static partial Regex AddBarRegex();

    [GeneratedRegex(@"addSlider\(\s*""([^""]+)""\s*,\s*""([^""]*)""\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)")]
    private static partial Regex AddSliderRegex();

    [GeneratedRegex(@"drawRect\(\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*(0x[0-9A-Fa-f]+)")]
    private static partial Regex DrawRectRegex();

    [GeneratedRegex(@"drawText\(\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*,\s*(0x[0-9A-Fa-f]+)\s*,\s*""([^""]*)""")]
    private static partial Regex DrawTextRegex();

    [GeneratedRegex(@"bindButton\(\s*""[^""]+""\s*,\s*""([^""]+)""\s*,\s*\{\s*x\s*=\s*([-0-9.]+)\s*,\s*y\s*=\s*([-0-9.]+)\s*,\s*w\s*=\s*([-0-9.]+)\s*,\s*h\s*=\s*([-0-9.]+)")]
    private static partial Regex BindButtonRectRegex();

    [GeneratedRegex(@"\[""([^""]+)""\]\s*=\s*\{\s*x\s*=\s*([-0-9.]+)\s*,\s*y\s*=\s*([-0-9.]+)\s*,\s*w\s*=\s*([-0-9.]+)\s*,\s*h\s*=\s*([-0-9.]+)")]
    private static partial Regex LayoutHitboxRegex();

    [GeneratedRegex(@"uiKey\s*=\s*""([^""]+)""\s*,\s*label\s*=\s*""([^""]+)""")]
    private static partial Regex OptionLabelRegex();
}
