--!strict
-- F8/F9/F10 hotkeys and F9 Vulkan HUD diagnostics panel

local Logger = require("./logger")

local Overlay = {}

local nms: any = nil
local HudService: any = nil
local InputService: any = nil
local nowFn: () -> number = function() return 0 end
local getDiagDataFn: (() -> {
	context: string,
	voices: number,
	modMuted: boolean,
	vanillaMuted: boolean,
	nmsVol: number,
	nmsVolSource: string,
	sensors: string,
	trackPath: string?,
})? = nil

local visible = false
local expireTime = 0
local lastRenderTime = -10

local keyState = { f8 = false, f9 = false, f10 = false, f11 = false }
local boundKeys = { f8 = false, f9 = false, f10 = false, f11 = false }
local callbacks: { skip: () -> (), mute: () -> (), vanilla: () -> () }? = nil

function Overlay.init(
	nmsModule: any,
	hudSvc: any,
	inputSvc: any,
	timeGetter: () -> number,
	diagGetter: () -> {
		context: string,
		voices: number,
		modMuted: boolean,
		vanillaMuted: boolean,
		nmsVol: number,
		nmsVolSource: string,
		sensors: string,
		trackPath: string?,
	}
)
	nms = nmsModule
	HudService = hudSvc
	InputService = inputSvc
	nowFn = timeGetter
	getDiagDataFn = diagGetter
end

local function buildLines(): { string }
	local lines: { string } = {}
	local data = if getDiagDataFn then getDiagDataFn() else nil

	if data then
		table.insert(lines, string.format(
			"Ctx: %s | Voices: %d | ModMuted: %s | VanillaMute: %s",
			data.context ~= "" and data.context or "none",
			data.voices,
			tostring(data.modMuted),
			tostring(data.vanillaMuted)
		))
		table.insert(lines, string.format(
			"NMSVol: %d%% (%s) | Sensors: %s",
			math.floor(data.nmsVol * 100 + 0.5),
			data.nmsVolSource,
			data.sensors ~= "" and data.sensors or "n/a"
		))
		table.insert(lines, "Track: " .. (data.trackPath or "(none)"))
	end

	local buf = Logger.getBuffer()
	local tailCount = math.min(4, #buf)
	for i = #buf - tailCount + 1, #buf do
		if buf[i] then
			local entry = buf[i]
			if #entry > 110 then
				entry = string.sub(entry, 1, 107) .. "..."
			end
			table.insert(lines, entry)
		end
	end

	return lines
end

function Overlay.hide()
	visible = false
	if not HudService then
		return
	end
	pcall(function()
		HudService:BeginFrame()
		HudService:EndFrame()
		HudService:SetOverlayVisible(false)
	end)
end

function Overlay.render()
	if not HudService then
		return
	end
	local lines = buildLines()
	local x, y = 24, 24
	local padX, padY = 14, 12
	local lineH, headerH = 20, 26
	local w = 780
	local h = padY * 2 + headerH + (#lines * lineH) + 6

	local ok, err = pcall(function()
		HudService:SetOverlayVisible(true)
		HudService:BeginFrame()
		HudService:DrawRect(x, y, w, h, 0x0B0F17DC)
		HudService:DrawRect(x, y, w, 3, 0xFFE81FFF)
		HudService:DrawText(x + padX, y + padY, "NMS MUSIC OVERHAUL — DIAGNOSTICS (F9 close, F8 skip, F10 mute, F11 vanilla)", 0xFFE81FFF)

		local curY = y + padY + headerH
		for idx, line in ipairs(lines) do
			local color = if idx <= 3 then 0xECEEF2FF else 0x9FB3C8FF
			HudService:DrawText(x + padX, curY, line, color)
			curY += lineH
		end

		HudService:EndFrame()
	end)
	if not ok then
		Logger.error("Diag overlay render error: " .. tostring(err))
	end
	lastRenderTime = nowFn()
end

function Overlay.toggle()
	if visible then
		Overlay.hide()
		return
	end
	Logger.flush(true)
	visible = true
	expireTime = nowFn() + 10.0
	Overlay.render()
	Logger.notify("NMS Music Overhaul Diagnostics", table.concat(buildLines(), "\n"), 7.0, "info")
end

function Overlay.step()
	if not visible then
		return
	end
	local now = nowFn()
	if now >= expireTime then
		Overlay.hide()
	elseif (now - lastRenderTime) >= 0.25 then
		Overlay.render()
	end
end

function Overlay.registerHotkeys(onSkip: () -> (), onMute: () -> (), onVanilla: () -> ())
	callbacks = { skip = onSkip, mute = onMute, vanilla = onVanilla }

	local function bind(name: string, keyObj: any, cb: () -> ())
		if keyObj == nil then
			return
		end
		local ok = pcall(function()
			InputService:BindAction("SWMusic_" .. name, keyObj, function()
				Logger.safeCall("Hotkey " .. name, cb)
			end)
		end)
		if ok then
			boundKeys[name] = true
		end
	end

	bind("f8", nms.Enum.KeyCode.F8, onSkip)
	bind("f9", nms.Enum.KeyCode.F9, Overlay.toggle)
	bind("f10", nms.Enum.KeyCode.F10, onMute)
	bind("f11", nms.Enum.KeyCode.F11, onVanilla)
end

function Overlay.pollFallbackHotkeys()
	if not callbacks then
		return
	end
	local function checkKey(name: string, vk: number, cb: () -> ())
		if boundKeys[name] then
			return
		end
		local ok, down = pcall(function()
			return InputService:IsKeyDown(vk)
		end)
		local pressed = ok and down == true
		if pressed and not keyState[name] then
			cb()
		end
		keyState[name] = pressed
	end

	checkKey("f8", 0x77, callbacks.skip)
	checkKey("f9", 0x78, Overlay.toggle)
	checkKey("f10", 0x79, callbacks.mute)
	checkKey("f11", 0x7A, callbacks.vanilla)
end

return Overlay
