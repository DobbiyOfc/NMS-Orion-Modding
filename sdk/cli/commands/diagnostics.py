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
