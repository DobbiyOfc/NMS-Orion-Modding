"""Phase 1 Platform Coupler: Build-Versioned Zero-Overwrite MBIN Delta Manager.

Combines OrionMBIN + MBINDeltaEngine + PCBANKS extraction so mods register
only declarative deltas (never full .MBIN files). Whenever NMS updates on Steam,
Orion automatically re-extracts the fresh vanilla .MBIN from PCBANKS and
re-applies all mod deltas using the new NMS.exe metadata schemas.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from toolchain.orion_pak import OrionPak

from toolchain.ui_tokens.config import RE_DB_PATH, TELEMETRY_DIR, detect_nms_game_dir
from toolchain.mbin.delta import DeltaApplyReport, MBINDelta, MBINDeltaEngine
from toolchain.mbin.schema_extractor import SchemaRegistry


class LiveMBINDeltaManager:
    """Manages multi-mod MBIN deltas and build-versioned coupled outputs."""

    def __init__(
        self,
        registry: Optional[SchemaRegistry] = None,
        work_dir: Optional[Path] = None,
        pcbanks_dir: Optional[Path] = None,
    ) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()
        self.engine = MBINDeltaEngine(self.registry)
        self.work_dir = work_dir or (TELEMETRY_DIR / "delta_work")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        if pcbanks_dir is not None:
            self.pcbanks_dir = pcbanks_dir
        else:
            nms = detect_nms_game_dir()
            self.pcbanks_dir = (nms / "GAMEDATA" / "PCBANKS") if nms else Path()
        self._deltas: dict[str, list[MBINDelta]] = {}

    def register(self, delta: MBINDelta) -> None:
        self._deltas.setdefault(delta.target_vpath, []).append(delta)

    def register_json_file(self, path: Path | str) -> MBINDelta:
        delta = MBINDelta.from_json(Path(path).read_text(encoding="utf-8"))
        self.register(delta)
        return delta

    def list_targets(self) -> list[str]:
        return sorted(self._deltas.keys())

    def extract_vanilla_mbin(self, virtual_mbin_path: str) -> Path:
        vpath = virtual_mbin_path.strip().lstrip("/\\").replace("\\", "/").lower()
        raw_dir = self.work_dir / "vanilla_cache" / (self.registry.exe_fingerprint or "default")
        raw_dir.mkdir(parents=True, exist_ok=True)

        # Fast path: SQLite pak index if available
        if RE_DB_PATH.exists():
            try:
                db = sqlite3.connect(str(RE_DB_PATH))
                row = db.execute(
                    "SELECT filepath, pak_name FROM pak_files WHERE lower(filepath) = ? LIMIT 1",
                    (vpath,),
                ).fetchone()
                db.close()
                if row:
                    real_fp, pak_name = row
                    out_file = raw_dir / real_fp
                    if not out_file.exists():
                        with OrionPak(self.pcbanks_dir / pak_name) as pak:
                            pak.extract([real_fp], raw_dir)
                    return out_file
            except Exception:
                pass

        # Fallback: direct PCBANKS scan
        for pak_path in sorted(self.pcbanks_dir.glob("*.pak")):
            try:
                with OrionPak(pak_path) as pak:
                    for fn in pak.filenames:
                        if fn.lower() == vpath:
                            out_file = raw_dir / fn
                            if not out_file.exists():
                                pak.extract([fn], raw_dir)
                            return out_file
            except Exception:
                continue
        raise FileNotFoundError(f"Vanilla MBIN not found in PCBANKS: {vpath}")

    def build_coupled_mods(self, out_root: Path) -> list[DeltaApplyReport]:
        """Extract current vanilla MBINs, apply all registered deltas, and emit coupled .MBINs."""
        reports: list[DeltaApplyReport] = []
        for vpath, delta_list in self._deltas.items():
            vanilla = self.extract_vanilla_mbin(vpath)
            target_out = out_root / vpath
            rep = self.engine.apply_file(vanilla, target_out, delta_list)
            reports.append(rep)
        return reports

