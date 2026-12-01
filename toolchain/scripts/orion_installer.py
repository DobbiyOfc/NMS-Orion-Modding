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
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir, detect_nms_platform

PROXY_DLL_SRC = ROOT / "runtime" / "winmm.dll"
PROTON_LAUNCH_OPT = 'WINEDLLOVERRIDES="winmm=n,b" %command%'
_WINMM_ORION_MARKERS = (b"Orion_BootStandaloneDefault",)
_CORE_ORION_MARKERS = (b"Orion_BootStandaloneDefault", b"Orion_Init")


def _is_orion_binary(path: Path, markers: tuple[bytes, ...] = _WINMM_ORION_MARKERS) -> bool:
    if not path.is_file():
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return any(marker in data for marker in markers)


def _ensure_writable(path: Path) -> None:
    if path.exists():
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)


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


def install(game_dir: Optional[Path] = None, platform: str = "auto", dry_run: bool = False) -> int:
    if not PROXY_DLL_SRC.exists():
        raise FileNotFoundError(f"Missing {PROXY_DLL_SRC}. Run `build.bat` first.")

    bin_dir = find_binaries_dir(game_dir)
    resolved_platform = detect_nms_platform(bin_dir.parent) if platform == "auto" else platform
    target_winmm = bin_dir / "winmm.dll"
    backup_winmm = bin_dir / "winmm.dll.pre_orion_bak"
    cfg_path = bin_dir / "orion_install.cfg"
    note_path = bin_dir / "orion_proton_launch.txt"

    if dry_run:
        print(f"[Installer] [dry-run] Target Binaries: {bin_dir} (platform={resolved_platform})")
        if target_winmm.exists() and not backup_winmm.exists() and not _is_orion_binary(target_winmm):
            print(f"  [BACKUP] {target_winmm} -> {backup_winmm}")
        print(f"  [COPY] {PROXY_DLL_SRC} -> {target_winmm}")
        print(f"  [WRITE] {cfg_path}")
        if resolved_platform == "proton":
            print(f"  [WRITE] {note_path}")
        elif note_path.exists():
            print(f"  [REMOVE] {note_path}")
        return 0

    if target_winmm.exists() and not backup_winmm.exists():
        if not _is_orion_binary(target_winmm):
            shutil.copy2(target_winmm, backup_winmm)
            _ensure_writable(backup_winmm)
            print(f"[Installer] Backed up previous winmm.dll -> {backup_winmm.name}")

    if target_winmm.exists():
        _ensure_writable(target_winmm)
    shutil.copy2(PROXY_DLL_SRC, target_winmm)
    _ensure_writable(target_winmm)

    if cfg_path.exists():
        _ensure_writable(cfg_path)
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
        if note_path.exists():
            _ensure_writable(note_path)
        note_path.write_text(
            "Add this to No Man's Sky -> Properties -> Launch Options in Steam (Proton / Steam Deck):\n"
            f"{PROTON_LAUNCH_OPT}\n",
            encoding="utf-8",
        )
        print("\n[Proton / Steam Deck] Set Steam Launch Options to:")
        print(f"  {PROTON_LAUNCH_OPT}")
    else:
        if note_path.exists():
            _ensure_writable(note_path)
            note_path.unlink()
        print("\nYou can now launch No Man's Sky normally — OrionCore will load automatically!")
    return 0


def uninstall(game_dir: Optional[Path] = None, dry_run: bool = False) -> int:
    bin_dir = find_binaries_dir(game_dir)
    winmm_path = bin_dir / "winmm.dll"
    backup_winmm = bin_dir / "winmm.dll.pre_orion_bak"
    cfg_path = bin_dir / "orion_install.cfg"
    note_path = bin_dir / "orion_proton_launch.txt"
    core_path = bin_dir / "OrionCore.dll"

    if dry_run:
        print(f"[Installer] [dry-run] Target Binaries: {bin_dir}")
        winmm_will_be_removed = winmm_path.exists() and _is_orion_binary(winmm_path)
        if winmm_will_be_removed:
            print(f"  [REMOVE] {winmm_path}")
        elif winmm_path.exists():
            print(f"  [PRESERVE] {winmm_path} (non-Orion winmm.dll)")
        for p in (cfg_path, note_path):
            if p.exists():
                print(f"  [REMOVE] {p}")
        if core_path.exists() and _is_orion_binary(core_path, _CORE_ORION_MARKERS):
            print(f"  [REMOVE] {core_path}")
        if backup_winmm.exists():
            if not winmm_path.exists() or winmm_will_be_removed:
                print(f"  [RESTORE] {backup_winmm} -> {winmm_path}")
            else:
                print(
                    f"  [SKIP] {backup_winmm} restore blocked by existing non-Orion {winmm_path.name}"
                )
        return 0

    if winmm_path.exists():
        if _is_orion_binary(winmm_path):
            _ensure_writable(winmm_path)
            winmm_path.unlink()
            print(f"[Installer] Removed {winmm_path}")
        else:
            print(f"[Installer] Preserved non-Orion winmm.dll: {winmm_path}")

    for p in (cfg_path, note_path):
        if p.exists():
            _ensure_writable(p)
            p.unlink()
            print(f"[Installer] Removed {p}")

    if core_path.exists() and _is_orion_binary(core_path, _CORE_ORION_MARKERS):
        _ensure_writable(core_path)
        core_path.unlink()
        print(f"[Installer] Removed {core_path}")

    if backup_winmm.exists():
        if not winmm_path.exists():
            _ensure_writable(backup_winmm)
            shutil.move(str(backup_winmm), str(winmm_path))
            print("[Installer] Restored original winmm.dll from backup.")
        else:
            print(
                f"[Installer] WARNING: Backup {backup_winmm.name} was not restored because a non-Orion "
                f"winmm.dll already exists at {winmm_path}.",
                file=sys.stderr,
            )

    print("[Installer] OrionCore auto-loader cleanly uninstalled.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OrionCore 1-Click Cross-Platform Installer for No Man's Sky")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--install", action="store_true", help="Install winmm.dll auto-loader")
    mode_group.add_argument("--uninstall", action="store_true", help="Remove winmm.dll auto-loader")
    parser.add_argument("--game-dir", type=Path, default=None, help="Override No Man's Sky directory")
    parser.add_argument(
        "--platform",
        choices=("auto", "steam", "gamepass", "proton", "custom"),
        default="auto",
        help="Target NMS distribution platform",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print planned actions without modifying disk")
    args = parser.parse_args(argv)

    try:
        if args.install:
            return install(args.game_dir, platform=args.platform, dry_run=args.dry_run)
        if args.uninstall:
            return uninstall(args.game_dir, dry_run=args.dry_run)

        print("=== OrionCore Cross-Platform Auto-Loader Installer ===")
        print("  1) Install OrionCore auto-loader (Steam / Game Pass / Proton)")
        print("  2) Uninstall OrionCore auto-loader")
        choice = input("Select [1/2]: ").strip()
        if choice == "1":
            return install(args.game_dir, platform=args.platform, dry_run=args.dry_run)
        if choice == "2":
            return uninstall(args.game_dir, dry_run=args.dry_run)
        print("Cancelled.")
        return 0
    except FileNotFoundError as exc:
        print(f"[Installer] ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
