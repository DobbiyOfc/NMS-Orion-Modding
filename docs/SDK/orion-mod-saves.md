# Orion Mod Saves (`orion.storage`) & Native Save Editor

Orion Luau mods have built-in, sandboxed JSON persistence via `orion.storage` — no manual file I/O or unsafe permissions required.

---

## 1. Creating & Loading Saves in an Orion Luau Mod

Each mod automatically gets its own isolated save directory:
- **Dev Workspace Mode:** `runtime/mods_data/<mod_id>/<key>.json`
- **Portable Game Mode:** `<NMS>/Binaries/OrionData/<mod_id>/<key>.json`

Use `orion.storage.save(key, table)` and `orion.storage.load(key, defaultTable?)`:

```luau
--!strict
local orion = require("@orion/v1")
local Mod = {}

type PlayerProfile = {
    level: number,
    credits: number,
    unlocked_perks: { string },
}

local DEFAULT_PROFILE: PlayerProfile = {
    level = 1,
    credits = 500,
    unlocked_perks = {},
}

local profile: PlayerProfile = DEFAULT_PROFILE

function Mod.onBoot()
    -- Loads <storage_root>/<mod_id>/profile.json, or returns DEFAULT_PROFILE if not found
    profile = orion.storage.load("profile", DEFAULT_PROFILE)
    orion.runtime.log("INFO", "Loaded mod save! Level=" .. tostring(profile.level))
end

function Mod.addCredits(amount: number)
    profile.credits += amount
    local ok = orion.storage.save("profile", profile)
    if ok then
        orion.runtime.log("INFO", "Saved profile -> credits=" .. tostring(profile.credits))
    end
end

return Mod
```

### Rules & Best Practices
- **Key sanitization:** keys keep only `[A-Za-z0-9_-]` (e.g., `"profile"`, `"slot_1"`, `"turret-config"`).
- **JSON-compatible tables:** store numbers, strings, booleans, arrays, and nested dictionaries (functions/userdata are omitted).
- **Live editing:** you can inspect and edit any `<mod_id>/<key>.json` directly in **Orion Studio → 💾 Save Editor** with automatic backups before every write.

---

## 2. Editing Native No Man's Sky Saves (`.hg`)

In **Orion Studio → 💾 Save Editor**, you can also open native `.hg` saves (`%APPDATA%\HelloGames\NMS\st_*\save*.hg`):
- **Quick Stats:** directly edit `Units`, `Nanites`, `Quicksilver`, `Health`, and `Shield` and click **Apply to JSON**.
- **Full JSON Editor:** edit any field in the decompressed save JSON and click **💾 Save (Auto-Backup)**.
- **Safety:** every save operation automatically creates a timestamped backup under `%APPDATA%\OrionStudio\save_backups\` before overwriting the `.hg` file.
