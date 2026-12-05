using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public sealed class ReplaceRecipeServiceTests
{
    [Fact]
    public void GetDefaultHardpointsForTarget_DetectsShipAndWeaponSockets()
    {
        var shipHps = ReplaceRecipeService.GetDefaultHardpointsForTarget("models/common/spacecraft/fighters/fighter_a.scene.mbin");
        Assert.Contains(shipHps, h => h.Kind == HardpointKind.Thruster);
        Assert.Contains(shipHps, h => h.Kind == HardpointKind.LaserMuzzle);
        Assert.Contains(shipHps, h => h.Kind == HardpointKind.CockpitOrGrip);

        var weaponHps = ReplaceRecipeService.GetDefaultHardpointsForTarget("models/common/weapons/multitool/multitool.scene.mbin");
        Assert.Contains(weaponHps, h => h.Kind == HardpointKind.LaserMuzzle);
        Assert.Contains(weaponHps, h => h.Kind == HardpointKind.CockpitOrGrip);
    }

    [Fact]
    public void CreateMirroredHardpoint_FlipsXAndRenamesLeftToRight()
    {
        var left = new ReplaceHardpoint
        {
            Name = "Thruster Left",
            Kind = HardpointKind.Thruster,
            NodeName = "Thruster_L",
            X = -1.5,
            Y = 0.25,
            Z = -2.4,
            RotY = 180
        };

        var right = ReplaceRecipeService.CreateMirroredHardpoint(left);
        Assert.Equal("Thruster Right", right.Name);
        Assert.Equal("Thruster_R", right.NodeName);
        Assert.Equal(1.5, right.X);
        Assert.Equal(0.25, right.Y);
        Assert.Equal(-2.4, right.Z);
    }

    [Fact]
    public void SaveToggleAndRevertRecipe_ManagesGeneratedFilesAndState()
    {
        var tempRoot = Path.Combine(Path.GetTempPath(), "OrionReplaceRecipeTest_" + Guid.NewGuid().ToString("N")[..8]);
        try
        {
            Directory.CreateDirectory(tempRoot);
            var svc = new ReplaceRecipeService();
            var recipe = new ReplaceRecipe
            {
                TargetVPath = "models/common/spacecraft/fighters/fighter_a.scene.mbin",
                DisplayName = "Custom X-Wing",
                CategoryTag = "SHIP",
                Hardpoints = ReplaceRecipeService.GetDefaultHardpointsForTarget("models/common/spacecraft/fighters/fighter_a.scene.mbin")
            };

            var exmlRel = ReplaceRecipeService.WriteHardpointsScenePatchExml(tempRoot, recipe);
            recipe.GeneratedFiles.Add(exmlRel);
            svc.SaveRecipe(tempRoot, recipe);

            var fullExml = Path.Combine(tempRoot, exmlRel);
            Assert.True(File.Exists(fullExml));

            Assert.True(svc.ToggleRecipeEnabled(tempRoot, recipe.Id));
            Assert.False(File.Exists(fullExml));
            Assert.True(File.Exists(fullExml + ".disabled"));

            Assert.True(svc.ToggleRecipeEnabled(tempRoot, recipe.Id));
            Assert.True(File.Exists(fullExml));

            Assert.True(svc.RevertRecipe(tempRoot, recipe.Id));
            Assert.False(File.Exists(fullExml));
            Assert.Empty(svc.LoadRecipes(tempRoot));
        }
        finally
        {
            if (Directory.Exists(tempRoot))
                Directory.Delete(tempRoot, recursive: true);
        }
    }
}
