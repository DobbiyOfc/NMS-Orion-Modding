# OrionTurret (`orion_turret`)

- **Version:** `2.0.0` | **API:** `@orion/v1` (`--!native` codegen)
- **Permissions:** None (fully sandboxed)

## Overview
Automated anti-air / perimeter defense turret mod computing real-time yaw/pitch aim solutions and 4-round burst fire cadence within 120m, with persisted mode & shot counter via `orion.storage`.

## How It Works
1. **Persistence & Hotkey (`Mod.onBoot` in `src/main.luau`)**:
   - Loads saved targeting mode and shot counter via `orion.storage.load(...)`.
   - Binds `F7` via `orion.input.bindHotkey(orion.input.Keys.F7, ...)` to cycle targeting modes (`SENTINELS_AND_HOSTILES` → `SENTINELS_ONLY` → `ALL_CREATURES` → `STANDBY`) and persist with `orion.storage.save(...)`.
2. **Aim & Burst Fire Loop (`orion.scheduler.onFrame`)**:
   - `computeAim` calculates target yaw/pitch and range within 120m.
   - Fires 4-round bursts, playing native Wwise SFX via `orion.audio.playNativeSFX(...)` and emitting turret events via `orion.events.emit(...)`.
   - Subscribes to combat/world events with `orion.events.on(...)`.

## Controls
- **`F7`**: Cycle targeting mode

## Build & Install
```bat
orion.bat build sdk\projects\OrionTurret
orion.bat build sdk\projects\OrionTurret --out orionturret.orionmod
orion.bat install orionturret.orionmod
```
