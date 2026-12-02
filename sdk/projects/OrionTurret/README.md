# OrionTurret (`orion_turret`)

- **Version:** `2.1.0` | **API:** `@orion/v1` (`--!strict`, `--!native` codegen)
- **Permissions:** None (fully sandboxed)
- **Orion Studio:** Configured with `project.orionproj`, `.luaurc`, and `.orion/orion.v1.d.luau`

## Overview
Automated anti-air / perimeter defense turret mod for No Man's Sky using the `@orion/v1` Service-Oriented API. Computes real-time yaw/pitch aim solutions and 4-round AA burst fire cadence within 120m, with persisted configuration via `SaveService` and an optional Vulkan 2D HUD overlay via `HudService`.

## How It Works
1. **Lifecycle & Persistence (`Mod.onBoot` / `Mod.onUnload` in `src/main.luau`)**:
   - Loads saved targeting mode, shot counter, and HUD state via `SaveService:Read(...)` and persists changes via `SaveService:Write(...)`.
   - Cleans up all `OrionConnection`s, hides the HUD overlay, flushes pending state, and calls `nms:Shutdown()` in `Mod.onUnload()`.
2. **Targeting & Burst Fire Loop (`RunService.Heartbeat`)**:
   - Queries nearby targets via `World:GetNearbyEntities(...)` according to the active mode (`SENTINELS_AND_HOSTILES`, `SENTINELS_ONLY`, `ALL_CREATURES`, `STANDBY`).
   - Uses `Player:GetPosition()` and `computeAim(...)` to calculate yaw/pitch within 120m, applies damage via `World:DamageEntity(...)`, and triggers `SoundService:PlayNativeSFX("TURRET_AA_BURST", 0)`.
3. **Tactical HUD (`RunService.RenderStepped` + `HudService`)**:
   - Renders a lightweight Vulkan 2D overlay with current mode, aim solution, shot counter, and target status.

## Controls
- **`F7`**: Cycle targeting mode (`SENTINELS_AND_HOSTILES` → `SENTINELS_ONLY` → `ALL_CREATURES` → `STANDBY`)
- **`F8`**: Toggle Tactical Turret HUD overlay
- **`F9`**: Field-deploy an `ATLAS_TURRET` 3D unit at player position (in addition to building `_ATLAS_TURRET` in the Base Building menu via `assets/models/`)

## Build & Install
Using **Orion Studio** (`studio\dist\OrionStudio.exe`) or the CLI:
```bat
orion check sdk\projects\OrionTurret
orion build sdk\projects\OrionTurret
orion install sdk\projects\OrionTurret
```
