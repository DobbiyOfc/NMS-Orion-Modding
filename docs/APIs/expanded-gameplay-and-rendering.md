# Expanded Gameplay, 3D World, Input & Rendering APIs (Phases 1–4)

> [!WARNING]
> **Implementation Status Notice:**
> - **Live in `NMS.exe`:** `orion.shaders.*` (uniform bank), `orion.input.*` (Win32 keyboard/mouse + XInput gamepad), and `orion.notifications.show` (audio SFX + state).
> - **Experimental / In-Memory Simulation (Not Yet Wired to `NMS.exe`):** `orion.camera`, `orion.transform`, `orion.inventory`, `orion.ship`, `orion.multitool`, `orion.save`, `orion.missions`, `orion.entities`, `orion.physics`, `orion.base`, and `orion.environment` write/teleport methods are backed by `OrionExpandedRuntime` (an in-memory simulator for offline/headless testing). In live production `NMS.exe`, these methods return `false` / empty results unless `ORION_ENABLE_EXPANDED_SIM=1` is explicitly set.

All expanded APIs are retrocompatibly exposed under `require("@orion/v1")` and guarded by granular capabilities in `orion.capabilities.has(...)`.

## Phase 1 — Shaders Uniforms, Extended Input, Camera, Transform & Notifications

### `orion.shaders` (Live Uniform Bank)
Capability: `shaders.uniforms`
- `orion.shaders.setUniform(name: string, x: number, y?: number, z?: number, w?: number) -> boolean`
- `orion.shaders.getUniform(name: string) -> { x, y, z, w }?`
- `orion.shaders.clearUniforms() -> ()`

### `orion.input` (Extended Input & XInput Gamepad)
Capability: `input.extended`
- `orion.input.isKeyDown(vkCode: number) -> boolean`
- `orion.input.isComboDown(vkCodes: { number }) -> boolean`
- `orion.input.getMouseDelta() -> (dx: number, dy: number)`
- `orion.input.getScrollDelta() -> number`
- `orion.input.getGamepad(index?: number) -> { connected, buttons, leftStickX, leftStickY, rightStickX, rightStickY, leftTrigger, rightTrigger }`
- `orion.input.setActionBlocked(action: string, blocked: boolean) -> ()`

### `orion.camera` & `orion.transform`
Capabilities: `game.camera`, `game.transform`
- `orion.camera.get() -> { valid, x, y, z, fwdX, fwdY, fwdZ, fov, nearZ, farZ }`
- `orion.camera.worldToScreen(x, y, z) -> { visible, x, y, depth }`
- `orion.transform.getPlayer() -> { valid, x, y, z, fwdX, fwdY, fwdZ, vx, vy, vz, speed }`
- `orion.transform.teleport(x, y, z) -> boolean`
- `orion.transform.applyImpulse(vx, vy, vz) -> boolean`

### `orion.notifications`
Capability: `ui.notifications`
- `orion.notifications.show(title, body?, durationSec?, style?)` (`"info" | "warning" | "success"`)
- `orion.notifications.addWaypoint(id, label, x, y, z, rgba?) -> boolean`
- `orion.notifications.removeWaypoint(id) -> boolean`
- `orion.notifications.clearWaypoints() -> ()`

---

## Phase 2 — Inventory, Ship, Multi-Tool, Save & Missions

### `orion.inventory`
Capability: `game.inventory`
- `orion.inventory.getSlots(container?: string)` (`"exosuit"`, `"ship"`, `"freighter"`, `"cargo"`, `"exocraft"`)
- `orion.inventory.addItem(container, itemId, amount) -> boolean`
- `orion.inventory.removeItem(container, itemId, amount) -> boolean`
- `orion.inventory.hasItem(container, itemId, minAmount?) -> boolean`
- `orion.inventory.unlockRecipe(recipeId) -> boolean`
- `orion.inventory.hasRecipe(recipeId) -> boolean`
- `orion.inventory.repairTech(container, slotIndex) -> boolean`

### `orion.ship` & `orion.multitool`
Capabilities: `game.ship`, `game.multitool`
- `orion.ship.get() -> { valid, name, health, shield, launchFuel, pulseFuel, hyperdriveFuel, speed, isLanded, isWarping, activeShipIndex }`
- `orion.ship.setFuel(kind: "launch" | "pulse" | "hyperdrive", pct: number) -> boolean`
- `orion.ship.summon() -> boolean`
- `orion.multitool.get() -> { valid, name, mode, ammo, maxAmmo, heat, overheated, damagePotential, scannerRange }`
- `orion.multitool.setAmmo(ammo: number) -> boolean`

### `orion.save` & `orion.missions`
Capabilities: `game.save`, `game.missions`
- `orion.save.getMetadata() -> { valid, slotIndex, gameMode, playTimeSec, isMultiplayer, peerCount }`
- `orion.missions.getActive() -> { valid, missionId, title, objective, progress, target }`

---

## Phase 3 — World Entities, Physics Raycast, Scene Spawn & Weather Control

### `orion.entities` & `orion.physics`
Capabilities: `world.entities`, `world.spawn`, `world.physics`
- `orion.entities.list(kindFilter?, maxRange?) -> { { id, kind, archetype, name, x, y, z, hp, maxHp, distance, hostile } }`
- `orion.entities.damage(entityId, amount) -> boolean`
- `orion.entities.spawnScene(mbinPath, x, y, z, yaw?, pitch?, roll?) -> number`
- `orion.entities.despawnScene(spawnId) -> boolean`
- `orion.physics.raycast(ox, oy, oz, dx, dy, dz, maxDist?) -> { hit, x, y, z, nx, ny, nz, distance, entityId, surface }`

### `orion.environment` (Live Control)
Capability: `world.weatherControl`
- `orion.environment.setTimeOfDay(hour0To24) -> boolean` / `getTimeOfDay() -> number`
- `orion.environment.freezeTime(freeze: boolean) -> boolean`
- `orion.environment.setStorm(active: boolean, intensity?: number) -> boolean`
- `orion.environment.setGravity(scale: number) -> boolean`
- `orion.environment.setFog(density: number) -> boolean`

---

## Phase 4 — Base Building & Render Target Diagnostics

### `orion.base` & `orion.render`
Capabilities: `world.base`, `render.targets`
- `orion.base.list() -> { { id, name, x, y, z, partCount } }`
- `orion.base.getPowerStats(baseId) -> { valid, generatedKp, consumedKp, storedKp, batteryCapacityKp, partCount }`
- `orion.base.placePart(baseId, partId, x, y, z, yaw?) -> number`
- `orion.base.removePart(baseId, partUid) -> boolean`
- `orion.render.getTargetInfo() -> { width, height, hdrEnabled, depthAvailable, colorAvailable, activePipelines, interceptedModules, uniformCount }`
