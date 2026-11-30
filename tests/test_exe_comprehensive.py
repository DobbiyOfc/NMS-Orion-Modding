"""Comprehensive multi-pillar verification against the real NMS.exe."""

from __future__ import annotations

import unittest

from toolchain.scripts.score_nms_exe import score_exe
from toolchain.ui_tokens.config import get_nms_exe_path


class TestExeComprehensive(unittest.TestCase):
    def test_comprehensive_nms_exe_score(self) -> None:
        exe = get_nms_exe_path()
        if not exe.exists():
            self.skipTest("NMS.exe not present on this machine")

        res = score_exe(exe, run_native_tests=True)
        self.assertGreaterEqual(res["overall_score"], 95.0)
        self.assertEqual(res["pillars"]["1_native_symbols_20"]["resolved"], 20)
        self.assertTrue(res["pillars"]["2_offsets_invariants_siggate"]["invariants_passed"])
        self.assertGreaterEqual(res["pillars"]["3_live_globals_and_fields"]["singletons_resolved"], 34)
        self.assertGreaterEqual(res["pillars"]["3_live_globals_and_fields"]["fields_resolved"], 5000)
        self.assertEqual(res["pillars"]["4_mbin_schema_table_layouts"]["tables_resolved"], 9)
        self.assertEqual(res["pillars"]["5_semantic_recovery"]["recovered"], 5)
        self.assertTrue(res["pillars"]["6_native_luau_runtime"]["passed"])


if __name__ == "__main__":
    unittest.main()
