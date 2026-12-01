# Audio, UI, Notifications & Shaders APIs

## `orion.audio`
- `orion.audio.playAsset(relPath: string, volume?: number, loop?: boolean) -> number`
- `orion.audio.play(relPath: string, volume?: number, loop?: boolean) -> number`
- `orion.audio.play3D(path: string, x, y, z, volume?, loop?) -> number`
- `orion.audio.stop(soundId: number)`
- `orion.audio.setVolume(soundId: number, volume: number) -> boolean`
- `orion.audio.isPlaying(soundId: number) -> boolean`
- `orion.audio.muteVanillaMusic(mute: boolean) -> boolean`
- `orion.audio.setMuffle(amount: number) -> boolean` (`0.0` to `1.0` low-pass filter)
- `orion.audio.playNativeSFX(eventName: string, gameObjId?: number) -> number`

## `orion.ui` & `orion.notifications`
- `orion.ui.registerLayer(name: string, mbinPath: string, opts?) -> boolean`
- `orion.ui.setVisible(name: string, visible: boolean)`
- `orion.ui.setText(layer: string, elementId: string, text: string)`
- `orion.ui.bindButton(layer: string, btnId: string, rect: { x: number, y: number, w: number, h: number }, callback: (clicks: number) -> ())`
- `orion.notifications.show(title: string, body?: string, durationSec?: number, style?: "info" | "warning" | "success")`

## `orion.shaders`
- `orion.shaders.installHook() -> number`
- `orion.shaders.uninstallHook() -> boolean`
- `orion.shaders.registerOverride(origHash: string | number, spvRelPath: string) -> boolean`
- `orion.shaders.removeOverride(origHash: string | number) -> boolean`
- `orion.shaders.clearOverrides() -> ()`
- `orion.shaders.setUniform(name: string, x: number, y?: number, z?: number, w?: number) -> boolean`
- `orion.shaders.getUniform(name: string) -> { x: number, y: number, z: number, w: number }?`
- `orion.shaders.clearUniforms() -> ()`

### Example
```luau
--!strict
local orion = require("@orion/v1")

orion.audio.muteVanillaMusic(true)
local musicId = orion.audio.playAsset("theme.mp3", 0.7, true)

orion.ui.registerLayer("my_hud", "UI/MY_HUD.MBIN", { captureMouse = false })
orion.ui.setText("my_hud", "TITLE_TXT", "ORION ACTIVE")
orion.ui.bindButton("my_hud", "SCAN_BTN", { x = 0.05, y = 0.1, w = 0.2, h = 0.06 }, function(_clicks)
    orion.notifications.show("Scanner", "Scanning sector...", 3.0, "info")
end)
```
