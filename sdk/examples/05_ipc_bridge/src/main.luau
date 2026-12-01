--!strict
local nms = require("@orion/v1")
local orion = nms.v1

local Mod = {}

function Mod.onBoot()
    if orion and orion.services then
        orion.services.register("example.ping", function(payload: any)
            return { ok = true, echo = payload }
        end)
    end
end

function Mod.onUnload()
    nms:Shutdown()
end

return Mod
