--!strict
-- Game state, location, biome, enclosure and combat sensors

local Sensors = {}

local nms: any = nil
local Player: any = nil
local Starship: any = nil
local World: any = nil
local Environment: any = nil
local BuildingService: any = nil
local nowFn: () -> number = function() return 0 end

local isInsideBase = false
local lastSummary = "none"
local stormSignalActive = false
local stormHoldUntil = -1

local prevPlayerHealth: number? = nil
local prevPlayerShield: number? = nil
local prevShipHealth: number? = nil
local prevShipShield: number? = nil
local damageCombatUntil = -1
local recentGroundDamageTimes: { number } = {}

function Sensors.init(nmsModule: any, timeGetter: () -> number)
	nms = nmsModule
	Player = nmsModule:GetService("Player")
	Starship = nmsModule:GetService("Starship")
	World = nmsModule:GetService("World")
	Environment = nmsModule:GetService("Environment")
	BuildingService = nmsModule:GetService("BuildingService")
	nowFn = timeGetter

	pcall(function()
		Environment.StormChanged:Connect(function(active: boolean)
			stormSignalActive = active == true
		end)
	end)
end

function Sensors.isInsideBase(): boolean
	return isInsideBase
end

function Sensors.getSummary(): string
	return lastSummary
end

local function containsAny(haystack: string, needles: { string }): boolean
	if haystack == "" then
		return false
	end
	local lower = string.lower(haystack)
	for _, needle in ipairs(needles) do
		if string.find(lower, needle, 1, true) ~= nil then
			return true
		end
	end
	return false
end

local function isBuildingSurface(surface: string?): boolean
	if not surface or surface == "" then
		return false
	end
	return containsAny(surface, {
		"base", "build", "wood", "timber", "metal", "alloy", "concrete",
		"stone", "glass", "corridor", "room", "interior", "floor", "roof",
		"wall", "door", "station", "freighter", "nexus", "anomaly", "pad",
	})
end

local function isNaturalCaveSurface(surface: string?): boolean
	if not surface or surface == "" then
		return true
	end
	return containsAny(surface, {
		"terrain", "rock", "cave", "dirt", "soil", "ground", "sand",
		"ice", "snow", "mud", "voxel", "crystal", "mineral", "substance",
	})
end

local function probeEnclosure(): (boolean, boolean, string)
	local okP, pos = pcall(function()
		return Player:GetPosition()
	end)
	if not okP or pos == nil then
		return false, false, "no_pos"
	end

	local origin = nms.Vector3.new(pos.X, pos.Y + 1.4, pos.Z)
	local dirs = {
		nms.Vector3.new(0, 1, 0),
		nms.Vector3.new(0.57, 0.82, 0),
		nms.Vector3.new(-0.57, 0.82, 0),
		nms.Vector3.new(0, 0.82, 0.57),
		nms.Vector3.new(0, 0.82, -0.57),
	}

	local hitCount = 0
	local buildingHits = 0
	local naturalHits = 0
	local straightHitDist = -1
	local sampleSurface = ""

	for idx, dir in ipairs(dirs) do
		local okR, hit = pcall(function()
			return World:Raycast(origin, dir, 38.0)
		end)
		if okR and type(hit) == "table" then
			local dist = tonumber(hit.Distance) or 999
			if dist > 0.15 and dist <= 36.0 then
				hitCount += 1
				if idx == 1 then
					straightHitDist = dist
				end
				local surf = type(hit.Surface) == "string" and hit.Surface or ""
				if sampleSurface == "" and surf ~= "" then
					sampleSurface = surf
				end
				if isBuildingSurface(surf) then
					buildingHits += 1
				elseif isNaturalCaveSurface(surf) or surf == "" then
					naturalHits += 1
				end
			end
		end
	end

	local debugInfo = string.format("rays=%d/5,up=%.1f,bld=%d,nat=%d,surf=%s", hitCount, straightHitDist, buildingHits, naturalHits, sampleSurface)
	local enclosed = (hitCount >= 3) or (straightHitDist > 0 and straightHitDist <= 18.0 and hitCount >= 2)
	if not enclosed then
		return false, false, debugInfo
	end
	if buildingHits >= 2 or (buildingHits >= 1 and naturalHits == 0) then
		return false, true, debugInfo
	end
	return true, false, debugInfo
end

local function isNearPlayerBase(): boolean
	local okP, pos = pcall(function()
		return Player:GetPosition()
	end)
	if not okP or pos == nil then
		return false
	end

	local okB, bases = pcall(function()
		return BuildingService:ListBases()
	end)
	if not okB or type(bases) ~= "table" then
		return false
	end

	for _, base in ipairs(bases) do
		if type(base) == "table" and (tonumber(base.partCount) or 0) > 0 then
			local dx = (tonumber(base.x) or 0) - pos.X
			local dy = (tonumber(base.y) or 0) - pos.Y
			local dz = (tonumber(base.z) or 0) - pos.Z
			if (dx * dx + dy * dy + dz * dz) <= (110 * 110) then
				return true
			end
		end
	end
	return false
end

local function resetDamageTracker()
	prevPlayerHealth = nil
	prevPlayerShield = nil
	prevShipHealth = nil
	prevShipShield = nil
	table.clear(recentGroundDamageTimes)
end

local function recordGroundDamageHit(now: number)
	local lastHit = recentGroundDamageTimes[#recentGroundDamageTimes]
	if lastHit ~= nil and (now - lastHit) < 0.45 then
		return
	end

	local cutoff = now - 12.0
	local kept: { number } = {}
	for _, t in ipairs(recentGroundDamageTimes) do
		if t >= cutoff then
			table.insert(kept, t)
		end
	end
	table.insert(kept, now)
	recentGroundDamageTimes = kept

	if #recentGroundDamageTimes >= 3 then
		damageCombatUntil = now + 15.0
	end
end

local function updateDamageCombatTracker(player: any, inSpace: boolean)
	if type(player) ~= "table" or player.valid ~= true then
		resetDamageTracker()
		return
	end

	local now = nowFn()
	local h = tonumber(player.health)
	local sh = tonumber(player.shield)
	local shH = tonumber(player.shipHealth)
	local shS = tonumber(player.shipShield)

	if not inSpace then
		if prevPlayerHealth ~= nil and h ~= nil and h > 0 and (prevPlayerHealth - h) >= 1 then
			recordGroundDamageHit(now)
		elseif prevPlayerShield ~= nil and sh ~= nil and (prevPlayerShield - sh) >= 3 then
			recordGroundDamageHit(now)
		end
	else
		if prevShipHealth ~= nil and shH ~= nil and shH > 0 and (prevShipHealth - shH) >= 1 then
			damageCombatUntil = now + 15.0
		elseif prevShipShield ~= nil and shS ~= nil and (prevShipShield - shS) >= 5 then
			damageCombatUntil = now + 15.0
		end
	end

	prevPlayerHealth = h
	prevPlayerShield = sh
	prevShipHealth = shH
	prevShipShield = shS
end

local function detectCombat(inSpace: boolean): boolean
	if nowFn() < damageCombatUntil then
		return true
	end

	local ok, combat = pcall(function()
		return Player:GetCombat()
	end)
	if ok and type(combat) == "table" then
		local hasStars = (tonumber(combat.wantedLevel) or 0) > 0
		if hasStars then
			return true
		end
		if inSpace then
			if combat.inCombat == true
				or combat.isInCombat == true
				or combat.active == true
				or combat.underAttack == true
				or (tonumber(combat.threatLevel) or 0) > 0
			then
				return true
			end
		end
	end

	if not inSpace then
		return false
	end

	local maxRange = 1200
	local okE, ents = pcall(function()
		return World:GetNearbyEntities(nil, maxRange)
	end)
	if okE and type(ents) == "table" then
		for _, ent in ipairs(ents) do
			if type(ent) == "table" and ent.hostile == true and (tonumber(ent.hp) or 1) > 0 then
				return true
			end
		end
	end
	return false
end

local function detectNearbySpecialLocation(hintText: string): string?
	if containsAny(hintText, { "derelict" }) then
		return "derelict"
	end
	if containsAny(hintText, { "anomaly", "nexus" }) then
		return "anomaly"
	end
	if containsAny(hintText, { "freighter", "capital" }) then
		return "freighter"
	end
	if containsAny(hintText, { "station" }) then
		return "space_station"
	end
	if containsAny(hintText, { "settlement" }) then
		return "settlement"
	end

	local ok, ents = pcall(function()
		return World:GetNearbyEntities(nil, 280)
	end)
	if ok and type(ents) == "table" then
		for _, ent in ipairs(ents) do
			if type(ent) == "table" then
				local desc = tostring(ent.kind or "") .. " " .. tostring(ent.name or "") .. " " .. tostring(ent.id or "")
				if containsAny(desc, { "derelict" }) then
					return "derelict"
				elseif containsAny(desc, { "anomaly", "nexus" }) then
					return "anomaly"
				elseif containsAny(desc, { "freighter" }) then
					return "freighter"
				elseif containsAny(desc, { "station", "trade_station" }) then
					return "space_station"
				elseif containsAny(desc, { "settlement" }) then
					return "settlement"
				end
			end
		end
	end

	return nil
end

local function isStormActive(env: any): boolean
	local okProp, propStorm = pcall(function()
		return Environment.IsStorm
	end)
	local directStorm = (okProp and propStorm == true) or stormSignalActive or (env ~= nil and env.isStorm == true)

	local telemetryStorm = false
	if env ~= nil and env.valid == true then
		local temp = tonumber(env.temperature)
		local baseTemp = tonumber(env.baseTemperature)
		local tox = tonumber(env.toxicity) or 0
		local rad = tonumber(env.radiation) or 0

		if temp ~= nil and baseTemp ~= nil and baseTemp ~= 0 and math.abs(temp - baseTemp) >= 15.0 then
			telemetryStorm = true
		elseif tox >= 48.0 or rad >= 48.0 then
			telemetryStorm = true
		end
	end

	local now = nowFn()
	if directStorm or telemetryStorm then
		stormHoldUntil = now + 5.0
		return true
	end

	return now < stormHoldUntil
end

local function resolveBiomeContext(env: any, biome: any): string
	if isStormActive(env) then
		return "planet_storm"
	end

	local biomeText = ""
	if biome and biome.valid and type(biome.biomeName) == "string" then
		biomeText = biome.biomeName
	elseif env and type(env.biome) == "string" then
		biomeText = env.biome
	end

	local id = biome and biome.valid and tonumber(biome.biomeId) or -1
	if id >= 0 then
		if id == 1 or id == 12 then
			return "planet_toxic"
		elseif id == 3 then
			return "planet_radioactive"
		elseif id == 2 or id == 13 then
			return "planet_hot"
		elseif id == 4 then
			return "planet_cold"
		end
	elseif biome and biome.valid then
		if biome.isInfested == true or containsAny(biomeText, { "toxic", "swamp" }) then
			return "planet_toxic"
		elseif containsAny(biomeText, { "radio" }) then
			return "planet_radioactive"
		elseif containsAny(biomeText, { "scorch", "hot", "lava" }) then
			return "planet_hot"
		elseif containsAny(biomeText, { "froz", "cold", "ice", "snow" }) then
			return "planet_cold"
		end
	end

	return "planet_normal"
end

function Sensors.isInGameMenuOpen(currentContext: string): boolean
	if currentContext == "" or currentContext == "menu" then
		return false
	end
	local ok, fs = pcall(function()
		return World:GetFrontendState()
	end)
	if not (ok and type(fs) == "number" and fs ~= 0) then
		return false
	end
	local okW, world = pcall(function()
		return World:GetInfo()
	end)
	if okW and type(world) == "table" and world.isLoaded ~= nil and world.isLoaded ~= true then
		return false
	end
	local okP, player = pcall(function()
		return Player:GetSnapshot()
	end)
	if not (okP and type(player) == "table" and player.valid == true) then
		return false
	end
	return true
end

local function isSaveLoadedInGame(player: any, world: any, currentContext: string): (boolean, string)
	if type(player) ~= "table" then
		return false, "waiting_save(player_nil)"
	end

	local locCode = tonumber(player.locationCode) or -1
	local okFs, fs = pcall(function()
		return World:GetFrontendState()
	end)
	local inFrontend = okFs and type(fs) == "number" and fs ~= 0
	local worldLoaded = (type(world) == "table" and world.isLoaded == true)

	if player.valid == true then
		local inWorld = (player.isOnPlanet == true) or (player.isInSpace == true) or (locCode >= 0)
		if not inWorld then
			return false, if worldLoaded then "loading_save(wait_spawn)" else "waiting_save(not_in_world)"
		end
		if type(world) == "table" and world.isLoaded ~= nil and not worldLoaded then
			return false, "waiting_save(world_unloaded)"
		end
		if (currentContext == "" or currentContext == "menu") and inFrontend then
			return false, "waiting_save(frontend_open)"
		end
		return true, "in_game"
	end

	local okE, env = pcall(function()
		return Environment:GetTelemetry()
	end)
	local envValid = okE and type(env) == "table" and env.valid == true

	if envValid and locCode >= 0 and not inFrontend then
		if (currentContext == "" or currentContext == "menu") and type(world) == "table" and world.isLoaded ~= nil and not worldLoaded then
			return false, "loading_save(world_not_loaded)"
		end
		return true, "in_game(telemetry_fallback)"
	end

	return false, if worldLoaded then "loading_save(wait_spawn)" else "waiting_save(player_invalid)"
end

function Sensors.getGameCategory(currentContext: string): string?
	isInsideBase = false

	local okP, player = pcall(function()
		return Player:GetSnapshot()
	end)
	local okW, world = pcall(function()
		return World:GetInfo()
	end)

	local inGame, gateReason = isSaveLoadedInGame(okP and player or nil, okW and world or nil, currentContext)
	if not inGame then
		lastSummary = gateReason
		resetDamageTracker()
		damageCombatUntil = -1
		stormSignalActive = false
		stormHoldUntil = -1
		return nil
	end

	updateDamageCombatTracker(player, player.isInSpace == true)

	local okE, env = pcall(function()
		return Environment:GetTelemetry()
	end)
	local okB, biome = pcall(function()
		return Environment:GetBiome()
	end)
	local okS, ship = pcall(function()
		return Starship:GetInfo()
	end)

	local envTbl = okE and env or nil
	local biomeTbl = okB and biome or nil
	local shipTbl = (okS and type(ship) == "table" and ship.valid == true) and ship or nil

	local locCode = tonumber(player.locationCode) or -1
	local moveState = tostring(player.movementState or "")
	local locName = tostring(player.location or "")
		.. " " .. (envTbl and tostring(envTbl.locationName or "") or "")
		.. " " .. (okW and type(world) == "table" and tostring(world.currentPlanet or "") or "")

	-- Check station/anomaly/freighter before generic isInSpace
	if player.isInSpaceStation == true or locCode == 2 then
		lastSummary = "locCode=" .. tostring(locCode) .. "(space_station)"
		return "space_station"
	elseif player.isInAnomaly == true or locCode == 14 or locCode == 15 then
		lastSummary = "locCode=" .. tostring(locCode) .. "(anomaly)"
		return "anomaly"
	elseif locCode == 11 then
		lastSummary = "locCode=11(derelict)"
		return "derelict"
	elseif player.isOnFreighter == true or locCode == 9 or locCode == 10 then
		lastSummary = "locCode=" .. tostring(locCode) .. "(freighter)"
		return "freighter"
	end

	-- Deep space flight (locCode 0/1 or isInSpace=true): never override to space_station via stale ship.isLanded
	if player.isInSpace == true or locCode == 0 or locCode == 1 then
		if detectCombat(true) then
			lastSummary = "space+combat"
			return "combat_space"
		end
		lastSummary = "space_flight(locCode=" .. tostring(locCode) .. ")"
		return "ship_space"
	end

	if player.isOnPlanet == true or (locCode >= 3 and locCode <= 8) then
		local planetBiome = resolveBiomeContext(envTbl, biomeTbl)

		local inShipOnPlanet = (locCode == 4)
			or (shipTbl ~= nil and shipTbl.isLanded == false)
			or containsAny(moveState, { "ship", "flight", "fly" })
		if inShipOnPlanet then
			if detectCombat(false) then
				lastSummary = "planet_ship_combat"
				return "combat_ground"
			end
			lastSummary = "ship_on_planet(" .. planetBiome .. ")"
			return planetBiome
		end

		if detectCombat(false) then
			lastSummary = "ground_combat"
			return "combat_ground"
		end

		-- Base (locCode=8) keeps the planet's music playing and triggers indoor muffle
		if locCode == 6 then
			lastSummary = "underwater(locCode=6)"
			return "underwater"
		elseif locCode == 7 then
			lastSummary = "cave(locCode=7)"
			return "cave"
		elseif locCode == 8 then
			isInsideBase = true
		end

		if containsAny(moveState, { "swim", "underwater", "submerg", "dive", "nautilon", "water" })
			or containsAny(locName, { "underwater", "deep ocean" })
		then
			lastSummary = "underwater(move=" .. moveState .. ")"
			return "underwater"
		end

		if containsAny(locName, { "cave", "cavern", "subterranean", "underground" }) then
			lastSummary = "cave(loc=" .. locName .. ")"
			return "cave"
		end

		local isCaveRay, isBaseRay, rayInfo = probeEnclosure()
		if isBaseRay or (isCaveRay and isNearPlayerBase()) then
			isInsideBase = true
		elseif isCaveRay and not isInsideBase then
			lastSummary = "cave(" .. rayInfo .. ")"
			return "cave"
		end

		local special = detectNearbySpecialLocation(locName)
		if special == "settlement" then
			local suffix = string.gsub(planetBiome, "^planet_", "")
			lastSummary = (isInsideBase and "base+" or "") .. "settlement(" .. suffix .. ")"
			return "settlement_" .. suffix
		elseif special == "freighter" or special == "anomaly" then
			lastSummary = "planet_special(" .. special .. ")"
			return special
		end

		lastSummary = string.format("%splanet(%s,move=%s,%s)", isInsideBase and "base+" or "", planetBiome, moveState, rayInfo)
		return planetBiome
	end

	local interiorSpecial = detectNearbySpecialLocation(locName)
	if interiorSpecial then
		lastSummary = "interior(" .. interiorSpecial .. ")"
		return interiorSpecial
	end

	if currentContext ~= "" and currentContext ~= "menu" then
		lastSummary = "keep(" .. currentContext .. ",locCode=" .. tostring(locCode) .. ")"
		return currentContext
	end

	lastSummary = "fallback(planet_normal,locCode=" .. tostring(locCode) .. ")"
	return "planet_normal"
end

return Sensors
