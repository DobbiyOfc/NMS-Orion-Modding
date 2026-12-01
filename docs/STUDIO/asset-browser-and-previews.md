# PCBANKS Asset Browser & Previews

Open **Tools → Asset Browser (PCBANKS)** to search all *No Man's Sky* `.pak` archives (including `33,000+` `.wem` audio files mapped to their real names). Double-click any asset to preview it:

## 1. 3D Models & Animations
Renders textured submeshes, `REFERENCE` sub-scenes, and Linear Blend Skinning (`.ANIM.MBIN`) playback with timeline scrubbing and clip selection.

![3D Mesh & Animation Preview](../images/studio/wpf_16_preview_3d.png)

## 2. Vanilla UI Layouts (`UI\*.MBIN`)
Renders `1920×1080` previews in English with a hierarchical `TreeView` and **Hide / Show** toggles to inspect layers underneath.

![UI Layout Preview](../images/studio/wpf_08_nms_ui_preview_popup.png)

## 3. Audio (`.WEM`, `.BNK`, Audio `.XML`, ByteBeat)
Displays a real 36-bar waveform, interactive seek slider, **Track / Preset** selector for `.xml`/`.bnk`, **Pitch (RTPC)** slider (`-12` to `+12` semitones), and procedural variation controls.

![Audio Player Preview](../images/studio/wpf_14_preview_audio.png)

## 4. DDS Textures, Flipbooks, Fonts & MXML
Inspects DDS dimensions/DX10 headers, animates sprite-sheet flipbooks, renders `.ttf` font specimens, and lets you toggle **`📄 View MXML`** on any `.MBIN`/`.XML`.

| DDS Texture Preview | MXML Decompiled View |
|---|---|
| ![DDS Preview](../images/studio/wpf_15_preview_dds.png) | ![MXML Preview](../images/studio/wpf_17_preview_mbin.png) |

## 5. Adding to Project & Organized Export
- **`+ Add to Project`**: Extracts the asset and its dependencies into `<Project>\assets\pcbanks\`.
- **`📦 Export Organized...`**: Exports to any folder organized by type (`scenes/`, `geometry/`, `materials/`, `textures/`, `animations/`, `textures_png/`, `mxml/`) or original PCBANKS layout.
