# Orion NLM — Comprehensive EXE Score (`build_6B06F3B5`)

- **EXE:** `I:\SteamLibrary\steamapps\common\No Man's Sky\Binaries\NMS.exe` (85.41 MB)
- **PE Timestamp:** `0x6B06F3B5` | **Image Size:** `0x781F000` | **`.text` Hash:** `0xF5EFAE58C818E94C`
- **Overall New Score:** **100.0%** (completed in 30.18s)

## Pillar Breakdown

| Pillar | Weight | Score | Details |
|---|---:|---:|---|
| 1. Native Functions & Hooks | 25% | **100.0%** | 20/20 symbols (10 Autopilot + 10/10 OrionCore extra) |
| 2. Offsets, Invariants & SigGate | 15% | **100.0%** | 16 offsets, invariants=True, SigGate=9/9 |
| 3. Live `Gc*Globals` & Fields | 25% | **100.0%** | 34/34 singletons, 5241 fields |
| 4. Zero-Day MBIN Table Layouts | 15% | **100.0%** | 9/9 core tables |
| 5. Semantic Recovery Stress Test | 10% | **100.0%** | 5/5 recovered against decoys |
| 6. Native C++ Luau Runtime | 10% | **100.0%** | PASSED |

## Extra `OrionCore.cpp` Symbols Resolved

| Symbol | RVA |
|---|---|
| `NGuiLayer_Ctor` | `0x1CEC60` |
| `NGuiFindElementRec` | `0x1E33B0` |
| `TkHashedNGuiElement` | `0x1CFBA0` |
| `NGuiElement_Render` | `0x1E2340` |
| `TkAlloc` | `0x2C928D0` |
| `InputMgrUpdate` | `0x2CB15E0` |
| `InputMgrHelperCall` | `0x1CBA30` |
| `glfwSetInputMode` | `0x195E180` |
| `glfwSetCursorPos` | `0x195E700` |
| `GetWindowHolder` | `0x1D0FD0` |
