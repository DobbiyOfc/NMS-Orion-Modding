"""Asset management, 3D model conversion/preview, scene editing, MBIN, and EXML commands."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from sdk.cli import common  # noqa: F401 - ensures repo root on sys.path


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


def cmd_batch_preview_pak(args: argparse.Namespace) -> int:
    """Ultra-fast single-process streaming batch thumbnail generator.

    Opens PakVFS and SchemaRegistry ONCE, skips animations/4K textures for 3D thumbnails,
    and streams compact 1-line JSON results per item.
    """
    import hashlib
    from toolchain.platform.pak_preview import (
        ORION_ROOT,
        PakVFS,
        SchemaRegistry,
        _extract_vpath_to,
        decode_dds_file,
        detect_nms_game_dir,
        normalize_vpath,
        read_mbin,
        to_mxml,
    )

    list_path = Path(args.list_file)
    if not list_path.exists():
        return 2

    items = json.loads(list_path.read_text(encoding="utf-8"))
    out_root = Path(args.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    nms_dir = Path(args.game_dir) if args.game_dir else detect_nms_game_dir()
    if nms_dir is None:
        return 1
    pcbanks = Path(nms_dir) / "GAMEDATA" / "PCBANKS"
    if not pcbanks.exists():
        return 1

    cache_path = ORION_ROOT / "runtime" / "cache" / "pcbanks_index.json"
    reg = SchemaRegistry.load_or_extract()

    def _find_geometry_vpath(scene_data: dict[str, Any]) -> str | None:
        for attr in scene_data.get("Attributes", []) or []:
            if isinstance(attr, dict) and str(attr.get("Name", "")).upper() == "GEOMETRY":
                val = str(attr.get("Value", "")).strip()
                if val:
                    return normalize_vpath(val)
        for ch in scene_data.get("Children", []) or []:
            if isinstance(ch, dict):
                found = _find_geometry_vpath(ch)
                if found:
                    return found
        return None

    def _find_scene_ref_vpath(scene_data: dict[str, Any]) -> str | None:
        for attr in scene_data.get("Attributes", []) or []:
            if isinstance(attr, dict) and str(attr.get("Name", "")).upper() == "SCENEGRAPH":
                val = str(attr.get("Value", "")).strip()
                if val and val.lower().endswith(".scene.mbin"):
                    return normalize_vpath(val)
        for ch in scene_data.get("Children", []) or []:
            if isinstance(ch, dict):
                found = _find_scene_ref_vpath(ch)
                if found:
                    return found
        return None

    with PakVFS(pcbanks, cache_path=cache_path) as vfs:
        for entry in items:
            vpath = entry if isinstance(entry, str) else str(entry.get("vpath") or "")
            if not vpath:
                continue

            norm = normalize_vpath(vpath)
            lower = norm.lower()
            h = hashlib.sha256(lower.encode("utf-8")).hexdigest()[:12].upper()
            item_dir = out_root / h
            item_dir.mkdir(parents=True, exist_ok=True)

            try:
                if not vfs.locate(norm):
                    print(json.dumps({"vpath": vpath, "ok": False, "error": "Not found"}), flush=True)
                    continue

                # 1. Fast DDS thumbnail (resize to 128x128 directly in Python)
                if lower.endswith(".dds"):
                    dfile = _extract_vpath_to(vfs, norm, item_dir)
                    out_png = item_dir / "thumb_128.png"
                    if dfile is not None:
                        try:
                            dec = decode_dds_file(dfile)
                            if getattr(dec, "image", None) is not None:
                                im = dec.image.copy()
                                im.thumbnail((128, 128))
                                im.save(out_png)
                                print(json.dumps({"vpath": vpath, "ok": True, "mode": "DDS", "png_path": str(out_png)}), flush=True)
                                continue
                        except Exception:
                            pass
                        print(json.dumps({"vpath": vpath, "ok": True, "mode": "DDS", "file_path": str(dfile)}), flush=True)
                    continue

                # 2. Fast UI preview (MXML -> render_mxml_preview)
                if lower.startswith("ui/") and lower.endswith(".mbin"):
                    mbin_file = _extract_vpath_to(vfs, norm, item_dir)
                    if mbin_file is not None:
                        doc = read_mbin(mbin_file, reg)
                        mxml_path = item_dir / "preview.mxml"
                        mxml_path.write_text(to_mxml(doc, reg), encoding="utf-8")
                        out_png = item_dir / "ui_preview.png"
                        if "ngui" in doc.template_name.lower():
                            try:
                                from toolchain.ui_tokens.ui_previewer import render_mxml_preview
                                render_mxml_preview(mxml_path, out_png)
                            except Exception:
                                pass
                        if out_png.exists():
                            print(json.dumps({"vpath": vpath, "ok": True, "mode": "UI", "png_path": str(out_png)}), flush=True)
                        else:
                            print(json.dumps({"vpath": vpath, "ok": True, "mode": "UI"}), flush=True)
                    continue

                # 3. Fast 3D geometry thumbnail (skip animations & 4K textures!)
                if lower.endswith((".scene.mbin", ".geometry.mbin.pc", ".geometry.mbin")):
                    geom_vp = norm
                    sfile = None
                    if lower.endswith(".scene.mbin"):
                        sfile = _extract_vpath_to(vfs, norm, item_dir)
                        if sfile is not None:
                            sdoc = read_mbin(sfile, reg)
                            geom_vp = _find_geometry_vpath(sdoc.data) or ""
                            if not geom_vp:
                                ref_vp = _find_scene_ref_vpath(sdoc.data)
                                if ref_vp and vfs.locate(ref_vp):
                                    rfile = _extract_vpath_to(vfs, ref_vp, item_dir)
                                    if rfile is not None:
                                        rdoc = read_mbin(rfile, reg)
                                        geom_vp = _find_geometry_vpath(rdoc.data) or ""
                                        if geom_vp:
                                            sfile = rfile

                    if geom_vp and not vfs.locate(geom_vp) and vfs.locate(geom_vp + ".pc"):
                        geom_vp = geom_vp + ".pc"

                    if geom_vp and vfs.locate(geom_vp):
                        gfile = _extract_vpath_to(vfs, geom_vp, item_dir)
                        data_vp = geom_vp.replace(".GEOMETRY.MBIN.PC", ".GEOMETRY.DATA.MBIN.PC").replace(".geometry.mbin.pc", ".geometry.data.mbin.pc")
                        if vfs.locate(data_vp):
                            _extract_vpath_to(vfs, data_vp, item_dir)

                        if gfile is not None:
                            from toolchain.platform.pak_preview import (
                                _collect_mesh_frames,
                                _collect_scene_refs,
                                inspect_nms_scene,
                            )
                            target_3d = sfile if (lower.endswith(".scene.mbin") and sfile is not None) else gfile
                            # Extract materials + diffuse DDS textures (skip animations/entities for speed)
                            try:
                                sdoc_for_mats = read_mbin(target_3d, reg)
                                mat_vpaths: set[str] = set()
                                _collect_scene_refs(sdoc_for_mats.data, mat_vpaths, set(), set())
                                for mvp in list(mat_vpaths)[:12]:
                                    mp = _extract_vpath_to(vfs, mvp, item_dir)
                                    if mp is not None:
                                        try:
                                            mdoc = read_mbin(mp, reg)
                                            for smp in mdoc.data.get("Samplers", []) or []:
                                                sname = str(smp.get("Name", "")).lower()
                                                smap = str(smp.get("Map", "")).strip()
                                                if smap and ("diffuse" in sname or "albedo" in sname or sname == "gdiffusemap"):
                                                    _extract_vpath_to(vfs, smap, item_dir)
                                                    break
                                        except Exception:
                                            pass
                            except Exception:
                                pass

                            insp = inspect_nms_scene(target_3d, item_dir, reg)
                            pos, idx, submeshes, _, _ = _collect_mesh_frames(insp, item_dir, None)
                            if pos:
                                mesh_file = item_dir / "compact_mesh.json"
                                mesh_file.write_text(
                                    json.dumps({"positions": pos, "indices": idx, "submeshes": submeshes}),
                                    encoding="utf-8",
                                )
                                print(json.dumps({"vpath": vpath, "ok": True, "mode": "3D", "mesh_json": str(mesh_file)}), flush=True)
                                continue

                    print(json.dumps({"vpath": vpath, "ok": False, "mode": "3D"}), flush=True)
                    continue

                # 4. Fast Audio waveform (skip full WAV transcode)
                if lower.endswith((".wem", ".ogg", ".wav")):
                    print(json.dumps({"vpath": vpath, "ok": True, "mode": "AUDIO", "waveform": [0.3, 0.6, 0.85, 0.5, 0.9, 0.4, 0.75, 0.6, 0.35, 0.8, 0.55, 0.4]}), flush=True)
                    continue

                print(json.dumps({"vpath": vpath, "ok": True, "mode": "DATA"}), flush=True)
            except Exception as exc:
                print(json.dumps({"vpath": vpath, "ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)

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
    raw_recipe = getattr(args, "build_recipe_json", "") or ""
    build_recipe: Optional[list[dict[str, Any]]] = None
    if raw_recipe:
        parsed_recipe = json.loads(Path(raw_recipe).read_text(encoding="utf-8")) if Path(raw_recipe).is_file() else json.loads(raw_recipe)
        if isinstance(parsed_recipe, list) and parsed_recipe:
            build_recipe = parsed_recipe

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
        build_group=getattr(args, "build_group", "PLANET_TECH") or "PLANET_TECH",
        build_subgroup=getattr(args, "build_subgroup", "") or "",
        build_subtitle=getattr(args, "build_subtitle", "") or "",
        build_cost_id=getattr(args, "build_cost_id", "FUEL1") or "FUEL1",
        build_cost_amount=int(getattr(args, "build_cost_amount", 1) or 1),
        build_recipe=build_recipe,
        buildable_on_planet=not bool(getattr(args, "no_build_planet", False)),
        buildable_on_planet_base=not bool(getattr(args, "no_build_base", False)),
        buildable_on_freighter=not bool(getattr(args, "no_build_freighter", False)),
        can_pick_up=not bool(getattr(args, "no_pickup", False)),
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
    target_anim = getattr(args, "extract_anim", None)
    if target_anim:
        from toolchain.mbin import read_mbin
        from toolchain.platform.anim_compiler import extract_anim_clip_tracks

        match = next((a for a in info["animations"] if a["name"].upper() == target_anim.strip().upper()), None)
        if match and match.get("filename"):
            ap = (ed.mod_root / match["filename"].replace("\\", "/"))
            if ap.exists():
                adoc = read_mbin(ap, ed.reg)
                info["extracted_tracks"] = extract_anim_clip_tracks(adoc.data)
                info["extracted_clip"] = match
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def cmd_scene_edit(args: argparse.Namespace) -> int:
    from toolchain.platform.nms_scene_editor import NmsSceneEditor

    ed = NmsSceneEditor(args.scene, mod_root=getattr(args, "mod_root", None))
    if getattr(args, "auto_rig", False):
        ed.auto_rig()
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
    if getattr(args, "delete_anim", None):
        ed.delete_animation_clip(args.delete_anim)
    if getattr(args, "link_anim", None):
        link_p = Path(args.link_anim)
        if not link_p.is_absolute():
            link_p = ed.mod_root / args.link_anim.replace("\\", "/")
        if link_p.exists():
            from toolchain.mbin import read_mbin
            ad = read_mbin(link_p, ed.reg).data
            fc = int(ad.get("FrameCount", 60))
            cname = (getattr(args, "anim_name", None) or link_p.name[: -len(".ANIM.MBIN")]).upper()
            prefix = f"{ed.slug}_"
            if cname.startswith(prefix) and len(cname) > len(prefix):
                cname = cname[len(prefix):]
            try:
                vpath = link_p.resolve().relative_to(ed.mod_root.resolve()).as_posix()
            except ValueError:
                vpath = link_p.name
            ed._upsert_anim_entry(
                cname,
                vpath,
                fc,
                anim_type=getattr(args, "anim_type", "Loop") or "Loop",
                speed=float(getattr(args, "speed", 1.0) or 1.0),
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

    raw_arg = str(args.entries_json).strip()
    if raw_arg.startswith("{") or raw_arg.startswith("["):
        entries = json.loads(raw_arg)
    else:
        entries = json.loads(Path(raw_arg).read_text(encoding="utf-8"))
    if isinstance(entries, dict):
        entries = [
            {"Id": k, **(v if isinstance(v, dict) else {"English": str(v)})}
            for k, v in entries.items()
        ]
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


def cmd_preview_model(args: argparse.Namespace) -> int:
    """Decode any local 3D model (.FBX/.GLB/.GLTF/.OBJ/.STL/.ZIP) + embedded textures for Orion Studio 3D preview."""
    from toolchain.platform.model_converter import (
        extract_embedded_textures,
        load_any_model,
        normalize_model,
    )
    from toolchain.platform.procedural_3d import _classify_pbr_texture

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
    for cand_dir in (
        src_path.parent / "textures",
        src_path.parent / "Textures",
        src_path.parent.parent / "textures",
        src_path.parent.parent / "Textures",
    ):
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
        sm_upper = sm_name.upper()
        if sm_name in embedded and "diffuse" in embedded[sm_name]:
            diff_png = str(embedded[sm_name]["diffuse"])
        elif mat_key and mat_key in embedded and "diffuse" in embedded[mat_key]:
            diff_png = str(embedded[mat_key]["diffuse"])
        else:
            # Substring / suffix match (e.g. material 'UV_2' -> texture group 'TURRETLP_UV_2')
            for cand in (mat_key, sm_upper):
                if not cand:
                    continue
                for ek, eslots in embedded.items():
                    ek_u = ek.upper()
                    if "diffuse" in eslots and (ek_u.endswith("_" + cand) or cand in ek_u or ek_u in cand):
                        diff_png = str(eslots["diffuse"])
                        break
                if diff_png:
                    break
        if not diff_png and first_diffuse:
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

    detected_clips: list[dict[str, object]] = []
    extracted_clips: list[Any] = []
    suf = src_path.suffix.lower()
    if suf in (".glb", ".gltf"):
        try:
            from toolchain.platform.model_converter import extract_gltf_animations

            extracted_clips = extract_gltf_animations(src_path)
            detected_clips = [
                {"name": c.name, "frame_count": c.frame_count, "tracks": [t.node_name for t in c.tracks]}
                for c in extracted_clips
            ]
        except Exception:
            extracted_clips = []
            detected_clips = []
    elif suf == ".fbx":
        try:
            from toolchain.platform.model_converter import extract_fbx_animations

            extracted_clips = extract_fbx_animations(src_path)
            detected_clips = [
                {"name": c.name, "frame_count": c.frame_count, "tracks": [t.node_name for t in c.tracks]}
                for c in extracted_clips
            ]
        except Exception:
            extracted_clips = []
            detected_clips = []

    active_anim = getattr(args, "anim", None) or (detected_clips[0]["name"] if detected_clips else "")
    frames_out: list[list[float]] = []
    joint_frames_out: list[list[dict[str, Any]]] = []
    sampled_indices: list[int] = []
    total_frame_count = 0

    if extracted_clips and active_anim:
        sel_clip = next((c for c in extracted_clips if c.name.upper() == str(active_anim).upper()), extracted_clips[0])
        if sel_clip is not None and getattr(model, "bones", None):
            from toolchain.platform.nms_previewer import _quat_mul, _quat_rot

            total_frame_count = max(1, int(sel_clip.frame_count))
            max_f = max(1, int(getattr(args, "max_frames", 120) or 120))
            sample_n = min(max_f, total_frame_count)
            sampled_indices = (
                [round(i * (total_frame_count - 1) / max(1, sample_n - 1)) for i in range(sample_n)]
                if sample_n > 1
                else [0]
            )
            track_by_bone = {tr.node_name: tr for tr in sel_clip.tracks}
            bone_rest_world: dict[str, tuple[tuple[float, float, float], tuple[float, float, float, float]]] = {}
            for b in model.bones:
                pt, pq = bone_rest_world.get(b.parent or "", ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
                rt = _quat_rot(pq, b.pos)
                bone_rest_world[b.name] = ((pt[0] + rt[0], pt[1] + rt[1], pt[2] + rt[2]), pq)

            for fidx in sampled_indices:
                world_pose: dict[str, tuple[tuple[float, float, float], tuple[float, float, float, float]]] = {}
                for b in model.bones:
                    pt, pq = world_pose.get(b.parent or "", ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
                    tr = track_by_bone.get(b.name)
                    lt = b.pos
                    lq = (0.0, 0.0, 0.0, 1.0)
                    if tr is not None:
                        if tr.translations:
                            lt = tr.translations[min(fidx, len(tr.translations) - 1)]
                        if tr.rotations:
                            lq = tr.rotations[min(fidx, len(tr.rotations) - 1)]
                    rt = _quat_rot(pq, lt)
                    world_pose[b.name] = ((pt[0] + rt[0], pt[1] + rt[1], pt[2] + rt[2]), _quat_mul(pq, lq))

                frame_pos: list[float] = []
                for _sm_name, sm in model.submeshes.items():
                    if not sm.vertices or not sm.indices:
                        continue
                    pbone = getattr(sm, "parent_bone", None)
                    if pbone and pbone in world_pose and pbone in bone_rest_world:
                        rp, _ = bone_rest_world[pbone]
                        jp, jq = world_pose[pbone]
                        for vx, vy, vz in sm.vertices:
                            rx, ry, rz = _quat_rot(jq, (vx - rp[0], vy - rp[1], vz - rp[2]))
                            frame_pos.extend((round(jp[0] + rx, 5), round(jp[1] + ry, 5), round(jp[2] + rz, 5)))
                    else:
                        for vx, vy, vz in sm.vertices:
                            frame_pos.extend((round(vx, 5), round(vy, 5), round(vz, 5)))
                frames_out.append(frame_pos)
                joint_frames_out.append([
                    {"name": b.name, "parent": b.parent or "", "pos": [round(float(world_pose[b.name][0][0]), 4), round(float(world_pose[b.name][0][1]), 4), round(float(world_pose[b.name][0][2]), 4)]}
                    for b in model.bones
                ])

    ext_label = src_path.suffix.lstrip(".").upper() or "3D"
    mesh_payload = {
        "positions": all_positions,
        "indices": all_indices,
        "vertex_count": len(all_positions) // 3,
        "triangle_count": len(all_indices) // 3,
        "submesh_count": len(submeshes_json),
        "joint_count": len(model.bones),
        "joints": [{"name": b.name, "parent": b.parent or "", "pos": [round(float(x), 4) for x in b.pos]} for b in model.bones],
        "bones": [{"name": b.name, "parent": b.parent or "", "pos": [round(float(x), 4) for x in b.pos]} for b in model.bones],
        "material_count": len(submeshes_json),
        "format": f"{ext_label} Model",
        "skinning_mode": "Raw Model",
        "scene_vpath": str(src_path),
        "active_anim": active_anim,
        "frame_count": total_frame_count,
        "sampled_frame_indices": sampled_indices,
        "submeshes": submeshes_json,
        "anim_clips": detected_clips,
        "frames": frames_out,
        "joint_frames": joint_frames_out,
        "fps": 30.0,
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
    """Decode a compiled local NMS .SCENE.MBIN / .GEOMETRY.MBIN.PC + .DDS + .ANIM.MBIN (or raw 3D model) into mesh.json."""
    src_path = Path(args.file).resolve()
    if not src_path.exists():
        print(f"Error: NMS file not found: {src_path}", file=sys.stderr)
        return 1

    # Support raw 3D models (.GLB/.GLTF/.FBX/.OBJ/.STL) directly in Animation Editor
    if src_path.suffix.lower() in (".glb", ".gltf", ".fbx", ".obj", ".stl"):
        args.model = str(src_path)
        args.height = getattr(args, "height", 2.0)
        args.rotate_x = getattr(args, "rotate_x", 0.0)
        args.rotate_y = getattr(args, "rotate_y", 0.0)
        return cmd_preview_model(args)

    from toolchain.mbin import read_mbin
    from toolchain.platform.anim_compiler import build_anim_metadata_dict
    from toolchain.platform.nms_previewer import (
        bake_scene_animation_frames,
        inspect_nms_scene,
    )
    from toolchain.platform.nms_scene_editor import _infer_mod_root

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tex_out = out_dir / "textures"
    tex_out.mkdir(parents=True, exist_ok=True)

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
        base_stem = scene_path.name[: -len("_PLACEMENT.SCENE.MBIN")]
        sibling_scene = scene_path.parent / f"{base_stem}.SCENE.MBIN"
        if sibling_scene.exists():
            scene_path = sibling_scene
            insp = inspect_nms_scene(scene_path, mod_root)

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
            "parent_bone": m.parent_bone or m.name,
            "positions": sm_pos,
            "indices": sm_idx,
            "uvs": sm_uvs,
            "diffuse_png": diff_png,
            "base_rgba": [round(float(c), 4) for c in col],
        })

    anim_clips_json = [
        {
            "name": cname,
            "vpath": (insp.anim_sources.get(cname.upper(), {}).get("filename") or cname),
            "frame_count": int(meta.get("FrameCount", 60)),
            "linked": bool(insp.anim_sources.get(cname.upper(), {}).get("linked", True)),
            "anim_type": insp.anim_sources.get(cname.upper(), {}).get("anim_type", "Loop"),
            "speed": float(insp.anim_sources.get(cname.upper(), {}).get("speed", 1.0)),
        }
        for cname, meta in insp.anim_metadata.items()
    ]
    active_anim = getattr(args, "anim", None) or (anim_clips_json[0]["name"] if anim_clips_json else "")
    total_verts = len(all_positions) // 3
    req_max = max(1, int(getattr(args, "max_frames", 60) or 60))
    if total_verts > 15000:
        max_frames = min(req_max, 24)
    elif total_verts > 5000:
        max_frames = min(req_max, 36)
    else:
        max_frames = min(req_max, 60)

    # Optional: preview an external .ANIM.MBIN file directly
    anim_file_arg = getattr(args, "anim_file", None)
    if anim_file_arg:
        af_path = Path(anim_file_arg).resolve()
        if af_path.exists():
            adoc = read_mbin(af_path)
            active_anim = "__PREVIEW_FILE__"
            insp.anim_metadata[active_anim] = adoc.data

    # Optional: live preview of draft animation specs without writing to disk
    draft_specs_arg = getattr(args, "draft_specs", None)
    if draft_specs_arg:
        draft_specs = _load_json_arg(draft_specs_arg)
        if draft_specs:
            from toolchain.platform.model_converter import build_anim_clips_from_specs
            from toolchain.platform.procedural_3d import BoneSpec, ProceduralModel

            dummy = ProceduralModel(scene_path.name.split(".")[0].upper())
            for n in (insp.all_nodes or insp.joints):
                if n.name and n.node_type in ("JOINT", "MESH", "LOCATOR"):
                    dummy.bones.append(BoneSpec(name=n.name, parent=n.parent_name, pos=n.local_pos))
            clips = build_anim_clips_from_specs(dummy, draft_specs)
            if clips:
                target_clip = next((c for c in clips if active_anim and c.name.upper() == active_anim.upper()), clips[0])
                active_anim = "__DRAFT_PREVIEW__"
                insp.anim_metadata[active_anim] = build_anim_metadata_dict(target_clip)

    frames_out: list[list[float]] = []
    joint_frames_out: list[list[dict[str, Any]]] = []
    sampled_indices: list[int] = []
    fps = 30.0
    total_frame_count = 0

    if active_anim and active_anim.upper() in insp.anim_metadata:
        total_frame_count = max(1, int(insp.anim_metadata[active_anim.upper()].get("FrameCount", 1)))
        frames_out, joint_frames_out, sampled_indices, fps = bake_scene_animation_frames(
            insp, active_anim, max_frames=max_frames
        )

    has_lbs = any(bool(getattr(m, "skin_indices", None)) for m in insp.meshes) and bool(getattr(insp, "joint_inv_bind", None))
    skinning_mode = "Skinned LBS" if has_lbs else ("Rigid Bones" if insp.joints else "Static / Node")

    mesh_payload = {
        "positions": all_positions,
        "indices": all_indices,
        "vertex_count": len(all_positions) // 3,
        "triangle_count": len(all_indices) // 3,
        "submesh_count": len(submeshes_json),
        "joint_count": len(insp.joints),
        "material_count": len(insp.materials),
        "format": "NMS Binary (.SCENE/.GEOMETRY)",
        "skinning_mode": skinning_mode,
        "scene_vpath": str(scene_path),
        "active_anim": active_anim,
        "frame_count": total_frame_count,
        "sampled_frame_indices": sampled_indices,
        "submeshes": submeshes_json,
        "anim_clips": anim_clips_json,
        "frames": frames_out,
        "joint_frames": joint_frames_out,
        "fps": fps,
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


def _find_audio_tool(exe_name: str) -> Optional[Path]:
    import shutil
    local_bin = common.ROOT / "toolchain" / "audio" / exe_name
    if local_bin.is_file():
        return local_bin
    found = shutil.which(exe_name)
    return Path(found) if found else None


def _encode_wav_to_wem_builtin(wav_path: Path, out_wem: Path) -> None:
    import struct
    raw = wav_path.read_bytes()
    if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError(f"Invalid WAV file (missing RIFF/WAVE header): {wav_path}")

    fmt_tag = channels = bits = 0
    sample_rate = 0
    data_off = -1
    data_size = 0
    pos = 12
    while pos + 8 <= len(raw):
        cid = raw[pos:pos + 4]
        csz = struct.unpack_from("<I", raw, pos + 4)[0]
        payload = pos + 8
        if payload + csz > len(raw):
            break
        if cid == b"fmt " and csz >= 16:
            fmt_tag, channels, sample_rate, _, _, bits = struct.unpack_from("<HHIIHH", raw, payload)
            if fmt_tag == 0xFFFE and csz >= 40:
                fmt_tag = struct.unpack_from("<H", raw, payload + 24)[0]
        elif cid == b"data":
            data_off = payload
            data_size = csz
        pos = payload + csz + (csz & 1)

    if channels == 0 or sample_rate == 0 or data_off < 0 or data_size <= 0:
        raise ValueError("WAV missing valid fmt or data chunk")
    if fmt_tag != 1 or bits != 16:
        raise ValueError(f"Built-in fallback requires 16-bit PCM WAV (got tag={fmt_tag}, bits={bits}). Build wav2wem.exe or install ffmpeg.")

    block_align = channels * 2
    avg_bytes = sample_rate * block_align
    out_wem.parent.mkdir(parents=True, exist_ok=True)
    with out_wem.open("wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE")
        f.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, avg_bytes, block_align, 16))
        f.write(b"data" + struct.pack("<I", data_size))
        f.write(raw[data_off:data_off + data_size])


def convert_audio_to_wem(input_path: Path, output_path: Optional[Path] = None, codec: str = "pcm") -> Path:
    import os, shutil, subprocess, tempfile
    if not input_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {input_path}")
    out_wem = output_path or input_path.with_suffix(".wem")
    out_wem.parent.mkdir(parents=True, exist_ok=True)

    ext = input_path.suffix.lower()
    if ext == ".wem":
        shutil.copy2(input_path, out_wem)
        return out_wem

    ffmpeg = _find_audio_tool("ffmpeg.exe")
    wav2wem = _find_audio_tool("wav2wem.exe")

    source_wav = input_path
    tmp_wav: Optional[Path] = None
    if ext != ".wav" or ffmpeg is not None:
        if ffmpeg is None and ext != ".wav":
            raise RuntimeError(f"ffmpeg.exe is required to decode {ext} files. Provide a .wav or install ffmpeg.")
        if ffmpeg is not None:
            fd, tmp_name = tempfile.mkstemp(prefix="orion_48k_", suffix=".wav")
            os.close(fd)
            tmp_wav = Path(tmp_name)
            r_ff = subprocess.run(
                [str(ffmpeg), "-y", "-i", str(input_path), "-ar", "48000", "-acodec", "pcm_s16le", str(tmp_wav)],
                capture_output=True, text=True,
            )
            if r_ff.returncode == 0 and tmp_wav.is_file():
                source_wav = tmp_wav

    try:
        if wav2wem is not None:
            r_w = subprocess.run(
                [str(wav2wem), str(source_wav), "-o", str(out_wem), "--codec", codec],
                capture_output=True, text=True,
            )
            if r_w.returncode != 0 or not out_wem.is_file():
                raise RuntimeError(f"wav2wem failed: {r_w.stderr or r_w.stdout}")
        else:
            _encode_wav_to_wem_builtin(source_wav, out_wem)
    finally:
        if tmp_wav is not None and tmp_wav.is_file():
            try:
                tmp_wav.unlink()
            except OSError:
                pass
    return out_wem


def cmd_audio_to_wem(args: argparse.Namespace) -> int:
    in_p = Path(args.input).resolve()
    out_p = Path(args.out).resolve() if getattr(args, "out", None) else in_p.with_suffix(".wem")
    res_p = convert_audio_to_wem(in_p, out_p, codec=getattr(args, "codec", "pcm") or "pcm")
    print(json.dumps({"ok": True, "input": str(in_p), "output": str(res_p), "size_bytes": res_p.stat().st_size}))
    return 0


def _detect_replace_kind(target_vpath: str) -> str:
    vp = target_vpath.replace("\\", "/").strip().lstrip("/").lower()
    if vp.endswith(".wem") or vp.endswith(".bnk"):
        return "Audio"
    if vp.endswith(".dds"):
        return "TextureOrDecal"
    if vp.endswith(".scene.mbin") or vp.endswith(".geometry.mbin.pc") or vp.endswith(".material.mbin"):
        return "Model3D"
    return "DataOrMbin"


def replace_nms_asset(
    project_dir: Path,
    target_vpath: str,
    source_file: Path,
    tex_size: int = 1024,
    codec: str = "pcm",
) -> dict[str, Any]:
    import datetime, shutil, tempfile
    if not project_dir.is_dir():
        raise FileNotFoundError(f"Project directory not found: {project_dir}")
    if not source_file.is_file():
        raise FileNotFoundError(f"Source file not found: {source_file}")

    norm_vpath = target_vpath.replace("\\", "/").strip().lstrip("/")
    if not norm_vpath:
        raise ValueError("target_vpath is required")

    dest_path = project_dir / Path(*norm_vpath.split("/"))
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    kind = _detect_replace_kind(norm_vpath)
    src_ext = source_file.suffix.lower()

    if kind == "Audio":
        if src_ext in (".wem", ".bnk"):
            shutil.copy2(source_file, dest_path)
        else:
            convert_audio_to_wem(source_file, dest_path, codec=codec)
    elif kind == "TextureOrDecal":
        if src_ext == ".dds":
            shutil.copy2(source_file, dest_path)
        else:
            from toolchain.platform.procedural_3d import compile_pbr_textures_for_nms
            up = norm_vpath.upper()
            dds_kind = "normal" if ("NORMAL" in up or "_N." in up) else ("masks" if ("MASKS" in up or "_M." in up) else "diffuse")
            tex_map = compile_pbr_textures_for_nms(
                dest_path.parent,
                dest_path.stem,
                diffuse_src=str(source_file) if dds_kind == "diffuse" else None,
                normal_src=str(source_file) if dds_kind == "normal" else None,
                masks_src=str(source_file) if dds_kind == "masks" else None,
                size=tex_size,
            )
            generated = tex_map.get(dds_kind)
            if not generated or not Path(generated).is_file():
                raise RuntimeError("Texture conversion to .DDS failed")
            if Path(generated).resolve() != dest_path.resolve():
                shutil.move(str(generated), str(dest_path))
    elif kind == "Model3D":
        if src_ext in (".mbin", ".pc"):
            shutil.copy2(source_file, dest_path)
        else:
            from toolchain.platform.model_converter import convert_to_nms_mod
            with tempfile.TemporaryDirectory(prefix="orion_sdk_replace3d_") as td:
                stage = Path(td)
                slug = dest_path.name.split(".")[0] or "CUSTOM_MODEL"
                convert_to_nms_mod(
                    source_file,
                    slug,
                    stage,
                    display_name=slug,
                    texture_size=tex_size,
                    make_buildable=False,
                )
                stage_tex = stage / "TEXTURES"
                if stage_tex.is_dir():
                    shutil.copytree(stage_tex, project_dir / "TEXTURES", dirs_exist_ok=True)
                scene_files = list(stage.rglob("*.SCENE.MBIN"))
                if not scene_files:
                    raise RuntimeError("3D conversion produced no .SCENE.MBIN")
                stage_scene = scene_files[0]
                shutil.copy2(stage_scene, dest_path)
                for comp in stage_scene.parent.rglob("*"):
                    if comp.is_file() and comp != stage_scene:
                        rel = comp.relative_to(stage_scene.parent)
                        dst_comp = dest_path.parent / rel
                        dst_comp.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(comp, dst_comp)
    else:
        if src_ext in (".exml", ".mxml") and norm_vpath.lower().endswith(".mbin"):
            from toolchain.mbin.mxml import from_mxml_file
            from toolchain.mbin.schema_extractor import SchemaRegistry
            from toolchain.mbin.writer import MBINWriter
            reg = SchemaRegistry.load_or_extract()
            doc = from_mxml_file(source_file, reg)
            MBINWriter(reg).write_file(doc, dest_path)
        else:
            shutil.copy2(source_file, dest_path)

    reg_path = project_dir / "orion_replacements.json"
    entries: list[dict[str, Any]] = []
    if reg_path.is_file():
        try:
            entries = json.loads(reg_path.read_text(encoding="utf-8"))
        except Exception:
            entries = []
    entries = [e for e in entries if str(e.get("target_vpath", "")).lower() != norm_vpath.lower()]
    entries.append({
        "target_vpath": norm_vpath,
        "source_file": source_file.name,
        "kind": kind,
        "updated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    reg_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return {"ok": True, "target_vpath": norm_vpath, "kind": kind, "output_path": str(dest_path)}


def cmd_replace(args: argparse.Namespace) -> int:
    res = replace_nms_asset(
        Path(args.project).resolve(),
        args.target_vpath,
        Path(args.source).resolve(),
        tex_size=int(getattr(args, "tex_size", 1024) or 1024),
        codec=getattr(args, "codec", "pcm") or "pcm",
    )
    print(json.dumps(res, indent=2))
    return 0


def cmd_replace_list(args: argparse.Namespace) -> int:
    reg_path = Path(args.project).resolve() / "orion_replacements.json"
    entries = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.is_file() else []
    print(json.dumps({"ok": True, "count": len(entries), "replacements": entries}, indent=2))
    return 0


def cmd_replace_revert(args: argparse.Namespace) -> int:
    proj = Path(args.project).resolve()
    norm_vpath = args.target_vpath.replace("\\", "/").strip().lstrip("/")
    dest_path = proj / Path(*norm_vpath.split("/"))
    if dest_path.is_file():
        dest_path.unlink()
    reg_path = proj / "orion_replacements.json"
    if reg_path.is_file():
        entries = json.loads(reg_path.read_text(encoding="utf-8"))
        entries = [e for e in entries if str(e.get("target_vpath", "")).lower() != norm_vpath.lower()]
        reg_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "reverted": norm_vpath}))
    return 0


def cmd_patch_gen(args: argparse.Namespace) -> int:
    import xml.etree.ElementTree as ET

    src = Path(args.source).resolve()
    ops_raw = Path(args.ops).read_text(encoding="utf-8") if Path(args.ops).is_file() else args.ops
    ops_data = json.loads(ops_raw)
    if isinstance(ops_data, dict):
        ops = [{"name": k, "value": v} for k, v in ops_data.items()]
    elif isinstance(ops_data, list):
        ops = ops_data
    else:
        raise ValueError("ops must be a JSON object {field: value} or list [{name, value}]")

    if src.suffix.lower() == ".mbin":
        from toolchain.mbin.mxml import to_mxml
        from toolchain.mbin.reader import MBINReader
        from toolchain.mbin.schema_extractor import SchemaRegistry
        reg = SchemaRegistry.load_or_extract()
        mxml_text = to_mxml(MBINReader(reg).read_file(src), reg)
    else:
        mxml_text = src.read_text(encoding="utf-8")

    root_el = ET.fromstring(mxml_text)
    applied = 0
    for op in ops:
        fname = str(op.get("name") or op.get("field") or "")
        fval = str(op.get("value", ""))
        if not fname:
            continue
        for prop in root_el.iter("Property"):
            if prop.attrib.get("name") == fname and "value" in prop.attrib:
                prop.attrib["value"] = fval
                applied += 1

    out_p = Path(args.out).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_xml = '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root_el, encoding="unicode")
    out_p.write_text(out_xml, encoding="utf-8")
    print(json.dumps({"ok": True, "applied_overrides": applied, "output": str(out_p)}))
    return 0
