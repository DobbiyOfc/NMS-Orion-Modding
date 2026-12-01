# ActiveProbeMod (`active_probe_mod`)

- **Version:** `1.0.0` | **API:** `@orion/v1`
- **Permissions:** None (fully sandboxed)

## Overview
Interactive RTTI / memory prober mod for inspecting and tagging live No Man's Sky engine structures during development.

## How It Works
1. **Boot (`Mod.onBoot` in `src/main.luau`)**:
   - Binds `F10` via `orion.input.bindHotkey(orion.input.Keys.F10, ...)` to query `orion.prober.confirmed()`, tag discovered targets with `orion.prober.setTag(...)`, and persist probe snapshots using `orion.storage.save(...)`.
2. **Unload (`Mod.onUnload`)**:
   - Calls `orion.prober.detachAll()` to cleanly detach all active probes without leaving hooks behind.

## `@orion/v1` APIs Used
- `orion.prober.confirmed`, `orion.prober.setTag`, `orion.prober.detachAll`
- `orion.input.bindHotkey`, `orion.input.Keys`
- `orion.storage.save`, `orion.runtime.log`

## Build & Install
```bat
orion.bat build sdk\projects\ActiveProbeMod
orion.bat build sdk\projects\ActiveProbeMod --out activeprobemod.orionmod
orion.bat install activeprobemod.orionmod
```
