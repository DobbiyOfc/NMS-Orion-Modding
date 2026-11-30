# Orion Studio Icon Library (`studio/Assets/Icons/`)

Production-ready icon set shared between the **WebPrototype** (`studio/WebPrototype/`) and the final **WPF (.NET 8)** desktop application (`OrionStudio.UI/Assets/Icons/`).

## Formats Included
* **`svg/`** — Resolution-independent vector masters (`24×24` / `64×64` `viewBox`), used directly by `WebPrototype` and convertible to WPF `DrawingImage` / `SharpVectors`.
* **`png/`** — Pre-rendered `64×64` transparent 32-bit RGBA `.png` images ready for zero-dependency WPF `<Image Source="Assets/Icons/png/<name>.png" />` binding.
* **`icons-manifest.json`** — Machine-readable index of all 29 icons.

## Icon Categories
* **Brand:** `orion-logo`
* **Colorful Folders (Project Explorer & Asset Browser):** `folder-source`, `folder-raw`, `folder-resources`, `folder-yellow`, `folder-archive`
* **Colorful Domain File Types:** `file-luau`, `file-ngui`, `file-mbin`, `file-delta`, `file-3d`, `file-3d-convert`, `file-dds`, `file-audio`, `file-shader`, `file-anim`
* **Clean Navigation & Toolbar Actions:** `nav-welcome`, `nav-plugins`, `nav-settings`, `nav-modmanager`, `action-new`, `action-save`, `action-pack`, `action-install`, `action-launch`, `action-hotreload`, `action-refresh`, `status-installed`, `status-download`
