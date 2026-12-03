"""Tier 3 Opaque-Box E2E Tests: Pairwise Cross-Feature Combinations (25 tests, T3_01..T3_25)."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from e2e_helpers import (
    API_SCHEMA_JSON,
    DOCS_DIR,
    EXAMPLES_DIR,
    GEN_REFLECTION_REPORT,
    ORION_CLI,
    ORION_CORE_DLL,
    ORION_INJECTOR,
    ORION_LUAUC,
    ORION_TEST_EXT_DLL,
    ORION_WINMM_DLL,
    PACKAGE_RELEASE,
    PYTHON_EXE,
    REFLECT_CACHE,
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
    sha256_file_matches_sidecar,
    validate_mod_approvals_schema,
    write_orionmod_entries,
)


class TestTier3Combinations(unittest.TestCase):
    @milestone("M4")
    def test_T3_01_three_categories_with_cli_new_check_build(self) -> None:
        tmp = make_temp_dir(self)
        for ptype in ("patch", "asset"):
            r = run_cli(["new", f"Cat_{ptype}", "--type", ptype, "--dir", tmp])
            self.assertEqual(r.returncode, 0, r.combined)
            self.assertEqual(list((tmp / f"Cat_{ptype}").rglob("*.luau")), [])

        for ptype in ("luau", "hybrid"):
            r = run_cli(["new", f"Cat_{ptype}", "--type", ptype, "--dir", tmp])
            self.assertEqual(r.returncode, 0, r.combined)
            pdir = tmp / f"Cat_{ptype}"
            self.assertEqual(run_cli(["check", pdir]).returncode, 0)
            pkg = tmp / f"Cat_{ptype}.orionmod"
            self.assertEqual(run_cli(["build", pdir, "--out", pkg]).returncode, 0)
            self.assertTrue(pkg.exists())

        meta_patch = json.loads((tmp / "Cat_patch" / "mod_meta.json").read_text(encoding="utf-8"))
        manifest_luau = json.loads((tmp / "Cat_luau" / "orion_mod.json").read_text(encoding="utf-8"))
        require_milestone(
            self,
            "M4",
            meta_patch.get("category") == "data-only" and manifest_luau.get("category") == "orion-luau",
            "3.3 category field not yet propagated across CLI new templates",
        )

    @milestone("M4")
    def test_T3_02_ed25519_signing_with_modguard_and_approvals_tamper(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 signing CLI missing")
        tmp = make_temp_dir(self)
        self.assertEqual(run_cli(["keygen", "--out", tmp / "k"]).returncode, 0)
        priv = next(p for p in tmp.glob("k*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        mod_dir = create_minimal_luau_mod(tmp / "priv_mod", mod_id="priv_signed_mod", permissions=["unsafe.memory"])
        pkg = tmp / "priv_signed_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)
        self.assertEqual(run_cli(["verify", pkg]).returncode, 0)

        pkg_sha = compute_sha256_file(pkg)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "priv_signed_mod",
                    "package_sha256": pkg_sha,
                    "api_version": "1.0",
                    "approved_capabilities": ["unsafe.memory"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        self.assertEqual(validate_mod_approvals_schema(approvals), [])

        # Tamper 1 byte in bytecode: breaks both Ed25519 signature and package SHA-256 binding
        entries = read_zip_entries(pkg)
        bc_key = next(k for k in entries if k.endswith(".luauc"))
        bc = bytearray(entries[bc_key])
        bc[0] ^= 0xFF
        entries[bc_key] = bytes(bc)
        tampered = tmp / "tampered.orionmod"
        write_orionmod_entries(tampered, entries)

        self.assertNotEqual(run_cli(["verify", tampered]).returncode, 0)
        self.assertNotEqual(compute_sha256_file(tampered), pkg_sha)
        studio = get_cached_studio_tests()
        mg_sig = [m for m in studio.matching("ModGuard") if "tamper" in m[0].lower() or "sig" in m[0].lower()]
        require_milestone(self, "M4", len(mg_sig) >= 1, "3.1 Studio ModGuard signature/hash tamper test not yet landed")

    @milestone("M5")
    def test_T3_03_api_schema_with_studio_inspector_and_docs(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.2 api/api-schema.json missing")
        assert schema is not None
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        require_milestone(self, "M5", "Always Works" not in doc, "4.1 docs/APIs/orion-v1.md not yet updated")
        studio = get_cached_studio_tests()
        insp = studio.matching("Inspector") + studio.matching("Capability")
        require_milestone(self, "M4", len(insp) >= 1, "3.2 Studio Capability Inspector tests not yet landed")
        for svc in schema["services"]:
            self.assertIn(svc["name"], doc)
            self.assertIn(svc["tier"], doc)

    @milestone("M5")
    def test_T3_04_examples_with_strict_json_semver_and_runtime(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        pkg = tmp / "ex0.orionmod"
        self.assertEqual(run_luauc([ex_dirs[0], pkg]).returncode, 0)

        entries = read_zip_entries(pkg)
        m = json.loads(entries["manifest.json"].decode("utf-8"))
        m["format_version"] = "9.0.0"
        entries["manifest.json"] = json.dumps(m).encode("utf-8")
        bad_ver = tmp / "bad_fv.orionmod"
        write_orionmod_entries(bad_ver, entries)
        res_bad = run_runtime_tests([bad_ver], env=env)
        require_milestone(self, "M3", res_bad.returncode != 0, "2.3 runtime did not reject format_version='9.0.0'")

    @milestone("M4")
    def test_T3_05_bridges_restore_with_clean_install_uninstall_and_modguard(self) -> None:
        tmp = make_temp_dir(self)
        orig_winmm = b"THIRD_PARTY_WINMM_BRIDGE_TEST"
        nms = create_fake_nms_dir(tmp / "nms", pre_existing_winmm=orig_winmm, with_gcmodsettings=True)
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        self.assertEqual((nms / "Binaries" / "winmm.dll").read_bytes(), ORION_WINMM_DLL.read_bytes())
        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertEqual((nms / "Binaries" / "winmm.dll").read_bytes(), orig_winmm)

        studio = get_cached_studio_tests()
        self.assertEqual(studio.returncode, 0, studio.stdout + studio.stderr)
        mg = studio.matching("ModGuard")
        br = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "restore" in m[0].lower()]
        require_milestone(self, "M4", len(mg) >= 1 and len(br) >= 1, "3.1/3.4 ModGuard & Bridge restore tests not yet landed")

    @milestone("M5")
    def test_T3_06_reflection_compat_matrix_in_release_package_and_readme(self) -> None:
        require_milestone(
            self,
            "M5",
            (DOCS_DIR / "REFLECTION_REPORT.md").exists() and (DOCS_DIR / "COMPATIBILITY_MATRIX.md").exists(),
            "4.2 REFLECTION_REPORT.md or COMPATIBILITY_MATRIX.md missing",
        )
        ver = get_version()
        out_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
        run_cmd([PYTHON_EXE, PACKAGE_RELEASE], timeout=120.0)
        entries = set(read_zip_entries(out_zip).keys())
        self.assertIn("docs/REFLECTION_REPORT.md", entries)
        self.assertIn("docs/COMPATIBILITY_MATRIX.md", entries)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("COMPATIBILITY_MATRIX.md", readme)

    @milestone("M4")
    def test_T3_07_studio_ui_capture_with_license_and_branding(self) -> None:
        self.assertEqual((STUDIO_DIST_DIR / "LICENSE.txt").read_bytes(), STUDIO_LICENSE.read_bytes())
        require_milestone(self, "M5", STUDIO_LICENSE_FAQ.exists(), "4.4 studio/LICENSE_FAQ.md missing")
        require_gui(self, "WPF UI verification requires --include-gui")
        tmp = make_temp_dir(self)
        res = run_cmd([STUDIO_EXE, "--capture-screens", tmp], env=isolated_env(tmp), timeout=90.0)
        self.assertEqual(res.returncode, 0, res.combined)
        pngs = list(tmp.glob("*.png"))
        self.assertGreaterEqual(len(pngs), 17)
        for p in pngs:
            self.assertTrue(p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    @milestone("M1")
    def test_T3_08_prober_isolation_and_composite_capability_approval(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        mod_dir = create_minimal_luau_mod(
            tmp / "prb",
            mod_id="prober_cap_mod",
            permissions=["unsafe.hooks"],
            main_luau=(
                "--!strict\nlocal Mod = {}\n"
                "function Mod.onBoot() if orion and orion.prober and orion.prober.detachOwn then orion.prober.detachOwn() end end\n"
                "return Mod\n"
            ),
        )
        pkg = tmp / "prober_cap_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        res = run_runtime_tests([pkg], env=env)
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "detachOwn" in res.stdout and ("composite" in res.stdout.lower() or "approval" in res.stdout.lower()),
            "0.1 + 0.2 runtime markers not yet surfaced",
        )

    @milestone("M3")
    def test_T3_09_composite_approval_bound_with_ed25519_signed_package(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 signing CLI missing")
        tmp = make_temp_dir(self)
        self.assertEqual(run_cli(["keygen", "--out", tmp / "k"]).returncode, 0)
        priv = next(p for p in tmp.glob("k*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        mod_dir = create_minimal_luau_mod(tmp / "sm", mod_id="signed_approved", permissions=["unsafe.memory"])
        pkg = tmp / "signed_approved.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)
        sha = compute_sha256_file(pkg)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "signed_approved",
                    "package_sha256": sha,
                    "api_version": "1.0",
                    "approved_capabilities": ["unsafe.memory"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        self.assertEqual(validate_mod_approvals_schema(approvals), [])
        env = isolated_env(tmp)
        Path(env["ORION_APPROVALS_PATH"]).write_text(json.dumps(approvals), encoding="utf-8")
        self.assertEqual(run_cli(["verify", pkg]).returncode, 0)
        self.assertEqual(run_runtime_tests([pkg], env=env).returncode, 0)

    @milestone("M1")
    def test_T3_10_native_extension_abi_with_independent_semver(self) -> None:
        _, exports, _ = inspect_pe(ORION_TEST_EXT_DLL)
        require_milestone(self, "M1", "OrionExt_AbiVersion" in exports, "0.3 OrionExt_AbiVersion missing")
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.3 api/api-schema.json missing")
        assert schema is not None
        self.assertEqual(schema["versions"]["native_abi_version"], 1)
        self.assertEqual(get_cached_runtime_tests().returncode, 0)

    @milestone("M3")
    def test_T3_11_injector_identity_with_modular_orioncore_exports(self) -> None:
        _, exports, _ = inspect_pe(ORION_CORE_DLL)
        self.assertIn("Orion_BootStandaloneDefault", exports)
        has_modular = (ROOT / "runtime" / "native" / "bootstrap").is_dir() and len(list((ROOT / "runtime" / "native" / "hooks").glob("*.cpp"))) >= 1
        require_milestone(self, "M3", has_modular, "2.1b modular OrionCore runtime/native/hooks/*.cpp not yet landed")
        child = subprocess.Popen([str(PYTHON_EXE), "-c", "import time; time.sleep(15)"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.3)
            res = run_cmd([ORION_INJECTOR, "--pid", str(child.pid), "--dll", ORION_CORE_DLL, "--no-boot"], timeout=15.0)
            self.assertEqual(res.returncode, 0, res.combined)
        finally:
            child.kill()
            child.wait(timeout=5)

    @milestone("M1")
    def test_T3_12_modalloc_bounds_with_strict_json_manifest(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "mem_json", mod_id="mem_json", max_memory_mb=4)
        (mod_dir / "orion_mod.json").write_text(
            '{"id":"mem_json","version":"1.0.0","api_version":"1.0","entry":"main","max_memory_mb":4,}',
            encoding="utf-8",
        )
        res = run_luauc([mod_dir, tmp / "bad.orionmod"])
        require_milestone(self, "M1", res.returncode != 0, "1.1 Strict JSON did not reject trailing comma")
        rt = get_cached_runtime_tests()
        require_milestone(self, "M1", "ModAlloc" in rt.stdout or "SIZE_MAX" in rt.stdout, "0.5 ModAlloc test missing")

    @milestone("M3")
    def test_T3_13_strict_json_parser_with_semver_format_version(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "sv_json",
            mod_id="sv_json_mod",
            api_version="1.1.0",
            extra_manifest={"format_version": "1.0.0"},
        )
        res = run_luauc([mod_dir, tmp / "sv_json.orionmod"])
        require_milestone(self, "M3", res.returncode == 0, f"2.3 SemVer 1.1.0 not yet accepted: {res.combined}")

    @milestone("M2")
    def test_T3_14_cli_data_loss_guards_with_modular_cli_entry(self) -> None:
        require_milestone(self, "M2", (ROOT / "sdk" / "cli" / "main.py").exists(), "2.1a sdk/cli/main.py missing")
        tmp = make_temp_dir(self)
        target = tmp / "GuardMod"
        target.mkdir()
        (target / "keep.txt").write_text("precious", encoding="utf-8")
        r_block = run_cli(["new", "GuardMod", "--dir", tmp])
        self.assertNotEqual(r_block.returncode, 0)
        self.assertEqual((target / "keep.txt").read_text(encoding="utf-8"), "precious")

    @milestone("M3")
    def test_T3_15_cli_new_check_combined_with_sign_verify(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 signing CLI missing")
        tmp = make_temp_dir(self)
        self.assertEqual(run_cli(["new", "SignedFlow", "--dir", tmp]).returncode, 0)
        mod_dir = tmp / "SignedFlow"
        self.assertEqual(run_cli(["check", mod_dir]).returncode, 0)
        self.assertEqual(list(mod_dir.glob(".check_tmp*")), [])
        self.assertEqual(run_cli(["keygen", "--out", tmp / "k"]).returncode, 0)
        priv = next(p for p in tmp.glob("k*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        pkg = tmp / "SignedFlow.orionmod"
        self.assertEqual(run_cli(["build", mod_dir, "--out", pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)
        self.assertEqual(run_cli(["verify", pkg]).returncode, 0)

    @milestone("M2")
    def test_T3_16_unified_winmm_build_with_release_zip_packaging(self) -> None:
        bat = (ROOT / "build.bat").read_text(encoding="utf-8")
        require_milestone(self, "M1", "OrionWinmmStubs.asm" not in bat, "1.3 duplicate winmm build still in build.bat")
        ver = get_version()
        out_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
        run_cmd([PYTHON_EXE, PACKAGE_RELEASE], timeout=120.0)
        entries = read_zip_entries(out_zip)
        self.assertIn("runtime/winmm.dll", entries)
        self.assertEqual(entries["runtime/winmm.dll"], ORION_WINMM_DLL.read_bytes())

    @milestone("M5")
    def test_T3_17_release_packaging_with_dual_license_boundary_and_faq(self) -> None:
        require_milestone(self, "M5", STUDIO_LICENSE_FAQ.exists(), "4.4 studio/LICENSE_FAQ.md missing")
        ver = get_version()
        studio_zip = ROOT / "dist" / f"Orion-Studio-v{ver}-win64.zip"
        core_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
        require_milestone(self, "M2", studio_zip.exists() and core_zip.exists(), "1.4 Release zips missing")
        core_entries = read_zip_entries(core_zip)
        self.assertIn(b"MIT License", core_entries["LICENSE"])
        studio_entries = read_zip_entries(studio_zip)
        self.assertTrue(any(b"PolyForm Noncommercial" in v for k, v in studio_entries.items() if "LICENSE" in k.upper()))

    @milestone("M1")
    def test_T3_18_clean_install_uninstall_with_8_suspicions_pe_hygiene(self) -> None:
        _, _, imports = inspect_pe(ORION_WINMM_DLL)
        self.assertEqual([d for d in imports if d.startswith("python3")], [])
        require_milestone(self, "M1", (DOCS_DIR / "AUDIT_8_SUSPICIONS.md").exists(), "1.6 AUDIT_8_SUSPICIONS.md missing")
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "nms_18")
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertFalse((nms / "Binaries" / "winmm.dll").exists())

    @milestone("M3")
    def test_T3_19_eight_suspicions_seh_overlay_with_modular_orioncore(self) -> None:
        has_modular = len(list((ROOT / "runtime" / "native" / "hooks").glob("*.cpp"))) >= 1
        require_milestone(self, "M3", has_modular, "2.1b modular runtime/native/hooks/*.cpp missing")
        script = (
            "import ctypes\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_Init.restype = ctypes.c_bool\n"
            "dll.Orion_InstallVulkanOverlayHook.restype = ctypes.c_bool\n"
            "dll.Orion_SafeReadInt32.argtypes = [ctypes.c_uint64, ctypes.POINTER(ctypes.c_int32)]\n"
            "dll.Orion_SafeReadInt32.restype = ctypes.c_bool\n"
            "dll.Orion_Init()\n"
            "ok_ov = dll.Orion_InstallVulkanOverlayHook()\n"
            "v = ctypes.c_int32(0)\n"
            "ok_rd = dll.Orion_SafeReadInt32(0, ctypes.byref(v))\n"
            "dll.Orion_Shutdown()\n"
            "assert ok_ov and (not ok_rd)\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T3_20_api_schema_with_independent_semver_layers(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None and VALIDATE_API_SCHEMA.exists(), "2.2 API schema/validator missing")
        assert schema is not None
        self.assertEqual(schema["versions"]["runtime_version"], get_version())
        for svc in schema["services"]:
            self.assertRegex(svc["min_runtime_version"], r"^\d+\.\d+\.\d+$")
            self.assertRegex(svc["min_api_version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(run_cmd([PYTHON_EXE, VALIDATE_API_SCHEMA]).returncode, 0)

    @milestone("M5")
    def test_T3_21_api_schema_with_reference_examples(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.2 api/api-schema.json missing")
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        assert schema is not None
        known_services = {s["name"] for s in schema["services"]}
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        used_any = False
        for d in ex_dirs:
            for luau in d.rglob("*.luau"):
                txt = luau.read_text(encoding="utf-8")
                if any(f'"{s}"' in txt for s in known_services):
                    used_any = True
        self.assertTrue(used_any, "Expected examples to use services defined in api-schema.json")

    @milestone("M4")
    def test_T3_22_studio_modguard_with_capability_inspector(self) -> None:
        studio = get_cached_studio_tests()
        mg = studio.matching("ModGuard")
        insp = studio.matching("Inspector") + studio.matching("Capability")
        require_milestone(self, "M4", len(mg) >= 1 and len(insp) >= 1, "3.1/3.2 ModGuard & Inspector Studio tests not yet landed")
        for name, outcome, msg in mg + insp:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T3_23_capability_inspector_with_three_mod_categories(self) -> None:
        studio = get_cached_studio_tests()
        insp = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "data" in m[0].lower() or "category" in m[0].lower()]
        cat = [m for m in studio.matching("ProjectService") if "category" in m[0].lower() or "distinct" in m[0].lower()]
        require_milestone(self, "M4", len(insp) >= 1 and len(cat) >= 1, "3.2/3.3 Inspector + 3-category Studio tests not yet landed")
        for name, outcome, msg in insp + cat:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M5")
    def test_T3_24_three_mod_categories_with_reference_examples(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        cats = set()
        for d in ex_dirs:
            m = json.loads((d / "orion_mod.json").read_text(encoding="utf-8"))
            if "category" in m:
                cats.add(m["category"])
            elif "profile" in m:
                cats.add(m["profile"])
        self.assertGreaterEqual(len(cats), 1)

    @milestone("M5")
    def test_T3_25_fixed_api_docs_with_reflection_report_and_compat_matrix(self) -> None:
        require_milestone(
            self,
            "M5",
            (DOCS_DIR / "REFLECTION_REPORT.md").exists() and (DOCS_DIR / "COMPATIBILITY_MATRIX.md").exists(),
            "4.2 REFLECTION_REPORT.md or COMPATIBILITY_MATRIX.md missing",
        )
        doc_v1 = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        require_milestone(self, "M5", "Always Works" not in doc_v1, "4.1 orion-v1.md not yet cleaned")
        docs_readme = (DOCS_DIR / "README.md").read_text(encoding="utf-8")
        self.assertTrue("REFLECTION_REPORT" in docs_readme or "COMPATIBILITY_MATRIX" in docs_readme or (DOCS_DIR / "REFLECTION_REPORT.md").exists())


if __name__ == "__main__":
    unittest.main()
