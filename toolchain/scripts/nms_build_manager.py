"""OrionCore DevTool — Interactive NMS Historical Build Downloader, Autopilot Tester & Switcher.

Allows any OrionCore developer to:
  1. Download any historical Steam manifest of No Man's Sky (App 275850 / Depot 275851):
     - EXE-only (~89 MB, fast offline OrionReflect / Autopilot testing)
     - Full game build (~31 GB, in-game testing in a separate folder)
  2. Automatically run `Orion Update Autopilot` against the downloaded `NMS.exe`
     and diff it against the current build.
  3. Safely swap between `No Man's Sky` (current) and `No Man's Sky OLD` without losing files.

Usage:
  python tools/nms_build_manager.py              # Interactive menu
  python tools/nms_build_manager.py download --manifest 1377104383665151456 --mode exe --username myuser
  python tools/nms_build_manager.py switch old
  python tools/nms_build_manager.py switch current
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import ORION_RE_ROOT, detect_nms_game_dir
from toolchain.reflect.autopilot import run_autopilot
from toolchain.reflect.learning.historical_comparison import diff_build_caches

APP_ID = "275850"
DEPOT_ID = "275851"
DD_DIR = ORION_RE_ROOT / "DepotDownloader"
DD_EXE = DD_DIR / "DepotDownloader.exe"
FILELIST_PATH = DD_DIR / "filelist.txt"


def ensure_depot_downloader() -> Path:
    """Ensure official SteamRE/DepotDownloader is available locally."""
    if DD_EXE.exists():
        if not FILELIST_PATH.exists():
            FILELIST_PATH.write_text("Binaries/NMS.exe\n", encoding="ascii")
        return DD_EXE

    DD_DIR.mkdir(parents=True, exist_ok=True)
    print("[BuildManager] DepotDownloader not found. Fetching latest official Windows x64 release...")
    req = urllib.request.Request(
        "https://api.github.com/repos/SteamRE/DepotDownloader/releases/latest",
        headers={"User-Agent": "OrionCore-BuildManager"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        rel = json.loads(resp.read().decode("utf-8"))
    asset = next((a for a in rel.get("assets", []) if a["name"].endswith("windows-x64.zip")), None)
    if not asset:
        raise RuntimeError("Could not locate windows-x64.zip in DepotDownloader GitHub releases.")
    zip_path = DD_DIR / asset["name"]
    urllib.request.urlretrieve(asset["browser_download_url"], zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(DD_DIR)
    zip_path.unlink(missing_ok=True)
    FILELIST_PATH.write_text("Binaries/NMS.exe\n", encoding="ascii")
    print(f"[BuildManager] Installed DepotDownloader at {DD_EXE}")
    return DD_EXE


def download_build(
    manifest_id: str,
    mode: str,
    username: str,
    *,
    dest_dir: Optional[Path] = None,
    max_downloads: int = 16,
    run_autopilot_after: bool = True,
) -> int:
    dd = ensure_depot_downloader()
    mode = mode.lower().strip()
    if mode not in ("exe", "full"):
        raise ValueError("mode must be 'exe' or 'full'")

    if dest_dir is None:
        if mode == "exe":
            dest_dir = ORION_RE_ROOT / f"old_build_{manifest_id}"
        else:
            nms_dir = detect_nms_game_dir()
            common_dir = nms_dir.parent if nms_dir else Path(os.environ.get("STEAM_COMMON_DIR", r"C:\Program Files (x86)\Steam\steamapps\common"))
            dest_dir = common_dir / f"No Man's Sky OLD ({manifest_id})"

    cmd = [
        str(dd),
        "-app", APP_ID,
        "-depot", DEPOT_ID,
        "-manifest", manifest_id,
        "-dir", str(dest_dir),
        "-max-downloads", str(max_downloads),
        "-username", username,
    ]
    if mode == "exe":
        cmd += ["-filelist", str(FILELIST_PATH)]

    print(f"\n[BuildManager] Downloading manifest {manifest_id} (mode={mode}) -> {dest_dir}")
    res = subprocess.run(cmd, cwd=str(DD_DIR))
    if res.returncode != 0:
        print(f"[BuildManager] DepotDownloader exited with code {res.returncode}")
        return res.returncode

    exe_path = dest_dir / "Binaries" / "NMS.exe"
    if run_autopilot_after and exe_path.exists():
        print(f"\n[BuildManager] Running Orion Update Autopilot (isolated) on {exe_path}...")
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            out = run_autopilot(
                exe_path,
                db_path=tdp / "k.db",
                current_dir=tdp / "cur",
                historical_dir=tdp / "hist",
                reports_dir=tdp / "rep",
            )
            rep = out["report"]
            print(f"  Build: {rep['build_id']} ({rep['pe_timestamp']}) | Compatibility: {rep['compatibility_pct']}%")
            for d, st in rep["domains"].items():
                print(f"    - {d:<22}: {st}")
            cur_cache_path = ROOT / "toolchain" / "reflect" / "cache" / "current" / "orion_reflect_cache.json"
            if cur_cache_path.exists():
                cur_cache = json.loads(cur_cache_path.read_text(encoding="utf-8"))
                old_cache = json.loads(Path(out["current_json"]).read_text(encoding="utf-8"))
                diff = diff_build_caches(old_cache, cur_cache)
                print(f"  RVAs changed vs current: {len(diff['rva_changes'])} | Offsets changed: {len(diff['offset_changes'])}")
                for k, v in diff["offset_changes"].items():
                    print(f"    * {k}: {v['old']} -> {v['new']} ({v['delta']})")
    return 0


def switch_build(target: str, old_folder_name: str = "No Man's Sky OLD") -> int:
    nms_dir = detect_nms_game_dir()
    common_dir = nms_dir.parent if nms_dir else Path(os.environ.get("STEAM_COMMON_DIR", r"C:\Program Files (x86)\Steam\steamapps\common"))
    active = common_dir / "No Man's Sky"
    old_dir = common_dir / old_folder_name
    cur_bak = common_dir / "No Man's Sky CURRENT"

    mode = target.lower().strip()
    if mode == "old":
        if not old_dir.exists():
            print(f"[BuildManager] Old build folder not found: {old_dir}")
            return 1
        if cur_bak.exists():
            print("[BuildManager] Already switched to OLD (No Man's Sky CURRENT already exists).")
            return 1
        # Copy GAMEDATA\MODS from current into old if present
        cur_mods = active / "GAMEDATA" / "MODS"
        old_mods = old_dir / "GAMEDATA" / "MODS"
        if cur_mods.exists() and not old_mods.exists():
            shutil.copytree(cur_mods, old_mods)
        active.rename(cur_bak)
        old_dir.rename(active)
        print(f"[BuildManager] Switched active game to OLD build. Current backed up at: {cur_bak}")
        return 0
    if mode == "current":
        if not cur_bak.exists():
            print("[BuildManager] Already on CURRENT build.")
            return 1
        active.rename(old_dir)
        cur_bak.rename(active)
        print(f"[BuildManager] Restored CURRENT build. Old build stored at: {old_dir}")
        return 0
    print("[BuildManager] target must be 'old' or 'current'")
    return 1


def interactive_menu() -> int:
    print("============================================================")
    print("  OrionCore DevTool — NMS Historical Build Manager")
    print("============================================================")
    print("  [1] Download historical build (EXE only ~89 MB OR Full ~31 GB)")
    print("  [2] Switch active game folder to OLD build")
    print("  [3] Restore active game folder to CURRENT build")
    print("  [0] Exit")
    choice = input("\nSelect an option: ").strip()

    if choice == "1":
        manifest = input("Enter Steam Manifest ID (Depot 275851): ").strip()
        if not manifest.isdigit():
            print("Invalid manifest ID.")
            return 1
        m_choice = input("Download mode — [1] EXE only (~89 MB) or [2] Full game (~31 GB) [1]: ").strip() or "1"
        mode = "exe" if m_choice == "1" else "full"
        user = input("Steam username: ").strip()
        if not user:
            print("Username is required.")
            return 1
        return download_build(manifest, mode, user, run_autopilot_after=True)
    if choice == "2":
        folder = input("Old build folder name [No Man's Sky OLD]: ").strip() or "No Man's Sky OLD"
        return switch_build("old", old_folder_name=folder)
    if choice == "3":
        folder = input("Old build folder name [No Man's Sky OLD]: ").strip() or "No Man's Sky OLD"
        return switch_build("current", old_folder_name=folder)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OrionCore DevTool — NMS Historical Build Manager")
    sub = parser.add_subparsers(dest="cmd")

    p_dl = sub.add_parser("download", help="Download a historical NMS manifest")
    p_dl.add_argument("--manifest", required=True, help="Steam Manifest ID for Depot 275851")
    p_dl.add_argument("--mode", choices=("exe", "full"), default="exe", help="exe (~89 MB) or full (~31 GB)")
    p_dl.add_argument("--username", required=True, help="Steam login username")
    p_dl.add_argument("--dest", type=Path, default=None, help="Optional destination directory")
    p_dl.add_argument("--no-autopilot", action="store_true", help="Skip running Orion Update Autopilot after download")

    p_sw = sub.add_parser("switch", help="Switch active NMS folder between old and current")
    p_sw.add_argument("target", choices=("old", "current"))
    p_sw.add_argument("--old-folder", default="No Man's Sky OLD")

    args = parser.parse_args(argv)
    if not args.cmd:
        return interactive_menu()
    if args.cmd == "download":
        return download_build(
            args.manifest,
            args.mode,
            args.username,
            dest_dir=args.dest,
            run_autopilot_after=not args.no_autopilot,
        )
    if args.cmd == "switch":
        return switch_build(args.target, old_folder_name=args.old_folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


