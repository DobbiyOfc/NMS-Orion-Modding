"""OrionMBIN — Data-Driven, Zero-Day MBIN Compiler & Decompiler for No Man's Sky.

Extracts all cTkMetaDataClass / cTkMetaDataMember schemas directly from NMS.exe
(zero hardcoded game structs) and provides binary .MBIN reading, writing,
and `.MXML` interoperability conversion.
"""

from __future__ import annotations

from .mxml import from_mxml, from_mxml_file, to_mxml, to_mxml_file
from .reader import read_mbin, read_mbin_bytes
from .schema_extractor import SchemaRegistry, extract_schemas_from_exe
from .types import ClassSchema, MBINDocument, MBINHeader, MemberSchema, MetaType
from .writer import write_mbin, write_mbin_bytes

__all__ = [
    "MetaType",
    "MemberSchema",
    "ClassSchema",
    "MBINHeader",
    "MBINDocument",
    "SchemaRegistry",
    "extract_schemas_from_exe",
    "read_mbin",
    "read_mbin_bytes",
    "write_mbin",
    "write_mbin_bytes",
    "to_mxml",
    "to_mxml_file",
    "from_mxml",
    "from_mxml_file",
]
