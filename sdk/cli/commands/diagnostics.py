"""Diagnostics, inspection, docs, search, diff, conflict, RTTI, and MCP commands."""

from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path

from sdk.cli import common


def cmd_inspect(args: argparse.Namespace) -> int:
    telemetry_dir = common.resolve_attr("ROOT") / "runtime" / "telemetry"
    if args.cmd:
        cmd_path = telemetry_dir / "inspector_cmd.jsonl"
        out_path = telemetry_dir / "inspector_out.jsonl"
        telemetry_dir.mkdir(parents=True, exist_ok=True)
        cid = uuid.uuid4().hex[:8]
        with cmd_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"id": cid, "cmd": args.cmd}) + "\n")
        print(f"[orion inspect] Sent command '{args.cmd}' (id={cid}). Waiting up to {args.timeout}s...")
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            if out_path.exists():
                for line in reversed(out_path.read_text(encoding="utf-8", errors="ignore").splitlines()):
                    try:
                        obj = json.loads(line)
                        if obj.get("id") == cid:
                            print(json.dumps(obj, indent=2, ensure_ascii=False))
                            return 0
                    except Exception:
                        continue
            time.sleep(0.15)
        print("[orion inspect] Timed out waiting for in-game OrionLuauHost response.")
        return 1

    snap_path = telemetry_dir / "live_inspector.json"
    if not snap_path.exists():
        print(f"[orion inspect] No live snapshot found at {snap_path} (is NMS running with OrionCore?).")
        return 1
    print(snap_path.read_text(encoding="utf-8"))
    return 0


def cmd_docs(args: argparse.Namespace) -> int:
    if args.serve:
        from toolchain.scripts.docs_server import serve_docs
        return serve_docs(port=args.port, open_browser=not args.no_open)
    from toolchain.scripts.build_docs_site import build_docs_site
    p = build_docs_site()
    print(f"[orion docs] Generated: {p}")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import compute_file_diff

    res = compute_file_diff(
        args.mod_file,
        mode=args.mode,
        compare_file=args.compare,
        vpath=args.vpath,
        game_dir=args.game_dir,
        out_dir=args.out_dir,
        only_changes=args.only_changes,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_find_refs(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import search_text_mbin

    res = search_text_mbin(args.query, limit=args.limit, game_dir=args.game_dir)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_conflicts(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import resolve_mod_conflicts, scan_mod_conflicts

    if args.merge:
        res = resolve_mod_conflicts(game_dir=args.game_dir)
    else:
        res = scan_mod_conflicts(game_dir=args.game_dir)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_ood(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import check_ood_mbins, migrate_ood_mbin

    if args.migrate:
        res = migrate_ood_mbin(args.migrate, game_dir=args.game_dir)
    else:
        res = check_ood_mbins(target_dir=args.target_dir, game_dir=args.game_dir)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_rtti(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import rtti_class_detail, rtti_overview

    if args.cls:
        res = rtti_class_detail(args.cls, game_dir=args.game_dir)
    else:
        res = rtti_overview(game_dir=args.game_dir, query=args.query or "")
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_research(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import research_items, research_language, research_recipes

    if args.tab == "language":
        res = research_language(args.query or "", language=args.lang, limit=args.limit, game_dir=args.game_dir)
    elif args.tab == "recipes":
        res = research_recipes(args.query or "", language=args.lang, limit=args.limit, game_dir=args.game_dir, csv_out=args.csv_out)
    else:
        res = research_items(args.category, args.query or "", language=args.lang, limit=args.limit, game_dir=args.game_dir, csv_out=args.csv_out)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_search_text(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import build_fts5_index, search_text_mbin

    if args.build_index:
        res = build_fts5_index(game_dir=args.game_dir, glob_pattern=args.glob, max_files=args.max_files)
    else:
        res = search_text_mbin(
            args.pattern or "",
            regex=args.regex,
            case_sensitive=args.case,
            whole_word=args.whole_word,
            glob_filter=args.glob,
            limit=args.limit,
            use_fts=not args.no_fts,
            game_dir=args.game_dir,
        )
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_search_dds(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import search_dds

    res = search_dds(
        args.pattern or "*",
        regex=args.regex,
        limit=args.limit,
        extract_thumbs=args.thumbs,
        thumb_dir=args.thumb_dir,
        game_dir=args.game_dir,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import run_query_script

    code = Path(args.script).read_text(encoding="utf-8") if args.script else (args.code or "")
    res = run_query_script(code, game_dir=args.game_dir, csv_out=args.csv_out)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from sdk.mcp.orion_mcp_server import OrionMcpServer, TOOL_DEFINITIONS, generate_client_config

    root_dir = common.resolve_attr("ROOT")
    if args.mcp_action == "serve":
        srv = OrionMcpServer(
            repo_root=root_dir,
            project_dir=args.project,
            game_dir=args.game_dir,
            read_only=args.read_only,
            allow_live_ipc=args.allow_live_ipc,
        )
        return srv.serve_stdio()

    if args.mcp_action == "config":
        cfg = generate_client_config(
            client=args.client,
            repo_root=root_dir,
            project_dir=args.project,
            game_dir=args.game_dir,
            read_only=args.read_only,
            allow_live_ipc=args.allow_live_ipc,
        )
        text = json.dumps(cfg, indent=2) + "\n"
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"[orion mcp] Wrote {args.client} config to {args.out}")
        else:
            print(text, end="")
        return 0

    srv = OrionMcpServer(
        repo_root=root_dir,
        project_dir=args.project,
        game_dir=args.game_dir,
        read_only=args.read_only,
        allow_live_ipc=args.allow_live_ipc,
    )
    status = {
        "server_name": srv.server_name,
        "repo_root": str(srv.repo_root),
        "project_dir": str(srv.project_dir) if srv.project_dir else None,
        "read_only": srv.read_only,
        "allow_live_ipc": srv.allow_live_ipc,
        "available_tools": [t["name"] for t in TOOL_DEFINITIONS],
    }
    print(json.dumps(status, indent=2))
    return 0


def _read_pe_timestamp(exe_path: Path) -> int:
    import struct
    data = exe_path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        return 0
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off:pe_off + 4] != b"PE\x00\x00":
        return 0
    return struct.unpack_from("<I", data, pe_off + 8)[0]


def _detect_game_installs(explicit_game_dir: Optional[Path] = None) -> list[dict[str, Any]]:
    from toolchain.scripts.orion_installer import detect_nms_game_dir
    installs: list[dict[str, Any]] = []
    seen: set[str] = set()

    def try_add(platform: str, p: Optional[Path]) -> None:
        if p is None:
            return
        full = str(p.resolve())
        key = full.lower()
        if key in seen:
            return
        exe = p / "Binaries" / "NMS.exe"
        if exe.is_file():
            seen.add(key)
            installs.append({
                "platform": platform,
                "game_dir": full,
                "exe_path": str(exe),
                "pe_timestamp": f"0x{_read_pe_timestamp(exe):08X}",
            })

    if explicit_game_dir:
        try_add("Custom", explicit_game_dir)
    detected = detect_nms_game_dir()
    if detected:
        low = str(detected).lower()
        plat = "Steam" if "steamapps" in low else ("GOG" if "gog" in low else ("Game Pass" if "xboxgames" in low else "Detected"))
        try_add(plat, Path(detected))

    for drive in "CDEFGH":
        for rel, plat in [
            ("Program Files (x86)/Steam/steamapps/common/No Man's Sky", "Steam"),
            ("SteamLibrary/steamapps/common/No Man's Sky", "Steam"),
            ("GOG Games/No Man's Sky", "GOG"),
            ("XboxGames/No Man's Sky/Content", "Game Pass"),
            ("XboxGames/HelloGames.NoMansSky/Content", "Game Pass"),
        ]:
            try_add(plat, Path(f"{drive}:/{rel}"))
    return installs


def cmd_health(args: argparse.Namespace) -> int:
    root_dir = common.resolve_attr("ROOT")
    installs = _detect_game_installs(getattr(args, "game_dir", None))
    if not installs:
        print(json.dumps({"ok": False, "level": "Red", "summary": "NMS.exe not detected", "installs": []}, indent=2))
        return 1

    primary = installs[0]
    gdir = Path(primary["game_dir"])
    live_ts = int(primary["pe_timestamp"], 16)
    has_autoloader = (gdir / "Binaries" / "winmm.dll").is_file() and (
        (gdir / "Binaries" / "OrionCore.dll").is_file() or (gdir / "Binaries" / "orion_install.cfg").is_file()
    )
    offsets_ini = gdir / "GAMEDATA" / "MODS" / "orion_offsets.ini"
    offsets_aligned = False
    if offsets_ini.is_file():
        import re
        txt = offsets_ini.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"target_pe_timestamp\s*=\s*(0x[0-9A-Fa-f]+|\d+)", txt)
        if m:
            raw = m.group(1)
            val = int(raw, 16) if raw.lower().startswith("0x") else int(raw)
            offsets_aligned = (val == live_ts)

    reflect_dir = root_dir / "toolchain" / "reflect" / "cache"
    has_rtti = reflect_dir.is_dir() and any(reflect_dir.glob("*.json"))
    level = "Green" if (has_autoloader and (offsets_aligned or not offsets_ini.is_file())) else "Yellow"
    print(json.dumps({
        "ok": True,
        "level": level,
        "primary": primary,
        "has_autoloader": has_autoloader,
        "offsets_aligned": offsets_aligned,
        "has_rtti_cache": has_rtti,
        "installs": installs,
    }, indent=2))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    root_dir = common.resolve_attr("ROOT")
    installs = _detect_game_installs(getattr(args, "game_dir", None))
    issues: list[dict[str, str]] = []
    if not installs:
        issues.append({"severity": "error", "title": "NMS.exe not found", "detail": "Pass --game-dir or set NMS_GAME_DIR."})
        print(json.dumps({"ok": False, "issues": issues}, indent=2))
        return 1

    gdir = Path(installs[0]["game_dir"])
    bins = gdir / "Binaries"
    winmm = bins / "winmm.dll"
    cfg = bins / "orion_install.cfg"
    core = bins / "OrionCore.dll"
    if winmm.is_file() and not cfg.is_file() and not core.is_file():
        issues.append({"severity": "warning", "title": "winmm.dll without OrionCore.dll or orion_install.cfg", "detail": "Run 'orion install-runtime'."})
    if cfg.is_file():
        for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("orion_root="):
                target_core = Path(line.split("=", 1)[1].strip()) / "runtime" / "OrionCore.dll"
                if not target_core.is_file():
                    issues.append({"severity": "error", "title": "orion_install.cfg points to missing OrionCore.dll", "detail": str(target_core)})

    from toolchain.platform.studio_tools import scan_mod_conflicts
    conflicts = scan_mod_conflicts(game_dir=gdir)
    conflict_count = int(conflicts.get("conflict_count", len(conflicts.get("conflicts", []))) or 0)
    if conflict_count > 0:
        issues.append({"severity": "warning", "title": f"{conflict_count} mod conflict(s) in GAMEDATA/MODS", "detail": "Run 'orion conflicts' to inspect."})

    recent_errors: list[str] = []
    for log_p in [root_dir / "runtime" / "telemetry" / "orion_luau.log", gdir / "Binaries" / "orion_boot_trace.log"]:
        if log_p.is_file():
            for line in log_p.read_text(encoding="utf-8", errors="ignore").splitlines()[-100:]:
                if any(tok in line.upper() for tok in ("ERROR", "CRASH", "EXCEPTION", "FATAL")):
                    recent_errors.append(line.strip())

    print(json.dumps({
        "ok": len([i for i in issues if i["severity"] == "error"]) == 0,
        "game_dir": str(gdir),
        "pe_timestamp": installs[0]["pe_timestamp"],
        "issue_count": len(issues),
        "issues": issues,
        "recent_log_errors": recent_errors[-10:],
    }, indent=2))
    return 0
