# 3D Models, Bones, Animations & PBR Textures

> **Important:** Custom animated 3D mods in *No Man's Sky* (such as `sdk/projects/OrionTurret`) are **animated base-building structures** (`cGcBaseBuildingPartData` + `JOINT` N+1 + `.ANIM.MBIN`), not autonomous creature/companion AI actors.

## NMS 3D Binary Files

| Extension | Purpose |
|---|---|
| `*.SCENE.MBIN` | Hierarchy of `MODEL`, `LOCATOR`, `JOINT`, `MESH`, `COLLISION`, and `REFERENCE` (`SCENEGRAPH`) nodes. |
| `*.GEOMETRY.MBIN.PC` | `PositionVertexLayout`, `VertexLayout`, `StreamMetaDataArray`, `JointBindings` (`InvBindMatrix`), `SkinMatrixLayout`, `MeshBaseSkinMat`. |
| `*.GEOMETRY.DATA.MBIN.PC` | Raw vertex position, normal/skinning, and index buffers. |
| `*.MATERIAL.MBIN` | `UBERSHADER` flags and texture sampler paths. |
| `*.DDS` | `BC1`/`DXT1` diffuse maps; 2-channel `ATI2`/`BC5` normal maps & masks (DX10 header stripped). |
| `*.ENTITY.MBIN` | Attachments such as `cTkAnimationComponentData` linking `Idle` and `Anims`. |
| `*.ANIM.MBIN` | `cTkAnimMetadata` frame translations and 48-bit packed quaternions. |

## Strict Engine Rules
1. **Jenkins Hash Parity**: Every node's `NameHash` must match the Jenkins hash of its `Name`.
2. **Skeleton `N+1` Rule**: `JointBindings`, `JointExtents`, `JointMirrorPairs`, and `JointMirrorAxes` must all have length `max(JOINTINDEX) + 1`.
3. **No `JOINT` Under `PhysicsRoot`**: Placing joints inside `PhysicsRoot` makes meshes invisible in-game.
4. **Linear Blend Skinning (LBS)**: Uses `SemanticID=5` (`BlendIndices`) and `SemanticID=6` (`BlendWeights`), mapped via `SkinMatrixLayout[FIRSTSKINMAT + bi]` into `JointBindings[j].InvBindMatrix`.

## Converting Custom Models
```powershell
.\orion.bat convert path\to\model.glb MY_PROP_ID --out output_dir --height 2.5
```
