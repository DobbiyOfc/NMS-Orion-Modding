"""PAK packing, inspection, merging, and player-ready export commands."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path

from sdk.cli import common
from sdk.cli.validators.manifest import _load_mod_manifest


def cmd_pack(args: argparse.Namespace) -> int:
    from toolchain.orion_pak import pack_directory

    info = pack_directory(args.mod_dir, args.out_pak, compress=not args.no_compress)
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def cmd_pak(args: argparse.Namespace) -> int:
    from toolchain.orion_pak import OrionPak, PakVFS
    from toolchain.ui_tokens.config import detect_nms_game_dir

    action = args.pak_action
    if action == "search":
        nms = detect_nms_game_dir()
        if not nms:
            print("[orion pak] Could not detect No Man's Sky directory.", file=sys.stderr)
            return 1
        cache = common.resolve_attr("ROOT") / "runtime" / "cache" / "pcbanks_index.json"
        with PakVFS(Path(nms) / "GAMEDATA" / "PCBANKS", cache_path=cache) as vfs:
            hits = vfs.glob(args.pattern or "*")
            for h in hits[: args.limit]:
                print(f"[{vfs.locate(h)}] {h}")
            if len(hits) > args.limit:
                print(f"... ({len(hits)} total matches; pass --limit to show more)")
        return 0

    pak_path = Path(args.pak_file)
    with OrionPak(pak_path) as pak:
        if action == "info":
            print(json.dumps(pak.verify(check_chunks=False), indent=2, ensure_ascii=False))
        elif action == "verify":
            rep = pak.verify(check_chunks=True)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep["valid"] else 1
        elif action == "list":
            hits = pak.list_files(args.pattern)
            for h in hits[: args.limit]:
                print(h)
            if len(hits) > args.limit:
                print(f"... ({len(hits)} total files)")
        elif action == "extract":
            targets = pak.list_files(args.pattern) if args.pattern else pak.filenames
            written = pak.extract(targets, args.out)
            print(f"[orion pak] Extracted {len(written)} file(s) to {args.out}")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    from toolchain.platform.mod_merger import ModConflictMerger

    rep = ModConflictMerger().merge_mods(args.mod_dirs, args.out, out_pak=args.pak, compress_pak=not args.no_compress)
    print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """Export player-ready packages for CurseForge/Vortex/Thunderstore OR 1-click Standalone bundles."""
    dist_dir = common.resolve_attr("DIST_DIR")
    root_dir = common.resolve_attr("ROOT")
    luauc_exe = common.resolve_attr("LUAUC_EXE")
    installer_exe = common.resolve_attr("INSTALLER_EXE")

    dist_dir.mkdir(parents=True, exist_ok=True)
    winmm_dll = root_dir / "runtime" / "winmm.dll"
    core_dll = root_dir / "runtime" / "OrionCore.dll"
    offsets_ini = root_dir / "mods" / "orion_offsets.ini"
    if not offsets_ini.exists():
        offsets_ini = root_dir / "runtime" / "orion_offsets.ini"

    if args.runtime:
        if not winmm_dll.exists() or not core_dll.exists():
            print("[orion export] Missing runtime DLLs. Run build.bat first.", file=sys.stderr)
            return 1
        out_zip = dist_dir / "OrionCore-Runtime-v5.0.0.zip"
        pkg_manifest = {
            "name": "OrionCore",
            "version_number": "5.0.0",
            "description": "Zero-Python Luau modding runtime for No Man's Sky (Portable Mode).",
            "dependencies": [],
        }
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(winmm_dll, "Binaries/winmm.dll")
            zf.write(core_dll, "Binaries/OrionCore.dll")
            if offsets_ini.exists():
                zf.write(offsets_ini, "GAMEDATA/MODS/orion_offsets.ini")
            zf.writestr("manifest.json", json.dumps(pkg_manifest, indent=2))
        print(f"[orion export] Built shared dependency runtime: {out_zip}")
        return 0

    if not args.mod_dir:
        print("[orion export] Provide <mod_dir> or --runtime", file=sys.stderr)
        return 1

    mod_dir = Path(args.mod_dir).resolve()
    has_luau = any(mod_dir.rglob("*.luau"))
    meta_path = mod_dir / "mod_meta.json"
    manifest_path = mod_dir / "orion_mod.json"

    # Zero-Runtime export (patch / asset without Luau or DLLs)
    if not has_luau and (meta_path.exists() or manifest_path.exists()):
        meta = json.loads((meta_path if meta_path.exists() else manifest_path).read_text(encoding="utf-8"))
        mod_name = meta.get("name") or mod_dir.name
        mod_id = meta.get("id") or mod_name
        mod_ver = meta.get("version", "1.0.0")
        out_zip = dist_dir / f"{mod_id}-v{mod_ver}-ZeroRuntime.zip"
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(mod_dir.rglob("*")):
                if not f.is_file():
                    continue
                rel = f.relative_to(mod_dir)
                if any(part.startswith(".") for part in rel.parts) or f.name in (
                    "orion_mod.json",
                    "project.orionproj",
                    "mod_meta.json",
                    ".luaurc",
                ):
                    continue
                zf.write(f, f"{mod_name}/{rel.as_posix()}")
        print(f"[orion export] Built Zero-Runtime Nexus/Vortex package (no DLLs): {out_zip}")
        return 0

    if not luauc_exe.exists():
        print(f"[orion export] ERROR: {luauc_exe} not found. Run build.bat first.", file=sys.stderr)
        return 1
    manifest = _load_mod_manifest(mod_dir, "export")
    if manifest is None:
        return 1
    mod_id = manifest["id"]
    mod_ver = manifest.get("version", "1.0.0")
    tmp_pkg = dist_dir / f"{mod_id}.orionmod"
    try:
        rc = subprocess.run([str(luauc_exe), str(mod_dir), str(tmp_pkg)]).returncode
        if rc != 0:
            return rc

        if args.mode == "manager":
            out_zip = dist_dir / f"{mod_id}-v{mod_ver}-ModManager.zip"
            dep_manifest = {
                "name": manifest.get("name", mod_id),
                "version_number": mod_ver,
                "description": f"Orion NLM mod ({mod_id})",
                "dependencies": ["OrionCore-OrionCore-5.0.0"],
            }
            with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(tmp_pkg, f"GAMEDATA/MODS/{mod_id}.orionmod")
                zf.writestr("manifest.json", json.dumps(dep_manifest, indent=2))
            print(f"[orion export] Built CurseForge/Vortex/Thunderstore package: {out_zip}")
        else:
            if not winmm_dll.exists() or not core_dll.exists() or not installer_exe.exists():
                print("[orion export] Missing runtime DLLs or OrionModInstaller.exe. Run build.bat first.", file=sys.stderr)
                return 1
            out_zip = dist_dir / f"{mod_id}-v{mod_ver}-Standalone.zip"
            with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(installer_exe, f"Install_{mod_id}.exe")
                zf.write(winmm_dll, "Binaries/winmm.dll")
                zf.write(core_dll, "Binaries/OrionCore.dll")
                if offsets_ini.exists():
                    zf.write(offsets_ini, "GAMEDATA/MODS/orion_offsets.ini")
                zf.write(tmp_pkg, f"GAMEDATA/MODS/{mod_id}.orionmod")
            print(f"[orion export] Built 1-click Standalone bundle (Mod + OrionCore): {out_zip}")
    finally:
        tmp_pkg.unlink(missing_ok=True)
    return 0
