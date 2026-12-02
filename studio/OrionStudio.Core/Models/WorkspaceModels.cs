namespace OrionStudio.Core.Models;

public enum LogSeverity
{
    Error,
    Warning,
    Success,
    Important,
    Debug
}

public sealed class LogEntry
{
    public DateTime Timestamp { get; init; } = DateTime.Now;
    public LogSeverity Severity { get; init; } = LogSeverity.Important;
    public string Source { get; init; } = "Studio";
    public string ModId { get; init; } = string.Empty;
    public string Message { get; init; } = string.Empty;

    public string SeverityCode => Severity switch
    {
        LogSeverity.Error => "E",
        LogSeverity.Warning => "W",
        LogSeverity.Success => "S",
        LogSeverity.Debug => "D",
        _ => "I"
    };

    public string SeverityColorHex => Severity switch
    {
        LogSeverity.Error => "#F87171",
        LogSeverity.Warning => "#FACC15",
        LogSeverity.Success => "#4ADE80",
        LogSeverity.Debug => "#818CF8",
        _ => "#CCCCCC"
    };

    public string FormattedLine => string.IsNullOrEmpty(Source) || Source == "Studio"
        ? $"[{Timestamp:HH:mm:ss}] [{Severity}] {Message}"
        : $"[{Timestamp:HH:mm:ss}] [{Source}] {Message}";
}

public enum PluginCategory
{
    Essential,
    Community
}

public sealed class PluginEntry
{
    public string Id { get; set; } = string.Empty;
    public string Name { get; set; } = string.Empty;
    public string Description { get; set; } = string.Empty;
    public string Version { get; set; } = "1.0.0";
    public string Author { get; set; } = "Orion SDK";
    public string RepoUrl { get; set; } = string.Empty;
    public string CapabilityBadge { get; set; } = "Core";
    public PluginCategory Category { get; set; } = PluginCategory.Essential;
    public bool IsInstalled { get; set; }
    public bool IsEnabled { get; set; } = true;
    public bool SwitchesModBackend { get; set; }
    public bool HasUpdateAvailable { get; set; }
    public string LatestVersionTag { get; set; } = string.Empty;
    public string UpdateButtonLabel => HasUpdateAvailable ? $"⬆ Update ({LatestVersionTag})" : "Check / Re-Integrate";
    public string InstallFolder { get; set; } = string.Empty;
    public string ToggleLabel => IsEnabled && IsInstalled ? "Disable" : "Enable";
    public string StateLabel => !IsInstalled ? "Not Installed" : (IsEnabled ? "Active" : "Disabled");
    public string StatusIconUri => IsInstalled
        ? "pack://application:,,,/OrionStudio;component/Assets/Icons/status-installed.png"
        : "pack://application:,,,/OrionStudio;component/Assets/Icons/status-download.png";
}

public sealed class SaveBackupRecord
{
    public string BackupId { get; set; } = string.Empty;
    public string Path { get; set; } = string.Empty;
    public string Profile { get; set; } = "default";
    public int FileCount { get; set; }
    public long TotalBytes { get; set; }
    public string SizeFormatted => TotalBytes >= 1024 * 1024
        ? $"{TotalBytes / (1024.0 * 1024.0):0.0} MB"
        : $"{TotalBytes / 1024.0:0.0} KB";
}

public sealed class ApiNamespaceItem
{
    public string Namespace { get; set; } = string.Empty;
    public string Signature { get; set; } = string.Empty;
    public string Snippet { get; set; } = string.Empty;
}

public sealed class ModelConversionJob
{
    public string SourceModelPath { get; set; } = string.Empty;
    public string TexturesDirectory { get; set; } = string.Empty;
    public string DiffuseTexturePath { get; set; } = string.Empty;
    public string NormalTexturePath { get; set; } = string.Empty;
    public string MasksTexturePath { get; set; } = string.Empty;
    public string ModelId { get; set; } = "CUSTOM_MODEL";
    public string DisplayName { get; set; } = string.Empty;
    public double TargetHeightMeters { get; set; } = 1.6;
    public double RotateXDeg { get; set; } = 0.0;
    public double RotateYDeg { get; set; } = 0.0;
    public int TextureSize { get; set; } = 1024;
    public string TargetRole { get; set; } = "Buildable / Prop";
    public string AnimationMode { get; set; } = "auto";
    public string CollisionMode { get; set; } = "box";
    public bool MakeBuildable { get; set; } = true;
    public string BuildGroup { get; set; } = "PLANET_TECH";
    public string BuildSubtitle { get; set; } = "Custom Orion Structure";
    public string BuildCostId { get; set; } = "FUEL1";
    public int BuildCostAmount { get; set; } = 25;
    public string BuildRecipeJson { get; set; } = string.Empty;
    public bool BuildableOnPlanet { get; set; } = true;
    public bool BuildableOnBase { get; set; } = true;
    public bool BuildableOnFreighter { get; set; } = true;
    public bool CanPickUp { get; set; } = true;
    public string ProceduralFallback { get; set; } = "None";
    public List<string> SelectedAnimClips { get; set; } = ["IDLE"];
    public string BoneMapJson { get; set; } = string.Empty;
    public string AnimSpecsJson { get; set; } = string.Empty;
    public List<string> AttachedAnimFiles { get; set; } = [];
    public string PreviewImagePath { get; set; } = string.Empty;
}

public sealed class HudWidgetPreviewItem
{
    public string Id { get; set; } = string.Empty;
    public string Kind { get; set; } = "panel"; // panel | label | badge | bar | button | slider | toggle | rect
    public string Text { get; set; } = string.Empty;
    public string SubText { get; set; } = string.Empty;
    public double X { get; set; } // 0..100 %
    public double Y { get; set; } // 0..100 %
    public double W { get; set; } = 20.0; // 0..100 %
    public double H { get; set; } = 5.0;  // 0..100 %
    public string BgHex { get; set; } = "#CC101A28";
    public string BorderHex { get; set; } = "#38BDF8";
    public string TextHex { get; set; } = "#E2E8F0";
    public double FillPct { get; set; } = 0.65;
    public bool IsHidden { get; set; }
}

public sealed class HudPreviewModel
{
    public string Title { get; set; } = "ORION FIELD TERMINAL";
    public string LayerName { get; set; } = "HUD_TERMINAL";
    public string Subtitle { get; set; } = "Parsed live from Luau";
    public bool IsCodeHud { get; set; }
    public List<string> ElementIds { get; set; } = [];
    public List<HudWidgetPreviewItem> Widgets { get; set; } = [];
}

public sealed class LiveTelemetrySnapshot
{
    public bool Connected { get; set; }
    public double SchedulerFrameMs { get; set; }
    public double SchedulerBudgetMs { get; set; } = 2.0;
    public double SandboxRamMb { get; set; }
    public double SandboxMaxMb { get; set; } = 32.0;
    public int BudgetOverruns { get; set; }
    public double OverlayFps { get; set; }
    public string CompatibilityStatus { get; set; } = "VERIFIED";
}

public enum ReflectCompatibilityState
{
    Verified,
    Cautious,
    Outdated
}

public sealed class ReflectStatusInfo
{
    public ReflectCompatibilityState State { get; set; } = ReflectCompatibilityState.Verified;
    public int Confidence { get; set; } = 98;
    public string Label => State switch
    {
        ReflectCompatibilityState.Verified => $"OrionReflect: VERIFIED ({Confidence}/100)",
        ReflectCompatibilityState.Cautious => "OrionReflect: CAUTIOUS (Sync Recommended)",
        _ => "OrionReflect: OUTDATED (Click to Sync)"
    };
}
