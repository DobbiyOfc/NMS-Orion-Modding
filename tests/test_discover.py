"""Unit & offline tests for on-demand OrionDiscover symbol/AOB discovery."""

from __future__ import annotations

import unittest

from toolchain.ui_tokens.config import get_nms_exe_path
from toolchain.reflect.discover import OrionDiscover


class TestOrionDiscover(unittest.TestCase):
    def test_wildcard_x64_prologue_masks_volatile_operands(self) -> None:
        # 48 89 5C 24 10 | 48 83 EC 20 | 48 8B 0D 11 22 33 44 | E8 AA BB CC DD
        raw = bytes.fromhex("48 89 5C 24 10 48 83 EC 20 48 8B 0D 11 22 33 44 E8 AA BB CC DD")
        toks = OrionDiscover._wildcard_x64_prologue(raw)
        self.assertEqual(
            " ".join(toks),
            "48 89 5C 24 ? 48 83 EC ? 48 8B 0D ? ? ? ? E8 ? ? ? ?",
        )

    def test_discover_on_real_nms_exe_when_present(self) -> None:
        exe = get_nms_exe_path()
        if not exe.exists():
            self.skipTest("NMS.exe not present on this machine")
        import json
        from pathlib import Path

        cache_path = Path(__file__).resolve().parents[1] / "toolchain" / "reflect" / "cache" / "current" / "orion_reflect_cache.json"
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        if cache.get("exe_size") and exe.stat().st_size != int(cache["exe_size"]):
            self.skipTest("Local NMS.exe build differs from current reflect cache")
        award_units_rva = int(cache["rvas"]["AwardUnits"], 16)
        is_on_planet_rva = int(cache["rvas"]["IsOnPlanet"], 16)

        disc = OrionDiscover(exe)
        # Verify .pdata function bounds on non-leaf AwardUnits
        fb = disc.function_at(award_units_rva)
        self.assertIsNotNone(fb)
        assert fb is not None
        self.assertEqual(fb.begin_rva, award_units_rva)

        # Verify caller gApplication derivation + 1-hit AOB generation on IsOnPlanet
        callers = disc.find_callers(is_on_planet_rva, limit=10)
        self.assertTrue(any(c.gapp_rva != 0 and c.member_offset != 0 for c in callers))

        sig, hits = disc.generate_unique_aob(is_on_planet_rva)
        self.assertEqual(hits, 1)
        self.assertTrue(len(sig.split()) >= 16)


if __name__ == "__main__":
    unittest.main()

