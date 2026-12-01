--!strict
local nms = require("@orion/v1")
local HudService = nms:GetService("HudService")
local RunService = nms:GetService("RunService")

local Mod = {}
local conn: any = nil

function Mod.onBoot()
    HudService:Notify("HUD Events", "Example loaded", "success", 2.5)
    conn = RunService.Heartbeat:Connect(function(_dt: number)
        -- Frame-safe heartbeat handler
    end)
end

function Mod.onUnload()
    if conn then
        conn:Disconnect()
        conn = nil
    end
    nms:Shutdown()
end

return Mod
