# Orion Runtime & Platform Compatibility Matrix

> Single source of truth: [`version.json`](../version.json) (Orion `5.0.1`, API `@orion/v1` `1.0.0`, target `NMS 7.x` / `build_6B06F3B5`, validated `2026-12-01`).

This matrix separates **automated CI/headless verification** from **live in-game No Man's Sky validation**. Entries marked *Pending Manual* have not yet been executed inside a live session for that store/environment.

## 1. Platform & Store Validation

| Store / Environment | NMS Target / Build ID | Orion Version | DLL Init | Luau Init | Memory Read | UI / Overlay | Vulkan Hooks | Mod Load / Unload | Post-Update | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| **Windows x64 / Steam** | `7.x` (`build_6B06F3B5`) | `5.0.1` | Verified (Live) | Verified (Live + Headless) | Verified (Live + Reflect + SEH) | Verified (Live + Headless) | Verified (Live + Smoke) | Verified (Live + Headless) | Verified (`OrionReflect` + RTTI/VTable) | **Primary Supported** |
| **Windows x64 / GOG** | `7.x` (—) | `5.0.1` | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | **Needs Live Validation** |
| **Windows x64 / Xbox Game Pass** | `7.x` (—) | `5.0.1` | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | **Needs Live Validation** |
| **Linux / SteamOS (Proton)** | `7.x` (—) | `5.0.1` | Simulated (`--platform proton`) | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | **Experimental / Needs Live** |

## 2. Mod Categories (K2)

Orion strictly separates mods into three independent categories so players and authors know runtime dependencies upfront:

1. **Data-Only (Zero Runtime):** Standard `GAMEDATA/MODS` `.pak` or loose `.EXML`/`.MBIN` mods. Requires **no** `OrionCore.dll`.
2. **Orion Luau (Requires OrionCore):** `.orionmod` bytecode mods executed by `OrionCore.dll`'s embedded Luau VM.
3. **Hybrid (Data + OrionCore):** Combines `GAMEDATA/MODS` assets/patches with `.orionmod` Luau scripting.
