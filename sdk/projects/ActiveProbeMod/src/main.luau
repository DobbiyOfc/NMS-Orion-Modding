--!strict
-- Stage 4 Active Learning Mod (Luau port of active_probe_mod.py)
-- Press F9 to cycle gameplay action tags, F10 to export confirmed VTable slots.
local orion = require("@orion/v1")

local Mod = {}
local TAGS = { "OPEN_INVENTORY", "FIRE_WEAPON", "SHIP_TAKEOFF", "SCAN_PLANET", "BUILD_PART" }
local tagIdx = 1

function Mod.onBoot()
    orion.runtime.log("INFO", "ActiveProbeMod booted")
    orion.input.bindHotkey(orion.input.Keys.F9, function()
        tagIdx = (tagIdx % #TAGS) + 1
        local tag = TAGS[tagIdx]
        orion.prober.setTag(tag)
        orion.runtime.log("INFO", "ActiveProbe tag -> " .. tag)
    end)

    orion.input.bindHotkey(orion.input.Keys.F10, function()
        local confirmed = orion.prober.confirmed()
        orion.storage.save("confirmed_slots", { count = #confirmed, slots = confirmed })
        orion.runtime.log("INFO", "Exported " .. tostring(#confirmed) .. " confirmed VTable slots")
    end)
end

function Mod.onUnload()
    orion.prober.detachAll()
end

return Mod
