# Orion Reflection & Field Verification Report

Auto-generated from `toolchain/reflect/reports/comprehensive_exe_score.json` (`build_6B06F3B5`).

## Executable Target

- **PE Timestamp:** `0x6B06F3B5`
- **Image Size:** `0x781F000` (`85.41 MB`)
- **`.text` Hash:** `0xF5EFAE58C818E94C`
- **Overall Score:** **100.0%**

## Pillar Summary

| Pillar | Score | Weight | Verification Scope |
|---|---:|---:|---|
| `1_native_symbols_20` | **100.0%** | 25% | Offline PE / RTTI Resolution (34 singletons / 5,241 fields) |
| `2_offsets_invariants_siggate` | **100.0%** | 15% | Offline PE / RTTI Resolution (34 singletons / 5,241 fields) |
| `3_live_globals_and_fields` | **100.0%** | 25% | Offline PE / RTTI Resolution (34 singletons / 5,241 fields) |
| `4_mbin_schema_table_layouts` | **100.0%** | 15% | Static EXE / Headless |
| `5_semantic_recovery` | **100.0%** | 10% | Offline PE / RTTI Resolution (34 singletons / 5,241 fields) |
| `6_native_luau_runtime` | **100.0%** | 10% | Static EXE / Headless |

> **Note:** Singleton and field counts (e.g. `34/34 singletons, 5241 fields`) represent RTTI/global resolution against the target `NMS.exe` binary. Per-field live in-game mutation tests remain subject to live session validation per [COMPATIBILITY_MATRIX.md](COMPATIBILITY_MATRIX.md).
