"""CLI: Build & Install ANY Orion Mod from a declarative `orion_mod.json` manifest.

Example:
  python tools/build_orion_mod.py mods_projects/MyMod/orion_mod.json --install
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.platform.mod_sdk import OrionModBuilder


def main() -> int:
    parser = argparse.ArgumentParser(description="Build any No Man's Sky mod from an Orion JSON manifest")
    parser.add_argument("manifest", help="Path to orion_mod.json")
    parser.add_argument("--out", "-o", default=None, help="Optional custom output MOD directory")
    parser.add_argument("--install", action="store_true", help="Install compiled mod to NMS GAMEDATA/MODS/<mod_name>")
    args = parser.parse_args()

    builder = OrionModBuilder.from_manifest(args.manifest, out_mod_dir=args.out)
    report = builder.build()
    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.install:
        dst = builder.install()
        print(f"[INSTALLED] {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

