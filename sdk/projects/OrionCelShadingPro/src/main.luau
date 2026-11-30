--!strict
-- OrionCelShadingPro (Luau @orion/v1)
-- Hotkeys:
--   F6 : Cycle Cel-Shading preset (ZeldaBotW -> BorderlandsInk -> SpiderVerseHalftone -> AnimeCrisp -> Off)
--   F9 : Re-apply embedded SPIR-V Vulkan shader override (moved from F7 to avoid conflict with OrionTurret)

local orion = require("@orion/v1")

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


local TARGET_SHADER_HASH = 0xA71A5CE100000001
local SPV_ASSET = "cel_shading_advanced.frag.spv"

local state = orion.storage.load("cel_config", { presetIdx = 1 })
local presetIdx: number = tonumber(state.presetIdx) or 1
if presetIdx < 1 or presetIdx > #PRESETS then presetIdx = 1 end

local function applyPreset()
    local p = PRESETS[presetIdx]
    if not orion.capabilities.has("shaders.vulkan") then
        orion.runtime.log("WARN", "shaders.vulkan unavailable; using material-only cel mode")
        return
    end
    if not p.enabled then
        orion.shaders.removeOverride(TARGET_SHADER_HASH)
        orion.runtime.log("INFO", "Cel-Shading disabled (Off)")
        return
    end
    local spv = orion.assets.readBytes(SPV_ASSET)
    if spv and #spv > 0 then
        orion.shaders.installHook()
        orion.shaders.registerOverride(TARGET_SHADER_HASH, spv)
        orion.runtime.log("INFO", "Active preset -> " .. p.name .. " (bands=" .. tostring(p.bands) .. ", ink=" .. tostring(p.outlinePx) .. "px)")
    else
        orion.runtime.log("WARN", "Embedded SPIR-V not found: " .. SPV_ASSET)
    end
end

local Mod = {}

function Mod.onBoot()
    applyPreset()

    orion.input.bindHotkey(orion.input.Keys.F4, function()
        presetIdx = (presetIdx % #PRESETS) + 1
        orion.storage.save("cel_config", { presetIdx = presetIdx })
        applyPreset()
    end)

    orion.services.register("cel.preset", function(_req)
        local p = PRESETS[presetIdx]
        return { name = p.name, enabled = p.enabled, bands = p.bands, outlinePx = p.outlinePx }
    end)

    orion.input.bindHotkey(orion.input.Keys.F5, function()
        applyPreset()
    end)
end

function Mod.onUnload()
    if orion.capabilities.has("shaders.vulkan") then
        orion.shaders.removeOverride(TARGET_SHADER_HASH)
    end
end

return Mod
