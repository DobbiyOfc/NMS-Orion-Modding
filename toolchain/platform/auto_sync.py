"""OrionAutoSync v2.0 — Self-Healing Zero-Maintenance NMS Update Orchestrator.

Automatically detects Steam/GOG/GamePass updates to No Man's Sky by fingerprinting
`NMS.exe` (PE TimeDateStamp + file size) and `GAMEDATA/PCBANKS/*.pak` (sizes + mtimes).

When an update is detected (or `--force` is passed), executes the full 5-stage
self-healing pipeline automatically:
  1. OrionReflect Autopilot  -> Re-resolves NMS.exe RVAs/offsets + SignatureGate -> `orion_reflect_cache.ini`
                                (OrionCore.dll adapts with ZERO C++ recompilation!)
  2. MBIN RTTI Schema Sync   -> Re-extracts struct schemas from the new NMS.exe RTTI
  3. OrionPak VFS Refresh    -> Rebuilds `runtime/cache/pcbanks_index.json` across all updated `.pak`s
  4. Active Mod Auto-Rebuild -> Rebuilds shaders/UI/MBINs (`build_*_shaders.py`, `build_*_data.py`,
                                `build_and_validate.py`) and `.orionmod` packages for all active mods
  5. Safe Quarantine         -> If any mod fails on the new NMS build, isolates ONLY that mod into
                                `runtime/telemetry/_quarantine/` so NMS always boots crash-free!
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ORION_ROOT = Path(__file__).resolve().parent.parent.parent
if str(ORION_ROOT) not in sys.path:
    sys.path.insert(0, str(ORION_ROOT))

from toolchain.orion_pak import PakVFS
from toolchain.ui_tokens.config import detect_nms_game_dir

CACHE_DIR = ORION_ROOT / "runtime" / "cache"
FINGERPRINT_FILE = CACHE_DIR / "last_nms_fingerprint.json"
VFS_CACHE_FILE = CACHE_DIR / "pcbanks_index.json"
PCBANKS_MANIFEST_FILE = CACHE_DIR / "pcbanks_manifest.json"
REPORT_FILE = ORION_ROOT / "runtime" / "telemetry" / "last_sync_report.json"
QUARANTINE_DIR = ORION_ROOT / "runtime" / "telemetry" / "_quarantine"
PROJECTS_DIR = ORION_ROOT / "sdk" / "projects"
ACTIVE_MODS_DIR = ORION_ROOT / "mods"
LUAUC_EXE = ORION_ROOT / "sdk" / "compiler" / "orion_luauc.exe"


def _read_pe_timestamp(exe_path: Path) -> str:
    """Read PE COFF TimeDateStamp in 0.1ms with zero external dependencies."""
    with exe_path.open("rb") as f:
        dos = f.read(64)
        if len(dos) < 64 or dos[:2] != b"MZ":
            return "0x0"
        pe_off = struct.unpack_from("<I", dos, 0x3C)[0]
        f.seek(pe_off)
        pe_hdr = f.read(12)
        if len(pe_hdr) < 12 or pe_hdr[:4] != b"PE\x00\x00":
            return "0x0"
        ts = struct.unpack_from("<I", pe_hdr, 8)[0]
        return f"0x{ts:08X}"


def _fast_pak_xxhash64(pak_path: Path, size: int) -> str:
    """Compute fast 64-bit hash (xxhash64 if installed, else blake2b-64) over header + tail + size."""
    import hashlib
    sample = bytearray()
    with pak_path.open("rb") as f:
        sample.extend(f.read(65536))
        if size > 131072:
            f.seek(size - 65536)
            sample.extend(f.read(65536))
    sample.extend(struct.pack("<Q", size))
    try:
        import xxhash  # type: ignore
        return xxhash.xxh64(bytes(sample)).hexdigest()
    except Exception:
        return hashlib.blake2b(bytes(sample), digest_size=8).hexdigest()


def update_pcbanks_manifest(pcbanks_dir: Path) -> list[str]:
    """Maintain incremental pcbanks_manifest.json (filename, size, mtime, xxhash64); return changed .pak names."""
    old_manifest: dict[str, Any] = {}
    if PCBANKS_MANIFEST_FILE.exists():
        try:
            old_manifest = json.loads(PCBANKS_MANIFEST_FILE.read_text(encoding="utf-8"))
        except Exception:
            old_manifest = {}

    new_manifest: dict[str, Any] = {}
    changed: list[str] = []
    if pcbanks_dir.exists():
        for p in sorted(pcbanks_dir.glob("*.pak")):
            st = p.stat()
            prev = old_manifest.get(p.name)
            if prev and prev.get("size") == st.st_size and prev.get("mtime") == int(st.st_mtime) and prev.get("xxhash64"):
                new_manifest[p.name] = prev
            else:
                h64 = _fast_pak_xxhash64(p, st.st_size)
                new_manifest[p.name] = {"size": st.st_size, "mtime": int(st.st_mtime), "xxhash64": h64}
                if not prev or prev.get("xxhash64") != h64:
                    changed.append(p.name)

    PCBANKS_MANIFEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    PCBANKS_MANIFEST_FILE.write_text(json.dumps(new_manifest, indent=2), encoding="utf-8")
    return changed


def compute_nms_fingerprint(nms_dir: Path) -> dict[str, Any]:
    nms_exe = nms_dir / "Binaries" / "NMS.exe"
    pcbanks = nms_dir / "GAMEDATA" / "PCBANKS"
    st_exe = nms_exe.stat()
    fp: dict[str, Any] = {
        "nms_dir": str(nms_dir),
        "nms_exe_timestamp": _read_pe_timestamp(nms_exe),
        "nms_exe_size": st_exe.st_size,
        "paks": {},
    }
    if pcbanks.exists():
        for p in sorted(pcbanks.glob("*.pak")):
            pst = p.stat()
            fp["paks"][p.name] = [pst.st_size, int(pst.st_mtime)]
    return fp


def _active_mod_ids() -> set[str]:
    if not ACTIVE_MODS_DIR.exists():
        return set()
    return {p.stem.lower() for p in ACTIVE_MODS_DIR.glob("*.orionmod")}


def _pick_python_for_script(script_path: Path) -> Path:
    """Use Luau venv by default; if script imports legacy orion_core, fall back to Python venv if present."""
    src = script_path.read_text(encoding="utf-8", errors="ignore")
    if "orion_core." in src or "orion_mbin" in src:
        py_venv = ORION_ROOT.parent / "NMS Modding Python" / ".venv" / "Scripts" / "python.exe"
        if py_venv.exists():
            return py_venv
    return Path(sys.executable)


def check_and_sync(
    *,
    force: bool = False,
    skip_reflect: bool = False,
    skip_mods: bool = False,
    nms_dir: Path | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    game_dir = Path(nms_dir) if nms_dir else detect_nms_game_dir()
    if not game_dir or not (game_dir / "Binaries" / "NMS.exe").exists():
        return {"ok": False, "error": "Could not locate No Man's Sky installation."}

    cur = compute_nms_fingerprint(game_dir)
    prev = json.loads(FINGERPRINT_FILE.read_text(encoding="utf-8")) if FINGERPRINT_FILE.exists() else {}
    exe_changed = cur.get("nms_exe_timestamp") != prev.get("nms_exe_timestamp") or cur.get("nms_exe_size") != prev.get("nms_exe_size")
    paks_changed = cur.get("paks") != prev.get("paks")
    changed = exe_changed or paks_changed or force

    report: dict[str, Any] = {
        "ok": True,
        "changed": changed,
        "exe_changed": exe_changed,
        "paks_changed": paks_changed,
        "fingerprint": {
            "nms_exe_timestamp": cur["nms_exe_timestamp"],
            "nms_exe_size": cur["nms_exe_size"],
            "pak_count": len(cur["paks"]),
        },
        "stages": {},
        "rebuilt_mods": [],
        "quarantined_mods": [],
    }

    if not changed:
        report["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        return report

    # Stage 1: OrionReflect Autopilot (zero-recompile C++ RVA/offset cache)
    if not skip_reflect and (exe_changed or force):
        try:
            from toolchain.reflect.autopilot import run_autopilot

            ref_rep = run_autopilot(game_dir / "Binaries" / "NMS.exe")
            report["stages"]["reflect_autopilot"] = {
                "ok": True,
                "compatibility_pct": ref_rep.get("compatibility_pct"),
                "build_id": ref_rep.get("build_id"),
            }
        except Exception as exc:
            report["stages"]["reflect_autopilot"] = {"ok": False, "error": str(exc)}
            report["ok"] = False
    else:
        report["stages"]["reflect_autopilot"] = {"skipped": True}

    # Stage 2: Refresh OrionPak PCBANKS VFS Index Cache (incremental xxHash64 manifest)
    try:
        pcbanks = game_dir / "GAMEDATA" / "PCBANKS"
        changed_paks = update_pcbanks_manifest(pcbanks)
        if VFS_CACHE_FILE.exists() and (paks_changed or changed_paks or force):
            VFS_CACHE_FILE.unlink()
        with PakVFS(pcbanks, cache_path=VFS_CACHE_FILE) as vfs:
            report["stages"]["orion_pak_vfs"] = {
                "ok": True,
                "indexed_files": len(vfs._index),
                "changed_paks": changed_paks,
            }
    except Exception as exc:
        report["stages"]["orion_pak_vfs"] = {"ok": False, "error": str(exc)}
        report["ok"] = False

    # Stage 3: Refresh MBIN RTTI Schema Cache (if NMS.exe changed)
    if exe_changed or force:
        try:
            from toolchain.mbin import SchemaRegistry

            reg = SchemaRegistry.load_or_extract(force=exe_changed)
            cls_map = getattr(reg, "by_name", None) or getattr(reg, "classes", None) or getattr(reg, "_classes", {})
            report["stages"]["mbin_schemas"] = {"ok": True, "classes": len(cls_map)}
        except Exception as exc:
            report["stages"]["mbin_schemas"] = {"ok": False, "error": str(exc)}
            report["ok"] = False
    else:
        report["stages"]["mbin_schemas"] = {"skipped": True}

    # Stage 4: Rebuild all active mods (data/shaders/UI builders + .orionmod Luau bytecode)
    if not skip_mods and PROJECTS_DIR.exists():
        active_ids = _active_mod_ids()
        mods_install_root = game_dir / "GAMEDATA" / "MODS"

        for proj_dir in sorted(PROJECTS_DIR.iterdir()):
            if not proj_dir.is_dir():
                continue
            manifest_path = proj_dir / "orion_mod.json"
            if not manifest_path.exists():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            mod_id = str(manifest.get("id", "")).lower()
            if mod_id not in active_ids:
                continue  # Only auto-rebuild currently active/enabled mods

            # Run any project data/shader builders
            builders = sorted(
                list(proj_dir.glob("build_*_shaders.py"))
                + list(proj_dir.glob("build_*_data.py"))
                + list(proj_dir.glob("build_and_validate.py"))
            )
            mod_ok = True
            mod_err = ""
            for b in builders:
                py = _pick_python_for_script(b)
                res = subprocess.run([str(py), str(b)], capture_output=True, text=True, check=False)
                if res.returncode != 0:
                    mod_ok = False
                    mod_err = f"{b.name}: {(res.stderr or res.stdout)[-400:]}"
                    break

            # Rebuild .orionmod bytecode package
            out_pkg = ACTIVE_MODS_DIR / f"{mod_id}.orionmod"
            if mod_ok:
                if not LUAUC_EXE.exists():
                    mod_ok = False
                    mod_err = f"Missing compiler: {LUAUC_EXE}"
                else:
                    res = subprocess.run([str(LUAUC_EXE), str(proj_dir), str(out_pkg)], capture_output=True, text=True, check=False)
                    if res.returncode != 0:
                        mod_ok = False
                        mod_err = f"orion_luauc: {(res.stderr or res.stdout)[-400:]}"

            if mod_ok:
                mods_install_root.mkdir(parents=True, exist_ok=True)
                if out_pkg.exists():
                    shutil.copy2(out_pkg, mods_install_root / out_pkg.name)
                report["rebuilt_mods"].append(proj_dir.name)
            else:
                report["ok"] = False
                # Stage 5: Safe Quarantine (isolate only the failing mod so NMS boots crash-free)
                inst_pkg = mods_install_root / f"{mod_id}.orionmod"
                inst_dir = mods_install_root / proj_dir.name
                QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
                if inst_pkg.exists():
                    qpkg = QUARANTINE_DIR / inst_pkg.name
                    if qpkg.exists():
                        qpkg.unlink()
                    shutil.move(str(inst_pkg), str(qpkg))
                if inst_dir.exists():
                    qdir = QUARANTINE_DIR / proj_dir.name
                    if qdir.exists():
                        shutil.rmtree(qdir)
                    shutil.move(str(inst_dir), str(qdir))
                report["quarantined_mods"].append({"mod": proj_dir.name, "error": mod_err})

    if report["ok"]:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        FINGERPRINT_FILE.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    report["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def list_quarantined_mods() -> list[str]:
    if not QUARANTINE_DIR.exists():
        return []
    return sorted(p.name for p in QUARANTINE_DIR.iterdir())


def restore_quarantined_mod(mod_name_or_id: str, game_dir: Path) -> bool:
    """Restore a quarantined .orionmod or mod folder back to GAMEDATA/MODS."""
    mods_install_root = game_dir / "GAMEDATA" / "MODS"
    mods_install_root.mkdir(parents=True, exist_ok=True)
    candidates = [
        QUARANTINE_DIR / mod_name_or_id,
        QUARANTINE_DIR / f"{mod_name_or_id}.orionmod",
    ]
    for src in candidates:
        if src.exists():
            dst = mods_install_root / src.name
            if dst.exists():
                if dst.is_dir():
                    shutil.rmtree(dst)
                else:
                    dst.unlink()
            shutil.move(str(src), str(dst))
            return True
    return False


if __name__ == "__main__":
    rep = check_and_sync(
        force=("--force" in sys.argv),
        skip_reflect=("--skip-reflect" in sys.argv),
        skip_mods=("--skip-mods" in sys.argv),
    )
    print(json.dumps(rep, indent=2, ensure_ascii=False))
