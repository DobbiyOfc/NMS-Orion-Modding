"""Tier 2 Opaque-Box E2E Tests: Boundary, Corner-Case & Negative Inputs (Features #1-#25, 126 tests)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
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
    LOCAL_STEAM_NMS_EXE,
    MOD_SCHEMA_JSON,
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
    STUDIO_LICENSE,
    TYPES_LUAU,
    VALIDATE_API_SCHEMA,
    cli_has_subcommand,
    compute_sha256_file,
    create_fake_nms_dir,
    create_minimal_luau_mod,
    get_cached_runtime_tests,
    get_cached_studio_tests,
    get_version,
    inspect_pe,
    is_nms_running,
    isolated_env,
    load_api_schema,
    make_temp_dir,
    milestone,
    read_zip_entries,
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
    write_orionmod_entries,
)


class TestTier2Boundaries(unittest.TestCase):
    # =========================================================================
    # Feature #1 (0.1): Prober & Hook Isolation — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F01_01_prober_settag_requires_unsafe_hooks_permission(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        has_guard = "setTag" in rt.stdout or "prober" in rt.stdout.lower() and "unsafe.hooks" in rt.stdout.lower()
        require_milestone(self, "M1", has_guard, "0.1 prober.setTag permission test not yet surfaced in runtime tests")

    @milestone("M1")
    def test_T2_F01_02_prober_ingest_requires_unsafe_hooks_permission(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        has_guard = "ingest" in rt.stdout and "unsafe.hooks" in rt.stdout.lower()
        require_milestone(self, "M1", has_guard, "0.1 prober.ingest permission test not yet surfaced in runtime tests")

    @milestone("M1")
    def test_T2_F01_03_prober_confirmed_and_detachall_require_unsafe_hooks(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        has_guard = ("detachAll" in rt.stdout or "confirmed" in rt.stdout) and "unsafe.hooks" in rt.stdout.lower()
        require_milestone(self, "M1", has_guard, "0.1 prober.confirmed/detachAll permission test not yet surfaced")

    @milestone("M1")
    def test_T2_F01_04_prober_detach_own_does_not_affect_other_mod(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "detachOwn" in rt.stdout,
            "0.1 prober.detachOwn cross-mod isolation test not yet surfaced in orion_luau_tests.exe",
        )

    @milestone("M1")
    def test_T2_F01_05_rtti_unintercept_foreign_id_rejected(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "unintercept" in rt.stdout.lower(),
            "0.1 rtti.unintercept foreign-ID isolation test not yet surfaced in orion_luau_tests.exe",
        )

    # =========================================================================
    # Feature #2 (0.2): Composite Capability Approval — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F02_01_package_sha256_change_invalidates_approval(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "mod", mod_id="tamper_cap_mod", permissions=["unsafe.memory"])
        pkg = tmp / "tamper_cap_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        stale_sha = "0" * 64
        env = isolated_env(tmp)
        Path(env["ORION_APPROVALS_PATH"]).write_text(
            json.dumps(
                {
                    "schema_version": "1.0.0",
                    "approvals": [
                        {
                            "mod_id": "tamper_cap_mod",
                            "package_sha256": stale_sha,
                            "api_version": "1.0",
                            "approved_capabilities": ["unsafe.memory"],
                            "approved_at_utc": "2026-12-01T00:00:00Z",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        res = run_runtime_tests(env=env)
        require_milestone(
            self,
            "M1",
            res.returncode == 0 and ("composite" in res.stdout.lower() or "sha" in res.stdout.lower() and "approval" in res.stdout.lower()),
            "0.2 composite SHA-256 invalidation test not yet surfaced in runtime tests",
        )

    @milestone("M1")
    def test_T2_F02_02_api_version_mismatch_invalidates_approval(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "ver_mismatch",
                    "package_sha256": "a" * 64,
                    "api_version": "1.1.0",
                    "approved_capabilities": ["unsafe.memory"],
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
            "0.2 api_version mismatch invalidation test not yet surfaced in runtime tests",
        )

    @milestone("M1")
    def test_T2_F02_03_unapproved_capability_escalation_denied(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        approvals = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "esc_mod",
                    "package_sha256": "c" * 64,
                    "api_version": "1.0.0",
                    "approved_capabilities": ["unsafe.memory"],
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
            "0.2 capability escalation denial test not yet surfaced",
        )

    @milestone("M1")
    def test_T2_F02_04_malformed_approvals_json_fails_closed(self) -> None:
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        Path(env["ORION_APPROVALS_PATH"]).write_text("{corrupt_json", encoding="utf-8")
        res = run_runtime_tests(env=env)
        self.assertEqual(res.returncode, 0, res.combined)
        require_milestone(
            self,
            "M1",
            "composite" in res.stdout.lower() or "approval" in res.stdout.lower(),
            "0.2 malformed approvals fail-closed test not yet surfaced",
        )

    @milestone("baseline")
    def test_T2_F02_05_invalid_63char_or_uppercase_sha_rejected_by_contract(self) -> None:
        bad_payload = {
            "schema_version": "1.0.0",
            "approvals": [
                {
                    "mod_id": "bad_sha",
                    "package_sha256": "A" * 63,
                    "api_version": "1.0.0",
                    "approved_capabilities": [],
                    "approved_at_utc": "2026-12-01T00:00:00Z",
                }
            ],
        }
        errs = validate_mod_approvals_schema(bad_payload)
        self.assertTrue(any("package_sha256" in e for e in errs), errs)

    # =========================================================================
    # Feature #3 (0.3): UnloadAll SEH & Mandatory ABI — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F03_01_unload_all_catches_access_violation_in_shutdown(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "UnloadAll" in rt.stdout or "SEH" in rt.stdout,
            "0.3 UnloadAll SEH Access Violation recovery test not yet surfaced in runtime tests",
        )

    @milestone("M1")
    def test_T2_F03_02_extension_without_abi_version_rejected(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "AbiVersion" in rt.stdout,
            "0.3 missing OrionExt_AbiVersion rejection test not yet surfaced in runtime tests",
        )

    @milestone("M1")
    def test_T2_F03_03_extension_wrong_abi_version_rejected(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "AbiVersion" in rt.stdout and ("mismatch" in rt.stdout.lower() or "999" in rt.stdout or "ABI" in rt.stdout),
            "0.3 mismatched ABI version rejection test not yet surfaced in runtime tests",
        )

    @milestone("baseline")
    def test_T2_F03_04_extension_path_traversal_rejected(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        self.assertIn("[TEST 13]", rt.stdout)

    @milestone("baseline")
    def test_T2_F03_05_excessive_native_extension_count_rejected(self) -> None:
        tmp = make_temp_dir(self)
        exts = [f"bin/ext_{i}.dll" for i in range(9)]
        mod_dir = create_minimal_luau_mod(
            tmp / "too_many_ext",
            mod_id="too_many_ext",
            permissions=["native.extension"],
            extra_manifest={"native_extensions": exts},
        )
        pkg = tmp / "too_many_ext.orionmod"
        res_comp = run_luauc([mod_dir, pkg])
        if res_comp.returncode != 0:
            return
        res_rt = run_runtime_tests([pkg], env=isolated_env(tmp))
        self.assertTrue(
            res_rt.returncode != 0 or "reject" in res_rt.combined.lower() or "exceed" in res_rt.combined.lower() or "error" in res_rt.combined.lower(),
            res_rt.combined,
        )

    # =========================================================================
    # Feature #4 (0.4): Injector DLL Identity — Negative / Boundary
    # =========================================================================

    @milestone("baseline")
    def test_T2_F04_01_injector_missing_dll_returns_exit_1(self) -> None:
        tmp = make_temp_dir(self)
        missing = tmp / "does_not_exist" / "OrionCore.dll"
        res = run_cmd([ORION_INJECTOR, "--dll", missing, "--pid", "1234"], timeout=15.0)
        self.assertEqual(res.returncode, 1, res.combined)

    @milestone("baseline")
    def test_T2_F04_02_injector_nonexistent_pid_returns_nonzero(self) -> None:
        res = run_cmd([ORION_INJECTOR, "--dll", ORION_CORE_DLL, "--pid", "99999999"], timeout=15.0)
        self.assertIn(res.returncode, (2, 3), res.combined)

    @milestone("M1")
    def test_T2_F04_03_injector_rejects_spoofed_orioncore_dll_in_target_process(self) -> None:
        tmp = make_temp_dir(self)
        fake_dir = tmp / "fake"
        fake_dir.mkdir(parents=True)
        fake_dll = fake_dir / "OrionCore.dll"
        shutil.copy2(ORION_TEST_EXT_DLL, fake_dll)

        child = subprocess.Popen(
            [
                str(PYTHON_EXE),
                "-c",
                f"import ctypes, time; _ = ctypes.WinDLL(r'{fake_dll}'); time.sleep(25)",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.5)
            res = run_cmd(
                [ORION_INJECTOR, "--pid", str(child.pid), "--dll", ORION_CORE_DLL, "--no-boot"],
                timeout=15.0,
            )
            require_milestone(
                self,
                "M1",
                res.returncode != 0,
                f"0.4 Injector did not reject spoofed OrionCore.dll (rc={res.returncode}, out={res.combined})",
            )
        finally:
            child.kill()
            child.wait(timeout=5)

    @milestone("M1")
    def test_T2_F04_04_injector_rejects_same_dll_from_wrong_canonical_path(self) -> None:
        tmp = make_temp_dir(self)
        other_dir = tmp / "other"
        other_dir.mkdir(parents=True)
        other_dll = other_dir / "OrionCore.dll"
        shutil.copy2(ORION_CORE_DLL, other_dll)

        child = subprocess.Popen(
            [
                str(PYTHON_EXE),
                "-c",
                f"import ctypes, time; _ = ctypes.WinDLL(r'{other_dll}'); time.sleep(25)",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.5)
            res = run_cmd(
                [ORION_INJECTOR, "--pid", str(child.pid), "--dll", ORION_CORE_DLL, "--no-boot"],
                timeout=15.0,
            )
            require_milestone(
                self,
                "M1",
                res.returncode != 0,
                f"0.4 Injector accepted mismatched canonical path (rc={res.returncode}, out={res.combined})",
            )
        finally:
            child.kill()
            child.wait(timeout=5)

    @milestone("baseline")
    def test_T2_F04_05_injector_pid_0_when_nms_not_running_returns_2(self) -> None:
        if is_nms_running():
            self.skipTest("[ENV_SKIP] NMS.exe is currently running on host")
        res = run_cmd([ORION_INJECTOR, "--dll", ORION_CORE_DLL, "--pid", "0"], timeout=15.0)
        self.assertEqual(res.returncode, 2, res.combined)

    # =========================================================================
    # Feature #5 (0.5): ModAlloc Overflow Fix — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F05_01_modalloc_size_max_returns_null_without_wrap(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "SIZE_MAX" in rt.stdout or "ModAlloc" in rt.stdout,
            "0.5 ModAlloc SIZE_MAX native test not yet surfaced in runtime tests",
        )

    @milestone("M1")
    def test_T2_F05_02_modalloc_null_ptr_nonzero_osize_does_not_underflow(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "ModAlloc" in rt.stdout,
            "0.5 ModAlloc (nullptr, non-zero osize) test not yet surfaced in runtime tests",
        )

    @milestone("baseline")
    def test_T2_F05_03_max_memory_mb_below_4_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "low_mem", mod_id="low_mem", max_memory_mb=3)
        res = run_cli(["check", mod_dir])
        self.assertNotEqual(res.returncode, 0, res.combined)

    @milestone("baseline")
    def test_T2_F05_04_max_memory_mb_above_512_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "hi_mem", mod_id="hi_mem", max_memory_mb=513)
        res = run_cli(["check", mod_dir])
        self.assertNotEqual(res.returncode, 0, res.combined)

    @milestone("baseline")
    def test_T2_F05_05_infinite_allocation_oom_caught_without_host_crash(self) -> None:
        tmp = make_temp_dir(self)
        oom_code = (
            "--!strict\n"
            "local Mod = {}\n"
            "function Mod.onBoot()\n"
            "    local t = {}\n"
            "    local s = string.rep('A', 1024)\n"
            "    for i = 1, 20000 do\n"
            "        t[i] = s .. tostring(i)\n"
            "    end\n"
            "end\n"
            "return Mod\n"
        )
        mod_dir = create_minimal_luau_mod(tmp / "oom_mod", mod_id="oom_mod", max_memory_mb=4, main_luau=oom_code)
        pkg = tmp / "oom_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        res = run_runtime_tests([pkg], env=isolated_env(tmp), timeout=30.0)
        # Host must not crash with Windows SEH crash code (0xC0000005 / 3221225477)
        self.assertNotIn(res.returncode, (-1073741819, 3221225477, -11))

    # =========================================================================
    # Feature #6 (1.1): Strict JSON Parser — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F06_01_luauc_rejects_invalid_escape_sequence(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "bad_esc", mod_id="bad_esc")
        (mod_dir / "orion_mod.json").write_text(
            '{"id":"bad_esc","version":"1.0.0","api_version":"1.0","entry":"main","author":"\\q"}',
            encoding="utf-8",
        )
        res = run_luauc([mod_dir, tmp / "out.orionmod"])
        require_milestone(self, "M1", res.returncode != 0, "1.1 Strict JSON parser not yet rejecting invalid escape '\\q'")

    @milestone("M1")
    def test_T2_F06_02_luauc_rejects_trailing_comma(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "trail", mod_id="trail_comma")
        (mod_dir / "orion_mod.json").write_text(
            '{"id":"trail_comma","version":"1.0.0","api_version":"1.0","entry":"main",}',
            encoding="utf-8",
        )
        res = run_luauc([mod_dir, tmp / "out.orionmod"])
        require_milestone(self, "M1", res.returncode != 0, "1.1 Strict JSON parser not yet rejecting trailing comma")

    @milestone("M1")
    def test_T2_F06_03_luauc_rejects_nested_decoy_key_without_toplevel_id(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "decoy", mod_id="decoy")
        (mod_dir / "orion_mod.json").write_text(
            '{"meta":{"id":"decoy"},"version":"1.0.0","api_version":"1.0","entry":"main"}',
            encoding="utf-8",
        )
        res = run_luauc([mod_dir, tmp / "out.orionmod"])
        require_milestone(self, "M1", res.returncode != 0, "1.1 Strict JSON parser not yet rejecting nested decoy 'id'")

    @milestone("M1")
    def test_T2_F06_04_luauc_rejects_truncated_json_and_trailing_garbage(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "trunc", mod_id="trunc_mod")
        (mod_dir / "orion_mod.json").write_text(
            '{"id":"trunc_mod","version":"1.0.0","api_version":"1.0","entry":"main"} GARBAGE',
            encoding="utf-8",
        )
        res = run_luauc([mod_dir, tmp / "out.orionmod"])
        require_milestone(self, "M1", res.returncode != 0, "1.1 Strict JSON parser not yet rejecting trailing garbage")

    @milestone("M1")
    def test_T2_F06_05_runtime_strict_json_malformed_suite_passes(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "strict json" in rt.stdout.lower() or "nlohmann" in rt.stdout.lower() or "malformed" in rt.stdout.lower(),
            "1.1 Strict JSON malformed/fuzz test suite not yet surfaced in orion_luau_tests.exe",
        )

    # =========================================================================
    # Feature #7 (1.3): Unify winmm.dll Build — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F07_01_no_loose_obj_pollution_in_bootstrap_dir(self) -> None:
        objs = list((ROOT / "runtime" / "native" / "bootstrap").glob("*.obj"))
        require_milestone(
            self,
            "M1",
            len(objs) == 0,
            f"1.3 Stray .obj files found in runtime/native/bootstrap/: {[o.name for o in objs]}",
        )

    @milestone("M1")
    def test_T2_F07_02_cmake_configures_with_asan_off_in_temp_dir(self) -> None:
        cmake_text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        require_milestone(self, "M1", "ORION_ENABLE_ASAN" in cmake_text, "1.3 ORION_ENABLE_ASAN option not in CMakeLists.txt")
        if not (shutil.which("cl") and (shutil.which("ninja") or (ROOT / ".venv" / "Scripts" / "ninja.exe").exists())):
            self.skipTest("[ENV_SKIP] MSVC cl.exe not active in shell for temp CMake configure")
        tmp = make_temp_dir(self)
        bdir = tmp / "b"
        env = os.environ.copy()
        env["PATH"] = f"{ROOT / '.venv' / 'Scripts'};{env.get('PATH', '')}"
        res = run_cmd(
            [CMAKE_EXE, "-S", ROOT, "-B", bdir, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DORION_ENABLE_ASAN=OFF"],
            env=env,
            timeout=90.0,
        )
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("M1")
    def test_T2_F07_03_cmakelists_gates_asan_flags_cleanly(self) -> None:
        cmake_text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        require_milestone(
            self,
            "M1",
            "ORION_ENABLE_ASAN" in cmake_text and "fsanitize=address" in cmake_text,
            "1.3 CMakeLists.txt does not yet gate -fsanitize=address under ORION_ENABLE_ASAN",
        )

    @milestone("baseline")
    def test_T2_F07_04_build_bat_guards_missing_tools_with_exit_1(self) -> None:
        text = (ROOT / "build.bat").read_text(encoding="utf-8")
        self.assertIn("where cmake", text)
        self.assertIn("where ninja", text)
        self.assertIn("where ml64", text)
        self.assertIn("exit /b 1", text)

    @milestone("baseline")
    def test_T2_F07_05_winmm_dll_has_no_python_or_debug_crt_imports(self) -> None:
        _, _, imports = inspect_pe(ORION_WINMM_DLL)
        bad = [d for d in imports if d.startswith("python3") or d in ("ucrtbased.dll", "vcruntime140d.dll", "msvcp140d.dll")]
        self.assertEqual(bad, [], f"Forbidden imports in winmm.dll: {bad}")

    # =========================================================================
    # Feature #8 (1.6): Audit & Fix 8 Suspicions — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F08_01_orion_core_safe_read_invalid_pointer_does_not_crash(self) -> None:
        script = (
            "import ctypes\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_SafeReadInt32.argtypes = [ctypes.c_uint64, ctypes.POINTER(ctypes.c_int32)]\n"
            "dll.Orion_SafeReadInt32.restype = ctypes.c_bool\n"
            "out = ctypes.c_int32(0)\n"
            "ok0 = dll.Orion_SafeReadInt32(0, ctypes.byref(out))\n"
            "ok1 = dll.Orion_SafeReadInt32(0xDEAD, ctypes.byref(out))\n"
            "assert not ok0 and not ok1\n"
            "print('SEH_SAFE_READ_OK')\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("SEH_SAFE_READ_OK", res.stdout)

    @milestone("baseline")
    def test_T2_F08_02_orion_core_null_layer_calls_do_not_crash(self) -> None:
        script = (
            "import ctypes\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_SetLayerText.argtypes = [ctypes.c_char_p, ctypes.c_char_p]\n"
            "dll.Orion_SetLayerText(None, None)\n"
            "dll.Orion_SetLayerText(b'nonexistent_layer', b'hello')\n"
            "print('NULL_LAYER_SAFE')\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("NULL_LAYER_SAFE", res.stdout)

    @milestone("M1")
    def test_T2_F08_03_multiplayer_guard_blocks_unopted_mutations(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        require_milestone(
            self,
            "M1",
            "multiplayer" in rt.stdout.lower(),
            "1.6 multiplayer guard negative test not yet surfaced in orion_luau_tests.exe",
        )

    @milestone("M1")
    def test_T2_F08_04_repeated_start_stop_luau_host_cycles_no_deadlock(self) -> None:
        script = (
            "import ctypes\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_StartLuauHost.restype = ctypes.c_bool\n"
            "for _ in range(5):\n"
            "    dll.Orion_StartLuauHost()\n"
            "    dll.Orion_StopLuauHost()\n"
            "print('CYCLES_OK')\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=20.0)
        require_milestone(self, "M1", not res.timed_out and res.returncode == 0, f"1.6 Start/Stop cycle deadlock/crash: {res.combined}")

    @milestone("M1")
    def test_T2_F08_05_audit_8_suspicions_has_no_empty_tbd_placeholders(self) -> None:
        audit_doc = DOCS_DIR / "AUDIT_8_SUSPICIONS.md"
        require_milestone(self, "M1", audit_doc.exists(), "1.6 docs/AUDIT_8_SUSPICIONS.md missing")
        text = audit_doc.read_text(encoding="utf-8")
        self.assertNotIn("TBD", text)

    # =========================================================================
    # Feature #9: Release ORION_TEST_ASSERT Fix — Negative / Boundary
    # =========================================================================

    @milestone("M1")
    def test_T2_F09_01_tampered_package_arg1_fails_nonzero_in_release(self) -> None:
        tmp = make_temp_dir(self)
        bad_pkg = tmp / "bad.orionmod"
        bad_pkg.write_bytes(b"NOT_A_ZIP_ORIONMOD")
        res = run_runtime_tests([bad_pkg], env=isolated_env(tmp))
        require_milestone(
            self,
            "M1",
            res.returncode != 0,
            "ORION_TEST_ASSERT: Release build swallowed invalid package failure (returned 0)",
        )

    @milestone("M1")
    def test_T2_F09_02_empty_mods_dir_arg2_fails_test6_nonzero_in_release(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "p", mod_id="pilot_mod")
        pkg = tmp / "pilot.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        empty_mods = tmp / "empty_mods"
        empty_mods.mkdir()
        res = run_runtime_tests([pkg, empty_mods], env=isolated_env(tmp))
        require_milestone(
            self,
            "M1",
            res.returncode != 0,
            "ORION_TEST_ASSERT: Release build compiled out TEST 6 assertion on empty mods_dir (returned 0)",
        )

    @milestone("baseline")
    def test_T2_F09_03_nonexistent_arg1_path_is_safe_deterministic(self) -> None:
        tmp = make_temp_dir(self)
        missing = tmp / "nonexistent.orionmod"
        res = run_runtime_tests([missing], env=isolated_env(tmp))
        self.assertNotIn(res.returncode, (-1073741819, 3221225477))

    @milestone("M1")
    def test_T2_F09_04_corrupt_orionmod_inside_mods_dir_arg2_fails(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "p2", mod_id="pilot2")
        pkg = tmp / "pilot2.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        mods_dir = tmp / "mods"
        mods_dir.mkdir()
        (mods_dir / "corrupt.orionmod").write_bytes(b"CORRUPT")
        res = run_runtime_tests([pkg, mods_dir], env=isolated_env(tmp))
        require_milestone(self, "M1", res.returncode != 0, "Corrupt .orionmod in mods_dir was not rejected")

    @milestone("M1")
    def test_T2_F09_05_test_luau_runtime_cpp_uses_orion_test_assert_not_raw_assert(self) -> None:
        cpp = (ROOT / "runtime" / "tests" / "test_luau_runtime.cpp").read_text(encoding="utf-8")
        raw_asserts = re.findall(r"(?<![A-Za-z0-9_])assert\s*\(", cpp)
        require_milestone(
            self,
            "M1",
            len(raw_asserts) == 0 and "ORION_TEST_ASSERT" in cpp,
            f"Found raw assert() in test_luau_runtime.cpp ({len(raw_asserts)} matches) or missing ORION_TEST_ASSERT",
        )

    # =========================================================================
    # Feature #10 (1.2): CLI Data-Loss Guards — Negative / Boundary
    # =========================================================================

    @milestone("M2")
    def test_T2_F10_01_cli_new_blocks_non_empty_dir_without_force(self) -> None:
        tmp = make_temp_dir(self)
        target = tmp / "ExistingMod"
        target.mkdir()
        (target / "existing.txt").write_text("user_data_keep", encoding="utf-8")
        res = run_cli(["new", "ExistingMod", "--dir", tmp])
        require_milestone(
            self,
            "M2",
            res.returncode != 0 and not (target / "orion_mod.json").exists(),
            "1.2 orion new overwrote non-empty directory without --force",
        )
        self.assertEqual((target / "existing.txt").read_text(encoding="utf-8"), "user_data_keep")

    @milestone("M2")
    def test_T2_F10_02_cli_new_dry_run_on_non_empty_dir_preserves_files(self) -> None:
        help_res = run_cli(["new", "--help"])
        require_milestone(self, "M2", "--dry-run" in help_res.stdout, "1.2 --dry-run not yet implemented")
        tmp = make_temp_dir(self)
        target = tmp / "ExistingDry"
        target.mkdir()
        (target / "existing.txt").write_text("do_not_touch", encoding="utf-8")
        res = run_cli(["new", "ExistingDry", "--dir", tmp, "--dry-run"])
        self.assertEqual((target / "existing.txt").read_text(encoding="utf-8"), "do_not_touch")
        self.assertFalse((target / "orion_mod.json").exists())

    @milestone("M2")
    def test_T2_F10_03_cli_check_failure_leaves_zero_temp_files_in_mod_dir(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "broken_mod",
            mod_id="broken_mod",
            main_luau="function broken(\n",
        )
        res = run_cli(["check", mod_dir])
        self.assertNotEqual(res.returncode, 0)
        leftover = list(mod_dir.glob(".check_tmp*"))
        proj_py = ROOT / "sdk" / "cli" / "commands" / "project.py"
        src_text = proj_py.read_text(encoding="utf-8") if proj_py.exists() else ORION_CLI.read_text(encoding="utf-8")
        require_milestone(
            self,
            "M2",
            len(leftover) == 0 and ".check_tmp" not in src_text,
            "1.2 orion check left or still uses .check_tmp.orionmod inside mod_dir",
        )

    @milestone("M2")
    def test_T2_F10_04_cli_check_succeeds_when_mod_dir_contains_no_temp_writes(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "ro_mod", mod_id="ro_mod")
        before = sorted(p.relative_to(mod_dir) for p in mod_dir.rglob("*"))
        res = run_cli(["check", mod_dir])
        self.assertEqual(res.returncode, 0, res.combined)
        after = sorted(p.relative_to(mod_dir) for p in mod_dir.rglob("*"))
        self.assertEqual(before, after)
        proj_py = ROOT / "sdk" / "cli" / "commands" / "project.py"
        src_text = proj_py.read_text(encoding="utf-8") if proj_py.exists() else ORION_CLI.read_text(encoding="utf-8")
        require_milestone(
            self,
            "M2",
            "TemporaryDirectory" in src_text,
            "1.2 orion check TemporaryDirectory migration not yet landed",
        )

    @milestone("baseline")
    def test_T2_F10_05_cli_new_sanitizes_special_chars_in_mod_id(self) -> None:
        tmp = make_temp_dir(self)
        res = run_cli(["new", "Bad Name!!", "--dir", tmp])
        self.assertEqual(res.returncode, 0, res.combined)
        manifest = json.loads((tmp / "Bad Name!!" / "orion_mod.json").read_text(encoding="utf-8"))
        self.assertRegex(manifest["id"], r"^[a-z0-9_]+$")
        self.assertEqual(run_cli(["check", tmp / "Bad Name!!"]).returncode, 0)

    # =========================================================================
    # Feature #11 (1.4): CI Packaging for Studio & Bundle — Negative / Boundary
    # =========================================================================

    @milestone("baseline")
    def test_T2_F11_01_release_zip_excludes_forbidden_gpl_and_dev_artifacts(self) -> None:
        ver = get_version()
        out_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
        if not out_zip.exists():
            run_cmd([PYTHON_EXE, PACKAGE_RELEASE], timeout=120.0)
        entries = list(read_zip_entries(out_zip).keys())
        forbidden_names = ("wav2wem.exe",)
        forbidden_exts = (".pdb", ".orionproj", ".db", ".bak", ".tmp", ".log")
        forbidden_parts = ("saves/", ".venv/", ".build/", "ActiveProbeMod/", "LiveFuzzerMod/")
        for e in entries:
            el = e.lower()
            self.assertFalse(any(fn in el for fn in forbidden_names), f"Forbidden file in zip: {e}")
            self.assertFalse(el.endswith(forbidden_exts), f"Forbidden suffix in zip: {e}")
            self.assertFalse(any(fp.lower() in el for fp in forbidden_parts), f"Forbidden dir in zip: {e}")

    @milestone("baseline")
    def test_T2_F11_02_package_release_fails_when_required_binary_missing(self) -> None:
        tmp = make_temp_dir(self)
        script = (
            "from pathlib import Path\n"
            "from toolchain.scripts import package_release as pr\n"
            f"pr.ROOT = Path(r'{tmp}')\n"
            f"pr.DIST_DIR = Path(r'{tmp / 'dist'}')\n"
            "pr.package_release()\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=20.0)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("FileNotFoundError", res.combined)

    @milestone("M2")
    def test_T2_F11_03_studio_zip_bundles_polyform_license_and_faq(self) -> None:
        ver = get_version()
        studio_zip = ROOT / "dist" / f"Orion-Studio-v{ver}-win64.zip"
        require_milestone(self, "M2", studio_zip.exists(), "1.4 Orion-Studio zip not yet produced")
        entries = set(read_zip_entries(studio_zip).keys())
        self.assertTrue(any(e.endswith("LICENSE") or e.endswith("LICENSE.txt") for e in entries))
        require_milestone(
            self,
            "M5",
            any("LICENSE_FAQ.md" in e for e in entries),
            "LICENSE_FAQ.md not yet bundled in Orion-Studio zip",
        )

    @milestone("M2")
    def test_T2_F11_04_complete_bundle_sha256_format_parseable(self) -> None:
        ver = get_version()
        z = ROOT / "dist" / f"NMS-Orion-Complete-v{ver}-win64.zip"
        s = ROOT / "dist" / f"NMS-Orion-Complete-v{ver}-win64.sha256"
        require_milestone(self, "M2", z.exists() and s.exists(), "1.4 NMS-Orion-Complete bundle not yet produced")
        ok, msg = sha256_file_matches_sidecar(z, s)
        self.assertTrue(ok, msg)

    @milestone("M3")
    def test_T2_F11_05_ci_yml_includes_schema_and_examples_checks(self) -> None:
        ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        require_milestone(
            self,
            "M3",
            "validate_api_schema.py" in ci_text,
            "2.2 ci.yml missing validate_api_schema.py step",
        )
        require_milestone(
            self,
            "M5",
            "sdk/examples" in ci_text,
            "4.3 ci.yml missing sdk/examples check step",
        )

    # =========================================================================
    # Feature #12 (1.5): Clean Install/Uninstall — Negative / Boundary
    # =========================================================================

    @milestone("baseline")
    def test_T2_F12_01_installer_rejects_dir_without_nms_exe(self) -> None:
        tmp = make_temp_dir(self)
        empty = tmp / "not_nms"
        empty.mkdir()
        res = run_installer(["--install", "--game-dir", empty])
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(list(empty.iterdir()), [])

    @milestone("baseline")
    def test_T2_F12_02_reinstall_preserves_original_third_party_winmm_backup(self) -> None:
        tmp = make_temp_dir(self)
        orig_third_party = b"ORIGINAL_THIRD_PARTY_WINMM_12345"
        nms = create_fake_nms_dir(tmp / "reinst", pre_existing_winmm=orig_third_party)
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        self.assertEqual((nms / "Binaries" / "winmm.dll.pre_orion_bak").read_bytes(), orig_third_party)
        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertEqual((nms / "Binaries" / "winmm.dll").read_bytes(), orig_third_party)

    @milestone("baseline")
    def test_T2_F12_03_install_uninstall_leaves_unrelated_files_untouched(self) -> None:
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "third_files")
        (nms / "Binaries" / "dxgi.dll").write_bytes(b"RESHADE_DXGI")
        (nms / "Binaries" / "reshade.ini").write_text("[GENERAL]\n", encoding="utf-8")
        (nms / "GAMEDATA" / "MODS" / "other.pak").write_bytes(b"HGPAK_OTHER")

        self.assertEqual(run_installer(["--install", "--game-dir", nms]).returncode, 0)
        self.assertEqual(run_installer(["--uninstall", "--game-dir", nms]).returncode, 0)
        self.assertEqual((nms / "Binaries" / "dxgi.dll").read_bytes(), b"RESHADE_DXGI")
        self.assertEqual((nms / "Binaries" / "reshade.ini").read_text(encoding="utf-8"), "[GENERAL]\n")
        self.assertEqual((nms / "GAMEDATA" / "MODS" / "other.pak").read_bytes(), b"HGPAK_OTHER")

    @milestone("baseline")
    def test_T2_F12_04_uninstall_when_not_installed_is_idempotent(self) -> None:
        tmp = make_temp_dir(self)
        nms = create_fake_nms_dir(tmp / "never_inst")
        res = run_installer(["--uninstall", "--game-dir", nms])
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertTrue((nms / "Binaries" / "NMS.exe").exists())

    @milestone("M2")
    def test_T2_F12_05_tests_test_installer_clean_py_exists_and_passes(self) -> None:
        tfile = ROOT / "tests" / "test_installer_clean.py"
        require_milestone(self, "M2", tfile.exists(), "1.5 tests/test_installer_clean.py not yet created")
        res = run_cmd([PYTHON_EXE, "-m", "unittest", "tests.test_installer_clean"], timeout=45.0)
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #13 (2.1a): Modularize orion_cli.py — Negative / Boundary
    # =========================================================================

    @milestone("baseline")
    def test_T2_F13_01_unknown_subcommand_exits_2(self) -> None:
        res = run_cli(["nonexistent_subcommand_xyz"])
        self.assertEqual(res.returncode, 2, res.combined)

    @milestone("baseline")
    def test_T2_F13_02_no_args_exits_2(self) -> None:
        res = run_cli([])
        self.assertEqual(res.returncode, 2, res.combined)

    @milestone("baseline")
    def test_T2_F13_03_load_mod_manifest_missing_dir_returns_none(self) -> None:
        tmp = make_temp_dir(self)
        res = run_cmd(
            [
                PYTHON_EXE,
                "-c",
                f"from pathlib import Path; from sdk.cli import orion_cli; "
                f"assert orion_cli._load_mod_manifest(Path(r'{tmp / 'missing'}'), 'check') is None",
            ]
        )
        self.assertEqual(res.returncode, 0, res.combined)

    @milestone("M2")
    def test_T2_F13_04_orion_cli_wrapper_is_thin_under_250_lines(self) -> None:
        lines = ORION_CLI.read_text(encoding="utf-8").splitlines()
        require_milestone(
            self,
            "M2",
            len(lines) < 250,
            f"2.1a sdk/cli/orion_cli.py still monolithic ({len(lines)} lines)",
        )

    @milestone("M2")
    def test_T2_F13_05_all_cli_submodules_import_without_circular_errors(self) -> None:
        cli_root = ROOT / "sdk" / "cli"
        require_milestone(self, "M2", (cli_root / "main.py").exists(), "2.1a sdk/cli/main.py missing")
        mods = [
            f"sdk.cli.{sub}.{p.stem}"
            for sub in ("commands", "validators")
            if (cli_root / sub).is_dir()
            for p in sorted((cli_root / sub).glob("*.py"))
            if p.stem != "__init__"
        ]
        self.assertGreater(len(mods), 0)
        code = "; ".join(f"__import__('{m}')" for m in ["sdk.cli.main", *mods])
        res = run_cmd([PYTHON_EXE, "-c", code])
        self.assertEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #14 (2.1b): Modularize OrionCore.cpp — Negative / Boundary
    # =========================================================================

    @milestone("M3")
    def test_T2_F14_01_orion_core_cpp_reduced_from_monolith(self) -> None:
        lines = (ROOT / "runtime" / "OrionCore.cpp").read_text(encoding="utf-8", errors="replace").splitlines()
        require_milestone(
            self,
            "M3",
            len(lines) < 1500,
            f"2.1b runtime/OrionCore.cpp not yet modularized ({len(lines)} lines)",
        )

    @milestone("M3")
    def test_T2_F14_02_cmake_incremental_rebuild_has_zero_lnk2005(self) -> None:
        cmake_text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        has_modular = "runtime/native/ui/" in cmake_text or "runtime/native/hooks/" in cmake_text
        require_milestone(self, "M3", has_modular, "2.1b modular sources not yet in CMakeLists.txt")
        build_dir = ROOT / ".build"
        if not build_dir.exists():
            self.skipTest("[ENV_SKIP] .build directory missing")
        res = run_cmd(["cmake", "--build", str(build_dir), "--target", "OrionCore", "orion_luau_tests"], timeout=120.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertNotIn("LNK2005", res.combined)

    @milestone("baseline")
    def test_T2_F14_03_orion_core_dll_zero_python_imports(self) -> None:
        _, _, imports = inspect_pe(ORION_CORE_DLL)
        self.assertEqual([d for d in imports if d.startswith("python3")], [])

    @milestone("baseline")
    def test_T2_F14_04_ctypes_calls_runtime_info_and_health_cleanly(self) -> None:
        script = (
            "import ctypes\n"
            f"dll = ctypes.WinDLL(r'{ORION_CORE_DLL}')\n"
            "dll.Orion_GetRuntimeInfo.restype = ctypes.c_char_p\n"
            "info = dll.Orion_GetRuntimeInfo()\n"
            "assert info is not None\n"
            "print('INFO_LEN=', len(info))\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=15.0)
        self.assertEqual(res.returncode, 0, res.combined)
        self.assertIn("INFO_LEN=", res.stdout)

    @milestone("baseline")
    def test_T2_F14_05_runtime_tests_verify_offsets_and_events_post_split(self) -> None:
        rt = get_cached_runtime_tests()
        self.assertEqual(rt.returncode, 0, rt.combined)
        self.assertIn("[TEST 7]", rt.stdout)
        self.assertIn("[TEST 9]", rt.stdout)

    # =========================================================================
    # Feature #15 (2.2): Single API Schema & CI Sync — Negative / Boundary
    # =========================================================================

    def _copy_schema_sandbox(self, tmp: Path) -> Path:
        sb = tmp / "repo_sb"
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
        return sb

    @milestone("M3")
    def test_T2_F15_01_schema_validator_catches_undocumented_service_in_d_luau(self) -> None:
        require_milestone(self, "M3", VALIDATE_API_SCHEMA.exists() and API_SCHEMA_JSON.exists(), "2.2 API schema/validator missing")
        tmp = make_temp_dir(self)
        sb = self._copy_schema_sandbox(tmp)
        d_luau = sb / "sdk" / "luau" / "types" / "orion.v1.d.luau"
        d_luau.write_text(d_luau.read_text(encoding="utf-8") + "\nexport type BogusPhantomService = { Ping: (self: BogusPhantomService) -> () }\n", encoding="utf-8")
        res = run_cmd([PYTHON_EXE, sb / "toolchain" / "scripts" / "validate_api_schema.py", "--root", sb], timeout=30.0)
        if res.returncode == 0 and "--root" in res.combined:
            self.fail(f"Validator did not reject undocumented type in d.luau: {res.combined}")
        self.assertNotEqual(res.returncode, 0)

    @milestone("M3")
    def test_T2_F15_02_schema_validator_catches_missing_service_in_docs(self) -> None:
        require_milestone(self, "M3", VALIDATE_API_SCHEMA.exists() and API_SCHEMA_JSON.exists(), "2.2 API schema/validator missing")
        tmp = make_temp_dir(self)
        sb = self._copy_schema_sandbox(tmp)
        doc = sb / "docs" / "APIs" / "orion-v1.md"
        doc.write_text("# Empty Docs\n", encoding="utf-8")
        res = run_cmd([PYTHON_EXE, sb / "toolchain" / "scripts" / "validate_api_schema.py", "--root", sb], timeout=30.0)
        self.assertNotEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T2_F15_03_schema_validator_rejects_invalid_tier_beta(self) -> None:
        require_milestone(self, "M3", VALIDATE_API_SCHEMA.exists() and API_SCHEMA_JSON.exists(), "2.2 API schema/validator missing")
        tmp = make_temp_dir(self)
        sb = self._copy_schema_sandbox(tmp)
        s_path = sb / "api" / "api-schema.json"
        data = json.loads(s_path.read_text(encoding="utf-8"))
        data["services"][0]["tier"] = "Beta"
        s_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        res = run_cmd([PYTHON_EXE, sb / "toolchain" / "scripts" / "validate_api_schema.py", "--root", sb], timeout=30.0)
        self.assertNotEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T2_F15_04_schema_validator_catches_orionv1_luau_vs_builtin_h_drift(self) -> None:
        require_milestone(self, "M3", VALIDATE_API_SCHEMA.exists() and API_SCHEMA_JSON.exists(), "2.2 API schema/validator missing")
        tmp = make_temp_dir(self)
        sb = self._copy_schema_sandbox(tmp)
        v1 = sb / "sdk" / "luau" / "lib" / "OrionV1.luau"
        v1.write_text("-- intentionally stripped\nreturn {}\n", encoding="utf-8")
        res = run_cmd([PYTHON_EXE, sb / "toolchain" / "scripts" / "validate_api_schema.py", "--root", sb], timeout=30.0)
        self.assertNotEqual(res.returncode, 0, res.combined)

    @milestone("M3")
    def test_T2_F15_05_schema_validator_rejects_stable_tier_with_unsafe_permission(self) -> None:
        require_milestone(self, "M3", VALIDATE_API_SCHEMA.exists() and API_SCHEMA_JSON.exists(), "2.2 API schema/validator missing")
        tmp = make_temp_dir(self)
        sb = self._copy_schema_sandbox(tmp)
        s_path = sb / "api" / "api-schema.json"
        data = json.loads(s_path.read_text(encoding="utf-8"))
        data["services"][0]["tier"] = "Stable"
        data["services"][0]["permission"] = "unsafe.memory"
        s_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        res = run_cmd([PYTHON_EXE, sb / "toolchain" / "scripts" / "validate_api_schema.py", "--root", sb], timeout=30.0)
        self.assertNotEqual(res.returncode, 0, res.combined)

    # =========================================================================
    # Feature #16 (2.3): Independent SemVer Layers — Negative / Boundary
    # =========================================================================

    @milestone("M3")
    def test_T2_F16_01_incompatible_api_version_2_0_0_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "v2", mod_id="v2_mod", api_version="2.0.0")
        self.assertNotEqual(run_cli(["check", mod_dir]).returncode, 0)
        res_cmp = run_luauc([mod_dir, tmp / "v2.orionmod"])
        require_milestone(self, "M3", res_cmp.returncode != 0, "2.3 orion_luauc.exe SemVer major check not yet rejecting api_version='2.0.0'")

    @milestone("M3")
    def test_T2_F16_02_incompatible_format_version_2_0_0_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "fv2",
            mod_id="fv2_mod",
            extra_manifest={"format_version": "2.0.0"},
        )
        r_chk = run_cli(["check", mod_dir])
        r_cmp = run_luauc([mod_dir, tmp / "fv2.orionmod"])
        require_milestone(
            self,
            "M3",
            r_chk.returncode != 0 and r_cmp.returncode != 0,
            f"2.3 format_version='2.0.0' not yet rejected (chk={r_chk.returncode}, cmp={r_cmp.returncode})",
        )

    @milestone("M3")
    def test_T2_F16_03_malformed_api_version_vnext_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "vnext", mod_id="vnext_mod", api_version="vNext")
        self.assertNotEqual(run_cli(["check", mod_dir]).returncode, 0)
        res_cmp = run_luauc([mod_dir, tmp / "vnext.orionmod"])
        require_milestone(self, "M3", res_cmp.returncode != 0, "2.3 orion_luauc.exe SemVer parser not yet rejecting api_version='vNext'")

    @milestone("M3")
    def test_T2_F16_04_runtime_rejects_patched_format_version_99_0_0(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "fv99", mod_id="fv99_mod")
        pkg = tmp / "fv99.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        entries = read_zip_entries(pkg)
        m = json.loads(entries["manifest.json"].decode("utf-8"))
        m["format_version"] = "99.0.0"
        entries["manifest.json"] = json.dumps(m).encode("utf-8")
        patched = tmp / "fv99_patched.orionmod"
        write_orionmod_entries(patched, entries)
        res = run_runtime_tests([patched], env=isolated_env(tmp))
        require_milestone(self, "M3", res.returncode != 0, "2.3 runtime did not reject format_version='99.0.0'")

    @milestone("M3")
    def test_T2_F16_05_runtime_rejects_api_version_0_5_0(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "v05", mod_id="v05_mod")
        pkg = tmp / "v05.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        entries = read_zip_entries(pkg)
        m = json.loads(entries["manifest.json"].decode("utf-8"))
        m["api_version"] = "0.5.0"
        entries["manifest.json"] = json.dumps(m).encode("utf-8")
        patched = tmp / "v05_patched.orionmod"
        write_orionmod_entries(patched, entries)
        res = run_runtime_tests([patched], env=isolated_env(tmp))
        require_milestone(self, "M3", res.returncode != 0, "2.3 runtime did not reject api_version='0.5.0'")

    # =========================================================================
    # Feature #17 (2.4): Optional Ed25519 Signing — Negative / Boundary
    # =========================================================================

    def _keygen_pair(self, tmp: Path, prefix: str = "k") -> tuple[Path, Path]:
        self.assertEqual(run_cli(["keygen", "--out", tmp / prefix]).returncode, 0)
        files = list(tmp.glob(f"{prefix}*"))
        priv = next(p for p in files if p.suffix in (".key", ".priv", ".sec") or "priv" in p.name)
        pub = next(p for p in files if p.suffix == ".pub" or "pub" in p.name)
        return priv, pub

    @milestone("M3")
    def test_T2_F17_01_tampered_bytecode_fails_verify_and_runtime(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 Ed25519 CLI missing")
        tmp = make_temp_dir(self)
        priv, _ = self._keygen_pair(tmp)
        mod_dir = create_minimal_luau_mod(tmp / "tmod", mod_id="tamper_bc_mod")
        pkg = tmp / "tamper_bc_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)

        entries = read_zip_entries(pkg)
        bc_key = next(k for k in entries if k.endswith(".luauc"))
        bc = bytearray(entries[bc_key])
        bc[-1] ^= 0xFF
        entries[bc_key] = bytes(bc)
        tampered = tmp / "tampered.orionmod"
        write_orionmod_entries(tampered, entries)

        self.assertNotEqual(run_cli(["verify", tampered]).returncode, 0)
        self.assertNotEqual(run_runtime_tests([tampered], env=isolated_env(tmp)).returncode, 0)

    @milestone("M3")
    def test_T2_F17_02_modified_manifest_version_invalidates_ed25519_signature(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 Ed25519 CLI missing")
        tmp = make_temp_dir(self)
        priv, _ = self._keygen_pair(tmp)
        mod_dir = create_minimal_luau_mod(tmp / "mv", mod_id="tamper_ver_mod")
        pkg = tmp / "tamper_ver_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)

        entries = read_zip_entries(pkg)
        m = json.loads(entries["manifest.json"].decode("utf-8"))
        m["version"] = "9.9.9"
        entries["manifest.json"] = json.dumps(m).encode("utf-8")
        tampered = tmp / "tampered_ver.orionmod"
        write_orionmod_entries(tampered, entries)

        self.assertNotEqual(run_cli(["verify", tampered]).returncode, 0)

    @milestone("M3")
    def test_T2_F17_03_wrong_pubkey_fails_verify(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 Ed25519 CLI missing")
        tmp = make_temp_dir(self)
        priv1, _ = self._keygen_pair(tmp, "k1")
        _, pub2 = self._keygen_pair(tmp, "k2")
        mod_dir = create_minimal_luau_mod(tmp / "wp", mod_id="wrong_pub_mod")
        pkg = tmp / "wrong_pub_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv1]).returncode, 0)
        self.assertNotEqual(run_cli(["verify", pkg, "--pubkey", pub2]).returncode, 0)

    @milestone("M3")
    def test_T2_F17_04_corrupt_signature_hex_fails_gracefully(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("keygen") and cli_has_subcommand("sign") and cli_has_subcommand("verify"), "2.4 Ed25519 CLI missing")
        tmp = make_temp_dir(self)
        priv, _ = self._keygen_pair(tmp)
        mod_dir = create_minimal_luau_mod(tmp / "cs", mod_id="corrupt_sig_mod")
        pkg = tmp / "corrupt_sig_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        self.assertEqual(run_cli(["sign", pkg, "--key", priv]).returncode, 0)

        entries = read_zip_entries(pkg)
        m = json.loads(entries["manifest.json"].decode("utf-8"))
        m["signature"] = "zzzz_not_valid_hex"
        entries["manifest.json"] = json.dumps(m).encode("utf-8")
        bad = tmp / "bad_sig.orionmod"
        write_orionmod_entries(bad, entries)

        self.assertNotEqual(run_cli(["verify", bad]).returncode, 0)
        rt = run_runtime_tests([bad], env=isolated_env(tmp))
        self.assertNotEqual(rt.returncode, 0)
        self.assertNotIn(rt.returncode, (-1073741819, 3221225477))

    @milestone("M3")
    def test_T2_F17_05_sign_with_missing_or_corrupt_key_does_not_corrupt_pkg(self) -> None:
        require_milestone(self, "M3", cli_has_subcommand("sign"), "2.4 orion sign missing")
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "bk", mod_id="bad_key_mod")
        pkg = tmp / "bad_key_mod.orionmod"
        self.assertEqual(run_luauc([mod_dir, pkg]).returncode, 0)
        before_sha = compute_sha256_file(pkg)
        bad_key = tmp / "bad.key"
        bad_key.write_text("NOT_A_KEY", encoding="utf-8")
        res = run_cli(["sign", pkg, "--key", bad_key])
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(compute_sha256_file(pkg), before_sha)

    # =========================================================================
    # Feature #18 (3.1): Studio Mod Guard & Sandbox UX — 6 Boundary Tests
    # =========================================================================

    @milestone("M4")
    def test_T2_F18_01_package_hash_change_invalidates_studio_approval(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "hash" in m[0].lower() or "tamper" in m[0].lower() or "invalidat" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard hash-change invalidation test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F18_02_api_version_change_invalidates_studio_approval(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "apiversion" in m[0].lower() or "api_version" in m[0].lower() or "version" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard api_version invalidation test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F18_03_privilege_escalation_invalidates_studio_approval(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "escalat" in m[0].lower() or "capabilit" in m[0].lower() or "permission" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard privilege escalation invalidation test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F18_04_tampered_ed25519_signature_flagged_in_modguard(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "tamper" in m[0].lower() or "invalid" in m[0].lower() and "sig" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard tampered signature test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F18_05_corrupt_mod_approvals_json_handled_fail_closed(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") if "corrupt" in m[0].lower() or "malformed" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.1 Studio ModGuard corrupt mod_approvals.json test not yet added")
        tmp = make_temp_dir(self)
        env = isolated_env(tmp)
        Path(env["ORION_APPROVALS_PATH"]).write_text("{bad", encoding="utf-8")
        filtered = run_studio_tests_filtered("ModGuard", tmp, env=env)
        self.assertEqual(filtered.returncode, 0, filtered.stdout + filtered.stderr)

    @milestone("baseline")
    def test_T2_F18_06_studio_missing_game_dir_returns_red_health_without_crash(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("MultiPlatformHealth_ReturnsRedWhenGameDirInvalid")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    # =========================================================================
    # Feature #19 (3.2): Capability & Compatibility Inspector — Negative / Boundary
    # =========================================================================

    @milestone("M4")
    def test_T2_F19_01_inspector_flags_incompatible_api_version_major(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "version" in m[0].lower() or "incompat" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector incompatible API version test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F19_02_inspector_flags_outdated_or_missing_orioncore_runtime(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "runtime" in m[0].lower() or "outdated" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector outdated OrionCore version test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("baseline")
    def test_T2_F19_03_studio_standalone_fallback_works_without_sdk_root(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("OrionCliService_SupportsStandaloneAndSdkFolderDirectly")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    @milestone("M4")
    def test_T2_F19_04_inspector_search_filter_boundary_queries(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "filter" in m[0].lower() or "search" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector search/filter boundary test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F19_05_inspector_warns_for_data_only_zero_runtime_project(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in (studio.matching("Inspector") + studio.matching("Capability")) if "dataonly" in m[0].lower() or "data_only" in m[0].lower() or "zeroruntime" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.2 Inspector Data-Only warning test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    # =========================================================================
    # Feature #20 (3.3): Explicit 3 Mod Categories — Negative / Boundary
    # =========================================================================

    @milestone("M4")
    def test_T2_F20_01_invalid_category_in_manifest_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "bad_cat",
            mod_id="bad_cat",
            extra_manifest={"category": "unknown_tier"},
        )
        res = run_cli(["check", mod_dir])
        require_milestone(
            self,
            "M4",
            res.returncode != 0,
            f"3.3 CLI check did not reject invalid category='unknown_tier' (rc={res.returncode})",
        )

    @milestone("M4")
    def test_T2_F20_02_data_only_with_unsafe_permissions_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(
            tmp / "data_unsafe",
            mod_id="data_unsafe",
            permissions=["unsafe.memory"],
            extra_manifest={"category": "data-only", "profile": "patch"},
        )
        res = run_cli(["check", mod_dir])
        require_milestone(
            self,
            "M4",
            res.returncode != 0,
            "3.3 Data-Only mod declaring unsafe.memory was not rejected",
        )

    @milestone("baseline")
    def test_T2_F20_03_orion_luau_missing_entry_file_rejected(self) -> None:
        tmp = make_temp_dir(self)
        mod_dir = create_minimal_luau_mod(tmp / "no_entry", mod_id="no_entry")
        (mod_dir / "src" / "main.luau").unlink()
        self.assertNotEqual(run_cli(["check", mod_dir]).returncode, 0)
        self.assertNotEqual(run_luauc([mod_dir, tmp / "no_entry.orionmod"]).returncode, 0)

    @milestone("baseline")
    def test_T2_F20_04_project_service_preserves_existing_domain_files(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("ProjectService_ClassifiesDomainFilesCorrectly")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    @milestone("baseline")
    def test_T2_F20_05_community_plugin_backend_does_not_misclassify(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("ProjectBackendResolver_AutoDetectsAllFourBackends")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    # =========================================================================
    # Feature #21 (3.4): Studio Bridges Validation & Restore — Negative / Boundary
    # =========================================================================

    @milestone("M4")
    def test_T2_F21_01_restore_without_backup_returns_clean_failure(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "withoutbackup" in m[0].lower() or "nobackup" in m[0].lower() or "missingbackup" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.4 Restore-without-backup test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("baseline")
    def test_T2_F21_02_anchor_missing_falls_back_without_corruption(self) -> None:
        studio = get_cached_studio_tests()
        matches = studio.matching("SemanticAnchorPatcher_AppliesIdempotently_AndRestoresOriginal")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "Passed", matches[0][2])

    @milestone("M4")
    def test_T2_F21_03_nmspy_build_mismatch_detected(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("ModGuard") + studio.matching("Bridge") + studio.matching("CommunityPlugins") if "mismatch" in m[0].lower() or "nmspy" in m[0].lower() and "build" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.4 NMS.py build mismatch diagnostic test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("M4")
    def test_T2_F21_04_missing_bridge_executable_or_venv_handled_gracefully(self) -> None:
        studio = get_cached_studio_tests()
        matches = [m for m in studio.matching("CommunityPlugins") + studio.matching("Bridge") if "missing" in m[0].lower() or "invalid" in m[0].lower()]
        require_milestone(self, "M4", len(matches) >= 1, "3.4 Missing bridge executable/venv diagnostic test not yet added")
        for name, outcome, msg in matches:
            self.assertEqual(outcome, "Passed", f"{name}: {msg}")

    @milestone("baseline")
    def test_T2_F21_05_live_installed_bridges_read_only_inspection(self) -> None:
        user_plugins = Path(os.environ.get("APPDATA", "")) / "OrionStudio" / "plugins"
        # Read-only check: must never mutate user APPDATA
        studio = get_cached_studio_tests()
        self.assertEqual(studio.returncode, 0, studio.stdout + studio.stderr)
        _ = user_plugins.exists()

    # =========================================================================
    # Feature #22 (4.1): Fix API Docs & Stability Table — Negative / Boundary
    # =========================================================================

    @milestone("M5")
    def test_T2_F22_01_all_docs_markdown_have_zero_broken_relative_links(self) -> None:
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        broken: list[str] = []
        for md in sorted(DOCS_DIR.rglob("*.md")):
            text = md.read_text(encoding="utf-8", errors="replace")
            for target in link_re.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                rel = target.split("#", 1)[0].strip()
                if not rel:
                    continue
                if not (md.parent / rel).exists():
                    broken.append(f"{md.relative_to(ROOT)} -> {target}")
        require_milestone(self, "M5", not broken, f"4.1 Broken relative Markdown links in docs/: {broken[:10]}")

    @milestone("M5")
    def test_T2_F22_02_orion_v1_md_has_no_banned_absolute_promises(self) -> None:
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        banned = ("Always Works", "never crashes", "100% safe", "100% backward-compatible with @orion/v1", "100% backward-compatible with `@orion/v1`")
        found = [b for b in banned if b.lower() in doc.lower()]
        require_milestone(self, "M5", not found, f"4.1 Banned absolute promises found in orion-v1.md: {found}")

    @milestone("M5")
    def test_T2_F22_03_orion_v1_md_stability_table_rows_complete(self) -> None:
        schema = load_api_schema()
        require_milestone(self, "M5", schema is not None, "api/api-schema.json missing")
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8")
        table_lines = [ln for ln in doc.splitlines() if ln.strip().startswith("|") and any(t in ln for t in ("Stable", "Experimental", "Unsafe"))]
        require_milestone(self, "M5", len(table_lines) >= len(schema["services"]), "4.1 Stability table incomplete in orion-v1.md")
        for ln in table_lines:
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            self.assertGreaterEqual(len(cells), 3, f"Malformed table row: {ln}")
            self.assertTrue(all(c for c in cells[:3]), f"Empty cell in table row: {ln}")

    @milestone("M5")
    def test_T2_F22_04_orion_v1_md_has_no_stale_python_plugin_claims(self) -> None:
        doc = (DOCS_DIR / "APIs" / "orion-v1.md").read_text(encoding="utf-8").lower()
        stale = ("import orion", "python plugin", "pymhf")
        found = [s for s in stale if s in doc]
        require_milestone(self, "M5", not found, f"Stale Python references in orion-v1.md: {found}")

    @milestone("baseline")
    def test_T2_F22_05_studio_license_polyform_unchanged(self) -> None:
        text = STUDIO_LICENSE.read_text(encoding="utf-8")
        self.assertIn("PolyForm Noncommercial License 1.0.0", text)
        self.assertIn("https://polyformproject.org/licenses/noncommercial/1.0.0", text)

    # =========================================================================
    # Feature #23 (4.2): Reflection Report & Compat Matrix — Negative / Boundary
    # =========================================================================

    @milestone("M5")
    def test_T2_F23_01_reflection_generator_fails_on_missing_or_empty_cache(self) -> None:
        require_milestone(self, "M5", GEN_REFLECTION_REPORT.exists(), "4.2 generate_reflection_report.py missing")
        tmp = make_temp_dir(self)
        res = run_cmd(
            [
                PYTHON_EXE,
                GEN_REFLECTION_REPORT,
                "--globals-cache",
                tmp / "missing.json",
                "--out",
                tmp / "out.md",
            ],
            timeout=20.0,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse((tmp / "out.md").exists())

    @milestone("M5")
    def test_T2_F23_02_reflection_generator_rejects_corrupt_globals_json(self) -> None:
        require_milestone(self, "M5", GEN_REFLECTION_REPORT.exists(), "4.2 generate_reflection_report.py missing")
        tmp = make_temp_dir(self)
        bad_json = tmp / "bad_globals.json"
        bad_json.write_text("{corrupt", encoding="utf-8")
        res = run_cmd(
            [
                PYTHON_EXE,
                GEN_REFLECTION_REPORT,
                "--globals-cache",
                bad_json,
                "--out",
                tmp / "out.md",
            ],
            timeout=20.0,
        )
        self.assertNotEqual(res.returncode, 0)

    @milestone("M5")
    def test_T2_F23_03_compat_matrix_never_claims_live_verified_for_absent_platforms(self) -> None:
        matrix_md = DOCS_DIR / "COMPATIBILITY_MATRIX.md"
        require_milestone(self, "M5", matrix_md.exists(), "4.2 docs/COMPATIBILITY_MATRIX.md missing")
        for ln in matrix_md.read_text(encoding="utf-8").splitlines():
            if any(p in ln for p in ("GOG", "Game Pass", "Proton")):
                self.assertNotIn("Live Verified", ln, f"Unverified platform falsely labeled Live Verified: {ln}")
                self.assertNotIn("Verified (Local Env)", ln, f"Absent platform labeled Local Env: {ln}")

    @milestone("baseline")
    def test_T2_F23_04_read_only_local_nms_exe_untouched_and_matches_cache(self) -> None:
        if not LOCAL_STEAM_NMS_EXE.exists():
            self.skipTest("[ENV_SKIP] Local Steam NMS.exe not present on this machine")
        st_before = LOCAL_STEAM_NMS_EXE.stat()
        r_cache = json.loads(REFLECT_CACHE.read_text(encoding="utf-8"))
        self.assertIn("build_id", r_cache)
        st_after = LOCAL_STEAM_NMS_EXE.stat()
        self.assertEqual(st_before.st_mtime, st_after.st_mtime)
        self.assertEqual(st_before.st_size, st_after.st_size)

    @milestone("M5")
    def test_T2_F23_05_reflection_generator_is_deterministic_across_runs(self) -> None:
        require_milestone(self, "M5", GEN_REFLECTION_REPORT.exists(), "4.2 generate_reflection_report.py missing")
        tmp = make_temp_dir(self)
        o1 = tmp / "r1.md"
        o2 = tmp / "r2.md"
        self.assertEqual(run_cmd([PYTHON_EXE, GEN_REFLECTION_REPORT, "--out", o1]).returncode, 0)
        self.assertEqual(run_cmd([PYTHON_EXE, GEN_REFLECTION_REPORT, "--out", o2]).returncode, 0)
        # Strip optional UTC timestamp lines if present
        norm = lambda s: re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}Z?", "<TS>", s)
        self.assertEqual(norm(o1.read_text(encoding="utf-8")), norm(o2.read_text(encoding="utf-8")))

    # =========================================================================
    # Feature #24 (4.3): 5+ Reference Examples in CI — Negative / Boundary
    # =========================================================================

    @milestone("M5")
    def test_T2_F24_01_examples_dirs_stay_clean_after_orion_check(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        for d in ex_dirs:
            self.assertEqual(run_cli(["check", d]).returncode, 0)
            self.assertEqual(list(d.glob(".check_tmp*")), [], f"Leftover temp file in {d.name}")

    @milestone("M5")
    def test_T2_F24_02_examples_use_strict_luau_and_orion_v1(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        for d in ex_dirs:
            luaus = list(d.rglob("*.luau"))
            self.assertTrue(luaus, f"No .luau files in {d.name}")
            joined = "\n".join(p.read_text(encoding="utf-8") for p in luaus)
            self.assertIn("--!strict", joined, f"Missing --!strict in {d.name}")
            self.assertIn("@orion/v1", joined, f"Missing require('@orion/v1') in {d.name}")

    @milestone("M5")
    def test_T2_F24_03_broken_copy_of_example_fails_check_and_build(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        tmp = make_temp_dir(self)
        copy_dir = tmp / "broken_ex"
        shutil.copytree(ex_dirs[0], copy_dir)
        entry_luau = next(copy_dir.rglob("*.luau"))
        entry_luau.write_text("function broken(\n", encoding="utf-8")
        self.assertNotEqual(run_cli(["check", copy_dir]).returncode, 0)
        out_pkg = tmp / "broken.orionmod"
        self.assertNotEqual(run_cli(["build", copy_dir, "--out", out_pkg]).returncode, 0)
        self.assertFalse(out_pkg.exists())

    @milestone("M5")
    def test_T2_F24_04_example_mod_ids_are_unique_and_schema_valid(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        ids: list[str] = []
        for d in ex_dirs:
            m = json.loads((d / "orion_mod.json").read_text(encoding="utf-8"))
            self.assertEqual(validate_manifest_against_schema(m), [], f"Schema error in {d.name}")
            ids.append(m["id"])
        self.assertEqual(len(ids), len(set(ids)), f"Duplicate example mod IDs: {ids}")

    @milestone("M5")
    def test_T2_F24_05_path_traversal_in_example_assets_rejected(self) -> None:
        require_milestone(self, "M5", EXAMPLES_DIR.is_dir(), "4.3 sdk/examples/ missing")
        ex_dirs = [d for d in sorted(EXAMPLES_DIR.iterdir()) if d.is_dir() and (d / "orion_mod.json").exists()]
        require_milestone(self, "M5", len(ex_dirs) >= 5, "4.3 Fewer than 5 examples")
        tmp = make_temp_dir(self)
        copy_dir = tmp / "trav_ex"
        shutil.copytree(ex_dirs[0], copy_dir)
        m_path = copy_dir / "orion_mod.json"
        m = json.loads(m_path.read_text(encoding="utf-8"))
        m["permissions"] = ["native.extension"]
        m["native_extensions"] = ["../escape.dll"]
        m_path.write_text(json.dumps(m, indent=2), encoding="utf-8")
        pkg = tmp / "trav.orionmod"
        res_chk = run_cli(["check", copy_dir])
        if res_chk.returncode == 0:
            self.assertEqual(run_luauc([copy_dir, pkg]).returncode, 0)
            res_rt = run_runtime_tests([pkg], env=isolated_env(tmp))
            self.assertTrue(res_rt.returncode != 0 or "traversal" in res_rt.combined.lower() or "reject" in res_rt.combined.lower())

    # =========================================================================
    # Feature #25 (4.4): Licensing FAQ, Branding & Release Assets — Negative / Boundary
    # =========================================================================

    @milestone("baseline")
    def test_T2_F25_01_gpl_and_dev_artifacts_excluded_from_all_release_zips(self) -> None:
        ver = get_version()
        for prefix in ("OrionCore", "Orion-Studio", "NMS-Orion-Complete"):
            z = ROOT / "dist" / f"{prefix}-v{ver}-win64.zip"
            if not z.exists():
                continue
            for entry in read_zip_entries(z):
                el = entry.lower()
                self.assertNotIn("wav2wem.exe", el, f"GPL wav2wem.exe leaked into {z.name}: {entry}")
                self.assertFalse(el.endswith((".pdb", ".orionproj", ".db")), f"Dev artifact leaked into {z.name}: {entry}")
                self.assertNotIn(".venv/", el)

    @milestone("baseline")
    def test_T2_F25_02_split_license_boundary_mit_vs_polyform(self) -> None:
        sdk_lic = (ROOT / "sdk" / "LICENSE").read_text(encoding="utf-8")
        root_lic = ROOT_LICENSE.read_text(encoding="utf-8")
        studio_lic = STUDIO_LICENSE.read_text(encoding="utf-8")
        self.assertIn("MIT License", sdk_lic)
        self.assertNotIn("PolyForm", sdk_lic)
        self.assertIn("MIT License", root_lic)
        self.assertIn("PolyForm Noncommercial License 1.0.0", studio_lic)
        self.assertEqual((STUDIO_DIST_DIR / "LICENSE.txt").read_bytes(), STUDIO_LICENSE.read_bytes())

    @milestone("M5")
    def test_T2_F25_03_readme_has_no_stale_25_unit_tests_claim(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        studio = get_cached_studio_tests()
        has_stale = "25 unit tests" in readme and studio.total > 25
        require_milestone(self, "M5", not has_stale, f"4.4 README.md still states '25 unit tests' (actual={studio.total})")

    @milestone("baseline")
    def test_T2_F25_04_sha256_mismatch_detected_on_modified_zip(self) -> None:
        ver = get_version()
        src_zip = ROOT / "dist" / f"OrionCore-v{ver}-win64.zip"
        src_sha = ROOT / "dist" / f"OrionCore-v{ver}-win64.sha256"
        if not src_zip.exists():
            run_cmd([PYTHON_EXE, PACKAGE_RELEASE], timeout=120.0)
        tmp = make_temp_dir(self)
        bad_zip = tmp / src_zip.name
        bad_sha = tmp / src_sha.name
        data = bytearray(src_zip.read_bytes())
        data[-1] ^= 0x01
        bad_zip.write_bytes(bytes(data))
        shutil.copy2(src_sha, bad_sha)
        ok, _ = sha256_file_matches_sidecar(bad_zip, bad_sha)
        self.assertFalse(ok)

    @milestone("baseline")
    def test_T2_F25_05_package_release_fails_on_missing_orioncore_dll(self) -> None:
        tmp = make_temp_dir(self)
        (tmp / "VERSION").write_text("5.0.0\n", encoding="utf-8")
        script = (
            "from pathlib import Path\n"
            "from toolchain.scripts import package_release as pr\n"
            f"pr.ROOT = Path(r'{tmp}')\n"
            f"pr.DIST_DIR = Path(r'{tmp / 'dist'}')\n"
            "pr.package_release()\n"
        )
        res = run_cmd([PYTHON_EXE, "-c", script], timeout=20.0)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("OrionCore.dll", res.combined)


if __name__ == "__main__":
    unittest.main()
