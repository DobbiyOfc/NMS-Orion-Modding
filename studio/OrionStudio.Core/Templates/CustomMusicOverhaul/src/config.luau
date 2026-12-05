--!strict
-- General settings, context names and fallback chains

local Config = {}

Config.MOD_NAME = "NMS Custom Music"

Config.DIRECTOR_INTERVAL = 0.35
Config.MUTE_ENFORCE_INTERVAL = 1.5
Config.VOLUME_POLL_INTERVAL = 0.25

Config.MASTER_GAIN_CEILING = 0.85
Config.NOTIFICATION_DURATION = 3.5

-- Crossfade timings (seconds)
Config.CROSSFADE_URGENT_IN = 2.50
Config.CROSSFADE_CONTEXT_IN = 3.00
Config.CROSSFADE_AMBIENT_IN = 5.00
Config.CROSSFADE_CINEMATIC_IN = 5.50
Config.FADEOUT_TAIL_MULT = 1.45

Config.MIN_NON_URGENT_SWITCH = 4.0
Config.MAX_LOG_ENTRIES = 80
Config.RECENT_HISTORY_MAX = 4
Config.CALM_BREATH_MIN = 3.0
Config.CALM_BREATH_MAX = 6.0

-- Atmospheric silence breaks (seconds)
Config.RAPID_SWITCH_INTERVAL_SEC = 25.0
Config.SILENCE_RAPID_SWITCH_THRESHOLD = 2
Config.PAUSE_SWITCHES_MIN = 3
Config.PAUSE_SWITCHES_MAX = 5
Config.SILENCE_AFTER_TRACK_CHANCE = 0.45
Config.SILENCE_MIN_SEC = 20.0
Config.SILENCE_MAX_SEC = 40.0
Config.SPACE_ENTRY_MUSIC_CHANCE = 0.30
Config.PLANET_ENTRY_MUSIC_CHANCE = 0.40
Config.LONG_SILENCE_MIN_SEC = 60.0
Config.LONG_SILENCE_MAX_SEC = 120.0

Config.LABELS = {
	menu = "Main Menu",
	planet_normal = "Planet",
	planet_toxic = "Toxic Planet",
	planet_radioactive = "Radioactive Planet",
	planet_hot = "Hot Planet",
	planet_cold = "Frozen Planet",
	planet_storm = "Planetary Storm",
	underwater = "Underwater",
	cave = "Cavern",
	base_interior = "Base Interior",
	ship_planet = "Atmospheric Flight",
	ship_planet_normal = "Atmospheric Flight",
	ship_planet_toxic = "Toxic Flight",
	ship_planet_radioactive = "Radioactive Flight",
	ship_planet_hot = "Desert Flight",
	ship_planet_cold = "Frozen Flight",
	ship_planet_storm = "Storm Flight",
	ship_space = "Deep Space",
	space_station = "Space Station",
	anomaly = "Space Anomaly",
	freighter = "Freighter",
	derelict = "Derelict Freighter",
	combat_ground = "Ground Combat",
	combat_space = "Space Combat",
	fun_easter_egg = "Cantina",
	settlement = "Settlement",
	settlement_normal = "Settlement",
	settlement_toxic = "Toxic Settlement",
	settlement_radioactive = "Radioactive Settlement",
	settlement_hot = "Desert Settlement",
	settlement_cold = "Frozen Settlement",
	settlement_storm = "Storm Settlement",
}

Config.FALLBACKS = {
	menu = { "menu", "planet_normal" },

	planet_normal = { "planet_normal" },
	planet_toxic = { "planet_toxic", "planet_normal" },
	planet_radioactive = { "planet_radioactive", "planet_normal" },
	planet_hot = { "planet_hot", "planet_normal" },
	planet_cold = { "planet_cold", "planet_normal" },
	planet_storm = { "planet_storm", "combat_ground", "planet_normal" },

	underwater = { "underwater", "planet_normal" },
	cave = { "cave", "planet_normal" },
	base_interior = { "base_interior", "planet_normal" },

	ship_planet = { "ship_planet", "ship_planet_normal", "planet_normal" },
	ship_planet_normal = { "ship_planet_normal", "ship_planet", "planet_normal" },
	ship_planet_toxic = { "ship_planet_toxic", "ship_planet", "planet_toxic", "planet_normal" },
	ship_planet_radioactive = { "ship_planet_radioactive", "ship_planet", "planet_radioactive", "planet_normal" },
	ship_planet_hot = { "ship_planet_hot", "ship_planet", "planet_hot", "planet_normal" },
	ship_planet_cold = { "ship_planet_cold", "ship_planet", "planet_cold", "planet_normal" },
	ship_planet_storm = { "ship_planet_storm", "ship_planet", "planet_storm", "planet_normal" },

	ship_space = { "ship_space" },
	space_station = { "space_station", "planet_normal" },
	anomaly = { "anomaly", "space_station", "planet_normal" },
	freighter = { "freighter", "space_station", "planet_normal" },
	derelict = { "derelict", "freighter", "planet_radioactive", "planet_normal" },

	combat_ground = { "combat_ground", "planet_storm", "planet_normal" },
	combat_space = { "combat_space", "ship_space" },

	fun_easter_egg = { "fun_easter_egg", "space_station", "planet_normal" },

	settlement = { "settlement", "settlement_normal", "base_interior", "planet_normal" },
	settlement_normal = { "settlement_normal", "settlement", "base_interior", "planet_normal" },
	settlement_toxic = { "settlement_toxic", "settlement", "planet_toxic", "planet_normal" },
	settlement_radioactive = { "settlement_radioactive", "settlement", "planet_radioactive", "planet_normal" },
	settlement_hot = { "settlement_hot", "settlement", "planet_hot", "planet_normal" },
	settlement_cold = { "settlement_cold", "settlement", "planet_cold", "planet_normal" },
	settlement_storm = { "settlement_storm", "settlement", "planet_storm", "planet_normal" },
}

return Config
