"""Shared path constants and repository bootstrap for the Orion CLI."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent


def ensure_repo_on_path() -> Path:
    """Ensure the repository root is on ``sys.path`` for direct script invocation."""
    root_str = str(ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    return ROOT


ensure_repo_on_path()

LUAUC_EXE = ROOT / "sdk" / "compiler" / "orion_luauc.exe"
INSTALLER_EXE = ROOT / "sdk" / "compiler" / "OrionModInstaller.exe"
GLSLANG_EXE = ROOT / "toolchain" / "shaders" / "glslang.exe"
TESTS_EXE = ROOT / "runtime" / "tests" / "orion_luau_tests.exe"
TYPES_FILE = ROOT / "sdk" / "luau" / "types" / "orion.v1.d.luau"
DIST_DIR = ROOT / "sdk" / "dist"

_DEFAULTS: dict[str, Path] = {
    "ROOT": ROOT,
    "LUAUC_EXE": LUAUC_EXE,
    "INSTALLER_EXE": INSTALLER_EXE,
    "GLSLANG_EXE": GLSLANG_EXE,
    "TESTS_EXE": TESTS_EXE,
    "TYPES_FILE": TYPES_FILE,
    "DIST_DIR": DIST_DIR,
}


def resolve_attr(name: str) -> Any:
    """Resolve a path constant, honoring monkeypatches on ``sdk.cli.common`` or ``sdk.cli.orion_cli``."""
    default = _DEFAULTS.get(name)
    this_mod = sys.modules[__name__]
    common_val = getattr(this_mod, name, default)
    if common_val != default:
        return common_val
    for mod_name in ("sdk.cli.orion_cli", "__main__"):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, name):
            if mod_name == "__main__":
                mod_file = getattr(mod, "__file__", None)
                if not mod_file or Path(mod_file).name != "orion_cli.py":
                    continue
            val = getattr(mod, name)
            if val != default:
                return val
    return common_val
