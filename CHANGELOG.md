# Changelog

All notable changes to **NMS Orion Modding** (`Orion Core`, `Orion SDK`, and `NMS Orion Studio`) are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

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

### Added
- **Runtime Reliability (Phase 1)**:
  - Centralized native memory validation layer (`orion_core/native/memory/PointerValidator`, `MemoryReader`).
  - Executable compatibility identification (`Orion_GetRuntimeInfo`: PE timestamp, image size, `.text` FNV-1a hash, OrionCore build version, API version).
  - Independent per-domain health state tracking (`HEALTHY`, `DEGRADED`, `UNAVAILABLE`, `UNVERIFIED`, `FAILED`) via `Orion_GetDomainHealth` and `game.diagnostics.domain_status(...)`.
- **Event System 2.0 (Phase 2)**:
  - Thread-safe native event queue (`orion_core/native/events/EventQueue`) with monotonic timestamps, sequence IDs, and overflow tracking (`Orion_GetEventQueueStats`, `Orion_PopEngineEventV2`).
  - Standardized event format (`name`, `sequence`, `timestamp`, `source`, `data`) with `on`, `once`, `off`, filtering, history, and callback error isolation.
  - Lifecycle events: `UI_OPEN`, `UI_CLOSE`, `UI_CHANGED`, `WORLD_LOADED`, `WORLD_UNLOADED`, `PLANET_CHANGED`, `GALAXY_CHANGED`, `STORM_STARTED`, `STORM_ENDED`, `SHIP_CHANGED`, `SHIP_PURCHASED`, `LOCATION_CHANGED`, `UNITS_CHANGED`, `NANITES_CHANGED`, `WORLD_INTERACT`.
- **OrionGameAPI Expansion (Phase 3)**:
  - Modular `orion_core/python/` package (`api/`, `models/`, `bridge.py`, `game_api.py`, `orion_sdk.py`) with 100% v3.1 backward compatibility.
  - New `game.world` domain (`is_loaded`, `current_planet`, `current_system`, `current_galaxy`).
  - Expanded UI lifecycle tracking (`UI_CLOSE`, `UI_CHANGED`, 25+ canonical categories).
- **OrionDiagnostics (Phase 4)**:
  - Centralized `game.diagnostics.snapshot()` health report, structured logging (`TRACE`..`CRITICAL`), and detailed capability reporting.
- **OrionBridge v4.0 (Phase 5)**:
  - Explicit `orion.runtime` contract (`version`, `api_version`, `status`, `capabilities`, executable compatibility info).
- **OrionReflect Package**:
  - Dedicated `orion_reflect/` package with modular `scanners/`, `validators/`, and `schemas/reflect_cache.schema.json`.
- **OrionReferenceMod (Phase 6)**:
  - Complete 6-module reference mod (`player_monitor`, `environment_monitor`, `universe_inspector`, `ui_observer`, `event_monitor`, `interactive_machine`).
- **SDK & Tooling (Phase 7)**:
  - `orion_sdk/` developer package (`pyproject.toml`, `examples/`, `templates/`).
  - `tools/` automation (`build.py`, `validate.py`, `generate_docs.py`, `package_release.py`).
  - 4-category automated test suite (`tests/native`, `tests/python`, `tests/integration`, `tests/compatibility`).
  - Complete English documentation (`docs/01_ARCHITECTURE.md` through `docs/11_DEVELOPER_GUIDE.md`).

## [3.1.0] - 2026-11-25
- Dynamic executable reflection (`OrionReflect`) with zero hardcoded RVAs.
- Live `PlayerSnapshot`, `EnvironmentSnapshot`, `UniverseSnapshot`, `UISnapshot`.
- Native hooks for `NGuiLoadFromMetadata`, `ShipOwnership_UpdateMeshRefresh`, and `SimpleInteract::DoAction`.
- 29 C-API exports in `OrionCore.dll`.
