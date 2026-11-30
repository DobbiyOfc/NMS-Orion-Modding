"""OrionCore v5.0 — 4-Year Historical NMS.exe Benchmark & Knowledge Evolution Runner.

Downloads (optionally, using user's interactive Steam login — NEVER storing credentials)
only `Binaries/NMS.exe` (~80 MB each) across 8 milestone builds spanning 4 years (2022 -> 2026),
runs `Orion Update Autopilot v5.0` chronologically (oldest -> newest) feeding a shared
Historical Knowledge Database, and writes a complete Markdown + JSON compatibility report.

Usage:
  python tools/benchmark_historical_builds.py --analyze          # Analyze already-downloaded EXEs
  python tools/benchmark_historical_builds.py --download         # Prompt Steam login once, download missing EXEs, then analyze
"""

from __future__ import annotations

import argparse
import getpass
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import ORION_RE_ROOT, get_nms_exe_path
from toolchain.reflect.autopilot import run_autopilot
from tools.nms_build_manager import APP_ID, DEPOT_ID, DD_DIR, FILELIST_PATH, ensure_depot_downloader

# 8 chronological milestones spanning 4 years (2022 -> 2026)
MILESTONES: list[tuple[str, str, str]] = [
    ("2022-11-23 (4y ago)", "7201066526875488285", "4y_2022_11"),
    ("2023-12-15 (3y ago)", "5499000969138845598", "3y_2023_12"),
    ("2024-11-21 (2y ago)", "1754872274742649076", "2y_2024_11"),
    ("2025-06-12 (1.5y ago)", "800307340952320786", "1.5y_2025_06"),
    ("2025-11-20 (1y ago)", "7317998699872032765", "1y_2025_11"),
    ("2026-05-28 (6m ago)", "837165560699894907", "6m_2026_05"),
    ("2026-09-09 (2m ago)", "1377104383665151456", "2m_2026_09"),
    ("2026-11-25 (Current)", "9003219725584814391", "0m_2026_11"),
]

HIST_EXES_DIR = ORION_RE_ROOT / "historical_exes"
REPORT_MD = ROOT / "docs" / "compatibility" / "4YEAR_BENCHMARK.md"
REPORT_JSON = ROOT / "docs" / "compatibility" / "4YEAR_BENCHMARK.json"


def resolve_local_exe(manifest_id: str, slug: str) -> Path | None:
    if manifest_id == "9003219725584814391":
        cur = get_nms_exe_path()
        if cur.exists():
            return cur
    if manifest_id == "1377104383665151456":
        existing = ORION_RE_ROOT / "old_build_1377104383665151456" / "Binaries" / "NMS.exe"
        if existing.exists():
            return existing
    cand = HIST_EXES_DIR / f"{slug}_{manifest_id}" / "Binaries" / "NMS.exe"
    return cand if cand.exists() else None


def _read_password_masked(prompt: str) -> str:
    """Read password from Windows console echoing `*` per character (never saved to disk)."""
    try:
        import msvcrt
    except ImportError:
        return getpass.getpass(prompt)
    sys.stdout.write(prompt)
    sys.stdout.flush()
    chars: list[str] = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            sys.stdout.write("\n")
            sys.stdout.flush()
            return "".join(chars)
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch == "\b":
            if chars:
                chars.pop()
                sys.stdout.write("\b \b")
                sys.stdout.flush()
        else:
            chars.append(ch)
            sys.stdout.write("*")
            sys.stdout.flush()


def download_missing_exes() -> None:
    dd = ensure_depot_downloader()
    missing = [(lbl, mid, slug) for lbl, mid, slug in MILESTONES if resolve_local_exe(mid, slug) is None]
    if not missing:
        print("[Benchmark] All 8 milestone EXEs are already downloaded!")
        return

    print(f"[Benchmark] {len(missing)} milestone EXE(s) (~80 MB each) need to be downloaded.")
    username = input("Steam username (kept in memory only, never saved): ").strip()
    if not username:
        raise SystemExit("Username required.")
    password = _read_password_masked("Steam password (kept in memory only, never saved): ")

    for lbl, mid, slug in missing:
        dest = HIST_EXES_DIR / f"{slug}_{mid}"
        print(f"\n[Benchmark] Downloading {lbl} (manifest {mid}) -> {dest}")
        cmd = [
            str(dd),
            "-app", APP_ID,
            "-depot", DEPOT_ID,
            "-manifest", mid,
            "-filelist", str(FILELIST_PATH),
            "-dir", str(dest),
            "-username", username,
            "-password", password,
        ]
        res = subprocess.run(cmd, cwd=str(DD_DIR))
        if res.returncode != 0:
            print(f"[Benchmark] Warning: failed to download {lbl} (code={res.returncode}), continuing...")


def run_benchmark() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        shared_db = tdp / "benchmark_knowledge.db"

        for lbl, mid, slug in MILESTONES:
            exe = resolve_local_exe(mid, slug)
            if exe is None:
                print(f"  [SKIP] {lbl:<22} (manifest {mid}) — EXE not downloaded yet")
                continue
            print(f"  [RUN]  {lbl:<22} ({exe.stat().st_size / 1048576:.1f} MB)...", flush=True)
            out = run_autopilot(
                exe,
                db_path=shared_db,
                current_dir=tdp / f"cur_{slug}",
                historical_dir=tdp / "historical",
                reports_dir=tdp / f"rep_{slug}",
            )
            rep = out["report"]
            cache = json.loads(Path(out["current_json"]).read_text(encoding="utf-8"))
            offs = cache.get("offsets", {})
            rows.append(
                {
                    "label": lbl,
                    "manifest": mid,
                    "build_id": rep["build_id"],
                    "pe_timestamp": rep["pe_timestamp"],
                    "exe_mb": round(exe.stat().st_size / 1048576, 2),
                    "compatibility_pct": rep["compatibility_pct"],
                    "symbols_resolved": rep["symbols_resolved"],
                    "unresolved": rep["symbols_unresolved"],
                    "offsets_derived": rep["offsets_derived"],
                    "invariants_passed": rep["invariants_passed"],
                    "domains": rep["domains"],
                    "key_offsets": {
                        "gapp_player_env": offs.get("gapp_player_env"),
                        "gapp_player_state": offs.get("gapp_player_state"),
                        "ps_units": offs.get("ps_units"),
                        "ps_location": offs.get("ps_location"),
                    },
                }
            )

    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    lines = [
        "# OrionCore v5.0 — Multi-Year Historical Compatibility Benchmark",
        "",
        "Automated chronological test of `Orion Update Autopilot v5.0` across real Steam `NMS.exe` builds (zero manual intervention, zero C++ recompilation).",
        "",
        "| Date / Age | Build | Size | Compat | Symbols | Offsets | Player | Env | Universe | UI | Interact | Ship | `gapp_player_env` | `gapp_player_state` | `ps_units` |",
        "|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        d = r["domains"]
        ko = r["key_offsets"]
        lines.append(
            f"| {r['label']} | `{r['build_id']}` | {r['exe_mb']} MB | **{r['compatibility_pct']}%** | "
            f"{r['symbols_resolved']} | {r['offsets_derived']} | "
            f"`{d['Player State']}` | `{d['Environment State']}` | `{d['Universe Address']}` | "
            f"`{d['UI Tracker']}` | `{d['World Interact Hook']}` | `{d['Ship Ownership Hook']}` | "
            f"`{ko['gapp_player_env']}` | `{ko['gapp_player_state']}` | `{ko['ps_units']}` |"
        )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n[Benchmark] Wrote {REPORT_MD} ({len(rows)} builds analyzed)")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="4-Year Historical NMS.exe Benchmark for OrionReflect v5.0")
    parser.add_argument("--download", action="store_true", help="Download missing milestone EXEs (~80 MB each)")
    parser.add_argument("--analyze", action="store_true", help="Run chronological Autopilot benchmark on available EXEs")
    args = parser.parse_args()

    if not args.download and not args.analyze:
        args.analyze = True
    if args.download:
        download_missing_exes()
    if args.analyze or args.download:
        run_benchmark()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

