"""Regression tests for technical audit fixes (AutoSync, CLI schema, MCP, Release Packager)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestAuditFixes(unittest.TestCase):
    def test_orion_mcp_imports_and_paths(self) -> None:
        import types

        fake_mcp_mod = types.ModuleType("mcp")
        fake_server_mod = types.ModuleType("mcp.server")
        fake_mcpserver_mod = types.ModuleType("mcp.server.mcpserver")

        class _FakeMCPServer:
            def __init__(self, _name: str) -> None:
                pass

            def tool(self):
                return lambda fn: fn

        fake_mcpserver_mod.MCPServer = _FakeMCPServer  # type: ignore[attr-defined]
        with mock.patch.dict(
            sys.modules,
            {
                "mcp": fake_mcp_mod,
                "mcp.server": fake_server_mod,
                "mcp.server.mcpserver": fake_mcpserver_mod,
            },
        ):
            from toolchain.scripts import orion_mcp

            self.assertEqual(orion_mcp.ROOT, ROOT)
            self.assertTrue(hasattr(orion_mcp, "os"))

            with mock.patch("subprocess.run") as m_run:
                m_run.return_value = mock.MagicMock(returncode=0, stdout="OK", stderr="")
                res = orion_mcp.orion_build_dll()
                self.assertTrue(res["passed"])
                args = m_run.call_args[0][0]
                self.assertEqual(args[0], "cmd.exe")
                self.assertEqual(args[1], "/c")

    def test_package_release_version_and_root(self) -> None:
        from toolchain.scripts import package_release

        self.assertEqual(package_release.ROOT, ROOT)
        expected_ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(package_release.VERSION, expected_ver)

    def test_cli_manifest_schema_validation(self) -> None:
        from sdk.cli import orion_cli

        with tempfile.TemporaryDirectory() as td:
            mod_dir = Path(td)
            # Valid manifest
            (mod_dir / "orion_mod.json").write_text(
                json.dumps({
                    "id": "valid_mod_1",
                    "version": "1.0.0",
                    "api_version": "1.0",
                    "entry": "main",
                    "permissions": ["unsafe.memory"],
                    "max_memory_mb": 32,
                }),
                encoding="utf-8",
            )
            self.assertIsNotNone(orion_cli._load_mod_manifest(mod_dir, "check"))

            # Invalid permission
            (mod_dir / "orion_mod.json").write_text(
                json.dumps({
                    "id": "valid_mod_1",
                    "version": "1.0.0",
                    "api_version": "1.0",
                    "entry": "main",
                    "permissions": ["invalid.perm"],
                }),
                encoding="utf-8",
            )
            self.assertIsNone(orion_cli._load_mod_manifest(mod_dir, "check"))

            # Invalid id pattern
            (mod_dir / "orion_mod.json").write_text(
                json.dumps({
                    "id": "Invalid-Mod!",
                    "version": "1.0.0",
                    "api_version": "1.0",
                    "entry": "main",
                }),
                encoding="utf-8",
            )
            self.assertIsNone(orion_cli._load_mod_manifest(mod_dir, "check"))

    def test_auto_sync_fail_closed_and_quarantine_restore(self) -> None:
        from toolchain.platform import auto_sync

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            game_dir = tmp / "NMS"
            (game_dir / "Binaries").mkdir(parents=True)
            (game_dir / "Binaries" / "NMS.exe").write_bytes(b"MZ" + b"\x00" * 64)
            (game_dir / "GAMEDATA" / "PCBANKS").mkdir(parents=True)
            mods_dst = game_dir / "GAMEDATA" / "MODS"
            mods_dst.mkdir(parents=True)
            (mods_dst / "broken_mod.orionmod").write_bytes(b"PKG")

            proj_root = tmp / "projects"
            bmod = proj_root / "BrokenMod"
            bmod.mkdir(parents=True)
            (bmod / "orion_mod.json").write_text(
                json.dumps({"id": "broken_mod", "version": "1.0.0", "api_version": "1.0", "entry": "main"}),
                encoding="utf-8",
            )

            fp_file = tmp / "cache" / "fp.json"
            rep_file = tmp / "cache" / "report.json"
            q_dir = tmp / "quarantine"
            active_dir = tmp / "active_mods"
            active_dir.mkdir()

            with (
                mock.patch.object(auto_sync, "FINGERPRINT_FILE", fp_file),
                mock.patch.object(auto_sync, "REPORT_FILE", rep_file),
                mock.patch.object(auto_sync, "CACHE_DIR", tmp / "cache"),
                mock.patch.object(auto_sync, "PROJECTS_DIR", proj_root),
                mock.patch.object(auto_sync, "QUARANTINE_DIR", q_dir),
                mock.patch.object(auto_sync, "ACTIVE_MODS_DIR", active_dir),
                mock.patch.object(auto_sync, "LUAUC_EXE", tmp / "missing_orion_luauc.exe"),
                mock.patch.object(auto_sync, "_active_mod_ids", return_value={"broken_mod"}),
            ):
                rep = auto_sync.check_and_sync(nms_dir=game_dir, force=True, skip_reflect=True)
                self.assertFalse(rep["ok"])
                self.assertFalse(fp_file.exists(), "Fingerprint must not be committed on failure")
                self.assertEqual(len(rep["quarantined_mods"]), 1)
                self.assertTrue((q_dir / "broken_mod.orionmod").exists())
                self.assertFalse((mods_dst / "broken_mod.orionmod").exists())

                # Restore quarantined mod
                self.assertTrue(auto_sync.restore_quarantined_mod("broken_mod", game_dir))
                self.assertTrue((mods_dst / "broken_mod.orionmod").exists())


if __name__ == "__main__":
    unittest.main()
