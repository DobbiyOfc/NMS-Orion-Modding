--!strict
-- Clean interactive F9 Music Manager UI (Mouse & Keyboard) + F8/F10/F11 hotkeys

local Config = require("./config")
local Logger = require("./logger")
local TrackPicker = require("./track_picker")

local Overlay = {}

local nms: any = nil
local HudService: any = nil
local InputService: any = nil
local nativeApi: any = nil
local nowFn: () -> number = function() return 0 end

export type DiagData = {
	context: string,
	voices: number,
	modMuted: boolean,
	vanillaMuted: boolean,
	nmsVol: number,
	nmsVolSource: string,
	sensors: string,
	trackPath: string?,
}

export type OverlayCallbacks = {
	skip: () -> (),
	mute: () -> (),
	vanilla: () -> (),
	playTrack: (track: TrackPicker.TrackEntry, category: string) -> (),
	rescan: () -> (),
	onTrackToggled: (path: string, disabled: boolean) -> (),
}

local getDiagDataFn: (() -> DiagData)? = nil
local callbacks: OverlayCallbacks? = nil

local visible = false
local lastRenderTime = -10

local keyState: { [string]: boolean } = {
	f8 = false, f9 = false, f10 = false, f11 = false,
	up = false, down = false, left = false, right = false,
	enter = false, space = false, esc = false, r = false, p = false,
}
local boundKeys = { f8 = false, f9 = false, f10 = false, f11 = false }

local prevMouseDown = false

local selectedCatIdx = 1
local catScrollOffset = 0
local selectedTrackIdx = 1
local trackScrollOffset = 0

local CAT_VISIBLE_ROWS = 10
local TRACK_VISIBLE_ROWS = 9

local WIN_X = 60
local WIN_Y = 48
local WIN_W = 820
local WIN_H = 474

local function getNativeCursor(): any
	if nativeApi == nil then
		local okN, api = pcall(require, "@orion/_native")
		if okN and type(api) == "table" then
			nativeApi = api
		else
			nativeApi = false
		end
	end
	if type(nativeApi) == "table" and type(nativeApi.cursor) == "table" then
		return nativeApi.cursor
	end
	return nil
end

local function setMouseUnlocked(unlocked: boolean)
	local cursor = getNativeCursor()
	if cursor then
		pcall(function()
			if cursor.setUseOS then
				cursor.setUseOS(unlocked)
			end
			if cursor.setCaptured then
				cursor.setCaptured(unlocked)
			end
		end)
	end
end

local function formatTrackName(path: string): string
	local filename = string.match(path, "([^/]+)$") or path
	local clean = string.gsub(filename, "%.[^%.]+$", "")
	clean = string.gsub(clean, "%[[^%]]+%]", "")
	clean = string.gsub(clean, "^luis_humanoide%-", "")
	clean = string.gsub(clean, "^CC0_", "")
	clean = string.gsub(clean, "[_%-]+", " ")
	clean = string.gsub(clean, "^%s+", "")
	clean = string.gsub(clean, "%s+$", "")
	if #clean > 42 then
		clean = string.sub(clean, 1, 39) .. "..."
	end
	return clean
end

local function pointInRect(px: number, py: number, x: number, y: number, w: number, h: number): boolean
	return px >= x and px <= (x + w) and py >= y and py <= (y + h)
end

local function clampSelection(categories: { string })
	if #categories == 0 then
		selectedCatIdx = 1
		catScrollOffset = 0
		selectedTrackIdx = 1
		trackScrollOffset = 0
		return
	end
	if selectedCatIdx < 1 then selectedCatIdx = #categories end
	if selectedCatIdx > #categories then selectedCatIdx = 1 end

	if selectedCatIdx - 1 < catScrollOffset then
		catScrollOffset = selectedCatIdx - 1
	elseif selectedCatIdx > catScrollOffset + CAT_VISIBLE_ROWS then
		catScrollOffset = selectedCatIdx - CAT_VISIBLE_ROWS
	end

	local cat = categories[selectedCatIdx]
	local tracks = TrackPicker.getTracksForCategory(cat)
	if #tracks == 0 then
		selectedTrackIdx = 1
		trackScrollOffset = 0
		return
	end
	if selectedTrackIdx < 1 then selectedTrackIdx = #tracks end
	if selectedTrackIdx > #tracks then selectedTrackIdx = 1 end

	if selectedTrackIdx - 1 < trackScrollOffset then
		trackScrollOffset = selectedTrackIdx - 1
	elseif selectedTrackIdx > trackScrollOffset + TRACK_VISIBLE_ROWS then
		trackScrollOffset = selectedTrackIdx - TRACK_VISIBLE_ROWS
	end
end

local function selectCategoryByContext(ctx: string)
	if ctx == "" then return end
	local cats = TrackPicker.getCategories()
	for idx, c in ipairs(cats) do
		if c == ctx then
			selectedCatIdx = idx
			selectedTrackIdx = 1
			trackScrollOffset = 0
			clampSelection(cats)
			return
		end
	end
end

local function moveCategory(delta: number)
	local cats = TrackPicker.getCategories()
	if #cats == 0 then return end
	selectedCatIdx += delta
	selectedTrackIdx = 1
	trackScrollOffset = 0
	clampSelection(cats)
end

local function moveTrack(delta: number)
	local cats = TrackPicker.getCategories()
	if #cats == 0 then return end
	local tracks = TrackPicker.getTracksForCategory(cats[selectedCatIdx])
	if #tracks == 0 then return end
	selectedTrackIdx += delta
	clampSelection(cats)
end

local function toggleSelectedTrack()
	local cats = TrackPicker.getCategories()
	if #cats == 0 then return end
	local tracks = TrackPicker.getTracksForCategory(cats[selectedCatIdx])
	local entry = tracks[selectedTrackIdx]
	if not entry then return end
	local disabled = TrackPicker.toggleDisabled(entry.path)
	if callbacks then
		callbacks.onTrackToggled(entry.path, disabled)
	end
end

local function playSelectedTrack()
	local cats = TrackPicker.getCategories()
	if #cats == 0 then return end
	local cat = cats[selectedCatIdx]
	local tracks = TrackPicker.getTracksForCategory(cat)
	local entry = tracks[selectedTrackIdx]
	if entry and callbacks then
		if TrackPicker.isDisabled(entry.path) then
			TrackPicker.toggleDisabled(entry.path)
		end
		callbacks.playTrack(entry, cat)
	end
end

function Overlay.init(
	nmsModule: any,
	hudSvc: any,
	inputSvc: any,
	timeGetter: () -> number,
	diagGetter: () -> DiagData
)
	nms = nmsModule
	HudService = hudSvc
	InputService = inputSvc
	nowFn = timeGetter
	getDiagDataFn = diagGetter
end

function Overlay.hide()
	visible = false
	setMouseUnlocked(false)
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

	local data = if getDiagDataFn then getDiagDataFn() else nil
	local cats = TrackPicker.getCategories()
	clampSelection(cats)

	local curCat = cats[selectedCatIdx] or "planet_normal"
	local tracks = TrackPicker.getTracksForCategory(curCat)

	local cursor = getNativeCursor()
	local mx, my = -1, -1
	local mouseClicked = false
	if cursor and cursor.getState then
		local okC, st = pcall(function()
			return cursor.getState()
		end)
		if okC and type(st) == "table" and st.valid then
			mx = tonumber(st.px) or -1
			my = tonumber(st.py) or -1
			local down = st.leftDown == true
			mouseClicked = down and not prevMouseDown
			prevMouseDown = down
		end
	end

	local ok, err = pcall(function()
		HudService:SetOverlayVisible(true)
		HudService:BeginFrame()

		-- Outer frame
		HudService:DrawRect(WIN_X - 3, WIN_Y - 3, WIN_W + 6, WIN_H + 6, 0x050810AA)
		HudService:DrawRect(WIN_X, WIN_Y, WIN_W, WIN_H, 0x0B101BF2)
		HudService:DrawRect(WIN_X, WIN_Y, WIN_W, 3, 0x38BDF8FF)

		-- Header
		HudService:DrawRect(WIN_X, WIN_Y + 3, WIN_W, 60, 0x11192BCC)
		HudService:DrawText(WIN_X + 16, WIN_Y + 11, "NMS MUSIC OVERHAUL", 0xFFE81FFF)

		-- Prominent F-keys bar
		HudService:DrawText(WIN_X + 16, WIN_Y + 36, "F8: Skip   |   F9: Menu   |   F10: Mute Mod   |   F11: Vanilla", 0x38BDF8FF)

		-- Rescan & Close buttons
		local rescanX = WIN_X + WIN_W - 172
		local closeX = WIN_X + WIN_W - 84
		local btnY = WIN_Y + 18
		local rescanHov = pointInRect(mx, my, rescanX, btnY, 80, 28)
		local closeHov = pointInRect(mx, my, closeX, btnY, 68, 28)

		HudService:DrawRect(rescanX, btnY, 80, 28, if rescanHov then 0x2563EBFF else 0x16324DFF)
		HudService:DrawText(rescanX + 13, btnY + 6, "RESCAN", 0xE0F2FEFF)

		HudService:DrawRect(closeX, btnY, 68, 28, if closeHov then 0x7F1D1DFF else 0x3B1824FF)
		HudService:DrawText(closeX + 12, btnY + 6, "CLOSE", 0xFCA5A5FF)

		if mouseClicked then
			if rescanHov and callbacks then
				callbacks.rescan()
			elseif closeHov then
				Overlay.hide()
				HudService:EndFrame()
				return
			end
		end

		-- Left Column: Contexts
		local leftX = WIN_X + 14
		local bodyY = WIN_Y + 72
		local leftW = 204
		local bodyH = WIN_H - 114
		HudService:DrawRect(leftX, bodyY, leftW, bodyH, 0x0E1524E8)

		local rowY = bodyY + 10
		local rowH = 34
		for i = 1, CAT_VISIBLE_ROWS do
			local idx = catScrollOffset + i
			local cat = cats[idx]
			if not cat then break end
			local catTracks = TrackPicker.getTracksForCategory(cat)
			local isSelected = (idx == selectedCatIdx)
			local hovered = pointInRect(mx, my, leftX + 6, rowY, leftW - 12, rowH - 2)

			if isSelected then
				HudService:DrawRect(leftX + 6, rowY, leftW - 12, rowH - 2, 0x162B45FF)
				HudService:DrawRect(leftX + 6, rowY, 3, rowH - 2, 0x38BDF8FF)
			elseif hovered then
				HudService:DrawRect(leftX + 6, rowY, leftW - 12, rowH - 2, 0x161F33FF)
			end

			local lbl = Config.LABELS[cat] or cat
			if #lbl > 16 then
				lbl = string.sub(lbl, 1, 14) .. ".."
			end
			HudService:DrawText(leftX + 14, rowY + 8, string.format("%s (%d)", lbl, #catTracks), if isSelected then 0xFFFFFFFF else 0xCBD5E1FF)

			if mouseClicked and hovered then
				selectedCatIdx = idx
				selectedTrackIdx = 1
				trackScrollOffset = 0
				clampSelection(cats)
			end

			rowY += rowH
		end

		-- Right Column: Tracks
		local rightX = leftX + leftW + 12
		local rightW = WIN_W - leftW - 40
		HudService:DrawRect(rightX, bodyY, rightW, bodyH, 0x0E1524E8)

		if #tracks == 0 then
			HudService:DrawText(rightX + 16, bodyY + 24, "No tracks in this folder.", 0x94A3B8FF)
		else
			local tRowY = bodyY + 10
			local tRowH = 38
			for i = 1, TRACK_VISIBLE_ROWS do
				local idx = trackScrollOffset + i
				local entry = tracks[idx]
				if not entry then break end

				local isSel = (idx == selectedTrackIdx)
				local isOff = TrackPicker.isDisabled(entry.path)
				local isPlayingNow = (data ~= nil and data.trackPath ~= nil and string.find(data.trackPath, entry.path, 1, true) ~= nil)

				local rowW = rightW - 16
				local playBtnW = 58
				local playBtnX = rightX + 8 + rowW - playBtnW - 6
				local playBtnY = tRowY + 4
				local playBtnH = tRowH - 10

				local rowHovered = pointInRect(mx, my, rightX + 8, tRowY, rowW, tRowH - 2)
				local playHovered = pointInRect(mx, my, playBtnX, playBtnY, playBtnW, playBtnH)

				if isSel then
					HudService:DrawRect(rightX + 8, tRowY, rowW, tRowH - 2, 0x172940FF)
					HudService:DrawRect(rightX + 8, tRowY, 3, tRowH - 2, 0xFFE81FFF)
				elseif rowHovered then
					HudService:DrawRect(rightX + 8, tRowY, rowW, tRowH - 2, 0x141D2FFF)
				end

				-- ON / OFF
				HudService:DrawRect(rightX + 16, tRowY + 6, 38, 22, if isOff then 0x3D1820FF else 0x123824FF)
				HudService:DrawText(rightX + 23, tRowY + 9, if isOff then "OFF" else "ON", if isOff then 0xF87171FF else 0x4ADE80FF)

				-- Name
				local cleanName = formatTrackName(entry.path)
				local prefix = if isPlayingNow then "> " else ""
				local nameColor = if isOff then 0x64748BFF elseif isPlayingNow then 0xFFE81FFF else 0xF1F5F9FF
				HudService:DrawText(rightX + 64, tRowY + 9, prefix .. cleanName, nameColor)

				-- PLAY
				HudService:DrawRect(playBtnX, playBtnY, playBtnW, playBtnH, if playHovered then 0x2563EBFF else 0x1E3A5FFF)
				HudService:DrawText(playBtnX + 12, playBtnY + 5, "PLAY", 0xE0F2FEFF)

				if mouseClicked then
					if playHovered then
						selectedTrackIdx = idx
						if isOff then
							TrackPicker.toggleDisabled(entry.path)
						end
						if callbacks then
							callbacks.playTrack(entry, curCat)
						end
					elseif rowHovered then
						selectedTrackIdx = idx
						local nowDisabled = TrackPicker.toggleDisabled(entry.path)
						if callbacks then
							callbacks.onTrackToggled(entry.path, nowDisabled)
						end
					end
				end

				tRowY += tRowH
			end
		end

		-- Minimal 1-line footer
		local footY = WIN_Y + WIN_H - 32
		HudService:DrawRect(WIN_X, footY, WIN_W, 32, 0x0F1729E0)
		HudService:DrawText(WIN_X + 16, footY + 8, "Click / Enter: ON-OFF   •   P: Play   •   R: Rescan   •   Esc: Close", 0x94A3B8FF)

		HudService:EndFrame()
	end)

	if not ok then
		Logger.error("Overlay render error: " .. tostring(err))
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
	if getDiagDataFn then
		local d = getDiagDataFn()
		selectCategoryByContext(d.context)
	end
	setMouseUnlocked(true)
	prevMouseDown = false
	Overlay.render()
end

function Overlay.step()
	if not visible then
		return
	end

	local now = nowFn()

	local function pollKey(name: string, vk: number): boolean
		local ok, down = pcall(function()
			return InputService:IsKeyDown(vk)
		end)
		local pressed = ok and down == true
		local triggered = pressed and not keyState[name]
		keyState[name] = pressed
		return triggered
	end

	if pollKey("esc", 0x1B) then
		Overlay.hide()
		return
	end
	if pollKey("up", 0x26) then
		moveTrack(-1)
		Overlay.render()
	elseif pollKey("down", 0x28) then
		moveTrack(1)
		Overlay.render()
	elseif pollKey("left", 0x25) then
		moveCategory(-1)
		Overlay.render()
	elseif pollKey("right", 0x27) then
		moveCategory(1)
		Overlay.render()
	elseif pollKey("enter", 0x0D) or pollKey("space", 0x20) then
		toggleSelectedTrack()
		Overlay.render()
	elseif pollKey("p", 0x50) then
		playSelectedTrack()
		Overlay.render()
	elseif pollKey("r", 0x52) then
		if callbacks then callbacks.rescan() end
		Overlay.render()
	end

	if (now - lastRenderTime) >= 0.08 then
		Overlay.render()
	end
end

function Overlay.registerHotkeys(cb: OverlayCallbacks)
	callbacks = cb

	local function bind(name: string, keyObj: any, fn: () -> ())
		if keyObj == nil then
			return
		end
		local ok = pcall(function()
			InputService:BindAction("SWMusic_" .. name, keyObj, function()
				Logger.safeCall("Hotkey " .. name, fn)
			end)
		end)
		if ok then
			boundKeys[name] = true
		end
	end

	bind("f8", nms.Enum.KeyCode.F8, cb.skip)
	bind("f9", nms.Enum.KeyCode.F9, Overlay.toggle)
	bind("f10", nms.Enum.KeyCode.F10, cb.mute)
	bind("f11", nms.Enum.KeyCode.F11, cb.vanilla)
end

function Overlay.pollFallbackHotkeys()
	if not callbacks then
		return
	end
	local function checkKey(name: string, vk: number, fn: () -> ())
		if boundKeys[name] then
			return
		end
		local ok, down = pcall(function()
			return InputService:IsKeyDown(vk)
		end)
		local pressed = ok and down == true
		if pressed and not keyState[name] then
			fn()
		end
		keyState[name] = pressed
	end

	checkKey("f8", 0x77, callbacks.skip)
	checkKey("f9", 0x78, Overlay.toggle)
	checkKey("f10", 0x79, callbacks.mute)
	checkKey("f11", 0x7A, callbacks.vanilla)
end

return Overlay
