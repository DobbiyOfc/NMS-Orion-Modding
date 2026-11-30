"""OrionMBIN `.MXML` Interop Serializer and Parser."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .schema_extractor import SchemaRegistry
from .types import (
    ClassSchema,
    MBINDocument,
    MBINHeader,
    MemberSchema,
    MetaType,
)


def _strip_c_prefix(name: str) -> str:
    if len(name) >= 3 and name[0] == "c" and name[1:3] in ("Tk", "Gc"):
        return name[1:]
    return name


def _format_scalar(val: Any, mtype: int) -> str:
    if mtype == MetaType.BOOL:
        return "true" if val else "false"
    if mtype in (MetaType.FLOAT, MetaType.DOUBLE):
        return f"{float(val):.6f}"
    return str(val)


def _append_value_elem(
    parent: ET.Element,
    prop_name: str,
    val: Any,
    mtype: int,
    member: MemberSchema,
    registry: SchemaRegistry,
    extra_attrib: dict[str, str] | None = None,
) -> None:
    attrib: dict[str, str] = {"name": prop_name}

    if mtype in (MetaType.COLOUR, MetaType.COLOUR32):
        elem = ET.SubElement(parent, "Property", attrib)
        if extra_attrib:
            elem.attrib.update(extra_attrib)
        for ch in ("R", "G", "B", "A"):
            v = val.get(ch, 0.0) if isinstance(val, dict) else 0.0
            s = f"{float(v):.6f}" if mtype == MetaType.COLOUR else str(int(v))
            ET.SubElement(elem, "Property", {"name": ch, "value": s})
        return

    if mtype in (MetaType.VECTOR2F, MetaType.VECTOR2I):
        elem = ET.SubElement(parent, "Property", attrib)
        if extra_attrib:
            elem.attrib.update(extra_attrib)
        for ch in ("X", "Y"):
            v = val.get(ch, 0) if isinstance(val, dict) else 0
            s = f"{float(v):.6f}" if mtype == MetaType.VECTOR2F else str(int(v))
            ET.SubElement(elem, "Property", {"name": ch, "value": s})
        return

    if mtype == MetaType.VECTOR3F:
        elem = ET.SubElement(parent, "Property", attrib)
        if extra_attrib:
            elem.attrib.update(extra_attrib)
        for ch in ("X", "Y", "Z"):
            v = val.get(ch, 0.0) if isinstance(val, dict) else 0.0
            ET.SubElement(elem, "Property", {"name": ch, "value": f"{float(v):.6f}"})
        return

    if mtype in (MetaType.VECTOR4F, MetaType.VECTOR4I, MetaType.VECTOR4U):
        elem = ET.SubElement(parent, "Property", attrib)
        if extra_attrib:
            elem.attrib.update(extra_attrib)
        for ch in ("X", "Y", "Z", "W"):
            v = val.get(ch, 0) if isinstance(val, dict) else 0
            s = f"{float(v):.6f}" if mtype == MetaType.VECTOR4F else str(int(v))
            ET.SubElement(elem, "Property", {"name": ch, "value": s})
        return

    if mtype == MetaType.SEED:
        elem = ET.SubElement(parent, "Property", attrib)
        if extra_attrib:
            elem.attrib.update(extra_attrib)
        sd = val if isinstance(val, dict) else {}
        ET.SubElement(elem, "Property", {"name": "Seed", "value": str(int(sd.get("Seed", 0)))})
        ET.SubElement(elem, "Property", {"name": "UseSeedValue", "value": "true" if sd.get("UseSeedValue") else "false"})
        return

    if mtype == MetaType.CLASS:
        sub_cls = registry.get_by_name(member.class_name) if member.class_name else None
        if sub_cls is not None:
            attrib["value"] = _strip_c_prefix(sub_cls.name)
            if extra_attrib:
                attrib.update(extra_attrib)
            elem = ET.SubElement(parent, "Property", attrib)
            if isinstance(val, dict):
                _append_class_members(elem, val, sub_cls, registry)
            return

    if mtype in (MetaType.CLASS_POINTER, MetaType.CLASS_POINTER_ALT):
        if isinstance(val, dict) and "__template__" in val:
            sub_cls = registry.get_by_name(val["__template__"])
            if sub_cls is not None:
                attrib["value"] = _strip_c_prefix(sub_cls.name)
                if extra_attrib:
                    attrib.update(extra_attrib)
                elem = ET.SubElement(parent, "Property", attrib)
                _append_class_members(elem, val, sub_cls, registry)
                return
        attrib["value"] = ""
        if extra_attrib:
            attrib.update(extra_attrib)
        ET.SubElement(parent, "Property", attrib)
        return

    if mtype in (MetaType.DYNAMIC_ARRAY, MetaType.STATIC_ARRAY, MetaType.HASH_MAP):
        if extra_attrib:
            attrib.update(extra_attrib)
        elem = ET.SubElement(parent, "Property", attrib)
        items = val if isinstance(val, list) else []
        for idx, item in enumerate(items):
            _append_value_elem(elem, prop_name, item, member.inner_type, member, registry, {"_index": str(idx)})
        return

    attrib["value"] = _format_scalar(val, mtype)
    if extra_attrib:
        attrib.update(extra_attrib)
    ET.SubElement(parent, "Property", attrib)


def _append_class_members(parent: ET.Element, data: dict[str, Any], schema: ClassSchema, registry: SchemaRegistry) -> None:
    for member in schema.members:
        if member.name in data:
            _append_value_elem(parent, member.name, data[member.name], member.mtype, member, registry)


def to_mxml(doc: MBINDocument, registry: SchemaRegistry) -> str:
    """Serialize an MBINDocument into an `.MXML` string."""
    schema = registry.get_by_name(doc.template_name)
    if schema is None:
        raise KeyError(f"Unknown template schema: {doc.template_name}")

    root = ET.Element("Data", {"template": schema.name})
    _append_class_members(root, doc.data, schema, registry)
    ET.indent(root, space="\t")
    xml_body = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n<!--File created using OrionMBIN-->\n' + xml_body + "\n"


def to_mxml_file(doc: MBINDocument, path: Path | str, registry: SchemaRegistry) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(to_mxml(doc, registry), encoding="utf-8")
    return out


def _parse_scalar(text: str, mtype: int, member: MemberSchema) -> Any:
    if mtype == MetaType.BOOL:
        return text.strip().lower() == "true"
    if mtype in (MetaType.FLOAT, MetaType.DOUBLE):
        return float(text)
    if mtype in (
        MetaType.BYTE,
        MetaType.UINT8,
        MetaType.INT8,
        MetaType.INT16,
        MetaType.UINT16,
        MetaType.INT32,
        MetaType.UINT32,
        MetaType.INT64,
        MetaType.UINT64,
        MetaType.UNIQUE_ID,
        MetaType.NODE_HANDLE,
        MetaType.RESOURCE,
        MetaType.FLAGS,
    ):
        return int(text)
    if mtype == MetaType.ENUM:
        if text in member.enum_by_name:
            return text
        try:
            return int(text)
        except ValueError:
            return text
    return text


def _parse_value_elem(elem: ET.Element, mtype: int, member: MemberSchema, registry: SchemaRegistry) -> Any:
    if mtype in (MetaType.COLOUR, MetaType.COLOUR32):
        conv = float if mtype == MetaType.COLOUR else int
        return {c.attrib["name"]: conv(c.attrib["value"]) for c in elem if "name" in c.attrib and "value" in c.attrib}

    if mtype in (MetaType.VECTOR2F, MetaType.VECTOR3F, MetaType.VECTOR4F):
        return {c.attrib["name"]: float(c.attrib["value"]) for c in elem if "name" in c.attrib and "value" in c.attrib}

    if mtype in (MetaType.VECTOR2I, MetaType.VECTOR4I, MetaType.VECTOR4U):
        return {c.attrib["name"]: int(c.attrib["value"]) for c in elem if "name" in c.attrib and "value" in c.attrib}

    if mtype == MetaType.SEED:
        out: dict[str, Any] = {"Seed": 0, "UseSeedValue": False}
        for c in elem:
            n = c.attrib.get("name")
            v = c.attrib.get("value", "")
            if n == "Seed":
                out["Seed"] = int(v)
            elif n == "UseSeedValue":
                out["UseSeedValue"] = v.strip().lower() == "true"
        return out

    if mtype == MetaType.CLASS:
        sub_cls = registry.get_by_name(member.class_name) if member.class_name else None
        if sub_cls is None:
            return {}
        return _parse_class_elem(elem, sub_cls, registry)

    if mtype in (MetaType.CLASS_POINTER, MetaType.CLASS_POINTER_ALT):
        tname = elem.attrib.get("value", "").strip()
        if not tname:
            return None
        sub_cls = registry.get_by_name(tname)
        if sub_cls is None:
            raise KeyError(f"Unknown ClassPointer template in MXML: {tname}")
        target_elem = elem
        if len(elem) == 1 and elem[0].attrib.get("name") == tname:
            target_elem = elem[0]
        obj = _parse_class_elem(target_elem, sub_cls, registry)
        obj["__template__"] = sub_cls.name
        return obj

    if mtype in (MetaType.DYNAMIC_ARRAY, MetaType.STATIC_ARRAY, MetaType.HASH_MAP):
        return [_parse_value_elem(child, member.inner_type, member, registry) for child in elem]

    return _parse_scalar(elem.attrib.get("value", ""), mtype, member)


def _parse_class_elem(elem: ET.Element, schema: ClassSchema, registry: SchemaRegistry) -> dict[str, Any]:
    member_by_name = {m.name: m for m in schema.members}
    out: dict[str, Any] = {}
    for child in elem:
        pname = child.attrib.get("name")
        if not pname or pname not in member_by_name:
            continue
        member = member_by_name[pname]
        out[pname] = _parse_value_elem(child, member.mtype, member, registry)
    return out


def from_mxml(xml_text: str, registry: SchemaRegistry) -> MBINDocument:
    """Parse an `.MXML` string into an MBINDocument."""
    root = ET.fromstring(xml_text)
    tname = root.attrib.get("template", "")
    schema = registry.get_by_name(tname)
    if schema is None:
        raise KeyError(f"Unknown MXML template: {tname}")
    header = MBINHeader(name_hash=schema.name_hash, guid=schema.guid)
    data = _parse_class_elem(root, schema, registry)
    return MBINDocument(template_name=schema.name, header=header, data=data)


def from_mxml_file(path: Path | str, registry: SchemaRegistry) -> MBINDocument:
    return from_mxml(Path(path).read_text(encoding="utf-8"), registry)
