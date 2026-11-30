--!strict
--!native
local orion = require("@orion/v1")
local flash_sprint = require("./flash_sprint")

local Mod = {}

function Mod.onBoot()
    orion.runtime.log("INFO", "SuperSpeed_FlashMode booted")
    flash_sprint.onBoot()
end

function Mod.onUnload()
    flash_sprint.onUnload()
end

return Mod
