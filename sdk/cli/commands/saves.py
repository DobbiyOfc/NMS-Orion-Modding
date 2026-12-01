"""SaveGuard backup, list, and restore commands."""

from __future__ import annotations

import argparse
import json

from sdk.cli import common  # noqa: F401 - ensures repo root on sys.path


def cmd_backup_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    sg = SaveGuard(save_dir=args.save_dir, backup_root=args.backup_root)
    rec = sg.create_backup(tag=args.tag, profile=args.profile)
    print(json.dumps({
        "backup_id": rec.backup_id,
        "path": str(rec.path),
        "files": rec.file_count,
        "bytes": rec.total_bytes,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_list_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    print(json.dumps(SaveGuard(backup_root=args.backup_root).list_backups(), indent=2, ensure_ascii=False))
    return 0


def cmd_restore_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    sg = SaveGuard(save_dir=args.save_dir, backup_root=args.backup_root)
    res = sg.restore_backup(args.backup_id, create_pre_restore_safety=not args.no_safety)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0
