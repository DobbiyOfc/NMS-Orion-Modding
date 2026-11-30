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
        disc = OrionDiscover(exe)
        # Verify .pdata function bounds on non-leaf AwardUnits (0x5ACB40)
        fb = disc.function_at(0x5ACB40)
        self.assertIsNotNone(fb)
        assert fb is not None
        self.assertEqual(fb.begin_rva, 0x5ACB40)

        # Verify caller gApplication derivation + 1-hit AOB generation on IsOnPlanet (0x2C7980)
        callers = disc.find_callers(0x2C7980, limit=10)
        self.assertTrue(any(c.gapp_rva != 0 and c.member_offset != 0 for c in callers))

        sig, hits = disc.generate_unique_aob(0x2C7980)
        self.assertEqual(hits, 1)
        self.assertTrue(len(sig.split()) >= 16)


if __name__ == "__main__":
    unittest.main()

