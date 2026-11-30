"""Core type definitions for OrionMBIN (cTkMetaData type system & MBIN structures)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Optional

MBIN_MAGIC_V3300 = 0xCCCCCCCCCCCCCCCC
MBIN_MAGIC_GEOMETRY = 0xDDDDDDDDDDDDDDDD
MBIN_VERSION_V3300 = 3300  # 0x0CE4 (NMS Worlds Part II / v5.x+)
MBIN_HEADER_SIZE = 0x20
DYN_ARRAY_MAGIC = 0xAAAAAA01
DYN_ARRAY_MAGIC_GEOMETRY = 0x00000101
CLASS_PTR_MAGIC = 0xEEEEEE01


class MetaType(IntEnum):
    """Exact NMS cTkMetaDataMember::eType enum values extracted from NMS.exe."""

    UNDEFINED = 0x00
    BOOL = 0x01
    BYTE = 0x02
    CLASS = 0x03
    CLASS_POINTER = 0x04
    CLASS_POINTER_ALT = 0x05
    COLOUR = 0x06
    DYNAMIC_ARRAY = 0x07
    DYNAMIC_STRING = 0x08
    DYNAMIC_WIDE_STRING = 0x09
    HASHED_STRING = 0x0A
    ENUM = 0x0B
    FILENAME = 0x0C
    FLAGS = 0x0D
    FLOAT = 0x0E
    DOUBLE = 0x0F
    ID128 = 0x10
    ID256 = 0x11
    LOC_ID = 0x12
    INT8 = 0x13
    INT16 = 0x14
    INT32 = 0x15
    INT64 = 0x16
    NODE_HANDLE = 0x17
    RESOURCE = 0x18
    SEED = 0x19
    STATIC_ARRAY = 0x1A
    STRING32 = 0x1B
    STRING64 = 0x1C
    STRING128 = 0x1D
    STRING256 = 0x1E
    STRING512 = 0x1F
    STRING1024 = 0x20
    STRING2048 = 0x21
    UINT8 = 0x22
    UINT16 = 0x23
    UINT32 = 0x24
    UINT64 = 0x25
    UNIQUE_ID = 0x26
    VECTOR2F = 0x27
    VECTOR3F = 0x28
    VECTOR4F = 0x29
    VECTOR2I = 0x2A
    VECTOR4I = 0x2B
    VECTOR4U = 0x2C
    WIDE_CHAR = 0x2D
    HASH_MAP = 0x2E
    COLOUR32 = 0x2F


FIXED_STRING_SIZES: dict[int, int] = {
    MetaType.ID128: 0x10,
    MetaType.ID256: 0x20,
    MetaType.LOC_ID: 0x20,
    MetaType.STRING32: 0x20,
    MetaType.STRING64: 0x40,
    MetaType.STRING128: 0x80,
    MetaType.STRING256: 0x100,
    MetaType.STRING512: 0x200,
    MetaType.STRING1024: 0x400,
    MetaType.STRING2048: 0x800,
}


@dataclass(frozen=True)
class MemberSchema:
    name: str
    name_hash: int
    mtype: int
    inner_type: int
    size: int
    count: int
    offset: int
    class_name: Optional[str] = None
    enum_values: dict[int, str] = field(default_factory=dict)

    @property
    def enum_by_name(self) -> dict[str, int]:
        return {v: k for k, v in self.enum_values.items()}

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name,
            "hash": self.name_hash,
            "type": self.mtype,
            "inner": self.inner_type,
            "size": self.size,
            "count": self.count,
            "offset": self.offset,
        }
        if self.class_name:
            d["class"] = self.class_name
        if self.enum_values:
            d["enum"] = {str(k): v for k, v in self.enum_values.items()}
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MemberSchema":
        raw_enum = d.get("enum") or {}
        return cls(
            name=d["name"],
            name_hash=int(d["hash"]),
            mtype=int(d["type"]),
            inner_type=int(d["inner"]),
            size=int(d["size"]),
            count=int(d["count"]),
            offset=int(d["offset"]),
            class_name=d.get("class"),
            enum_values={int(k): str(v) for k, v in raw_enum.items()},
        )


@dataclass(frozen=True)
class ClassSchema:
    name: str
    name_hash: int
    guid: int
    size: int
    members: tuple[MemberSchema, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "hash": self.name_hash,
            "guid": self.guid,
            "size": self.size,
            "members": [m.to_dict() for m in self.members],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ClassSchema":
        return cls(
            name=d["name"],
            name_hash=int(d["hash"]),
            guid=int(d["guid"]),
            size=int(d["size"]),
            members=tuple(MemberSchema.from_dict(m) for m in d.get("members", [])),
        )


@dataclass
class MBINHeader:
    magic: int = MBIN_MAGIC_V3300
    version: int = MBIN_VERSION_V3300
    name_hash: int = 0
    guid: int = 0
    end_padding: int = 0


@dataclass
class MBINDocument:
    template_name: str
    header: MBINHeader
    data: dict[str, Any]
