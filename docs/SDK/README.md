# Orion SDK

The **Orion SDK** (`sdk/`, `toolchain/`, `orion.bat`) is completely standalone—you do **not** need Orion Studio to create, typecheck, build, or publish mods.

## Guides in This Folder
1. [Tutorial: Build Your First Mod](first-mod-tutorial.md) — Step-by-step walkthrough creating, building, and installing an example mod.
2. [Setup & CLI Reference](setup-and-cli.md) — Installing Python dependencies, `vgmstream`, building native binaries, and using `orion.bat`.
3. [Publishing for Nexus Mods](nexus-publishing.md) — Exporting Standalone or Mod Manager `.zip` releases for end-users.

## Typical Standalone Workflow (VS Code + Terminal)
```powershell
# 1. Create a new mod project
.\orion.bat new MyMod --dir sdk\projects\MyMod

# 2. Typecheck (--!strict) and validate orion_mod.json
.\orion.bat check sdk\projects\MyMod

# 3. Compile Luau bytecode and build a closed .orionmod archive
.\orion.bat build sdk\projects\MyMod --out my_mod.orionmod

# 4. Install into No Man's Sky\GAMEDATA\MODS\
.\orion.bat install my_mod.orionmod
```
