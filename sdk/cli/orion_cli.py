"""Orion NLM Unified Offline CLI (`sdk/cli/orion_cli.py`).

Complete feature-parity offline developer CLI:
  orion new <name> [--template hud|gameplay]            Scaffold a Luau mod project
  orion check <mod_dir>                                 Validate manifest & compile-check Luau
  orion build <mod_dir> [--out FILE] [--debug]          Compile .luau -> .luauc & pack closed .orionmod
  orion build-data <manifest> [--out DIR] [--install]   Build declarative MBIN/asset mod via OrionModBuilder
  orion pack <mod_dir> <out.pak>                        Pack loose NMS gamedata into HGPAK .pak
  orion merge <mod_dirs...> --out <dir> [--pak OUT]     Merge multiple mods & resolve MBIN conflicts
  orion convert <model> --id <ID> --out <DIR>           Convert 3D model (OBJ/GLB/FBX/STL) to NMS
  orion compile-shader <in.glsl> <out.spv>              Compile GLSL shader to Vulkan SPIR-V via glslang
  orion install [--game-dir DIR] [--platform auto]      Install winmm.dll Luau auto-loader into NMS
  orion uninstall [--game-dir DIR]                      Uninstall auto-loader
  orion backup-saves [--tag TAG]                        Create SaveGuard backup
  orion list-saves                                      List SaveGuard backups
  orion restore-saves <backup_id>                       Restore SaveGuard backup
  orion test [orionmod_path]                            Run headless C++ + Luau runtime test suite
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LUAUC_EXE = ROOT / "sdk" / "compiler" / "orion_luauc.exe"
INSTALLER_EXE = ROOT / "sdk" / "compiler" / "OrionModInstaller.exe"
GLSLANG_EXE = ROOT / "toolchain" / "shaders" / "glslang.exe"
TESTS_EXE = ROOT / "runtime" / "tests" / "orion_luau_tests.exe"
TYPES_FILE = ROOT / "sdk" / "luau" / "types" / "orion.v1.d.luau"
DIST_DIR = ROOT / "sdk" / "dist"


def cmd_new(args: argparse.Namespace) -> int:
    mod_name: str = args.name
    mod_type: str = getattr(args, "type", "luau") or "luau"
    mod_id = "".join(c.lower() if c.isalnum() else "_" for c in mod_name).strip("_") or "my_mod"
    target = Path(args.dir) / mod_name if args.dir else ROOT / "mods" / mod_name

    if mod_type in ("patch", "asset"):
        (target / "GLOBALS").mkdir(parents=True, exist_ok=True)
        if mod_type == "asset":
            for sub in ("MODELS", "TEXTURES", "AUDIO"):
                (target / sub).mkdir(parents=True, exist_ok=True)
        meta = {
            "id": mod_id,
            "name": mod_name,
            "version": "1.0.0",
            "author": args.author,
            "profile": mod_type,
        }
        (target / "mod_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        (target / "README.md").write_text(
            f"# {mod_name} (Zero-Runtime {mod_type})\n\n"
            f"Deploy directly to `GAMEDATA/MODS/{mod_name}/` (no DLLs required).\n",
            encoding="utf-8",
        )
        print(f"[orion new] Created Zero-Runtime '{mod_type}' mod '{mod_name}' at {target}")
        return 0

    (target / "src").mkdir(parents=True, exist_ok=True)
    (target / ".orion").mkdir(parents=True, exist_ok=True)
    (target / "assets").mkdir(parents=True, exist_ok=True)
    if mod_type == "hybrid":
        for sub in ("GLOBALS", "MODELS", "TEXTURES", "AUDIO"):
            (target / sub).mkdir(parents=True, exist_ok=True)

    if TYPES_FILE.exists():
        shutil.copy2(TYPES_FILE, target / ".orion" / "orion.v1.d.luau")

    manifest = {
        "id": mod_id,
        "name": mod_name,
        "version": "1.0.0",
        "author": args.author,
        "api_version": "1.0",
        "entry": "main",
        "max_frame_budget_ms": 0.5,
        "max_memory_mb": 32,
        "permissions": [],
        "codegen": ["main"] if args.template == "gameplay" else [],
    }
    (target / "orion_mod.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    luaurc = {"languageMode": "strict", "aliases": {"orion": ".orion/orion.v1.d.luau"}}
    (target / ".luaurc").write_text(json.dumps(luaurc, indent=2) + "\n", encoding="utf-8")

    if args.template == "gameplay":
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
    (target / "src" / "main.luau").write_text(main_src, encoding="utf-8")
    print(f"[orion new] Created Luau mod '{mod_name}' ({args.template}) at {target}")
    return 0


_ALLOWED_PERMISSIONS = {"unsafe.memory", "unsafe.hooks", "native.extension"}


def _validate_manifest_schema(data: dict, mpath: Path, cmd_name: str) -> bool:
    import re

    profile = str(data.get("profile", "hybrid")).strip().lower()
    req_fields = ("id", "version", "api_version", "entry") if profile == "luau" else ("id", "version", "api_version")
    for req in req_fields:
        if req not in data or not isinstance(data[req], str) or not data[req].strip():
            print(f"[orion {cmd_name}] Manifest missing or invalid '{req}': {mpath}", file=sys.stderr)
            return False
    if not re.match(r"^[a-z0-9_]+$", data["id"]):
        print(f"[orion {cmd_name}] Manifest 'id' must match ^[a-z0-9_]+$: {data['id']}", file=sys.stderr)
        return False
    if data["api_version"] != "1.0":
        print(f"[orion {cmd_name}] Unsupported api_version '{data['api_version']}' (expected '1.0')", file=sys.stderr)
        return False
    if "max_frame_budget_ms" in data:
        v = data["max_frame_budget_ms"]
        if not isinstance(v, (int, float)) or not (0.05 <= float(v) <= 10.0):
            print(f"[orion {cmd_name}] 'max_frame_budget_ms' must be between 0.05 and 10.0", file=sys.stderr)
            return False
    if "max_memory_mb" in data:
        v = data["max_memory_mb"]
        if not isinstance(v, (int, float)) or not (4 <= float(v) <= 512):
            print(f"[orion {cmd_name}] 'max_memory_mb' must be between 4 and 512", file=sys.stderr)
            return False
    if "permissions" in data:
        perms = data["permissions"]
        if not isinstance(perms, list) or any(p not in _ALLOWED_PERMISSIONS for p in perms):
            print(f"[orion {cmd_name}] Invalid 'permissions' in {mpath}; allowed: {sorted(_ALLOWED_PERMISSIONS)}", file=sys.stderr)
            return False
    return True


def _load_mod_manifest(mod_dir: Path, cmd_name: str) -> dict | None:
    mpath = mod_dir / "orion_mod.json"
    if not mpath.exists():
        print(f"[orion {cmd_name}] Missing {mpath}", file=sys.stderr)
        return None
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[orion {cmd_name}] Invalid JSON in {mpath}: {exc}", file=sys.stderr)
        return None
    if not isinstance(data, dict) or not _validate_manifest_schema(data, mpath, cmd_name):
        return None
    return data


def cmd_build(args: argparse.Namespace) -> int:
    if not LUAUC_EXE.exists():
        print(f"[orion build] ERROR: {LUAUC_EXE} not found. Run build.bat first.", file=sys.stderr)
        return 1
    mod_dir = Path(args.mod_dir).resolve()
    manifest = _load_mod_manifest(mod_dir, "build")
    if manifest is None:
        return 1
    out_file = Path(args.out).resolve() if args.out else (ROOT / "mods" / f"{manifest['id']}.orionmod")
    cmd = [str(LUAUC_EXE), str(mod_dir), str(out_file)]
    if args.debug:
        cmd.append("--debug")
    return subprocess.run(cmd).returncode


def cmd_build_data(args: argparse.Namespace) -> int:
    from toolchain.platform.mod_sdk import OrionModBuilder

    builder = OrionModBuilder.from_manifest(args.manifest, out_mod_dir=args.out)
    report = builder.build()
    if args.pak:
        report["pak"] = builder.pack_to_pak(args.pak if args.pak is not True else None)
    if args.install:
        report["installed_to"] = str(builder.install())
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    if not LUAUC_EXE.exists():
        print(f"[orion check] ERROR: {LUAUC_EXE} not found. Run build.bat first.", file=sys.stderr)
        return 1
    mod_dir = Path(args.mod_dir).resolve()
    data = _load_mod_manifest(mod_dir, "check")
    if data is None:
        return 1
    for req in ("id", "version", "api_version", "entry"):
        if req not in data:
            print(f"[orion check] Manifest missing '{req}'", file=sys.stderr)
            return 2
    tmp_out = mod_dir / ".check_tmp.orionmod"
    rc = subprocess.run([str(LUAUC_EXE), str(mod_dir), str(tmp_out)]).returncode
    tmp_out.unlink(missing_ok=True)
    if rc == 0:
        print(f"[orion check] OK: {data['id']} v{data['version']} (api v{data['api_version']})")
    return rc


def cmd_pack(args: argparse.Namespace) -> int:
    from toolchain.orion_pak import pack_directory

    info = pack_directory(args.mod_dir, args.out_pak, compress=not args.no_compress)
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def cmd_pak(args: argparse.Namespace) -> int:
    from toolchain.orion_pak import OrionPak, PakVFS
    from toolchain.ui_tokens.config import detect_nms_game_dir

    action = args.pak_action
    if action == "search":
        nms = detect_nms_game_dir()
        if not nms:
            print("[orion pak] Could not detect No Man's Sky directory.", file=sys.stderr)
            return 1
        cache = ROOT / "runtime" / "cache" / "pcbanks_index.json"
        with PakVFS(Path(nms) / "GAMEDATA" / "PCBANKS", cache_path=cache) as vfs:
            hits = vfs.glob(args.pattern or "*")
            for h in hits[: args.limit]:
                print(f"[{vfs.locate(h)}] {h}")
            if len(hits) > args.limit:
                print(f"... ({len(hits)} total matches; pass --limit to show more)")
        return 0

    pak_path = Path(args.pak_file)
    with OrionPak(pak_path) as pak:
        if action == "info":
            print(json.dumps(pak.verify(check_chunks=False), indent=2, ensure_ascii=False))
        elif action == "verify":
            rep = pak.verify(check_chunks=True)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep["valid"] else 1
        elif action == "list":
            hits = pak.list_files(args.pattern)
            for h in hits[: args.limit]:
                print(h)
            if len(hits) > args.limit:
                print(f"... ({len(hits)} total files)")
        elif action == "extract":
            targets = pak.list_files(args.pattern) if args.pattern else pak.filenames
            written = pak.extract(targets, args.out)
            print(f"[orion pak] Extracted {len(written)} file(s) to {args.out}")
    return 0


def cmd_preview_pak(args: argparse.Namespace) -> int:
    from toolchain.platform.pak_preview import export_pak_preview

    hidden_set = {p.strip() for p in (args.hidden_ui or "").split(",") if p.strip()} or None
    res = export_pak_preview(
        args.vpath,
        Path(args.out_dir),
        game_dir=Path(args.game_dir) if args.game_dir else None,
        anim_override=args.anim,
        hidden_ui_paths=hidden_set,
        audio_seed=int(args.seed or 0),
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_extract_pak(args: argparse.Namespace) -> int:
    from toolchain.platform.pak_preview import extract_pak_items_to_dir

    written = extract_pak_items_to_dir(
        args.vpaths,
        Path(args.out_dir),
        game_dir=Path(args.game_dir) if args.game_dir else None,
        with_deps=bool(args.with_deps),
    )
    print(json.dumps({"ok": True, "extracted": written}, ensure_ascii=False))
    return 0


def cmd_asset(args: argparse.Namespace) -> int:
    from toolchain.platform.project_assets import ProjectAssetManager

    mgr = ProjectAssetManager(
        args.project_dir,
        game_dir=Path(args.game_dir) if getattr(args, "game_dir", None) else None,
    )
    act = args.asset_action
    if act == "add":
        if not args.vpaths and not args.folder:
            print(json.dumps({"ok": False, "error": "Provide at least one vpath or --folder"}))
            return 2

        def _progress(i: int, n: int, vp: str) -> None:
            print(f"[orion asset] {i}/{n} {vp}", file=sys.stderr, flush=True)

        res = mgr.add_assets(
            args.vpaths,
            with_deps=not args.no_deps,
            convert_mbin=not args.no_convert,
            max_files=args.max_files,
            folders=args.folder,
            recursive=not args.no_recursive,
            progress=_progress,
        )
    elif act == "status":
        res = mgr.status(check_game=bool(args.check_game))
    elif act == "build":
        res = mgr.build(
            package_mode=args.mode,
            install=bool(args.install),
            clean=bool(args.clean),
            include_unmodified=bool(args.include_unmodified),
        )
    elif act == "sync":
        res = mgr.sync_update(dry_run=bool(args.dry_run))
    else:
        print(json.dumps({"ok": False, "error": f"Unknown asset action: {act}"}))
        return 2

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok", True) else 1


def cmd_export_asset(args: argparse.Namespace) -> int:
    from toolchain.platform.pak_preview import export_organized_asset

    res = export_organized_asset(
        args.vpath,
        Path(args.out_dir),
        game_dir=Path(args.game_dir) if args.game_dir else None,
        organized=not args.flat_pcbanks,
        create_subfolder=not args.no_subfolder,
        include_geometry=not args.no_geometry,
        include_materials=not args.no_materials,
        include_animations=not args.no_animations,
        convert_dds_to_png=bool(args.dds_to_png),
        decompile_mxml=bool(args.to_mxml),
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    from toolchain.platform.mod_merger import ModConflictMerger

    rep = ModConflictMerger().merge_mods(args.mod_dirs, args.out, out_pak=args.pak, compress_pak=not args.no_compress)
    print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
    return 0


def _load_json_arg(raw: Optional[str]) -> Any:
    if not raw:
        return None
    s = raw.strip()
    if s.startswith("@"):
        return json.loads(Path(s[1:]).read_text(encoding="utf-8"))
    p = Path(s)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(s)


def cmd_convert(args: argparse.Namespace) -> int:
    from toolchain.platform.model_converter import convert_to_nms_mod

    bone_map = _load_json_arg(getattr(args, "bone_map", None))
    anim_specs = _load_json_arg(getattr(args, "anim_specs", None))

    res = convert_to_nms_mod(
        args.model,
        args.id,
        Path(args.out),
        display_name=args.display_name,
        target_height=args.height,
        rotate_x_deg=args.rotate_x,
        rotate_y_deg=args.rotate_y,
        textures_dir=args.textures_dir,
        diffuse_tex=args.diffuse,
        normal_tex=args.normal,
        masks_tex=args.masks,
        texture_size=args.texture_size,
        collision_mode=args.collision,
        auto_animate=args.animate,
        make_buildable=not args.no_buildable,
        role=getattr(args, "role", "prop") or "prop",
        bone_map=bone_map,
        anim_specs=anim_specs,
        attach_anims=getattr(args, "attach_anim", None),
        preview_out=getattr(args, "preview", None),
    )
    print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    return 0


def cmd_inspect_model(args: argparse.Namespace) -> int:
    from toolchain.platform.model_converter import inspect_source_model

    res = inspect_source_model(
        args.model,
        target_height=float(args.height),
        rotate_x_deg=float(args.rotate_x),
        rotate_y_deg=float(args.rotate_y),
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def _parse_vec3_csv(raw: Optional[str], default: tuple[float, float, float]) -> tuple[float, float, float]:
    if not raw:
        return default
    parts = [float(x.strip()) for x in raw.split(",") if x.strip()]
    while len(parts) < 3:
        parts.append(default[len(parts)])
    return (parts[0], parts[1], parts[2])


def cmd_scene_inspect(args: argparse.Namespace) -> int:
    from toolchain.platform.nms_scene_editor import NmsSceneEditor

    ed = NmsSceneEditor(args.scene, mod_root=getattr(args, "mod_root", None))
    info = ed.inspect()
    info["luau_snippet"] = ed.generate_luau_bindings()
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def cmd_scene_edit(args: argparse.Namespace) -> int:
    from toolchain.platform.nms_scene_editor import NmsSceneEditor

    ed = NmsSceneEditor(args.scene, mod_root=getattr(args, "mod_root", None))
    if getattr(args, "add_locator", None):
        ed.add_locator(
            args.add_locator,
            parent=getattr(args, "parent", None),
            pos=_parse_vec3_csv(getattr(args, "pos", None), (0.0, 0.0, 0.0)),
            rot_deg=_parse_vec3_csv(getattr(args, "rot", None), (0.0, 0.0, 0.0)),
        )
    if getattr(args, "add_light", None):
        ed.add_light(
            args.add_light,
            parent=getattr(args, "parent", None),
            pos=_parse_vec3_csv(getattr(args, "pos", None), (0.0, 1.0, 0.0)),
        )
    if getattr(args, "set_transform", None):
        ed.update_node_transform(
            args.set_transform,
            pos=_parse_vec3_csv(getattr(args, "pos", None), (0.0, 0.0, 0.0)) if getattr(args, "pos", None) else None,
            rot_deg=_parse_vec3_csv(getattr(args, "rot", None), (0.0, 0.0, 0.0)) if getattr(args, "rot", None) else None,
            scale=_parse_vec3_csv(getattr(args, "scale", None), (1.0, 1.0, 1.0)) if getattr(args, "scale", None) else None,
        )
    for anim_file in (getattr(args, "attach_anim", None) or []):
        ed.attach_animations_from_file(
            anim_file,
            anim_name=getattr(args, "anim_name", None),
            anim_type=getattr(args, "anim_type", "Loop") or "Loop",
            speed=float(getattr(args, "speed", 1.0) or 1.0),
        )
    anim_specs = _load_json_arg(getattr(args, "anim_specs", None))
    if anim_specs:
        ed.attach_animations_from_specs(anim_specs)

    res = ed.save(validate=True)
    if getattr(args, "preview", None):
        from toolchain.platform.nms_previewer import inspect_nms_scene, render_nms_inspection_sheet
        insp = inspect_nms_scene(ed.scene_path, ed.mod_root, registry=ed.reg)
        render_nms_inspection_sheet(insp, Path(args.preview))
        res["preview_png"] = str(args.preview)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def cmd_mbin(args: argparse.Namespace) -> int:
    from toolchain.mbin import MBINDocument, MBINHeader, SchemaRegistry, read_mbin, write_mbin
    from toolchain.mbin.mxml import from_mxml, to_mxml
    from toolchain.mbin.types import MBIN_MAGIC_V3300, MBIN_VERSION_V3300

    action = args.mbin_action
    reg = SchemaRegistry.load_or_extract()

    if action == "decompile":
        src = Path(args.target).resolve()
        out = Path(args.out).resolve() if args.out else src.with_suffix(".MXML")
        doc = read_mbin(src, reg)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(to_mxml(doc, reg), encoding="utf-8")
        print(json.dumps({"ok": True, "action": "decompile", "source": str(src), "out": str(out), "template": doc.template_name}, indent=2))
        return 0

    if action == "compile":
        src = Path(args.target).resolve()
        out = Path(args.out).resolve() if args.out else src.with_suffix(".MBIN")
        doc = from_mxml(src.read_text(encoding="utf-8"), reg)
        out.parent.mkdir(parents=True, exist_ok=True)
        write_mbin(doc, out, reg)
        print(json.dumps({"ok": True, "action": "compile", "source": str(src), "out": str(out), "template": doc.template_name}, indent=2))
        return 0

    if action == "regenerate":
        target = Path(args.target).resolve()
        compiled: list[str] = []
        errors: list[str] = []
        if target.is_file():
            files = [target]
        else:
            files = sorted(target.rglob("*.MXML")) + sorted(target.rglob("*.mxml"))
            seen: set[Path] = set()
            uniq: list[Path] = []
            for f in files:
                if f not in seen:
                    seen.add(f)
                    uniq.append(f)
            files = uniq
            if not files:
                files = sorted(target.rglob("*.MBIN")) + sorted(target.rglob("*.mbin"))
        for f in files:
            try:
                if f.suffix.lower() == ".mxml":
                    doc = from_mxml(f.read_text(encoding="utf-8"), reg)
                    out_mbin = f.with_suffix(".MBIN")
                    write_mbin(doc, out_mbin, reg)
                    compiled.append(str(out_mbin))
                elif f.suffix.lower() == ".mbin" and not f.name.lower().endswith(".geometry.mbin.pc"):
                    doc = read_mbin(f, reg)
                    write_mbin(doc, f, reg)
                    compiled.append(str(f))
            except Exception as ex:
                errors.append(f"{f.name}: {ex}")
        print(json.dumps({"ok": len(errors) == 0, "action": "regenerate", "count": len(compiled), "files": compiled, "errors": errors}, indent=2))
        return 0 if not errors else 1

    if action == "create":
        tpl = args.template or "cGcProductTable"
        schema = reg.get_by_name(tpl) or reg.get_by_name("c" + tpl)
        if schema is None:
            print(json.dumps({"ok": False, "error": f"Template '{tpl}' not found in NMS.exe RTTI schema."}))
            return 1
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        doc = MBINDocument(
            template_name=schema.name,
            header=MBINHeader(magic=MBIN_MAGIC_V3300, version=MBIN_VERSION_V3300, name_hash=schema.name_hash, guid=schema.guid),
            data={},
        )
        write_mbin(doc, out, reg)
        mxml_out = out.with_suffix(".MXML")
        mxml_out.write_text(to_mxml(read_mbin(out, reg), reg), encoding="utf-8")
        print(json.dumps({"ok": True, "action": "create", "template": schema.name, "mbin": str(out), "mxml": str(mxml_out)}, indent=2))
        return 0

    if action == "convert-tex":
        from PIL import Image
        from toolchain.platform.procedural_3d import save_image_as_dds, save_image_as_bc1_dds, save_image_as_ati2_dds

        src = Path(args.target).resolve()
        out = Path(args.out).resolve() if args.out else src.with_suffix(".DDS")
        out.parent.mkdir(parents=True, exist_ok=True)
        sz = max(64, int(args.size))
        im = Image.open(src).convert("RGBA")
        kind = (args.kind or "diffuse").lower()
        if kind == "normal":
            save_image_as_ati2_dds(im, out, size=sz)
        elif kind in ("diffuse", "masks"):
            save_image_as_bc1_dds(im, out, size=sz)
        else:
            save_image_as_dds(im.resize((sz, sz), Image.Resampling.LANCZOS), out)
        print(json.dumps({"ok": True, "action": "convert-tex", "kind": kind, "size": sz, "out": str(out)}, indent=2))
        return 0

    return 1


def cmd_compile_shader(args: argparse.Namespace) -> int:
    if not GLSLANG_EXE.exists():
        print(f"[orion compile-shader] Missing {GLSLANG_EXE}", file=sys.stderr)
        return 1
    return subprocess.run([str(GLSLANG_EXE), "-V", args.input, "-o", args.output]).returncode


def _install_mod_package(mod_path: Path, game_dir: Path | None) -> int:
    import shutil
    from toolchain.ui_tokens.config import detect_nms_game_dir

    if not mod_path.exists():
        print(f"[orion install-mod] Mod package not found: {mod_path}", file=sys.stderr)
        return 1
    target_game = game_dir or detect_nms_game_dir()
    if not target_game:
        print("[orion install-mod] Could not detect No Man's Sky directory. Pass --game-dir.", file=sys.stderr)
        return 1
    mods_dst = target_game / "GAMEDATA" / "MODS"
    mods_dst.mkdir(parents=True, exist_ok=True)
    dst_file = mods_dst / mod_path.name
    shutil.copy2(mod_path, dst_file)
    print(json.dumps({"ok": True, "installed_mod": str(dst_file)}, indent=2))
    return 0


def cmd_install_runtime(args: argparse.Namespace) -> int:
    from toolchain.scripts.orion_installer import install

    return install(Path(args.game_dir) if args.game_dir else None, platform=args.platform)


def cmd_install_mod(args: argparse.Namespace) -> int:
    return _install_mod_package(Path(args.mod_package), Path(args.game_dir) if args.game_dir else None)


def cmd_install(args: argparse.Namespace) -> int:
    if getattr(args, "target", None):
        return _install_mod_package(Path(args.target), Path(args.game_dir) if args.game_dir else None)
    return cmd_install_runtime(args)


def cmd_uninstall(args: argparse.Namespace) -> int:
    from toolchain.scripts.orion_installer import uninstall

    return uninstall(Path(args.game_dir) if args.game_dir else None)


def cmd_backup_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    sg = SaveGuard(save_dir=args.save_dir, backup_root=args.backup_root)
    rec = sg.create_backup(tag=args.tag, profile=args.profile)
    print(json.dumps({
        "backup_id": rec.backup_id,
        "path": str(rec.path),
        "files": rec.file_count,
        "bytes": rec.total_bytes,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_list_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    print(json.dumps(SaveGuard(backup_root=args.backup_root).list_backups(), indent=2, ensure_ascii=False))
    return 0


def cmd_restore_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    sg = SaveGuard(save_dir=args.save_dir, backup_root=args.backup_root)
    res = sg.restore_backup(args.backup_id, create_pre_restore_safety=not args.no_safety)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    telemetry_dir = ROOT / "runtime" / "telemetry"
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


def cmd_validate(_args: argparse.Namespace) -> int:
    return subprocess.run(
        [sys.executable, str(ROOT / "toolchain" / "scripts" / "validate.py")],
        cwd=str(ROOT),
    ).returncode


def cmd_docs(args: argparse.Namespace) -> int:
    if args.serve:
        from toolchain.scripts.docs_server import serve_docs
        return serve_docs(port=args.port, open_browser=not args.no_open)
    from toolchain.scripts.build_docs_site import build_docs_site
    p = build_docs_site()
    print(f"[orion docs] Generated: {p}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """Export player-ready packages for CurseForge/Vortex/Thunderstore OR 1-click Standalone bundles."""
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    winmm_dll = ROOT / "runtime" / "winmm.dll"
    core_dll = ROOT / "runtime" / "OrionCore.dll"
    offsets_ini = ROOT / "mods" / "orion_offsets.ini"
    if not offsets_ini.exists():
        offsets_ini = ROOT / "runtime" / "orion_offsets.ini"

    if args.runtime:
        if not winmm_dll.exists() or not core_dll.exists():
            print("[orion export] Missing runtime DLLs. Run build.bat first.", file=sys.stderr)
            return 1
        out_zip = DIST_DIR / "OrionCore-Runtime-v5.0.0.zip"
        pkg_manifest = {
            "name": "OrionCore",
            "version_number": "5.0.0",
            "description": "Zero-Python Luau modding runtime for No Man's Sky (Portable Mode).",
            "dependencies": [],
        }
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(winmm_dll, "Binaries/winmm.dll")
            zf.write(core_dll, "Binaries/OrionCore.dll")
            if offsets_ini.exists():
                zf.write(offsets_ini, "GAMEDATA/MODS/orion_offsets.ini")
            zf.writestr("manifest.json", json.dumps(pkg_manifest, indent=2))
        print(f"[orion export] Built shared dependency runtime: {out_zip}")
        return 0

    if not args.mod_dir:
        print("[orion export] Provide <mod_dir> or --runtime", file=sys.stderr)
        return 1

    mod_dir = Path(args.mod_dir).resolve()
    has_luau = any(mod_dir.rglob("*.luau"))
    meta_path = mod_dir / "mod_meta.json"
    manifest_path = mod_dir / "orion_mod.json"

    # Zero-Runtime export (patch / asset without Luau or DLLs)
    if not has_luau and (meta_path.exists() or manifest_path.exists()):
        meta = json.loads((meta_path if meta_path.exists() else manifest_path).read_text(encoding="utf-8"))
        mod_name = meta.get("name") or mod_dir.name
        mod_id = meta.get("id") or mod_name
        mod_ver = meta.get("version", "1.0.0")
        out_zip = DIST_DIR / f"{mod_id}-v{mod_ver}-ZeroRuntime.zip"
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(mod_dir.rglob("*")):
                if not f.is_file():
                    continue
                rel = f.relative_to(mod_dir)
                if any(part.startswith(".") for part in rel.parts) or f.name in ("orion_mod.json", "project.orionproj", "mod_meta.json", ".luaurc"):
                    continue
                zf.write(f, f"{mod_name}/{rel.as_posix()}")
        print(f"[orion export] Built Zero-Runtime Nexus/Vortex package (no DLLs): {out_zip}")
        return 0

    if not LUAUC_EXE.exists():
        print(f"[orion export] ERROR: {LUAUC_EXE} not found. Run build.bat first.", file=sys.stderr)
        return 1
    manifest = _load_mod_manifest(mod_dir, "export")
    if manifest is None:
        return 1
    mod_id = manifest["id"]
    mod_ver = manifest.get("version", "1.0.0")
    tmp_pkg = DIST_DIR / f"{mod_id}.orionmod"
    rc = subprocess.run([str(LUAUC_EXE), str(mod_dir), str(tmp_pkg)]).returncode
    if rc != 0:
        return rc

    if args.mode == "manager":
        out_zip = DIST_DIR / f"{mod_id}-v{mod_ver}-ModManager.zip"
        dep_manifest = {
            "name": manifest.get("name", mod_id),
            "version_number": mod_ver,
            "description": f"Orion NLM mod ({mod_id})",
            "dependencies": ["OrionCore-OrionCore-5.0.0"],
        }
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_pkg, f"GAMEDATA/MODS/{mod_id}.orionmod")
            zf.writestr("manifest.json", json.dumps(dep_manifest, indent=2))
        print(f"[orion export] Built CurseForge/Vortex/Thunderstore package: {out_zip}")
    else:
        if not winmm_dll.exists() or not core_dll.exists() or not INSTALLER_EXE.exists():
            print("[orion export] Missing runtime DLLs or OrionModInstaller.exe. Run build.bat first.", file=sys.stderr)
            return 1
        out_zip = DIST_DIR / f"{mod_id}-v{mod_ver}-Standalone.zip"
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(INSTALLER_EXE, f"Install_{mod_id}.exe")
            zf.write(winmm_dll, "Binaries/winmm.dll")
            zf.write(core_dll, "Binaries/OrionCore.dll")
            if offsets_ini.exists():
                zf.write(offsets_ini, "GAMEDATA/MODS/orion_offsets.ini")
            zf.write(tmp_pkg, f"GAMEDATA/MODS/{mod_id}.orionmod")
        print(f"[orion export] Built 1-click Standalone bundle (Mod + OrionCore): {out_zip}")

    tmp_pkg.unlink(missing_ok=True)
    return 0


def cmd_offsets(args: argparse.Namespace) -> int:
    import os
    import shutil

    sdk_offsets = ROOT / "mods" / "orion_offsets.ini"
    game_offsets = Path(args.game_dir) / "GAMEDATA" / "MODS" / "orion_offsets.ini" if args.game_dir else None

    if args.sync_to_sdk:
        if game_offsets and game_offsets.exists():
            sdk_offsets.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(game_offsets, sdk_offsets)
            print(f"[orion offsets] Synced {game_offsets} -> {sdk_offsets}")
        else:
            print("[orion offsets] No GAMEDATA/MODS/orion_offsets.ini found to sync.", file=sys.stderr)
            return 1

    if args.rebuild_dll:
        build_bat = ROOT / "build.bat"
        if not build_bat.exists():
            print(f"[orion offsets] build.bat not found at {build_bat}", file=sys.stderr)
            return 1
        rc = subprocess.run(["cmd", "/c", str(build_bat)], cwd=str(ROOT)).returncode
        if rc != 0:
            return rc

    target = game_offsets if (game_offsets and game_offsets.exists()) else sdk_offsets
    print(f"[orion offsets] Active config: {target}")
    if args.edit and target.exists():
        os.startfile(str(target))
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


def cmd_exml_patch(args: argparse.Namespace) -> int:
    from toolchain.platform.exml_diff import generate_exml_patch, route_nms_mod_path

    out_path = Path(args.out)
    if args.project_dir:
        routed = route_nms_mod_path(out_path.name)
        out_path = Path(args.project_dir).resolve() / routed
    res = generate_exml_patch(Path(args.original).resolve(), Path(args.modified).resolve(), out_path)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_loctable(args: argparse.Namespace) -> int:
    from toolchain.platform.exml_diff import generate_loctable_mxml

    entries = json.loads(Path(args.entries_json).read_text(encoding="utf-8"))
    out_path = Path(args.project_dir).resolve() / "LocTable.MXML"
    res_path = generate_loctable_mxml(entries, out_path)
    print(json.dumps({"ok": True, "loctable": str(res_path)}, ensure_ascii=False))
    return 0


def cmd_hot_reload(args: argparse.Namespace) -> int:
    from toolchain.platform.exml_diff import set_hot_reload_mod_globals
    from toolchain.ui_tokens.config import detect_nms_game_dir

    game_dir = Path(args.game_dir).resolve() if args.game_dir else detect_nms_game_dir()
    if not game_dir:
        print("[orion hot-reload] Could not detect No Man's Sky directory.", file=sys.stderr)
        return 1
    res = set_hot_reload_mod_globals(game_dir, enabled=not args.disable)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_export_exml(args: argparse.Namespace) -> int:
    from toolchain.platform.exml_diff import export_runtime_globals_to_exml

    diffs = json.loads(Path(args.diffs_json).read_text(encoding="utf-8"))
    if isinstance(diffs, dict):
        diffs = diffs.get("diffs") or diffs.get("globals") or []
    res = export_runtime_globals_to_exml(diffs, Path(args.out_mod_dir).resolve())
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_validate_assets(args: argparse.Namespace) -> int:
    from toolchain.platform.exml_diff import validate_project_asset_refs

    res = validate_project_asset_refs(Path(args.project_dir).resolve(), Path(args.game_dir).resolve() if args.game_dir else None)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def cmd_add_item(args: argparse.Namespace) -> int:
    from toolchain.platform.exml_diff import create_additive_item_template

    res = create_additive_item_template(Path(args.project_dir).resolve(), args.item_id, args.name, args.desc)
    print(json.dumps(res, indent=2, ensure_ascii=False))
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


def cmd_build_dryrun(args: argparse.Namespace) -> int:
    from toolchain.platform.studio_tools import run_build_dryrun

    res = run_build_dryrun(args.project_dir, game_dir=args.game_dir)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    from toolchain.platform.auto_sync import check_and_sync

    rep = check_and_sync(
        force=args.force,
        skip_reflect=args.skip_reflect,
        skip_mods=args.skip_mods,
        nms_dir=Path(args.game_dir) if args.game_dir else None,
    )
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep.get("ok") else 1


def cmd_test(args: argparse.Namespace) -> int:
    if not TESTS_EXE.exists():
        print(f"[orion test] ERROR: {TESTS_EXE} not found. Run build.bat first.", file=sys.stderr)
        return 1
    cmd = [str(TESTS_EXE)]
    if args.orionmod:
        cmd.append(str(Path(args.orionmod).resolve()))
    elif (ROOT / "mods" / "nanite_hud.orionmod").exists():
        cmd.append(str(ROOT / "mods" / "nanite_hud.orionmod"))
    return subprocess.run(cmd).returncode


def cmd_preview_model(args: argparse.Namespace) -> int:
    """Decode any local 3D model (.FBX/.GLB/.GLTF/.OBJ/.STL/.ZIP) + embedded textures for Orion Studio 3D preview."""
    from toolchain.platform.model_converter import (
        extract_embedded_textures,
        load_any_model,
        normalize_model,
    )

    src_path = Path(args.model).resolve()
    if not src_path.exists():
        print(f"Error: model file not found: {src_path}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    model = load_any_model(src_path)
    target_h = float(args.height) if getattr(args, "height", None) else 2.0
    normalize_model(
        model,
        target_height=target_h,
        rotate_x_deg=float(getattr(args, "rotate_x", 0.0) or 0.0),
        rotate_y_deg=float(getattr(args, "rotate_y", 0.0) or 0.0),
    )

    tex_dir = out_dir / "textures"
    embedded = extract_embedded_textures(src_path, tex_dir)
    found_tex_dir = ""
    # Also scan sidecar textures/ folders (e.g. Turrent/source/aaturret.fbx -> Turrent/textures/)
    from toolchain.platform.procedural_3d import _classify_pbr_texture
    for cand_dir in (src_path.parent / "textures", src_path.parent / "Textures", src_path.parent.parent / "textures", src_path.parent.parent / "Textures"):
        if cand_dir.is_dir():
            matched_any = False
            for fp in sorted(cand_dir.iterdir()):
                if fp.suffix.lower() not in (".png", ".jpg", ".jpeg", ".tga", ".bmp", ".webp"):
                    continue
                grp, role = _classify_pbr_texture(fp)
                if role in ("diffuse", "normal", "masks"):
                    embedded.setdefault(grp.upper(), {}).setdefault(role, fp)
                    matched_any = True
            if matched_any and not found_tex_dir:
                found_tex_dir = str(cand_dir)

    all_positions: list[float] = []
    all_indices: list[int] = []
    submeshes_json: list[dict[str, object]] = []
    v_offset = 0

    first_diffuse = ""
    first_normal = ""
    first_masks = ""
    for slots in embedded.values():
        if not first_diffuse and "diffuse" in slots:
            first_diffuse = str(slots["diffuse"])
        if not first_normal and "normal" in slots:
            first_normal = str(slots["normal"])
        if not first_masks and "masks" in slots:
            first_masks = str(slots["masks"])

    for sm_name, sm in model.submeshes.items():
        if not sm.vertices or not sm.indices:
            continue
        sm_pos: list[float] = []
        for vx, vy, vz in sm.vertices:
            sm_pos.extend((round(float(vx), 5), round(float(vy), 5), round(float(vz), 5)))
            all_positions.extend((round(float(vx), 5), round(float(vy), 5), round(float(vz), 5)))
        sm_idx = [int(i) for i in sm.indices]
        all_indices.extend(i + v_offset for i in sm_idx)
        v_offset += len(sm.vertices)

        sm_uvs: list[float] = []
        for u, v in sm.uvs:
            sm_uvs.extend((round(float(u), 5), round(float(v), 5)))

        diff_png = ""
        mat_key = (sm.material_name or "").upper()
        if sm_name in embedded and "diffuse" in embedded[sm_name]:
            diff_png = str(embedded[sm_name]["diffuse"])
        elif mat_key and mat_key in embedded and "diffuse" in embedded[mat_key]:
            diff_png = str(embedded[mat_key]["diffuse"])
        elif first_diffuse:
            diff_png = first_diffuse

        submeshes_json.append({
            "name": sm_name,
            "parent_bone": sm.parent_bone or "",
            "vertices": len(sm.vertices),
            "triangles": len(sm.indices) // 3,
            "positions": sm_pos,
            "indices": sm_idx,
            "uvs": sm_uvs,
            "diffuse_png": diff_png,
            "base_rgba": [round(float(c), 4) for c in sm.color_rgba],
        })

    detected_clips = []
    suf = src_path.suffix.lower()
    if suf in (".glb", ".gltf"):
        try:
            from toolchain.platform.model_converter import extract_gltf_animations
            detected_clips = [
                {"name": c.name, "frame_count": c.frame_count, "tracks": [t.node_name for t in c.tracks]}
                for c in extract_gltf_animations(src_path)
            ]
        except Exception:
            detected_clips = []
    elif suf == ".fbx":
        try:
            from toolchain.platform.model_converter import extract_fbx_animations
            detected_clips = [
                {"name": c.name, "frame_count": c.frame_count, "tracks": [t.node_name for t in c.tracks]}
                for c in extract_fbx_animations(src_path)
            ]
        except Exception:
            detected_clips = []

    ext_label = src_path.suffix.lstrip(".").upper() or "3D"
    mesh_payload = {
        "positions": all_positions,
        "indices": all_indices,
        "vertex_count": len(all_positions) // 3,
        "triangle_count": len(all_indices) // 3,
        "submesh_count": len(submeshes_json),
        "joint_count": len(model.bones),
        "bones": [{"name": b.name, "parent": b.parent or "", "pos": [round(float(x), 4) for x in b.pos]} for b in model.bones],
        "material_count": len(submeshes_json),
        "format": f"{ext_label} Model",
        "scene_vpath": str(src_path),
        "active_anim": detected_clips[0]["name"] if detected_clips else "",
        "submeshes": submeshes_json,
        "anim_clips": detected_clips,
        "frames": [],
    }
    mesh_json_path = out_dir / "mesh.json"
    mesh_json_path.write_text(json.dumps(mesh_payload), encoding="utf-8")

    result = {
        "mode": "3D",
        "mesh_json_path": str(mesh_json_path),
        "textures_dir": found_tex_dir,
        "multi_material": len(embedded) > 1,
        "embedded_diffuse": first_diffuse,
        "embedded_normal": first_normal,
        "embedded_masks": first_masks,
        "embedded_texture_count": sum(len(s) for s in embedded.values()),
    }
    print(json.dumps(result))
    return 0


def cmd_preview_nms_local(args: argparse.Namespace) -> int:
    """Decode a compiled local NMS .SCENE.MBIN / .GEOMETRY.MBIN.PC + .DDS + .ANIM.MBIN into mesh.json for Orion Studio."""
    from toolchain.platform.nms_previewer import _quat_mul, _quat_rot, euler_deg_to_quat, evaluate_anim_pose, inspect_nms_scene
    from toolchain.platform.nms_scene_editor import _infer_mod_root

    src_path = Path(args.file).resolve()
    if not src_path.exists():
        print(f"Error: NMS file not found: {src_path}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tex_out = out_dir / "textures"
    tex_out.mkdir(parents=True, exist_ok=True)

    # Resolve .SCENE.MBIN if user opened .GEOMETRY.MBIN.PC or .GEOMETRY.MBIN
    scene_path = src_path
    if not src_path.name.lower().endswith(".scene.mbin"):
        stem = src_path.name.split(".")[0]
        cand = src_path.parent / f"{stem}.SCENE.MBIN"
        if cand.exists():
            scene_path = cand
        else:
            scenes = list(src_path.parent.glob("*.SCENE.MBIN"))
            if scenes:
                scene_path = scenes[0]

    mod_root = _infer_mod_root(scene_path)
    insp = inspect_nms_scene(scene_path, mod_root)
    if len(insp.meshes) == 0 and scene_path.name.upper().endswith("_PLACEMENT.SCENE.MBIN"):
        base_stem = scene_path.name[:-len("_PLACEMENT.SCENE.MBIN")]
        sibling_scene = scene_path.parent / f"{base_stem}.SCENE.MBIN"
        if sibling_scene.exists():
            scene_path = sibling_scene
            insp = inspect_nms_scene(scene_path, mod_root)

    # Export decoded DDS textures as PNG for WPF/HelixViewport3D
    mat_png: dict[str, str] = {}
    for mat_vpath, mat_info in insp.materials.items():
        if mat_info.diffuse and mat_info.diffuse.image is not None:
            safe = "".join(c if c.isalnum() or c == "_" else "_" for c in Path(mat_vpath).stem)
            png_p = tex_out / f"{safe}.png"
            mat_info.diffuse.image.save(png_p)
            mat_png[mat_vpath.replace("\\", "/").lower()] = str(png_p)

    all_positions: list[float] = []
    all_indices: list[int] = []
    submeshes_json: list[dict[str, Any]] = []
    v_offset = 0

    for m in insp.meshes:
        sm_pos: list[float] = []
        for vx, vy, wz_raw in m.vertices:
            wx, wy, wz = round(float(vx), 5), round(float(vy), 5), round(float(wz_raw), 5)
            sm_pos.extend((wx, wy, wz))
            all_positions.extend((wx, wy, wz))
        sm_idx = [int(i) for i in m.indices]
        all_indices.extend(i + v_offset for i in sm_idx)
        v_offset += len(m.vertices)

        sm_uvs: list[float] = []
        for u, v in m.uvs:
            sm_uvs.extend((round(float(u), 5), round(float(v), 5)))

        mkey = m.material_vpath.replace("\\", "/").lower()
        diff_png = mat_png.get(mkey, "")
        col = list(m.material.base_rgba) if m.material else [1.0, 1.0, 1.0, 1.0]

        submeshes_json.append({
            "name": m.name,
            "positions": sm_pos,
            "indices": sm_idx,
            "uvs": sm_uvs,
            "diffuse_png": diff_png,
            "base_rgba": [round(float(c), 4) for c in col],
        })

    anim_clips_json = [
        {"name": cname, "vpath": cname, "frame_count": int(meta.get("FrameCount", 60))}
        for cname, meta in insp.anim_metadata.items()
    ]
    active_anim = getattr(args, "anim", None) or (anim_clips_json[0]["name"] if anim_clips_json else "")
    frames_out: list[list[float]] = []
    if active_anim and active_anim.upper() in insp.anim_metadata:
        anim_key = active_anim.upper()
        fcount = max(1, int(insp.anim_metadata[anim_key].get("FrameCount", 1)))
        sample_count = min(24, fcount)
        sampled_indices = (
            [round(i * (fcount - 1) / max(1, sample_count - 1)) for i in range(sample_count)]
            if sample_count > 1
            else [0]
        )
        joint_rest = {
            j.name: (j.world_pos, euler_deg_to_quat(*j.local_rot_deg))
            for j in insp.joints
        }
        for fidx in sampled_indices:
            pose = evaluate_anim_pose(insp, anim_key, fidx)
            frame_pos: list[float] = []
            for m in insp.meshes:
                if m.parent_bone and m.parent_bone in pose and getattr(m, "local_vertices", None):
                    jp, jq = pose[m.parent_bone]
                    for lx, ly, lz in m.local_vertices:
                        rx, ry, rz = _quat_rot(jq, (lx, ly, lz))
                        frame_pos.extend((round(jp[0] + rx, 5), round(jp[1] + ry, 5), round(jp[2] + rz, 5)))
                elif m.parent_bone and m.parent_bone in pose and m.parent_bone in joint_rest:
                    rp, rq = joint_rest[m.parent_bone]
                    inv_rq = (-rq[0], -rq[1], -rq[2], rq[3])
                    jp, jq = pose[m.parent_bone]
                    delta_q = _quat_mul(jq, inv_rq)
                    for wx, wy, wz in m.vertices:
                        rel = (wx - rp[0], wy - rp[1], wz - rp[2])
                        rx, ry, rz = _quat_rot(delta_q, rel)
                        frame_pos.extend((round(jp[0] + rx, 5), round(jp[1] + ry, 5), round(jp[2] + rz, 5)))
                else:
                    for vx, vy, vz in m.vertices:
                        frame_pos.extend((round(vx, 5), round(vy, 5), round(vz, 5)))
            frames_out.append(frame_pos)

    mesh_payload = {
        "positions": all_positions,
        "indices": all_indices,
        "vertex_count": len(all_positions) // 3,
        "triangle_count": len(all_indices) // 3,
        "submesh_count": len(submeshes_json),
        "joint_count": len(insp.joints),
        "material_count": len(insp.materials),
        "format": "NMS Binary (.SCENE/.GEOMETRY)",
        "scene_vpath": str(scene_path),
        "active_anim": active_anim,
        "submeshes": submeshes_json,
        "anim_clips": anim_clips_json,
        "frames": frames_out,
        "fps": 30,
        "joints": [
            {"name": j.name, "parent": j.parent_name or "", "pos": [round(float(x), 4) for x in j.world_pos]}
            for j in insp.joints
        ],
    }
    mesh_json_path = out_dir / "mesh.json"
    mesh_json_path.write_text(json.dumps(mesh_payload), encoding="utf-8")

    print(json.dumps({
        "mode": "3D",
        "mesh_json_path": str(mesh_json_path),
        "embedded_texture_count": len(mat_png),
    }))
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from sdk.mcp.orion_mcp_server import OrionMcpServer, TOOL_DEFINITIONS, generate_client_config

    if args.mcp_action == "serve":
        srv = OrionMcpServer(
            repo_root=ROOT,
            project_dir=args.project,
            game_dir=args.game_dir,
            read_only=args.read_only,
            allow_live_ipc=args.allow_live_ipc,
        )
        return srv.serve_stdio()

    if args.mcp_action == "config":
        cfg = generate_client_config(
            client=args.client,
            repo_root=ROOT,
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
        repo_root=ROOT,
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


def main() -> int:
    p = argparse.ArgumentParser(prog="orion", description="Orion NLM Unified Modding CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new")
    p_new.add_argument("name")
    p_new.add_argument("--type", choices=("patch", "asset", "luau", "hybrid"), default="luau")
    p_new.add_argument("--template", choices=("hud", "gameplay"), default="hud")
    p_new.add_argument("--author", default="Developer")
    p_new.add_argument("--dir", default=None)
    p_new.set_defaults(fn=cmd_new)

    p_build = sub.add_parser("build")
    p_build.add_argument("mod_dir")
    p_build.add_argument("--out", "-o", default=None)
    p_build.add_argument("--debug", action="store_true")
    p_build.set_defaults(fn=cmd_build)

    p_bdata = sub.add_parser("build-data")
    p_bdata.add_argument("manifest")
    p_bdata.add_argument("--out", "-o", default=None)
    p_bdata.add_argument("--install", action="store_true")
    p_bdata.add_argument("--pak", nargs="?", const=True, default=None)
    p_bdata.set_defaults(fn=cmd_build_data)

    p_check = sub.add_parser("check")
    p_check.add_argument("mod_dir")
    p_check.set_defaults(fn=cmd_check)

    p_pack = sub.add_parser("pack", help="Pack loose NMS gamedata into HGPAK v2 .pak via native orion_pak")
    p_pack.add_argument("mod_dir")
    p_pack.add_argument("out_pak")
    p_pack.add_argument("--no-compress", action="store_true")
    p_pack.add_argument("--platform", default="windows")
    p_pack.set_defaults(fn=cmd_pack)

    p_pak = sub.add_parser("pak", help="Inspect, search, extract, or verify NMS HGPAK v2 .pak archives")
    p_pak.add_argument("pak_action", choices=("info", "list", "search", "extract", "verify"))
    p_pak.add_argument("pak_file", nargs="?", default="")
    p_pak.add_argument("--pattern", default=None)
    p_pak.add_argument("--out", default="extracted_pak")
    p_pak.add_argument("--limit", type=int, default=80)
    p_pak.set_defaults(fn=cmd_pak)

    p_prev = sub.add_parser("preview-pak", help="Extract & decode a PCBANKS asset for Orion Studio preview")
    p_prev.add_argument("vpath")
    p_prev.add_argument("--out-dir", required=True)
    p_prev.add_argument("--game-dir", default=None)
    p_prev.add_argument("--anim", default=None)
    p_prev.add_argument("--hidden-ui", default=None)
    p_prev.add_argument("--seed", type=int, default=0)
    p_prev.set_defaults(fn=cmd_preview_pak)

    p_pmodel = sub.add_parser("preview-model", help="Decode a local 3D model (.FBX/.GLB/.OBJ/.STL) + embedded textures for preview")
    p_pmodel.add_argument("model")
    p_pmodel.add_argument("--out-dir", required=True)
    p_pmodel.add_argument("--height", type=float, default=2.0)
    p_pmodel.add_argument("--rotate-x", type=float, default=0.0)
    p_pmodel.add_argument("--rotate-y", type=float, default=0.0)
    p_pmodel.set_defaults(fn=cmd_preview_model)

    p_pnms = sub.add_parser("preview-nms-local", help="Decode a compiled local NMS .SCENE.MBIN/.GEOMETRY.MBIN.PC into mesh.json")
    p_pnms.add_argument("file")
    p_pnms.add_argument("--out-dir", required=True)
    p_pnms.add_argument("--anim", default=None)
    p_pnms.set_defaults(fn=cmd_preview_nms_local)

    p_imodel = sub.add_parser("inspect-model", help="Inspect submeshes, bones, and animations of a local 3D model")
    p_imodel.add_argument("model")
    p_imodel.add_argument("--height", type=float, default=1.6)
    p_imodel.add_argument("--rotate-x", type=float, default=0.0)
    p_imodel.add_argument("--rotate-y", type=float, default=0.0)
    p_imodel.set_defaults(fn=cmd_inspect_model)

    p_si = sub.add_parser("scene-inspect", help="Inspect a compiled NMS .SCENE.MBIN (nodes, joints, locators, animations, Luau snippet)")
    p_si.add_argument("scene")
    p_si.add_argument("--mod-root", default=None)
    p_si.set_defaults(fn=cmd_scene_inspect)

    p_se = sub.add_parser("scene-edit", help="Edit a compiled NMS .SCENE.MBIN in-place (add locators/lights, transforms, attach animations)")
    p_se.add_argument("scene")
    p_se.add_argument("--mod-root", default=None)
    p_se.add_argument("--add-locator", default=None)
    p_se.add_argument("--add-light", default=None)
    p_se.add_argument("--set-transform", default=None)
    p_se.add_argument("--parent", default=None)
    p_se.add_argument("--pos", default=None)
    p_se.add_argument("--rot", default=None)
    p_se.add_argument("--scale", default=None)
    p_se.add_argument("--attach-anim", action="append", default=None)
    p_se.add_argument("--anim-name", default=None)
    p_se.add_argument("--anim-type", default="Loop")
    p_se.add_argument("--speed", type=float, default=1.0)
    p_se.add_argument("--anim-specs", default=None)
    p_se.add_argument("--preview", default=None)
    p_se.set_defaults(fn=cmd_scene_edit)

    p_ext = sub.add_parser("extract-pak", help="Extract PCBANKS assets into a mod project folder")
    p_ext.add_argument("vpaths", nargs="+")
    p_ext.add_argument("--out-dir", required=True)
    p_ext.add_argument("--game-dir", default=None)
    p_ext.add_argument("--with-deps", action="store_true")
    p_ext.set_defaults(fn=cmd_extract_pak)

    p_exp = sub.add_parser("export-asset", help="Export a PCBANKS asset and selected dependencies into an organized folder")
    p_exp.add_argument("vpath")
    p_exp.add_argument("--out-dir", required=True)
    p_exp.add_argument("--game-dir", default=None)
    p_exp.add_argument("--flat-pcbanks", action="store_true")
    p_exp.add_argument("--no-subfolder", action="store_true")
    p_exp.add_argument("--no-geometry", action="store_true")
    p_exp.add_argument("--no-materials", action="store_true")
    p_exp.add_argument("--no-animations", action="store_true")
    p_exp.add_argument("--dds-to-png", action="store_true")
    p_exp.add_argument("--to-mxml", action="store_true")
    p_exp.set_defaults(fn=cmd_export_asset)

    p_merge = sub.add_parser("merge")
    p_merge.add_argument("mod_dirs", nargs="+")
    p_merge.add_argument("--out", required=True)
    p_merge.add_argument("--pak", default=None)
    p_merge.add_argument("--no-compress", action="store_true")
    p_merge.set_defaults(fn=cmd_merge)

    p_off = sub.add_parser("offsets", help="Manage orion_offsets.ini & rebuild OrionCore.dll for new mods")
    p_off.add_argument("--game-dir", default=None)
    p_off.add_argument("--sync-to-sdk", action="store_true")
    p_off.add_argument("--rebuild-dll", action="store_true")
    p_off.add_argument("--edit", action="store_true")
    p_off.set_defaults(fn=cmd_offsets)

    p_conv = sub.add_parser("convert", help="Convert 3D model + PBR textures + animations to 1:1 NMS bundle")
    p_conv.add_argument("model")
    p_conv.add_argument("--id", required=True)
    p_conv.add_argument("--out", required=True)
    p_conv.add_argument("--display-name", default=None)
    p_conv.add_argument("--height", type=float, default=2.0)
    p_conv.add_argument("--rotate-x", type=float, default=0.0)
    p_conv.add_argument("--rotate-y", type=float, default=0.0)
    p_conv.add_argument("--textures-dir", default=None)
    p_conv.add_argument("--diffuse", default=None)
    p_conv.add_argument("--normal", default=None)
    p_conv.add_argument("--masks", default=None)
    p_conv.add_argument("--texture-size", type=int, default=1024)
    p_conv.add_argument("--animate", default="auto")
    p_conv.add_argument("--collision", default="box")
    p_conv.add_argument("--role", default="prop", choices=("prop", "turret", "droid", "static"))
    p_conv.add_argument("--bone-map", default=None)
    p_conv.add_argument("--anim-specs", default=None)
    p_conv.add_argument("--attach-anim", action="append", default=None, help="Attach external .fbx/.glb/.gltf animation clip(s)")
    p_conv.add_argument("--preview", default=None)
    p_conv.add_argument("--no-buildable", action="store_true")
    p_conv.set_defaults(fn=cmd_convert)

    p_mbin = sub.add_parser("mbin", help="Decompile, compile, regenerate, create MBINs or convert PNG/JPG to NMS .DDS")
    p_mbin.add_argument("mbin_action", choices=("decompile", "compile", "regenerate", "create", "convert-tex"))
    p_mbin.add_argument("target", nargs="?", default="")
    p_mbin.add_argument("--out", default=None)
    p_mbin.add_argument("--template", default="cGcProductTable")
    p_mbin.add_argument("--kind", default="diffuse", choices=("diffuse", "normal", "masks", "icon"))
    p_mbin.add_argument("--size", type=int, default=1024)
    p_mbin.set_defaults(fn=cmd_mbin)

    p_sh = sub.add_parser("compile-shader")
    p_sh.add_argument("input")
    p_sh.add_argument("output")
    p_sh.set_defaults(fn=cmd_compile_shader)

    p_inst = sub.add_parser("install", help="Install a .orionmod package (if target given) or OrionCore runtime")
    p_inst.add_argument("target", nargs="?", default=None)
    p_inst.add_argument("--game-dir", default=None)
    p_inst.add_argument("--platform", default="auto")
    p_inst.set_defaults(fn=cmd_install)

    p_inst_rt = sub.add_parser("install-runtime", help="Install or update OrionCore winmm.dll & OrionCore.dll into NMS")
    p_inst_rt.add_argument("--game-dir", default=None)
    p_inst_rt.add_argument("--platform", default="auto")
    p_inst_rt.set_defaults(fn=cmd_install_runtime)

    p_inst_mod = sub.add_parser("install-mod", help="Install a compiled .orionmod package into GAMEDATA/MODS")
    p_inst_mod.add_argument("mod_package")
    p_inst_mod.add_argument("--game-dir", default=None)
    p_inst_mod.set_defaults(fn=cmd_install_mod)

    p_uninst = sub.add_parser("uninstall")
    p_uninst.add_argument("--game-dir", default=None)
    p_uninst.set_defaults(fn=cmd_uninstall)

    p_bk = sub.add_parser("backup-saves")
    p_bk.add_argument("--tag", default="manual")
    p_bk.add_argument("--profile", default="default")
    p_bk.add_argument("--save-dir", type=Path, default=None)
    p_bk.add_argument("--backup-root", type=Path, default=None)
    p_bk.set_defaults(fn=cmd_backup_saves)

    p_ls = sub.add_parser("list-saves")
    p_ls.add_argument("--backup-root", type=Path, default=None)
    p_ls.set_defaults(fn=cmd_list_saves)

    p_rs = sub.add_parser("restore-saves")
    p_rs.add_argument("backup_id")
    p_rs.add_argument("--save-dir", type=Path, default=None)
    p_rs.add_argument("--backup-root", type=Path, default=None)
    p_rs.add_argument("--no-safety", action="store_true")
    p_rs.set_defaults(fn=cmd_restore_saves)

    p_insp = sub.add_parser("inspect", help="Read live inspector snapshot or send console command")
    p_insp.add_argument("--cmd", default=None)
    p_insp.add_argument("--timeout", type=float, default=3.0)
    p_insp.set_defaults(fn=cmd_inspect)

    p_val = sub.add_parser("validate", help="Run full Orion NLM + Toolchain validation suite")
    p_val.set_defaults(fn=cmd_validate)

    p_docs = sub.add_parser("docs", help="Build or serve the Engine API Reference site with 1-click updater")
    p_docs.add_argument("--serve", action="store_true", help="Start local server with 1-click Engine API Updater")
    p_docs.add_argument("--port", type=int, default=8765)
    p_docs.add_argument("--no-open", action="store_true")
    p_docs.set_defaults(fn=cmd_docs)

    p_exp = sub.add_parser("export", help="Export player-ready ModManager or 1-click Standalone bundle")
    p_exp.add_argument("mod_dir", nargs="?", default=None)
    p_exp.add_argument("--runtime", action="store_true", help="Export shared OrionCore Runtime dependency zip")
    p_exp.add_argument("--mode", choices=("standalone", "manager"), default="standalone")
    p_exp.set_defaults(fn=cmd_export)

    p_sync = sub.add_parser("sync", help="Auto-detect NMS updates and self-heal Reflect cache, VFS, schemas & active mods")
    p_sync.add_argument("--force", action="store_true", help="Force full resync even if NMS fingerprint did not change")
    p_sync.add_argument("--skip-reflect", action="store_true", help="Skip OrionReflect binary analysis")
    p_sync.add_argument("--skip-mods", action="store_true", help="Skip rebuilding active mods")
    p_sync.add_argument("--game-dir", default=None)
    p_sync.set_defaults(fn=cmd_sync)

    p_test = sub.add_parser("test")
    p_test.add_argument("orionmod", nargs="?", default=None)
    p_test.set_defaults(fn=cmd_test)

    p_mcp = sub.add_parser("mcp", help="Run or configure the Orion Studio MCP (Model Context Protocol) server")
    p_mcp.add_argument("mcp_action", choices=("serve", "status", "config"), default="status", nargs="?")
    p_mcp.add_argument("--project", type=Path, default=None)
    p_mcp.add_argument("--game-dir", type=Path, default=None)
    p_mcp.add_argument("--read-only", action="store_true")
    p_mcp.add_argument("--allow-live-ipc", action="store_true")
    p_mcp.add_argument("--client", choices=("antigravity", "claude", "cursor", "vscode", "generic"), default="generic")
    p_mcp.add_argument("--out", type=Path, default=None)
    p_mcp.set_defaults(fn=cmd_mcp)

    p_diff = sub.add_parser("diff", help="Compute side-by-side DiffCheck (Vanilla or Backup) for MBIN/MXML/Luau/DDS")
    p_diff.add_argument("mod_file")
    p_diff.add_argument("--mode", choices=("vanilla", "backup"), default="vanilla")
    p_diff.add_argument("--compare", default=None)
    p_diff.add_argument("--vpath", default=None)
    p_diff.add_argument("--game-dir", default=None)
    p_diff.add_argument("--out-dir", default=None)
    p_diff.add_argument("--only-changes", action="store_true")
    p_diff.set_defaults(fn=cmd_diff)

    p_conf = sub.add_parser("conflicts", help="Scan GAMEDATA/MODS for load-order conflicts or run 1-click Orion Merge")
    p_conf.add_argument("--game-dir", default=None)
    p_conf.add_argument("--merge", action="store_true")
    p_conf.set_defaults(fn=cmd_conflicts)

    p_ood = sub.add_parser("ood", help="Out-of-Date (OOD) MBIN Checker via live NMS.exe RTTI + 1-click Migrate")
    p_ood.add_argument("--target-dir", default=None)
    p_ood.add_argument("--game-dir", default=None)
    p_ood.add_argument("--migrate", default=None)
    p_ood.set_defaults(fn=cmd_ood)

    p_rtti = sub.add_parser("rtti", help="Query 3-column RTTI / Schema Explorer (Enums, Classes, Inverse Refs, MBINs)")
    p_rtti.add_argument("--query", default="")
    p_rtti.add_argument("--class", dest="cls", default=None)
    p_rtti.add_argument("--game-dir", default=None)
    p_rtti.set_defaults(fn=cmd_rtti)

    p_res = sub.add_parser("research", help="Query NMS Language, Items (Substances/Products/Tech), and Recipes tables")
    p_res.add_argument("tab", choices=("language", "items", "recipes"))
    p_res.add_argument("--query", default="")
    p_res.add_argument("--category", default="ALL")
    p_res.add_argument("--lang", default="ENGLISH")
    p_res.add_argument("--limit", type=int, default=250)
    p_res.add_argument("--csv-out", default=None)
    p_res.add_argument("--game-dir", default=None)
    p_res.set_defaults(fn=cmd_research)

    p_st = sub.add_parser("search-text", help="Global full-text search across decompiled MBINs (SQLite FTS5 or live Regex)")
    p_st.add_argument("pattern", nargs="?", default="")
    p_st.add_argument("--regex", action="store_true")
    p_st.add_argument("--case", action="store_true")
    p_st.add_argument("--whole-word", action="store_true")
    p_st.add_argument("--glob", default="*.mbin")
    p_st.add_argument("--limit", type=int, default=200)
    p_st.add_argument("--no-fts", action="store_true")
    p_st.add_argument("--build-index", action="store_true")
    p_st.add_argument("--max-files", type=int, default=1500)
    p_st.add_argument("--game-dir", default=None)
    p_st.set_defaults(fn=cmd_search_text)

    p_sd = sub.add_parser("search-dds", help="Global wildcard/regex search for .DDS textures in PCBANKS")
    p_sd.add_argument("pattern", nargs="?", default="*")
    p_sd.add_argument("--regex", action="store_true")
    p_sd.add_argument("--limit", type=int, default=80)
    p_sd.add_argument("--thumbs", action="store_true")
    p_sd.add_argument("--thumb-dir", default=None)
    p_sd.add_argument("--game-dir", default=None)
    p_sd.set_defaults(fn=cmd_search_dds)

    p_qry = sub.add_parser("query", help="Run an ad-hoc read-only data mining query script over PCBANKS/MBIN/Language")
    p_qry.add_argument("--script", default=None)
    p_qry.add_argument("--code", default=None)
    p_qry.add_argument("--csv-out", default=None)
    p_qry.add_argument("--game-dir", default=None)
    p_qry.set_defaults(fn=cmd_query)

    p_dry = sub.add_parser("build-dryrun", help="Simulate project build with shared DataCache and semantic log")
    p_dry.add_argument("project_dir")
    p_dry.add_argument("--game-dir", default=None)
    p_dry.set_defaults(fn=cmd_build_dryrun)

    p_asset = sub.add_parser("asset", help="Manage Mod Workspace assets (add, status, build, sync)")
    asset_sub = p_asset.add_subparsers(dest="asset_action", required=True)

    p_aa = asset_sub.add_parser("add", help="Extract PCBANKS assets into project source & workspace")
    p_aa.add_argument("project_dir")
    p_aa.add_argument("vpaths", nargs="*")
    p_aa.add_argument("--folder", action="append", default=None, help="Add a whole PCBANKS folder (repeatable)")
    p_aa.add_argument("--no-recursive", action="store_true", help="With --folder: only files directly inside it")
    p_aa.add_argument("--no-deps", action="store_true")
    p_aa.add_argument("--no-convert", action="store_true")
    p_aa.add_argument("--max-files", type=int, default=2000)
    p_aa.add_argument("--game-dir", default=None)
    p_aa.set_defaults(fn=cmd_asset)

    p_as = asset_sub.add_parser("status", help="Inspect modified/compiled/outdated status of project assets")
    p_as.add_argument("project_dir")
    p_as.add_argument("--check-game", action="store_true")
    p_as.add_argument("--game-dir", default=None)
    p_as.set_defaults(fn=cmd_asset)

    p_ab = asset_sub.add_parser("build", help="Incremental build of modified workspace assets into Loose or PAK")
    p_ab.add_argument("project_dir")
    p_ab.add_argument("--mode", choices=("loose", "pak", "both"), default="loose")
    p_ab.add_argument("--install", action="store_true")
    p_ab.add_argument("--clean", action="store_true")
    p_ab.add_argument("--include-unmodified", action="store_true")
    p_ab.add_argument("--game-dir", default=None)
    p_ab.set_defaults(fn=cmd_asset)

    p_ay = asset_sub.add_parser("sync", help="Check & migrate workspace edits after an NMS game update")
    p_ay.add_argument("project_dir")
    p_ay.add_argument("--dry-run", action="store_true")
    p_ay.add_argument("--game-dir", default=None)
    p_ay.set_defaults(fn=cmd_asset)

    p_exml = sub.add_parser("exml-patch", help="Generate minimal NMS 5.58+ .EXML patch from original & modified MXML")
    p_exml.add_argument("original")
    p_exml.add_argument("modified")
    p_exml.add_argument("--out", "-o", required=True)
    p_exml.add_argument("--project-dir", default=None, help="Auto-route *.GLOBAL.EXML into GLOBALS/ inside project")
    p_exml.set_defaults(fn=cmd_exml_patch)

    p_loc = sub.add_parser("loctable", help="Generate LocTable.MXML at project root from JSON entries")
    p_loc.add_argument("project_dir")
    p_loc.add_argument("entries_json")
    p_loc.set_defaults(fn=cmd_loctable)

    p_hr = sub.add_parser("hot-reload", help="Enable/disable HotReloadModGlobals EXML patch in GAMEDATA/MODS")
    p_hr.add_argument("--game-dir", default=None)
    p_hr.add_argument("--disable", action="store_true")
    p_hr.set_defaults(fn=cmd_hot_reload)

    p_ee = sub.add_parser("export-exml", help="Runtime-to-Static: convert live globals diffs JSON into Zero-Runtime .EXML mod")
    p_ee.add_argument("diffs_json")
    p_ee.add_argument("out_mod_dir")
    p_ee.set_defaults(fn=cmd_export_exml)

    p_va = sub.add_parser("validate-assets", help="WolvenKit Depot-style validator for MODELS/TEXTURES/AUDIO references")
    p_va.add_argument("project_dir")
    p_va.add_argument("--game-dir", default=None)
    p_va.set_defaults(fn=cmd_validate_assets)

    p_ai = sub.add_parser("add-item", help="Create additive item .EXML + LocTable.MXML entry")
    p_ai.add_argument("project_dir")
    p_ai.add_argument("item_id")
    p_ai.add_argument("--name", required=True)
    p_ai.add_argument("--desc", default="Custom item added via Orion")
    p_ai.set_defaults(fn=cmd_add_item)

    p_fr = sub.add_parser("find-refs", help="Find inverse references to an asset path or ID across PCBANKS")
    p_fr.add_argument("query")
    p_fr.add_argument("--limit", type=int, default=40)
    p_fr.add_argument("--game-dir", default=None)
    p_fr.set_defaults(fn=cmd_find_refs)

    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
