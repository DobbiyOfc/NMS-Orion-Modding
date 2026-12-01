# Setup & `orion.bat` CLI Reference

## 1. Install Requirements (Windows)

```powershell
# Python 3.11+ virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Optional: Wwise .wem/.bnk audio decoding & Orion Studio (.NET 8)
winget install vgmstream.vgmstream
winget install Microsoft.DotNet.SDK.8
```

If you are building the C++17 runtime from source:

```powershell
.\build.bat
```

Install the `winmm.dll` + `OrionCore.dll` auto-loader into *No Man's Sky\Binaries\*:

```powershell
.\orion.bat install-runtime
```

---

## 2. Complete `orion.bat` Command Reference

| Command | Purpose |
|---|---|
| `.\orion.bat new <name> --dir <dir>` | Scaffold a new Luau mod project (`orion_mod.json` + `src/main.luau`). |
| `.\orion.bat check <mod_dir>` | Typecheck `--!strict` Luau scripts and validate `orion_mod.json`. |
| `.\orion.bat build <mod_dir> [--out <file.orionmod>]` | Compile Luau to bytecode and package into a closed `.orionmod` archive. |
| `.\orion.bat pack <dir> <out.pak>` | Pack a loose mod/asset folder into an HGPAK v2 `.pak` archive. |
| `.\orion.bat install-runtime` | Install/update `winmm.dll` and `OrionCore.dll` in `NMS\Binaries\`. |
| `.\orion.bat install <mod.orionmod>` (or `install-mod`) | Install a `.orionmod` into `NMS\GAMEDATA\MODS\`. |
| `.\orion.bat uninstall` | Remove OrionCore `winmm.dll` / `OrionCore.dll` from `NMS\Binaries\` and restore backup. |
| `.\orion.bat sync` | Detect NMS updates, refresh reflection/schema caches, and rebuild active mods. |
| `.\orion.bat export <mod_dir> --mode <standalone\|manager>` | Export a release `.zip` for Nexus Mods. |
| `.\orion.bat convert <model> --id <id> --out <dir>` | Convert `.glb`/`.gltf`/`.obj`/`.stl` to NMS `.SCENE`/`.GEOMETRY`/`.MATERIAL`/`.DDS`. |
| `.\orion.bat compile-shader <frag> <out.spv>` | Compile GLSL fragment shader to Vulkan SPIR-V. |
| `.\orion.bat merge <mod_dirs...> --out <dir> --pak <out.pak>` | Merge `.MBIN` mods cleanly into a `.pak`. |
| `.\orion.bat pak search <pattern>` | Search files inside NMS `PCBANKS`. |
| `.\orion.bat preview-pak <vpath> --out-dir <dir>` | Extract and decode a PCBANKS asset (`3D`, `UI`, `AUDIO`, `FONT`, `DDS`, `VFX`, `MBIN`). |
| `.\orion.bat extract-pak <vpaths...> --out-dir <dir> [--with-deps]` | Extract PCBANKS files (and optional dependencies) into a folder. |
| `.\orion.bat export-asset <vpath> --out-dir <dir>` | Export an asset and chosen dependencies into organized subfolders. |
| `.\orion.bat backup-saves` / `list-saves` / `restore-saves` | Manage *No Man's Sky* save backups (SaveGuard). |
| `.\orion.bat validate` | Run full repository export, reflection cache, and Python test validation. |
| `.\orion.bat test` | Run native C++ Luau runtime tests (`orion_luau_tests.exe`). |
