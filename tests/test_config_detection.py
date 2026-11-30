"""Unit tests for automatic No Man's Sky directory & platform detection."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from toolchain.ui_tokens.config import (
    _parse_steam_library_folders,
    detect_nms_game_dir,
    detect_nms_platform,
)


class TestNMSDetection(unittest.TestCase):
    def test_parse_steam_library_folders_vdf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vdf = Path(td) / "libraryfolders.vdf"
            vdf.write_text(
                '"libraryfolders"\n{\n  "0"\n  {\n    "path"\t\t"D:\\\\Games\\\\Steam"\n  }\n}\n',
                encoding="utf-8",
            )
            libs = _parse_steam_library_folders(vdf)
            self.assertEqual(libs, [Path(r"D:\Games\Steam\steamapps\common\No Man's Sky")])

    def test_env_override_detects_custom_nms_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_nms = Path(td) / "CustomNMS"
            (fake_nms / "Binaries").mkdir(parents=True)
            (fake_nms / "Binaries" / "NMS.exe").write_bytes(b"MZ")
            with mock.patch.dict(os.environ, {"NMS_GAME_DIR": str(fake_nms)}):
                detected = detect_nms_game_dir()
                self.assertEqual(detected, fake_nms)
                self.assertEqual(detect_nms_platform(detected), "custom")

    def test_auto_detect_returns_valid_nms_when_installed(self) -> None:
        detected = detect_nms_game_dir()
        if detected is not None:
            self.assertTrue((detected / "Binaries" / "NMS.exe").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
