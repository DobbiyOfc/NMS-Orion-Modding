# Layer 4 — Orion Runtime & Orion APIs

**Real-Time In-Game Execution Engine (C++17 + Embedded Luau VM — Zero Python)**

`runtime/` is injected into `NMS.exe` at startup via `winmm.dll` → `OrionCore.dll`.

## Structure
- `runtime/OrionCore.cpp` — Core C++17 DLL: SEH-guarded memory primitives, AOB/reflection, Vulkan shader/overlay hooks, `miniaudio` 2D/3D + low-pass muffle (`ma_lpf_node`), Wwise BGM muting, Event Queue 2.0.
- `runtime/native/api_contract/` — Versioned `@orion/v1` contract (`IOrionApiV1`, `LiveOrionApiV1`, `MockOrionApiV1`, `CapabilityRegistry`).
- `runtime/native/luau/` — `OrionLuauHost`, `OrionLuauScheduler` (4-tier CPU-budgeted scheduler), `OrionLuauPackage` (closed `.orionmod` SHA-256 loader), `OrionLuauHotReload`, `OrionLuauActors`, `OrionLuauGlobals`.
- `runtime/native/extensions/` — `NativeExtensionHost` (opt-in C/C++ DLL ABI).
- `runtime/native/bootstrap/` — `winmm.dll` MASM64 auto-injector proxy and `OrionInjector.exe`.
- `runtime/native/{diagnostics,events,graphics,memory,microkernel,reflection}/` — Native subsystems.
