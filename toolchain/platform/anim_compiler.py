"""Native No Man's Sky `.ANIM.MBIN` (`cTkAnimMetadata`) & `cTkAnimationComponentData` Compiler.

Implements the NMS v5.x/6.x compressed quaternion encoder/decoder (3x uint16
smallest-three packing), frame-by-frame node tracks, and reusable procedural
bone animations for robots, turrets, hover-prams, and companions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from toolchain.mbin import MBINDocument, MBINHeader, SchemaRegistry, write_mbin
from toolchain.mbin.types import MBIN_MAGIC_V3300

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]  # (x, y, z, w)


def _quat_mul(a: Quat, b: Quat) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def euler_deg_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> Quat:
    """Convert XYZ Euler angles in degrees to a unit quaternion (x, y, z, w)."""
    hx = math.radians(rx_deg) * 0.5
    hy = math.radians(ry_deg) * 0.5
    hz = math.radians(rz_deg) * 0.5
    cx, sx = math.cos(hx), math.sin(hx)
    cy, sy = math.cos(hy), math.sin(hy)
    cz, sz = math.cos(hz), math.sin(hz)
    # Z * Y * X
    qw = cx * cy * cz + sx * sy * sz
    qx = sx * cy * cz - cx * sy * sz
    qy = cx * sy * cz + sx * cy * sz
    qz = cx * cy * sz - sx * sy * cz
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n < 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    return (qx / n, qy / n, qz / n, qw / n)


def pack_nms_anim_quat(q: Quat) -> tuple[int, int, int]:
    """Pack unit quaternion (x, y, z, w) into NMS's exact 3x uint16 smallest-three format."""
    qx, qy, qz, qw = q
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n < 1e-8:
        qx, qy, qz, qw = 0.0, 0.0, 0.0, 1.0
    else:
        qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n

    comps = [qx, qy, qz, qw]
    drop_idx = max(range(4), key=lambda i: abs(comps[i]))
    # Ensure dropped component is positive (q == -q)
    if comps[drop_idx] < 0.0:
        comps = [-c for c in comps]

    rem = [comps[i] for i in range(4) if i != drop_idx]
    scale = math.sqrt(2.0)
    enc = [max(0, min(0x7FFF, int(round(0x3FFF * (scale * v + 1.0))))) for v in rem]

    # Encode drop_code = 3 - drop_idx into MSB of enc[0] and enc[1]
    drop_code = 3 - drop_idx
    enc[0] |= ((drop_code >> 1) & 1) << 15
    enc[1] |= (drop_code & 1) << 15
    return (enc[0], enc[1], enc[2])


def unpack_nms_anim_quat(u0: int, u1: int, u2: int) -> Quat:
    """Inverse of `pack_nms_anim_quat` (for round-trip self-verification)."""
    drop_code = ((u0 >> 15) << 1) | (u1 >> 15)
    c0, c1, c2 = (u0 & 0x7FFF), (u1 & 0x7FFF), (u2 & 0x7FFF)
    inv = (1.0 / 0x3FFF) / math.sqrt(2.0)
    a = (c0 - 0x3FFF) * inv
    b = (c1 - 0x3FFF) * inv
    c = (c2 - 0x3FFF) * inv
    d = math.sqrt(max(0.0, 1.0 - a * a - b * b - c * c))
    if drop_code == 0:
        return (a, b, c, d)
    if drop_code == 1:
        return (a, b, d, c)
    if drop_code == 2:
        return (a, d, b, c)
    return (d, a, b, c)


def quat_to_euler_deg(q: Quat) -> Vec3:
    """Convert unit quaternion (x, y, z, w) to XYZ Euler angles in degrees."""
    qx, qy, qz, qw = q
    sinr_cosp = 2.0 * (qw * qx + qy * qz)
    cosr_cosp = 1.0 - 2.0 * (qx * qx + qy * qy)
    rx = math.atan2(sinr_cosp, cosr_cosp)

    sinp = 2.0 * (qw * qy - qz * qx)
    if abs(sinp) >= 1.0:
        ry = math.copysign(math.pi * 0.5, sinp)
    else:
        ry = math.asin(sinp)

    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    rz = math.atan2(siny_cosp, cosy_cosp)
    return (round(math.degrees(rx), 2), round(math.degrees(ry), 2), round(math.degrees(rz), 2))


def extract_anim_clip_tracks(anim_data: dict[str, Any], max_keys: int = 8) -> list[dict[str, Any]]:
    """Extract editable keyframe tracks per animated node from a parsed `cTkAnimMetadata` dict."""
    fcount = max(1, int(anim_data.get("FrameCount", 1)))
    anim_frames = anim_data.get("AnimFrameData", [])
    still = anim_data.get("StillFrameData", {})
    node_data = anim_data.get("NodeData", [])

    sample_n = min(max(2, max_keys), fcount)
    if fcount == 1:
        sample_frames = [0]
    else:
        sample_frames = sorted(set(round(i * (fcount - 1) / (sample_n - 1)) for i in range(sample_n)))

    def _get_vec3(arr: list[Any], idx: int) -> Optional[Vec3]:
        if not arr or idx < 0:
            return None
        if isinstance(arr[0], dict):
            if idx < len(arr):
                it = arr[idx]
                return (float(it.get("X", 0.0)), float(it.get("Y", 0.0)), float(it.get("Z", 0.0)))
            return None
        if idx * 3 + 2 < len(arr):
            return (float(arr[idx * 3]), float(arr[idx * 3 + 1]), float(arr[idx * 3 + 2]))
        return None

    def _vec3_count(arr: list[Any]) -> int:
        if not arr:
            return 0
        return len(arr) if isinstance(arr[0], dict) else (len(arr) // 3)

    tracks: list[dict[str, Any]] = []
    for nd in node_data:
        nname = str(nd.get("Node", ""))
        ti = int(nd.get("TransIndex", -1))
        ri = int(nd.get("RotIndex", -1))
        if not nname:
            continue
        # Skip completely static bones unless no animated bones exist
        is_animated = False
        kfs: list[dict[str, Any]] = []
        prev_rot: Optional[Vec3] = None
        for fidx in sample_frames:
            cur = anim_frames[fidx] if fidx < len(anim_frames) else {}
            a_t = cur.get("Translations", [])
            a_r = cur.get("Rotations", [])
            s_t = still.get("Translations", [])
            s_r = still.get("Rotations", [])
            a_t_cnt = _vec3_count(a_t)

            pos_v: Optional[Vec3] = None
            if ti >= 0:
                if ti < a_t_cnt:
                    pos_v = _get_vec3(a_t, ti)
                    is_animated = True
                else:
                    pos_v = _get_vec3(s_t, ti - a_t_cnt)

            rot_deg: Vec3 = (0.0, 0.0, 0.0)
            if ri >= 0:
                if ri * 3 + 2 < len(a_r):
                    q = unpack_nms_anim_quat(int(a_r[ri * 3]) & 0xFFFF, int(a_r[ri * 3 + 1]) & 0xFFFF, int(a_r[ri * 3 + 2]) & 0xFFFF)
                    rot_deg = quat_to_euler_deg(q)
                    is_animated = True
                else:
                    sri = ri - (len(a_r) // 3)
                    if 0 <= sri and sri * 3 + 2 < len(s_r):
                        q = unpack_nms_anim_quat(int(s_r[sri * 3]) & 0xFFFF, int(s_r[sri * 3 + 1]) & 0xFFFF, int(s_r[sri * 3 + 2]) & 0xFFFF)
                        rot_deg = quat_to_euler_deg(q)
            if prev_rot is not None and rot_deg != prev_rot:
                is_animated = True
            prev_rot = rot_deg
            kf_entry: dict[str, Any] = {"frame": fidx, "rot_deg": list(rot_deg)}
            if pos_v is not None:
                kf_entry["pos"] = [round(pos_v[0], 4), round(pos_v[1], 4), round(pos_v[2], 4)]
            kfs.append(kf_entry)

        if is_animated:
            tracks.append({"bone": nname, "frames": fcount, "keyframes": kfs})

    return tracks


@dataclass
class AnimNodeTrack:
    """Animation keyframes for a single named scene node (LOCATOR / JOINT / MESH)."""
    node_name: str
    translations: list[Vec3] = field(default_factory=list)   # 1 entry (still) or frame_count entries
    rotations: list[Quat] = field(default_factory=list)      # 1 entry (still) or frame_count entries
    scales: list[Vec3] = field(default_factory=list)         # 1 entry (still) or frame_count entries


@dataclass
class AnimClip:
    """Complete NMS animation clip ready to compile to `.ANIM.MBIN`."""
    name: str = "IDLE"
    frame_count: int = 90
    has_30hz: bool = True
    tracks: list[AnimNodeTrack] = field(default_factory=list)
    anim_type: str = "Loop"  # "Loop" | "OneShot" | "OneShotReset"
    speed: float = 1.0


def build_anim_metadata_dict(clip: AnimClip) -> dict[str, Any]:
    """Build a `cTkAnimMetadata` dictionary from an `AnimClip` without touching disk."""
    fc = max(2, int(clip.frame_count))

    # Classify each track's channels as animated (>1 frame) vs still (constant)
    anim_rot_nodes: list[AnimNodeTrack] = []
    still_rot_nodes: list[AnimNodeTrack] = []
    anim_trans_nodes: list[AnimNodeTrack] = []
    still_trans_nodes: list[AnimNodeTrack] = []
    anim_scale_nodes: list[AnimNodeTrack] = []
    still_scale_nodes: list[AnimNodeTrack] = []

    for tr in clip.tracks:
        if len(tr.rotations) > 1:
            anim_rot_nodes.append(tr)
        else:
            still_rot_nodes.append(tr)
        if len(tr.translations) > 1:
            anim_trans_nodes.append(tr)
        else:
            still_trans_nodes.append(tr)
        if len(tr.scales) > 1:
            anim_scale_nodes.append(tr)
        else:
            still_scale_nodes.append(tr)

    rot_idx_map: dict[str, int] = {}
    for i, tr in enumerate(anim_rot_nodes):
        rot_idx_map[tr.node_name] = i
    for i, tr in enumerate(still_rot_nodes):
        rot_idx_map[tr.node_name] = len(anim_rot_nodes) + i

    trans_idx_map: dict[str, int] = {}
    for i, tr in enumerate(anim_trans_nodes):
        trans_idx_map[tr.node_name] = i
    for i, tr in enumerate(still_trans_nodes):
        trans_idx_map[tr.node_name] = len(anim_trans_nodes) + i

    scale_idx_map: dict[str, int] = {}
    for i, tr in enumerate(anim_scale_nodes):
        scale_idx_map[tr.node_name] = i
    for i, tr in enumerate(still_scale_nodes):
        scale_idx_map[tr.node_name] = len(anim_scale_nodes) + i

    node_data = [
        {
            "Node": tr.node_name,
            "RotIndex": rot_idx_map[tr.node_name],
            "TransIndex": trans_idx_map[tr.node_name],
            "ScaleIndex": scale_idx_map[tr.node_name],
        }
        for tr in clip.tracks
    ]

    still_rots: list[int] = []
    for tr in still_rot_nodes:
        q = tr.rotations[0] if tr.rotations else (0.0, 0.0, 0.0, 1.0)
        still_rots.extend(pack_nms_anim_quat(q))

    still_trans = [
        {"X": (tr.translations[0][0] if tr.translations else 0.0),
         "Y": (tr.translations[0][1] if tr.translations else 0.0),
         "Z": (tr.translations[0][2] if tr.translations else 0.0)}
        for tr in still_trans_nodes
    ]
    still_scales = [
        {"X": (tr.scales[0][0] if tr.scales else 1.0),
         "Y": (tr.scales[0][1] if tr.scales else 1.0),
         "Z": (tr.scales[0][2] if tr.scales else 1.0)}
        for tr in still_scale_nodes
    ]

    anim_frames: list[dict[str, Any]] = []
    for f in range(fc):
        f_rots: list[int] = []
        for tr in anim_rot_nodes:
            q = tr.rotations[min(f, len(tr.rotations) - 1)]
            f_rots.extend(pack_nms_anim_quat(q))
        f_trans = []
        for tr in anim_trans_nodes:
            t = tr.translations[min(f, len(tr.translations) - 1)]
            f_trans.append({"X": t[0], "Y": t[1], "Z": t[2]})
        f_scales = []
        for tr in anim_scale_nodes:
            s = tr.scales[min(f, len(tr.scales) - 1)]
            f_scales.append({"X": s[0], "Y": s[1], "Z": s[2]})
        anim_frames.append({
            "Rotations": f_rots,
            "Translations": f_trans,
            "Scales": f_scales,
        })

    return {
        "StillFrameData": {
            "Rotations": still_rots,
            "Translations": still_trans,
            "Scales": still_scales,
        },
        "AnimFrameData": anim_frames,
        "NodeData": node_data,
        "FrameCount": fc,
        "NodeCount": len(node_data),
        "Has30HzFrames": bool(clip.has_30hz),
    }


def compile_anim_mbin(
    clip: AnimClip,
    out_path: Path | str,
    registry: Optional[SchemaRegistry] = None,
) -> Path:
    """Compile an `AnimClip` into a valid NMS `cTkAnimMetadata` `.ANIM.MBIN`."""
    reg = registry or SchemaRegistry.load_or_extract()
    schema = reg.get_by_name("cTkAnimMetadata")
    assert schema is not None, "cTkAnimMetadata schema missing"

    doc = MBINDocument(
        template_name="cTkAnimMetadata",
        header=MBINHeader(magic=MBIN_MAGIC_V3300, name_hash=schema.name_hash, guid=schema.guid),
        data=build_anim_metadata_dict(clip),
    )
    return write_mbin(doc, out_path, reg)


def build_animation_component_dict(
    idle_filename: str,
    idle_frame_count: int = 90,
    idle_name: str = "IDLE",
    extra_anims: Optional[list[dict[str, Any]]] = None,
    idle_anim_type: str = "Loop",
    idle_speed: float = 1.0,
) -> dict[str, Any]:
    """Build a `cTkAnimationComponentData` ClassPointer dict for a model's `.ENTITY.MBIN`."""

    def _anim_entry(anim_id: str, vpath: str, fcount: int, anim_type: str = "Loop", speed: float = 1.0) -> dict[str, Any]:
        return {
            "Anim": anim_id,
            "Filename": vpath.replace("\\", "/"),
            "AnimType": anim_type,
            "AnimGroupOverride": False,
            "Priority": 0,
            "FrameStart": 0,
            "FrameEnd": int(fcount),
            "FrameEndGame": 0,
            "StartNode": "",
            "ExtraStartNodes": [],
            "AdditiveBaseAnim": "",
            "AdditiveBaseFrame": 0.0,
            "Mask": "",
            "AdditionalMasks": [],
            "OffsetMin": 0.0,
            "OffsetMax": 0.0,
            "Delay": 0.0,
            "Speed": float(speed),
            "ActionStartFrame": 0.0,
            "ActionFrame": -1.0,
            "Actions": [],
            "CreatureSize": "AllSizes",
            "Notifies": [],
            "LimbPlants": [],
            "Additive": False,
            "Mirrored": False,
            "Active": True,
            "Has30HzFrames": True,
            "GameData": {
                "RootMotion": "None",
                "BlockPlayerMovement": False,
                "BlockPlayerWeapon": "Unblocked",
            },
        }

    anims_list = []
    if extra_anims:
        for ea in extra_anims:
            anims_list.append(_anim_entry(
                ea["name"],
                ea["filename"],
                ea.get("frame_count", 90),
                ea.get("anim_type", "Loop"),
                ea.get("speed", 1.0),
            ))

    return {
        "__template__": "cTkAnimationComponentData",
        "Idle": _anim_entry(idle_name, idle_filename, idle_frame_count, idle_anim_type, idle_speed),
        "Anims": anims_list,
        "AnimGroup": "",
        "AnimLibraries": [],
        "Trees": [],
        "JointLODOverrides": [],
        "LimbJointMappings": [],
        "RandomOneShots": [],
        "NetSyncAnimations": False,
    }


# ============================================================================
# Reusable Procedural Bone Animation Presets (30Hz Smooth Looping Clips)
# ============================================================================
def make_r2d2_idle_clip(bones_pos: dict[str, Vec3], frames: int = 90) -> AnimClip:
    """R2-D2: dome head scans left/right (+42° <-> -42°) with gentle astromech body sway."""
    dome_rots: list[Quat] = []
    body_rots: list[Quat] = []
    for f in range(frames):
        t = (2.0 * math.pi * f) / frames
        yaw = 42.0 * math.sin(t) + 12.0 * math.sin(2.0 * t)
        dome_rots.append(euler_deg_to_quat(0.0, yaw, 0.0))
        sway_z = 3.0 * math.sin(2.0 * t)
        body_rots.append(euler_deg_to_quat(0.0, 0.0, sway_z))

    return AnimClip(
        name="IDLE",
        frame_count=frames,
        tracks=[
            AnimNodeTrack("BODY_JNT", translations=[bones_pos.get("BODY_JNT", (0.0, 0.56, 0.0))], rotations=body_rots, scales=[(1.0, 1.0, 1.0)]),
            AnimNodeTrack("DOME_HEAD_JNT", translations=[bones_pos.get("DOME_HEAD_JNT", (0.0, 0.28, 0.0))], rotations=dome_rots, scales=[(1.0, 1.0, 1.0)]),
        ],
    )


def make_b1_droid_idle_clip(bones_pos: dict[str, Vec3], frames: int = 90) -> AnimClip:
    """B1 Battle Droid: tactical perimeter guard — head scans left/right, spine breathes, blaster steadies."""
    head_rots: list[Quat] = []
    spine_rots: list[Quat] = []
    arm_rots: list[Quat] = []
    for f in range(frames):
        t = (2.0 * math.pi * f) / frames
        head_yaw = 28.0 * math.sin(t)
        head_pitch = 4.0 * math.sin(2.0 * t)
        head_rots.append(euler_deg_to_quat(head_pitch, head_yaw, 0.0))
        spine_rots.append(euler_deg_to_quat(2.0 * math.sin(t), 4.0 * math.sin(t), 0.0))
        arm_rots.append(euler_deg_to_quat(-5.0 * math.sin(t), 0.0, 0.0))

    return AnimClip(
        name="IDLE",
        frame_count=frames,
        tracks=[
            AnimNodeTrack("SPINE_JNT", translations=[bones_pos.get("SPINE_JNT", (0.0, 0.36, 0.0))], rotations=spine_rots, scales=[(1.0, 1.0, 1.0)]),
            AnimNodeTrack("HEAD_JNT", translations=[bones_pos.get("HEAD_JNT", (0.0, 0.36, 0.02))], rotations=head_rots, scales=[(1.0, 1.0, 1.0)]),
            AnimNodeTrack("RIGHT_ARM_JNT", translations=[bones_pos.get("RIGHT_ARM_JNT", (0.22, 0.09, 0.02))], rotations=arm_rots, scales=[(1.0, 1.0, 1.0)]),
        ],
    )


def make_grogu_idle_clip(bones_pos: dict[str, Vec3], frames: int = 90) -> AnimClip:
    """Grogu in Hover-Pram: smooth antigravity hover bob (+/- 0.14m) + gentle tilt + curious head look."""
    base_pram = bones_pos.get("HOVER_PRAM_JNT", (0.0, 0.72, 0.0))
    pram_trans: list[Vec3] = []
    pram_rots: list[Quat] = []
    grogu_rots: list[Quat] = []
    for f in range(frames):
        t = (2.0 * math.pi * f) / frames
        bob_y = 0.14 * math.sin(t)
        pram_trans.append((base_pram[0], base_pram[1] + bob_y, base_pram[2]))
        pram_rots.append(euler_deg_to_quat(4.0 * math.sin(t), 8.0 * math.cos(t), 3.5 * math.sin(t)))
        grogu_rots.append(euler_deg_to_quat(3.0 * math.sin(2.0 * t), 22.0 * math.sin(t), 0.0))

    return AnimClip(
        name="IDLE",
        frame_count=frames,
        tracks=[
            AnimNodeTrack("HOVER_PRAM_JNT", translations=pram_trans, rotations=pram_rots, scales=[(1.0, 1.0, 1.0)]),
            AnimNodeTrack("GROGU_HEAD_JNT", translations=[bones_pos.get("GROGU_HEAD_JNT", (0.0, 0.28, 0.05))], rotations=grogu_rots, scales=[(1.0, 1.0, 1.0)]),
        ],
    )


def make_hover_preset_clip(node_name: str = "CENTER_JNT", base_pos: Vec3 = (0.0, 0.8, 0.0), frames: int = 90) -> AnimClip:
    """Generic reusable hover/levitation animation preset for any Orion mod model."""
    trans, rots = [], []
    for f in range(frames):
        t = (2.0 * math.pi * f) / frames
        trans.append((base_pos[0], base_pos[1] + 0.12 * math.sin(t), base_pos[2]))
        rots.append(euler_deg_to_quat(3.0 * math.sin(t), 10.0 * math.sin(t), 0.0))
    return AnimClip(
        name="IDLE",
        frame_count=frames,
        tracks=[AnimNodeTrack(node_name, translations=trans, rotations=rots, scales=[(1.0, 1.0, 1.0)])],
    )


def make_turret_clips(
    bones_pos: dict[str, Vec3],
    radar_bone: Optional[str] = "JNT_radar",
    frames_idle: int = 120,
) -> list[AnimClip]:
    """Build NMS turret IDLE/DEPLOY/RETRACT clips.

    Animates ONLY `radar_bone` (if present in `bones_pos`) so `JointBase` and `JointBarrel`
    remain 100% free for `cGcTurretComponentData` auto-aiming without fighting IDLE!
    """
    active_radar = radar_bone if (radar_bone and radar_bone in bones_pos) else None
    if active_radar:
        idle = AnimBuilder("IDLE", frames=frames_idle, bones_pos=bones_pos).spin(active_radar, axis="Y", turns=1.0).build()
        deploy = AnimBuilder("DEPLOY", frames=30, bones_pos=bones_pos).spin(active_radar, axis="Y", turns=0.5).build()
        retract = AnimBuilder("RETRACT", frames=30, bones_pos=bones_pos).spin(active_radar, axis="Y", turns=0.25).build()
        return [idle, deploy, retract]

    fallback_node = next(iter(bones_pos.keys()), "J_Root")
    base_pos = bones_pos.get(fallback_node, (0.0, 0.0, 0.0))
    still_track = AnimNodeTrack(
        node_name=fallback_node,
        translations=[base_pos],
        rotations=[(0.0, 0.0, 0.0, 1.0)],
        scales=[(1.0, 1.0, 1.0)],
    )
    return [
        AnimClip(name="IDLE", frame_count=frames_idle, tracks=[still_track]),
        AnimClip(name="DEPLOY", frame_count=30, tracks=[still_track]),
        AnimClip(name="RETRACT", frame_count=30, tracks=[still_track]),
    ]


# ============================================================================
# Modular Fluent Animation Builder (`AnimBuilder`) — For Any Orion Mod!
# ============================================================================
class AnimBuilder:
    """Fluent, high-level builder for NMS `.ANIM.MBIN` clips (oscillate, spin, keyframes, JSON).

    Example:
        clip = (
            AnimBuilder("IDLE", frames=90, bones_pos=bpos)
            .oscillate_rot("DOME_HEAD_JNT", yaw_deg=40.0)
            .oscillate_pos("HOVER_PRAM_JNT", dy=0.14)
            .spin("RADAR_JNT", axis="Y", turns=1)
            .build()
        )
    """

    def __init__(
        self,
        name: str = "IDLE",
        frames: int = 90,
        bones_pos: Optional[dict[str, Vec3]] = None,
        has_30hz: bool = True,
        anim_type: str = "Loop",
        speed: float = 1.0,
        bones_rot: Optional[dict[str, Vec3]] = None,
    ) -> None:
        self.name = name.upper()
        self.frames = max(2, int(frames))
        self.bones_pos: dict[str, Vec3] = dict(bones_pos or {})
        self.bones_rot: dict[str, Vec3] = dict(bones_rot or {})
        self.has_30hz = has_30hz
        self.anim_type = anim_type
        self.speed = float(speed)
        self._trans: dict[str, list[Vec3]] = {}
        self._rots: dict[str, list[Quat]] = {}
        self._scales: dict[str, list[Vec3]] = {}

    def _base_pos(self, bone: str, base_pos: Optional[Vec3]) -> Vec3:
        if base_pos is not None:
            return base_pos
        return self.bones_pos.get(bone, (0.0, 0.0, 0.0))

    def oscillate_pos(
        self,
        bone: str,
        dx: float = 0.0,
        dy: float = 0.0,
        dz: float = 0.0,
        cycles: float = 1.0,
        base_pos: Optional[Vec3] = None,
    ) -> "AnimBuilder":
        """Smooth sinusoidal translation loop on `bone`."""
        bx, by, bz = self._base_pos(bone, base_pos)
        self._trans[bone] = [
            (
                bx + dx * math.sin(2.0 * math.pi * cycles * f / self.frames),
                by + dy * math.sin(2.0 * math.pi * cycles * f / self.frames),
                bz + dz * math.sin(2.0 * math.pi * cycles * f / self.frames),
            )
            for f in range(self.frames)
        ]
        return self

    def oscillate_rot(
        self,
        bone: str,
        pitch_deg: float = 0.0,
        yaw_deg: float = 0.0,
        roll_deg: float = 0.0,
        cycles: float = 1.0,
    ) -> "AnimBuilder":
        """Smooth sinusoidal rotation loop (Euler XYZ degrees) on `bone`."""
        self._rots[bone] = [
            euler_deg_to_quat(
                pitch_deg * math.sin(2.0 * math.pi * cycles * f / self.frames),
                yaw_deg * math.sin(2.0 * math.pi * cycles * f / self.frames),
                roll_deg * math.sin(2.0 * math.pi * cycles * f / self.frames),
            )
            for f in range(self.frames)
        ]
        return self

    def spin(self, bone: str, axis: str = "Y", turns: float = 1.0) -> "AnimBuilder":
        """Continuous 360-degree spin on `bone` along X, Y, or Z axis."""
        ax = axis.upper()
        rots: list[Quat] = []
        for f in range(self.frames):
            ang = 360.0 * turns * (f / self.frames)
            if ax == "X":
                rots.append(euler_deg_to_quat(ang, 0.0, 0.0))
            elif ax == "Z":
                rots.append(euler_deg_to_quat(0.0, 0.0, ang))
            else:
                rots.append(euler_deg_to_quat(0.0, ang, 0.0))
        self._rots[bone] = rots
        return self

    def keyframes(
        self,
        bone: str,
        keys: list[dict[str, Any]],
        base_pos: Optional[Vec3] = None,
    ) -> "AnimBuilder":
        """Linearly interpolate custom keyframes: `[{'frame': 0, 'pos': [0,0,0], 'rot_deg': [0,0,0], 'scale': [1,1,1]}, ...]`."""
        if not keys:
            return self
        ks = sorted(keys, key=lambda k: int(k["frame"]))
        bp = self._base_pos(bone, base_pos)

        def _interp_vec(key_name: str, default: Vec3) -> list[Vec3]:
            has_any = any(key_name in k for k in ks)
            if not has_any:
                return []
            pts = [
                (int(k["frame"]), tuple(float(x) for x in k[key_name]) if key_name in k else default)
                for k in ks
            ]
            out: list[Vec3] = []
            for f in range(self.frames):
                if f <= pts[0][0]:
                    out.append(pts[0][1])
                elif f >= pts[-1][0]:
                    out.append(pts[-1][1])
                else:
                    for i in range(len(pts) - 1):
                        f0, v0 = pts[i]
                        f1, v1 = pts[i + 1]
                        if f0 <= f <= f1:
                            u = (f - f0) / max(f1 - f0, 1)
                            out.append((
                                v0[0] + (v1[0] - v0[0]) * u,
                                v0[1] + (v1[1] - v0[1]) * u,
                                v0[2] + (v1[2] - v0[2]) * u,
                            ))
                            break
            return out

        p_list = _interp_vec("pos", bp)
        if p_list:
            self._trans[bone] = p_list
        r_list = _interp_vec("rot_deg", (0.0, 0.0, 0.0))
        if r_list:
            rest_deg = self.bones_rot.get(bone, (0.0, 0.0, 0.0))
            if any(abs(a) > 1e-4 for a in rest_deg):
                q_rest = euler_deg_to_quat(*rest_deg)
                self._rots[bone] = [_quat_mul(euler_deg_to_quat(rx, ry, rz), q_rest) for (rx, ry, rz) in r_list]
            else:
                self._rots[bone] = [euler_deg_to_quat(rx, ry, rz) for (rx, ry, rz) in r_list]
        s_list = _interp_vec("scale", (1.0, 1.0, 1.0))
        if s_list:
            self._scales[bone] = s_list
        return self

    @classmethod
    def from_dict(cls, spec: dict[str, Any], bones_pos: Optional[dict[str, Vec3]] = None) -> "AnimClip":
        """Build an `AnimClip` from a declarative JSON dictionary (for `orion_mod.json`)."""
        b = cls(
            name=spec.get("name", "IDLE"),
            frames=int(spec.get("frames", 90)),
            bones_pos=bones_pos,
            has_30hz=bool(spec.get("has_30hz", True)),
            anim_type=str(spec.get("anim_type", "Loop")),
            speed=float(spec.get("speed", 1.0)),
        )
        for tr in spec.get("tracks", []):
            bone = tr["bone"]
            if any(k in tr for k in ("dx", "dy", "dz")):
                b.oscillate_pos(
                    bone,
                    dx=float(tr.get("dx", 0.0)),
                    dy=float(tr.get("dy", 0.0)),
                    dz=float(tr.get("dz", 0.0)),
                    cycles=float(tr.get("cycles", 1.0)),
                )
            if any(k in tr for k in ("pitch_deg", "yaw_deg", "roll_deg")):
                b.oscillate_rot(
                    bone,
                    pitch_deg=float(tr.get("pitch_deg", 0.0)),
                    yaw_deg=float(tr.get("yaw_deg", 0.0)),
                    roll_deg=float(tr.get("roll_deg", 0.0)),
                    cycles=float(tr.get("cycles", 1.0)),
                )
            if "spin_axis" in tr:
                b.spin(bone, axis=str(tr["spin_axis"]), turns=float(tr.get("turns", 1.0)))
            if "keyframes" in tr:
                b.keyframes(bone, tr["keyframes"])
        return b.build()

    def build(self) -> AnimClip:
        """Finalize and return an `AnimClip` ready for `compile_anim_mbin` or `compile_to_nms`."""
        all_bones = sorted(set(self._trans.keys()) | set(self._rots.keys()) | set(self._scales.keys()))
        tracks: list[AnimNodeTrack] = []
        for bone in all_bones:
            tracks.append(AnimNodeTrack(
                node_name=bone,
                translations=self._trans.get(bone, [self.bones_pos.get(bone, (0.0, 0.0, 0.0))]),
                rotations=self._rots.get(bone, [(0.0, 0.0, 0.0, 1.0)]),
                scales=self._scales.get(bone, [(1.0, 1.0, 1.0)]),
            ))
        return AnimClip(
            name=self.name,
            frame_count=self.frames,
            has_30hz=self.has_30hz,
            tracks=tracks,
            anim_type=self.anim_type,
            speed=self.speed,
        )

