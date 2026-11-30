--!strict
--!native
-- OrionCore Reference Mod (Luau port of orion_reference_mod)
-- Demonstrates Player, Environment, Universe, UI Observer, Event System 2.0, and Interactive Machine.
local orion = require("@orion/v1")

local Mod = {}

function Mod.onBoot()
    orion.runtime.log("INFO", "OrionReferenceMod booted (Luau v5.0)")
    orion.world.registerInteractToken("REF_MACHINE", "ORION_REF_MACHINE")

    orion.events.on("LOCATION_CHANGED", function(ev)
        orion.runtime.log("INFO", "[Location] -> " .. tostring(ev.location))
    end)

    orion.events.on("STORM_STARTED", function(ev)
        orion.runtime.log("INFO", "[Environment] Storm started at " .. tostring(ev.temp_c) .. "C")
    end)

    orion.events.on("STORM_ENDED", function(ev)
        orion.runtime.log("INFO", "[Environment] Storm ended at " .. tostring(ev.temp_c) .. "C")
    end)

    orion.events.on("WORLD_INTERACT", function(ev)
        if ev.tag == "REF_MACHINE" then
            orion.player.awardNanites(50)
            orion.runtime.log("INFO", "[InteractiveMachine] Awarded 50 Nanites")
        end
    end)

    orion.events.on("UI_OPEN", function(ev)
        orion.runtime.log("INFO", "[UIObserver] Opened category=" .. tostring(ev.category))
    end)

    orion.scheduler.every(5.0, function()
        local p = orion.player.get()
        local u = orion.universe.get()
        if p.valid and u.valid then
            orion.storage.save("last_snapshot", {
                galaxy = u.galaxyName,
                portal = u.portalAddress,
                units = p.units,
                nanites = p.nanites,
                location = p.location,
            })
        end
    end)
end

return Mod
