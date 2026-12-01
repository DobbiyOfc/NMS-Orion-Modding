# Orion API v1 (`@orion/v1`) — Service-Oriented Modding API for No Man's Sky

`@orion/v1` is a built-in, service-oriented Luau API embedded directly inside `OrionCore.dll`. It is designed specifically for **No Man's Sky offline & single-player modding**, giving direct live-RAM property access to **34 NMS global singletons (5,241+ fields)** with automatic per-mod backup and rollback on unload.

> `@orion/v1` follows Semantic Versioning (`1.x` backward-compatible across `1.0`–`1.x.y`; see [VERSIONING.md](../VERSIONING.md)). Low-level bindings remain accessible via `nms.v1` and are classified by stability tier in [api-schema.json](../../api/api-schema.json).

---

## 1. Quick Start

```lua
--!strict
local nms = require("@orion/v1")
local Exosuit = nms:GetService("Exosuit")
local Starship = nms:GetService("Starship")
local TweenService = nms:GetService("TweenService")
local HudService = nms:GetService("HudService")

local Mod = {}

function Mod.onBoot()
    Exosuit.RunSpeed = 28
    Exosuit.WalkSpeed = 14
    Exosuit.JetpackMaxSpeed = 30
    Exosuit:EnableInfiniteSprint(true)
    Starship.HoverMaxSpeed = 140

    HudService:Notify("MyMod", "Speed & Flight boosted!", "success", 3.0)
end

function Mod.onUnload()
    -- Automatically restores all modified NMS globals to vanilla
    nms:Shutdown()
end

return Mod
```

---

## 2. Available Services (`nms:GetService(name)` or `nms.<Service>`)

| Service | Backing NMS Engine Layer | Highlights |
|---|---|---|
| `Player` | `cGcPlayerState` + `Transform` + `MultiTool` | `Units`, `Nanites`, `Quicksilver`, `Location`, `IsOnPlanet`, `IsInSpace`, `Teleport(vec3)`, `ApplyImpulse(vec3)`, `AwardUnits`, `AwardNanites` |
| `Exosuit` | `GcPlayerGlobals` (live RAM) | `RunSpeed`, `WalkSpeed`, `LowGRunSpeed`, `SwimSpeed`, `JetpackMaxSpeed`, `JetpackForce`, `JetpackFillRate`, `StaminaRate`, `MeleeDamageScale`, `InteractRange`, `ShieldRechargeRate`, `SetSpeedProfile(...)`, `EnableInfiniteSprint(bool)`, `EnableInfiniteJetpack(bool)` |
| `Starship` | `GcSpaceshipGlobals` + `orion.ship` | `HoverMaxSpeed`, `LandingMaxSpeed`, `PulseSpeed`, `CombatBoostMultiplier`, `TakeOffCost`, `TurnSpeed`, `DriftIntensity`, `SetFuel(...)`, `Summon()` |
| `Exocraft` | `GcVehicleGlobals` | `BoostSpeedMultiplier`, `BoostFuelRate`, `JumpCooldown`, `MechJetpackMaxSpeed`, `MechTurnSpeed`, `MiningLaserDamage`, `MiningLaserRadius` |
| `World` | `GcCameraGlobals`, `GcGameplayGlobals`, `GcGravityGunGlobals`, `Physics` | `World.Camera` (`FieldOfView`, `ThirdPersonFoV`, `PhotoModeMaxDistance`, `WorldToScreen`), `World.GravityGun`, `World.Scanner`, `Raycast`, `SpawnScene`, `SpawnActor`, `GetNearbyEntities`, `SetGravity` |
| `Environment` | `GcEnvironmentGlobals`, `GcGraphicsGlobals`, `Telemetry` | `ClockTime`, `SetStorm`, `ClearStorm`, `FreezeTime`, `SetFog`, `Exposure`, `Gamma`, `Saturation`, `Contrast`, `StormChanged`, `BiomeChanged`, `LocationChanged` |
| `HudService` | Vulkan 2D Overlay, `@orion/screen`, Notifications, NGUI | See Section 3 below for the exact UI pipelines that render in NMS |
| `SoundService` | `miniaudio` + Wwise mute/muffle + `GcAudioGlobals` | `PlayAsset`, `Play3D`, `PlayNativeSFX`, `MuteVanillaMusic`, `Muffle`, `PulseMusicEnabled` |
| `InputService` | Win32 Keyboard + XInput Gamepad + Action Blocker | `InputBegan`, `InputEnded`, `IsKeyDown`, `IsComboDown`, `BindAction`, `GetGamepadState`, `BlockGameAction` |
| `RunService` | Orion Budgeted Scheduler | `Heartbeat`, `RenderStepped`, `Stepped`, `BindToRenderStep`, `UnbindFromRenderStep`, `IsInWorld` |
| `TweenService` | Frame-driven property interpolator | `Create(target, TweenInfo.new(dur, style, dir), { Prop = goal })` -> `Play`, `Pause`, `Cancel`, `Completed` |
| `SaveService` | Save metadata + per-mod persistent storage | `GetMetadata()`, `GetActiveMission()`, `Read(key, default?)`, `Write(key, value)` |
| `ShaderService` | Vulkan SPIR-V uniform bank | `SetUniform`, `GetUniform`, `ClearUniforms`, `GetRenderTargetInfo` |
| `BuildingService` | `GcBuildingGlobals` + `orion.base` | `MaxPlanetBaseRadius`, `MinBaseRadius`, `MaxComplexityDensity`, `PowerlineSnapDistance`, `GetBases`, `PlacePart`, `RemovePart`, `GetPowerStats` |
| `UniverseService` | Galactic coordinates & combat | `Galaxy`, `GalaxyName`, `SystemId`, `PortalAddress`, `PlanetIndex`, `SetWantedLevel` |
| `InventoryService` | Exosuit / Ship / Freighter slots & recipes | `GetSlots`, `AddItem`, `RemoveItem`, `HasItem`, `UnlockRecipe`, `HasRecipe` |
| `CollectionService` | Tag registry | `AddTag`, `RemoveTag`, `HasTag`, `GetTagged`, `GetTagAddedSignal`, `GetTagRemovedSignal` |
| `Debris` | Lifetime manager | `AddItem(item, lifetimeSec)` — auto-calls `:Destroy()`, `:Disconnect()`, or `:Stop()` |
| `GameGlobals` | All 34 NMS singletons (5,241+ fields) | Dynamic proxy: `GameGlobals.gravitygun.PushPower = 999`, `ListDomains()`, `ListFields(domain)`, `Search(query)`, `GetDiff()`, `RestoreAll()` |

---

## 3. UI in No Man's Sky — What Actually Renders & How to Implement It

No Man's Sky has **two distinct UI pipelines**. Choosing the right one avoids silent failures:

### A. Vulkan Overlay UI (Zero `.MBIN` Required — Experimental)
Rendered directly onto the game's Vulkan swapchain by `OrionCore.dll`. Vulkan overlay rendering is supported on validated runtime configurations; compatibility may change after game or graphics-driver updates.

1. **Toast Notifications & 3D Waypoints:**
   ```lua
   HudService:Notify("Title", "Message", "success", 3.5)
   HudService:AddWaypoint("wp1", "Target", nms.Vector3.new(10, 2, 20), nms.Color3.fromHex("#38BDF8"))
   ```
2. **Immediate-Mode 2D HUD (every frame in `RunService.RenderStepped`):**
   ```lua
   HudService:SetOverlayVisible(true)
   RunService.RenderStepped:Connect(function()
       HudService:BeginFrame()
       HudService:DrawRect(32, 32, 280, 72, nms.Color3.fromHex("#13161E"):ToRGBA(0.88))
       HudService:DrawText(46, 52, "Speed: " .. tostring(Exosuit.RunSpeed), nms.Color3.fromHex("#38BDF8"), 1.0)
       HudService:EndFrame()
   end)
   ```
3. **Interactive Menus (Buttons, Sliders, Toggles, Tabs + NMS Cursor):**
   ```lua
   local screen = HudService:CreateScreen("my_menu", { interactive = true, cursorStyle = "nms_ring" })
   ```

### B. Native NGUI `.MBIN` Layers (Advanced — Requires a Compiled `.MBIN` Asset)
`HudService:RegisterNguiLayer(name, mbinPath)` hooks into Hello Games' native NGUI engine. **This requires a real compiled `.MBIN` layout file** shipped with the mod inside `GAMEDATA/MODS/<Mod>/UI/...`. If you do not ship a custom `.MBIN`, use the Vulkan Overlay pipeline (`CreateScreen` / `DrawRect` / `DrawText` / `Notify`) instead.

---

## 4. Signals, Tweens & Cleanup

- **Property Change Signals:** `Exosuit:GetPropertyChangedSignal("RunSpeed"):Connect(function(v) ... end)`
- **Smooth Tweens:** `TweenService:Create(Exosuit, nms.TweenInfo.new(0.35, nms.Enum.EasingStyle.Quad, nms.Enum.EasingDirection.Out), { RunSpeed = 42 }):Play()`
- **Safe Unload:** Always call `nms:Shutdown()` in `Mod.onUnload()` to restore every modified NMS global cleanly.

---

## 5. Stability Tiers & Service Metadata

Every service and low-level namespace is classified in [`api/api-schema.json`](../../api/api-schema.json) across three tiers:

- **Tier 1 — `stable`:** Default APIs (`RunService`, `TweenService`, `SaveService`, `InputService`, `SoundService`, `CollectionService`, `Debris`, `Exosuit`, `Starship`, `Exocraft`, `Player`).
- **Tier 2 — `experimental`:** Opt-in / subject to validation after NMS or GPU driver updates (`HudService`, `ShaderService`, `World`, `Environment`, `BuildingService`, `UniverseService`, `InventoryService`, `GameGlobals`).
- **Tier 3 — `unsafe`:** Privileged capabilities requiring explicit Mod Guard approval (`orion.prober`, `orion.unsafe` with `unsafe.memory`, `unsafe.hooks`, `native.extension`).

| Service | Tier | Required Permission | Validation Level | NMS Compat |
|---|---|---|---|---|
| `Player`, `Exosuit`, `Starship`, `Exocraft` | `stable` | None (auto-rollback on unload) | Headless + Reflect | NMS 7.x |
| `RunService`, `TweenService`, `SaveService`, `InputService`, `SoundService`, `CollectionService`, `Debris` | `stable` | None | Headless | All / Windows x64 |
| `World`, `Environment`, `BuildingService`, `UniverseService`, `InventoryService`, `GameGlobals` | `experimental` | None | Headless + Reflect | NMS 7.x |
| `HudService`, `ShaderService` | `experimental` | None | Headless + Vulkan Smoke | NMS 7.x (Vulkan) |
| `orion.rtti` (`hookVTable`, `intercept`) / `orion.prober` | `unsafe` | `unsafe.hooks` | Headless + Native Tests | NMS 7.x |
| `orion.unsafe` / Native C++ Extensions | `unsafe` | `unsafe.memory` / `native.extension` | Headless + Native Tests | Windows x64 |
