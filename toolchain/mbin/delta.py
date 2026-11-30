"""Declarative, Update-Resilient MBIN Delta Engine (`orion_mbin.delta`).

Allows mods to describe ONLY their surgical intent (patch, patch_all, append,
remove, transform, patch_ui_node) instead of shipping monolithic .MBIN files.
Multiple mods compose cleanly without overwriting each other or hiding new
vanilla content added in NMS updates.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from .reader import read_mbin
from .schema_extractor import SchemaRegistry
from .types import MBINDocument
from .writer import write_mbin


@dataclass
class DeltaOp:
    """Single atomic mutation on an MBINDocument."""

    op: str  # "set" | "patch" | "patch_all" | "append" | "remove" | "transform" | "patch_ui_node"
    path: str  # dot-separated path, e.g. "Table", "Objects", "Children", or "" for root
    where: Optional[dict[str, Any]] = None
    values: Optional[dict[str, Any]] = None
    entry: Optional[dict[str, Any]] = None
    transform_fn: Optional[Callable[[dict[str, Any]], None]] = None
    transform_expr: Optional[dict[str, tuple[str, float]]] = None  # field -> ("mul"|"add"|"min"|"max", val)
    mod_id: str = "orion"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"op": self.op, "path": self.path, "mod_id": self.mod_id}
        if self.where is not None:
            d["where"] = self.where
        if self.values is not None:
            d["values"] = self.values
        if self.entry is not None:
            d["entry"] = self.entry
        if self.transform_expr is not None:
            d["transform_expr"] = {k: list(v) for k, v in self.transform_expr.items()}
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DeltaOp":
        texpr = d.get("transform_expr")
        return cls(
            op=d["op"],
            path=d.get("path", ""),
            where=d.get("where"),
            values=d.get("values"),
            entry=d.get("entry"),
            transform_expr={k: (str(v[0]), float(v[1])) for k, v in texpr.items()} if texpr else None,
            mod_id=d.get("mod_id", "orion"),
        )


@dataclass
class DeltaApplyReport:
    target_vpath: str
    template_name: str
    applied: int = 0
    matched_items: int = 0
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)


def _resolve_path(root: dict[str, Any], path: str) -> Any:
    if not path:
        return root
    cur: Any = root
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _matches_where(item: Any, where: Optional[dict[str, Any]]) -> bool:
    if not where:
        return True
    if not isinstance(item, dict):
        return False
    for k, expected in where.items():
        cur: Any = item
        for part in k.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return False
        if cur != expected:
            return False
    return True


def _deep_merge(target: dict[str, Any], patch: dict[str, Any], warnings: list[str], ctx: str) -> int:
    changed = 0
    for k, v in patch.items():
        if k not in target:
            warnings.append(f"[{ctx}] Field '{k}' not present in current build schema (skipped safely)")
            continue
        if isinstance(v, dict) and isinstance(target[k], dict):
            changed += _deep_merge(target[k], v, warnings, f"{ctx}.{k}")
        else:
            target[k] = copy.deepcopy(v)
            changed += 1
    return changed


def _apply_transform_expr(target: dict[str, Any], expr: dict[str, tuple[str, float]], warnings: list[str], ctx: str) -> int:
    changed = 0
    for field_name, (mode, operand) in expr.items():
        if field_name not in target or not isinstance(target[field_name], (int, float)):
            warnings.append(f"[{ctx}] Numeric field '{field_name}' missing for transform '{mode}'")
            continue
        cur = target[field_name]
        is_int = isinstance(cur, int) and not isinstance(cur, bool)
        if mode == "mul":
            nv = cur * operand
        elif mode == "add":
            nv = cur + operand
        elif mode == "min":
            nv = min(cur, operand)
        elif mode == "max":
            nv = max(cur, operand)
        else:
            warnings.append(f"[{ctx}] Unknown transform mode '{mode}'")
            continue
        target[field_name] = int(round(nv)) if is_int else float(nv)
        changed += 1
    return changed


def _find_ui_nodes_by_id(node: Any, target_id: str, results: list[dict[str, Any]]) -> None:
    if isinstance(node, dict):
        # NMS UI nodes store ID inside Data.ID or directly as ID
        if node.get("ID") == target_id:
            results.append(node)
        elif isinstance(node.get("Data"), dict) and node["Data"].get("ID") == target_id:
            results.append(node)
        for v in node.values():
            if isinstance(v, (dict, list)):
                _find_ui_nodes_by_id(v, target_id, results)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                _find_ui_nodes_by_id(item, target_id, results)


class MBINDelta:
    """Composable collection of DeltaOps targeting a single virtual .MBIN path."""

    def __init__(self, target_vpath: str, mod_id: str = "orion") -> None:
        self.target_vpath = target_vpath.strip().lstrip("/\\").replace("\\", "/").lower()
        self.mod_id = mod_id
        self.ops: list[DeltaOp] = []

    def set_fields(self, values: dict[str, Any], path: str = "") -> "MBINDelta":
        self.ops.append(DeltaOp(op="set", path=path, values=values, mod_id=self.mod_id))
        return self

    def patch(self, list_path: str, where: dict[str, Any], values: dict[str, Any]) -> "MBINDelta":
        self.ops.append(DeltaOp(op="patch", path=list_path, where=where, values=values, mod_id=self.mod_id))
        return self

    def patch_all(self, list_path: str, values: dict[str, Any], where: Optional[dict[str, Any]] = None) -> "MBINDelta":
        self.ops.append(DeltaOp(op="patch_all", path=list_path, where=where, values=values, mod_id=self.mod_id))
        return self

    def append(self, list_path: str, entry: dict[str, Any], template_where: Optional[dict[str, Any]] = None) -> "MBINDelta":
        """Append a new entry. If `template_where` is set, clones the matching vanilla entry first and overlays `entry`."""
        self.ops.append(DeltaOp(op="append", path=list_path, where=template_where, entry=entry, mod_id=self.mod_id))
        return self

    def remove(self, list_path: str, where: dict[str, Any]) -> "MBINDelta":
        self.ops.append(DeltaOp(op="remove", path=list_path, where=where, mod_id=self.mod_id))
        return self

    def transform(
        self,
        list_path: str,
        expr: Optional[dict[str, tuple[str, float]]] = None,
        where: Optional[dict[str, Any]] = None,
        fn: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> "MBINDelta":
        self.ops.append(
            DeltaOp(op="transform", path=list_path, where=where, transform_expr=expr, transform_fn=fn, mod_id=self.mod_id)
        )
        return self

    def patch_ui_node(self, node_id: str, values: dict[str, Any]) -> "MBINDelta":
        self.ops.append(DeltaOp(op="patch_ui_node", path=node_id, values=values, mod_id=self.mod_id))
        return self

    def to_json(self) -> str:
        return json.dumps(
            {
                "format": "orion.mbin_delta.v1",
                "target": self.target_vpath,
                "mod_id": self.mod_id,
                "ops": [op.to_dict() for op in self.ops],
            },
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> "MBINDelta":
        raw = json.loads(text)
        delta = cls(target_vpath=raw["target"], mod_id=raw.get("mod_id", "orion"))
        delta.ops = [DeltaOp.from_dict(o) for o in raw.get("ops", [])]
        return delta


class MBINDeltaEngine:
    """Applies one or more MBINDelta packs onto live MBINDocuments without overwriting vanilla content."""

    def __init__(self, registry: Optional[SchemaRegistry] = None) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()

    def apply(self, doc: MBINDocument, deltas: list[MBINDelta] | MBINDelta) -> DeltaApplyReport:
        delta_list = [deltas] if isinstance(deltas, MBINDelta) else list(deltas)
        vpath = delta_list[0].target_vpath if delta_list else ""
        report = DeltaApplyReport(target_vpath=vpath, template_name=doc.template_name)

        for delta in delta_list:
            for op in delta.ops:
                ctx = f"{op.mod_id}:{op.op}:{op.path}"
                if op.op == "set":
                    target = _resolve_path(doc.data, op.path)
                    if isinstance(target, dict) and op.values:
                        c = _deep_merge(target, op.values, report.warnings, ctx)
                        if c > 0:
                            report.applied += 1
                            report.matched_items += 1
                    else:
                        report.skipped += 1
                        report.warnings.append(f"[{ctx}] Target dict not found")

                elif op.op in ("patch", "patch_all"):
                    arr = _resolve_path(doc.data, op.path)
                    if not isinstance(arr, list) or not op.values:
                        report.skipped += 1
                        report.warnings.append(f"[{ctx}] Target list '{op.path}' not found")
                        continue
                    hits = 0
                    for item in arr:
                        if _matches_where(item, op.where):
                            _deep_merge(item, op.values, report.warnings, ctx)
                            hits += 1
                            if op.op == "patch":
                                break
                    if hits > 0:
                        report.applied += 1
                        report.matched_items += hits
                    else:
                        report.skipped += 1
                        report.warnings.append(f"[{ctx}] No entry matched where={op.where}")

                elif op.op == "append":
                    arr = _resolve_path(doc.data, op.path)
                    if not isinstance(arr, list) or op.entry is None:
                        report.skipped += 1
                        report.warnings.append(f"[{ctx}] Target list '{op.path}' not found for append")
                        continue
                    if op.where:
                        base_item = next((it for it in arr if _matches_where(it, op.where)), None)
                        if base_item is None:
                            report.skipped += 1
                            report.warnings.append(f"[{ctx}] Template entry not found where={op.where}")
                            continue
                        new_entry = copy.deepcopy(base_item)
                        _deep_merge(new_entry, op.entry, report.warnings, ctx)
                    else:
                        new_entry = copy.deepcopy(op.entry)
                    arr.append(new_entry)
                    report.applied += 1
                    report.matched_items += 1

                elif op.op == "remove":
                    arr = _resolve_path(doc.data, op.path)
                    if not isinstance(arr, list):
                        report.skipped += 1
                        continue
                    before = len(arr)
                    arr[:] = [it for it in arr if not _matches_where(it, op.where)]
                    removed = before - len(arr)
                    if removed > 0:
                        report.applied += 1
                        report.matched_items += removed
                    else:
                        report.skipped += 1

                elif op.op == "transform":
                    arr = _resolve_path(doc.data, op.path)
                    if not isinstance(arr, list):
                        report.skipped += 1
                        continue
                    hits = 0
                    for item in arr:
                        if _matches_where(item, op.where) and isinstance(item, dict):
                            if op.transform_expr:
                                _apply_transform_expr(item, op.transform_expr, report.warnings, ctx)
                            if op.transform_fn:
                                op.transform_fn(item)
                            hits += 1
                    if hits > 0:
                        report.applied += 1
                        report.matched_items += hits
                    else:
                        report.skipped += 1

                elif op.op == "patch_ui_node":
                    nodes: list[dict[str, Any]] = []
                    _find_ui_nodes_by_id(doc.data, op.path, nodes)
                    if not nodes or not op.values:
                        report.skipped += 1
                        report.warnings.append(f"[{ctx}] UI node ID '{op.path}' not found")
                        continue
                    for node in nodes:
                        _deep_merge(node, op.values, report.warnings, ctx)
                    report.applied += 1
                    report.matched_items += len(nodes)

        return report

    def apply_file(self, vanilla_mbin: Path | str, out_mbin: Path | str, deltas: list[MBINDelta] | MBINDelta) -> DeltaApplyReport:
        """Read a vanilla .MBIN, apply all deltas via OrionMBIN, and compile the coupled .MBIN."""
        doc = read_mbin(vanilla_mbin, self.registry)
        report = self.apply(doc, deltas)
        write_mbin(doc, out_mbin, self.registry)
        return report
