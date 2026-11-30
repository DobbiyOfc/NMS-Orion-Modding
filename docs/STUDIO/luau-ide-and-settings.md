# Luau IDE, IntelliSense & Settings

## 1. Luau Code Editor
Orion Studio includes a dark-themed Luau editor with:
- **IntelliSense / Autocomplete**: Opens automatically on `.`, `:`, `"` (for `orion.globals`, `orion.events`, `orion.domains.recipe`), after typing **2+ characters**, or with **`Ctrl+Space`**. Supports local variable type inference (e.g. `local tel = orion.game.getTelemetry()` → `tel.`).
- **Auto-Close Brackets & Quotes**: Automatically pairs `( )`, `[ ]`, `{ }`, `" "`, and `' '`.
- **Color Picker (`🎨 Color` or `Ctrl+Shift+C`)**: Pick any RGBA/Hex color and insert `"#RRGGBB"`, Luau `{ r, g, b, a }`, or GLSL `vec4(...)`.
- **Preview HUD**: Automatically detects UI calls inside `.luau` files and opens a read-only HUD preview.

![Luau Editor & Workspace](../images/studio/wpf_04_workspace_luau.png)

![Code HUD Preview](../images/studio/wpf_07_code_hud_preview_popup.png)

---

## 2. Live API Browser & Runtime Inspector

![API Browser & Live Runtime](../images/studio/wpf_13_api_browser_and_live_runtime.png)

---

## 3. Configurable Editor Settings

Open **Settings** to customize:
- **Color Theme**: `Orion Dark`, `VS Code Dark+`, or `Monokai`
- **Font Family & Size**: `Cascadia Code`, `Consolas`, `JetBrains Mono`, `Courier New` (`10–24 px`)
- **Tab Size**: `2` or `4` spaces
- **Toggles**: IntelliSense, Auto-Close Brackets & Quotes, Line Numbers, Highlight Current Line, Word Wrap
- **Game Paths & SaveGuard**: Auto-detect *No Man's Sky*, install `winmm.dll`, and create save snapshots.

![Orion Studio Settings](../images/studio/wpf_03_settings.png)
