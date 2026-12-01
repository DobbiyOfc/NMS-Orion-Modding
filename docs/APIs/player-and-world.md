# Player, Environment, Universe & World APIs

## `orion.game`
- `orion.game.getPlayer() -> PlayerSnapshot`
- `orion.game.getTelemetry() -> TelemetrySnapshot`

## `orion.player`
- `orion.player.get() -> PlayerSnapshot` (`valid`, `health`, `shield`, `shipHealth`, `units`, `nanites`, `quicksilver`, `isOnPlanet`, `isInSpace`, `movementState`)
- `orion.player.getCombat() -> CombatSnapshot`
- `orion.player.awardUnits(amount: number) -> boolean`
- `orion.player.awardNanites(amount: number) -> boolean`
- `orion.player.setHealth(value: number) -> boolean`
- `orion.player.setShield(value: number) -> boolean`

## `orion.environment`
- `orion.environment.get() -> TelemetrySnapshot` (`valid`, `temperature`, `baseTemperature`, `toxicity`, `radiation`, `isStorm`, `planetIndex`, `locationName`)
- `orion.environment.getBiome() -> BiomeSnapshot` (`valid`, `biomeId`, `biomeName`, `subBiomeId`, `isInfested`)

## `orion.universe` & `orion.world`
- `orion.universe.get() -> UniverseSnapshot` (`valid`, `galaxy`, `galaxyName`, `portalAddress`, `voxelX`, `voxelY`, `voxelZ`)
- `orion.world.get() -> WorldSnapshot` (`isLoaded`, `currentPlanet`, `currentSystem`, `biomeName`, `portalAddress`)
- `orion.world.registerInteractToken(tag: string, token: string)`

### Example
```luau
--!strict
local orion = require("@orion/v1")

orion.scheduler.onFrame(function(_dt: number, _tick: number)
    local p = orion.player.get()
    local env = orion.environment.get()
    local biome = orion.environment.getBiome()

    if p.valid and env.valid and env.isStorm then
        orion.runtime.log("INFO", "Storm on " .. biome.biomeName .. " | HP=" .. tostring(p.health))
    end
end)
```
