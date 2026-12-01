# OrionCelShadingPro (`orion_cel_shading_pro`)

- **Version:** `2.0.0` | **API:** `@orion/v1`
- **Permissions:** None (fully sandboxed)

## Overview
Real-time Vulkan SPIR-V post-processing cel-shading mod with multiple presets (quantized lighting bands, edge ink outlines, halftone, and saturation tuning).

## How It Works
1. **Shader Hook & Embedded SPIR-V (`src/main.luau`)**:
   - Checks `orion.capabilities.has("shaders")` and installs the Vulkan shader hook via `orion.shaders.installHook()`.
   - Reads compiled `.spv` shader bytes from `assets/` using `orion.assets.readBytes(...)` and registers pipeline overrides with `orion.shaders.registerOverride(...)`.
2. **Preset Cycling & Service Exposure**:
   - `applyPreset(...)` switches between `ZeldaBotW`, `BorderlandsInk`, `SpiderVerseHalftone`, `AnimeCrisp`, and `Off`, persisting the active preset via `orion.storage.save(...)`.
   - Exposes a public service via `orion.services.register(...)` so other mods can query/change the cel-shading preset.
3. **Clean Unload (`Mod.onUnload`)**:
   - Removes shader overrides with `orion.shaders.removeOverride(...)`.

## Controls
- **`F6`**: Cycle Cel-Shading preset
- **`F9`**: Re-apply embedded SPIR-V Vulkan shader override

## Build & Install
```bat
orion.bat build sdk\projects\OrionCelShadingPro
orion.bat build sdk\projects\OrionCelShadingPro --out orioncelshadingpro.orionmod
orion.bat install orioncelshadingpro.orionmod
```
