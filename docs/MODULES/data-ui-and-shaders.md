# Data Deltas, Native UI & Vulkan Shaders

## 1. `OrionReflect` & `OrionMBIN`
- **`OrionReflect`** (`toolchain/reflect/`): Uses `pefile` and `iced-x86` to statically analyze `NMS.exe` offline and extract RTTI schemas and global struct offsets.
- **`OrionMBIN`**: Compiles and decompiles `.MBIN` / `.MBIN.PC` binary files without external GPL tools.

## 2. Zero-Conflict Data Deltas (`.mbin_delta.json`)
Instead of replacing whole `.MBIN` tables, `.mbin_delta.json` files patch only specific records and fields (see `sdk/projects/OrionLiveDeltaShowcase/`). Multiple delta mods can coexist without overwriting each other.

## 3. `OrionPak` (HGPAK v2)
Located in `toolchain/orion_pak/`, `OrionPak` and `PakVFS` read, search, and write *No Man's Sky* `.pak` archives directly in Python using `zstandard`.

## 4. Native NGUI (`UI\*.MBIN`)
- *No Man's Sky* UI screens are `cGcNGuiLayerData` templates on a `1920×1080` virtual canvas.
- `Solid Colour = true` fills the layer; `false` is a transparent container.
- Layers can include reusable sub-MBINs via `DataFilename`.
- `OrionMBIN` outputs `0..255` integer `cTkColour` values, whereas raw MXML uses `0.0..1.0` floats.

## 5. Vulkan Shaders (`GLSL → SPIR-V`)
Compile `.frag` shaders to `.frag.spv` using `.\orion.bat compile-shader` (or **Build → Compile GLSL → SPIR-V** in Studio) and load them at runtime via `orion.shaders.load(...)`.
See `sdk/projects/OrionCelShadingPro/` and `sdk/projects/OrionHyperRealRT/`.
