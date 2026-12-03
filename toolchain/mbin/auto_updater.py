"""Orion Studio Auto-Updater: PCBANKS Diff Triage, Backup & 3-Way MXML Merge.

Bridges OrionCore.dll's runtime diagnostics (mod_health_report.json) with
offline MXML/MBIN repair when No Man's Sky updates.
"""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


@dataclass
class PCBanksDiffReport:
    changed: set[str] = field(default_factory=set)
    added: set[str] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)

    @property
    def all_affected(self) -> set[str]:
        return self.changed | self.removed


@dataclass
class ModTriageResult:
    mod_name: str
    status: str  # "SAFE" | "NEEDS_REBUILD" | "SHADER_CONFLICT"
    affected_files: list[str] = field(default_factory=list)
    shader_files: list[str] = field(default_factory=list)


@dataclass
class MergeConflict:
    path: str
    old_value: str
    mod_value: str
    reason: str


@dataclass
class MergeResult:
    merged_xml: str
    applied_changes: list[tuple[str, str]] = field(default_factory=list)
    conflicts: list[MergeConflict] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return len(self.conflicts) == 0


def _norm_rel(p: str) -> str:
    s = p.strip().replace("\\", "/").lstrip("/")
    upper = s.upper()
    if upper.endswith(".MXML"):
        upper = upper[:-5] + ".MBIN"
    return upper


def parse_pcbanks_diff(diff_path: str | Path) -> PCBanksDiffReport:
    """Parse an AMUMSS-style `Diff_Hash_*.lua` report into normalized path sets."""
    report = PCBanksDiffReport()
    section: str | None = None
    with Path(diff_path).open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">>>"):
                low = line.lower()
                if "different hash" in low:
                    section = "changed"
                elif "new files" in low:
                    section = "added"
                elif "removed files" in low:
                    section = "removed"
                else:
                    section = None
                continue
            if line == "}":
                section = None
                continue
            if line.startswith("PCBANKS Diff"):
                continue
            if section == "changed":
                report.changed.add(_norm_rel(line))
            elif section == "added":
                report.added.add(_norm_rel(line))
            elif section == "removed":
                report.removed.add(_norm_rel(line))
    return report


def triage_mod_files(
    mod_name: str,
    mod_files: Iterable[str],
    diff: PCBanksDiffReport,
) -> ModTriageResult:
    """Classify a mod against a PCBANKS diff as SAFE, NEEDS_REBUILD, or SHADER_CONFLICT."""
    affected_data: list[str] = []
    affected_shaders: list[str] = []
    pool = diff.all_affected

    for rel in mod_files:
        norm = _norm_rel(rel)
        if norm in pool:
            if norm.startswith("SHADERS/") or norm.startswith("PIPELINES/") or norm.endswith(".SPV"):
                affected_shaders.append(norm)
            else:
                affected_data.append(norm)

    if affected_shaders:
        return ModTriageResult(
            mod_name=mod_name,
            status="SHADER_CONFLICT",
            affected_files=sorted(affected_data),
            shader_files=sorted(affected_shaders),
        )
    if affected_data:
        return ModTriageResult(
            mod_name=mod_name,
            status="NEEDS_REBUILD",
            affected_files=sorted(affected_data),
        )
    return ModTriageResult(mod_name=mod_name, status="SAFE")


def backup_mod_files(
    mod_root: str | Path,
    backup_root: str | Path,
    nms_version: str,
) -> Path:
    """Create a pre-repair backup of a mod directory under `<backup_root>/<nms_version>/<mod_name>`."""
    src = Path(mod_root)
    safe_ver = "".join(c if (c.isalnum() or c in "._-") else "_" for c in nms_version) or "unknown"
    dest = Path(backup_root) / safe_ver / src.name
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest)
    return dest


def _index_mxml_elements(root: ET.Element) -> dict[str, ET.Element]:
    """Map unique property paths -> ET.Element for deterministic 3-way MXML diffing."""
    mapping: dict[str, ET.Element] = {}

    def walk(elem: ET.Element, prefix: str) -> None:
        sibling_counts: dict[str, int] = {}
        for child in elem:
            name = child.attrib.get("name") or child.tag
            idx = sibling_counts.get(name, 0)
            sibling_counts[name] = idx + 1
            path = f"{prefix}/{name}[{idx}]" if prefix else f"{name}[{idx}]"
            mapping[path] = child
            walk(child, path)

    walk(root, "")
    return mapping


def three_way_merge_mxml(
    vanilla_old_xml: str,
    mod_old_xml: str,
    vanilla_new_xml: str,
) -> MergeResult:
    """Apply scalar Property value deltas from `(vanilla_old -> mod_old)` onto `vanilla_new`."""
    old_root = ET.fromstring(vanilla_old_xml)
    mod_root = ET.fromstring(mod_old_xml)
    new_root = ET.fromstring(vanilla_new_xml)

    old_map = _index_mxml_elements(old_root)
    mod_map = _index_mxml_elements(mod_root)
    new_map = _index_mxml_elements(new_root)

    applied: list[tuple[str, str]] = []
    conflicts: list[MergeConflict] = []

    for path, mod_elem in mod_map.items():
        if "value" not in mod_elem.attrib:
            continue
        mod_val = mod_elem.attrib["value"]
        old_elem = old_map.get(path)
        old_val = old_elem.attrib.get("value", "") if old_elem is not None else ""

        if old_elem is not None and mod_val == old_val:
            continue  # Unchanged by mod

        new_elem = new_map.get(path)
        if new_elem is None or "value" not in new_elem.attrib:
            conflicts.append(
                MergeConflict(
                    path=path,
                    old_value=old_val,
                    mod_value=mod_val,
                    reason="CONFLICT_REMOVED_OR_RENAMED",
                )
            )
            continue

        new_elem.attrib["value"] = mod_val
        applied.append((path, mod_val))

    merged_xml = ET.tostring(new_root, encoding="unicode")
    return MergeResult(merged_xml=merged_xml, applied_changes=applied, conflicts=conflicts)


def read_mod_health_report(report_path: str | Path) -> dict:
    """Load `<storage_dir>/mod_health_report.json` produced by OrionCore.dll."""
    p = Path(report_path)
    if not p.exists():
        return {"nms_updated": False, "mods": []}
    return json.loads(p.read_text(encoding="utf-8"))
