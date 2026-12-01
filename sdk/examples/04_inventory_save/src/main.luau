--!strict
local nms = require("@orion/v1")
local SaveService = nms:GetService("SaveService")
local InventoryService = nms:GetService("InventoryService")

local Mod = {}

function Mod.onBoot()
    local launches = SaveService:Read("launches", 0)
    SaveService:Write("launches", launches + 1)
    local _has = InventoryService:HasItem("FUEL1")
end

function Mod.onUnload()
    nms:Shutdown()
end

return Mod
