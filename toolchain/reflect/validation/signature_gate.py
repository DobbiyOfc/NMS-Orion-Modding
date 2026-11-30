"""Update Resilience: Signature Gate & Pre-Update Save Backup.

Protects against NMS update breakage when a function changes its calling signature
or gets inlined by comparing live `iced-x86` inferred signatures against previous
builds, and optionally backs up NMS saves on PE timestamp change.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


@dataclass(frozen=True)
class SignatureCheckResult:
    symbol: str
    passed: bool
    reason: str
    prev_args: tuple[str, ...]
    curr_args: tuple[str, ...]


def verify_signature_contract(
    symbol: str,
    prev_args: tuple[str, ...],
    curr_args: tuple[str, ...],
    *,
    prev_size: int = 0,
    curr_size: int = 0,
) -> SignatureCheckResult:
    """Verify a function's inferred x64 signature has not broken across an NMS update."""
    if not prev_args:
        return SignatureCheckResult(symbol, True, "no_baseline", prev_args, curr_args)
    if len(curr_args) > len(prev_args):
        return SignatureCheckResult(
            symbol,
            False,
            f"arg_count_increased:{len(prev_args)}->{len(curr_args)}",
            prev_args,
            curr_args,
        )
    if prev_size > 0 and curr_size > 0:
        ratio = curr_size / float(prev_size)
        if ratio < 0.35 or ratio > 3.0:
            return SignatureCheckResult(
                symbol,
                False,
                f"function_size_drift:{prev_size}->{curr_size}",
                prev_args,
                curr_args,
            )
    return SignatureCheckResult(symbol, True, "ok", prev_args, curr_args)


def backup_saves_on_update(
    save_dir: Path,
    backup_root: Path,
    build_id: str,
) -> Optional[Path]:
    """Create a one-time backup of NMS saves for `build_id` if `save_dir` exists."""
    save_dir = Path(save_dir)
    if not save_dir.exists() or not save_dir.is_dir():
        return None
    dest = Path(backup_root) / f"pre_{build_id}"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(save_dir, dest, dirs_exist_ok=True)
    return dest


def detect_nms_save_dir() -> Optional[Path]:
    """Locate the standard Windows HelloGames NMS save directory if present."""
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    cand = Path(appdata) / "HelloGames" / "NMS"
    return cand if cand.exists() and cand.is_dir() else None


def diff_globals_caches(
    prev_globals: dict[str, Any],
    curr_globals: dict[str, Any],
) -> dict[str, Any]:
    """Compare two `orion_globals_cache.json` payloads to detect shifted, added, or removed fields."""
    shifted: list[dict[str, Any]] = []
    added: list[str] = []
    removed: list[str] = []
    for alias, curr_spec in curr_globals.items():
        prev_spec = prev_globals.get(alias, {})
        pfields = prev_spec.get("fields", {})
        cfields = curr_spec.get("fields", {})
        for fname, cmeta in cfields.items():
            if fname not in pfields:
                added.append(f"{alias}.{fname}")
            elif pfields[fname].get("offset") != cmeta.get("offset"):
                shifted.append({
                    "field": f"{alias}.{fname}",
                    "old_offset": pfields[fname].get("offset"),
                    "new_offset": cmeta.get("offset"),
                })
        for fname in pfields:
            if fname not in cfields:
                removed.append(f"{alias}.{fname}")
    return {
        "shifted_count": len(shifted),
        "added_count": len(added),
        "removed_count": len(removed),
        "shifted": shifted[:100],
        "added": added[:100],
        "removed": removed[:100],
    }
