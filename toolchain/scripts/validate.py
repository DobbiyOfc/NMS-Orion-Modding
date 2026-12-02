"""Orion NLM Unified Validation Suite (`toolchain/scripts/validate.py`).

Validates the entire Orion NLM + Toolchain stack:
  1. Verifies runtime binaries (`OrionCore.dll`, `winmm.dll`, `orion_luauc.exe`).
  2. Verifies OrionReflect caches (`orion_reflect_cache.json`, `orion_globals_cache.json`).
  3. Runs headless C++ + Luau runtime test suite (`runtime/tests/orion_luau_tests.exe`).
  4. Runs Python toolchain unit tests (`tests/`).
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_binaries() -> list[str]:
    errors: list[str] = []
    required = [
        ROOT / "runtime" / "OrionCore.dll",
        ROOT / "runtime" / "winmm.dll",
        ROOT / "sdk" / "compiler" / "orion_luauc.exe",
        ROOT / "runtime" / "tests" / "orion_luau_tests.exe",
    ]
    for p in required:
        if not p.exists():
            errors.append(f"Missing binary: {p}")
    return errors


def check_caches(allow_partial: bool = False) -> list[str]:
    errors: list[str] = []
    cache_dir = ROOT / "toolchain" / "reflect" / "cache"
    for fname in ("orion_reflect_cache.json", "orion_globals_cache.json"):
        candidates = [cache_dir / fname, cache_dir / "current" / fname]
        found = next((c for c in candidates if c.exists()), None)
        if found is None:
            msg = f"Missing reflection cache: {cache_dir / fname}"
            if allow_partial:
                print(f"[validate] PARTIAL (skipped missing cache): {msg}")
            else:
                errors.append(msg)
            continue
        try:
            json.loads(found.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {found}: {exc}")
    return errors


def run_cpp_luau_tests() -> int:
    exe = ROOT / "runtime" / "tests" / "orion_luau_tests.exe"
    if not exe.exists():
        print(f"[validate] ERROR: {exe} not found. Run build.bat first.")
        return 1
    cmd = [str(exe)]
    pilot = ROOT / "mods" / "nanite_hud.orionmod"
    if pilot.exists():
        cmd.append(str(pilot))
    print(f"[validate] Running C++ + Luau runtime tests: {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=str(ROOT)).returncode


def run_python_toolchain_tests() -> int:
    tests_dir = ROOT / "tests"
    if not tests_dir.exists():
        print("[validate] No Python tests/ directory found.")
        return 0
    print(f"[validate] Running Python toolchain tests in {tests_dir}...")
    loader = unittest.TestLoader()
    suite = loader.discover(str(tests_dir), pattern="test_*.py", top_level_dir=str(ROOT))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Orion NLM Validation Suite")
    parser.add_argument("--allow-partial-caches", action="store_true", help="Warn instead of failing when reflection caches are absent")
    args = parser.parse_args()

    print("=== Orion NLM Validation Suite ===")
    bin_errs = check_binaries()
    for e in bin_errs:
        print(f"[validate] FAIL: {e}")

    cache_errs = check_caches(allow_partial=args.allow_partial_caches)
    for e in cache_errs:
        print(f"[validate] FAIL: {e}")

    if bin_errs or cache_errs:
        return 1

    rc_cpp = run_cpp_luau_tests()
    if rc_cpp != 0:
        print(f"[validate] C++ + Luau runtime tests FAILED (rc={rc_cpp})")
        return rc_cpp

    rc_py = run_python_toolchain_tests()
    if rc_py != 0:
        print(f"[validate] Python toolchain tests FAILED (rc={rc_py})")
        return rc_py

    print("=== ALL VALIDATION CHECKS PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
