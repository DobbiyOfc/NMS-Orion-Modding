"""OrionPak — High-Performance Native HGPAK v2 Reader & Writer.

Features:
  - Memory-mapped (`mmap`) random-access reader with bounded LRU chunk cache (default 64 x 128 KiB = 8 MiB)
  - Zero-tempfile in-memory extraction (`read_bytes`) reading only the exact chunks spanning a file
  - Complete HGPAK v2 archive writer (`create`, `pack_directory`) supporting Zstd & raw uncompressed modes
  - Built-in archive integrity verifier (`verify`)
"""

from __future__ import annotations

import fnmatch
import mmap
import pathlib
import struct
from collections import OrderedDict
from typing import Iterable, Iterator, Sequence

import zstandard as zstd

from .format import (
    BLOCK_ALIGN,
    CHUNK_SIZE,
    ENTRY_SIZE,
    HEADER_SIZE,
    HGPAK_VERSION,
    ZSTD_MAGIC,
    PakEntry,
    PakHeader,
    align_up,
    hash_vpath,
    normalize_vpath,
)


class OrionPak:
    """Random-access HGPAK v2 archive reader & static archive builder."""

    def __init__(self, path: str | pathlib.Path, *, cache_chunks: int = 64) -> None:
        self.path = pathlib.Path(path)
        self._cache_limit = max(4, int(cache_chunks))
        self._chunk_cache: OrderedDict[int, bytes] = OrderedDict()
        self._zstd_dec = zstd.ZstdDecompressor()

        self._fp = self.path.open("rb")
        self._file_size = self.path.stat().st_size
        self._mm = mmap.mmap(self._fp.fileno(), 0, access=mmap.ACCESS_READ)

        self.header = PakHeader.unpack(self._mm)
        self._chunk_offsets: list[int] = []
        self._chunk_sizes: list[int] = []
        self._entries_by_path: dict[str, PakEntry] = {}
        self._entries_by_hash: dict[bytes, PakEntry] = {}
        self._manifest_entry: PakEntry | None = None

        self._parse_tables()

    def _parse_tables(self) -> None:
        hdr = self.header
        # 1. Read raw file index records
        raw_records: list[tuple[bytes, int, int]] = []
        pos = HEADER_SIZE
        for _ in range(hdr.file_count):
            raw_records.append(PakEntry.unpack_raw(self._mm, pos, hdr.data_offset))
            pos += ENTRY_SIZE

        # 2. Read chunk size table & precompute 16-byte-aligned physical offsets
        if hdr.is_compressed and hdr.chunk_count > 0:
            chunk_sizes = struct.unpack_from(f"<{hdr.chunk_count}Q", self._mm, pos)
            self._chunk_sizes = list(chunk_sizes)
            phys = hdr.data_offset
            offsets: list[int] = []
            for csz in self._chunk_sizes:
                offsets.append(phys)
                phys = align_up(phys + csz, BLOCK_ALIGN)
            self._chunk_offsets = offsets

        if not raw_records:
            return

        # 3. Entry 0 is the UTF-8 newline-delimited manifest listing virtual paths for entries 1..N-1
        m_hash, m_off, m_size = raw_records[0]
        self._manifest_entry = PakEntry("__manifest__", m_hash, m_off, m_size)
        manifest_bytes = self._read_logical_slice(m_off, m_size)
        manifest_lines = [
            line.strip()
            for line in manifest_bytes.decode("utf-8", errors="replace").splitlines()
            if line.strip()
        ]

        # 4. Pair manifest paths with records 1..N-1
        for idx in range(1, len(raw_records)):
            rec_hash, rec_off, rec_sz = raw_records[idx]
            vpath = normalize_vpath(manifest_lines[idx - 1]) if (idx - 1) < len(manifest_lines) else f"__unnamed_{idx}__"
            entry = PakEntry(vpath=vpath, md5_hash=rec_hash, stream_offset=rec_off, size=rec_sz)
            self._entries_by_path[vpath] = entry
            self._entries_by_hash[rec_hash] = entry

    def _decode_chunk(self, chunk_idx: int) -> bytes:
        cached = self._chunk_cache.get(chunk_idx)
        if cached is not None:
            self._chunk_cache.move_to_end(chunk_idx)
            return cached

        phys_off = self._chunk_offsets[chunk_idx]
        comp_size = self._chunk_sizes[chunk_idx]
        raw_block = self._mm[phys_off : phys_off + comp_size]

        if comp_size == CHUNK_SIZE and not raw_block.startswith(ZSTD_MAGIC):
            # Uncompressed fallback block
            out = bytes(raw_block)
        elif raw_block.startswith(ZSTD_MAGIC):
            out = self._zstd_dec.decompress(raw_block, max_output_size=CHUNK_SIZE)
        else:
            # Raw block fallback (e.g. final small uncompressed chunk)
            out = bytes(raw_block)

        self._chunk_cache[chunk_idx] = out
        if len(self._chunk_cache) > self._cache_limit:
            self._chunk_cache.popitem(last=False)
        return out

    def _read_logical_slice(self, stream_offset: int, size: int) -> bytes:
        if size <= 0:
            return b""
        if not self.header.is_compressed:
            start = self.header.data_offset + stream_offset
            return bytes(self._mm[start : start + size])

        first_chunk = stream_offset // CHUNK_SIZE
        last_chunk = (stream_offset + size - 1) // CHUNK_SIZE
        if first_chunk == last_chunk:
            chunk = self._decode_chunk(first_chunk)
            local_off = stream_offset - first_chunk * CHUNK_SIZE
            return chunk[local_off : local_off + size]

        out = bytearray(size)
        written = 0
        for cidx in range(first_chunk, last_chunk + 1):
            chunk = self._decode_chunk(cidx)
            chunk_start = cidx * CHUNK_SIZE
            lo = max(0, stream_offset - chunk_start)
            hi = min(len(chunk), (stream_offset + size) - chunk_start)
            span = hi - lo
            out[written : written + span] = chunk[lo:hi]
            written += span
        return bytes(out)

    # --- Public Reader API ---

    @property
    def filenames(self) -> list[str]:
        return list(self._entries_by_path.keys())

    def __len__(self) -> int:
        return len(self._entries_by_path)

    def __contains__(self, vpath: str) -> bool:
        return normalize_vpath(vpath) in self._entries_by_path

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries_by_path.keys())

    def stat(self, vpath: str) -> PakEntry:
        key = normalize_vpath(vpath)
        entry = self._entries_by_path.get(key)
        if entry is None:
            raise FileNotFoundError(f"'{vpath}' not found in {self.path.name}")
        return entry

    def list_files(self, pattern: str | None = None) -> list[str]:
        if not pattern:
            return self.filenames
        pat = normalize_vpath(pattern)
        return [vp for vp in self._entries_by_path if fnmatch.fnmatch(vp, pat)]

    def read_bytes(self, vpath: str) -> bytes:
        entry = self.stat(vpath)
        return self._read_logical_slice(entry.stream_offset, entry.size)

    def extract(self, vpaths: Iterable[str], out_dir: str | pathlib.Path) -> list[pathlib.Path]:
        root = pathlib.Path(out_dir)
        written: list[pathlib.Path] = []
        for vp in vpaths:
            entry = self.stat(vp)
            dst = root / entry.vpath
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(self._read_logical_slice(entry.stream_offset, entry.size))
            written.append(dst)
        return written

    def extract_all(self, out_dir: str | pathlib.Path) -> list[pathlib.Path]:
        return self.extract(self.filenames, out_dir)

    def unpack(self, out_dir: str | pathlib.Path, vpaths: Iterable[str] | None = None) -> list[pathlib.Path]:
        """Convenience alias for extracting a subset (or all) files to a directory."""
        return self.extract(self.filenames if vpaths is None else vpaths, out_dir)

    def verify(self, *, check_chunks: bool = False) -> dict[str, object]:
        ok = True
        errors: list[str] = []
        if self.header.is_compressed:
            if len(self._chunk_offsets) != self.header.chunk_count:
                ok = False
                errors.append("Chunk count mismatch")
            elif self._chunk_offsets:
                last_end = self._chunk_offsets[-1] + self._chunk_sizes[-1]
                if last_end > self._file_size:
                    ok = False
                    errors.append(f"Last chunk overflows EOF ({last_end} > {self._file_size})")
            if check_chunks and ok:
                for i in range(self.header.chunk_count):
                    try:
                        _ = self._decode_chunk(i)
                    except Exception as exc:
                        ok = False
                        errors.append(f"Chunk {i} decode failed: {exc}")
                        break
        return {
            "path": str(self.path),
            "valid": ok,
            "version": self.header.version,
            "compressed": self.header.is_compressed,
            "file_count": len(self._entries_by_path),
            "chunk_count": self.header.chunk_count,
            "archive_bytes": self._file_size,
            "errors": errors,
        }

    def close(self) -> None:
        self._chunk_cache.clear()
        if getattr(self, "_mm", None) is not None:
            self._mm.close()
            self._mm = None  # type: ignore[assignment]
        if getattr(self, "_fp", None) is not None:
            self._fp.close()
            self._fp = None  # type: ignore[assignment]

    def __enter__(self) -> "OrionPak":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # --- Complete HGPAK v2 Writer ---

    @staticmethod
    def create(
        out_path: str | pathlib.Path,
        files: Sequence[tuple[str, bytes]],
        *,
        compress: bool = True,
        zstd_level: int = 3,
    ) -> dict[str, object]:
        """Create a standards-compliant HGPAK v2 .pak archive from (vpath, bytes) pairs."""
        out_fp = pathlib.Path(out_path)
        out_fp.parent.mkdir(parents=True, exist_ok=True)

        # Deduplicate & normalize virtual paths deterministically
        norm_items: list[tuple[str, bytes]] = []
        seen: set[str] = set()
        for raw_vp, payload in files:
            vp = normalize_vpath(raw_vp)
            if not vp or vp in seen:
                continue
            seen.add(vp)
            norm_items.append((vp, payload))
        norm_items.sort(key=lambda kv: kv[0])

        # Build Entry 0 (UTF-8 manifest with CRLF line endings matching vanilla NMS)
        manifest_bytes = ("\r\n".join(vp for vp, _ in norm_items) + ("\r\n" if norm_items else "")).encode("utf-8")

        # Assemble logical uncompressed stream (16-byte aligned entries)
        stream = bytearray()
        entries: list[PakEntry] = []

        def append_stream(vpath: str, md5_h: bytes, data: bytes) -> None:
            off = len(stream)
            stream.extend(data)
            pad = align_up(len(stream), BLOCK_ALIGN) - len(stream)
            if pad:
                stream.extend(b"\x00" * pad)
            entries.append(PakEntry(vpath=vpath, md5_hash=md5_h, stream_offset=off, size=len(data)))

        # Entry 0: manifest (MD5 of manifest bytes)
        append_stream("__manifest__", hash_vpath("__manifest__"), manifest_bytes)
        for vp, payload in norm_items:
            append_stream(vp, hash_vpath(vp), payload)

        total_logical = len(stream)
        file_count = len(entries)

        if compress:
            cctx = zstd.ZstdCompressor(level=zstd_level)
            compressed_chunks: list[bytes] = []
            chunk_sizes: list[int] = []
            for start in range(0, total_logical, CHUNK_SIZE):
                block = bytes(stream[start : start + CHUNK_SIZE])
                comp = cctx.compress(block)
                # Use raw fallback if Zstd didn't shrink a full 128 KiB block
                if len(comp) >= CHUNK_SIZE and len(block) == CHUNK_SIZE:
                    comp = block
                compressed_chunks.append(comp)
                chunk_sizes.append(len(comp))
            chunk_count = len(compressed_chunks)
            raw_header_end = HEADER_SIZE + file_count * ENTRY_SIZE + chunk_count * 8
            data_offset = align_up(raw_header_end, BLOCK_ALIGN)
        else:
            compressed_chunks = []
            chunk_sizes = []
            chunk_count = 0
            raw_header_end = HEADER_SIZE + file_count * ENTRY_SIZE
            data_offset = align_up(raw_header_end, BLOCK_ALIGN)

        hdr = PakHeader(
            version=HGPAK_VERSION,
            file_count=file_count,
            chunk_count=chunk_count,
            is_compressed=compress,
            data_offset=data_offset,
        )

        with out_fp.open("wb") as f:
            f.write(hdr.pack())
            for e in entries:
                f.write(e.pack(data_offset))
            if compress and chunk_sizes:
                f.write(struct.pack(f"<{chunk_count}Q", *chunk_sizes))
            hdr_pad = data_offset - raw_header_end
            if hdr_pad > 0:
                f.write(b"\x00" * hdr_pad)

            if compress:
                for comp in compressed_chunks:
                    f.write(comp)
                    cpad = align_up(len(comp), BLOCK_ALIGN) - len(comp)
                    if cpad:
                        f.write(b"\x00" * cpad)
            else:
                f.write(stream)

        out_size = out_fp.stat().st_size
        return {
            "output": str(out_fp),
            "files": len(norm_items),
            "compressed": compress,
            "chunks": chunk_count,
            "logical_bytes": total_logical,
            "archive_bytes": out_size,
            "ratio": round(out_size / max(total_logical, 1), 3),
        }


def pack_directory(
    src_dir: str | pathlib.Path,
    out_pak: str | pathlib.Path,
    *,
    compress: bool = True,
    zstd_level: int = 3,
) -> dict[str, object]:
    """Pack an entire loose NMS mod folder into an HGPAK v2 .pak archive."""
    root = pathlib.Path(src_dir).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Source directory not found: {root}")
    items: list[tuple[str, bytes]] = []
    for fp in sorted(root.rglob("*")):
        if fp.is_file():
            rel = fp.relative_to(root).as_posix()
            items.append((rel, fp.read_bytes()))
    return OrionPak.create(out_pak, items, compress=compress, zstd_level=zstd_level)
