--!strict
-- Universal Field Terminal (Luau @orion/v1)
-- Trigger: Hotkey K or [E] on UT_FIELDTERM / TERMINAL DE CAMPO
-- 4 Tabs: OVERVIEW, ANALYSIS (async scan), STORAGE (persisted), SETTINGS (diagnostics, calibration, 2-step reset)

local orion = require("@orion/v1")

local LAYER = "ut_terminal"
local MBIN_PATH = "UI/HUD/UT_FIELD_TERMINAL.MBIN"

local TAB_PANELS = {
    OVERVIEW = "TAB_P_OVERVIEW",
    ANALYSIS = "TAB_P_ANALYSIS",
    STORAGE = "TAB_P_STORAGE",
    SETTINGS = "TAB_P_SETTINGS",
}

local TAB_BTN_PREFIX = {
    OVERVIEW = "BTN_OV_",
    ANALYSIS = "BTN_AN_",
    STORAGE = "BTN_ST_",
    SETTINGS = "BTN_SE_",
}

local STORAGE_CAPACITIES = {
    Balanced = 250,
    Compact = 120,
    HighCapacity = 500,
}

local saved = orion.storage.load("ut_state", {
    storageMode = "Balanced",
    calibrationLevel = 0,
})

local visible = false
local activeTab = "OVERVIEW"
local storageMode: string = tostring(saved.storageMode or "Balanced")
local pendingStorageMode: string = storageMode
local calibrationLevel: number = tonumber(saved.calibrationLevel) or 0
local scanning = false
local resetConfirmPending = false

local function syncUI()
    for tab, panel in pairs(TAB_PANELS) do
        orion.ui.setElementVisible(LAYER, panel, tab == activeTab)
    end
    orion.ui.setActiveButtonPrefix(LAYER, TAB_BTN_PREFIX[activeTab] or "")
    orion.ui.setText(LAYER, "TXT_STATUS", scanning and "SCANNING" or "READY")
    orion.ui.setText(LAYER, "TXT_STORAGE_MODE", storageMode .. " (" .. tostring(STORAGE_CAPACITIES[storageMode] or 250) .. ")")
    orion.ui.setText(LAYER, "TXT_CALIBRATION", "Calib: " .. tostring(calibrationLevel))
end

local function switchTab(tab: string)
    activeTab = tab
    resetConfirmPending = false
    syncUI()
end

local function setTerminalVisible(v: boolean)
    visible = v
    orion.ui.setVisible(LAYER, visible)
    if visible then
        syncUI()
    end
end

local Mod = {}

function Mod.onBoot()
    if not orion.capabilities.has("ui.nativeLayers") then
        orion.runtime.log("WARN", "UniversalFieldTerminal: ui.nativeLayers unavailable")
        return
    end

    orion.ui.registerLayer(LAYER, MBIN_PATH, { captureMouse = true })
    orion.world.registerInteractToken("UT_FIELDTERM", "UT_FIELDTERM")
    orion.world.registerInteractToken("UT_FIELDTERM", "TERMINAL DE CAMPO")

    orion.events.on("WORLD_INTERACT", function(ev)
        if ev.tag == "UT_FIELDTERM" then
            setTerminalVisible(not visible)
        end
    end)

    orion.input.bindHotkey(orion.input.Keys.K, function()
        setTerminalVisible(not visible)
    end)
    orion.input.bindHotkey(orion.input.Keys.ESCAPE, function()
        if visible then setTerminalVisible(false) end
    end)
    orion.input.bindHotkey(orion.input.Keys.TAB, function()
        if visible then setTerminalVisible(false) end
    end)
    orion.input.bindHotkey(orion.input.Keys.RBUTTON, function()
        if visible then setTerminalVisible(false) end
    end)

    -- Tab buttons
    orion.ui.bindButton(LAYER, "BTN_TAB_OVERVIEW", { x = 8, y = 22, w = 18, h = 5 }, function() switchTab("OVERVIEW") end)
    orion.ui.bindButton(LAYER, "BTN_TAB_ANALYSIS", { x = 28, y = 22, w = 18, h = 5 }, function() switchTab("ANALYSIS") end)
    orion.ui.bindButton(LAYER, "BTN_TAB_STORAGE",  { x = 48, y = 22, w = 18, h = 5 }, function() switchTab("STORAGE") end)
    orion.ui.bindButton(LAYER, "BTN_TAB_SETTINGS", { x = 68, y = 22, w = 18, h = 5 }, function() switchTab("SETTINGS") end)

    -- Function A: Planet Scan (distributed async coroutine)
    orion.ui.bindButton(LAYER, "BTN_AN_SCAN", { x = 15, y = 40, w = 25, h = 6 }, function()
        if scanning then return end
        scanning = true
        syncUI()
        orion.scheduler.spawn("planet_scan", function()
            for step = 1, 10 do
                orion.ui.setElementWidth(LAYER, "BAR_SCAN", step * 10.0)
                orion.scheduler.yield()
            end
            scanning = false
            syncUI()
            orion.events.emit("UT_SCAN_COMPLETE", { status = "COMPLETE" })
        end)
    end)

    -- Function B: Diagnostics + Function C: Calibration + Function D: 2-step Reset
    orion.ui.bindButton(LAYER, "BTN_SE_DIAG", { x = 15, y = 40, w = 22, h = 6 }, function()
        local d = orion.game.getDiagnostics()
        orion.ui.setText(LAYER, "TXT_DIAG", tostring(d.width) .. "x" .. tostring(d.height) .. (d.audioReady and " AUDIO:OK" or " AUDIO:OFF"))
    end)
    orion.ui.bindButton(LAYER, "BTN_SE_CALIB", { x = 40, y = 40, w = 22, h = 6 }, function()
        calibrationLevel += 1
        orion.storage.save("ut_state", { storageMode = storageMode, calibrationLevel = calibrationLevel })
        syncUI()
    end)
    orion.ui.bindButton(LAYER, "BTN_SE_RESET", { x = 65, y = 40, w = 22, h = 6 }, function()
        if not resetConfirmPending then
            resetConfirmPending = true
            orion.ui.setText(LAYER, "TXT_STATUS", "CONFIRM RESET")
        else
            resetConfirmPending = false
            calibrationLevel = 0
            storageMode = "Balanced"
            pendingStorageMode = "Balanced"
            orion.storage.save("ut_state", { storageMode = storageMode, calibrationLevel = calibrationLevel })
            syncUI()
        end
    end)

    -- Storage Apply
    orion.ui.bindButton(LAYER, "BTN_ST_HIGH", { x = 15, y = 40, w = 22, h = 6 }, function()
        pendingStorageMode = "HighCapacity"
        storageMode = pendingStorageMode
        orion.storage.save("ut_state", { storageMode = storageMode, calibrationLevel = calibrationLevel })
        syncUI()
    end)

    -- Interval telemetry refresh only when terminal is visible
    orion.scheduler.every(0.5, function()
        if visible then
            local tel = orion.game.getTelemetry()
            orion.ui.setText(LAYER, "TXT_LOC", tel.locationName)
        end
    end)
end

function Mod.onUnload()
    orion.ui.setVisible(LAYER, false)
end

return Mod
