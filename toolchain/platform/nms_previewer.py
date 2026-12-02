"""1:1 NMS In-Engine 3D Binary Previewer & Preflight Validator.

Reads ONLY the compiled No Man's Sky binaries inside a mod directory:
  - `.SCENE.MBIN` (`cTkSceneNodeData`)
  - `.GEOMETRY.MBIN.PC` (`cTkGeometryData`) + `.GEOMETRY.DATA.MBIN.PC` (`cTkGeometryStreamData`)
  - `.MATERIAL.MBIN` (`cTkMaterialData`)
  - `.DDS` textures (`DXT1`, `DX10/BC1`, `ATI2/BC5`, uncompressed `BGRA8`)
  - `.ENTITY.MBIN` (`cTkAttachmentData`) + `.ANIM.MBIN` (`cTkAnimMetadata`)

Validates every NMS engine invariant that can cause invisibility or crashes, and renders
a 4-panel 1:1 textured PBR software Z-buffer inspection sheet (Front 3/4, Rear 3/4,
Side Profile + Axes/Skeleton/Muzzles/Collision, and Decoded `.DDS` Texture Atlas + Report).
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - optional for headless 3D/anim inspection
    Image = ImageDraw = None  # type: ignore[assignment]

if TYPE_CHECKING:
    from PIL import Image as PILImage

from toolchain.platform.anim_compiler import euler_deg_to_quat, unpack_nms_anim_quat
from toolchain.platform.procedural_3d import _nms_jenkins_hash, save_image_as_dds
from toolchain.mbin import SchemaRegistry, read_mbin

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]


def _quat_mul(a: Quat, b: Quat) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def _quat_rot(q: Quat, v: Vec3) -> Vec3:
    qx, qy, qz, qw = q
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


# ============================================================================
# 1. Exact NMS Binary Decoders (.DDS DXT1 / ATI2 / BGRA8 + Octahedral Normals)
# ============================================================================
@dataclass
class DecodedDDS:
    path: Path
    width: int
    height: int
    mip_count: int
    fourcc: str
    flags: int
    pf_flags: int
    caps: int
    dxgi_format: Optional[int]
    image: Image.Image  # RGB image decoded from mip 0


def _decode_bc1_level(data: bytes, offset: int, w: int, h: int) -> Image.Image:
    bw = max(1, (w + 3) // 4)
    bh = max(1, (h + 3) // 4)
    out = bytearray(w * h * 3)
    o = offset
    for by in range(bh):
        y0 = by * 4
        for bx in range(bw):
            x0 = bx * 4
            if o + 8 > len(data):
                break
            c0, c1, idx_bits = struct.unpack_from("<HHI", data, o)
            o += 8
            r0 = ((c0 >> 11) & 31) * 255 // 31
            g0 = ((c0 >> 5) & 63) * 255 // 63
            b0 = (c0 & 31) * 255 // 31
            r1 = ((c1 >> 11) & 31) * 255 // 31
            g1 = ((c1 >> 5) & 63) * 255 // 63
            b1 = (c1 & 31) * 255 // 31
            if c0 > c1:
                pal = (
                    (r0, g0, b0),
                    (r1, g1, b1),
                    ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3),
                    ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3),
                )
            else:
                pal = (
                    (r0, g0, b0),
                    (r1, g1, b1),
                    ((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2),
                    (0, 0, 0),
                )
            for pi in range(16):
                yy = y0 + (pi >> 2)
                xx = x0 + (pi & 3)
                if yy < h and xx < w:
                    pr, pg, pb = pal[(idx_bits >> (pi * 2)) & 3]
                    p = (yy * w + xx) * 3
                    out[p] = pr
                    out[p + 1] = pg
                    out[p + 2] = pb
    return Image.frombytes("RGB", (w, h), bytes(out))


def _decode_bc4_block(data: bytes, off: int) -> list[int]:
    a0 = data[off]
    a1 = data[off + 1]
    bits = int.from_bytes(data[off + 2 : off + 8], "little")
    if a0 > a1:
        pal = (
            a0,
            a1,
            (6 * a0 + 1 * a1) // 7,
            (5 * a0 + 2 * a1) // 7,
            (4 * a0 + 3 * a1) // 7,
            (3 * a0 + 4 * a1) // 7,
            (2 * a0 + 5 * a1) // 7,
            (1 * a0 + 6 * a1) // 7,
        )
    else:
        pal = (
            a0,
            a1,
            (4 * a0 + 1 * a1) // 5,
            (3 * a0 + 2 * a1) // 5,
            (2 * a0 + 3 * a1) // 5,
            (1 * a0 + 4 * a1) // 5,
            0,
            255,
        )
    return [pal[(bits >> (i * 3)) & 7] for i in range(16)]


def _decode_ati2_level(data: bytes, offset: int, w: int, h: int, is_normal: bool = False) -> Image.Image:
    bw = max(1, (w + 3) // 4)
    bh = max(1, (h + 3) // 4)
    out = bytearray(w * h * 3)
    o = offset
    for by in range(bh):
        y0 = by * 4
        for bx in range(bw):
            x0 = bx * 4
            if o + 16 > len(data):
                break
            r_vals = _decode_bc4_block(data, o)
            g_vals = _decode_bc4_block(data, o + 8)
            o += 16
            for pi in range(16):
                yy = y0 + (pi >> 2)
                xx = x0 + (pi & 3)
                if yy < h and xx < w:
                    rv = r_vals[pi]
                    gv = g_vals[pi]
                    if is_normal:
                        nx = (rv / 127.5) - 1.0
                        ny = (gv / 127.5) - 1.0
                        nz = math.sqrt(max(0.0, 1.0 - nx * nx - ny * ny))
                        bv = int(max(0, min(255, round((nz * 0.5 + 0.5) * 255))))
                    else:
                        bv = 0
                    p = (yy * w + xx) * 3
                    out[p] = rv
                    out[p + 1] = gv
                    out[p + 2] = bv
    return Image.frombytes("RGB", (w, h), bytes(out))


def decode_dds_file(path: Path) -> DecodedDDS:
    """Decode a compiled NMS `.DDS` file (`DXT1`, `DX10/BC1`, `ATI2/BC5`, or `BGRA8`)."""
    raw = path.read_bytes()
    if len(raw) < 128 or raw[:4] != b"DDS ":
        raise ValueError(f"Invalid DDS magic in {path}")
    flags = struct.unpack_from("<I", raw, 8)[0]
    h, w, _pitch, _depth, mip_count = struct.unpack_from("<IIIII", raw, 12)
    pf_flags, fcc_bytes = struct.unpack_from("<I4s", raw, 80)
    caps = struct.unpack_from("<I", raw, 108)[0]
    dxgi_format: Optional[int] = None
    data_off = 128
    if pf_flags & 0x4:
        fourcc = fcc_bytes.decode("ascii", errors="replace").strip("\x00")
        if fourcc == "DX10" and len(raw) >= 148:
            dxgi_format = struct.unpack_from("<I", raw, 128)[0]
            data_off = 148
    else:
        fourcc = "BGRA8"

    if fourcc == "DXT1" or (fourcc == "DX10" and dxgi_format in (70, 71, 72)):
        img = _decode_bc1_level(raw, data_off, w, h)
    elif fourcc == "DXT3" or (fourcc == "DX10" and dxgi_format in (73, 74, 75)):
        img = Image.frombytes("RGBA", (w, h), raw[data_off:], "bcn", 2)
    elif fourcc == "DXT5" or (fourcc == "DX10" and dxgi_format in (76, 77, 78)):
        img = Image.frombytes("RGBA", (w, h), raw[data_off:], "bcn", 3)
    elif fourcc in ("ATI1", "BC4U", "BC4S") or (fourcc == "DX10" and dxgi_format in (79, 80, 81)):
        img = Image.frombytes("RGBA", (w, h), raw[data_off:], "bcn", 4)
    elif fourcc == "ATI2" or (fourcc == "DX10" and dxgi_format in (82, 83, 84)):
        is_norm = bool(pf_flags & 0x80000000) or "NORMAL" in path.name.upper()
        img = _decode_ati2_level(raw, data_off, w, h, is_normal=is_norm)
    elif fourcc == "DX10" and dxgi_format in (94, 95, 96):
        img = Image.frombytes("RGBA", (w, h), raw[data_off:], "bcn", 6)
    elif fourcc == "DX10" and dxgi_format in (97, 98, 99):
        img = Image.frombytes("RGBA", (w, h), raw[data_off:], "bcn", 7)
    elif fourcc == "BGRA8" or (fourcc == "DX10" and dxgi_format in (87, 88, 90, 91)):
        # Uncompressed 32-bit BGRA preserving alpha
        px = raw[data_off : data_off + w * h * 4]
        img = Image.frombytes("RGBA", (w, h), px, "raw", "BGRA")
    elif fourcc == "DX10" and dxgi_format in (27, 28, 29):
        px = raw[data_off : data_off + w * h * 4]
        img = Image.frombytes("RGBA", (w, h), px, "raw", "RGBA")
    else:
        try:
            img = Image.open(path).convert("RGBA")
        except Exception:
            img = Image.new("RGB", (max(1, w), max(1, h)), (255, 0, 255))

    return DecodedDDS(
        path=path,
        width=w,
        height=h,
        mip_count=mip_count,
        fourcc=fourcc,
        flags=flags,
        pf_flags=pf_flags,
        caps=caps,
        dxgi_format=dxgi_format,
        image=img,
    )


def _unpack_octa_normal(u32: int) -> Vec3:
    """Decode NMS SemanticID=11 32-bit octahedral tangent-frame normal back to unit (nx, ny, nz)."""
    ux = (u32 & 0x3FF) / 1023.0 * 2.0 - 1.0
    uy = ((u32 >> 10) & 0x3FF) / 1023.0 * 2.0 - 1.0
    nz = 1.0 - abs(ux) - abs(uy)
    if nz < 0.0:
        nx = (1.0 - abs(uy)) * (1.0 if ux >= 0.0 else -1.0)
        ny = (1.0 - abs(ux)) * (1.0 if uy >= 0.0 else -1.0)
    else:
        nx, ny = ux, uy
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nx / ln, ny / ln, nz / ln) if ln > 1e-8 else (0.0, 1.0, 0.0)


# ============================================================================
# 2. NMS Scene Graph + Geometry + Material + Validation Data Structures
# ============================================================================
@dataclass
class ValidationIssue:
    severity: str  # "ERROR" | "WARN" | "OK"
    code: str
    message: str


@dataclass
class LoadedMaterial:
    vpath: str
    name: str
    flags: list[str]
    base_rgba: tuple[float, float, float, float]
    unlit: bool
    has_light_layers: bool
    diffuse: Optional[DecodedDDS] = None
    normal: Optional[DecodedDDS] = None
    masks: Optional[DecodedDDS] = None


@dataclass
class LoadedMesh:
    name: str
    mesh_hash: int
    material_vpath: str
    material: Optional[LoadedMaterial]
    parent_bone: Optional[str]
    vertices: list[Vec3]        # rest world space
    normals: list[Vec3]         # rest world space
    uvs: list[tuple[float, float]]
    indices: list[int]
    local_vertices: list[Vec3] = field(default_factory=list)  # bone-local space
    local_normals: list[Vec3] = field(default_factory=list)   # bone-local space
    skin_indices: list[tuple[int, int, int, int]] = field(default_factory=list)
    skin_weights: list[tuple[float, float, float, float]] = field(default_factory=list)


@dataclass
class LoadedNodeInfo:
    name: str
    node_type: str
    world_pos: Vec3
    rot_deg: Vec3
    parent_name: Optional[str]
    joint_index: Optional[int] = None
    attrs: dict[str, str] = field(default_factory=dict)
    local_pos: Vec3 = (0.0, 0.0, 0.0)
    local_rot_deg: Vec3 = (0.0, 0.0, 0.0)
    local_scale: Vec3 = (1.0, 1.0, 1.0)


@dataclass
class NMSSceneInspection:
    scene_path: Path
    mod_root: Path
    meshes: list[LoadedMesh]
    joints: list[LoadedNodeInfo]
    locators: list[LoadedNodeInfo]
    collisions: list[LoadedNodeInfo]
    materials: dict[str, LoadedMaterial]
    issues: list[ValidationIssue]
    anim_clips: list[tuple[str, int]] = field(default_factory=list)
    anim_metadata: dict[str, dict[str, Any]] = field(default_factory=dict)
    joint_inv_bind: dict[int, tuple[float, ...]] = field(default_factory=dict)
    all_nodes: list[LoadedNodeInfo] = field(default_factory=list)
    anim_sources: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not any(i.severity == "ERROR" for i in self.issues)

    @property
    def total_verts(self) -> int:
        return sum(len(m.vertices) for m in self.meshes)

    @property
    def total_tris(self) -> int:
        return sum(len(m.indices) // 3 for m in self.meshes)


# ============================================================================
# 3. 3D Math Helpers
# ============================================================================
def _rot_xyz(v: Vec3, rx: float, ry: float, rz: float) -> Vec3:
    x, y, z = v
    if rx:
        cx, sx = math.cos(rx), math.sin(rx)
        y, z = y * cx - z * sx, y * sx + z * cx
    if ry:
        cy, sy = math.cos(ry), math.sin(ry)
        x, z = x * cy + z * sy, -x * sy + z * cy
    if rz:
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
    return (x, y, z)


def _norm3(v: Vec3) -> Vec3:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / ln, v[1] / ln, v[2] / ln) if ln > 1e-8 else (0.0, 1.0, 0.0)


def _resolve_mod_file(mod_root: Path, vpath: str) -> Optional[Path]:
    clean = vpath.strip("/\\").replace("\\", "/")
    p = mod_root / clean
    if p.exists():
        return p
    # Case-insensitive fallback on Windows / mixed case paths
    parts = clean.split("/")
    cur = mod_root
    for part in parts:
        cand = cur / part
        if cand.exists():
            cur = cand
        else:
            matches = [c for c in cur.iterdir() if c.name.lower() == part.lower()] if cur.is_dir() else []
            if not matches:
                return None
            cur = matches[0]
    return cur if cur.exists() else None


# Known vanilla-verified NMS UBERSHADER flag sets (sorted tuples)
_KNOWN_VALID_SHADER_FLAG_SETS = {
    (),
    ("_F36_DOUBLESIDED",),
    ("_F07_UNLIT",),
    ("_F07_UNLIT", "_F36_DOUBLESIDED"),
    ("_F01_DIFFUSEMAP", "_F03_NORMALMAP", "_F25_MASKS_MAP"),
    ("_F01_DIFFUSEMAP", "_F03_NORMALMAP", "_F25_MASKS_MAP", "_F53_COLOURISABLE", "_F55_MULTITEXTURE"),
}


# ============================================================================
# 4. Binary Loader + Strict NMS In-Engine Preflight Validator
# ============================================================================
def inspect_nms_scene(
    scene_mbin: Path | str,
    mod_root: Path | str,
    registry: Optional[SchemaRegistry] = None,
    _visited: Optional[set[str]] = None,
) -> NMSSceneInspection:
    """Read compiled NMS binaries from `mod_root` and validate every in-engine rendering rule."""
    reg = registry or SchemaRegistry.load_or_extract()
    scene_path = Path(scene_mbin).resolve()
    root_dir = Path(mod_root).resolve()
    visited = _visited if _visited is not None else set()
    visited.add(scene_path.as_posix().lower())
    issues: list[ValidationIssue] = []

    scene_doc = read_mbin(scene_path, reg)
    root_node = scene_doc.data

    def _attrs_dict(node: dict[str, Any]) -> dict[str, str]:
        return {a["Name"]: str(a["Value"]) for a in node.get("Attributes", [])}

    root_attrs = _attrs_dict(root_node)
    geom_vpath = root_attrs.get("GEOMETRY", "")

    geom_data_dict: dict[str, Any] = {}
    stream_meta_by_hash: dict[int, dict[str, Any]] = {}
    stream_data_by_hash: dict[int, dict[str, Any]] = {}
    mesh_index_by_hash: dict[int, int] = {}

    if geom_vpath:
        geom_pc_path = _resolve_mod_file(root_dir, geom_vpath + ".PC")
        geom_data_path = _resolve_mod_file(root_dir, geom_vpath.replace(".GEOMETRY.MBIN", ".GEOMETRY.DATA.MBIN.PC"))
        if geom_pc_path is None:
            issues.append(ValidationIssue("ERROR", "MISSING_GEOM", f"Missing {geom_vpath}.PC"))
            return NMSSceneInspection(scene_path, root_dir, [], [], [], [], {}, issues)
        if geom_data_path is None:
            issues.append(ValidationIssue("ERROR", "MISSING_GDATA", f"Missing {geom_vpath.replace('.GEOMETRY.MBIN', '.GEOMETRY.DATA.MBIN.PC')}"))
            return NMSSceneInspection(scene_path, root_dir, [], [], [], [], {}, issues)

        geom_doc = read_mbin(geom_pc_path, reg)
        geom_data_dict = geom_doc.data
        gdata_bytes = geom_data_path.read_bytes()
        gdata_doc = read_mbin(geom_data_path, reg)

        # Verify GEOMETRY stream offsets against exact bytes in .GEOMETRY.DATA.MBIN.PC
        for idx_sm, sm in enumerate(geom_data_dict.get("StreamMetaDataArray", [])):
            h = int(sm["Hash"])
            stream_meta_by_hash[h] = sm
            mesh_index_by_hash[h] = idx_sm
        for sd in gdata_doc.data.get("StreamDataArray", []):
            stream_data_by_hash[int(sd["Hash"])] = sd

        offset_errors = 0
        for h, sm in stream_meta_by_hash.items():
            sd = stream_data_by_hash.get(h)
            if sd is None:
                issues.append(ValidationIssue("ERROR", "STREAM_HASH_MISMATCH", f"StreamMetaData hash {h} not found in .GEOMETRY.DATA"))
                offset_errors += 1
                continue
            vo = int(sm["VertexDataOffset"])
            po = int(sm["VertexPositionDataOffset"])
            expected_m = bytes(sd["MeshDataStream"])
            expected_p = bytes(sd["MeshPositionDataStream"])
            if gdata_bytes[vo : vo + len(expected_m)] != expected_m:
                issues.append(ValidationIssue("ERROR", "VERTEX_OFFSET_BAD", f"{sm['IdString']} VertexDataOffset={vo} mismatch!"))
                offset_errors += 1
            if gdata_bytes[po : po + len(expected_p)] != expected_p:
                issues.append(ValidationIssue("ERROR", "POS_OFFSET_BAD", f"{sm['IdString']} VertexPositionDataOffset={po} mismatch!"))
                offset_errors += 1
        if offset_errors == 0:
            issues.append(ValidationIssue("OK", "GEOM_STREAMS", f"All {len(stream_meta_by_hash)} geometry stream offsets verified (diff=0)"))
    else:
        def _has_ref(n: dict[str, Any]) -> bool:
            if n.get("Type") == "REFERENCE":
                return True
            return any(_has_ref(c) for c in n.get("Children", []) if isinstance(c, dict))
        if not _has_ref(root_node):
            issues.append(ValidationIssue("ERROR", "NO_GEOMETRY", "Root MODEL node missing GEOMETRY attribute"))
            return NMSSceneInspection(scene_path, root_dir, [], [], [], [], {}, issues)

    indices_16bit = int(geom_data_dict.get("Indices16Bit", 1)) != 0
    skin_matrix_layout: list[int] = [int(x) for x in geom_data_dict.get("SkinMatrixLayout", [])]
    mesh_base_skin_mat: list[int] = [int(x) for x in geom_data_dict.get("MeshBaseSkinMat", [])]
    joint_inv_bind: dict[int, tuple[float, ...]] = {}
    for jb_idx, jb in enumerate(geom_data_dict.get("JointBindings", [])):
        mat = jb.get("InvBindMatrix")
        if isinstance(mat, list) and len(mat) == 16:
            joint_inv_bind[jb_idx] = tuple(float(x) for x in mat)

    pos_layout = geom_data_dict.get("PositionVertexLayout", {})
    pos_stride = int(pos_layout.get("Stride", 16)) or 16
    vert_layout = geom_data_dict.get("VertexLayout", {})
    vert_stride = int(vert_layout.get("Stride", 16)) or 16
    vert_elems = {int(el.get("SemanticID", -1)): el for el in vert_layout.get("VertexElements", []) if isinstance(el, dict)}
    blend_idx_el = vert_elems.get(5)
    blend_wgt_el = vert_elems.get(6)
    norm_el = vert_elems.get(11) or vert_elems.get(2)

    # Traverse Scene Graph
    meshes: list[LoadedMesh] = []
    joints: list[LoadedNodeInfo] = []
    locators: list[LoadedNodeInfo] = []
    collisions: list[LoadedNodeInfo] = []
    all_nodes: list[LoadedNodeInfo] = []
    materials: dict[str, LoadedMaterial] = {}
    anim_clips: list[tuple[str, int]] = []
    anim_metadata: dict[str, dict[str, Any]] = {}
    anim_sources: dict[str, dict[str, Any]] = {}
    seen_anim_files: set[str] = set()

    def _load_entity_attachments(att_vpath: str) -> None:
        epath = _resolve_mod_file(root_dir, att_vpath)
        if epath is None:
            issues.append(ValidationIssue("ERROR", "MISSING_ENTITY", f"Missing ATTACHMENT entity: {att_vpath}"))
            return
        edoc = read_mbin(epath, reg)
        for comp in edoc.data.get("Components", []):
            if not (isinstance(comp, dict) and comp.get("__template__") == "cTkAnimationComponentData"):
                continue
            idle = comp.get("Idle", {})
            entries: list[tuple[str, dict[str, Any]]] = []
            if isinstance(idle, dict) and idle.get("Filename"):
                entries.append(("Idle", idle))
            for an in comp.get("Anims", []):
                if isinstance(an, dict) and an.get("Filename"):
                    entries.append(("Anims", an))
            for slot_name, entry in entries:
                fn = str(entry.get("Filename", ""))
                ap = _resolve_mod_file(root_dir, fn)
                if ap is None:
                    issues.append(ValidationIssue("ERROR", "MISSING_ANIM", f"Missing {slot_name} anim: {fn}"))
                    continue
                seen_anim_files.add(ap.resolve().as_posix().lower())
                adoc = read_mbin(ap, reg)
                cname = str(entry.get("Anim") or ap.name.split(".")[0] or "IDLE")
                fc = int(adoc.data.get("FrameCount", 0))
                key = cname.upper()
                if key not in anim_metadata:
                    anim_clips.append((cname, fc))
                anim_metadata[key] = adoc.data
                anim_sources[key] = {
                    "name": cname,
                    "slot": slot_name,
                    "anim_type": str(entry.get("AnimType", "Loop")),
                    "speed": float(entry.get("Speed", 1.0) or 1.0),
                    "frame_count": fc,
                    "filename": fn,
                    "abs_path": str(ap),
                    "linked": True,
                }

    def _load_material(mat_vpath: str) -> Optional[LoadedMaterial]:
        key = mat_vpath.upper().replace("\\", "/")
        if key in materials:
            return materials[key]
        mpath = _resolve_mod_file(root_dir, mat_vpath)
        if mpath is None:
            issues.append(ValidationIssue("WARN", "VANILLA_MAT_REF", f"External/vanilla material referenced: {mat_vpath}"))
            return None
        mdoc = read_mbin(mpath, reg)
        md = mdoc.data
        flags = [f["MaterialFlag"] for f in md.get("Flags", [])]
        flags_sorted = tuple(sorted(flags))
        unlit = "_F07_UNLIT" in flags

        # Check Uniforms_Float (gMaterialColourVec4)
        base_rgba = (0.8, 0.8, 0.8, 1.0)
        for uf in md.get("Uniforms_Float", []):
            if uf.get("Name") == "gMaterialColourVec4":
                v = uf["Values"]
                base_rgba = (float(v["X"]), float(v["Y"]), float(v["Z"]), float(v["W"]))

        # Check Uniforms_UInt (gLightLayers / gDynamicFlags)
        uint_names = {u.get("Name") for u in md.get("Uniforms_UInt", [])}
        has_light_layers = "gLightLayers" in uint_names

        if "_F01_DIFFUSEMAP" in flags:
            if not has_light_layers:
                issues.append(ValidationIssue("ERROR", "NO_LIGHT_LAYERS", f"{mpath.name}: textured material missing gLightLayers in Uniforms_UInt (causes invisibility!)"))
            if flags_sorted not in _KNOWN_VALID_SHADER_FLAG_SETS:
                issues.append(ValidationIssue("ERROR", "UNVERIFIED_SHADER_FLAGS", f"{mpath.name}: unverified UBERSHADER flag combo {list(flags_sorted)} (may render invisible!)"))

        diff_dds = norm_dds = mask_dds = None
        for smp in md.get("Samplers", []):
            sname = smp.get("Name", "")
            smap = smp.get("Map", "")
            if not smap:
                continue
            dpath = _resolve_mod_file(root_dir, smap)
            if dpath is None:
                issues.append(ValidationIssue("ERROR", "MISSING_DDS", f"{mpath.name}: sampler {sname} missing file {smap}"))
                continue
            try:
                dec = decode_dds_file(dpath)
            except Exception as exc:
                issues.append(ValidationIssue("ERROR", "BAD_DDS", f"{smap}: failed to decode DDS ({exc})"))
                continue

            # Strict vanilla NMS 3D DDS format checks
            if dec.fourcc == "DX10":
                issues.append(ValidationIssue("ERROR", "DDS_DX10_HEADER", f"{smap}: uses DX10 header (dxgi={dec.dxgi_format}); NMS 3D shaders expect legacy DXT1/ATI2!"))
            if (dec.width & (dec.width - 1)) != 0 or (dec.height & (dec.height - 1)) != 0:
                issues.append(ValidationIssue("ERROR", "DDS_NPOT", f"{smap}: non-power-of-two {dec.width}x{dec.height}"))
            if smp.get("UseMipMaps") and dec.mip_count <= 1:
                issues.append(ValidationIssue("ERROR", "DDS_NO_MIPS", f"{smap}: UseMipMaps=True but mip_count={dec.mip_count}"))
            if sname == "gDiffuseMap":
                diff_dds = dec
                if dec.fourcc != "DXT1":
                    issues.append(ValidationIssue("WARN", "DDS_DIFF_FORMAT", f"{smap}: expected DXT1, got {dec.fourcc}"))
            elif sname == "gNormalMap":
                norm_dds = dec
                if dec.fourcc != "ATI2":
                    issues.append(ValidationIssue("WARN", "DDS_NORM_FORMAT", f"{smap}: expected ATI2, got {dec.fourcc}"))
            elif sname == "gMasksMap":
                mask_dds = dec
                if dec.fourcc != "ATI2":
                    issues.append(ValidationIssue("WARN", "DDS_MASK_FORMAT", f"{smap}: expected ATI2, got {dec.fourcc}"))

        lm = LoadedMaterial(
            vpath=mat_vpath,
            name=md.get("Name", mpath.stem),
            flags=flags,
            base_rgba=base_rgba,
            unlit=unlit,
            has_light_layers=has_light_layers,
            diffuse=diff_dds,
            normal=norm_dds,
            masks=mask_dds,
        )
        materials[key] = lm
        return lm

    def _walk(
        node: dict[str, Any],
        parent_pos: Vec3,
        parent_rot: Vec3,
        parent_scale: Vec3,
        parent_name: Optional[str],
        in_physics_root: bool,
        current_bone: Optional[str],
    ) -> None:
        name = str(node.get("Name", ""))
        ntype = str(node.get("Type", ""))
        nhash = int(node.get("NameHash", 0))
        expected_hash = _nms_jenkins_hash(name)
        if nhash != expected_hash:
            issues.append(ValidationIssue("ERROR", "BAD_NAMEHASH", f"Node '{name}': NameHash={nhash} != jenkins({expected_hash})"))

        tr = node.get("Transform", {})
        tx, ty, tz = float(tr.get("TransX", 0.0)), float(tr.get("TransY", 0.0)), float(tr.get("TransZ", 0.0))
        rx, ry, rz = float(tr.get("RotX", 0.0)), float(tr.get("RotY", 0.0)), float(tr.get("RotZ", 0.0))
        sx, sy, sz = float(tr.get("ScaleX", 1.0)), float(tr.get("ScaleY", 1.0)), float(tr.get("ScaleZ", 1.0))
        stx, sty, stz = tx * parent_scale[0], ty * parent_scale[1], tz * parent_scale[2]
        r_local = _rot_xyz((stx, sty, stz), math.radians(parent_rot[0]), math.radians(parent_rot[1]), math.radians(parent_rot[2]))
        wpos = (parent_pos[0] + r_local[0], parent_pos[1] + r_local[1], parent_pos[2] + r_local[2])
        wrot = (parent_rot[0] + rx, parent_rot[1] + ry, parent_rot[2] + rz)
        wscale = (parent_scale[0] * sx, parent_scale[1] * sy, parent_scale[2] * sz)

        attrs = _attrs_dict(node)
        next_bone = current_bone
        is_phys = in_physics_root or (name.lower() == "physicsroot")

        node_info = LoadedNodeInfo(
            name, ntype, wpos, wrot, parent_name,
            joint_index=int(attrs["JOINTINDEX"]) if "JOINTINDEX" in attrs else None,
            attrs=attrs,
            local_pos=(tx, ty, tz),
            local_rot_deg=(rx, ry, rz),
            local_scale=(sx, sy, sz),
        )
        all_nodes.append(node_info)

        att_vpath = attrs.get("ATTACHMENT", "")
        if att_vpath:
            _load_entity_attachments(att_vpath)

        if ntype == "JOINT":
            jidx = int(attrs.get("JOINTINDEX", "-1"))
            joints.append(node_info)
            if in_physics_root:
                issues.append(ValidationIssue("ERROR", "JOINT_IN_PHYSICS", f"JOINT '{name}' is inside PhysicsRoot (causes invisible meshes!)"))
            next_bone = name
        elif ntype == "REFERENCE":
            ref_vpath = attrs.get("SCENEGRAPH", "").strip()
            if ref_vpath and len(visited) < 8:
                ref_path = _resolve_mod_file(root_dir, ref_vpath)
                if ref_path is not None and ref_path.resolve().as_posix().lower() not in visited:
                    sub_insp = inspect_nms_scene(ref_path, root_dir, reg, _visited=visited)
                    rx_rad, ry_rad, rz_rad = math.radians(wrot[0]), math.radians(wrot[1]), math.radians(wrot[2])
                    for smesh in sub_insp.meshes:
                        t_verts = []
                        for vx, vy, vz in smesh.vertices:
                            sv = (vx * wscale[0], vy * wscale[1], vz * wscale[2])
                            rv = _rot_xyz(sv, rx_rad, ry_rad, rz_rad)
                            t_verts.append((wpos[0] + rv[0], wpos[1] + rv[1], wpos[2] + rv[2]))
                        t_norms = [_norm3(_rot_xyz(nv, rx_rad, ry_rad, rz_rad)) for nv in smesh.normals]
                        meshes.append(LoadedMesh(
                            f"{name}/{smesh.name}", smesh.mesh_hash, smesh.material_vpath,
                            smesh.material, smesh.parent_bone, t_verts, t_norms,
                            smesh.uvs, smesh.indices, smesh.local_vertices, smesh.local_normals,
                            smesh.skin_indices, smesh.skin_weights,
                        ))
                    materials.update(sub_insp.materials)
                    locators.extend(sub_insp.locators)
                    collisions.extend(sub_insp.collisions)
        elif ntype == "LOCATOR":
            locators.append(node_info)
        elif ntype == "COLLISION":
            collisions.append(LoadedNodeInfo(name, ntype, wpos, wrot, parent_name, attrs=attrs))
        elif ntype == "MESH":
            lod_val = int(attrs.get("LODLEVEL", "0"))
            upper_name = name.upper()
            is_higher_lod = lod_val > 0 or upper_name.endswith(("LOD1", "LOD2", "LOD3", "LOD4"))
            if not is_higher_lod:
                mhash = int(attrs.get("HASH", "0"))
                mat_vpath = attrs.get("MATERIAL", "")
                lm = _load_material(mat_vpath) if mat_vpath else None
                sm = stream_meta_by_hash.get(mhash)
                sd = stream_data_by_hash.get(mhash)
                if sm is None or sd is None:
                    issues.append(ValidationIssue("ERROR", "MESH_NO_STREAM", f"MESH '{name}' HASH={mhash} missing from GEOMETRY!"))
                else:
                    pbytes = bytes(sd["MeshPositionDataStream"])
                    mbytes = bytes(sd["MeshDataStream"])
                    vdata_sz = int(sm["VertexDataSize"])
                    idata_off = int(sm["IndexDataOffset"])
                    idata_sz = int(sm["IndexDataSize"])
                    vcount = len(pbytes) // pos_stride
                    verts: list[Vec3] = []
                    lverts: list[Vec3] = []
                    uvs: list[tuple[float, float]] = []
                    for vi in range(vcount):
                        lx, ly, lz, _w, u, v, _u2, _v2 = struct.unpack_from("<8e", pbytes, vi * pos_stride)
                        lverts.append((float(lx), float(ly), float(lz)))
                        sv = (lx * wscale[0], ly * wscale[1], lz * wscale[2])
                        rv = _rot_xyz(sv, math.radians(wrot[0]), math.radians(wrot[1]), math.radians(wrot[2]))
                        verts.append((wpos[0] + rv[0], wpos[1] + rv[1], wpos[2] + rv[2]))
                        uvs.append((float(u), float(v)))

                    norms: list[Vec3] = []
                    lnorms: list[Vec3] = []
                    s_indices: list[tuple[int, int, int, int]] = []
                    s_weights: list[tuple[float, float, float, float]] = []

                    m_idx = mesh_index_by_hash.get(mhash, -1)
                    base_skin = int(attrs.get("FIRSTSKINMAT", mesh_base_skin_mat[m_idx] if 0 <= m_idx < len(mesh_base_skin_mat) else 0))
                    norm_off = int(norm_el.get("Offset", 0)) if norm_el else 0
                    bi_off = int(blend_idx_el.get("Offset", -1)) if blend_idx_el else -1
                    bw_off = int(blend_wgt_el.get("Offset", -1)) if blend_wgt_el else -1

                    for vi in range(vcount):
                        vbase = vi * vert_stride if norm_el else vi * 4
                        if norm_el and vbase + vert_stride <= vdata_sz and vbase + norm_off + 4 <= vdata_sz:
                            u32 = struct.unpack_from("<I", mbytes, vbase + norm_off)[0]
                            n = _unpack_octa_normal(u32)
                        elif not norm_el and vi * 4 + 4 <= vdata_sz:
                            u32 = struct.unpack_from("<I", mbytes, vi * 4)[0]
                            n = _unpack_octa_normal(u32)
                        else:
                            n = (0.0, 1.0, 0.0)
                        lnorms.append(n)
                        norms.append(_norm3(_rot_xyz(n, math.radians(wrot[0]), math.radians(wrot[1]), math.radians(wrot[2]))))

                        if bi_off >= 0 and bw_off >= 0 and skin_matrix_layout and (vi * vert_stride + vert_stride <= vdata_sz):
                            vb = vi * vert_stride
                            b0, b1, b2, b3 = struct.unpack_from("<4B", mbytes, vb + bi_off)
                            w0, w1, w2, w3 = struct.unpack_from("<4e", mbytes, vb + bw_off)
                            def _map_j(bi: int) -> int:
                                si = base_skin + bi
                                return skin_matrix_layout[si] if 0 <= si < len(skin_matrix_layout) else bi
                            s_indices.append((_map_j(b0), _map_j(b1), _map_j(b2), _map_j(b3)))
                            wsum = float(w0) + float(w1) + float(w2) + float(w3)
                            if wsum > 1e-6:
                                s_weights.append((float(w0) / wsum, float(w1) / wsum, float(w2) / wsum, float(w3) / wsum))
                            else:
                                s_weights.append((1.0, 0.0, 0.0, 0.0))

                    if indices_16bit:
                        icount = idata_sz // 2
                        indices = list(struct.unpack_from(f"<{icount}H", mbytes, idata_off))
                    else:
                        icount = idata_sz // 4
                        indices = list(struct.unpack_from(f"<{icount}I", mbytes, idata_off))
                    meshes.append(LoadedMesh(
                        name, mhash, mat_vpath, lm, current_bone,
                        verts, norms, uvs, indices, lverts, lnorms,
                        s_indices, s_weights,
                    ))

        for ch in node.get("Children", []):
            _walk(ch, wpos, wrot, wscale, name, is_phys, next_bone)

    _walk(root_node, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), None, False, None)

    # Validate N+1 JointBindings / Extents / Mirror
    if joints:
        max_jidx = max((j.joint_index or 0) for j in joints)
        expected_n1 = max_jidx + 1
        for arr_name in ("JointBindings", "JointExtents", "JointMirrorPairs", "JointMirrorAxes"):
            actual = len(geom_data_dict.get(arr_name, []))
            if actual != expected_n1:
                issues.append(ValidationIssue("ERROR", "JOINT_N1_MISMATCH", f"{arr_name} len={actual} != N+1 ({expected_n1}) -> causes OOB crash!"))
        if not any(i.code == "JOINT_N1_MISMATCH" for i in issues):
            issues.append(ValidationIssue("OK", "JOINT_RIG", f"{len(joints)} JOINTs verified with N+1={expected_n1} bindings/extents/mirrors"))

    # Validate turret LASER RotY=90° alignment if turret locators exist
    laser_locs = [loc for loc in locators if loc.name.upper().startswith("LASER")]
    barrel_locs = [loc for loc in locators if loc.name.upper().startswith("BARRELEND")]
    if barrel_locs:
        issues.append(ValidationIssue("OK", "TURRET_MUZZLES", f"{len(barrel_locs)} BARRELEND muzzle locators found"))
    for ll in laser_locs:
        if abs((ll.rot_deg[1] % 360.0) - 90.0) > 1.0:
            issues.append(ValidationIssue("WARN", "LASER_AXIS", f"{ll.name} RotY={ll.rot_deg[1]:.1f}° (NMS turret +X forward usually needs RotY=90°)"))

    # Scan sibling ANIMS/ folder for unlinked .ANIM.MBIN files so they can be previewed & linked in 1 click
    anim_dirs = [scene_path.parent / "ANIMS", scene_path.parent]
    for adir in anim_dirs:
        if not adir.is_dir():
            continue
        for ap in sorted(adir.glob("*.ANIM.MBIN")):
            if ap.resolve().as_posix().lower() in seen_anim_files:
                continue
            try:
                adoc = read_mbin(ap, reg)
                cname = ap.name[: -len(".ANIM.MBIN")].upper()
                slug_prefix = scene_path.name.split(".")[0].upper() + "_"
                if cname.startswith(slug_prefix) and len(cname) > len(slug_prefix):
                    cname = cname[len(slug_prefix):]
                fc = int(adoc.data.get("FrameCount", 0))
                key = cname.upper()
                if key not in anim_metadata:
                    anim_clips.append((cname, fc))
                    anim_metadata[key] = adoc.data
                    try:
                        vpath = ap.resolve().relative_to(root_dir).as_posix()
                    except ValueError:
                        vpath = ap.name
                    anim_sources[key] = {
                        "name": cname,
                        "slot": "Unlinked",
                        "anim_type": "Loop",
                        "speed": 1.0,
                        "frame_count": fc,
                        "filename": vpath,
                        "abs_path": str(ap),
                        "linked": False,
                    }
            except Exception:
                pass

    if not any(i.severity == "ERROR" for i in issues):
        issues.append(ValidationIssue("OK", "PREFLIGHT_PASS", f"All {len(materials)} materials & DDS textures pass 1:1 NMS engine rules!"))

    return NMSSceneInspection(
        scene_path=scene_path,
        mod_root=root_dir,
        meshes=meshes,
        joints=joints,
        locators=locators,
        collisions=collisions,
        materials=materials,
        issues=issues,
        anim_clips=anim_clips,
        anim_metadata=anim_metadata,
        joint_inv_bind=joint_inv_bind,
        all_nodes=all_nodes,
        anim_sources=anim_sources,
    )


def evaluate_anim_pose(
    insp: NMSSceneInspection,
    anim_name: str,
    frame: int = 0,
) -> dict[str, tuple[Vec3, Quat]]:
    """Evaluate exact NMS `.ANIM.MBIN` (`cTkAnimMetadata`) bone world transforms (pos, quat) at `frame`."""
    meta = insp.anim_metadata.get(anim_name.upper())
    node_anim: dict[str, tuple[Optional[Vec3], Optional[Quat]]] = {}
    if meta is not None:
        fcount = max(1, int(meta.get("FrameCount", 1)))
        fidx = frame % fcount
        anim_frames = meta.get("AnimFrameData", [])
        still = meta.get("StillFrameData", {})
        cur_frame = anim_frames[fidx] if fidx < len(anim_frames) else {}
        a_trans = cur_frame.get("Translations", [])
        a_rots = cur_frame.get("Rotations", [])
        s_trans = still.get("Translations", [])
        s_rots = still.get("Rotations", [])

        def _extract_vec3(arr: list[Any], idx: int) -> Optional[Vec3]:
            if not arr or idx < 0:
                return None
            if isinstance(arr[0], dict):
                if idx < len(arr):
                    item = arr[idx]
                    return (float(item.get("X", 0.0)), float(item.get("Y", 0.0)), float(item.get("Z", 0.0)))
                return None
            if idx * 3 + 2 < len(arr):
                return (float(arr[idx * 3]), float(arr[idx * 3 + 1]), float(arr[idx * 3 + 2]))
            return None

        def _vec3_count(arr: list[Any]) -> int:
            if not arr:
                return 0
            return len(arr) if isinstance(arr[0], dict) else (len(arr) // 3)

        a_trans_count = _vec3_count(a_trans)

        for nd in meta.get("NodeData", []):
            nname = str(nd.get("Node", ""))
            ti = int(nd.get("TransIndex", -1))
            ri = int(nd.get("RotIndex", -1))
            t_val: Optional[Vec3] = None
            r_val: Optional[Quat] = None

            # NMS convention: index < anim count -> animated frame array; else index - anim_count in StillFrameData
            if ti >= 0:
                if ti < a_trans_count:
                    t_val = _extract_vec3(a_trans, ti)
                else:
                    t_val = _extract_vec3(s_trans, ti - a_trans_count)
            if ri >= 0:
                if ri * 3 + 2 < len(a_rots):
                    r_val = unpack_nms_anim_quat(int(a_rots[ri * 3]) & 0xFFFF, int(a_rots[ri * 3 + 1]) & 0xFFFF, int(a_rots[ri * 3 + 2]) & 0xFFFF)
                else:
                    sri = ri - (len(a_rots) // 3)
                    if 0 <= sri and sri * 3 + 2 < len(s_rots):
                        r_val = unpack_nms_anim_quat(int(s_rots[sri * 3]) & 0xFFFF, int(s_rots[sri * 3 + 1]) & 0xFFFF, int(s_rots[sri * 3 + 2]) & 0xFFFF)
            node_anim[nname] = (t_val, r_val)

    world_pose: dict[str, tuple[Vec3, Quat]] = {}
    eval_nodes = insp.all_nodes if getattr(insp, "all_nodes", None) else insp.joints
    for j in eval_nodes:
        pt, pq = world_pose.get(j.parent_name or "", ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
        at, aq = node_anim.get(j.name, (None, None))
        lt = at if at is not None else j.local_pos
        lq = aq if aq is not None else euler_deg_to_quat(*j.local_rot_deg)
        rt = _quat_rot(pq, lt)
        wp = (pt[0] + rt[0], pt[1] + rt[1], pt[2] + rt[2])
        wq = _quat_mul(pq, lq)
        world_pose[j.name] = (wp, wq)
    return world_pose


def _bone_world_row_mat(pos: Vec3, q: Quat) -> tuple[float, ...]:
    qx, qy, qz, qw = q
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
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


def bake_scene_animation_frames(
    insp: NMSSceneInspection,
    anim_name: str,
    max_frames: int = 120,
) -> tuple[list[list[float]], list[list[dict[str, Any]]], list[int], float]:
    """Bake vertex + joint positions for `anim_name` supporting LBS skinning, rigid bones, and node animation."""
    anim_key = anim_name.upper()
    meta = insp.anim_metadata.get(anim_key)
    if meta is None:
        return [], [], [], 30.0

    fcount = max(1, int(meta.get("FrameCount", 1)))
    sample_count = min(max(1, max_frames), fcount)
    sampled_indices = (
        [round(i * (fcount - 1) / max(1, sample_count - 1)) for i in range(sample_count)]
        if sample_count > 1
        else [0]
    )

    node_rest = evaluate_anim_pose(insp, "__REST__", 0)

    joint_by_idx: dict[int, str] = {
        j.joint_index: j.name for j in insp.joints if j.joint_index is not None and j.joint_index >= 0
    }
    inv_bind = getattr(insp, "joint_inv_bind", {}) or {}

    frames_out: list[list[float]] = []
    joint_frames_out: list[list[dict[str, Any]]] = []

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
            target_node = m.parent_bone if (m.parent_bone and m.parent_bone in pose) else (m.name if m.name in pose else None)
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
            elif target_node and target_node in pose and target_node in node_rest:
                rp, rq = node_rest[target_node]
                inv_rq = (-rq[0], -rq[1], -rq[2], rq[3])
                jp, jq = pose[target_node]
                delta_q = _quat_mul(jq, inv_rq)
                for wx, wy, wz in m.vertices:
                    rel = (wx - rp[0], wy - rp[1], wz - rp[2])
                    rx, ry, rz = _quat_rot(delta_q, rel)
                    frame_pos.extend((round(jp[0] + rx, 5), round(jp[1] + ry, 5), round(jp[2] + rz, 5)))
            else:
                for vx, vy, vz in m.vertices:
                    frame_pos.extend((round(vx, 5), round(vy, 5), round(vz, 5)))
        frames_out.append(frame_pos)

        jf_list: list[dict[str, Any]] = []
        for j in insp.joints:
            jp, _ = pose.get(j.name, (j.world_pos, (0.0, 0.0, 0.0, 1.0)))
            jf_list.append({
                "name": j.name,
                "parent": j.parent_name or "",
                "pos": [round(float(jp[0]), 4), round(float(jp[1]), 4), round(float(jp[2]), 4)],
            })
        joint_frames_out.append(jf_list)

    return frames_out, joint_frames_out, sampled_indices, 30.0


# ============================================================================
# 5. Software Z-Buffer Textured PBR Renderer (1:1 Compiled Binary Rasterizer)
# ============================================================================
def render_nms_viewport(
    insp: NMSSceneInspection,
    width: int = 460,
    height: int = 420,
    yaw_deg: float = -38.0,
    pitch_deg: float = 16.0,
    bg_rgb: tuple[int, int, int] = (18, 24, 36),
    show_gizmos: bool = False,
    anim_name: Optional[str] = None,
    anim_frame: int = 0,
    transparent_bg: bool = False,
) -> Image.Image:
    """Rasterize compiled NMS meshes with real decoded `.DDS` diffuse + normal + roughness/metallic PBR + `.ANIM.MBIN` pose."""
    all_v = [v for m in insp.meshes for v in m.vertices]
    if not all_v:
        return Image.new("RGBA" if transparent_bg else "RGB", (width, height), (0, 0, 0, 0) if transparent_bg else bg_rgb)

    pose: Optional[dict[str, tuple[Vec3, Quat]]] = None
    if anim_name and anim_name.upper() in insp.anim_metadata:
        pose = evaluate_anim_pose(insp, anim_name, anim_frame)

    xs = [v[0] for v in all_v]
    ys = [v[1] for v in all_v]
    zs = [v[2] for v in all_v]
    cx = (min(xs) + max(xs)) * 0.5
    cy = (min(ys) + max(ys)) * 0.5
    cz = (min(zs) + max(zs)) * 0.5
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 0.5)
    scale = (min(width, height) * 0.72) / span
    half_w = width * 0.5
    half_h = height * 0.54

    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    cyw, syw = math.cos(yaw), math.sin(yaw)
    cpt, spt = math.cos(pitch), math.sin(pitch)

    # Key light + cool sky fill + subtle warm rim (NMS planetary daylight look)
    l_key = _norm3((0.55, 0.72, 0.42))
    l_half = _norm3((l_key[0], l_key[1], l_key[2] + 1.0))

    def _proj(v: Vec3) -> tuple[float, float, float]:
        x, y, z = v[0] - cx, v[1] - cy, v[2] - cz
        # Yaw around Y then pitch around X
        x1 = x * cyw + z * syw
        z1 = -x * syw + z * cyw
        y2 = y * cpt - z1 * spt
        z2 = y * spt + z1 * cpt
        return (half_w + x1 * scale, half_h - y2 * scale, z2)

    def _rot_n(n: Vec3) -> Vec3:
        x1 = n[0] * cyw + n[2] * syw
        z1 = -n[0] * syw + n[2] * cyw
        y2 = n[1] * cpt - z1 * spt
        z2 = n[1] * spt + z1 * cpt
        return (x1, y2, z2)

    n_pix = width * height
    zbuf = [-1e9] * n_pix
    fb = bytearray(n_pix * 3)
    # Subtle vertical gradient sky backdrop
    br0, bg0, bb0 = bg_rgb
    for y in range(height):
        t = y / max(1, height - 1)
        rr = int(br0 * (1.15 - 0.35 * t))
        gg = int(bg0 * (1.15 - 0.35 * t))
        bb = int(bb0 * (1.20 - 0.30 * t))
        row = bytes((rr, gg, bb)) * width
        fb[y * width * 3 : (y + 1) * width * 3] = row

    # Rasterize every mesh using its real decoded .DDS textures & optional .ANIM.MBIN bone pose!
    for m in insp.meshes:
        mat = m.material
        diff_bytes = None
        dw = dh = 0
        mask_bytes = None
        mw = mh = 0
        norm_bytes = None
        nw = nh = 0
        base_r, base_g, base_b = (205, 205, 205)
        unlit = False
        if mat is not None:
            unlit = mat.unlit
            base_r = int(mat.base_rgba[0] * 255)
            base_g = int(mat.base_rgba[1] * 255)
            base_b = int(mat.base_rgba[2] * 255)
            if mat.diffuse is not None:
                dw, dh = mat.diffuse.image.size
                diff_bytes = mat.diffuse.image.tobytes()
            if mat.masks is not None:
                mw, mh = mat.masks.image.size
                mask_bytes = mat.masks.image.tobytes()
            if mat.normal is not None:
                nw, nh = mat.normal.image.size
                norm_bytes = mat.normal.image.tobytes()

        if pose is not None and m.parent_bone and m.parent_bone in pose and m.local_vertices:
            bp, bq = pose[m.parent_bone]
            w_verts = [
                (bp[0] + rv[0], bp[1] + rv[1], bp[2] + rv[2])
                for rv in (_quat_rot(bq, lv) for lv in m.local_vertices)
            ]
            w_norms = [_norm3(_quat_rot(bq, ln)) for ln in m.local_normals]
        else:
            w_verts = m.vertices
            w_norms = m.normals

        pverts = [_proj(v) for v in w_verts]
        pnorms = [_rot_n(n) for n in w_norms]
        uvs = m.uvs
        idxs = m.indices
        lkx, lky, lkz = l_key
        lhx, lhy, lhz = l_half

        for i in range(0, len(idxs), 3):
            i0, i1, i2 = idxs[i], idxs[i + 1], idxs[i + 2]
            x0, y0, z0 = pverts[i0]
            x1, y1, z1 = pverts[i1]
            x2, y2, z2 = pverts[i2]

            area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
            if area >= -0.05:  # Backface cull (screen Y is down, so CCW front faces have negative area)
                continue
            inv_area = 1.0 / area

            min_x = max(0, int(min(x0, x1, x2)))
            max_x = min(width - 1, int(max(x0, x1, x2)))
            min_y = max(0, int(min(y0, y1, y2)))
            max_y = min(height - 1, int(max(y0, y1, y2)))
            if min_x > max_x or min_y > max_y:
                continue

            u0, v0 = uvs[i0]
            u1, v1 = uvs[i1]
            u2, v2 = uvs[i2]

            # Triangle-average normal lighting (fast & crisp with per-pixel texture + roughness/metallic PBR)
            n0, n1, n2 = pnorms[i0], pnorms[i1], pnorms[i2]
            fnx = n0[0] + n1[0] + n2[0]
            fny = n0[1] + n1[1] + n2[1]
            fnz = n0[2] + n1[2] + n2[2]
            fnl = math.sqrt(fnx * fnx + fny * fny + fnz * fnz)
            if fnl > 1e-6:
                fnx /= fnl
                fny /= fnl
                fnz /= fnl
            else:
                fnx, fny, fnz = 0.0, 0.0, 1.0

            ndotl = max(0.0, fnx * lkx + fny * lky + fnz * lkz)
            ndoth = max(0.0, fnx * lhx + fny * lhy + fnz * lhz)
            sky_amb = 0.28 + 0.14 * max(0.0, fny)
            diff_term = 1.0 if unlit else (sky_amb + 0.78 * ndotl)

            for py in range(min_y, max_y + 1):
                pfy = py + 0.5
                row_off = py * width
                for px in range(min_x, max_x + 1):
                    pfx = px + 0.5
                    w0 = ((x1 - pfx) * (y2 - pfy) - (y1 - pfy) * (x2 - pfx)) * inv_area
                    if w0 < -1e-4:
                        continue
                    w1 = ((x2 - pfx) * (y0 - pfy) - (y2 - pfy) * (x0 - pfx)) * inv_area
                    if w1 < -1e-4:
                        continue
                    w2 = 1.0 - w0 - w1
                    if w2 < -1e-4:
                        continue

                    zz = w0 * z0 + w1 * z1 + w2 * z2
                    pidx = row_off + px
                    if zz <= zbuf[pidx]:
                        continue
                    zbuf[pidx] = zz

                    uu = (w0 * u0 + w1 * u1 + w2 * u2) % 1.0
                    vv = (w0 * v0 + w1 * v1 + w2 * v2) % 1.0
                    if diff_bytes is not None:
                        tx = int(uu * (dw - 1))
                        ty = int(vv * (dh - 1))
                        toff = (ty * dw + tx) * 3
                        tr = diff_bytes[toff]
                        tg = diff_bytes[toff + 1]
                        tb = diff_bytes[toff + 2]
                    else:
                        tr, tg, tb = base_r, base_g, base_b

                    px_diff = diff_term
                    spec_add = 0.0
                    if not unlit:
                        px_ndoth = ndoth
                        if norm_bytes is not None:
                            nx_i = int(uu * (nw - 1))
                            ny_i = int(vv * (nh - 1))
                            noff = (ny_i * nw + nx_i) * 3
                            # Subtle tangent-space normal relief perturbation from ATI2 (BC5) normal map
                            tx_n = (norm_bytes[noff] / 127.5 - 1.0) * 0.45
                            ty_n = (norm_bytes[noff + 1] / 127.5 - 1.0) * 0.45
                            pnx = fnx + tx_n
                            pny = fny + ty_n
                            pnz = fnz
                            pnl = math.sqrt(pnx * pnx + pny * pny + pnz * pnz)
                            if pnl > 1e-6:
                                pnx /= pnl
                                pny /= pnl
                                pnz /= pnl
                            p_ndotl = max(0.0, pnx * lkx + pny * lky + pnz * lkz)
                            px_ndoth = max(0.0, pnx * lhx + pny * lhy + pnz * lhz)
                            px_diff = sky_amb + 0.78 * p_ndotl
                        if mask_bytes is not None:
                            mx = int(uu * (mw - 1))
                            my = int(vv * (mh - 1))
                            moff = (my * mw + mx) * 3
                            rough = max(0.08, mask_bytes[moff] / 255.0)
                            metal = mask_bytes[moff + 1] / 255.0
                        else:
                            rough = 0.55
                            metal = 0.15
                        shininess = 4.0 + (1.0 - rough) * 44.0
                        spec_add = (0.18 + 0.55 * metal) * (px_ndoth ** shininess) * 255.0

                    rr = int(tr * px_diff + spec_add)
                    gg = int(tg * px_diff + spec_add)
                    bb = int(tb * px_diff + spec_add)
                    fb_o = pidx * 3
                    fb[fb_o] = 255 if rr > 255 else rr
                    fb[fb_o + 1] = 255 if gg > 255 else gg
                    fb[fb_o + 2] = 255 if bb > 255 else bb

    if transparent_bg:
        rgba = bytearray(n_pix * 4)
        for i in range(n_pix):
            if zbuf[i] > -1e8:
                o3 = i * 3
                o4 = i * 4
                rgba[o4] = fb[o3]
                rgba[o4 + 1] = fb[o3 + 1]
                rgba[o4 + 2] = fb[o3 + 2]
                rgba[o4 + 3] = 255
        img = Image.frombytes("RGBA", (width, height), bytes(rgba))
    else:
        img = Image.frombytes("RGB", (width, height), bytes(fb))
    if show_gizmos:
        draw = ImageDraw.Draw(img)
        # 1. NMS World Axes (+X Red Forward, +Y Green Up, +Z Blue Right)
        o2d = _proj((0.0, 0.0, 0.0))[:2]
        axis_len = span * 0.48
        for label, vec, col in [
            ("+X FWD", (axis_len, 0.0, 0.0), (255, 75, 75)),
            ("+Y UP", (0.0, axis_len, 0.0), (80, 240, 110)),
            ("+Z", (0.0, 0.0, axis_len), (90, 170, 255)),
        ]:
            e2d = _proj(vec)[:2]
            draw.line([o2d, e2d], fill=col, width=2)
            draw.text((e2d[0] + 3, e2d[1] - 6), label, fill=col)

        # 2. Collision box wireframe (cyan)
        for col_n in insp.collisions:
            cw = float(col_n.attrs.get("WIDTH", "0")) * 0.5
            ch = float(col_n.attrs.get("HEIGHT", "0")) * 0.5
            cd = float(col_n.attrs.get("DEPTH", "0")) * 0.5
            px, py, pz = col_n.world_pos
            corners = [
                _proj((px + sx * cw, py + sy * ch, pz + sz * cd))[:2]
                for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)
            ]
            for a, b in [(0,1),(2,3),(4,5),(6,7),(0,2),(1,3),(4,6),(5,7),(0,4),(1,5),(2,6),(3,7)]:
                draw.line([corners[a], corners[b]], fill=(60, 210, 235), width=1)

        # 3. JOINT Skeleton (gold bones + orange joints)
        jmap = {j.name: _proj(j.world_pos)[:2] for j in insp.joints}
        for j in insp.joints:
            if j.parent_name and j.parent_name in jmap:
                draw.line([jmap[j.parent_name], jmap[j.name]], fill=(255, 220, 60), width=2)
            jx, jy = jmap[j.name]
            draw.ellipse([jx - 4, jy - 4, jx + 4, jy + 4], fill=(255, 110, 40), outline=(255, 255, 255))

        # 4. BARRELEND muzzles (bright yellow +X fire rays) & LASER locators (magenta)
        for loc in insp.locators:
            un = loc.name.upper()
            lp = _proj(loc.world_pos)[:2]
            if un.startswith("BARRELEND"):
                tip = _proj((loc.world_pos[0] + span * 0.25, loc.world_pos[1], loc.world_pos[2]))[:2]
                draw.line([lp, tip], fill=(255, 240, 60), width=2)
                draw.ellipse([lp[0] - 3, lp[1] - 3, lp[0] + 3, lp[1] + 3], fill=(255, 255, 80))
            elif un.startswith("LASER"):
                ray = _rot_xyz((0.0, 0.0, span * 0.35), math.radians(loc.rot_deg[0]), math.radians(loc.rot_deg[1]), math.radians(loc.rot_deg[2]))
                tip = _proj((loc.world_pos[0] + ray[0], loc.world_pos[1] + ray[1], loc.world_pos[2] + ray[2]))[:2]
                draw.line([lp, tip], fill=(255, 70, 220), width=2)
                draw.ellipse([lp[0] - 3, lp[1] - 3, lp[0] + 3, lp[1] + 3], fill=(255, 90, 240))

    return img


def render_nms_inspection_sheet(
    insp: NMSSceneInspection,
    out_png: Path | str,
    *,
    anim_name: Optional[str] = None,
    anim_frame: int = 0,
) -> Path:
    """Render a 4-panel 1:1 NMS In-Engine Binary Inspection Sheet (Front 3/4, Rear 3/4, Rig/Axes, DDS+Report)."""
    pw, ph = 460, 400
    pad = 12
    W = pw * 2 + pad * 3
    H = ph * 2 + pad * 3 + 38
    canvas = Image.new("RGB", (W, H), (10, 14, 22))
    draw = ImageDraw.Draw(canvas)

    status_txt = "PREFLIGHT PASS (1:1 NMS ENGINE READY)" if insp.passed else "PREFLIGHT FAILED (FIX ERRORS BEFORE PLAY)"
    status_col = (70, 235, 130) if insp.passed else (255, 80, 80)
    draw.text(
        (pad, 10),
        f"ORION NMS 1:1 BINARY PREVIEW  |  {insp.scene_path.name}  |  {insp.total_verts} verts / {insp.total_tris} tris / {len(insp.joints)} joints",
        fill=(230, 240, 255),
    )
    draw.text((W - 320, 10), status_txt, fill=status_col)

    panels = [
        ("1. FRONT-RIGHT 3/4 (COMPILED .DDS PBR)", -38.0, 16.0, False, (pad, 38 + pad)),
        ("2. REAR-LEFT 3/4 (COMPILED .DDS PBR)", 142.0, 16.0, False, (pad * 2 + pw, 38 + pad)),
        ("3. RIG + AXES (+X FWD) + MUZZLES + COLLISION", -15.0, 10.0, True, (pad, 38 + pad * 2 + ph)),
    ]
    for title, yaw, pitch, giz, (x0, y0) in panels:
        vp = render_nms_viewport(
            insp,
            width=pw,
            height=ph - 26,
            yaw_deg=yaw,
            pitch_deg=pitch,
            show_gizmos=giz,
            anim_name=anim_name,
            anim_frame=anim_frame,
        )
        canvas.paste(vp, (x0, y0))
        draw.rectangle([x0, y0, x0 + pw - 1, y0 + ph - 1], outline=(55, 95, 145), width=1)
        draw.rectangle([x0 + 1, y0 + ph - 25, x0 + pw - 2, y0 + ph - 2], fill=(16, 22, 34))
        draw.text((x0 + 10, y0 + ph - 20), title, fill=(210, 230, 255))

    # Panel 4: Decoded .DDS Texture Thumbnails + Validation Report
    x4, y4 = pad * 2 + pw, 38 + pad * 2 + ph
    draw.rectangle([x4, y4, x4 + pw - 1, y4 + ph - 1], fill=(16, 22, 34), outline=(55, 95, 145), width=1)
    draw.text((x4 + 10, y4 + 8), "4. DECODED .DDS TEXTURES & PREFLIGHT AUDIT", fill=(210, 230, 255))

    seen_dds: dict[str, tuple[str, DecodedDDS]] = {}
    for mat in insp.materials.values():
        for tag, dec in (("DIFF", mat.diffuse), ("NORM", mat.normal), ("MASK", mat.masks)):
            if dec is not None and str(dec.path) not in seen_dds:
                seen_dds[str(dec.path)] = (tag, dec)

    thumb_sz = 68
    tx, ty = x4 + 10, y4 + 28
    for i, (_p, (tag, dec)) in enumerate(list(seen_dds.items())[:6]):
        col_i = i % 6
        px = tx + col_i * (thumb_sz + 5)
        thumb = dec.image.resize((thumb_sz, thumb_sz), Image.Resampling.LANCZOS)
        canvas.paste(thumb, (px, ty))
        draw.rectangle([px, ty, px + thumb_sz - 1, ty + thumb_sz - 1], outline=(90, 140, 195), width=1)
        draw.text((px + 2, ty + thumb_sz + 2), f"{tag}:{dec.fourcc}", fill=(180, 215, 255))

    # Print validation checklist
    ly = ty + thumb_sz + 24
    for iss in insp.issues[:14]:
        col = (80, 235, 140) if iss.severity == "OK" else ((255, 200, 70) if iss.severity == "WARN" else (255, 85, 85))
        line = f"[{iss.severity}] {iss.code}: {iss.message}"
        if len(line) > 66:
            line = line[:63] + "..."
        draw.text((x4 + 10, ly), line, fill=col)
        ly += 16

    if insp.anim_clips and ly < y4 + ph - 20:
        anim_str = ", ".join(f"{n}({f}f)" for n, f in insp.anim_clips)
        draw.text((x4 + 10, ly + 4), f"[ANIM] {anim_str}", fill=(160, 220, 255))

    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def render_nms_anim_gif(
    insp: NMSSceneInspection,
    out_gif: Path | str,
    *,
    anim_name: str = "IDLE",
    num_frames: int = 12,
    width: int = 384,
    height: int = 352,
    yaw_deg: float = -38.0,
    pitch_deg: float = 16.0,
    duration_ms: int = 110,
) -> Path:
    """Render a looping animated `.GIF` evaluating the real compiled `.ANIM.MBIN` bone keyframes."""
    meta = insp.anim_metadata.get(anim_name.upper())
    total_f = max(1, int(meta.get("FrameCount", 1))) if meta else 1
    frames: list[Image.Image] = []
    for k in range(max(1, num_frames)):
        fidx = int(round(k * total_f / max(1, num_frames))) % total_f
        img = render_nms_viewport(
            insp,
            width=width,
            height=height,
            yaw_deg=yaw_deg,
            pitch_deg=pitch_deg,
            show_gizmos=False,
            anim_name=anim_name,
            anim_frame=fidx,
        )
        draw = ImageDraw.Draw(img)
        draw.text((8, 8), f"{insp.scene_path.stem} | {anim_name.upper()} frame {fidx}/{total_f}", fill=(220, 240, 255))
        frames.append(img)

    out = Path(out_gif)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=duration_ms, loop=0)
    return out


def render_nms_icon_dds(
    insp: NMSSceneInspection,
    out_dds: Path | str,
    *,
    size: int = 256,
    yaw_deg: float = -36.0,
    pitch_deg: float = 16.0,
) -> Path:
    """Render a crisp transparent-background 256x256 NMS Build Menu `.DDS` icon from compiled PBR binaries (no backdrop circle)."""
    hi = render_nms_viewport(
        insp,
        width=size * 2,
        height=size * 2,
        yaw_deg=yaw_deg,
        pitch_deg=pitch_deg,
        show_gizmos=False,
        transparent_bg=True,
    )
    # Trim excess transparent margin & center cleanly with subtle padding so the model fills the icon nicely
    bbox = hi.getbbox()
    if bbox is not None:
        cropped = hi.crop(bbox)
        cw, ch = cropped.size
        pad = int(max(cw, ch) * 0.08)
        sq = max(cw, ch) + pad * 2
        framed = Image.new("RGBA", (sq, sq), (0, 0, 0, 0))
        framed.alpha_composite(cropped, ((sq - cw) // 2, (sq - ch) // 2))
        icon = framed.resize((size, size), Image.Resampling.LANCZOS)
    else:
        icon = hi.resize((size, size), Image.Resampling.LANCZOS)
    return save_image_as_dds(icon, out_dds)

