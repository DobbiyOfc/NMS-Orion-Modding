using System.Text.Json;

namespace OrionStudio.Core.Services;

public sealed record DiffRowModel(int? LeftLine, int? RightLine, string LeftText, string RightText, string Kind);
public sealed record DiffResultModel(
    string Kind,
    string LeftLabel,
    string RightLabel,
    string LeftPng,
    string RightPng,
    string VPath,
    int AddedCount,
    int RemovedCount,
    int ChangedCount,
    int SameCount,
    IReadOnlyList<DiffRowModel> Rows);

public sealed record ConflictModOwner(string ModName, string ModKind, string ModPath, string FilePath, int LoadOrder, int MbinVersion, bool IsWinner);
public sealed record ConflictGroupModel(string VPath, string Winner, IReadOnlyList<ConflictModOwner> Mods);
public sealed record ConflictsReportModel(string ModsDir, int ModCount, int ConflictCount, IReadOnlyList<ConflictGroupModel> Conflicts);

public sealed record OodItemModel(string FilePath, string Name, string VPath, string Status, string Reason, string Template, int MbinVersion);
public sealed record OodReportModel(string ScanRoot, string ExeFingerprint, int RedCount, int YellowCount, int GreenCount, IReadOnlyList<OodItemModel> Items);

public sealed record RttiEnumValueModel(long Value, string Label);
public sealed record RttiEnumModel(string Name, IReadOnlyList<RttiEnumValueModel> Values);
public sealed record RttiClassSummaryModel(string Name, int Size, string Guid, int FieldCount);
public sealed record RttiFieldModel(string Name, string Type, string Offset, int Size, int Count, string ClassName, int EnumCount);
public sealed record RttiParentRefModel(string ParentClass, string FieldName);
public sealed record RttiOverviewModel(string ExeFingerprint, int TotalClasses, int TotalEnums, IReadOnlyList<RttiEnumModel> Enums, IReadOnlyList<RttiClassSummaryModel> Classes);
public sealed record RttiClassDetailModel(string Name, int Size, string Guid, string NameHash, IReadOnlyList<RttiFieldModel> Fields, IReadOnlyList<RttiParentRefModel> Parents, IReadOnlyList<string> TopMbins, string LuauSnippet);

public sealed record ResearchLanguageRow(string Id, string Text);
public sealed record ResearchItemRow(string Category, string Id, string Name, string Description, string IconDds, long BaseValue, string SourceMbin);
public sealed record ResearchRecipeRow(string Id, string Kind, string Name, string Result, string Ingredients, double TimeSeconds);
public sealed record SearchTextHitRow(string VPath, string Template, int Line, string Snippet);
public sealed record SearchDdsItemRow(string VPath, string Name, string ThumbPng);

public sealed record QueryResultModel(double ElapsedMs, int RowCount, IReadOnlyList<string> Columns, IReadOnlyList<Dictionary<string, string>> Rows, IReadOnlyList<string> Logs, string CsvOut);
public sealed record DryRunLogEntry(string Level, string Target, string Detail);
public sealed record DryRunReportModel(string ProjectDir, int CacheTargets, int OutputCount, IReadOnlyList<string> Outputs, IReadOnlyList<DryRunLogEntry> Log);

/// <summary>
/// Typed C# bridge to Orion SDK workspace tools (Diff, Conflicts, OOD, RTTI, Research, Global Search, Query Runner, Build Dry-Run).
/// </summary>
public sealed class StudioToolsService
{
    private readonly OrionCliService _cli;

    public StudioToolsService(OrionCliService cli) => _cli = cli;

    private static JsonDocument? ParseLastJson(string stdout)
    {
        var line = stdout.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)
            .LastOrDefault(l => l.TrimStart().StartsWith('{'));
        return string.IsNullOrWhiteSpace(line) ? null : JsonDocument.Parse(line);
    }

    public async Task<DiffResultModel> ComputeDiffAsync(string modFile, string mode, string? compareFile, string? gameDir, bool onlyChanges, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable)
            return ComputeStandaloneTextDiff(modFile, compareFile, onlyChanges);

        var args = new List<string> { "diff", modFile, "--mode", mode };
        if (!string.IsNullOrWhiteSpace(compareFile)) { args.Add("--compare"); args.Add(compareFile); }
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        if (onlyChanges) args.Add("--only-changes");

        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        if (res.ExitCode != 0)
            return ComputeStandaloneTextDiff(modFile, compareFile, onlyChanges);

        using var doc = ParseLastJson(res.StdOut);
        if (doc is null) return ComputeStandaloneTextDiff(modFile, compareFile, onlyChanges);

        var r = doc.RootElement;
        var st = r.GetProperty("stats");
        var rows = new List<DiffRowModel>();
        if (r.TryGetProperty("rows", out var rowsEl))
        {
            foreach (var row in rowsEl.EnumerateArray())
            {
                int? ll = row.TryGetProperty("left_line", out var lle) && lle.ValueKind == JsonValueKind.Number ? lle.GetInt32() : null;
                int? rl = row.TryGetProperty("right_line", out var rle) && rle.ValueKind == JsonValueKind.Number ? rle.GetInt32() : null;
                rows.Add(new DiffRowModel(
                    ll, rl,
                    row.GetProperty("left_text").GetString() ?? "",
                    row.GetProperty("right_text").GetString() ?? "",
                    row.GetProperty("kind").GetString() ?? "same"));
            }
        }

        return new DiffResultModel(
            r.GetProperty("kind").GetString() ?? "text",
            r.GetProperty("left_label").GetString() ?? "Vanilla",
            r.GetProperty("right_label").GetString() ?? Path.GetFileName(modFile),
            r.TryGetProperty("left_png", out var lp) ? (lp.GetString() ?? "") : "",
            r.TryGetProperty("right_png", out var rp) ? (rp.GetString() ?? "") : "",
            r.TryGetProperty("vpath", out var vp) ? (vp.GetString() ?? "") : "",
            st.GetProperty("added").GetInt32(),
            st.GetProperty("removed").GetInt32(),
            st.GetProperty("changed").GetInt32(),
            st.GetProperty("same").GetInt32(),
            rows);
    }

    private static DiffResultModel ComputeStandaloneTextDiff(string modFile, string? compareFile, bool onlyChanges)
    {
        var rightLines = File.Exists(modFile) ? File.ReadAllLines(modFile) : [];
        var leftLines = (!string.IsNullOrWhiteSpace(compareFile) && File.Exists(compareFile)) ? File.ReadAllLines(compareFile) : [];
        var rows = new List<DiffRowModel>();
        int max = Math.Max(leftLines.Length, rightLines.Length);
        int added = 0, removed = 0, changed = 0, same = 0;
        for (int i = 0; i < max; i++)
        {
            string l = i < leftLines.Length ? leftLines[i] : "";
            string r = i < rightLines.Length ? rightLines[i] : "";
            string kind = (i >= leftLines.Length) ? "added" : (i >= rightLines.Length) ? "removed" : (l == r ? "same" : "changed");
            if (kind == "added") added++;
            else if (kind == "removed") removed++;
            else if (kind == "changed") changed++;
            else same++;
            if (!onlyChanges || kind != "same")
                rows.Add(new DiffRowModel(i < leftLines.Length ? i + 1 : null, i < rightLines.Length ? i + 1 : null, l, r, kind));
        }
        return new DiffResultModel("text", compareFile is not null ? Path.GetFileName(compareFile) : "Reference (empty)", Path.GetFileName(modFile), "", "", "", added, removed, changed, same, rows);
    }

    public async Task<ConflictsReportModel> ScanConflictsAsync(string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable)
            return new ConflictsReportModel("", 0, 0, []);
        var args = new List<string> { "conflicts" };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return new ConflictsReportModel("", 0, 0, []);

        var r = doc.RootElement;
        var list = new List<ConflictGroupModel>();
        foreach (var c in r.GetProperty("conflicts").EnumerateArray())
        {
            var mods = new List<ConflictModOwner>();
            foreach (var m in c.GetProperty("mods").EnumerateArray())
            {
                mods.Add(new ConflictModOwner(
                    m.GetProperty("mod_name").GetString() ?? "",
                    m.GetProperty("mod_kind").GetString() ?? "",
                    m.GetProperty("mod_path").GetString() ?? "",
                    m.GetProperty("file_path").GetString() ?? "",
                    m.GetProperty("load_order").GetInt32(),
                    m.TryGetProperty("mbin_version", out var mv) ? mv.GetInt32() : 0,
                    m.TryGetProperty("is_winner", out var iw) && iw.GetBoolean()));
            }
            list.Add(new ConflictGroupModel(c.GetProperty("vpath").GetString() ?? "", c.GetProperty("winner").GetString() ?? "", mods));
        }
        return new ConflictsReportModel(
            r.GetProperty("mods_dir").GetString() ?? "",
            r.GetProperty("mod_count").GetInt32(),
            r.GetProperty("conflict_count").GetInt32(),
            list);
    }

    public async Task<string> ResolveConflictsMergeAsync(string? gameDir, CancellationToken ct = default)
    {
        var args = new List<string> { "conflicts", "--merge" };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        return res.ExitCode == 0 ? res.StdOut.Trim() : res.StdErr.Trim();
    }

    public async Task<OodReportModel> ScanOodAsync(string? targetDir, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable)
            return new OodReportModel("", "", 0, 0, 0, []);
        var args = new List<string> { "ood" };
        if (!string.IsNullOrWhiteSpace(targetDir)) { args.Add("--target-dir"); args.Add(targetDir); }
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return new OodReportModel("", "", 0, 0, 0, []);

        var r = doc.RootElement;
        var cts = r.GetProperty("counts");
        var items = new List<OodItemModel>();
        foreach (var it in r.GetProperty("items").EnumerateArray())
        {
            items.Add(new OodItemModel(
                it.GetProperty("file_path").GetString() ?? "",
                it.GetProperty("name").GetString() ?? "",
                it.GetProperty("vpath").GetString() ?? "",
                it.GetProperty("status").GetString() ?? "green",
                it.GetProperty("reason").GetString() ?? "",
                it.GetProperty("template").GetString() ?? "",
                it.TryGetProperty("mbin_version", out var mv) ? mv.GetInt32() : 0));
        }
        return new OodReportModel(
            r.GetProperty("scan_root").GetString() ?? "",
            r.GetProperty("exe_fingerprint").GetString() ?? "",
            cts.GetProperty("red").GetInt32(),
            cts.GetProperty("yellow").GetInt32(),
            cts.GetProperty("green").GetInt32(),
            items);
    }

    public async Task<string> MigrateOodMbinAsync(string mbinPath, string? gameDir, CancellationToken ct = default)
    {
        var args = new List<string> { "ood", "--migrate", mbinPath };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        return res.ExitCode == 0 ? res.StdOut.Trim() : res.StdErr.Trim();
    }

    public async Task<RttiOverviewModel> LoadRttiOverviewAsync(string query, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return new RttiOverviewModel("", 0, 0, [], []);
        var args = new List<string> { "rtti", "--query", query };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return new RttiOverviewModel("", 0, 0, [], []);

        var r = doc.RootElement;
        var enums = new List<RttiEnumModel>();
        foreach (var e in r.GetProperty("enums").EnumerateArray())
        {
            var vals = e.GetProperty("values").EnumerateArray()
                .Select(v => new RttiEnumValueModel(v.GetProperty("value").GetInt64(), v.GetProperty("label").GetString() ?? ""))
                .ToList();
            enums.Add(new RttiEnumModel(e.GetProperty("name").GetString() ?? "", vals));
        }
        var classes = r.GetProperty("classes").EnumerateArray()
            .Select(c => new RttiClassSummaryModel(
                c.GetProperty("name").GetString() ?? "",
                c.GetProperty("size").GetInt32(),
                c.GetProperty("guid").GetString() ?? "",
                c.GetProperty("field_count").GetInt32()))
            .ToList();
        return new RttiOverviewModel(
            r.GetProperty("exe_fingerprint").GetString() ?? "",
            r.GetProperty("total_classes").GetInt32(),
            r.GetProperty("total_enums").GetInt32(),
            enums,
            classes);
    }

    public async Task<RttiClassDetailModel?> LoadRttiClassDetailAsync(string className, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return null;
        var args = new List<string> { "rtti", "--class", className };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return null;

        var r = doc.RootElement;
        var fields = r.GetProperty("fields").EnumerateArray()
            .Select(f => new RttiFieldModel(
                f.GetProperty("name").GetString() ?? "",
                f.GetProperty("type").GetString() ?? "",
                f.GetProperty("offset").GetString() ?? "",
                f.GetProperty("size").GetInt32(),
                f.GetProperty("count").GetInt32(),
                f.GetProperty("class_name").GetString() ?? "",
                f.GetProperty("enum_count").GetInt32()))
            .ToList();
        var parents = r.GetProperty("parents").EnumerateArray()
            .Select(p => new RttiParentRefModel(p.GetProperty("parent_class").GetString() ?? "", p.GetProperty("field_name").GetString() ?? ""))
            .ToList();
        var mbins = r.GetProperty("top_mbins").EnumerateArray().Select(x => x.GetString() ?? "").ToList();
        return new RttiClassDetailModel(
            r.GetProperty("name").GetString() ?? "",
            r.GetProperty("size").GetInt32(),
            r.GetProperty("guid").GetString() ?? "",
            r.GetProperty("name_hash").GetString() ?? "",
            fields,
            parents,
            mbins,
            r.GetProperty("luau_snippet").GetString() ?? "");
    }

    public async Task<IReadOnlyList<ResearchLanguageRow>> SearchLanguageAsync(string query, string lang, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return [];
        var args = new List<string> { "research", "language", "--query", query, "--lang", lang, "--limit", "300" };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return [];
        return doc.RootElement.GetProperty("rows").EnumerateArray()
            .Select(x => new ResearchLanguageRow(x.GetProperty("id").GetString() ?? "", x.GetProperty("text").GetString() ?? ""))
            .ToList();
    }

    public async Task<IReadOnlyList<ResearchItemRow>> SearchItemsAsync(string category, string query, string lang, string? gameDir, string? csvOut = null, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return [];
        var args = new List<string> { "research", "items", "--category", category, "--query", query, "--lang", lang, "--limit", "300" };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        if (!string.IsNullOrWhiteSpace(csvOut)) { args.Add("--csv-out"); args.Add(csvOut); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return [];
        return doc.RootElement.GetProperty("rows").EnumerateArray()
            .Select(x => new ResearchItemRow(
                x.GetProperty("category").GetString() ?? "",
                x.GetProperty("id").GetString() ?? "",
                x.GetProperty("name").GetString() ?? "",
                x.GetProperty("description").GetString() ?? "",
                x.GetProperty("icon_dds").GetString() ?? "",
                x.TryGetProperty("base_value", out var bv) && bv.ValueKind == JsonValueKind.Number ? bv.GetInt64() : 0,
                x.GetProperty("source_mbin").GetString() ?? ""))
            .ToList();
    }

    public async Task<IReadOnlyList<ResearchRecipeRow>> SearchRecipesAsync(string query, string lang, string? gameDir, string? csvOut = null, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return [];
        var args = new List<string> { "research", "recipes", "--query", query, "--lang", lang, "--limit", "300" };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        if (!string.IsNullOrWhiteSpace(csvOut)) { args.Add("--csv-out"); args.Add(csvOut); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return [];
        return doc.RootElement.GetProperty("rows").EnumerateArray()
            .Select(x => new ResearchRecipeRow(
                x.GetProperty("id").GetString() ?? "",
                x.GetProperty("kind").GetString() ?? "",
                x.GetProperty("name").GetString() ?? "",
                x.GetProperty("result").GetString() ?? "",
                x.GetProperty("ingredients").GetString() ?? "",
                x.TryGetProperty("time_s", out var ts) && ts.ValueKind == JsonValueKind.Number ? ts.GetDouble() : 0.0))
            .ToList();
    }

    public async Task<(string Engine, IReadOnlyList<SearchTextHitRow> Hits)> SearchTextAsync(string pattern, bool regex, bool caseSensitive, bool wholeWord, string glob, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return ("offline", []);
        var args = new List<string> { "search-text", pattern, "--glob", string.IsNullOrWhiteSpace(glob) ? "*.mbin" : glob, "--limit", "250" };
        if (regex) args.Add("--regex");
        if (caseSensitive) args.Add("--case");
        if (wholeWord) args.Add("--whole-word");
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return ("error", []);
        var eng = doc.RootElement.TryGetProperty("engine", out var ee) ? (ee.GetString() ?? "live") : "live";
        var hits = doc.RootElement.GetProperty("results").EnumerateArray()
            .Select(x => new SearchTextHitRow(
                x.GetProperty("vpath").GetString() ?? "",
                x.GetProperty("template").GetString() ?? "",
                x.GetProperty("line").GetInt32(),
                x.GetProperty("snippet").GetString() ?? ""))
            .ToList();
        return (eng, hits);
    }

    public async Task<string> BuildFts5IndexAsync(string? gameDir, CancellationToken ct = default)
    {
        var args = new List<string> { "search-text", "--build-index", "--glob", "metadata/*.mbin", "--max-files", "1500" };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        return res.ExitCode == 0 ? res.StdOut.Trim() : res.StdErr.Trim();
    }

    public async Task<(int TotalMatches, IReadOnlyList<SearchDdsItemRow> Items)> SearchDdsAsync(string pattern, bool regex, int limit, bool thumbs, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return (0, []);
        var args = new List<string> { "search-dds", string.IsNullOrWhiteSpace(pattern) ? "*" : pattern, "--limit", limit.ToString() };
        if (regex) args.Add("--regex");
        if (thumbs) args.Add("--thumbs");
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return (0, []);
        int total = doc.RootElement.TryGetProperty("total_matches", out var tm) ? tm.GetInt32() : 0;
        var items = doc.RootElement.GetProperty("items").EnumerateArray()
            .Select(x => new SearchDdsItemRow(
                x.GetProperty("vpath").GetString() ?? "",
                x.GetProperty("name").GetString() ?? "",
                x.GetProperty("thumb_png").GetString() ?? ""))
            .ToList();
        return (total, items);
    }

    public async Task<QueryResultModel> RunQueryScriptAsync(string code, string? gameDir, string? csvOut = null, CancellationToken ct = default)
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"orion_query_{Guid.NewGuid():N}.py");
        await File.WriteAllTextAsync(tmp, code, ct);
        try
        {
            var args = new List<string> { "query", "--script", tmp };
            if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
            if (!string.IsNullOrWhiteSpace(csvOut)) { args.Add("--csv-out"); args.Add(csvOut); }
            var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
            using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
            if (doc is null)
                return new QueryResultModel(0, 0, [], [], [res.StdErr.Trim()], "");
            var r = doc.RootElement;
            var cols = r.GetProperty("columns").EnumerateArray().Select(c => c.GetString() ?? "").ToList();
            var rows = new List<Dictionary<string, string>>();
            foreach (var rowEl in r.GetProperty("rows").EnumerateArray())
            {
                var d = new Dictionary<string, string>();
                foreach (var prop in rowEl.EnumerateObject())
                    d[prop.Name] = prop.Value.ToString();
                rows.Add(d);
            }
            var logs = r.GetProperty("logs").EnumerateArray().Select(l => l.GetString() ?? "").ToList();
            return new QueryResultModel(
                r.GetProperty("elapsed_ms").GetDouble(),
                r.GetProperty("row_count").GetInt32(),
                cols,
                rows,
                logs,
                r.TryGetProperty("csv_out", out var co) ? (co.GetString() ?? "") : "");
        }
        finally
        {
            try { File.Delete(tmp); } catch { }
        }
    }

    public async Task<DryRunReportModel> RunBuildDryRunAsync(string projectDir, string? gameDir, CancellationToken ct = default)
    {
        if (!_cli.IsSdkAvailable) return new DryRunReportModel(projectDir, 0, 0, [], []);
        var args = new List<string> { "build-dryrun", projectDir };
        if (!string.IsNullOrWhiteSpace(gameDir)) { args.Add("--game-dir"); args.Add(gameDir); }
        var res = await _cli.RunOrionAsync(args.ToArray(), null, ct);
        using var doc = res.ExitCode == 0 ? ParseLastJson(res.StdOut) : null;
        if (doc is null) return new DryRunReportModel(projectDir, 0, 0, [], []);

        var r = doc.RootElement;
        var outputs = r.GetProperty("outputs").EnumerateArray().Select(x => x.GetString() ?? "").ToList();
        var log = r.GetProperty("log").EnumerateArray()
            .Select(x => new DryRunLogEntry(
                x.GetProperty("level").GetString() ?? "Info",
                x.GetProperty("target").GetString() ?? "",
                x.GetProperty("detail").GetString() ?? ""))
            .ToList();
        return new DryRunReportModel(
            r.GetProperty("project_dir").GetString() ?? projectDir,
            r.GetProperty("cache_targets").GetInt32(),
            r.GetProperty("output_count").GetInt32(),
            outputs,
            log);
    }
}
