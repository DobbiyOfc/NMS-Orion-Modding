"""Binary .MBIN Reader — Deserializes NMS v3300 .MBIN files using NMS.exe cTkMetaData schemas."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from .schema_extractor import SchemaRegistry
from .types import (
    CLASS_PTR_MAGIC,
    DYN_ARRAY_MAGIC,
    FIXED_STRING_SIZES,
    MBIN_HEADER_SIZE,
    MBIN_MAGIC_GEOMETRY,
    MBIN_MAGIC_V3300,
    ClassSchema,
    MBINDocument,
    MBINHeader,
    MemberSchema,
    MetaType,
)


def _read_int_sized(buf: bytes, pos: int, size: int, signed: bool = True) -> int:
    fmt_map = {1: "b" if signed else "B", 2: "h" if signed else "H", 4: "i" if signed else "I", 8: "q" if signed else "Q"}
    fmt = "<" + fmt_map.get(size, "i")
    return struct.unpack_from(fmt, buf, pos)[0]


def _read_fixed_string(buf: bytes, pos: int, size: int) -> str:
    raw = buf[pos : pos + size]
    nul = raw.find(b"\x00")
    if nul != -1:
        raw = raw[:nul]
    return raw.decode("utf-8", errors="replace")


def _read_dyn_string(buf: bytes, pos: int) -> str:
    rel, count, _magic = struct.unpack_from("<qII", buf, pos)
    if rel == 0 or count <= 0:
        return ""
    target = pos + rel
    if target < 0 or target + count > len(buf):
        return ""
    raw = buf[target : target + count]
    nul = raw.find(b"\x00")
    if nul != -1:
        raw = raw[:nul]
    return raw.decode("utf-8", errors="replace")


def _read_value(
    buf: bytes,
    pos: int,
    mtype: int,
    size: int,
    member: MemberSchema,
    registry: SchemaRegistry,
) -> Any:
    if mtype == MetaType.BOOL:
        return bool(buf[pos])
    if mtype == MetaType.BYTE or mtype == MetaType.UINT8:
        return buf[pos]
    if mtype == MetaType.INT8:
        return struct.unpack_from("<b", buf, pos)[0]
    if mtype == MetaType.INT16:
        return struct.unpack_from("<h", buf, pos)[0]
    if mtype == MetaType.UINT16:
        return struct.unpack_from("<H", buf, pos)[0]
    if mtype in (MetaType.INT32, MetaType.NODE_HANDLE, MetaType.RESOURCE):
        return struct.unpack_from("<i", buf, pos)[0]
    if mtype == MetaType.UINT32:
        return struct.unpack_from("<I", buf, pos)[0]
    if mtype == MetaType.INT64:
        return struct.unpack_from("<q", buf, pos)[0]
    if mtype in (MetaType.UINT64, MetaType.UNIQUE_ID):
        return struct.unpack_from("<Q", buf, pos)[0]
    if mtype == MetaType.FLOAT:
        return struct.unpack_from("<f", buf, pos)[0]
    if mtype == MetaType.DOUBLE:
        return struct.unpack_from("<d", buf, pos)[0]

    if mtype in FIXED_STRING_SIZES:
        return _read_fixed_string(buf, pos, size or FIXED_STRING_SIZES[mtype])

    if mtype in (MetaType.DYNAMIC_STRING, MetaType.FILENAME):
        return _read_dyn_string(buf, pos)

    if mtype == MetaType.HASHED_STRING:
        # 16-byte DynamicString + 8-byte hash (or vice versa; check magic at +12)
        _r, _c, magic = struct.unpack_from("<qII", buf, pos)
        if magic == DYN_ARRAY_MAGIC:
            return _read_dyn_string(buf, pos)
        return _read_dyn_string(buf, pos + 8)

    if mtype == MetaType.ENUM:
        raw_val = _read_int_sized(buf, pos, size, signed=False if size == 1 else True)
        return member.enum_values.get(raw_val, raw_val)

    if mtype == MetaType.FLAGS:
        return _read_int_sized(buf, pos, size, signed=False)

    if mtype == MetaType.COLOUR:
        r, g, b, a = struct.unpack_from("<4f", buf, pos)
        return {"R": r, "G": g, "B": b, "A": a}

    if mtype == MetaType.COLOUR32:
        r, g, b, a = struct.unpack_from("<4B", buf, pos)
        return {"R": r, "G": g, "B": b, "A": a}

    if mtype == MetaType.VECTOR2F:
        x, y = struct.unpack_from("<2f", buf, pos)
        return {"X": x, "Y": y}

    if mtype == MetaType.VECTOR3F:
        x, y, z = struct.unpack_from("<3f", buf, pos)
        return {"X": x, "Y": y, "Z": z}

    if mtype == MetaType.VECTOR4F:
        x, y, z, w = struct.unpack_from("<4f", buf, pos)
        return {"X": x, "Y": y, "Z": z, "W": w}

    if mtype == MetaType.VECTOR2I:
        x, y = struct.unpack_from("<2i", buf, pos)
        return {"X": x, "Y": y}

    if mtype == MetaType.VECTOR4I:
        x, y, z, w = struct.unpack_from("<4i", buf, pos)
        return {"X": x, "Y": y, "Z": z, "W": w}

    if mtype == MetaType.VECTOR4U:
        x, y, z, w = struct.unpack_from("<4I", buf, pos)
        return {"X": x, "Y": y, "Z": z, "W": w}

    if mtype == MetaType.SEED:
        seed_val, use_seed = struct.unpack_from("<q?", buf, pos)
        return {"Seed": seed_val, "UseSeedValue": bool(use_seed)}

    if mtype == MetaType.CLASS:
        sub_cls = registry.get_by_name(member.class_name) if member.class_name else None
        if sub_cls is None:
            return {"__raw_hex__": buf[pos : pos + size].hex()}
        return _read_class(buf, pos, sub_cls, registry)

    if mtype in (MetaType.CLASS_POINTER, MetaType.CLASS_POINTER_ALT):
        rel, cls_hash, magic = struct.unpack_from("<qII", buf, pos)
        if rel == 0 or magic != CLASS_PTR_MAGIC:
            return None
        target = pos + rel
        sub_cls = registry.get_by_header(cls_hash)
        if sub_cls is None or target < 0 or target + sub_cls.size > len(buf):
            return {"__unknown_class_hash__": f"0x{cls_hash:08X}"}
        obj = _read_class(buf, target, sub_cls, registry)
        obj["__template__"] = sub_cls.name
        return obj

    if mtype == MetaType.DYNAMIC_ARRAY:
        rel, count, _magic = struct.unpack_from("<qII", buf, pos)
        if rel == 0 or count <= 0:
            return []
        target = pos + rel
        elem_size = member.size
        if member.inner_type == MetaType.CLASS and member.class_name:
            sub_cls = registry.get_by_name(member.class_name)
            if sub_cls is not None:
                elem_size = sub_cls.size
        items: list[Any] = []
        for idx in range(count):
            epos = target + idx * elem_size
            items.append(_read_value(buf, epos, member.inner_type, elem_size, member, registry))
        return items

    if mtype == MetaType.STATIC_ARRAY:
        elem_size = member.size
        if member.inner_type == MetaType.CLASS and member.class_name:
            sub_cls = registry.get_by_name(member.class_name)
            if sub_cls is not None:
                elem_size = sub_cls.size
        items = []
        for idx in range(member.count):
            epos = pos + idx * elem_size
            items.append(_read_value(buf, epos, member.inner_type, elem_size, member, registry))
        return items

    if mtype == MetaType.HASH_MAP:
        # Layout: DynamicArray of entries at pos (16 bytes) + metadata
        rel, count, magic = struct.unpack_from("<qII", buf, pos)
        if rel == 0 or count <= 0 or magic != DYN_ARRAY_MAGIC:
            return []
        target = pos + rel
        elem_size = member.size
        if member.inner_type == MetaType.CLASS and member.class_name:
            sub_cls = registry.get_by_name(member.class_name)
            if sub_cls is not None:
                elem_size = sub_cls.size
        return [
            _read_value(buf, target + idx * elem_size, member.inner_type, elem_size, member, registry)
            for idx in range(count)
        ]

    # Fallback: preserve raw bytes for any rare/unmapped type
    return {"__raw_hex__": buf[pos : pos + max(size, 1)].hex()}


def _read_class(buf: bytes, base: int, schema: ClassSchema, registry: SchemaRegistry) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for member in schema.members:
        mpos = base + member.offset
        out[member.name] = _read_value(buf, mpos, member.mtype, member.size, member, registry)
    return out


def read_mbin_bytes(data: bytes, registry: SchemaRegistry) -> MBINDocument:
    """Deserialize raw .MBIN bytes into an MBINDocument."""
    if len(data) < MBIN_HEADER_SIZE:
        raise ValueError(f"MBIN buffer too small ({len(data)} bytes)")

    magic, version, name_hash, guid, end_pad = struct.unpack_from("<QIIQQ", data, 0)
    if magic not in (MBIN_MAGIC_V3300, MBIN_MAGIC_GEOMETRY):
        raise ValueError(f"Unsupported MBIN magic: 0x{magic:016X} (expected 0x{MBIN_MAGIC_V3300:016X} or 0x{MBIN_MAGIC_GEOMETRY:016X})")

    header = MBINHeader(
        magic=magic,
        version=version,
        name_hash=name_hash,
        guid=guid,
        end_padding=end_pad,
    )
    schema = registry.get_by_header(name_hash, guid)
    if schema is None:
        raise KeyError(f"Unknown MBIN template hash=0x{name_hash:08X} guid=0x{guid:016X}")

    body = _read_class(data, MBIN_HEADER_SIZE, schema, registry)
    return MBINDocument(template_name=schema.name, header=header, data=body)


def read_mbin(path: Path | str, registry: SchemaRegistry) -> MBINDocument:
    """Read and deserialize a .MBIN file from disk."""
    return read_mbin_bytes(Path(path).read_bytes(), registry)
