using System.IO;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using ICSharpCode.AvalonEdit;
using ICSharpCode.AvalonEdit.CodeCompletion;
using ICSharpCode.AvalonEdit.Document;
using ICSharpCode.AvalonEdit.Editing;
using OrionStudio.Core.Services;
using OrionStudio.UI.Views.Dialogs;

namespace OrionStudio.UI.Services;

public enum CompletionKind
{
    Namespace,
    Method,
    Property,
    NmsGlobal,
    NmsEvent,
    Keyword,
}

public sealed class OrionCompletionItem : ICompletionData
{
    public OrionCompletionItem(
        string text,
        string signatureOrType,
        string description,
        CompletionKind kind = CompletionKind.Method,
        string? insertText = null,
        double priority = 0)
    {
        Text = text;
        SignatureHint = signatureOrType;
        _rawDescription = description;
        Kind = kind;
        _insertText = insertText ?? text;
        Priority = priority;
    }

    private readonly string _insertText;
    private readonly string _rawDescription;
    public CompletionKind Kind { get; }
    public string SignatureHint { get; }
    public ImageSource? Image => null;
    public string Text { get; }
    public object Description => BuildDescriptionVisual();
    public double Priority { get; }

    public string BadgeLetter => Kind switch
    {
        CompletionKind.Namespace => "N",
        CompletionKind.Method => "M",
        CompletionKind.Property => "P",
        CompletionKind.NmsGlobal => "G",
        CompletionKind.NmsEvent => "E",
        CompletionKind.Keyword => "K",
        _ => "•",
    };

    public string BadgeColor => Kind switch
    {
        CompletionKind.Namespace => "#FBBF24",
        CompletionKind.Method => "#C084FC",
        CompletionKind.Property => "#38BDF8",
        CompletionKind.NmsGlobal => "#4ADE80",
        CompletionKind.NmsEvent => "#FB923C",
        CompletionKind.Keyword => "#F472B6",
        _ => "#94A3B8",
    };

    public object Content => BuildRowVisual();

    private UIElement BuildRowVisual()
    {
        var grid = new Grid { MinWidth = 310, Margin = new Thickness(2, 1, 6, 1) };
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(22) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var badgeBg = (Brush)new BrushConverter().ConvertFromString(BadgeColor)!;
        var badge = new Border
        {
            Width = 16,
            Height = 16,
            CornerRadius = new CornerRadius(3),
            Background = new SolidColorBrush(Color.FromArgb(40, ((SolidColorBrush)badgeBg).Color.R, ((SolidColorBrush)badgeBg).Color.G, ((SolidColorBrush)badgeBg).Color.B)),
            BorderBrush = badgeBg,
            BorderThickness = new Thickness(1),
            VerticalAlignment = VerticalAlignment.Center,
            Child = new TextBlock
            {
                Text = BadgeLetter,
                Foreground = badgeBg,
                FontSize = 9.5,
                FontWeight = FontWeights.Bold,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center
            }
        };
        Grid.SetColumn(badge, 0);

        var label = new TextBlock
        {
            Text = Text,
            Foreground = new SolidColorBrush(Color.FromRgb(236, 238, 242)),
            FontFamily = new FontFamily("Cascadia Code, Consolas, monospace"),
            FontSize = 11.5,
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(4, 0, 12, 0)
        };
        Grid.SetColumn(label, 1);

        var hint = new TextBlock
        {
            Text = SignatureHint.Length > 36 ? SignatureHint[..33] + "..." : SignatureHint,
            Foreground = new SolidColorBrush(Color.FromRgb(107, 114, 128)),
            FontFamily = new FontFamily("Cascadia Code, Consolas, monospace"),
            FontSize = 10,
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Right
        };
        Grid.SetColumn(hint, 2);

        grid.Children.Add(badge);
        grid.Children.Add(label);
        grid.Children.Add(hint);
        return grid;
    }

    private UIElement BuildDescriptionVisual()
    {
        var panel = new StackPanel { MaxWidth = 360 };
        if (!string.IsNullOrWhiteSpace(SignatureHint))
        {
            panel.Children.Add(new TextBlock
            {
                Text = SignatureHint,
                Foreground = new SolidColorBrush(Color.FromRgb(78, 201, 176)),
                FontFamily = new FontFamily("Cascadia Code, Consolas, monospace"),
                FontSize = 11,
                FontWeight = FontWeights.SemiBold,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, string.IsNullOrWhiteSpace(_rawDescription) ? 0 : 4)
            });
        }
        if (!string.IsNullOrWhiteSpace(_rawDescription))
        {
            panel.Children.Add(new TextBlock
            {
                Text = _rawDescription,
                Foreground = new SolidColorBrush(Color.FromRgb(212, 216, 224)),
                FontSize = 11.5,
                TextWrapping = TextWrapping.Wrap
            });
        }
        return panel;
    }

    public void Complete(TextArea textArea, ISegment completionSegment, EventArgs insertionRequestEventArgs)
    {
        textArea.Document.Replace(completionSegment, _insertText);
    }
}

public static partial class LuauEditorEnhancer
{
    private static readonly Dictionary<string, List<OrionCompletionItem>> ApiByNamespace = BuildDefaultApi();
    private static readonly Dictionary<string, List<OrionCompletionItem>> SnapshotTypes = BuildDefaultSnapshots();
    private static readonly Dictionary<string, string> MethodReturnType = new(StringComparer.OrdinalIgnoreCase)
    {
        ["Player:GetTelemetry"] = "PlayerSnapshot",
        ["Player:GetCombat"] = "CombatSnapshot",
        ["Environment:GetTelemetry"] = "TelemetrySnapshot",
        ["Environment:GetBiome"] = "BiomeSnapshot",
        ["UniverseService:Get"] = "UniverseSnapshot",
        ["World:Get"] = "WorldSnapshot",
    };

    private static readonly string[] ServiceNames =
    [
        "Player", "Exosuit", "Starship", "Exocraft", "Camera", "Scanner", "GravityGun",
        "World", "Environment", "RunService", "InputService", "SoundService", "TweenService",
        "HudService", "SaveService", "ShaderService", "BuildingService", "UniverseService",
        "InventoryService", "CollectionService", "Debris", "GameGlobals",
    ];

    private static readonly Dictionary<string, List<(string Field, string TypeInfo)>> NmsGlobals = new(StringComparer.OrdinalIgnoreCase);
    private static readonly List<(string Name, string Desc)> NmsEvents =
    [
        ("WORLD_LOADED", "World & planet finished loading (address, galaxy, planet_index)"),
        ("WORLD_UNLOADED", "Player exited current world/session"),
        ("PLANET_CHANGED", "Player landed on or switched planet (old_planet, new_planet)"),
        ("GALAXY_CHANGED", "Galaxy changed (old_galaxy, new_galaxy)"),
        ("LOCATION_CHANGED", "Location state changed (Menu, Planet, Space, Freighter, Anomaly)"),
        ("STORM_STARTED", "Planetary storm started (temp_c)"),
        ("STORM_ENDED", "Planetary storm ended (temp_c)"),
        ("UNITS_CHANGED", "Player Units changed (old, new, delta)"),
        ("NANITES_CHANGED", "Player Nanites changed (old, new, delta)"),
        ("SHIP_PURCHASED", "Player purchased a ship (units_spent, ui_category)"),
        ("UI_OPEN", "Game UI page opened (page, category)"),
        ("UI_CLOSE", "Game UI page closed (category, page)"),
        ("WORLD_INTERACT", "Registered [E] interact trigger fired (tag)"),
    ];
    private static readonly List<(string Recipe, string Desc)> NmsRecipes =
    [
        ("building.free_build", "Enable/disable free base building"),
        ("camera.fov", "Adjust FirstPersonFoV in GcCameraGlobals"),
        ("combat.peaceful_sentinels", "Set AggressiveSentinelProbability = 0.0"),
        ("inventory.allow_sorting", "Toggle AllowInventorySorting in GcUIGlobals"),
        ("multitool.instant_scan", "Reduce visor scan times in GcGameplayGlobals"),
        ("multitool.no_tech_damage", "Disable hard-mode tech damage"),
        ("player.heal", "Restore player health"),
        ("player.recharge_shield", "Restore player shield"),
        ("player.super_jetpack", "Apply super jetpack GcPlayerGlobals preset"),
        ("player.run_speed", "Adjust GroundRunSpeed in GcPlayerGlobals"),
        ("ship.boost_mode", "Boost ship max speed & shield recharge"),
        ("ship.hover_takeoff", "Adjust HoverTakeoffHeight in GcSpaceshipGlobals"),
    ];

    private static bool _sdkLoaded;
    private static bool _nmsGlobalsLoaded;

    private static Dictionary<string, List<OrionCompletionItem>> BuildDefaultApi() => new(StringComparer.OrdinalIgnoreCase)
    {
        ["nms"] =
        [
            new("GetService", "(serviceName: string) -> Service", "Retrieve an @orion/v1 NMS service (Exosuit, Starship, Exocraft, World, Environment, HudService, ...)"),
            new("ListServices", "() -> { string }", "List all available @orion/v1 services"),
            new("BindToClose", "(fn: () -> ()) -> ()", "Register cleanup callback invoked on mod unload"),
            new("Shutdown", "() -> ()", "Restore all modified NMS globals and run close hooks"),
            new("Player", "PlayerService", "Traveler telemetry, teleport, Multi-Tool & currencies", CompletionKind.Namespace),
            new("Exosuit", "ExosuitService", "Live GcPlayerGlobals: RunSpeed, WalkSpeed, Jetpack, Stamina & Combat", CompletionKind.Namespace),
            new("Starship", "StarshipService", "Live GcSpaceshipGlobals: HoverMaxSpeed, PulseSpeed, Fuel & Summon", CompletionKind.Namespace),
            new("Exocraft", "ExocraftService", "Live GcVehicleGlobals: Exocraft & Minotaur Mech tuning", CompletionKind.Namespace),
            new("World", "WorldService", "Camera, GravityGun, Scanner, Raycast, Entities & Actors", CompletionKind.Namespace),
            new("Environment", "EnvironmentService", "ClockTime, Storms, Fog, Exposure, Saturation & Signals", CompletionKind.Namespace),
            new("RunService", "RunService", "Heartbeat, RenderStepped, Stepped & BindToRenderStep", CompletionKind.Namespace),
            new("TweenService", "TweenService", "Smoothly interpolate Exosuit/Starship/Camera/Environment properties", CompletionKind.Namespace),
            new("InputService", "InputService", "InputBegan, InputEnded, IsKeyDown, BindAction & Gamepad", CompletionKind.Namespace),
            new("SoundService", "SoundService", "PlayAsset, Play3D, MuteVanillaMusic & Muffle", CompletionKind.Namespace),
            new("HudService", "HudService", "Vulkan Overlay UI, @orion/screen, Toasts, Waypoints & NGUI", CompletionKind.Namespace),
            new("SaveService", "SaveService", "Offline save metadata, active mission & persistent storage", CompletionKind.Namespace),
            new("ShaderService", "ShaderService", "Vulkan SPIR-V uniforms & render target info", CompletionKind.Namespace),
            new("BuildingService", "BuildingService", "Planet/Space base radius, complexity & parts", CompletionKind.Namespace),
            new("InventoryService", "InventoryService", "AddItem, RemoveItem, HasItem & Recipes", CompletionKind.Namespace),
            new("CollectionService", "CollectionService", "Tag and query mod objects/actors", CompletionKind.Namespace),
            new("Debris", "DebrisService", "Auto-destroy items/connections after lifetime", CompletionKind.Namespace),
            new("GameGlobals", "GameGlobalsService", "Dynamic proxy over all 34 NMS singletons (5,241+ fields)", CompletionKind.Namespace),
            new("Vector3", "Vector3", "3D vector math (new, zero, one, Magnitude, Unit, Lerp)", CompletionKind.Namespace),
            new("Color3", "Color3", "RGB/Hex colors (new, fromRGB, fromHex, Lerp, ToRGBA)", CompletionKind.Namespace),
            new("TweenInfo", "TweenInfo", "Tween duration & easing configuration", CompletionKind.Namespace),
            new("Enum", "Enum", "KeyCode, EasingStyle, EasingDirection, NotificationStyle", CompletionKind.Namespace),
            new("task", "task", "task.spawn, task.delay, task.defer, task.cancel", CompletionKind.Namespace),
        ],
        ["Exosuit"] =
        [
            new("RunSpeed", "number", "Live GcPlayerGlobals.GroundRunSpeed", CompletionKind.Property),
            new("WalkSpeed", "number", "Live GcPlayerGlobals.GroundWalkSpeed", CompletionKind.Property),
            new("LowGRunSpeed", "number", "Live GcPlayerGlobals.GroundRunSpeedLowG", CompletionKind.Property),
            new("SwimSpeed", "number", "Live GcPlayerGlobals.SurfaceSwimMaxSpeed", CompletionKind.Property),
            new("JetpackMaxSpeed", "number", "Live GcPlayerGlobals.JetpackMaxSpeed", CompletionKind.Property),
            new("JetpackForce", "number", "Live GcPlayerGlobals.JetpackForce", CompletionKind.Property),
            new("JetpackUpForce", "number", "Live GcPlayerGlobals.JetpackUpForce", CompletionKind.Property),
            new("JetpackFillRate", "number", "Live GcPlayerGlobals.JetpackFillRate", CompletionKind.Property),
            new("StaminaRate", "number", "Live GcPlayerGlobals.StaminaRate (0 = infinite sprint)", CompletionKind.Property),
            new("MeleeDamageScale", "number", "Live GcPlayerGlobals.MeleeDamageScale", CompletionKind.Property),
            new("InteractRange", "number", "Live GcPlayerGlobals.InteractionButtonRange", CompletionKind.Property),
            new("ShieldRechargeRate", "number", "Live GcPlayerGlobals.ShieldRechargeRate", CompletionKind.Property),
            new("SetSpeedProfile", "(run, walk?, jetMax?, jetFill?) -> boolean", "Apply complete movement speed profile"),
            new("EnableInfiniteSprint", "(enabled: boolean) -> ()", "Toggle infinite stamina sprint"),
            new("EnableInfiniteJetpack", "(enabled: boolean) -> ()", "Toggle rapid mid-air jetpack recharge"),
            new("GetPropertyChangedSignal", "(propName: string) -> OrionSignal", "Listen for changes on any Exosuit property"),
            new("ResetAll", "() -> number", "Restore all modified Exosuit globals to vanilla"),
        ],
        ["HudService"] =
        [
            new("CreateScreen", "(name, options?) -> Screen", "Create an interactive Vulkan Overlay UI via @orion/screen (zero .MBIN)"),
            new("SetOverlayVisible", "(visible: boolean) -> ()", "Show or hide immediate-mode Vulkan 2D overlay"),
            new("BeginFrame", "() -> ()", "Begin immediate-mode Vulkan 2D HUD frame"),
            new("DrawRect", "(x, y, w, h, color) -> ()", "Draw filled rectangle on Vulkan 2D overlay"),
            new("DrawText", "(x, y, text, color?, scale?) -> ()", "Draw text on Vulkan 2D overlay"),
            new("EndFrame", "() -> ()", "Present immediate-mode Vulkan 2D HUD frame"),
            new("Notify", "(title, body, style?, duration?) -> ()", "Show Vulkan overlay toast notification"),
            new("AddWaypoint", "(id, label, pos, color?) -> boolean", "Add 3D world-space waypoint marker"),
            new("RemoveWaypoint", "(id: string) -> boolean", "Remove 3D waypoint marker"),
            new("RegisterNguiLayer", "(name, mbinPath) -> boolean", "Register a native NGUI .MBIN layout layer"),
        ],
        ["RunService"] =
        [
            new("Heartbeat", "OrionSignal<dt, tick>", "Fires every frame after simulation", CompletionKind.NmsEvent),
            new("RenderStepped", "OrionSignal<dt, tick>", "Fires every render frame", CompletionKind.NmsEvent),
            new("Stepped", "OrionSignal<elapsed, dt>", "Fires every frame with elapsed time", CompletionKind.NmsEvent),
            new("BindToRenderStep", "(name, priority, fn) -> ()", "Bind priority-sorted per-frame callback"),
            new("UnbindFromRenderStep", "(name: string) -> ()", "Remove a bound render-step callback"),
            new("IsInWorld", "() -> boolean", "True when traveler is loaded into the game world"),
        ],
        ["TweenService"] =
        [
            new("Create", "(target, tweenInfo, goals) -> Tween", "Create a smooth property interpolation tween"),
        ],
        ["Environment"] =
        [
            new("ClockTime", "number", "Time of day in hours (0..24)", CompletionKind.Property),
            new("Exposure", "number", "Live GcGraphicsGlobals.HDRExposure", CompletionKind.Property),
            new("Saturation", "number", "Live GcGraphicsGlobals.Saturation", CompletionKind.Property),
            new("Contrast", "number", "Live GcGraphicsGlobals.Contrast", CompletionKind.Property),
            new("StormChanged", "OrionSignal<boolean>", "Fires when a planetary storm starts or ends", CompletionKind.NmsEvent),
            new("BiomeChanged", "OrionSignal<string>", "Fires when entering a new biome", CompletionKind.NmsEvent),
            new("SetStorm", "(active: boolean, intensity?) -> boolean", "Trigger or clear planetary storms"),
            new("ClearStorm", "() -> boolean", "Immediately clear active storm"),
            new("FreezeTime", "(frozen: boolean) -> boolean", "Freeze or resume day/night cycle"),
        ],
        ["Starship"] =
        [
            new("HoverMaxSpeed", "number", "Live GcSpaceshipGlobals.HoverMaxSpeed", CompletionKind.Property),
            new("ThrustForce", "number", "Live GcSpaceshipGlobals.ThrustForce", CompletionKind.Property),
            new("BoostThrustForce", "number", "Live GcSpaceshipGlobals.BoostThrustForce", CompletionKind.Property),
            new("PulseDriveSpeed", "number", "Live GcSpaceshipGlobals.MiniWarpSpeed", CompletionKind.Property),
            new("LaunchCost", "number", "Live GcSpaceshipGlobals.LaunchThrusterCost", CompletionKind.Property),
            new("Summon", "(pos?: Vector3) -> boolean", "Summon starship to position"),
            new("ResetAll", "() -> number", "Restore all modified Starship globals to vanilla"),
        ],
        ["GameGlobals"] =
        [
            new("Get", "(globalClass: string, fieldName: string) -> any", "Read a live NMS Gc*Globals field"),
            new("Set", "(globalClass: string, fieldName: string, value: any) -> boolean", "Write a live NMS Gc*Globals field"),
            new("Restore", "(globalClass: string, fieldName: string) -> boolean", "Restore original NMS global value"),
            new("Watch", "(globalClass: string, fieldName: string, cb: (newVal, oldVal) -> ()) -> OrionConnection", "Watch a live NMS global field for changes"),
            new("Search", "(query: string, limit?: number) -> table", "Search live NMS globals by keyword"),
        ],
        ["InputService"] =
        [
            new("InputBegan", "OrionSignal<keyName, gameProcessed>", "Fires when a key or mouse button is pressed", CompletionKind.NmsEvent),
            new("InputEnded", "OrionSignal<keyName, gameProcessed>", "Fires when a key or mouse button is released", CompletionKind.NmsEvent),
            new("IsKeyDown", "(key: KeyCode | string) -> boolean", "Check whether a key is currently held"),
            new("BindAction", "(name: string, key: KeyCode | string, fn: () -> ()) -> OrionConnection", "Bind a named hotkey callback"),
        ],
        ["SoundService"] =
        [
            new("PlayAsset", "(relPath: string, volume?: number, loop?: boolean) -> number", "Play bundled audio asset from mod"),
            new("Play3D", "(path: string, pos: Vector3, volume?: number, loop?: boolean) -> number", "Play spatialized 3D audio"),
            new("Stop", "(soundId: number) -> ()", "Stop active sound"),
            new("MuteVanillaMusic", "(mute: boolean) -> boolean", "Mute/unmute vanilla NMS Wwise BGM"),
            new("SetMuffle", "(amount: number) -> boolean", "Set low-pass UI muffle (0..1)"),
            new("PlayNativeSFX", "(eventName: string, gameObjId?: number) -> number", "Trigger native NMS Wwise SFX"),
        ],
        ["Vector3"] =
        [
            new("new", "(x?: number, y?: number, z?: number) -> Vector3", "Create a new Vector3"),
            new("zero", "Vector3", "Vector3(0, 0, 0)", CompletionKind.Property),
            new("one", "Vector3", "Vector3(1, 1, 1)", CompletionKind.Property),
        ],
        ["Color3"] =
        [
            new("new", "(r?: number, g?: number, b?: number) -> Color3", "Create a Color3 from 0..1 floats"),
            new("fromRGB", "(r: number, g: number, b: number) -> Color3", "Create a Color3 from 0..255 RGB"),
            new("fromHex", "(hex: string) -> Color3", "Create a Color3 from #RRGGBB hex"),
        ],
        ["TweenInfo"] =
        [
            new("new", "(time?: number, style?: EasingStyle, direction?: EasingDirection, repeatCount?: number, reverses?: boolean) -> TweenInfo", "Create a TweenInfo"),
        ],
        ["Enum"] =
        [
            new("KeyCode", "EnumGroup", "Keyboard & gamepad key codes (F1..F12, Space, E, ...)", CompletionKind.Namespace),
            new("EasingStyle", "EnumGroup", "Linear, Quad, Cubic, Sine, Back, Bounce, Elastic", CompletionKind.Namespace),
            new("EasingDirection", "EnumGroup", "In, Out, InOut", CompletionKind.Namespace),
            new("NotifyKind", "EnumGroup", "Info, Success, Warning, Error", CompletionKind.Namespace),
        ],
        ["task"] =
        [
            new("spawn", "(fn: (...any) -> (), ...any) -> thread", "Run function on next scheduler step"),
            new("delay", "(seconds: number, fn: (...any) -> (), ...any) -> thread", "Schedule function after delay"),
            new("defer", "(fn: (...any) -> (), ...any) -> thread", "Defer function to end of frame"),
            new("wait", "(seconds?: number) -> number", "Yield for duration"),
            new("cancel", "(handle: thread) -> ()", "Cancel scheduled task"),
        ],
        ["math"] =
        [
            new("abs", "(x) -> number", "Absolute value"),
            new("clamp", "(x, min, max) -> number", "Clamp x to [min, max]"),
            new("floor", "(x) -> number", "Round down"),
            new("ceil", "(x) -> number", "Round up"),
            new("sin", "(x) -> number", "Sine (radians)"),
            new("cos", "(x) -> number", "Cosine (radians)"),
            new("sqrt", "(x) -> number", "Square root"),
            new("random", "(m?, n?) -> number", "Random number"),
        ],
        ["string"] =
        [
            new("format", "(fmt, ...) -> string", "Format string"),
            new("find", "(s, pattern) -> (number?, number?)", "Find pattern"),
            new("sub", "(s, i, j?) -> string", "Substring"),
            new("lower", "(s) -> string", "Lowercase"),
            new("upper", "(s) -> string", "Uppercase"),
        ],
        ["table"] =
        [
            new("insert", "(t, pos?, value)", "Insert into array"),
            new("remove", "(t, pos?) -> any", "Remove from array"),
            new("sort", "(t, comp?)", "Sort array"),
            new("concat", "(t, sep?) -> string", "Join strings"),
        ],
    };

    private static Dictionary<string, List<OrionCompletionItem>> BuildDefaultSnapshots() => new(StringComparer.OrdinalIgnoreCase)
    {
        ["PlayerSnapshot"] =
        [
            new("valid", "boolean", "True when player state is valid in-game", CompletionKind.Property),
            new("health", "number", "Current player health", CompletionKind.Property),
            new("shield", "number", "Current exosuit shield", CompletionKind.Property),
            new("shipHealth", "number", "Current starship health", CompletionKind.Property),
            new("units", "number", "Player Units balance", CompletionKind.Property),
            new("nanites", "number", "Player Nanites balance", CompletionKind.Property),
            new("quicksilver", "number", "Player Quicksilver balance", CompletionKind.Property),
            new("isOnPlanet", "boolean", "True when on a planet surface", CompletionKind.Property),
            new("isInSpace", "boolean", "True when flying in space", CompletionKind.Property),
            new("movementState", "string", "Current locomotion state", CompletionKind.Property),
        ],
        ["TelemetrySnapshot"] =
        [
            new("valid", "boolean", "True when telemetry is valid", CompletionKind.Property),
            new("temperature", "number", "Current ambient temperature (C)", CompletionKind.Property),
            new("baseTemperature", "number", "Base planet temperature (C)", CompletionKind.Property),
            new("toxicity", "number", "Ambient toxicity level", CompletionKind.Property),
            new("radiation", "number", "Ambient radiation level", CompletionKind.Property),
            new("isStorm", "boolean", "True during planetary storm", CompletionKind.Property),
            new("planetIndex", "number", "Current planet index in system", CompletionKind.Property),
            new("locationName", "string", "Current planet or system name", CompletionKind.Property),
        ],
        ["BiomeSnapshot"] =
        [
            new("valid", "boolean", "True when biome data is valid", CompletionKind.Property),
            new("biomeId", "number", "Native GcBiomeType enum ID", CompletionKind.Property),
            new("biomeName", "string", "Human-readable biome name", CompletionKind.Property),
            new("subBiomeId", "number", "Sub-biome ID", CompletionKind.Property),
            new("isInfested", "boolean", "True if planet is infested", CompletionKind.Property),
        ],
        ["UniverseSnapshot"] =
        [
            new("valid", "boolean", "True when universe data is valid", CompletionKind.Property),
            new("galaxy", "number", "Zero-based galaxy index", CompletionKind.Property),
            new("galaxyName", "string", "Galaxy name (e.g. Euclid)", CompletionKind.Property),
            new("portalAddress", "string", "12-glyph hex portal address", CompletionKind.Property),
            new("voxelX", "number", "Galactic voxel X", CompletionKind.Property),
            new("voxelY", "number", "Galactic voxel Y", CompletionKind.Property),
            new("voxelZ", "number", "Galactic voxel Z", CompletionKind.Property),
        ],
        ["WorldSnapshot"] =
        [
            new("isLoaded", "boolean", "True when world is loaded", CompletionKind.Property),
            new("currentPlanet", "number", "Current planet index", CompletionKind.Property),
            new("currentSystem", "string", "Current solar system name", CompletionKind.Property),
            new("biomeName", "string", "Current biome name", CompletionKind.Property),
            new("portalAddress", "string", "12-glyph portal address", CompletionKind.Property),
        ],
    };

    private static readonly (string Word, string Insert, string Desc)[] LuauKeywords =
    [
        ("local", "local ", "Declare local variable"),
        ("function", "function ", "Declare function"),
        ("if", "if  then\n\nend", "If-then-end block"),
        ("for", "for i = 1, 10 do\n\nend", "Numeric for loop"),
        ("while", "while  do\n\nend", "While loop"),
        ("return", "return ", "Return from function"),
        ("require", "require(\"@orion/v1\")", "Import Orion @orion/v1 API"),
        ("type", "type ", "Luau type alias"),
        ("export type", "export type ", "Exported Luau type"),
        ("true", "true", "Boolean true"),
        ("false", "false", "Boolean false"),
        ("nil", "nil", "Nil value"),
    ];

    public static void EnsureNmsDataLoaded(string? sdkRoot)
    {
        if (string.IsNullOrWhiteSpace(sdkRoot)) return;
        var resolvedSdk = Path.Combine(sdkRoot, "luau", "types", "orion.v1.d.luau");
        string dLuau;
        string repoRoot;
        if (File.Exists(resolvedSdk))
        {
            dLuau = resolvedSdk;
            repoRoot = Directory.GetParent(sdkRoot)?.FullName ?? sdkRoot;
        }
        else
        {
            dLuau = Path.Combine(sdkRoot, "sdk", "luau", "types", "orion.v1.d.luau");
            repoRoot = sdkRoot;
        }

        if (!_sdkLoaded)
        {
            _sdkLoaded = true;
            if (File.Exists(dLuau))
            {
                try
                {
                    var lines = File.ReadAllLines(dLuau);
                    string? curType = null;
                    foreach (var raw in lines)
                    {
                        var line = raw.Trim();
                        var snapMatch = SnapshotDeclRegex().Match(line);
                        if (snapMatch.Success)
                        {
                            curType = snapMatch.Groups[1].Value;
                            // Map Service types (e.g. ExosuitService -> Exosuit, HudService -> HudService) into ApiByNamespace
                            string nsKey = curType.EndsWith("Service", StringComparison.Ordinal) && curType != "RunService" && curType != "InputService" && curType != "SoundService" && curType != "TweenService" && curType != "HudService" && curType != "SaveService" && curType != "ShaderService" && curType != "BuildingService" && curType != "UniverseService" && curType != "InventoryService" && curType != "CollectionService"
                                ? curType[..^"Service".Length]
                                : curType;
                            ApiByNamespace.TryAdd(nsKey, []);
                            SnapshotTypes.TryAdd(curType, []);
                            continue;
                        }
                        if (line.StartsWith("}"))
                        {
                            curType = null;
                            continue;
                        }
                        if (curType is not null)
                        {
                            string nsKey = curType.EndsWith("Service", StringComparison.Ordinal) && curType != "RunService" && curType != "InputService" && curType != "SoundService" && curType != "TweenService" && curType != "HudService" && curType != "SaveService" && curType != "ShaderService" && curType != "BuildingService" && curType != "UniverseService" && curType != "InventoryService" && curType != "CollectionService"
                                ? curType[..^"Service".Length]
                                : curType;
                            var fnMatch = MethodDeclRegex().Match(line);
                            if (fnMatch.Success)
                            {
                                string name = fnMatch.Groups[1].Value;
                                string sig = $"({fnMatch.Groups[2].Value})";
                                var list = ApiByNamespace[nsKey];
                                if (!list.Any(x => x.Text == name))
                                    list.Add(new(name, sig, $"@orion/v1 {nsKey}:{name}", CompletionKind.Method));
                            }
                            else
                            {
                                var propMatch = PropDeclRegex().Match(line);
                                if (propMatch.Success)
                                {
                                    string pname = propMatch.Groups[1].Value;
                                    string ptype = propMatch.Groups[2].Value.TrimEnd(',');
                                    var kind = ptype.Contains("OrionSignal", StringComparison.Ordinal) ? CompletionKind.NmsEvent : CompletionKind.Property;
                                    var nsList = ApiByNamespace[nsKey];
                                    if (!nsList.Any(x => x.Text == pname))
                                        nsList.Add(new(pname, ptype, $"{nsKey}.{pname}: {ptype}", kind));
                                    var snapList = SnapshotTypes[curType];
                                    if (!snapList.Any(x => x.Text == pname))
                                        snapList.Add(new(pname, ptype, $"{curType}.{pname}: {ptype}", kind));
                                }
                            }
                        }
                    }
                }
                catch { /* keep defaults */ }
            }
        }

        if (!_nmsGlobalsLoaded)
        {
            _nmsGlobalsLoaded = true;
            var webDoc = Path.Combine(repoRoot, "docs", "WebDocApi", "index.html");
            if (File.Exists(webDoc))
            {
                _ = Task.Run(() =>
                {
                    try
                    {
                        foreach (var line in File.ReadLines(webDoc))
                        {
                            if (!line.StartsWith("const DOCS = ")) continue;
                            var jsonText = line["const DOCS = ".Length..].TrimEnd(';', ' ');
                            using var doc = JsonDocument.Parse(jsonText);
                            if (doc.RootElement.TryGetProperty("globals", out var globalsEl) && globalsEl.ValueKind == JsonValueKind.Object)
                            {
                                foreach (var gProp in globalsEl.EnumerateObject())
                                {
                                    var gObj = gProp.Value;
                                    string className = gObj.TryGetProperty("class_name", out var cnEl) ? (cnEl.GetString() ?? gProp.Name) : gProp.Name;
                                    var fields = new List<(string, string)>();
                                    if (gObj.TryGetProperty("fields", out var fArr) && fArr.ValueKind == JsonValueKind.Array)
                                    {
                                        foreach (var f in fArr.EnumerateArray())
                                        {
                                            string fn = f.GetProperty("name").GetString() ?? "";
                                            string ft = f.TryGetProperty("type", out var ftEl) ? (ftEl.GetString() ?? "any") : "any";
                                            string fo = f.TryGetProperty("offset", out var foEl) ? (foEl.GetString() ?? "") : "";
                                            if (!string.IsNullOrEmpty(fn))
                                                fields.Add((fn, $"{ft} @ {fo}"));
                                        }
                                    }
                                    lock (NmsGlobals)
                                    {
                                        NmsGlobals[className] = fields;
                                    }
                                }
                            }
                            break;
                        }
                    }
                    catch { /* ignore background parse errors */ }
                });
            }
        }
    }

    public static void Attach(TextEditor editor, StudioSettingsService settings)
    {
        EnsureNmsDataLoaded(settings.Current.OrionSdkRoot);
        ApplySettings(editor, settings.Current);
        settings.SettingsChanged += (_, _) => editor.Dispatcher.Invoke(() => ApplySettings(editor, settings.Current));

        CompletionWindow? completionWindow = null;

        void ShowStyledCompletion(IEnumerable<OrionCompletionItem> items, int startOffset = -1)
        {
            var list = items.ToList();
            if (list.Count == 0) return;

            completionWindow?.Close();
            var bgBrush = (Brush)new BrushConverter().ConvertFromString("#14171F")!;
            var tipBgBrush = (Brush)new BrushConverter().ConvertFromString("#181B24")!;
            var fgBrush = (Brush)new BrushConverter().ConvertFromString("#ECEEF2")!;
            var borderBrush = (Brush)new BrushConverter().ConvertFromString("#2A303D")!;
            var selBgBrush = (Brush)new BrushConverter().ConvertFromString("#252B3B")!;

            completionWindow = new CompletionWindow(editor.TextArea)
            {
                WindowStyle = WindowStyle.None,
                ResizeMode = ResizeMode.NoResize,
                Background = bgBrush,
                Foreground = fgBrush,
                BorderBrush = borderBrush,
                BorderThickness = new Thickness(1),
                Width = 440,
                MaxHeight = 270,
            };
            if (startOffset >= 0)
                completionWindow.StartOffset = startOffset;

            var cl = completionWindow.CompletionList;
            cl.Background = bgBrush;
            cl.Foreground = fgBrush;
            cl.BorderBrush = borderBrush;
            cl.BorderThickness = new Thickness(0);
            cl.ListBox.Background = bgBrush;
            cl.ListBox.Foreground = fgBrush;
            cl.ListBox.BorderBrush = borderBrush;
            cl.ListBox.BorderThickness = new Thickness(1);

            void ApplyDarkSystemBrushes(ResourceDictionary res)
            {
                res[SystemColors.WindowBrushKey] = bgBrush;
                res[SystemColors.WindowTextBrushKey] = fgBrush;
                res[SystemColors.ControlBrushKey] = bgBrush;
                res[SystemColors.ControlTextBrushKey] = fgBrush;
                res[SystemColors.HighlightBrushKey] = selBgBrush;
                res[SystemColors.HighlightTextBrushKey] = Brushes.White;
                res[SystemColors.InactiveSelectionHighlightBrushKey] = selBgBrush;
                res[SystemColors.InactiveSelectionHighlightTextBrushKey] = Brushes.White;
                res[SystemColors.InfoBrushKey] = tipBgBrush;
                res[SystemColors.InfoTextBrushKey] = fgBrush;
            }
            ApplyDarkSystemBrushes(completionWindow.Resources);
            ApplyDarkSystemBrushes(cl.Resources);
            ApplyDarkSystemBrushes(cl.ListBox.Resources);

            var itemStyle = new Style(typeof(ListBoxItem));
            itemStyle.Setters.Add(new Setter(Control.BackgroundProperty, Brushes.Transparent));
            itemStyle.Setters.Add(new Setter(Control.ForegroundProperty, fgBrush));
            itemStyle.Setters.Add(new Setter(Control.PaddingProperty, new Thickness(6, 4, 6, 4)));
            itemStyle.Setters.Add(new Setter(Control.BorderThicknessProperty, new Thickness(0)));
            var selTrigger = new Trigger { Property = ListBoxItem.IsSelectedProperty, Value = true };
            selTrigger.Setters.Add(new Setter(Control.BackgroundProperty, selBgBrush));
            selTrigger.Setters.Add(new Setter(Control.ForegroundProperty, Brushes.White));
            itemStyle.Triggers.Add(selTrigger);
            cl.ListBox.Resources[typeof(ListBoxItem)] = itemStyle;

            var darkToolTipStyle = new Style(typeof(ToolTip));
            darkToolTipStyle.Setters.Add(new Setter(Control.BackgroundProperty, tipBgBrush));
            darkToolTipStyle.Setters.Add(new Setter(Control.ForegroundProperty, fgBrush));
            darkToolTipStyle.Setters.Add(new Setter(Control.BorderBrushProperty, borderBrush));
            darkToolTipStyle.Setters.Add(new Setter(Control.BorderThicknessProperty, new Thickness(1)));
            darkToolTipStyle.Setters.Add(new Setter(Control.PaddingProperty, new Thickness(10, 8, 10, 8)));
            completionWindow.Resources[typeof(ToolTip)] = darkToolTipStyle;
            cl.Resources[typeof(ToolTip)] = darkToolTipStyle;

            foreach (var it in list)
                cl.CompletionData.Add(it);

            completionWindow.Show();
            completionWindow.Closed += (_, _) => completionWindow = null;
        }

        editor.TextArea.TextEntering += (_, e) =>
        {
            if (completionWindow is not null && e.Text.Length > 0 && !char.IsLetterOrDigit(e.Text[0]) && e.Text[0] != '_')
                completionWindow.CompletionList.RequestInsertion(e);
        };

        editor.TextArea.TextEntered += (_, e) =>
        {
            var cur = settings.Current;
            if (cur.EnableAutoCloseBrackets && e.Text.Length == 1)
            {
                char ch = e.Text[0];
                char? close = ch switch { '(' => ')', '[' => ']', '{' => '}', '"' => '"', '\'' => '\'', _ => null };
                if (close is not null)
                {
                    int off = editor.CaretOffset;
                    editor.Document.Insert(off, close.Value.ToString());
                    editor.CaretOffset = off;
                }
            }

            if (!cur.EnableAutocomplete) return;

            if (e.Text == "." || e.Text == ":")
            {
                string prefix = GetIdentifierChainBeforeCaret(editor.Document, editor.CaretOffset - 1);
                if (ApiByNamespace.TryGetValue(prefix, out var nsItems))
                {
                    ShowStyledCompletion(nsItems);
                    return;
                }
                if (prefix.StartsWith("nms.", StringComparison.Ordinal))
                {
                    string sub = prefix["nms.".Length..];
                    if (ApiByNamespace.TryGetValue(sub, out var subItems))
                    {
                        ShowStyledCompletion(subItems);
                        return;
                    }
                }
                // Local variable type inference (e.g. `local nms = require("@orion/v1")`, `local Exosuit = nms:GetService("Exosuit")`)
                string inferredType = InferVariableType(editor.Text, prefix);
                if (!string.IsNullOrEmpty(inferredType))
                {
                    if (ApiByNamespace.TryGetValue(inferredType, out var svcItems))
                    {
                        ShowStyledCompletion(svcItems);
                        return;
                    }
                    if (SnapshotTypes.TryGetValue(inferredType, out var snapItems))
                    {
                        ShowStyledCompletion(snapItems);
                        return;
                    }
                }
            }
            else if (e.Text == "\"")
            {
                // String literal context completion for GetService, NMS Globals, Events & Recipes!
                int lineStart = editor.Document.GetLineByOffset(editor.CaretOffset).Offset;
                string before = editor.Document.GetText(lineStart, editor.CaretOffset - lineStart);

                if (before.Contains(":GetService(", StringComparison.Ordinal))
                {
                    ShowStyledCompletion(ServiceNames.Select(s => new OrionCompletionItem(s, "NMS Service", $"@orion/v1 {s} service", CompletionKind.Namespace)));
                }
                else
                {
                    var gMatch = GlobalSecondArgRegex().Match(before);
                    if (gMatch.Success)
                    {
                        string gClass = gMatch.Groups[1].Value;
                        lock (NmsGlobals)
                        {
                            if (NmsGlobals.TryGetValue(gClass, out var fields))
                            {
                                ShowStyledCompletion(fields.Take(120).Select(f => new OrionCompletionItem(f.Field, f.TypeInfo, $"{gClass}.{f.Field}", CompletionKind.NmsGlobal)));
                                return;
                            }
                        }
                    }
                    if (before.Contains("GameGlobals:Get(", StringComparison.Ordinal) ||
                        before.Contains("GameGlobals:Set(", StringComparison.Ordinal) ||
                        before.Contains("GameGlobals:Restore(", StringComparison.Ordinal) ||
                        before.Contains("GameGlobals:Watch(", StringComparison.Ordinal))
                    {
                        lock (NmsGlobals)
                        {
                            if (NmsGlobals.Count > 0)
                            {
                                ShowStyledCompletion(NmsGlobals.Select(kv => new OrionCompletionItem(kv.Key, $"{kv.Value.Count} fields", $"NMS Global Singleton {kv.Key}", CompletionKind.NmsGlobal)));
                            }
                        }
                    }
                }
            }
            else if (completionWindow is null && char.IsLetter(e.Text[0]))
            {
                // Auto-trigger on 2+ typed word chars (modern IDE behavior)
                int wordStart = FindWordStart(editor.Document, editor.CaretOffset);
                string word = editor.Document.GetText(wordStart, editor.CaretOffset - wordStart);
                if (word.Length == 2)
                {
                    var candidates = BuildTopLevelCandidates()
                        .Where(c => c.Text.StartsWith(word, StringComparison.OrdinalIgnoreCase))
                        .ToList();
                    if (candidates.Count > 0)
                        ShowStyledCompletion(candidates, wordStart);
                }
            }
        };

        editor.PreviewKeyDown += (_, e) =>
        {
            if (e.Key == Key.Space && Keyboard.Modifiers == ModifierKeys.Control && settings.Current.EnableAutocomplete)
            {
                e.Handled = true;
                int wordStart = FindWordStart(editor.Document, editor.CaretOffset);
                ShowStyledCompletion(BuildTopLevelCandidates(), wordStart);
            }
            else if (e.Key == Key.C && Keyboard.Modifiers == (ModifierKeys.Control | ModifierKeys.Shift))
            {
                e.Handled = true;
                OpenColorPickerForEditor(editor);
            }
        };
    }

    private static List<OrionCompletionItem> BuildTopLevelCandidates()
    {
        var list = new List<OrionCompletionItem>();
        foreach (var (word, ins, desc) in LuauKeywords)
            list.Add(new(word, "keyword", desc, CompletionKind.Keyword, ins));
        list.Add(new("nms", "OrionRuntime", "Orion @orion/v1 Service-Oriented root API", CompletionKind.Namespace));
        foreach (var svc in ServiceNames)
            list.Add(new(svc, "NMS Service", $"@orion/v1 {svc} service", CompletionKind.Namespace));
        list.Add(new("math", "stdlib", "Luau math library", CompletionKind.Namespace));
        list.Add(new("string", "stdlib", "Luau string library", CompletionKind.Namespace));
        list.Add(new("table", "stdlib", "Luau table library", CompletionKind.Namespace));
        return list;
    }

    private static string InferVariableType(string fullCode, string varName)
    {
        if (string.IsNullOrWhiteSpace(varName)) return string.Empty;
        var reqMatch = Regex.Match(fullCode, $@"local\s+{Regex.Escape(varName)}\s*=\s*require\(\s*""@orion(?:/v1)?""\s*\)");
        if (reqMatch.Success)
            return "nms";
        var svcMatch = Regex.Match(fullCode, $@"local\s+{Regex.Escape(varName)}\s*=\s*[a-zA-Z_][a-zA-Z0-9_]*:GetService\(\s*""([A-Za-z0-9_]+)""\s*\)");
        if (svcMatch.Success)
            return svcMatch.Groups[1].Value;
        var propSvcMatch = Regex.Match(fullCode, $@"local\s+{Regex.Escape(varName)}\s*=\s*[a-zA-Z_][a-zA-Z0-9_]*\.([A-Za-z0-9_]+)");
        if (propSvcMatch.Success && ApiByNamespace.ContainsKey(propSvcMatch.Groups[1].Value))
            return propSvcMatch.Groups[1].Value;
        var m = Regex.Match(fullCode, $@"local\s+{Regex.Escape(varName)}\s*=\s*([a-zA-Z0-9_]+:[a-zA-Z0-9_]+)\s*\(");
        if (m.Success && MethodReturnType.TryGetValue(m.Groups[1].Value, out var snapType))
            return snapType;
        return string.Empty;
    }

    public static void OpenColorPickerForEditor(TextEditor editor)
    {
        string? initialHex = null;
        if (!string.IsNullOrWhiteSpace(editor.SelectedText) && editor.SelectedText.Contains('#'))
            initialHex = editor.SelectedText;
        var dlg = new ColorPickerDialog(initialHex) { Owner = Application.Current.MainWindow };
        if (dlg.ShowDialog() == true)
        {
            if (editor.SelectionLength > 0)
                editor.SelectedText = dlg.FormattedResult;
            else
                editor.Document.Insert(editor.CaretOffset, dlg.FormattedResult);
        }
    }

    public static void ApplySettings(TextEditor editor, StudioSettings s)
    {
        editor.FontSize = Math.Clamp(s.EditorFontSize, 10, 24);
        editor.FontFamily = new FontFamily(string.IsNullOrWhiteSpace(s.EditorFontFamily) ? "Cascadia Code" : s.EditorFontFamily);
        editor.ShowLineNumbers = s.ShowLineNumbers;
        editor.WordWrap = s.WordWrap;
        editor.Options.HighlightCurrentLine = s.HighlightCurrentLine;
        editor.Options.IndentationSize = s.EditorTabSize is 2 or 4 ? s.EditorTabSize : 4;
        editor.Options.ConvertTabsToSpaces = true;

        var (bg, fg, lineBg) = s.EditorTheme switch
        {
            "VS Code Dark+" => ("#1E1E1E", "#D4D4D4", "#2A2D2E"),
            "Monokai" => ("#272822", "#F8F8F2", "#3E3D32"),
            _ => ("#1B1D22", "#D4D4D4", "#22252C"),
        };
        editor.Background = (Brush)new BrushConverter().ConvertFromString(bg)!;
        editor.Foreground = (Brush)new BrushConverter().ConvertFromString(fg)!;
        editor.TextArea.TextView.CurrentLineBackground = (Brush)new BrushConverter().ConvertFromString(lineBg)!;
    }

    private static string GetIdentifierChainBeforeCaret(TextDocument doc, int dotOffset)
    {
        int i = dotOffset - 1;
        while (i >= 0 && (char.IsLetterOrDigit(doc.GetCharAt(i)) || doc.GetCharAt(i) is '_' or '.'))
            i--;
        int start = i + 1;
        return start < dotOffset ? doc.GetText(start, dotOffset - start) : string.Empty;
    }

    private static int FindWordStart(TextDocument doc, int caretOffset)
    {
        int i = caretOffset - 1;
        while (i >= 0 && (char.IsLetterOrDigit(doc.GetCharAt(i)) || doc.GetCharAt(i) is '_' or '.'))
            i--;
        return i + 1;
    }

    [GeneratedRegex(@"^export\s+type\s+([A-Za-z0-9_]+)\s*=\s*\{$")]
    private static partial Regex SnapshotDeclRegex();

    [GeneratedRegex(@"^([a-zA-Z_][a-zA-Z0-9_]*):\s*\{$")]
    private static partial Regex NamespaceDeclRegex();

    [GeneratedRegex(@"^([a-zA-Z_][a-zA-Z0-9_]*):\s*\(([^)]*)\)")]
    private static partial Regex MethodDeclRegex();

    [GeneratedRegex(@"^([a-zA-Z_][a-zA-Z0-9_]*):\s*([^,;]+),?$")]
    private static partial Regex PropDeclRegex();

    [GeneratedRegex(@"GameGlobals:(?:Get|Set|Restore|Watch)\(\s*""([^""]+)""\s*,\s*""$")]
    private static partial Regex GlobalSecondArgRegex();
}
