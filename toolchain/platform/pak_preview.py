"""Offline PCBANKS Asset Extractor & 3D/Animation/UI/DDS Preview Exporter for Orion Studio.

Resolves any virtual path inside No Man's Sky's PCBANKS archives, extracts the
connected binary dependency graph (`.SCENE.MBIN` -> `.GEOMETRY.MBIN.PC` +
`.MATERIAL.MBIN` + `.DDS` + `.ENTITY.MBIN` -> `.ANIM.MBIN`), and produces
ready-to-render preview payloads:
  - `.MBIN` (data/globals) -> decompiled `.MXML`
  - `UI/*.MBIN` (`cGcNGuiLayerData`) -> `.MXML` + extracted Element IDs + rendered `ui_preview.png`
  - `.DDS` (icons & textures) -> extracted `.dds` + decoded `preview.png` + header metadata
  - `.SCENE.MBIN` / `.GEOMETRY.MBIN.PC` / `.ANIM.MBIN` -> `mesh_preview.json`
    with per-submesh positions/indices/UVs/diffuse PNGs, skeleton info, and sampled animation frames.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any, Optional

from toolchain.mbin import SchemaRegistry, read_mbin, read_mbin_bytes, to_mxml
from toolchain.orion_pak import PakVFS
from toolchain.orion_pak.format import normalize_vpath
from toolchain.platform.anim_compiler import euler_deg_to_quat
from toolchain.platform.nms_previewer import (
    _quat_mul,
    _quat_rot,
    decode_dds_file,
    evaluate_anim_pose,
    inspect_nms_scene,
)
from toolchain.ui_tokens.config import ORION_ROOT, detect_nms_game_dir


def _scene_has_geometry(vfs: PakVFS, scene_vpath: str, reg: SchemaRegistry) -> bool:
    try:
        raw = vfs.read_bytes(scene_vpath)
        doc = read_mbin_bytes(raw, reg)
        for attr in doc.data.get("Attributes", []):
            if attr.get("Name") == "GEOMETRY" and str(attr.get("Value", "")).strip():
                return True
    except Exception:
        return False
    return False


def _find_matching_scene_vpath(vfs: PakVFS, target_vpath: str, reg: SchemaRegistry) -> Optional[str]:
    """Locate the `.SCENE.MBIN` corresponding to an `.ANIM.MBIN`, `.ENTITY.MBIN`, `.DESCRIPTOR.MBIN`, or `.GEOMETRY.MBIN.PC`."""
    norm = normalize_vpath(target_vpath)
    nl = norm.lower()
    if nl.endswith(".scene.mbin"):
        return norm
    for suffix in (".geometry.mbin.pc", ".geometry.mbin", ".entity.mbin", ".descriptor.mbin"):
        if nl.endswith(suffix):
            cand = norm[: -len(suffix)] + ".scene.mbin"
            if vfs.locate(cand):
                return cand
            # Also try stripping `/entities/` subfolder (e.g. `.../entities/foo.entity.mbin` -> `.../foo.scene.mbin`)
            if "/entities/" in nl:
                cand2 = norm.replace("/entities/", "/").replace("/ENTITIES/", "/")
                cand2 = cand2[: -len(suffix)] + ".scene.mbin"
                if vfs.locate(cand2):
                    return cand2

    # For .ANIM.MBIN: search closest directory first (up=1..3), preferring scenes outside `/animation/`
    # (scenes inside `/animation/` are often skeleton-only dummy rigs).
    parts = norm.split("/")
    seen: set[str] = set()
    anim_fallback: Optional[str] = None
    for up in range(1, min(4, len(parts))):
        prefix = "/".join(parts[:-up])
        if not prefix:
            continue
        level_cands = (set(vfs.glob(f"{prefix}/*.scene.mbin")) | set(vfs.glob(f"{prefix}/**/*.scene.mbin"))) - seen
        seen.update(level_cands)
        ordered = sorted(level_cands, key=lambda p: ("/animation/" in p.lower(), p.count("/"), p))
        for cand in ordered:
            if not _scene_has_geometry(vfs, cand, reg):
                continue
            if "/animation/" in cand.lower():
                if anim_fallback is None:
                    anim_fallback = cand
                continue
            return cand
    return anim_fallback


def _extract_vpath_to(vfs: PakVFS, vpath: str, dest_root: Path) -> Optional[Path]:
    norm = normalize_vpath(vpath)
    if not vfs.locate(norm):
        return None
    dst = dest_root / norm
    if dst.exists():
        return dst
    raw = vfs.read_bytes(norm)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(raw)
    return dst


def _collect_scene_refs(
    node: dict[str, Any],
    materials: set[str],
    attachments: set[str],
    references: Optional[set[str]] = None,
) -> None:
    for attr in node.get("Attributes", []):
        name = attr.get("Name", "")
        val = str(attr.get("Value", "")).strip()
        if not val:
            continue
        if name == "MATERIAL":
            materials.add(val)
        elif name == "ATTACHMENT":
            attachments.add(val)
        elif name == "SCENEGRAPH" and references is not None:
            references.add(val)
    for child in node.get("Children", []):
        if isinstance(child, dict):
            _collect_scene_refs(child, materials, attachments, references)


def _extract_scene_dependencies(
    vfs: PakVFS,
    scene_doc: Any,
    scene_vpath: str,
    out_root: Path,
    reg: SchemaRegistry,
    _visited_scenes: Optional[set[str]] = None,
) -> list[tuple[str, str]]:
    """Extract geometry, materials, DDS textures, entities, referenced sub-scenes, and animation clips."""
    visited = _visited_scenes if _visited_scenes is not None else set()
    visited.add(normalize_vpath(scene_vpath))

    geom_vpath = ""
    for attr in scene_doc.data.get("Attributes", []):
        if attr.get("Name") == "GEOMETRY":
            geom_vpath = str(attr.get("Value", "")).strip()
            break
    if geom_vpath:
        _extract_vpath_to(vfs, geom_vpath + ".PC", out_root)
        _extract_vpath_to(vfs, geom_vpath.replace(".GEOMETRY.MBIN", ".GEOMETRY.DATA.MBIN.PC"), out_root)

    mat_vpaths: set[str] = set()
    att_vpaths: set[str] = set()
    ref_vpaths: set[str] = set()
    _collect_scene_refs(scene_doc.data, mat_vpaths, att_vpaths, ref_vpaths)

    for ref_vp in sorted(ref_vpaths):
        if len(visited) >= 8:
            break
        norm_ref = normalize_vpath(ref_vp)
        if norm_ref in visited:
            continue
        rpath = _extract_vpath_to(vfs, ref_vp, out_root)
        if rpath is None:
            continue
        try:
            rdoc = read_mbin(rpath, reg)
            _extract_scene_dependencies(vfs, rdoc, ref_vp, out_root, reg, visited)
        except Exception:
            continue

    for mat_vp in sorted(mat_vpaths):
        mpath = _extract_vpath_to(vfs, mat_vp, out_root)
        if mpath is None:
            continue
        try:
            mdoc = read_mbin(mpath, reg)
            for smp in mdoc.data.get("Samplers", []):
                smap = str(smp.get("Map", "")).strip()
                if smap:
                    _extract_vpath_to(vfs, smap, out_root)
        except Exception:
            continue

    discovered_anims: list[tuple[str, str]] = []
    seen_anims: set[str] = set()

    for att_vp in sorted(att_vpaths):
        apath = _extract_vpath_to(vfs, att_vp, out_root)
        if apath is None:
            continue
        try:
            adoc = read_mbin(apath, reg)
            for comp in adoc.data.get("Components", []):
                if isinstance(comp, dict) and "Idle" in comp and "Anims" in comp:
                    idle_fn = str((comp.get("Idle") or {}).get("Filename", "")).strip()
                    if idle_fn:
                        _extract_vpath_to(vfs, idle_fn, out_root)
                        key = Path(idle_fn).stem.replace(".ANIM", "").upper()
                        if key not in seen_anims:
                            seen_anims.add(key)
                            discovered_anims.append((key, normalize_vpath(idle_fn)))
                    for anim in comp.get("Anims", []) or []:
                        if isinstance(anim, dict):
                            fn = str(anim.get("Filename", "")).strip()
                            nm = str(anim.get("Name", "")).strip() or Path(fn).stem.replace(".ANIM", "")
                            if fn:
                                _extract_vpath_to(vfs, fn, out_root)
                                key = nm.upper()
                                if key not in seen_anims:
                                    seen_anims.add(key)
                                    discovered_anims.append((key, normalize_vpath(fn)))
        except Exception:
            continue

    # Also discover sibling animation/*.anim.mbin clips in the scene's folder (limit 16)
    scene_dir = normalize_vpath(scene_vpath).rsplit("/", 1)[0]
    if scene_dir:
        for anim_vp in sorted(vfs.glob(f"{scene_dir}/**/*.anim.mbin"))[:16]:
            _extract_vpath_to(vfs, anim_vp, out_root)
            key = Path(anim_vp).stem.replace(".ANIM", "").upper()
            if key not in seen_anims:
                seen_anims.add(key)
                discovered_anims.append((key, anim_vp))

    return discovered_anims


def _export_diffuse_png(mat: Any, out_root: Path) -> Optional[str]:
    if mat is None or mat.diffuse is None or getattr(mat.diffuse, "image", None) is None:
        return None
    tex_dir = out_root / "_preview_textures"
    tex_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(mat.diffuse.path.as_posix().encode("utf-8")).hexdigest()[:12]
    out_png = tex_dir / f"{digest}.png"
    if not out_png.exists():
        mat.diffuse.image.save(out_png)
    return str(out_png)


def _collect_mesh_frames(
    insp: Any,
    out_root: Path,
    anim_key: Optional[str],
    max_frames: int = 60,
) -> tuple[list[float], list[int], list[dict[str, Any]], list[list[float]], float]:
    """Build flat + per-submesh triangle data (with UVs & diffuse PNGs) and animated frames."""
    rest_positions: list[float] = []
    indices: list[int] = []
    submeshes: list[dict[str, Any]] = []
    base_vertex_offset = 0

    for m in insp.meshes:
        sm_pos: list[float] = []
        sm_uvs: list[float] = []
        for vx, vy, vz in m.vertices:
            pt = (round(vx, 5), round(vy, 5), round(vz, 5))
            rest_positions.extend(pt)
            sm_pos.extend(pt)
        for u, v in m.uvs:
            sm_uvs.extend((round(float(u), 5), round(1.0 - float(v), 5)))
        for idx in m.indices:
            indices.append(base_vertex_offset + idx)
        base_vertex_offset += len(m.vertices)

        mat = m.material
        diffuse_png = _export_diffuse_png(mat, out_root)
        base_rgba = list(mat.base_rgba) if mat is not None else [0.75, 0.82, 0.90, 1.0]
        submeshes.append({
            "name": m.name,
            "parent_bone": m.parent_bone or "",
            "vertex_count": len(m.vertices),
            "positions": sm_pos,
            "indices": list(m.indices),
            "uvs": sm_uvs,
            "diffuse_png": diffuse_png or "",
            "base_rgba": [round(float(c), 4) for c in base_rgba],
        })

    frames_out: list[list[float]] = []
    fps = 30.0

    if anim_key and anim_key.upper() in insp.anim_metadata:
        meta = insp.anim_metadata[anim_key.upper()]
        total_frames = max(1, int(meta.get("FrameCount", 1)))
        step = max(1, (total_frames + max_frames - 1) // max_frames)
        sampled_indices = list(range(0, total_frames, step))[:max_frames]

        joint_rest: dict[str, tuple[tuple[float, float, float], tuple[float, float, float, float]]] = {}
        for j in insp.joints:
            joint_rest[j.name] = (j.world_pos, euler_deg_to_quat(*j.rot_deg))

        joint_by_idx: dict[int, str] = {
            j.joint_index: j.name for j in insp.joints if j.joint_index is not None and j.joint_index >= 0
        }
        inv_bind: dict[int, tuple[float, ...]] = getattr(insp, "joint_inv_bind", {}) or {}

        def _bone_world_row_mat(pos: tuple[float, float, float], q: tuple[float, float, float, float]) -> tuple[float, ...]:
            qx, qy, qz, qw = q
            xx, yy, zz = qx * qx, qy * qy, qz * qz
            xy, xz, yz = qx * qy, qx * qz, qy * qz
            wx, wy, wz = qw * qx, qw * qy, qw * qz
            # Row-vector rotation matrix: v_out = v_in * M
            return (
                1.0 - 2.0 * (yy + zz), 2.0 * (xy + wz), 2.0 * (xz - wy), 0.0,
                2.0 * (xy - wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz + wx), 0.0,
                2.0 * (xz + wy), 2.0 * (yz - wx), 1.0 - 2.0 * (xx + yy), 0.0,
                pos[0], pos[1], pos[2], 1.0,
            )

        def _mul_row_mat4(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, ...]:
            return (
                a[0]*b[0] + a[1]*b[4] + a[2]*b[8]  + a[3]*b[12],
                a[0]*b[1] + a[1]*b[5] + a[2]*b[9]  + a[3]*b[13],
                a[0]*b[2] + a[1]*b[6] + a[2]*b[10] + a[3]*b[14],
                0.0,
                a[4]*b[0] + a[5]*b[4] + a[6]*b[8]  + a[7]*b[12],
                a[4]*b[1] + a[5]*b[5] + a[6]*b[9]  + a[7]*b[13],
                a[4]*b[2] + a[5]*b[6] + a[6]*b[10] + a[7]*b[14],
                0.0,
                a[8]*b[0] + a[9]*b[4] + a[10]*b[8]  + a[11]*b[12],
                a[8]*b[1] + a[9]*b[5] + a[10]*b[9]  + a[11]*b[13],
                a[8]*b[2] + a[9]*b[6] + a[10]*b[10] + a[11]*b[14],
                0.0,
                a[12]*b[0] + a[13]*b[4] + a[14]*b[8]  + a[15]*b[12],
                a[12]*b[1] + a[13]*b[5] + a[14]*b[9]  + a[15]*b[13],
                a[12]*b[2] + a[13]*b[6] + a[14]*b[10] + a[15]*b[14],
                1.0,
            )

        for fidx in sampled_indices:
            pose = evaluate_anim_pose(insp, anim_key, fidx)
            skin_mats: dict[int, tuple[float, ...]] = {}
            if inv_bind and joint_by_idx:
                for ji, jname in joint_by_idx.items():
                    if ji in inv_bind and jname in pose:
                        jp, jq = pose[jname]
                        skin_mats[ji] = _mul_row_mat4(inv_bind[ji], _bone_world_row_mat(jp, jq))

            frame_pos: list[float] = []
            for m in insp.meshes:
                s_idx = getattr(m, "skin_indices", None)
                s_wgt = getattr(m, "skin_weights", None)
                if s_idx and s_wgt and skin_mats and len(s_idx) == len(m.vertices):
                    for (vx, vy, vz), (j0, j1, j2, j3), (w0, w1, w2, w3) in zip(m.vertices, s_idx, s_wgt):
                        ox = oy = oz = 0.0
                        for ji, w in ((j0, w0), (j1, w1), (j2, w2), (j3, w3)):
                            if w <= 1e-6:
                                continue
                            sm_mat = skin_mats.get(ji)
                            if sm_mat is None:
                                ox += w * vx
                                oy += w * vy
                                oz += w * vz
                            else:
                                ox += w * (vx * sm_mat[0] + vy * sm_mat[4] + vz * sm_mat[8] + sm_mat[12])
                                oy += w * (vx * sm_mat[1] + vy * sm_mat[5] + vz * sm_mat[9] + sm_mat[13])
                                oz += w * (vx * sm_mat[2] + vy * sm_mat[6] + vz * sm_mat[10] + sm_mat[14])
                        frame_pos.extend((round(ox, 5), round(oy, 5), round(oz, 5)))
                elif m.parent_bone and m.parent_bone in pose and m.local_vertices:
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

    return rest_positions, indices, submeshes, frames_out, fps


def _extract_ngui_element_ids(node: Any, out: list[str], limit: int = 80) -> None:
    if len(out) >= limit or not isinstance(node, dict):
        return
    ed = node.get("Element Data") or node.get("ElementData") or {}
    el_id = str((ed.get("ID", "") if isinstance(ed, dict) else "") or node.get("ID", "")).strip()
    if el_id and el_id not in out:
        out.append(el_id)
    for child in node.get("Children", []) or []:
        _extract_ngui_element_ids(child, out, limit)


def _parse_riff_audio_info(audio_path: Path) -> dict[str, Any]:
    """Parse RIFF/WAV/WEM header chunks for real codec, sample rate, channels, and duration."""
    raw = audio_path.read_bytes()
    ext = audio_path.suffix.lower()
    info: dict[str, Any] = {
        "codec": "Ogg Vorbis" if ext == ".ogg" else ("PCM WAV" if ext == ".wav" else "Wwise Audio"),
        "sample_rate": 48000,
        "channels": 2,
        "duration_sec": 0.0,
        "duration_formatted": "00:00",
    }
    if len(raw) < 12 or raw[:4] != b"RIFF":
        return info

    pos = 12
    avg_bytes_per_sec = 0
    data_size = 0
    while pos + 8 <= len(raw):
        cid = raw[pos : pos + 4]
        csz = struct.unpack_from("<I", raw, pos + 4)[0]
        cstart = pos + 8
        if cid == b"fmt " and csz >= 16 and cstart + 16 <= len(raw):
            w_fmt, ch, sr, avg_bps = struct.unpack_from("<HHII", raw, cstart)
            info["channels"] = max(1, int(ch))
            info["sample_rate"] = max(8000, int(sr))
            avg_bytes_per_sec = int(avg_bps)
            if w_fmt == 0xFFFF:
                info["codec"] = "Wwise Vorbis (0xFFFF)"
            elif w_fmt == 1:
                info["codec"] = "PCM"
            elif w_fmt == 2:
                info["codec"] = "Wwise ADPCM"
            else:
                info["codec"] = f"Wwise (0x{w_fmt:04X})"
        elif cid == b"data":
            data_size = csz
        pos = cstart + csz + (csz & 1)

    if avg_bytes_per_sec > 0 and data_size > 0:
        dur = data_size / float(avg_bytes_per_sec)
        info["duration_sec"] = round(dur, 2)
        sec = max(0, int(round(dur)))
        info["duration_formatted"] = f"{sec // 60:02d}:{sec % 60:02d}"
    return info


def _try_transcode_to_wav(audio_path: Path, out_wav: Path) -> Optional[str]:
    """Transcode .ogg/.wav/.wem to PCM .wav using vgmstream-cli or ffmpeg when supported."""
    if audio_path.suffix.lower() == ".wav":
        return str(audio_path)
    for exe, args in (
        ("vgmstream-cli", [str(audio_path), "-o", str(out_wav)]),
        ("ffmpeg", ["-y", "-i", str(audio_path), str(out_wav)]),
    ):
        tool = shutil.which(exe)
        if not tool and exe == "vgmstream-cli":
            winget_link = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "vgmstream-cli.exe"
            if winget_link.exists():
                tool = str(winget_link)
            else:
                pkgs = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
                if pkgs.exists():
                    hit = next(pkgs.glob("vgmstream*/vgmstream-cli.exe"), None)
                    if hit is not None:
                        tool = str(hit)
        if not tool:
            continue
        try:
            res = subprocess.run([tool, *args], capture_output=True, timeout=10)
            if res.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 44:
                return str(out_wav)
        except Exception:
            continue
    return None


def _extract_flipbook_from_material(mat_data: dict[str, Any]) -> tuple[int, int, float]:
    for uf in mat_data.get("Uniforms_Float", []) or []:
        if uf.get("Name") == "gUVScrollStepVec4":
            v = uf.get("Values", {})
            sx = float(v.get("X", 0.0))
            sy = float(v.get("Y", 0.0))
            fps = float(v.get("Z", 0.0))
            cols = max(1, int(round(1.0 / sx))) if 0.01 < sx < 1.0 else 1
            rows = max(1, int(round(1.0 / sy))) if 0.01 < sy < 1.0 else 1
            return cols, rows, (fps if fps > 0.0 else 24.0)
    return 1, 1, 24.0


def _eval_emitter_prop(prop: Any, default: float) -> float:
    if isinstance(prop, (int, float)):
        return float(prop)
    if isinstance(prop, dict):
        auth = str(prop.get("Authoring", "FixedValue"))
        if auth == "RandomRangeFloat":
            lo = float(prop.get("MinRandomValue", default))
            hi = float(prop.get("MaxRandomValue", default))
            return (lo + hi) * 0.5
        if auth == "Curves":
            return float(prop.get("CurveStartValue", default))
        return float(prop.get("FixedValue", default))
    return default


def _resolve_particle_material_vpath(vfs: PakVFS, norm: str) -> Optional[str]:
    stem_base = norm[: -len(".particle.mbin")]
    mat_cand = stem_base + ".material.mbin"
    if vfs.locate(mat_cand):
        return mat_cand
    short_stem = Path(stem_base).name.removesuffix("_emitter").removesuffix("emitter")
    alt_cand = str(Path(stem_base).parent / (short_stem + ".material.mbin")).replace("\\", "/")
    if vfs.locate(alt_cand):
        return alt_cand
    hits = vfs.glob(f"*{short_stem}*.material.mbin")
    return hits[0] if hits else None


def _build_vfx_payload(
    vfs: PakVFS,
    particle_vpath: str,
    material_vpath: Optional[str],
    out_root: Path,
    reg: SchemaRegistry,
) -> dict[str, Any]:
    pfile = _extract_vpath_to(vfs, particle_vpath, out_root)
    assert pfile is not None
    pdoc = read_mbin(pfile, reg)
    pdata = pdoc.data
    mxml_path = out_root / "preview.mxml"
    mxml_path.write_text(to_mxml(pdoc, reg), encoding="utf-8")

    sprite_png = ""
    cols, rows, fps = 1, 1, 24.0
    if material_vpath:
        mfile = _extract_vpath_to(vfs, material_vpath, out_root)
        if mfile is not None:
            mdata = read_mbin(mfile, reg).data
            cols, rows, fps = _extract_flipbook_from_material(mdata)
            for smp in mdata.get("Samplers", []) or []:
                smap = str(smp.get("Map", "")).strip()
                if smap:
                    dfile = _extract_vpath_to(vfs, smap, out_root)
                    if dfile is not None:
                        try:
                            dec = decode_dds_file(dfile)
                            if getattr(dec, "image", None) is not None:
                                out_png = out_root / "vfx_sprite.png"
                                dec.image.save(out_png)
                                sprite_png = str(out_png)
                        except Exception:
                            pass
                    break

    c_start = pdata.get("ColourStart", {})
    c_mid = pdata.get("ColourMiddle", c_start)
    c_end = pdata.get("ColourEnd", {})
    e_dir = pdata.get("EmitterDirection", {})
    spread_a = float(pdata.get("EmitterSpreadAngle", 0.0) or 0.0)
    spread_b = float(pdata.get("EmitterSpreadAngleMin", 0.0) or 0.0)
    spread_deg = max(spread_a, spread_b) if (spread_a > 0 or spread_b > 0) else 25.0

    ps_raw = pdata.get("ParticleSize") or pdata.get("Size") or {}
    gen_size = ps_raw.get("GeneralSize", ps_raw) if isinstance(ps_raw, dict) else {}
    size_val = max(0.1, _eval_emitter_prop(gen_size, 1.0))
    if isinstance(gen_size, dict) and gen_size.get("Authoring") == "Curves":
        s0 = float(gen_size.get("CurveStartValue", size_val) or size_val)
        s1 = float(gen_size.get("CurveMidValue", s0) or s0)
        s2 = float(gen_size.get("CurveEndValue", s1) or s1)
    else:
        s0 = s1 = s2 = size_val

    return {
        "ok": True,
        "mode": "VFX",
        "vpath": particle_vpath,
        "material_vpath": material_vpath or "",
        "sprite_png": sprite_png,
        "mxml_path": str(mxml_path),
        "flipbook": {"cols": cols, "rows": rows, "fps": fps},
        "vfx": {
            "max_count": int(pdata.get("MaxCount", 30)),
            "emission_rate": max(1.0, _eval_emitter_prop(pdata.get("EmissionRate"), 10.0)),
            "particle_life": max(0.2, _eval_emitter_prop(pdata.get("ParticleLife"), 1.5)),
            "speed": _eval_emitter_prop(pdata.get("ParticleSpeedMultiplier"), 1.5),
            "gravity": _eval_emitter_prop(pdata.get("ParticleGravity"), 0.0),
            "size": size_val,
            "size_curve": [s0, s1, s2],
            "spread_deg": spread_deg,
            "mid_life_ratio": float(pdata.get("EmitterMidLifeRatio", 0.5) or 0.5),
            "emitter_dir": [float(e_dir.get("X", 0.0)), float(e_dir.get("Y", 1.0)), float(e_dir.get("Z", 0.0))],
            "oneshot": bool(pdata.get("Oneshot", False)),
            "colour_start": [
                float(c_start.get("R", 1.0)),
                float(c_start.get("G", 0.65)),
                float(c_start.get("B", 0.2)),
                float(c_start.get("A", 1.0)),
            ],
            "colour_middle": [
                float(c_mid.get("R", 1.0)),
                float(c_mid.get("G", 0.65)),
                float(c_mid.get("B", 0.2)),
                float(c_mid.get("A", 1.0)),
            ],
            "colour_end": [
                float(c_end.get("R", 0.9)),
                float(c_end.get("G", 0.2)),
                float(c_end.get("B", 0.05)),
                float(c_end.get("A", 0.0)),
            ],
        },
    }


def export_pak_preview(
    vpath: str,
    out_dir: Path | str,
    *,
    game_dir: Optional[Path] = None,
    anim_override: Optional[str] = None,
    hidden_ui_paths: Optional[set[str]] = None,
    audio_seed: int = 0,
) -> dict[str, Any]:
    """Extract a PCBANKS asset and build a structured preview payload in `out_dir`."""
    nms_dir = game_dir or detect_nms_game_dir()
    if nms_dir is None:
        raise FileNotFoundError("Could not locate No Man's Sky installation directory.")
    pcbanks = Path(nms_dir) / "GAMEDATA" / "PCBANKS"
    if not pcbanks.exists():
        raise FileNotFoundError(f"PCBANKS directory not found: {pcbanks}")

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    import tempfile

    cache_path = ORION_ROOT / "runtime" / "cache" / "pcbanks_index.json"
    norm = normalize_vpath(vpath)
    lower = norm.lower()

    with PakVFS(pcbanks, cache_path=cache_path) as vfs:
        if not vfs.locate(norm):
            raise FileNotFoundError(f"Asset not found in PCBANKS: {norm}")

        if lower.endswith((".ttf", ".otf")):
            from PIL import Image, ImageDraw, ImageFont

            font_file = _extract_vpath_to(vfs, norm, out_root)
            assert font_file is not None
            out_png = out_root / "font_preview.png"
            img = Image.new("RGBA", (1024, 580), (16, 19, 26, 255))
            draw = ImageDraw.Draw(img)
            draw.rectangle([0, 0, 1024, 56], fill=(22, 26, 36, 255))
            draw.line([0, 56, 1024, 56], fill=(42, 48, 61, 255), width=1)

            f_hdr = ImageFont.truetype(str(font_file), 24)
            draw.text((24, 14), f"{font_file.name}  •  TrueType Font Specimen", font=f_hdr, fill=(251, 191, 36, 255))

            y_cur = 78
            for sz, sample in (
                (44, "NO MAN'S SKY  //  ORION STUDIO"),
                (30, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
                (26, "abcdefghijklmnopqrstuvwxyz  0123456789"),
                (20, "!@#$%^&*()_+-=[]{}|;:',.<>/?  ORION PASS v3"),
                (15, "Sistema Solar • Anomalia Espacial • Hiperpropulsor Carregado 100%"),
            ):
                f_sz = ImageFont.truetype(str(font_file), sz)
                draw.text((24, y_cur), sample, font=f_sz, fill=(236, 238, 242, 255))
                y_cur += sz + 26

            img.save(out_png)
            return {
                "ok": True,
                "mode": "FONT",
                "vpath": norm,
                "file_path": str(font_file),
                "png_path": str(out_png),
                "font_name": font_file.stem,
                "size_bytes": font_file.stat().st_size,
            }

        if lower.endswith(".dds"):
            dds_file = _extract_vpath_to(vfs, norm, out_root)
            assert dds_file is not None
            png_path = ""
            width = height = mip_count = 0
            fourcc = "DDS"
            try:
                dec = decode_dds_file(dds_file)
                width, height, mip_count, fourcc = dec.width, dec.height, dec.mip_count, dec.fourcc
                if getattr(dec, "image", None) is not None:
                    out_png = out_root / "dds_preview.png"
                    dec.image.save(out_png)
                    png_path = str(out_png)
            except Exception:
                pass
            return {
                "ok": True,
                "mode": "DDS",
                "vpath": norm,
                "file_path": str(dds_file),
                "png_path": png_path,
                "width": width,
                "height": height,
                "mip_count": mip_count,
                "format": fourcc,
            }

        if lower.endswith((".wem", ".ogg", ".wav")):
            from toolchain.platform.nms_audio_synth import compute_wav_waveform_bars, get_or_build_wem_name_map

            audio_file = _extract_vpath_to(vfs, norm, out_root)
            assert audio_file is not None
            ainfo = _parse_riff_audio_info(audio_file)
            wav_path = _try_transcode_to_wav(audio_file, out_root / "audio_preview.wav")
            wem_id = Path(norm).stem
            wem_names = get_or_build_wem_name_map(vfs, ORION_ROOT / "runtime" / "cache" / "wem_names.json")
            display_name = wem_names.get(wem_id, "")
            note = f"{display_name} • Decoded to PCM WAV" if (wav_path and display_name) else (
                "Decoded to PCM WAV • Ready to play" if wav_path else "Wwise Vorbis (0xFFFF) requires vgmstream-cli."
            )
            waveform = compute_wav_waveform_bars(Path(wav_path)) if wav_path else []
            return {
                "ok": True,
                "mode": "AUDIO",
                "vpath": norm,
                "file_path": str(audio_file),
                "playable_wav_path": wav_path or "",
                "audio_display_name": display_name,
                "audio_note": note,
                "waveform": waveform,
                "is_procedural": False,
                "seed": audio_seed,
                **ainfo,
            }

        if lower.endswith(".bnk"):
            from toolchain.platform.nms_audio_synth import parse_bnk_streams, synthesize_procedural_nms_wav

            bnk_file = _extract_vpath_to(vfs, norm, out_root)
            assert bnk_file is not None
            streams = parse_bnk_streams(bnk_file.read_bytes())
            wav_path = None
            for wid, wbytes in streams[:4]:
                wem_p = out_root / f"bnk_{wid}.wem"
                wem_p.write_bytes(wbytes)
                wav_path = _try_transcode_to_wav(wem_p, out_root / f"bnk_{wid}.wav")
                if wav_path:
                    break
            if wav_path:
                ainfo = _parse_riff_audio_info(out_root / f"bnk_{streams[0][0]}.wem")
                note = f"SoundBank ({len(streams)} embedded WEM streams) • Decoded stream ready"
            else:
                out_wav = out_root / f"bnk_synth_{audio_seed}.wav"
                ainfo = synthesize_procedural_nms_wav(out_wav, seed=audio_seed, vpath=norm)
                wav_path = str(out_wav)
                note = f"SoundBank ({len(streams)} WEM streams) • Procedural preview synth active"
            return {
                "ok": True,
                "mode": "AUDIO",
                "vpath": norm,
                "file_path": str(bnk_file),
                "playable_wav_path": wav_path or "",
                "audio_note": note,
                "bnk_stream_count": len(streams),
                **ainfo,
            }

        if lower.endswith(".particle.mbin"):
            reg = SchemaRegistry.load_or_extract()
            return _build_vfx_payload(vfs, norm, _resolve_particle_material_vpath(vfs, norm), out_root, reg)

        if lower.endswith(".material.mbin"):
            reg = SchemaRegistry.load_or_extract()
            mfile = _extract_vpath_to(vfs, norm, out_root)
            assert mfile is not None
            mdoc = read_mbin(mfile, reg)
            cols, rows, fps = _extract_flipbook_from_material(mdoc.data)
            if cols > 1 or rows > 1:
                for smp in mdoc.data.get("Samplers", []) or []:
                    smap = str(smp.get("Map", "")).strip()
                    if smap:
                        dfile = _extract_vpath_to(vfs, smap, out_root)
                        if dfile is not None:
                            png_path = ""
                            w = h = mips = 0
                            fmt = "DDS"
                            try:
                                dec = decode_dds_file(dfile)
                                w, h, mips, fmt = dec.width, dec.height, dec.mip_count, dec.fourcc
                                if getattr(dec, "image", None) is not None:
                                    out_png = out_root / "dds_preview.png"
                                    dec.image.save(out_png)
                                    png_path = str(out_png)
                            except Exception:
                                pass
                            return {
                                "ok": True,
                                "mode": "DDS",
                                "vpath": norm,
                                "file_path": str(dfile),
                                "png_path": png_path,
                                "width": w,
                                "height": h,
                                "mip_count": mips,
                                "format": fmt,
                                "flipbook": {"cols": cols, "rows": rows, "fps": fps},
                            }
                        break
            mxml_path = out_root / "preview.mxml"
            mxml_path.write_text(to_mxml(mdoc, reg), encoding="utf-8")
            return {"ok": True, "mode": "MBIN", "vpath": norm, "mxml_path": str(mxml_path), "template": mdoc.template_name}

        if lower.endswith(".xml"):
            import xml.etree.ElementTree as ET
            from toolchain.platform.nms_audio_synth import (
                compute_wav_waveform_bars,
                extract_pulse_xml_tracks,
                get_or_build_wem_name_map,
                parse_bnk_streams,
                synthesize_procedural_nms_wav,
                synthesize_soundscape_or_instrument_wav,
            )

            xml_file = _extract_vpath_to(vfs, norm, out_root)
            assert xml_file is not None
            xml_raw = xml_file.read_bytes()
            try:
                xroot = ET.fromstring(xml_raw.decode("utf-8", errors="replace"))
            except Exception:
                xroot = None

            is_music_xml = (
                xroot is not None
                and lower.startswith("music/")
                and xroot.tag in ("SoundScapeExport", "InstrumentExport", "ProjectExport")
                and (
                    xroot.find(".//SoundScapeIndex") is not None
                    or xroot.find(".//InstrumentIndex") is not None
                    or xroot.find(".//SoundScapeNames") is not None
                )
            )
            if is_music_xml:
                wem_names = get_or_build_wem_name_map(vfs, ORION_ROOT / "runtime" / "cache" / "wem_names.json")
                tracks = extract_pulse_xml_tracks(xml_raw, wem_names=wem_names)
                chosen_track = tracks[abs(audio_seed) % len(tracks)] if tracks else None
                matched_wid = (chosen_track or {}).get("wem_id", "")

                wav_path: Optional[str] = None
                wem_file: Optional[Path] = None
                ainfo: dict[str, Any] = {}
                if matched_wid:
                    wem_vp = f"audio/windows/media/{matched_wid}.wem"
                    if vfs.locate(wem_vp):
                        wem_file = _extract_vpath_to(vfs, wem_vp, out_root)
                        if wem_file is not None:
                            ainfo = _parse_riff_audio_info(wem_file)
                            wav_path = _try_transcode_to_wav(wem_file, out_root / f"pulse_wem_{matched_wid}.wav")
                            if wav_path:
                                ainfo["audio_note"] = f"Real WEM ({matched_wid}): {chosen_track['name']}"
                                ainfo["is_procedural"] = True
                                ainfo["seed"] = abs(audio_seed) % max(1, len(tracks))

                if not wav_path:
                    out_wav = out_root / f"pulse_{audio_seed}.wav"
                    ainfo = synthesize_soundscape_or_instrument_wav(out_wav, xml_raw, seed=audio_seed, vpath=norm)
                    wav_path = str(out_wav)

                return {
                    "ok": True,
                    "mode": "AUDIO",
                    "vpath": norm,
                    "file_path": str(wem_file or xml_file),
                    "playable_wav_path": wav_path,
                    "mxml_path": str(xml_file),
                    "audio_display_name": (chosen_track or {}).get("name") or ainfo.get("audio_note", ""),
                    "audio_tracks": tracks[:200],
                    "waveform": compute_wav_waveform_bars(Path(wav_path)),
                    **ainfo,
                }

            if xroot is not None and xroot.tag == "SoundBanksInfo" and lower.startswith("audio/"):
                media_items: list[dict[str, str]] = []
                bank_rel_path = ""
                for sb in xroot.findall(".//SoundBank"):
                    if not bank_rel_path:
                        bank_rel_path = (sb.findtext("Path") or "").strip()
                    for mf in sb.findall("./Media/File"):
                        fid = mf.attrib.get("Id", "").strip()
                        if not fid:
                            continue
                        media_items.append({
                            "id": fid,
                            "name": (mf.findtext("ShortName") or f"{fid}.wem").strip(),
                            "path": (mf.findtext("Path") or f"Media/{fid}.wem").strip(),
                            "location": mf.attrib.get("Location", "Memory"),
                        })

                if media_items:
                    idx = abs(audio_seed) % len(media_items)
                    chosen = media_items[idx]
                    xml_dir = norm.rsplit("/", 1)[0] if "/" in norm else "audio/windows"
                    wem_file: Optional[Path] = None
                    # 1. Try loose .wem (e.g. audio/windows/Media/<Id>.wem)
                    loose_vp = normalize_vpath(f"{xml_dir}/{chosen['path']}")
                    if vfs.locate(loose_vp):
                        wem_file = _extract_vpath_to(vfs, loose_vp, out_root)
                    elif vfs.locate(f"audio/windows/media/{chosen['id']}.wem"):
                        wem_file = _extract_vpath_to(vfs, f"audio/windows/media/{chosen['id']}.wem", out_root)

                    # 2. Try embedded .wem inside the SoundBank .bnk
                    if wem_file is None and bank_rel_path:
                        bnk_vp = normalize_vpath(f"{xml_dir}/{bank_rel_path}")
                        if not vfs.locate(bnk_vp):
                            bnk_vp = normalize_vpath(f"audio/windows/{bank_rel_path}")
                        bnk_file = _extract_vpath_to(vfs, bnk_vp, out_root)
                        if bnk_file is not None:
                            target_id = int(chosen["id"]) if chosen["id"].isdigit() else -1
                            for wid, wbytes in parse_bnk_streams(bnk_file.read_bytes()):
                                if wid == target_id or target_id < 0:
                                    wem_file = out_root / f"xml_{wid}.wem"
                                    wem_file.write_bytes(wbytes)
                                    break

                    wav_path = None
                    ainfo: dict[str, Any] = {"codec": "Wwise SoundBank XML", "sample_rate": 48000, "channels": 2, "duration_sec": 0.0, "duration_formatted": "00:00"}
                    if wem_file is not None and wem_file.exists():
                        ainfo = _parse_riff_audio_info(wem_file)
                        wav_path = _try_transcode_to_wav(wem_file, out_root / f"xml_track_{idx}_{chosen['id']}.wav")
                    if not wav_path:
                        out_wav = out_root / f"xml_synth_{idx}.wav"
                        ainfo = synthesize_procedural_nms_wav(out_wav, seed=idx, vpath=norm)
                        wav_path = str(out_wav)

                    tracks_out = [
                        {"index": ti, "name": f"{m['name']} (WEM {m['id']})", "wem_id": m["id"]}
                        for ti, m in enumerate(media_items[:200])
                    ]
                    return {
                        "ok": True,
                        "mode": "AUDIO",
                        "vpath": norm,
                        "file_path": str(wem_file or xml_file),
                        "playable_wav_path": wav_path or "",
                        "mxml_path": str(xml_file),
                        "audio_display_name": chosen["name"],
                        "audio_tracks": tracks_out,
                        "waveform": compute_wav_waveform_bars(Path(wav_path)) if wav_path else [],
                        "is_procedural": len(media_items) > 1,
                        "seed": idx,
                        "audio_note": f"Track {idx + 1}/{len(media_items)}: {chosen['name']} (WEM {chosen['id']})",
                        **ainfo,
                    }

            return {
                "ok": True,
                "mode": "MBIN",
                "vpath": norm,
                "mxml_path": str(xml_file),
                "template": "XML",
            }

        if lower.endswith(".texture.mbin"):
            reg = SchemaRegistry.load_or_extract()
            tfile = _extract_vpath_to(vfs, norm, out_root)
            assert tfile is not None
            tdoc = read_mbin(tfile, reg)
            mxml_path = out_root / "preview.mxml"
            mxml_path.write_text(to_mxml(tdoc, reg), encoding="utf-8")

            layers = tdoc.data.get("Layers", []) or []
            dds_vp = None
            for layer in layers:
                for tex in layer.get("Textures", []) or []:
                    for key in ("TextureName", "Diffuse", "Normal", "Mask"):
                        tname = str(tex.get(key, "")).strip()
                        if not tname:
                            continue
                        if vfs.locate(tname):
                            dds_vp = tname
                            break
                        bname = Path(tname.replace("\\", "/")).name.lower()
                        if bname.endswith(".dds"):
                            hits = vfs.glob(f"*{bname}")
                            if hits:
                                dds_vp = hits[0]
                                break
                    if dds_vp:
                        break
                if dds_vp:
                    break

            if dds_vp:
                dfile = _extract_vpath_to(vfs, dds_vp, out_root)
                if dfile is not None:
                    png_path = ""
                    w = h = mips = 0
                    fmt = "DDS"
                    try:
                        dec = decode_dds_file(dfile)
                        w, h, mips, fmt = dec.width, dec.height, dec.mip_count, dec.fourcc
                        if getattr(dec, "image", None) is not None:
                            out_png = out_root / "dds_preview.png"
                            dec.image.save(out_png)
                            png_path = str(out_png)
                    except Exception:
                        pass
                    return {
                        "ok": True,
                        "mode": "DDS",
                        "vpath": norm,
                        "file_path": str(dfile),
                        "png_path": png_path,
                        "mxml_path": str(mxml_path),
                        "width": w,
                        "height": h,
                        "mip_count": mips,
                        "format": f"{fmt} • {len(layers)} layers",
                        "template": tdoc.template_name,
                    }
            return {"ok": True, "mode": "MBIN", "vpath": norm, "mxml_path": str(mxml_path), "template": tdoc.template_name}

        if lower.endswith((".scene.mbin", ".geometry.mbin.pc", ".geometry.mbin", ".anim.mbin", ".entity.mbin", ".descriptor.mbin")):
            reg = SchemaRegistry.load_or_extract()
            scene_vpath = _find_matching_scene_vpath(vfs, norm, reg)
            if scene_vpath is None:
                extracted = _extract_vpath_to(vfs, norm, out_root)
                assert extracted is not None
                doc = read_mbin(extracted, reg)
                mxml_path = out_root / "preview.mxml"
                mxml_path.write_text(to_mxml(doc, reg), encoding="utf-8")
                return {
                    "ok": True,
                    "mode": "MBIN",
                    "vpath": norm,
                    "mxml_path": str(mxml_path),
                    "note": "No associated .SCENE.MBIN found; showing MXML.",
                }

            scene_file = _extract_vpath_to(vfs, scene_vpath, out_root)
            assert scene_file is not None
            scene_doc = read_mbin(scene_file, reg)

            # Check if this scene is a VFX emitter scene (has EMITTER child with DATA -> .PARTICLE.MBIN)
            if lower.endswith(".scene.mbin"):
                for ch in scene_doc.data.get("Children", []) or []:
                    if isinstance(ch, dict) and str(ch.get("Type", "")).upper() == "EMITTER":
                        attrs = {a.get("Name"): str(a.get("Value", "")) for a in ch.get("Attributes", []) or []}
                        if attrs.get("DATA"):
                            return _build_vfx_payload(vfs, attrs["DATA"], attrs.get("MATERIAL") or None, out_root, reg)
            discovered_anims = _extract_scene_dependencies(vfs, scene_doc, scene_vpath, out_root, reg)

            anim_key: Optional[str] = None
            if anim_override:
                anim_norm = normalize_vpath(anim_override)
                _extract_vpath_to(vfs, anim_norm, out_root)
                anim_key = Path(anim_norm).stem.replace(".ANIM", "").upper()
            elif lower.endswith(".anim.mbin"):
                _extract_vpath_to(vfs, norm, out_root)
                anim_key = Path(norm).stem.replace(".ANIM", "").upper()

            insp = inspect_nms_scene(scene_file, out_root, reg)
            for key, avp in discovered_anims:
                if key not in insp.anim_metadata:
                    apath = out_root / avp
                    if apath.exists():
                        try:
                            insp.anim_metadata[key] = read_mbin(apath, reg).data
                        except Exception:
                            pass
            if lower.endswith(".anim.mbin") and anim_key and anim_key not in insp.anim_metadata:
                anim_path = out_root / norm
                if anim_path.exists():
                    insp.anim_metadata[anim_key] = read_mbin(anim_path, reg).data
            elif not anim_key and insp.anim_metadata:
                anim_key = next(iter(insp.anim_metadata.keys()))

            rest_pos, indices, submeshes, frames, fps = _collect_mesh_frames(insp, out_root, anim_key)
            anim_clips_out = [
                {"name": key, "vpath": avp, "frame_count": int(insp.anim_metadata.get(key, {}).get("FrameCount", 1))}
                for key, avp in discovered_anims
                if key in insp.anim_metadata
            ]
            if anim_key and not any(c["name"] == anim_key for c in anim_clips_out) and anim_key in insp.anim_metadata:
                anim_clips_out.insert(0, {
                    "name": anim_key,
                    "vpath": norm if lower.endswith(".anim.mbin") else "",
                    "frame_count": int(insp.anim_metadata[anim_key].get("FrameCount", 1)),
                })

            mxml_path = out_root / "preview.mxml"
            try:
                mxml_path.write_text(to_mxml(scene_doc, reg), encoding="utf-8")
            except Exception:
                pass
            mesh_json_path = out_root / "mesh_preview.json"
            payload = {
                "scene_vpath": scene_vpath,
                "anim_vpath": norm if lower.endswith(".anim.mbin") else (anim_key or ""),
                "active_anim": anim_key or "",
                "format": "NMS Animation + Scene" if frames else "NMS Scene/Geometry",
                "vertex_count": len(rest_pos) // 3,
                "triangle_count": len(indices) // 3,
                "submesh_count": max(1, len(insp.meshes)),
                "joint_count": len(insp.joints),
                "locator_count": len(insp.locators),
                "material_count": len(insp.materials),
                "frame_count": len(frames),
                "fps": fps,
                "positions": rest_pos,
                "indices": indices,
                "submeshes": submeshes,
                "anim_clips": anim_clips_out,
                "frames": frames,
            }
            mesh_json_path.write_text(json.dumps(payload), encoding="utf-8")
            return {
                "ok": True,
                "mode": "3D",
                "vpath": norm,
                "scene_vpath": scene_vpath,
                "mesh_json_path": str(mesh_json_path),
                "mxml_path": str(mxml_path) if mxml_path.exists() else "",
                "frame_count": len(frames),
                "vertex_count": payload["vertex_count"],
                "triangle_count": payload["triangle_count"],
                "material_count": payload["material_count"],
            }

        # UI/*.MBIN -> MXML + Element Hierarchy + optional PNG render
        mbin_file = _extract_vpath_to(vfs, norm, out_root)
        assert mbin_file is not None
        reg = SchemaRegistry.load_or_extract()
        doc = read_mbin(mbin_file, reg)
        mxml_path = out_root / "preview.mxml"
        mxml_path.write_text(to_mxml(doc, reg), encoding="utf-8")

        if "bytebeat" in lower or "pulsedemo" in lower or "audiotable" in lower or lower.endswith("gcaudioglobals.global.mbin"):
            from toolchain.platform.nms_audio_synth import compute_wav_waveform_bars, synthesize_procedural_nms_wav

            out_wav = out_root / f"procedural_{audio_seed}.wav"
            ainfo = synthesize_procedural_nms_wav(out_wav, seed=audio_seed, mbin_data=doc.data, vpath=norm)
            return {
                "ok": True,
                "mode": "AUDIO",
                "vpath": norm,
                "file_path": str(mbin_file),
                "playable_wav_path": str(out_wav),
                "mxml_path": str(mxml_path),
                "waveform": compute_wav_waveform_bars(out_wav),
                "audio_note": f"Procedural NMS Audio (Seed #{audio_seed}) • Ready to play",
                **ainfo,
            }

        if lower.startswith("ui/") and "ngui" in doc.template_name.lower():
            elem_ids: list[str] = []
            _extract_ngui_element_ids(doc.data, elem_ids)
            ui_tree: list[dict[str, Any]] = []
            ui_png_path = ""
            try:
                from toolchain.ui_tokens.ui_previewer import render_mxml_preview

                out_png = out_root / "ui_preview.png"
                render_mxml_preview(mxml_path, out_png, hidden_paths=hidden_ui_paths, tree_out=ui_tree)
                if out_png.exists():
                    ui_png_path = str(out_png)
            except Exception:
                pass
            return {
                "ok": True,
                "mode": "UI",
                "vpath": norm,
                "mxml_path": str(mxml_path),
                "png_path": ui_png_path,
                "element_ids": elem_ids,
                "ui_tree": ui_tree,
                "template": doc.template_name,
            }

        return {
            "ok": True,
            "mode": "MBIN",
            "vpath": norm,
            "mxml_path": str(mxml_path),
            "template": doc.template_name,
        }


def extract_pak_items_to_dir(
    vpaths: list[str],
    dest_dir: Path | str,
    *,
    game_dir: Optional[Path] = None,
    with_deps: bool = False,
) -> list[str]:
    """Extract one or more PCBANKS virtual paths into `dest_dir` preserving relative structure."""
    nms_dir = game_dir or detect_nms_game_dir()
    if nms_dir is None:
        raise FileNotFoundError("Could not locate No Man's Sky installation directory.")
    pcbanks = Path(nms_dir) / "GAMEDATA" / "PCBANKS"
    if not pcbanks.exists():
        raise FileNotFoundError(f"PCBANKS directory not found: {pcbanks}")

    import tempfile

    cache_path = ORION_ROOT / "runtime" / "cache" / "pcbanks_index.json"
    out_root = Path(dest_dir).resolve()
    written_set: set[str] = set()
    reg = SchemaRegistry.load_or_extract() if with_deps else None
    with PakVFS(pcbanks, cache_path=cache_path) as vfs:
        for vp in vpaths:
            dst = _extract_vpath_to(vfs, vp, out_root)
            if dst is not None:
                written_set.add(str(dst))
                if with_deps and reg is not None:
                    nl = normalize_vpath(vp).lower()
                    try:
                        if nl.endswith(".scene.mbin"):
                            sdoc = read_mbin(dst, reg)
                            _extract_scene_dependencies(vfs, sdoc, vp, out_root, reg)
                        elif nl.endswith(".material.mbin"):
                            mdoc = read_mbin(dst, reg)
                            for smp in mdoc.data.get("Samplers", []) or []:
                                smap = str(smp.get("Map", "")).strip()
                                if smap:
                                    _extract_vpath_to(vfs, smap, out_root)
                    except Exception:
                        pass
        if with_deps:
            for p in out_root.rglob("*"):
                if p.is_file():
                    written_set.add(str(p))
    return sorted(written_set)


def export_organized_asset(
    vpath: str,
    dest_dir: Path | str,
    *,
    game_dir: Optional[Path] = None,
    organized: bool = True,
    create_subfolder: bool = True,
    include_geometry: bool = True,
    include_materials: bool = True,
    include_animations: bool = True,
    convert_dds_to_png: bool = False,
    decompile_mxml: bool = False,
) -> dict[str, Any]:
    """Export a PCBANKS asset and chosen dependency categories into an organized folder structure."""
    nms_dir = game_dir or detect_nms_game_dir()
    if nms_dir is None:
        raise FileNotFoundError("Could not locate No Man's Sky installation directory.")
    pcbanks = Path(nms_dir) / "GAMEDATA" / "PCBANKS"
    if not pcbanks.exists():
        raise FileNotFoundError(f"PCBANKS directory not found: {pcbanks}")

    norm = normalize_vpath(vpath)
    asset_name = Path(norm).name.split(".")[0] or "ExportedAsset"
    base_out = Path(dest_dir).resolve()
    if create_subfolder:
        base_out = base_out / asset_name
    base_out.mkdir(parents=True, exist_ok=True)

    import tempfile

    cache_path = ORION_ROOT / "runtime" / "cache" / "pcbanks_index.json"
    reg = SchemaRegistry.load_or_extract()
    exported_files: list[str] = []

    with tempfile.TemporaryDirectory() as td:
        tmp_root = Path(td)
        with PakVFS(pcbanks, cache_path=cache_path) as vfs:
            if not vfs.locate(norm):
                raise FileNotFoundError(f"Asset not found in PCBANKS: {norm}")

            scene_vpath = _find_matching_scene_vpath(vfs, norm, reg) if any(
                norm.lower().endswith(ext)
                for ext in (".scene.mbin", ".geometry.mbin.pc", ".geometry.mbin", ".anim.mbin", ".entity.mbin", ".descriptor.mbin")
            ) else None

            if scene_vpath:
                sfile = _extract_vpath_to(vfs, scene_vpath, tmp_root)
                if sfile is not None:
                    sdoc = read_mbin(sfile, reg)
                    _extract_scene_dependencies(vfs, sdoc, scene_vpath, tmp_root, reg)
            main_file = _extract_vpath_to(vfs, norm, tmp_root)
            mat_to_extract = None
            if main_file is not None and norm.lower().endswith(".material.mbin"):
                mat_to_extract = main_file
            elif norm.lower().endswith(".particle.mbin"):
                mat_vp = _resolve_particle_material_vpath(vfs, norm)
                if mat_vp:
                    mat_to_extract = _extract_vpath_to(vfs, mat_vp, tmp_root)
                try:
                    vfx_meta = _build_vfx_payload(vfs, norm, mat_vp, tmp_root / "_vfx_meta", reg)
                    cfg_out = (base_out / "particles") if organized else base_out
                    cfg_out.mkdir(parents=True, exist_ok=True)
                    cfg_file = cfg_out / f"{asset_name}_particle_config.json"
                    cfg_file.write_text(json.dumps({
                        "vpath": norm,
                        "material_vpath": mat_vp or "",
                        "flipbook": vfx_meta.get("flipbook"),
                        "vfx": vfx_meta.get("vfx"),
                    }, indent=2), encoding="utf-8")
                    exported_files.append(str(cfg_file))
                except Exception:
                    pass
                shutil.rmtree(tmp_root / "_vfx_meta", ignore_errors=True)

            if mat_to_extract is not None:
                try:
                    mdoc = read_mbin(mat_to_extract, reg)
                    for smp in mdoc.data.get("Samplers", []) or []:
                        smap = str(smp.get("Map", "")).strip()
                        if smap:
                            _extract_vpath_to(vfs, smap, tmp_root)
                except Exception:
                    pass

        for src in tmp_root.rglob("*"):
            if not src.is_file():
                continue
            rel = src.relative_to(tmp_root)
            sl = src.name.lower()
            is_geom = ".geometry." in sl or sl.endswith(".scene.mbin")
            is_mat_tex = sl.endswith((".material.mbin", ".dds", ".texture.mbin"))
            is_anim = sl.endswith((".anim.mbin", ".entity.mbin"))

            if is_geom and not include_geometry and sl != Path(norm).name.lower():
                continue
            if is_mat_tex and not include_materials and sl != Path(norm).name.lower():
                continue
            if is_anim and not include_animations and sl != Path(norm).name.lower():
                continue

            if organized:
                if sl.endswith(".scene.mbin"):
                    bucket = "scenes"
                elif ".geometry." in sl:
                    bucket = "geometry"
                elif sl.endswith(".particle.mbin"):
                    bucket = "particles"
                elif sl.endswith(".material.mbin"):
                    bucket = "materials"
                elif sl.endswith((".dds", ".texture.mbin")):
                    bucket = "textures"
                elif sl.endswith((".anim.mbin", ".entity.mbin")):
                    bucket = "animations"
                elif sl.endswith((".wem", ".bnk", ".wav", ".ogg")):
                    bucket = "audio"
                elif sl.endswith((".ttf", ".otf")):
                    bucket = "fonts"
                else:
                    bucket = "data"
                dst = base_out / bucket / src.name
            else:
                dst = base_out / rel

            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
            exported_files.append(str(dst))

            if convert_dds_to_png and sl.endswith(".dds"):
                try:
                    dec = decode_dds_file(dst)
                    if getattr(dec, "image", None) is not None:
                        png_dst = (base_out / "textures_png" / (dst.stem + ".png")) if organized else dst.with_suffix(".png")
                        png_dst.parent.mkdir(parents=True, exist_ok=True)
                        dec.image.save(png_dst)
                        exported_files.append(str(png_dst))
                except Exception:
                    pass

            if decompile_mxml and (sl.endswith(".mbin") or sl.endswith(".mbin.pc")):
                try:
                    doc = read_mbin(dst, reg)
                    mxml_dst = (base_out / "mxml" / (dst.name + ".mxml")) if organized else Path(str(dst) + ".mxml")
                    mxml_dst.parent.mkdir(parents=True, exist_ok=True)
                    mxml_dst.write_text(to_mxml(doc, reg), encoding="utf-8")
                    exported_files.append(str(mxml_dst))
                except Exception:
                    pass

    return {
        "ok": True,
        "output_dir": str(base_out),
        "file_count": len(exported_files),
        "files": exported_files[:50],
    }
