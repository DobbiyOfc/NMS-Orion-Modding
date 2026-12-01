"""Project directory safety checks for ``orion new``."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional, Sequence


def find_non_empty_entries(target: Path) -> list[Path]:
    """Return sorted existing directory entries if ``target`` is an existing directory."""
    if target.exists() and target.is_dir():
        return sorted(target.iterdir())
    return []


def validate_new_target(
    target: Path,
    *,
    force: bool = False,
    dry_run: bool = False,
    planned_dirs: Optional[Sequence[Path]] = None,
    planned_files: Optional[Sequence[Path]] = None,
) -> tuple[bool, list[Path]]:
    """Validate whether ``target`` is safe to scaffold into.

    Returns ``(ok_to_proceed, existing_entries)``.
    - Rejects regular files (or other non-directory targets), even with ``--force``.
    - Rejects planned directory paths that collide with existing non-directory paths.
    - Rejects planned file paths that collide with existing directories.
    - Rejects non-empty directories unless ``--force`` or ``--dry-run`` is passed.
    """
    if (target.exists() or target.is_symlink()) and not target.is_dir():
        print(
            f"[orion new] ERROR: Target path exists and is not a directory: {target}",
            file=sys.stderr,
        )
        return False, []

    existing_entries = find_non_empty_entries(target)

    for d in planned_dirs or ():
        if (d.exists() or d.is_symlink()) and not d.is_dir():
            print(
                f"[orion new] ERROR: Planned directory path exists and is not a directory: {d}",
                file=sys.stderr,
            )
            return False, existing_entries

    for f in planned_files or ():
        if f.exists() and f.is_dir():
            print(
                f"[orion new] ERROR: Planned file path exists and is a directory: {f}",
                file=sys.stderr,
            )
            return False, existing_entries

    if existing_entries and not force and not dry_run:
        print(
            f"[orion new] ERROR: Target directory is not empty: {target} "
            f"({len(existing_entries)} item(s)). Pass --force to overwrite or --dry-run to preview.",
            file=sys.stderr,
        )
        return False, existing_entries

    return True, existing_entries
