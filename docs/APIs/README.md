# `@orion/v2` & `@orion/v1` Luau APIs & WebDocApi

Every Orion Luau script starts with strict typing and imports `@orion/v2` (recommended) or `@orion/v1`:

```luau
--!strict
local nms = require("@orion/v2")
```

## API Guides in This Folder
0. **[Orion API v2 (`@orion/v2`) — Service-Oriented NMS API](orion-v2.md)** — `Exosuit`, `Starship`, `Exocraft`, `World`, `Environment`, `HudService` (Vulkan Overlay + `@orion/screen` + Toasts + NGUI), `TweenService`, `SaveService`, `GameGlobals` & `OrionSignal`.
1. [Player, Environment, Universe & World](player-and-world.md) — `orion.game`, `orion.player`, `orion.environment`, `orion.universe`, `orion.world`.
2. [Audio, UI, Notifications & Shaders](audio-ui-and-shaders.md) — `orion.audio`, `orion.ui`, `orion.notifications`, `orion.overlay`, `orion.shaders`.
3. [Globals, Events, Services & Storage](globals-events-and-storage.md) — `orion.globals`, `orion.domains`, `orion.scheduler`, `orion.events`, `orion.services`, `orion.storage`, `orion.assets`, `orion.runtime`.
4. [Expanded Gameplay, 3D World, Input & Rendering (Phases 1–4)](expanded-gameplay-and-rendering.md) — `orion.camera`, `orion.transform`, `orion.notifications`, `orion.inventory`, `orion.ship`, `orion.multitool`, `orion.save`, `orion.missions`, `orion.entities`, `orion.physics`, `orion.base`, `orion.render`, Shader Uniforms, Extended Input & Gamepad.
5. [Advanced: `orion.unsafe`, RTTI/VTable & Native C++ Extensions](unsafe-and-native-extensions.md) — opt-in arbitrary memory access, native x64 invoker, dynamic hooks, `orion.rtti`, `orion.prober`, `orion.delta` live arrays, C/C++ DLL extensions, and the single-file hotfix override (`GAMEDATA/MODS/orion_offsets.ini`).

---

## Using the API in VS Code (Without Studio)

1. Install **Luau Language Server (Luau LSP)** in VS Code.
2. Point Luau LSP's definition files to:
   - [sdk/luau/types/orion.v2.d.luau](../../sdk/luau/types/orion.v2.d.luau)
   - [sdk/luau/types/orion.v1.d.luau](../../sdk/luau/types/orion.v1.d.luau)
   - [sdk/luau/types/orion.screen.d.luau](../../sdk/luau/types/orion.screen.d.luau)
3. Write your mod in `src/main.luau` and run `.\orion.bat check <mod_dir>` from the integrated terminal.

---

## Interactive WebDocApi

Orion ships with a searchable offline web API reference at [docs/WebDocApi/index.html](../WebDocApi/index.html).

![Orion WebDocApi](../images/webdocapi.png)

Launch it with the 1-click updater server:

```bat
docs\WebDocApi\docs_site.bat
```
