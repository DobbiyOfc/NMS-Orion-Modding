"""Orion NLM — Comprehensive NMS.exe Benchmark & Multi-Pillar Scoring Runner.

Tests far beyond the 10 basic symbols in `autopilot.py`:
  1. Core AOBs & Derived Native Runtime Functions (20 symbols, including OrionCore.cpp NGui + InputMgr + GLFW)
  2. Struct Offsets & Memory Invariants (16+ offsets + ConfidenceEngine + SignatureGate)
  3. Live Gc*Globals Singletons & Fields (34 singletons, 5,200+ cTkMetaDataMember fields)
  4. Zero-Day MBIN Schema & Table Layouts (9 core cGc*Table layouts via SchemaRegistry + TableLayoutScanner)
  5. Semantic Recovery Stress Test (semantic fingerprint ranking against real decoy RVAs)
  6. Native C++ Luau Runtime Verification (`runtime/tests/orion_luau_tests.exe`)

Usage:
  python toolchain/scripts/score_nms_exe.py
  python toolchain/scripts/score_nms_exe.py --exe "path\\to\\NMS.exe"
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.mbin.schema_extractor import SchemaRegistry
from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.knowledge.database import KnowledgeDatabase
from toolchain.reflect.reports.update_report import build_domain_matrix
from toolchain.reflect.resolver.adaptive_resolver import AdaptiveResolver
from toolchain.reflect.resolver.anchor_resolver import find_rtti_vtable_rva
from toolchain.reflect.scanners.aob_scanner import scan_aob
from toolchain.reflect.scanners.batch_discover import infer_x64_signature
from toolchain.reflect.scanners.table_layout_scanner import TableLayoutScanner
from toolchain.reflect.symbols.pack_loader import SymbolPackLoader
from toolchain.reflect.validation.signature_gate import verify_signature_contract
from toolchain.ui_tokens.config import get_nms_exe_path

REPORT_MD = ROOT / "toolchain" / "reflect" / "reports" / "comprehensive_exe_score.md"
REPORT_JSON = ROOT / "toolchain" / "reflect" / "reports" / "comprehensive_exe_score.json"

CORE_TABLES: list[str] = [
    "cGcProductTable",
    "cGcTechnologyTable",
    "cGcBaseBuildingTable",
    "cGcCreatureDataTable",
    "cGcRecipeTable",
    "cGcRealityManagerData",
    "cGcRewardTable",
    "cGcAlienPuzzleTable",
    "cGcProceduralTechnologyTable",
]

SEMANTIC_RECOVERY_TARGETS: list[str] = [
    "IsOnPlanet",
    "AwardUnits",
    "AwardNanites",
    "NGuiLoadFromMetadata",
    "ShipOwnership_UpdateMeshRefresh",
]


def _resolve_orion_core_extra_symbols(analyzer: BinaryAnalyzer, ngui_load_rva: int = 0) -> dict[str, int]:
    """Version-resilient resolution of OrionCore.cpp NGui, TkAlloc & InputMgr/GLFW symbols."""
    text = analyzer.text
    trva = analyzer.text_rva
    text_sz = len(text)

    def find_rva(pat: str, start: int = 0) -> int:
        hits = scan_aob(text[start:], trva + start, pat)
        return hits[0] if hits else 0

    out: dict[str, int] = {
        "NGuiLayer_Ctor": 0,
        "NGuiFindElementRec": find_rva("40 55 57 41 57 48 83 EC ? 4C 8B 89"),
        "TkHashedNGuiElement": find_rva("4C 8B D9 45 8B D0"),
        "NGuiElement_Render": 0,
        "TkAlloc": 0,
        "InputMgrUpdate": 0,
        "InputMgrHelperCall": 0,
        "glfwSetInputMode": 0,
        "glfwSetCursorPos": 0,
        "GetWindowHolder": 0,
    }

    # 1. Resolve NGuiElement_Render (vtable[0]) AND NGuiLayer_Ctor via MSVC RTTI .?AVcGcNGuiLayer@@!
    ngui_vts = find_rtti_vtable_rva(analyzer, ".?AVcGcNGuiLayer@@")
    if ngui_vts:
        vt_rva = ngui_vts[0]
        vt_bytes = analyzer.pe.get_data(vt_rva, 8)
        if vt_bytes and len(vt_bytes) == 8:
            slot0_va = struct.unpack_from("<Q", vt_bytes, 0)[0]
            slot0_rva = slot0_va - analyzer.image_base
            if trva <= slot0_rva < trva + text_sz:
                out["NGuiElement_Render"] = slot0_rva
        # Find NGuiLayer_Ctor via LEA reg, [rip + vt_rva]
        i = 0
        n = text_sz - 7
        while i < n:
            idx = text.find(b"\x8D", i, n)
            if idx < 1:
                break
            if text[idx - 1] in (0x48, 0x4C) and (text[idx + 1] & 0xC7) == 0x05:
                disp = struct.unpack_from("<i", text, idx + 2)[0]
                if trva + idx - 1 + 7 + disp == vt_rva:
                    fb, _ = analyzer.function_bounds(trva + idx - 1)
                    out["NGuiLayer_Ctor"] = fb
                    break
            i = idx + 1

    if not out["NGuiLayer_Ctor"]:
        out["NGuiLayer_Ctor"] = find_rva("48 89 5C 24 ? 48 89 6C 24 ? 48 89 74 24 ? 57 48 83 EC ? 48 8B F9 E8")
    if not out["NGuiElement_Render"] and out["NGuiLayer_Ctor"]:
        ctor_rva = out["NGuiLayer_Ctor"]
        off = ctor_rva - trva
        for i in range(0, min(96, text_sz - off - 7)):
            if text[off + i] == 0x48 and text[off + i + 1] == 0x8D and text[off + i + 2] == 0x0D:
                disp = struct.unpack_from("<i", text, off + i + 3)[0]
                vt_rva = ctor_rva + i + 7 + disp
                vt_bytes = analyzer.pe.get_data(vt_rva, 8)
                if vt_bytes and len(vt_bytes) == 8:
                    slot0_va = struct.unpack_from("<Q", vt_bytes, 0)[0]
                    slot0_rva = slot0_va - analyzer.image_base
                    if trva <= slot0_rva < trva + text_sz:
                        out["NGuiElement_Render"] = slot0_rva
                        break

    # 2. Derive TkAlloc dynamically: first E8 near-call into [0.75..0.92] of .text inside NGuiLoadFromMetadata
    load_rva = ngui_load_rva or find_rva("48 8B C4 53 48 81 EC ? ? ? ? 48 89 78 ? 4C 8B D2")
    if load_rva:
        off = load_rva - trva
        lo_alloc = int(text_sz * 0.72)
        hi_alloc = int(text_sz * 0.94)
        for i in range(0, min(0x500, text_sz - off - 5)):
            if text[off + i] == 0xE8:
                rel = struct.unpack_from("<i", text, off + i + 1)[0]
                tgt = load_rva + i + 5 + rel
                if lo_alloc <= tgt <= hi_alloc:
                    out["TkAlloc"] = tgt
                    break

    # 3. Derive InputMgrUpdate + HelperCall + GetWindowHolder + glfwSetInputMode + glfwSetCursorPos
    search_start = text_sz // 3 if text_sz > 0x1000000 else 0
    hit_34003 = find_rva("41 B8 03 40 03 00", search_start)
    if hit_34003:
        hit_off = hit_34003 - trva
        # Use .pdata function_bounds first (fallback to CC CC scan)
        upd_rva, _ = analyzer.function_bounds(hit_34003)
        if upd_rva == hit_34003 or hit_34003 - upd_rva > 0x400:
            for back in range(0x10, 0x300):
                if hit_off - back - 2 >= 0 and text[hit_off - back - 2] == 0xCC and text[hit_off - back - 1] == 0xCC:
                    upd_rva = hit_34003 - back
                    break
        out["InputMgrUpdate"] = upd_rva
        upd_off = upd_rva - trva
        # Scan first 64 bytes of InputMgrUpdate for the helper E8 call (< 0x500000)
        for k in range(0, min(64, text_sz - upd_off - 5)):
            if text[upd_off + k] == 0xE8:
                rel = struct.unpack_from("<i", text, upd_off + k + 1)[0]
                tgt = upd_rva + k + 5 + rel
                if trva <= tgt < 0x500000:
                    out["InputMgrHelperCall"] = tgt
                    break

        for k in range(6, 36):
            if hit_off + k + 5 <= text_sz and text[hit_off + k] == 0xE8:
                rel = struct.unpack_from("<i", text, hit_off + k + 1)[0]
                tgt = hit_34003 + k + 5 + rel
                if tgt > text_sz // 4:
                    out["glfwSetInputMode"] = tgt
                    break

        for k in range(-5, -28, -1):
            if hit_off + k >= 0 and text[hit_off + k] == 0xE8:
                rel = struct.unpack_from("<i", text, hit_off + k + 1)[0]
                tgt = hit_34003 + k + 5 + rel
                if tgt != out["glfwSetInputMode"] and tgt > text_sz // 4:
                    out["glfwSetCursorPos"] = tgt
                    break

        for k in range(18, 56):
            if hit_off + k + 5 <= text_sz and text[hit_off + k] == 0xE8:
                rel = struct.unpack_from("<i", text, hit_off + k + 1)[0]
                tgt = hit_34003 + k + 5 + rel
                if trva <= tgt < 0x500000:
                    out["GetWindowHolder"] = tgt
                    break

    return out


def score_exe(exe_path: Optional[Path] = None, *, run_native_tests: bool = True) -> dict[str, Any]:
    t0 = time.perf_counter()
    target_exe = Path(exe_path) if exe_path else get_nms_exe_path()
    if not target_exe.exists():
        raise FileNotFoundError(f"NMS.exe not found at {target_exe}")

    analyzer = BinaryAnalyzer(target_exe)
    fp = analyzer.fingerprint()

    # Check if .text is SteamStub DRM-encrypted on disk (e.g. 2022 builds; decrypted in RAM at runtime)
    sample_text = analyzer.text[:65536]
    counts = [0] * 256
    for b in sample_text:
        counts[b] += 1
    text_entropy = -sum((c / len(sample_text)) * math.log2(c / len(sample_text)) for c in counts if c) if sample_text else 0.0
    drm_encrypted_on_disk = text_entropy > 7.5

    # Pillar 1 & 2: Run AdaptiveResolver + SignatureGate directly (no redundant PAK/stub/globals work)
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        db_path = tdp / "score_knowledge.db"
        db = KnowledgeDatabase(db_path)
        resolver = AdaptiveResolver(analyzer, db)
        auto_res = resolver.resolve_all(persist_to_db=True)
        domains_matrix = build_domain_matrix(auto_res)

        sig_checks: dict[str, Any] = {}
        for sym_name, sym in sorted(auto_res.symbols.items()):
            off = sym.rva - analyzer.text_rva
            if 0 <= off < len(analyzer.text):
                sig = infer_x64_signature(analyzer.text[off : off + 256], sym.rva)
                chk = verify_signature_contract(
                    sym_name,
                    (),
                    tuple(sig.get("args", ())),
                    prev_size=0,
                    curr_size=int(sig.get("instr_count", 0)),
                )
                sig_checks[sym_name] = {"passed": chk.passed, "reason": chk.reason}

        # Extra 10 OrionCore.cpp native symbols
        ngui_sym = auto_res.symbols.get("NGuiLoadFromMetadata")
        extra_syms = _resolve_orion_core_extra_symbols(analyzer, ngui_load_rva=ngui_sym.rva if ngui_sym else 0)
        extra_ok = sum(1 for v in extra_syms.values() if v > 0)
        total_native_syms = len(auto_res.symbols) + len(extra_syms)
        resolved_native_syms = len(auto_res.symbols) + extra_ok
        p1_score = round(100.0 * resolved_native_syms / max(1, total_native_syms), 2)

        # Pillar 2: Offsets + Invariants + SignatureGate
        sig_passed = sum(1 for v in sig_checks.values() if v.get("passed"))
        sig_total = max(1, len(sig_checks))
        inv_bonus = 100.0 if auto_res.invariants_passed else 0.0
        off_pct = 100.0 * len(auto_res.offsets) / 16.0 if len(auto_res.offsets) <= 16 else 100.0
        p2_score = round((0.4 * off_pct) + (0.4 * inv_bonus) + (0.2 * (100.0 * sig_passed / sig_total)), 2)

        # Pillar 3: Live Gc*Globals Singletons & Fields (relative to globals actually present in this build!)
        from toolchain.reflect.scanners.globals_scanner import GlobalsScanner
        discovered_globals = len(GlobalsScanner(target_exe).discover_all_globals_classes())
        loader = SymbolPackLoader(globals_cache_path=tdp / "globals_cache.json")
        globals_payload = loader.refresh_globals_cache(target_exe)
        gs = globals_payload.get("globals", {})
        expected_globals = max(discovered_globals, 20)
        resolved_globals = sum(1 for g in gs.values() if int(g.get("rva", "0x0"), 16) > 0)
        total_global_fields = sum(len(g.get("fields", {})) for g in gs.values())
        g_cov = min(100.0, 100.0 * resolved_globals / expected_globals)
        f_cov = min(100.0, 100.0 * total_global_fields / 4500.0)
        p3_score = round(0.6 * g_cov + 0.4 * f_cov, 2)

        # Pillar 4: Zero-Day MBIN Schema & Table Layouts
        reg = SchemaRegistry.load_or_extract(target_exe, cache_path=tdp / "schema_cache.json", force=True)
        tls = TableLayoutScanner(reg)
        table_results: dict[str, Any] = {}
        tables_ok = 0
        for tbl in CORE_TABLES:
            lay = tls.inspect_table(tbl)
            ok = bool(lay and lay.element_stride > 0 and len(lay.fields) > 0)
            if ok:
                tables_ok += 1
            table_results[tbl] = lay.to_dict() if lay else None
        p4_score = round(100.0 * tables_ok / len(CORE_TABLES), 2)

        # Pillar 5: Semantic Recovery Stress Test
        db = KnowledgeDatabase(db_path)
        resolver = AdaptiveResolver(analyzer, db)
        decoys = [v.rva for v in auto_res.symbols.values()]
        sem_ok = 0
        sem_details: dict[str, Any] = {}
        for sym_name in SEMANTIC_RECOVERY_TARGETS:
            sym = auto_res.symbols.get(sym_name)
            ref_fp = db.get_latest_fingerprint(sym_name)
            if not sym or not ref_fp:
                sem_details[sym_name] = {"recovered": False, "similarity": 0.0}
                continue
            candidates = sorted(set([sym.rva] + [d for d in decoys if d != sym.rva][:4]))
            rec = resolver.recover_symbol_from_candidates(sym_name, candidates, ref_fp)
            ok = bool(rec and rec.rva == sym.rva and (rec.semantic_similarity or 0.0) >= 0.95)
            if ok:
                sem_ok += 1
            sem_details[sym_name] = {
                "recovered": ok,
                "expected_rva": f"0x{sym.rva:X}",
                "picked_rva": f"0x{rec.rva:X}" if rec else None,
                "similarity": round(float(rec.semantic_similarity or 0.0), 4) if rec else 0.0,
            }
        p5_score = round(100.0 * sem_ok / len(SEMANTIC_RECOVERY_TARGETS), 2)

    # Pillar 6: Native C++ Luau Runtime Tests
    native_exe = ROOT / "runtime" / "tests" / "orion_luau_tests.exe"
    native_passed = False
    native_ran = False
    if run_native_tests and native_exe.exists():
        native_ran = True
        proc = subprocess.run([str(native_exe)], capture_output=True, text=True, timeout=60)
        native_passed = proc.returncode == 0 and "[ALL TESTS PASSED]" in proc.stdout
    p6_score = 100.0 if (not native_ran or native_passed) else 0.0

    # Check Wwise native export (?PostEvent@SoundEngine@AK@@...) in PE Export Table (directory index 0!)
    wwise_export_ok = False
    try:
        analyzer.pe.parse_data_directories(directories=[0])  # IMAGE_DIRECTORY_ENTRY_EXPORT
        if hasattr(analyzer.pe, "DIRECTORY_ENTRY_EXPORT"):
            for exp in analyzer.pe.DIRECTORY_ENTRY_EXPORT.symbols:
                if exp.name and b"PostEvent@SoundEngine@AK@@" in exp.name:
                    wwise_export_ok = True
                    break
    except Exception:
        pass

    # Weighted Overall Score
    if native_ran:
        overall = round(
            0.25 * p1_score
            + 0.15 * p2_score
            + 0.25 * p3_score
            + 0.15 * p4_score
            + 0.10 * p5_score
            + 0.10 * p6_score,
            2,
        )
    else:
        overall = round(
            (0.25 * p1_score + 0.15 * p2_score + 0.25 * p3_score + 0.15 * p4_score + 0.10 * p5_score) / 0.90,
            2,
        )

    # Community Mod Survival Verdict by Mod Type
    ui_core_ok = bool(
        auto_res.symbols.get("NGuiLoadFromMetadata")
        and extra_syms.get("NGuiElement_Render")
        and auto_res.symbols.get("FrontendUpdateRender")
        and extra_syms.get("InputMgrUpdate")
        and extra_syms.get("glfwSetInputMode")
    )
    player_env_ok = (
        domains_matrix.get("Player State") == "VERIFIED"
        and domains_matrix.get("Environment State") == "VERIFIED"
    )
    globals_ratio = resolved_globals / max(1, expected_globals)
    mod_survival: dict[str, str] = {
        "Audio / Music (miniaudio)": "SURVIVES",
        "Shaders / Reshade (Vulkan)": "SURVIVES",
        "Globals Tuning (Gc*Globals)": "SURVIVES" if (globals_ratio >= 0.90 and total_global_fields >= 4000) else ("DEGRADED" if resolved_globals >= 20 else "BROKEN"),
        "MBIN Tables (Items/Recipes/Tech)": "SURVIVES" if tables_ok == len(CORE_TABLES) else ("DEGRADED" if tables_ok > 0 else "BROKEN"),
        "Player & Environment (Units/Planet)": "SURVIVES" if player_env_ok else "BROKEN",
        "Custom UI & Input (NGui/Cursor)": "SURVIVES" if ui_core_ok else "SAFE_MODE",
        "Wwise Native SFX": "SURVIVES" if wwise_export_ok else "DISABLED",
    }
    surviving_cats = sum(1 for v in mod_survival.values() if v == "SURVIVES")
    degraded_cats = sum(1 for v in mod_survival.values() if v == "DEGRADED")
    total_cats = len(mod_survival)
    survival_pct = round(100.0 * (surviving_cats + 0.5 * degraded_cats) / total_cats, 1)
    if drm_encrypted_on_disk:
        survival_verdict = "DRM_DISK_ENCRYPTED"
    else:
        survival_verdict = (
            "ALL_SURVIVE" if surviving_cats == total_cats
            else ("MOST_SURVIVE" if surviving_cats >= 5 else ("PARTIAL" if surviving_cats >= 3 else "BROKEN"))
        )

    elapsed_s = round(time.perf_counter() - t0, 2)
    payload: dict[str, Any] = {
        "build_id": fp.build_id,
        "pe_timestamp": fp.pe_timestamp,
        "image_size": f"0x{fp.image_size:X}",
        "text_hash": fp.text_hash,
        "exe_mb": round(fp.exe_size / 1048576, 2),
        "elapsed_sec": elapsed_s,
        "overall_score": overall,
        "survival_pct": survival_pct,
        "survival_counts": f"{surviving_cats}/{total_cats}",
        "survival_verdict": survival_verdict,
        "drm_encrypted_on_disk": drm_encrypted_on_disk,
        "text_entropy": round(text_entropy, 2),
        "mod_survival": mod_survival,
        "wwise_export_ok": wwise_export_ok,
        "pillars": {
            "1_native_symbols_20": {
                "score": p1_score,
                "weight": "25%",
                "resolved": resolved_native_syms,
                "total": total_native_syms,
                "autopilot_symbols": len(auto_res.symbols),
                "orion_core_extra": {k: f"0x{v:X}" if v else None for k, v in extra_syms.items()},
            },
            "2_offsets_invariants_siggate": {
                "score": p2_score,
                "weight": "15%",
                "offsets_derived": len(auto_res.offsets),
                "invariants_passed": auto_res.invariants_passed,
                "signature_gate_passed": f"{sig_passed}/{sig_total}",
                "domains": domains_matrix,
            },
            "3_live_globals_and_fields": {
                "score": p3_score,
                "weight": "25%",
                "singletons_resolved": resolved_globals,
                "singletons_expected": expected_globals,
                "fields_resolved": total_global_fields,
            },
            "4_mbin_schema_table_layouts": {
                "score": p4_score,
                "weight": "15%",
                "tables_resolved": tables_ok,
                "tables_total": len(CORE_TABLES),
                "tables": table_results,
            },
            "5_semantic_recovery": {
                "score": p5_score,
                "weight": "10%",
                "recovered": sem_ok,
                "total": len(SEMANTIC_RECOVERY_TARGETS),
                "details": sem_details,
            },
            "6_native_luau_runtime": {
                "score": p6_score,
                "weight": "10%" if native_ran else "0% (skipped)",
                "ran": native_ran,
                "passed": native_passed,
            },
        },
    }

    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        f"# Orion NLM — Comprehensive EXE Score (`{fp.build_id}`)",
        "",
        f"- **EXE:** `{target_exe}` ({payload['exe_mb']} MB)",
        f"- **PE Timestamp:** `{fp.pe_timestamp}` | **Image Size:** `{payload['image_size']}` | **`.text` Hash:** `{fp.text_hash}`",
        f"- **Overall New Score:** **{overall}%** (completed in {elapsed_s}s)",
        "",
        "## Pillar Breakdown",
        "",
        "| Pillar | Weight | Score | Details |",
        "|---|---:|---:|---|",
        f"| 1. Native Functions & Hooks | 25% | **{p1_score}%** | {resolved_native_syms}/{total_native_syms} symbols (10 Autopilot + {extra_ok}/10 OrionCore extra) |",
        f"| 2. Offsets, Invariants & SigGate | 15% | **{p2_score}%** | {len(auto_res.offsets)} offsets, invariants={auto_res.invariants_passed}, SigGate={sig_passed}/{sig_total} |",
        f"| 3. Live `Gc*Globals` & Fields | 25% | **{p3_score}%** | {resolved_globals}/{expected_globals} singletons, {total_global_fields} fields |",
        f"| 4. Zero-Day MBIN Table Layouts | 15% | **{p4_score}%** | {tables_ok}/{len(CORE_TABLES)} core tables |",
        f"| 5. Semantic Recovery Stress Test | 10% | **{p5_score}%** | {sem_ok}/{len(SEMANTIC_RECOVERY_TARGETS)} recovered against decoys |",
        f"| 6. Native C++ Luau Runtime | 10% | **{p6_score}%** | {'PASSED' if native_passed else ('SKIPPED' if not native_ran else 'FAILED')} |",
        "",
        "## Extra `OrionCore.cpp` Symbols Resolved",
        "",
        "| Symbol | RVA |",
        "|---|---|",
    ]
    for k, v in extra_syms.items():
        md_lines.append(f"| `{k}` | `{f'0x{v:X}' if v else 'UNRESOLVED'}` |")
    REPORT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Comprehensive Multi-Pillar NMS.exe Scorer")
    parser.add_argument("--exe", type=Path, default=None, help="Path to NMS.exe (defaults to detected Steam install)")
    parser.add_argument("--no-native", action="store_true", help="Skip running runtime/tests/orion_luau_tests.exe")
    args = parser.parse_args()

    res = score_exe(args.exe, run_native_tests=not args.no_native)
    print(f"\n[Orion Comprehensive EXE Score] Build {res['build_id']} ({res['pe_timestamp']}) — {res['exe_mb']} MB")
    print(f"  OVERALL SCORE : {res['overall_score']}%  (elapsed: {res['elapsed_sec']}s)")
    for k, p in res["pillars"].items():
        print(f"  - {k:<30} [{p['weight']:>3}] : {p['score']}%")
    print(f"  Report MD     : {REPORT_MD}")
    print(f"  Report JSON   : {REPORT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
