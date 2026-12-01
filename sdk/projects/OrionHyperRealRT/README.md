# OrionHyperRealRT (`orion_hyperreal_rt`)

- **Version:** `1.2.0` | **API:** `@orion/v1` (`--!native` codegen)
- **Permissions:** None (fully sandboxed)

## Overview
Screen-space Vulkan post-processing shader suite (SSR, bloom, and filmic tonemapping overrides) with an interactive 1:1 native Hello Games NGUI settings menu and animated cursor/sliders.

## How It Works
1. **Modular Architecture**:
   - `src/main.luau`: Boots the mod, loads saved RT configuration (`orion.storage.load`), registers the NGUI settings menu, and manages live shader updates.
   - `src/shader_manifest.luau`: Declares the SPIR-V shader hashes and preset/config mappings.
   - `src/ui_layout.luau`: Defines the NGUI panel elements, positions, and interactive buttons/sliders.
2. **Live Vulkan Shader Pipeline (`applyShadersLive`)**:
   - Installs the Vulkan hook via `orion.shaders.installHook()`, reads `.spv` binaries with `orion.assets.readBytes(...)`, and applies/removes overrides via `orion.shaders.registerOverride` / `removeOverride`.
3. **Native NGUI Menu (`refreshUI`)**:
   - Animates UI elements with `orion.ui.animateElementPos(...)`, handles per-frame input in `orion.scheduler.onFrame(...)`, and exposes a service via `orion.services.register(...)`.

## `@orion/v1` APIs Used
- `orion.shaders.installHook`, `orion.shaders.registerOverride`, `orion.shaders.removeOverride`, `orion.assets.readBytes`
- `orion.ui.animateElementPos`, `orion.input.bindHotkey`, `orion.scheduler.onFrame`
- `orion.game.getDiagnostics`, `orion.capabilities.has`, `orion.services.register`, `orion.storage.load`, `orion.storage.save`

## Build & Install
```bat
orion.bat build sdk\projects\OrionHyperRealRT
orion.bat build sdk\projects\OrionHyperRealRT --out orionhyperrealrt.orionmod
orion.bat install orionhyperrealrt.orionmod
```
