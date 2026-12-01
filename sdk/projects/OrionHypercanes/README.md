# OrionHypercanes (`orion_hypercanes`)

- **Version:** `1.0.0` | **API:** `@orion/v1`
- **Permissions:** None (fully sandboxed)

## Overview
Dynamic planetary weather & hypercane storm system for No Man's Sky: escalates storm intensity, cloud cover, and wind/audio feedback smoothly based on planet biome and storm telemetry.

## How It Works
1. **State & Persistence (`src/main.luau`)**:
   - Loads user settings via `orion.storage.load(...)` and registers a shared service via `orion.services.register(...)`.
2. **Telemetry & Storm Escalation (`stepLifecycleAndTelemetry`)**:
   - Polls on a budgeted interval via `orion.scheduler.every(...)`.
   - Reads `orion.player.get()`, `orion.environment.get()`, and `orion.environment.getBiome()` to determine whether the player is on a planet and compute storm category (`computeCategory`).
   - Smoothly interpolates storm parameters with `orion.math.lerp(...)` and applies live weather globals via `orion.globals.set(...)` (e.g. `sky.ForceStormStrength`, `sky.MaxStormCloudCover`).
3. **HUD & Audio**:
   - `refreshHud()` updates the storm category/status HUD and `Mod.onUnload()` stops active audio (`orion.audio.stop(...)`) and restores modified globals.

## `@orion/v1` APIs Used
- `orion.environment.get`, `orion.environment.getBiome`, `orion.player.get`
- `orion.globals.set`, `orion.math.lerp`, `orion.audio.stop`
- `orion.scheduler.every`, `orion.input.bindHotkey`, `orion.services.register`, `orion.storage.load`, `orion.storage.save`

## Build & Install
```bat
orion.bat build sdk\projects\OrionHypercanes
orion.bat build sdk\projects\OrionHypercanes --out orionhypercanes.orionmod
orion.bat install orionhypercanes.orionmod
```
