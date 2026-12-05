using System.Text;
using System.Text.Json;
using OrionStudio.Core.Models;

namespace OrionStudio.Core.Services;

public sealed class ReplaceRecipeService
{
    private const string RecipesFileName = ".orion_replaces.json";
    private static readonly JsonSerializerOptions JsonOpts = new() { WriteIndented = true };

    public List<ReplaceRecipe> LoadRecipes(string? projectRoot)
    {
        if (string.IsNullOrWhiteSpace(projectRoot)) return [];
        var path = Path.Combine(projectRoot, RecipesFileName);
        if (!File.Exists(path)) return [];
        try
        {
            var json = File.ReadAllText(path);
            return JsonSerializer.Deserialize<List<ReplaceRecipe>>(json, JsonOpts) ?? [];
        }
        catch
        {
            return [];
        }
    }

    public void SaveRecipe(string projectRoot, ReplaceRecipe recipe)
    {
        if (string.IsNullOrWhiteSpace(projectRoot)) return;
        Directory.CreateDirectory(projectRoot);
        var list = LoadRecipes(projectRoot);
        recipe.UpdatedUtc = DateTime.UtcNow;
        var idx = list.FindIndex(r =>
            r.Id.Equals(recipe.Id, StringComparison.OrdinalIgnoreCase) ||
            r.TargetVPath.Equals(recipe.TargetVPath, StringComparison.OrdinalIgnoreCase));
        if (idx >= 0)
            list[idx] = recipe;
        else
            list.Add(recipe);

        File.WriteAllText(Path.Combine(projectRoot, RecipesFileName), JsonSerializer.Serialize(list, JsonOpts));
    }

    public bool ToggleRecipeEnabled(string projectRoot, string recipeId)
    {
        var list = LoadRecipes(projectRoot);
        var recipe = list.FirstOrDefault(r => r.Id.Equals(recipeId, StringComparison.OrdinalIgnoreCase));
        if (recipe is null) return false;

        recipe.IsEnabled = !recipe.IsEnabled;
        foreach (var rel in recipe.GeneratedFiles)
        {
            var activePath = Path.Combine(projectRoot, rel);
            var disabledPath = activePath + ".disabled";
            try
            {
                if (!recipe.IsEnabled && File.Exists(activePath))
                {
                    if (File.Exists(disabledPath)) File.Delete(disabledPath);
                    File.Move(activePath, disabledPath);
                }
                else if (recipe.IsEnabled && File.Exists(disabledPath))
                {
                    if (File.Exists(activePath)) File.Delete(activePath);
                    File.Move(disabledPath, activePath);
                }
            }
            catch
            {
                // Keep toggling remaining files
            }
        }

        File.WriteAllText(Path.Combine(projectRoot, RecipesFileName), JsonSerializer.Serialize(list, JsonOpts));
        return true;
    }

    public bool RevertRecipe(string projectRoot, string recipeId)
    {
        var list = LoadRecipes(projectRoot);
        var recipe = list.FirstOrDefault(r => r.Id.Equals(recipeId, StringComparison.OrdinalIgnoreCase));
        if (recipe is null) return false;

        foreach (var rel in recipe.GeneratedFiles)
        {
            var activePath = Path.Combine(projectRoot, rel);
            var disabledPath = activePath + ".disabled";
            try
            {
                if (File.Exists(activePath)) File.Delete(activePath);
                if (File.Exists(disabledPath)) File.Delete(disabledPath);
            }
            catch
            {
                // Ignore locked files
            }
        }

        list.Remove(recipe);
        File.WriteAllText(Path.Combine(projectRoot, RecipesFileName), JsonSerializer.Serialize(list, JsonOpts));
        return true;
    }

    public static string InferCategoryTag(string targetVPath)
    {
        var p = (targetVPath ?? string.Empty).ToLowerInvariant();
        if (p.Contains("spacecraft") || p.Contains("fighter") || p.Contains("hauler") || p.Contains("shuttle") || p.Contains("royal") || p.Contains("bioship") || p.Contains("freighter"))
            return "SHIP";
        if (p.Contains("weapon") || p.Contains("multitool") || p.Contains("staff"))
            return "WEAPON";
        if (p.EndsWith(".dds") || p.StartsWith("textures/"))
            return "TEXTURE";
        if (p.EndsWith(".wem") || p.StartsWith("audio/"))
            return "AUDIO";
        if (p.StartsWith("ui/"))
            return "GUI";
        return "3D";
    }

    public static List<ReplaceHardpoint> GetDefaultHardpointsForTarget(string targetVPath)
    {
        var tag = InferCategoryTag(targetVPath);
        if (tag == "SHIP")
        {
            return
            [
                new ReplaceHardpoint { Name = "Thruster Left", Kind = HardpointKind.Thruster, NodeName = "Thruster_L", X = -1.35, Y = 0.25, Z = -2.6, RotY = 180 },
                new ReplaceHardpoint { Name = "Thruster Right", Kind = HardpointKind.Thruster, NodeName = "Thruster_R", X = 1.35, Y = 0.25, Z = -2.6, RotY = 180 },
                new ReplaceHardpoint { Name = "Laser Muzzle L", Kind = HardpointKind.LaserMuzzle, NodeName = "Weapons_L", X = -1.1, Y = 0.1, Z = 2.4 },
                new ReplaceHardpoint { Name = "Laser Muzzle R", Kind = HardpointKind.LaserMuzzle, NodeName = "Weapons_R", X = 1.1, Y = 0.1, Z = 2.4 },
                new ReplaceHardpoint { Name = "Pilot Seat", Kind = HardpointKind.CockpitOrGrip, NodeName = "CockpitPos", X = 0, Y = 0.65, Z = 0.45 }
            ];
        }

        if (tag == "WEAPON")
        {
            return
            [
                new ReplaceHardpoint { Name = "Laser Muzzle", Kind = HardpointKind.LaserMuzzle, NodeName = "MuzzlePoint", X = 0, Y = 0.12, Z = 0.85 },
                new ReplaceHardpoint { Name = "Hand Grip", Kind = HardpointKind.CockpitOrGrip, NodeName = "RightHandIK", X = 0, Y = -0.1, Z = -0.15 }
            ];
        }

        return
        [
            new ReplaceHardpoint { Name = "Root Anchor", Kind = HardpointKind.CockpitOrGrip, NodeName = "RootLocator", X = 0, Y = 0, Z = 0 }
        ];
    }

    public static ReplaceHardpoint CreateMirroredHardpoint(ReplaceHardpoint source)
    {
        var mirroredName = source.Name.Contains("Left", StringComparison.OrdinalIgnoreCase)
            ? source.Name.Replace("Left", "Right", StringComparison.OrdinalIgnoreCase)
            : source.Name.Contains("Right", StringComparison.OrdinalIgnoreCase)
                ? source.Name.Replace("Right", "Left", StringComparison.OrdinalIgnoreCase)
                : source.Name.EndsWith(" L", StringComparison.OrdinalIgnoreCase)
                    ? source.Name[..^2] + " R"
                    : source.Name.EndsWith(" R", StringComparison.OrdinalIgnoreCase)
                        ? source.Name[..^2] + " L"
                        : source.Name + " (Mirror)";

        var mirroredNode = source.NodeName.EndsWith("_L", StringComparison.OrdinalIgnoreCase)
            ? source.NodeName[..^2] + "_R"
            : source.NodeName.EndsWith("_R", StringComparison.OrdinalIgnoreCase)
                ? source.NodeName[..^2] + "_L"
                : source.NodeName + "_Mirror";

        return new ReplaceHardpoint
        {
            Name = mirroredName,
            Kind = source.Kind,
            NodeName = mirroredNode,
            X = Math.Round(-source.X, 3),
            Y = Math.Round(source.Y, 3),
            Z = Math.Round(source.Z, 3),
            RotX = source.RotX,
            RotY = -source.RotY,
            RotZ = -source.RotZ,
            Scale = source.Scale
        };
    }

    public static string WriteHardpointsScenePatchExml(string projectRoot, ReplaceRecipe recipe)
    {
        var normTarget = NmsAssetReplacerService.NormalizeVPath(recipe.TargetVPath);
        var stem = Path.GetFileNameWithoutExtension(normTarget);
        if (stem.EndsWith(".scene", StringComparison.OrdinalIgnoreCase))
            stem = stem[..^".scene".Length];

        var relDir = Path.GetDirectoryName(normTarget)?.Replace('\\', '/') ?? "MODELS/CUSTOM";
        var relPath = Path.Combine("assets", relDir, $"{stem}.hardpoints.exml").Replace('\\', '/');
        var fullPath = Path.Combine(projectRoot, relPath);
        Directory.CreateDirectory(Path.GetDirectoryName(fullPath)!);

        var sb = new StringBuilder();
        sb.AppendLine("<?xml version=\"1.0\" encoding=\"utf-8\"?>");
        sb.AppendLine("<!-- Auto-generated by Orion Studio 3D Hardpoints Studio -->");
        sb.AppendLine("<Data template=\"TkSceneNodeData\">");
        sb.AppendLine($"  <Property name=\"Name\" value=\"{System.Security.SecurityElement.Escape(stem.ToUpperInvariant())}\" />");
        sb.AppendLine("  <Property name=\"Children\">");
        foreach (var hp in recipe.Hardpoints)
        {
            sb.AppendLine("    <Property value=\"TkSceneNodeData.xml\">");
            sb.AppendLine($"      <Property name=\"Name\" value=\"{System.Security.SecurityElement.Escape(hp.NodeName)}\" />");
            sb.AppendLine("      <Property name=\"Type\" value=\"LOCATOR\" />");
            sb.AppendLine("      <Property name=\"Transform\" value=\"TkTransformData.xml\">");
            sb.AppendLine($"        <Property name=\"TransX\" value=\"{hp.X:0.###}\" />");
            sb.AppendLine($"        <Property name=\"TransY\" value=\"{hp.Y:0.###}\" />");
            sb.AppendLine($"        <Property name=\"TransZ\" value=\"{hp.Z:0.###}\" />");
            sb.AppendLine($"        <Property name=\"RotX\" value=\"{hp.RotX:0.###}\" />");
            sb.AppendLine($"        <Property name=\"RotY\" value=\"{hp.RotY:0.###}\" />");
            sb.AppendLine($"        <Property name=\"RotZ\" value=\"{hp.RotZ:0.###}\" />");
            sb.AppendLine($"        <Property name=\"ScaleX\" value=\"{hp.Scale:0.###}\" />");
            sb.AppendLine($"        <Property name=\"ScaleY\" value=\"{hp.Scale:0.###}\" />");
            sb.AppendLine($"        <Property name=\"ScaleZ\" value=\"{hp.Scale:0.###}\" />");
            sb.AppendLine("      </Property>");
            sb.AppendLine("    </Property>");
        }
        sb.AppendLine("  </Property>");
        sb.AppendLine("</Data>");

        File.WriteAllText(fullPath, sb.ToString());
        return relPath;
    }
}
