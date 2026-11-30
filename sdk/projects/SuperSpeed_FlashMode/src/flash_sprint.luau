--!strict
--!native
local orion = require("@orion/v1")

local FlashSprint = {}

local VK_LSHIFT = 0xA0
local VK_RSHIFT = 0xA1

local isActive = false
local modEnabled = true

local function applySuperSpeed()
    local ok = orion.player.setSpeed(48.0, 24.0, 28.0, 5.0)
    if not ok then
        orion.runtime.log("WARN", "[SuperSpeed] Failed to update player speed globals")
    end
end

local function restoreNormalSpeed()
    orion.player.resetSpeed()
end

local function onFrame(_dt: number, _tick: number)
    if not modEnabled then
        return
    end

    local shiftDown = orion.input.isKeyDown(VK_LSHIFT)
        or orion.input.isKeyDown(VK_RSHIFT)
        or orion.input.isKeyDown(orion.input.Keys.SHIFT)

    if shiftDown and not isActive then
        isActive = true
        applySuperSpeed()
        orion.runtime.log("INFO", "[SuperSpeed] ON")
    elseif not shiftDown and isActive then
        isActive = false
        restoreNormalSpeed()
        orion.runtime.log("INFO", "[SuperSpeed] OFF")
    end
end

function FlashSprint.onBoot()
    orion.runtime.log("INFO", "Flash Sprint mod loaded (Hold Shift for SuperSpeed, F8 to toggle)")
    orion.input.bindHotkey(orion.input.Keys.F8, function()
        modEnabled = not modEnabled
        if not modEnabled and isActive then
            isActive = false
            restoreNormalSpeed()
        end
        orion.runtime.log("INFO", "SuperSpeed_FlashMode " .. (modEnabled and "ENABLED" or "DISABLED"))
    end)
    orion.scheduler.onFrame(onFrame)
end

function FlashSprint.onUnload()
    if isActive then
        isActive = false
        restoreNormalSpeed()
    end
end

return FlashSprint
