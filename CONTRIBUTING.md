# Contributing to NMS Orion Modding

Thank you for your interest in contributing to **NMS Orion Modding** (`Orion Core`, `Orion SDK`, and `NMS Orion Studio`).

## Architectural Boundaries

1. **`runtime/` (C++17 + Embedded Luau VM)**: Native game integration, SEH-guarded memory access, AOB reflection, Vulkan hooks, `miniaudio`, Event Queue 2.0, Luau VM hosting, and capability enforcement. **Never introduce a Python runtime dependency into `runtime/`.**
2. **`sdk/` (Luau + CLI/MCP)**: Public `@orion/v1` Luau type definitions, `orion_luauc`, `orion_cli.py`, schemas, and mod projects. Must work standalone from VS Code or terminal without `studio/`.
3. **`toolchain/` (Python 3.11+)**: Offline asset, `PAK` (`orion_pak`), `MBIN` (`mbin`), `OrionReflect` (`reflect`), and 3D/shader/UI tooling (`platform`, `ui_tokens`, `scripts`).
4. **`studio/` (Optional)**: Desktop UI shell consuming `sdk/` and `runtime/` telemetry; never mandatory.

## Language & Engineering Standards

### C++17 (`runtime/`, `sdk/compiler/`)
- Target C++17 (`/std:c++17`, `/EHsc`). Do not introduce C++20+ features.
- Naming: `PascalCase` for types/classes/functions/methods, `snake_case` for locals and struct fields, `snake_case_` for private member fields, `UPPER_SNAKE_CASE` or `kPascalCase` for constants.
- Memory & Safety: Prefer RAII and explicit ownership (`std::unique_ptr`, non-owning pointers/references for borrowed or game memory). Validate all game pointers via `orion::memory::IsReadableRegion` / `MemoryReader` before SEH boundaries. Zero hardcoded RVAs.
- Concurrency: Do not hold mutexes while executing unknown external or Luau callbacks. Document lock ordering and thread ownership.

### Luau (`sdk/luau/`, `sdk/projects/`)
- Use `--!strict` wherever practical and keep `sdk/luau/types/orion.v1.d.luau` synchronized with runtime bindings.
- Naming: `camelCase` for locals/functions/fields, `PascalCase` for exported types and module tables, `UPPER_SNAKE_CASE` for module constants.
- Sandbox: Never weaken mod isolation or the default-deny `orion.unsafe` / `native_extensions` permission model. Do not assume Roblox Studio globals exist.

### Python (`toolchain/`, `sdk/cli/`, `sdk/mcp/`, `tests/`)
- Follow PEP 8: `snake_case` for functions/variables/modules, `PascalCase` for classes, `UPPER_SNAKE_CASE` for constants.
- Use `pathlib.Path`, context managers, `dataclasses`, and type hints on public interfaces.
- Keep CLI entry points separate from core processing logic. Use specific exceptions; never silently swallow errors.
- Avoid eager top-level imports of optional heavy dependencies (such as `PIL`) in core library modules when only specific rendering functions need them.

### Documentation & Comments
- Write all documentation, docstrings, comments, and tests in technical English.
- Preserve existing comments that explain non-obvious invariants, memory layouts, or reverse-engineered assumptions.

## Legal & Third-Party Boundaries

NMS Orion Modding uses a split license ([`LICENSE`](LICENSE)):
- **`sdk/`, `runtime/`, `orion_core/`, `language/`, `toolchain/`** are licensed under **MIT** ([`sdk/LICENSE`](sdk/LICENSE)).
- **`studio/`** (NMS Orion Studio) is source-available under **PolyForm Noncommercial 1.0.0** ([`studio/LICENSE`](studio/LICENSE)).

To keep these license boundaries clean:
- **Never copy third-party mod-tool code** (especially GPL-licensed code) into `runtime/`, `sdk/`, `toolchain/`, or `studio/`.
- **Never bundle third-party community binaries** (such as `MBINCompiler.exe`, AMUMSS, or `NMS.py`) into the repository or release artifacts.
- **Keep community integrations isolated:** Any optional support for external community tools in `studio/` must work via user-initiated local installation/linking and separate OS process execution (CLI), never via code embedding or static/dynamic linking.
- **Update notices:** If you add a new permissive third-party library dependency, document its upstream, license, and usage in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Validation Workflow

1. Build native targets:
   ```bat
   build.bat
   ```
2. Run the unified validation suite (native C++ + Luau tests and Python toolchain tests):
   ```bat
   orion.bat validate
   ```
   Or directly:
   ```bat
   .venv\Scripts\python.exe toolchain\scripts\validate.py
   ```
3. Update `CHANGELOG.md` and relevant `docs/*.md` files for user-facing or API changes.
