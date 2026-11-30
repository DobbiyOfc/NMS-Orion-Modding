--!strict
--!native
-- OrionTurret (Luau @orion/v1 + Selective CodeGen)
-- Hotkey F7: Cycle targeting mode (SENTINELS_AND_HOSTILES -> SENTINELS_ONLY -> ALL_CREATURES -> STANDBY)
-- Computes real-time yaw/pitch aim solution & 4-round AA burst fire cadence within 120m.

local orion = require("@orion/v1")

local TARGET_MODES = { "SENTINELS_AND_HOSTILES", "SENTINELS_ONLY", "ALL_CREATURES", "STANDBY" }
local RANGE_M = 120.0

local saved = orion.storage.load("turret_cfg", { modeIdx = 1, shotsFired = 0 })
local modeIdx: number = tonumber(saved.modeIdx) or 1
local shotsFired: number = tonumber(saved.shotsFired) or 0
local cooldown = 0.0
local yawDeg = 0.0
local pitchDeg = 0.0

local function computeAim(tx: number, ty: number, tz: number): (number, number)
    local dy = ty - 1.35
    local horiz = math.max(math.sqrt(tx * tx + tz * tz), 1e-4)
    local yaw = math.deg(math.atan2(tx, tz))
    local pitch = math.max(-35.0, math.min(75.0, math.deg(math.atan2(dy, horiz))))
    return yaw, pitch
end

local Mod = {}

function Mod.onBoot()
    orion.runtime.log("INFO", "OrionTurret booted in mode: " .. TARGET_MODES[modeIdx])

    orion.input.bindHotkey(orion.input.Keys.F7, function()
        modeIdx = (modeIdx % #TARGET_MODES) + 1
        orion.storage.save("turret_cfg", { modeIdx = modeIdx, shotsFired = shotsFired })
        orion.runtime.log("INFO", "OrionTurret targeting mode -> " .. TARGET_MODES[modeIdx])
    end)

    -- Listen for target lock events emitted by gameplay/world systems
    orion.events.on("TURRET_TARGET_DETECTED", function(ev)
        if TARGET_MODES[modeIdx] == "STANDBY" then return end
        local tx = tonumber(ev.x) or 0
        local ty = tonumber(ev.y) or 0
        local tz = tonumber(ev.z) or 0
        local dist = math.sqrt(tx * tx + ty * ty + tz * tz)
        if dist <= RANGE_M and cooldown <= 0.0 then
            yawDeg, pitchDeg = computeAim(tx, ty, tz)
            cooldown = 0.35
            shotsFired += 4
            orion.storage.save("turret_cfg", { modeIdx = modeIdx, shotsFired = shotsFired })
            orion.audio.playNativeSFX("TURRET_AA_BURST", 0)
            orion.events.emit("TURRET_BURST_FIRED", { yaw = yawDeg, pitch = pitchDeg, shots = shotsFired })
        end
    end)

    orion.scheduler.onFrame(function(dt: number, _frameTick: number)
        if cooldown > 0.0 then
            cooldown = math.max(0.0, cooldown - dt)
        end
    end)
end

return Mod
