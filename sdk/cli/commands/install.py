"""Runtime and mod package install/uninstall commands."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Optional

from sdk.cli import common  # noqa: F401 - ensures repo root on sys.path


def _install_mod_package(mod_path: Path, game_dir: Optional[Path], dry_run: bool = False) -> int:
    from toolchain.scripts.orion_installer import find_binaries_dir

    if not mod_path.is_file():
        print(f"[orion install-mod] Mod package not found: {mod_path}", file=sys.stderr)
        return 1

    try:
        bin_dir = find_binaries_dir(game_dir)
    except FileNotFoundError as exc:
        print(f"[orion install-mod] {exc}", file=sys.stderr)
        return 1

    mods_dst = bin_dir.parent / "GAMEDATA" / "MODS"
    dst_file = mods_dst / mod_path.name
    if dry_run:
        print(f"[orion install-mod] [DRY-RUN] Target MODS: {mods_dst}")
        print(f"  [COPY] {mod_path} -> {dst_file}")
        return 0

    mods_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(mod_path, dst_file)
    print(json.dumps({"ok": True, "installed_mod": str(dst_file)}, indent=2))
    return 0


def cmd_install_runtime(args: argparse.Namespace) -> int:
    from toolchain.scripts.orion_installer import install

    try:
        return install(
            Path(args.game_dir) if args.game_dir else None,
            platform=args.platform,
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    except FileNotFoundError as exc:
        print(f"[orion install] {exc}", file=sys.stderr)
        return 1


def cmd_install_mod(args: argparse.Namespace) -> int:
    return _install_mod_package(
        Path(args.mod_package),
        Path(args.game_dir) if args.game_dir else None,
        dry_run=bool(getattr(args, "dry_run", False)),
    )


def cmd_install(args: argparse.Namespace) -> int:
    if getattr(args, "target", None):
        return _install_mod_package(
            Path(args.target),
            Path(args.game_dir) if args.game_dir else None,
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    return cmd_install_runtime(args)


def cmd_uninstall(args: argparse.Namespace) -> int:
    from toolchain.scripts.orion_installer import uninstall

    try:
        return uninstall(
            Path(args.game_dir) if args.game_dir else None,
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    except FileNotFoundError as exc:
        print(f"[orion uninstall] {exc}", file=sys.stderr)
        return 1
