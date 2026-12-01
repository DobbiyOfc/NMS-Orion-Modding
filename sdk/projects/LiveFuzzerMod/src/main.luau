--!strict
-- Live Diagnostics & API Fuzzer Mod (@orion/v1)
local nms = require("@orion/v1")
local InputService = nms:GetService("InputService")
local SaveService = nms:GetService("SaveService")
local HudService = nms:GetService("HudService")

local Mod = {}

function Mod.onBoot()
    print("[LiveFuzzerMod] Booted (@orion/v1)")
    InputService:BindAction("Fuzzer_Dump", nms.Enum.KeyCode.F11, function()
        local services = nms:ListServices()
        SaveService:Write("fuzzer_report", {
            serviceCount = #services,
            services = services,
            version = nms.Version,
        })
        HudService:Notify("LiveFuzzerMod", "Saved " .. tostring(#services) .. " service checks", "success", 2.5)
    end)
end

return Mod
