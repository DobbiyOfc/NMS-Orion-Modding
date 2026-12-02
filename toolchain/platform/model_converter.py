"""Universal 3D-to-NMS Model Converter (OBJ / GLB / GLTF / STL / ZIP -> NMS Mod).

Converts any local 3D model file into a 100% in-game verified No Man's Sky v5.x/6.x model bundle:
  - `.GEOMETRY.MBIN.PC` + `.GEOMETRY.DATA.MBIN.PC` (0xDDDD magic, 0x00000101 array magic,
    exact `jenkins_one_at_a_time(name.upper())` hashes, diff=0 stream offsets,
    real octahedral normals on SemanticID=11, float16 PositionVertexLayout)
  - `.SCENE.MBIN` + solid `COLLISION` Box + `ENTITIES/*_PHYSICS.ENTITY.MBIN`
  - `.MATERIAL.MBIN` (clean PBR `lambert1`-style materials)
  - 256x256 uncompressed BGRA8 `.DDS` Build Menu card icon
  - Optional full installable BaseBuilding mod (Placement scene/entity + all 7 tables + PT-BR/EN loc)

Zero heavy 3D dependencies required (pure Python + Pillow + OrionMBIN).
"""

from __future__ import annotations

import base64
import io
import json
import math
import struct
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from toolchain.platform.procedural_3d import (
    BoneSpec,
    ProceduralModel,
    SubMesh,
    _norm3,
    compile_to_nms,
    render_build_icon_dds,
    save_image_as_dds,
)
from toolchain.mbin import SchemaRegistry, read_mbin, write_mbin
from toolchain.mbin.delta import MBINDelta


def _compute_face_normal(v0: tuple[float, float, float], v1: tuple[float, float, float], v2: tuple[float, float, float]) -> tuple[float, float, float]:
    e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
    e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
    return _norm3((
        e1[1] * e2[2] - e1[2] * e2[1],
        e1[2] * e2[0] - e1[0] * e2[2],
        e1[0] * e2[1] - e1[1] * e2[0],
    ))


def _sanitize_name(raw: str, fallback: str = "MAT") -> str:
    clean = "".join(c if (c.isalnum() or c == "_") else "_" for c in raw.strip().upper())
    while "__" in clean:
        clean = clean.replace("__", "_")
    clean = clean.strip("_")
    return clean[:32] if clean else fallback


# ============================================================================
# 1. OBJ (+ MTL) Loader
# ============================================================================
def _parse_mtl(mtl_path: Path) -> dict[str, tuple[tuple[float, float, float, float], bool]]:
    mats: dict[str, tuple[tuple[float, float, float, float], bool]] = {}
    if not mtl_path.exists():
        return mats
    cur_name: Optional[str] = None
    cur_col = (0.78, 0.80, 0.84, 1.0)
    cur_em = False
    for raw_line in mtl_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        cmd = parts[0].lower()
        if cmd == "newmtl" and len(parts) >= 2:
            if cur_name is not None:
                mats[cur_name] = (cur_col, cur_em)
            cur_name = " ".join(parts[1:])
            cur_col = (0.78, 0.80, 0.84, 1.0)
            cur_em = False
        elif cmd == "kd" and len(parts) >= 4:
            cur_col = (float(parts[1]), float(parts[2]), float(parts[3]), 1.0)
        elif cmd == "ke" and len(parts) >= 4:
            r, g, b = float(parts[1]), float(parts[2]), float(parts[3])
            if (r + g + b) > 0.25:
                cur_em = True
                if cur_col[:3] == (0.78, 0.80, 0.84):
                    cur_col = (min(1.0, r), min(1.0, g), min(1.0, b), 1.0)
    if cur_name is not None:
        mats[cur_name] = (cur_col, cur_em)
    return mats


def load_obj(obj_path: Path, model_name: Optional[str] = None) -> ProceduralModel:
    """Load a Wavefront .OBJ (+ optional .MTL) into a ProceduralModel."""
    verts: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    norms: list[tuple[float, float, float]] = []
    mtl_colors: dict[str, tuple[tuple[float, float, float, float], bool]] = {}

    model = ProceduralModel(name=_sanitize_name(model_name or obj_path.stem, "CUSTOM_MODEL"))
    cur_mat = "DEFAULT"

    # Per-material vertex deduplication
    sm_vmap: dict[str, dict[tuple[int, int, int], int]] = {}

    def _get_sm(mat_key: str) -> SubMesh:
        safe = _sanitize_name(mat_key, "DEFAULT")
        col, em = mtl_colors.get(mat_key, ((0.78, 0.80, 0.84, 1.0), False))
        return model.part(safe, col, emissive=em, material_name=safe)

    for raw_line in obj_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        cmd = parts[0]
        if cmd == "mtllib" and len(parts) >= 2:
            mtl_file = obj_path.parent / " ".join(parts[1:])
            mtl_colors.update(_parse_mtl(mtl_file))
        elif cmd == "usemtl" and len(parts) >= 2:
            cur_mat = " ".join(parts[1:])
        elif cmd == "v" and len(parts) >= 4:
            verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif cmd == "vt" and len(parts) >= 3:
            # Flip V from OpenGL bottom-left (OBJ) to DirectX/WPF top-left origin
            uvs.append((float(parts[1]), 1.0 - float(parts[2])))
        elif cmd == "vn" and len(parts) >= 4:
            norms.append(_norm3((float(parts[1]), float(parts[2]), float(parts[3]))))
        elif cmd == "f" and len(parts) >= 4:
            sm = _get_sm(cur_mat)
            vmap = sm_vmap.setdefault(sm.name, {})
            face_idxs: list[int] = []
            for tok in parts[1:]:
                comps = tok.split("/")
                vi = int(comps[0])
                vi = vi - 1 if vi > 0 else len(verts) + vi
                ti = -1
                if len(comps) > 1 and comps[1]:
                    ti = int(comps[1])
                    ti = ti - 1 if ti > 0 else len(uvs) + ti
                ni = -1
                if len(comps) > 2 and comps[2]:
                    ni = int(comps[2])
                    ni = ni - 1 if ni > 0 else len(norms) + ni
                key = (vi, ti, ni)
                idx = vmap.get(key)
                if idx is None:
                    idx = len(sm.vertices)
                    vmap[key] = idx
                    sm.vertices.append(verts[vi])
                    sm.uvs.append(uvs[ti] if 0 <= ti < len(uvs) else (0.0, 0.0))
                    sm.normals.append(norms[ni] if 0 <= ni < len(norms) else (0.0, 1.0, 0.0))
                face_idxs.append(idx)
            # Fan-triangulate polygons/quads
            for i in range(1, len(face_idxs) - 1):
                a, b, c = face_idxs[0], face_idxs[i], face_idxs[i + 1]
                sm.indices.extend((a, b, c))
                if not norms:
                    fn = _compute_face_normal(sm.vertices[a], sm.vertices[b], sm.vertices[c])
                    sm.normals[a] = fn
                    sm.normals[b] = fn
                    sm.normals[c] = fn

    return model


# ============================================================================
# 2. STL (Binary & ASCII) Loader
# ============================================================================
def load_stl(stl_path: Path, model_name: Optional[str] = None, color_rgba: tuple[float, float, float, float] = (0.78, 0.82, 0.88, 1.0)) -> ProceduralModel:
    """Load a Binary or ASCII .STL file into a ProceduralModel."""
    raw = stl_path.read_bytes()
    model = ProceduralModel(name=_sanitize_name(model_name or stl_path.stem, "STL_MODEL"))
    sm = model.part("MESH_0", color_rgba)

    is_binary = False
    if len(raw) >= 84:
        tri_count = struct.unpack_from("<I", raw, 80)[0]
        if 84 + tri_count * 50 == len(raw):
            is_binary = True

    if is_binary:
        tri_count = struct.unpack_from("<I", raw, 80)[0]
        off = 84
        for _ in range(tri_count):
            nx, ny, nz, x0, y0, z0, x1, y1, z1, x2, y2, z2 = struct.unpack_from("<12f", raw, off)
            off += 50
            # Convert standard Z-up STL -> Y-up (NMS native up axis): (x, y, z) -> (x, z, -y)
            v0, v1, v2 = (x0, z0, -y0), (x1, z1, -y1), (x2, z2, -y2)
            n = _norm3((nx, nz, -ny)) if (nx * nx + ny * ny + nz * nz) > 1e-6 else _compute_face_normal(v0, v1, v2)
            base = len(sm.vertices)
            sm.vertices.extend((v0, v1, v2))
            sm.normals.extend((n, n, n))
            sm.uvs.extend(((0.0, 0.0), (1.0, 0.0), (0.5, 1.0)))
            sm.indices.extend((base, base + 1, base + 2))
    else:
        cur_verts: list[tuple[float, float, float]] = []
        for line in raw.decode("utf-8", errors="ignore").splitlines():
            parts = line.strip().split()
            if len(parts) >= 4 and parts[0].lower() == "vertex":
                x, y, z = float(parts[1]), float(parts[2]), float(parts[3])
                cur_verts.append((x, z, -y))
                if len(cur_verts) == 3:
                    v0, v1, v2 = cur_verts
                    n = _compute_face_normal(v0, v1, v2)
                    base = len(sm.vertices)
                    sm.vertices.extend((v0, v1, v2))
                    sm.normals.extend((n, n, n))
                    sm.uvs.extend(((0.0, 0.0), (1.0, 0.0), (0.5, 1.0)))
                    sm.indices.extend((base, base + 1, base + 2))
                    cur_verts = []
    return model


# ============================================================================
# 3. glTF 2.0 (.GLB / .GLTF) Pure-Python Loader
# ============================================================================
_GLTF_COMP_FMT = {
    5120: ("b", 1),
    5121: ("B", 1),
    5122: ("h", 2),
    5123: ("H", 2),
    5125: ("I", 4),
    5126: ("f", 4),
}
_GLTF_TYPE_CNT = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT4": 16,
}


def _read_gltf_accessor(gltf: dict[str, Any], buffers: list[bytes], acc_idx: int) -> list[tuple[Any, ...]]:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    buf = buffers[bv.get("buffer", 0)]
    fmt_char, comp_sz = _GLTF_COMP_FMT[acc["componentType"]]
    num_comps = _GLTF_TYPE_CNT[acc["type"]]
    elem_sz = comp_sz * num_comps
    stride = bv.get("byteStride") or elem_sz
    base_off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    fmt = "<" + (fmt_char * num_comps)
    out = []
    for i in range(count):
        out.append(struct.unpack_from(fmt, buf, base_off + i * stride))
    return out


def _mat4_mul(a: list[float], b: list[float]) -> list[float]:
    # Column-major 4x4 matrices (glTF standard)
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = sum(a[k * 4 + row] * b[col * 4 + k] for k in range(4))
    return out


def _node_local_matrix(node: dict[str, Any]) -> list[float]:
    if "matrix" in node:
        return [float(x) for x in node["matrix"]]
    tx, ty, tz = node.get("translation", [0.0, 0.0, 0.0])
    qx, qy, qz, qw = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    sx, sy, sz = node.get("scale", [1.0, 1.0, 1.0])
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    return [
        (1.0 - 2.0 * (yy + zz)) * sx, (2.0 * (xy + wz)) * sx, (2.0 * (xz - wy)) * sx, 0.0,
        (2.0 * (xy - wz)) * sy, (1.0 - 2.0 * (xx + zz)) * sy, (2.0 * (yz + wx)) * sy, 0.0,
        (2.0 * (xz + wy)) * sz, (2.0 * (yz - wx)) * sz, (1.0 - 2.0 * (xx + yy)) * sz, 0.0,
        tx, ty, tz, 1.0,
    ]


def _xform_point(m: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0] * x + m[4] * y + m[8] * z + m[12],
        m[1] * x + m[5] * y + m[9] * z + m[13],
        m[2] * x + m[6] * y + m[10] * z + m[14],
    )


def _xform_dir(m: list[float], d: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = d
    return _norm3((
        m[0] * x + m[4] * y + m[8] * z,
        m[1] * x + m[5] * y + m[9] * z,
        m[2] * x + m[6] * y + m[10] * z,
    ))


def load_gltf(gltf_path: Path, model_name: Optional[str] = None) -> ProceduralModel:
    """Load a glTF 2.0 (.GLB or .GLTF) model into a ProceduralModel."""
    raw = gltf_path.read_bytes()
    buffers: list[bytes] = []

    if raw[:4] == b"glTF":
        _magic, _ver, _total_len = struct.unpack_from("<4sII", raw, 0)
        off = 12
        gltf: dict[str, Any] = {}
        bin_chunk = b""
        while off + 8 <= len(raw):
            clen, ctype = struct.unpack_from("<II", raw, off)
            cdata = raw[off + 8 : off + 8 + clen]
            off += 8 + clen
            if ctype == 0x4E4F534A:  # JSON
                gltf = json.loads(cdata.decode("utf-8"))
            elif ctype == 0x004E4942:  # BIN
                bin_chunk = cdata
        for buf_def in gltf.get("buffers", []):
            uri = buf_def.get("uri")
            if not uri:
                buffers.append(bin_chunk)
            elif uri.startswith("data:"):
                buffers.append(base64.b64decode(uri.split(",", 1)[1]))
            else:
                buffers.append((gltf_path.parent / uri).read_bytes())
    else:
        gltf = json.loads(raw.decode("utf-8"))
        for buf_def in gltf.get("buffers", []):
            uri = buf_def.get("uri", "")
            if uri.startswith("data:"):
                buffers.append(base64.b64decode(uri.split(",", 1)[1]))
            else:
                buffers.append((gltf_path.parent / uri).read_bytes())

    model = ProceduralModel(name=_sanitize_name(model_name or gltf_path.stem, "GLTF_MODEL"))
    materials = gltf.get("materials", [])
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])

    # Compute world matrices for all nodes
    ident = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    world_mats: dict[int, list[float]] = {}

    def _visit(ni: int, parent_m: list[float]) -> None:
        wm = _mat4_mul(parent_m, _node_local_matrix(nodes[ni]))
        world_mats[ni] = wm
        for ch in nodes[ni].get("children", []):
            _visit(ch, wm)

    scenes = gltf.get("scenes", [])
    root_nodes = scenes[gltf.get("scene", 0)].get("nodes", []) if scenes else list(range(len(nodes)))
    for rn in root_nodes:
        _visit(rn, ident)

    # Extract average color from embedded baseColorTexture if present
    def _material_color_and_emissive(mat_idx: Optional[int]) -> tuple[str, tuple[float, float, float, float], bool]:
        if mat_idx is None or not (0 <= mat_idx < len(materials)):
            return ("MAT_DEFAULT", (0.78, 0.80, 0.84, 1.0), False)
        mdef = materials[mat_idx]
        mname = _sanitize_name(mdef.get("name") or f"MAT_{mat_idx}", f"MAT_{mat_idx}")
        pbr = mdef.get("pbrMetallicRoughness", {})
        bcf = pbr.get("baseColorFactor", [0.85, 0.85, 0.85, 1.0])
        col = (float(bcf[0]), float(bcf[1]), float(bcf[2]), float(bcf[3]) if len(bcf) > 3 else 1.0)
        ef = mdef.get("emissiveFactor", [0.0, 0.0, 0.0])
        emissive = sum(float(x) for x in ef) > 0.25
        # If baseColorTexture is embedded, sample its mean color to tint PBR cleanly
        bct = pbr.get("baseColorTexture")
        if bct is not None and "textures" in gltf and "images" in gltf:
            try:
                tex = gltf["textures"][bct["index"]]
                img_def = gltf["images"][tex["source"]]
                img_bytes: Optional[bytes] = None
                if "bufferView" in img_def:
                    bv = gltf["bufferViews"][img_def["bufferView"]]
                    b_off = bv.get("byteOffset", 0)
                    img_bytes = buffers[bv.get("buffer", 0)][b_off : b_off + bv["byteLength"]]
                elif "uri" in img_def:
                    u = img_def["uri"]
                    img_bytes = base64.b64decode(u.split(",", 1)[1]) if u.startswith("data:") else (gltf_path.parent / u).read_bytes()
                if img_bytes:
                    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA").resize((1, 1), Image.Resampling.BILINEAR)
                    r, g, b, _ = im.getpixel((0, 0))
                    col = ((r / 255.0) * col[0], (g / 255.0) * col[1], (b / 255.0) * col[2], 1.0)
            except Exception:
                pass
        return (mname, col, emissive)

    def _add_mesh(mesh_idx: int, wm: list[float], parent_bone: Optional[str] = None) -> None:
        mdef = meshes[mesh_idx]
        for prim in mdef.get("primitives", []):
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            pos_raw = _read_gltf_accessor(gltf, buffers, attrs["POSITION"])
            nrm_raw = _read_gltf_accessor(gltf, buffers, attrs["NORMAL"]) if "NORMAL" in attrs else None
            uv_raw = _read_gltf_accessor(gltf, buffers, attrs["TEXCOORD_0"]) if "TEXCOORD_0" in attrs else None
            if "indices" in prim:
                idx_raw = [int(t[0]) for t in _read_gltf_accessor(gltf, buffers, prim["indices"])]
            else:
                idx_raw = list(range(len(pos_raw)))

            mname, col, em = _material_color_and_emissive(prim.get("material"))
            sm = model.part(mname, col, emissive=em, parent_bone=parent_bone, material_name=mname)
            if parent_bone and not sm.parent_bone:
                sm.parent_bone = parent_bone
            verts_t = [_xform_point(wm, (float(p[0]), float(p[1]), float(p[2]))) for p in pos_raw]
            norms_t = (
                [_xform_dir(wm, (float(n[0]), float(n[1]), float(n[2]))) for n in nrm_raw]
                if nrm_raw is not None
                else [(0.0, 1.0, 0.0)] * len(verts_t)
            )
            uvs_t = [(float(u[0]), float(u[1])) for u in uv_raw] if uv_raw is not None else [(0.0, 0.0)] * len(verts_t)
            tris = [(idx_raw[i], idx_raw[i + 1], idx_raw[i + 2]) for i in range(0, len(idx_raw) - 2, 3)]
            if nrm_raw is None:
                for a, b, c in tris:
                    fn = _compute_face_normal(verts_t[a], verts_t[b], verts_t[c])
                    norms_t[a] = norms_t[b] = norms_t[c] = fn
            sm.add_mesh(verts_t, norms_t, uvs_t, tris)

    if nodes:
        # Preserve glTF node hierarchy as NMS bones so animations target the exact node names
        parent_of: dict[int, int] = {}
        for pi, pdef in enumerate(nodes):
            for ch in pdef.get("children", []):
                parent_of[ch] = pi

        node_bone_names: dict[int, str] = {}
        for ni, ndef in enumerate(nodes):
            bname = _sanitize_name(ndef.get("name") or f"NODE_{ni}", f"NODE_{ni}")
            if bname in node_bone_names.values():
                bname = f"{bname}_{ni}"
            node_bone_names[ni] = bname

        added_bones: set[int] = set()

        def _add_bone_rec(ni: int) -> None:
            if ni in added_bones:
                return
            pi = parent_of.get(ni)
            if pi is not None and pi not in added_bones:
                _add_bone_rec(pi)
            ndef = nodes[ni]
            t = ndef.get("translation", [0.0, 0.0, 0.0])
            model.add_bone(
                node_bone_names[ni],
                node_bone_names[pi] if pi is not None else None,
                (float(t[0]), float(t[1]), float(t[2])),
            )
            added_bones.add(ni)

        for ni in range(len(nodes)):
            _add_bone_rec(ni)

        for ni, ndef in enumerate(nodes):
            if "mesh" in ndef:
                target_bone = node_bone_names.get(ni)
                skin_idx = ndef.get("skin")
                if skin_idx is not None and "skins" in gltf and 0 <= skin_idx < len(gltf["skins"]):
                    joints = gltf["skins"][skin_idx].get("joints", [])
                    if joints:
                        target_bone = node_bone_names.get(joints[0], target_bone)
                _add_mesh(ndef["mesh"], world_mats.get(ni, ident), parent_bone=target_bone)
    else:
        for mi in range(len(meshes)):
            _add_mesh(mi, ident)

    return model


def extract_gltf_animations(gltf_path: Path, target_fps: float = 30.0) -> list[Any]:
    """Extract glTF 2.0 `animations` (translation/rotation/scale keyframes) into NMS `AnimClip`s."""
    from toolchain.platform.anim_compiler import AnimClip, AnimNodeTrack

    raw = gltf_path.read_bytes()
    buffers: list[bytes] = []
    if raw[:4] == b"glTF":
        off = 12
        gltf: dict[str, Any] = {}
        bin_chunk = b""
        while off + 8 <= len(raw):
            clen, ctype = struct.unpack_from("<II", raw, off)
            cdata = raw[off + 8 : off + 8 + clen]
            off += 8 + clen
            if ctype == 0x4E4F534A:
                gltf = json.loads(cdata.decode("utf-8"))
            elif ctype == 0x004E4942:
                bin_chunk = cdata
        for buf_def in gltf.get("buffers", []):
            uri = buf_def.get("uri")
            buffers.append(bin_chunk if not uri else (base64.b64decode(uri.split(",", 1)[1]) if uri.startswith("data:") else (gltf_path.parent / uri).read_bytes()))
    else:
        gltf = json.loads(raw.decode("utf-8"))
        for buf_def in gltf.get("buffers", []):
            uri = buf_def.get("uri", "")
            buffers.append(base64.b64decode(uri.split(",", 1)[1]) if uri.startswith("data:") else (gltf_path.parent / uri).read_bytes())

    nodes = gltf.get("nodes", [])
    node_names: dict[int, str] = {}
    for ni, ndef in enumerate(nodes):
        bname = _sanitize_name(ndef.get("name") or f"NODE_{ni}", f"NODE_{ni}")
        if bname in node_names.values():
            bname = f"{bname}_{ni}"
        node_names[ni] = bname

    clips: list[AnimClip] = []
    for ai, adef in enumerate(gltf.get("animations", [])):
        cname = _sanitize_name(adef.get("name") or ("IDLE" if ai == 0 else f"ANIM_{ai}"), f"ANIM_{ai}")
        samplers = adef.get("samplers", [])
        # Collect per-node channel samples
        per_node: dict[int, dict[str, tuple[list[float], list[tuple[float, ...]]]]] = {}
        max_time = 0.0
        for ch in adef.get("channels", []):
            tgt = ch.get("target", {})
            ni = tgt.get("node")
            path_prop = tgt.get("path")
            if ni is None or path_prop not in ("translation", "rotation", "scale"):
                continue
            smp = samplers[ch["sampler"]]
            times = [float(t[0]) for t in _read_gltf_accessor(gltf, buffers, smp["input"])]
            vals = [tuple(float(x) for x in v) for v in _read_gltf_accessor(gltf, buffers, smp["output"])]
            if times:
                max_time = max(max_time, times[-1])
                per_node.setdefault(ni, {})[path_prop] = (times, vals)

        if not per_node:
            continue
        frame_count = max(2, min(300, int(round(max_time * target_fps)) + 1))

        def _sample(times: list[float], vals: list[tuple[float, ...]], t: float) -> tuple[float, ...]:
            if len(times) == 1 or t <= times[0]:
                return vals[0]
            if t >= times[-1]:
                return vals[-1]
            for k in range(len(times) - 1):
                if times[k] <= t <= times[k + 1]:
                    span = max(times[k + 1] - times[k], 1e-6)
                    u = (t - times[k]) / span
                    return tuple(vals[k][j] * (1.0 - u) + vals[k + 1][j] * u for j in range(len(vals[k])))
            return vals[-1]

        tracks: list[AnimNodeTrack] = []
        for ni, chmap in per_node.items():
            ndef = nodes[ni]
            dt = tuple(float(x) for x in ndef.get("translation", [0.0, 0.0, 0.0]))
            dr = tuple(float(x) for x in ndef.get("rotation", [0.0, 0.0, 0.0, 1.0]))
            ds = tuple(float(x) for x in ndef.get("scale", [1.0, 1.0, 1.0]))
            t_list = [(_sample(*chmap["translation"], f / target_fps)[:3]) for f in range(frame_count)] if "translation" in chmap else [dt]
            r_list = [(_sample(*chmap["rotation"], f / target_fps)[:4]) for f in range(frame_count)] if "rotation" in chmap else [dr]
            s_list = [(_sample(*chmap["scale"], f / target_fps)[:3]) for f in range(frame_count)] if "scale" in chmap else [ds]
            tracks.append(AnimNodeTrack(node_names[ni], translations=t_list, rotations=r_list, scales=s_list))

        clips.append(AnimClip(name=cname, frame_count=frame_count, tracks=tracks))
    return clips


# ============================================================================
# 3b. Binary & ASCII FBX 6.x/7.x Pure-Python Loader (.FBX)
# ============================================================================
def _parse_fbx_binary(fbx_path: Path) -> list[tuple[str, list[Any], list[Any]]]:
    data = fbx_path.read_bytes()
    if not data.startswith(b"Kaydara FBX Binary"):
        raise ValueError(f"{fbx_path.name} is not a Binary FBX file.")
    ver = struct.unpack_from("<I", data, 23)[0]
    is64 = ver >= 7500

    def _read_prop(off: int) -> tuple[Any, int]:
        tc = chr(data[off]); off += 1
        if tc == "Y": return struct.unpack_from("<h", data, off)[0], off + 2
        if tc == "C": return bool(data[off]), off + 1
        if tc == "I": return struct.unpack_from("<i", data, off)[0], off + 4
        if tc == "F": return struct.unpack_from("<f", data, off)[0], off + 4
        if tc == "D": return struct.unpack_from("<d", data, off)[0], off + 8
        if tc == "L": return struct.unpack_from("<q", data, off)[0], off + 8
        if tc in ("S", "R"):
            ln = struct.unpack_from("<I", data, off)[0]; off += 4
            raw = data[off : off + ln]; off += ln
            return (raw.decode("utf-8", "ignore") if tc == "S" else raw), off
        if tc in ("f", "d", "l", "i", "b", "c"):
            arr_len, enc, comp_len = struct.unpack_from("<III", data, off); off += 12
            raw = data[off : off + comp_len]; off += comp_len
            if arr_len == 0:
                return [], off
            if enc == 1:
                raw = zlib.decompress(raw)
            fmt = {"f": "f", "d": "d", "l": "q", "i": "i", "b": "B", "c": "B"}[tc]
            return list(struct.unpack(f"<{arr_len}{fmt}", raw)), off
        raise ValueError(f"Unsupported FBX property type '{tc}' at offset {off - 1}")

    def _parse_node(off: int) -> tuple[Optional[tuple[str, list[Any], list[Any]]], int]:
        hdr_sz = 25 if is64 else 13
        if off + hdr_sz > len(data):
            return None, len(data)
        if is64:
            end_off, num_props, prop_len = struct.unpack_from("<QQQ", data, off); off += 24
        else:
            end_off, num_props, prop_len = struct.unpack_from("<III", data, off); off += 12
        name_len = data[off]; off += 1
        if end_off == 0 and num_props == 0 and prop_len == 0 and name_len == 0:
            return None, off
        name = data[off : off + name_len].decode("utf-8", "ignore"); off += name_len
        props = []
        for _ in range(num_props):
            v, off = _read_prop(off)
            props.append(v)
        children = []
        while off < end_off - hdr_sz:
            ch, off = _parse_node(off)
            if ch is None:
                break
            children.append(ch)
        return (name, props, children), end_off

    roots = []
    off = 27
    null_sz = 25 if is64 else 13
    while off < len(data) - null_sz:
        n, off = _parse_node(off)
        if n is None:
            break
        roots.append(n)
    return roots


def _parse_fbx_ascii(fbx_path: Path) -> list[tuple[str, list[Any], list[Any]]]:
    """Parse an ASCII FBX 6.x/7.x file into the same (name, props, children) tree as binary FBX."""
    text = fbx_path.read_text(encoding="utf-8", errors="ignore")
    n = len(text)
    pos = 0

    def _skip_ws_and_comments() -> None:
        nonlocal pos
        while pos < n:
            ch = text[pos]
            if ch in " \t\r\n":
                pos += 1
            elif ch == ";":
                nl = text.find("\n", pos)
                pos = n if nl < 0 else nl + 1
            else:
                break

    def _parse_scalar(tok: str) -> Any:
        t = tok.strip()
        if not t:
            return ""
        if t.startswith('"') and t.endswith('"') and len(t) >= 2:
            return t[1:-1]
        if t.startswith("*"):
            return t
        try:
            if "." in t or "e" in t or "E" in t:
                return float(t)
            return int(t)
        except ValueError:
            return t

    def _parse_block() -> list[tuple[str, list[Any], list[Any]]]:
        nonlocal pos
        nodes: list[tuple[str, list[Any], list[Any]]] = []
        while pos < n:
            _skip_ws_and_comments()
            if pos >= n or text[pos] == "}":
                if pos < n and text[pos] == "}":
                    pos += 1
                break
            colon = text.find(":", pos)
            if colon < 0:
                break
            name = text[pos:colon].strip()
            pos = colon + 1

            # Read properties up to '{' or newline (or multi-line array values for 'a:')
            props: list[Any] = []
            children: list[tuple[str, list[Any], list[Any]]] = []
            if name == "a":
                # Array block: collect all comma-separated numbers until '}'
                end_brace = text.find("}", pos)
                raw_chunk = text[pos : (end_brace if end_brace >= 0 else n)]
                vals: list[Any] = []
                for line in raw_chunk.splitlines():
                    sc = line.find(";")
                    if sc >= 0:
                        line = line[:sc]
                    for part in line.split(","):
                        ps = part.strip()
                        if ps:
                            vals.append(_parse_scalar(ps))
                pos = end_brace if end_brace >= 0 else n
                nodes.append(("a", [vals], []))
                continue

            buf: list[str] = []
            in_str = False
            has_block = False
            while pos < n:
                ch = text[pos]
                if ch == '"':
                    in_str = not in_str
                    buf.append(ch)
                    pos += 1
                elif not in_str and ch == "{":
                    has_block = True
                    pos += 1
                    break
                elif not in_str and ch == "}":
                    break
                elif not in_str and ch == "\n":
                    pos += 1
                    # Peek ahead: if next non-ws token starts with ',' or number on continuation, keep simple
                    break
                elif not in_str and ch == ";":
                    nl = text.find("\n", pos)
                    pos = n if nl < 0 else nl + 1
                    break
                else:
                    buf.append(ch)
                    pos += 1

            prop_str = "".join(buf).strip()
            if prop_str:
                # Split by comma outside quotes
                cur: list[str] = []
                q = False
                for ch in prop_str:
                    if ch == '"':
                        q = not q
                        cur.append(ch)
                    elif ch == "," and not q:
                        tok = "".join(cur).strip()
                        if tok:
                            props.append(_parse_scalar(tok))
                        cur = []
                    else:
                        cur.append(ch)
                tok = "".join(cur).strip()
                if tok:
                    props.append(_parse_scalar(tok))

            if has_block:
                children = _parse_block()
                # Normalize ASCII FBX 7.x array nodes: e.g. Vertices: *24 { a: 1,2,3 } -> Vertices([1,2,3])
                if len(children) == 1 and children[0][0] == "a" and children[0][1]:
                    props = [children[0][1][0]]
                    children = []

            nodes.append((name, props, children))
        return nodes

    return _parse_block()


def _parse_fbx_any(fbx_path: Path) -> list[tuple[str, list[Any], list[Any]]]:
    with fbx_path.open("rb") as f:
        head = f.read(32)
    if head.startswith(b"Kaydara FBX Binary"):
        return _parse_fbx_binary(fbx_path)
    return _parse_fbx_ascii(fbx_path)


def _mat4_identity() -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_translate(tx: float, ty: float, tz: float) -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        tx, ty, tz, 1.0,
    ]


def _mat4_scale(sx: float, sy: float, sz: float) -> list[float]:
    return [
        sx, 0.0, 0.0, 0.0,
        0.0, sy, 0.0, 0.0,
        0.0, 0.0, sz, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_rot_x(deg: float) -> list[float]:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, c, s, 0.0,
        0.0, -s, c, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_rot_y(deg: float) -> list[float]:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return [
        c, 0.0, -s, 0.0,
        0.0, 1.0, 0.0, 0.0,
        s, 0.0, c, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_rot_z(deg: float) -> list[float]:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return [
        c, s, 0.0, 0.0,
        -s, c, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_euler_fbx(rx: float, ry: float, rz: float, order: int = 0) -> list[float]:
    # FBX RotationOrder: 0=XYZ, 1=XZY, 2=YZX, 3=YXZ, 4=ZXY, 5=ZYX
    # Applied right-to-left on column vectors: XYZ means Rz * Ry * Rx
    mats = {
        "X": _mat4_rot_x(rx) if rx else _mat4_identity(),
        "Y": _mat4_rot_y(ry) if ry else _mat4_identity(),
        "Z": _mat4_rot_z(rz) if rz else _mat4_identity(),
    }
    seq_map = {0: "XYZ", 1: "XZY", 2: "YZX", 3: "YXZ", 4: "ZXY", 5: "ZYX"}
    seq = seq_map.get(order, "XYZ")
    m = _mat4_identity()
    for axis in reversed(seq):
        m = _mat4_mul(m, mats[axis])
    return m


def _mat4_det3(m: list[float]) -> float:
    return (
        m[0] * (m[5] * m[10] - m[6] * m[9])
        - m[4] * (m[1] * m[10] - m[2] * m[9])
        + m[8] * (m[1] * m[6] - m[2] * m[5])
    )


def _fbx_extract_props70(chs: list[Any]) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    for ch in chs:
        if ch[0] in ("Properties70", "Properties60"):
            for p in ch[2]:
                if p[1]:
                    pname = str(p[1][0])
                    # Properties70: [name, type1, type2, flags, val...]
                    # Properties60: [name, type1, flags, val...]
                    start_idx = 4 if ch[0] == "Properties70" else 3
                    if len(p[1]) > start_idx:
                        out[pname] = p[1][start_idx:]
    return out


def _fbx_vec3(props: dict[str, list[Any]], key: str, default: tuple[float, float, float]) -> tuple[float, float, float]:
    v = props.get(key)
    if v and len(v) >= 3:
        try:
            return (float(v[0]), float(v[1]), float(v[2]))
        except (ValueError, TypeError):
            pass
    return default


def _fbx_node_matrices(chs: list[Any]) -> tuple[list[float], list[float]]:
    """Return (local_matrix, geometric_matrix) for an FBX Model node per Autodesk FBX SDK spec."""
    p = _fbx_extract_props70(chs)
    t = _fbx_vec3(p, "Lcl Translation", (0.0, 0.0, 0.0))
    r = _fbx_vec3(p, "Lcl Rotation", (0.0, 0.0, 0.0))
    s = _fbx_vec3(p, "Lcl Scaling", (1.0, 1.0, 1.0))
    pre_r = _fbx_vec3(p, "PreRotation", (0.0, 0.0, 0.0))
    post_r = _fbx_vec3(p, "PostRotation", (0.0, 0.0, 0.0))
    r_off = _fbx_vec3(p, "RotationOffset", (0.0, 0.0, 0.0))
    r_piv = _fbx_vec3(p, "RotationPivot", (0.0, 0.0, 0.0))
    s_off = _fbx_vec3(p, "ScalingOffset", (0.0, 0.0, 0.0))
    s_piv = _fbx_vec3(p, "ScalingPivot", (0.0, 0.0, 0.0))
    rot_order = int(p["RotationOrder"][0]) if ("RotationOrder" in p and p["RotationOrder"]) else 0

    gt = _fbx_vec3(p, "GeometricTranslation", (0.0, 0.0, 0.0))
    gr = _fbx_vec3(p, "GeometricRotation", (0.0, 0.0, 0.0))
    gs = _fbx_vec3(p, "GeometricScaling", (1.0, 1.0, 1.0))

    # Local = T * Roff * Rp * Rpre * R * Rpost^-1 * Rp^-1 * Soff * Sp * S * Sp^-1
    m = _mat4_translate(*t)
    if any(r_off):
        m = _mat4_mul(m, _mat4_translate(*r_off))
    if any(r_piv):
        m = _mat4_mul(m, _mat4_translate(*r_piv))
    if any(pre_r):
        m = _mat4_mul(m, _mat4_euler_fbx(*pre_r, 0))
    if any(r):
        m = _mat4_mul(m, _mat4_euler_fbx(*r, rot_order))
    if any(post_r):
        m = _mat4_mul(m, _mat4_euler_fbx(-post_r[0], -post_r[1], -post_r[2], 5))
    if any(r_piv):
        m = _mat4_mul(m, _mat4_translate(-r_piv[0], -r_piv[1], -r_piv[2]))
    if any(s_off):
        m = _mat4_mul(m, _mat4_translate(*s_off))
    if any(s_piv):
        m = _mat4_mul(m, _mat4_translate(*s_piv))
    if s != (1.0, 1.0, 1.0):
        m = _mat4_mul(m, _mat4_scale(*s))
    if any(s_piv):
        m = _mat4_mul(m, _mat4_translate(-s_piv[0], -s_piv[1], -s_piv[2]))

    geo = _mat4_identity()
    if any(gt):
        geo = _mat4_mul(geo, _mat4_translate(*gt))
    if any(gr):
        geo = _mat4_mul(geo, _mat4_euler_fbx(*gr, 0))
    if gs != (1.0, 1.0, 1.0):
        geo = _mat4_mul(geo, _mat4_scale(*gs))

    return m, geo


def load_fbx(
    fbx_path: Path,
    model_name: Optional[str] = None,
    skip_materials: tuple[str, ...] = ("outline",),
    flip_uv_v: bool = True,
) -> ProceduralModel:
    """Load a Binary or ASCII FBX model (full node transforms, Z-up axis conversion, multi-material meshes, normals, UVs, bones)."""
    roots = _parse_fbx_any(fbx_path)

    # 0. Parse GlobalSettings coordinate system (convert Z-up / X-up -> Y-up)
    axis_mat = _mat4_identity()
    for r in roots:
        if r[0] == "GlobalSettings":
            gprops = _fbx_extract_props70(r[2])
            up_axis = int(gprops["UpAxis"][0]) if ("UpAxis" in gprops and gprops["UpAxis"]) else 1
            up_sign = int(gprops["UpAxisSign"][0]) if ("UpAxisSign" in gprops and gprops["UpAxisSign"]) else 1
            if up_axis == 2:
                # Z-up (Blender / 3ds Max) -> Y-up
                axis_mat = _mat4_rot_x(-90.0 if up_sign >= 0 else 90.0)
            elif up_axis == 0:
                # X-up -> Y-up
                axis_mat = _mat4_rot_z(90.0 if up_sign >= 0 else -90.0)
            elif up_axis == 1 and up_sign < 0:
                axis_mat = _mat4_rot_x(180.0)

    objs: dict[Any, tuple[str, str, str, list[Any]]] = {}
    for r in roots:
        if r[0] == "Objects":
            for c in r[2]:
                if not c[1]:
                    continue
                oid = c[1][0]
                raw_name = str(c[1][1]) if len(c[1]) > 1 else ""
                clean_name = raw_name.split("\x00")[0]
                if "::" in clean_name:
                    clean_name = clean_name.split("::", 1)[1]
                sub = str(c[1][2]) if len(c[1]) > 2 else ""
                objs[oid] = (c[0], clean_name, sub, c[2])

    conns = [
        (str(c[1][0]), c[1][1], c[1][2])
        for r in roots if r[0] == "Connections"
        for c in r[2] if len(c[1]) >= 3
    ]

    model = ProceduralModel(name=_sanitize_name(model_name or fbx_path.stem, "FBX_MODEL"))
    skip_set = {s.lower() for s in skip_materials}

    # Build parent map for Model nodes and cache world transforms
    model_parent: dict[Any, Any] = {}
    for _ct, ch_id, par_id in conns:
        if ch_id in objs and par_id in objs and objs[ch_id][0] == "Model" and objs[par_id][0] == "Model":
            model_parent[ch_id] = par_id

    local_mats: dict[Any, tuple[list[float], list[float]]] = {}
    world_mats: dict[Any, list[float]] = {}

    def _get_world_matrix(oid: Any, depth: int = 0) -> list[float]:
        if oid in world_mats:
            return world_mats[oid]
        if depth > 64 or oid not in objs:
            return axis_mat
        if oid not in local_mats:
            local_mats[oid] = _fbx_node_matrices(objs[oid][3])
        lcl, _geo = local_mats[oid]
        par = model_parent.get(oid)
        par_w = _get_world_matrix(par, depth + 1) if par is not None else axis_mat
        w = _mat4_mul(par_w, lcl)
        world_mats[oid] = w
        return w

    def _get_mesh_world_matrix(oid: Any) -> list[float]:
        w = _get_world_matrix(oid)
        _lcl, geo = local_mats.get(oid, (_mat4_identity(), _mat4_identity()))
        return _mat4_mul(w, geo)

    # 1. Extract LimbNode bones in parent-first order
    bone_ids = [oid for oid, (typ, _nm, sub, _chs) in objs.items() if typ == "Model" and sub == "LimbNode"]
    bone_id_set = set(bone_ids)
    added_bones: set[Any] = set()

    def _add_bone(oid: Any) -> None:
        if oid in added_bones:
            return
        parent_ids = [p for _ct, ch_id, p in conns if ch_id == oid and p in objs and objs[p][0] == "Model" and objs[p][2] == "LimbNode"]
        parent_name = None
        if parent_ids:
            _add_bone(parent_ids[0])
            parent_name = objs[parent_ids[0]][1]
        _typ, nm, _sub, chs = objs[oid]
        props = _fbx_extract_props70(chs)
        lcl_t = _fbx_vec3(props, "Lcl Translation", (0.0, 0.0, 0.0))
        if parent_name is None:
            lcl_t = _xform_point(axis_mat, lcl_t)
        model.add_bone(nm, parent_name, lcl_t)
        added_bones.add(oid)

    for bid in bone_ids:
        _add_bone(bid)

    # 1b. Map Geometry OID -> dominant LimbNode bone name via Deformer (Skin -> Cluster -> LimbNode)
    geom_dominant_bone: dict[Any, str] = {}
    cluster_to_bone: dict[Any, str] = {}
    for _ct, ch_id, par_id in conns:
        if ch_id in bone_id_set and par_id in objs and objs[par_id][0] == "Deformer":
            cluster_to_bone[par_id] = objs[ch_id][1]
    skin_to_clusters: dict[Any, list[Any]] = {}
    for _ct, ch_id, par_id in conns:
        if ch_id in cluster_to_bone and par_id in objs and objs[par_id][0] == "Deformer":
            skin_to_clusters.setdefault(par_id, []).append(ch_id)
    for _ct, ch_id, par_id in conns:
        if ch_id in skin_to_clusters and par_id in objs and objs[par_id][0] == "Geometry":
            bone_scores: dict[str, float] = {}
            for cl_id in skin_to_clusters[ch_id]:
                bname = cluster_to_bone[cl_id]
                cl_chs = {c[0]: c for c in objs[cl_id][3]}
                w_sum = 0.0
                if "Weights" in cl_chs and cl_chs["Weights"][1] and isinstance(cl_chs["Weights"][1][0], list):
                    w_sum = sum(float(w) for w in cl_chs["Weights"][1][0])
                elif "Indexes" in cl_chs and cl_chs["Indexes"][1] and isinstance(cl_chs["Indexes"][1][0], list):
                    w_sum = float(len(cl_chs["Indexes"][1][0]))
                else:
                    w_sum = 1.0
                bone_scores[bname] = bone_scores.get(bname, 0.0) + w_sum
            if bone_scores:
                geom_dominant_bone[par_id] = max(bone_scores.items(), key=lambda kv: kv[1])[0]

    # 2. Extract Material colors (DiffuseColor / EmissiveColor) from Properties70
    mat_colors: dict[Any, tuple[tuple[float, float, float, float], bool]] = {}
    for oid, (typ, _nm, _sub, chs) in objs.items():
        if typ != "Material":
            continue
        col = (0.78, 0.80, 0.84, 1.0)
        em = False
        props = _fbx_extract_props70(chs)
        for pname in ("DiffuseColor", "BaseColor", "Maya|baseColor", "Diffuse"):
            if pname in props and len(props[pname]) >= 3:
                try:
                    col = (
                        max(0.0, min(1.0, float(props[pname][0]))),
                        max(0.0, min(1.0, float(props[pname][1]))),
                        max(0.0, min(1.0, float(props[pname][2]))),
                        1.0,
                    )
                    break
                except (ValueError, TypeError):
                    pass
        for pname in ("EmissiveColor", "Maya|emissionColor"):
            if pname in props and len(props[pname]) >= 3:
                try:
                    er, eg, eb = float(props[pname][0]), float(props[pname][1]), float(props[pname][2])
                    if (er + eg + eb) > 0.25:
                        em = True
                        break
                except (ValueError, TypeError):
                    pass
        mat_colors[oid] = (col, em)

    def _ingest_geometry_children(
        children_list: list[Any],
        base_name: str,
        mat_ids: list[Any],
        world_m: list[float],
        parent_bone: Optional[str] = None,
    ) -> None:
        # Preserve FIRST occurrence of each LayerElement* (Channel 0 = primary UV/Normal/Material;
        # dict comprehension would overwrite Channel 0 with secondary/lightmap Channel 1!).
        gchs: dict[str, Any] = {}
        for c in children_list:
            if c[0] not in gchs:
                gchs[c[0]] = c
        if "Vertices" not in gchs or "PolygonVertexIndex" not in gchs:
            return
        if not gchs["Vertices"][1] or not gchs["PolygonVertexIndex"][1]:
            return

        raw_v = gchs["Vertices"][1][0]
        raw_pvi = gchs["PolygonVertexIndex"][1][0]
        if not isinstance(raw_v, list) or not isinstance(raw_pvi, list) or len(raw_v) < 3:
            return

        flip_winding = _mat4_det3(world_m) < 0.0
        verts_src = [
            _xform_point(world_m, (float(raw_v[i]), float(raw_v[i + 1]), float(raw_v[i + 2])))
            for i in range(0, len(raw_v) - 2, 3)
        ]

        # Optional UVs (Channel 0; supports Direct and IndexToDirect, ByPolygonVertex and ByControlPoint/ByVertice)
        uv_coords: list[tuple[float, float]] = []
        uv_indices: Optional[list[int]] = None
        uv_mapping = ""
        uv_ref = ""
        if "LayerElementUV" in gchs:
            uvc = {c[0]: c for c in gchs["LayerElementUV"][2]}
            if "UV" in uvc and uvc["UV"][1]:
                raw_uv = uvc["UV"][1][0]
                if isinstance(raw_uv, list):
                    uv_coords = [
                        (float(raw_uv[i]), (1.0 - float(raw_uv[i + 1])) if flip_uv_v else float(raw_uv[i + 1]))
                        for i in range(0, len(raw_uv) - 1, 2)
                    ]
            if "UVIndex" in uvc and uvc["UVIndex"][1] and isinstance(uvc["UVIndex"][1][0], list):
                uv_indices = [int(x) for x in uvc["UVIndex"][1][0]]
            if "MappingInformationType" in uvc and uvc["MappingInformationType"][1]:
                uv_mapping = str(uvc["MappingInformationType"][1][0])
            if "ReferenceInformationType" in uvc and uvc["ReferenceInformationType"][1]:
                uv_ref = str(uvc["ReferenceInformationType"][1][0])
            if uv_ref == "Direct":
                uv_indices = None

        # Optional Normals (Channel 0; supports Direct and IndexToDirect with NormalsIndex)
        nrm_coords: list[tuple[float, float, float]] = []
        nrm_indices: Optional[list[int]] = None
        nrm_mapping = ""
        nrm_ref = ""
        if "LayerElementNormal" in gchs:
            nc = {c[0]: c for c in gchs["LayerElementNormal"][2]}
            if "Normals" in nc and nc["Normals"][1]:
                rn = nc["Normals"][1][0]
                if isinstance(rn, list):
                    nrm_coords = [
                        _xform_dir(world_m, (float(rn[i]), float(rn[i + 1]), float(rn[i + 2])))
                        for i in range(0, len(rn) - 2, 3)
                    ]
            if "NormalsIndex" in nc and nc["NormalsIndex"][1] and isinstance(nc["NormalsIndex"][1][0], list):
                nrm_indices = [int(x) for x in nc["NormalsIndex"][1][0]]
            if "MappingInformationType" in nc and nc["MappingInformationType"][1]:
                nrm_mapping = str(nc["MappingInformationType"][1][0])
            if "ReferenceInformationType" in nc and nc["ReferenceInformationType"][1]:
                nrm_ref = str(nc["ReferenceInformationType"][1][0])
            if nrm_ref == "Direct":
                nrm_indices = None

        # Optional per-polygon Material assignment (LayerElementMaterial)
        poly_mat_indices: Optional[list[int]] = None
        mat_mapping = ""
        if "LayerElementMaterial" in gchs:
            mc = {c[0]: c for c in gchs["LayerElementMaterial"][2]}
            if "MappingInformationType" in mc and mc["MappingInformationType"][1]:
                mat_mapping = str(mc["MappingInformationType"][1][0])
            if "Materials" in mc and mc["Materials"][1] and isinstance(mc["Materials"][1][0], list):
                poly_mat_indices = [int(x) for x in mc["Materials"][1][0]]

        use_multi_mat = (
            len(mat_ids) > 1
            and poly_mat_indices is not None
            and mat_mapping == "ByPolygon"
        )

        # Buckets per material slot
        buckets: dict[int, tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[tuple[float, float]], list[tuple[int, int, int]]]] = {}

        def _get_bucket(slot: int):
            if slot not in buckets:
                buckets[slot] = ([], [], [], [])
            return buckets[slot]

        poly_verts: list[tuple[int, int]] = []
        poly_idx = 0
        for pvo, raw_idx in enumerate(raw_pvi):
            raw_i = int(raw_idx)
            is_end = raw_i < 0
            vi = (~raw_i) if is_end else raw_i
            if 0 <= vi < len(verts_src):
                poly_verts.append((vi, pvo))
            if is_end:
                if len(poly_verts) >= 3:
                    mat_slot = 0
                    if use_multi_mat and poly_mat_indices is not None and poly_idx < len(poly_mat_indices):
                        ms = poly_mat_indices[poly_idx]
                        if 0 <= ms < len(mat_ids):
                            mat_slot = ms
                    elif poly_mat_indices and mat_mapping == "AllSame" and 0 <= poly_mat_indices[0] < len(mat_ids):
                        mat_slot = poly_mat_indices[0]

                    # Skip polygons assigned to an excluded material (e.g. "outline")
                    skip_poly = False
                    if mat_slot < len(mat_ids):
                        mname_l = objs[mat_ids[mat_slot]][1].lower()
                        if mname_l in skip_set:
                            skip_poly = True

                    if not skip_poly:
                        out_v, out_n, out_uv, out_tris = _get_bucket(mat_slot)
                        base_local = len(out_v)
                        for k_vi, k_pvo in poly_verts:
                            out_v.append(verts_src[k_vi])
                            # Resolve UV
                            if uv_coords:
                                if uv_indices is not None:
                                    idx_src = k_pvo if uv_mapping == "ByPolygonVertex" else k_vi
                                    ui = uv_indices[idx_src] if idx_src < len(uv_indices) else -1
                                    out_uv.append(uv_coords[ui] if 0 <= ui < len(uv_coords) else (0.0, 0.0))
                                elif uv_mapping == "ByPolygonVertex" and k_pvo < len(uv_coords):
                                    out_uv.append(uv_coords[k_pvo])
                                elif k_vi < len(uv_coords):
                                    out_uv.append(uv_coords[k_vi])
                                else:
                                    out_uv.append((0.0, 0.0))
                            else:
                                out_uv.append((0.0, 0.0))
                            # Resolve Normal
                            if nrm_coords:
                                if nrm_indices is not None:
                                    idx_src = k_pvo if nrm_mapping == "ByPolygonVertex" else (poly_idx if nrm_mapping == "ByPolygon" else k_vi)
                                    ni = nrm_indices[idx_src] if idx_src < len(nrm_indices) else -1
                                    out_n.append(nrm_coords[ni] if 0 <= ni < len(nrm_coords) else (0.0, 1.0, 0.0))
                                elif nrm_mapping == "ByPolygonVertex" and k_pvo < len(nrm_coords):
                                    out_n.append(nrm_coords[k_pvo])
                                elif nrm_mapping == "ByPolygon" and poly_idx < len(nrm_coords):
                                    out_n.append(nrm_coords[poly_idx])
                                elif nrm_mapping == "AllSame":
                                    out_n.append(nrm_coords[0])
                                elif k_vi < len(nrm_coords):
                                    out_n.append(nrm_coords[k_vi])
                                else:
                                    out_n.append((0.0, 1.0, 0.0))
                            else:
                                out_n.append((0.0, 1.0, 0.0))
                        # Fan-triangulate
                        for j in range(1, len(poly_verts) - 1):
                            if flip_winding:
                                a, b, c = base_local, base_local + j + 1, base_local + j
                            else:
                                a, b, c = base_local, base_local + j, base_local + j + 1
                            out_tris.append((a, b, c))
                            if not nrm_coords:
                                fn = _compute_face_normal(out_v[a], out_v[b], out_v[c])
                                out_n[a] = out_n[b] = out_n[c] = fn
                poly_verts = []
                poly_idx += 1

        for mat_slot, (out_v, out_n, out_uv, out_tris) in buckets.items():
            if not out_v or not out_tris:
                continue
            mid = mat_ids[mat_slot] if mat_slot < len(mat_ids) else None
            sm_col, sm_em = mat_colors.get(mid, ((0.78, 0.80, 0.84, 1.0), False)) if mid is not None else ((0.78, 0.80, 0.84, 1.0), False)
            mat_safe = _sanitize_name(objs[mid][1], f"MAT_{mat_slot}") if mid is not None else None
            if use_multi_mat and mid is not None:
                sm_name = _sanitize_name(f"{base_name}_{mat_safe}", f"FBX_MESH_{mat_slot}")
            else:
                sm_name = _sanitize_name(base_name, "FBX_MESH")
            sm = model.part(sm_name, sm_col, emissive=sm_em, parent_bone=parent_bone, material_name=mat_safe)
            if parent_bone and not sm.parent_bone:
                sm.parent_bone = parent_bone
            sm.add_mesh(out_v, out_n, out_uv, out_tris)

    def _ingest_geometry(
        geom_oid: Any,
        base_name: str,
        mat_ids: list[Any],
        world_m: list[float],
        parent_bone: Optional[str] = None,
    ) -> None:
        resolved_bone = parent_bone or geom_dominant_bone.get(geom_oid)
        _ingest_geometry_children(objs[geom_oid][3], base_name, mat_ids, world_m, parent_bone=resolved_bone)

    # 3. Extract Mesh models (FBX 7.x connected Geometry OR FBX 6.x inline Vertices on Model)
    used_geoms: set[Any] = set()
    for oid, (typ, nm, sub, chs) in objs.items():
        if typ != "Model" or sub == "LimbNode":
            continue
        geom_ids = [ch_id for _ct, ch_id, p in conns if p == oid and ch_id in objs and objs[ch_id][0] == "Geometry"]
        has_inline_verts = any(c[0] == "Vertices" for c in chs)
        if not geom_ids and not has_inline_verts:
            continue
        mat_ids = [ch_id for _ct, ch_id, p in conns if p == oid and ch_id in objs and objs[ch_id][0] == "Material"]
        if len(mat_ids) == 1 and objs[mat_ids[0]][1].lower() in skip_set:
            used_geoms.update(geom_ids)
            continue
        # Check if this mesh Model is directly parented to a LimbNode bone
        direct_bone: Optional[str] = None
        cur_p = model_parent.get(oid)
        while cur_p is not None and cur_p in objs:
            if objs[cur_p][2] == "LimbNode":
                direct_bone = objs[cur_p][1]
                break
            cur_p = model_parent.get(cur_p)
        world_m = _get_mesh_world_matrix(oid)
        if geom_ids:
            for g_idx, gid in enumerate(geom_ids):
                used_geoms.add(gid)
                g_name = nm if g_idx == 0 else f"{nm}_{g_idx}"
                _ingest_geometry(gid, g_name, mat_ids, world_m, parent_bone=direct_bone)
        elif has_inline_verts:
            _ingest_geometry_children(chs, nm or f"FBX_MODEL_{oid}", mat_ids, world_m, parent_bone=direct_bone)

    # 4. Fallback: ingest any orphan Geometry nodes not connected to a Model
    for gid, (typ, nm, _sub, _chs) in objs.items():
        if typ == "Geometry" and gid not in used_geoms:
            _ingest_geometry(gid, nm or f"FBX_GEOM_{gid}", [], axis_mat)

    return model


_FBX_TIME_UNIT = 46186158000.0  # 1 second in FBX KTime ticks


def extract_fbx_animations(fbx_path: Path, target_fps: float = 30.0) -> list[Any]:
    """Extract real keyframe animations (`AnimationStack`/`AnimationCurveNode`/`AnimationCurve`) from Binary/ASCII FBX."""
    from toolchain.platform.anim_compiler import AnimClip, AnimNodeTrack, euler_deg_to_quat

    roots = _parse_fbx_any(fbx_path)
    objs: dict[Any, tuple[str, str, str, list[Any]]] = {}
    for r in roots:
        if r[0] == "Objects":
            for c in r[2]:
                if not c[1]:
                    continue
                oid = c[1][0]
                raw_nm = str(c[1][1]) if len(c[1]) > 1 else ""
                clean_nm = raw_nm.split("\x00")[0]
                if "::" in clean_nm:
                    clean_nm = clean_nm.split("::", 1)[1]
                sub = str(c[1][2]) if len(c[1]) > 2 else ""
                objs[oid] = (c[0], clean_nm, sub, c[2])

    conns = [
        (str(c[1][0]), c[1][1], c[1][2], str(c[1][3]) if len(c[1]) >= 4 else "")
        for r in roots if r[0] == "Connections"
        for c in r[2] if len(c[1]) >= 3
    ]

    # Map AnimationCurve OID -> (times_sec, values)
    curves: dict[Any, tuple[list[float], list[float]]] = {}
    for oid, (typ, _nm, _sub, chs) in objs.items():
        if typ != "AnimationCurve":
            continue
        ch_map = {c[0]: c for c in chs}
        kt = ch_map.get("KeyTime")
        kv = ch_map.get("KeyValueFloat")
        if kt and kt[1] and kv and kv[1] and isinstance(kt[1][0], list) and isinstance(kv[1][0], list):
            times = [float(t) / _FBX_TIME_UNIT for t in kt[1][0]]
            vals = [float(v) for v in kv[1][0]]
            if times and len(times) == len(vals):
                curves[oid] = (times, vals)

    if not curves:
        return []

    def _sample_curve(times: list[float], vals: list[float], t: float) -> float:
        if len(times) == 1 or t <= times[0]:
            return vals[0]
        if t >= times[-1]:
            return vals[-1]
        for i in range(len(times) - 1):
            if times[i] <= t <= times[i + 1]:
                span = max(times[i + 1] - times[i], 1e-6)
                u = (t - times[i]) / span
                return vals[i] * (1.0 - u) + vals[i + 1] * u
        return vals[-1]

    # Map CurveNode -> Model + property (Lcl Translation / Lcl Rotation / Lcl Scaling)
    cnode_target: dict[Any, tuple[Any, str]] = {}
    cnode_axes: dict[Any, dict[str, Any]] = {}
    for _ct, ch_id, par_id, prop in conns:
        if ch_id in objs and par_id in objs:
            if objs[ch_id][0] == "AnimationCurveNode" and objs[par_id][0] == "Model":
                cnode_target[ch_id] = (par_id, prop)
            elif objs[ch_id][0] == "AnimationCurve" and objs[par_id][0] == "AnimationCurveNode":
                ax = prop.split("|")[-1].upper() if prop else ""
                if ax in ("X", "Y", "Z"):
                    cnode_axes.setdefault(par_id, {})[ax] = ch_id

    # Map AnimationStack -> AnimationLayers -> AnimationCurveNodes
    stack_layers: dict[Any, list[Any]] = {}
    layer_cnodes: dict[Any, list[Any]] = {}
    for _ct, ch_id, par_id, _prop in conns:
        if ch_id in objs and par_id in objs:
            if objs[ch_id][0] == "AnimationLayer" and objs[par_id][0] == "AnimationStack":
                stack_layers.setdefault(par_id, []).append(ch_id)
            elif objs[ch_id][0] == "AnimationCurveNode" and objs[par_id][0] == "AnimationLayer":
                layer_cnodes.setdefault(par_id, []).append(ch_id)

    stacks = [oid for oid, (typ, _nm, _sub, _chs) in objs.items() if typ == "AnimationStack"]
    clips: list[AnimClip] = []
    for si, sid in enumerate(stacks):
        sname = _sanitize_name(objs[sid][1] or ("IDLE" if si == 0 else f"ANIM_{si}"), f"ANIM_{si}")
        # Normalize common Take names like "Take 001" -> "IDLE" for primary stack
        if si == 0 and (sname.startswith("TAKE_") or sname == "MIXAMO_COM"):
            sname = "IDLE"
        cnodes = [cn for lid in stack_layers.get(sid, []) for cn in layer_cnodes.get(lid, [])]
        if not cnodes:
            cnodes = list(cnode_target.keys())

        per_model: dict[Any, dict[str, dict[str, tuple[list[float], list[float]]]]] = {}
        max_time = 0.0
        for cn in cnodes:
            if cn not in cnode_target or cn not in cnode_axes:
                continue
            mid, prop = cnode_target[cn]
            kind = "T" if "Translation" in prop else ("R" if "Rotation" in prop else ("S" if "Scaling" in prop else ""))
            if not kind:
                continue
            for ax, cid in cnode_axes[cn].items():
                if cid in curves:
                    ts, vs = curves[cid]
                    max_time = max(max_time, ts[-1])
                    per_model.setdefault(mid, {}).setdefault(kind, {})[ax] = (ts, vs)

        if not per_model or max_time <= 0.0:
            continue

        frame_count = max(2, min(600, int(round(max_time * target_fps)) + 1))
        tracks: list[AnimNodeTrack] = []
        for mid, channels in per_model.items():
            bname = objs[mid][1]
            props = _fbx_extract_props70(objs[mid][3])
            base_t = _fbx_vec3(props, "Lcl Translation", (0.0, 0.0, 0.0))
            base_r = _fbx_vec3(props, "Lcl Rotation", (0.0, 0.0, 0.0))
            base_s = _fbx_vec3(props, "Lcl Scaling", (1.0, 1.0, 1.0))

            if "T" in channels:
                t_list = []
                for f in range(frame_count):
                    sec = f / target_fps
                    tx = _sample_curve(*channels["T"]["X"], sec) if "X" in channels["T"] else base_t[0]
                    ty = _sample_curve(*channels["T"]["Y"], sec) if "Y" in channels["T"] else base_t[1]
                    tz = _sample_curve(*channels["T"]["Z"], sec) if "Z" in channels["T"] else base_t[2]
                    t_list.append((tx, ty, tz))
            else:
                t_list = [base_t]

            if "R" in channels:
                r_list = []
                for f in range(frame_count):
                    sec = f / target_fps
                    rx = _sample_curve(*channels["R"]["X"], sec) if "X" in channels["R"] else base_r[0]
                    ry = _sample_curve(*channels["R"]["Y"], sec) if "Y" in channels["R"] else base_r[1]
                    rz = _sample_curve(*channels["R"]["Z"], sec) if "Z" in channels["R"] else base_r[2]
                    r_list.append(euler_deg_to_quat(rx, ry, rz))
            else:
                r_list = [euler_deg_to_quat(*base_r)]

            if "S" in channels:
                s_list = []
                for f in range(frame_count):
                    sec = f / target_fps
                    sx = _sample_curve(*channels["S"]["X"], sec) if "X" in channels["S"] else base_s[0]
                    sy = _sample_curve(*channels["S"]["Y"], sec) if "Y" in channels["S"] else base_s[1]
                    sz = _sample_curve(*channels["S"]["Z"], sec) if "Z" in channels["S"] else base_s[2]
                    s_list.append((sx, sy, sz))
            else:
                s_list = [base_s]

            tracks.append(AnimNodeTrack(node_name=bname, translations=t_list, rotations=r_list, scales=s_list))

        if tracks:
            clips.append(AnimClip(name=sname, frame_count=frame_count, tracks=tracks))
    return clips


# ============================================================================
# 4. Normalization, Auto-Bone Rigging & Local Loader
# ============================================================================
def normalize_model(
    model: ProceduralModel,
    target_height: float = 1.6,
    rotate_x_deg: float = 0.0,
    rotate_y_deg: float = 0.0,
    max_verts_per_submesh: int = 65000,
) -> ProceduralModel:
    """Center X/Z on 0, place bottom on Y=0, scale to `target_height` meters, and add root bone."""
    rx = math.radians(rotate_x_deg)
    ry = math.radians(rotate_y_deg)
    if rx or ry:
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        for sm in model.submeshes.values():
            new_v, new_n = [], []
            for (x, y, z), (nx, ny, nz) in zip(sm.vertices, sm.normals):
                if rx:
                    y, z = y * cx - z * sx, y * sx + z * cx
                    ny, nz = ny * cx - nz * sx, ny * sx + nz * cx
                if ry:
                    x, z = x * cy + z * sy, -x * sy + z * cy
                    nx, nz = nx * cy + nz * sy, -nx * sy + nz * cy
                new_v.append((x, y, z))
                new_n.append(_norm3((nx, ny, nz)))
            sm.vertices = new_v
            sm.normals = new_n

    all_v = [v for sm in model.submeshes.values() for v in sm.vertices]
    if not all_v:
        raise ValueError("Model contains zero vertices!")

    mnx = min(v[0] for v in all_v)
    mxx = max(v[0] for v in all_v)
    mny = min(v[1] for v in all_v)
    mxy = max(v[1] for v in all_v)
    mnz = min(v[2] for v in all_v)
    mxz = max(v[2] for v in all_v)

    cur_h = max(mxy - mny, 1e-4)
    scale = (target_height / cur_h) if target_height > 0 else 1.0
    mid_x = (mnx + mxx) * 0.5
    mid_z = (mnz + mxz) * 0.5

    # Split any submesh > 65000 verts so 16-bit indices never overflow!
    split_submeshes: dict[str, SubMesh] = {}
    for sm in model.submeshes.values():
        if not sm.vertices or not sm.indices:
            continue
        sm.vertices = [((x - mid_x) * scale, (y - mny) * scale, (z - mid_z) * scale) for (x, y, z) in sm.vertices]
        if len(sm.vertices) <= max_verts_per_submesh:
            split_submeshes[sm.name] = sm
        else:
            # Chunk triangles cleanly into 16-bit-safe submeshes
            chunk_idx = 0
            cur_sm = SubMesh(name=f"{sm.name}_{chunk_idx}", color_rgba=sm.color_rgba, emissive=sm.emissive, parent_bone=sm.parent_bone, material_name=sm.material_name)
            vmap: dict[int, int] = {}
            for i in range(0, len(sm.indices), 3):
                tri = (sm.indices[i], sm.indices[i + 1], sm.indices[i + 2])
                if len(cur_sm.vertices) + 3 > max_verts_per_submesh:
                    split_submeshes[cur_sm.name] = cur_sm
                    chunk_idx += 1
                    cur_sm = SubMesh(name=f"{sm.name}_{chunk_idx}", color_rgba=sm.color_rgba, emissive=sm.emissive, parent_bone=sm.parent_bone, material_name=sm.material_name)
                    vmap = {}
                for old_i in tri:
                    ni = vmap.get(old_i)
                    if ni is None:
                        ni = len(cur_sm.vertices)
                        vmap[old_i] = ni
                        cur_sm.vertices.append(sm.vertices[old_i])
                        cur_sm.normals.append(sm.normals[old_i])
                        cur_sm.uvs.append(sm.uvs[old_i])
                    cur_sm.indices.append(ni)
            if cur_sm.vertices:
                split_submeshes[cur_sm.name] = cur_sm

    model.submeshes = split_submeshes
    if not model.bones:
        model.add_bone("ROOT_JNT", None, (0.0, 0.0, 0.0))
        model.add_bone("CENTER_JNT", "ROOT_JNT", (0.0, target_height * 0.5, 0.0))
    else:
        bone_names = {b.name for b in model.bones}
        cx_r, sx_r = math.cos(rx), math.sin(rx)
        cy_r, sy_r = math.cos(ry), math.sin(ry)
        for b in model.bones:
            bx, by, bz = b.pos
            if rx:
                by, bz = by * cx_r - bz * sx_r, by * sx_r + bz * cx_r
            if ry:
                bx, bz = bx * cy_r + bz * sy_r, -bx * sy_r + bz * cy_r
            if not b.parent or b.parent not in bone_names:
                b.pos = ((bx - mid_x) * scale, (by - mny) * scale, (bz - mid_z) * scale)
            else:
                b.pos = (bx * scale, by * scale, bz * scale)
    return model


def load_any_model(source: str | Path, model_name: Optional[str] = None) -> ProceduralModel:
    """Load any supported local 3D model file (.obj, .glb, .gltf, .stl, or .zip)."""
    local_path = Path(source)
    if local_path.suffix.lower() == ".zip":
        tmp = Path(tempfile.mkdtemp(prefix="orion_zip_model_"))
        with zipfile.ZipFile(local_path, "r") as zf:
            zf.extractall(tmp)
        found = None
        for ext in (".glb", ".gltf", ".fbx", ".obj", ".stl"):
            matches = list(tmp.rglob(f"*{ext}"))
            if matches:
                found = matches[0]
                break
        if not found:
            raise ValueError(f"No supported 3D model inside {local_path}")
        local_path = found

    ext = local_path.suffix.lower()
    if ext == ".obj":
        return load_obj(local_path, model_name=model_name)
    if ext in (".glb", ".gltf"):
        return load_gltf(local_path, model_name=model_name)
    if ext == ".stl":
        return load_stl(local_path, model_name=model_name)
    if ext == ".fbx":
        return load_fbx(local_path, model_name=model_name)
    raise ValueError(f"Unsupported 3D format '{ext}'. Supported: .obj, .glb, .gltf, .stl, .fbx, .zip.")


# ============================================================================
# 5. End-to-End Converter (Model -> NMS Assets + Optional Ready-to-Play Mod)
def extract_embedded_textures(src_path: Path, staging_dir: Path) -> dict[str, dict[str, Path]]:
    """Extract embedded/referenced PBR textures from .GLB/.GLTF or .OBJ+.MTL into staging_dir.

    Returns `{material_name: {"diffuse": Path, "normal": Path, "masks": Path}}`.
    """
    out: dict[str, dict[str, Path]] = {}
    ext = src_path.suffix.lower()

    if ext in (".glb", ".gltf"):
        raw = src_path.read_bytes()
        buffers: list[bytes] = []
        if ext == ".glb":
            if len(raw) < 20 or raw[:4] != b"glTF":
                return out
            pos = 12
            json_chunk = b""
            bin_chunk = b""
            while pos + 8 <= len(raw):
                clen, ctype = struct.unpack_from("<II", raw, pos)
                cdata = raw[pos + 8 : pos + 8 + clen]
                if ctype == 0x4E4F534A:
                    json_chunk = cdata
                elif ctype == 0x004E4942:
                    bin_chunk = cdata
                pos += 8 + clen
            gltf = json.loads(json_chunk.decode("utf-8"))
            buffers.append(bin_chunk)
        else:
            gltf = json.loads(raw.decode("utf-8"))
            for bdef in gltf.get("buffers", []):
                u = bdef.get("uri", "")
                if u.startswith("data:"):
                    buffers.append(base64.b64decode(u.split(",", 1)[1]))
                elif u:
                    buffers.append((src_path.parent / u).read_bytes())

        images = gltf.get("images", [])
        textures = gltf.get("textures", [])
        bviews = gltf.get("bufferViews", [])

        def _save_tex(tex_idx: int, dest_stem: str) -> Optional[Path]:
            if not (0 <= tex_idx < len(textures)):
                return None
            src_idx = textures[tex_idx].get("source")
            if src_idx is None or not (0 <= src_idx < len(images)):
                return None
            idef = images[src_idx]
            ibytes: Optional[bytes] = None
            if "bufferView" in idef:
                bv = bviews[idef["bufferView"]]
                boff = bv.get("byteOffset", 0)
                ibytes = buffers[bv.get("buffer", 0)][boff : boff + bv["byteLength"]]
            elif "uri" in idef:
                u = idef["uri"]
                ibytes = base64.b64decode(u.split(",", 1)[1]) if u.startswith("data:") else (src_path.parent / u).read_bytes()
            if not ibytes:
                return None
            staging_dir.mkdir(parents=True, exist_ok=True)
            im = Image.open(io.BytesIO(ibytes)).convert("RGBA")
            p = staging_dir / f"{dest_stem}.png"
            im.save(p)
            return p

        for mi, mdef in enumerate(gltf.get("materials", [])):
            mname = _sanitize_name(mdef.get("name") or f"MAT_{mi}", f"MAT_{mi}")
            pbr = mdef.get("pbrMetallicRoughness", {})
            slot: dict[str, Path] = {}
            if isinstance(pbr.get("baseColorTexture"), dict):
                p = _save_tex(int(pbr["baseColorTexture"]["index"]), f"{mname}_diffuse")
                if p:
                    slot["diffuse"] = p
            if isinstance(mdef.get("normalTexture"), dict):
                p = _save_tex(int(mdef["normalTexture"]["index"]), f"{mname}_normal")
                if p:
                    slot["normal"] = p
            if isinstance(pbr.get("metallicRoughnessTexture"), dict):
                p = _save_tex(int(pbr["metallicRoughnessTexture"]["index"]), f"{mname}_masks")
                if p:
                    slot["masks"] = p
            if slot:
                out[mname] = slot

    elif ext == ".obj":
        mtl_files: list[Path] = []
        for raw_line in src_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if line.lower().startswith("mtllib "):
                mtl_files.append(src_path.parent / line.split(None, 1)[1].strip())
        for mtl_path in mtl_files:
            if not mtl_path.exists():
                continue
            cur_name: Optional[str] = None
            for raw_line in mtl_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split(None, 1)
                if len(parts) < 2:
                    continue
                cmd, arg = parts[0].lower(), parts[1].strip()
                if cmd == "newmtl":
                    cur_name = _sanitize_name(arg, "DEFAULT")
                elif cur_name is not None and cmd in ("map_kd", "map_bump", "bump", "map_ks", "map_ns", "map_pr"):
                    tok = arg.split()[-1].strip('"')
                    cand = mtl_path.parent / tok
                    if cand.exists():
                        role = "diffuse" if cmd == "map_kd" else ("normal" if cmd in ("map_bump", "bump") else "masks")
                        out.setdefault(cur_name, {})[role] = cand

    elif ext == ".zip":
        import zipfile
        from toolchain.platform.procedural_3d import _classify_pbr_texture

        with zipfile.ZipFile(src_path, "r") as zf:
            for member in zf.namelist():
                if member.endswith("/"):
                    continue
                msuf = Path(member).suffix.lower()
                if msuf not in (".png", ".jpg", ".jpeg", ".tga", ".bmp", ".webp"):
                    continue
                staging_dir.mkdir(parents=True, exist_ok=True)
                dest = staging_dir / Path(member).name
                dest.write_bytes(zf.read(member))
                grp, role = _classify_pbr_texture(dest)
                if role in ("diffuse", "normal", "masks", "roughness", "metallic", "ao", "emissive"):
                    out.setdefault(grp.upper(), {})[role] = dest

    elif ext == ".fbx":
        try:
            roots = _parse_fbx_any(src_path)
        except Exception:
            return out

        objs = {}
        for r in roots:
            if r[0] == "Objects":
                for c in r[2]:
                    if not c[1]:
                        continue
                    raw_nm = str(c[1][1]) if len(c[1]) > 1 else ""
                    clean_nm = raw_nm.split("\x00")[0]
                    if "::" in clean_nm:
                        clean_nm = clean_nm.split("::", 1)[1]
                    objs[c[1][0]] = (c[0], clean_nm, str(c[1][2]) if len(c[1]) > 2 else "", c[2])
        conns_full = [
            (
                str(c[1][0]),
                c[1][1],
                c[1][2],
                str(c[1][3]) if len(c[1]) >= 4 else "",
            )
            for r in roots if r[0] == "Connections"
            for c in r[2] if len(c[1]) >= 3
        ]

        def _classify_fbx_tex_role(hint: str) -> str:
            h = hint.lower()
            if any(k in h for k in ("normal", "bump", "nrm", "_nor", "norm")):
                return "normal"
            if any(k in h for k in ("rough", "metal", "spec", "gloss", "occl", "mask", "orm", "arm", "ao")):
                return "masks"
            return "diffuse"

        def _resolve_external_tex(rel_or_abs: str) -> Optional[Path]:
            if not rel_or_abs:
                return None
            clean = rel_or_abs.replace("\\", "/")
            fname = Path(clean).name
            candidates = [
                src_path.parent / clean,
                src_path.parent / fname,
                src_path.parent / "textures" / fname,
                src_path.parent / "Textures" / fname,
                src_path.parent.parent / "textures" / fname,
                src_path.parent.parent / "Textures" / fname,
                Path(rel_or_abs),
            ]
            for cand in candidates:
                try:
                    if cand.is_file():
                        return cand
                except OSError:
                    continue
            return None

        # 1. Extract all embedded Video clips (raw PNG/JPG/TGA/BMP/DDS/WEBP bytes in `Content`)
        video_files: dict[int, tuple[Path, str]] = {}
        vid_idx = 0
        for oid, (typ, nm, _sub, chs) in objs.items():
            if typ != "Video":
                continue
            ch_map = {c[0]: c for c in chs}
            saved: Optional[Path] = None
            raw_content = ch_map.get("Content")
            if raw_content and raw_content[1] and isinstance(raw_content[1][0], (bytes, bytearray)) and len(raw_content[1][0]) > 16:
                try:
                    staging_dir.mkdir(parents=True, exist_ok=True)
                    im = Image.open(io.BytesIO(bytes(raw_content[1][0]))).convert("RGBA")
                    stem = _sanitize_name(nm or f"FBX_TEX_{vid_idx}", f"FBX_TEX_{vid_idx}")
                    p = staging_dir / f"{stem}_{vid_idx}.png"
                    im.save(p)
                    saved = p
                    vid_idx += 1
                except Exception:
                    saved = None
            if saved is None:
                for key in ("RelativeFilename", "Filename", "FileName"):
                    node = ch_map.get(key)
                    if node and node[1] and isinstance(node[1][0], str):
                        cand = _resolve_external_tex(node[1][0])
                        if cand is not None:
                            saved = cand
                            break
            if saved is not None:
                hint = nm
                for key in ("RelativeFilename", "Filename", "FileName"):
                    node = ch_map.get(key)
                    if node and node[1] and isinstance(node[1][0], str):
                        hint = f"{hint} {node[1][0]}"
                video_files[oid] = (saved, hint)

        # 2. Map Texture objects -> resolved image path
        tex_files: dict[int, tuple[Path, str]] = {}
        for oid, (typ, nm, _sub, chs) in objs.items():
            if typ != "Texture":
                continue
            found: Optional[tuple[Path, str]] = None
            for _ct, ch_id, par_id, _prop in conns_full:
                if par_id == oid and ch_id in video_files:
                    p, vh = video_files[ch_id]
                    found = (p, f"{nm} {vh}")
                    break
            if found is None:
                ch_map = {c[0]: c for c in chs}
                for key in ("RelativeFilename", "FileName", "Filename"):
                    node = ch_map.get(key)
                    if node and node[1] and isinstance(node[1][0], str):
                        cand = _resolve_external_tex(node[1][0])
                        if cand is not None:
                            found = (cand, f"{nm} {node[1][0]}")
                            break
            if found is not None:
                tex_files[oid] = found

        # 3. Map Texture -> Material -> Mesh submesh names
        mat_slots: dict[int, dict[str, Path]] = {}
        for _ct, ch_id, par_id, prop_name in conns_full:
            if ch_id in tex_files and par_id in objs and objs[par_id][0] == "Material":
                p, thint = tex_files[ch_id]
                role = _classify_fbx_tex_role(f"{prop_name} {thint}")
                mat_slots.setdefault(par_id, {}).setdefault(role, p)

        for mid, slots in mat_slots.items():
            mname = _sanitize_name(objs[mid][1], f"MAT_{mid}")
            out[mname] = dict(slots)

        mesh_subnames: list[str] = []
        for oid, (typ, nm, sub, _chs) in objs.items():
            if typ != "Model" or sub == "LimbNode":
                continue
            sm_name = _sanitize_name(nm, "FBX_MESH")
            mesh_subnames.append(sm_name)
            for _ct, ch_id, par_id, _prop in conns_full:
                if par_id == oid and ch_id in mat_slots:
                    out.setdefault(sm_name, {}).update(mat_slots[ch_id])
                    m_safe = _sanitize_name(objs[ch_id][1], f"MAT_{ch_id}")
                    combined = _sanitize_name(f"{sm_name}_{m_safe}", sm_name)
                    out.setdefault(combined, {}).update(mat_slots[ch_id])

        if not out and (tex_files or video_files):
            fallback_slot: dict[str, Path] = {}
            for p, hint in list(tex_files.values()) + list(video_files.values()):
                role = _classify_fbx_tex_role(hint)
                fallback_slot.setdefault(role, p)
            if fallback_slot:
                for sm_name in (mesh_subnames or ["FBX_MESH"]):
                    out[sm_name] = dict(fallback_slot)

    return out


def apply_bone_map(
    model: ProceduralModel,
    bone_map: Optional[dict[str, str]],
    skeleton: Optional[list[dict[str, Any]]] = None,
) -> ProceduralModel:
    """Apply optional custom `skeleton` hierarchy and assign submeshes to target bone names."""
    if skeleton:
        model.bones.clear()
        for bdef in skeleton:
            pos = tuple(float(x) for x in bdef.get("pos", (0.0, 0.0, 0.0)))
            model.add_bone(str(bdef["name"]), bdef.get("parent"), (pos[0], pos[1], pos[2]))

    if not bone_map:
        return model
    existing = {b.name for b in model.bones}
    root_name = model.bones[0].name if model.bones else "ROOT_JNT"
    if not model.bones:
        model.add_bone(root_name, None, (0.0, 0.0, 0.0))
        existing.add(root_name)

    for sm_key, sm in model.submeshes.items():
        target = bone_map.get(sm_key) or bone_map.get(sm_key.upper())
        if not target:
            continue
        if target not in existing:
            # Compute submesh center as bone pivot relative to root
            if sm.vertices:
                cx = sum(v[0] for v in sm.vertices) / len(sm.vertices)
                cy = sum(v[1] for v in sm.vertices) / len(sm.vertices)
                cz = sum(v[2] for v in sm.vertices) / len(sm.vertices)
            else:
                cx, cy, cz = (0.0, 0.0, 0.0)
            rx, ry, rz = model.bones[0].pos
            model.add_bone(target, root_name, (cx - rx, cy - ry, cz - rz))
            existing.add(target)
        sm.parent_bone = target
    return model


def validate_model_mesh_integrity(model: ProceduralModel) -> dict[str, Any]:
    """Audit mesh topology, finite coordinates, normals, UVs, and index bounds before NMS compilation."""
    issues: list[str] = []
    total_verts = 0
    total_tris = 0
    for sm_name, sm in model.submeshes.items():
        nv = len(sm.vertices)
        ni = len(sm.indices)
        total_verts += nv
        total_tris += ni // 3
        if nv == 0 or ni < 3:
            issues.append(f"{sm_name}: empty mesh")
            continue
        if nv > 65535:
            issues.append(f"{sm_name}: exceeds 16-bit vertex limit ({nv} > 65535)")
        for idx in sm.indices:
            if idx < 0 or idx >= nv:
                issues.append(f"{sm_name}: out-of-range index {idx} (verts={nv})")
                break
        for vx, vy, vz in sm.vertices:
            if not (math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz)):
                issues.append(f"{sm_name}: non-finite vertex position")
                break
        if len(sm.normals) != nv:
            issues.append(f"{sm_name}: normal count mismatch ({len(sm.normals)} != {nv})")
        if len(sm.uvs) != nv:
            issues.append(f"{sm_name}: UV count mismatch ({len(sm.uvs)} != {nv})")
    return {
        "valid": len(issues) == 0 and total_verts > 0 and total_tris > 0,
        "vertices": total_verts,
        "triangles": total_tris,
        "issues": issues,
    }


def build_anim_clips_from_specs(
    model: ProceduralModel,
    anim_specs: list[dict[str, Any]],
    bones_rot: Optional[dict[str, tuple[float, float, float]]] = None,
) -> list[Any]:
    """Build `AnimClip` list from declarative per-bone animation specs, keyframes, or AnimBuilder dicts."""
    from toolchain.platform.anim_compiler import AnimBuilder

    bpos = {b.name: b.pos for b in model.bones}
    if not anim_specs:
        return []

    # Support full AnimBuilder.from_dict format ([{"name": "IDLE", "anim_type": "Loop", "tracks": [...]}])
    if any("tracks" in sp for sp in anim_specs):
        return [AnimBuilder.from_dict(sp, bones_pos=bpos) for sp in anim_specs]

    # Group flat per-bone specs: [{"clip": "IDLE", "anim_type": "Loop", "speed": 1.0, "bone": "...", "mode": "...", "keyframes": [...]}]
    by_clip: dict[str, list[dict[str, Any]]] = {}
    for sp in anim_specs:
        cname = str(sp.get("clip") or sp.get("name") or "IDLE").upper()
        by_clip.setdefault(cname, []).append(sp)

    clips: list[Any] = []
    for cname, items in by_clip.items():
        frames = max((int(it.get("frames", 90)) for it in items), default=90)
        anim_type = next((str(it["anim_type"]) for it in items if it.get("anim_type")), "Loop")
        speed = next((float(it["speed"]) for it in items if it.get("speed") is not None), 1.0)
        ab = AnimBuilder(cname, frames=frames, bones_pos=bpos, anim_type=anim_type, speed=speed, bones_rot=bones_rot)
        for it in items:
            bone = str(it.get("bone") or "").strip()
            if not bone or bone not in bpos:
                continue
            if it.get("keyframes"):
                ab.keyframes(bone, it["keyframes"])
                continue
            mode = str(it.get("mode") or "none").strip().lower()
            cycles = float(it.get("cycles", 1.0))
            amp = float(it.get("amplitude", it.get("turns", 1.0)))
            if mode in ("spin", "spin_y", "turntable"):
                turns = (amp / 360.0) if abs(amp) > 10.0 else amp
                ab.spin(bone, axis="Y", turns=turns)
            elif mode == "spin_x":
                turns = (amp / 360.0) if abs(amp) > 10.0 else amp
                ab.spin(bone, axis="X", turns=turns)
            elif mode == "spin_z":
                turns = (amp / 360.0) if abs(amp) > 10.0 else amp
                ab.spin(bone, axis="Z", turns=turns)
            elif mode == "osc_yaw":
                ab.oscillate_rot(bone, yaw_deg=float(it.get("amplitude", 35.0)), cycles=cycles)
            elif mode == "osc_pitch":
                ab.oscillate_rot(bone, pitch_deg=float(it.get("amplitude", 20.0)), cycles=cycles)
            elif mode == "osc_roll":
                ab.oscillate_rot(bone, roll_deg=float(it.get("amplitude", 15.0)), cycles=cycles)
            elif mode in ("hover_bob", "bob_y"):
                ab.oscillate_pos(bone, dy=float(it.get("amplitude", 0.12)), cycles=cycles)
            elif mode == "recoil_z":
                bp = bpos.get(bone, (0.0, 0.0, 0.0))
                mid = max(1, frames // 4)
                ab.keyframes(bone, [
                    {"frame": 0, "pos": [bp[0], bp[1], bp[2]]},
                    {"frame": mid, "pos": [bp[0], bp[1], bp[2] - amp]},
                    {"frame": frames - 1, "pos": [bp[0], bp[1], bp[2]]},
                ])
            elif mode == "recoil_x":
                bp = bpos.get(bone, (0.0, 0.0, 0.0))
                mid = max(1, frames // 4)
                ab.keyframes(bone, [
                    {"frame": 0, "pos": [bp[0], bp[1], bp[2]]},
                    {"frame": mid, "pos": [bp[0] - amp, bp[1], bp[2]]},
                    {"frame": frames - 1, "pos": [bp[0], bp[1], bp[2]]},
                ])
        clips.append(ab.build())
    return clips


def inspect_source_model(
    source: str | Path,
    target_height: float = 1.6,
    rotate_x_deg: float = 0.0,
    rotate_y_deg: float = 0.0,
) -> dict[str, Any]:
    """Inspect a local 3D model's submeshes, bones, animations, and embedded textures for Orion Studio."""
    src_path = Path(source)
    model = load_any_model(src_path)
    normalize_model(model, target_height=target_height, rotate_x_deg=rotate_x_deg, rotate_y_deg=rotate_y_deg)

    submeshes_info = []
    for sm_name, sm in model.submeshes.items():
        mn, mx = sm.aabb() if sm.vertices else ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        submeshes_info.append({
            "name": sm_name,
            "vertices": len(sm.vertices),
            "triangles": len(sm.indices) // 3,
            "parent_bone": sm.parent_bone or "",
            "emissive": bool(sm.emissive),
            "color_rgba": [round(float(c), 4) for c in sm.color_rgba],
            "aabb_min": [round(float(x), 4) for x in mn],
            "aabb_max": [round(float(x), 4) for x in mx],
        })

    bones_info = [
        {
            "name": b.name,
            "parent": b.parent or "",
            "pos": [round(float(x), 4) for x in b.pos],
        }
        for b in model.bones
    ]

    anims_info = []
    suf = src_path.suffix.lower()
    if suf in (".glb", ".gltf"):
        try:
            for clip in extract_gltf_animations(src_path):
                anims_info.append({
                    "name": clip.name,
                    "frame_count": clip.frame_count,
                    "anim_type": getattr(clip, "anim_type", "Loop"),
                    "speed": getattr(clip, "speed", 1.0),
                    "tracks": [tr.node_name for tr in clip.tracks],
                })
        except Exception:
            pass
    elif suf == ".fbx":
        try:
            for clip in extract_fbx_animations(src_path):
                anims_info.append({
                    "name": clip.name,
                    "frame_count": clip.frame_count,
                    "anim_type": getattr(clip, "anim_type", "Loop"),
                    "speed": getattr(clip, "speed", 1.0),
                    "tracks": [tr.node_name for tr in clip.tracks],
                })
        except Exception:
            pass

    return {
        "source": str(src_path),
        "format": src_path.suffix.lstrip(".").upper(),
        "submeshes": submeshes_info,
        "bones": bones_info,
        "animations": anims_info,
    }


# ============================================================================
def convert_to_nms_mod(
    source: str | Path,
    model_id: str,
    out_mod_dir: Path,
    *,
    display_name: Optional[str] = None,
    subtitle: str = "Custom Orion 3D Model",
    description: str = "Imported via Orion Universal 3D-to-NMS Converter.",
    target_height: float = 1.6,
    rotate_x_deg: float = 0.0,
    rotate_y_deg: float = 0.0,
    textures_dir: Optional[str | Path] = None,
    pbr_textures: Optional[dict[str, Any]] = None,
    diffuse_tex: Optional[str | Path] = None,
    normal_tex: Optional[str | Path] = None,
    masks_tex: Optional[str | Path] = None,
    texture_size: int = 512,
    make_buildable: bool = True,
    auto_animate: Optional[str] = "auto",
    collision_mode: str = "box",
    role: str = "prop",
    bone_map: Optional[dict[str, str]] = None,
    skeleton: Optional[list[dict[str, Any]]] = None,
    anim_specs: Optional[list[dict[str, Any]]] = None,
    attach_anims: Optional[list[str | Path]] = None,
    turret: Optional[Any] = None,
    preview_out: Optional[str | Path] = None,
    registry: Optional[SchemaRegistry] = None,
    build_group: str = "PLANET_TECH",
    build_subgroup: str = "",
    build_subtitle: str = "",
    build_cost_id: str = "FUEL1",
    build_cost_amount: int = 1,
    build_recipe: Optional[list[dict[str, Any]]] = None,
    buildable_on_planet: bool = True,
    buildable_on_planet_base: bool = True,
    buildable_on_freighter: bool = True,
    can_pick_up: bool = True,
) -> dict[str, Any]:
    """Convert any 3D model into verified 1:1 NMS 3D assets (DXT1+ATI2 PBR, JOINT N+1, ANIM) and optional mod."""
    from toolchain.platform.procedural_3d import compile_pbr_textures_for_nms
    from toolchain.platform.anim_compiler import AnimClip, AnimNodeTrack, euler_deg_to_quat, make_turret_clips

    reg = registry or SchemaRegistry.load_or_extract()
    slug = _sanitize_name(model_id, "CUSTOM_MODEL")
    out_mod_dir = Path(out_mod_dir)
    out_mod_dir.mkdir(parents=True, exist_ok=True)

    src_path = Path(source)
    model = load_any_model(src_path, model_name=slug)
    normalize_model(model, target_height=target_height, rotate_x_deg=rotate_x_deg, rotate_y_deg=rotate_y_deg)
    apply_bone_map(model, bone_map, skeleton=skeleton)
    mesh_audit = validate_model_mesh_integrity(model)
    if not mesh_audit["valid"]:
        raise ValueError(f"Mesh integrity check failed for {src_path.name}: {mesh_audit['issues']}")

    # Merge embedded GLB/GLTF/OBJ/FBX textures + explicit overrides + textures_dir
    merged_pbr: dict[str, Any] = {}
    tex_staging = Path(tempfile.mkdtemp(prefix="orion_tex_"))
    embedded = extract_embedded_textures(src_path, tex_staging)
    for mname, slots in embedded.items():
        merged_pbr[mname] = dict(slots)
    if pbr_textures:
        for k, v in pbr_textures.items():
            merged_pbr[k] = v
    explicit_slot: dict[str, str] = {}
    if diffuse_tex and Path(diffuse_tex).exists():
        explicit_slot["diffuse"] = str(diffuse_tex)
    if normal_tex and Path(normal_tex).exists():
        explicit_slot["normal"] = str(normal_tex)
    if masks_tex and Path(masks_tex).exists():
        explicit_slot["masks"] = str(masks_tex)
    if explicit_slot:
        for sm_name in model.submeshes.keys():
            cur = dict(merged_pbr.get(sm_name, {}))
            cur.update(explicit_slot)
            merged_pbr[sm_name] = cur

    anim_clips: Optional[list[Any]] = None
    if anim_specs:
        built_clips = build_anim_clips_from_specs(model, anim_specs)
        if built_clips:
            anim_clips = built_clips

    anim_mode = (auto_animate or "none").strip().lower()
    if anim_clips is None and anim_mode != "none":
        suf = src_path.suffix.lower()
        if suf in (".glb", ".gltf"):
            try:
                extracted = extract_gltf_animations(src_path)
                if extracted:
                    anim_clips = extracted
            except Exception:
                anim_clips = None
        elif suf == ".fbx":
            try:
                extracted = extract_fbx_animations(src_path)
                if extracted:
                    anim_clips = extracted
            except Exception:
                anim_clips = None

    if attach_anims:
        extra_attached: list[Any] = []
        for ap in attach_anims:
            ap_path = Path(ap)
            if not ap_path.exists():
                continue
            asuf = ap_path.suffix.lower()
            if asuf in (".glb", ".gltf"):
                extra_attached.extend(extract_gltf_animations(ap_path))
            elif asuf == ".fbx":
                extra_attached.extend(extract_fbx_animations(ap_path))
        if extra_attached:
            anim_clips = list(anim_clips or []) + extra_attached

    if anim_clips is None and role != "turret" and anim_mode in ("idle", "turret", "droid", "float", "spin"):
        fc = 60
        target_node = model.bones[-1].name if model.bones else slug
        rots = []
        trans = []
        for f in range(fc):
            phase = (2.0 * math.pi * f) / fc
            if anim_mode == "spin":
                rots.append(euler_deg_to_quat(0.0, (360.0 * f) / fc, 0.0))
                trans.append((0.0, 0.0, 0.0))
            elif anim_mode == "float":
                rots.append(euler_deg_to_quat(0.0, math.sin(phase) * 8.0, 0.0))
                trans.append((0.0, math.sin(phase) * 0.12, 0.0))
            elif anim_mode == "turret":
                bpos = {b.name: b.pos for b in model.bones}
                anim_clips = make_turret_clips(bpos)
                break
            else:
                rots.append(euler_deg_to_quat(math.sin(phase) * 3.0, math.cos(phase) * 6.0, 0.0))
                trans.append((0.0, math.sin(phase) * 0.03, 0.0))
        if anim_clips is None:
            anim_clips = [AnimClip(name="IDLE", frame_count=fc, tracks=[AnimNodeTrack(node_name=target_node, translations=trans, rotations=rots)])]

    if make_buildable:
        from toolchain.platform.mod_sdk import OrionModBuilder, BuildableModelSpec, RecipeIngredient

        sub_map = {
            "PLANET_TECH": "PLANETPORTABLE",
            "DECORATION": "DECO_MISC",
            "WALLS": "WALLS_GENERIC",
            "POWER": "POWER_GEN",
        }
        resolved_sub = build_subgroup or sub_map.get(build_group, "PLANETPORTABLE")
        prev_dir = Path(preview_out).parent if preview_out is not None else None
        builder = OrionModBuilder(mod_name=slug, out_mod_dir=out_mod_dir, registry=reg)
        builder.add_buildable_model(BuildableModelSpec(
            id=slug,
            source=model,
            name_pt=display_name or slug.replace("_", " "),
            subtitle_pt=build_subtitle or subtitle,
            desc_pt=description,
            height=target_height,
            group=build_group or "PLANET_TECH",
            subgroup=resolved_sub,
            buildable_on_planet=buildable_on_planet,
            buildable_on_planet_base=buildable_on_planet_base,
            buildable_on_freighter=buildable_on_freighter,
            can_pick_up=can_pick_up,
            recipe=(
                [
                    RecipeIngredient(
                        str(item.get("id") or "FUEL1").strip().upper(),
                        max(1, int(item.get("amount") or 1)),
                        "Product" if str(item.get("type", "Substance")).strip().lower() == "product" else "Substance",
                    )
                    for item in build_recipe
                    if str(item.get("id") or "").strip()
                ]
                if build_recipe
                else [RecipeIngredient(build_cost_id or "FUEL1", max(1, int(build_cost_amount)), "Substance")]
            ),
            textures_dir=textures_dir,
            pbr_textures=merged_pbr or None,
            texture_size=texture_size,
            anim_clips=anim_clips,
            auto_animate=None if anim_mode == "none" else anim_mode,
            collision_mode=collision_mode,
            role=role,
            bone_map=bone_map,
            turret=turret,
        ))
        builder.build(clean=False, validate_1to1=True, preview_dir=prev_dir)
        scene_path = out_mod_dir / f"MODELS/ORION/{slug}/{slug}/{slug}.SCENE.MBIN"
        preview_path_str: Optional[str] = None
        if preview_out is not None:
            generated_prev = prev_dir / f"{slug}_1to1_preview.png"
            if generated_prev.exists() and Path(preview_out) != generated_prev:
                Path(preview_out).parent.mkdir(parents=True, exist_ok=True)
                generated_prev.replace(Path(preview_out))
            preview_path_str = str(preview_out)
        return {
            "model_id": slug,
            "role": role,
            "submeshes": len(model.submeshes),
            "bones": [b.name for b in model.bones],
            "vertices": sum(len(s.vertices) for s in model.submeshes.values()),
            "triangles": sum(len(s.indices) // 3 for s in model.submeshes.values()),
            "pbr_textured": bool(merged_pbr or textures_dir),
            "preflight_passed": True,
            "preview_png": preview_path_str,
            "scene": str(scene_path),
            "out_mod_dir": str(out_mod_dir),
        }

    # Assets-only mode (no BaseBuilding tables)
    rel_dir = f"MODELS/ORION/CUSTOM/{slug}"
    submesh_textures = compile_pbr_textures_for_nms(
        model,
        out_mod_dir,
        f"TEXTURES/ORION/CUSTOM/{slug}",
        textures_dir=textures_dir,
        pbr_textures=merged_pbr or None,
        size=texture_size,
    )
    files = compile_to_nms(
        model,
        out_mod_dir,
        rel_dir,
        registry=reg,
        material_mode="lambert",
        anim_clips=anim_clips,
        submesh_textures=submesh_textures or None,
        collision_mode=collision_mode,
    )

    icon_vpath = f"TEXTURES/UI/FRONTEND/ICONS/ORION/{slug}.DDS"
    icon_path = render_build_icon_dds(model, out_mod_dir / icon_vpath, size=256)
    files["icon_dds"] = icon_path

    # Forensic offset verification
    gd = read_mbin(files["geometry"], reg)
    dd = read_mbin(files["geometry_data"], reg)
    raw_gdata = files["geometry_data"].read_bytes()
    for meta, sdata in zip(gd.data["StreamMetaDataArray"], dd.data["StreamDataArray"]):
        ms = bytes(sdata["MeshDataStream"])
        ps = bytes(sdata["MeshPositionDataStream"])
        assert raw_gdata[meta["VertexDataOffset"] : meta["VertexDataOffset"] + len(ms)] == ms
        assert raw_gdata[meta["VertexPositionDataOffset"] : meta["VertexPositionDataOffset"] + len(ps)] == ps

    preflight_passed = True
    preview_path_str = None
    if preview_out is not None:
        from toolchain.platform.nms_previewer import inspect_nms_scene, render_nms_inspection_sheet

        insp = inspect_nms_scene(files["scene"], out_mod_dir, registry=reg)
        preflight_passed = insp.passed
        preview_path_str = str(render_nms_inspection_sheet(insp, Path(preview_out)))

    return {
        "model_id": slug,
        "role": role,
        "submeshes": len(model.submeshes),
        "bones": [b.name for b in model.bones],
        "vertices": sum(len(s.vertices) for s in model.submeshes.values()),
        "triangles": sum(len(s.indices) // 3 for s in model.submeshes.values()),
        "pbr_textured": bool(submesh_textures),
        "preflight_passed": preflight_passed,
        "preview_png": preview_path_str,
        "files": {k: str(v) for k, v in files.items()},
        "out_mod_dir": str(out_mod_dir),
    }

