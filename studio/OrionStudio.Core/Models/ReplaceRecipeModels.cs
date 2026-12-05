using System.Text.Json.Serialization;

namespace OrionStudio.Core.Models;

public enum HardpointKind
{
    Thruster,
    LaserMuzzle,
    CockpitOrGrip,
    LightOrLanding
}

public sealed class ReplaceHardpoint
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = Guid.NewGuid().ToString("N")[..8];

    [JsonPropertyName("name")]
    public string Name { get; set; } = "Hardpoint";

    [JsonPropertyName("kind")]
    public HardpointKind Kind { get; set; } = HardpointKind.LaserMuzzle;

    [JsonPropertyName("node_name")]
    public string NodeName { get; set; } = "WeaponMuzzle";

    [JsonPropertyName("x")]
    public double X { get; set; }

    [JsonPropertyName("y")]
    public double Y { get; set; }

    [JsonPropertyName("z")]
    public double Z { get; set; }

    [JsonPropertyName("rot_x")]
    public double RotX { get; set; }

    [JsonPropertyName("rot_y")]
    public double RotY { get; set; }

    [JsonPropertyName("rot_z")]
    public double RotZ { get; set; }

    [JsonPropertyName("scale")]
    public double Scale { get; set; } = 1.0;

    [JsonIgnore]
    public string IconGlyph => Kind switch
    {
        HardpointKind.Thruster => "🔥",
        HardpointKind.LaserMuzzle => "⚡",
        HardpointKind.CockpitOrGrip => "🪑",
        _ => "💡"
    };
}

public sealed class ReplaceRecipe
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = Guid.NewGuid().ToString("N")[..10];

    [JsonPropertyName("target_vpath")]
    public string TargetVPath { get; set; } = string.Empty;

    [JsonPropertyName("display_name")]
    public string DisplayName { get; set; } = string.Empty;

    [JsonPropertyName("category_tag")]
    public string CategoryTag { get; set; } = "ASSET";

    [JsonPropertyName("source_file_path")]
    public string SourceFilePath { get; set; } = string.Empty;

    [JsonPropertyName("is_enabled")]
    public bool IsEnabled { get; set; } = true;

    [JsonPropertyName("updated_utc")]
    public DateTime UpdatedUtc { get; set; } = DateTime.UtcNow;

    [JsonPropertyName("model_scale")]
    public double ModelScale { get; set; } = 1.0;

    [JsonPropertyName("model_rot_y")]
    public double ModelRotY { get; set; }

    [JsonPropertyName("model_offset_y")]
    public double ModelOffsetY { get; set; }

    [JsonPropertyName("volume_db")]
    public double VolumeDb { get; set; }

    [JsonPropertyName("hardpoints")]
    public List<ReplaceHardpoint> Hardpoints { get; set; } = new();

    [JsonPropertyName("generated_files")]
    public List<string> GeneratedFiles { get; set; } = new();
}
