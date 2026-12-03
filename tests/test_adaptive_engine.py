"""Tests for OrionReflect Adaptive Engine (v4.5 -> v5.0):
Knowledge DB, iced-x86 CFG, Semantic Fingerprinting, Confidence Engine,
Invariant Checker, Structural Learning, Semantic Recovery, and Update Autopilot.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from toolchain.ui_tokens.config import get_nms_exe_path
from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.analyzer.disassembler import decode_buffer
from toolchain.reflect.autopilot import run_autopilot
from toolchain.reflect.knowledge.database import KnowledgeDatabase
from toolchain.reflect.learning.historical_comparison import diff_build_caches
from toolchain.reflect.learning.semantic_fingerprint import extract_semantic_fingerprint, fingerprint_similarity
from toolchain.reflect.resolver.adaptive_resolver import AdaptiveResolver
from toolchain.reflect.validation.confidence_engine import ConfidenceTier, evaluate_confidence
from toolchain.reflect.validation.invariant_checker import check_struct_invariants


class TestAdaptiveEngine(unittest.TestCase):
    def test_confidence_engine_strict_hook_gating(self) -> None:
        v = evaluate_confidence("HookA", {"unique_aob": 45, "semantic_match": 25, "call_graph_context": 20, "operand_analysis": 10})
        self.assertEqual(v.tier, ConfidenceTier.VERIFIED)
        self.assertTrue(v.allow_hook)
        self.assertTrue(v.allow_read)

        c = evaluate_confidence("ReadOnly", {"unique_aob": 45, "semantic_match": 25, "operand_analysis": 15})
        self.assertEqual(c.tier, ConfidenceTier.CAUTIOUS)
        self.assertFalse(c.allow_hook)
        self.assertTrue(c.allow_read)

        e = evaluate_confidence("Experimental", {"semantic_match": 40, "call_graph_context": 25})
        self.assertEqual(e.tier, ConfidenceTier.EXPERIMENTAL)
        self.assertFalse(e.allow_hook)
        self.assertFalse(e.allow_read)

    def test_semantic_fingerprint_tolerates_nops_and_register_changes(self) -> None:
        # IsOnPlanet original vs mutated with extra NOPs and different displacement
        orig = bytes.fromhex("8B 81 74 04 00 00 83 F8 03 74 0B 83 C0 FC 83 F8 04 76 03 32 C0 C3 B0 01 C3")
        mut = bytes.fromhex("90 8B 81 88 04 00 00 83 F8 03 74 0C 90 83 C0 FC 83 F8 04 76 03 32 C0 C3 B0 01 C3")
        fp1 = extract_semantic_fingerprint(0x1000, decode_buffer(orig, 0x1000))
        fp2 = extract_semantic_fingerprint(0x2000, decode_buffer(mut, 0x2000))
        sim = fingerprint_similarity(fp1, fp2)
        self.assertGreaterEqual(sim, 0.90)
        self.assertEqual(fp1["return_kind"], "bool")
        self.assertTrue(fp1["is_leaf"])

    def test_invariant_checker_catches_contradictions(self) -> None:
        ok = check_struct_invariants({
            "ps_shield": 0x890, "ps_health": 0x894, "ps_ship_health": 0x898,
            "ps_units": 0x89C, "ps_nanites": 0x8A0, "ps_specials": 0x8A4,
            "ps_location": 0x848, "gapp_player_env": 0x57A810, "gapp_player_state": 0xB980,
        })
        self.assertTrue(ok.passed)

        bad = check_struct_invariants({"ps_units": 0x89C, "ps_nanites": 0x900})
        self.assertFalse(bad.passed)
        self.assertTrue(bad.violations)

    def test_historical_diff_detects_offset_shift(self) -> None:
        old = {"timestamp_hex": "0x1", "rvas": {"A": "0x100"}, "offsets": {"ps_units": "0x89C"}}
        new = {"timestamp_hex": "0x2", "rvas": {"A": "0x200"}, "offsets": {"ps_units": "0x8B4"}}
        diff = diff_build_caches(old, new)
        self.assertIn("A", diff["rva_changes"])
        self.assertEqual(diff["offset_changes"]["ps_units"]["delta"], "+24 (+0x18)")

    def test_autopilot_and_semantic_recovery_on_real_nms_exe(self) -> None:
        exe = get_nms_exe_path()
        if not exe.exists():
            self.skipTest("NMS.exe not present on this machine")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out = run_autopilot(
                exe,
                db_path=td_path / "knowledge.db",
                current_dir=td_path / "current",
                historical_dir=td_path / "historical",
                reports_dir=td_path / "reports",
            )
            rep = out["report"]
            self.assertEqual(rep["compatibility_pct"], 100.0)
            self.assertTrue(rep["invariants_passed"])
            self.assertTrue(Path(out["current_ini"]).exists())
            self.assertTrue(Path(out["report_md"]).exists())
            self.assertEqual(rep["domains"]["Player State"], "VERIFIED")
            self.assertEqual(rep["domains"]["Ship Ownership Hook"], "VERIFIED")

            # Verify semantic recovery ranks the true IsOnPlanet among decoys
            import json
            current_cache = json.loads(Path(out["current_json"]).read_text(encoding="utf-8"))
            rvas = current_cache["rvas"]
            is_on_planet_rva = int(rvas["IsOnPlanet"], 16)
            decoy_rvas = [
                int(v, 16)
                for k, v in rvas.items()
                if k != "IsOnPlanet" and isinstance(v, str) and v.startswith("0x")
            ][:3]
            db = KnowledgeDatabase(td_path / "knowledge.db")
            ref_fp = db.get_latest_fingerprint("IsOnPlanet")
            self.assertIsNotNone(ref_fp)
            analyzer = BinaryAnalyzer(exe)
            resolver = AdaptiveResolver(analyzer, db)
            rec = resolver.recover_symbol_from_candidates(
                "IsOnPlanet",
                decoy_rvas + [is_on_planet_rva],
                ref_fp,  # type: ignore[arg-type]
            )
            self.assertIsNotNone(rec)
            assert rec is not None
            self.assertEqual(rec.rva, is_on_planet_rva)
            self.assertGreaterEqual(rec.semantic_similarity or 0.0, 0.95)
            self.assertTrue(rec.confidence.allow_hook)


if __name__ == "__main__":
    unittest.main()

