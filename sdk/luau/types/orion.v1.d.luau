-- NMS Orion SDK — Versioned API Contract v1.5 Complete Type Definitions (38 Namespaces + Opt-in Unsafe)
-- Drop into `.orion/orion.v1.d.luau` for full autocomplete & strict typechecking with Luau LSP.

export type CapabilityStatus = { available: boolean, reason: string }
export type RectPct = { x: number, y: number, w: number, h: number }
export type LayerOptions = { captureMouse: boolean? }

export type PlayerSnapshot = {
    valid: boolean,
    health: number,
    shield: number,
    shipHealth: number,
    shipShield: number,
    units: number,
    nanites: number,
    quicksilver: number,
    locationCode: number?,
    location: string?,
    isOnPlanet: boolean?,
    isInSpace: boolean?,
    isInSpaceStation: boolean?,
    isInAnomaly: boolean?,
    isOnFreighter: boolean?,
    inExocraft: boolean?,
    inShipAtmosphere: boolean?,
    movementState: string?,
}

export type TelemetrySnapshot = {
    valid: boolean,
    locationCode: number,
    planetIndex: number,
    temperature: number,
    baseTemperature: number,
    toxicity: number,
    radiation: number,
    isStorm: boolean,
    locationName: string,
}

export type BiomeSnapshot = {
    valid: boolean,
    biomeId: number,
    biomeName: string,
    subBiomeId: number,
    isInfested: boolean,
}

export type UniverseSnapshot = {
    valid: boolean,
    galaxy: number,
    galaxyName: string,
    voxelX: number,
    voxelY: number,
    voxelZ: number,
    systemIndex: number,
    planetIndex: number,
    systemId: string,
    portalAddress: string,
}

export type WorldSnapshot = {
    isLoaded: boolean,
    currentPlanet: number,
    currentSystem: string,
    currentGalaxy: number,
    currentGalaxyName: string,
    portalAddress: string,
    biomeName: string,
}

export type ActorSpec = {
    role: ("droid" | "enemy" | "pet")?,
    archetype: string?,
    name: string?,
    mode: string?,
    x: number?,
    y: number?,
    z: number?,
    hp: number?,
    shield: number?,
}

export type ActorRecord = {
    id: number,
    role: string,
    archetype: string,
    name: string,
    mode: string,
    x: number,
    y: number,
    z: number,
    hp: number,
    maxHp: number,
    shield: number,
    trust: number,
    mood: string,
    alive: boolean,
    distance: number?,
}

export type AimSolution = { yaw: number, pitch: number, distance: number }

export type DiagnosticsSnapshot = {
    inWorld: boolean,
    nativeRenders: number,
    audioReady: boolean,
    width: number,
    height: number,
}

export type RuntimeInfo = { contractVersion: string, valid: boolean }

export type ModBudgetStats = {
    allocatedBytes: number,
    maxMemoryBytes: number,
    lastFrameMs: number?,
    peakFrameMs: number?,
    budgetOverruns: number?,
    deferredTasks: number?,
    suspended: boolean?,
}

export type CombatSnapshot = {
    groundCombat: boolean,
    spaceCombat: boolean,
    wantedLevel: number,
    spaceBattleState: number,
    inCombat: boolean,
}

export type CursorState = {
    valid: boolean,
    captured: boolean,
    x: number,
    y: number,
    px: number,
    py: number,
    leftDown: boolean,
    rightDown: boolean,
    leftClicks: number,
    rightClicks: number,
}

export type OrionV1 = {
    capabilities: {
        has: (name: string) -> boolean,
        get: (name: string) -> CapabilityStatus,
    },
    ui: {
        registerLayer: (name: string, mbinPath: string, opts: LayerOptions?) -> boolean,
        setVisible: (name: string, visible: boolean) -> (),
        setText: (layer: string, elemId: string, text: string) -> (),
        setElementVisible: (layer: string, elemId: string, visible: boolean) -> (),
        setElementPos: (layer: string, elemId: string, xPct: number, yPct: number) -> (),
        setElementWidth: (layer: string, elemId: string, wPct: number) -> (),
        animateElementPos: (layer: string, elemId: string, fromX: number, fromY: number, toX: number, toY: number, durationSec: number) -> (),
        bindButton: (layer: string, btnId: string, rect: RectPct, cb: (clicks: number) -> ()) -> (),
        attachToPage: (layer: string, pageSubstring: string) -> (),
        setActiveButtonPrefix: (layer: string, prefix: string) -> (),
    },
    overlay: {
        setVisible: (visible: boolean) -> (),
        beginFrame: () -> (),
        drawRect: (x: number, y: number, w: number, h: number, rgba: number) -> boolean,
        drawText: (x: number, y: number, rgba: number, text: string) -> boolean,
        endFrame: () -> number,
    },
    cursor: {
        setCaptured: (captured: boolean) -> (),
        isCaptured: () -> boolean,
        getState: () -> CursorState,
        setPosition: (xPct: number, yPct: number) -> (),
        setUseOSCursor: (useOS: boolean) -> (),
    },
    input: {
        bindHotkey: (vkCode: number, cb: () -> ()) -> (),
        isKeyDown: (vkCode: number) -> boolean,
        isComboDown: (vkCodes: { number }) -> boolean,
        getMouseDelta: () -> (number, number),
        getScrollDelta: () -> number,
        getGamepad: (index: number?) -> {
            connected: boolean,
            buttons: number,
            leftStickX: number,
            leftStickY: number,
            rightStickX: number,
            rightStickY: number,
            leftTrigger: number,
            rightTrigger: number,
        },
        setActionBlocked: (action: string, blocked: boolean) -> (),
        Keys: { [string]: number },
    },
    audio: {
        play: (path: string, volume: number?, loop: boolean?) -> number,
        playAsset: (relPath: string, volume: number?, loop: boolean?) -> number,
        play3D: (path: string, x: number, y: number, z: number, volume: number?, loop: boolean?) -> number,
        stop: (soundId: number) -> (),
        setVolume: (soundId: number, volume: number) -> boolean,
        setPaused: (soundId: number, paused: boolean) -> boolean,
        isPlaying: (soundId: number) -> boolean,
        getPositionMs: (soundId: number) -> number,
        seekMs: (soundId: number, ms: number) -> boolean,
        setPosition3D: (soundId: number, x: number, y: number, z: number) -> boolean,
        setListener3D: (x: number, y: number, z: number, fx: number, fy: number, fz: number) -> boolean,
        playNativeSFX: (eventName: string, gameObjId: number?) -> number,
        muteVanillaMusic: (mute: boolean) -> boolean,
        setMuffle: (amount: number) -> boolean,
        getMusicVolume: () -> number,
        getAudioSettings: () -> { valid: boolean, musicVolume: number, sfxVolume: number, voiceVolume: number },
    },
    game: {
        getPlayer: () -> PlayerSnapshot,
        getTelemetry: () -> TelemetrySnapshot,
        getDiagnostics: () -> DiagnosticsSnapshot,
        getFrontendState: () -> number,
        getActivePage: () -> string,
        awardUnits: (amount: number) -> boolean,
        awardNanites: (amount: number) -> boolean,
    },
    player: {
        get: () -> PlayerSnapshot,
        getCombat: () -> CombatSnapshot,
        awardUnits: (amount: number) -> boolean,
        awardNanites: (amount: number) -> boolean,
        setHealth: (value: number) -> boolean,
        setShield: (value: number) -> boolean,
        setQuicksilver: (value: number) -> boolean,
        getSpeed: () -> { valid: boolean, runSpeed: number, walkSpeed: number, jetpackMaxSpeed: number, jetpackFillRate: number },
        setSpeed: (runSpeed: number, walkSpeed: number?, jetpackMaxSpeed: number?, jetpackFillRate: number?) -> boolean,
        resetSpeed: () -> boolean,
    },
    environment: {
        get: () -> TelemetrySnapshot,
        getBiome: () -> BiomeSnapshot,
        setTimeOfDay: (hour0To24: number) -> boolean,
        getTimeOfDay: () -> number,
        freezeTime: (freeze: boolean) -> boolean,
        setStorm: (active: boolean, intensity: number?) -> boolean,
        setGravity: (scale: number) -> boolean,
        setFog: (density: number) -> boolean,
    },
    camera: {
        get: () -> { valid: boolean, x: number, y: number, z: number, fwdX: number, fwdY: number, fwdZ: number, fov: number, nearZ: number, farZ: number },
        worldToScreen: (x: number, y: number, z: number) -> { visible: boolean, x: number, y: number, depth: number },
    },
    transform: {
        getPlayer: () -> { valid: boolean, x: number, y: number, z: number, fwdX: number, fwdY: number, fwdZ: number, vx: number, vy: number, vz: number, speed: number },
        teleport: (x: number, y: number, z: number) -> boolean,
        applyImpulse: (vx: number, vy: number, vz: number) -> boolean,
    },
    notifications: {
        show: (title: string, body: string?, durationSec: number?, style: ("info" | "warning" | "success")?) -> (),
        addWaypoint: (id: string, label: string, x: number, y: number, z: number, rgba: number?) -> boolean,
        removeWaypoint: (id: string) -> boolean,
        clearWaypoints: () -> (),
    },
    inventory: {
        getSlots: (container: string?) -> { { index: number, id: string, kind: string, amount: number, maxAmount: number, damaged: boolean } },
        addItem: (container: string, itemId: string, amount: number) -> boolean,
        removeItem: (container: string, itemId: string, amount: number) -> boolean,
        hasItem: (container: string, itemId: string, minAmount: number?) -> boolean,
        unlockRecipe: (recipeId: string) -> boolean,
        hasRecipe: (recipeId: string) -> boolean,
        repairTech: (container: string, slotIndex: number) -> boolean,
    },
    ship: {
        get: () -> { valid: boolean, name: string, health: number, shield: number, launchFuel: number, pulseFuel: number, hyperdriveFuel: number, speed: number, isLanded: boolean, isWarping: boolean, activeShipIndex: number },
        setFuel: (kind: "launch" | "pulse" | "hyperdrive", pct: number) -> boolean,
        summon: () -> boolean,
    },
    multitool: {
        get: () -> { valid: boolean, name: string, mode: string, ammo: number, maxAmmo: number, heat: number, overheated: boolean, damagePotential: number, scannerRange: number },
        setAmmo: (ammo: number) -> boolean,
    },
    save: {
        getMetadata: () -> { valid: boolean, slotIndex: number, gameMode: string, playTimeSec: number, isMultiplayer: boolean, peerCount: number },
    },
    missions: {
        getActive: () -> { valid: boolean, missionId: string, title: string, objective: string, progress: number, target: number },
    },
    entities: {
        list: (kindFilter: string?, maxRange: number?) -> { { id: number, kind: string, archetype: string, name: string, x: number, y: number, z: number, hp: number, maxHp: number, distance: number, hostile: boolean } },
        damage: (entityId: number, amount: number) -> boolean,
        spawnScene: (mbinPath: string, x: number, y: number, z: number, yaw: number?, pitch: number?, roll: number?) -> number,
        despawnScene: (spawnId: number) -> boolean,
    },
    physics: {
        raycast: (ox: number, oy: number, oz: number, dx: number, dy: number, dz: number, maxDist: number?) -> { hit: boolean, x: number, y: number, z: number, nx: number, ny: number, nz: number, distance: number, entityId: number, surface: string },
    },
    base: {
        list: () -> { { id: string, name: string, x: number, y: number, z: number, partCount: number } },
        getPowerStats: (baseId: string) -> { valid: boolean, generatedKp: number, consumedKp: number, storedKp: number, batteryCapacityKp: number, partCount: number },
        placePart: (baseId: string, partId: string, x: number, y: number, z: number, yaw: number?) -> number,
        removePart: (baseId: string, partUid: number) -> boolean,
    },
    render: {
        getTargetInfo: () -> { width: number, height: number, hdrEnabled: boolean, depthAvailable: boolean, colorAvailable: boolean, activePipelines: number, interceptedModules: number, uniformCount: number },
    },
    universe: {
        get: () -> UniverseSnapshot,
    },
    world: {
        get: () -> WorldSnapshot,
        registerInteractToken: (tag: string, token: string) -> (),
    },
    actors: {
        spawn: (spec: ActorSpec) -> number,
        get: (actorId: number) -> ActorRecord?,
        list: (roleFilter: string?) -> { ActorRecord },
        despawn: (actorId: number) -> boolean,
        setPosition: (actorId: number, x: number, y: number, z: number) -> boolean,
        setMode: (actorId: number, mode: string) -> boolean,
        damage: (actorId: number, amount: number) -> (number, boolean),
        heal: (actorId: number, amount: number) -> number,
        feed: (actorId: number, amount: number) -> number,
        findNearest: (x: number, y: number, z: number, maxRange: number, roleFilter: string?) -> ActorRecord?,
    },
    globals: {
        get: (domain: string, field: string) -> number?,
        set: (domain: string, field: string, value: number) -> boolean,
        restore: (domain: string, field: string) -> boolean,
        restoreAll: () -> number,
        applyPreset: (presetName: string) -> boolean,
        listPresets: () -> { string },
        search: (query: string?, limit: number?) -> { string },
        diff: () -> { [string]: { original: number, current: number } },
        available: () -> { string },
        fields: (domain: string) -> { string },
        beginBatch: () -> (),
        commitBatch: () -> (),
        rollbackBatch: () -> number,
    },
    domains: {
        list: () -> { string },
        recipe: (name: string, enabled: boolean?, arg: number?) -> boolean,
    },
    rtti: {
        summary: () -> { domains: number, classes: number, methods: number },
        classes: (domainFilter: string?) -> { string },
        methods: (className: string) -> { { vtableSlot: number, rva: number } },
        search: (query: string?, limit: number?) -> { { className: string, domain: string, vtableRva: number, slotCount: number } },
        getVTableRva: (className: string) -> number,
        getMethodRva: (className: string, slotIdx: number) -> number,
        invokeVTable: (className: string, slotIdx: number, instancePtr: number, extraIntArgs: { number }?, mainThread: boolean?) -> (number, number),
        hookVTable: (hookName: string, className: string, slotIdx: number, ruleMode: number?, ruleInt: number?, ruleFloat: number?) -> number,
        intercept: (className: string, slotIdx: number, opts: { before: ((ctx: { target: string, stage: string, payload: string }) -> ())?, after: ((ctx: { target: string, stage: string, payload: string }) -> ())?, priority: number?, mode: number? }) -> number,
        unintercept: (interceptId: number) -> boolean,
    },
    prober: {
        attach: (className: string, maxHooks: number?) -> number,
        setTag: (tag: string) -> (),
        ingest: (payload: string) -> boolean,
        confirmed: () -> { { className: string, vtableSlot: number, rva: number, hits: number, tags: { string } } },
        detachAll: () -> number,
    },
    delta: {
        appendLiveArray: (arrayHeaderAddr: number, entryBytes: string) -> number,
        restoreLiveArrays: () -> number,
    },
    math: {
        distance: (x1: number, y1: number, z1: number, x2: number, y2: number, z2: number) -> number,
        lerp: (a: number, b: number, t: number) -> number,
        clamp: (v: number, lo: number, hi: number) -> number,
        smoothstep: (edge0: number, edge1: number, x: number) -> number,
        computeAim: (x1: number, y1: number, z1: number, x2: number, y2: number, z2: number) -> AimSolution,
    },
    shaders: {
        installHook: () -> number,
        uninstallHook: () -> boolean,
        registerOverride: (origHash: number | string, spvBytes: string) -> boolean,
        removeOverride: (origHash: number | string) -> boolean,
        clearOverrides: () -> (),
        setUniform: (name: string, x: number, y: number?, z: number?, w: number?) -> boolean,
        getUniform: (name: string) -> { x: number, y: number, z: number, w: number }?,
        clearUniforms: () -> (),
    },
    assets: {
        exists: (relPath: string) -> boolean,
        readBytes: (relPath: string) -> string?,
        list: () -> { string },
    },
    events: {
        on: (eventName: string, cb: (payload: { [string]: any }) -> (), predicate: ((payload: { [string]: any }) -> boolean)?) -> number,
        once: (eventName: string, cb: (payload: { [string]: any }) -> (), predicate: ((payload: { [string]: any }) -> boolean)?) -> number,
        off: (listenerId: number) -> boolean,
        emit: (eventName: string, payload: { [string]: any }?) -> (),
        history: (limit: number?) -> { { sequence: number, timestamp: number, name: string, source: string, data: { [string]: any } } },
    },
    services: {
        register: (name: string, handler: (req: { [string]: any }) -> { [string]: any }) -> (),
        has: (name: string) -> boolean,
        call: (name: string, req: { [string]: any }?) -> ({ [string]: any }?, string?),
    },
    scheduler: {
        onFrame: (cb: (dt: number, frameTick: number) -> ()) -> number,
        every: (intervalSec: number, cb: () -> ()) -> number,
        after: (delaySec: number, cb: () -> ()) -> number,
        spawn: (name: string, taskFn: () -> ()) -> number,
        yield: () -> (),
        cancel: (taskId: number) -> boolean,
    },
    storage: {
        load: <T>(key: string, defaultTable: T?) -> T,
        save: (key: string, data: { [string]: any }) -> boolean,
    },
    runtime: {
        log: (level: "INFO" | "WARN" | "ERROR", msg: string) -> (),
        info: () -> RuntimeInfo,
        getDomainHealth: (domain: string) -> number,
        getNativeTickCount: () -> number,
        getModStats: () -> ModBudgetStats,
    },
    inspect: {
        namespaces: () -> { string },
        capabilities: () -> { [string]: CapabilityStatus },
        search: (query: string?, limit: number?) -> { globals: { string }, rttiClasses: { string } },
        eventQueueStats: () -> { queued: number, totalPushed: number, dropped: number },
        overlayStats: () -> { hookInstalled: boolean, visible: boolean, presentCount: number, activeCommands: number, fps: number },
        compatibility: () -> { compatible: boolean, status: string, liveTimestamp: string, cacheTimestamp: string },
        selftest: () -> { [string]: any },
        execCommand: (cmdLine: string) -> { [string]: any },
    },
    unsafe: {
        getModuleBase: () -> number,
        findAOB: (pattern: string) -> number,
        resolvePointerChain: (baseAddr: number, offsets: { number }) -> number?,
        safeReadU64: (addr: number) -> number?,
        safeReadInt32: (addr: number) -> number?,
        safeReadFloat: (addr: number) -> number?,
        safeReadBytes: (addr: number, len: number) -> string?,
        safeWriteBytes: (addr: number, bytes: string) -> boolean,
        invokeNative: (funcAddr: number, intArgs: { number }?, floatArgs: { number }?, mainThread: boolean?) -> (number, number),
        installDynamicHook: (name: string, rva: number, patchLen: number, ruleMode: number?, ruleInt: number?, ruleFloat: number?) -> number,
        removeDynamicHook: (slotIdx: number) -> boolean,
        setDynamicHookVTableGuard: (slotIdx: number, expectedVtableRva: number) -> boolean,
        HOOK_OBSERVER: number,
        HOOK_CANCEL_RETURN_CONST: number,
        HOOK_MULTIPLY_ARG1_I32: number,
    }?,
}

return {} :: OrionV1
