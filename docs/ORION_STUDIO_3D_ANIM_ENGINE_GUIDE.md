# Orion Studio — 3D Engine, Animation Mode & Code Integration Guide

Orion Studio bridges **No Man's Sky**'s native binary asset format (`.SCENE.MBIN`, `.GEOMETRY.MBIN.PC`, `.ANIM.MBIN`, `.ENTITY.MBIN`, `.MATERIAL.MBIN`, `.DDS`) with a modern **Roblox Studio / Unity-style** workflow.

---

## 1. Explorer (`Objects` vs `Files`) & Properties Inspector

At the top of the **Explorer** panel, you can switch between two views at any time:

- **`Objects` (Engine Mode — Default)**:
  Groups raw NMS files into clean engine classes:
  - **`Scripts`** (`LuauScript`, `HudScript`, and `OrionAssets [ModuleScript]`)
  - **`Models (3D Prefabs)`** (`NmsModelPrefab`) — each converted 3D model appears as a single prefab node with its **Engine Components** nested underneath:
    - `Animator` (`AnimationController`) → contains compiled `AnimationClip` children (`IDLE`, `FIRE`, `DEPLOY`, etc.). Double-click `Animator` or any clip to open **Animation Mode**.
    - `Materials` (`NmsMaterial`) → `.MATERIAL.MBIN` definitions.
    - `Physics` (`NmsPhysicsEntity`) → `.ENTITY.MBIN` attachments.
  - **`Audio`** (`AudioAsset` — `.wem`, `.ogg`, `.wav`)
  - **`Textures`** (`TextureAsset` — `.dds`)
  - **`DataTables`** (`MbinDataTable` — `.mbin_delta.json`)
- **`Files` (Raw Mode — Advanced)**:
  Displays the exact underlying project directory tree (`source/`, `raw/`, `resources/`) for low-level MBIN/MXML inspection.

### Properties Inspector
Selecting any object in the Explorer populates the **Properties** panel at the bottom-left with:
- **Engine Class** badge (`NmsModelPrefab`, `AnimationClip`, `AudioAsset`, etc.)
- **NMS Virtual Path (`VPath`)** and **Luau Symbol** (`Assets.Models.<ID>`)
- **Action Buttons**:
  - `⚡ Insert in Luau` — inserts ready-to-run `orion_assets` code into the active Luau script.
  - `🎬 Anim Editor` — opens the model in **Animation Mode**.
  - `👁 Preview` — opens the 3D / DDS / Audio preview window.
  - `📋 VPath` — copies the NMS virtual path to the clipboard.

---

## 2. Code Integration (`orion_assets.luau`)

Orion Studio automatically generates and updates `source/orion_assets.luau` whenever your project tree refreshes. Every `NmsModelPrefab`, `AudioAsset`, and `TextureAsset` is exposed as a typed Luau object:

```lua
--!strict
local orion = require("@orion/v1")
local Assets = require("orion_assets")

-- Spawn a 3D prefab 4 meters in front of the player
local turretNode = Assets.Models.MOUNTED_TURRET.SpawnNearPlayer(4, 0, 4, 1.0)

-- Play a compiled .ANIM.MBIN clip on the spawned model
Assets.Models.MOUNTED_TURRET.PlayAnim(turretNode, Assets.Models.MOUNTED_TURRET.Anims.IDLE, true, 1.0)

-- Trigger a one-shot animation (e.g. firing recoil)
Assets.Models.MOUNTED_TURRET.PlayAnim(turretNode, "FIRE", false, 1.0)
```

### Generated `NmsModelPrefab` API
| Member | Type | Description |
| :--- | :--- | :--- |
| `Scene` | `string` | NMS virtual path to `.SCENE.MBIN` |
| `Anims` | `table` | Map of compiled `.ANIM.MBIN` clip names |
| `Spawn(x, y, z, scale?)` | `function` | Spawns the scene at world coordinates |
| `SpawnNearPlayer(dx?, dy?, dz?, scale?)` | `function` | Spawns relative to the player's current position |
| `PlayAnim(nodeId, animName?, loop?, speed?)` | `function` | Plays an attached `.ANIM.MBIN` clip |
| `StopAnim(nodeId)` | `function` | Stops the active animation on `nodeId` |

---

## 3. 3D Importer (`3D Converter`)

1. Open **3D Importer** from the top toolbar.
2. Drop or browse a `.GLB`, `.FBX`, `.OBJ`, `.STL`, or `.ZIP` model.
   - Sidecar PBR textures (`_D`/`_Diffuse`, `_N`/`_Normal`, `_S`/`_R`/`_Masks`) are auto-detected.
   - All model bones are preserved as real NMS `JOINT` nodes (`JOINTINDEX` + `JointBindings` in `.GEOMETRY.MBIN.PC`) even if no animations are attached yet.
   - Models are oriented **Y-Up** in native NMS engine space.
3. Click **`▶ Convert to NMS`** to compile `.SCENE.MBIN`, `.GEOMETRY.MBIN.PC`, `.GEOMETRY.DATA.MBIN.PC`, `.MATERIAL.MBIN`, `.DDS`, and `.ENTITY.MBIN`.
4. Click **`🎬 Anim Editor`** in the header to animate the converted model immediately.

---

## 4. Animation Mode (`Animation Editor`)

Designed after Unreal Engine's Animation Mode with 4 coordinated zones:
- **Left (`Animation Tools` & `Quick Presets`)**:
  - 1-click presets (`Turret Sweep`, `Radar Spin`, `Barrel Recoil`, `Hover Bob`, `Deploy`).
  - **`📥 Import Anim (.FBX/.GLB/.ANIM)`** to import external keyframe animations onto an already-converted `.SCENE.MBIN`.
  - **`Compiled .ANIM.MBIN Clips`** list (click any clip to preview it in 3D).
- **Center (`3D Viewport` + `Sequencer`)**:
  - Toggle **`🦴 Bones`** to inspect the 3D `JOINT` skeleton overlay directly on the mesh.
  - Transport controls (`|◀`, `◀◆`, `▶ / ⏸`, `■`, `◆▶`, `▶|`) and timeline scrubber (`30 FPS`).
  - Add/edit procedural or keyframe tracks per bone (`Loop` / `OneShot`, `Amplitude`, `Frames`, `Keyframes`).
- **Right (`Anim Outliner` & `Anim Details`)**:
  - Searchable hierarchical `JOINT` tree.
  - Color-coded **Location / Rotation (°) / Scale** (`X` Red, `Y` Green, `Z` Blue) with **`◆+ Key`** to insert keyframes at the current frame.
  - **`💾 Save & Compile .ANIM.MBIN`** writes real `.ANIM.MBIN` binaries and updates `cTkAnimationComponentData` in `.ENTITY.MBIN`.
