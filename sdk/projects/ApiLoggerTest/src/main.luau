--!strict
-- ApiLoggerTest — Main Entrypoint
local orion = require("@orion/v1")
local Prober = require("./prober")

local Mod = {}
local connections: { any } = {}
local wasInWorld = false
local elapsedCheck = 0

local function log(msg: string)
	local runtimeTbl = (orion :: any).runtime
	if type(runtimeTbl) == "table" and type(runtimeTbl.log) == "function" then
		local ok = pcall(runtimeTbl.log, "INFO", msg)
		if ok then
			return
		end
	end
	print(msg)
end

local isDumping = false

local function executeDump(reason: string, chunked: boolean?)
	if isDumping then
		return
	end

	local logLines: { string } = {}
	local function captureLog(msg: string)
		table.insert(logLines, msg)
		log(msg)
	end

	local function finishDump(summary: { [string]: any })
		isDumping = false
		pcall(function()
			local SaveService = orion:GetService("SaveService")
			if SaveService and type(SaveService.Write) == "function" then
				SaveService:Write("api_logger_last_dump", summary)
				SaveService:Write("api_logger_lines", logLines)
				log("[ApiLogger] Saved report & lines to SaveService ('api_logger_last_dump', 'api_logger_lines')")
			end
		end)

		pcall(function()
			local HudService = orion:GetService("HudService")
			if HudService and type(HudService.Notify) == "function" then
				local body = string.format(
					"Dump (%s): %d OK / %d ERR",
					reason,
					tonumber(summary.okCount) or 0,
					tonumber(summary.errCount) or 0
				)
				HudService:Notify("ApiLoggerTest", body, "info", 3.5)
			end
		end)
	end

	local taskTbl = (orion :: any).task
	if chunked and type(taskTbl) == "table" and type(taskTbl.defer) == "function" and type(Prober.runChunkedDump) == "function" then
		isDumping = true
		Prober.runChunkedDump(orion, captureLog, reason, taskTbl.defer, finishDump, true)
	else
		local summary = Prober.runFullDump(orion, captureLog, reason)
		if type(taskTbl) == "table" and type(taskTbl.defer) == "function" then
			taskTbl.defer(function()
				finishDump(summary)
			end)
		else
			finishDump(summary)
		end
	end
end

function Mod.onBoot()
	log("[ApiLoggerTest] Booting API Logger & Prober...")

	-- 1. Initial dump on boot
	executeDump("onBoot")

	-- 2. Bind F9 to trigger a fresh dump anytime
	pcall(function()
		local InputService = orion:GetService("InputService")
		local EnumTbl = (orion :: any).Enum
		local keyF9 = if EnumTbl and EnumTbl.KeyCode and EnumTbl.KeyCode.F9 then EnumTbl.KeyCode.F9 else 0x78
		if InputService and type(InputService.BindAction) == "function" then
			InputService:BindAction("ApiLogger_Dump", keyF9, function()
				executeDump("hotkey_F9", true)
			end)
			log("[ApiLoggerTest] Bound F9 -> ApiLogger_Dump")
		end
	end)

	-- 3. Listen to Environment signals if available
	pcall(function()
		local Environment = orion:GetService("Environment")
		if Environment then
			if Environment.LocationChanged and type(Environment.LocationChanged.Connect) == "function" then
				local conn = Environment.LocationChanged:Connect(function(loc: any)
					log("[ApiLogger][Event] Environment.LocationChanged -> " .. tostring(loc))
				end)
				table.insert(connections, conn)
			end
			if Environment.StormChanged and type(Environment.StormChanged.Connect) == "function" then
				local conn = Environment.StormChanged:Connect(function(active: any)
					log("[ApiLogger][Event] Environment.StormChanged -> " .. tostring(active))
				end)
				table.insert(connections, conn)
			end
		end
	end)

	-- 4. Auto-dump once when entering the world (since onBoot is often in main menu)
	pcall(function()
		local RunService = orion:GetService("RunService")
		if RunService and RunService.Heartbeat and type(RunService.Heartbeat.Connect) == "function" then
			local conn = RunService.Heartbeat:Connect(function(dt: number)
				elapsedCheck += dt
				if elapsedCheck < 2.0 then
					return
				end
				elapsedCheck = 0

				local okInWorld, inWorld = pcall(function()
					return RunService:IsInWorld()
				end)
				if okInWorld and inWorld == true and not wasInWorld then
					wasInWorld = true
					log("[ApiLogger][Event] Detected world entry -> running in-world API dump")
					executeDump("world_entry", true)
				elseif okInWorld and inWorld == false and wasInWorld then
					wasInWorld = false
					log("[ApiLogger][Event] Left world (back to menu/loading)")
				end
			end)
			table.insert(connections, conn)
		end
	end)
end

function Mod.onUnload()
	for _, conn in ipairs(connections) do
		pcall(function()
			if conn and type(conn.Disconnect) == "function" then
				conn:Disconnect()
			end
		end)
	end
	table.clear(connections)
	log("[ApiLoggerTest] Unloaded")
end

return Mod
