# `@orion/v1` Luau API & WebDocApi

Every Orion Luau script starts with strict typing and imports `@orion/v1`:

```luau
--!strict
local nms = require("@orion/v1")
```

## API Guides in This Folder
1. **[Orion API v1 (`@orion/v1`) — Service-Oriented NMS API](orion-v1.md)** — `Exosuit`, `Starship`, `Exocraft`, `World`, `Environment`, `HudService` (Vulkan Overlay + `@orion/screen` + Toasts + NGUI), `TweenService`, `SaveService`, `GameGlobals` & `OrionSignal`.
2. [Advanced: `orion.unsafe`, RTTI/VTable & Native C++ Extensions](unsafe-and-native-extensions.md) — opt-in arbitrary memory access, native x64 invoker, dynamic hooks, RTTI, live arrays, C/C++ DLL extensions, and the single-file hotfix override (`GAMEDATA/MODS/orion_offsets.ini`).

---

## Using the API in VS Code (Without Studio)

1. Install **Luau Language Server (Luau LSP)** in VS Code.
2. Point Luau LSP's definition files to:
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
