# Orion Studio (Desktop IDE)

**Native Windows .NET 8 / WPF IDE for Orion NLM (`OrionStudio.exe`).**

`studio/` contains the full source code (`OrionStudio.Core`, `OrionStudio.UI`, `OrionStudio.Tests`) and build script (`build_studio.bat`) for **Orion Studio**.

## Building & Testing

```bat
:: Run unit tests and publish single-file OrionStudio.exe into studio\dist\
studio\build_studio.bat
```

## Key Features
- **Multi-Backend Workspaces:** Built-in **Orion Luau** (`--!strict` + `.orionmod` packager), plus unofficial community bridges for **AMUMSS (`.lua`)**, **NMS.py + pyMHF (`.py`)**, **NMSDK (Blender)**, and custom declarative **`orion_plugin.json`** plugins.
- **Asset Browser & Previews:** Browse `PCBANKS` `.pak` archives, preview 3D `.SCENE`/`.GEOMETRY` models & animations, `.DDS` textures, `.WEM`/`.BNK` audio, and `.MBIN`/`.MXML` files (with right-click **Generate Code Patch**).
- **Audio Player & WEM Converter (`Tools → Audio Player & WEM Converter`):** Integrated player for native `.WEM`, `.WAV`, `.MP3`, `.OGG`, and `.FLAC` files with realtime WEM decoding, volume, waveform, and batch conversion to game-ready Wwise `.WEM` or standard `.WAV`.
- **Native Save Editor (`Tools → Save Editor`):** Edit native No Man's Sky `.hg` saves (HG LZ4) and Orion mod `orion.storage` JSON saves with automatic `SaveGuard` backups.
- **Mod Guard (`F8`):** Universal mod toggle list, conflict & crash audit, Windows Event Viewer crash reader, and `NMS.exe` build compatibility check (also launchable standalone via `OrionStudio.exe --mod-guard`).
- **Test Runner & Logs:** Live syntax check, compilation, and unit test runner (`unittest`, `orion_luauc`, `orion_luau_tests.exe`, AMUMSS `MBIN_FILE_SOURCE` validation) with jump-to-line log navigation.

## Documentation
- [Orion Studio Overview](../docs/STUDIO/README.md)
- [Community Plugin SDK (`orion_plugin.json`)](../docs/STUDIO/community-plugin-sdk.md)
- [Orion Mod Saves (`orion.storage`)](../docs/SDK/orion-mod-saves.md)
