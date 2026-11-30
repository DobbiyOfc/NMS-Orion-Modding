--!strict
-- Live Diagnostics & API Fuzzer Mod (Luau port of live_fuzzer_mod.py)
-- Exercises all safe API namespaces and dumps selftest snapshot on F11.
local orion = require("@orion/v1")

local Mod = {}

function Mod.onBoot()
    orion.runtime.log("INFO", "LiveFuzzerMod booted")
    orion.input.bindHotkey(orion.input.Keys.F11, function()
        local snap = orion.inspect.selftest()
        local eq = orion.inspect.eventQueueStats()
        local ov = orion.inspect.overlayStats()
        orion.storage.save("fuzzer_report", {
            namespaces = #orion.inspect.namespaces(),
            rtti = orion.rtti.summary(),
            eventQueue = eq,
            overlay = ov,
            selftestValid = snap ~= nil,
        })
        orion.runtime.log("INFO", "LiveFuzzer selftest saved")
    end)
end

return Mod
