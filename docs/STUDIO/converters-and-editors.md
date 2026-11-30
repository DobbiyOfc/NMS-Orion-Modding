# 3D Converter, Shader Lab & Delta Editor

Orion Studio includes dedicated built-in editors for non-Luau assets:

## 1. 3D & Anim → NMS Converter
Convert `.GLB`, `.GLTF`, `.FBX`, `.OBJ`, or `.STL` models into NMS `.SCENE.MBIN`, `.GEOMETRY.MBIN.PC`, `.MATERIAL.MBIN`, and `.DDS` textures.

![3D to NMS Converter](../images/studio/wpf_06_3d_nms_converter.png)

## 2. Shader Lab (GLSL → Vulkan SPIR-V)
Edit `.frag` post-processing shaders and compile them to `.frag.spv`.

![Shader Lab](../images/studio/wpf_11_shader_lab.png)

## 3. MBIN Delta Editor & 3D/DDS Inspector
Author zero-conflict `.mbin_delta.json` patches and inspect raw 3D/DDS files.

| MBIN Delta Editor | 3D & DDS Inspector |
|---|---|
| ![MBIN Delta Editor](../images/studio/wpf_10_mbin_delta_editor.png) | ![3D DDS Inspector](../images/studio/wpf_12_3d_dds_inspector.png) |


---

## MBIN Lifecycle, Full 3D/PBR/Anim Pipeline & Live Luau UI Preview

- **Project Explorer Quick Bar & Context Menu:**
  - `+ MBIN`: generate a new valid `.MBIN` + `.MXML` from any NMS.exe RTTI schema template (`orion mbin create`).
  - `↻ Regen`: regenerate all `.MBIN` files in the project (`orion mbin regenerate`).
  - `+ DDS`: import PNG/JPG/TGA/WEBP directly into NMS `.DDS` (`DXT1`, `ATI2`, or `BGRA8`).
  - Right-click any asset to **Decompile `.MBIN → .MXML`**, **Compile `.MXML → .MBIN`**, **Replace with Custom File** (with automatic `.orion_backups/` snapshot), **Revert to Backup / Vanilla NMS**, or **Remove to `.orion_trash`** (reversible via `↩ Undo`).
- **3D & Anim → NMS Tab:**
  - Automatically extracts embedded PBR textures from `.GLB`/`.GLTF` and `.OBJ`+`.MTL`, plus optional explicit **Diffuse**, **Normal**, **Masks**, and **Textures Folder** overrides (`512` / `1024` / `2048` px).
  - Supports GLB/GLTF animation clip extraction and procedural `.ANIM.MBIN` presets (`auto`, `idle`, `turret`, `droid`, `float`, `spin`, `none`).
- **Live Luau UI Preview (`Preview HUD`):**
  - Renders a live 16:9 scaled WPF Canvas of `OrionScreen.new`, `OrionScreen.native` (+ sibling `ui_layout.luau`), `orion.overlay.drawRect/drawText`, and `orion.ui.bindButton` with real-time **Hide/Show** layer toggling.
- **Searchable API Browser (`API @orion/v1`):**
  - Loads the complete `@orion/v1` catalog (38 namespaces, 140+ methods) with live search filtering and double-click snippet insertion.
