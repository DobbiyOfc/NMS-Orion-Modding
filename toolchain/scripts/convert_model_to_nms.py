"""CLI: Orion Universal 3D-to-NMS Model Converter.

Converts any local 3D model (.obj, .glb, .gltf, .stl, .zip) into a 100% in-game
verified No Man's Sky v5.x/6.x model + ready-to-play BaseBuilding mod!

Example:
  python tools/convert_model_to_nms.py --input my_droid.glb --id MY_DROID --name "MEU DROIDE" --height 1.8 --install
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir
from toolchain.platform.model_converter import convert_to_nms_mod


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Orion Universal 3D-to-NMS Converter (OBJ/GLB/GLTF/STL/ZIP -> NMS Mod)"
    )
    parser.add_argument("--input", "-i", required=True, help="Path to local .obj, .glb, .gltf, .stl, or .zip model")

    parser.add_argument("--id", required=True, help="NMS Product/Part ID (max 15 ASCII chars, e.g. CUSTOM_TURRET)")
    parser.add_argument("--name", default=None, help="Display name in Build Menu (e.g. 'CUSTOM DEFENSE UNIT')")
    parser.add_argument("--subtitle", default="Custom Orion 3D Model", help="Build Menu subtitle")
    parser.add_argument("--desc", default="Custom 3D model converted automatically via the Orion Universal 3D-to-NMS Converter.", help="Build Menu description")
    parser.add_argument("--height", type=float, default=1.6, help="Normalized height in meters (default: 1.6)")
    parser.add_argument("--rot-x", type=float, default=0.0, help="Pre-rotation around X axis in degrees (e.g. -90 for Z-up STL)")
    parser.add_argument("--rot-y", type=float, default=0.0, help="Pre-rotation around Y axis in degrees")
    parser.add_argument("--anim", choices=["none", "auto", "hover", "spin"], default="auto", help="Animation preset or auto-extract from glTF/GLB (default: auto)")
    parser.add_argument("--textures-dir", default=None, help="Optional folder of PBR textures (BaseColor/Normal/Roughness/Metallic/AO/Emissive -> DXT1+ATI2 .DDS)")
    parser.add_argument("--tex-size", type=int, default=512, help="Output power-of-two .DDS resolution (default: 512)")
    parser.add_argument("--preview", default=None, help="Optional PNG path to render 1:1 NMS binary preview + preflight audit")
    parser.add_argument("--out", "-o", default=None, help="Output mod directory (default: mods_projects/<ID>/output/MOD)")
    parser.add_argument("--assets-only", action="store_true", help="Only export 3D MBINs + DDS icon (skip BaseBuilding tables)")
    parser.add_argument("--install", action="store_true", help="Auto-copy built mod into NMS GAMEDATA/MODS/<ID>")

    args = parser.parse_args()
    source = args.input
    out_dir = Path(args.out) if args.out else (REPO_ROOT / "mods_projects" / args.id.upper() / "output" / "MOD")

    result = convert_to_nms_mod(
        source=source,
        model_id=args.id,
        out_mod_dir=out_dir,
        display_name=args.name,
        subtitle=args.subtitle,
        description=args.desc,
        target_height=args.height,
        rotate_x_deg=args.rot_x,
        rotate_y_deg=args.rot_y,
        textures_dir=args.textures_dir,
        texture_size=args.tex_size,
        make_buildable=not args.assets_only,
        auto_animate=args.anim,
        preview_out=args.preview,
    )

    print(json.dumps({
        "status": "OK",
        "model_id": result["model_id"],
        "submeshes": result["submeshes"],
        "vertices": result["vertices"],
        "triangles": result["triangles"],
        "pbr_textured": result["pbr_textured"],
        "preflight_passed": result["preflight_passed"],
        "preview_png": result["preview_png"],
        "out_mod_dir": result["out_mod_dir"],
        "file_count": len(result["files"]),
    }, indent=2, ensure_ascii=False))

    if args.install:
        nms_dir = detect_nms_game_dir()
        if not nms_dir:
            print("[WARN] NMS directory not detected; skipping --install.", file=sys.stderr)
            return 1
        dst = nms_dir / "GAMEDATA" / "MODS" / result["model_id"]
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(out_dir, dst)
        print(f"[INSTALLED] {dst}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

