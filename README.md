# NMS Orion Modding

> [!WARNING]
> **Experimental / Testing Release:** This tool is currently under active testing and may contain many bugs, rough edges, or breaking changes. Always back up your No Man's Sky saves and mod projects before using it.

> [!NOTE]
> **Split License:** **Orion SDK, Runtime & Toolchain** (`sdk/`, `runtime/`, `toolchain/`) are **MIT** open-source; **NMS Orion Studio** (`studio/`) is source-available under **PolyForm Shield 1.0.0** (commercial mod creation allowed; reselling or competing with the Studio itself is prohibited). See [LICENSE](LICENSE).

**An optional development ecosystem, offline asset SDK, and desktop IDE for No Man's Sky (Windows x64).**

**NMS Orion** is designed to bring different No Man's Sky modding workflows together while keeping existing tools and workflows accessible. Write gameplay and UI mods in **Luau** (`--!strict`), build data/asset mods (`.MBIN`, `.PAK`, 3D models, animations, textures, shaders, audio), and package everything for **Nexus Mods** — either from **VS Code + Terminal** or from **NMS Orion Studio**, an optional Windows desktop IDE.

---

## Why NMS Orion?

NMS Orion is split into **three independent layers** so you only use what you need:

1. **Orion SDK & Toolchain (`sdk/`, `toolchain/`, `orion.bat`)** *(MIT)*  
   Command-line tools for creating, typechecking, building, packing (`.orionmod`), and exporting mods. Includes `.pak` (`OrionPak`) and `.mbin`/`.mxml` (`OrionMBIN`) tooling, offline `NMS.exe` schema extraction (`OrionReflect`), 3D/DDS/UI/shader converters, and save-backup helpers. **Works 100% without NMS Orion Studio.**

2. **Orion Core & `@orion/v1` API (`runtime/`, `orion_core/`)** *(MIT)*  
   Native C++17 runtime (`OrionCore.dll` + `winmm.dll` auto-loader) with an embedded **Luau VM** (per-mod memory/CPU budgets, `luaL_sandbox`, and opt-in `orion.unsafe` — see [Threat Model](docs/THREAT_MODEL.md)), SEH-guarded memory access, AOB reflection, Vulkan shader hooks, a `miniaudio` audio mixer, and the `@orion/v1` Luau API.

3. **NMS Orion Studio (`studio/`) — *Optional*** *(PolyForm Shield 1.0.0)*  
   A native Windows desktop IDE (`OrionStudio.exe`, .NET 8 / WPF) built on top of the SDK and runtime. Includes a Luau/MXML editor, PCBANKS asset browser, live 3D mesh & animation viewport, `.dds` texture/font/audio/VFX previews, 1-click **NMS Asset Replacer**, built-in open-source **`wav2wem`** audio encoder, and optional **unofficial community bridges** for other NMS modding workflows.

---

## Orion Studio Gallery

| Workspace & Luau IDE | 3D Importer & Dynamic Build Recipe |
|---|---|
| ![Workspace & Luau Editor](docs/images/studio/wpf_04_workspace_luau.png) | ![3D Importer & Build Materials](docs/images/studio/wpf_06_3d_nms_converter.png) |
| **NMS Asset Replacer (3-Step Swap)** | **Audio Player & Open-Source `wav2wem`** |
| ![NMS Asset Replacer](docs/images/studio/wpf_18_asset_replacer.png) | ![Audio Player & WEM Converter](docs/images/studio/wpf_19_audio_converter.png) |
| **3D / DDS / Audio / MBIN Asset Preview** | **API Browser & Live Runtime Telemetry** |
| ![3D & DDS Inspector](docs/images/studio/wpf_12_3d_dds_inspector.png) | ![API Browser & Live Runtime](docs/images/studio/wpf_13_api_browser_and_live_runtime.png) |
| **Shader Lab (GLSL → Vulkan SPIR-V)** | **MBIN Delta Editor** |
| ![Shader Lab](docs/images/studio/wpf_11_shader_lab.png) | ![MBIN Delta Editor](docs/images/studio/wpf_10_mbin_delta_editor.png) |

---

## Quick Start

### Prerequisites (Windows)

- **Python 3.11+** (required for `sdk/` and `toolchain/`)
- **.NET 8 SDK** *(optional — only needed to build `Orion Studio`)*
- **vgmstream** *(optional — only needed for `.wem` / `.bnk` Wwise audio previews in Studio)*

```powershell
# 1. Create a virtual environment and install Python dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. (Optional) Install .NET 8 SDK and vgmstream
winget install Microsoft.DotNet.SDK.8
winget install vgmstream.vgmstream
```

### Option A — CLI + VS Code (No Studio Required)

> **Build Prerequisites (Windows x64):** Visual Studio 2022 / MSVC Build Tools (C++ x64 + **MASM `ml64`**), **CMake 3.20+**, **Ninja**, and **Python 3.11+**.

```bat
:: Build native C++ binaries (OrionCore.dll, winmm.dll, OrionMBIN)
build.bat

:: Install winmm.dll + OrionCore.dll into your No Man's Sky\Binaries\ folder
orion.bat install-runtime

:: Create, check, build (.orionmod), and install a Luau mod into GAMEDATA\MODS\
orion.bat new MyMod --dir sdk\projects\MyMod
orion.bat check sdk\projects\MyMod
orion.bat build sdk\projects\MyMod --out my_mod.orionmod
orion.bat install my_mod.orionmod

:: Export a standalone zip ready for Nexus Mods (includes runtime DLLs)
orion.bat export sdk\projects\MyMod --mode standalone
```

### Option B — Orion Studio (Desktop IDE)

```bat
studio\build_studio.bat
studio\dist\OrionStudio.exe
```

---

## Documentation

| Guide | What It Covers |
|---|---|
| **[Documentation Hub](docs/README.md)** | Full index of all 3 layers |
| **[Threat Model & Sandbox](docs/THREAT_MODEL.md)** | Luau VM isolation, budgets, and `orion.unsafe` boundaries |
| **[First Mod Tutorial](docs/SDK/first-mod-tutorial.md)** | Build and run your first mod in 5 minutes |
| **[Setup & CLI Reference](docs/SDK/setup-and-cli.md)** | `orion.bat` commands, save backups, and workflow |
| **[Luau `@orion/v1` API](docs/APIs/README.md)** | API reference, VS Code LSP setup, and `WebDocApi` |
| **[Orion Studio Guide](docs/STUDIO/README.md)** | IDE panels, asset browser, 3D converter, and Shader Lab |
| **[Compatibility & Reflection](docs/COMPATIBILITY_MATRIX.md)** | Store matrix, 3 mod categories, [Reflection Report](docs/REFLECTION_REPORT.md) & [Versioning](docs/VERSIONING.md) |
| **[Contributing](CONTRIBUTING.md)** | Code standards, validation (`orion.bat validate`), and boundaries |

---

## Feature Status

| Area | Status | Notes |
|---|---|---|
| **Orion SDK & CLI (`orion_luauc`, `OrionPak`, `OrionMBIN`, `OrionReflect`)** | Implemented & Tested | Verified by `orion.bat validate` and showcase mods in `sdk/projects/` |
| **Luau VM Host & `@orion/v1` Core APIs (`OrionCore.dll`)** | Implemented & Tested | Headless C++ suite (`orion_luau_tests`) + in-game runtime hooks |
| **NMS Orion Studio IDE (`studio/`, 25 unit tests)** | Implemented & Tested | WPF desktop IDE, Asset Browser, 3D/DDS/Audio previews, Mod Guard, Save Editor |
| **Vulkan Shader Hooks, `orion.unsafe`, & Native Extensions** | Implemented (Experimental) | Opt-in capabilities; subject to game-update validation and [Threat Model](docs/THREAT_MODEL.md) |
| **External Community Bridges (AMUMSS, NMS.py, NMSDK, `orion_plugin.json`)** | Experimental / Unofficial | Separate OS process execution (not a security sandbox); user-initiated install & `.orion_orig` backups |

### Known Limitations
- **Target Platform:** The native runtime (`OrionCore.dll`, `winmm.dll`) targets **Windows x64**. Proton/Steam Deck, GOG, and Xbox Game Pass paths are detected by the installer, but require environment-specific validation.
- **Game Version Validation:** `OrionReflect` caches are generated from executable fingerprints; after any *No Man's Sky* update, hooks and live memory offsets must be verified in-game before assuming full compatibility.
- **Sandbox Boundaries:** `ModAlloc` bounds Luau VM memory and `ModInterrupt` bounds Luau execution, but approved `unsafe.memory`, `unsafe.hooks`, or `native.extension` DLLs run with full `NMS.exe` process privileges.
- **Studio Build & Preview:** Orion Studio is optional and source-available under PolyForm Shield 1.0.0; its 25 unit tests cover core services, not live WPF rendering inside the game.

### Compatibility Matrix

| Component / Environment | Target / Version | Verification Status |
|---|---|---|
| **Windows x64 (Steam)** | *No Man's Sky* 7.x (`build_6B06F3B5`) | Build, CI & reflection cache verified; in-game validation per update |
| **GOG / Xbox Game Pass / Proton** | Windows x64 / Steam Deck | Path detection implemented; requires environment-specific live testing |
| **C++ Toolchain** | MSVC 2022 (x64) + CMake 3.20+ + Ninja + `ml64` | Verified via `build.bat` & `orion_luau_tests.exe` |
| **Python Toolchain & CLI** | Python 3.11+ | Verified via `tests/` (`unittest`) |
| **Orion Studio (Optional)** | .NET 8 (`net8.0-windows`) | Verified via `dotnet test studio/OrionStudio.sln` (25 tests) |
| **Community Bridges** | AMUMSS (7.x), NMS.py, NMSDK (Blender) | Separate-process bridges; requires matching local tool versions |

---

## Optional Community Tool Integrations

If you already use other No Man's Sky modding tools, **NMS Orion Studio** includes optional, **unofficial** bridges so you can manage those projects in one workspace:

- **AMUMSS** (`.lua` script mods)
- **NMS.py / pyMHF** (Python runtime mods)
- **NMSDK** (Blender 3D pipeline)
- **Custom Declarative Plugins** (`orion_plugin.json` — see [Community Plugin SDK](docs/STUDIO/community-plugin-sdk.md))

**Integration Policy:** NMS Orion **does not bundle or redistribute** any third-party community tools, nor does it claim endorsement from their authors. If you enable a backend with explicit consent, NMS Orion Studio downloads the official public release from that project's GitHub repository into your local `%APPDATA%\OrionStudio\plugins\` folder (or links an existing local installation), preserves `.orion_orig` backups before any local compatibility adjustment, displays the external tool version, and runs it as a separate OS process. Please report integration issues here, not to the upstream tool authors.

---

## License, Credits & Disclaimers

- **Split License ([LICENSE](LICENSE)):**
  - **Orion SDK, `@orion/v1` API, `Orion Core` Runtime & Toolchain** (`sdk/`, `runtime/`, `orion_core/`, `toolchain/`): Open-source under the **[MIT License](sdk/LICENSE)**.
  - **NMS Orion Studio** (`studio/`): Source-available under **[PolyForm Shield 1.0.0](studio/LICENSE)** (see **[Licensing FAQ](studio/LICENSE_FAQ.md)** — free for personal, educational, and commercial mod-creation use; mods *created by you* with Orion Studio are not restricted and may be sold or receive donations, while reselling/offering the Studio itself as a competing tool or service to third parties is permanently prohibited). Preserve all copyright notices, license text/URL, and `Required Notice:` lines when redistributing.
- **Third-Party Notices:** Full license details for all embedded/optional libraries (`Luau`, `miniaudio`, `pefile`, `iced-x86`, `zstandard`, `Pillow`, `AvalonEdit`, `HelixToolkit.Wpf`, etc.) are listed in **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**.
- **AI-Assisted Development (Notice):** Parts of this project's codebase, tooling, and documentation were created with the assistance of AI tools.
- **Non-Affiliation:** *No Man's Sky* is a trademark of **Hello Games Ltd.** NMS Orion Modding is an independent community project and is **not affiliated with, endorsed by, or sponsored by Hello Games Ltd.** or any of the third-party tool maintainers mentioned above.
- **Use at your own risk:** Always back up your saves before testing mods (`orion.bat backup-saves`).
