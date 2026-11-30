"""OrionPak VFS — Unified Virtual Filesystem across all NMS GAMEDATA/PCBANKS/*.pak archives.

Maintains a lightweight persistent JSON index cache invalidated automatically whenever
any .pak file's mtime or size changes (e.g., after an NMS game update).
"""

from __future__ import annotations

import fnmatch
import json
import pathlib
from typing import Iterable

from .archive import OrionPak
from .format import normalize_vpath


class PakVFS:
    """Unified read-only virtual filesystem across all .pak archives in PCBANKS."""

    def __init__(
        self,
        pcbanks_dir: str | pathlib.Path,
        *,
        cache_path: str | pathlib.Path | None = None,
    ) -> None:
        self.pcbanks_dir = pathlib.Path(pcbanks_dir)
        self.cache_path = pathlib.Path(cache_path) if cache_path else None
        self._index: dict[str, str] = {}  # vpath -> pak_filename
        self._open_paks: dict[str, OrionPak] = {}
        self._load_or_build_index()

    def _snapshot_paks(self) -> dict[str, list[int]]:
        snap: dict[str, list[int]] = {}
        for p in sorted(self.pcbanks_dir.glob("*.pak")):
            st = p.stat()
            snap[p.name] = [st.st_size, int(st.st_mtime_ns)]
        return snap

    def _load_or_build_index(self) -> None:
        snap = self._snapshot_paks()
        if self.cache_path and self.cache_path.exists():
            try:
                cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if cached.get("paks") == snap and isinstance(cached.get("index"), dict):
                    self._index = cached["index"]
                    return
            except Exception:
                pass

        idx: dict[str, str] = {}
        for pak_name in snap:
            with OrionPak(self.pcbanks_dir / pak_name, cache_chunks=8) as pak:
                for vp in pak.filenames:
                    idx[vp] = pak_name
        self._index = idx

        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(
                json.dumps({"paks": snap, "index": idx}, separators=(",", ":")),
                encoding="utf-8",
            )

    def _get_pak(self, pak_name: str) -> OrionPak:
        pak = self._open_paks.get(pak_name)
        if pak is None:
            pak = OrionPak(self.pcbanks_dir / pak_name)
            self._open_paks[pak_name] = pak
        return pak

    def exists(self, vpath: str) -> bool:
        return normalize_vpath(vpath) in self._index

    def locate(self, vpath: str) -> str | None:
        return self._index.get(normalize_vpath(vpath))

    def glob(self, pattern: str | None = "*") -> list[str]:
        pat = normalize_vpath(pattern or "*")
        return sorted(vp for vp in self._index if fnmatch.fnmatch(vp, pat))

    def read_bytes(self, vpath: str) -> bytes:
        key = normalize_vpath(vpath)
        pak_name = self._index.get(key)
        if pak_name is None:
            raise FileNotFoundError(f"'{vpath}' not found in any PCBANKS .pak archive")
        return self._get_pak(pak_name).read_bytes(key)

    def extract(self, vpaths: Iterable[str], out_dir: str | pathlib.Path) -> list[pathlib.Path]:
        root = pathlib.Path(out_dir)
        out: list[pathlib.Path] = []
        for vp in vpaths:
            key = normalize_vpath(vp)
            data = self.read_bytes(key)
            dst = root / key
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            out.append(dst)
        return out

    def close(self) -> None:
        for pak in self._open_paks.values():
            pak.close()
        self._open_paks.clear()

    def __enter__(self) -> "PakVFS":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
