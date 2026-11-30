# Layer 3 — Offline Toolchain

**Static *No Man's Sky* Data, Binary & Asset Conversion Tools**

`toolchain/` handles all offline manipulation of static *No Man's Sky* files outside the running game process.

## Structure
- `toolchain/mbin/` — Native `MBIN` reader, writer, schema extractor, MXML converter, and live delta generator.
- `toolchain/reflect/` — Offline `NMS.exe` PE analyzer, AOB scanner, symbol pack generator, and Update Autopilot.
- `toolchain/platform/` — `HGPAK` `.pak` packer, `MBIN` conflict merger, 3D model converter (`OBJ/GLB/FBX/STL` → `GEOMETRY`), animation compiler, PBR/DDS icon generator, SaveGuard, and `OrionModBuilder`.
- `toolchain/shaders/` — `glslang.exe` and `spirv-cross.exe` for compiling Vulkan GLSL shaders to `.spv`.
- `toolchain/scripts/` — Standalone offline utilities (`orion_installer.py`, `convert_model_to_nms.py`, `generate_nms_icon.py`, `nms_3d_preview.py`, `package_release.py`).
- `toolchain/ui_tokens/` — Extracted NMS UI design tokens, localization maps, and MXML templates.
