using System.Collections.ObjectModel;

namespace OrionStudio.Core.Models;

public enum AssetDomainKind
{
    Folder,
    Luau,
    HudLuau,
    Ngui,
    Mbin,
    Delta,
    Model3D,
    ModelConvert,
    Anim,
    Dds,
    Audio,
    Shader
}

public sealed class ProjectTreeNode
{
    public string Name { get; set; } = string.Empty;
    public string FullPath { get; set; } = string.Empty;
    public string RelativePath { get; set; } = string.Empty;
    public string Bucket { get; set; } = "source";
    public bool IsFolder { get; set; }
    public bool IsExpanded { get; set; } = true;
    public AssetDomainKind Kind { get; set; } = AssetDomainKind.Folder;
    public string IconKey { get; set; } = "folder-yellow";
    public string KindLabel { get; set; } = string.Empty;
    public string AccentHex { get; set; } = "#CCCCCC";
    public string InfoSummary { get; set; } = string.Empty;
    public string EngineClass { get; set; } = "Folder";
    public string NmsVPath { get; set; } = string.Empty;
    public string LuauSymbol { get; set; } = string.Empty;
    public string ParentScenePath { get; set; } = string.Empty;
    public ObservableCollection<ProjectTreeNode> Children { get; } = [];

    public string IconUri => $"pack://application:,,,/OrionStudio;component/Assets/Icons/{IconKey}.png";
}

public sealed class FileMetadataInfo
{
    public string FileName { get; set; } = string.Empty;
    public string FullPath { get; set; } = string.Empty;
    public string RelativePath { get; set; } = string.Empty;
    public string FolderName { get; set; } = string.Empty;
    public string KindLabel { get; set; } = string.Empty;
    public string BuildTarget { get; set; } = string.Empty;
    public string RuntimeInfo { get; set; } = string.Empty;
    public string SizeFormatted { get; set; } = string.Empty;
    public string IconKey { get; set; } = "file-luau";
    public string EngineClass { get; set; } = "None";
    public string NmsVPath { get; set; } = string.Empty;
    public string LuauSymbol { get; set; } = string.Empty;
    public string ParentScenePath { get; set; } = string.Empty;
    public bool IsModelOrAnim { get; set; }
    public bool HasPreview { get; set; }
    public bool HasLuauBinding { get; set; }
    public string IconUri => $"pack://application:,,,/OrionStudio;component/Assets/Icons/{IconKey}.png";
}

public sealed class PakFolderNode : System.ComponentModel.INotifyPropertyChanged
{
    private bool _isExpanded = true;
    public event System.ComponentModel.PropertyChangedEventHandler? PropertyChanged;

    public string Id { get; set; } = string.Empty;
    public string Name { get; set; } = string.Empty;
    public string Prefix { get; set; } = string.Empty;
    public string IconKey { get; set; } = "folder-yellow";
    public int FileCount { get; set; }
    public bool IsExpanded
    {
        get => _isExpanded;
        set
        {
            if (_isExpanded == value) return;
            _isExpanded = value;
            PropertyChanged?.Invoke(this, new System.ComponentModel.PropertyChangedEventArgs(nameof(IsExpanded)));
        }
    }
    public ObservableCollection<PakFolderNode> Children { get; } = [];
    public string IconUri => $"pack://application:,,,/OrionStudio;component/Assets/Icons/{IconKey}.png";

    public void SetExpandedRecursive(bool expanded)
    {
        IsExpanded = expanded;
        foreach (var c in Children) c.SetExpandedRecursive(expanded);
    }
}

public sealed class ModWorkspaceNode : System.ComponentModel.INotifyPropertyChanged
{
    private bool _isExpanded = true;
    public event System.ComponentModel.PropertyChangedEventHandler? PropertyChanged;

    public string Name { get; set; } = string.Empty;
    public bool IsFolder { get; set; }
    public bool IsExpanded
    {
        get => _isExpanded;
        set
        {
            if (_isExpanded == value) return;
            _isExpanded = value;
            PropertyChanged?.Invoke(this, new System.ComponentModel.PropertyChangedEventArgs(nameof(IsExpanded)));
        }
    }
    public ModWorkspaceAssetItem? Item { get; set; }
    public string IconKey { get; set; } = "folder-yellow";
    public string CountText { get; set; } = string.Empty;
    public string StatusBrushHex { get; set; } = "#6B7280";
    public string VPath => Item?.VPath ?? string.Empty;
    public ObservableCollection<ModWorkspaceNode> Children { get; } = [];
    public string IconUri => $"pack://application:,,,/OrionStudio;component/Assets/Icons/{IconKey}.png";
}

public sealed class PakFileEntry
{
    public string Name { get; set; } = string.Empty;
    public string ArchivePath { get; set; } = string.Empty;
    public string FolderPath { get; set; } = string.Empty;
    public string PakArchiveName { get; set; } = "NMSARC.pak";
    public string Kind { get; set; } = "mbin";
    public string Category { get; set; } = "MBIN";
    public string IconKey { get; set; } = "file-mbin";
    public string SizeFormatted { get; set; } = "—";
    public bool IsChecked { get; set; }
    public string AudioAlias { get; set; } = string.Empty;
    public string DisplayLabel => string.IsNullOrWhiteSpace(AudioAlias) ? Name : $"{Name}  —  {AudioAlias}";
    public string IconUri => $"pack://application:,,,/OrionStudio;component/Assets/Icons/{IconKey}.png";
}

public sealed class ModWorkspaceAssetItem
{
    public string Name { get; set; } = string.Empty;
    public string VPath { get; set; } = string.Empty;
    public string AssetType { get; set; } = "asset";
    public string Status { get; set; } = "extracted";
    public string PakSource { get; set; } = string.Empty;
    public string SourceRel { get; set; } = string.Empty;
    public string WorkspaceRel { get; set; } = string.Empty;
    public string WorkspaceFullPath { get; set; } = string.Empty;
    public string CompiledRel { get; set; } = string.Empty;
    public string LastError { get; set; } = string.Empty;
    public bool Modified { get; set; }
    public bool Converted { get; set; }
    public bool GameUpdated { get; set; }
    public string Origin { get; set; } = "selected";
    public bool IsDependency => string.Equals(Origin, "dependency", StringComparison.OrdinalIgnoreCase);
    public string RequiredBySummary { get; set; } = string.Empty;

    public string StatusLabel => Status.ToLowerInvariant() switch
    {
        "modified" => "Modified",
        "compiled" => "Compiled",
        "converted" => "Converted",
        "extracted" => "Extracted",
        "error" => "Error",
        "missing" => "Missing",
        _ => "Unmodified"
    };

    public string StatusBrushHex => Status.ToLowerInvariant() switch
    {
        "modified" => "#FBBF24",
        "compiled" => "#4ADE80",
        "converted" => "#38BDF8",
        "extracted" => "#38BDF8",
        "error" => "#F87171",
        "missing" => "#F87171",
        _ => "#6B7280"
    };

    public string TypeAndStateSummary
    {
        get
        {
            var kind = string.IsNullOrEmpty(AssetType) ? "Asset" : char.ToUpperInvariant(AssetType[0]) + AssetType[1..];
            var origin = Converted ? "Converted" : "Original extracted";
            var role = IsDependency ? " · Dependency" : "";
            return GameUpdated ? $"{kind} · {origin}{role} · NMS Update!" : $"{kind} · {origin}{role}";
        }
    }
}
