# Orion NLM — Comprehensive EXE Score (`build_6B0DAD3A`)

- **EXE:** `I:\SteamLibrary\steamapps\common\No Man's Sky\Binaries\NMS.exe` (85.43 MB)
- **PE Timestamp:** `0x6B0DAD3A` | **Image Size:** `0x7825000` | **`.text` Hash:** `0x7C930434F6CFE635`
- **Overall New Score:** **100.0%** (completed in 30.72s)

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
| `NGuiLayer_Ctor` | `0x1CED60` |
| `NGuiFindElementRec` | `0x1E34B0` |
| `TkHashedNGuiElement` | `0x1CFCA0` |
| `NGuiElement_Render` | `0x1E2440` |
| `TkAlloc` | `0x2C96970` |
| `InputMgrUpdate` | `0x2CB5680` |
| `InputMgrHelperCall` | `0x1CBB30` |
| `glfwSetInputMode` | `0x1961DC0` |
| `glfwSetCursorPos` | `0x1962340` |
| `GetWindowHolder` | `0x1D10D0` |
