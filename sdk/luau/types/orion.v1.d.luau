--!strict
-- ============================================================================
-- NMS Orion SDK — API v1 Type Definitions (@orion/v1)
-- Service-Oriented Modding API for No Man's Sky (Offline & Single-Player First)
-- ============================================================================

export type OrionConnection = {
	Connected: boolean,
	Disconnect: (self: OrionConnection) -> (),
}

export type OrionSignal<T...> = {
	Connect: (self: OrionSignal<T...>, callback: (T...) -> ()) -> OrionConnection,
	Once: (self: OrionSignal<T...>, callback: (T...) -> ()) -> OrionConnection,
	Fire: (self: OrionSignal<T...>, T...) -> (),
	DisconnectAll: (self: OrionSignal<T...>) -> (),
}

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

export type Color3 = {
	R: number,
	G: number,
	B: number,
	Lerp: (self: Color3, goal: Color3, alpha: number) -> Color3,
	ToRGBA: (self: Color3, alpha: number?) -> number,
}

export type TweenInfo = {
	Time: number,
	EasingStyle: string,
	EasingDirection: string,
	RepeatCount: number,
	Reverses: boolean,
	DelayTime: number,
}

export type Tween = {
	ClassName: "Tween",
	Target: any,
	TweenInfo: TweenInfo,
	Completed: OrionSignal<string>,
	Play: (self: Tween) -> (),
	Pause: (self: Tween) -> (),
	Cancel: (self: Tween) -> (),
}

export type ExosuitService = {
	ClassName: "Exosuit",
	Health: number,
	Shield: number,
	MovementState: string,
	WalkSpeed: number,
	RunSpeed: number,
	LowGWalkSpeed: number,
	LowGRunSpeed: number,
	SlowWalkSpeed: number,
	SwimSpeed: number,
	UnderwaterSwimSpeed: number,
	JetpackMaxSpeed: number,
	JetpackMaxUpSpeed: number,
	JetpackForce: number,
	JetpackUpForce: number,
	JetpackFillRate: number,
	JetpackMidairFillRate: number,
	SpaceJetpackMaxSpeed: number,
	RocketBootsEnabled: boolean,
	RocketBootsMaxSpeed: number,
	RocketBootsBoostForce: number,
	StaminaRate: number,
	StaminaRecoveryRate: number,
	MeleeDamageScale: number,
	MeleeBoostAirForce: number,
	MeleeSpeedBoost: number,
	MeleeCooldown: number,
	InteractRange: number,
	ShieldRechargeRate: number,
	HealthRechargeRate: number,
	MaxHealthPips: number,
	SetSpeedProfile: (self: ExosuitService, runSpeed: number, walkSpeed: number?, jetpackSpeed: number?, jetpackFill: number?) -> boolean,
	EnableInfiniteSprint: (self: ExosuitService, enabled: boolean) -> (),
	EnableInfiniteJetpack: (self: ExosuitService, enabled: boolean) -> (),
	GetPropertyChangedSignal: (self: ExosuitService, propName: string) -> OrionSignal<any>,
	ResetProperty: (self: ExosuitService, propName: string) -> boolean,
	ResetAll: (self: ExosuitService) -> number,
	ListProperties: (self: ExosuitService) -> { string },
}

export type StarshipService = {
	ClassName: "Starship",
	Health: number,
	Shield: number,
	State: any,
	HoverMaxSpeed: number,
	HoverMinSpeed: number,
	HoverTakeoffHeight: number,
	LandingMaxSpeed: number,
	PulseSpeed: number,
	PulseChargeTime: number,
	PulseFuelTime: number,
	CombatBoostMultiplier: number,
	BoostChargeRate: number,
	ShieldRechargeRate: number,
	TakeOffCost: number,
	LandingCost: number,
	TurnSpeed: number,
	DriftIntensity: number,
	AutoEjectOnLanding: boolean,
	WarpInRange: number,
	SetFuel: (self: StarshipService, systemName: string, amount: number) -> boolean,
	Summon: (self: StarshipService) -> boolean,
	GetInfo: (self: StarshipService) -> any,
	GetPropertyChangedSignal: (self: StarshipService, propName: string) -> OrionSignal<any>,
	ResetProperty: (self: StarshipService, propName: string) -> boolean,
	ResetAll: (self: StarshipService) -> number,
	ListProperties: (self: StarshipService) -> { string },
}

export type PlayerService = {
	ClassName: "Player",
	Exosuit: ExosuitService,
	Ship: StarshipService,
	Starship: StarshipService,
	Units: number,
	Nanites: number,
	Quicksilver: number,
	Location: string,
	IsOnPlanet: boolean,
	IsInSpace: boolean,
	IsInSpaceStation: boolean,
	IsInAnomaly: boolean,
	IsOnFreighter: boolean,
	InExocraft: boolean,
	InShipAtmosphere: boolean,
	GetPosition: (self: PlayerService) -> Vector3,
	GetVelocity: (self: PlayerService) -> Vector3,
	Teleport: (self: PlayerService, pos: Vector3) -> boolean,
	ApplyImpulse: (self: PlayerService, impulse: Vector3) -> boolean,
	GetMultiTool: (self: PlayerService) -> any,
	GetSnapshot: (self: PlayerService) -> any,
	GetCombat: (self: PlayerService) -> any,
	SetMultiToolAmmo: (self: PlayerService, ammo: number) -> boolean,
	AwardUnits: (self: PlayerService, amount: number) -> boolean,
	AwardNanites: (self: PlayerService, amount: number) -> boolean,
}

export type RunService = {
	ClassName: "RunService",
	Heartbeat: OrionSignal<number, number>,
	RenderStepped: OrionSignal<number, number>,
	Stepped: OrionSignal<number, number>,
	BindToRenderStep: (self: RunService, name: string, priority: number, fn: (dt: number) -> ()) -> (),
	UnbindFromRenderStep: (self: RunService, name: string) -> (),
	IsInWorld: (self: RunService) -> boolean,
	GetElapsedTime: (self: RunService) -> number,
}

export type HudService = {
	ClassName: "HudService",
	Cursor: any,
	MouseSensitivity: number,
	HudPopupScale: number,
	CreateScreen: (self: HudService, name: string, options: any?) -> any,
	SetOverlayVisible: (self: HudService, visible: boolean) -> (),
	BeginFrame: (self: HudService) -> (),
	DrawRect: (self: HudService, x: number, y: number, w: number, h: number, color: (Color3 | number)) -> (),
	DrawText: (self: HudService, x: number, y: number, text: string, color: (Color3 | number)?, scale: number?) -> (),
	EndFrame: (self: HudService) -> (),
	Notify: (self: HudService, title: string, body: string, style: string?, duration: number?) -> (),
	AddWaypoint: (self: HudService, id: string, label: string, pos: Vector3, color: (Color3 | number)?) -> boolean,
	RemoveWaypoint: (self: HudService, id: string) -> boolean,
	RegisterNguiLayer: (self: HudService, name: string, mbinPath: string) -> boolean,
	SetNguiVisible: (self: HudService, name: string, visible: boolean) -> (),
	SetNguiText: (self: HudService, layerName: string, elemId: string, text: string) -> (),
	ResetAll: (self: HudService) -> number,
}

export type ExocraftService = {
	ClassName: "Exocraft",
	BoostFuelRate: number,
	BoostSpeedMultiplier: number,
	JumpCooldown: number,
	MechJetpackMaxSpeed: number,
	MechTurnSpeed: number,
	MiningLaserDamage: number,
	MiningLaserRadius: number,
	GetPropertyChangedSignal: (self: ExocraftService, propName: string) -> OrionSignal<any>,
	ResetProperty: (self: ExocraftService, propName: string) -> boolean,
	ResetAll: (self: ExocraftService) -> number,
	ListProperties: (self: ExocraftService) -> { string },
}

export type WorldService = {
	ClassName: "World",
	Camera: any,
	GravityGun: any,
	Scanner: any,
	AggressiveSentinelProbability: number,
	DeadPlanetGravity: number,
	GasGiantGravity: number,
	ShipMiningMultiplier: number,
	InteractionTriggered: OrionSignal<any>,
	IsLoaded: (self: WorldService) -> boolean,
	GetInfo: (self: WorldService) -> any,
	GetFrontendState: (self: WorldService) -> number,
	GetActiveFrontendPage: (self: WorldService) -> string,
	Raycast: (self: WorldService, origin: Vector3, dir: Vector3, maxDist?: number) -> any,
	SpawnScene: (self: WorldService, scenePath: string, pos: Vector3, rotOrScale?: (Vector3 | number)) -> any,
	DespawnScene: (self: WorldService, id: any) -> boolean,
	ListEntities: (self: WorldService, kindFilter?: string, maxRange?: number) -> { any },
	GetNearbyEntities: (self: WorldService, filter?: string, radius?: number) -> { any },
	DamageEntity: (self: WorldService, entityId: any, amount: number) -> boolean,
	RegisterInteractToken: (self: WorldService, tag: string, token: string) -> (),
	ResetAll: (self: WorldService) -> number,
	ListProperties: (self: WorldService) -> { string },
}

export type EnvironmentService = {
	ClassName: "Environment",
	ClockTime: number,
	IsStorm: boolean,
	Temperature: number,
	Toxicity: number,
	Radiation: number,
	BiomeName: string,
	Contrast: number,
	Exposure: number,
	FogHeightMin: number,
	Gamma: number,
	MotionBlurShutterAngle: number,
	Saturation: number,
	SunRayExposure: number,
	WindEnabled: boolean,
	StormChanged: OrionSignal<boolean>,
	BiomeChanged: OrionSignal<string>,
	LocationChanged: OrionSignal<string>,
	SetStorm: (self: EnvironmentService, active: boolean, intensity?: number) -> boolean,
	ClearStorm: (self: EnvironmentService) -> boolean,
	SetFog: (self: EnvironmentService, density: number) -> boolean,
	GetTelemetry: (self: EnvironmentService) -> any,
	GetBiome: (self: EnvironmentService) -> any,
	FreezeTime: (self: EnvironmentService, frozen: boolean) -> boolean,
	ResetAll: (self: EnvironmentService) -> number,
	ListProperties: (self: EnvironmentService) -> { string },
}

export type InputService = {
	ClassName: "InputService",
	InputBegan: OrionSignal<any>,
	InputEnded: OrionSignal<any>,
	BindAction: (self: InputService, name: string, keyCode: any, fn: () -> ()) -> OrionConnection,
	BlockGameAction: (self: InputService, action: string, blocked: boolean) -> (),
	IsKeyDown: (self: InputService, keyCode: any) -> boolean,
	IsComboDown: (self: InputService, keys: { any }) -> boolean,
	GetGamepadState: (self: InputService, index?: number) -> any,
}

export type AudioAnalysis = {
	valid: boolean,
	durationMs: number,
	rms: number,
	peak: number,
	energy: number,
}

export type SoundService = {
	ClassName: "SoundService",
	PulseMusicEnabled: boolean,
	NativeMusicEvent: Signal<any>,
	PlayAsset: (self: SoundService, relPath: string, volume?: number, loop?: boolean, opts?: { stream: boolean?, bypassMuffle: boolean? }) -> any,
	PlayFromMemory: (self: SoundService, data: string, volume?: number, loop?: boolean) -> any,
	Play3D: (self: SoundService, relPath: string, pos: Vector3, volume?: number, loop?: boolean) -> any,
	Stop: (self: SoundService, soundId: any) -> (),
	SetVolume: (self: SoundService, soundId: any, volume: number) -> boolean,
	Fade: (self: SoundService, soundId: any, targetVolume: number, fadeMs?: number) -> boolean,
	SetPaused: (self: SoundService, soundId: any, paused: boolean) -> boolean,
	IsPlaying: (self: SoundService, soundId: any) -> boolean,
	GetPositionMs: (self: SoundService, soundId: any) -> number,
	GetDurationMs: (self: SoundService, soundId: any) -> number,
	SeekMs: (self: SoundService, soundId: any, ms: number) -> boolean,
	AnalyzeAsset: (self: SoundService, relPath: string) -> AudioAnalysis,
	GetWwiseRTPC: (self: SoundService, name: string) -> number?,
	GetWwiseState: (self: SoundService, group: string) -> number?,
	SetPosition3D: (self: SoundService, soundId: any, pos: Vector3) -> boolean,
	SetListener3D: (self: SoundService, pos: Vector3, fwd: Vector3) -> boolean,
	PlayNativeSFX: (self: SoundService, eventName: string, gameObjId?: number) -> any,
	MuteVanillaMusic: (self: SoundService, mute: boolean) -> boolean,
	SetMuffle: (self: SoundService, amount: number) -> boolean,
	GetAudioSettings: (self: SoundService) -> any,
	GetMusicVolume: (self: SoundService) -> number,
	ResetAll: (self: SoundService) -> number,
	ListProperties: (self: SoundService) -> { string },
}

export type TweenService = {
	ClassName: "TweenService",
	Create: (self: TweenService, target: any, info: TweenInfo, goals: { [string]: any }) -> Tween,
}

export type SaveService = {
	ClassName: "SaveService",
	Write: (self: SaveService, key: string, value: any) -> boolean,
	Read: (self: SaveService, key: string, defaultVal?: any) -> any,
	GetMetadata: (self: SaveService) -> any,
	GetActiveMission: (self: SaveService) -> any,
}

export type ShaderService = {
	ClassName: "ShaderService",
	SetUniform: (self: ShaderService, name: string, x: number, y?: number, z?: number, w?: number) -> boolean,
	GetUniform: (self: ShaderService, name: string) -> any,
	ClearUniforms: (self: ShaderService) -> (),
	GetRenderTargetInfo: (self: ShaderService) -> any,
}

export type BuildingService = {
	ClassName: "BuildingService",
	MaxComplexityDensity: number,
	MaxPlanetBaseRadius: number,
	MaxSpaceBaseRadius: number,
	MinBaseRadius: number,
	PowerlineSnapDistance: number,
	ResetAll: (self: BuildingService) -> number,
	ListProperties: (self: BuildingService) -> { string },
}

export type UniverseService = {
	ClassName: "UniverseService",
	Galaxy: number,
	GalaxyName: string,
	SystemId: string,
	PortalAddress: string,
	PlanetIndex: number,
	GetSnapshot: (self: UniverseService) -> any,
	SetWantedLevel: (self: UniverseService, level: number) -> boolean,
}

export type InventoryService = {
	ClassName: "InventoryService",
	GetSlots: (self: InventoryService, container?: string) -> { any },
	AddItem: (self: InventoryService, itemId: string, amount: number, container?: string) -> boolean,
	RemoveItem: (self: InventoryService, itemId: string, amount: number, container?: string) -> boolean,
	HasItem: (self: InventoryService, itemId: string, amount?: number, container?: string) -> boolean,
	UnlockRecipe: (self: InventoryService, recipeId: string) -> boolean,
	HasRecipe: (self: InventoryService, recipeId: string) -> boolean,
	GiveBundle: (self: InventoryService, bundle: {
		items: { { id: string, amount: number?, container: string? } }?,
		recipes: { string }?,
		units: number?,
		nanites: number?,
	}) -> { itemsAdded: number, recipesUnlocked: number, unitsAwarded: boolean, nanitesAwarded: boolean },
}

export type CollectionService = {
	ClassName: "CollectionService",
	AddTag: (self: CollectionService, instance: any, tag: string) -> (),
	RemoveTag: (self: CollectionService, instance: any, tag: string) -> (),
	HasTag: (self: CollectionService, instance: any, tag: string) -> boolean,
	GetTagged: (self: CollectionService, tag: string) -> { any },
	GetTagAddedSignal: (self: CollectionService, tag: string) -> OrionSignal<any>,
	GetTagRemovedSignal: (self: CollectionService, tag: string) -> OrionSignal<any>,
}

export type DebrisService = {
	ClassName: "Debris",
	AddItem: (self: DebrisService, item: any, lifetimeSec: number) -> (),
}

export type GameGlobalsService = {
	ClassName: "GameGlobals",
	ListDomains: (self: GameGlobalsService) -> { string },
	ListFields: (self: GameGlobalsService, domain: string) -> { string },
	Search: (self: GameGlobalsService, query: string, limit?: number) -> { string },
	RestoreAll: (self: GameGlobalsService) -> boolean,
	GetDiff: (self: GameGlobalsService) -> { any },
}

export type RuntimeModule = {
	log: (level: string, msg: string) -> (),
	info: () -> { contractVersion: string, valid: boolean },
	getDomainHealth: (domain: string) -> number,
	getNativeTickCount: () -> number,
	getModStats: () -> {
		allocatedBytes: number,
		maxMemoryBytes: number,
		lastFrameMs: number?,
		peakFrameMs: number?,
		budgetOverruns: number?,
		deferredTasks: number?,
		suspended: boolean?,
	},
}

export type OrionRuntime = {
	ClassName: "OrionRuntime",
	Name: string,
	Version: string,
	runtime: RuntimeModule,
	Player: PlayerService,
	Exosuit: ExosuitService,
	Starship: StarshipService,
	Exocraft: ExocraftService,
	World: WorldService,
	Environment: EnvironmentService,
	RunService: RunService,
	InputService: InputService,
	SoundService: SoundService,
	TweenService: TweenService,
	HudService: HudService,
	SaveService: SaveService,
	ShaderService: ShaderService,
	BuildingService: BuildingService,
	UniverseService: UniverseService,
	InventoryService: InventoryService,
	CollectionService: CollectionService,
	Debris: DebrisService,
	GameGlobals: GameGlobalsService,
	Vector3: any,
	Color3: any,
	TweenInfo: any,
	Enum: any,
	task: any,
	Signal: { new: () -> OrionSignal<...any> },
	GetService: (self: OrionRuntime, serviceName: string) -> any,
	ListServices: (self: OrionRuntime) -> { string },
	BindToClose: (self: OrionRuntime, fn: () -> ()) -> (),
	Shutdown: (self: OrionRuntime) -> (),
}

declare function require(moduleName: "@orion/v1"): OrionRuntime
