"""Portable path & cross-platform environment configuration for OrionCore v5.0.

Resolves paths relative to repository root, environment variables (`ORION_ROOT`, `NMS_GAME_DIR`),
Windows Steam libraries, Xbox Game Pass (`XboxGames`), and Linux / Steam Deck (Proton).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional


def get_orion_root() -> Path:
    env = os.environ.get("ORION_ROOT")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parent.parent.parent


def _parse_steam_library_folders(vdf_path: Path) -> list[Path]:
    if not vdf_path.exists():
        return []
    try:
        text = vdf_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    libs: list[Path] = []
    for m in re.finditer(r'"path"\s+"([^"]+)"', text):
        raw = m.group(1).replace("\\\\", "\\")
        libs.append(Path(raw) / "steamapps" / "common" / "No Man's Sky")
    return libs


def _windows_registry_nms_candidates() -> tuple[list[Path], list[Path]]:
    """Query Windows Registry for Steam/GOG NMS install paths and Steam library VDFs."""
    if os.name != "nt":
        return [], []
    try:
        import winreg
    except ImportError:
        return [], []

    game_candidates: list[Path] = []
    vdf_candidates: list[Path] = []

    def _read_reg(hive: int, subkey: str, value_name: str) -> Optional[str]:
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | view) as key:
                    val, _ = winreg.QueryValueEx(key, value_name)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
            except OSError:
                continue
        return None

    # Direct Steam App 275850 install path
    steam_app_dir = _read_reg(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 275850",
        "InstallLocation",
    )
    if steam_app_dir:
        game_candidates.append(Path(steam_app_dir))

    # Steam root paths -> steamapps/libraryfolders.vdf
    for hive, subkey, val_name in (
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ):
        steam_root = _read_reg(hive, subkey, val_name)
        if steam_root:
            sp = Path(steam_root)
            game_candidates.append(sp / "steamapps" / "common" / "No Man's Sky")
            vdf_candidates.append(sp / "steamapps" / "libraryfolders.vdf")

    # GOG Galaxy No Man's Sky (App ID 1446213994)
    gog_dir = _read_reg(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\GOG.com\Games\1446213994",
        "path",
    )
    if gog_dir:
        game_candidates.append(Path(gog_dir))

    return game_candidates, vdf_candidates


def detect_nms_game_dir() -> Optional[Path]:
    env = os.environ.get("NMS_GAME_DIR")
    if env:
        p = Path(env)
        if (p / "Binaries" / "NMS.exe").exists():
            return p

    home = Path.home()
    reg_games, reg_vdfs = _windows_registry_nms_candidates()
    candidates: list[Path] = list(reg_games)

    vdf_paths: list[Path] = list(reg_vdfs) + [
        Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf"),
        home / ".local" / "share" / "Steam" / "steamapps" / "libraryfolders.vdf",
        home / ".steam" / "steam" / "steamapps" / "libraryfolders.vdf",
    ]
    for vdf in vdf_paths:
        candidates.extend(_parse_steam_library_folders(vdf))

    # Linux / Steam Deck (Proton) defaults
    candidates.extend([
        home / ".local" / "share" / "Steam" / "steamapps" / "common" / "No Man's Sky",
        home / ".steam" / "steam" / "steamapps" / "common" / "No Man's Sky",
        home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam" / "steamapps" / "common" / "No Man's Sky",
    ])

    # Scan common Windows Steam / Game Pass / GOG locations across all available drive letters
    if os.name == "nt":
        rel_paths = (
            r"Program Files (x86)\Steam\steamapps\common\No Man's Sky",
            r"Program Files\Steam\steamapps\common\No Man's Sky",
            r"SteamLibrary\steamapps\common\No Man's Sky",
            r"Steam\steamapps\common\No Man's Sky",
            r"Games\SteamLibrary\steamapps\common\No Man's Sky",
            r"XboxGames\No Man's Sky\Content",
            r"GOG Games\No Man's Sky",
        )
        for code in range(ord("C"), ord("Z") + 1):
            drive_root = Path(f"{chr(code)}:\\")
            if not drive_root.exists():
                continue
            for rel in rel_paths:
                candidates.append(drive_root / rel)

    seen: set[Path] = set()
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        if (c / "Binaries" / "NMS.exe").exists():
            return c
    return None


def detect_nms_platform(game_dir: Optional[Path] = None) -> str:
    """Identify the NMS distribution platform: `steam` | `gog` | `gamepass` | `proton` | `custom`."""
    gd = game_dir or detect_nms_game_dir()
    if gd is None:
        return "proton" if os.name != "nt" else "steam"
    s = str(gd).lower()
    if "xboxgames" in s or "windowsapps" in s:
        return "gamepass"
    if "gog games" in s or "gog galaxy" in s:
        return "gog"
    if os.name != "nt" or "/.local/share/steam" in s or "/.steam/" in s:
        return "proton"
    if "steamapps" in s:
        return "steam"
    return "custom"


def detect_nms_save_dir() -> Optional[Path]:
    """Locate the active No Man's Sky save directory across Steam, Game Pass, and Proton."""
    env = os.environ.get("NMS_SAVE_DIR")
    if env and Path(env).exists():
        return Path(env)

    # 1. Windows Steam (%APPDATA%\HelloGames\NMS)
    appdata = os.environ.get("APPDATA")
    if appdata:
        steam_save = Path(appdata) / "HelloGames" / "NMS"
        if steam_save.exists():
            return steam_save

    # 2. Windows Game Pass (%LOCALAPPDATA%\Packages\HelloGames.NoMansSky_*\SystemAppData\wgs)
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        pkgs = Path(local_appdata) / "Packages"
        if pkgs.exists():
            for pkg in pkgs.glob("HelloGames.NoMansSky_*"):
                wgs = pkg / "SystemAppData" / "wgs"
                if wgs.exists():
                    return wgs

    # 3. Linux / Steam Deck (Proton compatdata 275850)
    home = Path.home()
    for base in (
        home / ".local" / "share" / "Steam",
        home / ".steam" / "steam",
        home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
    ):
        proton_save = (
            base
            / "steamapps"
            / "compatdata"
            / "275850"
            / "pfx"
            / "drive_c"
            / "users"
            / "steamuser"
            / "AppData"
            / "Roaming"
            / "HelloGames"
            / "NMS"
        )
        if proton_save.exists():
            return proton_save
    return None


def get_nms_exe_path() -> Path:
    game_dir = detect_nms_game_dir()
    if game_dir is not None:
        return game_dir / "Binaries" / "NMS.exe"
    return Path(r"C:\Program Files (x86)\Steam\steamapps\common\No Man's Sky\Binaries\NMS.exe")


ORION_ROOT: Path = get_orion_root()
ORION_RE_ROOT: Path = Path(os.environ.get("ORION_RE_DIR", str(ORION_ROOT.parent / "NMS_RE")))
RE_KNOWLEDGE_DIR: Path = ORION_RE_ROOT / "re_knowledge"
TELEMETRY_DIR: Path = ORION_ROOT / "live_telemetry"
REFLECT_CACHE_PATH: Path = ORION_ROOT / "toolchain" / "reflect" / "cache" / "orion_reflect_cache.json"
RE_DB_PATH: Path = RE_KNOWLEDGE_DIR / "nms_re.db"

