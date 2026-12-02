--!strict
--!native


local nms = require("@orion/v1")
local SaveService = nms:GetService("SaveService")
local InputService = nms:GetService("InputService")
local SoundService = nms:GetService("SoundService")
local HudService = nms:GetService("HudService")
local RunService = nms:GetService("RunService")
local World = nms:GetService("World")
local Player = nms:GetService("Player")

local Enum = nms.Enum
local Color3 = nms.Color3

local TURRET_SCENE = "MODELS/ATLAS/TURRET/ATLAS_TURRET/ATLAS_TURRET.SCENE.MBIN"
local TARGET_MODES = { "SENTINELS_AND_HOSTILES", "SENTINELS_ONLY", "ALL_CREATURES", "STANDBY" }
local RANGE_M = 120.0
local BURST_COOLDOWN_S = 0.35
local BURST_DAMAGE = 25.0
local SAVE_INTERVAL_S = 5.0

local saved = SaveService:Read("turret_cfg", { modeIdx = 1, shotsFired = 0, hudVisible = false })
local modeIdx: number = tonumber(saved.modeIdx) or 1
if modeIdx < 1 or modeIdx > #TARGET_MODES then
	modeIdx = 1
end
local shotsFired: number = tonumber(saved.shotsFired) or 0
local hudVisible: boolean = if saved.hudVisible ~= nil then saved.hudVisible == true else false

local cooldown = 0.0
local saveTimer = 0.0
local dirty = false
local yawDeg = 0.0
local pitchDeg = 0.0
local lastTargetLabel = "NONE"
local connections: { any } = {}
local spawnedScenes: { any } = {}

local function persistConfig()
	SaveService:Write("turret_cfg", {
		modeIdx = modeIdx,
		shotsFired = shotsFired,
		hudVisible = hudVisible,
	})
	dirty = false
	saveTimer = 0.0
end

local function computeAim(dx: number, dy: number, dz: number): (number, number)
	local aimY = dy - 1.35
	local horiz = math.max(math.sqrt(dx * dx + dz * dz), 1e-4)
	local yaw = math.deg(math.atan2(dx, dz))
	local pitch = math.max(-35.0, math.min(75.0, math.deg(math.atan2(aimY, horiz))))
	return yaw, pitch
end

local function getEntitiesForMode(mode: string): { any }
	if mode == "SENTINELS_ONLY" then
		return World:GetNearbyEntities("sentinel", RANGE_M)
	elseif mode == "ALL_CREATURES" then
		return World:GetNearbyEntities("creature", RANGE_M)
	elseif mode == "SENTINELS_AND_HOSTILES" then
		local sentinels = World:GetNearbyEntities("sentinel", RANGE_M)
		if type(sentinels) == "table" and #sentinels > 0 then
			return sentinels
		end
		return World:GetNearbyEntities("hostile", RANGE_M)
	end
	return {}
end

local function selectNearestTarget(ents: { any }, px: number, py: number, pz: number): (any?, number, number, number, number)
	if type(ents) ~= "table" or #ents == 0 then
		return nil, 0, 0, 0, math.huge
	end

	local bestTarget: any = nil
	local bestDx, bestDy, bestDz = 0.0, 0.0, 0.0
	local bestDistSq = RANGE_M * RANGE_M

	for _, ent in ipairs(ents) do
		local dx = (tonumber(ent.x) or 0) - px
		local dy = (tonumber(ent.y) or 0) - py
		local dz = (tonumber(ent.z) or 0) - pz
		local distSq = dx * dx + dy * dy + dz * dz
		if distSq <= bestDistSq then
			bestDistSq = distSq
			bestTarget = ent
			bestDx, bestDy, bestDz = dx, dy, dz
		end
	end

	return bestTarget, bestDx, bestDy, bestDz, math.sqrt(bestDistSq)
end

local Mod = {}

function Mod.onBoot()
	local currentMode = TARGET_MODES[modeIdx]
	nms.runtime.log("INFO", "[OrionTurret] Booted v2.1.0 (@orion/v1) in mode: " .. currentMode)
	HudService:Notify("OrionTurret", "Mode: " .. currentMode .. " (F7 Mode | F8 HUD)", "info", 3.0)
	HudService:SetOverlayVisible(hudVisible)

	table.insert(connections, InputService:BindAction("Turret_CycleMode", Enum.KeyCode.F7, function()
		modeIdx = (modeIdx % #TARGET_MODES) + 1
		lastTargetLabel = "SCANNING"
		persistConfig()
		HudService:Notify("OrionTurret", "Mode -> " .. TARGET_MODES[modeIdx], "info", 2.5)
	end))

	table.insert(connections, InputService:BindAction("Turret_ToggleHUD", Enum.KeyCode.F8, function()
		hudVisible = not hudVisible
		HudService:SetOverlayVisible(hudVisible)
		persistConfig()
		HudService:Notify("OrionTurret", if hudVisible then "Turret HUD Shown" else "Turret HUD Hidden", "info", 2.0)
	end))

	table.insert(connections, InputService:BindAction("Turret_Deploy", Enum.KeyCode.F9, function()
		if not RunService:IsInWorld() then
			HudService:Notify("OrionTurret", "Load into a planet/world before deploying", "warning", 2.5)
			return
		end
		local pos = Player:GetPosition()
		local sceneId = World:SpawnScene(TURRET_SCENE, pos, 1.0)
		if sceneId and sceneId ~= 0 then
			table.insert(spawnedScenes, sceneId)
			HudService:Notify("OrionTurret", "ATLAS_TURRET deployed at position", "success", 2.5)
		else
			HudService:Notify("OrionTurret", "Use Build Menu (_ATLAS_TURRET) to place", "info", 2.5)
		end
	end))

	table.insert(connections, RunService.Heartbeat:Connect(function(dt: number)
		if dirty then
			saveTimer += dt
			if saveTimer >= SAVE_INTERVAL_S then
				persistConfig()
			end
		end

		if cooldown > 0.0 then
			cooldown = math.max(0.0, cooldown - dt)
			return
		end

		local mode = TARGET_MODES[modeIdx]
		if mode == "STANDBY" or not RunService:IsInWorld() then
			lastTargetLabel = if mode == "STANDBY" then "STANDBY" else "NO_WORLD"
			return
		end

		local ents = getEntitiesForMode(mode)
		local pos = Player:GetPosition()
		local target, dx, dy, dz, dist = selectNearestTarget(ents, pos.X, pos.Y, pos.Z)
		if target ~= nil then
			yawDeg, pitchDeg = computeAim(dx, dy, dz)
			cooldown = BURST_COOLDOWN_S
			shotsFired += 4
			dirty = true
			lastTargetLabel = string.format("%s (%.0fm)", tostring(target.kind or target.name or "HOSTILE"), dist)

			local targetId = tonumber(target.id or target.entityId)
			if targetId then
				World:DamageEntity(targetId, BURST_DAMAGE)
			end
			SoundService:PlayNativeSFX("TURRET_AA_BURST", 0)
		else
			lastTargetLabel = "CLEAR"
		end
	end))

	local bg = Color3.fromHex("#13161E"):ToRGBA(0.86)
	local cyan = Color3.fromHex("#38BDF8"):ToRGBA(1.0)
	local amber = Color3.fromHex("#F59E0B"):ToRGBA(1.0)
	local textCol = Color3.fromHex("#ECEEF2"):ToRGBA(1.0)
	local mutedCol = Color3.fromHex("#94A3B8"):ToRGBA(1.0)

	table.insert(connections, RunService.RenderStepped:Connect(function(_dt: number)
		if not hudVisible then
			return
		end
		local mode = TARGET_MODES[modeIdx]
		local accent = if mode == "STANDBY" then amber else cyan

		HudService:BeginFrame()
		HudService:DrawRect(32, 190, 340, 126, bg)
		HudService:DrawRect(32, 190, 340, 3, accent)
		HudService:DrawText(46, 204, "ORION AA TURRET v2.1 (@orion/v1)", accent, 1.0)
		HudService:DrawText(46, 228, "Mode: " .. mode, textCol, 0.9)
		HudService:DrawText(46, 248, string.format("Aim: Yaw %.1f  Pitch %.1f  |  Shots: %d", yawDeg, pitchDeg, shotsFired), textCol, 0.85)
		HudService:DrawText(46, 268, "Target: " .. lastTargetLabel, textCol, 0.85)
		HudService:DrawText(46, 292, "[F7] Mode  [F8] HUD  [F9] Deploy", mutedCol, 0.8)
		HudService:EndFrame()
	end))
end

function Mod.onUnload()
	for _, conn in ipairs(connections) do
		if conn and conn.Disconnect then
			conn:Disconnect()
		end
	end
	table.clear(connections)

	for _, sceneId in ipairs(spawnedScenes) do
		World:DespawnScene(sceneId)
	end
	table.clear(spawnedScenes)

	if dirty then
		persistConfig()
	end

	HudService:SetOverlayVisible(false)
	nms.runtime.log("INFO", "[OrionTurret] Unloaded cleanly")
	nms:Shutdown()
end

return Mod
