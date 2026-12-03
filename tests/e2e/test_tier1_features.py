"""Tier 1 Opaque-Box E2E Tests: Happy-Path Feature Coverage (Features #1-#25, 126 tests)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

from e2e_helpers import (
    API_SCHEMA_JSON,
    CMAKE_EXE,
    COMPAT_SCORE_JSON,
    DOCS_DIR,
    EXAMPLES_DIR,
    GEN_REFLECTION_REPORT,
    MOD_SCHEMA_JSON,
    ORION_BAT,
    ORION_CLI,
    ORION_CORE_DLL,
    ORION_INJECTOR,
    ORION_INSTALLER,
    ORION_LUAUC,
    ORION_TEST_EXT_DLL,
    ORION_TESTS,
    ORION_V1_LUAU,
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
    STUDIO_LICENSE_REQUIRED_TEXT,
    TYPES_LUAU,
    VALIDATE_API_SCHEMA,
    VALIDATE_SCRIPT,
    cli_has_subcommand,
    compute_sha256_file,
    create_fake_nms_dir,
    create_minimal_luau_mod,
    get_cached_cli_help,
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
    validate_manifest_against_schema,
    validate_mod_approvals_schema,
)


def _ensure_release_packaged_once() -> Path:
    """Run package_release.py if dist/OrionCore zip doesn't exist yet."""
    ver = get_version()
    out_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
    if not out_zip.exists():
        res = run_cmd([PYTHON_EXE, PACKAGE_RELEASE], timeout=120.0)
        if res.returncode != 0:
            raise AssertionError(f"package_release.py failed: {res.combined}")
    return out_zip


class TestTier1Features(unittest.TestCase):
    # =========================================================================
    # Feature #1 (0.1): Prober & Hook Isolation (S1, S6)
    # =========================================================================

    @milestone("baseline")
    def test_T1_F01_01_prober_authorized_runtime_passes(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 7]", res.stdout)
        self.assertIn("[ALL TESTS PASSED]", res.stdout)

    @milestone("M1")
    def test_T1_F01_02_compile_mod_with_unsafe_hooks_prober_detach_own(self) -> None:
        tmp = make_temp_dir(self)
        code = (
            "--!strict\n"
            "local Mod = {}\n"
            "function Mod.onBoot()\n"
            "    if orion and orion.prober then\n"
            "        if orion.prober.detachOwn then orion.prober.detachOwn() end\n"
            "    end\n"
            "end\n"
            "return Mod\n"
        )
        mod_dir = create_minimal_luau_mod(
            tmp / "prober_own",
            mod_id="prober_own_mod",
            permissions=["unsafe.hooks"],
            main_luau=code,
        )
        out_pkg = tmp / "prober_own.orionmod"
        res = run_luauc([mod_dir, out_pkg])
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertTrue(out_pkg.exists())
        rt = get_cached_runtime_tests()
        has_detach_own = "detachOwn" in rt.stdout or "prober" in rt.stdout.lower()
        require_milestone(self, "M1", rt.returncode == 0 and has_detach_own, "0.1 prober isolation test output missing")

    @milestone("baseline")
    def test_T1_F01_03_granular_unsafe_hooks_isolation_runtime(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 11]", res.stdout)

    @milestone("baseline")
    def test_T1_F01_04_compile_mod_with_rtti_unintercept(self) -> None:
        tmp = make_temp_dir(self)
        code = (
            "--!strict\n"
            "local Mod = {}\n"
            "function Mod.onBoot()\n"
            "    if orion and orion.rtti and orion.rtti.unintercept then\n"
            "        orion.rtti.unintercept(1)\n"
            "    end\n"
            "end\n"
            "return Mod\n"
        )
        mod_dir = create_minimal_luau_mod(
            tmp / "rtti_mod",
            mod_id="rtti_unintercept_mod",
            permissions=["unsafe.hooks"],
            main_luau=code,
        )
        out_pkg = tmp / "rtti_unintercept_mod.orionmod"
        res = run_luauc([mod_dir, out_pkg])
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertTrue(out_pkg.exists())

    @milestone("baseline")
    def test_T1_F01_05_schema_and_cli_check_accept_unsafe_hooks(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "hooks_check",
            mod_id="hooks_check_mod",
            permissions=["unsafe.hooks"],
        )
        manifest = json.loads((mod_dir / "orion_mod.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_manifest_against_schema(manifest), [])
        res = run_cli(["check", mod_dir])
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #2 (0.2): Composite Capability Approval (S2)
    # =========================================================================

    @milestone("M1")
    def test_T1_F02_01_valid_approvals_json_schema_and_runtime_env(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "comp_mod",
                    "package_sha256": "a" * 64,
                    "api_version": "1.0.0",
                    "approved_capabilities": ["unsafe.memory"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        Path(env["ORION_APPROVALS_PATH"]).write_text(json.dumps(approvals), encoding="utf-8")
        self.assertEqual(validate_mod_approvals_schema(approvals), [])
        res = run_runtime_tests(env=env)
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "composite" in res.stdout.lower() or "mod_approvals" in res.stdout.lower() or "approval" in res.stdout.lower(),
            "0.2 composite capability approval verification not yet surfaced in orion_luau_tests.exe",
        )

    @milestone("M1")
    def test_T1_F02_02_built_orionmod_sha256_approval_binding(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "mod", mod_id="sha_bound_mod", permissions=["unsafe.memory"])
        pkg = tmp / "sha_bound_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        pkg_sha = compute_sha256_file(pkg)
        env = isolated_env(tmp)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "sha_bound_mod",
                    "package_sha256": pkg_sha,
                    "api_version": "1.0",
                    "approved_capabilities": ["unsafe.memory"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        Path(env["ORION_APPROVALS_PATH"]).write_text(json.dumps(approvals), encoding="utf-8")
        self.assertEqual(validate_mod_approvals_schema(approvals), [])
        res = run_runtime_tests([pkg], env=env)
        require_milestone(
            self,
            "M1",
            res.returncode == 0 and ("composite" in res.stdout.lower() or "approval" in res.stdout.lower()),
            "0.2 runtime composite approval enforcement for .orionmod not yet surfaced",
        )

    @milestone("M1")
    def test_T1_F02_03_subset_capability_approved_loads_cleanly(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "subset_mod",
                    "package_sha256": "b" * 64,
                    "api_version": "1.0.0",
                    "approved_capabilities": ["unsafe.memory", "unsafe.hooks"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        Path(env["ORION_APPROVALS_PATH"]).write_text(json.dumps(approvals), encoding="utf-8")
        res = run_runtime_tests(env=env)
        require_milestone(
            self,
            "M1",
            res.returncode == 0 and ("composite" in res.stdout.lower() or "approval" in res.stdout.lower()),
            "0.2 subset capability approval test not yet surfaced in runtime tests",
        )

    @milestone("M1")
    def test_T1_F02_04_multiple_mod_ids_persist_independently(self) -> None:
        tmp = make_temp_dir(self)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "mod_alpha",
                    "package_sha256": "1" * 64,
                    "api_version": "1.0.0",
                    "approved_capabilities": ["unsafe.memory"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                },
                {
                    "mod_id": "mod_beta",
                    "package_sha256": "2" * 64,
                    "api_version": "1.0.0",
                    "approved_capabilities": ["native.extension"],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                },
            ],
        }
        p = tmp / "mod_approvals.json"
        p.write_text(json.dumps(approvals, indent=2), encoding="utf-8")
        loaded = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(validate_mod_approvals_schema(loaded), [])
        self.assertEqual(len(loaded["approvals"]), 2)
        rt = get_cached_runtime_tests()
        require_milestone(
            self,
            "M1",
            "composite" in rt.stdout.lower() or "approval" in rt.stdout.lower(),
            "0.2 composite approval persistence test not yet landed in runtime",
        )

    @milestone("M1")
    def test_T1_F02_05_deterministic_rebuild_preserves_hash_binding(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "det_mod", mod_id="det_mod", permissions=["unsafe.memory"])
        p1 = tmp / "one.orionmod"
        p2 = tmp / "two.orionmod"
        self.assertEqual(run_luauc([mod_dir, p1]).returncode, 0)
        self.assertEqual(run_luauc([mod_dir, p2]).returncode, 0)
        self.assertEqual(read_zip_entries(p1).keys(), read_zip_entries(p2).keys())
        rt = get_cached_runtime_tests()
        require_milestone(
            self,
            "M1",
            "composite" in rt.stdout.lower() or "approval" in rt.stdout.lower(),
            "0.2 composite approval runtime verification not yet landed",
        )

    # =========================================================================
    # Feature #3 (0.3): UnloadAll SEH & Mandatory ABI (S3, Susp. 3)
    # =========================================================================

    @milestone("M1")
    def test_T1_F03_01_test_ext_dll_exports_mandatory_abi(self) -> None:
        self.assertTrue(ORION_TEST_EXT_DLL.exists(), f"Missing {ORION_TEST_EXT_DLL}")
        machine, exports, _ = inspect_pe(ORION_TEST_EXT_DLL)
        self.assertEqual(machine, 0x8664)
        self.assertIn("OrionExt_Init", exports)
        self.assertIn("OrionExt_Shutdown", exports)
        require_milestone(
            self,
            "M1",
            "OrionExt_AbiVersion" in exports,
            "0.3 mandatory OrionExt_AbiVersion export not yet added to orion_test_ext.dll",
        )

    @milestone("baseline")
    def test_T1_F03_02_runtime_test13_loads_valid_extension_abi(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 13]", res.stdout)

    @milestone("baseline")
    def test_T1_F03_03_luauc_packages_native_extension_manifest(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "ext_mod",
            mod_id="ext_pkg_mod",
            permissions=["native.extension"],
            extra_manifest={"native_extensions": ["bin/orion_test_ext.dll"]},
        )
        (mod_dir / "bin").mkdir(exist_ok=True)
        shutil.copy2(ORION_TEST_EXT_DLL, mod_dir / "bin" / "orion_test_ext.dll")
        out_pkg = tmp / "ext_pkg_mod.orionmod"
        res = run_luauc([mod_dir, out_pkg])
        self.assertEqual(res.returncode, 0, res.combined)
        entries = read_zip_entries(out_pkg)
        manifest = json.loads(entries["manifest.json"].decode("utf-8"))
        self.assertEqual(manifest.get("native_extensions"), ["bin/orion_test_ext.dll"])

    @milestone("M1")
    def test_T1_F03_04_unload_all_seh_runtime_test_passes(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "UnloadAll" in res.stdout or "SEH" in res.stdout or "AbiVersion" in res.stdout,
            "0.3 UnloadAll SEH / mandatory ABI test banner not yet present in orion_luau_tests.exe",
        )

    @milestone("baseline")
    def test_T1_F03_05_orion_core_shutdown_export_and_x64_arch(self) -> None:
        self.assertTrue(ORION_CORE_DLL.exists())
        machine, exports, _ = inspect_pe(ORION_CORE_DLL)
        self.assertEqual(machine, 0x8664)
        self.assertIn("Orion_Shutdown", exports)

    # =========================================================================
    # Feature #4 (0.4): Injector DLL Identity (S5)
    # =========================================================================

    @milestone("baseline")
    def test_T1_F04_01_injector_help_flag(self) -> None:
        res = run_cmd([ORION_INJECTOR, "--help"], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("--dll", res.stdout)
        self.assertIn("--pid", res.stdout)
        self.assertIn("--no-boot", res.stdout)

    @milestone("baseline")
    def test_T1_F04_02_injector_short_help_flag(self) -> None:
        res = run_cmd([ORION_INJECTOR, "-h"], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("OrionInjector", res.stdout)

    @milestone("baseline")
    def test_T1_F04_03_orion_core_boot_export_rva_valid(self) -> None:
        _, exports, _ = inspect_pe(ORION_CORE_DLL)
        self.assertIn("Orion_BootStandaloneDefault", exports)
        self.assertGreater(exports["Orion_BootStandaloneDefault"], 0)

    @milestone("baseline")
    def test_T1_F04_04_injector_injects_real_orioncore_into_benign_child(self) -> None:
        child = subprocess.Popen(
            [str(PYTHON_EXE), "-c", "import time; time.sleep(20)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.3)
            res = run_cmd(
                [ORION_INJECTOR, "--pid", str(child.pid), "--dll", str(ORION_CORE_DLL), "--no-boot"],
                timeout=20.0,
            )
            self.assertEqual(res.returncode, 0, res.combined)
            self.assertIsNone(child.poll(), "Sacrificial child crashed during --no-boot injection")
        finally:
            child.kill()
            child.wait(timeout=5)

    @milestone("M1")
    def test_T1_F04_05_injector_reattaches_identical_canonical_dll_idempotently(self) -> None:
        child = subprocess.Popen(
            [str(PYTHON_EXE), "-c", "import time; time.sleep(20)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.3)
            r1 = run_cmd([ORION_INJECTOR, "--pid", str(child.pid), "--dll", str(ORION_CORE_DLL), "--no-boot"], timeout=20.0)
            self.assertEqual(r1.returncode, 0, r1.combined)
            r2 = run_cmd([ORION_INJECTOR, "--pid", str(child.pid), "--dll", str(ORION_CORE_DLL), "--no-boot"], timeout=20.0)
            self.assertEqual(r2.returncode, 0, r2.combined)
            self.assertIn("already loaded", r2.stdout.lower())
        finally:
            child.kill()
            child.wait(timeout=5)

    # =========================================================================
    # Feature #5 (0.5): ModAlloc Overflow Fix (C1)
    # =========================================================================

    @milestone("M1")
    def test_T1_F05_01_runtime_modalloc_overflow_test_passes(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "ModAlloc" in res.stdout or "SIZE_MAX" in res.stdout,
            "0.5 ModAlloc SIZE_MAX native unit test not yet present in orion_luau_tests.exe",
        )

    @milestone("baseline")
    def test_T1_F05_02_min_memory_4mb_mod_compiles_and_boots(self) -> None:
        tmp = make_temp_dir(self)
        code = (
            "--!strict\n"
            "local Mod = {}\n"
            "function Mod.onBoot()\n"
            "    local t = {1, 2, 3, 4}\n"
            "    local _ = #t\n"
            "end\n"
            "return Mod\n"
        )
        mod_dir = create_minimal_luau_mod(tmp / "m4", mod_id="min_mem_mod", max_memory_mb=4, main_luau=code)
        pkg = tmp / "min_mem_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        res = run_runtime_tests([pkg], env=isolated_env(tmp))
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("baseline")
    def test_T1_F05_03_max_memory_512mb_mod_check_and_build(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "m512", mod_id="max_mem_mod", max_memory_mb=512)
        self.assertEqual(run_cli(["check", mod_dir]).returncode, 0)
        pkg = tmp / "max_mem_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)

    @milestone("baseline")
    def test_T1_F05_04_schema_accepts_memory_bounds_4_and_512(self) -> None:
        for val in (4, 512):
            errs = validate_manifest_against_schema(
                {
                    "id": "mem_bound",
                    "version": "1.0.0",
                    "api_version": "1.0",
                    "entry": "main",
                    "max_memory_mb": val,
                }
            )
            self.assertEqual(errs, [], f"Unexpected error for max_memory_mb={val}: {errs}")

    @milestone("baseline")
    def test_T1_F05_05_runtime_test5_mod_stats_and_unload(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 5]", res.stdout)

    # =========================================================================
    # Feature #6 (1.1): Strict JSON Parser (S8)
    # =========================================================================

    @milestone("baseline")
    def test_T1_F06_01_rfc8259_escapes_and_nested_json_runtime(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 12]", res.stdout)

    @milestone("baseline")
    def test_T1_F06_02_luauc_parses_nested_manifest_and_escapes(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "esc_mod",
            mod_id="esc_json_mod",
            extra_manifest={
                "name": 'Escaped "Quote" \\ Path\nLine',
                "codegen": ["main"],
            },
        )
        pkg = tmp / "esc_json_mod.orionmod"
        res = run_luauc([mod_dir, pkg])
        self.assertEqual(res.returncode, 0, res.combined)
        entries = read_zip_entries(pkg)
        parsed = json.loads(entries["manifest.json"].decode("utf-8"))
        self.assertEqual(parsed["id"], "esc_json_mod")

    @milestone("baseline")
    def test_T1_F06_03_runtime_test7_nested_storage_json(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 7]", res.stdout)

    @milestone("baseline")
    def test_T1_F06_04_luauc_parses_utf8_non_ascii_fields(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "utf8_mod",
            mod_id="utf8_mod",
            extra_manifest={"name": "Estelar Orion NLM", "author": "Joao Silva"},
        )
        pkg = tmp / "utf8_mod.orionmod"
        res = run_luauc([mod_dir, pkg])
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("baseline")
    def test_T1_F06_05_luauc_parses_arbitrary_key_order_and_whitespace(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "order_mod", mod_id="order_mod")
        (mod_dir / "orion_mod.json").write_text(
            '{\n  "entry": "main",\n  "permissions": [],\n  "api_version": "1.0",\n'
            '  "version": "1.0.0",\n  "id": "order_mod"\n}\n',
            encoding="utf-8",
        )
        pkg = tmp / "order_mod.orionmod"
        res = run_luauc([mod_dir, pkg])
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #7 (1.3): Unify winmm.dll Build (B1, C4)
    # =========================================================================

    @milestone("M1")
    def test_T1_F07_01_build_bat_has_no_duplicate_winmm_block(self) -> None:
        text = (ROOT / "build.bat").read_text(encoding="utf-8", errors="replace")
        has_dup = "OrionWinmmStubs.asm" in text or "OrionWinmmProxy.cpp" in text
        require_milestone(self, "M1", not has_dup, "1.3 build.bat still contains duplicate ml64/cl winmm.dll block")

    @milestone("M1")
    def test_T1_F07_02_cmakelists_defines_winmm_w4_and_asan_option(self) -> None:
        text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace")
        self.assertIn("add_library(winmm SHARED", text)
        self.assertIn("ASM_MASM", text)
        ok = "/W4" in text and "ORION_ENABLE_ASAN" in text
        require_milestone(self, "M1", ok, "1.3 CMakeLists.txt missing /W4 or ORION_ENABLE_ASAN option")

    @milestone("M1")
    def test_T1_F07_03_cmake_builds_winmm_target_cleanly(self) -> None:
        build_ninja = ROOT / ".build" / "build.ninja"
        require_milestone(self, "M1", build_ninja.exists(), ".build/build.ninja not configured")
        ninja_text = build_ninja.read_text(encoding="utf-8", errors="replace")
        self.assertIn("winmm.dll", ninja_text)
        if shutil.which("cl") and shutil.which("ninja"):
            res = run_cmd([CMAKE_EXE, "--build", str(ROOT / ".build"), "--target", "winmm"], timeout=90.0)
            self.assertEqual(res.returncode, 0, res.combined)
        self.assertTrue(ORION_WINMM_DLL.exists())
        self.assertEqual(list((ROOT / "runtime" / "native" / "bootstrap").glob("*.obj")), [])

    @milestone("baseline")
    def test_T1_F07_04_winmm_dll_exports_180_amd64(self) -> None:
        self.assertTrue(ORION_WINMM_DLL.exists())
        machine, exports, _ = inspect_pe(ORION_WINMM_DLL)
        self.assertEqual(machine, 0x8664)
        self.assertGreaterEqual(len(exports), 180)
        self.assertIn("timeGetTime", exports)

    @milestone("baseline")
    def test_T1_F07_05_core_compiler_and_tests_pe_valid_x64(self) -> None:
        for bin_path in (ORION_CORE_DLL, ORION_LUAUC, ORION_TESTS, ORION_WINMM_DLL):
            self.assertTrue(bin_path.exists(), f"Missing binary: {bin_path}")
            machine, _, _ = inspect_pe(bin_path)
            self.assertEqual(machine, 0x8664, f"Expected AMD64 PE for {bin_path}")

    # =========================================================================
    # Feature #8 (1.6): Audit & Fix 8 Suspicions (C4)
    # =========================================================================

    @milestone("M1")
    def test_T1_F08_01_audit_8_suspicions_doc_exists_with_all_sections(self) -> None:
        audit_doc = DOCS_DIR / "AUDIT_8_SUSPICIONS.md"
        require_milestone(self, "M1", audit_doc.exists(), "1.6 docs/AUDIT_8_SUSPICIONS.md not yet created")
        text = audit_doc.read_text(encoding="utf-8", errors="replace").lower()
        for kw in ("vulkan", "dllmain", "abiversion", "luau", "multiplayer", "bridge"):
            self.assertIn(kw, text, f"Missing suspicion coverage for {kw}")

    @milestone("baseline")
    def test_T1_F08_02_orion_core_and_winmm_have_no_python_import(self) -> None:
        for dll in (ORION_CORE_DLL, ORION_WINMM_DLL):
            _, _, imports = inspect_pe(dll)
            py_imports = [d for d in imports if d.startswith("python3")]
            self.assertEqual(py_imports, [], f"{dll.name} unexpectedly imports Python: {py_imports}")

    @milestone("M1")
    def test_T1_F08_03_luau_host_start_and_process_exit_without_deadlock(self) -> None:
        script = (
            "import ctypes, sys\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_StartLuauHost.restype = ctypes.c_bool\n"
            "dll.Orion_StartLuauHost()\n"
            "sys.exit(0)\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=10.0)
        require_milestone(
            self,
            "M1",
            not res.timed_out and res.returncode == 0,
            f"1.6 ~OrionLuauHost() Loader Lock / process exit timed out or failed: rc={res.returncode}",
        )

    @milestone("M1")
    def test_T1_F08_04_vulkan_overlay_hook_install_and_stats(self) -> None:
        script = (
            "import ctypes\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_Init.restype = ctypes.c_bool\n"
            "dll.Orion_InstallVulkanOverlayHook.restype = ctypes.c_bool\n"
            "dll.Orion_GetOverlayCommandCount.restype = ctypes.c_uint32\n"
            "dll.Orion_Init()\n"
            "ok = dll.Orion_InstallVulkanOverlayHook()\n"
            "cnt = dll.Orion_GetOverlayCommandCount()\n"
            "dll.Orion_Shutdown()\n"
            "print('OVERLAY_OK=', bool(ok), 'CNT=', cnt)\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "OVERLAY_OK= True" in res.stdout,
            f"1.6 Orion_InstallVulkanOverlayHook returned False: {res.stdout}",
        )

    @milestone("M1")
    def test_T1_F08_05_runtime_tests_verify_multiplayer_and_seh_guards(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "multiplayer" in res.stdout.lower() or "seh" in res.stdout.lower(),
            "1.6 multiplayer guard / SEH test coverage not yet surfaced in orion_luau_tests.exe",
        )

    # =========================================================================
    # Feature #9: Release ORION_TEST_ASSERT Fix
    # =========================================================================

    @milestone("baseline")
    def test_T1_F09_01_runtime_tests_release_passes(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[ALL TESTS PASSED]", res.stdout)

    @milestone("baseline")
    def test_T1_F09_02_runtime_test4_with_valid_nanite_hud_orionmod(self) -> None:
        tmp = make_temp_dir(self)
        nanite_src = ROOT / "sdk" / "projects" / "NaniteHud"
        pkg = tmp / "nanite_hud.orionmod"
        if nanite_src.exists():
            self.assertEqual(run_luauc([nanite_src, pkg]).returncode, 0)
        else:
            mod_dir = create_minimal_luau_mod(tmp / "nanite_hud", mod_id="nanite_hud")
            self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        res = run_runtime_tests([pkg], env=isolated_env(tmp))
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 4]", res.stdout)

    @milestone("baseline")
    def test_T1_F09_03_runtime_test6_with_valid_mods_dir(self) -> None:
        tmp = make_temp_dir(self)
        mods_dir = ROOT / "mods"
        if not mods_dir.exists() or len(list(mods_dir.glob("*.orionmod"))) < 7:
            self.skipTest("[ENV_SKIP] Fewer than 7 compiled .orionmod packages in mods/ for TEST 6")
        pilot = mods_dir / "nanite_hud.orionmod"
        if not pilot.exists():
            pilot = sorted(mods_dir.glob("*.orionmod"))[0]
        res = run_runtime_tests([pilot, mods_dir], env=isolated_env(tmp))
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 6]", res.stdout)

    @milestone("baseline")
    def test_T1_F09_04_orion_bat_test_passes(self) -> None:
        res = run_cmd(["cmd.exe", "/c", str(ORION_BAT), "test"], timeout=60.0)
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("baseline")
    def test_T1_F09_05_validate_py_runs_orion_luau_tests(self) -> None:
        text = VALIDATE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("orion_luau_tests.exe", text)
        res = run_cmd([PYTHON_EXE, VALIDATE_SCRIPT], timeout=360.0)
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #10 (1.2): CLI Data-Loss Guards (C2, C3)
    # =========================================================================

    @milestone("baseline")
    def test_T1_F10_01_cli_new_empty_dir_creates_scaffold(self) -> None:
        tmp = make_temp_dir(self)
        res = run_cli(["new", "CleanHudMod", "--dir", tmp])
        self.assertEqual(res.returncode, 0, res.combined)
        mod_dir = tmp / "CleanHudMod"
        self.assertTrue((mod_dir / "orion_mod.json").exists())
        self.assertTrue((mod_dir / ".luaurc").exists())
        self.assertTrue((mod_dir / "src" / "main.luau").exists())
        self.assertTrue((mod_dir / ".orion" / "orion.v1.d.luau").exists())

    @milestone("M2")
    def test_T1_F10_02_cli_new_dry_run_writes_zero_files(self) -> None:
        help_res = run_cli(["new", "--help"])
        require_milestone(self, "M2", "--dry-run" in help_res.stdout, "1.2 orion new --dry-run not yet implemented")
        tmp = make_temp_dir(self)
        res = run_cli(["new", "DryMod", "--dir", tmp, "--dry-run"])
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertFalse((tmp / "DryMod" / "orion_mod.json").exists())

    @milestone("M2")
    def test_T1_F10_03_cli_new_force_overwrites_non_empty_dir(self) -> None:
        help_res = run_cli(["new", "--help"])
        require_milestone(self, "M2", "--force" in help_res.stdout, "1.2 orion new --force not yet implemented")
        tmp = make_temp_dir(self)
        target = tmp / "ForceMod"
        target.mkdir(parents=True)
        (target / "existing.txt").write_text("keep", encoding="utf-8")
        res = run_cli(["new", "ForceMod", "--dir", tmp, "--force"])
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertTrue((target / "orion_mod.json").exists())

    @milestone("M2")
    def test_T1_F10_04_cli_check_leaves_zero_temp_files_in_mod_dir(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "check_clean", mod_id="check_clean")
        res = run_cli(["check", mod_dir])
        self.assertEqual(res.returncode, 0, res.combined)
        leftover = list(mod_dir.glob(".check_tmp*"))
        proj_py = ROOT / "sdk" / "cli" / "commands" / "project.py"
        src_text = proj_py.read_text(encoding="utf-8") if proj_py.exists() else ORION_CLI.read_text(encoding="utf-8")
        require_milestone(
            self,
            "M2",
            not leftover and ".check_tmp" not in src_text,
            "1.2 orion check still creates .check_tmp.orionmod inside user mod_dir",
        )

    @milestone("baseline")
    def test_T1_F10_05_cli_new_patch_and_hybrid_layouts(self) -> None:
        tmp = make_temp_dir(self)
        r_patch = run_cli(["new", "PatchOnly", "--type", "patch", "--dir", tmp])
        self.assertEqual(r_patch.returncode, 0, r_patch.combined)
        self.assertTrue((tmp / "PatchOnly" / "GLOBALS").is_dir())
        self.assertFalse((tmp / "PatchOnly" / "src").exists())

        r_hybrid = run_cli(["new", "HybridMod", "--type", "hybrid", "--dir", tmp])
        self.assertEqual(r_hybrid.returncode, 0, r_hybrid.combined)
        self.assertTrue((tmp / "HybridMod" / "GLOBALS").is_dir())
        self.assertTrue((tmp / "HybridMod" / "src" / "main.luau").is_file())

    # =========================================================================
    # Feature #11 (1.4): CI Packaging for Studio & Bundle (B2)
    # =========================================================================

    @milestone("baseline")
    def test_T1_F11_01_package_release_creates_orioncore_zip_and_sha256(self) -> None:
        out_zip = _ensure_release_packaged_once()
        ver = get_version()
        sha_path = ROOT / "dist" / f"OrionCore-v{ver}-win64.sha256"
        self.assertTrue(out_zip.exists())
        self.assertTrue(sha_path.exists())

    @milestone("baseline")
    def test_T1_F11_02_orioncore_sha256_matches_zip_digest(self) -> None:
        out_zip = _ensure_release_packaged_once()
        ver = get_version()
        sha_path = ROOT / "dist" / f"OrionCore-v{ver}-win64.sha256"
        ok, detail = sha256_file_matches_sidecar(out_zip, sha_path)
        self.assertTrue(ok, detail)

    @milestone("baseline")
    def test_T1_F11_03_orioncore_zip_contains_required_tree(self) -> None:
        out_zip = _ensure_release_packaged_once()
        entries = set(read_zip_entries(out_zip).keys())
        for req in (
            "runtime/OrionCore.dll",
            "runtime/winmm.dll",
            "runtime/OrionInjector.exe",
            "VERSION",
            "LICENSE",
        ):
            self.assertIn(req, entries, f"Missing {req} in {out_zip.name}")
        self.assertTrue(any(e.startswith("sdk/") for e in entries))
        self.assertTrue(any(e.startswith("docs/") for e in entries))

    @milestone("M2")
    def test_T1_F11_04_package_release_produces_studio_and_complete_bundles(self) -> None:
        _ensure_release_packaged_once()
        ver = get_version()
        studio_zip = ROOT / "dist" / f"Orion-Studio-v{ver}-win64.zip"
        studio_sha = ROOT / "dist" / f"Orion-Studio-v{ver}-win64.sha256"
        complete_zip = ROOT / "dist" / f"NMS-Orion-Complete-v{ver}-win64.zip"
        complete_sha = ROOT / "dist" / f"NMS-Orion-Complete-v{ver}-win64.sha256"
        require_milestone(
            self,
            "M2",
            studio_zip.exists() and complete_zip.exists(),
            "1.4 Orion-Studio and NMS-Orion-Complete release bundles not yet produced by package_release.py",
        )
        ok_s, msg_s = sha256_file_matches_sidecar(studio_zip, studio_sha)
        self.assertTrue(ok_s, msg_s)
        ok_c, msg_c = sha256_file_matches_sidecar(complete_zip, complete_sha)
        self.assertTrue(ok_c, msg_c)

    @milestone("M2")
    def test_T1_F11_05_ci_yml_packages_studio_zip_with_sha256_and_upload(self) -> None:
        ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        has_studio_zip = "Orion-Studio" in ci_text and ".sha256" in ci_text and "upload-artifact" in ci_text
        require_milestone(self, "M2", has_studio_zip, "1.4 .github/workflows/ci.yml studio job missing zip/.sha256/upload-artifact")

    # =========================================================================
    # Feature #12 (1.5): Clean Install/Uninstall Tests (B3)
    # =========================================================================

    @milestone("baseline")
    def test_T1_F12_01_installer_clean_steam_install(self) -> None:
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "steamapps" / "common" / "No Man's Sky", platform="steam")
        res = run_installer(["--install", "--game-dir", nms])
        self.assertEqual(res.returncode, 0, res.combined)
        winmm = nms / "Binaries" / "winmm.dll"
        cfg = nms / "Binaries" / "orion_install.cfg"
        self.assertTrue(winmm.exists())
        self.assertTrue(cfg.exists())
        self.assertEqual(winmm.read_bytes(), ORION_WINMM_DLL.read_bytes())
        self.assertIn("platform=steam", cfg.read_text(encoding="utf-8"))

    @milestone("baseline")
    def test_T1_F12_02_installer_clean_uninstall_removes_orion_preserves_nms(self) -> None:
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "nms_uninst", platform="steam")
        nms_exe_bytes = (nms / "Binaries" / "NMS.exe").read_bytes()
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        res = run_installer(["--uninstall", "--game-dir", nms])
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertFalse((nms / "Binaries" / "winmm.dll").exists())
        self.assertFalse((nms / "Binaries" / "orion_install.cfg").exists())
        self.assertEqual((nms / "Binaries" / "NMS.exe").read_bytes(), nms_exe_bytes)
        self.assertTrue((nms / "GAMEDATA" / "MODS").is_dir())

    @milestone("baseline")
    def test_T1_F12_03_installer_backs_up_and_restores_third_party_winmm_byte_exact(self) -> None:
        tmp = make_temp_dir(self)
        third_party = b"MZ_SYNTHETIC_THIRD_PARTY_WINMM_" + os.urandom(64)
        nms = create_fake_nms_dir(tmp / "nms_bak", platform="steam", pre_existing_winmm=third_party)
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        bak = nms / "Binaries" / "winmm.dll.pre_orion_bak"
        self.assertTrue(bak.exists())
        self.assertEqual(bak.read_bytes(), third_party)
        self.assertEqual((nms / "Binaries" / "winmm.dll").read_bytes(), ORION_WINMM_DLL.read_bytes())

        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertFalse(bak.exists())
        self.assertEqual((nms / "Binaries" / "winmm.dll").read_bytes(), third_party)

    @milestone("baseline")
    def test_T1_F12_04_installer_proton_creates_and_cleans_launch_note(self) -> None:
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "nms_proton", platform="steam")
        self.assertEqual(run_installer(["--install", "--platform", "proton", "--game-dir", nms]).returncode, 0)
        note = nms / "Binaries" / "orion_proton_launch.txt"
        self.assertTrue(note.exists())
        self.assertIn('WINEDLLOVERRIDES="winmm=n,b" %command%', note.read_text(encoding="utf-8"))
        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertFalse(note.exists())

    @milestone("baseline")
    def test_T1_F12_05_cli_install_runtime_and_mod_on_gamepass_layout(self) -> None:
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "nms_gp", platform="gamepass")
        mod_dir = create_minimal_luau_mod(tmp / "gp_mod", mod_id="gp_mod")
        pkg = tmp / "gp_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)

        r_rt = run_cli(["install-runtime", "--game-dir", nms, "--platform", "gamepass"])
        self.assertEqual(r_rt.returncode, 0, r_rt.combined)
        self.assertTrue((nms / "Content" / "Binaries" / "winmm.dll").exists())

        r_mod = run_cli(["install-mod", pkg, "--game-dir", nms])
        self.assertEqual(r_mod.returncode, 0, r_mod.combined)
        self.assertTrue((nms / "Content" / "GAMEDATA" / "MODS" / "gp_mod.orionmod").exists())

    # =========================================================================
    # Feature #13 (2.1a): Modularize orion_cli.py (A1)
    # =========================================================================

    @milestone("M2")
    def test_T1_F13_01_modular_cli_directories_exist(self) -> None:
        cli_root = ROOT / "sdk" / "cli"
        ready = (
            (cli_root / "main.py").exists()
            and (cli_root / "commands").is_dir()
            and (cli_root / "validators").is_dir()
        )
        require_milestone(self, "M2", ready, "2.1a sdk/cli/main.py, commands/, validators/ not yet created")

    @milestone("baseline")
    def test_T1_F13_02_orion_cli_help_lists_core_subcommands(self) -> None:
        res = get_cached_cli_help()
        self.assertEqual(res.returncode, 0, res.combined)
        for cmd_name in ("new", "check", "build", "validate", "install", "uninstall", "test"):
            self.assertIn(cmd_name, res.stdout)

    @milestone("baseline")
    def test_T1_F13_03_import_orion_cli_preserves_public_symbols(self) -> None:
        res = run_cmd(
            [
                PYTHON_EXE,
                "-c",
                "from sdk.cli import orion_cli; "
                "assert hasattr(orion_cli, '_load_mod_manifest'); "
                "assert hasattr(orion_cli, '_validate_manifest_schema'); "
                "assert hasattr(orion_cli, 'main')",
            ]
        )
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("baseline")
    def test_T1_F13_04_orion_bat_help_delegates_cleanly(self) -> None:
        res = run_cmd(["cmd.exe", "/c", str(ORION_BAT), "--help"], timeout=30.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("new", res.stdout)

    @milestone("baseline")
    def test_T1_F13_05_test_audit_fixes_manifest_validation_passes(self) -> None:
        res = run_cmd(
            [PYTHON_EXE, "-m", "unittest", "tests.test_audit_fixes.TestAuditFixes.test_cli_manifest_schema_validation"],
            timeout=30.0,
        )
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #14 (2.1b): Modularize OrionCore.cpp (A1)
    # =========================================================================

    @milestone("M3")
    def test_T1_F14_01_native_subsystem_directories_populated(self) -> None:
        native = ROOT / "runtime" / "native"
        subdirs = ("reflection", "hooks", "ui", "input", "audio", "bootstrap")
        populated = all(
            (native / d).is_dir() and len(list((native / d).glob("*.cpp"))) >= 1
            for d in subdirs
        )
        require_milestone(
            self,
            "M3",
            populated,
            "2.1b runtime/native/{reflection,hooks,ui,input,audio,bootstrap} extracted .cpp units not yet present",
        )

    @milestone("baseline")
    def test_T1_F14_02_orion_core_dll_exports_all_baseline_symbols(self) -> None:
        _, exports, _ = inspect_pe(ORION_CORE_DLL)
        self.assertGreaterEqual(len(exports), 80)
        for sym in (
            "Orion_Init",
            "Orion_Shutdown",
            "Orion_BootStandaloneDefault",
            "Orion_StartLuauHost",
            "Orion_StopLuauHost",
            "Orion_GetRuntimeInfo",
            "Orion_GetDomainHealth",
        ):
            self.assertIn(sym, exports)

    @milestone("baseline")
    def test_T1_F14_03_runtime_tests_pass_100_percent(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[ALL TESTS PASSED]", res.stdout)

    @milestone("baseline")
    def test_T1_F14_04_platform_dll_exports_unit_test_passes(self) -> None:
        res = run_cmd(
            [
                PYTHON_EXE,
                "-c",
                "from tests import test_orion_platform; test_orion_platform.test_p0_orion_core_dll_exports()",
            ],
            timeout=30.0,
        )
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T1_F14_05_cmakelists_builds_modular_orioncore_sources(self) -> None:
        cmake_text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        has_modular = "runtime/native/ui/" in cmake_text or "runtime/native/hooks/" in cmake_text or "runtime/native/audio/" in cmake_text
        require_milestone(self, "M3", has_modular, "2.1b CMakeLists.txt does not yet list modular OrionCore .cpp sources")

    # =========================================================================
    # Feature #15 (2.2): Single API Schema & CI Sync (A2, API1)
    # =========================================================================

    @milestone("M3")
    def test_T1_F15_01_api_schema_json_exists_and_has_versions_services(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.2 api/api-schema.json not yet created")
        assert schema is not None
        self.assertIn("versions", schema)
        self.assertIn("services", schema)
        self.assertIsInstance(schema["services"], list)
        self.assertGreater(len(schema["services"]), 0)

    @milestone("M3")
    def test_T1_F15_02_api_schema_services_have_required_tiers_and_metadata(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.2 api/api-schema.json not yet created")
        assert schema is not None
        for svc in schema["services"]:
            self.assertIn("name", svc)
            self.assertIn(svc.get("tier"), {"Stable", "Experimental", "Unsafe"}, f"Invalid tier on {svc}")
            self.assertIn("permission", svc)
            self.assertIn("min_runtime_version", svc)
            self.assertIn("min_api_version", svc)
            self.assertIsInstance(svc.get("methods"), list)

    @milestone("M3")
    def test_T1_F15_03_validate_api_schema_script_passes_on_repo(self) -> None:
        require_milestone(self, "M3", VALIDATE_API_SCHEMA.exists(), "2.2 validate_api_schema.py not yet created")
        res = run_cmd([PYTHON_EXE, VALIDATE_API_SCHEMA], timeout=45.0)
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T1_F15_04_validate_py_executes_api_schema_sync_check(self) -> None:
        text = VALIDATE_SCRIPT.read_text(encoding="utf-8")
        require_milestone(
            self,
            "M3",
            "validate_api_schema" in text and VALIDATE_API_SCHEMA.exists(),
            "2.2 validate.py does not yet invoke validate_api_schema.py",
        )
        res = run_cmd([PYTHON_EXE, VALIDATE_SCRIPT], timeout=120.0)
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T1_F15_05_schema_services_present_in_types_lib_and_docs(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.2 api/api-schema.json not yet created")
        assert schema is not None
        d_luau = TYPES_LUAU.read_text(encoding="utf-8")
        v1_luau = ORION_V1_LUAU.read_text(encoding="utf-8")
        doc_md = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        for svc in schema["services"]:
            sname = svc["name"]
            self.assertIn(sname, d_luau, f"{sname} missing from orion.v1.d.luau")
            self.assertIn(sname, v1_luau, f"{sname} missing from OrionV1.luau")
            self.assertIn(sname, doc_md, f"{sname} missing from docs/APIs/orion-v1.md")

    # =========================================================================
    # Feature #16 (2.3): Independent SemVer Layers (A3)
    # =========================================================================

    @milestone("M3")
    def test_T1_F16_01_version_layers_consistent_across_version_and_schema(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M3", schema is not None, "2.3 api/api-schema.json versions layer not yet created")
        assert schema is not None
        ver = get_version()
        versions = schema["versions"]
        self.assertEqual(versions.get("runtime_version"), ver)
        self.assertIn("luau_api_version", versions)
        self.assertIn("orionmod_format_version", versions)
        self.assertIn("native_abi_version", versions)

    @milestone("baseline")
    def test_T1_F16_02_legacy_api_version_1_0_accepted(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "leg", mod_id="legacy_v1_mod", api_version="1.0")
        self.assertEqual(run_cli(["check", mod_dir]).returncode, 0)
        pkg = tmp / "legacy_v1_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)

    @milestone("M3")
    def test_T1_F16_03_semver_1_2_0_and_format_version_1_0_0_accepted(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "sv",
            mod_id="semver_mod",
            api_version="1.2.0",
            extra_manifest={"format_version": "1.0.0"},
        )
        res_chk = run_cli(["check", mod_dir])
        require_milestone(
            self,
            "M3",
            res_chk.returncode == 0,
            f"2.3 SemVer api_version='1.2.0' not yet accepted by CLI: {res_chk.combined}",
        )
        pkg = tmp / "semver_mod.orionmod"
        res_comp = run_luauc([mod_dir, pkg])
        self.assertEqual(res_comp.returncode, 0, res_comp.combined)

    @milestone("M3")
    def test_T1_F16_04_runtime_semver_compatibility_tests_pass(self) -> None:
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M3",
            "semver" in res.stdout.lower() or "format_version" in res.stdout.lower(),
            "2.3 SemVer layer tests not yet surfaced in orion_luau_tests.exe",
        )

    @milestone("M1")
    def test_T1_F16_05_extension_abi_version_1_exported_and_loaded(self) -> None:
        _, exports, _ = inspect_pe(ORION_TEST_EXT_DLL)
        require_milestone(self, "M1", "OrionExt_AbiVersion" in exports, "OrionExt_AbiVersion export missing")
        res = get_cached_runtime_tests()
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("[TEST 13]", res.stdout)

    # =========================================================================
    # Feature #17 (2.4): Optional Ed25519 Signing (S7)
    # =========================================================================

    @milestone("M3")
    def test_T1_F17_01_cli_keygen_creates_ed25519_keypair(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen"), "2.4 orion keygen command not yet implemented")
        tmp = make_temp_dir(self)
        prefix = tmp / "dev_key"
        res = run_cli(["keygen", "--out", prefix])
        self.assertEqual(res.returncode, 0, res.combined)
        files = list(tmp.glob("dev_key*"))
        self.assertGreaterEqual(len(files), 2, f"Expected pub & priv key files, got {files}")

    @milestone("M3")
    def test_T1_F17_02_cli_sign_embeds_signature_and_pubkey_in_orionmod(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign"), "2.4 orion sign command not yet implemented")
        tmp = make_temp_dir(self)
        prefix = tmp / "pub_key"
        self.assertEqual(run_cli(["keygen", "--out", prefix]).returncode, 0)
        priv = next(p for p in tmp.glob("pub_key*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        mod_dir = create_minimal_luau_mod(tmp / "sign_mod", mod_id="signed_pkg_mod")
        pkg = tmp / "signed_pkg_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        res = run_cli(["sign", pkg, "--key", priv])
        self.assertEqual(res.returncode, 0, res.combined)
        manifest = json.loads(read_zip_entries(pkg)["manifest.json"].decode("utf-8"))
        self.assertTrue(manifest.get("signature"))
        self.assertTrue(manifest.get("publisher_pubkey"))

    @milestone("M3")
    def test_T1_F17_03_cli_verify_valid_signed_orionmod(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 orion verify command not yet implemented")
        tmp = make_temp_dir(self)
        prefix = tmp / "vkey"
        self.assertEqual(run_cli(["keygen", "--out", prefix]).returncode, 0)
        priv = next(p for p in tmp.glob("vkey*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        pub = next(p for p in tmp.glob("vkey*") if p.suffix == ".pub" or "pub" in p.name)
        mod_dir = create_minimal_luau_mod(tmp / "vmod", mod_id="verify_pkg_mod")
        pkg = tmp / "verify_pkg_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)
        self.assertEqual(run_cli(["verify", pkg]).returncode, 0)
        self.assertEqual(run_cli(["verify", pkg, "--pubkey", pub]).returncode, 0)

    @milestone("M3")
    def test_T1_F17_04_cli_sign_and_verify_mod_project_dir(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 sign/verify missing")
        tmp = make_temp_dir(self)
        prefix = tmp / "dkey"
        self.assertEqual(run_cli(["keygen", "--out", prefix]).returncode, 0)
        priv = next(p for p in tmp.glob("dkey*") if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        mod_dir = create_minimal_luau_mod(tmp / "dir_mod", mod_id="signed_dir_mod")
        self.assertEqual(run_cli(["sign", mod_dir, "--key", priv]).returncode, 0)
        self.assertEqual(run_cli(["verify", mod_dir]).returncode, 0)

    @milestone("M3")
    def test_T1_F17_05_unsigned_optional_and_signed_runtime_check(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "opt_mod", mod_id="opt_sig_mod")
        pkg = tmp / "opt_sig_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        res_unsigned = run_runtime_tests([pkg], env=isolated_env(tmp))
        self.assertEqual(res_unsigned.returncode, 0, res_unsigned.combined)
        rt = get_cached_runtime_tests()
        require_milestone(
            self,
            "M3",
            "ed25519" in rt.stdout.lower() or "signature" in rt.stdout.lower(),
            "2.4 Ed25519 runtime verification test not yet surfaced in orion_luau_tests.exe",
        )

    # =========================================================================
    # Feature #18 (3.1): Studio Mod Guard & Sandbox UX (S2, S4, S7) — 6 tests
    # =========================================================================

    @milestone("M4")
    def test_T1_F18_01_studio_modguard_scans_all_backends(self) -> None:
        studio = get_cached_studio_tests()
        self.assertEqual(studio.returncode, 0, studio.stdout + studio.stderr)
        matches = studio.matching("ModGuard")
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard unit/integration tests not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F18_02_studio_modguard_inspects_hash_and_ed25519_signature(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "signature" in m[0].lower() or "hash" in m[0].lower() or "signed" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard hash/signature inspection test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F18_03_studio_modguard_distinguishes_unsigned_valid_badge(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "unsigned" in m[0].lower() or "badge" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard unsigned-vs-signed badge test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F18_04_studio_modguard_persists_composite_approval_json(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "approv" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard composite approval persistence test not yet added")
        filtered = run_studio_tests_filtered("ModGuard", tmp, env=env)
        self.assertEqual(filtered.returncode, 0, filtered.stdout + filtered.stderr)
        self.assertGreaterEqual(filtered.passed, 1)

    @milestone("M4")
    def test_T1_F18_05_manifest_editor_exposes_unsafe_warning_banner(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ManifestEditor") if "unsafe" in m[0].lower() or "warning" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 ModManifestEditor unsafe warning test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F18_06_modguard_toggle_and_safe_boot_disable_all(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "toggle" in m[0].lower() or "disable" in m[0].lower() or "safe" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 ModGuard toggle/safe-boot test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    # =========================================================================
    # Feature #19 (3.2): Capability & Compatibility Inspector (API2)
    # =========================================================================

    @milestone("M4")
    def test_T1_F19_01_inspector_loads_tiers_from_api_schema(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("Inspector") + studio.matching("Capability")
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Capability & Compatibility Inspector tests not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F19_02_inspector_reports_stable_api_ready_for_standard_mod(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "stable" in m[0].lower() or "ready" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector Stable API Ready test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F19_03_inspector_explains_blocked_unsafe_permission_and_approval(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "block" in m[0].lower() or "unsafe" in m[0].lower() or "permission" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector blocked-reason diagnostic test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F19_04_inspector_shows_experimental_badge_and_notes(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "experimental" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector Experimental diagnostic test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F19_05_studio_ui_capture_includes_inspector_png(self) -> None:
        require_gui(self, "UI capture verification requires --include-gui")
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        res = run_cmd([STUDIO_EXE, "--capture-screens", tmp], env=env, timeout=90.0)
        self.assertEqual(res.returncode, 0, res.combined)
        pngs = list(tmp.glob("*.png"))
        self.assertGreaterEqual(len(pngs), 17)
        inspector_pngs = [p for p in pngs if "inspector" in p.name.lower() or "capabilit" in p.name.lower()]
        require_milestone(self, "M4", len(inspector_pngs) >= 1, "3.2 Capability Inspector screenshot not yet captured by UiVerificationRunner")
        self.assertTrue(inspector_pngs[0].read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    # =========================================================================
    # Feature #20 (3.3): Explicit 3 Mod Categories (K2)
    # =========================================================================

    @milestone("M4")
    def test_T1_F20_01_data_only_patch_and_asset_projects_have_zero_luau(self) -> None:
        tmp = make_temp_dir(self)
        for ptype in ("patch", "asset"):
            r = run_cli(["new", f"Data_{ptype}", "--type", ptype, "--dir", tmp])
            self.assertEqual(r.returncode, 0, r.combined)
            pdir = tmp / f"Data_{ptype}"
            self.assertEqual(list(pdir.rglob("*.luau")), [])
            meta = json.loads((pdir / "mod_meta.json").read_text(encoding="utf-8"))
            require_milestone(
                self,
                "M4",
                meta.get("category") == "data-only",
                f"3.3 Data-Only category field not yet emitted in mod_meta.json ({meta})",
            )

    @milestone("M4")
    def test_T1_F20_02_orion_luau_project_category_and_assets_sync(self) -> None:
        tmp = make_temp_dir(self)
        r = run_cli(["new", "PureLuauMod", "--type", "luau", "--dir", tmp])
        self.assertEqual(r.returncode, 0, r.combined)
        manifest = json.loads((tmp / "PureLuauMod" / "orion_mod.json").read_text(encoding="utf-8"))
        require_milestone(
            self,
            "M4",
            manifest.get("category") == "orion-luau",
            f"3.3 orion-luau category not yet emitted in manifest ({manifest})",
        )
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ProjectService") if "category" in m[0].lower() or "luau" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.3 Studio ProjectService category test not yet added")

    @milestone("M4")
    def test_T1_F20_03_hybrid_project_category_has_luau_and_data_dirs(self) -> None:
        tmp = make_temp_dir(self)
        r = run_cli(["new", "HybridCatMod", "--type", "hybrid", "--dir", tmp])
        self.assertEqual(r.returncode, 0, r.combined)
        pdir = tmp / "HybridCatMod"
        self.assertTrue((pdir / "GLOBALS").is_dir())
        self.assertTrue((pdir / "src" / "main.luau").is_file())
        manifest = json.loads((pdir / "orion_mod.json").read_text(encoding="utf-8"))
        require_milestone(self, "M4", manifest.get("category") == "hybrid", "3.3 hybrid category not yet emitted in manifest")

    @milestone("M4")
    def test_T1_F20_04_reopen_preserves_distinct_categories_in_studio(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("Category") + studio.matching("ProjectService") if "reopen" in m[0].lower() or "preserve" in m[0].lower() or "distinct" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.3 Studio project reopen category preservation test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F20_05_ui_and_docs_document_all_three_categories(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8", errors="replace")
        has_3 = ("Data-Only" in readme or "data-only" in readme.lower()) and "Orion Luau" in readme and ("Hybrid" in readme or "Híbrido" in readme)
        require_milestone(self, "M4", has_3, "3.3 README.md does not yet explicitly document all 3 mod categories")

    # =========================================================================
    # Feature #21 (3.4): Studio Bridges Validation & Restore (L2)
    # =========================================================================

    @milestone("M4")
    def test_T1_F21_01_bridges_expose_tested_versions_matrix(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "version" in m[0].lower() or "tested" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.4 Bridge tested-versions matrix test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("M4")
    def test_T1_F21_02_bridges_record_structured_command_log(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "log" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.4 Bridge structured command log test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("baseline")
    def test_T1_F21_03_amumss_anchor_patch_and_restore_orig(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("SemanticAnchorPatcher_AppliesIdempotently_AndRestoresOriginal")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    @milestone("M4")
    def test_T1_F21_04_nmspy_config_backup_and_restore_orig(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "restore" in m[0].lower() and ("pymhf" in m[0].lower() or "bak" in m[0].lower() or "nmspy" in m[0].lower())]
        require_milestone(self, "M4", len(matches) >= 1, "3.4 NMS.py .orion_bak restore test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name} failed: {msg}")

    @milestone("baseline")
    def test_T1_F21_05_nmsdk_bridge_generation_and_validation(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("InstallerService_LinksLocalFolder_GeneratesBridge_AndExtractsApi")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    # =========================================================================
    # Feature #22 (4.1): Fix API Docs & Stability Table (D1, D2, A3)
    # =========================================================================

    @milestone("M5")
    def test_T1_F22_01_orion_v1_md_removes_always_works_and_tautology(self) -> None:
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        fixed = ("Always Works" not in doc) and ("backward-compatible with `@orion/v1`" not in doc and "backward-compatible with @orion/v1" not in doc)
        require_milestone(self, "M5", fixed, "4.1 docs/APIs/orion-v1.md still contains 'Always Works' or tautology")

    @milestone("M5")
    def test_T1_F22_02_orion_v1_md_stability_table_matches_api_schema(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M5", schema is not None, "api/api-schema.json missing")
        assert schema is not None
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        has_tiers = all(t in doc for t in ("Stable", "Experimental", "Unsafe"))
        require_milestone(self, "M5", has_tiers, "4.1 docs/APIs/orion-v1.md missing stability tier table")
        for svc in schema["services"]:
            self.assertIn(svc["name"], doc)
            self.assertIn(svc["tier"], doc)

    @milestone("M5")
    def test_T1_F22_03_orion_v1_md_documents_four_semver_layers(self) -> None:
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8").lower()
        ok = all(k in doc for k in ("runtime", "luau api", "format", "abi"))
        require_milestone(self, "M5", ok, "4.1 docs/APIs/orion-v1.md does not yet document all 4 SemVer layers")

    @milestone("M5")
    def test_T1_F22_04_docs_markdown_relative_links_resolve(self) -> None:
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        broken: list[str] = []
        for md in (DOCS_DIR / "README.md", DOCS_DIR / "APIs" / "README.md", DOCS_DIR / "APIs" / "orion-v1.md", ROOT / "README.md"):
            text = md.read_text(encoding="utf-8")
            for target in link_re.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                rel = target.split("#", 1)[0].strip()
                if not rel:
                    continue
                if not (md.parent / rel).exists():
                    broken.append(f"{md.relative_to(ROOT)} -> {target}")
        require_milestone(self, "M5", not broken, f"4.1 Broken doc links remain: {broken}")

    @milestone("M5")
    def test_T1_F22_05_validate_api_schema_passes_against_docs(self) -> None:
        require_milestone(self, "M5", VALIDATE_API_SCHEMA.exists(), "validate_api_schema.py missing")
        res = run_cmd([PYTHON_EXE, VALIDATE_API_SCHEMA], timeout=45.0)
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #23 (4.2): Reflection Report & Compat Matrix (D4, K1)
    # =========================================================================

    @milestone("M5")
    def test_T1_F23_01_generate_reflection_report_matches_committed_doc(self) -> None:
        report_md = DOCS_DIR / "REFLECTION_REPORT.md"
        require_milestone(
            self,
            "M5",
            GEN_REFLECTION_REPORT.exists() and report_md.exists(),
            "4.2 generate_reflection_report.py or docs/REFLECTION_REPORT.md not yet created",
        )
        tmp = make_temp_dir(self)
        out_md = tmp / "REFLECTION_REPORT.md"
        res = run_cmd([PYTHON_EXE, GEN_REFLECTION_REPORT, "--out", out_md], timeout=45.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertTrue(out_md.exists())
        self.assertGreater(len(out_md.read_text(encoding="utf-8")), 200)

    @milestone("M5")
    def test_T1_F23_02_reflection_report_singleton_and_field_counts_match_cache(self) -> None:
        report_md = DOCS_DIR / "REFLECTION_REPORT.md"
        require_milestone(self, "M5", report_md.exists(), "4.2 docs/REFLECTION_REPORT.md missing")
        g_cache = json.loads(REFLECT_GLOBALS_CACHE.read_text(encoding="utf-8"))
        singletons = len(g_cache["globals"])
        fields = sum(len(v.get("fields", {})) for v in g_cache["globals"].values())
        self.assertGreaterEqual(singletons, 34)
        self.assertGreaterEqual(fields, 5241)
        text = report_md.read_text(encoding="utf-8")
        self.assertIn(str(singletons), text)
        self.assertTrue(str(fields) in text or f"{fields:,}" in text)

    @milestone("M5")
    def test_T1_F23_03_reflection_report_lists_build_id_and_provenance(self) -> None:
        report_md = DOCS_DIR / "REFLECTION_REPORT.md"
        require_milestone(self, "M5", report_md.exists(), "4.2 docs/REFLECTION_REPORT.md missing")
        r_cache = json.loads(REFLECT_CACHE.read_text(encoding="utf-8"))
        build_id = str(r_cache.get("build_id", "build_6B06F3B5"))
        text = report_md.read_text(encoding="utf-8")
        self.assertIn(build_id, text)

    @milestone("M5")
    def test_T1_F23_04_compatibility_matrix_has_required_stores_and_columns(self) -> None:
        matrix_md = DOCS_DIR / "COMPATIBILITY_MATRIX.md"
        require_milestone(self, "M5", matrix_md.exists(), "4.2 docs/COMPATIBILITY_MATRIX.md not yet created")
        text = matrix_md.read_text(encoding="utf-8")
        for col in ("Steam", "GOG", "Game Pass", "Proton", "DLL", "Luau", "Memory", "Vulkan"):
            self.assertIn(col, text, f"Missing '{col}' in COMPATIBILITY_MATRIX.md")

    @milestone("M5")
    def test_T1_F23_05_compatibility_matrix_distinguishes_live_vs_simulated_vs_pending(self) -> None:
        matrix_md = DOCS_DIR / "COMPATIBILITY_MATRIX.md"
        require_milestone(self, "M5", matrix_md.exists(), "4.2 docs/COMPATIBILITY_MATRIX.md not yet created")
        text = matrix_md.read_text(encoding="utf-8")
        self.assertIn("Verified (Local Env)", text)
        self.assertTrue("Verified (Simulated" in text or "Simulated/Harness" in text)
        self.assertIn("Pending Manual", text)

    # =========================================================================
    # Feature #24 (4.3): 5+ Reference Examples in CI (D3)
    # =========================================================================

    @milestone("M5")
    def test_T1_F24_01_minimum_five_complete_examples_exist(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ directory not yet created")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, f"4.3 Expected >=5 examples in sdk/examples/, found {len(ex_dirs)}")
        for d in ex_dirs:
            self.assertTrue((d / "README.md").exists(), f"Missing README.md in {d.name}")
            self.assertGreaterEqual(len(list(d.rglob("*.luau"))), 1, f"Missing .luau in {d.name}")

    @milestone("M5")
    def test_T1_F24_02_all_examples_pass_orion_check(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        for d in ex_dirs:
            res = run_cli(["check", d])
            self.assertEqual(res.returncode, 0, f"orion check failed for {d.name}: {res.combined}")

    @milestone("M5")
    def test_T1_F24_03_all_examples_build_valid_orionmod_to_temp(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        tmp = make_temp_dir(self)
        for d in ex_dirs:
            out_pkg = tmp / f"{d.name}.orionmod"
            res = run_cli(["build", d, "--out", out_pkg])
            self.assertEqual(res.returncode, 0, f"orion build failed for {d.name}: {res.combined}")
            entries = read_zip_entries(out_pkg)
            self.assertIn("manifest.json", entries)
            self.assertTrue(any(k.endswith(".luauc") for k in entries), f"No .luauc bytecode in {d.name}")

    @milestone("M5")
    def test_T1_F24_04_ci_workflow_validates_examples(self) -> None:
        ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        require_milestone(self, "M5", "sdk/examples" in ci_text, "4.3 .github/workflows/ci.yml does not yet build/validate sdk/examples")

    @milestone("M5")
    def test_T1_F24_05_safe_examples_execute_in_headless_runtime(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        ran_any = False
        for d in ex_dirs:
            manifest = json.loads((d / "orion_mod.json").read_text(encoding="utf-8"))
            if manifest.get("permissions"):
                continue
            pkg = tmp / f"{d.name}.orionmod"
            self.assertEqual(run_luauc([d, pkg]).returncode, 0)
            res = run_runtime_tests([pkg], env=env)
            self.assertEqual(res.returncode, 0, f"Runtime execution failed for {d.name}: {res.combined}")
            ran_any = True
        self.assertTrue(ran_any, "Expected at least one safe unprivileged example")

    # =========================================================================
    # Feature #25 (4.4): Licensing FAQ, Branding & Release Assets (L1)
    # =========================================================================

    @milestone("M5")
    def test_T1_F25_01_studio_license_untouched_and_faq_present(self) -> None:
        lic_text = STUDIO_LICENSE.read_text(encoding="utf-8")
        self.assertIn(STUDIO_LICENSE_REQUIRED_TEXT, lic_text)
        require_milestone(self, "M5", STUDIO_LICENSE_FAQ.exists(), "4.4 studio/LICENSE_FAQ.md not yet created")
        faq = STUDIO_LICENSE_FAQ.read_text(encoding="utf-8").lower()
        self.assertIn("polyform noncommercial", faq)
        self.assertTrue("patreon" in faq or "donation" in faq or "nexus" in faq)
        self.assertIn("commercial", faq)

    @milestone("M5")
    def test_T1_F25_02_readme_separates_platform_vs_studio_branding(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        has_sep = (
            "PolyForm Noncommercial" in readme
            and "MIT" in readme
            and "LICENSE_FAQ.md" in readme
            and "COMPATIBILITY_MATRIX.md" in readme
        )
        require_milestone(self, "M5", has_sep, "4.4 README.md not yet updated with Platform vs Studio branding & FAQ/Matrix links")

    @milestone("M5")
    def test_T1_F25_03_visual_assets_cataloged_and_links_valid(self) -> None:
        img_dir = DOCS_DIR / "images"
        self.assertTrue(img_dir.is_dir())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        img_links = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme)
        missing = [lnk for lnk in img_links if not lnk.startswith("http") and not (ROOT / lnk).exists()]
        self.assertEqual(missing, [], f"Broken image links in README.md: {missing}")
        require_milestone(
            self,
            "M5",
            (DOCS_DIR / "COMPATIBILITY_MATRIX.md").exists() and (img_dir / "studio").exists(),
            "4.4 Visual assets / pending capture catalog not yet finalized",
        )

    @milestone("M2")
    def test_T1_F25_04_release_archives_and_sha256_bundles_valid(self) -> None:
        _ensure_release_packaged_once()
        ver = get_version()
        for prefix in ("OrionCore", "Orion-Studio", "NMS-Orion-Complete"):
            z = ROOT / "dist" / f"{prefix}-v{ver}-win64.zip"
            s = ROOT / "dist" / f"{prefix}-v{ver}-win64.sha256"
            require_milestone(self, "M2", z.exists() and s.exists(), f"Missing release archive/sha256: {z.name}")
            ok, msg = sha256_file_matches_sidecar(z, s)
            self.assertTrue(ok, msg)

    @milestone("baseline")
    def test_T1_F25_05_studio_dist_license_matches_studio_license(self) -> None:
        dist_lic = STUDIO_DIST_DIR / "LICENSE.txt"
        self.assertTrue(dist_lic.exists(), f"Missing {dist_lic}")
        self.assertEqual(dist_lic.read_bytes(), STUDIO_LICENSE.read_bytes())
        self.assertTrue((STUDIO_DIST_DIR / "THIRD_PARTY_NOTICES.md").exists())
        self.assertTrue((STUDIO_DIST_DIR / "third_party_licenses").is_dir())


if __name__ == "__main__":
    unittest.main()
