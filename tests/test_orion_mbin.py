"""Round-trip & cross-verification tests for OrionMBIN against real NMS files and MBINCompiler.exe."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from toolchain.ui_tokens.config import ORION_ROOT, detect_nms_game_dir
from toolchain.mbin import (
    SchemaRegistry,
    from_mxml,
    read_mbin,
    read_mbin_bytes,
    to_mxml,
    write_mbin,
    write_mbin_bytes,
)

MBIN_COMPILER = ORION_ROOT / "tools" / "MBINCompiler.exe"
NMS_DIR = detect_nms_game_dir()
PCBANKS = (NMS_DIR / "GAMEDATA" / "PCBANKS") if NMS_DIR else None


def _extract_pak_file(vpath: str, dest: Path) -> Path:
    from toolchain.orion_pak import OrionPak

    assert PCBANKS is not None and PCBANKS.exists(), "PCBANKS not found"
    target = vpath.lower()
    for pak_path in sorted(PCBANKS.glob("*.pak")):
        try:
            with OrionPak(pak_path) as pak:
                for fn in pak.filenames:
                    if fn.lower() == target:
                        pak.unpack(dest, [fn])
                        return dest / fn
        except Exception:
            continue
    raise FileNotFoundError(f"Could not find {vpath} in PCBANKS")


class TestOrionMBIN(unittest.TestCase):
    registry: SchemaRegistry

    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = SchemaRegistry.load_or_extract()

    def test_01_schema_registry_coverage(self) -> None:
        self.assertGreaterEqual(len(self.registry.by_name), 2500)
        mat = self.registry.get_by_name("cTkMaterialData")
        self.assertIsNotNone(mat)
        assert mat is not None
        self.assertEqual(mat.size, 0xA8)
        self.assertEqual(len(mat.members), 17)

        prod = self.registry.get_by_name("cGcProductTable")
        self.assertIsNotNone(prod)
        assert prod is not None
        self.assertEqual(prod.members[0].name, "Table")

        mat_flags = self.registry.get_by_name("cTkMaterialFlags")
        self.assertIsNotNone(mat_flags)
        assert mat_flags is not None
        self.assertEqual(mat_flags.members[0].enum_values[0], "_F01_DIFFUSEMAP")

    @unittest.skipIf(PCBANKS is None or not PCBANKS.exists(), "NMS PCBANKS not installed")
    def test_02_material_mbin_roundtrip_and_mbincompiler_interop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            src = _extract_pak_file(
                "models/common/spacecraft/frigates/hologramfrigates/holoscience/trail_mat.material.mbin",
                tmp_path / "raw",
            )

            # 1. OrionMBIN reads vanilla .MBIN
            doc = read_mbin(src, self.registry)
            self.assertEqual(doc.template_name, "cTkMaterialData")
            self.assertEqual(doc.data["Name"], "Trail_mat")
            self.assertEqual(doc.data["Class"]["MaterialClass"], "Additive")
            self.assertEqual(doc.data["Shader"], "SHADERS/UBERSHADER.SHADER.BIN")
            self.assertEqual(
                [f["MaterialFlag"] for f in doc.data["Flags"]],
                ["_F01_DIFFUSEMAP", "_F07_UNLIT", "_F19_BILLBOARD"],
            )

            # 2. OrionMBIN MXML -> MBIN roundtrip with programmatic mutation
            xml_text = to_mxml(doc, self.registry)
            doc2 = from_mxml(xml_text, self.registry)
            self.assertEqual(doc2.data["Name"], "Trail_mat")
            self.assertEqual(doc2.data["Uniforms_Float"][0]["Name"], "gMaterialColourVec4")

            doc2.data["Name"] = "OrionCustomHoloMat"
            doc2.data["Uniforms_Float"][0]["Values"]["X"] = 0.25

            compiled_path = write_mbin(doc2, tmp_path / "out" / "custom.material.mbin", self.registry)

            # 3. Re-read with OrionMBIN
            doc3 = read_mbin(compiled_path, self.registry)
            self.assertEqual(doc3.data["Name"], "OrionCustomHoloMat")
            self.assertAlmostEqual(doc3.data["Uniforms_Float"][0]["Values"]["X"], 0.25, places=5)

            # 4. Cross-verify: Feed OrionMBIN's compiled .MBIN into official MBINCompiler.exe!
            if MBIN_COMPILER.exists():
                res = subprocess.run(
                    [str(MBIN_COMPILER), "convert", "-y", "-f", "-d", str(tmp_path / "mc_verify"), str(compiled_path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    res.returncode, 0, f"MBINCompiler rejected OrionMBIN output:\n{res.stdout}\n{res.stderr}"
                )
                mc_mxml = tmp_path / "mc_verify" / "custom.material.MXML"
                self.assertTrue(mc_mxml.exists())
                root = ET.parse(mc_mxml).getroot()
                self.assertEqual(root.attrib["template"], "cTkMaterialData")
                name_el = root.find("Property[@name='Name']")
                self.assertIsNotNone(name_el)
                assert name_el is not None
                self.assertEqual(name_el.attrib["value"], "OrionCustomHoloMat")

    @unittest.skipIf(PCBANKS is None or not PCBANKS.exists(), "NMS PCBANKS not installed")
    def test_03_entity_classpointer_roundtrip_and_mbincompiler_interop(self) -> None:
        """Tests polymorphic ClassPointer (cTkAttachmentData -> Components[]) round-trip."""
        from toolchain.orion_pak import OrionPak

        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            ent_src = None
            assert PCBANKS is not None
            for pak_path in sorted(PCBANKS.glob("*.pak")):
                try:
                    with OrionPak(pak_path) as pak:
                        for fn in pak.filenames:
                            if fn.lower().endswith(".entity.mbin") and "crate_largecyclinder" in fn.lower():
                                pak.unpack(tmp_path / "raw", [fn])
                                ent_src = tmp_path / "raw" / fn
                                break
                except Exception:
                    continue
                if ent_src:
                    break
            self.assertIsNotNone(ent_src)
            assert ent_src is not None

            doc = read_mbin(ent_src, self.registry)
            self.assertEqual(doc.template_name, "cTkAttachmentData")
            self.assertGreaterEqual(len(doc.data["Components"]), 1)

            xml_text = to_mxml(doc, self.registry)
            doc2 = from_mxml(xml_text, self.registry)
            compiled = write_mbin(doc2, tmp_path / "out" / "crate.entity.mbin", self.registry)

            doc3 = read_mbin(compiled, self.registry)
            self.assertEqual(len(doc3.data["Components"]), len(doc.data["Components"]))

            if MBIN_COMPILER.exists():
                res = subprocess.run(
                    [str(MBIN_COMPILER), "convert", "-y", "-f", "-d", str(tmp_path / "mc_ent"), str(compiled)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    res.returncode, 0, f"MBINCompiler rejected entity MBIN:\n{res.stdout}\n{res.stderr}"
                )

    @unittest.skipIf(PCBANKS is None or not PCBANKS.exists(), "NMS PCBANKS not installed")
    def test_04_product_table_large_roundtrip(self) -> None:
        """Tests large 2MB+ real table (NMS_REALITY_GCPRODUCTTABLE.MBIN) binary round-trip."""
        with tempfile.TemporaryDirectory() as td:
            src = _extract_pak_file("metadata/reality/tables/nms_reality_gcproducttable.mbin", Path(td) / "raw")
            doc = read_mbin(src, self.registry)
            self.assertEqual(doc.template_name, "cGcProductTable")
            self.assertGreater(len(doc.data["Table"]), 1000)

            rebuilt_bytes = write_mbin_bytes(doc, self.registry)
            doc2 = read_mbin_bytes(rebuilt_bytes, self.registry)
            self.assertEqual(len(doc2.data["Table"]), len(doc.data["Table"]))
            self.assertEqual(doc2.data["Table"][0]["ID"], doc.data["Table"][0]["ID"])

            # Cross-verify the 2MB+ table with MBINCompiler.exe too!
            if MBIN_COMPILER.exists():
                rebuilt_path = Path(td) / "rebuilt_producttable.mbin"
                rebuilt_path.write_bytes(rebuilt_bytes)
                res = subprocess.run(
                    [str(MBIN_COMPILER), "convert", "-y", "-f", "-d", str(Path(td) / "mc_prod"), str(rebuilt_path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    res.returncode, 0, f"MBINCompiler rejected 2MB+ ProductTable:\n{res.stdout}\n{res.stderr}"
                )

    @unittest.skipIf(PCBANKS is None or not PCBANKS.exists(), "NMS PCBANKS not installed")
    def test_05_scene_and_cli_convert_roundtrip(self) -> None:
        """Tests a 3D .SCENE.MBIN round-trip + CLI convert & inspect commands."""
        import sys
        from toolchain.orion_pak import OrionPak

        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            scene_src = None
            assert PCBANKS is not None
            for pak_path in sorted(PCBANKS.glob("*.pak")):
                try:
                    with OrionPak(pak_path) as pak:
                        for fn in pak.filenames:
                            if fn.lower().endswith(".scene.mbin") and "crate" in fn.lower():
                                pak.unpack(tmp_path / "raw", [fn])
                                scene_src = tmp_path / "raw" / fn
                                break
                except Exception:
                    continue
                if scene_src:
                    break
            self.assertIsNotNone(scene_src)
            assert scene_src is not None

            mxml_out = tmp_path / "scene.MXML"
            mbin_out = tmp_path / "scene_rebuilt.SCENE.MBIN"

            # CLI: MBIN -> MXML
            r1 = subprocess.run(
                [sys.executable, "-m", "toolchain.mbin", "convert", str(scene_src), "-o", str(mxml_out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertTrue(mxml_out.exists())

            # CLI: MXML -> MBIN
            r2 = subprocess.run(
                [sys.executable, "-m", "toolchain.mbin", "convert", str(mxml_out), "-o", str(mbin_out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertTrue(mbin_out.exists())

            # CLI: inspect
            r3 = subprocess.run(
                [sys.executable, "-m", "toolchain.mbin", "inspect", str(mbin_out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertIn("cTkSceneNodeData", r3.stdout)

            # Cross-verify rebuilt .SCENE.MBIN with official MBINCompiler.exe
            if MBIN_COMPILER.exists():
                r4 = subprocess.run(
                    [str(MBIN_COMPILER), "convert", "-y", "-f", "-d", str(tmp_path / "mc_scene"), str(mbin_out)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    r4.returncode, 0, f"MBINCompiler rejected rebuilt .SCENE.MBIN:\n{r4.stdout}\n{r4.stderr}"
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)


