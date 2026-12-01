# Third-Party Notices, Licenses & Legal Disclaimers

**NMS Orion Modding** uses a split license ([`LICENSE`](LICENSE)):
- **Orion SDK, `@orion/v1` API, `Orion Core` Runtime, and Toolchain** (`sdk/`, `runtime/`, `orion_core/`, `toolchain/`) are open-source under the **MIT License** ([`sdk/LICENSE`](sdk/LICENSE)).
- **NMS Orion Studio** (`studio/`) is source-available under the **PolyForm Noncommercial License 1.0.0** ([`studio/LICENSE`](studio/LICENSE)).

Full third-party license texts for redistributed binaries and libraries are included in [`third_party_licenses/`](third_party_licenses/README.md).

This document lists the third-party components used across the ecosystem, explains how optional community tool integrations work, and sets out trademark and non-affiliation notices.

---

## 1. Third-Party Libraries & Tools

### Native C++ Runtime (`orion_core/`, `runtime/`)

| Component | Upstream | License | How It Is Used |
|---|---|---|---|
| **Luau** | `luau-lang/luau` | MIT | Embedded scripting VM and `--!strict` bytecode compiler |
| **miniaudio** | `mackron/miniaudio` | MIT-0 / Public Domain | In-game custom WAV/OGG/MP3 playback and low-pass muffle |

### Offline Python SDK & Toolchain (`sdk/`, `toolchain/`)

| Component | Package / Upstream | License | How It Is Used |
|---|---|---|---|
| **pefile** | `erocarrera/pefile` | MIT | Reads `NMS.exe` PE headers for offline reflection (`OrionReflect`) |
| **iced-x86** | `icedland/iced` | MIT | Disassembles x64 functions in `NMS.exe` (`OrionReflect`) |
| **zstandard** | `indygreg/python-zstandard` | BSD-3-Clause | Decompresses/compresses HGPAK v2 chunks in `orion_pak` |
| **Pillow** | `python-pillow/Pillow` | HPND | Renders UI previews, `.ttf` font specimens, and `.dds` textures |
| **glslang** *(optional shader CLI)* | `KhronosGroup/glslang` | BSD-3-Clause / Apache-2.0 ([`BSD-3-CLAUSE-GLSLANG.txt`](third_party_licenses/BSD-3-CLAUSE-GLSLANG.txt), [`APACHE-2.0.txt`](third_party_licenses/APACHE-2.0.txt)) | Compiles custom GLSL shaders to SPIR-V (`toolchain/shaders/glslang.exe`) |
| **SPIRV-Cross** *(optional shader CLI)* | `KhronosGroup/SPIRV-Cross` | Apache-2.0 ([`APACHE-2.0.txt`](third_party_licenses/APACHE-2.0.txt)) | Reflects and cross-compiles SPIR-V shaders (`toolchain/shaders/spirv-cross.exe`) |
| **vgmstream** *(optional external CLI)* | `vgmstream/vgmstream` | ISC / BSD-style | Decodes Wwise `.wem` / `.bnk` audio to `.wav` for previewing in Orion Studio (`winget install vgmstream.vgmstream`) |
| **wav2wem** *(optional external CLI, not bundled)* | `pas2k/wav2wem` | GPL-2.0 (embeds `oggenc2` / `vorbis-tools`) | Converts WAV/FLAC audio to Wwise Vorbis (`.wem`). Downloaded on demand by the user into `%APPDATA%\OrionStudio\plugins\wav2wem\` |
| **DepotDownloader** *(optional dev CLI, not bundled)* | `SteamRE/DepotDownloader` | GPL-2.0 | Optional Steam depot downloader used by `toolchain/scripts/nms_build_manager.py` (downloaded on demand) |
| **FFmpeg** *(optional external CLI)* | `FFmpeg/FFmpeg` | LGPL-2.1+ / GPL-2.0+ | Audio format resampling and decoding for Orion Studio audio tools (`winget install Gyan.FFmpeg`) |

### Orion Studio Desktop IDE (`studio/`, .NET 8 / WPF)

| Component | Package / Upstream | License | How It Is Used |
|---|---|---|---|
| **Microsoft .NET 8 & WPF** | Microsoft | MIT | Desktop UI framework and runtime (`net8.0-windows`) |
| **CommunityToolkit.Mvvm** | Microsoft | MIT | MVVM source generators and commands |
| **Microsoft.Extensions.DependencyInjection** | Microsoft | MIT | Service container |
| **AvalonEdit** | `icsharpcode/AvalonEdit` | MIT | Luau & MXML code editor |
| **Dirkster.AvalonDock** *(+ VS2013 Theme)* | `Dirkster99/AvalonDock` | Ms-PL ([`MS-PL.txt`](third_party_licenses/MS-PL.txt)) | Dockable IDE panels |
| **HelixToolkit.Wpf** | `helix-toolkit/helix-toolkit` | MIT | Interactive 3D mesh & animation viewport |
| **Pfim** | `nickbabcock/Pfim` | MIT | Fast `.dds` texture decoding in C# |
| **NAudio, NAudio.Vorbis & NVorbis** | `naudio/NAudio`, `NVorbis` | MIT ([`MIT-NVORBIS.txt`](third_party_licenses/MIT-NVORBIS.txt)) | Audio playback helpers |
| **xUnit & Microsoft.NET.Test.Sdk** *(dev/test only)* | `xunit/xunit`, Microsoft | Apache-2.0 / MIT | Automated unit tests (`OrionStudio.Tests`) |

---

## 2. Community Acknowledgments

We gratefully acknowledge the No Man's Sky modding community and the projects whose public formats, conventions, and reverse-engineering work helped establish the broader ecosystem:

- **MBINCompiler / libMBIN** (`monkeyman192/MBINCompiler`) — `.MXML` format conventions and optional external round-trip cross-verification in tests. `OrionMBIN` extracts schemas directly from `NMS.exe` metadata tables.
- **HGPAKtool** (`monkeyman192/HGPAKtool`) — Community ecosystem around `PCBANKS` `.pak` archives (`OrionPak` reads/writes the HGPAK v2 layout).
- **pyMHF & NMS.py** — Community runtime modding ecosystem in Python.
- **AMUMSS** and **NMSDK** — Community workflows for script-based mod merging and Blender 3D pipelines.

---

## 3. Unofficial Community Tool Integrations (NMS Orion Studio)

NMS Orion Studio includes **optional, unofficial** workflow bridges for external community tools (**AMUMSS**, **NMS.py**, and **NMSDK / Blender**), plus a declarative **`orion_plugin.json`** extension manifest for custom community tools. To respect upstream licenses and authorship:

1. **No Redistribution:** External community tools are **not** bundled with NMS Orion or NMS Orion Studio.
2. **User-Initiated Local Setup:** If a user chooses to enable a community backend, Orion Studio downloads the official public release directly from the upstream project's GitHub repository into the user's local `%APPDATA%\OrionStudio\plugins\` folder, or links an existing folder on the user's machine.
3. **Separate Process Execution — Not a Security Sandbox:** External tools (`python`, `BUILDMOD.bat`, Blender, or custom `orion_plugin.json` CLI commands) are invoked strictly as separate OS processes via CLI (they run with the user's OS permissions, not inside a security sandbox). NMS Orion does not link against or embed their source code.
4. **Local-Only Compatibility Bridges:** Any adapter or non-interactive runner adjustment (such as local `BUILDMOD.bat` anchor patches) is applied strictly to the user's local copy with automatic `.orion_orig` backups and is never redistributed.
5. **Support Boundary:** These integrations are unofficial and maintained solely by NMS Orion Modding. Please report any bridge, launcher, or Studio integration issues to NMS Orion Modding rather than to the maintainers of AMUMSS, NMS.py, pyMHF, or NMSDK.

---

## 4. Trademarks & Non-Affiliation Disclaimer

- **No Man's Sky** and **Hello Games** are trademarks or registered trademarks of **Hello Games Ltd.**
- NMS Orion Modding is an independent, fan-made modding ecosystem (MIT-licensed SDK/runtime and source-available Studio) and is **not affiliated with, endorsed by, or sponsored by Hello Games Ltd.**
- Similarly, NMS Orion Modding is **not affiliated with, endorsed by, or officially supported by** the authors or maintainers of AMUMSS, libMBIN, MBINCompiler, HGPAKtool, NMS.py, pyMHF, or NMSDK. All product names, logos, and brands remain the property of their respective owners.
- Use of modding tools is at your own risk. Always back up your game saves before installing or testing mods (Orion provides `orion.bat backup-saves` for convenience).
