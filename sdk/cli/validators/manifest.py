"""Manifest schema validation for Orion Luau and hybrid mods."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Optional

_ALLOWED_PERMISSIONS = {"unsafe.memory", "unsafe.hooks", "native.extension"}
_API_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?$")
_SUPPORTED_API_MAJOR = 1


def _is_supported_api_version(ver: str) -> bool:
    m = _API_SEMVER_RE.match(ver.strip())
    if not m:
        return False
    major = int(m.group(1))
    return major == _SUPPORTED_API_MAJOR


def _validate_manifest_schema(data: dict, mpath: Path, cmd_name: str) -> bool:
    profile = str(data.get("profile", "hybrid")).strip().lower()
    req_fields = ("id", "version", "api_version", "entry") if profile == "luau" else ("id", "version", "api_version")
    for req in req_fields:
        if req not in data or not isinstance(data[req], str) or not data[req].strip():
            print(f"[orion {cmd_name}] Manifest missing or invalid '{req}': {mpath}", file=sys.stderr)
            return False
    if not re.match(r"^[a-z0-9_]+$", data["id"]):
        print(f"[orion {cmd_name}] Manifest 'id' must match ^[a-z0-9_]+$: {data['id']}", file=sys.stderr)
        return False
    if not _is_supported_api_version(data["api_version"]):
        print(
            f"[orion {cmd_name}] Unsupported api_version '{data['api_version']}' "
            f"(expected major {_SUPPORTED_API_MAJOR}.x, e.g. '1.0' or '1.2.0')",
            file=sys.stderr,
        )
        return False
    if "max_frame_budget_ms" in data:
        v = data["max_frame_budget_ms"]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (0.05 <= float(v) <= 10.0):
            print(f"[orion {cmd_name}] 'max_frame_budget_ms' must be between 0.05 and 10.0", file=sys.stderr)
            return False
    if "max_memory_mb" in data:
        v = data["max_memory_mb"]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (4 <= float(v) <= 512):
            print(f"[orion {cmd_name}] 'max_memory_mb' must be between 4 and 512", file=sys.stderr)
            return False
    if "permissions" in data:
        perms = data["permissions"]
        if not isinstance(perms, list) or any(p not in _ALLOWED_PERMISSIONS for p in perms):
            print(
                f"[orion {cmd_name}] Invalid 'permissions' in {mpath}; allowed: {sorted(_ALLOWED_PERMISSIONS)}",
                file=sys.stderr,
            )
            return False
    return True


def _load_mod_manifest(mod_dir: Path, cmd_name: str) -> Optional[dict]:
    mpath = mod_dir / "orion_mod.json"
    if not mpath.exists():
        print(f"[orion {cmd_name}] Missing {mpath}", file=sys.stderr)
        return None
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
        print(f"[orion {cmd_name}] Invalid or unreadable manifest {mpath}: {exc}", file=sys.stderr)
        return None
    if not isinstance(data, dict) or not _validate_manifest_schema(data, mpath, cmd_name):
        return None
    return data
