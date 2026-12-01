--!strict
--!native
-- OrionHyperRealRT v1.2 — Hyper-Realistic Shaders & Screen-Space Post-Processing Shader Suite
-- 100% 1:1 Native Hello Games NGUI (`OrionScreen.native`) with official NMS fonts,
-- rounded glass panels, gradients, SlowCursorOnHover, Wwise FE_HOVER/FE_CLICK/FE_BACK SFX,
-- and the official Hello Games circular cursor (`CURSOR.OUTEREMPTY.DDS` + `CURSOR.CENTER.DDS`)!
--
-- Hotkeys:
--   F6         : Open / Close Graphics Studio & Ray Tracing (despluga cursor nativo do NMS)
--   F9         : Comparacao rapida A/B (HyperReal RT <-> Vanilla)
--   UP / DOWN  : Selecionar opcao (com menu aberto)
--   LEFT/RIGHT : Ajustar valor em tempo real na GPU (com menu aberto)
--   ESC / RMB  : Fechar menu e devolver cursor para a camera

local orion = require("@orion/v1")
local OrionScreen = require("@orion/screen")
local SHADERS = require("./shader_manifest")
local UILayout = require("./ui_layout")

type GraphicsConfig = {
    preset: string,
    rtReflect: number,
    rtgi: number,
    rtao: number,
    fresnel: number,
    tonemapMode: number, -- 0=AgX, 1=ACES, 2=Natural, 3=Vanilla
    exposure: number,
    contrast: number,
    saturation: number,
    sharpness: number,
    bloom: number,
    vignette: number,
}

type OptionSpec = {
    key: string,
    uiKey: string, -- short <= 5 char ID so every TkID0x10 stays well under 15 chars!
    label: string,
    min: number,
    max: number,
    step: number,
    kind: "pct" | "float" | "tonemap",
}

local TONEMAP_NAMES: { [number]: string } = {
    [0] = "AgX Photoreal",
    [1] = "ACES Cinema",
    [2] = "Natural HDR",
    [3] = "Vanilla Off",
}

local PRESETS: { [string]: GraphicsConfig } = {
    ULTRA_RT = {
        preset = "ULTRA_RT",
        rtReflect = 1.25, rtgi = 1.00, rtao = 0.85, fresnel = 0.80,
        tonemapMode = 0.0, exposure = 1.04, contrast = 1.12, saturation = 1.06,
        sharpness = 0.55, bloom = 0.45, vignette = 0.22,
    },
    CINEMA = {
        preset = "CINEMA",
        rtReflect = 1.40, rtgi = 1.15, rtao = 1.00, fresnel = 1.00,
        tonemapMode = 1.0, exposure = 1.02, contrast = 1.22, saturation = 1.02,
        sharpness = 0.45, bloom = 0.65, vignette = 0.38,
    },
    PERFORMANCE = {
        preset = "PERFORMANCE",
        rtReflect = 1.10, rtgi = 0.00, rtao = 0.00, fresnel = 0.60,
        tonemapMode = 0.0, exposure = 1.04, contrast = 1.10, saturation = 1.06,
        sharpness = 0.50, bloom = 0.35, vignette = 0.15,
    },
    VANILLA = {
        preset = "VANILLA",
        rtReflect = 1.00, rtgi = 0.00, rtao = 0.00, fresnel = 0.00,
        tonemapMode = 3.0, exposure = 1.00, contrast = 1.00, saturation = 1.00,
        sharpness = 0.00, bloom = 0.00, vignette = 0.00,
    },
}

local OPTIONS: { OptionSpec } = {
    { key = "rtReflect",   uiKey = "ref", label = "SSR Reflections",         min = 0.00, max = 2.00, step = 0.05, kind = "pct" },
    { key = "rtgi",        uiKey = "gi",  label = "RTGI (Luz Global)",   min = 0.00, max = 2.00, step = 0.05, kind = "pct" },
    { key = "rtao",        uiKey = "ao",  label = "RTAO (Sombras)",      min = 0.00, max = 1.50, step = 0.05, kind = "pct" },
    { key = "fresnel",     uiKey = "frs", label = "Fresnel / Clearcoat", min = 0.00, max = 1.50, step = 0.05, kind = "pct" },
    { key = "tonemapMode", uiKey = "tm",  label = "Tonemapper",          min = 0.00, max = 3.00, step = 1.00, kind = "tonemap" },
    { key = "exposure",    uiKey = "exp", label = "Exposicao HDR",       min = 0.70, max = 1.40, step = 0.02, kind = "float" },
    { key = "contrast",    uiKey = "cnt", label = "Filmic Contrast",   min = 0.80, max = 1.45, step = 0.02, kind = "float" },
    { key = "saturation",  uiKey = "sat", label = "Saturacao / Cor",     min = 0.70, max = 1.40, step = 0.02, kind = "float" },
    { key = "sharpness",   uiKey = "shp", label = "Nitidez CAS",         min = 0.00, max = 1.50, step = 0.05, kind = "pct" },
    { key = "bloom",       uiKey = "blm", label = "Bloom / Halation",    min = 0.00, max = 1.50, step = 0.05, kind = "pct" },
    { key = "vignette",    uiKey = "vig", label = "Lens Vignette",    min = 0.00, max = 1.00, step = 0.05, kind = "pct" },
}

local function cloneConfig(src: GraphicsConfig): GraphicsConfig
    return {
        preset = src.preset, rtReflect = src.rtReflect, rtgi = src.rtgi, rtao = src.rtao,
        fresnel = src.fresnel, tonemapMode = src.tonemapMode, exposure = src.exposure,
        contrast = src.contrast, saturation = src.saturation, sharpness = src.sharpness,
        bloom = src.bloom, vignette = src.vignette,
    }
end

local savedRaw = orion.storage.load("hyperreal_rt_cfg", PRESETS.ULTRA_RT)
local cfg: GraphicsConfig = {
    preset = tostring(savedRaw.preset or "ULTRA_RT"),
    rtReflect = tonumber(savedRaw.rtReflect) or PRESETS.ULTRA_RT.rtReflect,
    rtgi = tonumber(savedRaw.rtgi) or PRESETS.ULTRA_RT.rtgi,
    rtao = tonumber(savedRaw.rtao) or PRESETS.ULTRA_RT.rtao,
    fresnel = tonumber(savedRaw.fresnel) or PRESETS.ULTRA_RT.fresnel,
    tonemapMode = tonumber(savedRaw.tonemapMode) or PRESETS.ULTRA_RT.tonemapMode,
    exposure = tonumber(savedRaw.exposure) or PRESETS.ULTRA_RT.exposure,
    contrast = tonumber(savedRaw.contrast) or PRESETS.ULTRA_RT.contrast,
    saturation = tonumber(savedRaw.saturation) or PRESETS.ULTRA_RT.saturation,
    sharpness = tonumber(savedRaw.sharpness) or PRESETS.ULTRA_RT.sharpness,
    bloom = tonumber(savedRaw.bloom) or PRESETS.ULTRA_RT.bloom,
    vignette = tonumber(savedRaw.vignette) or PRESETS.ULTRA_RT.vignette,
}

local abVanilla = false
local selectedIdx = 1
local swappedCount = 0
local shaderTemplates: { [string]: string } = {}
local ui: OrionScreen.NativeScreenObject
local pendingStage: ("all" | "rt" | "post")? = nil
local pendingTimer: number = 0.0

local function getCfgValue(c: GraphicsConfig, key: string): number
    local t = c :: { [string]: any }
    return tonumber(t[key]) or 0.0
end

local function setCfgValue(c: GraphicsConfig, key: string, val: number)
    local t = c :: { [string]: any }
    t[key] = val
end

local function saveConfig()
    orion.storage.save("hyperreal_rt_cfg", cfg)
end

local function formatOptionValue(opt: OptionSpec, val: number): string
    if opt.kind == "tonemap" then
        local idx = math.clamp(math.floor(val + 0.5), 0, 3)
        return TONEMAP_NAMES[idx] or "AgX Photoreal"
    elseif opt.kind == "pct" then
        return string.format("%d%%", math.floor(val * 100.0 + 0.5))
    else
        return string.format("%.2f", val)
    end
end

local function applyShadersLive(activeCfg: GraphicsConfig, stageFilter: ("all" | "rt" | "post")?)
    if not orion.capabilities.has("shaders.vulkan") then
        return
    end
    orion.shaders.installHook()
    local filter = stageFilter or "all"
    local okShaders = 0
    for _, entry in ipairs(SHADERS) do
        if filter ~= "all" and entry.stage ~= filter then
            okShaders += 1
            continue
        end
        local tpl = shaderTemplates[entry.asset]
        if not tpl then
            local raw = orion.assets.readBytes(entry.asset)
            if raw and #raw >= 20 then
                shaderTemplates[entry.asset] = raw
                tpl = raw
            end
        end
        if tpl then
            local buf = buffer.fromstring(tpl)
            for paramKey, byteOffset in pairs(entry.offsets) do
                buffer.writef32(buf, byteOffset, getCfgValue(activeCfg, paramKey))
            end
            local patched = buffer.tostring(buf)
            local ok = orion.shaders.registerOverride(entry.deployedHash, patched)
            if not ok then
                ok = orion.shaders.registerOverride(entry.vanillaHash, patched)
            end
            if ok then
                okShaders += 1
            end
        end
    end
    swappedCount = okShaders
end

local function applyCurrentSettings(stageFilter: ("all" | "rt" | "post")?)
    applyShadersLive(if abVanilla then PRESETS.VANILLA else cfg, stageFilter)
end

local function refreshUI()
    if not ui or not ui.ready then return end
    local effective = if abVanilla then PRESETS.VANILLA else cfg

    local badgeTxt = if abVanilla then "A/B VANILLA"
        elseif cfg.preset == "VANILLA" then "VANILLA OFF"
        elseif cfg.preset == "CINEMA" then "CINEMA RT"
        elseif cfg.preset == "PERFORMANCE" then "DESEMPENHO"
        elseif cfg.preset == "CUSTOM" then "PERSONALIZADO"
        else "ULTRA RT"
    ui:setText("BDG_ST_TXT", badgeTxt)

    for idx, opt in ipairs(OPTIONS) do
        local val = getCfgValue(effective, opt.key)
        local prefix = if idx == selectedIdx then "> " else ""
        ui:setText("S_" .. opt.uiKey .. "_L", prefix .. opt.label)
        ui:setSliderValue("S_" .. opt.uiKey, val, formatOptionValue(opt, val))
    end

    ui:setText(
        "LBL_FTR",
        string.format("MOUSE NATIVO (ARRASTE/CLIQUE) OU SETAS  |  %d/%d SHADERS GPU ATIVOS", swappedCount, #SHADERS)
    )
end

local function selectPreset(presetKey: string)
    local p = PRESETS[presetKey]
    if not p then return end
    abVanilla = false
    cfg = cloneConfig(p)
    saveConfig()
    applyCurrentSettings()
    refreshUI()
end

local function setOptionDirect(idx: number, newVal: number, immediate: boolean?)
    local opt = OPTIONS[idx]
    if not opt then return end
    abVanilla = false
    selectedIdx = idx
    local clamped = math.clamp(newVal, opt.min, opt.max)
    if opt.kind == "tonemap" then
        clamped = math.floor(clamped + 0.5)
    else
        clamped = math.floor(clamped * 100.0 + 0.5) / 100.0
    end
    setCfgValue(cfg, opt.key, clamped)
    cfg.preset = "CUSTOM"
    refreshUI()
    local stage: "rt" | "post" = if idx <= 4 then "rt" else "post"
    if immediate then
        pendingStage = nil
        saveConfig()
        applyCurrentSettings(stage)
    else
        -- Debounce GPU pipeline rebuild + disk save during continuous slider drag (~80ms) for 60 FPS scrubbing!
        if pendingStage == nil or pendingStage == stage then
            pendingStage = stage
        else
            pendingStage = "all"
        end
        pendingTimer = 0.08
    end
end

local function adjustOption(idx: number, deltaDir: number)
    local opt = OPTIONS[idx]
    if not opt then return end
    local cur = getCfgValue(cfg, opt.key)
    local nxt = cur + deltaDir * opt.step
    if opt.kind == "tonemap" then
        if nxt < opt.min then nxt = opt.max end
        if nxt > opt.max then nxt = opt.min end
    end
    setOptionDirect(idx, nxt, true)
end

local Mod = {}

function Mod.onBoot()
    orion.runtime.log("INFO", "[OrionHyperRealRT] Booting v1.2 (1:1 Native Hello Games NGUI + Official Cursor)")
    applyCurrentSettings()

    -- 1:1 Native Hello Games NGUI with official CURSOR.OUTEREMPTY.DDS + CURSOR.CENTER.DDS
    ui = OrionScreen.native("hyperreal_rt_ui", UILayout, { captureMouse = true })

    -- Bind 4 Native Preset Buttons
    ui:onClick("BTN_ULTRA", function() selectPreset("ULTRA_RT") end)
    ui:onClick("BTN_CIN",   function() selectPreset("CINEMA") end)
    ui:onClick("BTN_PERF",  function() selectPreset("PERFORMANCE") end)
    ui:onClick("BTN_VAN",   function() selectPreset("VANILLA") end)

    -- Bind all 11 Native Draggable Sliders + official < / > arrow buttons
    for idx, opt in ipairs(OPTIONS) do
        ui:onSlider("S_" .. opt.uiKey, {
            min = opt.min,
            max = opt.max,
            step = opt.step,
            value = getCfgValue(cfg, opt.key),
            format = function(v: number): string return formatOptionValue(opt, v) end,
            onChange = function(newVal: number) setOptionDirect(idx, newVal) end,
        })
        ui:onClick("D_" .. opt.uiKey, function() adjustOption(idx, -1) end)
        ui:onClick("U_" .. opt.uiKey, function() adjustOption(idx, 1) end)
    end

    -- Bind Footer Buttons
    ui:onClick("BTN_AB", function()
        abVanilla = not abVanilla
        applyCurrentSettings()
        refreshUI()
    end)
    ui:onClick("BTN_RESET", function() selectPreset("ULTRA_RT") end)
    ui:onClick("BTN_CLOSE", function() ui:setVisible(false) end)

    -- Hotkeys
    orion.input.bindHotkey(orion.input.Keys.F6, function()
        if not ui.visible and not orion.game.getDiagnostics().inWorld then
            return
        end
        local nextVis = not ui.visible
        ui:setVisible(nextVis)
        if nextVis then
            refreshUI()
            -- Crisp 160ms Hello Games ease-out slide-in from right edge
            orion.ui.animateElementPos("hyperreal_rt_ui", "HR_MAIN_WIN", 60.5, 4.0, 56.0, 4.0, 0.16)
        end
    end)
    orion.input.bindHotkey(orion.input.Keys.F9, function()
        abVanilla = not abVanilla
        applyCurrentSettings()
        if ui.visible then refreshUI() end
    end)
    orion.input.bindHotkey(orion.input.Keys.ESCAPE, function()
        if ui.visible then ui:setVisible(false) end
    end)
    orion.input.bindHotkey(orion.input.Keys.RBUTTON, function()
        if ui.visible then ui:setVisible(false) end
    end)

    -- Keyboard Arrow Controls while menu is open
    orion.input.bindHotkey(orion.input.Keys.UP, function()
        if not ui.visible then return end
        selectedIdx = if selectedIdx <= 1 then #OPTIONS else selectedIdx - 1
        refreshUI()
    end)
    orion.input.bindHotkey(orion.input.Keys.DOWN, function()
        if not ui.visible then return end
        selectedIdx = if selectedIdx >= #OPTIONS then 1 else selectedIdx + 1
        refreshUI()
    end)
    orion.input.bindHotkey(orion.input.Keys.LEFT, function()
        if not ui.visible then return end
        adjustOption(selectedIdx, -1)
    end)
    orion.input.bindHotkey(orion.input.Keys.RIGHT, function()
        if not ui.visible then return end
        adjustOption(selectedIdx, 1)
    end)

    -- Cross-mod service RPC
    orion.services.register("hyperreal_rt.status", function(_req)
        return {
            preset = cfg.preset, abVanilla = abVanilla, swappedShaders = swappedCount,
            rtReflect = cfg.rtReflect, rtgi = cfg.rtgi, rtao = cfg.rtao, tonemapMode = cfg.tonemapMode,
        }
    end)

    -- Drive 60 FPS native slider dragging + debounced GPU shader hot-swap while UI is visible
    orion.scheduler.onFrame(function(dt: number)
        if ui.visible then
            ui:step()
        end
        if pendingStage ~= nil then
            pendingTimer -= dt
            if pendingTimer <= 0.0 then
                local st = pendingStage
                pendingStage = nil
                saveConfig()
                applyCurrentSettings(st)
                if ui.visible then refreshUI() end
            end
        end
    end)
end

function Mod.onUnload()
    if ui then ui:setVisible(false) end
    if orion.capabilities.has("shaders.vulkan") then
        for _, entry in ipairs(SHADERS) do
            orion.shaders.removeOverride(entry.deployedHash)
            orion.shaders.removeOverride(entry.vanillaHash)
        end
    end
end

return Mod
