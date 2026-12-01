"""Safety and modularization tests for Orion CLI (`sdk/cli/`)."""

from __future__ import annotations

import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sdk.cli import common, orion_cli
from sdk.cli.commands import project as project_cmds
from sdk.cli.main import build_parser


class TestCliModularization(unittest.TestCase):
    def test_orion_cli_facade_reexports(self) -> None:
        expected_symbols = [
            "ROOT",
            "LUAUC_EXE",
            "INSTALLER_EXE",
            "GLSLANG_EXE",
            "TESTS_EXE",
            "TYPES_FILE",
            "DIST_DIR",
            "_ALLOWED_PERMISSIONS",
            "_validate_manifest_schema",
            "_load_mod_manifest",
            "_load_json_arg",
            "_parse_vec3_csv",
            "_install_mod_package",
            "build_parser",
            "main",
            "cmd_new",
            "cmd_check",
            "cmd_build",
            "cmd_export",
            "cmd_install",
            "cmd_uninstall",
            "cmd_backup_saves",
            "cmd_inspect",
            "cmd_mcp",
            "cmd_preview_model",
        ]
        for sym in expected_symbols:
            self.assertTrue(hasattr(orion_cli, sym), f"Missing re-exported symbol: {sym}")

    def test_submodules_import_without_circular_imports(self) -> None:
        modules = [
            "sdk.cli",
            "sdk.cli.common",
            "sdk.cli.validators",
            "sdk.cli.validators.manifest",
            "sdk.cli.validators.project",
            "sdk.cli.commands",
            "sdk.cli.commands.project",
            "sdk.cli.commands.build",
            "sdk.cli.commands.package",
            "sdk.cli.commands.install",
            "sdk.cli.commands.assets",
            "sdk.cli.commands.saves",
            "sdk.cli.commands.diagnostics",
            "sdk.cli.main",
            "sdk.cli.orion_cli",
        ]
        for mod_name in modules:
            mod = importlib.import_module(mod_name)
            self.assertIsNotNone(mod)

    def test_direct_script_execution_without_pythonpath(self) -> None:
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        proc = subprocess.run(
            [sys.executable, str(ROOT / "sdk" / "cli" / "orion_cli.py"), "--help"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("new", proc.stdout)
        self.assertIn("check", proc.stdout)
        self.assertIn("install", proc.stdout)

    def test_parser_flags_new_and_check(self) -> None:
        parser = build_parser()
        args_new = parser.parse_args(["new", "DemoMod", "--force", "--dry-run", "--type", "hybrid", "--template", "gameplay"])
        self.assertEqual(args_new.cmd, "new")
        self.assertEqual(args_new.name, "DemoMod")
        self.assertTrue(args_new.force)
        self.assertTrue(args_new.dry_run)
        self.assertEqual(args_new.type, "hybrid")
        self.assertEqual(args_new.template, "gameplay")

        args_check = parser.parse_args(["check", "some/mod/dir"])
        self.assertEqual(args_check.cmd, "check")
        self.assertEqual(args_check.mod_dir, "some/mod/dir")


class TestCmdNewSafety(unittest.TestCase):
    def test_new_succeeds_in_nonexistent_and_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            rc = project_cmds.cmd_new(
                Namespace(name="FreshLuau", type="luau", template="hud", author="Tester", dir=str(base), force=False, dry_run=False)
            )
            self.assertEqual(rc, 0)
            fresh = base / "FreshLuau"
            self.assertTrue((fresh / "orion_mod.json").is_file())
            self.assertTrue((fresh / ".luaurc").is_file())
            self.assertTrue((fresh / "src" / "main.luau").is_file())

            empty_target = base / "EmptyTarget"
            empty_target.mkdir()
            rc_empty = project_cmds.cmd_new(
                Namespace(name="EmptyTarget", type="luau", template="gameplay", author="Tester", dir=str(base), force=False, dry_run=False)
            )
            self.assertEqual(rc_empty, 0)
            self.assertTrue((empty_target / "src" / "main.luau").is_file())
            self.assertIn("--!native", (empty_target / "src" / "main.luau").read_text(encoding="utf-8"))

            for mtype in ("patch", "asset", "hybrid"):
                rc_t = project_cmds.cmd_new(
                    Namespace(name=f"Mod_{mtype}", type=mtype, template="hud", author="Tester", dir=str(base), force=False, dry_run=False)
                )
                self.assertEqual(rc_t, 0)
                self.assertTrue((base / f"Mod_{mtype}" / "GLOBALS").is_dir())

    def test_new_blocks_non_empty_dir_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "ExistingMod"
            target.mkdir()
            (target / "existing.txt").write_text("keep me", encoding="utf-8")
            (target / "orion_mod.json").write_text('{"keep": true}', encoding="utf-8")

            err = io.StringIO()
            with redirect_stderr(err):
                rc = project_cmds.cmd_new(
                    Namespace(name="ExistingMod", type="luau", template="hud", author="Tester", dir=str(base), force=False, dry_run=False)
                )

            self.assertNotEqual(rc, 0)
            self.assertIn("not empty", err.getvalue().lower())
            self.assertIn("--force", err.getvalue())
            self.assertEqual((target / "existing.txt").read_text(encoding="utf-8"), "keep me")
            self.assertEqual((target / "orion_mod.json").read_text(encoding="utf-8"), '{"keep": true}')
            self.assertFalse((target / "src" / "main.luau").exists())
            self.assertFalse((target / ".luaurc").exists())

    def test_new_allows_non_empty_dir_with_force(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "ForceMod"
            target.mkdir()
            (target / "existing.txt").write_text("keep unrelated", encoding="utf-8")
            (target / "orion_mod.json").write_text('{"keep": false}', encoding="utf-8")

            rc = project_cmds.cmd_new(
                Namespace(name="ForceMod", type="luau", template="hud", author="Tester", dir=str(base), force=True, dry_run=False)
            )
            self.assertEqual(rc, 0)
            self.assertEqual((target / "existing.txt").read_text(encoding="utf-8"), "keep unrelated")
            manifest = json.loads((target / "orion_mod.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["id"], "forcemod")
            self.assertTrue((target / "src" / "main.luau").is_file())

    def test_new_rejects_regular_file_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            file_target = base / "NotADir"
            file_target.write_text("important binary/text data", encoding="utf-8")

            for force_flag in (False, True):
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = project_cmds.cmd_new(
                        Namespace(
                            name="NotADir",
                            type="luau",
                            template="hud",
                            author="Tester",
                            dir=str(base),
                            force=force_flag,
                            dry_run=False,
                        )
                    )
                self.assertNotEqual(rc, 0)
                self.assertIn("not a directory", err.getvalue().lower())
                self.assertEqual(file_target.read_text(encoding="utf-8"), "important binary/text data")

    def test_new_dry_run_clean_dir_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "DryClean"
            out = io.StringIO()
            with redirect_stdout(out):
                rc = project_cmds.cmd_new(
                    Namespace(name="DryClean", type="luau", template="hud", author="Tester", dir=str(base), force=False, dry_run=True)
                )
            self.assertEqual(rc, 0)
            self.assertFalse(target.exists())
            text = out.getvalue()
            self.assertIn("[CREATE]", text)
            self.assertIn("orion_mod.json", text)
            self.assertIn(".luaurc", text)
            self.assertIn("main.luau", text)

    def test_new_dry_run_force_non_empty_dir_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "DryForce"
            target.mkdir()
            (target / "orion_mod.json").write_text('{"original": true}', encoding="utf-8")

            out = io.StringIO()
            with redirect_stdout(out):
                rc = project_cmds.cmd_new(
                    Namespace(name="DryForce", type="luau", template="hud", author="Tester", dir=str(base), force=True, dry_run=True)
                )
            self.assertEqual(rc, 0)
            self.assertEqual((target / "orion_mod.json").read_text(encoding="utf-8"), '{"original": true}')
            self.assertFalse((target / "src").exists())
            text = out.getvalue()
            self.assertIn("[OVERWRITE]", text)
            self.assertIn("[CREATE]", text)
            self.assertIn("orion_mod.json", text)
            self.assertIn("main.luau", text)

    def test_new_dry_run_without_force_on_non_empty_dir_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "DryBlocked"
            target.mkdir()
            (target / "notes.txt").write_text("do not touch", encoding="utf-8")

            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = project_cmds.cmd_new(
                    Namespace(name="DryBlocked", type="luau", template="hud", author="Tester", dir=str(base), force=False, dry_run=True)
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual((target / "notes.txt").read_text(encoding="utf-8"), "do not touch")
            self.assertFalse((target / "orion_mod.json").exists())
            self.assertIn("orion_mod.json", out.getvalue())
            self.assertIn("--force", err.getvalue())


class TestCmdCheckSafety(unittest.TestCase):
    @staticmethod
    def _create_valid_mod(mod_dir: Path) -> None:
        (mod_dir / "src").mkdir(parents=True, exist_ok=True)
        (mod_dir / "orion_mod.json").write_text(
            json.dumps({
                "id": "check_test_mod",
                "name": "CheckTestMod",
                "version": "1.0.0",
                "api_version": "1.0",
                "entry": "main",
                "profile": "luau",
            }),
            encoding="utf-8",
        )
        (mod_dir / "src" / "main.luau").write_text("local M = {}\nfunction M.onBoot() end\nreturn M\n", encoding="utf-8")

    def test_check_uses_external_temp_dir_and_leaves_mod_dir_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            mod_dir = base / "my_mod"
            self._create_valid_mod(mod_dir)
            fake_luauc = base / "orion_luauc.exe"
            fake_luauc.write_bytes(b"MZ")
            before_files = sorted(p.relative_to(mod_dir).as_posix() for p in mod_dir.rglob("*"))

            captured_out: list[Path] = []
            dir_during_run: list[list[str]] = []

            def _fake_run(cmd, *_args, **_kwargs):
                out_path = Path(cmd[2])
                captured_out.append(out_path)
                out_path.write_bytes(b"ORIONMOD")
                dir_during_run.append(sorted(p.relative_to(mod_dir).as_posix() for p in mod_dir.rglob("*")))
                return mock.MagicMock(returncode=0)

            with mock.patch.object(common, "LUAUC_EXE", fake_luauc), mock.patch("subprocess.run", side_effect=_fake_run):
                rc = project_cmds.cmd_check(Namespace(mod_dir=str(mod_dir)))

            self.assertEqual(rc, 0)
            self.assertEqual(len(captured_out), 1)
            out_path = captured_out[0]
            self.assertFalse(out_path.resolve().is_relative_to(mod_dir.resolve()))
            self.assertFalse(out_path.parent.exists(), "Temp dir must be cleaned up after cmd_check")
            self.assertEqual(dir_during_run[0], before_files)
            after_files = sorted(p.relative_to(mod_dir).as_posix() for p in mod_dir.rglob("*"))
            self.assertEqual(after_files, before_files)

    def test_check_cleans_up_temp_dir_on_compiler_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            mod_dir = base / "fail_mod"
            self._create_valid_mod(mod_dir)
            fake_luauc = base / "orion_luauc.exe"
            fake_luauc.write_bytes(b"MZ")
            captured_out: list[Path] = []

            def _fake_run(cmd, *_args, **_kwargs):
                out_path = Path(cmd[2])
                captured_out.append(out_path)
                out_path.write_bytes(b"PARTIAL")
                return mock.MagicMock(returncode=1)

            with mock.patch.object(common, "LUAUC_EXE", fake_luauc), mock.patch("subprocess.run", side_effect=_fake_run):
                rc = project_cmds.cmd_check(Namespace(mod_dir=str(mod_dir)))

            self.assertEqual(rc, 1)
            self.assertFalse(captured_out[0].parent.exists())
            self.assertFalse((mod_dir / ".check_tmp.orionmod").exists())

    def test_check_cleans_up_temp_dir_on_exception(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            mod_dir = base / "exc_mod"
            self._create_valid_mod(mod_dir)
            fake_luauc = base / "orion_luauc.exe"
            fake_luauc.write_bytes(b"MZ")
            captured_out: list[Path] = []

            def _fake_run(cmd, *_args, **_kwargs):
                out_path = Path(cmd[2])
                captured_out.append(out_path)
                out_path.write_bytes(b"PARTIAL")
                raise RuntimeError("boom")

            with mock.patch.object(common, "LUAUC_EXE", fake_luauc), mock.patch("subprocess.run", side_effect=_fake_run):
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    project_cmds.cmd_check(Namespace(mod_dir=str(mod_dir)))

            self.assertFalse(captured_out[0].parent.exists())
            self.assertFalse((mod_dir / ".check_tmp.orionmod").exists())

    @unittest.skipIf(not common.LUAUC_EXE.exists(), "orion_luauc.exe not built")
    def test_check_real_luauc_integration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            rc_new = project_cmds.cmd_new(
                Namespace(name="RealCheckMod", type="luau", template="hud", author="Tester", dir=str(base), force=False, dry_run=False)
            )
            self.assertEqual(rc_new, 0)
            mod_dir = base / "RealCheckMod"
            before_files = sorted(p.relative_to(mod_dir).as_posix() for p in mod_dir.rglob("*"))

            rc_check = project_cmds.cmd_check(Namespace(mod_dir=str(mod_dir)))
            self.assertEqual(rc_check, 0)
            after_files = sorted(p.relative_to(mod_dir).as_posix() for p in mod_dir.rglob("*"))
            self.assertEqual(after_files, before_files)
            self.assertFalse((mod_dir / ".check_tmp.orionmod").exists())


if __name__ == "__main__":
    unittest.main()
