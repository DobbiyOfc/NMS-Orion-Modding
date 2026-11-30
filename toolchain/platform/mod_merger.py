"""OrionCore Multi-Mod Conflict Detector & Automatic MBIN/Delta Merger (`mod_merger.py`).

Solves the classic No Man's Sky modding problem where two or more mods modify the same
`.MBIN` table (e.g., `NMS_REALITY_GCPRODUCTTABLE.MBIN`, `BASEBUILDINGOBJECTSTABLE.MBIN`).

Supports:
  1. Conflict scanning across any list of mod folders.
  2. Automatic merging of `.mbin_delta.json` declarative deltas on top of vanilla MBINs
     via `LiveMBINDeltaManager`.
  3. Structural table-entry merging for conflicting loose `.MBIN` files using `orion_mbin`
     (`read_mbin` / `write_mbin`), preserving added entries from all mods in priority order.
  4. Optional one-step `.pak` export via `pack_mod_to_pak`.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from toolchain.platform.pak_packer import collect_mod_files, pack_mod_to_pak
from toolchain.mbin import SchemaRegistry, read_mbin, write_mbin


@dataclass
class ConflictEntry:
    vpath: str
    mods: list[str]
    resolution: str  # "delta_merged" | "mbin_table_merged" | "last_wins"
    details: str = ""


@dataclass
class MergeReport:
    out_dir: str
    source_mods: list[str]
    total_files_written: int = 0
    unique_files_copied: int = 0
    deltas_merged: int = 0
    conflicts: list[ConflictEntry] = field(default_factory=list)
    pak_info: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "out_dir": self.out_dir,
            "source_mods": self.source_mods,
            "total_files_written": self.total_files_written,
            "unique_files_copied": self.unique_files_copied,
            "deltas_merged": self.deltas_merged,
            "conflicts": [
                {
                    "vpath": c.vpath,
                    "mods": c.mods,
                    "resolution": c.resolution,
                    "details": c.details,
                }
                for c in self.conflicts
            ],
            "pak_info": self.pak_info,
        }


def _find_entry_id(item: Any) -> Optional[str]:
    if not isinstance(item, dict):
        return None
    for key in ("ID", "Id", "PartID", "Name", "Group", "Unlockable"):
        val = item.get(key)
        if isinstance(val, str) and val:
            return f"{key}:{val}"
    return None


def merge_mbin_documents(base_data: dict[str, Any], incoming_data: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Structurally merge `incoming_data` into `base_data` for NMS table/config MBINs.

    For list fields (like `Table`, `Objects`, `Parts`, `Groups`), entries with a unique ID
    not present in `base_data` are appended, and matching IDs are updated in place.
    Returns `(merged_dict, changes_count)`.
    """
    merged = dict(base_data)
    changes = 0
    for k, v in incoming_data.items():
        if k.startswith("__"):
            continue
        if k not in merged:
            merged[k] = v
            changes += 1
        elif isinstance(merged[k], list) and isinstance(v, list):
            existing_list = list(merged[k])
            id_to_idx: dict[str, int] = {}
            for idx, item in enumerate(existing_list):
                eid = _find_entry_id(item)
                if eid is not None:
                    id_to_idx[eid] = idx

            if id_to_idx:
                for inc_item in v:
                    eid = _find_entry_id(inc_item)
                    if eid is not None and eid in id_to_idx:
                        if existing_list[id_to_idx[eid]] != inc_item:
                            existing_list[id_to_idx[eid]] = inc_item
                            changes += 1
                    else:
                        if inc_item not in existing_list:
                            existing_list.append(inc_item)
                            changes += 1
                merged[k] = existing_list
            elif existing_list != v:
                merged[k] = v
                changes += 1
        elif isinstance(merged[k], dict) and isinstance(v, dict):
            sub_merged, sub_changes = merge_mbin_documents(merged[k], v)
            merged[k] = sub_merged
            changes += sub_changes
        elif merged[k] != v:
            merged[k] = v
            changes += 1
    return merged, changes


class ModConflictMerger:
    """Detects and resolves file/table conflicts across multiple Orion or loose NMS mods."""

    def __init__(self, registry: Optional[SchemaRegistry] = None) -> None:
        self._registry = registry

    def _get_registry(self) -> Optional[SchemaRegistry]:
        if self._registry is not None:
            return self._registry
        try:
            self._registry = SchemaRegistry.load_or_extract()
        except Exception:
            self._registry = None
        return self._registry

    def scan_conflicts(self, mod_dirs: list[Path | str]) -> dict[str, list[Path]]:
        """Map lowercased virtual paths -> list of source file paths across `mod_dirs`."""
        by_vpath: dict[str, list[Path]] = {}
        for md in mod_dirs:
            root = Path(md).resolve()
            if not root.is_dir():
                continue
            for rel in collect_mod_files(root):
                if rel.name.endswith(".mbin_delta.json"):
                    continue
                key = rel.as_posix().lower()
                by_vpath.setdefault(key, []).append(root / rel)
        return {k: v for k, v in by_vpath.items() if len(v) > 1}

    def merge_mods(
        self,
        mod_dirs: list[Path | str],
        out_dir: Path | str,
        *,
        out_pak: Optional[Path | str] = None,
        compress_pak: bool = True,
    ) -> MergeReport:
        """Merge multiple mod directories into `out_dir` (and optionally pack to `.pak`)."""
        resolved_mods = [Path(m).resolve() for m in mod_dirs if Path(m).is_dir()]
        out_root = Path(out_dir).resolve()
        if out_root.exists():
            shutil.rmtree(out_root)
        out_root.mkdir(parents=True, exist_ok=True)

        report = MergeReport(
            out_dir=str(out_root),
            source_mods=[m.name for m in resolved_mods],
        )

        # 1. Collect all loose assets & delta files
        asset_map: dict[str, list[tuple[str, Path, Path]]] = {}  # lower_vpath -> [(mod_name, rel, abs)]
        delta_files: list[Path] = []

        for mdir in resolved_mods:
            for p in sorted(mdir.rglob("*.mbin_delta.json")):
                if p.is_file():
                    delta_files.append(p)
            for rel in collect_mod_files(mdir):
                if rel.name.endswith(".mbin_delta.json"):
                    continue
                key = rel.as_posix().lower()
                asset_map.setdefault(key, []).append((mdir.name, rel, mdir / rel))

        # 2. Copy unique files and merge conflicting loose files
        reg = self._get_registry()
        for key, entries in sorted(asset_map.items()):
            canonical_rel = entries[0][1]
            dst_path = out_root / canonical_rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)

            if len(entries) == 1:
                shutil.copy2(entries[0][2], dst_path)
                report.unique_files_copied += 1
                report.total_files_written += 1
                continue

            mod_names = [e[0] for e in entries]
            # Attempt structural MBIN table merge if all conflicting files are .MBIN
            if canonical_rel.suffix.lower() == ".mbin" and reg is not None:
                try:
                    base_doc = read_mbin(entries[0][2], reg)
                    merged_data = base_doc.data
                    total_changes = 0
                    for _, _, src_p in entries[1:]:
                        inc_doc = read_mbin(src_p, reg)
                        if inc_doc.header.template_name != base_doc.header.template_name:
                            raise ValueError("Template mismatch")
                        merged_data, ch = merge_mbin_documents(merged_data, inc_doc.data)
                        total_changes += ch
                    base_doc.data = merged_data
                    write_mbin(base_doc, dst_path, reg)
                    report.total_files_written += 1
                    report.conflicts.append(
                        ConflictEntry(
                            vpath=canonical_rel.as_posix(),
                            mods=mod_names,
                            resolution="mbin_table_merged",
                            details=f"Merged {len(entries)} MBINs ({total_changes} structural updates)",
                        )
                    )
                    continue
                except Exception:
                    pass

            # Fallback: last-mod-wins priority
            shutil.copy2(entries[-1][2], dst_path)
            report.total_files_written += 1
            report.conflicts.append(
                ConflictEntry(
                    vpath=canonical_rel.as_posix(),
                    mods=mod_names,
                    resolution="last_wins",
                    details=f"Kept version from '{mod_names[-1]}'",
                )
            )

        # 3. Apply any declarative `.mbin_delta.json` files on top via LiveMBINDeltaManager
        if delta_files and reg is not None:
            try:
                from toolchain.platform.mbin_delta import LiveMBINDeltaManager

                mgr = LiveMBINDeltaManager(registry=reg)
                for df in delta_files:
                    mgr.register_json_file(df)
                d_reports = mgr.build_coupled_mods(out_root)
                report.deltas_merged = len(delta_files)
                for dr in d_reports:
                    report.total_files_written += 1
                    report.conflicts.append(
                        ConflictEntry(
                            vpath=dr.target_vpath,
                            mods=report.source_mods,
                            resolution="delta_merged",
                            details=f"Applied {dr.applied} delta ops ({dr.skipped} skipped)",
                        )
                    )
            except Exception:
                pass

        # 4. Optional .pak packaging
        if out_pak is not None and report.total_files_written > 0:
            report.pak_info = pack_mod_to_pak(out_root, out_pak, compress=compress_pak)

        return report

