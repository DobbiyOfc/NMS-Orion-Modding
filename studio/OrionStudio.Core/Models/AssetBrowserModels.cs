using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;

namespace OrionStudio.Core.Models;

public enum AssetBrowserViewMode
{
    List,
    Grid
}

public enum AssetBrowserGroupingMode
{
    Objects,
    Files
}

public enum AssetBrowserSortMode
{
    NameAsc,
    NameDesc,
    Type,
    Status,
    FileCount
}

public enum AssetBrowserFilterType
{
    All,
    Textures,
    Models3D,
    Audio,
    Gui,
    Data,
    ReplacedOnly
}

public enum AssetBrowserScopeKind
{
    Header,
    ProjectRoot,
    ProjectFolder,
    ReplacedAssets,
    NmsPcBanksRoot,
    NmsPcBanksFolder,
    NmsAudios,
    Nms3DObjects,
    NmsEntities,
    NmsGuis,
    ObjectDrillDown
}

public enum FastPreviewKind
{
    Generic,
    Dds,
    Model3D,
    Object3D,
    Audio,
    Gui,
    Data
}

public sealed partial class AssetBrowserNavNode : ObservableObject
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public string IconGlyph { get; init; } = "📁";
    public string AccentHex { get; init; } = "#94A3B8";
    public AssetBrowserScopeKind ScopeKind { get; init; }
    public string ScopePath { get; init; } = string.Empty;
    public bool IsHeader { get; init; }

    [ObservableProperty]
    private string _badgeText = string.Empty;

    [ObservableProperty]
    private bool _isExpanded;

    [ObservableProperty]
    private bool _isSelected;

    public ObservableCollection<AssetBrowserNavNode> Children { get; } = new();
}

public sealed partial class AssetBrowserItem : ObservableObject
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public string SubPath { get; init; } = string.Empty;
    public string GroupFolder { get; init; } = "General";
    public string ContextLabel { get; init; } = string.Empty;
    public string TypeLabel { get; init; } = string.Empty;
    public string StatusLabel { get; init; } = string.Empty;
    public string Extension { get; init; } = string.Empty;
    public bool IsObjectGroup { get; init; }
    public bool IsExpandedChild { get; init; }
    public string? ParentObjectId { get; init; }
    public bool IsReplaced { get; init; }
    public bool IsLocalProjectFile { get; init; }
    public string? ReplaceRecipeId { get; init; }
    public bool IsRecipeEnabled { get; init; } = true;
    public string? LocalFilePath { get; init; }
    public PakFileEntry? PrimaryPakEntry { get; init; }
    public IReadOnlyList<PakFileEntry> ConnectedFiles { get; init; } = Array.Empty<PakFileEntry>();
    public string PreviewKey { get; init; } = string.Empty;
    public FastPreviewKind PreviewKind { get; init; } = FastPreviewKind.Generic;

    [ObservableProperty]
    private bool _isChecked;

    [ObservableProperty]
    private bool _isObjectExpanded;

    public ObservableCollection<AssetBrowserItem> ExpandedChildItems { get; } = new();

    public int FileCount => IsObjectGroup ? ConnectedFiles.Count : 1;
    public string FileCountBadge => IsObjectGroup ? $"{ConnectedFiles.Count} files" : Extension.ToUpperInvariant().TrimStart('.');
}
