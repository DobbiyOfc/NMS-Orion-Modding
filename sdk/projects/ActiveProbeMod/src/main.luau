--!strict
-- Stage 4 Active Learning Mod (@orion/v1)
local nms = require("@orion/v1")
local InputService = nms:GetService("InputService")
local SaveService = nms:GetService("SaveService")
local HudService = nms:GetService("HudService")

local Mod = {}
local TAGS = { "OPEN_INVENTORY", "FIRE_WEAPON", "SHIP_TAKEOFF", "SCAN_PLANET", "BUILD_PART" }
local tagIdx = 1

function Mod.onBoot()
    print("[ActiveProbeMod] Booted (@orion/v1)")
    InputService:BindAction("Probe_CycleTag", nms.Enum.KeyCode.F9, function()
        tagIdx = (tagIdx % #TAGS) + 1
        local tag = TAGS[tagIdx]
        HudService:Notify("ActiveProbeMod", "Tag -> " .. tag, "info", 2.5)
    end)

    InputService:BindAction("Probe_Export", nms.Enum.KeyCode.F10, function()
        SaveService:Write("confirmed_slots", { activeTag = TAGS[tagIdx] })
        HudService:Notify("ActiveProbeMod", "Saved tag state", "success", 2.5)
    end)
end

return Mod
