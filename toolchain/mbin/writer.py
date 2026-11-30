"""Binary .MBIN Writer — Serializes MBINDocument into NMS v3300 binary .MBIN using cTkMetaData schemas."""

from __future__ import annotations

import struct
from collections import deque
from pathlib import Path
from typing import Any, Callable

from .schema_extractor import SchemaRegistry
from .types import (
    CLASS_PTR_MAGIC,
    DYN_ARRAY_MAGIC,
    DYN_ARRAY_MAGIC_GEOMETRY,
    FIXED_STRING_SIZES,
    MBIN_HEADER_SIZE,
    MBIN_MAGIC_GEOMETRY,
    MBIN_MAGIC_V3300,
    MBIN_VERSION_V3300,
    ClassSchema,
    MBINDocument,
    MemberSchema,
    MetaType,
)


def _align(val: int, alignment: int) -> int:
    if alignment <= 1:
        return val
    rem = val % alignment
    return val if rem == 0 else val + (alignment - rem)


def _pack_int_sized(val: int, size: int, signed: bool = True) -> bytes:
    fmt_map = {1: "b" if signed else "B", 2: "h" if signed else "H", 4: "i" if signed else "I", 8: "q" if signed else "Q"}
    return struct.pack("<" + fmt_map.get(size, "i"), int(val))


def _fnv1a_64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


class _BinaryBuilder:
    """Two-phase deferred writer matching NMS's relative-offset MBIN v3300 layout."""

    def __init__(self, registry: SchemaRegistry, arr_magic: int = DYN_ARRAY_MAGIC) -> None:
        self.registry = registry
        self.arr_magic = arr_magic
        self.buf = bytearray()
        self.deferred: deque[Callable[[], None]] = deque()

    def alloc(self, size: int, alignment: int = 8) -> int:
        pos = _align(len(self.buf), alignment)
        if pos > len(self.buf):
            self.buf.extend(b"\x00" * (pos - len(self.buf)))
        self.buf.extend(b"\x00" * size)
        return pos

    def write_at(self, pos: int, data: bytes) -> None:
        end = pos + len(data)
        if end > len(self.buf):
            self.buf.extend(b"\x00" * (end - len(self.buf)))
        self.buf[pos:end] = data

    def queue_string(self, slot_pos: int, text: str) -> None:
        raw = text.encode("utf-8") + b"\x00"
        count = len(raw)
        # Write magic & count now; patch rel_offset when flushed
        self.write_at(slot_pos, struct.pack("<qII", 0, count, self.arr_magic))

        def _flush() -> None:
            target = len(self.buf)
            self.buf.extend(raw)
            rel = target - slot_pos
            self.write_at(slot_pos, struct.pack("<q", rel))

        self.deferred.append(_flush)

    def write_value(
        self,
        pos: int,
        val: Any,
        mtype: int,
        size: int,
        member: MemberSchema,
    ) -> None:
        if val is None and mtype not in (MetaType.CLASS_POINTER, MetaType.CLASS_POINTER_ALT):
            return

        if isinstance(val, dict) and "__raw_hex__" in val:
            self.write_at(pos, bytes.fromhex(val["__raw_hex__"]))
            return

        if mtype == MetaType.BOOL:
            self.write_at(pos, struct.pack("<B", 1 if val else 0))
            return
        if mtype in (MetaType.BYTE, MetaType.UINT8):
            self.write_at(pos, struct.pack("<B", int(val) & 0xFF))
            return
        if mtype == MetaType.INT8:
            self.write_at(pos, struct.pack("<b", int(val)))
            return
        if mtype == MetaType.INT16:
            self.write_at(pos, struct.pack("<h", int(val)))
            return
        if mtype == MetaType.UINT16:
            self.write_at(pos, struct.pack("<H", int(val)))
            return
        if mtype in (MetaType.INT32, MetaType.NODE_HANDLE, MetaType.RESOURCE):
            self.write_at(pos, struct.pack("<i", int(val)))
            return
        if mtype == MetaType.UINT32:
            self.write_at(pos, struct.pack("<I", int(val)))
            return
        if mtype == MetaType.INT64:
            self.write_at(pos, struct.pack("<q", int(val)))
            return
        if mtype in (MetaType.UINT64, MetaType.UNIQUE_ID):
            self.write_at(pos, struct.pack("<Q", int(val)))
            return
        if mtype == MetaType.FLOAT:
            self.write_at(pos, struct.pack("<f", float(val)))
            return
        if mtype == MetaType.DOUBLE:
            self.write_at(pos, struct.pack("<d", float(val)))
            return

        if mtype in FIXED_STRING_SIZES:
            cap = size or FIXED_STRING_SIZES[mtype]
            raw = str(val).encode("utf-8")[:cap]
            self.write_at(pos, raw.ljust(cap, b"\x00"))
            return

        if mtype in (MetaType.DYNAMIC_STRING, MetaType.FILENAME):
            self.queue_string(pos, str(val))
            return

        if mtype == MetaType.HASHED_STRING:
            s = str(val)
            self.queue_string(pos, s)
            self.write_at(pos + 16, struct.pack("<Q", _fnv1a_64(s.encode("utf-8"))))
            return

        if mtype == MetaType.ENUM:
            if isinstance(val, str):
                ival = member.enum_by_name.get(val)
                if ival is None:
                    ival = int(val)
            else:
                ival = int(val)
            self.write_at(pos, _pack_int_sized(ival, size, signed=False if size == 1 else True))
            return

        if mtype == MetaType.FLAGS:
            self.write_at(pos, _pack_int_sized(int(val), size, signed=False))
            return

        if mtype == MetaType.COLOUR:
            self.write_at(pos, struct.pack("<4f", float(val["R"]), float(val["G"]), float(val["B"]), float(val["A"])))
            return

        if mtype == MetaType.COLOUR32:
            self.write_at(pos, struct.pack("<4B", int(val["R"]), int(val["G"]), int(val["B"]), int(val["A"])))
            return

        if mtype == MetaType.VECTOR2F:
            self.write_at(pos, struct.pack("<2f", float(val["X"]), float(val["Y"])))
            return

        if mtype == MetaType.VECTOR3F:
            self.write_at(pos, struct.pack("<4f", float(val["X"]), float(val["Y"]), float(val["Z"]), 0.0))
            return

        if mtype == MetaType.VECTOR4F:
            self.write_at(pos, struct.pack("<4f", float(val["X"]), float(val["Y"]), float(val["Z"]), float(val["W"])))
            return

        if mtype == MetaType.VECTOR2I:
            self.write_at(pos, struct.pack("<2i", int(val["X"]), int(val["Y"])))
            return

        if mtype == MetaType.VECTOR4I:
            self.write_at(pos, struct.pack("<4i", int(val["X"]), int(val["Y"]), int(val["Z"]), int(val["W"])))
            return

        if mtype == MetaType.VECTOR4U:
            self.write_at(pos, struct.pack("<4I", int(val["X"]), int(val["Y"]), int(val["Z"]), int(val["W"])))
            return

        if mtype == MetaType.SEED:
            self.write_at(pos, struct.pack("<q?7x", int(val.get("Seed", 0)), bool(val.get("UseSeedValue", False))))
            return

        if mtype == MetaType.CLASS:
            sub_cls = self.registry.get_by_name(member.class_name) if member.class_name else None
            if sub_cls is not None and isinstance(val, dict):
                self.write_class(pos, val, sub_cls)
            return

        if mtype in (MetaType.CLASS_POINTER, MetaType.CLASS_POINTER_ALT):
            if not isinstance(val, dict) or "__template__" not in val:
                self.write_at(pos, struct.pack("<qII", 0, 0, 0))
                return
            sub_cls = self.registry.get_by_name(val["__template__"])
            if sub_cls is None:
                raise KeyError(f"Unknown ClassPointer template: {val['__template__']}")
            self.write_at(pos, struct.pack("<qII", 0, sub_cls.name_hash, CLASS_PTR_MAGIC))

            def _flush_ptr(slot: int = pos, obj: dict[str, Any] = val, cls_s: ClassSchema = sub_cls) -> None:
                target = self.alloc(cls_s.size, alignment=16)
                self.write_at(slot, struct.pack("<q", target - slot))
                self.write_class(target, obj, cls_s)

            self.deferred.append(_flush_ptr)
            return

        if mtype == MetaType.DYNAMIC_ARRAY:
            items = list(val) if val else []
            if not items:
                self.write_at(pos, struct.pack("<qII", 0, 0, self.arr_magic))
                return
            elem_size = member.size
            if member.inner_type == MetaType.CLASS and member.class_name:
                sub_cls = self.registry.get_by_name(member.class_name)
                if sub_cls is not None:
                    elem_size = sub_cls.size
            self.write_at(pos, struct.pack("<qII", 0, len(items), self.arr_magic))

            def _flush_arr(
                slot: int = pos,
                arr: list[Any] = items,
                esize: int = elem_size,
                mem: MemberSchema = member,
            ) -> None:
                align = 16 if esize >= 16 else (8 if esize >= 8 else 4)
                target = self.alloc(len(arr) * esize, alignment=align)
                self.write_at(slot, struct.pack("<q", target - slot))
                for idx, item in enumerate(arr):
                    self.write_value(target + idx * esize, item, mem.inner_type, esize, mem)

            self.deferred.append(_flush_arr)
            return

        if mtype == MetaType.STATIC_ARRAY:
            items = list(val) if val else []
            elem_size = member.size
            if member.inner_type == MetaType.CLASS and member.class_name:
                sub_cls = self.registry.get_by_name(member.class_name)
                if sub_cls is not None:
                    elem_size = sub_cls.size
            for idx, item in enumerate(items[: member.count]):
                self.write_value(pos + idx * elem_size, item, member.inner_type, elem_size, member)
            return

        if mtype == MetaType.HASH_MAP:
            items = list(val) if val else []
            if not items:
                self.write_at(pos, struct.pack("<qII", 0, 0, self.arr_magic))
                return
            elem_size = member.size
            if member.inner_type == MetaType.CLASS and member.class_name:
                sub_cls = self.registry.get_by_name(member.class_name)
                if sub_cls is not None:
                    elem_size = sub_cls.size
            self.write_at(pos, struct.pack("<qII", 0, len(items), self.arr_magic))

            def _flush_hm(slot: int = pos, arr: list[Any] = items, esize: int = elem_size, mem: MemberSchema = member) -> None:
                target = self.alloc(len(arr) * esize, alignment=8)
                self.write_at(slot, struct.pack("<q", target - slot))
                for idx, item in enumerate(arr):
                    self.write_value(target + idx * esize, item, mem.inner_type, esize, mem)

            self.deferred.append(_flush_hm)

    def write_class(self, base: int, data: dict[str, Any], schema: ClassSchema) -> None:
        for member in schema.members:
            if member.name in data:
                self.write_value(base + member.offset, data[member.name], member.mtype, member.size, member)
            elif member.mtype in (MetaType.DYNAMIC_ARRAY, MetaType.HASH_MAP):
                self.write_at(base + member.offset, struct.pack("<qII", 0, 0, self.arr_magic))
            elif member.mtype in (MetaType.DYNAMIC_STRING, MetaType.FILENAME):
                self.queue_string(base + member.offset, "")

    def flush_all(self) -> None:
        while self.deferred:
            fn = self.deferred.popleft()
            fn()


def write_mbin_bytes(doc: MBINDocument, registry: SchemaRegistry) -> bytes:
    """Serialize an MBINDocument into NMS v3300 binary .MBIN bytes."""
    schema = registry.get_by_name(doc.template_name)
    if schema is None:
        raise KeyError(f"Unknown template schema: {doc.template_name}")

    is_geom = (doc.header.magic == MBIN_MAGIC_GEOMETRY)
    builder = _BinaryBuilder(registry, arr_magic=DYN_ARRAY_MAGIC_GEOMETRY if is_geom else DYN_ARRAY_MAGIC)
    # 32-byte v3300 header (preserve 0xDDDD... for .GEOMETRY.MBIN.PC)
    hdr = struct.pack(
        "<QIIQQ",
        doc.header.magic or MBIN_MAGIC_V3300,
        doc.header.version or MBIN_VERSION_V3300,
        schema.name_hash,
        schema.guid,
        doc.header.end_padding,
    )
    builder.buf.extend(hdr)
    assert len(builder.buf) == MBIN_HEADER_SIZE

    root_pos = builder.alloc(schema.size, alignment=1)
    builder.write_class(root_pos, doc.data, schema)
    builder.flush_all()

    # Align final file size to 8 bytes
    final_len = _align(len(builder.buf), 8)
    if final_len > len(builder.buf):
        builder.buf.extend(b"\x00" * (final_len - len(builder.buf)))
    return bytes(builder.buf)


def write_mbin(doc: MBINDocument, path: Path | str, registry: SchemaRegistry) -> Path:
    """Serialize an MBINDocument and write it to disk."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(write_mbin_bytes(doc, registry))
    return out
