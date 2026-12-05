using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public sealed class AssetCuratedOrganizerTests
{
    [Fact]
    public void BuildSidebarTree_IncludesWorkspaceAndCuratedNmsSections()
    {
        var svc = new AssetCuratedOrganizerService();
        var nodes = svc.BuildSidebarTree(null, Array.Empty<PakFileEntry>(), Array.Empty<PakFolderNode>(), out var replacedCount);

        Assert.Equal(0, replacedCount);
        Assert.Contains(nodes, n => n.Name == "WORKSPACE" && n.IsHeader);
        Assert.Contains(nodes, n => n.Name == "Mod Assets");
        Assert.Contains(nodes, n => n.Name == "Replaced Only");
        Assert.Contains(nodes, n => n.Name == "NO MAN'S SKY" && n.IsHeader);
        Assert.Contains(nodes, n => n.Name == "PCBANKS");
        Assert.Contains(nodes, n => n.Name == "Audios" && n.Children.Count > 0);
        Assert.Contains(nodes, n => n.Name == "3D Objects" && n.Children.Any(c => c.Name == "Ships"));
        Assert.Contains(nodes, n => n.Name == "GUIs" && n.Children.Count > 0);
    }

    [Fact]
    public void BuildItems_ObjectsModeGroupsRelatedShipFilesAndSupportsDrillDown()
    {
        var svc = new AssetCuratedOrganizerService();
        var entries = new List<PakFileEntry>
        {
            new() { Name = "WINGS_A.SCENE.MBIN", ArchivePath = "models/common/spacecraft/fighters/wings/wings_a/wings_a.scene.mbin", Category = "3D", Kind = "scene" },
            new() { Name = "WINGS_A.GEOMETRY.MBIN.PC", ArchivePath = "models/common/spacecraft/fighters/wings/wings_a/wings_a.geometry.mbin.pc", Category = "3D", Kind = "geometry" },
            new() { Name = "WINGS_A_DIFF.DDS", ArchivePath = "models/common/spacecraft/fighters/wings/wings_a/wings_a_diff.dds", Category = "DDS", Kind = "dds" },
            new() { Name = "WINGS_A_NORM.DDS", ArchivePath = "models/common/spacecraft/fighters/wings/wings_a/wings_a_norm.dds", Category = "DDS", Kind = "dds" },
        };

        var grouped = svc.BuildItems(
            AssetBrowserScopeKind.Nms3DObjects,
            "ships/fighters",
            null,
            entries,
            AssetBrowserGroupingMode.Objects,
            string.Empty,
            AssetBrowserFilterType.All,
            AssetBrowserSortMode.NameAsc);

        Assert.Single(grouped);
        Assert.True(grouped[0].IsObjectGroup);
        Assert.Equal(4, grouped[0].ConnectedFiles.Count);

        var drilled = svc.BuildItems(
            AssetBrowserScopeKind.ObjectDrillDown,
            grouped[0].SubPath,
            null,
            entries,
            AssetBrowserGroupingMode.Objects,
            string.Empty,
            AssetBrowserFilterType.All,
            AssetBrowserSortMode.NameAsc,
            grouped[0]);

        Assert.Equal(4, drilled.Count);
        Assert.All(drilled, d => Assert.False(d.IsObjectGroup));
    }

    [Fact]
    public void BuildSidebarTree_IncludesEntitiesAndShipClasses()
    {
        var svc = new AssetCuratedOrganizerService();
        var nodes = svc.BuildSidebarTree(null, Array.Empty<PakFileEntry>(), Array.Empty<PakFolderNode>(), out _);

        Assert.Contains(nodes, n => n.Name == "Entities" && n.ScopeKind == AssetBrowserScopeKind.NmsEntities && n.Children.Count >= 4);
        var obj3d = nodes.First(n => n.Name == "3D Objects");
        var ships = obj3d.Children.First(c => c.Name == "Ships");
        Assert.Contains(ships.Children, c => c.Name == "Solar Class");
        Assert.Contains(ships.Children, c => c.Name == "Living Ship Class");
    }

    [Fact]
    public void BuildItems_MainModelsOnly_FiltersOutLooseSubParts()
    {
        var svc = new AssetCuratedOrganizerService();
        var entries = new List<PakFileEntry>
        {
            new() { Name = "FIGHTER_PROC.SCENE.MBIN", ArchivePath = "models/common/spacecraft/fighters/fighter_proc.scene.mbin", Category = "3D", Kind = "scene" },
            new() { Name = "SUBWINGSA.SCENE.MBIN", ArchivePath = "models/common/spacecraft/fighters/accessories/subwingsa.scene.mbin", Category = "3D", Kind = "scene" }
        };

        var mainOnly = svc.BuildItems(
            AssetBrowserScopeKind.Nms3DObjects,
            "ships/fighters",
            null,
            entries,
            AssetBrowserGroupingMode.Objects,
            string.Empty,
            AssetBrowserFilterType.All,
            AssetBrowserSortMode.NameAsc,
            mainModelsOnly: true);

        Assert.Single(mainOnly);
        Assert.Contains("fighter_proc", mainOnly[0].SubPath, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public void AssetPreviewViewModel_ParsesEntityComponentsFromMxml()
    {
        var vm = new OrionStudio.Core.ViewModels.AssetPreviewViewModel();
        vm.MxmlText = """
            <Data template="TkAttachmentData">
              <Property name="Components">
                <Property name="Components" value="GcPhysicsComponentData" _index="0">
                  <Property name="Mass" value="10" />
                  <Property name="Gravity" value="20" />
                </Property>
                <Property name="Components" value="GcInteractionComponentData" _index="1">
                  <Property name="InteractionType" value="Ship" />
                </Property>
              </Property>
            </Data>
            """;

        Assert.True(vm.HasEntityComponents);
        Assert.Equal(2, vm.EntityComponents.Count);
        Assert.Equal("Physics", vm.EntityComponents[0].CategoryBadge);
        Assert.Equal("Interaction", vm.EntityComponents[1].CategoryBadge);
    }

    [Fact]
    public void ProceduralDescriptorService_ParsesDescriptorAndGeneratesForgeModScript()
    {
        var svc = new ProceduralDescriptorService();
        var submeshes = new List<OrionStudio.Core.ViewModels.MeshSubmeshData>
        {
            new("_WINGS_A", new float[9], new[] { 0, 1, 2 }, Array.Empty<float>(), string.Empty, new[] { 1f, 1f, 1f, 1f }),
            new("_WINGS_B", new float[9], new[] { 0, 1, 2 }, Array.Empty<float>(), string.Empty, new[] { 1f, 1f, 1f, 1f }),
            new("_COCKPIT_A", new float[9], new[] { 0, 1, 2 }, Array.Empty<float>(), string.Empty, new[] { 1f, 1f, 1f, 1f })
        };

        const string descMxml = """
            <Data template="TkResourceDescriptorList">
              <Property name="List">
                <Property value="TkResourceDescriptorList">
                  <Property name="TypeId" value="_WINGS_" />
                  <Property name="Descriptors">
                    <Property value="TkResourceDescriptorData">
                      <Property name="Id" value="_WINGS_A" />
                      <Property name="Name" value="_Wings_A" />
                    </Property>
                    <Property value="TkResourceDescriptorData">
                      <Property name="Id" value="_WINGS_B" />
                      <Property name="Name" value="_Wings_B" />
                    </Property>
                  </Property>
                </Property>
                <Property value="TkResourceDescriptorList">
                  <Property name="TypeId" value="_COCKPIT_" />
                  <Property name="Descriptors">
                    <Property value="TkResourceDescriptorData">
                      <Property name="Id" value="_COCKPIT_A" />
                      <Property name="Name" value="_Cockpit_A" />
                    </Property>
                  </Property>
                </Property>
              </Property>
            </Data>
            """;

        var slots = svc.BuildSlots(submeshes, descMxml);
        Assert.True(slots.Count >= 2);
        var wings = slots.First(s => s.SlotId == "_WINGS_");
        Assert.Equal(2, wings.Options.Count);
        wings.NextOption();
        Assert.Equal("_WINGS_B", wings.SelectedOption!.Id);

        var script = svc.GenerateForgeModLuauScript(
            "models/common/spacecraft/fighters/fighter_proc.scene.mbin",
            "0x12345678",
            slots,
            "#F8FAFC", "#0F172A", "#EF4444", "#22D3EE",
            PaintFinishMode.Metallic,
            1.15, 45);

        Assert.Contains("orion.forge.open", script);
        Assert.Contains("forge:set_paint", script);
        Assert.Contains("forge:select_slot(\"_WINGS_\", \"_WINGS_B\")", script);
    }
}
