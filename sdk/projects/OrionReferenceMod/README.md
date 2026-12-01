# OrionReferenceMod (`orion_reference_mod`)

- **Version:** `5.0.0` | **API:** `@orion/v1` (`--!native` codegen)
- **Permissions:** None (fully sandboxed)

## Overview
Reference showcase mod demonstrating Player, Environment, Universe, UI Observer, Event System 2.0 (`LOCATION_CHANGED`), and an interactive world machine token (`REF_MACHINE`).

## How It Works
1. **Boot & Events (`Mod.onBoot` in `src/main.luau`)**:
   - Registers an interactive world token (`REF_MACHINE`) using `orion.world.registerInteractToken(...)`.
   - Subscribes to engine events (`UI_OPEN`, `LOCATION_CHANGED`, `WORLD_INTERACT`) via `orion.events.on(...)` — e.g. awarding nanites via `orion.player.awardNanites(...)` when interacting with `REF_MACHINE`.
2. **Budgeted Polling**:
   - Uses `orion.scheduler.every(...)` to periodically sample `orion.player.get()` and `orion.universe.get()`, saving snapshots via `orion.storage.save(...)` and logging location/UI transitions with `orion.runtime.log(...)`.

## `@orion/v1` APIs Used
- `orion.player.get`, `orion.player.awardNanites`, `orion.universe.get`
- `orion.events.on`, `orion.world.registerInteractToken`
- `orion.scheduler.every`, `orion.storage.save`, `orion.runtime.log`

## Build & Install
```bat
orion.bat build sdk\projects\OrionReferenceMod
orion.bat build sdk\projects\OrionReferenceMod --out orionreferencemod.orionmod
orion.bat install orionreferencemod.orionmod
```
