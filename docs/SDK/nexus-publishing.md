# Publishing Your Mod for End-Users (Nexus Mods)

## 1. Pre-Release Checklist
1. Verify `id`, `name`, `version`, and `author` in `orion_mod.json`.
2. Run `.\orion.bat check <mod_dir>` with zero errors.
3. Test in-game and check `orion_luau.log` for zero errors or frame-budget warnings.
4. If your mod includes 3D models or UI layouts, inspect them in Orion Studio's previewer first.

---

## 2. Export Formats

### Standalone Bundle (Recommended for Most Players)
Bundles your compiled `.orionmod` **plus** `winmm.dll` and `OrionCore.dll` into one `.zip` so players do not need to install anything else:

```powershell
.\orion.bat export path\to\YourMod --mode standalone
```
*(In Orion Studio: **Project → Export Standalone Bundle**)*

### Mod Manager Zip
Packages only your `.orionmod` for Vortex / Mod Manager users or players who already have Orion installed:

```powershell
.\orion.bat export path\to\YourMod --mode manager
```
*(In Orion Studio: **Project → Export ModManager Zip**)*

### Pure Data / 3D `.pak` Mod (No Luau Runtime)
For mods with only `.MBIN`, `.DDS`, or `.SCENE.MBIN` files:

```powershell
.\orion.bat merge path\to\ModFolder --out dist\MyMod --pak dist\MyMod.pak
```

---

## 3. Ready-to-Use Nexus Mods Install Instructions

**For Standalone Bundle:**
> 1. Download and extract the `.zip`.
> 2. Copy all extracted files into `No Man's Sky\BINARIES\` (next to `NMS.exe`).
> 3. Launch the game normally.

**For Mod Manager Zip / `.orionmod`:**
> 1. Install with your Mod Manager, or place `<mod_name>.orionmod` into `No Man's Sky\BINARIES\OrionMods\`.
> 2. Make sure `winmm.dll` and `OrionCore.dll` are in `No Man's Sky\BINARIES\`.
