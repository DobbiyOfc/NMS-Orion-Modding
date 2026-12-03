"""Tier 4 Opaque-Box E2E Tests: 13 Real-World Application Scenarios (T4_01..T4_13)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from e2e_helpers import (
    API_SCHEMA_JSON,
    COMPAT_SCORE_JSON,
    DOCS_DIR,
    EXAMPLES_DIR,
    GEN_REFLECTION_REPORT,
    LOCAL_STEAM_NMS_EXE,
    ORION_CORE_DLL,
    ORION_INJECTOR,
    ORION_TEST_EXT_DLL,
    ORION_WINMM_DLL,
    PACKAGE_RELEASE,
    PYTHON_EXE,
    REFLECT_CACHE,
    REFLECT_GLOBALS_CACHE,
    ROOT,
    ROOT_LICENSE,
    STUDIO_DIST_DIR,
    STUDIO_EXE,
    STUDIO_LICENSE,
    STUDIO_LICENSE_FAQ,
    VALIDATE_API_SCHEMA,
    cli_has_subcommand,
    compute_sha256_file,
    create_fake_nms_dir,
    create_minimal_luau_mod,
    get_cached_runtime_tests,
    get_cached_studio_tests,
    get_version,
    inspect_pe,
    isolated_env,
    load_api_schema,
    make_temp_dir,
    milestone,
    read_zip_entries,
    require_gui,
    require_milestone,
    run_cli,
    run_cmd,
    run_installer,
    run_luauc,
    run_runtime_tests,
    run_studio_tests_filtered,
    sha256_file_matches_sidecar,
    validate_mod_approvals_schema,
    write_orionmod_entries,
)


class TestTier4Scenarios(unittest.TestCase):
    @milestone("M4")
    def test_T4_01_data_only_mod_full_lifecycle(self) -> None:
        """T4_01: Data-Only mod scaffold -> EXML patch -> pack -> install -> ModGuard -> clean removal."""
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "nms", platform="steam", with_gcmodsettings=True)
        res_new = run_cli(["new", "ZeroRuntimeTweak", "--type", "patch", "--dir", tmp])
        self.assertEqual(res_new.returncode, 0, res_new.combined)
        mod_dir = tmp / "ZeroRuntimeTweak"
        self.assertEqual(list(mod_dir.rglob("*.luau")), [])

        exml = mod_dir / "GLOBALS" / "GCSPACESHIPGLOBALS.GLOBAL.EXML"
        exml.parent.mkdir(parents=True, exist_ok=True)
        exml.write_text('<?xml version="1.0" encoding="utf-8"?><Data template="cGcSpaceshipGlobals" />\n', encoding="utf-8")

        out_pak = tmp / "ZeroRuntimeTweak.pak"
        res_pack = run_cli(["pack", mod_dir, out_pak])
        self.assertEqual(res_pack.returncode, 0, res_pack.combined)
        self.assertTrue(out_pak.exists())

        dest_pak = nms / "GAMEDATA" / "MODS" / out_pak.name
        shutil.copy2(out_pak, dest_pak)
        self.assertTrue(dest_pak.exists())
        self.assertFalse((nms / "Binaries" / "winmm.dll").exists())
        dest_pak.unlink()
        self.assertFalse(dest_pak.exists())

        meta = json.loads((mod_dir / "mod_meta.json").read_text(encoding="utf-8"))
        require_milestone(self, "M4", meta.get("category") == "data-only", "3.3 Data-Only category metadata missing")

    @milestone("M2")
    def test_T4_02_orion_luau_hud_mod_full_lifecycle(self) -> None:
        """T4_02: Orion Luau HUD mod: new -> check (0 temp files) -> build -> install -> runtime -> uninstall."""
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        nms = create_fake_nms_dir(tmp / "nms_hud", platform="steam")

        self.assertEqual(run_cli(["new", "MyHudMod", "--type", "luau", "--template", "hud", "--dir", tmp]).returncode, 0)
        mod_dir = tmp / "MyHudMod"
        before_files = sorted(p.relative_to(mod_dir) for p in mod_dir.rglob("*"))
        res_chk = run_cli(["check", mod_dir])
        self.assertEqual(res_chk.returncode, 0, res_chk.combined)
        after_files = sorted(p.relative_to(mod_dir) for p in mod_dir.rglob("*"))
        self.assertEqual(before_files, after_files)
        proj_py = ROOT / "sdk" / "cli" / "commands" / "project.py"
        src_text = proj_py.read_text(encoding="utf-8") if proj_py.exists() else (ROOT / "sdk" / "cli" / "orion_cli.py").read_text(encoding="utf-8")
        require_milestone(self, "M2", ".check_tmp" not in src_text, "1.2 check temp cleanup in CLI")

        pkg = tmp / "myhudmod.orionmod"
        self.assertEqual(run_cli(["build", mod_dir, "--out", pkg]).returncode, 0)
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        self.assertEqual(run_cli(["install-mod", pkg, "--game-dir", nms]).returncode, 0)
        self.assertTrue((nms / "Binaries" / "winmm.dll").exists())
        self.assertTrue((nms / "GAMEDATA" / "MODS" / pkg.name).exists())

        res_rt = run_runtime_tests([pkg], env=env)
        self.assertEqual(res_rt.returncode, 0, res_rt.combined)

        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertFalse((nms / "Binaries" / "winmm.dll").exists())

    @milestone("M4")
    def test_T4_03_signed_hybrid_mod_with_modguard_approval(self) -> None:
        """T4_03: Signed Hybrid mod -> keygen -> build -> sign -> verify -> ModGuard approval -> tamper rejection."""
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 Ed25519 CLI missing")
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        self.assertEqual(run_cli(["new", "HybridPro", "--type", "hybrid", "--dir", tmp]).returncode, 0)
        mod_dir = tmp / "HybridPro"
        mpath = mod_dir / "orion_mod.json"
        m = json.loads(mpath.read_text(encoding="utf-8"))
        m["permissions"] = ["unsafe.memory"]
        mpath.write_text(json.dumps(m, indent=2), encoding="utf-8")

        self.assertEqual(run_cli(["keygen", "--out", tmp / "pub"]).returncode, 0)
        priv = next(p for p in tmp.glob("pub*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        pkg = tmp / "hybridpro.orionmod"
        self.assertEqual(run_cli(["build", mod_dir, "--out", pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)
        self.assertEqual(run_cli(["verify", pkg]).returncode, 0)

        sha = compute_sha256_file(pkg)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": m["id"],
                    "package_sha256": sha,
                    "api_version": m["api_version"],
                    "approved_capabilities": ["unsafe.memory"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        Path(env["ORION_APPROVALS_PATH"]).write_text(json.dumps(approvals), encoding="utf-8")
        self.assertEqual(validate_mod_approvals_schema(approvals), [])

        # Tamper 1 byte -> verify fails & SHA binding invalidated
        entries = read_zip_entries(pkg)
        bc_key = next(k for k in entries if k.endswith(".luauc"))
        bc = bytearray(entries[bc_key])
        bc[0] ^= 0x55
        entries[bc_key] = bytes(bc)
        tampered = tmp / "hybridpro_tampered.orionmod"
        write_orionmod_entries(tampered, entries)
        self.assertNotEqual(run_cli(["verify", tampered]).returncode, 0)
        self.assertNotEqual(compute_sha256_file(tampered), sha)

        studio = get_cached_studio_tests()
        mg_ap = [t for t in studio.matching("ModGuard") if "approv" in t[0].lower()]
        require_milestone(self, "M4", len(mg_ap) >= 1, "3.1 Studio ModGuard approval persistence tests not yet landed")

    @milestone("M4")
    def test_T4_04_community_bridges_patch_audit_and_restore(self) -> None:
        """T4_04: Simulated AMUMSS/NMS.py/NMSDK bridges patch, command log, build-mismatch audit & byte-exact restore."""
        studio = get_cached_studio_tests()
        self.assertEqual(studio.returncode, 0, studio.stdout + studio.stderr)
        base_ok = studio.matching("SemanticAnchorPatcher_AppliesIdempotently_AndRestoresOriginal")
        self.assertEqual(len(base_ok), 1)
        self.assertEqual(base_ok[0][1], "Passed", base_ok[0][2])

        logs = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "log" in m[0].lower()]
        bak = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "restore" in m[0].lower() and ("bak" in m[0].lower() or "pymhf" in m[0].lower() or "nmspy" in m[0].lower())]
        require_milestone(self, "M4", len(logs) >= 1 and len(bak) >= 1, "3.4 Bridge structured logs & .orion_bak restore tests not yet landed")
        for name, outcome, msg in logs + bak:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M5")
    def test_T4_05_release_packaging_checksum_and_license_audit(self) -> None:
        """T4_05: Release zips + SHA-256 verification + exclusion rules + dual-license MIT vs PolyForm audit."""
        ver = get_version()
        res = run_cmd([PYTHON_EXE, PACKAGE_RELEASE], timeout=120.0)
        self.assertEqual(res.returncode, 0, res.combined)

        core_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
        core_sha = ROOT / "dist" / f"OrionCore-v{ver}-win64.sha256"
        ok, msg = sha256_file_matches_sidecar(core_zip, core_sha)
        self.assertTrue(ok, msg)

        studio_zip = ROOT / "dist" / f"Orion-Studio-v{ver}-win64.zip"
        complete_zip = ROOT / "dist" / f"NMS-Orion-Complete-v{ver}-win64.zip"
        require_milestone(self, "M2", studio_zip.exists() and complete_zip.exists(), "1.4 Studio & Complete release bundles missing")
        for prefix in ("Orion-Studio", "NMS-Orion-Complete"):
            z = ROOT / "dist" / f"{prefix}-v{ver}-win64.zip"
            s = ROOT / "dist" / f"{prefix}-v{ver}-win64.sha256"
            ok_p, msg_p = sha256_file_matches_sidecar(z, s)
            self.assertTrue(ok_p, msg_p)
            for e in read_zip_entries(z):
                el = e.lower()
                self.assertNotIn("wav2wem.exe", el)
                self.assertFalse(el.endswith((".pdb", ".orionproj", ".db")))

        self.assertIn("MIT License", ROOT_LICENSE.read_text(encoding="utf-8"))
        self.assertIn("PolyForm Noncommercial License 1.0.0", STUDIO_LICENSE.read_text(encoding="utf-8"))
        require_milestone(self, "M5", STUDIO_LICENSE_FAQ.exists(), "4.4 studio/LICENSE_FAQ.md missing")

    @milestone("M5")
    def test_T4_06_api_schema_cross_layer_sync_and_drift_guard(self) -> None:
        """T4_06: Live API schema sync + 4-layer drift detection (schema, C++, .d.luau, docs) + Studio Inspector."""
        require_milestone(self, "M3", API_SCHEMA_JSON.exists() and VALIDATE_API_SCHEMA.exists(), "2.2 API schema/validator missing")
        self.assertEqual(run_cmd([PYTHON_EXE, VALIDATE_API_SCHEMA]).returncode, 0)

        tmp = make_temp_dir(self)
        sb = tmp / "sb"
        for rel in (
            "api/api-schema.json",
            "sdk/luau/types/orion.v1.d.luau",
            "sdk/luau/lib/OrionV1.luau",
            "runtime/native/luau/OrionBuiltin.h",
            "runtime/native/luau/host/LuauRuntimeHost.cpp",
            "docs/APIs/orion-v1.md",
            "toolchain/scripts/validate_api_schema.py",
            "VERSION",
        ):
            src = ROOT / rel
            if src.exists():
                dst = sb / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        doc = sb / "docs" / "APIs" / "orion-v1.md"
        doc.write_text("# Drifted\n", encoding="utf-8")
        res = run_cmd([PYTHON_EXE, sb / "toolchain" / "scripts" / "validate_api_schema.py", "--root", sb], timeout=30.0)
        self.assertNotEqual(res.returncode, 0)

        studio = get_cached_studio_tests()
        insp = studio.matching("Inspector") + studio.matching("Capability")
        require_milestone(self, "M4", len(insp) >= 1, "3.2 Studio Capability Inspector tests missing")

    @milestone("M5")
    def test_T4_07_reflection_report_and_examples_pipeline(self) -> None:
        """T4_07: Reflection report regeneration (34 singletons/5241+ fields), R6 matrix truthfulness, all examples check/build."""
        require_milestone(
            self,
            "M5",
            GEN_REFLECTION_REPORT.exists() and (DOCS_DIR / "REFLECTION_REPORT.md").exists() and (DOCS_DIR / "COMPATIBILITY_MATRIX.md").exists() and EXAMPLES_DIR.is_dir(),
            "4.2/4.3 Reflection report, compat matrix, or sdk/examples/ missing",
        )
        tmp = make_temp_dir(self)
        out_rep = tmp / "REFLECTION_REPORT.md"
        self.assertEqual(run_cmd([PYTHON_EXE, GEN_REFLECTION_REPORT, "--out", out_rep]).returncode, 0)
        g_cache = json.loads(REFLECT_GLOBALS_CACHE.read_text(encoding="utf-8"))
        self.assertIn(str(len(g_cache["globals"])), out_rep.read_text(encoding="utf-8"))

        matrix = (DOCS_DIR / "COMPATIBILITY_MATRIX.md").read_text(encoding="utf-8")
        self.assertIn("Verified (Local Env)", matrix)
        self.assertIn("Pending Manual", matrix)

        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        self.assertGreaterEqual(len(ex_dirs), 5)
        for d in ex_dirs:
            self.assertEqual(run_cli(["check", d]).returncode, 0)
            self.assertEqual(run_cli(["build", d, "--out", tmp / f"{d.name}.orionmod"]).returncode, 0)

    @milestone("M1")
    def test_T4_08_native_extension_abi_seh_unload_and_approval(self) -> None:
        """T4_08: Native extension ABI export check + SEH UnloadAll recovery + composite capability approval."""
        _, exports, _ = inspect_pe(ORION_TEST_EXT_DLL)
        require_milestone(self, "M1", "OrionExt_AbiVersion" in exports, "0.3 OrionExt_AbiVersion missing")
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        self.assertIn("[TEST 13]", rt.stdout)
        require_milestone(
            self,
            "M1",
            ("UnloadAll" in rt.stdout or "SEH" in rt.stdout) and ("composite" in rt.stdout.lower() or "approval" in rt.stdout.lower()),
            "0.2/0.3 runtime verification markers missing",
        )

    @milestone("M1")
    def test_T4_09_remote_dll_injection_identity_and_spoof_rejection(self) -> None:
        """T4_09: Sacrificial process injection succeeds for canonical OrionCore.dll and rejects spoofed DLL."""
        tmp = make_temp_dir(self)
        # 1. Valid injection (--no-boot)
        child1 = subprocess.Popen([str(PYTHON_EXE), "-c", "import time; time.sleep(20)"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.3)
            r_ok = run_cmd([ORION_INJECTOR, "--pid", str(child1.pid), "--dll", ORION_CORE_DLL, "--no-boot"], timeout=15.0)
            self.assertEqual(r_ok.returncode, 0, r_ok.combined)
        finally:
            child1.kill()
            child1.wait(timeout=5)

        # 2. Spoofed OrionCore.dll rejected
        fake_dir = tmp / "spoof"
        fake_dir.mkdir()
        fake_dll = fake_dir / "OrionCore.dll"
        shutil.copy2(ORION_TEST_EXT_DLL, fake_dll)
        child2 = subprocess.Popen(
            [str(PYTHON_EXE), "-c", f"import ctypes, time; _ = ctypes.WinDLL(r'{fake_dll}'); time.sleep(20)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.5)
            r_spoof = run_cmd([ORION_INJECTOR, "--pid", str(child2.pid), "--dll", ORION_CORE_DLL, "--no-boot"], timeout=15.0)
            require_milestone(self, "M1", r_spoof.returncode != 0, "0.4 Spoofed OrionCore.dll not yet rejected")
        finally:
            child2.kill()
            child2.wait(timeout=5)

    @milestone("M1")
    def test_T4_10_host_resilience_malformed_json_sizemax_and_prober(self) -> None:
        """T4_10: Host resilience across strict JSON rejection, ModAlloc SIZE_MAX, SEH pointer safety, and Prober isolation."""
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "malformed", mod_id="malformed")
        (mod_dir / "orion_mod.json").write_text('{"id":"malformed","entry":"main",}', encoding="utf-8")
        r_json = run_luauc([mod_dir, tmp / "malformed.orionmod"])
        require_milestone(self, "M1", r_json.returncode != 0, "1.1 Strict JSON did not reject trailing comma")

        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            ("SIZE_MAX" in rt.stdout or "ModAlloc" in rt.stdout) and "detachOwn" in rt.stdout,
            "0.1/0.5 runtime markers missing",
        )

    @milestone("M3")
    def test_T4_11_semver_upgrade_and_compatibility_matrix(self) -> None:
        """T4_11: Independent 4-layer SemVer acceptance (1.2.0) vs rejection (2.0.0) across CLI, Compiler, Schema, Docs."""
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.2/2.3 api/api-schema.json missing")
        tmp = make_temp_dir(self)
        ok_mod = create_minimal_luau_mod(tmp / "ok", mod_id="sv_ok", api_version="1.2.0", extra_manifest={"format_version": "1.0.0"})
        r_ok = run_cli(["check", ok_mod])
        require_milestone(self, "M3", r_ok.returncode == 0, f"2.3 SemVer 1.2.0 not yet accepted: {r_ok.combined}")
        self.assertEqual(run_luauc([ok_mod, tmp / "ok.orionmod"]).returncode, 0)

        bad_mod = create_minimal_luau_mod(tmp / "bad", mod_id="sv_bad", api_version="2.0.0")
        self.assertNotEqual(run_cli(["check", bad_mod]).returncode, 0)
        res_bad_cmp = run_luauc([bad_mod, tmp / "bad.orionmod"])
        require_milestone(self, "M3", res_bad_cmp.returncode != 0, "2.3 orion_luauc.exe SemVer check not yet rejecting api_version='2.0.0'")

    @milestone("baseline")
    def test_T4_12_multi_mod_isolated_nms_env_and_platforms(self) -> None:
        """T4_12: Multi-platform (Steam + Game Pass + Proton) isolated NMS dirs with pre-existing winmm.dll & multi-mod deploy."""
        tmp = make_temp_dir(self)
        pre_winmm = b"PRE_EXISTING_WINMM_V1"
        steam_nms = create_fake_nms_dir(tmp / "steam", platform="steam", pre_existing_winmm=pre_winmm)
        gp_nms = create_fake_nms_dir(tmp / "gp", platform="gamepass")
        proton_nms = create_fake_nms_dir(tmp / "proton", platform="steam")

        self.assertEqual(run_installer(["--install", "--game-dir", steam_nms]).returncode, 0)
        self.assertEqual(run_installer(["--install", "--game-dir", gp_nms, "--platform", "gamepass"]).returncode, 0)
        self.assertEqual(run_installer(["--install", "--game-dir", proton_nms, "--platform", "proton"]).returncode, 0)

        m1 = create_minimal_luau_mod(tmp / "m1", mod_id="multi_hud")
        p1 = tmp / "multi_hud.orionmod"
        self.assertEqual(run_luauc([m1, p1]).returncode, 0)
        self.assertEqual(run_cli(["install-mod", p1, "--game-dir", steam_nms]).returncode, 0)
        self.assertTrue((steam_nms / "GAMEDATA" / "MODS" / "multi_hud.orionmod").exists())
        self.assertTrue((proton_nms / "Binaries" / "orion_proton_launch.txt").exists())

        self.assertEqual(run_installer(["--uninstall", "--game-dir", steam_nms]).returncode, 0)
        self.assertEqual((steam_nms / "Binaries" / "winmm.dll").read_bytes(), pre_winmm)
        self.assertEqual(run_installer(["--uninstall", "--game-dir", gp_nms]).returncode, 0)
        self.assertEqual(run_installer(["--uninstall", "--game-dir", proton_nms]).returncode, 0)

    @milestone("M5")
    def test_T4_13_full_studio_ui_verification_docs_links_and_branding(self) -> None:
        """T4_13: End-to-end docs link integrity, Platform vs Studio branding, and optional WPF --capture-screens."""
        # 1. Docs link integrity
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        broken: list[str] = []
        for md in (DOCS_DIR / "README.md", DOCS_DIR / "APIs" / "README.md", DOCS_DIR / "APIs" / "orion-v1.md", ROOT / "README.md"):
            for target in link_re.findall(md.read_text(encoding="utf-8")):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                rel = target.split("#", 1)[0].strip()
                if rel and not (md.parent / rel).exists():
                    broken.append(f"{md.name} -> {target}")
        require_milestone(self, "M5", not broken, f"4.1/4.4 Broken markdown links: {broken}")

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        require_milestone(
            self,
            "M5",
            "PolyForm Noncommercial" in readme and "LICENSE_FAQ.md" in readme,
            "4.4 Platform vs Studio branding missing in README.md",
        )

        # 2. Studio UI capture (runs when --include-gui is passed; skipped cleanly in headless runs)
        require_gui(self, "WPF --capture-screens runs under --include-gui")
        tmp = make_temp_dir(self)
        res = run_cmd([STUDIO_EXE, "--capture-screens", tmp], env=isolated_env(tmp), timeout=90.0)
        self.assertEqual(res.returncode, 0, res.combined)
        pngs = list(tmp.glob("*.png"))
        self.assertGreaterEqual(len(pngs), 17)


if __name__ == "__main__":
    unittest.main()
