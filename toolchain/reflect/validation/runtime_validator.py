"""Runtime Validator — Consumes live `orion_selftest.json` to confirm or demote adaptive discoveries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from toolchain.ui_tokens.config import TELEMETRY_DIR


def validate_runtime_selftest(selftest_path: Path = TELEMETRY_DIR / "orion_selftest.json") -> dict[str, Any]:
    """Inspect a live runtime selftest snapshot and return per-domain confirmation flags."""
    p = Path(selftest_path)
    if not p.exists():
        return {"available": False, "domains": {}}

    data = json.loads(p.read_text(encoding="utf-8"))
    player = data.get("player", {})
    env = data.get("environment", {})
    uni = data.get("universe", {})
    ui = data.get("ui", {})

    voxel = uni.get("voxel", [0, 0, 0])
    voxel_ok = (
        len(voxel) == 3
        and -2048 <= voxel[0] <= 2047
        and -128 <= voxel[1] <= 127
        and -2048 <= voxel[2] <= 2047
    )

    domains = {
        "player": bool(player.get("valid")) and 0 <= int(player.get("health", -1)) <= 10000,
        "environment": bool(env.get("valid")) and -300.0 <= float(env.get("temp_c", 9999.0)) <= 600.0,
        "universe": bool(uni.get("valid")) and 0 <= int(uni.get("galaxy", -1)) < 256 and voxel_ok,
        "ui": "frontend_state" in ui and "active_category" in ui,
    }
    return {
        "available": True,
        "timestamp": data.get("timestamp"),
        "domains": domains,
        "all_confirmed": all(domains.values()),
    }

