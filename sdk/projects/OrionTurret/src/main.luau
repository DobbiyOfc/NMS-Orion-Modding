--!strict
--!native
-- OrionTurret (Luau @orion/v1 + Selective CodeGen)
-- Hotkey F7: Cycle targeting mode (SENTINELS_AND_HOSTILES -> SENTINELS_ONLY -> ALL_CREATURES -> STANDBY)
-- Computes real-time yaw/pitch aim solution & 4-round AA burst fire cadence within 120m.

local nms = require("@orion/v1")
local SaveService = nms:GetService("SaveService")
local InputService = nms:GetService("InputService")
local SoundService = nms:GetService("SoundService")
local HudService = nms:GetService("HudService")
local RunService = nms:GetService("RunService")
local World = nms:GetService("World")
local Exosuit = nms:GetService("Exosuit")

local TARGET_MODES = { "SENTINELS_AND_HOSTILES", "SENTINELS_ONLY", "ALL_CREATURES", "STANDBY" }
local RANGE_M = 120.0

local saved = SaveService:Read("turret_cfg", { modeIdx = 1, shotsFired = 0 })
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
    print("[OrionTurret] Booted in mode: " .. TARGET_MODES[modeIdx])
    HudService:Notify("OrionTurret", "Mode: " .. TARGET_MODES[modeIdx] .. " (F7 to cycle)", "info", 3.0)

    InputService:BindAction("Turret_CycleMode", nms.Enum.KeyCode.F7, function()
        modeIdx = (modeIdx % #TARGET_MODES) + 1
        SaveService:Write("turret_cfg", { modeIdx = modeIdx, shotsFired = shotsFired })
        HudService:Notify("OrionTurret", "Mode -> " .. TARGET_MODES[modeIdx], "info", 2.5)
    end)

    RunService.Heartbeat:Connect(function(dt: number)
        if cooldown > 0.0 then
            cooldown = math.max(0.0, cooldown - dt)
            return
        end
        if TARGET_MODES[modeIdx] == "STANDBY" then return end

        local ents = World:GetNearbyEntities("sentinel", RANGE_M)
        if type(ents) == "table" and #ents > 0 then
            local t = ents[1]
            local pos = Exosuit:GetPosition()
            local dx = (tonumber(t.x) or 0) - pos.X
            local dy = (tonumber(t.y) or 0) - pos.Y
            local dz = (tonumber(t.z) or 0) - pos.Z
            if math.sqrt(dx * dx + dy * dy + dz * dz) <= RANGE_M then
                yawDeg, pitchDeg = computeAim(dx, dy, dz)
                cooldown = 0.35
                shotsFired += 4
                SaveService:Write("turret_cfg", { modeIdx = modeIdx, shotsFired = shotsFired })
                SoundService:PlayNativeSFX("TURRET_AA_BURST", 0)
            end
        end
    end)
end

return Mod
