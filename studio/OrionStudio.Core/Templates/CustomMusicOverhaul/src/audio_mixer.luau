--!strict
-- Volume sync, equal-power crossfades, low-pass muffle and stinger ducking

local Config = require("./config")
local Logger = require("./logger")
local TrackPicker = require("./track_picker")

export type Voice = {
	id: number,
	soundObj: any,
	path: string,
	assetPath: string,
	gain: number,
	level: number,
	fadingOut: boolean,
	fadeDuration: number,
	lastAppliedVolume: number,
	startedAt: number,
	lastUpdateTime: number,
}

local AudioMixer = {}

local SoundService: any = nil
local GameGlobals: any = nil
local nowFn: () -> number = function() return 0 end
local getContextFn: () -> string = function() return "" end
local isMenuOpenFn: () -> boolean = function() return false end
local isInsideBaseFn: () -> boolean = function() return false end
local getStormBoostFn: () -> number = function() return -1 end

local voices: { Voice } = {}
local currentVoice: Voice? = nil
local resolvedPathCache: { [string]: string } = {}

local nmsMusicVolume = 1.0
local smoothedMasterVolume = Config.MASTER_GAIN_CEILING
local nmsVolumeSource = "default"
local cachedVolumeClass: string? = nil
local cachedVolumeField: string? = nil
local volumeSearchDone = false

local isModMuted = false
local isVanillaMuted = false
local vanillaOverrideActive = false
local pulseDisabled = false

local currentMuffle = 0
local lastAppliedMuffle = -1

local activeStingerObj: any = nil
local stingerDuckUntil = -1
local stingerCooldowns: { [string]: number } = {}

local function clamp(v: number, lo: number, hi: number): number
	return math.max(lo, math.min(hi, v))
end

function AudioMixer.init(
	soundSvc: any,
	globalsSvc: any,
	timeGetter: () -> number,
	contextGetter: () -> string,
	menuOpenGetter: () -> boolean,
	insideBaseGetter: () -> boolean,
	stormBoostGetter: () -> number
)
	SoundService = soundSvc
	GameGlobals = globalsSvc
	nowFn = timeGetter
	getContextFn = contextGetter
	isMenuOpenFn = menuOpenGetter
	isInsideBaseFn = insideBaseGetter
	getStormBoostFn = stormBoostGetter
end

function AudioMixer.getCurrentVoice(): Voice?
	return currentVoice
end

function AudioMixer.getVoiceCount(): number
	return #voices
end

function AudioMixer.getNmsVolume(): (number, string)
	return nmsMusicVolume, nmsVolumeSource
end

function AudioMixer.isModMuted(): boolean
	return isModMuted
end

function AudioMixer.isVanillaMuted(): boolean
	return isVanillaMuted
end

local function parseVolumeRaw(raw: any, className: string?): number?
	local num = tonumber(raw)
	if num == nil then
		return nil
	end
	if className == "GcUserSettingsData" or className == "cGcUserSettingsData" or num > 1.0 then
		return clamp(num / 100.0, 0, 1)
	end
	return clamp(num, 0, 1)
end

function AudioMixer.pollNmsVolume()
	local detectedVol: number? = nil
	local detectedSource = nmsVolumeSource

	local okVol, rawVol = pcall(function()
		return SoundService:GetMusicVolume()
	end)
	if okVol and rawVol ~= nil then
		local parsed = parseVolumeRaw(rawVol, nil)
		if parsed ~= nil then
			detectedVol = parsed
			detectedSource = "SoundService:GetMusicVolume"
		end
	end

	if detectedVol == nil and GameGlobals then
		local candidates: { { string } } = {}
		if cachedVolumeClass and cachedVolumeField then
			table.insert(candidates, { cachedVolumeClass, cachedVolumeField })
		end
		table.insert(candidates, { "GcUserSettingsData", "MusicVolume" })
		table.insert(candidates, { "cGcUserSettingsData", "MusicVolume" })
		table.insert(candidates, { "GcAudioGlobals", "MusicVolume" })

		for _, pair in ipairs(candidates) do
			local cls, fld = pair[1], pair[2]
			local ok, raw = pcall(function()
				return GameGlobals:Get(cls, fld)
			end)
			if ok then
				local parsed = parseVolumeRaw(raw, cls)
				if parsed ~= nil then
					detectedVol = parsed
					detectedSource = cls .. "." .. fld
					cachedVolumeClass = cls
					cachedVolumeField = fld
					break
				end
			end
		end

		if detectedVol == nil and not volumeSearchDone then
			volumeSearchDone = true
			local okS, hits = pcall(function()
				return GameGlobals:Search("MusicVolume", 10)
			end)
			if okS and type(hits) == "table" then
				for _, item in ipairs(hits) do
					if type(item) == "table" then
						local cls = item.globalClass or item.className or item.class or item.owner
						local fld = item.fieldName or item.field or item.name or "MusicVolume"
						if type(cls) == "string" and type(fld) == "string" then
							local okG, raw = pcall(function()
								return GameGlobals:Get(cls, fld)
							end)
							if okG then
								local parsed = parseVolumeRaw(raw, cls)
								if parsed ~= nil then
									detectedVol = parsed
									detectedSource = cls .. "." .. fld
									cachedVolumeClass = cls
									cachedVolumeField = fld
									break
								end
							end
						end
					end
				end
			end
		end
	end

	if detectedVol ~= nil then
		local changed = math.abs(detectedVol - nmsMusicVolume) >= 0.005 or nmsVolumeSource ~= detectedSource
		nmsMusicVolume = detectedVol
		nmsVolumeSource = detectedSource
		if changed then
			Logger.info(string.format("NMS Music Volume synced: %d%% (%s)", math.floor(nmsMusicVolume * 100 + 0.5), nmsVolumeSource))
		end
	end
end

function AudioMixer.enforceVanillaMute()
	if vanillaOverrideActive then
		return
	end
	pcall(function()
		SoundService.MuteVanillaMusic = true
		if not isVanillaMuted then
			isVanillaMuted = true
			Logger.info("Vanilla NMS music muted.")
		end
	end)

	if not pulseDisabled and GameGlobals then
		local ok = pcall(function()
			GameGlobals:Set("GcAudioGlobals", "PulseMusicEnabled", false)
		end)
		if ok then
			pulseDisabled = true
			Logger.info("GcAudioGlobals.PulseMusicEnabled disabled.")
		end
	end
end

function AudioMixer.getTargetMasterVolume(): number
	if isModMuted then
		return 0
	end
	local now = nowFn()
	local ctx = getContextFn()
	local menuDamp = isMenuOpenFn() and 0.72 or 1.0
	local baseDamp = (isInsideBaseFn() or ctx == "base_interior") and 0.58 or 1.0
	local distantDamp = 1.0
	if ctx == "freighter" or ctx == "anomaly" then
		distantDamp = 0.40
	elseif ctx == "space_station" or ctx == "menu" then
		distantDamp = 0.56
	elseif ctx == "underwater" then
		distantDamp = 0.72
	end
	local stormBoost = (now < getStormBoostFn() or ctx == "planet_storm" or ctx == "ship_planet_storm") and 1.08 or 1.0
	local stingerDuck = (now < stingerDuckUntil) and 0.32 or 1.0
	return clamp(nmsMusicVolume * Config.MASTER_GAIN_CEILING * menuDamp * baseDamp * distantDamp * stormBoost * stingerDuck, 0, 1)
end

function AudioMixer.syncSmoothedMaster()
	smoothedMasterVolume = AudioMixer.getTargetMasterVolume()
end

function AudioMixer.toggleMute(): boolean
	isModMuted = not isModMuted
	if not isModMuted and vanillaOverrideActive then
		vanillaOverrideActive = false
		AudioMixer.enforceVanillaMute()
	end
	smoothedMasterVolume = AudioMixer.getTargetMasterVolume()
	AudioMixer.updateVoices(0.05)
	return isModMuted
end

function AudioMixer.toggleVanillaMode(): boolean
	vanillaOverrideActive = not vanillaOverrideActive
	if vanillaOverrideActive then
		isModMuted = true
		isVanillaMuted = false
		AudioMixer.stopStinger()
		smoothedMasterVolume = 0
		AudioMixer.updateVoices(0.05)
		pcall(function()
			SoundService.MuteVanillaMusic = false
			SoundService.Muffle = 0.0
		end)
		if pulseDisabled and GameGlobals then
			pcall(function()
				GameGlobals:Set("GcAudioGlobals", "PulseMusicEnabled", true)
			end)
			pulseDisabled = false
		end
		Logger.info("Vanilla music unmuted (Mod muted).")
	else
		isModMuted = false
		AudioMixer.enforceVanillaMute()
		smoothedMasterVolume = AudioMixer.getTargetMasterVolume()
		AudioMixer.updateVoices(0.05)
		Logger.info("Mod music resumed (Vanilla muted).")
	end
	return vanillaOverrideActive
end

local function remixInCurve(level: number): number
	local t = clamp(level, 0, 1)
	local smooth = t * t * (3 - 2 * t)
	return math.sin((0.5 * t + 0.5 * smooth) * math.pi * 0.5)
end

local function remixOutCurve(level: number): number
	local t = clamp(level, 0, 1)
	return math.sin(t * math.pi * 0.5) ^ 1.15
end

local function getVoiceCurve(voice: Voice): number
	return if voice.fadingOut then remixOutCurve(voice.level) else remixInCurve(voice.level)
end

function AudioMixer.isSoundPlaying(voice: any): boolean
	if voice == nil then
		return false
	end
	if type(voice) == "table" then
		if type(voice.startedAt) == "number" and (nowFn() - voice.startedAt) < 1.0 then
			return true
		end
		if voice.soundObj ~= nil then
			local ok, playing = pcall(function()
				return voice.soundObj.IsPlaying
			end)
			if ok and type(playing) == "boolean" then
				return playing
			end
		end
		if type(voice.id) == "number" and type(orion) == "table" and type(orion.audio) == "table" and type(orion.audio.isPlaying) == "function" then
			local ok, playing = pcall(function()
				return orion.audio.isPlaying(voice.id)
			end)
			return ok and playing == true
		end
	end
	return false
end

local function isValidSoundId(soundId: any): boolean
	return type(soundId) == "number" and soundId > 0
end

local function buildAssetCandidates(rawPath: string): { string }
	local clean = string.gsub(rawPath, "\\", "/")
	clean = string.gsub(clean, "^%./", "")
	clean = string.gsub(clean, "^/+", "")

	local candidates: { string } = {}
	local seen: { [string]: boolean } = {}

	local function push(p: string?)
		if type(p) == "string" and p ~= "" and not seen[p] then
			seen[p] = true
			table.insert(candidates, p)
		end
	end

	push(resolvedPathCache[rawPath])
	if string.sub(clean, 1, 7) == "assets/" then
		push(clean)
		push(string.sub(clean, 8))
	else
		push(clean)
		push("assets/" .. clean)
	end
	return candidates
end

function AudioMixer.stopVoice(voice: Voice)
	if voice.soundObj ~= nil then
		pcall(function()
			voice.soundObj:Stop()
		end)
	end

	for i, item in ipairs(voices) do
		if item == voice then
			table.remove(voices, i)
			break
		end
	end

	if currentVoice == voice then
		currentVoice = nil
	end
end

function AudioMixer.stopAllVoices()
	for i = #voices, 1, -1 do
		local voice = voices[i]
		if voice.soundObj ~= nil then
			pcall(function()
				voice.soundObj:Stop()
			end)
		end
		table.remove(voices, i)
	end
	currentVoice = nil
end

function AudioMixer.fadeOutAll(fadeSeconds: number)
	local now = nowFn()
	for _, voice in ipairs(voices) do
		voice.fadingOut = true
		voice.fadeDuration = math.max(0.25, fadeSeconds)
		voice.lastUpdateTime = now
	end
	currentVoice = nil
end

function AudioMixer.updateVoices(dtHint: number?)
	local targetMaster = AudioMixer.getTargetMasterVolume()
	local stepDt = math.max(dtHint or 0.016, 0.016)
	local now = nowFn()
	local rampSpeed = (now < stingerDuckUntil) and 6.0 or 1.8
	smoothedMasterVolume += (targetMaster - smoothedMasterVolume) * math.min(1, stepDt * rampSpeed)
	if math.abs(targetMaster - smoothedMasterVolume) < 0.002 then
		smoothedMasterVolume = targetMaster
	end

	if #voices == 0 then
		return
	end

	local i = 1
	while i <= #voices do
		local voice = voices[i]
		local dt = now - voice.lastUpdateTime
		voice.lastUpdateTime = now

		if dt > 0 then
			local duration = math.max(0.15, voice.fadeDuration)
			local step = math.min(dt, 0.25) / duration
			if voice.fadingOut then
				voice.level = math.max(0, voice.level - step)
			elseif voice.level < 1 then
				voice.level = math.min(1, voice.level + step)
			end
		end

		if voice.fadingOut and voice.level <= 0 then
			AudioMixer.stopVoice(voice)
		else
			i += 1
		end
	end

	if #voices == 0 then
		return
	end

	local rawMixes: { number } = {}
	local sumSq = 0
	for idx, voice in ipairs(voices) do
		local raw = voice.gain * getVoiceCurve(voice)
		rawMixes[idx] = raw
		sumSq += raw * raw
	end

	local headroom = sumSq > 1.0 and (1.0 / math.sqrt(sumSq)) or 1.0
	for idx, voice in ipairs(voices) do
		local vol = clamp(smoothedMasterVolume * rawMixes[idx] * headroom, 0, 1)
		if math.abs(vol - voice.lastAppliedVolume) >= 0.002 then
			voice.lastAppliedVolume = vol
			if voice.soundObj ~= nil then
				pcall(function()
					voice.soundObj:SetVolume(vol)
				end)
			end
		end
	end
end

function AudioMixer.updateMuffle(dtHint: number?)
	local target = 0.0
	if vanillaOverrideActive then
		target = 0.0
	elseif isMenuOpenFn() then
		target = 0.95
	else
		local ctx = getContextFn()
		if ctx == "underwater" then
			target = 0.75
		elseif ctx == "cave" or ctx == "derelict" then
			target = 0.15
		elseif ctx == "menu" then
			target = 0.55
		elseif ctx == "freighter" or ctx == "anomaly" then
			target = 0.72
		elseif ctx == "space_station" then
			target = 0.60
		elseif ctx == "base_interior" then
			target = 0.55
		end
		if isInsideBaseFn() then
			target = math.max(target, 0.55)
		end
	end

	local dt = math.max(dtHint or 0.016, 0.016)
	local muffleSpeed = isMenuOpenFn() and 3.5 or 1.8
	currentMuffle += (target - currentMuffle) * math.min(1, dt * muffleSpeed)
	if math.abs(target - currentMuffle) < 0.003 then
		currentMuffle = target
	end

	if math.abs(currentMuffle - lastAppliedMuffle) >= 0.008 or (target == 0 and lastAppliedMuffle > 0 and currentMuffle == 0) then
		lastAppliedMuffle = currentMuffle
		pcall(function()
			SoundService.Muffle = clamp(currentMuffle, 0, 1)
		end)
	end
end

function AudioMixer.resumeVoiceIfFading(trackPath: string, fadeInSeconds: number): boolean
	local targetVoice: Voice? = nil
	for _, voice in ipairs(voices) do
		if voice.path == trackPath and AudioMixer.isSoundPlaying(voice) then
			targetVoice = voice
			break
		end
	end
	if not targetVoice then
		return false
	end

	local now = nowFn()
	local fadeOutSeconds = math.max(fadeInSeconds * Config.FADEOUT_TAIL_MULT, fadeInSeconds + 1.0)
	for _, voice in ipairs(voices) do
		if voice == targetVoice then
			voice.fadingOut = false
			voice.fadeDuration = math.max(0.25, fadeInSeconds)
			voice.lastUpdateTime = now
		else
			voice.fadingOut = true
			voice.fadeDuration = fadeOutSeconds
			voice.lastUpdateTime = now
		end
	end

	currentVoice = targetVoice
	Logger.info(string.format("Crossfade resume (in=%.1fs/out=%.1fs): %s", fadeInSeconds, fadeOutSeconds, targetVoice.assetPath))
	return true
end

function AudioMixer.playTrack(track: TrackPicker.TrackEntry, context: string, fadeInSeconds: number, unloaded: boolean): boolean
	if unloaded then
		return false
	end

	if AudioMixer.resumeVoiceIfFading(track.path, fadeInSeconds) then
		return true
	end

	local initialLevel = fadeInSeconds > 0.15 and 0.02 or 1.0
	local initialVolume = clamp(smoothedMasterVolume * track.gain * remixInCurve(initialLevel), 0, 1)
	local candidates = buildAssetCandidates(track.path)

	local startedObj: any = nil
	local startedId: number? = nil
	local startedPath: string? = nil

	for _, assetPath in ipairs(candidates) do
		local ok, soundObj = pcall(function()
			return SoundService:PlayAsset(assetPath, initialVolume, false)
		end)
		if ok and type(soundObj) == "table" and isValidSoundId(soundObj.SoundId) then
			startedObj = soundObj
			startedId = soundObj.SoundId :: number
			startedPath = assetPath
			resolvedPathCache[track.path] = assetPath
			break
		end
	end

	if not startedId or not startedPath or not startedObj then
		TrackPicker.markFailed(track.path)
		Logger.error("Failed to play asset: " .. track.path)
		return false
	end

	local now = nowFn()
	local fadeOutSeconds = math.max(fadeInSeconds * Config.FADEOUT_TAIL_MULT, fadeInSeconds + 1.0)
	for _, existing in ipairs(voices) do
		existing.fadingOut = true
		existing.fadeDuration = fadeOutSeconds
		existing.lastUpdateTime = now
	end

	local newVoice: Voice = {
		id = startedId,
		soundObj = startedObj,
		path = track.path,
		assetPath = startedPath,
		gain = track.gain,
		level = initialLevel,
		fadingOut = false,
		fadeDuration = fadeInSeconds,
		lastAppliedVolume = initialVolume,
		startedAt = now,
		lastUpdateTime = now,
	}

	table.insert(voices, newVoice)
	currentVoice = newVoice
	TrackPicker.recordPlayed(track.path)

	Logger.info(string.format(
		"Crossfade (%s, in=%.1fs/out=%.1fs): %s [id=%d, nmsVol=%d%%]",
		context,
		fadeInSeconds,
		fadeOutSeconds,
		startedPath,
		startedId,
		math.floor(nmsMusicVolume * 100 + 0.5)
	))
	return true
end

function AudioMixer.stopStinger()
	if activeStingerObj ~= nil then
		pcall(function()
			activeStingerObj:Stop()
		end)
		activeStingerObj = nil
	end
	stingerDuckUntil = -1
end

function AudioMixer.playStinger(eventKey: string, assetRelPath: string, duckSeconds: number, cooldownSeconds: number, unloaded: boolean)
	if unloaded or isModMuted or nmsMusicVolume <= 0.01 then
		return
	end
	local now = nowFn()
	local nextAllowed = stingerCooldowns[eventKey] or 0
	if now < nextAllowed then
		return
	end
	stingerCooldowns[eventKey] = now + cooldownSeconds

	AudioMixer.stopStinger()
	local vol = clamp(nmsMusicVolume * 0.95, 0, 1)
	for _, candidate in ipairs(buildAssetCandidates(assetRelPath)) do
		local ok, soundObj = pcall(function()
			return SoundService:PlayAsset(candidate, vol, false)
		end)
		if ok and type(soundObj) == "table" and isValidSoundId(soundObj.SoundId) then
			activeStingerObj = soundObj
			resolvedPathCache[assetRelPath] = candidate
			stingerDuckUntil = now + duckSeconds
			Logger.info(string.format("[STINGER] %s -> %s", eventKey, candidate))
			return
		end
	end
end

return AudioMixer
