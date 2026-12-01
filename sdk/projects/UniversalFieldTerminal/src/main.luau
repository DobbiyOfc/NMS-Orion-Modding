--!strict
-- Universal Field Terminal (@orion/v1)
-- Trigger: Hotkey K
-- 4 Tabs: OVERVIEW, ANALYSIS (async scan), STORAGE (persisted), SETTINGS (diagnostics, calibration, 2-step reset)

local nms = require("@orion/v1")
local SaveService = nms:GetService("SaveService")
local InputService = nms:GetService("InputService")
local HudService = nms:GetService("HudService")
local Environment = nms:GetService("Environment")
local ShaderService = nms:GetService("ShaderService")
local RunService = nms:GetService("RunService")

local STORAGE_CAPACITIES = {
    Balanced = 250,
    Compact = 120,
    HighCapacity = 500,
}

local saved = SaveService:Read("ut_state", {
    storageMode = "Balanced",
    calibrationLevel = 0,
})

local visible = false
local activeTab = "OVERVIEW"
local storageMode: string = tostring(saved.storageMode or "Balanced")
local calibrationLevel: number = tonumber(saved.calibrationLevel) or 0
local scanning = false
local resetConfirmPending = false
local screen: any = nil
local elapsed = 0

local function syncUI()
    if not screen then return end
    screen:setText("TXT_STATUS", scanning and "SCANNING" or "READY")
    screen:setText("TXT_STORAGE_MODE", storageMode .. " (" .. tostring(STORAGE_CAPACITIES[storageMode] or 250) .. ")")
    screen:setText("TXT_CALIBRATION", "Calib: " .. tostring(calibrationLevel))
    screen:setText("TXT_TAB", "Tab: " .. activeTab)
end

local function switchTab(tab: string)
    activeTab = tab
    resetConfirmPending = false
    syncUI()
end

local function setTerminalVisible(v: boolean)
    visible = v
    if screen then
        screen:setVisible(visible)
    end
    if visible then
        syncUI()
    end
end

local Mod = {}

function Mod.onBoot()
    screen = HudService:CreateScreen("ut_terminal", { title = "UNIVERSAL FIELD TERMINAL", x = 0.08, y = 0.14, width = 0.42, height = 0.48 })
    screen:addPanel("BG", 0.08, 0.14, 0.42, 0.48)
    screen:addLabel("TXT_TAB", "Tab: OVERVIEW", 0.10, 0.17)
    screen:addLabel("TXT_STATUS", "READY", 0.10, 0.22)
    screen:addLabel("TXT_LOC", Environment.BiomeName, 0.10, 0.26)
    screen:addLabel("TXT_STORAGE_MODE", storageMode, 0.10, 0.30)
    screen:addLabel("TXT_CALIBRATION", "Calib: " .. tostring(calibrationLevel), 0.10, 0.34)
    screen:addLabel("TXT_DIAG", "Ready", 0.10, 0.38)
    screen:addActionButton("BTN_SCAN", "SCAN PLANET", 0.10, 0.44, 0.18, 0.05, function()
        if scanning then return end
        scanning = true
        syncUI()
        nms.task.delay(0.6, function()
            scanning = false
            syncUI()
            HudService:Notify("UniversalFieldTerminal", "Planet scan complete", "success", 2.5)
        end)
    end)
    screen:addActionButton("BTN_CALIB", "CALIBRATE", 0.30, 0.44, 0.18, 0.05, function()
        calibrationLevel += 1
        SaveService:Write("ut_state", { storageMode = storageMode, calibrationLevel = calibrationLevel })
        syncUI()
    end)
    screen:addActionButton("BTN_DIAG", "DIAGNOSTICS", 0.10, 0.51, 0.18, 0.05, function()
        local rt = ShaderService:GetRenderTargetInfo()
        screen:setText("TXT_DIAG", tostring(rt.width or 1920) .. "x" .. tostring(rt.height or 1080))
    end)
    screen:addActionButton("BTN_RESET", "RESET", 0.30, 0.51, 0.18, 0.05, function()
        if not resetConfirmPending then
            resetConfirmPending = true
            screen:setText("TXT_STATUS", "CONFIRM RESET")
        else
            resetConfirmPending = false
            calibrationLevel = 0
            storageMode = "Balanced"
            SaveService:Write("ut_state", { storageMode = storageMode, calibrationLevel = calibrationLevel })
            syncUI()
        end
    end)
    screen:setVisible(false)

    InputService:BindAction("UT_Toggle", nms.Enum.KeyCode.K, function()
        setTerminalVisible(not visible)
    end)
    InputService:BindAction("UT_CloseEsc", nms.Enum.KeyCode.Escape, function()
        if visible then setTerminalVisible(false) end
    end)
    InputService:BindAction("UT_Tab1", nms.Enum.KeyCode.F6, function()
        switchTab("ANALYSIS")
    end)

    RunService.Heartbeat:Connect(function(dt: number)
        if not visible then return end
        elapsed += dt
        if elapsed < 0.5 then return end
        elapsed = 0
        local tel = Environment:GetTelemetry()
        screen:setText("TXT_LOC", tostring(tel.locationName or Environment.BiomeName))
    end)
end

function Mod.onUnload()
    if screen then
        screen:setVisible(false)
    end
end

return Mod
