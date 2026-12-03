"""Shared opaque-box helpers, isolation utilities, and milestone gates for E2E tests.

This module MUST NOT mutate the repository or I:\\SteamLibrary\\... No Man's Sky
installations. All mutable operations run inside TemporaryDirectory workspaces with
isolated ORION_APPROVALS_PATH, APPDATA, and LOCALAPPDATA environment variables.
"""

from __future__ import annotations

import atexit
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

ROOT = Path(__file__).resolve().parent.parent.parent

# Core public entrypoints & artifacts
PYTHON_EXE = ROOT / ".venv" / "Scripts" / "python.exe"
if not PYTHON_EXE.exists():
    PYTHON_EXE = Path(sys.executable)

ORION_CLI = ROOT / "sdk" / "cli" / "orion_cli.py"
ORION_BAT = ROOT / "orion.bat"
ORION_LUAUC = ROOT / "sdk" / "compiler" / "orion_luauc.exe"
ORION_INSTALLER_EXE = ROOT / "sdk" / "compiler" / "OrionModInstaller.exe"
ORION_TESTS = ROOT / "runtime" / "tests" / "orion_luau_tests.exe"
ORION_TEST_EXT_DLL = ROOT / "runtime" / "tests" / "orion_test_ext.dll"
ORION_INJECTOR = ROOT / "runtime" / "OrionInjector.exe"
ORION_CORE_DLL = ROOT / "runtime" / "OrionCore.dll"
ORION_WINMM_DLL = ROOT / "runtime" / "winmm.dll"

ORION_INSTALLER = ROOT / "toolchain" / "scripts" / "orion_installer.py"
PACKAGE_RELEASE = ROOT / "toolchain" / "scripts" / "package_release.py"
VALIDATE_SCRIPT = ROOT / "toolchain" / "scripts" / "validate.py"
VALIDATE_API_SCHEMA = ROOT / "toolchain" / "scripts" / "validate_api_schema.py"
GEN_REFLECTION_REPORT = ROOT / "toolchain" / "scripts" / "generate_reflection_report.py"

VERSION_FILE = ROOT / "VERSION"
API_SCHEMA_JSON = ROOT / "api" / "api-schema.json"
MOD_SCHEMA_JSON = ROOT / "sdk" / "schemas" / "orion_mod.schema.json"
TYPES_LUAU = ROOT / "sdk" / "luau" / "types" / "orion.v1.d.luau"
ORION_V1_LUAU = ROOT / "sdk" / "luau" / "lib" / "OrionV1.luau"
ORION_BUILTIN_H = ROOT / "runtime" / "native" / "luau" / "OrionBuiltin.h"

STUDIO_SLN = ROOT / "studio" / "OrionStudio.sln"
STUDIO_EXE = ROOT / "studio" / "dist" / "OrionStudio.exe"
STUDIO_DIST_DIR = ROOT / "studio" / "dist"
STUDIO_TESTS_DLL = ROOT / "studio" / "OrionStudio.Tests" / "bin" / "Release" / "net8.0" / "OrionStudio.Tests.dll"
STUDIO_LICENSE = ROOT / "studio" / "LICENSE"
STUDIO_LICENSE_FAQ = ROOT / "studio" / "LICENSE_FAQ.md"
ROOT_LICENSE = ROOT / "LICENSE"

CMAKE_EXE = ROOT / ".venv" / "Scripts" / "cmake.exe"
if not CMAKE_EXE.exists():
    _found_cmake = shutil.which("cmake")
    CMAKE_EXE = Path(_found_cmake) if _found_cmake else Path("cmake")

DOCS_DIR = ROOT / "docs"
EXAMPLES_DIR = ROOT / "sdk" / "examples"
REFLECT_GLOBALS_CACHE = ROOT / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json"
REFLECT_CACHE = ROOT / "toolchain" / "reflect" / "cache" / "orion_reflect_cache.json"
COMPAT_SCORE_JSON = ROOT / "docs" / "compatibility" / "MULTI_YEAR_COMPREHENSIVE_SCORE.json"

LOCAL_STEAM_NMS_EXE = Path(r"I:\SteamLibrary\steamapps\common\No Man's Sky\Binaries\NMS.exe")

# Known baseline SHA-256 of studio/LICENSE (PolyForm Noncommercial 1.0.0)
# Dynamically verified for PolyForm header & immutability during run.
STUDIO_LICENSE_REQUIRED_TEXT = "PolyForm Noncommercial License 1.0.0"


@dataclass
class CmdResult:
    returncode: int
    stdout: str
    stderr: str
    duration_sec: float
    timed_out: bool = False
    cmd: tuple[str, ...] = ()

    @property
    def combined(self) -> str:
        return f"{self.stdout}\n{self.stderr}"


@dataclass
class StudioTestRun:
    returncode: int
    stdout: str
    stderr: str
    tests: dict[str, tuple[str, str]]  # full_name -> (outcome, message)
    total: int
    passed: int
    failed: int

    def matching(self, pattern: str) -> list[tuple[str, str, str]]:
        pat = pattern.lower()
        return [
            (name, outcome, msg)
            for name, (outcome, msg) in self.tests.items()
            if pat in name.lower()
        ]


def get_e2e_mode() -> str:
    raw = os.environ.get("ORION_E2E_MODE", "baseline").strip().lower()
    if raw in ("strict", "gate"):
        return "strict"
    return "baseline"


def include_gui_enabled() -> bool:
    return os.environ.get("ORION_E2E_INCLUDE_GUI", "").strip().lower() in ("1", "true", "yes")


def get_default_timeout(default: float = 60.0) -> float:
    raw = os.environ.get("ORION_E2E_TIMEOUT", "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return default


def get_version() -> str:
    if VERSION_FILE.exists():
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    return "5.0.0"


class MilestonePendingError(Exception):
    """Raised internally when a milestone deliverable/behavior is not yet available."""

    def __init__(self, milestone_id: str, reason: str) -> None:
        self.milestone_id = milestone_id
        self.reason = reason
        super().__init__(f"[{milestone_id}] {reason}")


def milestone(milestone_id: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Tag an E2E test method with its target milestone ('baseline' or 'M1'..'M5')."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        setattr(fn, "_e2e_milestone", milestone_id)

        @functools.wraps(fn)
        def wrapper(self: unittest.TestCase, *args: Any, **kwargs: Any) -> Any:
            try:
                return fn(self, *args, **kwargs)
            except MilestonePendingError as exc:
                if get_e2e_mode() == "strict":
                    self.fail(f"[STRICT_GATE_MISSING:{exc.milestone_id}] {exc.reason}")
                else:
                    self.skipTest(f"[PENDING_MILESTONE:{exc.milestone_id}] {exc.reason}")

        setattr(wrapper, "_e2e_milestone", milestone_id)
        return wrapper

    return decorator


def require_milestone(
    testcase: unittest.TestCase,
    milestone_id: str,
    available: bool,
    reason: str,
) -> None:
    """Gate on a milestone deliverable or behavior.

    In 'baseline' mode, missing deliverables skip cleanly with [PENDING_MILESTONE:M#].
    In 'strict'/'gate' mode, missing deliverables fail with [STRICT_GATE_MISSING:M#].
    """
    if available:
        return
    if get_e2e_mode() == "strict":
        testcase.fail(f"[STRICT_GATE_MISSING:{milestone_id}] {reason}")
    else:
        testcase.skipTest(f"[PENDING_MILESTONE:{milestone_id}] {reason}")


def require_gui(testcase: unittest.TestCase, reason: str = "GUI verification requires --include-gui") -> None:
    """Gate WPF GUI tests behind --include-gui (unless GUI flag is explicitly set)."""
    if not include_gui_enabled():
        testcase.skipTest(f"[GUI_OPT_IN] {reason}")
    if not STUDIO_EXE.exists():
        require_milestone(testcase, "M4", False, f"Missing {STUDIO_EXE}")


def _kill_process_tree(pid: int) -> None:
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except Exception:
            pass


def run_cmd(
    cmd: list[str | Path],
    cwd: Optional[Path] = None,
    env: Optional[dict[str, str]] = None,
    timeout: Optional[float] = None,
    input_text: Optional[str] = None,
) -> CmdResult:
    """Run a subprocess with explicit timeout and Windows process-tree cleanup."""
    str_cmd = [str(c) for c in cmd]
    eff_timeout = timeout if timeout is not None else get_default_timeout(60.0)
    t0 = time.perf_counter()

    popen_kwargs: dict[str, Any] = {
        "cwd": str(cwd or ROOT),
        "env": env,
        "stdin": subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    proc = subprocess.Popen(str_cmd, **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(input=input_text, timeout=eff_timeout)
        dur = time.perf_counter() - t0
        return CmdResult(
            returncode=proc.returncode if proc.returncode is not None else -1,
            stdout=stdout or "",
            stderr=stderr or "",
            duration_sec=dur,
            timed_out=False,
            cmd=tuple(str_cmd),
        )
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc.pid)
        try:
            proc.kill()
        except Exception:
            pass
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except Exception:
            stdout, stderr = "", ""
        dur = time.perf_counter() - t0
        return CmdResult(
            returncode=-999,
            stdout=stdout or "",
            stderr=(stderr or "") + f"\n[E2E_TIMEOUT] Command exceeded {eff_timeout}s",
            duration_sec=dur,
            timed_out=True,
            cmd=tuple(str_cmd),
        )


def run_cli(
    args: list[str | Path],
    cwd: Optional[Path] = None,
    env: Optional[dict[str, str]] = None,
    timeout: float = 45.0,
) -> CmdResult:
    return run_cmd([PYTHON_EXE, ORION_CLI, *args], cwd=cwd, env=env, timeout=timeout)


def run_luauc(
    args: list[str | Path],
    cwd: Optional[Path] = None,
    env: Optional[dict[str, str]] = None,
    timeout: float = 30.0,
) -> CmdResult:
    return run_cmd([ORION_LUAUC, *args], cwd=cwd, env=env, timeout=timeout)


def run_runtime_tests(
    args: Optional[list[str | Path]] = None,
    cwd: Optional[Path] = None,
    env: Optional[dict[str, str]] = None,
    timeout: float = 60.0,
) -> CmdResult:
    cmd: list[str | Path] = [ORION_TESTS]
    if args:
        cmd.extend(args)
    return run_cmd(cmd, cwd=cwd, env=env, timeout=timeout)


def run_installer(
    args: list[str | Path],
    cwd: Optional[Path] = None,
    env: Optional[dict[str, str]] = None,
    timeout: float = 30.0,
) -> CmdResult:
    return run_cmd([PYTHON_EXE, ORION_INSTALLER, *args], cwd=cwd, env=env, timeout=timeout)


def make_temp_dir(testcase: unittest.TestCase, prefix: str = "orion_e2e_") -> Path:
    td = tempfile.TemporaryDirectory(prefix=prefix, ignore_cleanup_errors=True)
    testcase.addCleanup(td.cleanup)
    return Path(td.name)


def isolated_env(tmp_dir: Path, extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    env = os.environ.copy()
    appdata = tmp_dir / "appdata" / "Roaming"
    localappdata = tmp_dir / "appdata" / "Local"
    appdata.mkdir(parents=True, exist_ok=True)
    localappdata.mkdir(parents=True, exist_ok=True)
    env["APPDATA"] = str(appdata)
    env["LOCALAPPDATA"] = str(localappdata)
    env["ORION_APPROVALS_PATH"] = str(tmp_dir / "mod_approvals.json")
    env["PYTHONUTF8"] = "1"
    if extra:
        env.update(extra)
    return env


def create_fake_nms_dir(
    base_dir: Path,
    platform: str = "steam",
    pre_existing_winmm: Optional[bytes] = None,
    with_gcmodsettings: bool = False,
) -> Path:
    """Create a synthetic isolated No Man's Sky directory tree."""
    if platform == "gamepass":
        bin_dir = base_dir / "Content" / "Binaries"
        mods_dir = base_dir / "Content" / "GAMEDATA" / "MODS"
        pcbanks_dir = base_dir / "Content" / "GAMEDATA" / "PCBANKS"
        settings_dir = base_dir / "Content" / "Binaries" / "SETTINGS"
    else:
        bin_dir = base_dir / "Binaries"
        mods_dir = base_dir / "GAMEDATA" / "MODS"
        pcbanks_dir = base_dir / "GAMEDATA" / "PCBANKS"
        settings_dir = base_dir / "Binaries" / "SETTINGS"

    bin_dir.mkdir(parents=True, exist_ok=True)
    mods_dir.mkdir(parents=True, exist_ok=True)
    pcbanks_dir.mkdir(parents=True, exist_ok=True)
    # Minimal stub bytes simulating NMS.exe presence for path discovery
    (bin_dir / "NMS.exe").write_bytes(b"MZ" + b"\x00" * 126 + b"SYNTHETIC_NMS_STUB")

    if pre_existing_winmm is not None:
        (bin_dir / "winmm.dll").write_bytes(pre_existing_winmm)

    if with_gcmodsettings:
        settings_dir.mkdir(parents=True, exist_ok=True)
        (settings_dir / "GCMODSETTINGS.MXML").write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<Data template="cGcModSettings">\n'
            '  <Property name="DisableAllMods" value="false" />\n'
            '  <Property name="Data" />\n'
            "</Data>\n",
            encoding="utf-8",
        )
    return base_dir


def create_minimal_luau_mod(
    mod_dir: Path,
    mod_id: str = "e2e_test_mod",
    version: str = "1.0.0",
    api_version: str = "1.0",
    entry: str = "main",
    permissions: Optional[list[str]] = None,
    max_memory_mb: int | float = 32,
    max_frame_budget_ms: float = 0.5,
    main_luau: Optional[str] = None,
    extra_manifest: Optional[dict[str, Any]] = None,
) -> Path:
    """Create a minimal Luau mod project inside an isolated temp directory."""
    (mod_dir / "src").mkdir(parents=True, exist_ok=True)
    (mod_dir / "assets").mkdir(parents=True, exist_ok=True)
    (mod_dir / ".orion").mkdir(parents=True, exist_ok=True)
    if TYPES_LUAU.exists():
        shutil.copy2(TYPES_LUAU, mod_dir / ".orion" / "orion.v1.d.luau")

    manifest: dict[str, Any] = {
        "id": mod_id,
        "name": f"E2E {mod_id}",
        "version": version,
        "author": "E2E Harness",
        "api_version": api_version,
        "entry": entry,
        "max_frame_budget_ms": max_frame_budget_ms,
        "max_memory_mb": max_memory_mb,
        "permissions": permissions if permissions is not None else [],
    }
    if extra_manifest:
        manifest.update(extra_manifest)

    (mod_dir / "orion_mod.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (mod_dir / ".luaurc").write_text(
        json.dumps({"languageMode": "strict", "aliases": {"orion": ".orion/orion.v1.d.luau"}}, indent=2) + "\n",
        encoding="utf-8",
    )
    code = main_luau or (
        "--!strict\n"
        'local nms = require("@orion/v1")\n'
        "local Mod = {}\n"
        "function Mod.onBoot()\n"
        '    local hud = nms:GetService("HudService")\n'
        '    if hud then hud:Notify("E2E", "Booted", "info", 1) end\n'
        "end\n"
        "return Mod\n"
    )
    (mod_dir / "src" / f"{entry}.luau").write_text(code, encoding="utf-8")
    return mod_dir


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_pe(dll_path: Path) -> tuple[int, dict[str, int], dict[str, list[str]]]:
    """Return (machine_type, {export_name: rva}, {import_dll_lower: [symbols]}) via pefile."""
    import pefile

    pe = pefile.PE(str(dll_path), fast_load=True)
    try:
        pe.parse_data_directories(
            directories=[
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"],
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            ]
        )
        machine = int(pe.FILE_HEADER.Machine)
        exports: dict[str, int] = {}
        if hasattr(pe, "DIRECTORY_ENTRY_EXPORT"):
            for sym in pe.DIRECTORY_ENTRY_EXPORT.symbols:
                if sym.name:
                    exports[sym.name.decode("utf-8", errors="replace")] = int(sym.address)
        imports: dict[str, list[str]] = {}
        if hasattr(pe, "DIRECTORY_ENTRY_IMPORT"):
            for entry in pe.DIRECTORY_ENTRY_IMPORT:
                dll_name = entry.dll.decode("utf-8", errors="replace").lower()
                syms = [
                    imp.name.decode("utf-8", errors="replace")
                    for imp in entry.imports
                    if imp.name
                ]
                imports[dll_name] = syms
        return machine, exports, imports
    finally:
        pe.close()


def read_zip_entries(zip_path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(zip_path, "r") as zf:
        return {info.filename: zf.read(info.filename) for info in zf.infolist() if not info.is_dir()}


def write_orionmod_entries(out_zip: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_STORED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


# --- Session-level caches to keep E2E execution fast & deterministic ---

_CACHED_RUNTIME_RESULT: Optional[CmdResult] = None
_CACHED_STUDIO_RUN: Optional[StudioTestRun] = None
_CACHED_CLI_HELP: Optional[CmdResult] = None
_CACHED_CLI_SUBCMDS: dict[str, bool] = {}
_SESSION_TMP_DIR: Optional[tempfile.TemporaryDirectory[str]] = None


def _get_session_tmp() -> Path:
    global _SESSION_TMP_DIR
    if _SESSION_TMP_DIR is None:
        _SESSION_TMP_DIR = tempfile.TemporaryDirectory(prefix="orion_e2e_sess_", ignore_cleanup_errors=True)
        atexit.register(_SESSION_TMP_DIR.cleanup)
    return Path(_SESSION_TMP_DIR.name)


def get_cached_runtime_tests() -> CmdResult:
    """Run default `orion_luau_tests.exe` once per test session and cache output."""
    global _CACHED_RUNTIME_RESULT
    if _CACHED_RUNTIME_RESULT is None:
        env = isolated_env(_get_session_tmp() / "rt_cache")
        _CACHED_RUNTIME_RESULT = run_runtime_tests(env=env, timeout=60.0)
    return _CACHED_RUNTIME_RESULT


def get_cached_cli_help() -> CmdResult:
    global _CACHED_CLI_HELP
    if _CACHED_CLI_HELP is None:
        _CACHED_CLI_HELP = run_cli(["--help"], timeout=30.0)
    return _CACHED_CLI_HELP


def cli_has_subcommand(subcmd: str) -> bool:
    """Accurately check whether `orion_cli.py <subcmd> --help` is registered."""
    if subcmd not in _CACHED_CLI_SUBCMDS:
        res = run_cli([subcmd, "--help"], timeout=20.0)
        _CACHED_CLI_SUBCMDS[subcmd] = res.returncode == 0
    return _CACHED_CLI_SUBCMDS[subcmd]


def _parse_trx_file(trx_path: Path) -> dict[str, tuple[str, str]]:
    results: dict[str, tuple[str, str]] = {}
    if not trx_path.exists():
        return results
    tree = ET.parse(trx_path)
    root = tree.getroot()
    ns = {"t": "http://microsoft.com/schemas/VisualStudio/TeamTest/2010"}

    # Map executionId -> full className.methodName from TestDefinitions if available
    exec_to_fqn: dict[str, str] = {}
    for ut in root.findall(".//t:UnitTest", ns):
        tm = ut.find("t:TestMethod", ns)
        ex = ut.find("t:Execution", ns)
        if tm is not None and ex is not None:
            cls = tm.attrib.get("className", "")
            # className may include assembly info; keep pure type name if comma-separated
            cls_pure = cls.split(",")[0].strip()
            name = tm.attrib.get("name", "")
            exec_id = ex.attrib.get("id", "")
            if exec_id:
                exec_to_fqn[exec_id] = f"{cls_pure}.{name}" if cls_pure else name

    for utr in root.findall(".//t:UnitTestResult", ns):
        exec_id = utr.attrib.get("executionId", "")
        raw_name = utr.attrib.get("testName", "")
        fqn = exec_to_fqn.get(exec_id, raw_name)
        outcome = utr.attrib.get("outcome", "Unknown")
        msg_el = utr.find(".//t:Message", ns)
        msg = msg_el.text.strip() if (msg_el is not None and msg_el.text) else ""
        results[fqn] = (outcome, msg)
    return results


def _needs_studio_build() -> bool:
    if not STUDIO_TESTS_DLL.exists():
        return True
    dll_mtime = STUDIO_TESTS_DLL.stat().st_mtime
    for src_root in (ROOT / "studio" / "OrionStudio.Core", ROOT / "studio" / "OrionStudio.Tests"):
        if src_root.exists():
            for cs in src_root.rglob("*.cs"):
                if cs.stat().st_mtime > dll_mtime:
                    return True
    return False


def get_cached_studio_tests() -> StudioTestRun:
    """Build (if needed) and run `dotnet test studio/OrionStudio.sln` once per session."""
    global _CACHED_STUDIO_RUN
    if _CACHED_STUDIO_RUN is None:
        sess = _get_session_tmp() / "studio_cache"
        sess.mkdir(parents=True, exist_ok=True)
        trx_name = "orion_e2e_studio.trx"
        trx_path = sess / trx_name
        if trx_path.exists():
            trx_path.unlink()

        cmd: list[str | Path] = [
            "dotnet",
            "test",
            STUDIO_SLN,
            "-c",
            "Release",
            "--no-restore",
            "--logger",
            f"trx;LogFileName={trx_name}",
            "--results-directory",
            sess,
        ]
        if not _needs_studio_build():
            cmd.append("--no-build")

        env = isolated_env(sess)
        res = run_cmd(cmd, env=env, timeout=180.0)
        parsed = _parse_trx_file(trx_path)
        passed = sum(1 for (out, _) in parsed.values() if out == "Passed")
        failed = sum(1 for (out, _) in parsed.values() if out != "Passed")
        _CACHED_STUDIO_RUN = StudioTestRun(
            returncode=res.returncode,
            stdout=res.stdout,
            stderr=res.stderr,
            tests=parsed,
            total=len(parsed),
            passed=passed,
            failed=failed,
        )
    return _CACHED_STUDIO_RUN


def run_studio_tests_filtered(
    filter_expr: str,
    tmp_dir: Path,
    env: Optional[dict[str, str]] = None,
    timeout: float = 90.0,
) -> StudioTestRun:
    """Run a filtered subset of Studio tests with isolated env and --no-build."""
    # Ensure initial build exists via cached runner if DLL missing
    if _needs_studio_build():
        get_cached_studio_tests()

    res_dir = tmp_dir / "trx"
    res_dir.mkdir(parents=True, exist_ok=True)
    trx_name = "filtered.trx"
    cmd: list[str | Path] = [
        "dotnet",
        "test",
        STUDIO_SLN,
        "-c",
        "Release",
        "--no-restore",
        "--no-build",
        "--filter",
        filter_expr,
        "--logger",
        f"trx;LogFileName={trx_name}",
        "--results-directory",
        res_dir,
    ]
    eff_env = env if env is not None else isolated_env(tmp_dir)
    res = run_cmd(cmd, env=eff_env, timeout=timeout)
    parsed = _parse_trx_file(res_dir / trx_name)
    passed = sum(1 for (out, _) in parsed.values() if out == "Passed")
    failed = sum(1 for (out, _) in parsed.values() if out != "Passed")
    return StudioTestRun(
        returncode=res.returncode,
        stdout=res.stdout,
        stderr=res.stderr,
        tests=parsed,
        total=len(parsed),
        passed=passed,
        failed=failed,
    )


def validate_mod_approvals_schema(data: Any) -> list[str]:
    """Validate mod_approvals.json against PROJECT.md § Interface Contract #1."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Root must be JSON object"]
    if "schema_version" not in data or not isinstance(data["schema_version"], str):
        errors.append("Missing or non-string 'schema_version'")
    approvals = data.get("approvals")
    if not isinstance(approvals, list):
        errors.append("Missing or non-list 'approvals'")
        return errors
    sha_re = re.compile(r"^[0-9a-f]{64}$")
    for idx, entry in enumerate(approvals):
        if not isinstance(entry, dict):
            errors.append(f"approvals[{idx}] is not an object")
            continue
        for req in ("mod_id", "package_sha256", "api_version", "approved_capabilities", "approved_at_utc"):
            if req not in entry:
                errors.append(f"approvals[{idx}] missing '{req}'")
        sha = entry.get("package_sha256", "")
        if not isinstance(sha, str) or not sha_re.match(sha):
            errors.append(f"approvals[{idx}].package_sha256 invalid: {sha!r}")
        caps = entry.get("approved_capabilities")
        if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
            errors.append(f"approvals[{idx}].approved_capabilities must be list[str]")
    return errors


def validate_manifest_against_schema(manifest: dict[str, Any]) -> list[str]:
    """Validate an orion_mod.json dict against sdk/schemas/orion_mod.schema.json."""
    errors: list[str] = []
    if not MOD_SCHEMA_JSON.exists():
        return [f"Missing schema file: {MOD_SCHEMA_JSON}"]
    schema = json.loads(MOD_SCHEMA_JSON.read_text(encoding="utf-8"))
    for req in schema.get("required", []):
        if req not in manifest:
            errors.append(f"Missing required field '{req}'")
    props = schema.get("properties", {})
    if "id" in manifest and "id" in props:
        pat = props["id"].get("pattern", r"^[a-z0-9_]+$")
        if not isinstance(manifest["id"], str) or not re.match(pat, manifest["id"]):
            errors.append(f"Invalid id '{manifest.get('id')}' for pattern {pat}")
    if "api_version" in manifest and "api_version" in props:
        enum_vals = props["api_version"].get("enum")
        pat = props["api_version"].get("pattern")
        val = manifest["api_version"]
        if enum_vals and val not in enum_vals:
            errors.append(f"api_version '{val}' not in {enum_vals}")
        if pat and (not isinstance(val, str) or not re.match(pat, val)):
            errors.append(f"api_version '{val}' does not match {pat}")
    if "max_frame_budget_ms" in manifest:
        v = manifest["max_frame_budget_ms"]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (0.05 <= float(v) <= 10.0):
            errors.append(f"max_frame_budget_ms out of range [0.05, 10.0]: {v!r}")
    if "max_memory_mb" in manifest:
        v = manifest["max_memory_mb"]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (4 <= float(v) <= 512):
            errors.append(f"max_memory_mb out of range [4, 512]: {v!r}")
    if "permissions" in manifest:
        allowed = set(props.get("permissions", {}).get("items", {}).get("enum", []))
        perms = manifest["permissions"]
        if not isinstance(perms, list) or (allowed and any(p not in allowed for p in perms)):
            errors.append(f"Invalid permissions: {perms!r}")
    return errors


def load_api_schema() -> Optional[dict[str, Any]]:
    if not API_SCHEMA_JSON.exists():
        return None
    return json.loads(API_SCHEMA_JSON.read_text(encoding="utf-8"))


def sha256_file_matches_sidecar(zip_path: Path, sha_path: Path) -> tuple[bool, str]:
    if not zip_path.exists():
        return False, f"Missing zip: {zip_path}"
    if not sha_path.exists():
        return False, f"Missing sha256 sidecar: {sha_path}"
    text = sha_path.read_text(encoding="utf-8").strip()
    m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", text)
    if not m:
        return False, f"Malformed sha256 line: {text!r}"
    recorded = m.group(1).lower()
    fname = m.group(2).strip()
    if fname != zip_path.name:
        return False, f"Filename mismatch in sidecar: {fname!r} != {zip_path.name!r}"
    actual = compute_sha256_file(zip_path)
    if recorded != actual:
        return False, f"SHA-256 mismatch: recorded={recorded} actual={actual}"
    return True, actual


def is_nms_running() -> bool:
    if sys.platform != "win32":
        return False
    res = run_cmd(["tasklist", "/FI", "IMAGENAME eq NMS.exe"], timeout=10.0)
    return "NMS.exe" in res.stdout


def studio_build_in_progress_guard() -> None:
    """No-op placeholder; Studio build is checked by _needs_studio_build."""
    return None
