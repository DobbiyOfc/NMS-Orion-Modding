"""OrionCore DevOps & Build-Testing MCP Server (`tools/orion_mcp.py`).

Exposes safe, structured MCP tools for:
  - Running Orion Update Autopilot (on current or any historical NMS.exe)
  - Running OrionDiscover (strings, xrefs, callers, propose)
  - Building OrionCore.dll & running full v4.0/v5.0 validation
  - Reading live runtime telemetry (`orion_selftest.json`)
  - Downloading historical NMS builds via official DepotDownloader (using saved `-remember-password` session)
  - Safely swapping `No Man's Sky` <-> `No Man's Sky OLD` / `CURRENT` folders for in-game testing
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import TELEMETRY_DIR
from toolchain.reflect.autopilot import run_autopilot
from toolchain.reflect.discover import OrionDiscover

DEPOT_DOWNLOADER_DIR = Path(os.environ.get("DEPOT_DOWNLOADER_DIR", str(Path.home() / "DepotDownloader")))
DEPOT_DOWNLOADER_EXE = DEPOT_DOWNLOADER_DIR / "DepotDownloader.exe"
STEAM_COMMON_DIR = Path(os.environ.get("STEAM_COMMON_DIR", r"C:\Program Files (x86)\Steam\steamapps\common"))

mcp = MCPServer("orion-core")


@mcp.tool()
def orion_autopilot(exe_path: str = "", isolated: bool = True) -> dict[str, Any]:
    """Run Orion Update Autopilot v5.0 on current NMS.exe or a custom exe_path."""
    target = Path(exe_path) if exe_path else None
    if isolated:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            out = run_autopilot(
                target,
                db_path=tdp / "k.db",
                current_dir=tdp / "cur",
                historical_dir=tdp / "hist",
                reports_dir=tdp / "rep",
            )
            return out["report"]
    out = run_autopilot(target)
    return out["report"]


@mcp.tool()
def orion_discover(command: str, target: str, limit: int = 15, exe_path: str = "") -> dict[str, Any]:
    """Run on-demand OrionDiscover (`strings`, `xrefs`, `callers`, `aob`) on NMS.exe."""
    disc = OrionDiscover(Path(exe_path) if exe_path else None)
    cmd = command.lower().strip()
    if cmd == "strings":
        hits = disc.find_strings(target, limit=limit)
        return {"count": len(hits), "matches": [{"rva": f"0x{h.rva:X}", "value": h.value} for h in hits]}
    if cmd == "xrefs":
        if target.lower().startswith("0x"):
            rva = int(target, 0)
        else:
            s = disc.find_strings(target, limit=1)
            if not s:
                return {"count": 0, "matches": []}
            rva = s[0].rva
        xrefs = disc.find_xrefs_to_rva(rva, limit=limit)
        return {
            "target_rva": f"0x{rva:X}",
            "matches": [{"instr": f"0x{x.instr_rva:X}", "func": f"0x{x.func_begin:X}", "size": x.func_size} for x in xrefs],
        }
    if cmd == "callers":
        rva = int(target, 0)
        callers = disc.find_callers(rva, limit=limit)
        return {
            "matches": [
                {
                    "call": f"0x{c.call_rva:X}",
                    "caller": f"0x{c.caller_begin:X}",
                    "gapp": f"0x{c.gapp_rva:X}" if c.gapp_rva else None,
                    "member_off": f"0x{c.member_offset:X}" if c.member_offset else None,
                }
                for c in callers
            ]
        }
    if cmd == "aob":
        rva = int(target, 0)
        sig, count = disc.generate_unique_aob(rva)
        return {"rva": f"0x{rva:X}", "hits": count, "unique": count == 1, "aob": sig}
    return {"error": f"Unknown command: {command}"}


@mcp.tool()
def orion_validate() -> dict[str, Any]:
    """Run tools/validate.py (exports, reflection cache, and all 5 unittest suites)."""
    res = subprocess.run([sys.executable, str(ROOT / "toolchain" / "scripts" / "validate.py")], cwd=str(ROOT), capture_output=True, text=True)
    return {"returncode": res.returncode, "passed": res.returncode == 0, "output": (res.stdout + res.stderr)[-4000:]}


@mcp.tool()
def orion_build_dll() -> dict[str, Any]:
    """Compile OrionCore.dll and native runtime via build.bat."""
    res = subprocess.run(["cmd.exe", "/c", str(ROOT / "build.bat")], cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    return {"returncode": res.returncode, "passed": res.returncode == 0, "output": (res.stdout + res.stderr)[-4000:]}


@mcp.tool()
def orion_read_selftest() -> dict[str, Any]:
    """Read the latest live runtime self-test snapshot (`runtime/telemetry/orion_selftest.json`)."""
    p = TELEMETRY_DIR / "orion_selftest.json"
    if not p.exists():
        return {"available": False, "path": str(p)}
    return {"available": True, "data": json.loads(p.read_text(encoding="utf-8"))}


@mcp.tool()
def nms_download_depot(
    manifest_id: str,
    username: str,
    dest_dir: str = "",
    exe_only: bool = True,
    max_downloads: int = 16,
) -> dict[str, Any]:
    """Download a historical NMS build (or just NMS.exe) using DepotDownloader's saved `-remember-password` session."""
    if not DEPOT_DOWNLOADER_EXE.exists():
        return {"ok": False, "error": f"DepotDownloader.exe not found at {DEPOT_DOWNLOADER_EXE}"}
    if not str(manifest_id).strip().isdigit():
        return {"ok": False, "error": "manifest_id must be numeric"}
    if dest_dir and ".." in Path(dest_dir).parts:
        return {"ok": False, "error": "dest_dir must not contain '..'"}
    out_dir = Path(dest_dir).resolve() if dest_dir else (DEPOT_DOWNLOADER_DIR.parent / f"old_build_{manifest_id}")
    cmd = [
        str(DEPOT_DOWNLOADER_EXE),
        "-app", "275850",
        "-depot", "275851",
        "-manifest", str(manifest_id),
        "-dir", str(out_dir),
        "-max-downloads", str(max_downloads),
        "-username", username,
        "-remember-password",
    ]
    if exe_only:
        cmd += ["-filelist", str(DEPOT_DOWNLOADER_DIR / "filelist.txt")]
    res = subprocess.run(cmd, cwd=str(DEPOT_DOWNLOADER_DIR), capture_output=True, text=True)
    return {
        "ok": res.returncode == 0,
        "returncode": res.returncode,
        "dest_dir": str(out_dir),
        "output": (res.stdout + res.stderr)[-4000:],
    }


@mcp.tool()
def nms_switch_build(target: str) -> dict[str, Any]:
    """Safely swap `No Man's Sky` folder between 'old' and 'current' installations without deleting either."""
    active = STEAM_COMMON_DIR / "No Man's Sky"
    old_dir = STEAM_COMMON_DIR / "No Man's Sky OLD"
    cur_bak = STEAM_COMMON_DIR / "No Man's Sky CURRENT"

    proc_check = subprocess.run(["tasklist", "/FI", "IMAGENAME eq NMS.exe"], capture_output=True, text=True, timeout=10)
    if "NMS.exe" in proc_check.stdout:
        return {"ok": False, "error": "Cannot switch builds while NMS.exe is running."}
    mode = target.lower().strip()
    if mode == "old":
        if not old_dir.exists():
            return {"ok": False, "error": f"Old build folder not found: {old_dir}"}
        if cur_bak.exists():
            return {"ok": False, "error": "Already switched to OLD (No Man's Sky CURRENT already exists)."}
        active.rename(cur_bak)
        try:
            old_dir.rename(active)
        except Exception as exc:
            cur_bak.rename(active)
            return {"ok": False, "error": f"Switch failed and rolled back: {exc}"}
        return {"ok": True, "active_build": "OLD", "backup_current": str(cur_bak)}
    if mode == "current":
        if not cur_bak.exists():
            return {"ok": False, "error": "Already on CURRENT (No Man's Sky CURRENT backup does not exist)."}
        active.rename(old_dir)
        try:
            cur_bak.rename(active)
        except Exception as exc:
            old_dir.rename(active)
            return {"ok": False, "error": f"Switch failed and rolled back: {exc}"}
        return {"ok": True, "active_build": "CURRENT", "stored_old": str(old_dir)}
    return {"ok": False, "error": "target must be 'old' or 'current'"}


def _bridge_dir() -> Path:
    d = TELEMETRY_DIR / "mcp_bridge"
    d.mkdir(parents=True, exist_ok=True)
    return d


@mcp.tool()
def orion_live_status() -> dict[str, Any]:
    """Read live status and fuzzer counters from `LiveBridgeFuzzerMod` running inside NMS.exe."""
    st_path = _bridge_dir() / "status.json"
    if not st_path.exists():
        return {"online": False, "error": "status.json not found (start NMS with live_fuzzer_mod)"}
    return {"online": True, **json.loads(st_path.read_text(encoding="utf-8"))}


@mcp.tool()
def orion_live_command(
    op: str,
    args_json: str = "{}",
    wait_seconds: float = 3.0,
) -> dict[str, Any]:
    """Send a real-time command to `LiveBridgeFuzzerMod` and wait for its Main-Thread result."""
    bdir = _bridge_dir()
    cmd_id = uuid.uuid4().hex[:12]
    parsed_args = json.loads(args_json) if args_json.strip() else {}
    with (bdir / "commands.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": cmd_id, "op": op, "args": parsed_args}) + "\n")
        fh.flush()

    if wait_seconds <= 0:
        return {"queued": True, "id": cmd_id}

    res_path = bdir / "results.jsonl"
    deadline = time.monotonic() + float(wait_seconds)
    while time.monotonic() < deadline:
        if res_path.exists():
            for line in reversed(res_path.read_text(encoding="utf-8", errors="ignore").splitlines()):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                    if rec.get("id") == cmd_id:
                        return rec
                except Exception:
                    continue
        time.sleep(0.05)
    return {"queued": True, "id": cmd_id, "timeout": True}


@mcp.tool()
def orion_live_fuzz_globals(alias: str = "", limit: int = 50, wait_seconds: float = 5.0) -> dict[str, Any]:
    """Queue Tier-1 reversible Live Globals fuzzing in the running game."""
    return orion_live_command("fuzz_globals", json.dumps({"alias": alias, "limit": limit}), wait_seconds=wait_seconds)


@mcp.tool()
def orion_live_fuzz_rtti(domain: str = "", limit: int = 20, instance_ptr: int = 0, wait_seconds: float = 5.0) -> dict[str, Any]:
    """Queue Tier-3 guarded RTTI Getter fuzzing in the running game."""
    return orion_live_command(
        "fuzz_rtti_getters",
        json.dumps({"domain": domain, "limit": limit, "instance_ptr": instance_ptr}),
        wait_seconds=wait_seconds,
    )


@mcp.tool()
def orion_live_logs(lines: int = 50) -> dict[str, Any]:
    """Read the latest crash-safe `live_fuzzer.jsonl` entries and `blacklist.json`."""
    bdir = _bridge_dir()
    log_path = bdir / "live_fuzzer.jsonl"
    bl_path = bdir / "blacklist.json"
    entries: list[dict[str, Any]] = []
    if log_path.exists():
        raw_lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-lines:]
        for l in raw_lines:
            try:
                entries.append(json.loads(l))
            except Exception:
                continue
    bl = []
    if bl_path.exists():
        try:
            bl = json.loads(bl_path.read_text(encoding="utf-8")).get("blacklisted", [])
        except Exception:
            bl = []
    return {"count": len(entries), "entries": entries, "blacklisted": bl}


if __name__ == "__main__":
    mcp.run()

