--!strict
--!native
-- OrionCore Reference Mod (@orion/v1 Service-Oriented API)
local nms = require("@orion/v1")
local Player = nms:GetService("Player")
local Environment = nms:GetService("Environment")
local HudService = nms:GetService("HudService")
local SaveService = nms:GetService("SaveService")
local RunService = nms:GetService("RunService")
local UniverseService = nms:GetService("UniverseService")

local Mod = {}
local elapsed = 0

function Mod.onBoot()
    print("[OrionReferenceMod] Booted (@orion/v1)")
    HudService:Notify("OrionReferenceMod", "Reference Mod active (@orion/v1)", "success", 3.0)

    Environment.LocationChanged:Connect(function(loc: string)
        print("[Location] -> " .. tostring(loc))
    end)

    Environment.StormChanged:Connect(function(active: boolean)
        print("[Environment] Storm active=" .. tostring(active) .. " temp=" .. tostring(Environment.Temperature))
    end)

    RunService.Heartbeat:Connect(function(dt: number)
        elapsed += dt
        if elapsed < 5.0 then return end
        elapsed = 0

        local snap = Player:GetSnapshot()
        local u = UniverseService:GetSnapshot()
        if snap and snap.valid and u and u.valid then
            SaveService:Write("last_snapshot", {
                galaxy = u.galaxyName,
                portal = u.portalAddress,
                units = snap.units,
                nanites = snap.nanites,
                location = snap.location,
            })
        end
    end)
end

return Mod
