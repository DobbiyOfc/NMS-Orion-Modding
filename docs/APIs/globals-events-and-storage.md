# Globals, Domains, Events, Services & Storage APIs

## `orion.globals` (Live NMS Globals)
- `orion.globals.get(globalClass: string, fieldName: string) -> any`
- `orion.globals.set(globalClass: string, fieldName: string, value: any) -> boolean`
- `orion.globals.restore(globalClass: string, fieldName: string) -> boolean`
- `orion.globals.search(query: string, limit?: number) -> table`

## `orion.domains` (Curated NMS Recipes)
- `orion.domains.recipe(name: string, enabled?: boolean, arg?: any) -> boolean`
  - Examples: `"building.free_build"`, `"camera.fov"`, `"combat.peaceful_sentinels"`, `"inventory.allow_sorting"`, `"multitool.instant_scan"`, `"player.heal"`, `"player.super_jetpack"`, `"ship.boost_mode"`.
- `orion.domains.list() -> { string }`

## `orion.scheduler`, `orion.events` & `orion.services`
- `orion.scheduler.onFrame(callback: (dt: number, tick: number) -> ()) -> number`
- `orion.events.on(eventName: string, callback: (payload: any) -> ()) -> number`
- `orion.events.emit(eventName: string, payload?: any)`
- `orion.services.register(serviceName: string, handler: (req: { [string]: any }) -> { [string]: any })`
- `orion.services.call(serviceName: string, req: { [string]: any }) -> { [string]: any }?`

## `orion.storage`, `orion.assets` & `orion.runtime`
- `orion.storage.load(key: string, defaultValue?: table) -> table`
- `orion.storage.save(key: string, value: table) -> boolean`
- *(See [Orion Mod Saves Guide](../SDK/orion-mod-saves.md) for full examples and Save Editor usage.)*
- `orion.assets.readBytes(relPath: string) -> string?`
- `orion.runtime.log(level: string, message: string)`

### Example
```luau
--!strict
local orion = require("@orion/v1")

orion.domains.recipe("multitool.instant_scan", true)
orion.globals.set("GcPlayerGlobals", "GroundRunSpeed", 14.0)

orion.events.on("STORM_STARTED", function(_payload)
    orion.notifications.show("Weather Alert", "Storm started!", 4.0, "warning")
end)
```
