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
        ["orion.game.getPlayer"] = "PlayerSnapshot",
        ["orion.player.get"] = "PlayerSnapshot",
        ["orion.player.getCombat"] = "CombatSnapshot",
        ["orion.game.getTelemetry"] = "TelemetrySnapshot",
        ["orion.environment.get"] = "TelemetrySnapshot",
        ["orion.environment.getBiome"] = "BiomeSnapshot",
        ["orion.universe.get"] = "UniverseSnapshot",
        ["orion.world.get"] = "WorldSnapshot",
    };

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
            new("GetService", "(serviceName: string) -> Service", "Retrieve an @orion/v2 NMS service (Exosuit, Starship, Exocraft, World, Environment, HudService, ...)"),
            new("ListServices", "() -> { string }", "List all available @orion/v2 services"),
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
        ["orion"] =
        [
            new("audio", "namespace", "Audio playback, Wwise mute & low-pass muffle", CompletionKind.Namespace),
            new("events", "namespace", "Frame ticks, input hooks & cross-mod events", CompletionKind.Namespace),
            new("game", "namespace", "Live player & planet telemetry", CompletionKind.Namespace),
            new("player", "namespace", "Player stats, health, shield & currencies", CompletionKind.Namespace),
            new("environment", "namespace", "Temperature, toxicity, radiation, storm & biome", CompletionKind.Namespace),
            new("universe", "namespace", "Galactic coordinates & 12-glyph portal address", CompletionKind.Namespace),
            new("world", "namespace", "World load state & [E] interact tokens", CompletionKind.Namespace),
            new("ui", "namespace", "Native NGUI layers & button bindings", CompletionKind.Namespace),
            new("hud", "namespace", "On-screen HUD toast notifications", CompletionKind.Namespace),
            new("overlay", "namespace", "Immediate-mode 2D Vulkan overlay", CompletionKind.Namespace),
            new("globals", "namespace", "Read/write live NMS Gc*Globals structs", CompletionKind.Namespace),
            new("domains", "namespace", "Curated NMS live gameplay recipes", CompletionKind.Namespace),
            new("shaders", "namespace", "Vulkan SPIR-V post-process shaders", CompletionKind.Namespace),
            new("storage", "namespace", "Persistent per-mod key-value storage", CompletionKind.Namespace),
            new("services", "namespace", "Cross-mod sandboxed RPC", CompletionKind.Namespace),
            new("assets", "namespace", "Read files bundled inside .orionmod", CompletionKind.Namespace),
            new("runtime", "namespace", "Logging & runtime diagnostics", CompletionKind.Namespace),
        ],
        ["orion.audio"] =
        [
            new("playAsset", "(relPath, volume?, loop?) -> number", "Play bundled audio asset from mod"),
            new("play", "(path, volume?, loop?) -> number", "Play audio file from disk"),
            new("play3D", "(path, x, y, z, volume?, loop?) -> number", "Play spatialized 3D audio"),
            new("stop", "(soundId) -> ()", "Stop active sound"),
            new("setVolume", "(soundId, volume) -> boolean", "Set sound volume (0..1)"),
            new("isPlaying", "(soundId) -> boolean", "Check if sound is still playing"),
            new("muteVanillaMusic", "(mute: boolean) -> boolean", "Mute/unmute vanilla NMS Wwise BGM"),
            new("setMuffle", "(amount: number) -> boolean", "Set low-pass UI muffle (0..1)"),
            new("playNativeSFX", "(eventName, gameObjId?) -> number", "Trigger native NMS Wwise SFX"),
        ],
        ["orion.events"] =
        [
            new("onFrame", "(fn: (dt: number) -> ())", "Run callback every frame"),
            new("on", "(eventName: string, fn: (payload) -> ())", "Subscribe to an Orion/NMS event"),
            new("emit", "(eventName: string, payload?)", "Emit a cross-mod event"),
        ],
        ["orion.game"] =
        [
            new("getPlayer", "() -> PlayerSnapshot", "Read live player snapshot"),
            new("getTelemetry", "() -> TelemetrySnapshot", "Read live planet/weather telemetry"),
        ],
        ["orion.player"] =
        [
            new("get", "() -> PlayerSnapshot", "Read live player health, shield & currencies"),
            new("getCombat", "() -> CombatSnapshot", "Read combat & sentinel wanted level"),
            new("awardUnits", "(amount: number) -> boolean", "Award Units via native cGcPlayerState::AwardUnits"),
            new("awardNanites", "(amount: number) -> boolean", "Award Nanites via native cGcPlayerState::AwardNanites"),
            new("setHealth", "(value: number) -> boolean", "Write player health safely"),
            new("setShield", "(value: number) -> boolean", "Write player shield safely"),
        ],
        ["orion.environment"] =
        [
            new("get", "() -> TelemetrySnapshot", "Read temperature, toxicity, radiation & storm"),
            new("getBiome", "() -> BiomeSnapshot", "Read current planet GcBiomeType & subBiomeId"),
        ],
        ["orion.universe"] =
        [
            new("get", "() -> UniverseSnapshot", "Read galaxy, portal address & voxel coords"),
        ],
        ["orion.world"] =
        [
            new("get", "() -> WorldSnapshot", "Read current system, planet & biome"),
            new("registerInteractToken", "(tag, token) -> ()", "Register world [E] interact trigger"),
        ],
        ["orion.ui"] =
        [
            new("registerLayer", "(name, mbinPath, opts?) -> boolean", "Register a native NGUI layer"),
            new("setVisible", "(name, visible: boolean) -> ()", "Show or hide a registered layer"),
            new("setText", "(layer, elementId, text) -> ()", "Update text on an NGUI element"),
            new("bindButton", "(layer, elementId, cb) -> ()", "Bind click callback to NGUI button"),
        ],
        ["orion.hud"] =
        [
            new("toast", "(message: string, durationSec?) -> ()", "Show a HUD toast notification"),
        ],
        ["orion.globals"] =
        [
            new("get", "(globalClass, fieldName) -> any", "Read a live NMS Gc*Globals field"),
            new("set", "(globalClass, fieldName, value) -> boolean", "Write a live NMS Gc*Globals field"),
            new("restore", "(globalClass, fieldName) -> boolean", "Restore original NMS global value"),
            new("search", "(query, limit?) -> table", "Search live NMS globals by keyword"),
        ],
        ["orion.domains"] =
        [
            new("recipe", "(name, enabled?, arg?) -> boolean", "Apply a curated NMS gameplay recipe"),
            new("list", "() -> { string }", "List available domain recipes"),
        ],
        ["orion.shaders"] =
        [
            new("load", "(relSpvPath: string) -> boolean", "Load Vulkan SPIR-V fragment shader"),
            new("setUniform", "(name: string, value: number) -> boolean", "Update shader uniform live"),
        ],
        ["orion.storage"] =
        [
            new("get", "(key: string, defaultVal?) -> any", "Read persisted value"),
            new("set", "(key: string, value: any) -> ()", "Save persisted value"),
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
        if (!_sdkLoaded)
        {
            _sdkLoaded = true;
            var dLuau = Path.Combine(sdkRoot, "sdk", "luau", "types", "orion.v1.d.luau");
            if (File.Exists(dLuau))
            {
                try
                {
                    var lines = File.ReadAllLines(dLuau);
                    string? curNs = null;
                    string? curSnap = null;
                    foreach (var raw in lines)
                    {
                        var line = raw.Trim();
                        var snapMatch = SnapshotDeclRegex().Match(line);
                        if (snapMatch.Success)
                        {
                            curSnap = snapMatch.Groups[1].Value;
                            SnapshotTypes.TryAdd(curSnap, []);
                            continue;
                        }
                        var nsMatch = NamespaceDeclRegex().Match(line);
                        if (nsMatch.Success)
                        {
                            curNs = "orion." + nsMatch.Groups[1].Value;
                            ApiByNamespace.TryAdd(curNs, []);
                            continue;
                        }
                        if (line.StartsWith("}"))
                        {
                            curNs = null;
                            curSnap = null;
                            continue;
                        }
                        if (curNs is not null)
                        {
                            var fnMatch = MethodDeclRegex().Match(line);
                            if (fnMatch.Success)
                            {
                                string name = fnMatch.Groups[1].Value;
                                string sig = $"({fnMatch.Groups[2].Value})";
                                var list = ApiByNamespace[curNs];
                                if (!list.Any(x => x.Text == name))
                                    list.Add(new(name, sig, $"@orion/v1 {curNs}.{name}", CompletionKind.Method));
                            }
                        }
                        else if (curSnap is not null)
                        {
                            var propMatch = PropDeclRegex().Match(line);
                            if (propMatch.Success)
                            {
                                string pname = propMatch.Groups[1].Value;
                                string ptype = propMatch.Groups[2].Value.TrimEnd(',');
                                var list = SnapshotTypes[curSnap];
                                if (!list.Any(x => x.Text == pname))
                                    list.Add(new(pname, ptype, $"{curSnap}.{pname}: {ptype}", CompletionKind.Property));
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
            var webDoc = Path.Combine(sdkRoot, "docs", "WebDocApi", "index.html");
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
                // Local variable type inference (e.g. `local tel = orion.game.getTelemetry()` -> `tel.`)
                string inferredType = InferVariableType(editor.Text, prefix);
                if (!string.IsNullOrEmpty(inferredType) && SnapshotTypes.TryGetValue(inferredType, out var snapItems))
                {
                    ShowStyledCompletion(snapItems);
                    return;
                }
            }
            else if (e.Text == "\"")
            {
                // String literal context completion for NMS Globals, Events & Recipes!
                int lineStart = editor.Document.GetLineByOffset(editor.CaretOffset).Offset;
                string before = editor.Document.GetText(lineStart, editor.CaretOffset - lineStart);

                if (before.Contains("orion.events.on(", StringComparison.Ordinal) || before.Contains("orion.events.emit(", StringComparison.Ordinal))
                {
                    ShowStyledCompletion(NmsEvents.Select(ev => new OrionCompletionItem(ev.Name, "NMS Event", ev.Desc, CompletionKind.NmsEvent)));
                }
                else if (before.Contains("orion.domains.recipe(", StringComparison.Ordinal))
                {
                    ShowStyledCompletion(NmsRecipes.Select(r => new OrionCompletionItem(r.Recipe, "Recipe", r.Desc, CompletionKind.NmsGlobal)));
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
                    if (before.Contains("orion.globals.get(", StringComparison.Ordinal) ||
                        before.Contains("orion.globals.set(", StringComparison.Ordinal) ||
                        before.Contains("orion.globals.restore(", StringComparison.Ordinal))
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
        list.Add(new("orion", "namespace", "Orion @orion/v1 root API", CompletionKind.Namespace));
        foreach (var it in ApiByNamespace["orion"])
            list.Add(new($"orion.{it.Text}", it.SignatureHint, it.Description.ToString() ?? "", CompletionKind.Namespace));
        list.Add(new("math", "stdlib", "Luau math library", CompletionKind.Namespace));
        list.Add(new("string", "stdlib", "Luau string library", CompletionKind.Namespace));
        list.Add(new("table", "stdlib", "Luau table library", CompletionKind.Namespace));
        return list;
    }

    private static string InferVariableType(string fullCode, string varName)
    {
        if (string.IsNullOrWhiteSpace(varName)) return string.Empty;
        var m = Regex.Match(fullCode, $@"local\s+{Regex.Escape(varName)}\s*=\s*(orion\.[a-zA-Z0-9_\.]+)\s*\(");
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

    [GeneratedRegex(@"orion\.globals\.(?:get|set|restore)\(\s*""([^""]+)""\s*,\s*""$")]
    private static partial Regex GlobalSecondArgRegex();
}
