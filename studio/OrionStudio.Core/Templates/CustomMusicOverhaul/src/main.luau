--!strict
-- Star Wars Dynamic Music entry point

local nms = require("@orion/v1")
local SoundService = nms:GetService("SoundService")
local World = nms:GetService("World")
local Environment = nms:GetService("Environment")
local HudService = nms:GetService("HudService")
local InputService = nms:GetService("InputService")
local SaveService = nms:GetService("SaveService")
local RunService = nms:GetService("RunService")
local GameGlobals = nms:GetService("GameGlobals")

local Config = require("./config")
local Logger = require("./logger")
local TrackPicker = require("./track_picker")
local AudioMixer = require("./audio_mixer")
local Sensors = require("./sensors")
local Overlay = require("./overlay")

local Mod = {}

local booted = false
local unloaded = false

local currentContext = ""
local candidateContext = ""
local candidateSince = 0
local lastContextSwitchTime = -999
local nextCalmTrackAt = -1
local consecutiveRapidSwitches = 0
local switchesSincePause = 0
local nextPauseSwitchTarget = 4
local underwaterKeptPlanetTrack = false

type SavedContextTrack = {
	track: TrackPicker.TrackEntry,
	matchedContext: string,
	savedAt: number,
}
local lastTrackByContext: { [string]: SavedContextTrack } = {}
local CONTEXT_RESUME_MAX_AGE = 600.0

local currentTime = 0
local lastClockSample: number? = nil
local lastDirectorTickTime = -1
local lastMuteCheckTime = -999
local lastVolumePollTime = -999
local stormBoostUntil = -1

-- Stinger tracking
local visitedPlanets: { [string]: boolean } = {}
local lastCombatStartTime = -1
local lastSeenPlanet = ""
local lastMissionComplete = false

local function getTime(): number
	return currentTime
end

local function sampleClock(): number?
	if type(os) == "table" and type((os :: any).clock) == "function" then
		local ok, value = pcall((os :: any).clock)
		if ok and type(value) == "number" then
			return value
		end
	end
	return nil
end

local function advanceClock(dtHint: number?): number
	local clk = sampleClock()
	if clk ~= nil then
		if lastClockSample == nil then
			lastClockSample = clk
		end
		local delta = clk - (lastClockSample :: number)
		lastClockSample = clk
		if delta > 0 then
			local clamped = math.min(delta, 0.5)
			currentTime += clamped
			return clamped
		end
	end

	if type(dtHint) == "number" and dtHint > 0 then
		local clamped = math.min(dtHint, 0.5)
		currentTime += clamped
		return clamped
	end

	return 0
end

local function isSpaceContext(ctx: string): boolean
	return ctx == "ship_space" or ctx == "space_station" or ctx == "anomaly" or ctx == "freighter" or ctx == "derelict"
end

local function isCalmContext(ctx: string): boolean
	return string.sub(ctx, 1, 7) == "planet_"
		or string.sub(ctx, 1, 11) == "settlement_"
		or ctx == "settlement"
		or ctx == "cave"
		or ctx == "underwater"
		or ctx == "base_interior"
end

local function isPausableContext(ctx: string): boolean
	return ctx ~= ""
		and ctx ~= "menu"
		and ctx ~= "combat_ground"
		and ctx ~= "combat_space"
end

local function isBattleContext(ctx: string): boolean
	return ctx == "combat_ground" or ctx == "combat_space"
end

local function isPlanetArrivalContext(ctx: string): boolean
	return (string.sub(ctx, 1, 7) == "planet_" and ctx ~= "planet_storm")
		or string.sub(ctx, 1, 11) == "settlement_"
		or ctx == "settlement"
end
local function isPlanetSurfaceContext(ctx: string): boolean
	return string.sub(ctx, 1, 7) == "planet_"
		or string.sub(ctx, 1, 11) == "settlement_"
		or ctx == "settlement"
		or ctx == "base_interior"
		or ctx == "cave"
end

local function getCrossfadeInDuration(fromContext: string, toContext: string): number
	if toContext == "combat_ground" or toContext == "combat_space" then
		return Config.CROSSFADE_URGENT_IN
	end
	if fromContext == "" then
		return 2.00
	end
	if fromContext == "menu" and toContext ~= "menu" then
		return Config.CROSSFADE_CINEMATIC_IN
	end
	if isSpaceContext(fromContext) ~= isSpaceContext(toContext) then
		return Config.CROSSFADE_CINEMATIC_IN
	end
	if fromContext == toContext then
		return Config.CROSSFADE_AMBIENT_IN
	end
	return Config.CROSSFADE_CONTEXT_IN
end

local function getConfirmDelay(fromCtx: string, toCtx: string): number
	if fromCtx == "" then
		return 0
	end
	if toCtx == "combat_ground" or toCtx == "combat_space" then
		return 1.20
	end
	if toCtx == "menu" then
		return 0.40
	end
	if toCtx == "cave" or toCtx == "underwater" or toCtx == "base_interior" then
		return 0.30
	end
	if string.sub(toCtx, 1, 11) == "ship_planet" or toCtx == "ship_space" then
		return 0.55
	end
	if (fromCtx == "cave" or fromCtx == "underwater" or fromCtx == "base_interior"
		or fromCtx == "combat_ground" or fromCtx == "combat_space")
		and string.sub(toCtx, 1, 7) == "planet_"
	then
		return 1.85
	end
	return 0.85
end

local function isUrgentTransition(fromCtx: string, toCtx: string): boolean
	if fromCtx == "" or toCtx == "menu" then
		return true
	end
	if toCtx == "combat_ground" or toCtx == "combat_space" then
		return true
	end
	if toCtx == "cave" or fromCtx == "cave" or toCtx == "underwater" or fromCtx == "underwater" then
		return true
	end
	if toCtx == "space_station" or toCtx == "anomaly" or toCtx == "freighter" or toCtx == "derelict" then
		return true
	end
	return isSpaceContext(fromCtx) ~= isSpaceContext(toCtx)
end

local function randomSilenceDuration(): number
	return Config.SILENCE_MIN_SEC + math.random() * (Config.SILENCE_MAX_SEC - Config.SILENCE_MIN_SEC)
end

local function randomLongSilenceDuration(): number
	return Config.LONG_SILENCE_MIN_SEC + math.random() * (Config.LONG_SILENCE_MAX_SEC - Config.LONG_SILENCE_MIN_SEC)
end

local function shouldSilenceOnArrival(prevCtx: string, nextCtx: string): (boolean, string)
	if nextCtx == "ship_space" and prevCtx ~= "ship_space" then
		if math.random() >= Config.SPACE_ENTRY_MUSIC_CHANCE then
			return true, "deep space quiet (70%)"
		end
	elseif isPlanetArrivalContext(nextCtx) and not isPlanetSurfaceContext(prevCtx) then
		if math.random() >= Config.PLANET_ENTRY_MUSIC_CHANCE then
			return true, "planet quiet arrival (60%)"
		end
	end
	return false, ""
end

local function nextRandomPauseTarget(): number
	return math.random(Config.PAUSE_SWITCHES_MIN, Config.PAUSE_SWITCHES_MAX)
end

local function recordSwitchAndShouldPause(prevCtx: string): (boolean, string)
	if prevCtx == "" or prevCtx == "menu" or prevCtx == "combat_ground" or prevCtx == "combat_space" then
		consecutiveRapidSwitches = 0
		return false, ""
	end

	local elapsed = currentTime - lastContextSwitchTime
	if elapsed <= Config.RAPID_SWITCH_INTERVAL_SEC then
		consecutiveRapidSwitches += 1
	else
		consecutiveRapidSwitches = 0
	end

	switchesSincePause += 1

	if consecutiveRapidSwitches >= Config.SILENCE_RAPID_SWITCH_THRESHOLD then
		return true, string.format("%d rapid switches in a row", consecutiveRapidSwitches)
	end

	if switchesSincePause >= nextPauseSwitchTarget then
		return true, string.format("random pause after %d switches", switchesSincePause)
	end

	return false, ""
end

local function enterSilence(durationSec: number, reason: string, targetContext: string)
	nextCalmTrackAt = currentTime + durationSec
	currentContext = targetContext
	candidateContext = targetContext
	lastContextSwitchTime = currentTime
	consecutiveRapidSwitches = 0
	switchesSincePause = 0
	nextPauseSwitchTarget = nextRandomPauseTarget()
	underwaterKeptPlanetTrack = false
	AudioMixer.fadeOutAll(Config.CROSSFADE_AMBIENT_IN)
	Logger.info(string.format("Silence break (%.0fs, %s) in %s", durationSec, reason, targetContext))
end

local function startContextTrack(context: string, customFade: number?): boolean
	local prevContext = currentContext
	if prevContext ~= "" and prevContext ~= context and lastTrackByContext[prevContext] ~= nil then
		lastTrackByContext[prevContext].savedAt = currentTime
	end

	local track: TrackPicker.TrackEntry? = nil
	local matchedContext = context
	local saved = lastTrackByContext[context]
	if saved ~= nil and (currentTime - saved.savedAt) <= CONTEXT_RESUME_MAX_AGE then
		track = saved.track
		matchedContext = saved.matchedContext
	else
		track, matchedContext = TrackPicker.choose(context)
	end

	if not track then
		Logger.warn("No playable track found for context: " .. context)
		return false
	end

	local fadeIn = customFade or getCrossfadeInDuration(prevContext, context)

	currentContext = context
	candidateContext = context
	lastContextSwitchTime = currentTime
	nextCalmTrackAt = -1
	underwaterKeptPlanetTrack = false

	local ok = AudioMixer.playTrack(track, matchedContext, fadeIn, unloaded)
	if not ok then
		lastTrackByContext[context] = nil
		local retry, retryCtx = TrackPicker.choose(context)
		if retry and retry.path ~= track.path then
			track = retry
			matchedContext = retryCtx
			ok = AudioMixer.playTrack(retry, retryCtx, fadeIn, unloaded)
		end
	end

	if ok and track then
		lastTrackByContext[context] = {
			track = track,
			matchedContext = matchedContext,
			savedAt = currentTime,
		}
	end

	return ok
end

local function skipTrack()
	if currentContext == "" then
		return
	end
	Logger.info("Skipping track (" .. currentContext .. ")")
	lastTrackByContext[currentContext] = nil
	startContextTrack(currentContext, 1.5)
end

local function toggleMute()
	local muted = AudioMixer.toggleMute()
	Logger.notify("NMS Music Overhaul", if muted then "Mod Muted" else "Mod Unmuted", 2.5, "info")
end

local function toggleVanilla()
	local vanillaOn = AudioMixer.toggleVanillaMode()
	Logger.notify("NMS Music Overhaul", if vanillaOn then "Vanilla Music ON (Mod Muted)" else "Mod Music ON (Vanilla Muted)", 3.0, "info")
end

local function checkGameplayStingers(detectedContext: string)
	local okW, world = pcall(function()
		return World:GetInfo()
	end)
	if okW and type(world) == "table" and type(world.currentPlanet) == "string" and world.currentPlanet ~= "" then
		local planetName = world.currentPlanet
		if planetName ~= lastSeenPlanet then
			lastSeenPlanet = planetName
			if not visitedPlanets[planetName] then
				visitedPlanets[planetName] = true
				if detectedContext == "planet_cold" or detectedContext == "ship_planet_cold" then
					AudioMixer.playStinger("planet_discovery_cold", "stingers/TSS_Sting_Hoth_Discovery.ogg", 6.0, 25.0, unloaded)
				else
					AudioMixer.playStinger("planet_discovery", "stingers/TSS_Sting_NewLocation.ogg", 5.5, 25.0, unloaded)
				end
			end
		end
	end

	-- Ready for SaveService:GetActiveMission() once mission pointers are hooked in OrionCore
	local okM, mission = pcall(function()
		return SaveService:GetActiveMission()
	end)
	if okM and type(mission) == "table" and mission.valid == true then
		local completed = mission.completed == true
		if completed and not lastMissionComplete then
			AudioMixer.playStinger("mission_complete", "stingers/TSS_Sting_Quest_Complete.ogg", 5.5, 15.0, unloaded)
		end
		lastMissionComplete = completed
	end
end

local function handleTransitionStinger(fromCtx: string, toCtx: string)
	if toCtx == "combat_ground" or toCtx == "combat_space" then
		lastCombatStartTime = currentTime
	elseif (fromCtx == "combat_ground" or fromCtx == "combat_space") and toCtx ~= "combat_ground" and toCtx ~= "combat_space" then
		if lastCombatStartTime > 0 and (currentTime - lastCombatStartTime) >= 4.0 then
			AudioMixer.playStinger("combat_victory", "stingers/TSS_Sting_EndOfLevel.ogg", 6.5, 20.0, unloaded)
		end
	elseif (toCtx == "planet_storm" or toCtx == "ship_planet_storm") and fromCtx ~= "planet_storm" and fromCtx ~= "ship_planet_storm" then
		AudioMixer.playStinger("storm_onset", "stingers/TSS_Sting_Storm_Impact.ogg", 4.0, 30.0, unloaded)
	elseif toCtx == "anomaly" and fromCtx ~= "anomaly" then
		AudioMixer.playStinger("anomaly_arrival", "stingers/TSS_Sting_Anomaly_Force.ogg", 5.5, 30.0, unloaded)
	elseif (toCtx == "space_station" or toCtx == "freighter") and fromCtx == "ship_space" then
		AudioMixer.playStinger("station_dock", "stingers/TSS_Sting_Smuggler_Dock.ogg", 5.5, 30.0, unloaded)
	end
end

local function updateDirector()
	if unloaded or not booted then
		return
	end

	lastDirectorTickTime = currentTime

	if (currentTime - lastMuteCheckTime) >= Config.MUTE_ENFORCE_INTERVAL then
		lastMuteCheckTime = currentTime
		AudioMixer.enforceVanillaMute()
	end

	if (currentTime - lastVolumePollTime) >= Config.VOLUME_POLL_INTERVAL then
		lastVolumePollTime = currentTime
		AudioMixer.pollNmsVolume()
	end

	local activeVoice = AudioMixer.getCurrentVoice()

	-- Keep music playing softly while ESC/Inventory menu is open in-game
	if Sensors.isInGameMenuOpen(currentContext) then
		if activeVoice ~= nil and not AudioMixer.isSoundPlaying(activeVoice) then
			AudioMixer.stopVoice(activeVoice)
			startContextTrack(currentContext, Config.CROSSFADE_AMBIENT_IN)
		end
		Logger.flush(false)
		return
	end

	local detectedContext = Sensors.getGameCategory(currentContext)

	-- Main menu / loading screen: stay on the Star Wars Main Theme
	if not detectedContext then
		if currentContext ~= "menu" then
			candidateContext = ""
			Logger.info("Main Menu (" .. Sensors.getSummary() .. ")")
			startContextTrack("menu", 1.2)
		elseif activeVoice ~= nil and not AudioMixer.isSoundPlaying(activeVoice) then
			AudioMixer.stopVoice(activeVoice)
			startContextTrack("menu", 2.0)
		elseif activeVoice == nil and AudioMixer.getVoiceCount() == 0 then
			startContextTrack("menu", 1.2)
		end
		Logger.flush(false)
		return
	end

	-- First track after loading a save (or resuming after calm pause / silence break)
	if activeVoice == nil then
		if currentContext == "" or currentContext == "menu" then
			Logger.info("Save loaded (" .. detectedContext .. " | " .. Sensors.getSummary() .. ")")
			local okW, world = pcall(function()
				return World:GetInfo()
			end)
			if okW and type(world) == "table" and type(world.currentPlanet) == "string" and world.currentPlanet ~= "" then
				lastSeenPlanet = world.currentPlanet
				visitedPlanets[world.currentPlanet] = true
			end
			local silenceOnLoad, loadReason = shouldSilenceOnArrival(currentContext, detectedContext)
			if silenceOnLoad then
				enterSilence(randomLongSilenceDuration(), loadReason, detectedContext)
			else
				startContextTrack(detectedContext, Config.CROSSFADE_CINEMATIC_IN)
			end
			Logger.flush(false)
			return
		elseif nextCalmTrackAt > 0 and currentTime < nextCalmTrackAt then
			-- Combat and storms always interrupt silence immediately
			if isBattleContext(detectedContext) or detectedContext == "planet_storm" then
				nextCalmTrackAt = -1
				startContextTrack(detectedContext, if isBattleContext(detectedContext) then Config.CROSSFADE_URGENT_IN else nil)
				Logger.flush(false)
				return
			end
			-- Apply context hysteresis during silence so 1-tick sensor flickers never cancel silence
			if detectedContext ~= candidateContext then
				candidateContext = detectedContext
				candidateSince = currentTime
			end
			if detectedContext ~= currentContext and (currentTime - candidateSince) >= getConfirmDelay(currentContext, detectedContext) then
				local shouldSilence, reason = shouldSilenceOnArrival(currentContext, detectedContext)
				if shouldSilence then
					enterSilence(randomLongSilenceDuration(), reason, detectedContext)
					Logger.flush(false)
					return
				end
				local samePlanetArea = (isPlanetSurfaceContext(currentContext) or currentContext == "underwater")
					and (isPlanetSurfaceContext(detectedContext) or detectedContext == "underwater")
				if currentContext == "ship_space" or not samePlanetArea then
					nextCalmTrackAt = -1
					startContextTrack(detectedContext, nil)
					Logger.flush(false)
					return
				end
				currentContext = detectedContext
			end
			Logger.flush(false)
			return
		else
			nextCalmTrackAt = -1
			startContextTrack(detectedContext, Config.CROSSFADE_AMBIENT_IN)
			Logger.flush(false)
			return
		end
	end

	-- Track finished naturally
	if activeVoice ~= nil and not AudioMixer.isSoundPlaying(activeVoice) then
		AudioMixer.stopVoice(activeVoice)
		underwaterKeptPlanetTrack = false
		lastTrackByContext[currentContext] = nil
		lastTrackByContext[detectedContext] = nil
		if not isBattleContext(detectedContext) and detectedContext ~= "menu" then
			if math.random() < Config.SILENCE_AFTER_TRACK_CHANCE then
				local pauseSec = randomLongSilenceDuration()
				Logger.info(string.format("Track ended. Quiet break %.0fs (%s).", pauseSec, detectedContext))
				nextCalmTrackAt = currentTime + pauseSec
			elseif isCalmContext(detectedContext) then
				local pauseSec = Config.CALM_BREATH_MIN + math.random() * (Config.CALM_BREATH_MAX - Config.CALM_BREATH_MIN)
				Logger.info(string.format("Track ended. Breathing %.1fs (%s).", pauseSec, detectedContext))
				nextCalmTrackAt = currentTime + pauseSec
			else
				startContextTrack(detectedContext, Config.CROSSFADE_AMBIENT_IN)
			end
		else
			startContextTrack(detectedContext, Config.CROSSFADE_AMBIENT_IN)
		end
		Logger.flush(false)
		return
	end

	-- Context hysteresis
	if detectedContext ~= candidateContext then
		candidateContext = detectedContext
		candidateSince = currentTime
	end

	if detectedContext ~= currentContext then
		local confirmDelay = getConfirmDelay(currentContext, detectedContext)
		if (currentTime - candidateSince) >= confirmDelay then
			if isUrgentTransition(currentContext, detectedContext) or (currentTime - lastContextSwitchTime) >= Config.MIN_NON_URGENT_SWITCH then
				local prevCtx = currentContext
				Logger.info(string.format("Context: %s -> %s (%s)", prevCtx, detectedContext, Sensors.getSummary()))
				local silenceOnArrival, arrivalReason = shouldSilenceOnArrival(prevCtx, detectedContext)
				if silenceOnArrival then
					handleTransitionStinger(prevCtx, detectedContext)
					enterSilence(randomLongSilenceDuration(), arrivalReason, detectedContext)
				elseif detectedContext == "underwater" and isPlanetSurfaceContext(prevCtx) then
					underwaterKeptPlanetTrack = true
					currentContext = detectedContext
					candidateContext = detectedContext
					Logger.info("Keeping planet track with underwater muffle until next track.")
				elseif prevCtx == "underwater" and underwaterKeptPlanetTrack and isPlanetSurfaceContext(detectedContext) then
					underwaterKeptPlanetTrack = false
					currentContext = detectedContext
					candidateContext = detectedContext
					Logger.info("Surfaced with planet track still playing; restoring clarity.")
				elseif isPausableContext(detectedContext) then
					local shouldPause, pauseReason = recordSwitchAndShouldPause(prevCtx)
					if shouldPause then
						enterSilence(randomSilenceDuration(), pauseReason, detectedContext)
					else
						handleTransitionStinger(prevCtx, detectedContext)
						startContextTrack(detectedContext, nil)
					end
				else
					handleTransitionStinger(prevCtx, detectedContext)
					startContextTrack(detectedContext, nil)
				end
			end
		end
	end

	checkGameplayStingers(detectedContext)
	Logger.flush(false)
end

function Mod.onBoot()
	if booted then
		return
	end
	booted = true
	unloaded = false
	math.randomseed(os.time())
	nextPauseSwitchTarget = nextRandomPauseTarget()

	Logger.init(SaveService, HudService, getTime, function()
		local v = AudioMixer.getCurrentVoice()
		local vol, src = AudioMixer.getNmsVolume()
		return {
			context = currentContext,
			candidate = candidateContext,
			activeTrack = if v then v.path else "",
			soundId = if v then v.id else -1,
			activeVoices = AudioMixer.getVoiceCount(),
			nmsMusicVolume = math.floor(vol * 100 + 0.5),
			nmsVolumeSource = src,
			vanillaMuted = AudioMixer.isVanillaMuted(),
			modMuted = AudioMixer.isModMuted(),
			sensors = Sensors.getSummary(),
		}
	end)

	Sensors.init(nms, getTime)

	AudioMixer.init(
		SoundService,
		GameGlobals,
		getTime,
		function() return currentContext end,
		function() return Sensors.isInGameMenuOpen(currentContext) end,
		Sensors.isInsideBase,
		function() return stormBoostUntil end
	)

	Overlay.init(nms, HudService, InputService, getTime, function()
		local v = AudioMixer.getCurrentVoice()
		local vol, src = AudioMixer.getNmsVolume()
		return {
			context = currentContext,
			voices = AudioMixer.getVoiceCount(),
			modMuted = AudioMixer.isModMuted(),
			vanillaMuted = AudioMixer.isVanillaMuted(),
			nmsVol = vol,
			nmsVolSource = src,
			sensors = Sensors.getSummary(),
			trackPath = if v then v.assetPath else nil,
		}
	end)

	Logger.info("Booting NMS Music Overhaul...")
	AudioMixer.enforceVanillaMute()
	AudioMixer.pollNmsVolume()
	AudioMixer.syncSmoothedMaster()

	TrackPicker.init(SaveService)
	if not TrackPicker.load() then
		Logger.notify("NMS Music Overhaul", "No audio tracks found in assets/tracks", 5.0, "warning")
		Logger.flush(true)
		return
	end

	Overlay.registerHotkeys({
		skip = skipTrack,
		mute = toggleMute,
		vanilla = toggleVanilla,
		playTrack = function(track: TrackPicker.TrackEntry, category: string)
			nextCalmTrackAt = -1
			AudioMixer.playTrack(track, category, 1.5, unloaded)
		end,
		rescan = function()
			TrackPicker.load()
			Logger.notify("NMS Music Overhaul", string.format("Reloaded %d tracks", TrackPicker.getTotalTrackCount()), 2.5, "info")
		end,
		onTrackToggled = function(path: string, disabled: boolean)
			if disabled then
				local v = AudioMixer.getCurrentVoice()
				if v and v.path == path then
					skipTrack()
				end
			end
		end,
	})

	pcall(function()
		Environment.StormChanged:Connect(function(active: boolean)
			stormBoostUntil = if active then (currentTime + 6.0) else -1
		end)
	end)

	RunService.Heartbeat:Connect(function(dt: number)
		local stepDt = advanceClock(dt)
		AudioMixer.updateVoices(stepDt)
		AudioMixer.updateMuffle(stepDt)
		Overlay.pollFallbackHotkeys()

		if (currentTime - lastDirectorTickTime) >= Config.DIRECTOR_INTERVAL then
			Logger.safeCall("Director tick", updateDirector)
		end

		Overlay.step()
	end)

	Logger.info("Boot completed.")
	Logger.flush(true)
end

function Mod.onUnload()
	Logger.info("Unloading mod...")
	unloaded = true
	Overlay.hide()
	AudioMixer.stopStinger()
	AudioMixer.stopAllVoices()

	pcall(function()
		SoundService.Muffle = 0.0
		SoundService.MuteVanillaMusic = false
		SoundService:ResetAll()
	end)

	Logger.flush(true)
end

return Mod
