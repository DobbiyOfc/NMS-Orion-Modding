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
    from toolchain.platform.nms_previewer import (
        _quat_mul,
        _quat_rot,
        euler_deg_to_quat,
        evaluate_anim_pose,
        inspect_nms_scene,
    )
    from toolchain.platform.nms_scene_editor import _infer_mod_root

    src_path = Path(args.file).resolve()
    if not src_path.exists():
        print(f"Error: NMS file not found: {src_path}", file=sys.stderr)
        return 1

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
