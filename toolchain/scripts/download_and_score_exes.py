"""Orion NLM — Multi-Year NMS.exe Downloader (EXE-only) & Comprehensive Scorer.

Selects:
  - The 4 most recent manifests (Nov 2026)
  - 10 evenly-sampled historical manifests spanning 2026 -> 2019 (7 years!)

Uses `D:\\NMS_RE\\DepotDownloader\\DepotDownloader.exe` with `-filelist` (`Binaries/NMS.exe`)
so only the ~55-88 MB executable is downloaded per build (skipping ~30 GB of PAKs).
Supports `--analyze-only` to immediately score all locally available EXEs, or `--download`
to sign in once with Steam credentials and fetch any missing EXEs before scoring.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.scripts.score_nms_exe import score_exe
from toolchain.ui_tokens.config import get_nms_exe_path

RE_ROOT = Path(os.environ.get("ORION_RE_ROOT", str(ROOT / "toolchain" / "reflect" / "cache")))
HIST_EXES_DIR = RE_ROOT / "historical_exes"
DD_DIR = RE_ROOT / "DepotDownloader"
DD_EXE = DD_DIR / "DepotDownloader.exe"
FILELIST_PATH = DD_DIR / "filelist.txt"

REPORT_MD = ROOT / "docs" / "compatibility" / "MULTI_YEAR_COMPREHENSIVE_SCORE.md"
REPORT_JSON = ROOT / "docs" / "compatibility" / "MULTI_YEAR_COMPREHENSIVE_SCORE.json"

# 4 most recent + 10 sampled across 2026 -> 2019 (14 total)
TARGET_BUILDS: list[tuple[str, str, str]] = [
    # --- 4 Most Recent ---
    ("2026-11-25 (Current)", "9003219725584814391", "0m_2026_11_25"),
    ("2026-11-25 (11:00)", "9173339255682368500", "0m_2026_11_25_am"),
    ("2026-11-09 (18d ago)", "80048799343616017", "0m_2026_11_09"),
    ("2026-11-02 (25d ago)", "3089640147238314487", "0m_2026_11_02"),
    # --- 10 Sampled Historical (2026 -> 2019) ---
    ("2026-09-09 (2m ago)", "1377104383665151456", "2m_2026_09"),
    ("2026-05-28 (6m ago)", "837165560699894907", "6m_2026_05"),
    ("2025-11-20 (1y ago)", "7317998699872032765", "1y_2025_11"),
    ("2025-06-12 (1.5y ago)", "800307340952320786", "1.5y_2025_06"),
    ("2024-11-21 (2y ago)", "1754872274742649076", "2y_2024_11"),
    ("2023-12-15 (3y ago)", "5499000969138845598", "3y_2023_12"),
    ("2022-11-23 (4y ago)", "7201066526875488285", "4y_2022_11"),
    ("2021-11-26 (5y ago)", "4727933599285509319", "5y_2021_11"),
    ("2020-11-30 (6y ago)", "4568777548084771786", "6y_2020_11"),
    ("2019-11-07 (7y ago)", "3316653034691579082", "7y_2019_11"),
]


def resolve_exe_for_manifest(manifest_id: str, slug: str) -> Path | None:
    if manifest_id == "9003219725584814391":
        cur = get_nms_exe_path()
        if cur.exists():
            return cur
    if manifest_id == "1377104383665151456":
        old = RE_ROOT / "old_build_1377104383665151456" / "Binaries" / "NMS.exe"
        if old.exists():
            return old
    for cand in HIST_EXES_DIR.glob(f"*_{manifest_id}/Binaries/NMS.exe"):
        if cand.exists():
            return cand
    direct = HIST_EXES_DIR / f"{slug}_{manifest_id}" / "Binaries" / "NMS.exe"
    return direct if direct.exists() else None


def download_missing() -> None:
    if not DD_EXE.exists():
        raise FileNotFoundError(f"DepotDownloader.exe not found at {DD_EXE}")
    if not FILELIST_PATH.exists():
        FILELIST_PATH.write_text("Binaries/NMS.exe\n", encoding="ascii")

    missing = [(lbl, mid, slug) for lbl, mid, slug in TARGET_BUILDS if resolve_exe_for_manifest(mid, slug) is None]
    if not missing:
        print("[Downloader] Todos os 14 EXEs ja estao baixados!")
        return

    print(f"[Downloader] {len(missing)} EXE(s) faltando (~55-88 MB cada). Apenas Binaries/NMS.exe sera baixado.")
    username = input("Steam username (apenas em memoria): ").strip()
    if not username:
        raise SystemExit("Username obrigatorio.")
    password = getpass.getpass("Steam password (apenas em memoria): ")

    for idx, (lbl, mid, slug) in enumerate(missing, 1):
        dest = HIST_EXES_DIR / f"{slug}_{mid}"
        print(f"\n[{idx}/{len(missing)}] Baixando {lbl} (manifest {mid}) -> {dest}")
        cmd = [
            str(DD_EXE),
            "-app", "275850",
            "-depot", "275851",
            "-manifest", mid,
            "-filelist", str(FILELIST_PATH),
            "-dir", str(dest),
            "-max-downloads", "16",
            "-remember-password",
            "-username", username,
            "-password", password,
        ]
        res = subprocess.run(cmd, cwd=str(DD_DIR))
        if res.returncode != 0:
            print(f"[Downloader] Aviso: falha ao baixar {lbl} (code={res.returncode}), continuando...")


def _score_one_worker(args: tuple[str, str, str]) -> dict[str, Any]:
    lbl, mid, exe_str = args
    exe = Path(exe_str)
    try:
        res = score_exe(exe, run_native_tests=False)
        p = res["pillars"]
        return {
            "label": lbl,
            "manifest": mid,
            "build_id": res["build_id"],
            "pe_timestamp": res["pe_timestamp"],
            "exe_mb": res["exe_mb"],
            "overall_score": res["overall_score"],
            "p1_native_20": p["1_native_symbols_20"]["score"],
            "p1_resolved": f"{p['1_native_symbols_20']['resolved']}/{p['1_native_symbols_20']['total']}",
            "p2_offsets_inv": p["2_offsets_invariants_siggate"]["score"],
            "p3_globals_fields": p["3_live_globals_and_fields"]["score"],
            "p3_singletons": f"{p['3_live_globals_and_fields']['singletons_resolved']}/{p['3_live_globals_and_fields']['singletons_expected']}",
            "p3_fields": p["3_live_globals_and_fields"]["fields_resolved"],
            "p4_tables": p["4_mbin_schema_table_layouts"]["score"],
            "p5_semantic": p["5_semantic_recovery"]["score"],
            "survival_pct": res["survival_pct"],
            "survival_counts": res["survival_counts"],
            "survival_verdict": res["survival_verdict"],
            "mod_survival": res["mod_survival"],
            "elapsed_sec": res["elapsed_sec"],
        }
    except Exception as exc:
        return {
            "label": lbl,
            "manifest": mid,
            "build_id": "ERROR",
            "pe_timestamp": "-",
            "exe_mb": round(exe.stat().st_size / 1048576, 2),
            "overall_score": 0.0,
            "error": str(exc),
        }


def analyze_all(workers: int | None = None) -> list[dict[str, Any]]:
    tasks: list[tuple[str, str, str]] = []
    for lbl, mid, slug in reversed(TARGET_BUILDS):
        exe = resolve_exe_for_manifest(mid, slug)
        if exe is None:
            print(f"  [SKIP] {lbl:<24} (manifest {mid}) — nao baixado")
        else:
            tasks.append((lbl, mid, str(exe)))

    max_workers = workers or min(len(tasks), max(1, (os.cpu_count() or 4) // 2))
    print(f"  [PARALLEL] Analisando {len(tasks)} EXEs com {max_workers} processos em paralelo...", flush=True)
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        rows = list(pool.map(_score_one_worker, tasks))
    for r in rows:
        print(f"  [DONE] {r['label']:<24} -> {r['overall_score']}% ({r.get('elapsed_sec', '?')}s)")

    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    lines = [
        "# Orion NLM — Multi-Year Comprehensive `NMS.exe` Benchmark",
        "",
        "Multi-pillar score (20 native symbols + Offsets/Invariants + 34 Globals/5000+ fields + 9 MBIN tables + Semantic Recovery) + Mod Survival Verdict.",
        "",
        "| Date / Age | Build | **Overall Score** | **Survival** | Globals | Tables | UI/Input | Player/Env | Wwise |",
        "|---|---|---:|---|---|---|---|---|---|",
    ]
    for r in rows:
        if r.get("error"):
            lines.append(f"| {r['label']} | `ERROR` | **0.0%** | `ERROR` | - | - | - | - | - |")
        else:
            ms = r["mod_survival"]
            lines.append(
                f"| {r['label']} | `{r['build_id']}` | **{r['overall_score']}%** | **{r['survival_pct']}%** ({r['survival_counts']}) `{r['survival_verdict']}` | "
                f"`{ms['Globals Tuning (Gc*Globals)']}` | `{ms['MBIN Tables (Items/Recipes/Tech)']}` | "
                f"`{ms['Custom UI & Input (NGui/Cursor)']}` | `{ms['Player & Environment (Units/Planet)']}` | `{ms['Wwise Native SFX']}` |"
            )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n[Benchmark] Relatorio salvo em {REPORT_MD} ({len(rows)} builds analisadas)")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-Year NMS.exe Downloader & Comprehensive Scorer")
    parser.add_argument("--download", action="store_true", help="Baixar apenas Binaries/NMS.exe dos manifests faltantes via DepotDownloader")
    parser.add_argument("--analyze-only", action="store_true", help="Apenas pontuar os NMS.exe ja existentes localmente")
    args = parser.parse_args()

    if args.download:
        download_missing()
    analyze_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
