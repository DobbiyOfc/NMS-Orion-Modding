--!strict
-- Pilot Mod: NaniteHud ported to Orion NLM (@orion/v1)
-- Demonstrates event-driven UI, budgeted interval polling, distributed async task,
-- capability negotiation, and isolated per-mod storage.

local orion = require("@orion/v1")

local LAYER = "nanite_hud"
local MBIN_PATH = "UI/HUD/NANITE_TERMINAL.MBIN"
local NANITE_REWARD = 1000

local visible = false
local saveData = orion.storage.load("save", { totalClaimed = 0 })

local Mod = {}

function Mod.onBoot()
    if not orion.capabilities.has("ui.nativeLayers") then
        orion.runtime.log("WARN", "ui.nativeLayers unavailable; running in degraded mode")
        return
    end

    orion.ui.registerLayer(LAYER, MBIN_PATH, { captureMouse = true })
    orion.ui.setText(LAYER, "TXT_TOTAL", "Total: " .. tostring(saveData.totalClaimed))

    -- UI Priority (event-driven: 0 CPU cost when idle)
    orion.input.bindHotkey(orion.input.Keys.L, function()
        visible = not visible
        orion.ui.setVisible(LAYER, visible)
    end)

    orion.ui.bindButton(LAYER, "BTN_NANITES", { x = 39.44, y = 15.05, w = 21.12, h = 3.60 }, function(_clicks: number)
        if orion.capabilities.has("game.awardNanites") then
            if orion.game.awardNanites(NANITE_REWARD) then
                saveData.totalClaimed = (saveData.totalClaimed or 0) + NANITE_REWARD
                orion.storage.save("save", saveData)
                orion.ui.setText(LAYER, "TXT_TOTAL", "Total: " .. tostring(saveData.totalClaimed))
                orion.events.emit("NANITE_HUD_CLAIMED", { total = saveData.totalClaimed })
            end
        end
    end)

    -- Secondary system (interval-based, staggered by native scheduler)
    orion.scheduler.every(0.5, function()
        if visible then
            local tel = orion.game.getTelemetry()
            orion.ui.setText(LAYER, "TXT_LOC", tel.locationName)
        end
    end)

    -- Distributed background task (cooperative yield across frames)
    orion.scheduler.spawn("warm_cache", function()
        local sum = 0
        for i = 1, 500 do
            sum += i
            if i % 100 == 0 then
                orion.scheduler.yield()
            end
        end
        orion.runtime.log("INFO", "NaniteHud warm_cache complete: " .. tostring(sum))
    end)
end

function Mod.onUnload()
    orion.ui.setVisible(LAYER, false)
end

return Mod
