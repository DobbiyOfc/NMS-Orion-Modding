--!strict
local nms = require("@orion/v1")
local HudService = nms:GetService("HudService")

local Mod = {}

function Mod.onBoot()
    local screen = HudService:CreateScreen("example_menu", { interactive = true, cursorStyle = "nms_ring" })
    if screen then
        screen:addPanel("MAIN", 0.1, 0.1, 0.28, 0.32)
        screen:addLabel("TITLE", "ORION EXAMPLE MENU", 0.12, 0.13)
    end
end

function Mod.onUnload()
    nms:Shutdown()
end

return Mod
