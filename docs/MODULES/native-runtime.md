# Native Runtime & Luau VM (`OrionCore.dll`)

## 1. Auto-Loader (`winmm.dll`)
When you run `.\orion.bat sync` (or **Game → Install Auto-Loader** in Studio), Orion places `winmm.dll` and `OrionCore.dll` next to `NMS.exe` in `BINARIES\`.
When *No Man's Sky* launches, Windows loads `winmm.dll`, which initializes `OrionCore.dll` and loads every `.orionmod` inside `GAMEDATA\MODS\`.

## 2. Per-Mod Sandbox & CPU Scheduler
Each mod declared via `orion_mod.json` runs in its own isolated Luau VM:
- **`max_frame_budget_ms`** (default `1.0 ms`): Prevents slow scripts from stuttering the game.
- **`max_memory_mb`** (default `32 MB`): Caps per-mod heap usage.
- **Zero Python in-game**: Only compiled Luau bytecode and native C++17 code execute inside `NMS.exe`.

## 3. Audio Engine (`miniaudio` + Wwise)
- Plays bundled `.mp3`, `.wav`, and `.ogg` tracks via `miniaudio`.
- Supports 3D spatial positioning (`play3D`), native Wwise BGM muting (`muteVanillaMusic`), and real-time low-pass filtering (`setMuffle`) for UI/menu muffling.

## 4. Diagnostics (`orion_luau.log`)
Runtime startup, loaded mods, `orion.runtime.log(...)` messages, and any frame-budget or script errors are written to `orion_luau.log`.

## 5. Advanced Escape Hatches (`orion.unsafe` & Native Extensions)
Mods that explicitly declare `unsafe.memory`, `unsafe.hooks`, or `native.extension` permissions (and are approved by the host) can access SEH-guarded arbitrary memory reads/writes, AOB scanning, native x64 function invocation, dynamic hooks, VTable probing, and custom C/C++ DLL extensions via `NativeExtensionHost`. See [Advanced: `orion.unsafe`, RTTI/VTable & Native C++ Extensions](../APIs/unsafe-and-native-extensions.md).


---

## Single-File Update & Hotfix System (`GAMEDATA\MODS\orion_offsets.ini`)

If a major No Man's Sky update changes a function prologue or struct offset, you do **not** need to recompile `OrionCore.dll`:
- Edit `GAMEDATA\MODS\orion_offsets.ini` (or `mods\orion_offsets.ini` in dev) in any text editor.
- Disable a single broken hook under `[Hooks]` (`ngui_ui`, `input_cursor`, `frontend_tracker`, `world_interact`, `ship_mesh_refresh`, `vulkan_shaders`) or set `safe_mode = true` under `[Meta]`.
- Override any byte pattern under `[AOB]`, RVA under `[RVA]`, or struct offset under `[Offsets]`.
- Set `target_pe_timestamp` under `[Meta]` to lock overrides to a specific `NMS.exe` build (stale hotfixes are automatically ignored on newer patches).
