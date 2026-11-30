--!strict
--!native
-- OrionHypercanes v2.1 — Cinematic 3D Volumetric Hurricane + Smooth Formation/Dissipation + Clear-Sky Mode
-- Built 100% in Luau with `@orion/screen`.
--
-- Hotkeys:
--   F3  : Toggle Mega-Hurricane WITH Storm (smooth 6s formation / 8s dissipation!)
--   F2  : Toggle Mega-Hurricane WITHOUT Storm / Clear Sky (smooth 6s formation / 8s dissipation!)
--   F8  : Toggle Meteorological HUD (`@orion/screen`)
--   F10 : Cycle HUD Radar Mode (AUTO -> SKY RECON -> SEMPRE ON)

local orion = require("@orion/v1")
local OrionScreen = require("@orion/screen")

type RadarMode = "auto" | "sky_recon" | "always"
type HurricaneMode = "off" | "storm" | "clear"

type ConfigState = {
    hudEnabled: boolean,
    modeIdx: number,
}

type HurricaneState = {
    active: boolean,
    intensity: number,
    category: number,
    windKmh: number,
    gustKmh: number,
    pressureHpa: number,
    eyePhase: number,
    biomeTitle: string,
    altitudeMode: string,
    lastCategory: number,
}

local MODES: { RadarMode } = { "auto", "sky_recon", "always" }
local MODE_LABELS: { string } = { "AUTO", "SKY RECON", "SEMPRE ON" }

local saved = orion.storage.load("hypercanes_cfg", { hudEnabled = true, modeIdx = 3 })
local cfg: ConfigState = {
    hudEnabled = if saved.hudEnabled ~= nil then saved.hudEnabled else true,
    modeIdx = tonumber(saved.modeIdx) or 3,
}
if cfg.modeIdx < 1 or cfg.modeIdx > #MODES then
    cfg.modeIdx = 3
end

local storm: HurricaneState = {
    active = false,
    intensity = 0.0,
    category = 0,
    windKmh = 18.0,
    gustKmh = 24.0,
    pressureHpa = 1013.0,
    eyePhase = 0.0,
    biomeTitle = "SUPERCELULA ATMOSFERICA",
    altitudeMode = "SURFACE",
    lastCategory = 0,
}

-- Smooth real-time lifecycle state machine for GPU cloud vortex & NMS storm force
local targetMode: HurricaneMode = "off"
local cloudVortexStrength: number = 0.0  -- 0.0 .. 1.0 -> live GPU shader (env.HurricaneStrength)
local stormForceStrength: number = 0.0   -- 0.0 .. 1.0 -> live NMS weather (sky.ForceStormStrength)
local stormOverrideActive: boolean = false
local clearHoldTimer: number = 0.0       -- Holds ForceStormStrength=0 for 2.5s after dissipation before releasing

-- Embedded miniaudio soundscape handles (100% inside .orionmod, zero external files!)
local windSoundId: number = -1
local thunderCooldown: number = 3.5
local thunderToggle: boolean = false

local BIOME_HURRICANE_NAMES: { [string]: string } = {
    Lush = "FURACAO OCEANICO TROPICAL",
    Toxic = "CICLONE ACIDO CORROSIVO",
    Scorched = "HIPERFURACAO PIROCLASTICO",
    Radioactive = "SUPERCELULA IONIZADA",
    Frozen = "CICLONE CRIOGENICO POLAR",
    Barren = "MEGA-TORMENTA DE AREIA",
    Swamp = "FURACAO PANTANOSO ELETRICO",
    Lava = "TORMENTA VULCANICA DE CINZAS",
    GasGiant = "HIPERFURACAO DE GIGANTE GASOSO",
    Weird = "VORTICE ANOMALO",
}

local CAT_COLORS: { number } = {
    OrionScreen.PALETTE.cyan,    -- Cat 0
    OrionScreen.PALETTE.green,   -- Cat 1
    OrionScreen.PALETTE.amber,   -- Cat 2
    0xFF9838FF,                  -- Cat 3
    OrionScreen.PALETTE.coral,   -- Cat 4
    OrionScreen.PALETTE.magenta, -- Cat 5
}

-- Pure-Luau Declarative Hello Games HUD using @orion/screen
local hud = OrionScreen.new("hypercanes_hud", { visible = true })
local pnl = hud:addPanel("MAIN", 1.8, 2.4, 31.0, 17.5, {
    bg = OrionScreen.PALETTE.glass_bg,
    border = OrionScreen.PALETTE.border,
    accent = OrionScreen.PALETTE.cyan,
})
hud:addLabel("HEADER", "ORION METEO // MEGA-FURACAO", 3.2, 7.5, {
    parent = pnl,
    color = OrionScreen.PALETTE.cyan,
})
hud:addStatusBadge("CAT_BADGE", "CEU CALMO", 62.0, 5.0, 35.0, 18.0, {
    parent = pnl,
    color = OrionScreen.PALETTE.cyan,
})
hud:addLabel("BIOME", "SUPERCELULA ATMOSFERICA [SURFACE]", 3.2, 26.5, {
    parent = pnl,
    color = OrionScreen.PALETTE.white,
})
hud:addProgressBar("WIND_BAR", "VORTICE / VENTO", "18 km/h", 3.2, 42.0, 93.6, 25.0, {
    parent = pnl,
    fillPct = 4,
    color = OrionScreen.PALETTE.cyan,
})
hud:addLabel("METRICS", "RAJADA: 24 km/h  |  PRESSAO: 1013 hPa", 3.2, 71.5, {
    parent = pnl,
    color = OrionScreen.PALETTE.muted,
})
hud:addLabel("KEYS", "[F3] TEMPESTADE  |  [F2] CEU LIMPO  |  [F8] HUD", 3.2, 85.5, {
    parent = pnl,
    color = OrionScreen.PALETTE.amber,
})

local function saveConfig()
    orion.storage.save("hypercanes_cfg", {
        hudEnabled = cfg.hudEnabled,
        modeIdx = cfg.modeIdx,
    })
end

local function computeCategory(windKmh: number): number
    if windKmh >= 252 then return 5 end
    if windKmh >= 209 then return 4 end
    if windKmh >= 178 then return 3 end
    if windKmh >= 154 then return 2 end
    if windKmh >= 119 then return 1 end
    return 0
end

local function setHurricaneMode(newMode: HurricaneMode)
    targetMode = newMode
    if newMode == "storm" then
        cfg.hudEnabled = true
        stormOverrideActive = true
        clearHoldTimer = 0.0
        orion.globals.set("sky", "ForceStormSetting", 1.0)
        orion.globals.set("sky", "MaxStormCloudCover", 0.99)
        orion.globals.set("sky", "InFlightStormStrength", 0.95)
        orion.runtime.log("INFO", "[OrionHypercanes] F3 -> FORMANDO MEGA-FURACAO COM TEMPESTADE (6s)")
    elseif newMode == "clear" then
        cfg.hudEnabled = true
        stormOverrideActive = true
        clearHoldTimer = 0.0
        -- Force storm strength to 0.0 so skies stay sunny/clear while the volumetric mega-hurricane spins!
        orion.globals.set("sky", "ForceStormSetting", 1.0)
        orion.globals.set("sky", "ForceStormStrength", 0.0)
        orion.globals.set("sky", "MaxCloudCover", 0.85)
        orion.runtime.log("INFO", "[OrionHypercanes] F2 -> FORMANDO MEGA-FURACAO SEM TEMPESTADE / CEU LIMPO (6s)")
    else
        -- Keep ForceStormSetting=1 while ForceStormStrength smoothly ramps down to 0.0 -> real dissipation!
        clearHoldTimer = 2.5
        orion.runtime.log("INFO", "[OrionHypercanes] DISSIPANDO MEGA-FURACAO SUAVEMENTE (8s)...")
    end
end

local function stepLifecycleAndTelemetry(dt: number)
    local env = orion.environment.get()
    local player = orion.player.get()
    local biome = orion.environment.getBiome()

    -- 1. Smoothly animate volumetric cloud vortex (6s formation, 8s dissipation!)
    local targetVortex = if targetMode ~= "off" then 1.0
        elseif env.valid and env.isStorm then 0.85
        else 0.0

    local vortexRate = if targetVortex > cloudVortexStrength then (1.0 / 6.0) else (1.0 / 8.0)
    if cloudVortexStrength < targetVortex then
        cloudVortexStrength = math.min(targetVortex, cloudVortexStrength + dt * vortexRate)
    elseif cloudVortexStrength > targetVortex then
        cloudVortexStrength = math.max(targetVortex, cloudVortexStrength - dt * vortexRate)
    end
    -- Push smooth live strength straight to GPU cloud shader (cGcEnvironmentGlobals.AbsorptionFactor)
    orion.globals.set("env", "HurricaneStrength", cloudVortexStrength)

    -- 2. Smoothly animate NMS storm force (ramping to 0.0 actually dissipates the storm & tornado!)
    local targetStorm = if targetMode == "storm" then 1.0 else 0.0
    local stormRate = if targetStorm > stormForceStrength then (1.0 / 5.0) else (1.0 / 7.5)
    if stormForceStrength < targetStorm then
        stormForceStrength = math.min(targetStorm, stormForceStrength + dt * stormRate)
    elseif stormForceStrength > targetStorm then
        stormForceStrength = math.max(targetStorm, stormForceStrength - dt * stormRate)
    end

    if stormOverrideActive then
        orion.globals.set("sky", "ForceStormSetting", 1.0)
        orion.globals.set("sky", "ForceStormStrength", stormForceStrength)
        if targetMode == "off" and stormForceStrength <= 0.001 and cloudVortexStrength <= 0.001 then
            clearHoldTimer -= dt
            if clearHoldTimer <= 0.0 then
                stormOverrideActive = false
                orion.globals.set("sky", "ForceStormSetting", 0.0)
                orion.globals.set("sky", "ForceStormStrength", 0.0)
                orion.runtime.log("INFO", "[OrionHypercanes] Mega-Furacao completamente dissipado (clima natural restaurado)")
            end
        end
    end

    -- 3. Update meteorological telemetry
    if not env.valid or not player.valid then
        storm.active = false
        return
    end

    if biome.valid and biome.biomeName ~= "" then
        storm.biomeTitle = BIOME_HURRICANE_NAMES[biome.biomeName] or ("FURACAO " .. string.upper(biome.biomeName))
    end

    if player.isInSpace then
        storm.altitudeMode = "ORBITAL"
    elseif player.inShipAtmosphere then
        storm.altitudeMode = "SKY RECON"
    else
        storm.altitudeMode = "SURFACE"
    end

    storm.intensity = cloudVortexStrength
    storm.eyePhase = (storm.eyePhase + dt * (0.18 + storm.intensity * 0.24)) % (math.pi * 2)
    local gustWave = math.sin(storm.eyePhase * 2.3) * 0.5 + 0.5

    storm.windKmh = orion.math.lerp(18.0, 298.0, storm.intensity)
    storm.gustKmh = storm.windKmh + (10.0 + gustWave * 46.0) * storm.intensity
    storm.pressureHpa = orion.math.lerp(1013.0, 880.0, storm.intensity)
    storm.category = computeCategory(storm.windKmh)
    storm.active = storm.intensity > 0.04 or env.isStorm
end

local function refreshHud()
    local mode = MODES[cfg.modeIdx]
    local shouldShow = cfg.hudEnabled and (
        targetMode ~= "off"
        or cloudVortexStrength > 0.02
        or mode == "always"
        or (mode == "sky_recon" and storm.altitudeMode == "SKY RECON")
        or (mode == "auto" and storm.active)
    )

    hud:setVisible(shouldShow)
    if not shouldShow then
        return
    end

    local accent = CAT_COLORS[storm.category + 1] or OrionScreen.PALETTE.cyan
    local phaseTag = ""
    if targetMode == "off" and cloudVortexStrength > 0.02 then
        phaseTag = "DISSIPANDO..."
        accent = OrionScreen.PALETTE.amber
    elseif targetMode ~= "off" and cloudVortexStrength < 0.96 then
        phaseTag = "FORMANDO..."
    elseif targetMode == "clear" then
        phaseTag = "CEU LIMPO CAT " .. tostring(math.max(1, storm.category))
    elseif storm.category >= 5 then
        phaseTag = "CAT 5 HYPERCANE"
    elseif storm.category >= 1 then
        phaseTag = "CATEGORIA " .. tostring(storm.category)
    else
        phaseTag = "CEU CALMO"
    end

    local f3State = if targetMode == "storm" then "ON" else "OFF"
    local f2State = if targetMode == "clear" then "ON" else "OFF"

    hud:setColor("MAIN", accent)
    hud:setColor("HEADER", accent)
    hud:setBadge("CAT_BADGE", phaseTag, accent)
    hud:setText("BIOME", storm.biomeTitle .. " [" .. storm.altitudeMode .. "]")
    hud:setBar("WIND_BAR", math.max(4.0, cloudVortexStrength * 100.0), string.format("%.0f km/h (%.0f%%)", storm.windKmh, cloudVortexStrength * 100.0), accent)
    hud:setText("METRICS", string.format("RAJADA: %.0f km/h  |  PRESSAO: %.0f hPa", storm.gustKmh, storm.pressureHpa))
    hud:setText("KEYS", "[F3] TEMPESTADE:" .. f3State .. " | [F2] CEU LIMPO:" .. f2State .. " | [F8] HUD")
    hud:render()
end

local Mod = {}

function Mod.onBoot()
    orion.runtime.log("INFO", "OrionHypercanes v2.1 booted (3D Stadium-Effect Clouds + F2 Clear-Sky + Smooth Dissipation)")

    -- Ensure clean initial state (0.0 until user activates or natural storm arrives)
    orion.globals.set("env", "HurricaneStrength", 0.0)

    orion.input.bindHotkey(orion.input.Keys.F3, function()
        if targetMode == "storm" then
            setHurricaneMode("off")
        else
            setHurricaneMode("storm")
        end
        refreshHud()
    end)

    orion.input.bindHotkey(orion.input.Keys.F2, function()
        if targetMode == "clear" then
            setHurricaneMode("off")
        else
            setHurricaneMode("clear")
        end
        refreshHud()
    end)

    orion.input.bindHotkey(orion.input.Keys.F8, function()
        cfg.hudEnabled = not cfg.hudEnabled
        saveConfig()
        refreshHud()
    end)

    orion.input.bindHotkey(orion.input.Keys.F10, function()
        cfg.modeIdx = (cfg.modeIdx % #MODES) + 1
        saveConfig()
        refreshHud()
    end)

    orion.services.register("hypercanes.state", function(_req)
        return {
            mode = targetMode,
            vortexStrength = cloudVortexStrength,
            stormStrength = stormForceStrength,
            category = storm.category,
            windKmh = storm.windKmh,
            pressureHpa = storm.pressureHpa,
            biomeTitle = storm.biomeTitle,
            altitudeMode = storm.altitudeMode,
        }
    end)

    -- Smooth 10 Hz GPU animation, lightweight 3.3 Hz HUD redraw (zero CPU stutter!)
    refreshHud()
    local hudTick = 0
    orion.scheduler.every(0.10, function()
        stepLifecycleAndTelemetry(0.10)
        hudTick += 1
        if hudTick % 3 == 0 then
            refreshHud()
        end
    end)
end

function Mod.onUnload()
    if windSoundId >= 0 and orion.capabilities.has("audio.2d") then
        orion.audio.stop(windSoundId)
        windSoundId = -1
    end
    orion.globals.set("env", "HurricaneStrength", 0.0)
    orion.globals.set("sky", "ForceStormSetting", 0.0)
    orion.globals.set("sky", "ForceStormStrength", 0.0)
    hud:setVisible(false)
end

return Mod
