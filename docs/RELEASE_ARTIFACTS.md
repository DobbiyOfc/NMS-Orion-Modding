# Release Artifacts Matrix

This document clarifies what each distribution artifact contains and which files are required for each workflow.

| Artifact | Contents | License | Required for Players? | Required for Modders? |
|---|---|---|---|---|
| **Orion Runtime Bundle** | `OrionCore.dll`, `winmm.dll`, `OrionModInstaller.exe`, `OrionInjector.exe` | **MIT** | **Yes** (for `.orionmod` Luau mods) | Yes |
| **Orion SDK & CLI** | `sdk/`, `orion_luauc.exe`, `toolchain/` (`orion` CLI, Pak/MBIN/Reflect tools) | **MIT** | No | **Yes** |
| **Orion Studio (Optional IDE)** | `OrionStudio.UI.exe` (.NET 8 / WPF) + embedded SDK/runtime tools | **PolyForm Noncommercial 1.0.0** | No | Optional |
| **Excluded from Release ZIP** | `orion_core/` (legacy Python layer), `orion_reflect/` (legacy Python package), personal saves, local `.build/`, `PCBANKS` | MIT (in repo) | No | No (source-only in git) |
