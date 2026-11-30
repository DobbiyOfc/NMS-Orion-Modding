# Orion Modules & NMS Formats

This folder documents the **native C++17 runtime (`orion_core/`, `runtime/`)** and the **offline format modules (`toolchain/`)** that power Orion. Everything here works independently of Orion Studio.

## Guides in This Folder
1. [Native Runtime & Luau VM](native-runtime.md) — `winmm.dll`, `OrionCore.dll`, sandboxed scheduler, `miniaudio`, and `orion_luau.log`.
2. [Data Deltas, UI & Shaders](data-ui-and-shaders.md) — `OrionReflect`, `OrionMBIN`, `.mbin_delta.json`, `OrionPak`, NGUI, and Vulkan SPIR-V shaders.
3. [3D Models, Bones & PBR](3d-models-and-animations.md) — NMS `.SCENE`/`.GEOMETRY`/`.ANIM` binary rules, `JOINT` N+1, Linear Blend Skinning, and `DXT1`/`ATI2` textures.
