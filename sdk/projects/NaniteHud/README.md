# NaniteHud (`nanite_hud`)

- **Version:** `1.0.0` | **API:** `@orion/v1` (`--!native` codegen)
- **Permissions:** None (fully sandboxed)

## Overview
Pilot HUD mod demonstrating event-driven native NGUI layers (`UI/HUD/NANITE_TERMINAL.MBIN`), budgeted interval polling, distributed async tasks, capability negotiation, and isolated per-mod persistence.

## How It Works
1. **Capability & Storage (`src/main.luau`)**:
   - Checks `orion.capabilities.has(...)` before calling optional features and loads saved state via `orion.storage.load(...)`.
2. **Native UI Layer**:
   - Registers `UI/HUD/NANITE_TERMINAL.MBIN` using `orion.ui.registerLayer(...)`, updates text fields with `orion.ui.setText(...)`, toggles visibility with `orion.ui.setVisible(...)`, and binds interactive buttons via `orion.ui.bindButton(...)` (e.g. awarding nanites via `orion.game.awardNanites(...)`).
3. **Budgeted Async & Polling**:
   - Uses `orion.scheduler.every(...)` for low-overhead telemetry polling (`orion.game.getTelemetry()`) and `orion.scheduler.spawn(...)` + `orion.scheduler.yield()` for multi-frame async work.
   - Emits custom events via `orion.events.emit(...)` and persists state on change/unload.

## `@orion/v1` APIs Used
- `orion.ui.registerLayer`, `orion.ui.setText`, `orion.ui.setVisible`, `orion.ui.bindButton`
- `orion.scheduler.every`, `orion.scheduler.spawn`, `orion.scheduler.yield`
- `orion.game.getTelemetry`, `orion.game.awardNanites`, `orion.capabilities.has`, `orion.events.emit`, `orion.storage.load`, `orion.storage.save`

## Build & Install
```bat
orion.bat build sdk\projects\NaniteHud
orion.bat build sdk\projects\NaniteHud --out nanitehud.orionmod
orion.bat install nanitehud.orionmod
```
