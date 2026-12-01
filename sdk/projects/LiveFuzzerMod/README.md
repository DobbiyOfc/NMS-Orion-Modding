# LiveFuzzerMod (`live_fuzzer_mod`)

- **Version:** `1.0.0` | **API:** `@orion/v1`
- **Permissions:** None (fully sandboxed)

## Overview
Runtime diagnostics and API fuzzing/inspection mod that verifies `@orion/v1` namespaces, event queue health, Vulkan overlay stats, and RTTI summary in-game.

## How It Works
1. **Boot (`Mod.onBoot` in `src/main.luau`)**:
   - Logs boot status and binds `F11` via `orion.input.bindHotkey(orion.input.Keys.F11, ...)`.
   - When `F11` is pressed, runs `orion.inspect.selftest()`, `orion.inspect.namespaces()`, `orion.inspect.eventQueueStats()`, `orion.inspect.overlayStats()`, and `orion.rtti.summary()`, saving the report to `orion.storage.save(...)`.

## `@orion/v1` APIs Used
- `orion.inspect.selftest`, `orion.inspect.namespaces`, `orion.inspect.eventQueueStats`, `orion.inspect.overlayStats`
- `orion.rtti.summary`, `orion.input.bindHotkey`, `orion.storage.save`, `orion.runtime.log`

## Build & Install
```bat
orion.bat build sdk\projects\LiveFuzzerMod
orion.bat build sdk\projects\LiveFuzzerMod --out livefuzzermod.orionmod
orion.bat install livefuzzermod.orionmod
```
