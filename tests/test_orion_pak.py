"""Unit tests for native HGPAK v2 archive packing, reading, and verification (`toolchain.orion_pak`)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from toolchain.orion_pak import OrionPak, pack_directory


class TestOrionPak(unittest.TestCase):
    def test_pack_read_verify_and_unpack_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_dir = root / "mod_src"
            (src_dir / "METADATA").mkdir(parents=True)
            (src_dir / "TEXTURES").mkdir(parents=True)

            sample_a = b"\xCC\xCC\xCC\xCC" + b"ORION_MBIN_PAYLOAD" * 64
            sample_b = b"DDS " + bytes(range(256))
            (src_dir / "METADATA" / "TEST.MBIN").write_bytes(sample_a)
            (src_dir / "TEXTURES" / "ICON.DDS").write_bytes(sample_b)

            out_pak = root / "test_mod.pak"
            info = pack_directory(src_dir, out_pak, compress=True)
            self.assertTrue(out_pak.exists())
            self.assertEqual(info["files"], 2)

            with OrionPak(out_pak) as pak:
                report = pak.verify(check_chunks=True)
                self.assertTrue(report["valid"], f"PAK verification failed: {report}")
                self.assertEqual(len(pak), 2)
                self.assertIn("METADATA/TEST.MBIN", pak)
                self.assertEqual(pak.read_bytes("METADATA/TEST.MBIN"), sample_a)
                self.assertEqual(pak.read_bytes("textures\\icon.dds"), sample_b)

                extracted_dir = root / "extracted"
                pak.unpack(extracted_dir, ["METADATA/TEST.MBIN"])
                self.assertEqual((extracted_dir / "METADATA" / "TEST.MBIN").read_bytes(), sample_a)


if __name__ == "__main__":
    unittest.main(verbosity=2)
