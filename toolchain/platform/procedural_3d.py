"""Procedural 3D Modeler, Bone Rigging, DDS Icon Generator & Native NMS Geometry Compiler.

Builds detailed, multi-material, bone-rigged 3D models purely in Python:
  - R2-D2 Astromech Droid (`SW_R2_DROID`)
  - B1 Battle Droid (`SW_B1_DROID`)
  - Grogu in Floating Hover-Pram (`SW_GROGU_PET`)

Compiles 100% NMS-v5.x-compliant `.GEOMETRY.MBIN.PC` + `.GEOMETRY.DATA.MBIN.PC`
(with EXACT byte offsets `VertexDataOffset`/`VertexPositionDataOffset` verified
against the serialized `.DATA` file, `SemanticID=11` packed tangent-frame normals,
`JointBindings` / `JOINT` bone hierarchy, and all 6 standard `Uniforms_Float`),
plus `.SCENE.MBIN`, `.ENTITY.MBIN`, `.MATERIAL.MBIN`, `.OBJ`/`.MTL`, real
uncompressed BGRA8 `.DDS` 3D card icons for the Build Menu, and multi-angle 3D
inspection renders.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - optional for headless geometry/MBIN inspection
    Image = ImageDraw = None  # type: ignore[assignment]

from toolchain.platform.shader_lab import MaterialBuilder
from toolchain.mbin import (
    MBINDocument,
    MBINHeader,
    SchemaRegistry,
    write_mbin,
    write_mbin_bytes,
)
from toolchain.mbin.types import MBIN_MAGIC_GEOMETRY, MBIN_MAGIC_V3300

Vec3 = tuple[float, float, float]


def _rot_xyz(v: Vec3, rx: float, ry: float, rz: float) -> Vec3:
    x, y, z = v
    if rx:
        c, s = math.cos(rx), math.sin(rx)
        y, z = y * c - z * s, y * s + z * c
    if ry:
        c, s = math.cos(ry), math.sin(ry)
        x, z = x * c + z * s, -x * s + z * c
    if rz:
        c, s = math.cos(rz), math.sin(rz)
        x, y = x * c - y * s, x * s + y * c
    return (x, y, z)


def _norm3(v: Vec3) -> Vec3:
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if l < 1e-8:
        return (0.0, 1.0, 0.0)
    return (v[0] / l, v[1] / l, v[2] / l)


def _nms_jenkins_hash(name: str) -> int:
    """Exact No Man's Sky Jenkins one-at-a-time 32-bit hash (verified bit-exact on vanilla FLAGPOLE)."""
    h = 0
    for b in name.upper().encode("utf-8"):
        h = (h + b) & 0xFFFFFFFF
        h = (h + ((h << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h ^= (h >> 6)
    h = (h + ((h << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h ^= (h >> 11)
    h = (h + ((h << 15) & 0xFFFFFFFF)) & 0xFFFFFFFF
    return h


def _pack_nms_octa_tangent_u32(nx: float, ny: float, nz: float) -> int:
    """Pack unit normal (nx, ny, nz) into NMS v5.x SemanticID=11 uint32 octahedral tangent frame."""
    nx, ny, nz = _norm3((nx, ny, nz))
    l1 = abs(nx) + abs(ny) + abs(nz)
    ox = nx / max(l1, 1e-6)
    oy = ny / max(l1, 1e-6)
    if nz < 0.0:
        ox_new = (1.0 - abs(oy)) * (1.0 if ox >= 0.0 else -1.0)
        oy_new = (1.0 - abs(ox)) * (1.0 if oy >= 0.0 else -1.0)
        ox, oy = ox_new, oy_new
    # Quantize octahedral (ox, oy) from [-1, 1] -> [0, 1023] (10 bits each) + tangent angle 10 bits + sign bit
    ux = max(0, min(1023, int(round((ox * 0.5 + 0.5) * 1023.0))))
    uy = max(0, min(1023, int(round((oy * 0.5 + 0.5) * 1023.0))))
    ut = 512  # neutral tangent angle
    return (ux & 0x3FF) | ((uy & 0x3FF) << 10) | ((ut & 0x3FF) << 20) | (1 << 30)


@dataclass
class BoneSpec:
    name: str
    parent: Optional[str] = None
    pos: Vec3 = (0.0, 0.0, 0.0)
    rot_deg: Vec3 = (0.0, 0.0, 0.0)


@dataclass
class SubMesh:
    name: str
    color_rgba: tuple[float, float, float, float]
    emissive: bool = False
    parent_bone: Optional[str] = None
    material_name: Optional[str] = None
    vertices: list[Vec3] = field(default_factory=list)
    normals: list[Vec3] = field(default_factory=list)
    uvs: list[tuple[float, float]] = field(default_factory=list)
    indices: list[int] = field(default_factory=list)

    def add_mesh(
        self,
        verts: list[Vec3],
        norms: list[Vec3],
        uvs: list[tuple[float, float]],
        tris: list[tuple[int, int, int]],
    ) -> None:
        base = len(self.vertices)
        self.vertices.extend(verts)
        self.normals.extend(norms)
        self.uvs.extend(uvs)
        for a, b, c in tris:
            self.indices.extend((base + a, base + b, base + c))

    def add_box(
        self,
        center: Vec3,
        size: Vec3,
        rot_deg: Vec3 = (0.0, 0.0, 0.0),
    ) -> None:
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        rx, ry, rz = map(math.radians, rot_deg)
        faces = [
            ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
            ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
            ((1, 0, 0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)]),
            ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
            ((0, 1, 0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]),
            ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
        ]
        verts: list[Vec3] = []
        norms: list[Vec3] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []
        for n, pts in faces:
            base = len(verts)
            rn = _norm3(_rot_xyz(n, rx, ry, rz))
            for p, uv in zip(pts, ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))):
                rp = _rot_xyz(p, rx, ry, rz)
                verts.append((rp[0] + center[0], rp[1] + center[1], rp[2] + center[2]))
                norms.append(rn)
                uvs.append(uv)
            tris.append((base, base + 1, base + 2))
            tris.append((base, base + 2, base + 3))
        self.add_mesh(verts, norms, uvs, tris)

    def add_cylinder(
        self,
        center: Vec3,
        r_bot: float,
        r_top: float,
        height: float,
        segs: int = 24,
        rot_deg: Vec3 = (0.0, 0.0, 0.0),
        caps: bool = True,
    ) -> None:
        rx, ry, rz = map(math.radians, rot_deg)
        hh = height * 0.5
        verts: list[Vec3] = []
        norms: list[Vec3] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []

        slope = (r_bot - r_top) / max(height, 1e-4)
        for i in range(segs + 1):
            ang = 2.0 * math.pi * i / segs
            ca, sa = math.cos(ang), math.sin(ang)
            n = _norm3(_rot_xyz((ca, slope, sa), rx, ry, rz))
            pb = _rot_xyz((r_bot * ca, -hh, r_bot * sa), rx, ry, rz)
            pt = _rot_xyz((r_top * ca, hh, r_top * sa), rx, ry, rz)
            verts.append((pb[0] + center[0], pb[1] + center[1], pb[2] + center[2]))
            norms.append(n)
            uvs.append((i / segs, 0.0))
            verts.append((pt[0] + center[0], pt[1] + center[1], pt[2] + center[2]))
            norms.append(n)
            uvs.append((i / segs, 1.0))

        for i in range(segs):
            b0, t0 = i * 2, i * 2 + 1
            b1, t1 = b0 + 2, t0 + 2
            tris.append((b0, t1, b1))
            tris.append((b0, t0, t1))

        if caps:
            if r_top > 1e-4:
                tc_idx = len(verts)
                tn = _norm3(_rot_xyz((0.0, 1.0, 0.0), rx, ry, rz))
                tp = _rot_xyz((0.0, hh, 0.0), rx, ry, rz)
                verts.append((tp[0] + center[0], tp[1] + center[1], tp[2] + center[2]))
                norms.append(tn)
                uvs.append((0.5, 0.5))
                ring_start = len(verts)
                for i in range(segs):
                    ang = 2.0 * math.pi * i / segs
                    p = _rot_xyz((r_top * math.cos(ang), hh, r_top * math.sin(ang)), rx, ry, rz)
                    verts.append((p[0] + center[0], p[1] + center[1], p[2] + center[2]))
                    norms.append(tn)
                    uvs.append((0.5 + 0.5 * math.cos(ang), 0.5 + 0.5 * math.sin(ang)))
                for i in range(segs):
                    tris.append((tc_idx, ring_start + (i + 1) % segs, ring_start + i))
            if r_bot > 1e-4:
                bc_idx = len(verts)
                bn = _norm3(_rot_xyz((0.0, -1.0, 0.0), rx, ry, rz))
                bp = _rot_xyz((0.0, -hh, 0.0), rx, ry, rz)
                verts.append((bp[0] + center[0], bp[1] + center[1], bp[2] + center[2]))
                norms.append(bn)
                uvs.append((0.5, 0.5))
                ring_start = len(verts)
                for i in range(segs):
                    ang = 2.0 * math.pi * i / segs
                    p = _rot_xyz((r_bot * math.cos(ang), -hh, r_bot * math.sin(ang)), rx, ry, rz)
                    verts.append((p[0] + center[0], p[1] + center[1], p[2] + center[2]))
                    norms.append(bn)
                    uvs.append((0.5 + 0.5 * math.cos(ang), 0.5 + 0.5 * math.sin(ang)))
                for i in range(segs):
                    tris.append((bc_idx, ring_start + i, ring_start + (i + 1) % segs))

        self.add_mesh(verts, norms, uvs, tris)

    def add_sphere(
        self,
        center: Vec3,
        radii: Vec3,
        rings: int = 14,
        segs: int = 24,
        rot_deg: Vec3 = (0.0, 0.0, 0.0),
        hemi: Optional[str] = None,
    ) -> None:
        rx, ry, rz = map(math.radians, rot_deg)
        rad_x, rad_y, rad_z = radii
        phi_min, phi_max = -math.pi * 0.5, math.pi * 0.5
        if hemi == "top":
            phi_min, phi_max = 0.0, math.pi * 0.5
        elif hemi == "bottom":
            phi_min, phi_max = -math.pi * 0.5, 0.0

        verts: list[Vec3] = []
        norms: list[Vec3] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []

        for r in range(rings + 1):
            v_frac = r / rings
            phi = phi_min + (phi_max - phi_min) * v_frac
            cp, sp = math.cos(phi), math.sin(phi)
            for s in range(segs + 1):
                u_frac = s / segs
                th = 2.0 * math.pi * u_frac
                ct, st = math.cos(th), math.sin(th)
                lx, ly, lz = rad_x * cp * ct, rad_y * sp, rad_z * cp * st
                nx, ny, nz = cp * ct / max(rad_x, 1e-4), sp / max(rad_y, 1e-4), cp * st / max(rad_z, 1e-4)
                rp = _rot_xyz((lx, ly, lz), rx, ry, rz)
                rn = _norm3(_rot_xyz((nx, ny, nz), rx, ry, rz))
                verts.append((rp[0] + center[0], rp[1] + center[1], rp[2] + center[2]))
                norms.append(rn)
                uvs.append((u_frac, v_frac))

        stride = segs + 1
        for r in range(rings):
            for s in range(segs):
                a = r * stride + s
                b = a + 1
                c = (r + 1) * stride + s
                d = c + 1
                tris.append((a, d, b))
                tris.append((a, c, d))

        self.add_mesh(verts, norms, uvs, tris)

    def aabb(self) -> tuple[Vec3, Vec3]:
        if not self.vertices:
            return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        xs = [v[0] for v in self.vertices]
        ys = [v[1] for v in self.vertices]
        zs = [v[2] for v in self.vertices]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


@dataclass
class ProceduralModel:
    name: str
    bones: list[BoneSpec] = field(default_factory=list)
    submeshes: dict[str, SubMesh] = field(default_factory=dict)

    def add_bone(self, name: str, parent: Optional[str] = None, pos: Vec3 = (0.0, 0.0, 0.0), rot_deg: Vec3 = (0.0, 0.0, 0.0)) -> None:
        self.bones.append(BoneSpec(name=name, parent=parent, pos=pos, rot_deg=rot_deg))

    def part(
        self,
        name: str,
        rgba: tuple[float, float, float, float],
        emissive: bool = False,
        parent_bone: Optional[str] = None,
        material_name: Optional[str] = None,
    ) -> SubMesh:
        if name not in self.submeshes:
            self.submeshes[name] = SubMesh(
                name=name,
                color_rgba=rgba,
                emissive=emissive,
                parent_bone=parent_bone,
                material_name=material_name,
            )
        elif material_name and not self.submeshes[name].material_name:
            self.submeshes[name].material_name = material_name
        return self.submeshes[name]


# ============================================================================
# 1. Astromech Droid (Rigged with 5 Bones: Root, DomeHead, L/R Legs, CenterFoot)
# ============================================================================
def build_astromech_droid_model() -> ProceduralModel:
    m = ProceduralModel("SAMPLE_ASTROMECH_DROID")
    m.add_bone("ROOT_JNT", None, (0.0, 0.0, 0.0))
    m.add_bone("BODY_JNT", "ROOT_JNT", (0.0, 0.56, 0.0))
    m.add_bone("DOME_HEAD_JNT", "BODY_JNT", (0.0, 0.28, 0.0))
    m.add_bone("LEFT_LEG_JNT", "BODY_JNT", (-0.31, 0.16, 0.0))
    m.add_bone("RIGHT_LEG_JNT", "BODY_JNT", (0.31, 0.16, 0.0))

    white = m.part("HULL_WHITE", (0.94, 0.95, 0.98, 1.0), parent_bone="BODY_JNT")
    blue = m.part("PANEL_BLUE", (0.10, 0.30, 0.80, 1.0), parent_bone="BODY_JNT")
    dome_blue = m.part("DOME_BLUE", (0.10, 0.30, 0.80, 1.0), parent_bone="DOME_HEAD_JNT")
    silver = m.part("DOME_SILVER", (0.78, 0.82, 0.88, 1.0), parent_bone="DOME_HEAD_JNT")
    dark = m.part("EYE_DARK", (0.05, 0.06, 0.09, 1.0), parent_bone="DOME_HEAD_JNT")
    foot_dark = m.part("FOOT_DARK", (0.05, 0.06, 0.09, 1.0), parent_bone="BODY_JNT")
    glow = m.part("GLOW_CYAN", (0.15, 0.82, 1.0, 1.0), emissive=True, parent_bone="DOME_HEAD_JNT")

    white.add_cylinder((0.0, 0.56, 0.0), 0.27, 0.27, 0.56, segs=28)
    white.add_cylinder((0.0, 0.25, 0.0), 0.22, 0.26, 0.07, segs=28)

    # Front chest vents & blue detail panels
    blue.add_box((0.0, 0.72, 0.265), (0.19, 0.045, 0.03))
    blue.add_box((0.0, 0.65, 0.265), (0.19, 0.045, 0.03))
    blue.add_box((-0.14, 0.50, 0.24), (0.045, 0.22, 0.04), rot_deg=(0, -25, 0))
    blue.add_box((0.14, 0.50, 0.24), (0.045, 0.22, 0.04), rot_deg=(0, 25, 0))
    blue.add_box((0.0, 0.44, 0.268), (0.09, 0.16, 0.025))
    # Back utility panel
    blue.add_box((0.0, 0.56, -0.265), (0.20, 0.28, 0.025))

    # Silver hemisphere dome head + top periscope/radar dish (parented to DOME_HEAD_JNT!)
    silver.add_sphere((0.0, 0.84, 0.0), (0.27, 0.27, 0.27), rings=16, segs=28, hemi="top")
    dome_blue.add_cylinder((0.0, 0.86, 0.0), 0.275, 0.271, 0.055, segs=28, caps=False)
    dome_blue.add_box((0.0, 0.99, 0.21), (0.14, 0.11, 0.06), rot_deg=(-22, 0, 0))
    dark.add_sphere((0.0, 0.99, 0.248), (0.046, 0.046, 0.036), rings=10, segs=14)
    glow.add_sphere((0.12, 0.92, 0.248), (0.028, 0.028, 0.028), rings=8, segs=12)
    glow.add_sphere((-0.11, 0.93, 0.248), (0.022, 0.022, 0.022), rings=8, segs=12)

    for side in (-1.0, 1.0):
        sx = side * 0.31
        white.add_box((sx, 0.72, 0.0), (0.09, 0.16, 0.15))
        white.add_box((sx, 0.42, 0.0), (0.075, 0.48, 0.12))
        blue.add_box((sx + side * 0.04, 0.44, 0.0), (0.015, 0.36, 0.05))
        white.add_box((sx, 0.09, 0.02), (0.12, 0.14, 0.24))
        white.add_cylinder((sx, 0.18, 0.0), 0.045, 0.045, 0.12, segs=14, rot_deg=(0, 0, 90))
        foot_dark.add_box((sx, 0.02, 0.02), (0.13, 0.04, 0.26))

    white.add_box((0.0, 0.16, 0.14), (0.08, 0.18, 0.08), rot_deg=(20, 0, 0))
    white.add_box((0.0, 0.06, 0.19), (0.13, 0.10, 0.18))
    foot_dark.add_box((0.0, 0.015, 0.19), (0.14, 0.03, 0.20))
    return m


# ============================================================================
# 2. Biped Security Droid (Rigged with 7 Bones: Root, Pelvis, Spine, Head, L/R Arms, Blaster)
# ============================================================================
def build_biped_security_droid_model() -> ProceduralModel:
    m = ProceduralModel("SAMPLE_SECURITY_DROID")
    m.add_bone("ROOT_JNT", None, (0.0, 0.0, 0.0))
    m.add_bone("PELVIS_JNT", "ROOT_JNT", (0.0, 0.98, 0.0))
    m.add_bone("SPINE_JNT", "PELVIS_JNT", (0.0, 0.36, 0.0))
    m.add_bone("HEAD_JNT", "SPINE_JNT", (0.0, 0.36, 0.02))
    m.add_bone("LEFT_ARM_JNT", "SPINE_JNT", (-0.22, 0.09, 0.02))
    m.add_bone("RIGHT_ARM_JNT", "SPINE_JNT", (0.22, 0.09, 0.02))
    m.add_bone("BLASTER_MUZZLE_JNT", "RIGHT_ARM_JNT", (-0.18, -0.23, 0.80))

    legs_tan = m.part("LEGS_TAN", (0.80, 0.70, 0.54, 1.0), parent_bone="ROOT_JNT")
    legs_dark = m.part("LEGS_DARK", (0.14, 0.13, 0.13, 1.0), parent_bone="ROOT_JNT")
    tan = m.part("ARMOR_TAN", (0.80, 0.70, 0.54, 1.0), parent_bone="SPINE_JNT")
    dark = m.part("JOINT_DARK", (0.14, 0.13, 0.13, 1.0), parent_bone="SPINE_JNT")
    head_tan = m.part("HEAD_TAN", (0.80, 0.70, 0.54, 1.0), parent_bone="HEAD_JNT")
    gun = m.part("BLASTER_METAL", (0.20, 0.22, 0.26, 1.0), parent_bone="RIGHT_ARM_JNT")
    red = m.part("OPTIC_RED", (1.0, 0.12, 0.08, 1.0), emissive=True, parent_bone="HEAD_JNT")

    for side in (-1.0, 1.0):
        lx = side * 0.14
        legs_tan.add_box((lx, 0.035, 0.06), (0.10, 0.06, 0.24))
        legs_dark.add_sphere((lx, 0.08, 0.0), (0.04, 0.04, 0.04), 8, 12)
        legs_tan.add_cylinder((lx, 0.30, -0.01), 0.04, 0.048, 0.42, 16)
        legs_dark.add_sphere((lx, 0.52, 0.01), (0.048, 0.048, 0.048), 8, 12)
        legs_tan.add_cylinder((lx, 0.74, 0.0), 0.046, 0.055, 0.42, 16)
        legs_dark.add_sphere((lx, 0.96, 0.0), (0.055, 0.055, 0.055), 8, 12)

    legs_tan.add_box((0.0, 0.98, 0.0), (0.28, 0.10, 0.14))
    legs_dark.add_cylinder((0.0, 1.12, 0.0), 0.042, 0.048, 0.22, 14)

    tan.add_box((0.0, 1.34, 0.02), (0.34, 0.28, 0.18))
    tan.add_box((0.0, 1.36, -0.14), (0.22, 0.34, 0.14))
    dark.add_cylinder((-0.07, 1.66, -0.16), 0.009, 0.005, 0.36, 8)
    dark.add_cylinder((0.07, 1.72, -0.16), 0.009, 0.005, 0.48, 8)

    dark.add_cylinder((0.0, 1.56, 0.02), 0.032, 0.028, 0.18, 12, rot_deg=(12, 0, 0))
    head_tan.add_sphere((0.0, 1.70, 0.01), (0.085, 0.08, 0.11), 12, 18)
    head_tan.add_box((0.0, 1.66, 0.13), (0.085, 0.065, 0.20), rot_deg=(24, 0, 0))
    head_tan.add_box((0.0, 1.61, 0.22), (0.075, 0.055, 0.07), rot_deg=(24, 0, 0))
    red.add_sphere((-0.042, 1.69, 0.105), (0.018, 0.014, 0.016), 8, 12)
    red.add_sphere((0.042, 1.69, 0.105), (0.018, 0.014, 0.016), 8, 12)

    for side in (-1.0, 1.0):
        ax = side * 0.22
        dark.add_sphere((ax, 1.43, 0.02), (0.05, 0.05, 0.05), 8, 12)
        tan.add_cylinder((ax, 1.27, 0.07), 0.032, 0.036, 0.30, 14, rot_deg=(-20, 0, 0))
        dark.add_sphere((ax * 0.88, 1.14, 0.15), (0.038, 0.038, 0.038), 8, 12)
        tan.add_cylinder((side * 0.11, 1.15, 0.29), 0.028, 0.032, 0.28, 14, rot_deg=(85, -side * 25, 0))

    gun.add_box((0.04, 1.18, 0.42), (0.055, 0.09, 0.38))
    gun.add_cylinder((0.04, 1.20, 0.68), 0.022, 0.018, 0.28, 14, rot_deg=(90, 0, 0))
    gun.add_cylinder((0.04, 1.26, 0.44), 0.018, 0.018, 0.16, 12, rot_deg=(90, 0, 0))
    gun.add_sphere((0.04, 1.20, 0.82), (0.020, 0.020, 0.020), 8, 12)
    return m


# ============================================================================
# 3. Floating Hover-Pram Companion (Rigged with 5 Bones: Root, HoverPram, Head, L/R Ears)
# ============================================================================
def build_hover_pram_companion_model() -> ProceduralModel:
    m = ProceduralModel("SAMPLE_HOVER_PRAM")
    m.add_bone("ROOT_JNT", None, (0.0, 0.0, 0.0))
    m.add_bone("HOVER_PRAM_JNT", "ROOT_JNT", (0.0, 0.72, 0.0))
    m.add_bone("GROGU_HEAD_JNT", "HOVER_PRAM_JNT", (0.0, 0.28, 0.05))
    m.add_bone("LEFT_EAR_JNT", "GROGU_HEAD_JNT", (-0.11, 0.01, -0.02))
    m.add_bone("RIGHT_EAR_JNT", "GROGU_HEAD_JNT", (0.11, 0.01, -0.02))

    pram_white = m.part("PRAM_WHITE", (0.88, 0.90, 0.93, 1.0), parent_bone="HOVER_PRAM_JNT")
    pram_dark = m.part("PRAM_DARK", (0.16, 0.18, 0.22, 1.0), parent_bone="HOVER_PRAM_JNT")
    green = m.part("SKIN_GREEN", (0.42, 0.68, 0.32, 1.0), parent_bone="GROGU_HEAD_JNT")
    robe = m.part("ROBE_TAN", (0.70, 0.60, 0.46, 1.0), parent_bone="HOVER_PRAM_JNT")
    eye = m.part("EYE_GLOSS", (0.03, 0.03, 0.04, 1.0), parent_bone="GROGU_HEAD_JNT")
    glow = m.part("HOVER_GLOW", (0.20, 0.95, 0.55, 1.0), emissive=True, parent_bone="HOVER_PRAM_JNT")

    pram_white.add_sphere((0.0, 0.72, 0.0), (0.36, 0.28, 0.36), rings=14, segs=28, hemi="bottom")
    pram_white.add_sphere((0.0, 0.78, -0.04), (0.35, 0.34, 0.32), rings=14, segs=28, rot_deg=(-55, 0, 0), hemi="top")
    pram_dark.add_cylinder((0.0, 0.72, 0.0), 0.34, 0.34, 0.04, segs=28)
    pram_dark.add_cylinder((0.0, 0.44, 0.0), 0.16, 0.20, 0.06, segs=22)
    glow.add_cylinder((0.0, 0.40, 0.0), 0.13, 0.15, 0.025, segs=22)
    glow.add_cylinder((0.0, 0.04, 0.0), 0.22, 0.18, 0.02, segs=22)

    robe.add_cylinder((0.0, 0.80, 0.04), 0.15, 0.12, 0.18, segs=20)
    robe.add_cylinder((0.0, 0.88, 0.04), 0.145, 0.135, 0.06, segs=20)

    green.add_sphere((0.0, 1.00, 0.05), (0.115, 0.095, 0.105), rings=14, segs=22)
    for side in (-1.0, 1.0):
        green.add_cylinder(
            (side * 0.21, 1.01, 0.03),
            r_bot=0.052,
            r_top=0.008,
            height=0.26,
            segs=14,
            rot_deg=(0, side * 10, -side * 82),
        )
        green.add_sphere((side * 0.12, 0.76, 0.26), (0.032, 0.024, 0.032), 8, 12)

    eye.add_sphere((-0.045, 1.01, 0.142), (0.028, 0.028, 0.020), 10, 14)
    eye.add_sphere((0.045, 1.01, 0.142), (0.028, 0.028, 0.020), 10, 14)
    return m


# ============================================================================
# Real Uncompressed BGRA8 .DDS Writer (100% Native NMS UI Icon Compatibility)
# ============================================================================
def save_image_as_dds(img: Image.Image, out_dds: Path | str) -> Path:
    """Save a PIL RGBA image as a standard uncompressed A8R8G8B8 (BGRA8) .DDS file."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    # Convert RGBA -> BGRA bytes
    r, g, b, a = rgba.split()
    bgra_bytes = Image.merge("RGBA", (b, g, r, a)).tobytes()

    # 128-byte DDS header (DDS_HEADER + DDS_PIXELFORMAT)
    dwSize = 124
    dwFlags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x8  # CAPS | HEIGHT | WIDTH | PIXELFORMAT | PITCH
    dwPitch = w * 4
    dwDepth = 0
    dwMipMapCount = 1
    reserved1 = b"\x00" * 44
    # DDS_PIXELFORMAT (32 bytes): DDPF_RGB | DDPF_ALPHAPIXELS (0x41)
    pf = struct.pack(
        "<8I",
        32,
        0x41,
        0,
        32,
        0x00FF0000,  # R mask
        0x0000FF00,  # G mask
        0x000000FF,  # B mask
        0xFF000000,  # A mask
    )
    dwCaps = 0x1000  # DDSCAPS_TEXTURE
    hdr = b"DDS " + struct.pack("<7I", dwSize, dwFlags, h, w, dwPitch, dwDepth, dwMipMapCount) + reserved1 + pf + struct.pack("<5I", dwCaps, 0, 0, 0, 0)
    assert len(hdr) == 128

    out = Path(out_dds)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(hdr + bgra_bytes)
    return out


def _encode_bc1_level(img: Image.Image) -> bytes:
    """Encode an RGB Pillow Image into hardware-standard BC1 (DXT1) 4x4 blocks (8 bytes/block)."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    bw = max(1, (w + 3) // 4)
    bh = max(1, (h + 3) // 4)
    px = rgb.tobytes()
    out = bytearray(bw * bh * 8)
    o = 0

    for by in range(bh):
        y0 = by * 4
        for bx in range(bw):
            x0 = bx * 4
            # Gather 16 pixels in 4x4 block (clamping edges for 2x2 and 1x1 mips)
            min_r = min_g = min_b = 255
            max_r = max_g = max_b = 0
            block_rgb = []
            for dy in range(4):
                yy = min(h - 1, y0 + dy)
                row_off = yy * w * 3
                for dx in range(4):
                    xx = min(w - 1, x0 + dx)
                    p = row_off + xx * 3
                    r, g, b = px[p], px[p + 1], px[p + 2]
                    block_rgb.append((r, g, b))
                    if r < min_r: min_r = r
                    if g < min_g: min_g = g
                    if b < min_b: min_b = b
                    if r > max_r: max_r = r
                    if g > max_g: max_g = g
                    if b > max_b: max_b = b

            c0 = ((max_r >> 3) << 11) | ((max_g >> 2) << 5) | (max_b >> 3)
            c1 = ((min_r >> 3) << 11) | ((min_g >> 2) << 5) | (min_b >> 3)
            if c0 < c1:
                c0, c1 = c1, c0
                max_r, min_r = min_r, max_r
                max_g, min_g = min_g, max_g
                max_b, min_b = min_b, max_b

            # Expand 4-color BC1 palette
            r0 = ((c0 >> 11) & 31) * 255 // 31
            g0 = ((c0 >> 5) & 63) * 255 // 63
            b0 = (c0 & 31) * 255 // 31
            r1 = ((c1 >> 11) & 31) * 255 // 31
            g1 = ((c1 >> 5) & 63) * 255 // 63
            b1 = (c1 & 31) * 255 // 31

            if c0 == c1:
                idx_bits = 0
            else:
                pal = (
                    (r0, g0, b0),
                    (r1, g1, b1),
                    ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3),
                    ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3),
                )
                idx_bits = 0
                for pi, (r, g, b) in enumerate(block_rgb):
                    best_k = 0
                    best_d = 1 << 30
                    for k, (pr, pg, pb) in enumerate(pal):
                        d = (r - pr) * (r - pr) + (g - pg) * (g - pg) + (b - pb) * (b - pb)
                        if d < best_d:
                            best_d = d
                            best_k = k
                    idx_bits |= best_k << (pi * 2)

            struct.pack_into("<HHI", out, o, c0, c1, idx_bits)
            o += 8
    return bytes(out)


def save_image_as_bc1_dds(img: Image.Image, out_dds: Path | str, size: int = 512) -> Path:
    """Save a PIL image as a vanilla-NMS-exact legacy `DXT1` (BC1, 128-byte header) `.DDS` with full mipmaps."""
    base = img.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    mips_data = bytearray()
    cur_sz = size
    mip_count = 0
    while True:
        lvl = base if cur_sz == size else base.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS)
        mips_data.extend(_encode_bc1_level(lvl))
        mip_count += 1
        if cur_sz <= 1:
            break
        cur_sz //= 2

    dwSize = 124
    # Exact vanilla NMS FRIENDLYDRONE.DDS header: CAPS | HEIGHT | WIDTH | PIXELFORMAT | MIPMAPCOUNT | LINEARSIZE (0xA1007)
    dwFlags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    dwPitchOrLinearSize = max(1, (size + 3) // 4) * max(1, (size + 3) // 4) * 8
    pf = struct.pack("<II4s5I", 32, 0x4, b"DXT1", 0, 0, 0, 0, 0)
    # DDSCAPS_COMPLEX | DDSCAPS_TEXTURE | DDSCAPS_MIPMAP = 0x401008
    caps = struct.pack("<5I", 0x401008, 0, 0, 0, 0)
    dds_hdr = b"DDS " + struct.pack("<7I", dwSize, dwFlags, size, size, dwPitchOrLinearSize, 0, mip_count) + (b"\x00" * 44) + pf + caps
    assert len(dds_hdr) == 128

    out = Path(out_dds)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(dds_hdr + bytes(mips_data))
    return out


def _encode_bc4_block(vals: list[int]) -> bytes:
    """Encode 16 single-channel 0..255 values into an 8-byte BC4/ATI1/BC5 channel block."""
    lo = min(vals)
    hi = max(vals)
    if lo == hi:
        return struct.pack("<BB6B", hi, lo, 0, 0, 0, 0, 0, 0)
    # 8-level interpolation (hi > lo): palette = [hi, lo, (6*hi+1*lo)//7, ..., (1*hi+6*lo)//7]
    pal = (
        hi,
        lo,
        (6 * hi + 1 * lo) // 7,
        (5 * hi + 2 * lo) // 7,
        (4 * hi + 3 * lo) // 7,
        (3 * hi + 4 * lo) // 7,
        (2 * hi + 5 * lo) // 7,
        (1 * hi + 6 * lo) // 7,
    )
    bits = 0
    for i, v in enumerate(vals):
        best_k = 0
        best_d = 999
        for k, p in enumerate(pal):
            d = abs(v - p)
            if d < best_d:
                best_d = d
                best_k = k
        bits |= best_k << (i * 3)
    return bytes((hi, lo)) + bits.to_bytes(6, "little")


def _encode_ati2_level(r_img: Image.Image, g_img: Image.Image) -> bytes:
    """Encode a 2-channel (R, G) image mip level into BC5/ATI2 (16 bytes per 4x4 block)."""
    w, h = r_img.size
    rpx = r_img.tobytes()
    gpx = g_img.tobytes()
    bw = max(1, (w + 3) // 4)
    bh = max(1, (h + 3) // 4)
    out = bytearray(bw * bh * 16)
    o = 0
    for by in range(bh):
        y0 = by * 4
        for bx in range(bw):
            x0 = bx * 4
            r_vals: list[int] = []
            g_vals: list[int] = []
            for dy in range(4):
                yy = min(h - 1, y0 + dy)
                row_off = yy * w
                for dx in range(4):
                    xx = min(w - 1, x0 + dx)
                    idx = row_off + xx
                    r_vals.append(rpx[idx])
                    g_vals.append(gpx[idx])
            out[o : o + 8] = _encode_bc4_block(r_vals)
            out[o + 8 : o + 16] = _encode_bc4_block(g_vals)
            o += 16
    return bytes(out)


def save_image_as_ati2_dds(
    r_img: Image.Image,
    g_img: Image.Image,
    out_dds: Path | str,
    size: int = 512,
    *,
    is_normal: bool = False,
) -> Path:
    """Save two grayscale channels (R, G) as a vanilla-NMS-exact `ATI2` (BC5, 128-byte header) `.DDS` with mipmaps."""
    base_r = r_img.convert("L").resize((size, size), Image.Resampling.LANCZOS)
    base_g = g_img.convert("L").resize((size, size), Image.Resampling.LANCZOS)
    mips_data = bytearray()
    cur_sz = size
    mip_count = 0
    while True:
        lr = base_r if cur_sz == size else base_r.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS)
        lg = base_g if cur_sz == size else base_g.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS)
        mips_data.extend(_encode_ati2_level(lr, lg))
        mip_count += 1
        if cur_sz <= 1:
            break
        cur_sz //= 2

    dwSize = 124
    dwFlags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    dwPitchOrLinearSize = max(1, (size + 3) // 4) * max(1, (size + 3) // 4) * 16
    pf_flags = 0x80000004 if is_normal else 0x4
    pf = struct.pack("<II4s5I", 32, pf_flags, b"ATI2", 0, 0, 0, 0, 0)
    caps = struct.pack("<5I", 0x401008, 0, 0, 0, 0)
    dds_hdr = b"DDS " + struct.pack("<7I", dwSize, dwFlags, size, size, dwPitchOrLinearSize, 0, mip_count) + (b"\x00" * 44) + pf + caps
    assert len(dds_hdr) == 128

    out = Path(out_dds)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(dds_hdr + bytes(mips_data))
    return out


_PBR_ROLE_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("diffuse", ("basecolor", "base_color", "albedo", "diffuse", "diff", "color", "col")),
    ("normal", ("normal", "norm", "nrm", "bump")),
    ("roughness", ("roughness", "rough", "rgh", "spec", "specular")),
    ("metallic", ("metallic", "metalness", "metal", "met")),
    ("ao", ("ambientocclusion", "ambient_occlusion", "_ao", "ao")),
    ("emissive", ("emissive", "emission", "emit", "glow")),
]

_PBR_SHORT_SUFFIXES: tuple[tuple[str, str], ...] = (
    ("_d", "diffuse"),
    ("_c", "diffuse"),
    ("_a", "diffuse"),
    ("_n", "normal"),
    ("_nm", "normal"),
    ("_s", "roughness"),
    ("_r", "roughness"),
    ("_m", "metallic"),
    ("_e", "emissive"),
)


def _classify_pbr_texture(path: Path) -> tuple[str, Optional[str]]:
    """Return (group_key, role) from a texture filename like `base_mat_BaseColor.png` or `T_Turret_Gun_D.png`."""
    stem = path.stem.lower()
    for role, tokens in _PBR_ROLE_PATTERNS:
        for tok in tokens:
            if stem.endswith(tok) or f"_{tok}" in stem or f"-{tok}" in stem:
                prefix = stem
                for sep in (f"_{tok}", f"-{tok}", tok):
                    if sep in prefix:
                        prefix = prefix.split(sep, 1)[0]
                        break
                prefix = prefix.strip("_- ") or "default"
                return prefix, role
    for suffix, role in _PBR_SHORT_SUFFIXES:
        if stem.endswith(suffix) and len(stem) > len(suffix):
            prefix = stem[: -len(suffix)].strip("_- ") or "default"
            return prefix, role
    return stem, None


def compile_pbr_textures_for_nms(
    model: ProceduralModel,
    mod_root: Path | str,
    tex_rel_dir: str,
    *,
    textures_dir: Optional[Path | str] = None,
    pbr_textures: Optional[dict[str, Any]] = None,
    size: int = 512,
) -> dict[str, dict[str, str]]:
    """Compile any PBR PNG/JPG/TGA texture set(s) into 1:1 vanilla-NMS DXT1 + ATI2 `.DDS` maps.

    Returns a `submesh_textures` dict ready for `compile_to_nms(..., submesh_textures=...)`:
      `{submesh_name: {"diffuse": ..., "normal": ..., "masks": ...}}`
    """
    from PIL import ImageChops

    root = Path(mod_root)
    rel_clean = tex_rel_dir.strip("/\\").replace("\\", "/")

    # 1. Build normalized PBR spec groups: group_name -> {role: Path}
    groups: dict[str, dict[str, Path]] = {}
    if textures_dir is not None:
        tdir = Path(textures_dir)
        if tdir.is_dir():
            for fp in sorted(tdir.iterdir()):
                if fp.suffix.lower() not in (".png", ".jpg", ".jpeg", ".tga", ".bmp", ".webp"):
                    continue
                grp, role = _classify_pbr_texture(fp)
                if role is not None:
                    groups.setdefault(grp, {})[role] = fp

    explicit_map: dict[str, dict[str, Path]] = {}
    if pbr_textures:
        for sm_key, val in pbr_textures.items():
            if isinstance(val, (str, Path)):
                explicit_map[sm_key] = {"diffuse": Path(val)}
            elif isinstance(val, dict):
                explicit_map[sm_key] = {k.lower(): Path(v) for k, v in val.items() if v}

    if not groups and not explicit_map:
        return {}

    compiled_cache: dict[str, dict[str, str]] = {}

    def _compile_set(tag: str, files_map: dict[str, Path]) -> dict[str, str]:
        safe_tag = "".join(c if c.isalnum() or c == "_" else "_" for c in tag.upper()).strip("_") or "MAT"
        if safe_tag in compiled_cache:
            return compiled_cache[safe_tag]

        diff_vpath = f"{rel_clean}/{safe_tag}_DIFFUSE.DDS"
        norm_vpath = f"{rel_clean}/{safe_tag}_NORMAL.DDS"
        mask_vpath = f"{rel_clean}/{safe_tag}_MASKS.DDS"

        # Diffuse (+ optional AO multiply + optional Emissive add) -> exact vanilla DXT1 128B
        if "diffuse" in files_map and files_map["diffuse"].exists():
            rgb = Image.open(files_map["diffuse"]).convert("RGB")
        else:
            rgb = Image.new("RGB", (size, size), (200, 200, 200))
        if "ao" in files_map and files_map["ao"].exists():
            ao = Image.open(files_map["ao"]).convert("L").resize(rgb.size, Image.Resampling.LANCZOS)
            ao_soft = ao.point(lambda v: int(115 + (v * 140) // 255))
            rgb = ImageChops.multiply(rgb, Image.merge("RGB", (ao_soft, ao_soft, ao_soft)))
        if "emissive" in files_map and files_map["emissive"].exists():
            em = Image.open(files_map["emissive"]).convert("RGB").resize(rgb.size, Image.Resampling.LANCZOS)
            rgb = ImageChops.add(rgb, em)
        save_image_as_bc1_dds(rgb, root / diff_vpath, size=size)

        # Normal -> exact vanilla ATI2 (BC5) 128B with normal flag 0x80000004
        if "normal" in files_map and files_map["normal"].exists():
            nr, ng, _ = Image.open(files_map["normal"]).convert("RGB").split()
            save_image_as_ati2_dds(nr, ng, root / norm_vpath, size=size, is_normal=True)
        else:
            save_image_as_ati2_dds(
                Image.new("L", (16, 16), 128),
                Image.new("L", (16, 16), 128),
                root / norm_vpath,
                size=16,
                is_normal=True,
            )

        # Masks (R=Roughness, G=Metallic) -> exact vanilla ATI2 (BC5) 128B
        has_r = "roughness" in files_map and files_map["roughness"].exists()
        has_m = "metallic" in files_map and files_map["metallic"].exists()
        if has_r or has_m:
            r_img = Image.open(files_map["roughness"]).convert("L") if has_r else Image.new("L", (size, size), 128)
            m_img = Image.open(files_map["metallic"]).convert("L") if has_m else Image.new("L", (size, size), 32)
            save_image_as_ati2_dds(r_img, m_img, root / mask_vpath, size=size, is_normal=False)
        else:
            save_image_as_ati2_dds(
                Image.new("L", (16, 16), 128),
                Image.new("L", (16, 16), 64),
                root / mask_vpath,
                size=16,
                is_normal=False,
            )

        res = {"diffuse": diff_vpath, "normal": norm_vpath, "masks": mask_vpath}
        compiled_cache[safe_tag] = res
        return res

    submesh_textures: dict[str, dict[str, str]] = {}
    group_keys = [k for k, v in groups.items() if "diffuse" in v]

    for sm_name, sm_obj in model.submeshes.items():
        mat_name = (sm_obj.material_name or "").strip()
        if sm_name in explicit_map:
            submesh_textures[sm_name] = _compile_set(sm_name, explicit_map[sm_name])
            continue
        if mat_name and mat_name in explicit_map:
            submesh_textures[sm_name] = _compile_set(mat_name, explicit_map[mat_name])
            continue
        if mat_name and mat_name.upper() in explicit_map:
            submesh_textures[sm_name] = _compile_set(mat_name, explicit_map[mat_name.upper()])
            continue
        # Substring / suffix match against explicit_map (e.g. material 'UV_2' -> 'TURRETLP_UV_2')
        matched_exp = None
        for cand in (mat_name.upper(), sm_name.upper()):
            if not cand:
                continue
            for ek, evals in explicit_map.items():
                ek_u = ek.upper()
                if ek_u.endswith("_" + cand) or cand in ek_u or ek_u in cand:
                    matched_exp = (ek_u, evals)
                    break
            if matched_exp is not None:
                break
        if matched_exp is not None:
            submesh_textures[sm_name] = _compile_set(matched_exp[0], matched_exp[1])
            continue
        if "*" in explicit_map:
            submesh_textures[sm_name] = _compile_set("DEFAULT", explicit_map["*"])
            continue
        if not group_keys:
            continue
        # Match material_name FIRST (e.g. turret_mat -> turret_mat_BaseColor.png), then submesh name!
        chosen = None
        candidates = [c.lower() for c in (mat_name, sm_name) if c]
        for cand in candidates:
            for gk in group_keys:
                if cand == gk or gk in cand or cand in gk:
                    chosen = gk
                    break
            if chosen is not None:
                break
        if chosen is None:
            for cand in candidates:
                for gk in group_keys:
                    tok = gk.split("_")[0]
                    if len(tok) >= 3 and tok in cand:
                        chosen = gk
                        break
                if chosen is not None:
                    break
        if chosen is None:
            chosen = group_keys[0]
        submesh_textures[sm_name] = _compile_set(chosen, groups[chosen])

    return submesh_textures


# ============================================================================
# Exporters: .OBJ/.MTL + Exact-Offset NMS (.GEOMETRY.MBIN.PC + .DATA + .SCENE)
# ============================================================================
def export_obj(model: ProceduralModel, out_obj: Path | str) -> Path:
    obj_path = Path(out_obj)
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    mtl_path = obj_path.with_suffix(".mtl")

    mtl_lines = [f"# OrionProcedural3D materials for {model.name}"]
    obj_lines = [f"# OrionProcedural3D mesh: {model.name}", f"mtllib {mtl_path.name}"]

    v_off = 1
    for sm in model.submeshes.values():
        r, g, b, a = sm.color_rgba
        mtl_lines.extend([
            f"newmtl {sm.name}",
            f"Kd {r:.4f} {g:.4f} {b:.4f}",
            f"Ke {r:.4f} {g:.4f} {b:.4f}" if sm.emissive else "Ke 0.0 0.0 0.0",
            f"d {a:.4f}",
            "",
        ])
        obj_lines.append(f"g {sm.name}")
        obj_lines.append(f"usemtl {sm.name}")
        for vx, vy, vz in sm.vertices:
            obj_lines.append(f"v {vx:.5f} {vy:.5f} {vz:.5f}")
        for nx, ny, nz in sm.normals:
            obj_lines.append(f"vn {nx:.5f} {ny:.5f} {nz:.5f}")
        for u, v in sm.uvs:
            obj_lines.append(f"vt {u:.5f} {v:.5f}")
        for i in range(0, len(sm.indices), 3):
            a0 = sm.indices[i] + v_off
            b0 = sm.indices[i + 1] + v_off
            c0 = sm.indices[i + 2] + v_off
            obj_lines.append(f"f {a0}/{a0}/{a0} {b0}/{b0}/{b0} {c0}/{c0}/{c0}")
        v_off += len(sm.vertices)

    mtl_path.write_text("\n".join(mtl_lines), encoding="utf-8")
    obj_path.write_text("\n".join(obj_lines), encoding="utf-8")
    return obj_path


def _compute_bone_world_positions(bones: list[BoneSpec]) -> dict[str, Vec3]:
    """Compute world-space position of every bone by summing parent local translations."""
    world: dict[str, Vec3] = {}
    for b in bones:
        if b.parent and b.parent in world:
            px, py, pz = world[b.parent]
            world[b.name] = (px + b.pos[0], py + b.pos[1], pz + b.pos[2])
        else:
            world[b.name] = b.pos
    return world


def _build_bone_scene_tree(
    bones: list[BoneSpec],
    bone_meshes: Optional[dict[str, list[dict[str, Any]]]] = None,
    use_joints: bool = False,
) -> list[dict[str, Any]]:
    """Build nested NMS `JOINT` (animated, with 1-based JOINTINDEX) or `LOCATOR` bone hierarchy."""
    by_parent: dict[Optional[str], list[tuple[int, BoneSpec]]] = {}
    for idx, b in enumerate(bones):
        by_parent.setdefault(b.parent, []).append((idx, b))
    meshes_map = bone_meshes or {}

    def _mk(parent_name: Optional[str]) -> list[dict[str, Any]]:
        nodes: list[dict[str, Any]] = []
        for idx, b in by_parent.get(parent_name, []):
            h = _nms_jenkins_hash(b.name)
            children = list(meshes_map.get(b.name, [])) + _mk(b.name)
            attrs = [{"Name": "JOINTINDEX", "Value": str(idx + 1)}] if use_joints else []
            nodes.append({
                "Name": b.name,
                "NameHash": h,
                "Type": "JOINT" if use_joints else "LOCATOR",
                "Transform": {
                    "TransX": b.pos[0], "TransY": b.pos[1], "TransZ": b.pos[2],
                    "RotX": b.rot_deg[0], "RotY": b.rot_deg[1], "RotZ": b.rot_deg[2],
                    "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                },
                "PlatformExclusion": 0,
                "Attributes": attrs,
                "Children": children,
            })
        return nodes

    return _mk(None)


def compile_to_nms(
    model: ProceduralModel,
    mod_root: Path,
    rel_dir: str,
    registry: Optional[SchemaRegistry] = None,
    material_mode: str = "lambert",  # "vanilla_flagpole" | "white_dds_uncompressed" | "lambert"
    anim_clips: Optional[list[Any]] = None,
    submesh_textures: Optional[dict[str, str]] = None,
    submesh_materials: Optional[dict[str, str]] = None,
    extra_entity_components: Optional[list[dict[str, Any]]] = None,
    extra_scene_nodes: Optional[list[dict[str, Any]]] = None,
    extra_bone_children: Optional[dict[str, list[dict[str, Any]]]] = None,
    collision_mode: str = "box",  # "box" | "capsule" | "sphere" | "cylinder" | "compound" | "mesh"
) -> dict[str, Path]:
    """Compile a ProceduralModel into 100% NMS-v5.x-valid .GEOMETRY.MBIN.PC + .DATA + .SCENE + .MATERIAL + .ANIM."""
    reg = registry or SchemaRegistry.load_or_extract()
    rel_clean = rel_dir.strip("/\\").replace("\\", "/")
    abs_dir = mod_root / rel_clean
    abs_dir.mkdir(parents=True, exist_ok=True)

    slug = model.name.upper()
    geom_vpath = f"{rel_clean}/{slug}.GEOMETRY.MBIN".replace("/", "\\")
    geom_pc_path = abs_dir / f"{slug}.GEOMETRY.MBIN.PC"
    geom_data_path = abs_dir / f"{slug}.GEOMETRY.DATA.MBIN.PC"
    scene_path = abs_dir / f"{slug}.SCENE.MBIN"

    geom_schema = reg.get_by_name("cTkGeometryData")
    gdata_schema = reg.get_by_name("cTkGeometryStreamData")
    scene_schema = reg.get_by_name("cTkSceneNodeData")
    assert geom_schema and gdata_schema and scene_schema

    total_verts = 0
    total_indices = 0
    mesh_vert_rstart: list[int] = []
    mesh_vert_rend: list[int] = []
    bound_hull_st: list[int] = []
    bound_hull_ed: list[int] = []
    mesh_aabb_min: list[dict[str, float]] = []
    mesh_aabb_max: list[dict[str, float]] = []
    bound_hull_verts: list[dict[str, float]] = []
    stream_meta: list[dict[str, Any]] = []
    stream_data: list[dict[str, Any]] = []
    raw_streams_for_offset_lookup: list[tuple[bytes, bytes]] = []
    scene_children: list[dict[str, Any]] = []
    bone_world_pos = _compute_bone_world_positions(model.bones)
    bone_meshes: dict[str, list[dict[str, Any]]] = {}
    world_aabb_min: list[Vec3] = []
    world_aabb_max: list[Vec3] = []
    created_files: dict[str, Path] = {}

    # Ensure shared 16x16 pure-white .DDS texture exists for _F01_DIFFUSEMAP + gMaterialColourVec4 tinting
    white_dds_vpath = "TEXTURES/ORION/WHITE16.DDS"
    white_dds_abs = mod_root / white_dds_vpath
    if not white_dds_abs.exists():
        save_image_as_dds(Image.new("RGBA", (16, 16), (255, 255, 255, 255)), white_dds_abs)

    for sm in model.submeshes.values():
        if not sm.vertices or not sm.indices:
            continue

        # 1. Material (.MATERIAL.MBIN) — supports vanilla NMS materials, real .DDS textures, or PBR lambert
        mat_filename = f"{slug}_{sm.name}.MATERIAL.MBIN"
        custom_mat_vpath = (submesh_materials or {}).get(sm.name)
        custom_dds = (submesh_textures or {}).get(sm.name)
        if custom_mat_vpath:
            mat_vpath = custom_mat_vpath.replace("/", "\\")
        elif custom_dds:
            mat_vpath = f"{rel_clean}/{mat_filename}".replace("/", "\\")
            if isinstance(custom_dds, dict):
                diff_vpath = custom_dds["diffuse"]
                masks_vpath = custom_dds.get("masks")
                normal_vpath = custom_dds.get("normal")
            else:
                diff_vpath = str(custom_dds)
                masks_vpath = None
                normal_vpath = None

            # Ensure neutral ATI2 masks & normal fallbacks exist so we ALWAYS use the
            # 100%-proven-visible vanilla FRIENDLYDRONE UBERSHADER permutation:
            # {_F01_DIFFUSEMAP, _F03_NORMALMAP, _F25_MASKS_MAP} + gDynamicFlags + gLightLayers!
            if not masks_vpath:
                masks_vpath = "TEXTURES/ORION/DEFAULT_MASKS.DDS"
                m_abs = mod_root / masks_vpath
                if not m_abs.exists():
                    save_image_as_ati2_dds(
                        Image.new("L", (16, 16), 128),
                        Image.new("L", (16, 16), 64),
                        m_abs,
                        size=16,
                        is_normal=False,
                    )
            if not normal_vpath:
                normal_vpath = "TEXTURES/ORION/DEFAULT_NORMAL.DDS"
                n_abs = mod_root / normal_vpath
                if not n_abs.exists():
                    save_image_as_ati2_dds(
                        Image.new("L", (16, 16), 128),
                        Image.new("L", (16, 16), 128),
                        n_abs,
                        size=16,
                        is_normal=True,
                    )

            mb = MaterialBuilder(f"{slug}_{sm.name}", registry=reg)
            mb.set_class("Opaque") \
              .add_flag("_F01_DIFFUSEMAP") \
              .add_flag("_F03_NORMALMAP") \
              .add_flag("_F25_MASKS_MAP") \
              .set_sampler("gDiffuseMap", diff_vpath, is_srgb=True, use_mipmaps=True) \
              .set_sampler("gMasksMap", masks_vpath, is_srgb=False, use_mipmaps=True) \
              .set_sampler("gNormalMap", normal_vpath, is_srgb=False, use_mipmaps=True)
            for smp in mb.doc.data["Samplers"]:
                smp["UseCompression"] = True
            mb.set_uniform_float("gMaterialColourVec4", (1.0, 1.0, 1.0, 1.0)) \
              .set_uniform_float("gMaterialParamsVec4", (1.0, 0.5, 1.0, 1.0)) \
              .set_uniform_float("gMaterialParams2Vec4", (0.0, 1.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFXVec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFX2Vec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFXColVec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gDissolveDataVec4", (0.0, 0.0, 0.0, 1.0)) \
              .set_uniform_uint("gDynamicFlags", (3, 33, 0, 0)) \
              .set_uniform_uint("gLightLayers", (3, 0, 0, 0))
            created_files[f"mat_{sm.name}"] = mb.compile(abs_dir / mat_filename)
        elif material_mode == "vanilla_flagpole":
            mat_vpath = "MODELS\\PLANETS\\BIOMES\\COMMON\\BUILDINGS\\PARTS\\BUILDABLEPARTS\\DECORATION\\FLAGPOLE\\TILINGTEXTURE_MAT.MATERIAL.MBIN"
        elif material_mode == "white_dds_uncompressed":
            mat_vpath = f"{rel_clean}/{mat_filename}".replace("/", "\\")
            mb = MaterialBuilder(f"{slug}_{sm.name}", registry=reg)
            mb.set_class("Opaque") \
              .add_flag("_F01_DIFFUSEMAP") \
              .add_flag("_F36_DOUBLESIDED") \
              .set_sampler("gDiffuseMap", white_dds_vpath, is_srgb=True, use_mipmaps=False)
            # Force UseCompression=False on uncompressed BGRA8 DDS!
            mb.doc.data["Samplers"][-1]["UseCompression"] = False
            if sm.emissive:
                mb.add_flag("_F07_UNLIT") \
                  .set_uniform_float("gMaterialColourVec4", sm.color_rgba) \
                  .set_uniform_float("gMaterialParamsVec4", (0.2, 0.0, 0.0, 2.5))
            else:
                mb.set_uniform_float("gMaterialColourVec4", sm.color_rgba) \
                  .set_uniform_float("gMaterialParamsVec4", (0.85, 0.45, 0.0, 1.0))
            mb.set_uniform_float("gMaterialParams2Vec4", (0.0, 1.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFXVec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFX2Vec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFXColVec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_uint("gDynamicFlags", (1, 0, 0, 0)) \
              .set_uniform_uint("gLightLayers", (3, 0, 0, 0))
            created_files[f"mat_{sm.name}"] = mb.compile(abs_dir / mat_filename)
        else:
            # "lambert": Pure NMS LAMBERT1.MATERIAL.MBIN (Flags=[], Samplers=[], gMaterialColourVec4)
            mat_vpath = f"{rel_clean}/{mat_filename}".replace("/", "\\")
            mb = MaterialBuilder(f"{slug}_{sm.name}", registry=reg)
            mb.set_class("Opaque").add_flag("_F36_DOUBLESIDED")
            if sm.emissive:
                mb.add_flag("_F07_UNLIT")
                params = (0.2, 0.0, 0.0, 2.5)
            else:
                params = (0.85, 0.35, 0.0, 1.0)
            mb.set_uniform_float("gMaterialColourVec4", sm.color_rgba) \
              .set_uniform_float("gMaterialParamsVec4", params) \
              .set_uniform_float("gMaterialParams2Vec4", (0.0, 1.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFXVec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFX2Vec4", (0.0, 0.0, 0.0, 0.0)) \
              .set_uniform_float("gMaterialSFXColVec4", (0.0, 0.0, 0.0, 0.0))
            created_files[f"mat_{sm.name}"] = mb.compile(abs_dir / mat_filename)

        # 2. Pack PositionVertexStream in bone-local space if parented to a bone!
        bx_off, by_off, bz_off = bone_world_pos.get(sm.parent_bone, (0.0, 0.0, 0.0)) if sm.parent_bone else (0.0, 0.0, 0.0)
        is_bone_parented = bool(sm.parent_bone and sm.parent_bone in bone_world_pos)
        pos_buf = bytearray()
        local_verts: list[Vec3] = []
        for (vx, vy, vz), (u, v) in zip(sm.vertices, sm.uvs):
            lx, ly, lz = (vx - bx_off, vy - by_off, vz - bz_off) if is_bone_parented else (vx, vy, vz)
            local_verts.append((lx, ly, lz))
            pos_buf.extend(struct.pack("<8e", lx, ly, lz, 1.0, u, v, 0.0, 1.0))

        # 3. Pack VertexData (4 bytes/vert: real per-vertex octahedral tangent-frame normal for SemanticID=11)
        vdata_buf = bytearray()
        for nx, ny, nz in sm.normals:
            vdata_buf.extend(struct.pack("<I", _pack_nms_octa_tangent_u32(nx, ny, nz)))
        idata_buf = bytearray()
        for idx in sm.indices:
            idata_buf.extend(struct.pack("<H", idx & 0xFFFF))

        mesh_stream = bytes(vdata_buf) + bytes(idata_buf)
        pos_stream = bytes(pos_buf)
        raw_streams_for_offset_lookup.append((mesh_stream, pos_stream))

        id_str = f"{slug}_{sm.name}".upper()
        mesh_hash = _nms_jenkins_hash(id_str)

        v_start = total_verts
        v_end = total_verts + len(sm.vertices) - 1
        idx_cnt = len(sm.indices)

        w_mn, w_mx = sm.aabb()
        world_aabb_min.append(w_mn)
        world_aabb_max.append(w_mx)
        mnx = min(v[0] for v in local_verts)
        mny = min(v[1] for v in local_verts)
        mnz = min(v[2] for v in local_verts)
        mxx = max(v[0] for v in local_verts)
        mxy = max(v[1] for v in local_verts)
        mxz = max(v[2] for v in local_verts)
        bh_st = len(bound_hull_verts)
        for bx in (mnx, mxx):
            for by in (mny, mxy):
                for bz in (mnz, mxz):
                    bound_hull_verts.append({"X": bx, "Y": by, "Z": bz, "W": 1.0})
        bh_ed = len(bound_hull_verts)

        mesh_vert_rstart.append(v_start)
        mesh_vert_rend.append(v_end)
        bound_hull_st.append(bh_st)
        bound_hull_ed.append(bh_ed)
        mesh_aabb_min.append({"X": mnx, "Y": mny, "Z": mnz, "W": 1.0})
        mesh_aabb_max.append({"X": mxx, "Y": mxy, "Z": mxz, "W": 1.0})

        stream_meta.append({
            "IdString": id_str,
            "Hash": mesh_hash,
            "VertexDataSize": len(vdata_buf),
            "VertexDataOffset": 0,          # patched below with EXACT file offset in .GEOMETRY.DATA.MBIN.PC!
            "VertexPositionDataSize": len(pos_stream),
            "VertexPositionDataOffset": 0,  # patched below with EXACT file offset in .GEOMETRY.DATA.MBIN.PC!
            "IndexDataSize": len(idata_buf),
            "IndexDataOffset": len(vdata_buf),
            "DoubleBufferGeometry": False,
        })
        stream_data.append({
            "IdString": id_str,
            "Hash": mesh_hash,
            "VertexDataSize": len(vdata_buf),
            "VertexPositionDataSize": len(pos_stream),
            "IndexDataSize": len(idata_buf),
            "MeshDataStream": list(mesh_stream),
            "MeshPositionDataStream": list(pos_stream),
        })

        mesh_node = {
            "Name": id_str,
            "NameHash": mesh_hash,
            "Type": "MESH",
            "Transform": {
                "TransX": 0.0, "TransY": 0.0, "TransZ": 0.0,
                "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
            },
            "PlatformExclusion": 0,
            "Attributes": [
                {"Name": "BATCHSTARTPHYSI", "Value": str(total_indices)},
                {"Name": "VERTRSTARTPHYSI", "Value": str(v_start)},
                {"Name": "VERTRENDPHYSICS", "Value": str(v_end)},
                {"Name": "BATCHSTARTGRAPH", "Value": "0"},
                {"Name": "BATCHCOUNT", "Value": str(idx_cnt)},
                {"Name": "VERTRSTARTGRAPH", "Value": "0"},
                {"Name": "VERTRENDGRAPHIC", "Value": str(len(sm.vertices) - 1)},
                {"Name": "FIRSTSKINMAT", "Value": "0"},
                {"Name": "LASTSKINMAT", "Value": "0"},
                {"Name": "LODLEVEL", "Value": "0"},
                {"Name": "BOUNDHULLST", "Value": str(bh_st)},
                {"Name": "BOUNDHULLED", "Value": str(bh_ed)},
                {"Name": "AABBMINX", "Value": f"{mnx:.6f}"},
                {"Name": "AABBMINY", "Value": f"{mny:.6f}"},
                {"Name": "AABBMINZ", "Value": f"{mnz:.6f}"},
                {"Name": "AABBMAXX", "Value": f"{mxx:.6f}"},
                {"Name": "AABBMAXY", "Value": f"{mxy:.6f}"},
                {"Name": "AABBMAXZ", "Value": f"{mxz:.6f}"},
                {"Name": "HASH", "Value": str(mesh_hash)},
                {"Name": "MATERIAL", "Value": mat_vpath},
                {"Name": "MESHLINK", "Value": f"{id_str}Shape"},
            ],
            "Children": [],
        }
        if is_bone_parented and sm.parent_bone:
            bone_meshes.setdefault(sm.parent_bone, []).append(mesh_node)
        else:
            scene_children.append(mesh_node)

        total_verts += len(sm.vertices)
        total_indices += idx_cnt

    # STEP A: Serialize .GEOMETRY.DATA.MBIN.PC FIRST (0xDDDD... magic + 0xFFFF... end_padding + 0x00000101 array magic!)
    gdata_doc = MBINDocument(
        template_name="cTkGeometryStreamData",
        header=MBINHeader(
            magic=MBIN_MAGIC_GEOMETRY,
            name_hash=gdata_schema.name_hash,
            guid=gdata_schema.guid,
            end_padding=0xFFFFFFFFFFFFFFFF,
        ),
        data={"StreamDataArray": stream_data},
    )
    gdata_bytes = write_mbin_bytes(gdata_doc, reg)
    geom_data_path.write_bytes(gdata_bytes)
    created_files["geometry_data"] = geom_data_path

    # STEP B: Compute EXACT byte offsets of every MeshDataStream & MeshPositionDataStream in gdata_bytes!
    # In cTkGeometryStreamData, root offset 0x20 has StreamDataArray (16B DynArray -> points to N cTkMeshData structs).
    arr_rel, arr_cnt, _ = struct.unpack_from("<qII", gdata_bytes, 0x20)
    arr_base = 0x20 + arr_rel
    mesh_data_schema = reg.get_by_name("cTkMeshData")
    assert mesh_data_schema is not None and arr_cnt == len(stream_meta)
    off_mstream = next(m.offset for m in mesh_data_schema.members if m.name == "MeshDataStream")
    off_pstream = next(m.offset for m in mesh_data_schema.members if m.name == "MeshPositionDataStream")

    for i in range(arr_cnt):
        elem_pos = arr_base + i * mesh_data_schema.size
        m_slot = elem_pos + off_mstream
        p_slot = elem_pos + off_pstream
        m_rel, _m_cnt, _ = struct.unpack_from("<qII", gdata_bytes, m_slot)
        p_rel, _p_cnt, _ = struct.unpack_from("<qII", gdata_bytes, p_slot)
        exact_m_off = m_slot + m_rel
        exact_p_off = p_slot + p_rel
        # Sanity verify exact byte match!
        ms_expected, ps_expected = raw_streams_for_offset_lookup[i]
        assert gdata_bytes[exact_m_off : exact_m_off + len(ms_expected)] == ms_expected
        assert gdata_bytes[exact_p_off : exact_p_off + len(ps_expected)] == ps_expected
        stream_meta[i]["VertexDataOffset"] = exact_m_off
        stream_meta[i]["VertexPositionDataOffset"] = exact_p_off

    # STEP C: Write .GEOMETRY.MBIN.PC (0xDDDD... magic, 0xFFFF... end_padding, 0x00000101 array magic, SemanticID=11!)
    # Always preserve bones as real NMS JOINTs whenever the model has a skeleton,
    # so post-conversion Animation Editor / NmsSceneEditor can animate any converted model!
    use_joints = bool(model.bones)
    joint_bindings: list[dict[str, Any]] = []
    joint_extents: list[dict[str, Any]] = []
    joint_mirror_pairs: list[int] = []
    joint_mirror_axes: list[dict[str, Any]] = []
    if use_joints:
        # NMS uses 1-based JOINTINDEX (1..N), so JointBindings/Extents/Mirror arrays MUST have length N + 1
        # with slot 0 = identity root binding! (Verified on vanilla FRIENDLYDRONE: 12 joints -> 13 bindings.)
        default_extent = {
            "JointExtentMin": [-0.5, -0.5, -0.5],
            "JointExtentMax": [0.5, 0.5, 0.5],
            "JointExtentCenter": [0.0, 0.0, 0.0],
            "JointExtentStdDev": [0.25, 0.25, 0.25],
        }
        default_mirror_axis = {
            "TransMirrorAxisX": 1.0, "TransMirrorAxisY": 0.0, "TransMirrorAxisZ": 0.0,
            "RotAdjustX": 0.0, "RotAdjustY": 0.0, "RotAdjustZ": 0.0, "RotAdjustW": 1.0,
            "RotMirrorAxisX": 0.0, "RotMirrorAxisY": 0.0, "RotMirrorAxisZ": 0.0,
            "MirrorAxisMode": 0,
        }
        # Slot 0: identity root
        joint_bindings.append({
            "InvBindMatrix": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
            "BindTranslate": [0.0, 0.0, 0.0],
            "BindRotate": [0.0, 0.0, 0.0, 1.0],
            "BindScale": [1.0, 1.0, 1.0],
        })
        joint_extents.append(dict(default_extent))
        joint_mirror_pairs.append(-1)
        joint_mirror_axes.append(dict(default_mirror_axis))

        for b in model.bones:
            wx, wy, wz = bone_world_pos.get(b.name, b.pos)
            joint_bindings.append({
                "InvBindMatrix": [
                    1.0, 0.0, 0.0, 0.0,
                    0.0, 1.0, 0.0, 0.0,
                    0.0, 0.0, 1.0, 0.0,
                    -wx, -wy, -wz, 1.0,
                ],
                "BindTranslate": [b.pos[0], b.pos[1], b.pos[2]],
                "BindRotate": [0.0, 0.0, 0.0, 1.0],
                "BindScale": [1.0, 1.0, 1.0],
            })
            joint_extents.append(dict(default_extent))
            joint_mirror_pairs.append(-1)
            joint_mirror_axes.append(dict(default_mirror_axis))

    geom_doc = MBINDocument(
        template_name="cTkGeometryData",
        header=MBINHeader(
            magic=MBIN_MAGIC_GEOMETRY,
            name_hash=geom_schema.name_hash,
            guid=geom_schema.guid,
            end_padding=0xFFFFFFFFFFFFFFFF,
        ),
        data={
            "VertexCount": total_verts,
            "IndexCount": total_indices,
            "Indices16Bit": 1,
            "CollisionIndexCount": 0,
            "JointBindings": joint_bindings,
            "JointExtents": joint_extents,
            "JointMirrorPairs": joint_mirror_pairs,
            "JointMirrorAxes": joint_mirror_axes,
            "SkinMatrixLayout": [],
            "MeshVertRStart": mesh_vert_rstart,
            "MeshVertREnd": mesh_vert_rend,
            "BoundHullVertSt": bound_hull_st,
            "BoundHullVertEd": bound_hull_ed,
            "MeshBaseSkinMat": [],
            "MeshAABBMin": mesh_aabb_min,
            "MeshAABBMax": mesh_aabb_max,
            "BoundHullVerts": bound_hull_verts,
            "ProcGenParentId": [],
            "ProcGenNodeNames": [],
            "VertexLayout": {
                "ElementCount": 1,
                "Stride": 4,
                "PlatformData": 0,
                "VertexElements": [
                    {"Type": 5125, "SemanticID": 11, "Normalise": 0, "Size": 1, "Offset": 0, "Instancing": "PerVertex"}
                ],
            },
            "PositionVertexLayout": {
                "ElementCount": 2,
                "Stride": 16,
                "PlatformData": 0,
                "VertexElements": [
                    {"Type": 5131, "SemanticID": 0, "Normalise": 0, "Size": 4, "Offset": 0, "Instancing": "PerVertex"},
                    {"Type": 5131, "SemanticID": 1, "Normalise": 0, "Size": 4, "Offset": 8, "Instancing": "PerVertex"},
                ],
            },
            "IndexBuffer": [],
            "StreamMetaDataArray": stream_meta,
        },
    )
    created_files["geometry"] = write_mbin(geom_doc, geom_pc_path, reg)

    # STEP D: Compile .ANIM.MBIN clips (if any) + real JOINT skeleton + solid Physics Collision Box + write .SCENE.MBIN
    if extra_bone_children:
        for bname, nodes_list in extra_bone_children.items():
            bone_meshes.setdefault(bname, []).extend(nodes_list)
    bone_tree = _build_bone_scene_tree(model.bones, bone_meshes=bone_meshes, use_joints=use_joints)
    anim_component: Optional[dict[str, Any]] = None
    if anim_clips:
        from toolchain.platform.anim_compiler import build_animation_component_dict, compile_anim_mbin

        compiled_anims: list[dict[str, Any]] = []
        for clip in anim_clips:
            cname = clip.name.upper()
            anim_vpath = f"{rel_clean}/ANIMS/{slug}_{cname}.ANIM.MBIN"
            anim_abs = abs_dir / "ANIMS" / f"{slug}_{cname}.ANIM.MBIN"
            created_files[f"anim_{cname}"] = compile_anim_mbin(clip, anim_abs, reg)
            compiled_anims.append({
                "name": cname,
                "filename": anim_vpath,
                "frame_count": clip.frame_count,
                "anim_type": getattr(clip, "anim_type", "Loop"),
                "speed": getattr(clip, "speed", 1.0),
            })

        if compiled_anims:
            idle = compiled_anims[0]
            anim_component = build_animation_component_dict(
                idle_filename=idle["filename"],
                idle_frame_count=idle["frame_count"],
                idle_name=idle["name"],
                extra_anims=compiled_anims[1:],
                idle_anim_type=idle.get("anim_type", "Loop"),
                idle_speed=idle.get("speed", 1.0),
            )

    # Place JOINT skeleton directly under root MODEL (exact vanilla HOLOGEK / FRIENDLYDRONE layout!)
    scene_children.extend(bone_tree)

    if world_aabb_min and world_aabb_max:
        g_mnx = min(a[0] for a in world_aabb_min)
        g_mny = min(a[1] for a in world_aabb_min)
        g_mnz = min(a[2] for a in world_aabb_min)
        g_mxx = max(a[0] for a in world_aabb_max)
        g_mxy = max(a[1] for a in world_aabb_max)
        g_mxz = max(a[2] for a in world_aabb_max)
        cw = max(0.35, g_mxx - g_mnx)
        ch = max(0.50, g_mxy - g_mny)
        cd = max(0.35, g_mxz - g_mnz)
        cx = (g_mnx + g_mxx) * 0.5
        cy = (g_mny + g_mxy) * 0.5
        cz = (g_mnz + g_mxz) * 0.5

        att_schema = reg.get_by_name("cTkAttachmentData")
        if att_schema is not None:
            phys_ent_vpath = f"{rel_clean}/ENTITIES/{slug}_PHYSICS.ENTITY.MBIN".replace("/", "\\")
            phys_ent_path = abs_dir / "ENTITIES" / f"{slug}_PHYSICS.ENTITY.MBIN"
            components: list[dict[str, Any]] = [
                {
                    "__template__": "cTkStaticPhysicsComponentData",
                    "Data": {
                        "Mass": 0.0,
                        "Friction": 0.5,
                        "RollingFriction": 0.2,
                        "AngularDamping": 0.2,
                        "LinearDamping": 0.1,
                        "Gravity": 20.0,
                    },
                    "VolumeTriggerType": {"VolumeTriggerType": "Open"},
                    "SurfaceProperties": "None",
                    "TriggerVolume": False,
                    "Climbable": False,
                    "NoVehicleCollide": False,
                    "NoPlayerCollide": False,
                    "CameraInvisible": False,
                    "InvisibleForInteraction": False,
                    "AllowTeleporter": False,
                    "BlockTeleporter": False,
                    "DisableGravity": False,
                    "SpinOnCreate": 0.0,
                    "UseBasePartOptimisation": False,
                    "IsTransporter": False,
                }
            ]
            if anim_component is not None:
                components.append(anim_component)
            if extra_entity_components:
                components.extend(extra_entity_components)

            phys_doc = MBINDocument(
                template_name="cTkAttachmentData",
                header=MBINHeader(magic=MBIN_MAGIC_V3300, name_hash=att_schema.name_hash, guid=att_schema.guid),
                data={
                    "AdditionalData": False,
                    "Components": components,
                    "LodDistances": [0.0, 50.0, 80.0, 150.0, 500.0],
                },
            )
            created_files["physics_entity"] = write_mbin(phys_doc, phys_ent_path, reg)
            cmode = (collision_mode or "box").strip().lower()
            coll_children: list[dict[str, Any]] = []
            if cmode == "compound" and len(model.submeshes) > 1:
                for sm_idx, sm in enumerate(model.submeshes.values()):
                    if not sm.vertices:
                        continue
                    xs = [v[0] for v in sm.vertices]
                    ys = [v[1] for v in sm.vertices]
                    zs = [v[2] for v in sm.vertices]
                    sx = max(0.08, max(xs) - min(xs))
                    sy = max(0.08, max(ys) - min(ys))
                    sz = max(0.08, max(zs) - min(zs))
                    scx = 0.5 * (min(xs) + max(xs))
                    scy = 0.5 * (min(ys) + max(ys))
                    scz = 0.5 * (min(zs) + max(zs))
                    cname = f"{rel_clean}/{slug}|collisionBox_{sm_idx}".replace("/", "\\")
                    coll_children.append({
                        "Name": cname,
                        "NameHash": _nms_jenkins_hash(cname),
                        "Type": "COLLISION",
                        "Transform": {
                            "TransX": scx, "TransY": scy, "TransZ": scz,
                            "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                            "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                        },
                        "PlatformExclusion": 0,
                        "Attributes": [
                            {"Name": "NAVIGATION", "Value": "FALSE"},
                            {"Name": "TYPE", "Value": "Box"},
                            {"Name": "WIDTH", "Value": f"{sx:.6f}"},
                            {"Name": "HEIGHT", "Value": f"{sy:.6f}"},
                            {"Name": "DEPTH", "Value": f"{sz:.6f}"},
                        ],
                        "Children": [],
                    })
            elif cmode == "mesh":
                cname = f"{rel_clean}/{slug}|collisionMesh".replace("/", "\\")
                coll_children.append({
                    "Name": cname,
                    "NameHash": _nms_jenkins_hash(cname),
                    "Type": "COLLISION",
                    "Transform": {
                        "TransX": 0.0, "TransY": 0.0, "TransZ": 0.0,
                        "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                        "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                    },
                    "PlatformExclusion": 0,
                    "Attributes": [
                        {"Name": "NAVIGATION", "Value": "FALSE"},
                        {"Name": "TYPE", "Value": "Mesh"},
                        {"Name": "BATCHSTART", "Value": "0"},
                        {"Name": "BATCHCOUNT", "Value": str(total_indices)},
                        {"Name": "VERTRSTART", "Value": "0"},
                        {"Name": "VERTREND", "Value": str(max(0, total_verts - 1))},
                        {"Name": "FIRSTSKINMAT", "Value": "0"},
                        {"Name": "LASTSKINMAT", "Value": "0"},
                    ],
                    "Children": [],
                })
            elif cmode in ("capsule", "cylinder", "sphere"):
                rad = max(0.08, 0.5 * max(cw, cd))
                nms_type = {"capsule": "Capsule", "cylinder": "Cylinder", "sphere": "Sphere"}[cmode]
                cname = f"{rel_clean}/{slug}|collision{nms_type}".replace("/", "\\")
                attrs = [
                    {"Name": "NAVIGATION", "Value": "FALSE"},
                    {"Name": "TYPE", "Value": nms_type},
                    {"Name": "RADIUS", "Value": f"{rad:.6f}"},
                ]
                if cmode in ("capsule", "cylinder"):
                    attrs.append({"Name": "HEIGHT", "Value": f"{ch:.6f}"})
                coll_children.append({
                    "Name": cname,
                    "NameHash": _nms_jenkins_hash(cname),
                    "Type": "COLLISION",
                    "Transform": {
                        "TransX": cx, "TransY": cy, "TransZ": cz,
                        "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                        "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                    },
                    "PlatformExclusion": 0,
                    "Attributes": attrs,
                    "Children": [],
                })
            else:
                coll_name = f"{rel_clean}/{slug}|collisionBox".replace("/", "\\")
                coll_children.append({
                    "Name": coll_name,
                    "NameHash": _nms_jenkins_hash(coll_name),
                    "Type": "COLLISION",
                    "Transform": {
                        "TransX": cx, "TransY": cy, "TransZ": cz,
                        "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                        "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                    },
                    "PlatformExclusion": 0,
                    "Attributes": [
                        {"Name": "NAVIGATION", "Value": "FALSE"},
                        {"Name": "TYPE", "Value": "Box"},
                        {"Name": "WIDTH", "Value": f"{cw:.6f}"},
                        {"Name": "HEIGHT", "Value": f"{ch:.6f}"},
                        {"Name": "DEPTH", "Value": f"{cd:.6f}"},
                    ],
                    "Children": [],
                })
            scene_children.append({
                "Name": "PhysicsRoot",
                "NameHash": _nms_jenkins_hash("PhysicsRoot"),
                "Type": "LOCATOR",
                "Transform": {
                    "TransX": 0.0, "TransY": 0.0, "TransZ": 0.0,
                    "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                    "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
                },
                "PlatformExclusion": 0,
                "Attributes": [
                    {"Name": "ATTACHMENT", "Value": phys_ent_vpath},
                ],
                "Children": coll_children,
            })
    if extra_scene_nodes:
        scene_children.extend(extra_scene_nodes)
    root_name = f"{rel_clean}/{slug}".replace("/", "\\")
    root_hash = _nms_jenkins_hash(root_name)
    scene_doc = MBINDocument(
        template_name="cTkSceneNodeData",
        header=MBINHeader(magic=MBIN_MAGIC_V3300, name_hash=scene_schema.name_hash, guid=scene_schema.guid),
        data={
            "Name": root_name,
            "NameHash": root_hash,
            "Type": "MODEL",
            "Transform": {
                "TransX": 0.0, "TransY": 0.0, "TransZ": 0.0,
                "RotX": 0.0, "RotY": 0.0, "RotZ": 0.0,
                "ScaleX": 1.0, "ScaleY": 1.0, "ScaleZ": 1.0,
            },
            "PlatformExclusion": 0,
            "Attributes": [
                {"Name": "GEOMETRY", "Value": geom_vpath},
                {"Name": "JOINTHASH", "Value": "5512004423178871566"},
                {"Name": "NUMLODS", "Value": "1"},
            ],
            "Children": scene_children,
        },
    )
    created_files["scene"] = write_mbin(scene_doc, scene_path, reg)
    return created_files


# ============================================================================
# 3D Software Renderer (Build Menu 256x256 .DDS Icons + Multi-Angle Inspection)
# ============================================================================
def render_model_view(
    model: ProceduralModel,
    width: int = 256,
    height: int = 256,
    yaw_deg: float = -26.0,
    pitch_deg: float = 12.0,
    bg_rgba: tuple[int, int, int, int] = (0, 0, 0, 0),
    show_bones: bool = False,
) -> Image.Image:
    img = Image.new("RGBA", (width, height), bg_rgba)
    draw = ImageDraw.Draw(img)

    all_v = [v for sm in model.submeshes.values() for v in sm.vertices]
    ys = [v[1] for v in all_v]
    xs = [v[0] for v in all_v]
    zs = [v[2] for v in all_v]
    cy = (min(ys) + max(ys)) * 0.5
    span = max(max(ys) - min(ys), max(xs) - min(xs), max(zs) - min(zs), 0.5)
    scale = (min(width, height) * 0.78) / span

    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    light_dir = _norm3((0.55, 0.75, 0.65))

    tris_to_draw: list[tuple[float, list[tuple[float, float]], tuple[int, int, int, int]]] = []
    for sm in model.submeshes.values():
        r, g, b, _ = sm.color_rgba
        for i in range(0, len(sm.indices), 3):
            v0 = sm.vertices[sm.indices[i]]
            v1 = sm.vertices[sm.indices[i + 1]]
            v2 = sm.vertices[sm.indices[i + 2]]
            p0 = _rot_xyz((v0[0], v0[1] - cy, v0[2]), pitch, yaw, 0.0)
            p1 = _rot_xyz((v1[0], v1[1] - cy, v1[2]), pitch, yaw, 0.0)
            p2 = _rot_xyz((v2[0], v2[1] - cy, v2[2]), pitch, yaw, 0.0)
            e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
            fn = _norm3((
                e1[1] * e2[2] - e1[2] * e2[1],
                e1[2] * e2[0] - e1[0] * e2[2],
                e1[0] * e2[1] - e1[1] * e2[0],
            ))
            if fn[2] < -0.05:
                continue
            ndotl = max(0.0, fn[0] * light_dir[0] + fn[1] * light_dir[1] + fn[2] * light_dir[2])
            shade = 1.18 if sm.emissive else (0.46 if ndotl < 0.25 else (0.78 if ndotl < 0.65 else 1.04))
            col = (
                min(255, int(r * shade * 255)),
                min(255, int(g * shade * 255)),
                min(255, int(b * shade * 255)),
                255,
            )
            z_avg = (p0[2] + p1[2] + p2[2]) / 3.0
            pts = [(width * 0.5 + p[0] * scale, height * 0.52 - p[1] * scale) for p in (p0, p1, p2)]
            tris_to_draw.append((z_avg, pts, col))

    tris_to_draw.sort(key=lambda t: t[0])
    for _, pts, col in tris_to_draw:
        draw.polygon(pts, fill=col)

    if show_bones and model.bones:
        # Compute world positions of bones and overlay skeleton gizmo
        world_pos: dict[str, Vec3] = {}
        for b in model.bones:
            if b.parent and b.parent in world_pos:
                pp = world_pos[b.parent]
                world_pos[b.name] = (pp[0] + b.pos[0], pp[1] + b.pos[1], pp[2] + b.pos[2])
            else:
                world_pos[b.name] = b.pos
        proj: dict[str, tuple[float, float]] = {}
        for bname, wp in world_pos.items():
            rp = _rot_xyz((wp[0], wp[1] - cy, wp[2]), pitch, yaw, 0.0)
            proj[bname] = (width * 0.5 + rp[0] * scale, height * 0.52 - rp[1] * scale)
        for b in model.bones:
            if b.parent and b.parent in proj:
                draw.line([proj[b.parent], proj[b.name]], fill=(255, 220, 40, 255), width=2)
            px, py = proj[b.name]
            draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(255, 80, 40, 255), outline=(255, 255, 255, 255))

    return img


def render_build_icon_dds(model: ProceduralModel, out_dds: Path | str, size: int = 256) -> Path:
    """Render a crisp 256x256 Build Menu .DDS icon card for a custom 3D model."""
    card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    # Subtle circular sci-fi glow backdrop (transparent corners like NMS build icons)
    draw.ellipse([14, 14, size - 15, size - 15], fill=(22, 34, 54, 215), outline=(95, 190, 255, 230), width=3)
    fg = render_model_view(model, width=size, height=size, yaw_deg=-26.0, pitch_deg=12.0, bg_rgba=(0, 0, 0, 0))
    card.alpha_composite(fg)
    return save_image_as_dds(card, out_dds)


def render_procedural_trio_preview(out_png: Path | str, show_bones: bool = True) -> Path:
    """Render a high-res multi-angle (3/4 + Bones Rig) inspection sheet of procedural 3D models."""
    specs = [
        (build_astromech_droid_model(), "ASTROMECH DROID (5 BONES)"),
        (build_biped_security_droid_model(), "SECURITY DROID (7 BONES)"),
        (build_hover_pram_companion_model(), "HOVER-PRAM COMPANION (5 BONES)"),
    ]
    cw, ch = 360, 420
    canvas = Image.new("RGBA", (cw * 3 + 32, ch * 2 + 24), (12, 16, 26, 255))
    draw = ImageDraw.Draw(canvas)

    for col_i, (mdl, title) in enumerate(specs):
        x0 = 8 + col_i * (cw + 8)
        # Top row: Clean 3/4 view (what it looks like in-game)
        draw.rounded_rectangle([x0, 8, x0 + cw - 1, ch - 1], radius=14, fill=(22, 31, 48, 255), outline=(70, 150, 230, 255), width=2)
        v1 = render_model_view(mdl, width=cw - 16, height=ch - 56, yaw_deg=-26.0, pitch_deg=12.0, bg_rgba=(0, 0, 0, 0), show_bones=False)
        canvas.alpha_composite(v1, (x0 + 8, 12))
        draw.text((x0 + 18, ch - 34), f"{title} — 3/4", fill=(235, 245, 255, 255))

        # Bottom row: Side/Opposite 3/4 view + Bones/Joints Skeleton Overlay
        y1 = ch + 12
        draw.rounded_rectangle([x0, y1, x0 + cw - 1, y1 + ch - 1], radius=14, fill=(20, 26, 40, 255), outline=(230, 180, 60, 255), width=2)
        v2 = render_model_view(mdl, width=cw - 16, height=ch - 56, yaw_deg=32.0, pitch_deg=10.0, bg_rgba=(0, 0, 0, 0), show_bones=show_bones)
        canvas.alpha_composite(v2, (x0 + 8, y1 + 4))
        draw.text((x0 + 18, y1 + ch - 34), f"{title} — SKELETON RIG", fill=(255, 225, 120, 255))

    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


# Backward compatibility aliases
build_r2d2_model = build_astromech_droid_model
build_b1_droid_model = build_biped_security_droid_model
build_grogu_model = build_hover_pram_companion_model

