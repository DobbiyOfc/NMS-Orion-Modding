# OrionLiveDeltaShowcase (`orion_live_delta_showcase`)

- **Version:** `1.0.0` | **API:** `@orion/v1`
- **Permissions:** None (fully sandboxed)

## Overview
Demonstrates reading embedded data-delta assets from a `.orionmod` package and reacting to live engine events.

## How It Works
1. **Asset Inspection (`src/main.luau`)**:
   - Checks `orion.assets.exists(...)` and reads embedded files from `assets/` via `orion.assets.readBytes(...)`.
2. **Runtime Info & Events**:
   - Queries runtime contract metadata via `orion.runtime.info()` and subscribes to engine events with `orion.events.on(...)`, logging results via `orion.runtime.log(...)`.

## `@orion/v1` APIs Used
- `orion.assets.exists`, `orion.assets.readBytes`
- `orion.events.on`, `orion.runtime.info`, `orion.runtime.log`

## Build & Install
```bat
orion.bat build sdk\projects\OrionLiveDeltaShowcase
orion.bat build sdk\projects\OrionLiveDeltaShowcase --out orionlivedeltashowcase.orionmod
orion.bat install orionlivedeltashowcase.orionmod
```
