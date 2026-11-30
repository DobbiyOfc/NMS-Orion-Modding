"""CLI: Automatic No Man's Sky 256x256 `.DDS` Icon Generator.

Examples:
  # Auto-infer sci-fi icon from item name + rarity tier
  python tools/generate_nms_icon.py --name "CRISTAL KYBER" --tier legendary --out my_icon.dds --png preview.png

  # Explicit preset (crystal, orion, chip, droid, weapon, fuel, shield, scanner, pet, cube)
  python tools/generate_nms_icon.py --preset scanner --tier rare --out scanner.dds

  # Wrap any PNG/JPG inside an NMS sci-fi rarity frame and export straight to .DDS
  python tools/generate_nms_icon.py --image art.png --tier epic --out art.dds
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.platform.icon_generator import TIER_PALETTES, generate_nms_icon, infer_icon_preset


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate NMS-style 256x256 BGRA8 .DDS icons automatically")
    parser.add_argument("--out", "-o", required=True, help="Output .DDS path")
    parser.add_argument("--name", default="", help="Item name/hint used when --preset=auto")
    parser.add_argument(
        "--preset",
        default="auto",
        choices=["auto", "crystal", "orion", "chip", "droid", "weapon", "fuel", "shield", "scanner", "pet", "cube"],
        help="Vector sci-fi emblem preset (default: auto)",
    )
    parser.add_argument("--tier", default="rare", choices=sorted(TIER_PALETTES.keys()), help="NMS rarity frame color")
    parser.add_argument("--image", default=None, help="Optional PNG/JPG/WEBP to frame and convert to .DDS")
    parser.add_argument("--png", default=None, help="Optional preview .PNG output path")
    args = parser.parse_args()

    resolved_preset = infer_icon_preset(args.name) if args.preset == "auto" else args.preset
    out_path = generate_nms_icon(
        args.out,
        preset=args.preset,
        tier=args.tier,
        hint_text=args.name,
        source_image=args.image,
        also_save_png=args.png,
    )
    print(f"[OrionIcon] Generated {out_path} (preset={resolved_preset}, tier={args.tier}, 256x256 BGRA8 DDS)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

