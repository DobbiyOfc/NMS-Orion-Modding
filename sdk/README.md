# Layer 2 — Orion SDK & Project Services

**Business Logic, CLI, Schemas & Closed `.orionmod` Build Pipeline**

`sdk/` is the developer-facing brain of OrionCore. It enables complete mod creation from **VS Code** or the **terminal** without requiring Orion Studio.

## Structure
- `sdk/cli/orion_cli.py` — Unified CLI (`orion.bat` at repo root): `new`, `check`, `build`, `build-data`, `pack`, `merge`, `convert`, `compile-shader`, `install`, `uninstall`, `backup-saves`, `list-saves`, `restore-saves`, `test`.
- `sdk/compiler/orion_luauc/` — Native C++17 Luau bytecode compiler (`optimizationLevel=2`, `debugLevel=0`) and `ZIP_STORED` `.orionmod` packager with Windows `BCrypt` SHA-256 integrity tree.
- `sdk/luau/types/orion.v1.d.luau` — Complete strict Luau LSP type definitions for all 21 `@orion/v1` namespaces + opt-in `orion.unsafe`.
- `sdk/luau/templates/` & `sdk/luau/examples/` — Starter templates and reference mods.
- `sdk/schemas/orion_mod.schema.json` — JSON Schema for validating `orion_mod.json` manifests.
