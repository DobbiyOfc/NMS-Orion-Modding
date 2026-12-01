--!strict
-- OrionLiveDeltaShowcase (@orion/v1)
local nms = require("@orion/v1")
local Environment = nms:GetService("Environment")
local HudService = nms:GetService("HudService")

local Mod = {}

function Mod.onBoot()
    print("[LiveDeltaShowcase] Booted on @orion/v1 v" .. nms.Version)
    HudService:Notify("LiveDeltaShowcase", "Delta showcase active (@orion/v1)", "info", 3.0)

    Environment.LocationChanged:Connect(function(loc: string)
        print("Delta showcase observed location change: " .. tostring(loc))
    end)
end

return Mod
