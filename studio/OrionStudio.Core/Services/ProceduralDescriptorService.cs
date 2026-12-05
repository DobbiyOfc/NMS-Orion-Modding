using System.Text.Json;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using CommunityToolkit.Mvvm.ComponentModel;
using OrionStudio.Core.Models;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.Core.Services;

public enum PaintFinishMode
{
    Standard,
    Metallic,
    Matte,
    Stealth
}

public sealed partial class ProceduralSlotOption : ObservableObject
{
    public string Id { get; init; } = string.Empty;
    public string DisplayName { get; init; } = string.Empty;
    public string ReferencePath { get; init; } = string.Empty;
    public string NodePath { get; init; } = string.Empty;
    public SceneReferenceNode? RefTransform { get; init; }
    public List<int> SubmeshIndices { get; } = [];

    [ObservableProperty] private bool _isLoaded;
    [ObservableProperty] private bool _isSelectedInSlot;

    private AssetBrowserItem? _previewAssetItem;
    public AssetBrowserItem? PreviewAssetItem =>
        _previewAssetItem ??= string.IsNullOrWhiteSpace(ReferencePath)
            ? null
            : new AssetBrowserItem
            {
                Id = "forge_opt:" + ReferencePath,
                Name = DisplayName,
                SubPath = ReferencePath,
                PreviewKey = ReferencePath,
                PreviewKind = FastPreviewKind.Object3D
            };
}

public sealed partial class ProceduralSlotGroup : ObservableObject
{
    public string SlotId { get; init; } = string.Empty;
    public string DisplayName { get; init; } = string.Empty;
    public string PaintLayer { get; init; } = "Primary"; // Primary, Secondary, Accent, Emission
    public string? ParentSlotId { get; init; }
    public string? ParentOptionId { get; init; }
    public List<ProceduralSlotOption> Options { get; } = [];

    [ObservableProperty] private int _selectedIndex;
    [ObservableProperty] private bool _isLocked;
    [ObservableProperty] private bool _isActiveForParent = true;
    [ObservableProperty] private double _offsetX;
    [ObservableProperty] private double _offsetY;
    [ObservableProperty] private double _offsetZ;
    [ObservableProperty] private double _scale = 1.0;

    public ProceduralSlotOption? SelectedOption =>
        Options.Count > 0 && SelectedIndex >= 0 && SelectedIndex < Options.Count
            ? Options[SelectedIndex]
            : null;

    public string OptionCounterText => Options.Count > 0 ? $"{SelectedIndex + 1} / {Options.Count}" : "0 / 0";

    partial void OnSelectedIndexChanged(int value)
    {
        for (int i = 0; i < Options.Count; i++)
            Options[i].IsSelectedInSlot = i == value;
        OnPropertyChanged(nameof(SelectedOption));
        OnPropertyChanged(nameof(OptionCounterText));
    }

    public void NextOption()
    {
        if (Options.Count <= 1) return;
        SelectedIndex = (SelectedIndex + 1) % Options.Count;
    }

    public void PrevOption()
    {
        if (Options.Count <= 1) return;
        SelectedIndex = (SelectedIndex - 1 + Options.Count) % Options.Count;
    }
}

public sealed class SceneReferenceNode
{
    public string Name { get; init; } = string.Empty;
    public string SceneGraphPath { get; init; } = string.Empty;
    public double TransX { get; init; }
    public double TransY { get; init; }
    public double TransZ { get; init; }
    public double RotX { get; init; }
    public double RotY { get; init; }
    public double RotZ { get; init; }
    public double ScaleX { get; init; } = 1.0;
    public double ScaleY { get; init; } = 1.0;
    public double ScaleZ { get; init; } = 1.0;
    public double[] WorldMatrix { get; init; } =
    [
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, 0,
        0, 0, 0, 1
    ];
}

public sealed class ForgeBlueprint
{
    public string Name { get; set; } = string.Empty;
    public string TargetVPath { get; set; } = string.Empty;
    public string SeedHex { get; set; } = "0x4A9F1C20";
    public Dictionary<string, string> SelectedSlotOptions { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    public Dictionary<string, double[]> SlotTransforms { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    public string PrimaryHex { get; set; } = string.Empty;
    public string SecondaryHex { get; set; } = string.Empty;
    public string AccentHex { get; set; } = string.Empty;
    public string EmissionHex { get; set; } = string.Empty;
    public PaintFinishMode FinishMode { get; set; } = PaintFinishMode.Standard;
    public double WholeScale { get; set; } = 1.0;
    public double WholeRotY { get; set; }
    public DateTime SavedUtc { get; set; } = DateTime.UtcNow;
}

public sealed class ProceduralDescriptorService
{
    private static readonly Regex RxTypeList = new(
        "<Property\\s+name=\"TypeId\"\\s+value=\"(?<type>[^\"]+)\"\\s*/>",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex RxDescId = new(
        "<Property\\s+name=\"Id\"\\s+value=\"(?<id>[^\"]+)\"\\s*/>",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex RxDescName = new(
        "<Property\\s+name=\"Name\"\\s+value=\"(?<name>[^\"]+)\"\\s*/>",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex RxRefPath = new(
        "<Property\\s+name=\"ReferencePaths\"\\s+value=\"(?<ref>[^\"]+)\"",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    public List<SceneReferenceNode> ParseSceneReferences(string sceneMxml)
    {
        var list = new List<SceneReferenceNode>();
        if (string.IsNullOrWhiteSpace(sceneMxml)) return list;

        try
        {
            var doc = XDocument.Parse(sceneMxml);
            if (doc.Root is null) return list;

            double[] identity =
            [
                1, 0, 0, 0,
                0, 1, 0, 0,
                0, 0, 1, 0,
                0, 0, 0, 1
            ];
            WalkSceneNode(doc.Root, identity, list);
        }
        catch
        {
            // Ignore malformed XML
        }
        return list;
    }

    private static void WalkSceneNode(XElement nodeEl, double[] parentWorld, List<SceneReferenceNode> outRefs)
    {
        string name = GetPropValue(nodeEl, "Name");
        string type = GetPropValue(nodeEl, "Type");

        var tfEl = nodeEl.Elements("Property").FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "Transform", StringComparison.OrdinalIgnoreCase));
        double tx = ReadDouble(tfEl, "TransX", 0), ty = ReadDouble(tfEl, "TransY", 0), tz = ReadDouble(tfEl, "TransZ", 0);
        double rx = ReadDouble(tfEl, "RotX", 0), ry = ReadDouble(tfEl, "RotY", 0), rz = ReadDouble(tfEl, "RotZ", 0);
        double sx = ReadDouble(tfEl, "ScaleX", 1), sy = ReadDouble(tfEl, "ScaleY", 1), sz = ReadDouble(tfEl, "ScaleZ", 1);

        var local = BuildLocalMatrix(tx, ty, tz, rx, ry, rz, sx, sy, sz);
        var world = Multiply4x4(parentWorld, local);

        if (string.Equals(type, "REFERENCE", StringComparison.OrdinalIgnoreCase))
        {
            var attrsEl = nodeEl.Elements("Property").FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "Attributes", StringComparison.OrdinalIgnoreCase));
            if (attrsEl is not null)
            {
                foreach (var attr in attrsEl.Elements("Property"))
                {
                    if (string.Equals(GetPropValue(attr, "Name"), "SCENEGRAPH", StringComparison.OrdinalIgnoreCase))
                    {
                        var sg = GetPropValue(attr, "Value").Replace('\\', '/').TrimStart('/');
                        if (!string.IsNullOrWhiteSpace(sg))
                        {
                            outRefs.Add(new SceneReferenceNode
                            {
                                Name = name,
                                SceneGraphPath = sg,
                                TransX = tx, TransY = ty, TransZ = tz,
                                RotX = rx, RotY = ry, RotZ = rz,
                                ScaleX = sx, ScaleY = sy, ScaleZ = sz,
                                WorldMatrix = world
                            });
                        }
                        break;
                    }
                }
            }
        }

        var childrenEl = nodeEl.Elements("Property").FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "Children", StringComparison.OrdinalIgnoreCase));
        if (childrenEl is not null)
        {
            foreach (var child in childrenEl.Elements("Property"))
                WalkSceneNode(child, world, outRefs);
        }
    }

    private static string GetPropValue(XElement el, string propName)
    {
        var p = el.Elements("Property").FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), propName, StringComparison.OrdinalIgnoreCase));
        return ((string?)p?.Attribute("value") ?? string.Empty).Trim();
    }

    private static double ReadDouble(XElement? el, string propName, double def)
    {
        if (el is null) return def;
        var s = GetPropValue(el, propName);
        return double.TryParse(s, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var d) ? d : def;
    }

    private static double[] BuildLocalMatrix(double tx, double ty, double tz, double rxDeg, double ryDeg, double rzDeg, double sx, double sy, double sz)
    {
        double rx = rxDeg * Math.PI / 180.0;
        double ry = ryDeg * Math.PI / 180.0;
        double rz = rzDeg * Math.PI / 180.0;

        double cx = Math.Cos(rx), snx = Math.Sin(rx);
        double cy = Math.Cos(ry), sny = Math.Sin(ry);
        double cz = Math.Cos(rz), snz = Math.Sin(rz);

        // Column-vector TRS: T * Rz * Ry * Rx * S (or NMS YXZ/ZYX Euler)
        double r00 = cy * cz;
        double r01 = cz * snx * sny - cx * snz;
        double r02 = cx * cz * sny + snx * snz;

        double r10 = cy * snz;
        double r11 = cx * cz + snx * sny * snz;
        double r12 = cx * sny * snz - cz * snx;

        double r20 = -sny;
        double r21 = cy * snx;
        double r22 = cx * cy;

        return
        [
            r00 * sx, r01 * sy, r02 * sz, tx,
            r10 * sx, r11 * sy, r12 * sz, ty,
            r20 * sx, r21 * sy, r22 * sz, tz,
            0,        0,        0,        1
        ];
    }

    private static double[] Multiply4x4(double[] a, double[] b)
    {
        var r = new double[16];
        for (int row = 0; row < 4; row++)
        {
            for (int col = 0; col < 4; col++)
            {
                r[row * 4 + col] =
                    a[row * 4 + 0] * b[0 * 4 + col] +
                    a[row * 4 + 1] * b[1 * 4 + col] +
                    a[row * 4 + 2] * b[2 * 4 + col] +
                    a[row * 4 + 3] * b[3 * 4 + col];
            }
        }
        return r;
    }

    public static float[] TransformPositions(float[] positions, SceneReferenceNode tf)
    {
        if (positions.Length < 3 || tf.WorldMatrix.Length < 16) return positions;
        var m = tf.WorldMatrix;
        var outPos = new float[positions.Length];
        for (int i = 0; i + 2 < positions.Length; i += 3)
        {
            double x = positions[i], y = positions[i + 1], z = positions[i + 2];
            outPos[i] = (float)(m[0] * x + m[1] * y + m[2] * z + m[3]);
            outPos[i + 1] = (float)(m[4] * x + m[5] * y + m[6] * z + m[7]);
            outPos[i + 2] = (float)(m[8] * x + m[9] * y + m[10] * z + m[11]);
        }
        return outPos;
    }

    public IReadOnlyList<ProceduralSlotGroup> BuildSlotTreeForLazyAssembly(
        string descriptorMxml,
        string? sceneMxml)
    {
        var groups = new List<ProceduralSlotGroup>();
        try
        {
            var doc = XDocument.Parse(descriptorMxml);
            if (doc.Root is null) return groups;

            var allOptions = new List<ProceduralSlotOption>();
            WalkDescriptorList(doc.Root, null, null, string.Empty, groups, allOptions);

            var sceneRefs = !string.IsNullOrWhiteSpace(sceneMxml)
                ? ParseSceneReferences(sceneMxml)
                : new List<SceneReferenceNode>();

            // Attach exact NMS WorldMatrix transform from parent SCENE.MBIN to each option
            foreach (var group in groups)
            {
                for (int i = 0; i < group.Options.Count; i++)
                {
                    var opt = group.Options[i];
                    opt.IsLoaded = string.IsNullOrWhiteSpace(opt.ReferencePath); // _NONE options need no load
                    if (!string.IsNullOrWhiteSpace(opt.ReferencePath) && sceneRefs.Count > 0)
                    {
                        var normRef = opt.ReferencePath.Replace('\\', '/').TrimStart('/');
                        var tfMatch = sceneRefs.FirstOrDefault(r =>
                            r.SceneGraphPath.Equals(normRef, StringComparison.OrdinalIgnoreCase) ||
                            r.Name.Equals(opt.Id, StringComparison.OrdinalIgnoreCase));
                        if (tfMatch is not null)
                        {
                            group.Options[i] = new ProceduralSlotOption
                            {
                                Id = opt.Id,
                                DisplayName = opt.DisplayName,
                                ReferencePath = normRef.ToLowerInvariant(),
                                NodePath = opt.NodePath,
                                RefTransform = tfMatch,
                                IsLoaded = false
                            };
                        }
                    }
                }
            }
            return groups;
        }
        catch
        {
            return new List<ProceduralSlotGroup>();
        }
    }

    public IReadOnlyList<ProceduralSlotGroup> BuildSlots(
        IReadOnlyList<MeshSubmeshData> submeshes,
        string? descriptorMxml = null)
    {
        if (!string.IsNullOrWhiteSpace(descriptorMxml) && submeshes.Count > 0)
        {
            var treeSlots = BuildSlotsFromDescriptorTree(descriptorMxml, submeshes);
            if (treeSlots.Count > 0)
                return treeSlots;
        }

        return BuildSlotsFromSubmeshes(submeshes);
    }

    private List<ProceduralSlotGroup> BuildSlotsFromDescriptorTree(
        string descriptorMxml,
        IReadOnlyList<MeshSubmeshData> submeshes)
    {
        var groups = new List<ProceduralSlotGroup>();
        try
        {
            var doc = XDocument.Parse(descriptorMxml);
            if (doc.Root is null) return groups;

            var allOptions = new List<ProceduralSlotOption>();
            WalkDescriptorList(doc.Root, null, null, string.Empty, groups, allOptions);

            if (groups.Count == 0 || allOptions.Count == 0)
                return new List<ProceduralSlotGroup>();

            // Longest-prefix match: assign each LOD0 submesh to the deepest matching NodePath
            var orderedOpts = allOptions
                .Where(o => !string.IsNullOrWhiteSpace(o.NodePath))
                .OrderByDescending(o => o.NodePath.Length)
                .ToList();

            var assigned = new HashSet<int>();
            for (int idx = 0; idx < submeshes.Count; idx++)
            {
                var rawName = submeshes[idx].Name ?? string.Empty;
                if (rawName.Contains("LOD1", StringComparison.OrdinalIgnoreCase) ||
                    rawName.Contains("LOD2", StringComparison.OrdinalIgnoreCase) ||
                    rawName.Contains("LOD3", StringComparison.OrdinalIgnoreCase))
                    continue;

                var normSub = rawName.TrimStart('/');
                var match = orderedOpts.FirstOrDefault(o =>
                    normSub.StartsWith(o.NodePath + "/", StringComparison.OrdinalIgnoreCase) ||
                    normSub.Equals(o.NodePath, StringComparison.OrdinalIgnoreCase));

                if (match is not null)
                {
                    match.SubmeshIndices.Add(idx);
                    match.IsLoaded = true;
                    assigned.Add(idx);
                }
            }

            // Keep only groups that have at least one option with geometry (or a _NONE option paired with geometry)
            groups.RemoveAll(g => !g.Options.Any(o => o.SubmeshIndices.Count > 0));
            return groups;
        }
        catch
        {
            return new List<ProceduralSlotGroup>();
        }
    }

    private static void WalkDescriptorList(
        XElement modelDescListEl,
        string? parentSlotId,
        string? parentOptionId,
        string parentNodePath,
        List<ProceduralSlotGroup> outGroups,
        List<ProceduralSlotOption> outOptions)
    {
        var listProp = modelDescListEl.Elements("Property")
            .FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "List", StringComparison.OrdinalIgnoreCase));
        if (listProp is null) return;

        foreach (var resListEl in listProp.Elements("Property"))
        {
            var typeId = GetPropValue(resListEl, "TypeId");
            if (string.IsNullOrWhiteSpace(typeId)) continue;

            var slotTitle = FormatSlotTitle(typeId);
            var uniqueSlotId = string.IsNullOrEmpty(parentOptionId) ? typeId : $"{parentOptionId}:{typeId}";
            var group = new ProceduralSlotGroup
            {
                SlotId = uniqueSlotId,
                DisplayName = string.IsNullOrEmpty(parentOptionId)
                    ? slotTitle
                    : $"{slotTitle} ({FormatSlotTitle(parentOptionId)})",
                PaintLayer = InferPaintLayer(slotTitle),
                ParentSlotId = parentSlotId,
                ParentOptionId = parentOptionId
            };

            var descsProp = resListEl.Elements("Property")
                .FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "Descriptors", StringComparison.OrdinalIgnoreCase));
            if (descsProp is not null)
            {
                foreach (var descData in descsProp.Elements("Property"))
                {
                    var id = GetPropValue(descData, "Id");
                    var name = GetPropValue(descData, "Name");
                    if (string.IsNullOrWhiteSpace(id)) continue;

                    var segName = string.IsNullOrWhiteSpace(name) ? id : name;
                    var nodePath = string.IsNullOrEmpty(parentNodePath) ? segName : $"{parentNodePath}/{segName}";

                    string refPath = string.Empty;
                    var refProp = descData.Elements("Property")
                        .FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "ReferencePaths", StringComparison.OrdinalIgnoreCase));
                    if (refProp is not null)
                    {
                        var firstRef = refProp.Elements("Property").FirstOrDefault();
                        if (firstRef is not null)
                            refPath = ((string?)firstRef.Attribute("value") ?? string.Empty).Trim();
                    }

                    var opt = new ProceduralSlotOption
                    {
                        Id = id,
                        DisplayName = id.Contains("_NONE", StringComparison.OrdinalIgnoreCase)
                            ? "None (Empty)"
                            : FormatSlotTitle(segName),
                        ReferencePath = refPath,
                        NodePath = nodePath,
                        IsLoaded = true
                    };
                    group.Options.Add(opt);
                    outOptions.Add(opt);

                    // Recurse into nested Children (e.g. _Cockpit_A -> _ANose_A..E, _Wings_A -> _Acc_A)
                    var childrenProp = descData.Elements("Property")
                        .FirstOrDefault(e => string.Equals((string?)e.Attribute("name"), "Children", StringComparison.OrdinalIgnoreCase));
                    if (childrenProp is not null)
                    {
                        foreach (var childModelDesc in childrenProp.Elements("Property"))
                            WalkDescriptorList(childModelDesc, uniqueSlotId, id, nodePath, outGroups, outOptions);
                    }
                }
            }

            if (group.Options.Count > 0)
                outGroups.Add(group);
        }
    }

    public List<(string TypeId, List<(string Id, string Name, string RefPath)> Items)> ParseDescriptorMxml(string mxml)
    {
        var list = new List<(string TypeId, List<(string Id, string Name, string RefPath)> Items)>();
        if (string.IsNullOrWhiteSpace(mxml)) return list;

        var typeMatches = RxTypeList.Matches(mxml);
        for (int i = 0; i < typeMatches.Count; i++)
        {
            var tm = typeMatches[i];
            var typeId = tm.Groups["type"].Value.Trim();
            if (string.IsNullOrWhiteSpace(typeId)) continue;

            int start = tm.Index + tm.Length;
            int end = i + 1 < typeMatches.Count ? typeMatches[i + 1].Index : mxml.Length;
            var block = mxml[start..end];

            var items = new List<(string Id, string Name, string RefPath)>();
            var idMatches = RxDescId.Matches(block);
            for (int j = 0; j < idMatches.Count; j++)
            {
                var im = idMatches[j];
                var id = im.Groups["id"].Value.Trim();
                int bStart = im.Index + im.Length;
                int bEnd = j + 1 < idMatches.Count ? idMatches[j + 1].Index : Math.Min(block.Length, bStart + 800);
                var subBlock = block[bStart..bEnd];

                var nmMatch = RxDescName.Match(subBlock);
                var name = nmMatch.Success ? nmMatch.Groups["name"].Value.Trim() : id;
                var refMatch = RxRefPath.Match(subBlock);
                var refPath = refMatch.Success ? refMatch.Groups["ref"].Value.Trim() : string.Empty;

                if (!string.IsNullOrWhiteSpace(id))
                    items.Add((id, string.IsNullOrWhiteSpace(name) ? id : name, refPath));
            }

            if (items.Count > 0)
                list.Add((typeId, items));
        }

        return list;
    }

    private static List<ProceduralSlotGroup> MapDescriptorToSubmeshes(
        List<(string TypeId, List<(string Id, string Name, string RefPath)> Items)> parsed,
        IReadOnlyList<MeshSubmeshData> submeshes)
    {
        var groups = new List<ProceduralSlotGroup>();
        var assignedIndices = new HashSet<int>();

        foreach (var (typeId, items) in parsed)
        {
            var slotName = FormatSlotTitle(typeId);
            var group = new ProceduralSlotGroup
            {
                SlotId = typeId,
                DisplayName = slotName,
                PaintLayer = InferPaintLayer(slotName)
            };

            foreach (var (id, name, refPath) in items)
            {
                var opt = new ProceduralSlotOption
                {
                    Id = id,
                    DisplayName = AssetCuratedOrganizerService.FormatPrettyObjectName(name.Trim('_')),
                    ReferencePath = refPath
                };

                var cleanId = id.Trim('_');
                var cleanName = name.Trim('_');
                for (int idx = 0; idx < submeshes.Count; idx++)
                {
                    var smName = submeshes[idx].Name;
                    if (smName.Contains(cleanId, StringComparison.OrdinalIgnoreCase) ||
                        (!string.IsNullOrWhiteSpace(cleanName) && smName.Contains(cleanName, StringComparison.OrdinalIgnoreCase)))
                    {
                        opt.SubmeshIndices.Add(idx);
                        assignedIndices.Add(idx);
                    }
                }

                if (opt.SubmeshIndices.Count > 0)
                    group.Options.Add(opt);
            }

            if (group.Options.Count > 0)
                groups.Add(group);
        }

        // Any unassigned submeshes go into a Base / Core slot so nothing disappears
        var unassigned = Enumerable.Range(0, submeshes.Count).Where(i => !assignedIndices.Contains(i)).ToList();
        if (unassigned.Count > 0)
        {
            var coreGroup = new ProceduralSlotGroup
            {
                SlotId = "_CORE_",
                DisplayName = "Core / Shared Structure",
                PaintLayer = "Primary",
                IsLocked = true
            };
            var coreOpt = new ProceduralSlotOption { Id = "_CORE_ALL", DisplayName = "Base Hull & Frame" };
            coreOpt.SubmeshIndices.AddRange(unassigned);
            coreGroup.Options.Add(coreOpt);
            groups.Insert(0, coreGroup);
        }

        return groups;
    }

    private static List<ProceduralSlotGroup> BuildSlotsFromSubmeshes(IReadOnlyList<MeshSubmeshData> submeshes)
    {
        var bySlot = new Dictionary<string, ProceduralSlotGroup>(StringComparer.OrdinalIgnoreCase);

        for (int idx = 0; idx < submeshes.Count; idx++)
        {
            var sm = submeshes[idx];
            var rawName = sm.Name ?? string.Empty;

            // Skip lower LOD levels (LOD1, LOD2, LOD3) so only highest-detail LOD0 renders
            if (rawName.Contains("LOD1", StringComparison.OrdinalIgnoreCase) ||
                rawName.Contains("LOD2", StringComparison.OrdinalIgnoreCase) ||
                rawName.Contains("LOD3", StringComparison.OrdinalIgnoreCase))
                continue;

            // Find the most specific procedural node segment (e.g. "_Cockpit_A/_ANose_B/BodyLOD0" -> "_ANose_B")
            var segments = rawName.Split('/', StringSplitOptions.RemoveEmptyEntries);
            string? variantSeg = null;
            for (int s = segments.Length - 1; s >= 0; s--)
            {
                var seg = segments[s];
                if (seg.StartsWith('_') &&
                    !seg.StartsWith("_Number", StringComparison.OrdinalIgnoreCase) &&
                    !seg.StartsWith("_logo", StringComparison.OrdinalIgnoreCase) &&
                    !seg.StartsWith("_Decal", StringComparison.OrdinalIgnoreCase))
                {
                    variantSeg = seg;
                    break;
                }
            }

            var (slotKey, slotTitle, paintLayer) = InferSlotFromSubmeshName(variantSeg ?? rawName);

            if (!bySlot.TryGetValue(slotKey, out var group))
            {
                group = new ProceduralSlotGroup
                {
                    SlotId = slotKey,
                    DisplayName = slotTitle,
                    PaintLayer = paintLayer
                };
                bySlot[slotKey] = group;
            }

            var optionId = variantSeg ?? (segments.Length > 0 ? segments[0] : rawName);
            var pretty = AssetCuratedOrganizerService.FormatPrettyObjectName(optionId.Trim('_'));
            var existing = group.Options.FirstOrDefault(o => string.Equals(o.Id, optionId, StringComparison.OrdinalIgnoreCase));
            if (existing is null)
            {
                existing = new ProceduralSlotOption { Id = optionId, DisplayName = pretty, IsLoaded = true };
                group.Options.Add(existing);
            }
            existing.SubmeshIndices.Add(idx);
        }

        return bySlot.Values
            .OrderBy(g => g.SlotId == "_CORE_" ? 0 : g.SlotId == "_COCKPIT_" ? 1 : 2)
            .ThenBy(g => g.DisplayName, StringComparer.OrdinalIgnoreCase)
            .ToList();
    }

    private static (string SlotId, string Title, string PaintLayer) InferSlotFromSubmeshName(string name)
    {
        var n = name.ToLowerInvariant();
        if (n.Contains("nose") || n.Contains("fuselage") || n.Contains("hull")) return ("_NOSE_", "Nose & Hull", "Primary");
        if (n.Contains("cockpit") || n.Contains("canopy") || n.Contains("seat")) return ("_COCKPIT_", "Cockpit & Canopy", "Secondary");
        if (n.Contains("subwing")) return ("_SUBWINGS_", "Sub-Wings", "Accent");
        if (n.Contains("wing") || n.Contains("sail") || n.Contains("fin")) return ("_WINGS_", "Wings & Sails", "Primary");
        if (n.Contains("engine") || n.Contains("thruster") || n.Contains("turbine") || n.Contains("exhaust")) return ("_ENGINE_", "Engines & Thrusters", "Accent");
        if (n.Contains("top") || n.Contains("dorsal")) return ("_TOP_", "Top / Dorsal", "Accent");
        if (n.Contains("weapon") || n.Contains("gun") || n.Contains("barrel") || n.Contains("cannon")) return ("_WEAPON_", "Weapons & Barrels", "Accent");
        if (n.Contains("head") || n.Contains("visor") || n.Contains("core")) return ("_HEAD_", "Head & Core", "Emission");
        if (n.Contains("stock") || n.Contains("grip") || n.Contains("pole") || n.Contains("shaft")) return ("_STOCK_", "Stock, Grip & Pole", "Secondary");
        if (n.Contains("glow") || n.Contains("light") || n.Contains("emiss")) return ("_EMISSIVE_", "Glow & Lights", "Emission");
        return ("_CORE_", "Core & Details", "Primary");
    }

    private static string FormatSlotTitle(string typeId)
    {
        var clean = typeId.Trim('_');
        return string.IsNullOrWhiteSpace(clean) ? "Part Slot" : AssetCuratedOrganizerService.FormatPrettyObjectName(clean);
    }

    private static string InferPaintLayer(string slotTitle)
    {
        var t = slotTitle.ToLowerInvariant();
        if (t.Contains("cockpit") || t.Contains("stock") || t.Contains("grip")) return "Secondary";
        if (t.Contains("engine") || t.Contains("subwing") || t.Contains("weapon") || t.Contains("barrel") || t.Contains("trim")) return "Accent";
        if (t.Contains("glow") || t.Contains("light") || t.Contains("core") || t.Contains("emiss")) return "Emission";
        return "Primary";
    }

    public static string BlueprintsDir => Path.Combine(AppContext.BaseDirectory, "Blueprints");

    public IReadOnlyList<ForgeBlueprint> LoadBlueprints()
    {
        var list = new List<ForgeBlueprint>();
        try
        {
            if (!Directory.Exists(BlueprintsDir)) return list;
            foreach (var file in Directory.EnumerateFiles(BlueprintsDir, "*.json").OrderByDescending(File.GetLastWriteTimeUtc))
            {
                var bp = JsonSerializer.Deserialize<ForgeBlueprint>(File.ReadAllText(file));
                if (bp is not null) list.Add(bp);
            }
        }
        catch { /* ignore malformed blueprint */ }
        return list;
    }

    public string SaveBlueprint(ForgeBlueprint bp)
    {
        Directory.CreateDirectory(BlueprintsDir);
        var safe = string.IsNullOrWhiteSpace(bp.Name) ? "blueprint" : bp.Name;
        foreach (var c in Path.GetInvalidFileNameChars()) safe = safe.Replace(c, '_');
        var path = Path.Combine(BlueprintsDir, $"{safe}.json");
        File.WriteAllText(path, JsonSerializer.Serialize(bp, new JsonSerializerOptions { WriteIndented = true }));
        return path;
    }

    public string GenerateForgeModLuauScript(
        string targetVPath,
        string seedHex,
        IReadOnlyList<ProceduralSlotGroup> slots,
        string primaryHex,
        string secondaryHex,
        string accentHex,
        string emissionHex,
        PaintFinishMode finish,
        double wholeScale,
        double wholeRotY)
    {
        var sb = new System.Text.StringBuilder();
        sb.AppendLine("-- Orion Forge • Procedural Ship / Multi-Tool / Entity Mod");
        sb.AppendLine($"-- Target: {targetVPath}");
        sb.AppendLine($"-- Seed: {seedHex} | Finish: {finish}");
        sb.AppendLine($"local target = \"{targetVPath.Replace("\\", "/")}\"");
        sb.AppendLine("local forge = orion.forge.open(target)");
        sb.AppendLine();
        if (Math.Abs(wholeScale - 1.0) > 0.001 || Math.Abs(wholeRotY) > 0.05)
            sb.AppendLine($"forge:set_root_transform({{ scale = {wholeScale:0.###}, rot_y = {wholeRotY:0.#} }})");

        if (!string.IsNullOrWhiteSpace(primaryHex) || !string.IsNullOrWhiteSpace(secondaryHex) ||
            !string.IsNullOrWhiteSpace(accentHex) || !string.IsNullOrWhiteSpace(emissionHex))
        {
            sb.AppendLine($"forge:set_paint({{ primary = \"{primaryHex}\", secondary = \"{secondaryHex}\", accent = \"{accentHex}\", emission = \"{emissionHex}\", finish = \"{finish}\" }})");
        }

        sb.AppendLine();
        sb.AppendLine("-- Procedural Slot Assembly");
        foreach (var slot in slots)
        {
            if (slot.SelectedOption is not { } opt) continue;
            sb.AppendLine($"forge:select_slot(\"{slot.SlotId}\", \"{opt.Id}\") -- {opt.DisplayName}");
            if (Math.Abs(slot.Scale - 1.0) > 0.001 || Math.Abs(slot.OffsetX) > 0.001 || Math.Abs(slot.OffsetY) > 0.001 || Math.Abs(slot.OffsetZ) > 0.001)
                sb.AppendLine($"forge:set_slot_transform(\"{opt.Id}\", {{ offset = {{ {slot.OffsetX:0.###}, {slot.OffsetY:0.###}, {slot.OffsetZ:0.###} }}, scale = {slot.Scale:0.###} }})");
        }

        sb.AppendLine();
        sb.AppendLine("forge:export_mod()");
        return sb.ToString();
    }
}
