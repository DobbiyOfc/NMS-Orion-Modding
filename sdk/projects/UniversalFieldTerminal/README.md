# UniversalFieldTerminal (`universal_field_terminal`)

- **Version:** `1.0.0` | **API:** `@orion/v1` (`--!native` codegen)
- **Permissions:** None (fully sandboxed)

## Overview
In-game multi-tab Universal Field Terminal HUD allowing players to inspect live telemetry, diagnostics, and execute field actions via native NGUI buttons.

## How It Works
1. **Native NGUI Layer & Tabs (`src/main.luau`)**:
   - Registers the terminal NGUI layer via `orion.ui.registerLayer(...)` and toggles it with `setTerminalVisible(...)` / `orion.ui.setVisible(...)` (bound to hotkey and `orion.world.registerInteractToken(...)`).
   - `switchTab(...)` toggles tab visibility (`orion.ui.setElementVisible`) and active button prefixes (`orion.ui.setActiveButtonPrefix`), binding buttons with `orion.ui.bindButton(...)`.
2. **Live Telemetry Sync (`syncUI`)**:
   - Uses `orion.scheduler.every(...)` and `orion.scheduler.spawn(...)` + `orion.scheduler.yield()` to update progress bars (`orion.ui.setElementWidth`) and text (`orion.ui.setText`) from `orion.game.getTelemetry()` and `orion.game.getDiagnostics()`.
   - Reacts to engine events via `orion.events.on(...)`, emits custom events via `orion.events.emit(...)`, and persists terminal state via `orion.storage.load` / `save`.

## `@orion/v1` APIs Used
- `orion.ui.registerLayer`, `orion.ui.setVisible`, `orion.ui.setElementVisible`, `orion.ui.setElementWidth`, `orion.ui.setText`, `orion.ui.bindButton`, `orion.ui.setActiveButtonPrefix`
- `orion.scheduler.every`, `orion.scheduler.spawn`, `orion.scheduler.yield`
- `orion.game.getTelemetry`, `orion.game.getDiagnostics`, `orion.events.on`, `orion.events.emit`, `orion.world.registerInteractToken`, `orion.storage.load`, `orion.storage.save`

## Build & Install
```bat
orion.bat build sdk\projects\UniversalFieldTerminal
orion.bat build sdk\projects\UniversalFieldTerminal --out universalfieldterminal.orionmod
orion.bat install universalfieldterminal.orionmod
```
