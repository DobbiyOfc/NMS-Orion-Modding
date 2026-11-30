# SuperSpeed_FlashMode (`superspeed_flashmode`)

- **Version:** `1.0.0` | **API:** `@orion/v1` (`--!strict` + `--!native` codegen)
- **Permissions:** None (fully sandboxed)

## Overview
Adds a "Flash Sprint" mode to No Man's Sky: holding **Shift** boosts ground run/walk speed and jetpack speed/recharge, and releasing **Shift** immediately restores the player's original speeds.

## How It Works
1. **Entrypoint (`src/main.luau`)**:
   - Imports `@orion/v1` and `./flash_sprint`.
   - `Mod.onBoot()` logs startup and delegates to `flash_sprint.onBoot()`.
   - `Mod.onUnload()` calls `flash_sprint.onUnload()` so speeds are always restored if the mod is unloaded or hot-reloaded.
2. **Sprint Controller (`src/flash_sprint.luau`)**:
   - Registers a `F8` hotkey via `orion.input.bindHotkey(orion.input.Keys.F8, ...)` to enable/disable the mod at runtime.
   - Registers a per-frame callback via `orion.scheduler.onFrame(onFrame)` that checks `orion.input.isKeyDown` for `VK_LSHIFT` (`0xA0`), `VK_RSHIFT` (`0xA1`), and `orion.input.Keys.SHIFT` (`0x10`).
   - On Shift press: calls `orion.player.setSpeed(48.0, 24.0, 28.0, 5.0)` (which updates `GcPlayerGlobals` fields `GroundRunSpeed`, `GroundWalkSpeed`, `JetpackMaxSpeed`, and `JetpackFillRate` in NMS RAM and backs up the original values).
   - On Shift release (or `F8` disable / `onUnload`): calls `orion.player.resetSpeed()` to restore the exact original values.

## `@orion/v1` APIs Used
- `orion.player.setSpeed`, `orion.player.resetSpeed`
- `orion.input.bindHotkey`, `orion.input.isKeyDown`, `orion.input.Keys`
- `orion.scheduler.onFrame`
- `orion.runtime.log`

## Controls
- **Hold `Shift`**: Activate SuperSpeed (`48.0` run, `24.0` walk, `28.0` jetpack)
- **`F8`**: Toggle SuperSpeed mod ON / OFF

## Build & Install
```bat
orion.bat check sdk\projects\SuperSpeed_FlashMode
orion.bat build sdk\projects\SuperSpeed_FlashMode
orion.bat install-mod mods\superspeed_flashmode.orionmod
```
