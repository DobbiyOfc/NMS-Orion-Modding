"""OrionDiscover — On-Demand Symbol, XRef, Caller, and Unique AOB Discovery Tool for NMS.exe.

Runs ONLY when explicitly invoked by a developer (never executed during game runtime):
  python -m orion_reflect.discover strings "Freighter" --limit 15
  python -m orion_reflect.discover xrefs "UI/PORTAL/PORTALPAGE.MBIN"
  python -m orion_reflect.discover callers 0x2C7980
  python -m orion_reflect.discover aob 0x2C7980
  python -m orion_reflect.discover propose MyNewFunc 0x2C7980

Works 100% standalone directly on `NMS.exe` using PE `.pdata` (x64 RUNTIME_FUNCTION table)
to resolve exact function boundaries, `LEA reg, [rip+disp32]` XRefs, `E8` callers, and
auto-wildcarded 1-hit unique AOB signatures.
"""

from __future__ import annotations

import argparse
import bisect
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pefile

from toolchain.ui_tokens.config import get_nms_exe_path
from toolchain.reflect.scanners.aob_scanner import scan_aob


@dataclass(frozen=True)
class FunctionBounds:
    begin_rva: int
    end_rva: int

    @property
    def size(self) -> int:
        return self.end_rva - self.begin_rva


@dataclass(frozen=True)
class StringMatch:
    rva: int
    value: str


@dataclass(frozen=True)
class XRefMatch:
    instr_rva: int
    func_begin: int
    func_size: int


@dataclass(frozen=True)
class CallerMatch:
    call_rva: int
    caller_begin: int
    gapp_rva: int = 0
    member_offset: int = 0


class OrionDiscover:
    """On-demand offline reverse-engineering helper built into OrionReflect."""

    def __init__(self, exe_path: Optional[Path] = None) -> None:
        self.exe_path = Path(exe_path) if exe_path else get_nms_exe_path()
        self._pe: Optional[pefile.PE] = None
        self._text: bytes = b""
        self._text_rva: int = 0
        self._pdata_begins: list[int] = []
        self._pdata_ends: list[int] = []

    def _ensure_loaded(self) -> None:
        if self._pe is not None:
            return
        pe = pefile.PE(str(self.exe_path), fast_load=True)
        self._pe = pe
        text_sec = next(s for s in pe.sections if s.Name.startswith(b".text"))
        self._text = text_sec.get_data()
        self._text_rva = int(text_sec.VirtualAddress)

        # Parse .pdata (RUNTIME_FUNCTION: uint32 BeginAddress, EndAddress, UnwindData)
        pdata_sec = next((s for s in pe.sections if s.Name.startswith(b".pdata")), None)
        if pdata_sec is not None:
            raw = pdata_sec.get_data()
            begins: list[int] = []
            ends: list[int] = []
            for off in range(0, len(raw) - 11, 12):
                b, e, _ = struct.unpack_from("<III", raw, off)
                if b and e > b:
                    begins.append(b)
                    ends.append(e)
            self._pdata_begins = begins
            self._pdata_ends = ends

    def function_at(self, rva: int) -> Optional[FunctionBounds]:
        """Resolve exact x64 function boundaries containing `rva` via PE `.pdata`."""
        self._ensure_loaded()
        if not self._pdata_begins:
            return None
        idx = bisect.bisect_right(self._pdata_begins, rva) - 1
        if 0 <= idx < len(self._pdata_begins):
            b = self._pdata_begins[idx]
            e = self._pdata_ends[idx]
            if b <= rva < e:
                return FunctionBounds(begin_rva=b, end_rva=e)
        return None

    def find_strings(self, query: str, *, case_sensitive: bool = False, limit: int = 25) -> list[StringMatch]:
        """Search ASCII strings in `.rdata` and `.data` sections of `NMS.exe`."""
        self._ensure_loaded()
        assert self._pe is not None
        needle = query.encode("ascii", errors="ignore")
        if not needle:
            return []
        needle_cmp = needle if case_sensitive else needle.lower()

        results: list[StringMatch] = []
        for sec in self._pe.sections:
            name = sec.Name.rstrip(b"\x00")
            if name not in (b".rdata", b".data"):
                continue
            blob = sec.get_data()
            search_blob = blob if case_sensitive else blob.lower()
            base_rva = int(sec.VirtualAddress)
            pos = 0
            while len(results) < limit:
                idx = search_blob.find(needle_cmp, pos)
                if idx < 0:
                    break
                # Expand to null-terminated printable ASCII string bounds
                start = idx
                while start > 0 and 0x20 <= blob[start - 1] <= 0x7E:
                    start -= 1
                end = idx + len(needle)
                while end < len(blob) and 0x20 <= blob[end] <= 0x7E:
                    end += 1
                if end - start >= len(needle):
                    sval = blob[start:end].decode("ascii", errors="ignore")
                    results.append(StringMatch(rva=base_rva + start, value=sval))
                pos = end + 1
        return results

    def find_xrefs_to_rva(self, target_rva: int, *, limit: int = 25) -> list[XRefMatch]:
        """Find `LEA reg, [rip + disp32]` (48/4C 8D <modrm> <disp32>) references in `.text`."""
        self._ensure_loaded()
        text = self._text
        text_rva = self._text_rva
        results: list[XRefMatch] = []
        n = len(text) - 7
        i = 0
        while i < n and len(results) < limit:
            idx = text.find(b"\x8D", i, n)
            if idx < 1:
                break
            rex = text[idx - 1]
            modrm = text[idx + 1]
            # RIP-relative addressing has mod==00 and rm==101 -> (modrm & 0xC7) == 0x05
            if rex in (0x48, 0x4C) and (modrm & 0xC7) == 0x05:
                disp = struct.unpack_from("<i", text, idx + 2)[0]
                instr_rva = text_rva + idx - 1
                if instr_rva + 7 + disp == target_rva:
                    fb = self.function_at(instr_rva)
                    results.append(
                        XRefMatch(
                            instr_rva=instr_rva,
                            func_begin=fb.begin_rva if fb else instr_rva,
                            func_size=fb.size if fb else 0,
                        )
                    )
            i = idx + 1
        return results

    def find_callers(self, target_rva: int, *, limit: int = 25) -> list[CallerMatch]:
        """Find `E8 <rel32>` direct calls to `target_rva` and extract any `gApp + member_off` setup."""
        self._ensure_loaded()
        text = self._text
        text_rva = self._text_rva
        results: list[CallerMatch] = []
        pos = 0
        limit_pos = len(text) - 5
        while pos < limit_pos and len(results) < limit:
            idx = text.find(b"\xE8", pos, limit_pos)
            if idx < 0:
                break
            rel = struct.unpack_from("<i", text, idx + 1)[0]
            if text_rva + idx + 5 + rel == target_rva:
                call_rva = text_rva + idx
                fb = self.function_at(call_rva)
                gapp = 0
                moff = 0
                if idx >= 14 and text[idx - 7 : idx - 4] == b"\x48\x81\xC1" and text[idx - 14 : idx - 11] == b"\x48\x8B\x0D":
                    gdisp = struct.unpack_from("<i", text, idx - 11)[0]
                    gapp = (text_rva + idx - 7) + gdisp
                    moff = struct.unpack_from("<I", text, idx - 4)[0]
                results.append(
                    CallerMatch(
                        call_rva=call_rva,
                        caller_begin=fb.begin_rva if fb else call_rva,
                        gapp_rva=gapp,
                        member_offset=moff,
                    )
                )
            pos = idx + 1
        return results

    @staticmethod
    def _wildcard_x64_prologue(raw: bytes) -> list[str]:
        """Apply conservative x64 operand wildcarding (RIP-rel, stack imm, call/jmp rel32)."""
        tokens = [f"{b:02X}" for b in raw]
        i = 0
        n = len(raw)
        while i < n:
            b = raw[i]
            # E8/E9 rel32
            if b in (0xE8, 0xE9) and i + 5 <= n:
                for k in range(1, 5):
                    tokens[i + k] = "?"
                i += 5
                continue
            # 48/4C 8B/8D [rip+disp32]
            if b in (0x48, 0x4C) and i + 7 <= n and raw[i + 1] in (0x8B, 0x8D) and (raw[i + 2] & 0xC7) == 0x05:
                for k in range(3, 7):
                    tokens[i + k] = "?"
                i += 7
                continue
            # 48 83 EC imm8 (sub rsp, imm8)
            if b == 0x48 and i + 4 <= n and raw[i + 1] == 0x83 and raw[i + 2] == 0xEC:
                tokens[i + 3] = "?"
                i += 4
                continue
            # 48 81 EC imm32 (sub rsp, imm32)
            if b == 0x48 and i + 7 <= n and raw[i + 1] == 0x81 and raw[i + 2] == 0xEC:
                for k in range(3, 7):
                    tokens[i + k] = "?"
                i += 7
                continue
            # 48 89 xx 24 imm8 (mov [rsp+imm8], reg)
            if b == 0x48 and i + 5 <= n and raw[i + 1] == 0x89 and raw[i + 3] == 0x24:
                tokens[i + 4] = "?"
                i += 5
                continue
            i += 1
        return tokens

    def generate_unique_aob(self, func_rva: int, *, min_len: int = 20, max_len: int = 80) -> tuple[str, int]:
        """Generate an auto-wildcarded AOB signature starting at `func_rva` and expand until 1-hit unique."""
        self._ensure_loaded()
        off = func_rva - self._text_rva
        if off < 0 or off + min_len > len(self._text):
            raise ValueError(f"RVA 0x{func_rva:X} outside .text section")
        fb = self.function_at(func_rva)
        cap = min(max_len, fb.end_rva - func_rva) if fb else max_len

        last_sig = ""
        last_hits = 0
        for length in range(min_len, max(min_len, cap) + 1, 4):
            tokens = self._wildcard_x64_prologue(self._text[off : off + length])
            # Trim trailing wildcards
            while tokens and tokens[-1] == "?":
                tokens.pop()
            sig = " ".join(tokens)
            hits = scan_aob(self._text, self._text_rva, sig)
            last_sig = sig
            last_hits = len(hits)
            if len(hits) == 1 and hits[0] == func_rva:
                return sig, 1
        return last_sig, last_hits


def _parse_int(val: str) -> int:
    return int(val, 0)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m orion_reflect.discover",
        description="On-demand NMS.exe symbol, XRef, caller, and unique AOB discovery tool.",
    )
    parser.add_argument("--exe", type=Path, default=None, help="Optional path to NMS.exe")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_str = sub.add_parser("strings", help="Search ASCII strings in NMS.exe")
    p_str.add_argument("query", help="Substring to search")
    p_str.add_argument("--limit", type=int, default=20)

    p_xr = sub.add_parser("xrefs", help="Find functions referencing a string or RVA")
    p_xr.add_argument("target", help="Exact string text or hex RVA (e.g. 0x123456)")
    p_xr.add_argument("--limit", type=int, default=20)

    p_call = sub.add_parser("callers", help="Find direct E8 callers of a function RVA")
    p_call.add_argument("rva", type=_parse_int)
    p_call.add_argument("--limit", type=int, default=20)

    p_aob = sub.add_parser("aob", help="Generate and verify a 1-hit unique AOB signature for a function RVA")
    p_aob.add_argument("rva", type=_parse_int)

    p_prop = sub.add_parser("propose", help="Generate a ready-to-paste OrionReflect AOB_SIGNATURES entry")
    p_prop.add_argument("name", help="Symbol name (e.g. Freighter_Warp)")
    p_prop.add_argument("rva", type=_parse_int)

    args = parser.parse_args(argv)
    disc = OrionDiscover(args.exe)

    if args.cmd == "strings":
        hits = disc.find_strings(args.query, limit=args.limit)
        for h in hits:
            print(f"  0x{h.rva:08X}  {h.value}")
        print(f"Found {len(hits)} string(s).")
        return 0

    if args.cmd == "xrefs":
        if args.target.lower().startswith("0x"):
            targets = [StringMatch(rva=_parse_int(args.target), value=args.target)]
        else:
            targets = [s for s in disc.find_strings(args.target, limit=10) if s.value.lower() == args.target.lower()]
            if not targets:
                targets = disc.find_strings(args.target, limit=5)
        for t in targets:
            xrefs = disc.find_xrefs_to_rva(t.rva, limit=args.limit)
            print(f"String 0x{t.rva:08X} ({t.value!r}) -> {len(xrefs)} xref(s):")
            for x in xrefs:
                print(f"  instr=0x{x.instr_rva:08X}  func=0x{x.func_begin:08X} (size=0x{x.func_size:X})")
        return 0

    if args.cmd == "callers":
        callers = disc.find_callers(args.rva, limit=args.limit)
        print(f"Callers of 0x{args.rva:08X} ({len(callers)} found):")
        for c in callers:
            extra = f"  [gApp=0x{c.gapp_rva:X} + 0x{c.member_offset:X}]" if c.gapp_rva else ""
            print(f"  call=0x{c.call_rva:08X}  caller_func=0x{c.caller_begin:08X}{extra}")
        return 0

    if args.cmd in ("aob", "propose"):
        sig, count = disc.generate_unique_aob(args.rva)
        status = "UNIQUE (1 hit)" if count == 1 else f"NON-UNIQUE ({count} hits)"
        print(f"RVA 0x{args.rva:08X} -> {status}")
        if args.cmd == "propose":
            print(f'    "{args.name}": "{sig}",')
        else:
            print(f"  AOB: {sig}")
        return 0 if count == 1 else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

