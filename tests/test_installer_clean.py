"""Isolated clean install/uninstall & byte-for-byte winmm.dll rollback tests."""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sdk.cli import orion_cli
from toolchain.scripts import orion_installer


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _create_fake_nms(root: Path, *, gamepass: bool = False) -> tuple[Path, Path]:
    base = (root / "Content") if gamepass else root
    bin_dir = base / "Binaries"
    mods_dir = base / "GAMEDATA" / "MODS"
    bin_dir.mkdir(parents=True, exist_ok=True)
    mods_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "NMS.exe").write_bytes(b"MZ" + b"\x00" * 64)
    return bin_dir, mods_dir


def _make_writable_tree(root: Path) -> None:
    for p in root.rglob("*"):
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass


@unittest.skipIf(not orion_installer.PROXY_DLL_SRC.exists(), "runtime/winmm.dll not built")
class TestInstallerClean(unittest.TestCase):
    def test_clean_install_and_uninstall_without_prior_winmm(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            game_dir = Path(td) / "No Mans Sky"
            bin_dir, mods_dir = _create_fake_nms(game_dir)
            third_party_dll = bin_dir / "ThirdPartyAudio.dll"
            third_party_dll.write_bytes(b"3P_AUDIO_BYTES")
            existing_mod = mods_dir / "ExistingMod.pak"
            existing_mod.write_bytes(b"EXISTING_PAK")

            rc_in = orion_installer.install(game_dir, platform="steam")
            self.assertEqual(rc_in, 0)

            installed_winmm = bin_dir / "winmm.dll"
            cfg_path = bin_dir / "orion_install.cfg"
            self.assertTrue(installed_winmm.is_file())
            self.assertEqual(installed_winmm.read_bytes(), orion_installer.PROXY_DLL_SRC.read_bytes())
            self.assertFalse((bin_dir / "winmm.dll.pre_orion_bak").exists())

            cfg_text = cfg_path.read_text(encoding="utf-8")
            self.assertIn(f"orion_root={orion_installer.ROOT}", cfg_text)
            self.assertIn("platform=steam", cfg_text)
            self.assertIn("runtime=luau", cfg_text)
            self.assertTrue(os.access(cfg_path, os.R_OK | os.W_OK))
            self.assertEqual(third_party_dll.read_bytes(), b"3P_AUDIO_BYTES")
            self.assertEqual(existing_mod.read_bytes(), b"EXISTING_PAK")

            rc_out = orion_installer.uninstall(game_dir)
            self.assertEqual(rc_out, 0)
            self.assertFalse(installed_winmm.exists())
            self.assertFalse(cfg_path.exists())
            self.assertEqual(third_party_dll.read_bytes(), b"3P_AUDIO_BYTES")
            self.assertEqual(existing_mod.read_bytes(), b"EXISTING_PAK")

    def test_install_preserves_and_restores_third_party_winmm_byte_for_byte(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            game_dir = Path(td) / "No Mans Sky"
            bin_dir, _ = _create_fake_nms(game_dir)
            original_bytes = b"MZ_THIRD_PARTY_WINMM_PROXY_" + bytes(range(256)) * 4
            original_hash = _sha256(original_bytes)
            winmm_path = bin_dir / "winmm.dll"
            winmm_path.write_bytes(original_bytes)

            # Double install must preserve original backup rather than overwriting it with Orion's winmm.dll
            self.assertEqual(orion_installer.install(game_dir, platform="steam"), 0)
            self.assertEqual(orion_installer.install(game_dir, platform="steam"), 0)

            bak_path = bin_dir / "winmm.dll.pre_orion_bak"
            self.assertTrue(bak_path.is_file())
            self.assertEqual(_sha256(bak_path.read_bytes()), original_hash)
            self.assertEqual(winmm_path.read_bytes(), orion_installer.PROXY_DLL_SRC.read_bytes())

            # First uninstall restores third-party winmm.dll byte-for-byte
            self.assertEqual(orion_installer.uninstall(game_dir), 0)
            self.assertFalse(bak_path.exists())
            self.assertTrue(winmm_path.is_file())
            self.assertEqual(winmm_path.read_bytes(), original_bytes)
            self.assertEqual(_sha256(winmm_path.read_bytes()), original_hash)

            # Second uninstall must be idempotent and MUST NOT delete the restored third-party winmm.dll
            self.assertEqual(orion_installer.uninstall(game_dir), 0)
            self.assertTrue(winmm_path.is_file())
            self.assertEqual(winmm_path.read_bytes(), original_bytes)

    def test_uninstall_without_orion_preserves_third_party_winmm(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            game_dir = Path(td) / "No Mans Sky"
            bin_dir, _ = _create_fake_nms(game_dir)
            winmm_path = bin_dir / "winmm.dll"
            third_party_bytes = b"MZ_RESHADE_OR_SPECIALK_WINMM"
            winmm_path.write_bytes(third_party_bytes)

            rc = orion_installer.uninstall(game_dir)
            self.assertEqual(rc, 0)
            self.assertTrue(winmm_path.is_file())
            self.assertEqual(winmm_path.read_bytes(), third_party_bytes)

    def test_portable_orioncore_cleanup_and_readonly_winmm(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            game_dir = Path(td) / "No Mans Sky"
            bin_dir, _ = _create_fake_nms(game_dir)
            try:
                third_party_bytes = b"MZ_READONLY_THIRD_PARTY_WINMM"
                winmm_path = bin_dir / "winmm.dll"
                winmm_path.write_bytes(third_party_bytes)
                os.chmod(winmm_path, stat.S_IREAD)

                # Simulate Portable OrionCore.dll + unrelated Other.dll
                portable_core = bin_dir / "OrionCore.dll"
                portable_core.write_bytes(b"MZ" + b"Orion_Init" + b"\x00" * 32)
                other_dll = bin_dir / "Other.dll"
                other_dll.write_bytes(b"MZ_UNRELATED_DLL")

                self.assertEqual(orion_installer.install(game_dir, platform="steam"), 0)
                os.chmod(winmm_path, stat.S_IREAD)
                os.chmod(bin_dir / "orion_install.cfg", stat.S_IREAD)
                os.chmod(portable_core, stat.S_IREAD)

                self.assertEqual(orion_installer.uninstall(game_dir), 0)
                self.assertFalse(portable_core.exists())
                self.assertTrue(other_dll.is_file())
                self.assertEqual(other_dll.read_bytes(), b"MZ_UNRELATED_DLL")
                self.assertTrue(winmm_path.is_file())
                self.assertEqual(winmm_path.read_bytes(), third_party_bytes)
            finally:
                _make_writable_tree(Path(td))

    def test_proton_launch_note_created_and_cleaned(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            game_dir = Path(td) / "No Mans Sky"
            bin_dir, _ = _create_fake_nms(game_dir)
            note_path = bin_dir / "orion_proton_launch.txt"

            self.assertEqual(orion_installer.install(game_dir, platform="proton"), 0)
            self.assertTrue(note_path.is_file())
            self.assertIn('WINEDLLOVERRIDES="winmm=n,b" %command%', note_path.read_text(encoding="utf-8"))

            # Switching to Steam removes stale Proton note
            self.assertEqual(orion_installer.install(game_dir, platform="steam"), 0)
            self.assertFalse(note_path.exists())

            # Re-install Proton then uninstall removes Proton note
            self.assertEqual(orion_installer.install(game_dir, platform="proton"), 0)
            self.assertTrue(note_path.is_file())
            self.assertEqual(orion_installer.uninstall(game_dir), 0)
            self.assertFalse(note_path.exists())

    def test_gamepass_layout_and_cli_install_uninstall_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            gp_root = Path(td) / "XboxGames" / "No Man's Sky"
            bin_dir, mods_dir = _create_fake_nms(gp_root, gamepass=True)

            mod_pkg_1 = Path(td) / "sample_mod_a.orionmod"
            mod_pkg_1.write_bytes(b"ORIONMOD_A")
            mod_pkg_2 = Path(td) / "sample_mod_b.orionmod"
            mod_pkg_2.write_bytes(b"ORIONMOD_B")

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(orion_cli.main(["install", "--game-dir", str(gp_root)]), 0)
                self.assertEqual(orion_cli.main(["install", str(mod_pkg_1), "--game-dir", str(gp_root)]), 0)
                self.assertEqual(orion_cli.main(["install-mod", str(mod_pkg_2), "--game-dir", str(gp_root)]), 0)

            self.assertTrue((bin_dir / "winmm.dll").is_file())
            self.assertIn("platform=gamepass", (bin_dir / "orion_install.cfg").read_text(encoding="utf-8"))
            self.assertEqual((mods_dir / "sample_mod_a.orionmod").read_bytes(), b"ORIONMOD_A")
            self.assertEqual((mods_dir / "sample_mod_b.orionmod").read_bytes(), b"ORIONMOD_B")

            with redirect_stdout(out):
                self.assertEqual(orion_cli.main(["uninstall", "--game-dir", str(gp_root)]), 0)

            self.assertFalse((bin_dir / "winmm.dll").exists())
            self.assertFalse((bin_dir / "orion_install.cfg").exists())
            # Uninstalling runtime must not delete installed mods
            self.assertTrue((mods_dir / "sample_mod_a.orionmod").is_file())
            self.assertTrue((mods_dir / "sample_mod_b.orionmod").is_file())

    def test_nonexistent_game_dir_returns_error_and_creates_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bogus_dir = Path(td) / "DoesNotExistNMS"
            mod_pkg = Path(td) / "test.orionmod"
            mod_pkg.write_bytes(b"ORIONMOD")

            for argv in (
                ["install", "--game-dir", str(bogus_dir)],
                ["install", str(mod_pkg), "--game-dir", str(bogus_dir)],
                ["uninstall", "--game-dir", str(bogus_dir)],
            ):
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = orion_cli.main(argv)
                self.assertEqual(rc, 1)
                self.assertFalse(bogus_dir.exists())
                self.assertFalse((bogus_dir / "GAMEDATA" / "MODS").exists())

            err2 = io.StringIO()
            with redirect_stderr(err2):
                rc_inst = orion_installer.main(["--install", "--game-dir", str(bogus_dir)])
                rc_uninst = orion_installer.main(["--uninstall", "--game-dir", str(bogus_dir)])
            self.assertEqual(rc_inst, 1)
            self.assertEqual(rc_uninst, 1)
            self.assertFalse(bogus_dir.exists())


if __name__ == "__main__":
    unittest.main()
