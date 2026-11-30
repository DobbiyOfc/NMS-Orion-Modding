"""OrionCore 1-Click Cross-Platform Installer & Uninstaller (Steam / Game Pass / Proton).

Installs automatic startup injection into No Man's Sky (`Binaries/winmm.dll` + `orion_install.cfg`)
for the embedded Luau VM runtime (`OrionCore.dll`).

Supports:
  - Windows Steam (`Binaries/NMS.exe`)
  - Windows Xbox Game Pass (`XboxGames/No Man's Sky/Content/Binaries/NMS.exe`)
  - Linux / Steam Deck (Proton: writes `orion_proton_launch.txt` with `WINEDLLOVERRIDES="winmm=n,b" %command%`)

Usage:
  python toolchain/scripts/orion_installer.py                              # Interactive menu
  python toolchain/scripts/orion_installer.py --install [--platform auto]  # Non-interactive install
  python toolchain/scripts/orion_installer.py --uninstall                  # Cleanly remove winmm.dll
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir, detect_nms_platform

PROXY_DLL_SRC = ROOT / "runtime" / "winmm.dll"
PY_RUNTIME_CFG = ROOT / "orion_core" / "python_runtime.txt"
PROTON_LAUNCH_OPT = 'WINEDLLOVERRIDES="winmm=n,b" %command%'


def detect_python_dll() -> Path:
    ver = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
    cand = Path(sys.base_prefix) / ver
    if cand.exists():
        return cand
    return Path(ver)


def find_binaries_dir(override: Optional[Path] = None) -> Path:
    if override:
        p = Path(override)
        if (p / "NMS.exe").exists():
            return p
        if (p / "Binaries" / "NMS.exe").exists():
            return p / "Binaries"
        if (p / "Content" / "Binaries" / "NMS.exe").exists():
            return p / "Content" / "Binaries"
        raise FileNotFoundError(f"NMS.exe not found under {p}")
    game_dir = detect_nms_game_dir()
    if game_dir and (game_dir / "Binaries" / "NMS.exe").exists():
        return game_dir / "Binaries"
    raise FileNotFoundError(
        "Could not auto-detect No Man's Sky installation (Steam, Game Pass, or Proton). "
        'Pass --game-dir "<path/to/No Man\'s Sky>".'
    )


def install(game_dir: Optional[Path] = None, platform: str = "auto") -> int:
    if not PROXY_DLL_SRC.exists():
        raise FileNotFoundError(f"Missing {PROXY_DLL_SRC}. Run `python tools/build.py` first.")

    bin_dir = find_binaries_dir(game_dir)
    resolved_platform = detect_nms_platform(bin_dir.parent) if platform == "auto" else platform
    target_winmm = bin_dir / "winmm.dll"
    backup_winmm = bin_dir / "winmm.dll.pre_orion_bak"

    if target_winmm.exists() and not backup_winmm.exists():
        old_bytes = target_winmm.read_bytes()
        if b"Orion_BootStandaloneDefault" not in old_bytes:
            shutil.copy2(target_winmm, backup_winmm)
            print(f"[Installer] Backed up previous winmm.dll -> {backup_winmm.name}")

    shutil.copy2(PROXY_DLL_SRC, target_winmm)

    cfg_path = bin_dir / "orion_install.cfg"
    cfg_path.write_text(
        f"orion_root={ROOT}\nplatform={resolved_platform}\nruntime=luau\n",
        encoding="utf-8",
    )

    print("[Installer] Installed Orion NLM auto-loader successfully!")
    print(f"  Platform:       {resolved_platform}")
    print(f"  NMS Binaries:   {bin_dir}")
    print(f"  OrionCore Root: {ROOT}")
    print("  Runtime:        Embedded Luau VM (Zero Python)")

    if resolved_platform == "proton":
        note_path = bin_dir / "orion_proton_launch.txt"
        note_path.write_text(
            "Add this to No Man's Sky -> Properties -> Launch Options in Steam (Proton / Steam Deck):\n"
            f"{PROTON_LAUNCH_OPT}\n",
            encoding="utf-8",
        )
        print("\n[Proton / Steam Deck] Set Steam Launch Options to:")
        print(f"  {PROTON_LAUNCH_OPT}")
    else:
        print("\nYou can now launch No Man's Sky normally — OrionCore will load automatically!")
    return 0


def uninstall(game_dir: Optional[Path] = None) -> int:
    bin_dir = find_binaries_dir(game_dir)
    for fname in ("winmm.dll", "orion_install.cfg", "orion_proton_launch.txt"):
        p = bin_dir / fname
        if p.exists():
            p.unlink()
            print(f"[Installer] Removed {p}")
    backup_winmm = bin_dir / "winmm.dll.pre_orion_bak"
    if backup_winmm.exists():
        shutil.move(str(backup_winmm), str(bin_dir / "winmm.dll"))
        print("[Installer] Restored original winmm.dll from backup.")
    print("[Installer] OrionCore auto-loader cleanly uninstalled.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OrionCore 1-Click Cross-Platform Installer for No Man's Sky")
    parser.add_argument("--install", action="store_true", help="Install winmm.dll auto-loader")
    parser.add_argument("--uninstall", action="store_true", help="Remove winmm.dll auto-loader")
    parser.add_argument("--game-dir", type=Path, default=None, help="Override No Man's Sky directory")
    parser.add_argument(
        "--platform",
        choices=("auto", "steam", "gamepass", "proton", "custom"),
        default="auto",
        help="Target NMS distribution platform",
    )
    args = parser.parse_args()

    if args.install:
        return install(args.game_dir, platform=args.platform)
    if args.uninstall:
        return uninstall(args.game_dir)

    print("=== OrionCore Cross-Platform Auto-Loader Installer ===")
    print("  1) Install OrionCore auto-loader (Steam / Game Pass / Proton)")
    print("  2) Uninstall OrionCore auto-loader")
    choice = input("Select [1/2]: ").strip()
    if choice == "1":
        return install(args.game_dir, platform=args.platform)
    if choice == "2":
        return uninstall(args.game_dir)
    print("Cancelled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
