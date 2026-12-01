--!strict
local nms = require("@orion/v1")
local Exosuit = nms:GetService("Exosuit")
local Starship = nms:GetService("Starship")

local Mod = {}

function Mod.onBoot()
    Exosuit.RunSpeed = 24
    Exosuit.WalkSpeed = 12
    Starship.HoverMaxSpeed = 120
end

function Mod.onUnload()
    nms:Shutdown()
end

return Mod
