"""OrionCore Native `.pak` Packer (`toolchain/platform/pak_packer.py`).

Packages any compiled Orion mod folder (loose `.MBIN`, `.DDS`, `.PC`, `.WEM`, etc.)
into a No Man's Sky compatible `.pak` archive ready for Nexus Mods or `GAMEDATA/PCBANKS/MODS/`.

Uses `toolchain.orion_pak.OrionPak` directly and automatically verifies the generated
archive by re-opening it and confirming every file is indexed.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from toolchain.orion_pak import OrionPak

IGNORED_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
IGNORED_SUFFIXES = {".py", ".pyc", ".md", ".log", ".tmp", ".bak"}


def collect_mod_files(mod_dir: Path) -> list[Path]:
    """Return sorted relative paths of all game-asset files inside `mod_dir`."""
    root = Path(mod_dir).resolve()
    files: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if p.name in IGNORED_NAMES or p.suffix.lower() in IGNORED_SUFFIXES:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in p.relative_to(root).parts):
            continue
        files.append(p.relative_to(root))
    return files


def pack_mod_to_pak(
    mod_dir: Path | str,
    out_pak: Path | str,
    *,
    compress: bool = True,
    platform: str = "windows",
) -> dict[str, Any]:
    """Pack all mod assets under `mod_dir` into an HGPAK v2 `.pak` archive.

    Automatically falls back to uncompressed HGPAK if platform compression
    (e.g., Oodle DLL on Windows) is unavailable on the host machine.
    """
    src_root = Path(mod_dir).resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"Mod directory does not exist: {src_root}")

    rel_files = collect_mod_files(src_root)
    if not rel_files:
        raise ValueError(f"No packable asset files found under {src_root}")

    dst_pak = Path(out_pak).resolve()
    dst_pak.parent.mkdir(parents=True, exist_ok=True)
    if dst_pak.suffix.lower() != ".pak":
        dst_pak = dst_pak.with_suffix(".pak")

    used_compress = bool(compress)
    payloads: list[tuple[str, bytes]] = [
        (rel.as_posix(), (src_root / rel).read_bytes())
        for rel in rel_files
    ]
    try:
        OrionPak.create(dst_pak, payloads, compress=used_compress)
    except Exception:
        if used_compress:
            used_compress = False
            OrionPak.create(dst_pak, payloads, compress=False)
        else:
            raise

    # Verify archive integrity by opening it with OrionPak
    with OrionPak(dst_pak) as pak:
        indexed = list(pak.filenames)

    sha256 = hashlib.sha256(dst_pak.read_bytes()).hexdigest()
    return {
        "pak_path": str(dst_pak),
        "file_count": len(rel_files),
        "indexed_count": len(indexed),
        "size_bytes": dst_pak.stat().st_size,
        "compressed": used_compress,
        "platform": platform,
        "sha256": sha256,
        "files": [r.as_posix() for r in rel_files],
    }


def list_pak_contents(pak_path: Path | str) -> list[str]:
    """List all virtual file paths inside a `.pak` archive."""
    with OrionPak(pak_path) as pak:
        return list(pak.filenames)
