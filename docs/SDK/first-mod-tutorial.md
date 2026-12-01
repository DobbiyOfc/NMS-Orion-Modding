# Tutorial: Build Your First Orion Mod

This step-by-step guide walks you through creating, testing, packing, and installing a complete *No Man's Sky* mod called **`StormBonus`**.

To make sure you can **see it working immediately in-game**, `StormBonus` includes:
1. **An instant on-screen notification** (`orion.notifications.show`) when you load into the game.
2. **A live hotkey (`F8`)** that displays your current planet, biome, temperature, and stats on screen, and toggles **Instant Scan** (`orion.domains.recipe`).
3. **Automatic storm rewards**: whenever a storm starts (`STORM_STARTED`), you get **+25 Nanites**, an on-screen notification, and persistent stat tracking via `orion.storage`.

You can follow **Path A (VS Code + Terminal, no Studio required)** or **Path B (Orion Studio)**.

---

## Step 1: Create the Project

### Path A — Terminal (SDK Only)
```powershell
.\orion.bat new StormBonus --dir sdk\projects\StormBonus
```

### Path B — Orion Studio
1. Launch `OrionStudio.exe` (`studio\dist\OrionStudio.exe`).
2. Click **New Mod Project** on the Welcome screen, name it `StormBonus`, and choose `sdk\projects\StormBonus`.

![New Mod Project Dialog](../images/studio/wpf_09_new_project_dialog.png)

This scaffolds the standard mod folder:
```text
sdk/projects/StormBonus/
├── orion_mod.json
└── src/
    └── main.luau
```

---

## Step 2: Configure `orion_mod.json`

Open `sdk\projects\StormBonus\orion_mod.json` and check the manifest fields:

```json
{
  "id": "storm_bonus",
  "name": "Storm Bonus",
  "version": "1.0.0",
  "author": "YourName",
  "api_version": "1.0",
  "entry": "main",
  "max_frame_budget_ms": 1.0,
  "max_memory_mb": 32,
  "permissions": [],
  "codegen": ["main"]
}
```

- `id`: Unique lowercase identifier used for install/uninstall and per-mod storage isolation.
- `entry`: Entry module inside `src/` (`"main"` loads `src/main.luau`).
- `max_frame_budget_ms` / `max_memory_mb`: Safety guardrails enforced by `OrionCore.dll`.

---

## Step 3: Write the Mod Logic in `src/main.luau`

The template created in `sdk\projects\StormBonus\src\main.luau` already has a `Mod.onBoot()` entry point. Edit `src/main.luau` so it looks like this:

```luau
--!strict
--!native
local orion = require("@orion/v1")

local Mod = {}

local saveData = orion.storage.load("storm_stats", {
    stormsSurvived = 0,
    nanitesEarned = 0,
})
local instantScanOn: boolean = false
local announcedInWorld: boolean = false

function Mod.onBoot()
    orion.runtime.log("INFO", "StormBonus booted! Storms survived: " .. tostring(saveData.stormsSurvived))

    -- 1. Show a visible toast as soon as the player finishes loading into a planet or space
    orion.scheduler.every(2.0, function()
        if announcedInWorld then
            return
        end
        local p = orion.player.get()
        local biome = orion.environment.getBiome()
        if p.valid then
            announcedInWorld = true
            local place = biome.valid and biome.biomeName or "Deep Space"
            orion.notifications.show("StormBonus Active", place .. " | Press F8 for Status", 5.0, "info")
        end
    end)

    -- 2. Press F8 anytime in-game to see live environment stats and toggle Instant Scan
    orion.input.bindHotkey(orion.input.Keys.F8, function()
        local p = orion.player.get()
        local env = orion.environment.get()
        local biome = orion.environment.getBiome()

        instantScanOn = not instantScanOn
        orion.domains.recipe("multitool.instant_scan", instantScanOn)

        local scanLabel = instantScanOn and "ON" or "OFF"
        local temp = env.valid and string.format("%.1fC", env.temperature) or "N/A"
        local biomeName = biome.valid and biome.biomeName or "Space"
        local units = p.valid and tostring(p.units) or "0"

        orion.notifications.show(
            "StormBonus",
            string.format(
                "%s (%s) | Storms: %d | Instant Scan: %s | Units: %s",
                biomeName,
                temp,
                saveData.stormsSurvived or 0,
                scanLabel,
                units
            ),
            4.5,
            "info"
        )
    end)

    -- 3. Automatically award +25 Nanites whenever a storm begins
    orion.events.on("STORM_STARTED", function(ev)
        local p = orion.player.get()
        if not p.valid then
            return
        end

        saveData.stormsSurvived = (saveData.stormsSurvived or 0) + 1
        saveData.nanitesEarned = (saveData.nanitesEarned or 0) + 25
        orion.player.awardNanites(25)
        orion.storage.save("storm_stats", saveData)

        local temp = tonumber(ev.temp_c) or 0
        orion.notifications.show(
            "StormBonus",
            string.format("Storm #%d (%.1fC) -> +25 Nanites!", saveData.stormsSurvived, temp),
            4.0,
            "success"
        )
        orion.runtime.log("INFO", "[StormBonus] Awarded +25 Nanites on storm #" .. tostring(saveData.stormsSurvived))
    end)
end

function Mod.onUnload()
    if instantScanOn then
        orion.domains.recipe("multitool.instant_scan", false)
    end
end

return Mod
```

> **Tip**: In VS Code (with the Luau LSP extension) or Orion Studio, typing `orion.` triggers full autocomplete and `--!strict` type checking from `sdk/luau/types/orion.v1.d.luau`.

![Orion Studio Luau IDE](../images/studio/wpf_04_workspace_luau.png)

---

## Step 4: Validate, Pack & Install

### Path A — Terminal (SDK Only)
```powershell
# 1. Typecheck (--!strict) and validate orion_mod.json
.\orion.bat check sdk\projects\StormBonus

# 2. Build into a distributable .orionmod archive
.\orion.bat build sdk\projects\StormBonus --out storm_bonus.orionmod

# 3. Ensure OrionCore.dll + winmm.dll are installed in NMS\Binaries\
.\orion.bat install-runtime

# 4. Install the mod into NMS\GAMEDATA\MODS\
.\orion.bat install storm_bonus.orionmod
```

### Path B — Orion Studio
1. Open `sdk\projects\StormBonus\src\main.luau` in the **Code** tab.
2. Click **Build → Check** to verify `--!strict` types.
3. Click **Build → Pack & Deploy** to compile and install directly into `NMS\GAMEDATA\MODS\`.

---

## Step 5: See It Working In-Game

1. Launch *No Man's Sky* (via Steam or **Launch Game** in Orion Studio) and load any save.
2. **Right after loading in**, you will see an on-screen notification:
   `StormBonus Active | <Biome> | Press F8 for Status`
3. **Press `F8`** at any time to see your live biome, temperature, storm count, and Units on screen, and to toggle **Instant Scan** on your Multi-Tool.
4. When a storm hits, you will automatically receive **+25 Nanites** and another on-screen notification.
5. You can also inspect runtime logs in `orion_luau.log` (inside `runtime\mods_data\` or `GAMEDATA\MODS\`) or the Studio **Live Telemetry** panel.

---

## Next Steps
- **Share your mod**: Follow [Publishing for Nexus Mods](nexus-publishing.md) to export a `Standalone` or `ModManager` `.zip`.
- **Add custom native HUD panels**: See [Audio, UI & Shaders API](../APIs/audio-ui-and-shaders.md) and test `.MBIN` / Luau UI layouts with **Preview HUD** in [Luau IDE & Settings](../STUDIO/luau-ide-and-settings.md).
- **Patch game tables without conflicts**: Add `.mbin_delta.json` patches as described in [Data Deltas, UI & Shaders](../MODULES/data-ui-and-shaders.md).
