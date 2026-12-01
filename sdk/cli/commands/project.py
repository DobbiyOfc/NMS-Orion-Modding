"""Project scaffolding, check, validation, and native test commands."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from sdk.cli import common
from sdk.cli.validators.manifest import _load_mod_manifest
from sdk.cli.validators.project import validate_new_target


def cmd_new(args: argparse.Namespace) -> int:
    mod_name: str = args.name
    mod_type: str = getattr(args, "type", "luau") or "luau"
    author: str = getattr(args, "author", "Developer") or "Developer"
    template: str = getattr(args, "template", "hud") or "hud"
    force: bool = bool(getattr(args, "force", False))
    dry_run: bool = bool(getattr(args, "dry_run", False))

    mod_id = "".join(c.lower() if c.isalnum() else "_" for c in mod_name).strip("_") or "my_mod"
    raw_dir = getattr(args, "dir", None)
    if raw_dir is not None:
        if not str(raw_dir).strip():
            print("[orion new] ERROR: --dir cannot be empty.", file=sys.stderr)
            return 1
        target = Path(raw_dir) / mod_name
    else:
        target = common.resolve_attr("ROOT") / "mods" / mod_name

    planned_dirs: list[Path] = []
    planned_copies: list[tuple[Path, Path]] = []
    planned_writes: list[tuple[Path, str]] = []

    if mod_type in ("patch", "asset"):
        planned_dirs.append(target / "GLOBALS")
        if mod_type == "asset":
            for sub in ("MODELS", "TEXTURES", "AUDIO"):
                planned_dirs.append(target / sub)
        meta = {
            "id": mod_id,
            "name": mod_name,
            "version": "1.0.0",
            "author": author,
            "profile": mod_type,
        }
        planned_writes.append((target / "mod_meta.json", json.dumps(meta, indent=2) + "\n"))
        planned_writes.append((
            target / "README.md",
            f"# {mod_name} (Zero-Runtime {mod_type})\n\n"
            f"Deploy directly to `GAMEDATA/MODS/{mod_name}/` (no DLLs required).\n",
        ))
        success_msg = f"[orion new] Created Zero-Runtime '{mod_type}' mod '{mod_name}' at {target}"
    else:
        planned_dirs.extend([target / "src", target / ".orion", target / "assets"])
        if mod_type == "hybrid":
            for sub in ("GLOBALS", "MODELS", "TEXTURES", "AUDIO"):
                planned_dirs.append(target / sub)

        types_file = common.resolve_attr("TYPES_FILE")
        if types_file.exists():
            planned_copies.append((types_file, target / ".orion" / "orion.v1.d.luau"))

        manifest = {
            "id": mod_id,
            "name": mod_name,
            "version": "1.0.0",
            "author": author,
            "api_version": "1.0",
            "entry": "main",
            "max_frame_budget_ms": 0.5,
            "max_memory_mb": 32,
            "permissions": [],
            "codegen": ["main"] if template == "gameplay" else [],
        }
        planned_writes.append((target / "orion_mod.json", json.dumps(manifest, indent=2) + "\n"))

        luaurc = {"languageMode": "strict", "aliases": {"orion": ".orion/orion.v1.d.luau"}}
        planned_writes.append((target / ".luaurc", json.dumps(luaurc, indent=2) + "\n"))

        if template == "gameplay":
            main_src = (
                "--!strict\n"
                "--!native\n"
                "local nms = require(\"@orion/v1\")\n"
                "local RunService = nms:GetService(\"RunService\")\n"
                "local HudService = nms:GetService(\"HudService\")\n\n"
                "local Mod = {}\n\n"
                "function Mod.onBoot()\n"
                "    HudService:Notify(\"" + mod_name + "\", \"Gameplay mod booted\", \"info\", 3)\n"
                "    RunService.Heartbeat:Connect(function(dt: number, frameTick: number)\n"
                "        -- Budgeted per-frame gameplay logic\n"
                "    end)\n"
                "end\n\n"
                "return Mod\n"
            )
        else:
            main_src = (
                "--!strict\n"
                "local nms = require(\"@orion/v1\")\n"
                "local HudService = nms:GetService(\"HudService\")\n"
                "local Environment = nms:GetService(\"Environment\")\n\n"
                "local Mod = {}\n\n"
                "function Mod.onBoot()\n"
                "    HudService:Notify(\"" + mod_name + "\", \"HUD mod booted\", \"success\", 3)\n"
                "    Environment.BiomeChanged:Connect(function(biome: string)\n"
                "        HudService:Notify(\"" + mod_name + "\", \"Biome: \" .. biome, \"info\", 3)\n"
                "    end)\n"
                "end\n\n"
                "return Mod\n"
            )
        planned_writes.append((target / "src" / "main.luau", main_src))
        success_msg = f"[orion new] Created Luau mod '{mod_name}' ({template}) at {target}"

    planned_files = [dst for _, dst in planned_copies] + [dst for dst, _ in planned_writes]
    ok, existing_entries = validate_new_target(
        target,
        force=force,
        dry_run=dry_run,
        planned_dirs=planned_dirs,
        planned_files=planned_files,
    )
    if not ok:
        return 1

    if dry_run:
        print(f"[orion new] [dry-run] Target directory: {target}")
        for _src, dst in planned_copies:
            tag = "OVERWRITE" if dst.exists() else "CREATE"
            print(f"  [{tag}] {dst}")
        for dst, _content in planned_writes:
            tag = "OVERWRITE" if dst.exists() else "CREATE"
            print(f"  [{tag}] {dst}")
        if existing_entries and not force:
            print(
                "[orion new] [dry-run] Target is non-empty; execution without --force will be blocked.",
                file=sys.stderr,
            )
            return 1
        return 0

    try:
        for d in planned_dirs:
            d.mkdir(parents=True, exist_ok=True)
        for src, dst in planned_copies:
            shutil.copy2(src, dst)
        for dst, content in planned_writes:
            dst.write_text(content, encoding="utf-8")
    except OSError as exc:
        print(f"[orion new] ERROR: Failed to write project files in {target}: {exc}", file=sys.stderr)
        return 1

    print(success_msg)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    luauc_exe = common.resolve_attr("LUAUC_EXE")
    if not luauc_exe.exists():
        print(f"[orion check] ERROR: {luauc_exe} not found. Run build.bat first.", file=sys.stderr)
        return 1
    mod_dir = Path(args.mod_dir).resolve()
    data = _load_mod_manifest(mod_dir, "check")
    if data is None:
        return 1
    for req in ("id", "version", "api_version", "entry"):
        if req not in data:
            print(f"[orion check] Manifest missing '{req}'", file=sys.stderr)
            return 2

    tmp_dir_obj = tempfile.TemporaryDirectory(prefix="orion_check_")
    try:
        tmp_out = Path(tmp_dir_obj.name) / f"{data['id']}.check.orionmod"
        rc = subprocess.run([str(luauc_exe), str(mod_dir), str(tmp_out)]).returncode
    finally:
        tmp_dir_obj.cleanup()

    if rc == 0:
        print(f"[orion check] OK: {data['id']} v{data['version']} (api v{data['api_version']})")
    return rc


def cmd_validate(_args: argparse.Namespace) -> int:
    root_dir = common.resolve_attr("ROOT")
    return subprocess.run(
        [sys.executable, str(root_dir / "toolchain" / "scripts" / "validate.py")],
        cwd=str(root_dir),
    ).returncode


def cmd_test(args: argparse.Namespace) -> int:
    tests_exe = common.resolve_attr("TESTS_EXE")
    root_dir = common.resolve_attr("ROOT")
    if not tests_exe.exists():
        print(f"[orion test] ERROR: {tests_exe} not found. Run build.bat first.", file=sys.stderr)
        return 1
    cmd = [str(tests_exe)]
    if args.orionmod:
        cmd.append(str(Path(args.orionmod).resolve()))
    elif (root_dir / "mods" / "nanite_hud.orionmod").exists():
        cmd.append(str(root_dir / "mods" / "nanite_hud.orionmod"))
    return subprocess.run(cmd).returncode
