--!strict
-- Auto-discovers audio files in assets/tracks/ and parses gain/weight from filenames

local Config = require("./config")
local Logger = require("./logger")

export type TrackEntry = {
	path: string,
	category: string,
	gain: number,
	weight: number,
}

local TrackPicker = {}

local allTracks: { TrackEntry } = {}
local byCategory: { [string]: { TrackEntry } } = {}
local failedTracks: { [string]: boolean } = {}
local disabledTracks: { [string]: boolean } = {}
local recentTracks: { string } = {}
local lastTrackPath = ""
local SaveService: any = nil

local CATEGORY_ORDER: { string } = {
	"menu",
	"planet_normal",
	"planet_toxic",
	"planet_radioactive",
	"planet_hot",
	"planet_cold",
	"planet_storm",
	"underwater",
	"cave",
	"ship_space",
	"space_station",
	"anomaly",
	"freighter",
	"derelict",
	"combat_ground",
	"combat_space",
	"fun_easter_egg",
	"settlement",
}

local AUDIO_EXTENSIONS: { [string]: boolean } = {
	[".ogg"] = true,
	[".mp3"] = true,
	[".wav"] = true,
	[".flac"] = true,
}

local function clamp(v: number, lo: number, hi: number): number
	return math.max(lo, math.min(hi, v))
end

local function cleanPath(value: any): string?
	if type(value) ~= "string" then
		return nil
	end
	local s = string.gsub(value, "\\", "/")
	s = string.gsub(s, "^%s+", "")
	s = string.gsub(s, "%s+$", "")
	s = string.gsub(s, "^%./", "")
	s = string.gsub(s, "^/+", "")
	if s == "" then
		return nil
	end
	return s
end

local function hasSupportedAudioExtension(path: string): boolean
	local ext = string.match(string.lower(path), "(%.[^/%.]+)$")
	return ext ~= nil and AUDIO_EXTENSIONS[ext] == true
end

local function parseMetadataFromFilename(filename: string): (number, number)
	local gain = 1.0
	local weight = 1.0

	for block in string.gmatch(filename, "%[(.-)%]") do
		local low = string.lower(block)
		for key, valStr in string.gmatch(low, "([a-z]+)%s*[=:]?%s*(%d+%.?%d*)") do
			local num = tonumber(valStr)
			if num ~= nil then
				if key == "g" or key == "gain" then
					gain = clamp(num, 0.20, 1.50)
				elseif key == "w" or key == "weight" then
					if num > 0 then
						weight = num
					end
				end
			end
		end
	end

	return gain, weight
end

local function addTrackEntry(category: string, path: string, gain: number, weight: number)
	local entry: TrackEntry = {
		path = path,
		category = category,
		gain = clamp(gain, 0.20, 1.50),
		weight = if weight > 0 then weight else 1.0,
	}

	table.insert(allTracks, entry)
	if not byCategory[category] then
		byCategory[category] = {}
	end
	table.insert(byCategory[category], entry)
end

local function resolveCategory(path: string): string?
	local normalized = string.gsub(path, "^[Aa][Ss][Ss][Ee][Tt][Ss]/", "")
	local rest = string.match(normalized, "^[Tt][Rr][Aa][Cc][Kk][Ss]/(.+)$")
	if not rest then
		return nil
	end

	local parts: { string } = {}
	for part in string.gmatch(rest, "[^/]+") do
		table.insert(parts, part)
	end

	-- Must have at least <folder>/<file>
	if #parts < 2 then
		return nil
	end

	local rootFolder = string.gsub(parts[1], "^%d+[a-zA-Z]?_", "")
	if rootFolder == "" then
		return nil
	end

	-- Nested planet subfolder: e.g. tracks/05_planet_cold/settlement/<file>
	if #parts >= 3 then
		local biome = string.match(rootFolder, "^planet_(.+)$")
		local subFolder = string.lower(string.gsub(parts[2], "^%d+[a-zA-Z]?_", ""))
		if biome and subFolder == "settlement" then
			return "settlement_" .. biome
		end
	end

	return rootFolder
end

local function loadFromAssetsFolder(): boolean
	local ok, assetList = pcall(function()
		local okN, nativeApi = pcall(require, "@orion/_native")
		if okN and type(nativeApi) == "table" and type(nativeApi.assets) == "table" and type(nativeApi.assets.list) == "function" then
			return nativeApi.assets.list()
		end
		return nil
	end)

	if not ok or type(assetList) ~= "table" then
		return false
	end

	for _, rawItem in ipairs(assetList) do
		local path = cleanPath(rawItem)
		if path and hasSupportedAudioExtension(path) then
			local category = resolveCategory(path)
			local filename = string.match(path, "([^/]+)$")
			if category and filename then
				local gain, weight = parseMetadataFromFilename(filename)
				addTrackEntry(category, path, gain, weight)
			end
		end
	end

	table.sort(allTracks, function(a, b)
		return a.path < b.path
	end)
	for _, list in pairs(byCategory) do
		table.sort(list, function(a, b)
			return a.path < b.path
		end)
	end

	return #allTracks > 0
end

local function savePreferences()
	if not SaveService then
		return
	end
	local list: { string } = {}
	for path, isOff in pairs(disabledTracks) do
		if isOff then
			table.insert(list, path)
		end
	end
	table.sort(list)
	pcall(function()
		SaveService:Write("track_prefs.json", { disabled = list })
	end)
end

local function loadPreferences()
	table.clear(disabledTracks)
	if not SaveService then
		return
	end
	local ok, data = pcall(function()
		return SaveService:Read("track_prefs.json", nil)
	end)
	if ok and type(data) == "table" and type(data.disabled) == "table" then
		for _, p in ipairs(data.disabled) do
			if type(p) == "string" and p ~= "" then
				disabledTracks[p] = true
			end
		end
	end
end

function TrackPicker.init(saveSvc: any)
	SaveService = saveSvc
	loadPreferences()
end

function TrackPicker.isDisabled(path: string): boolean
	return disabledTracks[path] == true
end

function TrackPicker.toggleDisabled(path: string): boolean
	local nextState = not (disabledTracks[path] == true)
	if nextState then
		disabledTracks[path] = true
	else
		disabledTracks[path] = nil
	end
	savePreferences()
	return nextState
end

function TrackPicker.getCategories(): { string }
	local out: { string } = {}
	local seen: { [string]: boolean } = {}
	for _, cat in ipairs(CATEGORY_ORDER) do
		seen[cat] = true
		table.insert(out, cat)
	end
	for cat, _ in pairs(byCategory) do
		if not seen[cat] then
			table.insert(out, cat)
		end
	end
	return out
end

function TrackPicker.getTracksForCategory(category: string): { TrackEntry }
	return byCategory[category] or {}
end

function TrackPicker.getTotalTrackCount(): number
	return #allTracks
end

function TrackPicker.load(): boolean
	Logger.info("Scanning assets/tracks folder (internal + external)...")
	table.clear(allTracks)
	table.clear(byCategory)
	table.clear(failedTracks)

	if not loadFromAssetsFolder() then
		Logger.warn("No audio tracks found in assets/tracks.")
		return false
	end

	local ctxCount = 0
	for _ in pairs(byCategory) do
		ctxCount += 1
	end

	Logger.info(string.format("Loaded %d tracks across %d contexts.", #allTracks, ctxCount))
	return true
end

function TrackPicker.markFailed(path: string)
	failedTracks[path] = true
end

function TrackPicker.recordPlayed(path: string)
	lastTrackPath = path
	table.insert(recentTracks, path)
	if #recentTracks > Config.RECENT_HISTORY_MAX then
		table.remove(recentTracks, 1)
	end
end

function TrackPicker.choose(context: string): (TrackEntry?, string)
	-- Main menu prefers Star Wars Main Theme if present and enabled, otherwise falls back to menu pool
	if context == "menu" then
		local menuList = byCategory["menu"]
		if menuList then
			for _, entry in ipairs(menuList) do
				if not failedTracks[entry.path] and not disabledTracks[entry.path] and string.find(string.lower(entry.path), "star_wars_main_theme", 1, true) then
					return entry, "menu"
				end
			end
		end
	end

	local chain = Config.FALLBACKS[context] or { context, "planet_normal" }
	local matchedList: { TrackEntry }? = nil
	local matchedContext = context

	for _, candidate in ipairs(chain) do
		local list = byCategory[candidate]
		if list and #list > 0 then
			local anyEnabled = false
			for _, entry in ipairs(list) do
				if not failedTracks[entry.path] and not disabledTracks[entry.path] then
					anyEnabled = true
					break
				end
			end
			if anyEnabled then
				matchedList = list
				matchedContext = candidate
				break
			end
		end
	end

	if not matchedList then
		local isSpaceCtx = (context == "ship_space" or context == "combat_space")
		if isSpaceCtx then
			return nil, context
		end
		local nonSpacePool: { TrackEntry } = {}
		for _, entry in ipairs(allTracks) do
			if entry.category ~= "ship_space" and entry.category ~= "combat_space" and not failedTracks[entry.path] and not disabledTracks[entry.path] then
				table.insert(nonSpacePool, entry)
			end
		end
		matchedList = nonSpacePool
		matchedContext = "planet_normal"
	end

	if not matchedList or #matchedList == 0 then
		return nil, context
	end

	local recentSet: { [string]: boolean } = {}
	for _, rp in ipairs(recentTracks) do
		recentSet[rp] = true
	end

	-- Prefer enabled tracks not played recently
	local pool: { TrackEntry } = {}
	for _, entry in ipairs(matchedList) do
		if not failedTracks[entry.path] and not disabledTracks[entry.path] and entry.path ~= lastTrackPath and not recentSet[entry.path] then
			table.insert(pool, entry)
		end
	end

	if #pool == 0 then
		for _, entry in ipairs(matchedList) do
			if not failedTracks[entry.path] and not disabledTracks[entry.path] and entry.path ~= lastTrackPath then
				table.insert(pool, entry)
			end
		end
	end

	if #pool == 0 then
		for _, entry in ipairs(matchedList) do
			if not failedTracks[entry.path] and not disabledTracks[entry.path] then
				table.insert(pool, entry)
			end
		end
	end

	if #pool == 0 then
		return nil, context
	end

	if #pool == 1 then
		return pool[1], matchedContext
	end

	local totalWeight = 0
	for _, entry in ipairs(pool) do
		totalWeight += entry.weight
	end

	local roll = math.random() * totalWeight
	for _, entry in ipairs(pool) do
		roll -= entry.weight
		if roll <= 0 then
			return entry, matchedContext
		end
	end

	return pool[#pool], matchedContext
end

return TrackPicker
