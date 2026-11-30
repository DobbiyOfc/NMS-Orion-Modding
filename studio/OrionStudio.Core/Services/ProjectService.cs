using System.Text.Json;
using System.Text.RegularExpressions;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public sealed partial class ProjectService
{
    private readonly OrionCliService _cli;
    private readonly string _recentFilePath;

    private static readonly JsonSerializerOptions JsonOpts = new() { WriteIndented = true };

    public ProjectService(OrionCliService cli)
    {
        _cli = cli;
        var appData = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OrionStudio");
        Directory.CreateDirectory(appData);
        _recentFilePath = Path.Combine(appData, "recent_projects.json");
    }

    public List<RecentProjectEntry> LoadRecentProjects()
    {
        if (File.Exists(_recentFilePath))
        {
            try
            {
                var list = JsonSerializer.Deserialize<List<RecentProjectEntry>>(File.ReadAllText(_recentFilePath));
                if (list is not null)
                    return list.Where(p => Directory.Exists(p.RootDirectory)).ToList();
            }
            catch { /* fall through to repo seed */ }
        }

        // First-run seed with real reference projects from SDK if linked
        var seeded = new List<RecentProjectEntry>();
        var projectsDir = _cli.IsSdkAvailable ? Path.Combine(_cli.SdkRoot, "projects") : string.Empty;
        if (!string.IsNullOrEmpty(projectsDir) && Directory.Exists(projectsDir))
        {
            string[] colors = ["#0D9488", "#D9383A", "#0284C7", "#7C3AED", "#D97706", "#059669"];
            int i = 0;
            foreach (var dir in Directory.GetDirectories(projectsDir).Take(6))
            {
                var di = new DirectoryInfo(dir);
                seeded.Add(new RecentProjectEntry
                {
                    Name = di.Name,
                    RootDirectory = di.FullName,
                    ProjectFilePath = Path.Combine(di.FullName, "orion_mod.json"),
                    AccentColorHex = colors[i++ % colors.Length],
                    LastOpenedUtc = di.LastWriteTimeUtc
                });
            }
        }
        return seeded;
    }

    public void SaveRecentProjects(IEnumerable<RecentProjectEntry> entries)
    {
        File.WriteAllText(_recentFilePath, JsonSerializer.Serialize(entries.ToList(), JsonOpts));
    }

    public async Task<OrionProject> CreateProjectAsync(
        string name,
        string parentDir,
        string author,
        ProjectTemplateKind template,
        CancellationToken ct = default,
        string backendPluginId = "orion-luau")
    {
        var modId = SlugRegex().Replace(name.ToLowerInvariant(), "_").Trim('_');
        if (string.IsNullOrEmpty(modId)) modId = "orion_mod";

        var rootDir = Path.Combine(parentDir, name);
        var normalizedBackend = string.IsNullOrWhiteSpace(backendPluginId) ? "orion-luau" : backendPluginId.Trim().ToLowerInvariant();
        if (normalizedBackend == "orion-luau")
        {
            foreach (var sub in new[]
            {
                "source/scripts", "source/ui", "source/tables",
                "raw/models", "raw/textures", "raw/shaders", "resources/audio", ".orion"
            })
            {
                Directory.CreateDirectory(Path.Combine(rootDir, sub));
            }

            var typesSrc = string.IsNullOrEmpty(_cli.SdkRoot) ? string.Empty : Path.Combine(_cli.SdkRoot, "luau", "types", "orion.v1.d.luau");
            var typesDest = Path.Combine(rootDir, ".orion", "orion.v1.d.luau");
            if (_cli.IsSdkAvailable && !string.IsNullOrEmpty(typesSrc) && File.Exists(typesSrc))
                File.Copy(typesSrc, typesDest, true);
            else
                await File.WriteAllTextAsync(typesDest, "-- Standalone @orion/v1 type stub\ndeclare orion: any\n", ct);

            var luaurc = new { languageMode = "strict", aliases = new { orion = ".orion/orion.v1.d.luau" } };
            await File.WriteAllTextAsync(Path.Combine(rootDir, ".luaurc"), JsonSerializer.Serialize(luaurc, JsonOpts), ct);

            var manifest = new OrionModManifest
            {
                Id = modId,
                Name = name,
                Author = string.IsNullOrWhiteSpace(author) ? "Developer" : author,
                Entry = "main",
                Codegen = template == ProjectTemplateKind.Actor3D ? ["main"] : []
            };
            await File.WriteAllTextAsync(Path.Combine(rootDir, "orion_mod.json"), JsonSerializer.Serialize(manifest, JsonOpts), ct);

            var mainScript = BuildTemplateScript(name, template);
            await File.WriteAllTextAsync(Path.Combine(rootDir, "source", "scripts", "main.luau"), mainScript, ct);
        }
        else
        {
            Directory.CreateDirectory(rootDir);
            var installer = new OrionStudio.Core.Plugins.CommunityPluginInstallerService();
            var backend = OrionStudio.Core.Plugins.ProjectBackendResolver.CreateBackend(normalizedBackend, installer);
            if (backend is not null)
                await backend.ScaffoldProjectAsync(rootDir, name, string.IsNullOrWhiteSpace(author) ? "Developer" : author, ct, template);
        }

        var proj = new OrionProject
        {
            Name = name,
            ModId = modId,
            RootDirectory = rootDir,
            Template = template,
            BackendPluginId = normalizedBackend,
            LastOpenedUtc = DateTime.UtcNow
        };
        await File.WriteAllTextAsync(Path.Combine(rootDir, "project.orionproj"), JsonSerializer.Serialize(proj, JsonOpts), ct);
        RegisterRecent(proj);
        return proj;
    }

    public async Task<OrionProject> OpenProjectAsync(string fileOrDirPath, CancellationToken ct = default)
    {
        var dir = Directory.Exists(fileOrDirPath) ? fileOrDirPath : Path.GetDirectoryName(fileOrDirPath)!;
        var orionProjPath = Path.Combine(dir, "project.orionproj");
        OrionProject proj;

        if (File.Exists(orionProjPath))
        {
            var json = await File.ReadAllTextAsync(orionProjPath, ct);
            proj = JsonSerializer.Deserialize<OrionProject>(json) ?? new OrionProject();
            proj.RootDirectory = dir;

            // Backward-compatible fallback for PascalCase keys (e.g. "BackendPluginId", "SourceRoot", "Name", "ModId")
            try
            {
                using var doc = JsonDocument.Parse(json);
                var root = doc.RootElement;
                if (root.ValueKind == JsonValueKind.Object)
                {
                    if (string.IsNullOrWhiteSpace(proj.Name) && root.TryGetProperty("Name", out var nEl))
                        proj.Name = nEl.GetString() ?? proj.Name;
                    if (string.IsNullOrWhiteSpace(proj.ModId) && root.TryGetProperty("ModId", out var mEl))
                        proj.ModId = mEl.GetString() ?? proj.ModId;
                    if (!root.TryGetProperty("source_root", out _) && root.TryGetProperty("SourceRoot", out var sEl) && !string.IsNullOrWhiteSpace(sEl.GetString()))
                        proj.SourceRoot = sEl.GetString()!;
                    if (!root.TryGetProperty("raw_root", out _) && root.TryGetProperty("RawRoot", out var rEl) && !string.IsNullOrWhiteSpace(rEl.GetString()))
                        proj.RawRoot = rEl.GetString()!;
                    if (!root.TryGetProperty("backend_plugin_id", out _) && root.TryGetProperty("BackendPluginId", out var bEl) && !string.IsNullOrWhiteSpace(bEl.GetString()))
                        proj.BackendPluginId = bEl.GetString()!.Trim().ToLowerInvariant();
                }
            }
            catch { /* ignore malformed fallback */ }

            if (string.Equals(proj.BackendPluginId, OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau, StringComparison.OrdinalIgnoreCase)
                && !File.Exists(Path.Combine(dir, "orion_mod.json")))
            {
                proj.BackendPluginId = DetectBackendFromDirectory(dir);
            }
        }
        else
        {
            var manifestPath = Path.Combine(dir, "orion_mod.json");
            var manifest = File.Exists(manifestPath)
                ? JsonSerializer.Deserialize<OrionModManifest>(await File.ReadAllTextAsync(manifestPath, ct))
                : null;
            var detectedBackend = manifest is not null
                ? OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau
                : DetectBackendFromDirectory(dir);
            proj = new OrionProject
            {
                Name = manifest?.Name is { Length: > 0 } ? manifest.Name : new DirectoryInfo(dir).Name,
                ModId = manifest?.Id ?? new DirectoryInfo(dir).Name.ToLowerInvariant(),
                RootDirectory = dir,
                SourceRoot = Directory.Exists(Path.Combine(dir, "ModScript")) && detectedBackend == OrionStudio.Core.Plugins.ProjectBackendResolver.AmumssLua
                    ? "ModScript"
                    : (Directory.Exists(Path.Combine(dir, "source")) ? "source" : "src"),
                RawRoot = Directory.Exists(Path.Combine(dir, "raw")) ? "raw" : "assets",
                BackendPluginId = detectedBackend
            };
        }

        proj.LastOpenedUtc = DateTime.UtcNow;
        RegisterRecent(proj);
        return proj;
    }

    public List<ProjectTreeNode> BuildProjectTree(OrionProject proj, string filterBucket = "ALL")
    {
        var result = new List<ProjectTreeNode>();
        if (!Directory.Exists(proj.RootDirectory)) return result;

        var buckets = new (string dir, string bucket, string icon)[]
        {
            (proj.SourceRoot, "source", "folder-source"),
            (proj.RawRoot, "raw", "folder-raw"),
            ("resources", "resources", "folder-resources")
        };

        foreach (var (dirName, bucket, icon) in buckets)
        {
            if (filterBucket != "ALL" && !string.Equals(filterBucket, bucket, StringComparison.OrdinalIgnoreCase))
                continue;
            var full = Path.Combine(proj.RootDirectory, dirName);
            if (!Directory.Exists(full)) continue;
            var node = BuildFolderNode(full, proj.RootDirectory, bucket, icon);
            result.Add(node);
        }

        // Fallback if project uses flat layout
        if (result.Count == 0)
            result.Add(BuildFolderNode(proj.RootDirectory, proj.RootDirectory, "source", "folder-source"));

        return result;
    }

    public List<ProjectTreeNode> BuildEngineObjectTree(OrionProject proj)
    {
        var result = new List<ProjectTreeNode>();
        if (!Directory.Exists(proj.RootDirectory))
            return result;

        var allFiles = Directory.EnumerateFiles(proj.RootDirectory, "*", SearchOption.AllDirectories)
            .Where(f => !f.Contains($"{Path.DirectorySeparatorChar}.", StringComparison.Ordinal))
            .ToList();

        string ToNmsVPath(string fullPath)
        {
            var rel = Path.GetRelativePath(proj.RootDirectory, fullPath).Replace('\\', '/');
            foreach (var marker in new[] { "MODELS/", "TEXTURES/", "AUDIO/" })
            {
                var idx = rel.IndexOf(marker, StringComparison.Ordinal);
                if (idx >= 0) return rel[idx..];
            }
            foreach (var marker in new[] { "MODELS/", "TEXTURES/", "AUDIO/" })
            {
                var idx = rel.IndexOf(marker, StringComparison.OrdinalIgnoreCase);
                if (idx >= 0) return rel[idx..];
            }
            return rel;
        }

        static string ToIdentifier(string raw)
        {
            var chars = raw.Select(c => char.IsLetterOrDigit(c) ? c : '_').ToArray();
            var id = new string(chars).Trim('_');
            if (string.IsNullOrEmpty(id)) id = "Asset";
            if (char.IsDigit(id[0])) id = "_" + id;
            return id;
        }

        static void InsertIntoFolderHierarchy(ProjectTreeNode rootGroup, string relSubPath, ProjectTreeNode leafNode, string folderIcon = "folder-yellow")
        {
            var parts = relSubPath.Replace('\\', '/').Split('/', StringSplitOptions.RemoveEmptyEntries);
            var cur = rootGroup;
            for (int i = 0; i < parts.Length - 1; i++)
            {
                var seg = parts[i];
                var existing = cur.Children.FirstOrDefault(c => c.IsFolder && string.Equals(c.Name, seg, StringComparison.OrdinalIgnoreCase));
                if (existing is null)
                {
                    existing = new ProjectTreeNode
                    {
                        Name = seg,
                        IsFolder = true,
                        IsExpanded = true,
                        IconKey = folderIcon,
                        EngineClass = "Folder"
                    };
                    cur.Children.Add(existing);
                }
                cur = existing;
            }
            cur.Children.Add(leafNode);
        }

        string StripPrefixes(string fullPath, params string[] prefixes)
        {
            var rel = Path.GetRelativePath(proj.RootDirectory, fullPath).Replace('\\', '/');
            foreach (var p in prefixes)
            {
                if (rel.StartsWith(p, StringComparison.OrdinalIgnoreCase))
                    return rel[p.Length..].TrimStart('/');
            }
            return rel;
        }

        // 1. Scripts Service (preserves subfolder hierarchy under source/scripts or source/)
        var scriptsGroup = new ProjectTreeNode
        {
            Name = "Scripts",
            IsFolder = true,
            IsExpanded = true,
            IconKey = "folder-source",
            EngineClass = "ScriptService"
        };
        var srcRootName = string.IsNullOrWhiteSpace(proj.SourceRoot) ? "source" : proj.SourceRoot.Trim('/');
        foreach (var f in allFiles.Where(f =>
                     f.EndsWith(".luau", StringComparison.OrdinalIgnoreCase) ||
                     f.EndsWith(".lua", StringComparison.OrdinalIgnoreCase) ||
                     f.EndsWith(".cs", StringComparison.OrdinalIgnoreCase) ||
                     f.EndsWith(".py", StringComparison.OrdinalIgnoreCase)).OrderBy(f => f))
        {
            var name = Path.GetFileName(f);
            var (kind, icon, label, hex) = ClassifyFile(name);
            var isRegistry = string.Equals(name, "orion_assets.luau", StringComparison.OrdinalIgnoreCase);
            var relSub = StripPrefixes(f, $"{srcRootName}/scripts/", $"{srcRootName}/", "src/scripts/", "src/", "scripts/", "ModScript/");
            var engClass = isRegistry ? "ModuleScript"
                : name.EndsWith(".cs", StringComparison.OrdinalIgnoreCase) ? "CSharpModScript"
                : name.EndsWith(".py", StringComparison.OrdinalIgnoreCase) ? "PythonModScript"
                : name.EndsWith(".lua", StringComparison.OrdinalIgnoreCase) ? "AmumssLuaScript"
                : (kind == AssetDomainKind.HudLuau ? "HudScript" : "LuauScript");
            InsertIntoFolderHierarchy(scriptsGroup, relSub, new ProjectTreeNode
            {
                Name = isRegistry ? "orion_assets.luau (Auto-Registry)" : name,
                FullPath = f,
                RelativePath = Path.GetRelativePath(proj.RootDirectory, f),
                Bucket = "source",
                IsFolder = false,
                Kind = kind,
                IconKey = icon,
                KindLabel = label,
                AccentHex = hex,
                EngineClass = engClass,
                NmsVPath = ToNmsVPath(f),
                InfoSummary = $"{new FileInfo(f).Length / 1024.0:0.0} KB"
            }, "folder-source");
        }
        result.Add(scriptsGroup);

        // 2. Models (NmsModelPrefab)
        var modelsGroup = new ProjectTreeNode
        {
            Name = "Models (3D Prefabs)",
            IsFolder = true,
            IsExpanded = true,
            IconKey = "folder-raw",
            EngineClass = "ModelsService"
        };
        var sceneFiles = allFiles
            .Where(f => f.EndsWith(".SCENE.MBIN", StringComparison.OrdinalIgnoreCase) &&
                        !f.EndsWith("_PLACEMENT.SCENE.MBIN", StringComparison.OrdinalIgnoreCase))
            .OrderBy(f => f)
            .ToList();

        foreach (var sc in sceneFiles)
        {
            var scName = Path.GetFileName(sc);
            var slug = scName[..^".SCENE.MBIN".Length];
            var id = ToIdentifier(slug);
            var vpath = ToNmsVPath(sc);
            var scDir = Path.GetDirectoryName(sc) ?? proj.RootDirectory;

            var modelNode = new ProjectTreeNode
            {
                Name = slug,
                FullPath = sc,
                RelativePath = Path.GetRelativePath(proj.RootDirectory, sc),
                Bucket = "raw",
                IsFolder = false,
                IsExpanded = true,
                Kind = AssetDomainKind.Model3D,
                IconKey = "file-3d",
                KindLabel = "NmsModelPrefab",
                AccentHex = "#C084FC",
                EngineClass = "NmsModelPrefab",
                NmsVPath = vpath,
                LuauSymbol = $"Assets.Models.{id}",
                ParentScenePath = sc,
                InfoSummary = vpath
            };

            // Animator + AnimationClips
            var animDir = Path.Combine(scDir, "ANIMS");
            var animClips = Directory.Exists(animDir)
                ? Directory.GetFiles(animDir, "*.ANIM.MBIN", SearchOption.TopDirectoryOnly).OrderBy(x => x).ToArray()
                : [];
            var animatorNode = new ProjectTreeNode
            {
                Name = $"Animator ({animClips.Length} clips)",
                FullPath = sc,
                RelativePath = modelNode.RelativePath,
                Bucket = "raw",
                IsFolder = false,
                IsExpanded = animClips.Length > 0,
                Kind = AssetDomainKind.Anim,
                IconKey = "file-anim",
                EngineClass = "AnimationController",
                NmsVPath = vpath,
                LuauSymbol = $"Assets.Models.{id}.PlayAnim",
                ParentScenePath = sc,
                InfoSummary = "Double-click to open Animation Editor"
            };
            foreach (var af in animClips)
            {
                var afName = Path.GetFileName(af);
                var clipSlug = afName[..^".ANIM.MBIN".Length];
                if (clipSlug.StartsWith(slug + "_", StringComparison.OrdinalIgnoreCase))
                    clipSlug = clipSlug[(slug.Length + 1)..];
                animatorNode.Children.Add(new ProjectTreeNode
                {
                    Name = clipSlug,
                    FullPath = af,
                    RelativePath = Path.GetRelativePath(proj.RootDirectory, af),
                    Bucket = "raw",
                    IsFolder = false,
                    Kind = AssetDomainKind.Anim,
                    IconKey = "file-anim",
                    EngineClass = "AnimationClip",
                    NmsVPath = ToNmsVPath(af),
                    LuauSymbol = $"Assets.Models.{id}.PlayAnim(nodeId, \"{clipSlug}\")",
                    ParentScenePath = sc,
                    InfoSummary = $"{new FileInfo(af).Length / 1024.0:0.0} KB"
                });
            }
            modelNode.Children.Add(animatorNode);

            // Materials
            var mats = Directory.GetFiles(scDir, "*.MATERIAL.MBIN", SearchOption.TopDirectoryOnly).OrderBy(x => x).ToArray();
            if (mats.Length > 0)
            {
                var matFolder = new ProjectTreeNode
                {
                    Name = $"Materials ({mats.Length})",
                    IsFolder = true,
                    IsExpanded = false,
                    IconKey = "folder-resources",
                    EngineClass = "MaterialGroup"
                };
                foreach (var mf in mats)
                {
                    matFolder.Children.Add(new ProjectTreeNode
                    {
                        Name = Path.GetFileNameWithoutExtension(Path.GetFileNameWithoutExtension(mf)),
                        FullPath = mf,
                        RelativePath = Path.GetRelativePath(proj.RootDirectory, mf),
                        Bucket = "raw",
                        IsFolder = false,
                        Kind = AssetDomainKind.Mbin,
                        IconKey = "file-mbin",
                        EngineClass = "NmsMaterial",
                        NmsVPath = ToNmsVPath(mf),
                        ParentScenePath = sc
                    });
                }
                modelNode.Children.Add(matFolder);
            }

            // Entities / Physics
            var entDir = Path.Combine(scDir, "ENTITIES");
            if (Directory.Exists(entDir))
            {
                var ents = Directory.GetFiles(entDir, "*.ENTITY.MBIN", SearchOption.TopDirectoryOnly).OrderBy(x => x).ToArray();
                foreach (var ef in ents)
                {
                    modelNode.Children.Add(new ProjectTreeNode
                    {
                        Name = Path.GetFileName(ef).Replace(".ENTITY.MBIN", "", StringComparison.OrdinalIgnoreCase),
                        FullPath = ef,
                        RelativePath = Path.GetRelativePath(proj.RootDirectory, ef),
                        Bucket = "raw",
                        IsFolder = false,
                        Kind = AssetDomainKind.Mbin,
                        IconKey = "file-mbin",
                        EngineClass = "NmsPhysicsEntity",
                        NmsVPath = ToNmsVPath(ef),
                        ParentScenePath = sc
                    });
                }
            }

            modelsGroup.Children.Add(modelNode);
        }
        result.Add(modelsGroup);

        // 3. Audio Service
        var audioFiles = allFiles.Where(f =>
            f.EndsWith(".wem", StringComparison.OrdinalIgnoreCase) ||
            f.EndsWith(".ogg", StringComparison.OrdinalIgnoreCase) ||
            f.EndsWith(".wav", StringComparison.OrdinalIgnoreCase)).OrderBy(f => f).ToList();
        var audioGroup = new ProjectTreeNode
        {
            Name = $"Audio ({audioFiles.Count})",
            IsFolder = true,
            IsExpanded = audioFiles.Count > 0,
            IconKey = "folder-resources",
            EngineClass = "AudioService"
        };
        foreach (var af in audioFiles)
        {
            var id = ToIdentifier(Path.GetFileNameWithoutExtension(af));
            var relAudio = StripPrefixes(af, "resources/AUDIO/", "resources/audio/", "resources/", "AUDIO/", "audio/");
            InsertIntoFolderHierarchy(audioGroup, relAudio, new ProjectTreeNode
            {
                Name = Path.GetFileNameWithoutExtension(af),
                FullPath = af,
                RelativePath = Path.GetRelativePath(proj.RootDirectory, af),
                Bucket = "resources",
                IsFolder = false,
                Kind = AssetDomainKind.Audio,
                IconKey = "file-audio",
                EngineClass = "AudioAsset",
                NmsVPath = ToNmsVPath(af),
                LuauSymbol = $"Assets.Audio.{id}"
            }, "folder-resources");
        }
        result.Add(audioGroup);

        // 4. Textures
        var texFiles = allFiles.Where(f => f.EndsWith(".dds", StringComparison.OrdinalIgnoreCase)).OrderBy(f => f).ToList();
        var texGroup = new ProjectTreeNode
        {
            Name = $"Textures ({texFiles.Count})",
            IsFolder = true,
            IsExpanded = false,
            IconKey = "folder-resources",
            EngineClass = "TextureService"
        };
        foreach (var tf in texFiles)
        {
            var id = ToIdentifier(Path.GetFileNameWithoutExtension(tf));
            var relTex = StripPrefixes(tf, "raw/models/TEXTURES/ORION/", "raw/models/TEXTURES/", "resources/TEXTURES/", "resources/", "TEXTURES/");
            InsertIntoFolderHierarchy(texGroup, relTex, new ProjectTreeNode
            {
                Name = Path.GetFileNameWithoutExtension(tf),
                FullPath = tf,
                RelativePath = Path.GetRelativePath(proj.RootDirectory, tf),
                Bucket = "resources",
                IsFolder = false,
                Kind = AssetDomainKind.Dds,
                IconKey = "file-dds",
                EngineClass = "TextureAsset",
                NmsVPath = ToNmsVPath(tf),
                LuauSymbol = $"Assets.Textures.{id}"
            }, "folder-resources");
        }
        result.Add(texGroup);

        // 5. DataTables
        var dataFiles = allFiles.Where(f => f.EndsWith(".mbin_delta.json", StringComparison.OrdinalIgnoreCase)).OrderBy(f => f).ToList();
        var dataGroup = new ProjectTreeNode
        {
            Name = $"DataTables ({dataFiles.Count})",
            IsFolder = true,
            IsExpanded = dataFiles.Count > 0,
            IconKey = "folder-yellow",
            EngineClass = "DataService"
        };
        foreach (var df in dataFiles)
        {
            var relData = StripPrefixes(df, $"{srcRootName}/data/", $"{srcRootName}/", "src/data/", "src/");
            InsertIntoFolderHierarchy(dataGroup, relData, new ProjectTreeNode
            {
                Name = Path.GetFileName(df).Replace(".mbin_delta.json", "", StringComparison.OrdinalIgnoreCase),
                FullPath = df,
                RelativePath = Path.GetRelativePath(proj.RootDirectory, df),
                Bucket = "source",
                IsFolder = false,
                Kind = AssetDomainKind.Delta,
                IconKey = "file-delta",
                EngineClass = "MbinDataTable",
                NmsVPath = ToNmsVPath(df)
            });
        }
        result.Add(dataGroup);

        return result;
    }

    public void SyncOrionAssetsModule(OrionProject proj)
    {
        if (!string.Equals(proj.BackendPluginId, OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau, StringComparison.OrdinalIgnoreCase))
            return;
        if (!Directory.Exists(proj.RootDirectory)) return;
        var srcDir = Path.Combine(proj.RootDirectory, string.IsNullOrWhiteSpace(proj.SourceRoot) ? "src" : proj.SourceRoot);
        if (!Directory.Exists(srcDir)) return;

        var tree = BuildEngineObjectTree(proj);
        var modelsNode = tree.FirstOrDefault(n => n.EngineClass == "ModelsService");
        var audioNode = tree.FirstOrDefault(n => n.EngineClass == "AudioService");
        var texNode = tree.FirstOrDefault(n => n.EngineClass == "TextureService");

        static string ToId(string raw)
        {
            var chars = raw.Select(c => char.IsLetterOrDigit(c) ? c : '_').ToArray();
            var id = new string(chars).Trim('_');
            if (string.IsNullOrEmpty(id)) id = "Asset";
            if (char.IsDigit(id[0])) id = "_" + id;
            return id;
        }

        var sb = new System.Text.StringBuilder();
        sb.AppendLine("--!strict");
        sb.AppendLine("-- Auto-generated by Orion Studio Explorer (Roblox/Unity-style Object Registry)");
        sb.AppendLine("-- Do not edit manually; use: local Assets = require(\"orion_assets\")");
        sb.AppendLine("local orion = require(\"@orion/v1\")");
        sb.AppendLine("local Assets = {}");
        sb.AppendLine();
        sb.AppendLine("Assets.Models = {");
        if (modelsNode is not null)
        {
            var seenIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var m in modelsNode.Children.OrderByDescending(c => c.NmsVPath.StartsWith("MODELS/", StringComparison.OrdinalIgnoreCase)))
            {
                var id = ToId(m.Name);
                if (!seenIds.Add(id)) continue;
                var animator = m.Children.FirstOrDefault(c => c.EngineClass == "AnimationController");
                var animNames = animator?.Children.Select(a => a.Name).ToList() ?? [];
                var defaultAnim = animNames.FirstOrDefault() ?? "IDLE";
                var animTable = animNames.Count > 0
                    ? string.Join(", ", animNames.Select(a => $"{ToId(a)} = \"{a}\""))
                    : "";
                sb.AppendLine($"    {id} = {{");
                sb.AppendLine($"        ClassName = \"NmsModelPrefab\",");
                sb.AppendLine($"        Scene = \"{m.NmsVPath}\",");
                sb.AppendLine($"        Anims = {{ {animTable} }},");
                sb.AppendLine($"        Spawn = function(x: number, y: number, z: number, scale: number?)");
                sb.AppendLine($"            return orion.world.spawnScene(\"{m.NmsVPath}\", x, y, z, 0, 0, 0, scale or 1.0)");
                sb.AppendLine($"        end,");
                sb.AppendLine($"        SpawnNearPlayer = function(dx: number?, dy: number?, dz: number?, scale: number?)");
                sb.AppendLine($"            local p = orion.player.get()");
                sb.AppendLine($"            return orion.world.spawnScene(\"{m.NmsVPath}\", p.x + (dx or 4), p.y + (dy or 0), p.z + (dz or 4), 0, 0, 0, scale or 1.0)");
                sb.AppendLine($"        end,");
                sb.AppendLine($"        PlayAnim = function(nodeId: any, animName: string?, loop: boolean?, speed: number?)");
                sb.AppendLine($"            return orion.anim.play(nodeId, animName or \"{defaultAnim}\", {{ loop = loop ~= false, speed = speed or 1.0 }})");
                sb.AppendLine($"        end,");
                sb.AppendLine($"        StopAnim = function(nodeId: any)");
                sb.AppendLine($"            return orion.anim.stop(nodeId)");
                sb.AppendLine($"        end,");
                sb.AppendLine($"    }},");
            }
        }
        sb.AppendLine("}");
        sb.AppendLine();
        sb.AppendLine("Assets.Audio = {");
        if (audioNode is not null)
        {
            foreach (var a in audioNode.Children)
                sb.AppendLine($"    {ToId(a.Name)} = \"{a.NmsVPath}\",");
        }
        sb.AppendLine("}");
        sb.AppendLine();
        sb.AppendLine("Assets.Textures = {");
        if (texNode is not null)
        {
            foreach (var t in texNode.Children)
                sb.AppendLine($"    {ToId(t.Name)} = \"{t.NmsVPath}\",");
        }
        sb.AppendLine("}");
        sb.AppendLine();
        sb.AppendLine("return Assets");

        var outPath = Path.Combine(srcDir, "orion_assets.luau");
        var content = sb.ToString();
        if (!File.Exists(outPath) || File.ReadAllText(outPath) != content)
            File.WriteAllText(outPath, content);
    }

    private static ProjectTreeNode BuildFolderNode(string fullPath, string rootDir, string bucket, string iconKey)
    {
        var di = new DirectoryInfo(fullPath);
        var node = new ProjectTreeNode
        {
            Name = di.Name,
            FullPath = di.FullName,
            RelativePath = Path.GetRelativePath(rootDir, di.FullName),
            Bucket = bucket,
            IsFolder = true,
            IsExpanded = true,
            IconKey = iconKey
        };

        foreach (var sub in di.GetDirectories().OrderBy(d => d.Name))
        {
            if (sub.Name.StartsWith('.')) continue;
            node.Children.Add(BuildFolderNode(sub.FullName, rootDir, bucket, "folder-yellow"));
        }

        foreach (var file in di.GetFiles().OrderBy(f => f.Name))
        {
            var (kind, fIcon, label, hex) = ClassifyFile(file.Name);
            node.Children.Add(new ProjectTreeNode
            {
                Name = file.Name,
                FullPath = file.FullName,
                RelativePath = Path.GetRelativePath(rootDir, file.FullName),
                Bucket = bucket,
                IsFolder = false,
                Kind = kind,
                IconKey = fIcon,
                KindLabel = label,
                AccentHex = hex,
                InfoSummary = $"{file.Length / 1024.0:0.0} KB"
            });
        }

        return node;
    }

    public static (AssetDomainKind kind, string iconKey, string label, string hex) ClassifyFile(string fileName)
    {
        var lower = fileName.ToLowerInvariant();
        if (lower.EndsWith(".luau"))
        {
            bool isHud = lower.Contains("hud") || lower.Contains("ui") || lower.Contains("terminal");
            return isHud
                ? (AssetDomainKind.HudLuau, "file-ngui", "hud.luau", "#FBBF24")
                : (AssetDomainKind.Luau, "file-luau", "luau", "#38BDF8");
        }
        if (lower.EndsWith(".lua")) return (AssetDomainKind.Luau, "file-luau", "amumss.lua", "#60A5FA");
        if (lower.EndsWith(".cs")) return (AssetDomainKind.Luau, "file-luau", "nmsmb.cs", "#A78BFA");
        if (lower.EndsWith(".py")) return (AssetDomainKind.Luau, "file-luau", "nmspy.py", "#FBBF24");
        if (lower.EndsWith(".mbin_delta.json")) return (AssetDomainKind.Delta, "file-delta", "delta", "#34D399");
        if (lower.EndsWith(".anim.mbin")) return (AssetDomainKind.Anim, "file-anim", "anim", "#818CF8");
        if (lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.data.mbin.pc") || lower.EndsWith(".scene.mbin")) return (AssetDomainKind.Model3D, "file-3d", "geometry", "#C084FC");
        if (lower.EndsWith(".glb") || lower.EndsWith(".gltf") || lower.EndsWith(".fbx") || lower.EndsWith(".obj")) return (AssetDomainKind.ModelConvert, "file-3d-convert", "3d->nms", "#2DD4BF");
        if (lower.EndsWith(".dds")) return (AssetDomainKind.Dds, "file-dds", "dds", "#F472B6");
        if (lower.EndsWith(".ogg") || lower.EndsWith(".wav") || lower.EndsWith(".mp3") || lower.EndsWith(".flac") || lower.EndsWith(".wem") || lower.EndsWith(".aac") || lower.EndsWith(".m4a")) return (AssetDomainKind.Audio, "file-audio", "audio", "#FB923C");
        if (lower.EndsWith(".glsl")) return (AssetDomainKind.Shader, "file-shader", "glsl", "#F97316");
        return (AssetDomainKind.Mbin, "file-mbin", Path.GetExtension(fileName).TrimStart('.'), "#34D399");
    }

    private void RegisterRecent(OrionProject proj)
    {
        var list = LoadRecentProjects().Where(r => !string.Equals(r.RootDirectory, proj.RootDirectory, StringComparison.OrdinalIgnoreCase)).ToList();
        list.Insert(0, new RecentProjectEntry
        {
            Name = proj.Name,
            RootDirectory = proj.RootDirectory,
            ProjectFilePath = Path.Combine(proj.RootDirectory, "project.orionproj"),
            AccentColorHex = proj.AccentColorHex,
            LastOpenedUtc = proj.LastOpenedUtc
        });
        SaveRecentProjects(list.Take(12));
    }

    private static string BuildTemplateScript(string name, ProjectTemplateKind template) => template switch
    {
        ProjectTemplateKind.NguiHud => $$"""
            --!strict
            -- {{name}} (Code-First HUD • Orion NLM v5.0)
            local orion = require("@orion/v1")
            local Mod = {}
            local visible = false

            function Mod.onBoot()
                orion.ui.registerLayer("HUD_MAIN", "UI/HUD_MAIN.MBIN", { captureMouse = true })
                orion.ui.setText("HUD_MAIN", "TITLE_TXT", "{{name.ToUpperInvariant()}}")
                orion.ui.setElementPos("HUD_MAIN", "MAIN_PANEL", 0.30, 0.22)
                orion.input.bindHotkey(orion.input.Keys.F7, function()
                    visible = not visible
                    orion.ui.setVisible("HUD_MAIN", visible)
                end)
            end

            return Mod
            """,
        ProjectTemplateKind.Actor3D => $$"""
            --!strict
            --!native
            -- {{name}} (3D Companion / Actor • Orion NLM v5.0)
            local orion = require("@orion/v1")
            local Mod = {}

            function Mod.onBoot()
                orion.runtime.log("INFO", "{{name}} booted")
                orion.actors.spawn({ role = "droid", archetype = "CUSTOM_ACTOR", name = "{{name}}" })
            end

            return Mod
            """,
        _ => $$"""
            --!strict
            -- {{name}} (Orion NLM v5.0 • Contract @orion/v1)
            local orion = require("@orion/v1")
            local Mod = {}

            function Mod.onBoot()
                orion.runtime.log("INFO", "{{name}} booted")
            end

            return Mod
            """
    };

    private static string DetectBackendFromDirectory(string dir)
    {
        try
        {
            if (File.Exists(Path.Combine(dir, "orion_mod.json")) ||
                Directory.EnumerateFiles(dir, "*.luau", SearchOption.AllDirectories).Any())
                return OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau;
            if (Directory.EnumerateFiles(dir, "*.py", SearchOption.AllDirectories).Any())
                return OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPy;
            if (Directory.Exists(Path.Combine(dir, "ModScript")) ||
                Directory.EnumerateFiles(dir, "*.lua", SearchOption.AllDirectories).Any())
                return OrionStudio.Core.Plugins.ProjectBackendResolver.AmumssLua;
        }
        catch { /* fallback to OrionLuau */ }
        return OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau;
    }

    [GeneratedRegex("[^a-z0-9_]")]
    private static partial Regex SlugRegex();
}
