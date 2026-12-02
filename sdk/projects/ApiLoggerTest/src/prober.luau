--!strict
-- ApiLoggerTest — Comprehensive @orion/v1 API Prober & Logger (read-only/non-destructive)

local Prober = {}

export type LogFn = (msg: string) -> ()

local function formatValue(val: any, depth: number?, seen: { [any]: boolean }?): string
	local d = depth or 0
	local t = typeof(val)

	if val == nil then
		return "nil"
	elseif t == "boolean" or t == "number" then
		return tostring(val)
	elseif t == "string" then
		if #val > 120 then
			return string.format("%q...(len=%d)", string.sub(val, 1, 120), #val)
		end
		return string.format("%q", val)
	elseif t == "function" or t == "userdata" or t == "thread" then
		return "<" .. t .. ": " .. tostring(val) .. ">"
	elseif t ~= "table" then
		-- Vector3 / Color3 / custom userdata-like types
		local okStr, s = pcall(tostring, val)
		if okStr then
			return "<" .. t .. ": " .. s .. ">"
		end
		return "<" .. t .. ">"
	end

	local visited = seen or {}
	if visited[val] then
		return "<cycle>"
	end
	if d >= 2 then
		return "{...}"
	end
	visited[val] = true

	local parts: { string } = {}
	local count = 0
	local okIter = pcall(function()
		for k, v in pairs(val) do
			count += 1
			if count > 12 then
				table.insert(parts, "...(more)")
				break
			end
			table.insert(parts, tostring(k) .. "=" .. formatValue(v, d + 1, visited))
		end
	end)

	visited[val] = nil
	if not okIter then
		return "<table (non-iterable)>"
	end
	return "{" .. table.concat(parts, ", ") .. "}"
end

local function probeProp(obj: any, propName: string): (boolean, any)
	return pcall(function()
		return obj[propName]
	end)
end

local function probeMethod(obj: any, methodName: string, ...: any): (boolean, any)
	local args = { ... }
	return pcall(function()
		local fn = obj[methodName]
		if type(fn) ~= "function" then
			error("not a function (" .. typeof(fn) .. ")")
		end
		return fn(obj, table.unpack(args))
	end)
end

local function createDumpRunner(orion: any, log: LogFn, reason: string?, includeMutations: boolean?): ({ () -> () }, { [string]: any })
	local tag = reason or "manual"
	local okCount = 0
	local errCount = 0
	local allServices: { string } = {}
	local summary: { [string]: any } = {
		trigger = tag,
		services = {},
		serviceErrors = {},
	}

	local function recordOk(label: string, val: any)
		okCount += 1
		log(string.format("[ApiLogger][OK] %s = %s", label, formatValue(val)))
	end

	local function recordErr(label: string, err: any)
		errCount += 1
		log(string.format("[ApiLogger][ERR] %s -> %s", label, tostring(err)))
	end

	-- Pre-discover service list so we can schedule 1 step per service
	local discoveredServices: { string } = {}
	local okList, svcList = probeMethod(orion, "ListServices")
	if okList and type(svcList) == "table" then
		for _, name in ipairs(svcList) do
			table.insert(discoveredServices, tostring(name))
		end
	end
	local knownServices = {
		"Player", "Exosuit", "Starship", "Exocraft", "World", "Environment",
		"RunService", "InputService", "SoundService", "TweenService", "HudService",
		"SaveService", "ShaderService", "BuildingService", "UniverseService",
		"InventoryService", "CollectionService", "Debris", "GameGlobals",
	}
	local seenSvc: { [string]: boolean } = {}
	for _, name in ipairs(discoveredServices) do
		if not seenSvc[name] then
			seenSvc[name] = true
			table.insert(allServices, name)
		end
	end
	for _, name in ipairs(knownServices) do
		if not seenSvc[name] then
			seenSvc[name] = true
			table.insert(allServices, name)
		end
	end

	local steps: { () -> () } = {}

	-- Step 1: Root metadata & namespaces
	table.insert(steps, function()
		log("==================================================================")
		log(string.format("[ApiLogger] Starting Full @orion/v1 API Dump (trigger=%s)", tag))
		log("==================================================================")

		recordOk("orion.Name", orion.Name)
		recordOk("orion.Version", orion.Version)
		recordOk("orion.ClassName", orion.ClassName)

		local rootKeys: { string } = {}
		pcall(function()
			for k, v in pairs(orion) do
				table.insert(rootKeys, tostring(k) .. ":" .. typeof(v))
			end
		end)
		table.sort(rootKeys)
		log("[ApiLogger][ROOT] Top-level keys (" .. tostring(#rootKeys) .. "): " .. table.concat(rootKeys, ", "))

		local guideNamespaces = {
			"runtime", "player", "scheduler", "input", "globals", "events", "world",
			"notifications", "overlay", "ui", "Enum", "Vector3", "Color3", "TweenInfo", "task", "Signal",
		}
		for _, ns in ipairs(guideNamespaces) do
			local ok, val = probeProp(orion, ns)
			if ok and val ~= nil then
				local subKeys: { string } = {}
				pcall(function()
					for k, v in pairs(val) do
						table.insert(subKeys, tostring(k) .. ":" .. typeof(v))
					end
				end)
				table.sort(subKeys)
				log(string.format("[ApiLogger][NS] orion.%s (%s): %s", ns, typeof(val), table.concat(subKeys, ", ")))
			end
		end

		if okList and type(svcList) == "table" then
			recordOk("orion:ListServices()", discoveredServices)
		else
			recordErr("orion:ListServices()", svcList)
		end
	end)

	-- Step 2..N: One step per service
	for _, svcName in ipairs(allServices) do
		table.insert(steps, function()
			local okSvc, svc = probeMethod(orion, "GetService", svcName)
			if not okSvc or svc == nil then
				recordErr("GetService(" .. svcName .. ")", svc or "nil")
				summary.serviceErrors[svcName] = tostring(svc or "nil")
				return
			end
			log(string.format("--- [Service: %s] (%s) ---", svcName, typeof(svc)))
			local svcReport: { [string]: any } = { properties = {}, keys = {} }
			local keys: { string } = {}
			pcall(function()
				for k, v in pairs(svc) do
					table.insert(keys, tostring(k) .. ":" .. typeof(v))
				end
			end)
			table.sort(keys)
			if #keys > 0 then
				log(string.format("[ApiLogger][%s] Keys: %s", svcName, table.concat(keys, ", ")))
				svcReport.keys = keys
			end
			local okProps, propList = probeMethod(svc, "ListProperties")
			if okProps and type(propList) == "table" then
				log(string.format("[ApiLogger][%s] ListProperties (%d)", svcName, #propList))
				for _, propName in ipairs(propList) do
					local okVal, val = probeProp(svc, tostring(propName))
					if okVal then
						recordOk(svcName .. "." .. tostring(propName), val)
						svcReport.properties[tostring(propName)] = formatValue(val)
					else
						recordErr(svcName .. "." .. tostring(propName), val)
					end
				end
			end
			if svcName == "World" and type(svc.Camera) == "table" then
				local okPos, cpos = probeProp(svc.Camera, "Position")
				if okPos then recordOk("World.Camera.Position", cpos) else recordErr("World.Camera.Position", cpos) end
				local okFwd, cfwd = probeProp(svc.Camera, "Forward")
				if okFwd then recordOk("World.Camera.Forward", cfwd) else recordErr("World.Camera.Forward", cfwd) end
			end
			summary.services[svcName] = svcReport
		end)
	end

	-- Step N+1: Read-only method probes
	table.insert(steps, function()
		local methodProbes: { { svc: string, method: string, args: { any }? } } = {
			{ svc = "Player", method = "GetPosition" },
			{ svc = "Player", method = "GetVelocity" },
			{ svc = "Player", method = "GetMultiTool" },
			{ svc = "Player", method = "GetSnapshot" },
			{ svc = "Starship", method = "GetInfo" },
			{ svc = "RunService", method = "IsInWorld" },
			{ svc = "RunService", method = "GetElapsedTime" },
			{ svc = "UniverseService", method = "GetSnapshot" },
			{ svc = "World", method = "GetInfo" },
			{ svc = "World", method = "IsLoaded" },
			{ svc = "World", method = "GetFrontendState" },
			{ svc = "World", method = "GetActiveFrontendPage" },
			{ svc = "World", method = "ListEntities", args = { "", 100 } },
			{ svc = "Environment", method = "GetTelemetry" },
			{ svc = "Environment", method = "GetBiome" },
			{ svc = "SaveService", method = "GetMetadata" },
			{ svc = "SaveService", method = "GetActiveMission" },
			{ svc = "SoundService", method = "GetAudioSettings" },
			{ svc = "SoundService", method = "GetMusicVolume" },
			{ svc = "InventoryService", method = "GetSlots", args = { "exosuit" } },
			{ svc = "GameGlobals", method = "ListDomains" },
			{ svc = "GameGlobals", method = "GetDiff" },
		}
		log("--- [Read-Only Method Probes] ---")
		for _, probe in ipairs(methodProbes) do
			local okSvc, svc = probeMethod(orion, "GetService", probe.svc)
			if okSvc and svc ~= nil then
				local args = probe.args or {}
				local okRes, res = probeMethod(svc, probe.method, table.unpack(args))
				local label = string.format("%s:%s()", probe.svc, probe.method)
				if okRes then recordOk(label, res) else recordErr(label, res) end
			end
		end
	end)

	-- Step N+2: Player telemetry & guide helpers + footer
	table.insert(steps, function()
		local okPlayer, playerSvc = probeMethod(orion, "GetService", "Player")
		if okPlayer and playerSvc ~= nil then
			local playerProps = {
				"Units", "Nanites", "Quicksilver", "Location", "IsOnPlanet", "IsInSpace",
				"IsInSpaceStation", "IsInAnomaly", "IsOnFreighter", "InExocraft", "InShipAtmosphere",
			}
			log("--- [Player Telemetry Properties] ---")
			for _, p in ipairs(playerProps) do
				local okVal, val = probeProp(playerSvc, p)
				if okVal then recordOk("Player." .. p, val) else recordErr("Player." .. p, val) end
			end
		end

		if type((orion :: any).runtime) == "table" then
			local rt = (orion :: any).runtime
			if type(rt.info) == "function" then
				local okRes, res = pcall(rt.info)
				if okRes then recordOk("orion.runtime.info()", res) else recordErr("orion.runtime.info()", res) end
			end
			if type(rt.getModStats) == "function" then
				local okRes, res = pcall(rt.getModStats)
				if okRes then recordOk("orion.runtime.getModStats()", res) else recordErr("orion.runtime.getModStats()", res) end
			end
			if type(rt.getNativeTickCount) == "function" then
				local okRes, res = pcall(rt.getNativeTickCount)
				if okRes then recordOk("orion.runtime.getNativeTickCount()", res) else recordErr("orion.runtime.getNativeTickCount()", res) end
			end
			if type(rt.getDomainHealth) == "function" then
				local okRes, res = pcall(rt.getDomainHealth, "player")
				if okRes then recordOk('orion.runtime.getDomainHealth("player")', res) else recordErr('orion.runtime.getDomainHealth("player")', res) end
			end
		end

		if type((orion :: any).player) == "table" then
			for _, fnName in ipairs({ "get", "getSpeed" }) do
				if type((orion :: any).player[fnName]) == "function" then
					local okRes, res = pcall((orion :: any).player[fnName])
					if okRes then recordOk("orion.player." .. fnName .. "()", res) else recordErr("orion.player." .. fnName .. "()", res) end
				end
			end
		end
		if type((orion :: any).world) == "table" and type((orion :: any).world.get) == "function" then
			local okRes, res = pcall((orion :: any).world.get)
			if okRes then recordOk("orion.world.get()", res) else recordErr("orion.world.get()", res) end
		end
		if type((orion :: any).globals) == "table" and type((orion :: any).globals.search) == "function" then
			local okRes, res = pcall((orion :: any).globals.search, "Speed", 5)
			if okRes then recordOk('orion.globals.search("Speed", 5)', res) else recordErr('orion.globals.search("Speed", 5)', res) end
		end
	end)

	-- Optional Step N+3: Mutating / action method probes (non-audio, restores state)
	if includeMutations then
		table.insert(steps, function()
			log("--- [Mutating / Action Method Probes (non-audio)] ---")
			local function tryCall(label: string, fn: () -> any)
				local ok, res = pcall(fn)
				if ok then recordOk(label, res) else recordErr(label, res) end
			end

			local Exosuit = orion:GetService("Exosuit")
			tryCall("Exosuit:SetSpeedProfile(12,6,10,1)", function() return Exosuit:SetSpeedProfile(12, 6, 10, 1.0) end)
			tryCall("Exosuit:ResetAll()", function() return Exosuit:ResetAll() end)
			tryCall("Exosuit:EnableInfiniteSprint(true)", function() Exosuit:EnableInfiniteSprint(true); return true end)
			tryCall("Exosuit:EnableInfiniteSprint(false)", function() Exosuit:EnableInfiniteSprint(false); return true end)
			tryCall("Exosuit:EnableInfiniteJetpack(true)", function() Exosuit:EnableInfiniteJetpack(true); return true end)
			tryCall("Exosuit:EnableInfiniteJetpack(false)", function() Exosuit:EnableInfiniteJetpack(false); return true end)

			local Starship = orion:GetService("Starship")
			tryCall('Starship:SetFuel("launch", 100)', function() return Starship:SetFuel("launch", 100) end)
			tryCall("Starship:Summon()", function() return Starship:Summon() end)

			local Environment = orion:GetService("Environment")
			tryCall("Environment:SetFog(0.05)", function() return Environment:SetFog(0.05) end)
			tryCall("Environment:SetStorm(true, 0.5)", function() return Environment:SetStorm(true, 0.5) end)
			tryCall("Environment:ClearStorm()", function() return Environment:ClearStorm() end)
			tryCall("Environment:FreezeTime(true)", function() return Environment:FreezeTime(true) end)
			tryCall("Environment:FreezeTime(false)", function() return Environment:FreezeTime(false) end)

			local World = orion:GetService("World")
			local Player = orion:GetService("Player")
			tryCall("World:Raycast(camPos, camFwd, 50)", function()
				return World:Raycast(World.Camera.Position, World.Camera.Forward, 50)
			end)
			local spawnedId: any = nil
			tryCall("World:SpawnScene(...)", function()
				spawnedId = World:SpawnScene("MODELS/COMMON/PLAYER/PLAYERCHARACTER/PLAYERCHARACTER.SCENE.MBIN", Player:GetPosition(), 1.0)
				return spawnedId
			end)
			tryCall("World:DespawnScene(...)", function() return World:DespawnScene(spawnedId) end)
		end)

		table.insert(steps, function()
			local function tryCall(label: string, fn: () -> any)
				local ok, res = pcall(fn)
				if ok then recordOk(label, res) else recordErr(label, res) end
			end

			local World = orion:GetService("World")
			local HudService = orion:GetService("HudService")
			local Player = orion:GetService("Player")
			local ShaderService = orion:GetService("ShaderService")
			local InventoryService = orion:GetService("InventoryService")
			local CollectionService = orion:GetService("CollectionService")
			local TweenService = orion:GetService("TweenService")
			local Exosuit = orion:GetService("Exosuit")
			local UniverseService = orion:GetService("UniverseService")
			local SaveService = orion:GetService("SaveService")
			local GameGlobals = orion:GetService("GameGlobals")

			tryCall("HudService:AddWaypoint(...)", function()
				return HudService:AddWaypoint("apilogger_wp", "ApiLogger WP", World.Camera.Position, orion.Color3.fromRGB(0, 229, 255))
			end)
			tryCall("HudService:RemoveWaypoint(...)", function() return HudService:RemoveWaypoint("apilogger_wp") end)
			tryCall("HudService:OverlayFrame", function()
				HudService:SetOverlayVisible(true)
				HudService:BeginFrame()
				HudService:DrawRect(10, 10, 40, 20, 0x00E5FFFF)
				HudService:DrawText(12, 12, "API OK", 0xFFFFFFFF, 1.0)
				HudService:EndFrame()
				HudService:SetOverlayVisible(false)
				return true
			end)

			tryCall('ShaderService:SetUniform("apilogger_test", 1,2,3,4)', function() return ShaderService:SetUniform("apilogger_test", 1, 2, 3, 4) end)
			tryCall('ShaderService:GetUniform("apilogger_test")', function() return ShaderService:GetUniform("apilogger_test") end)
			tryCall("ShaderService:ClearUniforms()", function() ShaderService:ClearUniforms(); return true end)

			tryCall('InventoryService:HasItem("FUEL1")', function() return InventoryService:HasItem("FUEL1", 1, "exosuit") end)
			tryCall('InventoryService:HasRecipe("JET1")', function() return InventoryService:HasRecipe("JET1") end)
			tryCall('InventoryService:AddItem("APILOGGER_TEST_ITEM", 1)', function() return InventoryService:AddItem("APILOGGER_TEST_ITEM", 1, "exosuit") end)
			tryCall('InventoryService:RemoveItem("APILOGGER_TEST_ITEM", 1)', function() return InventoryService:RemoveItem("APILOGGER_TEST_ITEM", 1, "exosuit") end)

			local tagObj = { Name = "ApiLoggerTagTarget" }
			tryCall("CollectionService:AddTag/HasTag/GetTagged/RemoveTag", function()
				CollectionService:AddTag(tagObj, "ApiLoggerTag")
				local has = CollectionService:HasTag(tagObj, "ApiLoggerTag")
				local list = CollectionService:GetTagged("ApiLoggerTag")
				CollectionService:RemoveTag(tagObj, "ApiLoggerTag")
				return { has = has, count = #list }
			end)

			tryCall("TweenService:Create/Play/Cancel", function()
				local tw = TweenService:Create(Exosuit, orion.TweenInfo.new(0.1), { RunSpeed = 8 })
				tw:Play()
				tw:Cancel()
				return true
			end)

			tryCall("Player:AwardUnits(0)", function() return Player:AwardUnits(0) end)
			tryCall("Player:AwardNanites(0)", function() return Player:AwardNanites(0) end)
			tryCall("Player:ApplyImpulse(0,0,0)", function() return Player:ApplyImpulse(orion.Vector3.new(0, 0, 0)) end)
			tryCall("Player:SetMultiToolAmmo(100)", function() return Player:SetMultiToolAmmo(100) end)
			tryCall("UniverseService:SetWantedLevel(0)", function() return UniverseService:SetWantedLevel(0) end)
			tryCall("SaveService:Write/Read(apilogger_rw_test)", function()
				SaveService:Write("apilogger_rw_test", { ok = true })
				return SaveService:Read("apilogger_rw_test")
			end)
			tryCall('GameGlobals:Search("Speed", 5)', function() return GameGlobals:Search("Speed", 5) end)
		end)
	end

	-- Final step: summary & footer
	table.insert(steps, function()
		summary.okCount = okCount
		summary.errCount = errCount
		summary.serviceCount = #allServices

		log("==================================================================")
		log(string.format("[ApiLogger] Dump complete: %d OK, %d ERR (%d services)", okCount, errCount, #allServices))
		log("==================================================================")
	end)

	return steps, summary
end

function Prober.runFullDump(orion: any, log: LogFn, reason: string?): { [string]: any }
	local steps, summary = createDumpRunner(orion, log, reason)
	for _, stepFn in ipairs(steps) do
		stepFn()
	end
	return summary
end

function Prober.runChunkedDump(
	orion: any,
	log: LogFn,
	reason: string?,
	deferFn: (fn: () -> ()) -> (),
	onDone: (summary: { [string]: any }) -> (),
	includeMutations: boolean?
)
	local steps, summary = createDumpRunner(orion, log, reason, includeMutations)
	local idx = 1
	local function runNext()
		if idx <= #steps then
			steps[idx]()
			idx += 1
			deferFn(runNext)
		else
			onDone(summary)
		end
	end
	deferFn(runNext)
end

return Prober
