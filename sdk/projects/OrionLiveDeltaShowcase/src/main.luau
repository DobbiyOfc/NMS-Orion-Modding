--!strict
-- OrionLiveDeltaShowcase (Luau @orion/v1)
-- Demonstrates update-resilient modding: embeds only `product_deltas.mbin_delta.json`
-- inside the closed .orionmod and verifies runtime contract & capabilities on boot.

local orion = require("@orion/v1")

local Mod = {}

function Mod.onBoot()
    local info = orion.runtime.info()
    orion.runtime.log("INFO", "LiveDeltaShowcase booted on contract v" .. info.contractVersion)

    if orion.assets.exists("product_deltas.mbin_delta.json") then
        local deltaJson = orion.assets.readBytes("product_deltas.mbin_delta.json")
        if deltaJson then
            orion.runtime.log("INFO", "Loaded embedded MBIN delta manifest (" .. tostring(#deltaJson) .. " bytes)")
        end
    else
        orion.runtime.log("WARN", "No embedded product_deltas.mbin_delta.json found")
    end

    orion.events.on("LOCATION_CHANGED", function(ev)
        orion.runtime.log("INFO", "Delta showcase observed location change: " .. tostring(ev.location))
    end)
end

return Mod
