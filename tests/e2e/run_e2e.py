"""CLI runner for the 4-tier opaque-box E2E test suite (`tests/e2e/`).

Usage:
  .venv\\Scripts\\python.exe tests\\e2e\\run_e2e.py --tier all --mode baseline
  .venv\\Scripts\\python.exe tests\\e2e\\run_e2e.py --tier 1 --mode strict --json-report report.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

E2E_DIR = Path(__file__).resolve().parent
ROOT = E2E_DIR.parent.parent

if str(E2E_DIR) not in sys.path:
    sys.path.insert(0, str(E2E_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TIER_FILES = {
    "1": "test_tier1_features.py",
    "2": "test_tier2_boundaries.py",
    "3": "test_tier3_combinations.py",
    "4": "test_tier4_scenarios.py",
}


class StructuredE2EResult(unittest.TextTestResult):
    """TestResult that tracks per-case timing, status, and pending_milestone skips."""

    def __init__(self, stream: Any, descriptions: bool, verbosity: int) -> None:
        super().__init__(stream, descriptions, verbosity)
        self.cases: list[dict[str, Any]] = []
        self._start_times: dict[str, float] = {}
        self.pending_milestone_count = 0
        self.other_skipped_count = 0
        self.passed_count = 0

    def _get_milestone(self, test: unittest.TestCase) -> str:
        method = getattr(test, test._testMethodName, None)
        return str(getattr(method, "_e2e_milestone", "unknown"))

    def startTest(self, test: unittest.TestCase) -> None:
        self._start_times[test.id()] = time.perf_counter()
        super().startTest(test)

    def _elapsed(self, test: unittest.TestCase) -> float:
        t0 = self._start_times.get(test.id())
        return round(time.perf_counter() - t0, 4) if t0 is not None else 0.0

    def addSuccess(self, test: unittest.TestCase) -> None:
        self.passed_count += 1
        self.cases.append(
            {
                "id": test.id(),
                "name": test._testMethodName,
                "milestone": self._get_milestone(test),
                "status": "passed",
                "duration_sec": self._elapsed(test),
                "message": "",
            }
        )
        super().addSuccess(test)

    def addFailure(self, test: unittest.TestCase, err: Any) -> None:
        super().addFailure(test, err)
        self.cases.append(
            {
                "id": test.id(),
                "name": test._testMethodName,
                "milestone": self._get_milestone(test),
                "status": "failed",
                "duration_sec": self._elapsed(test),
                "message": self.failures[-1][1].strip(),
            }
        )

    def addError(self, test: unittest.TestCase, err: Any) -> None:
        super().addError(test, err)
        self.cases.append(
            {
                "id": test.id(),
                "name": test._testMethodName,
                "milestone": self._get_milestone(test),
                "status": "error",
                "duration_sec": self._elapsed(test),
                "message": self.errors[-1][1].strip(),
            }
        )

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        is_pending = reason.startswith("[PENDING_MILESTONE:")
        if is_pending:
            self.pending_milestone_count += 1
            status = "pending_milestone"
        else:
            self.other_skipped_count += 1
            status = "skipped"
        self.cases.append(
            {
                "id": test.id(),
                "name": test._testMethodName,
                "milestone": self._get_milestone(test),
                "status": status,
                "duration_sec": self._elapsed(test),
                "message": reason,
            }
        )


class StructuredE2ERunner(unittest.TextTestRunner):
    resultclass = StructuredE2EResult


def _load_module_from_path(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = mod
    spec.loader.exec_module(mod)
    return mod


def _iter_tests(suite: unittest.TestSuite) -> list[unittest.TestCase]:
    items: list[unittest.TestCase] = []
    for child in suite:
        if isinstance(child, unittest.TestSuite):
            items.extend(_iter_tests(child))
        else:
            items.append(child)
    return items


def build_suite(tier: str, feature_filter: str | None) -> unittest.TestSuite:
    tiers = ["1", "2", "3", "4"] if tier == "all" else [tier]
    loader = unittest.TestLoader()
    root_suite = unittest.TestSuite()

    for t in tiers:
        fpath = E2E_DIR / TIER_FILES[t]
        mod = _load_module_from_path(fpath)
        mod_suite = loader.loadTestsFromModule(mod)
        if not feature_filter:
            root_suite.addTests(mod_suite)
        else:
            pat = feature_filter.lower()
            filtered = unittest.TestSuite()
            for tc in _iter_tests(mod_suite):
                if pat in tc.id().lower() or pat in tc._testMethodName.lower():
                    filtered.addTest(tc)
            root_suite.addTests(filtered)
    return root_suite


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NMS Orion + Studio 4-Tier Opaque-Box E2E Runner")
    parser.add_argument("--tier", choices=("1", "2", "3", "4", "all"), default="all", help="Select E2E tier(s)")
    parser.add_argument(
        "--mode",
        choices=("strict", "gate", "baseline"),
        default="strict",
        help="strict/gate (default): fail on any missing milestone; baseline: allow PENDING_MILESTONE skips",
    )
    parser.add_argument("--feature", default=None, help="Filter tests by substring (e.g. F01, F18, T4_02)")
    parser.add_argument("--include-gui", action="store_true", help="Enable WPF GUI --capture-screens / --mod-guard tests")
    parser.add_argument("--timeout", type=float, default=None, help="Override default subprocess timeout in seconds")
    parser.add_argument("--json-report", type=Path, default=None, help="Write structured JSON test report")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose unittest output")
    args = parser.parse_args(argv)

    norm_mode = "strict" if args.mode in ("strict", "gate") else "baseline"
    os.environ["ORION_E2E_MODE"] = norm_mode
    os.environ["ORION_E2E_INCLUDE_GUI"] = "1" if args.include_gui else "0"
    if args.timeout is not None:
        os.environ["ORION_E2E_TIMEOUT"] = str(args.timeout)

    t0 = time.perf_counter()
    suite = build_suite(args.tier, args.feature)
    verbosity = 2 if args.verbose else 1
    runner = StructuredE2ERunner(verbosity=verbosity)
    result: StructuredE2EResult = runner.run(suite)  # type: ignore[assignment]
    duration_sec = round(time.perf_counter() - t0, 3)

    failed = len(result.failures)
    errors = len(result.errors)
    total = result.testsRun
    passed = result.passed_count
    pending = result.pending_milestone_count
    other_skipped = result.other_skipped_count

    strict_violation = norm_mode == "strict" and pending > 0
    exit_code = 0 if (failed == 0 and errors == 0 and not strict_violation) else 1

    print("\n" + "=" * 72)
    print(f"E2E SUMMARY | tier={args.tier} | mode={norm_mode} | duration={duration_sec}s")
    print(
        f"  total={total}  passed={passed}  failed={failed}  errors={errors}  "
        f"pending_milestone={pending}  other_skipped={other_skipped}"
    )
    if strict_violation:
        print("  [STRICT MODE VIOLATION] pending_milestone > 0 is forbidden in strict/gate mode.")
    print("=" * 72)

    if args.json_report is not None:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": norm_mode,
            "tier": args.tier,
            "feature_filter": args.feature,
            "include_gui": args.include_gui,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "duration_sec": duration_sec,
            "total": total,
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "pending_milestone": pending,
            "other_skipped": other_skipped,
            "exit_code": exit_code,
            "cases": result.cases,
        }
        args.json_report.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"JSON report written to: {args.json_report}")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
