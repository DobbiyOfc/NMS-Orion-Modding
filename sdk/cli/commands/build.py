"""Build, shader compilation, offsets, dry-run, and auto-sync commands."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from sdk.cli import common
from sdk.cli.validators.manifest import _load_mod_manifest


def cmd_build(args: argparse.Namespace) -> int:
    luauc_exe = common.resolve_attr("LUAUC_EXE")
    root_dir = common.resolve_attr("ROOT")
    if not luauc_exe.exists():
        print(f"[orion build] ERROR: {luauc_exe} not found. Run build.bat first.", file=sys.stderr)
        return 1
    mod_dir = Path(args.mod_dir).resolve()
    manifest = _load_mod_manifest(mod_dir, "build")
    if manifest is None:
        return 1
    out_file = Path(args.out).resolve() if args.out else (root_dir / "mods" / f"{manifest['id']}.orionmod")
    cmd = [str(luauc_exe), str(mod_dir), str(out_file)]
    if getattr(args, "debug", False):
        cmd.append("--debug")
    if getattr(args, "open", False):
        cmd.append("--open")
    if getattr(args, "encrypt", False):
        cmd.append("--encrypt")
    return subprocess.run(cmd).returncode


def cmd_build_data(args: argparse.Namespace) -> int:
    from toolchain.platform.mod_sdk import OrionModBuilder

    builder = OrionModBuilder.from_manifest(args.manifest, out_mod_dir=args.out)
    report = builder.build()
    if args.pak:
        report["pak"] = builder.pack_to_pak(args.pak if args.pak is not True else None)
    if args.install:
        report["installed_to"] = str(builder.install())
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def cmd_compile_shader(args: argparse.Namespace) -> int:
    glslang_exe = common.resolve_attr("GLSLANG_EXE")
    if not glslang_exe.exists():
        print(f"[orion compile-shader] Missing {glslang_exe}", file=sys.stderr)
        return 1
    return subprocess.run([str(glslang_exe), "-V", args.input, "-o", args.output]).returncode


def cmd_offsets(args: argparse.Namespace) -> int:
    root_dir = common.resolve_attr("ROOT")
    sdk_offsets = root_dir / "mods" / "orion_offsets.ini"
    game_offsets = Path(args.game_dir) / "GAMEDATA" / "MODS" / "orion_offsets.ini" if args.game_dir else None

    if args.sync_to_sdk:
        if game_offsets and game_offsets.exists():
            sdk_offsets.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(game_offsets, sdk_offsets)
            print(f"[orion offsets] Synced {game_offsets} -> {sdk_offsets}")
        else:
            print("[orion offsets] No GAMEDATA/MODS/orion_offsets.ini found to sync.", file=sys.stderr)
            return 1

    if args.rebuild_dll:
        build_bat = root_dir / "build.bat"
        if not build_bat.exists():
            print(f"[orion offsets] build.bat not found at {build_bat}", file=sys.stderr)
            return 1
        rc = subprocess.run(["cmd", "/c", str(build_bat)], cwd=str(root_dir)).returncode
        if rc != 0:
            return rc

    target = game_offsets if (game_offsets and game_offsets.exists()) else sdk_offsets
    print(f"[orion offsets] Active config: {target}")
    if args.edit and target.exists():
        os.startfile(str(target))
    return 0


def cmd_build_dryrun(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import run_build_dryrun

    res = run_build_dryrun(args.project_dir, game_dir=args.game_dir)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    from toolchain.platform.auto_sync import check_and_sync

    rep = check_and_sync(
        force=args.force,
        skip_reflect=args.skip_reflect,
        skip_mods=args.skip_mods,
        nms_dir=Path(args.game_dir) if args.game_dir else None,
    )
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep.get("ok") else 1
