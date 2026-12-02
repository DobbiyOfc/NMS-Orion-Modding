# Changelog

All notable changes to **NMS Orion Modding** (`Orion Core`, `Orion SDK`, and `NMS Orion Studio`) are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

## [5.0.1] - 2026-12-01

### Added & Fixed
- **Luau Logging & `@orion/v1` Parity**:
  - Exposed `orion.runtime` (`log`, `info`, `getDomainHealth`, `getNativeTickCount`, `getModStats`) on `@orion/v1` (`OrionV1.luau`, `OrionBuiltin.h`) and routed global `print(...)` calls to `orion_luau.log`.
  - Fixed `Player`, `Exosuit`, `Starship`, `World`, `Environment`, and `UniverseService` bindings in `OrionV1.luau` to safely use `orion.player.get`, `orion.universe.get`, and `orion.environment.get` / `getBiome` (with `getSnapshot` aliases in `LuauRuntimeHost.cpp`).
- **Live Camera, MultiTool & Update-Safe RTTI/VTable Resolution**:
  - Added dynamic RTTI + constructor + VTable-instruction offset extraction in `OrionCore.cpp` for `cGcCameraManager`, `cGcPlayer`, and `cGcPlayerWeapon` (protecting internal struct offsets across game updates).
  - Wired live `GetCameraSnapshot`, `WorldToScreen`, `Player:GetPosition`/`GetVelocity`/`GetMultiTool`, `HudService` waypoints, and `SaveService:GetMetadata` in `LiveOrionApiV1.h`.
- **SDK Types & Diagnostics**:
  - Expanded `sdk/luau/types/orion.v1.d.luau` with full definitions for all 19 `@orion/v1` services for Orion Studio catalog & autocomplete.
  - Added `sdk/projects/ApiLoggerTest` for live chunked API probing and `runtime.log` / `print` verification in `test_luau_runtime.cpp`.

## [5.0.0] - 2026-11-27

### Added & Changed (Current Architecture)
- **Native C++17 + Embedded Luau VM Runtime (`runtime/`, `OrionCore.dll`)**:
  - Replaced the legacy v4.0 Python runtime host with an embedded, zero-Python **Luau VM** (`--!strict` bytecode, per-mod memory budget, `ModInterrupt` CPU watchdog, `luaL_sandbox`, and opt-in `orion.unsafe` / `native_extensions`).
  - Versioned public **`@orion/v1` Luau API** (`sdk/luau/types/orion.v1.d.luau`).
  - `winmm.dll` proxy auto-loader (`runtime/native/bootstrap/OrionWinmmProxy.cpp`) and 1-click player installer (`OrionModInstaller.exe`).
- **Offline SDK & Asset Toolchain (`sdk/`, `toolchain/`)**:
  - `orion_luauc.exe` offline Luau bytecode compiler & `.orionmod` packager.
  - `OrionPak` (HGPAK v2 `.pak` reader/writer), `OrionMBIN` (`.mbin`/`.mxml`), `OrionReflect` (offline `NMS.exe` metadata/AOB reflection), 3D/DDS/UI/shader pipelines, and save-backup helpers.
- **Optional Desktop IDE (`studio/` — NMS Orion Studio)**:
  - .NET 8 / WPF IDE with Luau/MXML editor, PCBANKS asset browser, 3D mesh/animation viewport, Shader Lab, MXML Delta Editor, Mod Guard, Save Editor, and isolated optional community bridges (AMUMSS, NMS.py, NMSDK, `orion_plugin.json`).
- **Split Licensing**:
  - `sdk/`, `runtime/`, `orion_core/`, `language/`, `toolchain/` licensed under **MIT** (`sdk/LICENSE`).
  - `studio/` (NMS Orion Studio) source-available under **PolyForm Noncommercial 1.0.0** (`studio/LICENSE`).

---

## [4.0.0] - 2026-11-25 *(Legacy Pre-Luau Python Runtime)*
- Centralized native memory validation (`PointerValidator`), executable compatibility (`Orion_GetRuntimeInfo`), and per-domain health tracking (`Orion_GetDomainHealth`).
- Thread-safe `EventQueue` 2.0, modular `orion_core/python/` API, `orion_reflect/` scanner package, `OrionReferenceMod`, and 4-category test suite.

## [3.1.0] - 2026-11-25
- Dynamic executable reflection (`OrionReflect`) with zero hardcoded RVAs.
- Live `PlayerSnapshot`, `EnvironmentSnapshot`, `UniverseSnapshot`, `UISnapshot`.
- Native hooks for `NGuiLoadFromMetadata`, `ShipOwnership_UpdateMeshRefresh`, and `SimpleInteract::DoAction`.
- 29 C-API exports in `OrionCore.dll`.
