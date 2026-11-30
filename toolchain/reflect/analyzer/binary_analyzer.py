"""Binary Analyzer — PE sections, .pdata function table, RTTI descriptors, and call-graph helpers."""

from __future__ import annotations

import bisect
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pefile

from toolchain.ui_tokens.config import get_nms_exe_path
from toolchain.reflect.analyzer.disassembler import DecodedInstruction, decode_buffer
from toolchain.reflect.scanners.aob_scanner import fnv1a_64


@dataclass(frozen=True)
class BinaryFingerprint:
    build_id: str
    pe_timestamp: str
    image_size: int
    exe_size: int
    text_hash: str


class BinaryAnalyzer:
    """Unified offline PE analyzer for NMS.exe (sections, .pdata, disassembly, RTTI, callers)."""

    def __init__(self, exe_path: Optional[Path] = None) -> None:
        self.exe_path = Path(exe_path) if exe_path else get_nms_exe_path()
        self.pe = pefile.PE(str(self.exe_path), fast_load=True)
        text_sec = next(s for s in self.pe.sections if s.Name.startswith(b".text"))
        self.text: bytes = text_sec.get_data()
        self.text_rva: int = int(text_sec.VirtualAddress)
        self.image_base: int = int(self.pe.OPTIONAL_HEADER.ImageBase)

        rdata_sec = next((s for s in self.pe.sections if s.Name.startswith(b".rdata")), None)
        self.rdata: bytes = rdata_sec.get_data() if rdata_sec else b""
        self.rdata_rva: int = int(rdata_sec.VirtualAddress) if rdata_sec else 0

        self._pdata_begins: list[int] = []
        self._pdata_ends: list[int] = []
        pdata_sec = next((s for s in self.pe.sections if s.Name.startswith(b".pdata")), None)
        if pdata_sec is not None:
            raw = pdata_sec.get_data()
            for off in range(0, len(raw) - 11, 12):
                b, e, _ = struct.unpack_from("<III", raw, off)
                if b and e > b:
                    self._pdata_begins.append(b)
                    self._pdata_ends.append(e)

    def fingerprint(self) -> BinaryFingerprint:
        sample = bytearray(self.text[:65536])
        sample.extend(self.text[65536::4096])
        th = f"0x{fnv1a_64(bytes(sample)):016X}"
        ts = f"0x{self.pe.FILE_HEADER.TimeDateStamp:08X}"
        return BinaryFingerprint(
            build_id=f"build_{self.pe.FILE_HEADER.TimeDateStamp:08X}",
            pe_timestamp=ts,
            image_size=int(self.pe.OPTIONAL_HEADER.SizeOfImage),
            exe_size=self.exe_path.stat().st_size,
            text_hash=th,
        )

    def function_bounds(self, rva: int) -> tuple[int, int]:
        """Return `(begin_rva, end_rva)` from `.pdata` (falls back to `(rva, rva + 0x100)` for leaf functions)."""
        if self._pdata_begins:
            idx = bisect.bisect_right(self._pdata_begins, rva) - 1
            if 0 <= idx < len(self._pdata_begins):
                b = self._pdata_begins[idx]
                e = self._pdata_ends[idx]
                if b <= rva < e:
                    return b, e
        return rva, min(self.text_rva + len(self.text), rva + 0x100)

    def decode_function(self, func_rva: int, *, max_bytes: int = 0x600, max_instructions: int = 256) -> list[DecodedInstruction]:
        b, e = self.function_bounds(func_rva)
        start = func_rva
        span = (e - start) if (b == func_rva and (e - start) >= 0x20) else max_bytes
        end = min(start + span, start + max_bytes)
        off0 = start - self.text_rva
        off1 = min(len(self.text), end - self.text_rva)
        if off0 < 0 or off0 >= len(self.text):
            return []
        return decode_buffer(self.text[off0:off1], start, max_instructions=max_instructions)

    def find_rtti_class_descriptors(self, class_substring: str, *, limit: int = 20) -> list[tuple[int, str]]:
        """Locate MSVC x64 RTTI TypeDescriptor mangled names (`.?AV<Class>@@`) in `.data`/`.rdata`."""
        needle = class_substring.encode("ascii", errors="ignore")
        hits: list[tuple[int, str]] = []
        for sec in self.pe.sections:
            sname = sec.Name.rstrip(b"\x00")
            if sname not in (b".data", b".rdata"):
                continue
            blob = sec.get_data()
            base_rva = int(sec.VirtualAddress)
            pos = 0
            while len(hits) < limit:
                idx = blob.find(b".?AV", pos)
                if idx < 0:
                    break
                end = blob.find(b"\x00", idx, idx + 160)
                if end > idx:
                    raw_name = blob[idx:end]
                    if needle in raw_name:
                        hits.append((base_rva + idx, raw_name.decode("ascii", errors="ignore")))
                pos = idx + 4
        return hits

    def find_direct_callers(self, target_rva: int, *, limit: int = 32) -> list[tuple[int, int]]:
        """Return `[(call_rva, caller_func_begin), ...]` for all `E8` calls to `target_rva`."""
        out: list[tuple[int, int]] = []
        pos = 0
        lim = len(self.text) - 5
        while pos < lim and len(out) < limit:
            idx = self.text.find(b"\xE8", pos, lim)
            if idx < 0:
                break
            rel = struct.unpack_from("<i", self.text, idx + 1)[0]
            if self.text_rva + idx + 5 + rel == target_rva:
                call_rva = self.text_rva + idx
                fb, _ = self.function_bounds(call_rva)
                out.append((call_rva, fb))
            pos = idx + 1
        return out

