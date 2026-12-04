--!strict
-- Logging, persistent status dump and HUD notifications

local Config = require("./config")

local Logger = {}

local SaveService: any = nil
local HudService: any = nil
local getSnapshotFn: (() -> { [string]: any })? = nil

local buffer: { string } = {}
local dirty = false
local lastFlushTime = 0
local nowFn: () -> number = function() return 0 end

function Logger.init(saveSvc: any, hudSvc: any, timeGetter: () -> number, snapshotGetter: () -> { [string]: any })
	SaveService = saveSvc
	HudService = hudSvc
	nowFn = timeGetter
	getSnapshotFn = snapshotGetter
end

function Logger.getBuffer(): { string }
	return buffer
end

function Logger.flush(force: boolean)
	local now = nowFn()
	if not force and not dirty then
		return
	end
	if not force and (now - lastFlushTime) < 3.0 then
		return
	end

	dirty = false
	lastFlushTime = now

	if not SaveService then
		return
	end

	pcall(function()
		local status = if getSnapshotFn then getSnapshotFn() else {}
		status.uptimeSec = math.floor(now * 10) / 10
		SaveService:Write("logs.json", {
			status = status,
			logs = buffer,
		})
	end)
end

local function write(level: string, message: string)
	local stamp = string.format("[%.1fs][%s] %s", nowFn(), level, message)
	table.insert(buffer, stamp)
	if #buffer > Config.MAX_LOG_ENTRIES then
		table.remove(buffer, 1)
	end
	dirty = true

	pcall(function()
		local okN, nativeApi = pcall(require, "@orion/_native")
		if okN and type(nativeApi) == "table" and type(nativeApi.runtime) == "table" and type(nativeApi.runtime.log) == "function" then
			nativeApi.runtime.log(level, "[NMSMusicOverhaul] " .. message)
		end
	end)
end

function Logger.info(message: string)
	write("INFO", message)
end

function Logger.warn(message: string)
	write("WARN", message)
end

function Logger.error(message: string)
	write("ERROR", message)
end

function Logger.safeCall(label: string, callback: () -> ()): boolean
	local ok, err = xpcall(callback, function(e)
		return tostring(e)
	end)
	if not ok then
		Logger.error(label .. " failed: " .. tostring(err))
	end
	return ok
end

function Logger.notify(title: string, message: string, duration: number?, style: string?)
	if not HudService then
		return
	end
	local dur = duration or Config.NOTIFICATION_DURATION
	pcall(function()
		HudService:Notify(title, message, style or "info", dur)
	end)
end

return Logger
