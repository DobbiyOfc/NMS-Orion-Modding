import tempfile
import unittest
from pathlib import Path

from toolchain.mbin.auto_updater import (
    PCBanksDiffReport,
    backup_mod_files,
    parse_pcbanks_diff,
    read_mod_health_report,
    three_way_merge_mxml,
    triage_mod_files,
)


class TestAutoUpdater(unittest.TestCase):
    def test_parse_diff_and_triage(self):
        diff_text = "\n".join(
            [
                "PCBANKS Diff report for Hash_v1-Hash_v2",
                ">>> Total files with different HASH: 2 {",
                "GLOBALS/GCCAMERAGLOBALS.GLOBAL.MBIN",
                "SHADERS/CODE/BIN/PC/TEST.SPV",
                "}",
                ">>> New files: 0 {",
                "}",
                ">>> Removed files: 0 {",
                "}",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "Diff.lua"
            p.write_text(diff_text, encoding="utf-8")
            diff = parse_pcbanks_diff(p)

        self.assertIn("GLOBALS/GCCAMERAGLOBALS.GLOBAL.MBIN", diff.changed)
        self.assertIn("SHADERS/CODE/BIN/PC/TEST.SPV", diff.changed)

        safe_res = triage_mod_files("ShipMod", ["METADATA/REALITY/TABLES/GCTECHNOLOGYTABLE.MBIN"], diff)
        self.assertEqual(safe_res.status, "SAFE")

        rebuild_res = triage_mod_files("CamMod", ["GLOBALS/GCCAMERAGLOBALS.GLOBAL.MXML"], diff)
        self.assertEqual(rebuild_res.status, "NEEDS_REBUILD")
        self.assertEqual(rebuild_res.affected_files, ["GLOBALS/GCCAMERAGLOBALS.GLOBAL.MBIN"])

        shader_res = triage_mod_files("ShaderMod", ["SHADERS/CODE/BIN/PC/TEST.SPV"], diff)
        self.assertEqual(shader_res.status, "SHADER_CONFLICT")

    def test_three_way_merge_clean_and_conflict(self):
        vanilla_old = (
            '<Data template="cGcCameraGlobals">'
            '<Property name="Fov" value="75.000000" />'
            '<Property name="OldOnly" value="1" />'
            "</Data>"
        )
        mod_old = (
            '<Data template="cGcCameraGlobals">'
            '<Property name="Fov" value="100.000000" />'
            '<Property name="OldOnly" value="2" />'
            "</Data>"
        )
        vanilla_new = (
            '<Data template="cGcCameraGlobals">'
            '<Property name="Fov" value="80.000000" />'
            '<Property name="NewField" value="true" />'
            "</Data>"
        )

        res = three_way_merge_mxml(vanilla_old, mod_old, vanilla_new)
        self.assertFalse(res.success)
        self.assertEqual(len(res.applied_changes), 1)
        self.assertEqual(res.applied_changes[0][1], "100.000000")
        self.assertIn('value="100.000000"', res.merged_xml)
        self.assertIn('value="true"', res.merged_xml)
        self.assertEqual(len(res.conflicts), 1)
        self.assertEqual(res.conflicts[0].reason, "CONFLICT_REMOVED_OR_RENAMED")

    def test_backup_and_health_report_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod_dir = Path(tmp) / "mods" / "MyMod"
            mod_dir.mkdir(parents=True)
            (mod_dir / "test.mxml").write_text("<Data />", encoding="utf-8")

            bkp = backup_mod_files(mod_dir, Path(tmp) / "backup", "5.10.0")
            self.assertTrue((bkp / "test.mxml").exists())

            rep_path = Path(tmp) / "mod_health_report.json"
            self.assertEqual(read_mod_health_report(rep_path), {"nms_updated": False, "mods": []})
            rep_path.write_text('{"nms_updated": true, "mods": [{"mod_id": "a"}]}', encoding="utf-8")
            loaded = read_mod_health_report(rep_path)
            self.assertTrue(loaded["nms_updated"])
            self.assertEqual(len(loaded["mods"]), 1)


if __name__ == "__main__":
    unittest.main()
