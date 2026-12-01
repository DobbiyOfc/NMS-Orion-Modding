--!strict
-- OrionCelShadingPro (Luau @orion/v1)
-- Hotkeys:
--   F4 : Cycle Cel-Shading preset (ZeldaBotW -> BorderlandsInk -> SpiderVerseHalftone -> AnimeCrisp -> Off)
--   F5 : Re-apply preset

local nms = require("@orion/v1")
local SaveService = nms:GetService("SaveService")
local InputService = nms:GetService("InputService")
local Environment = nms:GetService("Environment")
local HudService = nms:GetService("HudService")

type CelPreset = {
    name: string,
    bands: number,
    edgeThreshold: number,
    outlinePx: number,
    halftone: number,
    saturation: number,
    enabled: boolean,
}

local PRESETS: { CelPreset } = {
    { name = "ZeldaBotW", bands = 4.0, edgeThreshold = 0.24, outlinePx = 1.15, halftone = 0.0, saturation = 1.16, enabled = true },
    { name = "BorderlandsInk", bands = 5.0, edgeThreshold = 0.16, outlinePx = 1.85, halftone = 0.22, saturation = 1.24, enabled = true },
    { name = "SpiderVerseHalftone", bands = 3.0, edgeThreshold = 0.18, outlinePx = 1.60, halftone = 0.55, saturation = 1.28, enabled = true },
    { name = "AnimeCrisp", bands = 3.0, edgeThreshold = 0.22, outlinePx = 1.20, halftone = 0.0, saturation = 1.20, enabled = true },
    { name = "Off", bands = 0.0, edgeThreshold = 0.0, outlinePx = 0.0, halftone = 0.0, saturation = 1.0, enabled = false },
}

local state = SaveService:Read("cel_config", { presetIdx = 1 })
local presetIdx: number = tonumber(state.presetIdx) or 1
if presetIdx < 1 or presetIdx > #PRESETS then presetIdx = 1 end

local function applyPreset()
    local p = PRESETS[presetIdx]
    Environment.Saturation = p.saturation
    HudService:Notify("OrionCelShadingPro", "Preset: " .. p.name, "info", 2.5)
end

local Mod = {}

function Mod.onBoot()
    applyPreset()

    InputService:BindAction("Cel_Cycle", nms.Enum.KeyCode.F4, function()
        presetIdx = (presetIdx % #PRESETS) + 1
        SaveService:Write("cel_config", { presetIdx = presetIdx })
        applyPreset()
    end)

    InputService:BindAction("Cel_Reapply", nms.Enum.KeyCode.F5, function()
        applyPreset()
    end)
end

function Mod.onUnload()
    Environment:ResetAll()
end

return Mod
