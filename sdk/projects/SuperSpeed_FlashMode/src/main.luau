--!strict
--!native
local flash_sprint = require("./flash_sprint")

local Mod = {}

function Mod.onBoot()
    print("[SuperSpeed_FlashMode] Booted (@orion/v1)")
    flash_sprint.onBoot()
end

function Mod.onUnload()
    flash_sprint.onUnload()
end

return Mod
