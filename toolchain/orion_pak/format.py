"""OrionPak — HGPAK v2 binary format definitions & helpers.

Binary Layout (Little-Endian):
  Offset  Size  Field
  ------  ----  -----
  0x00    8     Magic: b"HGPAK\\x00\\x00\\x00"
  0x08    8     Version: uint64 (2)
  0x10    8     FileCount: uint64 (includes Entry 0 = UTF-8 path manifest)
  0x18    8     ChunkCount: uint64 (number of 64 KiB logical stream blocks)
  0x20    8     IsCompressed: uint64 (0 = raw, 1 = compressed chunks)
  0x28    8     DataOffset: uint64 (absolute byte offset where payload starts)

  0x30    FileCount * 32   File Index Table:
            each record: <16sQQ> = (md5_hash, logical_offset, uncompressed_size)
            Note: logical_offset is biased by DataOffset (stream_offset = logical_offset - DataOffset).

  +...    ChunkCount * 8   Chunk Size Table (present when IsCompressed == 1):
            each record: <Q> = compressed_chunk_size
            Compressed chunks are stored sequentially starting at DataOffset,
            each padded to a 16-byte boundary. If compressed_chunk_size == CHUNK_SIZE,
            the block is stored uncompressed as a raw fallback.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

HGPAK_MAGIC = b"HGPAK\x00\x00\x00"
HGPAK_VERSION = 2
HEADER_SIZE = 48
ENTRY_SIZE = 32
CHUNK_SIZE = 0x10000  # 64 KiB logical decompression block (verified on NMS PCBANKS)
BLOCK_ALIGN = 16

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

_HEADER_STRUCT = struct.Struct("<8sQQQQQ")
_ENTRY_STRUCT = struct.Struct("<16sQQ")


def align_up(value: int, alignment: int = BLOCK_ALIGN) -> int:
    rem = value % alignment
    return value if rem == 0 else value + (alignment - rem)


def normalize_vpath(path: str) -> str:
    """Normalize a No Man's Sky virtual path (forward slashes, lowercase, no leading slash)."""
    norm = path.replace("\\", "/").strip()
    while norm.startswith("/"):
        norm = norm[1:]
    return norm.lower()


def hash_vpath(vpath: str) -> bytes:
    """Compute the 16-byte MD5 identifier used by HGPAK v2 file index entries."""
    return hashlib.md5(normalize_vpath(vpath).encode("utf-8")).digest()


@dataclass(frozen=True, slots=True)
class PakHeader:
    version: int
    file_count: int
    chunk_count: int
    is_compressed: bool
    data_offset: int

    def pack(self) -> bytes:
        return _HEADER_STRUCT.pack(
            HGPAK_MAGIC,
            self.version,
            self.file_count,
            self.chunk_count,
            1 if self.is_compressed else 0,
            self.data_offset,
        )

    @classmethod
    def unpack(cls, buf: bytes | memoryview) -> "PakHeader":
        if len(buf) < HEADER_SIZE:
            raise ValueError(f"Truncated HGPAK header ({len(buf)} < {HEADER_SIZE} bytes)")
        magic, ver, fcnt, ccnt, comp, doff = _HEADER_STRUCT.unpack_from(buf, 0)
        if magic[:5] != b"HGPAK":
            raise ValueError(f"Invalid HGPAK magic: {magic!r}")
        if ver != HGPAK_VERSION:
            raise ValueError(f"Unsupported HGPAK version: {ver} (expected {HGPAK_VERSION})")
        return cls(
            version=ver,
            file_count=fcnt,
            chunk_count=ccnt,
            is_compressed=bool(comp),
            data_offset=doff,
        )


@dataclass(frozen=True, slots=True)
class PakEntry:
    vpath: str
    md5_hash: bytes
    stream_offset: int
    size: int

    def pack(self, data_offset: int) -> bytes:
        return _ENTRY_STRUCT.pack(self.md5_hash, data_offset + self.stream_offset, self.size)

    @classmethod
    def unpack_raw(cls, buf: bytes | memoryview, pos: int, data_offset: int) -> tuple[bytes, int, int]:
        h, abs_off, sz = _ENTRY_STRUCT.unpack_from(buf, pos)
        return h, abs_off - data_offset, sz
