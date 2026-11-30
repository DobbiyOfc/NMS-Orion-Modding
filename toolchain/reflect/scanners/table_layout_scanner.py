"""Phase 1 Scanner: Runtime Table & cTkDynamicArray Layout Inspector.

Uses OrionMBIN's zero-day SchemaRegistry (extracted directly from NMS.exe) to
provide exact element strides, key-field offsets, and field types for live
in-memory patching of NMS tables (cGcProductTable, cGcTechnologyTable,
cGcBaseBuildingTable, cGcCreatureDataTable, cGcRecipeTable, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from toolchain.mbin.schema_extractor import SchemaRegistry
from toolchain.mbin.types import ClassSchema, MemberSchema, MetaType


@dataclass(frozen=True)
class TableLayout:
    table_class: str
    table_hash: int
    table_guid: int
    array_field: str
    array_offset: int
    element_class: str
    element_stride: int
    id_field: Optional[str]
    id_offset: Optional[int]
    id_size: Optional[int]
    fields: dict[str, tuple[int, int, int]]  # field_name -> (offset, size, mtype)

    def to_dict(self) -> dict[str, Any]:
        return {
            "table_class": self.table_class,
            "table_hash": f"0x{self.table_hash:08X}",
            "table_guid": f"0x{self.table_guid:016X}",
            "array_field": self.array_field,
            "array_offset": f"0x{self.array_offset:X}",
            "element_class": self.element_class,
            "element_stride": f"0x{self.element_stride:X}",
            "id_field": self.id_field,
            "id_offset": f"0x{self.id_offset:X}" if self.id_offset is not None else None,
            "id_size": self.id_size,
            "field_count": len(self.fields),
        }


class TableLayoutScanner:
    """Resolves exact runtime memory layouts for NMS cGc*Table / cTk* classes."""

    def __init__(self, registry: Optional[SchemaRegistry] = None) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()

    def inspect_table(self, table_class_name: str, array_field_name: Optional[str] = None) -> Optional[TableLayout]:
        tcls = self.registry.get_by_name(table_class_name)
        if tcls is None:
            return None

        arr_member: Optional[MemberSchema] = None
        for m in tcls.members:
            if m.mtype in (MetaType.DYNAMIC_ARRAY, 6) and m.inner_type == MetaType.CLASS:
                if array_field_name is None or m.name == array_field_name:
                    arr_member = m
                    break
        if arr_member is None or not arr_member.class_name:
            return None

        ecls: Optional[ClassSchema] = self.registry.get_by_name(arr_member.class_name)
        if ecls is None:
            return None

        id_field = None
        id_offset = None
        id_size = None
        for cand in ("ID", "Id", "Name", "RecipeType", "GroupID"):
            fm = next((m for m in ecls.members if m.name == cand), None)
            if fm is not None:
                id_field = fm.name
                id_offset = fm.offset
                id_size = fm.size
                break

        fields = {m.name: (m.offset, m.size, m.mtype) for m in ecls.members}
        return TableLayout(
            table_class=tcls.name,
            table_hash=tcls.name_hash,
            table_guid=tcls.guid,
            array_field=arr_member.name,
            array_offset=arr_member.offset,
            element_class=ecls.name,
            element_stride=ecls.size or arr_member.size,
            id_field=id_field,
            id_offset=id_offset,
            id_size=id_size,
            fields=fields,
        )

    def discover_all_tables(self) -> dict[str, TableLayout]:
        """Discover all *Table classes in NMS.exe with their runtime DynamicArray layouts."""
        out: dict[str, TableLayout] = {}
        for cname in self.registry.by_name:
            if cname.endswith("Table"):
                layout = self.inspect_table(cname)
                if layout is not None:
                    out[cname] = layout
        return out

