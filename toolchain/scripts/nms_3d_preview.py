"""CLI: 1:1 NMS In-Engine 3D Binary Previewer & Preflight Validator.

Usage:
  python tools/nms_3d_preview.py --mod-root mods_projects/Turrent/output/MOD ^
      --scene MODELS/ORION/TURRET/ORION_TURRET/ORION_TURRET.SCENE.MBIN ^
      --out preview_turret.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.platform.nms_previewer import (
    inspect_nms_scene,
    render_nms_anim_gif,
    render_nms_inspection_sheet,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="1:1 NMS In-Engine 3D Binary Previewer & Validator")
    ap.add_argument("--mod-root", required=True, help="Root folder of the compiled NMS mod (e.g. output/MOD)")
    ap.add_argument("--scene", required=True, help="Relative or absolute path to .SCENE.MBIN")
    ap.add_argument("--out", required=True, help="Output PNG path for the 4-panel 1:1 inspection sheet")
    ap.add_argument("--anim", default=None, help="Optional .ANIM.MBIN clip name to evaluate (e.g. IDLE)")
    ap.add_argument("--frame", type=int, default=0, help="Animation frame index to evaluate (default: 0)")
    ap.add_argument("--anim-gif", default=None, help="Optional output .GIF path rendering real .ANIM.MBIN bone playback")
    args = ap.parse_args()

    mod_root = Path(args.mod_root).resolve()
    scene_p = Path(args.scene)
    if not scene_p.is_absolute():
        scene_p = mod_root / scene_p

    insp = inspect_nms_scene(scene_p, mod_root)
    out_p = render_nms_inspection_sheet(insp, Path(args.out), anim_name=args.anim, anim_frame=args.frame)

    print(f"=== NMS 1:1 BINARY PREVIEW: {scene_p.name} ===")
    print(f"  Meshes: {len(insp.meshes)} | Verts: {insp.total_verts} | Tris: {insp.total_tris} | Joints: {len(insp.joints)}")
    print(f"  Materials: {len(insp.materials)} | Anims: {insp.anim_clips}")
    for iss in insp.issues:
        print(f"  [{iss.severity}] {iss.code}: {iss.message}")
    print(f"  Saved 1:1 preview -> {out_p}")

    if args.anim_gif:
        clip = args.anim or (insp.anim_clips[0][0] if insp.anim_clips else "IDLE")
        gif_p = render_nms_anim_gif(insp, Path(args.anim_gif), anim_name=clip)
        print(f"  Saved 1:1 animated GIF ({clip}) -> {gif_p}")

    return 0 if insp.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

