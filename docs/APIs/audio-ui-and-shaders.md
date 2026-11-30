# Audio, UI, HUD & Shaders APIs

## `orion.audio`
- `orion.audio.playAsset(relPath: string, volume?: number, loop?: boolean) -> number`
- `orion.audio.play(path: string, volume?: number, loop?: boolean) -> number`
- `orion.audio.play3D(path: string, x, y, z, volume?, loop?) -> number`
- `orion.audio.stop(soundId: number)`
- `orion.audio.setVolume(soundId: number, volume: number) -> boolean`
- `orion.audio.isPlaying(soundId: number) -> boolean`
- `orion.audio.muteVanillaMusic(mute: boolean) -> boolean`
- `orion.audio.setMuffle(amount: number) -> boolean` (`0.0` to `1.0` low-pass filter)
- `orion.audio.playNativeSFX(eventName: string, gameObjId?: number) -> number`

## `orion.ui` & `orion.hud`
- `orion.ui.registerLayer(name: string, mbinPath: string, opts?) -> boolean`
- `orion.ui.setVisible(name: string, visible: boolean)`
- `orion.ui.setText(layer: string, elementId: string, text: string)`
- `orion.ui.bindButton(layer: string, elementId: string, callback: () -> ())`
- `orion.hud.toast(message: string, durationSec?: number)`

## `orion.shaders`
- `orion.shaders.load(relSpvPath: string) -> boolean`
- `orion.shaders.setUniform(name: string, value: number) -> boolean`

### Example
```luau
--!strict
local orion = require("@orion/v1")

orion.audio.muteVanillaMusic(true)
local musicId = orion.audio.playAsset("assets/theme.mp3", 0.7, true)

orion.ui.registerLayer("my_hud", "UI/MY_HUD.MBIN", { captureMouse = false })
orion.ui.setText("my_hud", "TITLE_TXT", "ORION ACTIVE")
orion.ui.bindButton("my_hud", "SCAN_BTN", function()
    orion.hud.toast("Scanning sector...")
end)
```
