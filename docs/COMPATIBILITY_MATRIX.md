# Orion Runtime & Platform Compatibility Matrix

This matrix separates **automated CI/headless verification** from **live in-game No Man's Sky validation** (K1). Entries marked *Pending Manual* have not yet been executed inside a live session for that store/environment.

## 1. Platform & Store Validation

| Store / Environment | NMS Build ID | Runtime Version | DLL Init | Luau Init | Memory Read | UI Hooks | Vulkan Hooks | Mod Load | Mod Unload | Post-Update | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Windows x64 / Steam** | `build_6B06F3B5` | `5.5.0` | Verified (Local Env) | Verified (Headless + Local Env) | Verified (Reflect + SEH) | Verified (Headless) | Verified (Hook Smoke) | Verified (Headless) | Verified (Headless) | Verified (`OrionReflect`) | **Primary Supported** |
| **Windows x64 / GOG** | — | `5.5.0` | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | **Needs Live Validation** |
| **Windows x64 / Xbox Game Pass** | — | `5.5.0` | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | **Needs Live Validation** |
| **Linux / SteamOS (Proton)** | — | `5.5.0` | Simulated (`--platform proton` installer) | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | Pending Manual | **Experimental / Needs Live** |

## 2. Mod Categories (K2)

Orion strictly separates mods into three independent categories so players and authors know runtime dependencies upfront:

1. **Data-Only (Zero Runtime):** Standard `GAMEDATA/MODS` `.pak` or loose `.EXML`/`.MBIN` mods. Requires **no** `OrionCore.dll`.
2. **Orion Luau (Requires OrionCore):** `.orionmod` bytecode mods executed by `OrionCore.dll`'s embedded Luau VM.
3. **Hybrid (Data + OrionCore):** Combines `GAMEDATA/MODS` assets/patches with `.orionmod` Luau scripting.
