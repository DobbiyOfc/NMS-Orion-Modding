--!strict
-- ============================================================================
-- NMS Orion API v1 (@orion/v1) — Unified Service-Oriented Modding API
-- Designed specifically for No Man's Sky offline & single-player modding.
-- Built on top of OrionCore native bindings, @orion/screen & 34 Live NMS Singletons.
--
-- Quick Start:
--   local nms = require("@orion/v1")
--   local Exosuit = nms:GetService("Exosuit")
--   local Starship = nms:GetService("Starship")
--   local HudService = nms:GetService("HudService")
--
--   Exosuit.RunSpeed = 24
--   Exosuit.JetpackMaxSpeed = 28
--   Starship.HoverMaxSpeed = 140
--   HudService:Notify("MyMod", "Speed boosted!", "success", 3)
-- ============================================================================

local orion = require("@orion/_native")

local function getPlayerSnap(): any
	local p = orion.player
	if p then
		local fn = p.getSnapshot or p.get
		if type(fn) == "function" then return fn() end
	end
	return nil
end

local function getUniverseSnap(): any
	local u = orion.universe
	if u then
		local fn = u.getSnapshot or u.get
		if type(fn) == "function" then return fn() end
	end
	return nil
end

local function getTelemetrySnap(): any
	local t = orion.telemetry
	if t and type(t.getSnapshot) == "function" then return t.getSnapshot() end
	local e = orion.environment
	if e and type(e.get) == "function" then return e.get() end
	return nil
end

local function getBiomeSnap(): any
	local b = orion.biome
	if b and type(b.getSnapshot) == "function" then return b.getSnapshot() end
	local e = orion.environment
	if e and type(e.getBiome) == "function" then return e.getBiome() end
	return nil
end

-- ============================================================================
-- 1. Core Math & Value Types (Vector3, Color3, TweenInfo, Enum)
-- ============================================================================

export type Vector3 = {
	X: number,
	Y: number,
	Z: number,
	Magnitude: number,
	Unit: Vector3,
	Dot: (self: Vector3, other: Vector3) -> number,
	Cross: (self: Vector3, other: Vector3) -> Vector3,
	Lerp: (self: Vector3, goal: Vector3, alpha: number) -> Vector3,
	Distance: (self: Vector3, other: Vector3) -> number,
}

local Vector3Class = {}
local Vector3MT: any = {}

local function newVector3(x: number?, y: number?, z: number?): any
	return setmetatable({
		X = x or 0,
		Y = y or 0,
		Z = z or 0,
	}, Vector3MT)
end

Vector3Class.new = newVector3
Vector3Class.zero = newVector3(0, 0, 0)
Vector3Class.one = newVector3(1, 1, 1)
Vector3Class.xAxis = newVector3(1, 0, 0)
Vector3Class.yAxis = newVector3(0, 1, 0)
Vector3Class.zAxis = newVector3(0, 0, 1)

function Vector3Class:Dot(other: any): number
	return self.X * other.X + self.Y * other.Y + self.Z * other.Z
end

function Vector3Class:Cross(other: any): any
	return newVector3(
		self.Y * other.Z - self.Z * other.Y,
		self.Z * other.X - self.X * other.Z,
		self.X * other.Y - self.Y * other.X
	)
end

function Vector3Class:Lerp(goal: any, alpha: number): any
	return newVector3(
		self.X + (goal.X - self.X) * alpha,
		self.Y + (goal.Y - self.Y) * alpha,
		self.Z + (goal.Z - self.Z) * alpha
	)
end

function Vector3Class:Distance(other: any): number
	local dx = self.X - other.X
	local dy = self.Y - other.Y
	local dz = self.Z - other.Z
	return math.sqrt(dx * dx + dy * dy + dz * dz)
end

Vector3MT.__index = function(self: any, key: string): any
	if key == "Magnitude" then
		return math.sqrt(self.X * self.X + self.Y * self.Y + self.Z * self.Z)
	elseif key == "Unit" then
		local mag = math.sqrt(self.X * self.X + self.Y * self.Y + self.Z * self.Z)
		if mag <= 1e-6 then
			return newVector3(0, 0, 0)
		end
		return newVector3(self.X / mag, self.Y / mag, self.Z / mag)
	end
	return (Vector3Class :: any)[key]
end

Vector3MT.__add = function(a: any, b: any): any
	return newVector3(a.X + b.X, a.Y + b.Y, a.Z + b.Z)
end
Vector3MT.__sub = function(a: any, b: any): any
	return newVector3(a.X - b.X, a.Y - b.Y, a.Z - b.Z)
end
Vector3MT.__unm = function(a: any): any
	return newVector3(-a.X, -a.Y, -a.Z)
end
Vector3MT.__mul = function(a: any, b: any): any
	if type(a) == "number" then
		return newVector3(a * b.X, a * b.Y, a * b.Z)
	elseif type(b) == "number" then
		return newVector3(a.X * b, a.Y * b, a.Z * b)
	end
	return newVector3(a.X * b.X, a.Y * b.Y, a.Z * b.Z)
end
Vector3MT.__div = function(a: any, b: any): any
	if type(b) == "number" then
		return newVector3(a.X / b, a.Y / b, a.Z / b)
	end
	return newVector3(a.X / b.X, a.Y / b.Y, a.Z / b.Z)
end
Vector3MT.__tostring = function(self: any): string
	return string.format("Vector3(%.3f, %.3f, %.3f)", self.X, self.Y, self.Z)
end

-- Color3
local Color3Class = {}
local Color3MT: any = { __index = Color3Class }

local function newColor3(r: number?, g: number?, b: number?): any
	return setmetatable({ R = r or 0, G = g or 0, B = b or 0 }, Color3MT)
end

Color3Class.new = newColor3
function Color3Class.fromRGB(r: number, g: number, b: number): any
	return newColor3((r or 0) / 255, (g or 0) / 255, (b or 0) / 255)
end
function Color3Class.fromHex(hex: string): any
	local clean = string.gsub(hex, "^#", "")
	local n = tonumber(clean, 16) or 0
	local r = math.floor(n / 65536) % 256
	local g = math.floor(n / 256) % 256
	local b = n % 256
	return Color3Class.fromRGB(r, g, b)
end
function Color3Class:Lerp(goal: any, alpha: number): any
	return newColor3(
		self.R + (goal.R - self.R) * alpha,
		self.G + (goal.G - self.G) * alpha,
		self.B + (goal.B - self.B) * alpha
	)
end
function Color3Class:ToRGBA(alpha: number?): number
	local r = math.clamp(math.floor(self.R * 255 + 0.5), 0, 255)
	local g = math.clamp(math.floor(self.G * 255 + 0.5), 0, 255)
	local b = math.clamp(math.floor(self.B * 255 + 0.5), 0, 255)
	local a = math.clamp(math.floor((alpha or 1) * 255 + 0.5), 0, 255)
	return r * 16777216 + g * 65536 + b * 256 + a
end

-- Enum
local Enum = {
	KeyCode = {
		W = 0x57, A = 0x41, S = 0x53, D = 0x44,
		E = 0x45, F = 0x46, G = 0x47, H = 0x48,
		I = 0x49, J = 0x4A, K = 0x4B, L = 0x4C,
		M = 0x4D, N = 0x4E, O = 0x4F, P = 0x50,
		Q = 0x51, R = 0x52, T = 0x54, U = 0x55,
		V = 0x56, X = 0x58, Y = 0x59, Z = 0x5A,
		Space = 0x20,
		Return = 0x0D,
		Escape = 0x1B,
		Tab = 0x09,
		LeftShift = 0xA0,
		RightShift = 0xA1,
		Shift = 0x10,
		LeftControl = 0xA2,
		RightControl = 0xA3,
		Control = 0x11,
		LeftAlt = 0xA4,
		RightAlt = 0xA5,
		F1 = 0x70, F2 = 0x71, F3 = 0x72, F4 = 0x73,
		F5 = 0x74, F6 = 0x75, F7 = 0x76, F8 = 0x77,
		F9 = 0x78, F10 = 0x79, F11 = 0x7A, F12 = 0x7B,
		Zero = 0x30, One = 0x31, Two = 0x32, Three = 0x33, Four = 0x34,
		Five = 0x35, Six = 0x36, Seven = 0x37, Eight = 0x38, Nine = 0x39,
	},
	EasingStyle = {
		Linear = "Linear",
		Quad = "Quad",
		Cubic = "Cubic",
		Sine = "Sine",
		Expo = "Expo",
		Back = "Back",
		Elastic = "Elastic",
	},
	EasingDirection = {
		In = "In",
		Out = "Out",
		InOut = "InOut",
	},
	NotificationStyle = {
		Info = "info",
		Success = "success",
		Warning = "warning",
		Error = "error",
	},
}

-- TweenInfo
local TweenInfoClass = {}
function TweenInfoClass.new(
	time: number?,
	easingStyle: string?,
	easingDirection: string?,
	repeatCount: number?,
	reverses: boolean?,
	delayTime: number?
): any
	return {
		Time = time or 1.0,
		EasingStyle = easingStyle or Enum.EasingStyle.Quad,
		EasingDirection = easingDirection or Enum.EasingDirection.Out,
		RepeatCount = repeatCount or 0,
		Reverses = reverses or false,
		DelayTime = delayTime or 0,
	}
end

-- ============================================================================
-- 2. OrionSignal & OrionConnection
-- ============================================================================

local SignalClass = {}
SignalClass.__index = SignalClass

local function createSignal(): any
	return setmetatable({
		_connections = {},
	}, SignalClass)
end

function SignalClass:Connect(callback: (...any) -> ()): any
	local conn: any = {
		Connected = true,
		_fn = callback,
		_signal = self,
	}
	function conn:Disconnect()
		if not self.Connected then
			return
		end
		self.Connected = false
		local list = self._signal._connections
		for i = #list, 1, -1 do
			if list[i] == self then
				table.remove(list, i)
				break
			end
		end
	end
	table.insert(self._connections, conn)
	return conn
end

function SignalClass:Once(callback: (...any) -> ()): any
	local conn: any = nil
	conn = self:Connect(function(...: any)
		if conn then
			conn:Disconnect()
		end
		callback(...)
	end)
	return conn
end

function SignalClass:Fire(...: any)
	local snapshot = {}
	for i = 1, #self._connections do
		snapshot[i] = self._connections[i]
	end
	for i = 1, #snapshot do
		local c = snapshot[i]
		if c.Connected then
			local ok, err = pcall(c._fn, ...)
			if not ok then
				orion.runtime.log("ERROR", "[@orion/v1 Signal] Callback error: " .. tostring(err))
			end
		end
	end
end

function SignalClass:DisconnectAll()
	for i = #self._connections, 1, -1 do
		self._connections[i].Connected = false
		self._connections[i] = nil
	end
end

-- ============================================================================
-- 3. Live-RAM Global Property Proxy Helper (Auto-Backup + PropertyChanged)
-- ============================================================================

type GlobalPropBinding = {
	domain: string,
	field: string,
	min: number?,
	max: number?,
	isBool: boolean?,
}

local function createGlobalBackedObject(
	className: string,
	bindings: { [string]: GlobalPropBinding },
	methods: { [string]: any }?,
	extraGetters: { [string]: (self: any) -> any }?,
	extraSetters: { [string]: (self: any, value: any) -> () }?
): any
	local raw: any = {
		ClassName = className,
		_bindings = bindings,
		_propSignals = {},
		_touched = {},
		_methods = methods or {},
		_extraGetters = extraGetters or {},
		_extraSetters = extraSetters or {},
	}

	raw._methods.GetPropertyChangedSignal = function(_self: any, propName: string): any
		local sig = raw._propSignals[propName]
		if not sig then
			sig = createSignal()
			raw._propSignals[propName] = sig
		end
		return sig
	end

	raw._methods.ResetProperty = function(_self: any, propName: string): boolean
		local b = bindings[propName]
		if not b then
			return false
		end
		local ok = orion.globals.restore(b.domain, b.field)
		raw._touched[propName] = nil
		local sig = raw._propSignals[propName]
		if sig then
			sig:Fire(orion.globals.get(b.domain, b.field))
		end
		return ok
	end

	raw._methods.ResetAll = function(_self: any): number
		local count = 0
		for propName, _ in pairs(raw._touched) do
			local b = bindings[propName]
			if b then
				if orion.globals.restore(b.domain, b.field) then
					count += 1
				end
				local sig = raw._propSignals[propName]
				if sig then
					sig:Fire(orion.globals.get(b.domain, b.field))
				end
			end
		end
		table.clear(raw._touched)
		return count
	end

	raw._methods.ListProperties = function(_self: any): { string }
		local keys = {}
		for k, _ in pairs(bindings) do
			table.insert(keys, k)
		end
		table.sort(keys)
		return keys
	end

	return setmetatable(raw, {
		__index = function(self: any, key: string): any
			local m = raw._methods[key]
			if m ~= nil then return m end
			local eg = raw._extraGetters[key]
			if eg ~= nil then return eg(self) end
			local b = bindings[key]
			if b ~= nil then
				local val = orion.globals.get(b.domain, b.field)
				if b.isBool then
					return val == true or val == 1
				end
				return val
			end
			return rawget(self, key)
		end,
		__newindex = function(self: any, key: string, value: any)
			local es = raw._extraSetters[key]
			if es ~= nil then
				es(self, value)
				local sig = raw._propSignals[key]
				if sig then sig:Fire(value) end
				return
			end
			local b = bindings[key]
			if b ~= nil then
				local v: any = value
				if b.isBool then
					v = (value == true or value == 1) and 1 or 0
				elseif type(value) == "number" then
					if b.min ~= nil and value < b.min then v = b.min end
					if b.max ~= nil and value > b.max then v = b.max end
				end
				orion.globals.set(b.domain, b.field, v)
				raw._touched[key] = true
				local sig = raw._propSignals[key]
				if sig then sig:Fire(value) end
				return
			end
			rawset(self, key, value)
		end,
	})
end

-- ============================================================================
-- 4. Master Frame Loop, RunService & `task` Scheduler
-- ============================================================================

local HeartbeatSignal = createSignal()
local RenderSteppedSignal = createSignal()
local SteppedSignal = createSignal()

local renderStepBindings: { { name: string, priority: number, fn: (dt: number) -> () } } = {}
local scheduledTasks: { { id: number, runAt: number, fn: () -> (), cancelled: boolean } } = {}
local nextTaskId = 1
local elapsedTime = 0
local frameLoopStarted = false

local activeTweens: { any } = {}
local debrisItems: { { item: any, expireAt: number } } = {}

local InputBeganSignal = createSignal()
local InputEndedSignal = createSignal()
local watchedKeys: { [number]: boolean } = {}
local StormChangedSignal = createSignal()
local BiomeChangedSignal = createSignal()
local LocationChangedSignal = createSignal()
local lastStormState: boolean? = nil
local lastBiomeName: string? = nil
local lastLocationName: string? = nil
local envPollAccum = 0

local function evaluateEasing(style: string, dir: string, t: number): number
	t = math.clamp(t, 0, 1)
	local function easeIn(x: number): number
		if style == "Linear" then return x
		elseif style == "Quad" then return x * x
		elseif style == "Cubic" then return x * x * x
		elseif style == "Sine" then return 1 - math.cos((x * math.pi) / 2)
		elseif style == "Expo" then return if x == 0 then 0 else math.pow(2, 10 * x - 10)
		elseif style == "Back" then
			local c1 = 1.70158
			return (c1 + 1) * x * x * x - c1 * x * x
		elseif style == "Elastic" then
			if x == 0 or x == 1 then return x end
			return -math.pow(2, 10 * x - 10) * math.sin((x * 10 - 10.75) * ((2 * math.pi) / 3))
		end
		return x
	end

	if style == "Linear" then return t end
	if dir == "In" then
		return easeIn(t)
	elseif dir == "Out" then
		return 1 - easeIn(1 - t)
	else
		if t < 0.5 then return easeIn(t * 2) / 2
		else return 1 - easeIn((1 - t) * 2) / 2 end
	end
end

local function stepInternalFrame(dt: number, tick: number)
	if dt < 0 then dt = 0 end
	if dt > 0.25 then dt = 0.25 end
	elapsedTime += dt

	if #scheduledTasks > 0 then
		local due = {}
		for i = #scheduledTasks, 1, -1 do
			local t = scheduledTasks[i]
			if t.cancelled then
				table.remove(scheduledTasks, i)
			elseif elapsedTime >= t.runAt then
				table.insert(due, t)
				table.remove(scheduledTasks, i)
			end
		end
		for i = #due, 1, -1 do
			local ok, err = pcall(due[i].fn)
			if not ok then
				orion.runtime.log("ERROR", "[@orion/v1 task] Error: " .. tostring(err))
			end
		end
	end

	for i = #activeTweens, 1, -1 do
		local tw = activeTweens[i]
		if not tw._playing then
			table.remove(activeTweens, i)
		else
			tw._elapsed += dt
			if tw._elapsed >= tw.TweenInfo.DelayTime then
				local activeT = tw._elapsed - tw.TweenInfo.DelayTime
				local dur = math.max(tw.TweenInfo.Time, 1e-4)
				local rawAlpha = math.clamp(activeT / dur, 0, 1)
				local alpha = evaluateEasing(tw.TweenInfo.EasingStyle, tw.TweenInfo.EasingDirection, rawAlpha)
				for prop, goal in pairs(tw._goals) do
					local startVal = tw._starts[prop]
					if type(startVal) == "number" and type(goal) == "number" then
						tw.Target[prop] = startVal + (goal - startVal) * alpha
					end
				end
				if rawAlpha >= 1 then
					tw._playing = false
					table.remove(activeTweens, i)
					tw.Completed:Fire("Completed")
				end
			end
		end
	end

	if #debrisItems > 0 then
		for i = #debrisItems, 1, -1 do
			local rec = debrisItems[i]
			if elapsedTime >= rec.expireAt then
				table.remove(debrisItems, i)
				local item = rec.item
				if type(item) == "table" then
					if type(item.Destroy) == "function" then pcall(item.Destroy, item)
					elseif type(item.Disconnect) == "function" then pcall(item.Disconnect, item)
					elseif type(item.Stop) == "function" then pcall(item.Stop, item)
					end
				end
			end
		end
	end

	if #InputBeganSignal._connections > 0 or #InputEndedSignal._connections > 0 then
		for keyName, vk in pairs(Enum.KeyCode) do
			local down = orion.input.isKeyDown(vk)
			local prev = watchedKeys[vk] or false
			if down and not prev then
				watchedKeys[vk] = true
				InputBeganSignal:Fire({ KeyCode = vk, KeyName = keyName, InputType = "Keyboard" })
			elseif not down and prev then
				watchedKeys[vk] = false
				InputEndedSignal:Fire({ KeyCode = vk, KeyName = keyName, InputType = "Keyboard" })
			end
		end
	end

	envPollAccum += dt
	if envPollAccum >= 0.25 and (
		#StormChangedSignal._connections > 0 or
		#BiomeChangedSignal._connections > 0 or
		#LocationChangedSignal._connections > 0
	) then
		envPollAccum = 0
		local tel = getTelemetrySnap()
		if tel and tel.valid then
			if lastStormState ~= nil and tel.isStorm ~= lastStormState then
				StormChangedSignal:Fire(tel.isStorm)
			end
			lastStormState = tel.isStorm
			if lastLocationName ~= nil and tel.locationName ~= lastLocationName then
				LocationChangedSignal:Fire(tel.locationName)
			end
			lastLocationName = tel.locationName
		end
		local b = getBiomeSnap()
		if b and b.valid then
			if lastBiomeName ~= nil and b.biomeName ~= lastBiomeName then
				BiomeChangedSignal:Fire(b.biomeName)
			end
			lastBiomeName = b.biomeName
		end
	end

	for i = 1, #renderStepBindings do
		local ok, err = pcall(renderStepBindings[i].fn, dt)
		if not ok then
			orion.runtime.log("ERROR", "[@orion/v1 BindToRenderStep] " .. tostring(err))
		end
	end
	RenderSteppedSignal:Fire(dt, tick)
	SteppedSignal:Fire(elapsedTime, dt)
	HeartbeatSignal:Fire(dt, tick)
end

local function ensureFrameLoop()
	if frameLoopStarted then return end
	frameLoopStarted = true
	orion.scheduler.onFrame(stepInternalFrame)
end

local taskLib = {}
function taskLib.spawn(fn: (...any) -> (), ...: any): any
	local args = { ... }
	local ok, err = pcall(function() fn(table.unpack(args)) end)
	if not ok then orion.runtime.log("ERROR", "[@orion/v1 task.spawn] " .. tostring(err)) end
	return nil
end
function taskLib.defer(fn: (...any) -> (), ...: any): any
	ensureFrameLoop()
	local args = { ... }
	local id = nextTaskId
	nextTaskId += 1
	local handle = { id = id, runAt = elapsedTime, fn = function() fn(table.unpack(args)) end, cancelled = false }
	table.insert(scheduledTasks, handle)
	return handle
end
function taskLib.delay(seconds: number, fn: (...any) -> (), ...: any): any
	ensureFrameLoop()
	local args = { ... }
	local id = nextTaskId
	nextTaskId += 1
	local handle = { id = id, runAt = elapsedTime + math.max(0, seconds or 0), fn = function() fn(table.unpack(args)) end, cancelled = false }
	table.insert(scheduledTasks, handle)
	return handle
end
function taskLib.cancel(handle: any)
	if type(handle) == "table" then handle.cancelled = true end
end

local function wrapAutoLoopSignal(sig: any): any
	local origConnect = sig.Connect
	sig.Connect = function(self: any, cb: (...any) -> ()): any
		ensureFrameLoop()
		return origConnect(self, cb)
	end
	return sig
end

wrapAutoLoopSignal(HeartbeatSignal)
wrapAutoLoopSignal(RenderSteppedSignal)
wrapAutoLoopSignal(SteppedSignal)
wrapAutoLoopSignal(InputBeganSignal)
wrapAutoLoopSignal(InputEndedSignal)
wrapAutoLoopSignal(StormChangedSignal)
wrapAutoLoopSignal(BiomeChangedSignal)
wrapAutoLoopSignal(LocationChangedSignal)

-- ============================================================================
-- 5. NMS-Native Services
-- ============================================================================

-- 5.1 RunService
local RunService: any = {
	ClassName = "RunService",
	Heartbeat = HeartbeatSignal,
	RenderStepped = RenderSteppedSignal,
	Stepped = SteppedSignal,
}
function RunService:BindToRenderStep(name: string, priority: number, fn: (dt: number) -> ())
	ensureFrameLoop()
	self:UnbindFromRenderStep(name)
	table.insert(renderStepBindings, { name = name, priority = priority or 0, fn = fn })
	table.sort(renderStepBindings, function(a, b) return a.priority < b.priority end)
end
function RunService:UnbindFromRenderStep(name: string)
	for i = #renderStepBindings, 1, -1 do
		if renderStepBindings[i].name == name then table.remove(renderStepBindings, i) end
	end
end
function RunService:IsInWorld(): boolean
	if orion.game and orion.game.getDiagnostics then
		local d = orion.game.getDiagnostics()
		return d ~= nil and d.inWorld == true
	end
	return false
end
function RunService:GetElapsedTime(): number
	return elapsedTime
end

-- 5.2 Exosuit & Player Service (Offline/Single-Player First!)
local Exosuit = createGlobalBackedObject("Exosuit", {
	WalkSpeed = { domain = "player", field = "GroundWalkSpeed", min = 0.1, max = 5000 },
	RunSpeed = { domain = "player", field = "GroundRunSpeed", min = 0.1, max = 5000 },
	LowGWalkSpeed = { domain = "player", field = "GroundWalkSpeedLowG", min = 0.1, max = 5000 },
	LowGRunSpeed = { domain = "player", field = "GroundRunSpeedLowG", min = 0.1, max = 5000 },
	SlowWalkSpeed = { domain = "player", field = "GroundWalkSpeedSlow", min = 0.1, max = 5000 },
	SwimSpeed = { domain = "player", field = "SurfaceSwimMaxSpeed", min = 0.1, max = 5000 },
	UnderwaterSwimSpeed = { domain = "player", field = "UnderwaterSwimMaxSpeed", min = 0.1, max = 5000 },
	JetpackMaxSpeed = { domain = "player", field = "JetpackMaxSpeed", min = 0.1, max = 5000 },
	JetpackMaxUpSpeed = { domain = "player", field = "JetpackMaxUpSpeed", min = 0.1, max = 5000 },
	JetpackForce = { domain = "player", field = "JetpackForce", min = 0.1, max = 5000 },
	JetpackUpForce = { domain = "player", field = "JetpackUpForce", min = 0.1, max = 5000 },
	JetpackFillRate = { domain = "player", field = "JetpackFillRate", min = 0.01, max = 5000 },
	JetpackMidairFillRate = { domain = "player", field = "JetpackFillRateMidair", min = 0, max = 5000 },
	SpaceJetpackMaxSpeed = { domain = "player", field = "SpaceJetpackMaxSpeed", min = 0.1, max = 5000 },
	RocketBootsEnabled = { domain = "player", field = "RocketBootsEnabled", isBool = true },
	RocketBootsMaxSpeed = { domain = "player", field = "RocketBootsMaxSpeed", min = 0.1, max = 5000 },
	RocketBootsBoostForce = { domain = "player", field = "RocketBootsBoostForce", min = 0.1, max = 5000 },
	StaminaRate = { domain = "player", field = "StaminaRate", min = 0, max = 100 },
	StaminaRecoveryRate = { domain = "player", field = "StaminaRecoveryRate", min = 0.01, max = 500 },
	MeleeDamageScale = { domain = "player", field = "MeleeDamageScale", min = 0, max = 1000 },
	MeleeBoostAirForce = { domain = "player", field = "MeleeBoostAirForce", min = 0, max = 500 },
	MeleeSpeedBoost = { domain = "player", field = "MeleeSpeedBoost", min = 0, max = 500 },
	MeleeCooldown = { domain = "player", field = "MeleeCooldown", min = 0, max = 60 },
	InteractRange = { domain = "player", field = "InteractionButtonRange", min = 0.5, max = 500 },
	ShieldRechargeRate = { domain = "player", field = "ShieldRechargeRate", min = 0, max = 1000 },
	HealthRechargeRate = { domain = "player", field = "HealthPipRechargeRate", min = 0, max = 1000 },
	MaxHealthPips = { domain = "player", field = "MaxHealthPips", min = 1, max = 100 },
}, {
	SetSpeedProfile = function(self: any, runSpeed: number, walkSpeed: number?, jetpackSpeed: number?, jetpackFill: number?): boolean
		self.RunSpeed = runSpeed
		self.WalkSpeed = walkSpeed or (runSpeed * 0.55)
		if jetpackSpeed ~= nil then self.JetpackMaxSpeed = jetpackSpeed end
		if jetpackFill ~= nil then self.JetpackFillRate = jetpackFill end
		return true
	end,
	EnableInfiniteSprint = function(self: any, enabled: boolean)
		if enabled then
			self.StaminaRate = 0.0
			self.StaminaRecoveryRate = 10.0
		else
			self:ResetProperty("StaminaRate")
			self:ResetProperty("StaminaRecoveryRate")
		end
	end,
	EnableInfiniteJetpack = function(self: any, enabled: boolean)
		if enabled then
			self.JetpackFillRate = 50.0
			self.JetpackMidairFillRate = 25.0
		else
			self:ResetProperty("JetpackFillRate")
			self:ResetProperty("JetpackMidairFillRate")
		end
	end,
}, {
	Health = function(_self: any): number
		local s = getPlayerSnap()
		return if s and s.valid then (s.health or 0) else 0
	end,
	Shield = function(_self: any): number
		local s = getPlayerSnap()
		return if s and s.valid then (s.shield or 0) else 0
	end,
	MovementState = function(_self: any): string
		local s = getPlayerSnap()
		return if s and s.movementState then s.movementState else "Unknown"
	end,
})

-- 5.3 Starship Service (GcSpaceshipGlobals + orion.ship)
local Starship = createGlobalBackedObject("Starship", {
	HoverMaxSpeed = { domain = "spaceship", field = "HoverMaxSpeed", min = 0.1, max = 5000 },
	HoverMinSpeed = { domain = "spaceship", field = "HoverMinSpeed", min = 0, max = 5000 },
	HoverTakeoffHeight = { domain = "spaceship", field = "HoverTakeoffHeight", min = 1, max = 500 },
	LandingMaxSpeed = { domain = "spaceship", field = "LandingMaxSpeed", min = 1, max = 5000 },
	PulseSpeed = { domain = "spaceship", field = "MiniWarpSpeed", min = 100, max = 1000000 },
	PulseChargeTime = { domain = "spaceship", field = "MiniWarpChargeTime", min = 0, max = 30 },
	PulseFuelTime = { domain = "spaceship", field = "MiniWarpFuelTime", min = 0.1, max = 1000 },
	CombatBoostMultiplier = { domain = "spaceship", field = "CombatBoostMultiplier", min = 0.1, max = 50 },
	BoostChargeRate = { domain = "spaceship", field = "BoostChargeRate", min = 0.1, max = 500 },
	ShieldRechargeRate = { domain = "spaceship", field = "ShieldRechargeRate", min = 0, max = 500 },
	TakeOffCost = { domain = "spaceship", field = "TakeOffCost", min = 0, max = 100 },
	LandingCost = { domain = "spaceship", field = "LandingCost", min = 0, max = 100 },
	TurnSpeed = { domain = "spaceship", field = "PadTurnSpeed", min = 0.1, max = 20 },
	DriftIntensity = { domain = "spaceship", field = "DriftEffectIntensity", min = 0, max = 20 },
	AutoEjectOnLanding = { domain = "spaceship", field = "AutoEjectOnLanding", isBool = true },
	WarpInRange = { domain = "spaceship", field = "WarpInRange", min = 100, max = 500000 },
}, {
	SetFuel = function(_self: any, systemName: string, amount: number): boolean
		return if orion.ship and orion.ship.setFuel then orion.ship.setFuel(systemName, amount) else false
	end,
	Summon = function(_self: any): boolean
		return if orion.ship and orion.ship.summon then orion.ship.summon() else false
	end,
	GetInfo = function(_self: any): any
		return if orion.ship and orion.ship.get then orion.ship.get() else {}
	end,
}, {
	Health = function(_self: any): number
		local s = getPlayerSnap()
		return if s and s.valid then (s.shipHealth or 0) else 0
	end,
	Shield = function(_self: any): number
		local s = getPlayerSnap()
		return if s and s.valid then (s.shipShield or 0) else 0
	end,
	State = function(_self: any): any
		return if orion.ship and orion.ship.get then orion.ship.get() else {}
	end,
})

-- Player root object (single-player traveler)
local Player: any = setmetatable({
	ClassName = "Player",
	Exosuit = Exosuit,
	Ship = Starship,
	Starship = Starship,
	GetPosition = function(_self: any): any
		if orion.transform and orion.transform.getPlayer then
			local tf = orion.transform.getPlayer()
			if tf and tf.valid then return newVector3(tf.x or 0, tf.y or 0, tf.z or 0) end
		end
		return Vector3Class.zero
	end,
	GetVelocity = function(_self: any): any
		if orion.transform and orion.transform.getPlayer then
			local tf = orion.transform.getPlayer()
			if tf and tf.valid then return newVector3(tf.vx or 0, tf.vy or 0, tf.vz or 0) end
		end
		return Vector3Class.zero
	end,
	Teleport = function(_self: any, pos: any): boolean
		return if orion.transform and orion.transform.teleport then orion.transform.teleport(pos.X, pos.Y, pos.Z) else false
	end,
	ApplyImpulse = function(_self: any, impulse: any): boolean
		return if orion.transform and orion.transform.applyImpulse then orion.transform.applyImpulse(impulse.X, impulse.Y, impulse.Z) else false
	end,
	GetMultiTool = function(_self: any): any
		return if orion.multitool and orion.multitool.get then orion.multitool.get() else {}
	end,
	SetMultiToolAmmo = function(_self: any, ammo: number): boolean
		return if orion.multitool and orion.multitool.setAmmo then orion.multitool.setAmmo(ammo) else false
	end,
	AwardUnits = function(_self: any, amount: number): boolean
		return if orion.player and orion.player.awardUnits then orion.player.awardUnits(amount) else false
	end,
	AwardNanites = function(_self: any, amount: number): boolean
		return if orion.player and orion.player.awardNanites then orion.player.awardNanites(amount) else false
	end,
	GetSnapshot = function(_self: any): any
		return getPlayerSnap() or {}
	end,
	GetCombat = function(_self: any): any
		return if orion.player and orion.player.getCombat then orion.player.getCombat() else {}
	end,
}, {
	__index = function(self: any, key: string): any
		local snap = getPlayerSnap()
		if key == "Units" then return if snap then (snap.units or 0) else 0
		elseif key == "Nanites" then return if snap then (snap.nanites or 0) else 0
		elseif key == "Quicksilver" then return if snap then (snap.quicksilver or 0) else 0
		elseif key == "Location" then return if snap then (snap.location or "Unknown") else "Unknown"
		elseif key == "IsOnPlanet" then return snap ~= nil and snap.isOnPlanet == true
		elseif key == "IsInSpace" then return snap ~= nil and snap.isInSpace == true
		elseif key == "IsInSpaceStation" then return snap ~= nil and snap.isInSpaceStation == true
		elseif key == "IsInAnomaly" then return snap ~= nil and snap.isInAnomaly == true
		elseif key == "IsOnFreighter" then return snap ~= nil and snap.isOnFreighter == true
		elseif key == "InExocraft" then return snap ~= nil and snap.inExocraft == true
		elseif key == "InShipAtmosphere" then return snap ~= nil and snap.inShipAtmosphere == true
		end
		return rawget(self, key)
	end,
})

-- 5.4 World Service (Camera, Gravity, GravityGun, Scanner, Raycast, Entities, Actors)
local Camera = createGlobalBackedObject("Camera", {
	FieldOfView = { domain = "camera", field = "FirstPersonFoV", min = 30, max = 140 },
	ThirdPersonFoV = { domain = "camera", field = "ThirdPersonFoV", min = 30, max = 140 },
	ShipFoVMin = { domain = "camera", field = "ShipFoVMin", min = 30, max = 140 },
	ShipFoVMax = { domain = "camera", field = "ShipFoVMax", min = 30, max = 150 },
	PhotoModeMaxDistance = { domain = "camera", field = "PhotoModeMaxDistance", min = 5, max = 10000 },
	PhotoModeMoveSpeed = { domain = "camera", field = "PhotoModeMoveSpeed", min = 0.5, max = 500 },
	ShipShakeDamper = { domain = "camera", field = "ShipShakeDamper", min = 0, max = 10 },
	IndoorShakeDamper = { domain = "camera", field = "IndoorCamShakeDamper", min = 0, max = 10 },
	RunningFoVAdjust = { domain = "camera", field = "RunningFoVAdjust", min = -20, max = 40 },
	CharCamMaxDistance = { domain = "camera", field = "CharCamMaxDistance", min = 1, max = 50 },
}, {
	WorldToScreen = function(_self: any, pos: any): (any, boolean)
		if orion.camera and orion.camera.worldToScreen then
			local p = orion.camera.worldToScreen(pos.X, pos.Y, pos.Z)
			if p then return newVector3(p.x or 0, p.y or 0, p.depth or 0), p.visible == true end
		end
		return Vector3Class.zero, false
	end,
	Reset = function(self: any) self:ResetAll() end,
}, {
	Position = function(_self: any): any
		if orion.camera and orion.camera.get then
			local c = orion.camera.get()
			if c and c.valid then return newVector3(c.x or 0, c.y or 0, c.z or 0) end
		end
		return Vector3Class.zero
	end,
	Forward = function(_self: any): any
		if orion.camera and orion.camera.get then
			local c = orion.camera.get()
			if c and c.valid then return newVector3(c.fx or 0, c.fy or 0, c.fz or -1) end
		end
		return newVector3(0, 0, -1)
	end,
})

local GravityGun = createGlobalBackedObject("GravityGun", {
	PushPower = { domain = "gravitygun", field = "PushPower", min = 0, max = 5000 },
	PushPowerSentinel = { domain = "gravitygun", field = "PushPowerSentinel", min = 0, max = 5000 },
	GrabMaxLinearSpeed = { domain = "gravitygun", field = "GrabMaxLinearSpeed", min = 0.1, max = 5000 },
	GrabMaxAngularSpeed = { domain = "gravitygun", field = "GrabMaxAngularSpeed", min = 0.1, max = 5000 },
	InitialGrabSpeed = { domain = "gravitygun", field = "InitialGrabSpeed", min = 0.1, max = 5000 },
})

local Scanner = createGlobalBackedObject("Scanner", {
	BinocScanTime = { domain = "gameplay", field = "BinocScanTime", min = 0.01, max = 30 },
	CreatureScanTime = { domain = "gameplay", field = "BinocCreatureScanTime", min = 0.01, max = 30 },
	TerrainResourceScanRange = { domain = "gameplay", field = "TerrainResourceScanRange", min = 10, max = 50000 },
	AsteroidScanRange = { domain = "gameplay", field = "AsteroidScanRange", min = 100, max = 500000 },
	SpacePoiScanRange = { domain = "gameplay", field = "SpacePoiScanRange", min = 100, max = 500000 },
	TorchStrength = { domain = "gameplay", field = "TorchStrength", min = 0, max = 50 },
	TorchFoV = { domain = "gameplay", field = "TorchFoV", min = 10, max = 170 },
	TorchDisabledInTheDay = { domain = "gameplay", field = "TorchDisabledInTheDay", isBool = true },
})

local World = createGlobalBackedObject("World", {
	DeadPlanetGravity = { domain = "gameplay", field = "DeadPlanetGravityFactor", min = 0.01, max = 10 },
	GasGiantGravity = { domain = "gameplay", field = "GasGiantGravityFactor", min = 0.01, max = 10 },
	AggressiveSentinelProbability = { domain = "gameplay", field = "AggressiveSentinelProbability", min = 0, max = 1 },
	ShipMiningMultiplier = { domain = "gameplay", field = "ShipMiningMul", min = 0.1, max = 100 },
}, {
	SetGravity = function(_self: any, gravity: number): boolean
		return if orion.environment and orion.environment.setGravity then orion.environment.setGravity(gravity) else false
	end,
	Raycast = function(_self: any, origin: any, direction: any, maxDist: number?): any?
		if not (orion.physics and orion.physics.raycast) then return nil end
		local hit = orion.physics.raycast(origin.X, origin.Y, origin.Z, direction.X, direction.Y, direction.Z, maxDist or 500)
		if hit and hit.hit then
			return {
				Position = newVector3(hit.x or 0, hit.y or 0, hit.z or 0),
				Normal = newVector3(hit.nx or 0, hit.ny or 1, hit.nz or 0),
				Distance = hit.distance or 0,
				EntityId = hit.entityId or 0,
				Surface = hit.surface or "",
			}
		end
		return nil
	end,
	IsLoaded = function(_self: any): boolean
		if orion.world and orion.world.get then
			local w = orion.world.get()
			if type(w) == "table" and w.isLoaded ~= nil then return w.isLoaded == true end
		end
		local p = getPlayerSnap()
		return p ~= nil and p.valid == true and (p.isOnPlanet == true or p.isInSpace == true)
	end,
	GetInfo = function(_self: any): any
		return if orion.world and orion.world.get then orion.world.get() else {}
	end,
	GetFrontendState = function(_self: any): number
		if orion.game and orion.game.getFrontendState then
			return tonumber(orion.game.getFrontendState()) or 0
		end
		return 0
	end,
	SpawnScene = function(_self: any, mbinPath: string, pos: any, rot: any?): number
		if orion.entities and orion.entities.spawnScene then
			local r = if type(rot) == "table" then rot else Vector3Class.zero
			return orion.entities.spawnScene(mbinPath, pos.X, pos.Y, pos.Z, r.Y or 0, r.X or 0, r.Z or 0)
		end
		return 0
	end,
	DespawnScene = function(_self: any, sceneId: number): boolean
		return if orion.entities and orion.entities.despawnScene then orion.entities.despawnScene(sceneId) else false
	end,
	SpawnActor = function(_self: any, spec: any): number
		return if orion.actors and orion.actors.spawn then orion.actors.spawn(spec) else 0
	end,
	GetActors = function(_self: any): { any }
		return if orion.actors and orion.actors.list then orion.actors.list() else {}
	end,
	GetNearbyEntities = function(_self: any, filter: string?, radius: number?): { any }
		return if orion.entities and orion.entities.list then orion.entities.list(filter or "", radius or 100) else {}
	end,
	DamageEntity = function(_self: any, entityId: number, amount: number): boolean
		return if orion.entities and orion.entities.damage then orion.entities.damage(entityId, amount) else false
	end,
}, {
	Camera = function(_self: any): any return Camera end,
	CurrentCamera = function(_self: any): any return Camera end,
	GravityGun = function(_self: any): any return GravityGun end,
	Scanner = function(_self: any): any return Scanner end,
})

-- 5.5 Environment Service (Time, Weather, Storms, Fog, HDR)
local Environment = createGlobalBackedObject("Environment", {
	WindEnabled = { domain = "environment", field = "EnableWind", isBool = true },
	FogHeightMin = { domain = "environment", field = "HeightFogHeightMin", min = -1000, max = 5000 },
	Exposure = { domain = "graphics", field = "HDRExposure", min = 0.05, max = 10 },
	Gamma = { domain = "graphics", field = "HDRGamma", min = 0.1, max = 5 },
	Saturation = { domain = "graphics", field = "Saturation", min = 0, max = 4 },
	Contrast = { domain = "graphics", field = "Contrast", min = 0, max = 4 },
	MotionBlurShutterAngle = { domain = "graphics", field = "MotionBlurShutterAngle", min = 0, max = 360 },
	SunRayExposure = { domain = "graphics", field = "SunRayExposure", min = 0, max = 10 },
}, {
	SetStorm = function(_self: any, active: boolean, intensity: number?): boolean
		return if orion.environment and orion.environment.setStorm then orion.environment.setStorm(active, intensity or 1.0) else false
	end,
	ClearStorm = function(_self: any): boolean
		return if orion.environment and orion.environment.setStorm then orion.environment.setStorm(false, 0.0) else false
	end,
	SetFog = function(_self: any, density: number): boolean
		return if orion.environment and orion.environment.setFog then orion.environment.setFog(density) else false
	end,
	GetTelemetry = function(_self: any): any
		return getTelemetrySnap() or {}
	end,
	GetBiome = function(_self: any): any
		return getBiomeSnap() or {}
	end,
	FreezeTime = function(_self: any, frozen: boolean): boolean
		return if orion.environment and orion.environment.freezeTime then orion.environment.freezeTime(frozen) else false
	end,
}, {
	ClockTime = function(_self: any): number
		return if orion.environment and orion.environment.getTimeOfDay then orion.environment.getTimeOfDay() else 12.0
	end,
	StormChanged = function(_self: any): any return StormChangedSignal end,
	BiomeChanged = function(_self: any): any return BiomeChangedSignal end,
	LocationChanged = function(_self: any): any return LocationChangedSignal end,
	IsStorm = function(_self: any): boolean
		local t = getTelemetrySnap()
		return t ~= nil and t.isStorm == true
	end,
	Temperature = function(_self: any): number
		local t = getTelemetrySnap()
		return if t and t.valid then (t.temperature or 0) else 0
	end,
	Toxicity = function(_self: any): number
		local t = getTelemetrySnap()
		return if t and t.valid then (t.toxicity or 0) else 0
	end,
	Radiation = function(_self: any): number
		local t = getTelemetrySnap()
		return if t and t.valid then (t.radiation or 0) else 0
	end,
	BiomeName = function(_self: any): string
		local b = getBiomeSnap()
		return if b and b.valid then (b.biomeName or "Unknown") else "Unknown"
	end,
}, {
	ClockTime = function(_self: any, hours: number)
		if orion.environment and orion.environment.setTimeOfDay then
			orion.environment.setTimeOfDay(hours % 24)
		end
	end,
})

-- 5.6 Exocraft Service (Exocraft & Minotaur Mech)
local Exocraft = createGlobalBackedObject("Exocraft", {
	BoostSpeedMultiplier = { domain = "vehicle", field = "VehicleBoostSpeedMultiplierPercent", min = 0.1, max = 50 },
	BoostFuelRate = { domain = "vehicle", field = "VehicleBoostFuelRate", min = 0, max = 50 },
	JumpCooldown = { domain = "vehicle", field = "VehicleJumpCooldown", min = 0, max = 30 },
	MechJetpackMaxSpeed = { domain = "vehicle", field = "MechJetpackMaxSpeed", min = 1, max = 500 },
	MechTurnSpeed = { domain = "vehicle", field = "MechPlayerGroundTurnSpeed", min = 0.1, max = 50 },
	MiningLaserDamage = { domain = "vehicle", field = "MiningLaserDamage", min = 1, max = 10000 },
	MiningLaserRadius = { domain = "vehicle", field = "MiningLaserRadius", min = 0.1, max = 50 },
})

-- 5.7 BuildingService
local BuildingService = createGlobalBackedObject("BuildingService", {
	MaxPlanetBaseRadius = { domain = "building", field = "MaxRadiusForPlanetBases", min = 50, max = 50000 },
	MaxSpaceBaseRadius = { domain = "building", field = "MaxRadiusForSpaceBases", min = 50, max = 50000 },
	MinBaseRadius = { domain = "building", field = "MinRadiusForBases", min = 10, max = 10000 },
	MaxComplexityDensity = { domain = "building", field = "MaximumComplexityDensity", min = 0.1, max = 1000 },
	PowerlineSnapDistance = { domain = "building", field = "PowerlineSnapDistance", min = 1, max = 5000 },
}, {
	GetBases = function(_self: any): { any }
		return if orion.base and orion.base.list then orion.base.list() else {}
	end,
	PlacePart = function(_self: any, baseId: string, partId: string, pos: any, yaw: number?): number
		if orion.base and orion.base.placePart then
			return orion.base.placePart(baseId, partId, pos.X, pos.Y, pos.Z, yaw or 0)
		end
		return 0
	end,
	RemovePart = function(_self: any, baseId: string, partUid: number): boolean
		return if orion.base and orion.base.removePart then orion.base.removePart(baseId, partUid) else false
	end,
	GetPowerStats = function(_self: any, baseId: string): any
		return if orion.base and orion.base.getPowerStats then orion.base.getPowerStats(baseId) else {}
	end,
})

-- 5.8 SoundService
local NativeMusicEventSignal = createSignal()
local nativeMusicHooked = false
do
	local origConnect = NativeMusicEventSignal.Connect
	NativeMusicEventSignal.Connect = function(self: any, cb: (...any) -> ()): any
		if not nativeMusicHooked and orion.events and orion.events.on then
			nativeMusicHooked = true
			orion.events.on("NativeMusicEvent", function(ev: any)
				if type(ev) == "table" then
					NativeMusicEventSignal:Fire(ev.payload or ev)
				else
					NativeMusicEventSignal:Fire(ev)
				end
			end)
		end
		return origConnect(self, cb)
	end
end

local function extractSoundId(soundOrId: any): number
	if type(soundOrId) == "number" then return soundOrId end
	if type(soundOrId) == "table" and type(soundOrId.SoundId) == "number" then return soundOrId.SoundId end
	return 0
end

local SoundService = createGlobalBackedObject("SoundService", {
	PulseMusicEnabled = { domain = "audio", field = "PulseMusicEnabled", isBool = true },
}, {
	PlayAsset = function(_self: any, relPath: string, volume: number?, loop: boolean?, opts: { stream: boolean?, bypassMuffle: boolean? }?): any
		local id = orion.audio.playAsset(relPath, volume or 1.0, loop or false, opts)
		local vol = volume or 1.0
		local soundObj: any = { ClassName = "Sound", SoundId = id, Path = relPath }
		function soundObj:Stop() orion.audio.stop(self.SoundId) end
		function soundObj:Destroy() orion.audio.stop(self.SoundId) end
		function soundObj:SetVolume(v: number): boolean
			vol = v
			return orion.audio.setVolume(self.SoundId, v)
		end
		function soundObj:GetDurationMs(): number
			return if orion.audio.getDurationMs then orion.audio.getDurationMs(self.SoundId) else 0
		end
		function soundObj:Fade(targetVol: number, fadeMs: number?): boolean
			vol = targetVol
			return if orion.audio.fade then orion.audio.fade(self.SoundId, targetVol, fadeMs or 1000) else orion.audio.setVolume(self.SoundId, targetVol)
		end
		return setmetatable(soundObj, {
			__index = function(self: any, key: string): any
				if key == "Volume" then return vol
				elseif key == "IsPlaying" then return orion.audio.isPlaying(self.SoundId)
				elseif key == "DurationMs" then return if orion.audio.getDurationMs then orion.audio.getDurationMs(self.SoundId) else 0
				elseif key == "PositionMs" then return orion.audio.getPositionMs(self.SoundId)
				end
				return rawget(self, key)
			end,
			__newindex = function(self: any, key: string, value: any)
				if key == "Volume" then
					vol = value
					orion.audio.setVolume(self.SoundId, value)
					return
				end
				rawset(self, key, value)
			end,
		})
	end,
	GetDurationMs = function(_self: any, soundOrId: any): number
		local sid = extractSoundId(soundOrId)
		return if sid > 0 and orion.audio.getDurationMs then orion.audio.getDurationMs(sid) else 0
	end,
	Fade = function(_self: any, soundOrId: any, targetVol: number, fadeMs: number?): boolean
		local sid = extractSoundId(soundOrId)
		return if sid > 0 and orion.audio.fade then orion.audio.fade(sid, targetVol, fadeMs or 1000) else false
	end,
	AnalyzeAsset = function(_self: any, relPath: string): any
		if orion.audio.analyzeAsset then
			return orion.audio.analyzeAsset(relPath)
		end
		return { valid = false, durationMs = 0, rms = 0, peak = 0, energy = 0 }
	end,
	GetWwiseRTPC = function(_self: any, name: string): number?
		if orion.audio.getWwiseRTPC then
			return orion.audio.getWwiseRTPC(name)
		end
		return nil
	end,
	GetWwiseState = function(_self: any, group: string): number?
		if orion.audio.getWwiseState then
			return orion.audio.getWwiseState(group)
		end
		return nil
	end,
	Play3D = function(_self: any, path: string, pos: any, volume: number?, loop: boolean?): any
		local id = orion.audio.play3D(path, pos.X, pos.Y, pos.Z, volume or 1.0, loop or false)
		return {
			ClassName = "Sound",
			SoundId = id,
			Stop = function(self: any) orion.audio.stop(self.SoundId) end,
			Destroy = function(self: any) orion.audio.stop(self.SoundId) end,
			SetVolume = function(self: any, v: number) return orion.audio.setVolume(self.SoundId, v) end,
		}
	end,
	PlayNativeSFX = function(_self: any, eventName: string, gameObjId: number?): number
		return orion.audio.playNativeSFX(eventName, gameObjId)
	end,
	GetMusicVolume = function(_self: any): number?
		if orion.audio and orion.audio.getMusicVolume then
			return orion.audio.getMusicVolume()
		end
		return nil
	end,
}, {
	NativeMusicEvent = function(_self: any): any return NativeMusicEventSignal end,
}, {
	MuteVanillaMusic = function(_self: any, muted: boolean) orion.audio.muteVanillaMusic(muted == true) end,
	Muffle = function(_self: any, amount: number) orion.audio.setMuffle(math.clamp(amount, 0, 1)) end,
})

-- 5.9 InputService
local InputService: any = {
	ClassName = "InputService",
	InputBegan = InputBeganSignal,
	InputEnded = InputEndedSignal,
}
function InputService:IsKeyDown(keyCode: number): boolean
	return orion.input.isKeyDown(keyCode)
end
function InputService:IsComboDown(keys: { number }): boolean
	return if orion.input.isComboDown then orion.input.isComboDown(keys) else false
end
function InputService:BindAction(name: string, keyCode: number, callback: () -> ()): any
	local handle = orion.input.bindHotkey(keyCode, callback)
	return {
		Name = name,
		KeyCode = keyCode,
		Disconnect = function()
			if handle and orion.input.unbindHotkey then orion.input.unbindHotkey(handle) end
		end,
	}
end
function InputService:GetGamepadState(index: number?): any
	return if orion.input.getGamepad then orion.input.getGamepad(index or 0) else {}
end
function InputService:BlockGameAction(actionName: string, blocked: boolean)
	if orion.input.setActionBlocked then orion.input.setActionBlocked(actionName, blocked) end
end

-- 5.10 TweenService
local TweenService: any = { ClassName = "TweenService" }
function TweenService:Create(target: any, tweenInfo: any, goalTable: { [string]: number }): any
	ensureFrameLoop()
	local tween: any = {
		ClassName = "Tween",
		Target = target,
		TweenInfo = tweenInfo or TweenInfoClass.new(1.0),
		Completed = createSignal(),
		_goals = goalTable,
		_starts = {},
		_elapsed = 0,
		_playing = false,
	}
	function tween:Play()
		self._starts = {}
		for prop, _ in pairs(self._goals) do
			local cur = self.Target[prop]
			self._starts[prop] = if type(cur) == "number" then cur else 0
		end
		self._elapsed = 0
		if not self._playing then
			self._playing = true
			table.insert(activeTweens, self)
		end
	end
	function tween:Pause() self._playing = false end
	function tween:Cancel()
		if self._playing then
			self._playing = false
			self.Completed:Fire("Cancelled")
		end
	end
	return tween
end

-- 5.11 HudService (Verified NMS UI: Vulkan Overlay + @orion/screen + Toasts + Waypoints + NGUI)
local CursorController: any = {
	SetCaptured = function(_self: any, captured: boolean)
		if orion.cursor and orion.cursor.setCaptured then orion.cursor.setCaptured(captured) end
	end,
	IsCaptured = function(_self: any): boolean
		return if orion.cursor and orion.cursor.isCaptured then orion.cursor.isCaptured() else false
	end,
	GetState = function(_self: any): any
		return if orion.cursor and orion.cursor.getState then orion.cursor.getState() else {}
	end,
	SetPosition = function(_self: any, x: number, y: number)
		if orion.cursor and orion.cursor.setPosition then orion.cursor.setPosition(x, y) end
	end,
	SetUseOSCursor = function(_self: any, useOS: boolean)
		if orion.cursor and orion.cursor.setUseOSCursor then orion.cursor.setUseOSCursor(useOS) end
	end,
}

local HudService = createGlobalBackedObject("HudService", {
	MouseSensitivity = { domain = "ui", field = "MouseSensitivity", min = 0.05, max = 10 },
	HudPopupScale = { domain = "ui", field = "AccessibleUIHUDPopupScale", min = 0.25, max = 3 },
}, {
	-- Recommended zero-MBIN interactive UI via @orion/screen (renders on Vulkan Overlay)
	CreateScreen = function(_self: any, name: string, options: any?): any
		local ok, OrionScreen = pcall(require, "@orion/screen")
		local ctor = if ok and OrionScreen then (OrionScreen.create or OrionScreen.new) else nil
		if ctor then
			return ctor(name, options)
		end
		orion.runtime.log("WARN", "[@orion/v1 HudService] @orion/screen unavailable")
		return nil
	end,
	-- Immediate-mode Vulkan 2D Overlay drawing (works natively with zero .MBIN)
	SetOverlayVisible = function(_self: any, visible: boolean)
		if orion.overlay and orion.overlay.setVisible then orion.overlay.setVisible(visible) end
	end,
	BeginFrame = function(_self: any)
		if orion.overlay and orion.overlay.beginFrame then orion.overlay.beginFrame() end
	end,
	DrawRect = function(_self: any, x: number, y: number, w: number, h: number, color: any)
		if orion.overlay and orion.overlay.drawRect then
			local rgba = if type(color) == "table" and color.ToRGBA then color:ToRGBA(1) elseif type(color) == "number" then color else 0x161921E6
			orion.overlay.drawRect(x, y, w, h, rgba)
		end
	end,
	DrawText = function(_self: any, x: number, y: number, text: string, color: any?, _scale: number?)
		if orion.overlay and orion.overlay.drawText then
			local rgba = if type(color) == "table" and color.ToRGBA then color:ToRGBA(1) elseif type(color) == "number" then color else 0xECEEF2FF
			orion.overlay.drawText(x, y, rgba, tostring(text))
		end
	end,
	EndFrame = function(_self: any)
		if orion.overlay and orion.overlay.endFrame then orion.overlay.endFrame() end
	end,
	-- Toasts & 3D Waypoints (rendered on Vulkan Overlay)
	Notify = function(_self: any, title: string, body: string, style: string?, duration: number?)
		if orion.notifications and orion.notifications.show then
			orion.notifications.show(title, body, duration or 4.0, style or "info")
		else
			orion.runtime.log("INFO", "[" .. title .. "] " .. body)
		end
	end,
	AddWaypoint = function(_self: any, id: string, label: string, pos: any, color: any?): boolean
		if orion.notifications and orion.notifications.addWaypoint then
			local rgba = if type(color) == "table" and color.ToRGBA then color:ToRGBA(1) elseif type(color) == "number" then color else 0x00E5FFFF
			return orion.notifications.addWaypoint(id, label, pos.X, pos.Y, pos.Z, rgba)
		end
		return false
	end,
	RemoveWaypoint = function(_self: any, id: string): boolean
		return if orion.notifications and orion.notifications.removeWaypoint then orion.notifications.removeWaypoint(id) else false
	end,
	-- Native NGUI .MBIN Layer API (for mods shipping custom compiled .MBIN layouts)
	RegisterNguiLayer = function(_self: any, name: string, mbinPath: string): boolean
		return if orion.ui and orion.ui.registerLayer then orion.ui.registerLayer(name, mbinPath) else false
	end,
	SetNguiVisible = function(_self: any, name: string, visible: boolean)
		if orion.ui and orion.ui.setVisible then orion.ui.setVisible(name, visible) end
	end,
	SetNguiText = function(_self: any, layerName: string, elemId: string, text: string)
		if orion.ui and orion.ui.setText then orion.ui.setText(layerName, elemId, text) end
	end,
}, {
	Cursor = function(_self: any): any return CursorController end,
})

-- 5.12 SaveService (Offline-first: Save metadata, active mission, persistent mod storage)
local SaveService: any = { ClassName = "SaveService" }
function SaveService:GetMetadata(): any
	return if orion.save and orion.save.getMetadata then orion.save.getMetadata() else {}
end
function SaveService:GetActiveMission(): any
	return if orion.missions and orion.missions.getActive then orion.missions.getActive() else {}
end
function SaveService:Read(key: string, defaultValue: any?): any
	if orion.storage and orion.storage.load then
		local fallback = if type(defaultValue) == "table" then defaultValue else { __v2_scalar = defaultValue }
		local loaded = orion.storage.load(key, fallback)
		if type(loaded) == "table" and loaded.__v2_scalar ~= nil then
			return loaded.__v2_scalar
		end
		if loaded ~= nil then
			return loaded
		end
	end
	return defaultValue
end
function SaveService:Write(key: string, value: any): boolean
	if orion.storage and orion.storage.save then
		local payload = if type(value) == "table" then value else { __v2_scalar = value }
		local res = orion.storage.save(key, payload)
		return res ~= false
	end
	return false
end

-- 5.13 ShaderService (Vulkan SPIR-V Uniforms & Render Targets)
local ShaderService: any = { ClassName = "ShaderService" }
function ShaderService:SetUniform(name: string, x: number, y: number, z: number, w: number): boolean
	return if orion.shaders and orion.shaders.setUniform then orion.shaders.setUniform(name, x, y, z, w) else false
end
function ShaderService:GetUniform(name: string): any
	return if orion.shaders and orion.shaders.getUniform then orion.shaders.getUniform(name) else nil
end
function ShaderService:ClearUniforms()
	if orion.shaders and orion.shaders.clearUniforms then orion.shaders.clearUniforms() end
end
function ShaderService:GetRenderTargetInfo(): any
	return if orion.render and orion.render.getTargetInfo then orion.render.getTargetInfo() else {}
end

-- 5.14 UniverseService
local UniverseService: any = setmetatable({
	ClassName = "UniverseService",
	GetSnapshot = function(_self: any): any
		return getUniverseSnap() or {}
	end,
	SetWantedLevel = function(_self: any, level: number): boolean
		return if orion.combat and orion.combat.setWantedLevel then orion.combat.setWantedLevel(level) else false
	end,
}, {
	__index = function(self: any, key: string): any
		local u = getUniverseSnap()
		if key == "Galaxy" then return if u then (u.galaxy or 0) else 0
		elseif key == "GalaxyName" then return if u then (u.galaxyName or "Euclid") else "Euclid"
		elseif key == "SystemId" then return if u then (u.systemId or "") else ""
		elseif key == "PortalAddress" then return if u then (u.portalAddress or "") else ""
		elseif key == "PlanetIndex" then return if u then (u.planetIndex or 0) else 0
		end
		return rawget(self, key)
	end,
})

-- 5.15 InventoryService
local InventoryService: any = { ClassName = "InventoryService" }
function InventoryService:GetSlots(container: string?): { any }
	return if orion.inventory and orion.inventory.getSlots then orion.inventory.getSlots(container or "exosuit") else {}
end
function InventoryService:AddItem(itemId: string, amount: number, container: string?): boolean
	return if orion.inventory and orion.inventory.addItem then orion.inventory.addItem(container or "exosuit", itemId, amount) else false
end
function InventoryService:RemoveItem(itemId: string, amount: number, container: string?): boolean
	return if orion.inventory and orion.inventory.removeItem then orion.inventory.removeItem(container or "exosuit", itemId, amount) else false
end
function InventoryService:HasItem(itemId: string, minAmount: number?, container: string?): boolean
	return if orion.inventory and orion.inventory.hasItem then orion.inventory.hasItem(container or "exosuit", itemId, minAmount or 1) else false
end
function InventoryService:UnlockRecipe(recipeId: string): boolean
	return if orion.inventory and orion.inventory.unlockRecipe then orion.inventory.unlockRecipe(recipeId) else false
end
function InventoryService:HasRecipe(recipeId: string): boolean
	return if orion.inventory and orion.inventory.hasRecipe then orion.inventory.hasRecipe(recipeId) else false
end
function InventoryService:GiveBundle(bundle: {
	items: { { id: string, amount: number?, container: string? } }?,
	recipes: { string }?,
	units: number?,
	nanites: number?,
}): { itemsAdded: number, recipesUnlocked: number, unitsAwarded: boolean, nanitesAwarded: boolean }
	local result = {
		itemsAdded = 0,
		recipesUnlocked = 0,
		unitsAwarded = false,
		nanitesAwarded = false,
	}
	if type(bundle) ~= "table" then
		return result
	end
	if type(bundle.items) == "table" then
		for _, entry in ipairs(bundle.items) do
			if type(entry) == "table" and type(entry.id) == "string" then
				local ok = InventoryService:AddItem(entry.id, entry.amount or 1, entry.container)
				if ok then
					result.itemsAdded += 1
				end
			end
		end
	end
	if type(bundle.recipes) == "table" then
		for _, recipeId in ipairs(bundle.recipes) do
			if type(recipeId) == "string" and InventoryService:UnlockRecipe(recipeId) then
				result.recipesUnlocked += 1
			end
		end
	end
	if type(bundle.units) == "number" and bundle.units > 0 and orion.player and orion.player.awardUnits then
		result.unitsAwarded = orion.player.awardUnits(bundle.units) == true
	end
	if type(bundle.nanites) == "number" and bundle.nanites > 0 and orion.player and orion.player.awardNanites then
		result.nanitesAwarded = orion.player.awardNanites(bundle.nanites) == true
	end
	return result
end

-- 5.16 CollectionService & Debris
local CollectionService: any = { ClassName = "CollectionService" }
local taggedObjects: { [string]: { any } } = {}
local tagAddedSignals: { [string]: any } = {}
local tagRemovedSignals: { [string]: any } = {}

function CollectionService:AddTag(obj: any, tag: string)
	local list = taggedObjects[tag]
	if not list then list = {}; taggedObjects[tag] = list end
	for i = 1, #list do if list[i] == obj then return end end
	table.insert(list, obj)
	local sig = tagAddedSignals[tag]
	if sig then sig:Fire(obj) end
end
function CollectionService:RemoveTag(obj: any, tag: string)
	local list = taggedObjects[tag]
	if not list then return end
	for i = #list, 1, -1 do
		if list[i] == obj then
			table.remove(list, i)
			local sig = tagRemovedSignals[tag]
			if sig then sig:Fire(obj) end
			return
		end
	end
end
function CollectionService:HasTag(obj: any, tag: string): boolean
	local list = taggedObjects[tag]
	if not list then return false end
	for i = 1, #list do if list[i] == obj then return true end end
	return false
end
function CollectionService:GetTagged(tag: string): { any }
	local out = {}
	local list = taggedObjects[tag]
	if list then for i = 1, #list do out[i] = list[i] end end
	return out
end
function CollectionService:GetTagAddedSignal(tag: string): any
	if not tagAddedSignals[tag] then tagAddedSignals[tag] = createSignal() end
	return tagAddedSignals[tag]
end
function CollectionService:GetTagRemovedSignal(tag: string): any
	if not tagRemovedSignals[tag] then tagRemovedSignals[tag] = createSignal() end
	return tagRemovedSignals[tag]
end

local Debris: any = { ClassName = "Debris" }
function Debris:AddItem(item: any, lifetime: number?)
	ensureFrameLoop()
	table.insert(debrisItems, { item = item, expireAt = elapsedTime + math.max(0, lifetime or 10.0) })
end

-- 5.17 GameGlobals (Dynamic proxy over ALL 34 NMS Singletons & 5,241+ live RAM fields)
local domainProxies: { [string]: any } = {}
local function getDomainProxy(domain: string): any
	local low = string.lower(domain)
	if domainProxies[low] then return domainProxies[low] end
	local proxy = setmetatable({ Domain = low }, {
		__index = function(_self: any, field: string): any
			if field == "ListFields" then
				return function() return orion.globals.fields(low) end
			elseif field == "Restore" then
				return function(_s: any, f: string) return orion.globals.restore(low, f) end
			end
			return orion.globals.get(low, field)
		end,
		__newindex = function(_self: any, field: string, value: any)
			orion.globals.set(low, field, value)
		end,
	})
	domainProxies[low] = proxy
	return proxy
end

local GameGlobals: any = setmetatable({
	ClassName = "GameGlobals",
	ListDomains = function(_self: any): { string }
		return if orion.globals.available then orion.globals.available() else {}
	end,
	ListFields = function(_self: any, domain: string): { string }
		return if orion.globals.fields then orion.globals.fields(domain) else {}
	end,
	Search = function(_self: any, query: string, limit: number?): { string }
		return if orion.globals.search then orion.globals.search(query, limit or 50) else {}
	end,
	RestoreAll = function(_self: any): boolean
		return if orion.globals.restoreAll then orion.globals.restoreAll() else false
	end,
	GetDiff = function(_self: any): { any }
		return if orion.globals.diff then orion.globals.diff() else {}
	end,
}, {
	__index = function(self: any, key: string): any
		local v = rawget(self, key)
		if v ~= nil then return v end
		return getDomainProxy(key)
	end,
})

-- ============================================================================
-- 6. Root `nms` Service Container
-- ============================================================================

local services: { [string]: any } = {
	Player = Player,
	Exosuit = Exosuit,
	Starship = Starship,
	Exocraft = Exocraft,
	World = World,
	Environment = Environment,
	RunService = RunService,
	InputService = InputService,
	SoundService = SoundService,
	TweenService = TweenService,
	HudService = HudService,
	SaveService = SaveService,
	ShaderService = ShaderService,
	BuildingService = BuildingService,
	UniverseService = UniverseService,
	InventoryService = InventoryService,
	CollectionService = CollectionService,
	Debris = Debris,
	GameGlobals = GameGlobals,
}

local closeCallbacks: { () -> () } = {}

local nms: any = {
	ClassName = "OrionRuntime",
	Name = "NoMansSky",
	Version = "1.0.0",

	Vector3 = Vector3Class,
	Color3 = Color3Class,
	TweenInfo = TweenInfoClass,
	Enum = Enum,
	task = taskLib,
	Signal = { new = createSignal },
	runtime = orion.runtime,
}

function nms:GetService(serviceName: string): any
	local svc = services[serviceName]
	if not svc then
		error("[@orion/v1] Unknown service '" .. tostring(serviceName) .. "'")
	end
	return svc
end

function nms:ListServices(): { string }
	local out = {}
	for k, _ in pairs(services) do table.insert(out, k) end
	table.sort(out)
	return out
end

function nms:BindToClose(fn: () -> ())
	table.insert(closeCallbacks, fn)
end

function nms:Shutdown()
	for i = 1, #closeCallbacks do pcall(closeCallbacks[i]) end
	table.clear(closeCallbacks)
	Exosuit:ResetAll()
	Starship:ResetAll()
	Camera:ResetAll()
	Environment:ResetAll()
	Exocraft:ResetAll()
	BuildingService:ResetAll()
	World:ResetAll()
	GravityGun:ResetAll()
	Scanner:ResetAll()
	HudService:ResetAll()
	SoundService:ResetAll()
end

return setmetatable(nms, {
	__index = function(self: any, key: string): any
		local svc = services[key]
		if svc ~= nil then return svc end
		return rawget(self, key)
	end,
})
