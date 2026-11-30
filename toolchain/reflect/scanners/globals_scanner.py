"""Pillar 4 Scanner — Dynamic Discovery of Live GC*GLOBALS Singletons & Field Offsets.

Extracts directly from NMS.exe with ZERO hardcoded RVAs or field offsets:
  1. Live singleton RVAs in .bss/.data for GcPlayerGlobals, GcSpaceshipGlobals,
     GcGameplayGlobals, GcBuildingGlobals, GcEnvironmentGlobals, GcUIGlobals,
     GcCameraGlobals (via exact string XRef -> `lea rcx, [rip+disp32]`).
  2. Exact `(offset, size, type)` for fields directly from NMS's own
     `cTkMetaDataMember` CRT static initializers (and static `.data` entries).
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pefile
from iced_x86 import Decoder, Mnemonic, OpKind, Register

from toolchain.reflect.discover import OrionDiscover

# Observed NMS cTkMetaDataMember::mType enum codes
_NMS_TYPE_MAP: dict[int, str] = {
    0x04: "bool",
    0x0C: "f32",
    0x0E: "f32",
    0x0F: "f64",
    0x14: "u32",
    0x15: "i32",
    0x16: "i64",
    0x17: "u64",
}

DEFAULT_GLOBALS_CLASSES: dict[str, str] = {
    "player": "GcPlayerGlobals",
    "spaceship": "GcSpaceshipGlobals",
    "gameplay": "GcGameplayGlobals",
    "building": "GcBuildingGlobals",
    "environment": "GcEnvironmentGlobals",
    "ui": "GcUIGlobals",
    "camera": "GcCameraGlobals",
}

DEFAULT_GLOBAL_FIELDS: dict[str, list[str]] = {
    "player": [
        "JetpackMaxSpeed",
        "JetpackForce",
        "JetpackUpForce",
        "JetpackBrake",
        "JetpackFillRate",
        "JetpackDrainHorizontalFactor",
        "GroundWalkSpeed",
        "GroundRunSpeed",
        "MaxBuildHeight",
    ],
    "spaceship": [
        "LandingMaxSpeed",
        "HoverTakeoffHeight",
        "WarpNexusRotation",
        "PulseDriveStationApproachSlowdownRangeMin",
        "ShieldRechargeRate",
    ],
    "gameplay": [
        "BinocTimeBeforeScan",
        "BinocMinScanTime",
        "ScannerAnalyzeTime",
        "MaxNumSameGroupTech",
    ],
    "building": [
        "HoverFadeTime",
        "MinRadiusForBases",
        "MaxRadiusForPlanetBases",
    ],
    "environment": [
        "WindOffset",
        "SunFactorMin",
        "ExposureHeight",
    ],
    "ui": [
        "MouseSensitivity",
        "HudFadeTimer",
        "NotificationMinVisibleTime",
    ],
    "camera": [
        "FoVSpring",
        "CameraShakeStrength",
    ],
}


@dataclass(frozen=True)
class GlobalFieldSpec:
    name: str
    offset: int
    size: int
    field_type: str  # "f32", "i32", "u32", "bool", "f64", "i64", "u64"
    confidence: int = 98


@dataclass
class GlobalSingletonSpec:
    alias: str
    class_name: str
    rva: int
    xref_rva: int
    confidence: int = 98
    fields: dict[str, GlobalFieldSpec] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "alias": self.alias,
            "class_name": self.class_name,
            "rva": f"0x{self.rva:X}",
            "xref_rva": f"0x{self.xref_rva:X}",
            "confidence": self.confidence,
            "fields": {
                k: {
                    "offset": f"0x{v.offset:X}",
                    "size": v.size,
                    "type": v.field_type,
                    "confidence": v.confidence,
                }
                for k, v in self.fields.items()
            },
        }


class GlobalsScanner:
    """Discovers live GC*GLOBALS singletons and field metadata directly from NMS.exe."""

    def __init__(self, exe_path: str | Path) -> None:
        self.exe_path = Path(exe_path)
        self._discover = OrionDiscover(str(self.exe_path))
        self._pe = pefile.PE(str(self.exe_path), fast_load=True)
        self._ib = int(self._pe.OPTIONAL_HEADER.ImageBase)
        self._data_min_rva = self._find_writable_data_start()
        self._sections = [
            (s.Name.decode(errors="ignore").strip("\x00"), s.VirtualAddress, s.get_data())
            for s in self._pe.sections
        ]

    def _find_writable_data_start(self) -> int:
        for s in self._pe.sections:
            name = s.Name.decode(errors="ignore").strip("\x00")
            if name in (".data", ".bss"):
                return int(s.VirtualAddress)
        return 0x4000000

    def find_singleton_rva(self, class_name: str) -> Optional[tuple[int, int]]:
        """Find `(singleton_rva, xref_rva)` for a Gc*Globals class via its XML loader anchor."""
        hits = [h for h in self._discover.find_strings(class_name, limit=24) if h.value == class_name]
        if not hits:
            return None
        srva = hits[0].rva
        for x in self._discover.find_xrefs_to_rva(srva, limit=8):
            off = self._pe.get_offset_from_rva(x.instr_rva)
            dec = Decoder(64, self._pe.__data__[off : off + 0x90], ip=self._ib + x.instr_rva)
            for ins in dec:
                if (
                    ins.mnemonic == Mnemonic.LEA
                    and ins.op0_register == Register.RCX
                    and ins.ip_rel_memory_address
                ):
                    tgt = int(ins.ip_rel_memory_address) - self._ib
                    if tgt >= self._data_min_rva:
                        return tgt, int(x.instr_rva)
        return None

    def resolve_field_metadata(self, field_name: str) -> Optional[GlobalFieldSpec]:
        """Extract exact `(offset, size, type)` of a field from NMS's cTkMetaDataMember initializers."""
        hits = [h for h in self._discover.find_strings(field_name, limit=12) if h.value == field_name]
        if not hits:
            return None
        frva = hits[0].rva

        # Path A: CRT static initializer in .text:
        #   lea rax, [rip+field_name]
        #   mov [rip+base+0x00], rax
        #   mov dword [rip+base+0x08], hash
        #   mov dword [rip+base+0x0C], mType
        #   mov dword [rip+base+0x10], mInnerType
        #   mov dword [rip+base+0x14], mSize
        #   mov dword [rip+base+0x18], mCount
        #   mov dword [rip+base+0x1C], mOffset
        for x in self._discover.find_xrefs_to_rva(frva, limit=6):
            off = self._pe.get_offset_from_rva(x.instr_rva)
            dec = Decoder(64, self._pe.__data__[off : off + 0x70], ip=self._ib + x.instr_rva)
            insns = list(dec)
            if len(insns) < 8:
                continue
            if insns[1].mnemonic != Mnemonic.MOV or not insns[1].ip_rel_memory_address:
                continue
            member_base = int(insns[1].ip_rel_memory_address)
            mtype = msize = mcount = moffset = None
            for ins in insns[2:10]:
                if ins.mnemonic != Mnemonic.MOV or not ins.ip_rel_memory_address:
                    continue
                if ins.op1_kind not in (OpKind.IMMEDIATE32, OpKind.IMMEDIATE32TO64, OpKind.IMMEDIATE64):
                    continue
                delta = int(ins.ip_rel_memory_address) - member_base
                imm = int(ins.immediate(1)) & 0xFFFFFFFF
                if delta == 0x0C:
                    mtype = imm
                elif delta == 0x14:
                    msize = imm
                elif delta == 0x18:
                    mcount = imm
                elif delta == 0x1C:
                    moffset = imm
            if moffset is not None and msize in (1, 4, 8) and mcount == 1:
                ftype = _NMS_TYPE_MAP.get(mtype or -1)
                if ftype is None:
                    ftype = {1: "bool", 4: "f32", 8: "u64"}[msize]
                return GlobalFieldSpec(
                    name=field_name,
                    offset=moffset,
                    size=msize,
                    field_type=ftype,
                    confidence=98,
                )

        # Path B: Static pre-initialized cTkMetaDataMember in .data
        va_bytes = struct.pack("<Q", self._ib + frva)
        for sname, _sva, raw in self._sections:
            if sname != ".data":
                continue
            pos = raw.find(va_bytes)
            if pos != -1 and pos + 32 <= len(raw):
                _q0, _q1, mtype, msize, mcount, moffset = struct.unpack("<QQIIII", raw[pos : pos + 32])
                if msize in (1, 4, 8) and mcount == 1 and 0 < moffset < 0x40000:
                    ftype = _NMS_TYPE_MAP.get(mtype)
                    if ftype is None:
                        ftype = {1: "bool", 4: "f32", 8: "u64"}[msize]
                    return GlobalFieldSpec(
                        name=field_name,
                        offset=moffset,
                        size=msize,
                        field_type=ftype,
                        confidence=96,
                    )
        return None

    def scan(
        self,
        classes: Optional[dict[str, str]] = None,
        field_lists: Optional[dict[str, list[str]]] = None,
    ) -> dict[str, GlobalSingletonSpec]:
        """Discover all configured GC*GLOBALS singletons and their field metadata."""
        cls_map = classes or DEFAULT_GLOBALS_CLASSES
        fld_map = field_lists or DEFAULT_GLOBAL_FIELDS
        results: dict[str, GlobalSingletonSpec] = {}
        for alias, cls_name in cls_map.items():
            found = self.find_singleton_rva(cls_name)
            if not found:
                continue
            rva, xref_rva = found
            spec = GlobalSingletonSpec(
                alias=alias,
                class_name=cls_name,
                rva=rva,
                xref_rva=xref_rva,
                confidence=98,
            )
            for fname in fld_map.get(alias, []):
                fspec = self.resolve_field_metadata(fname)
                if fspec is not None:
                    spec.fields[fname] = fspec
            results[alias] = spec
        return results

    def discover_all_globals_classes(self) -> dict[str, str]:
        """Discover all `Gc*Globals` class names embedded in `.rdata`/`.data`."""
        classes: dict[str, str] = {}
        for sname, _sva, raw in self._sections:
            if sname not in (".rdata", ".data"):
                continue
            for m in re.finditer(rb"\x00(Gc[A-Za-z0-9_]+Globals)\x00", raw):
                cls_name = m.group(1).decode("ascii")
                alias = cls_name[2:-7].lower()  # e.g. GcPlayerGlobals -> player
                if alias:
                    classes.setdefault(alias, cls_name)
        return classes

    def _build_string_rva_map(self, names: set[str]) -> dict[int, str]:
        """Single-pass scan of `.rdata`/`.data` mapping RVA -> field_name."""
        rva_to_name: dict[int, str] = {}
        for sname, sva, raw in self._sections:
            if sname not in (".rdata", ".data"):
                continue
            for m in re.finditer(rb"\x00([A-Za-z][A-Za-z0-9_]{2,64})(?=\x00)", raw):
                s = m.group(1).decode("ascii", errors="ignore")
                if s in names:
                    rva_to_name[int(sva) + m.start(1)] = s
        return rva_to_name

    def scan_bulk(self, field_lists: dict[str, list[str]]) -> dict[str, GlobalSingletonSpec]:
        """Single-pass O(N) bulk discovery for all `Gc*Globals` singletons and thousands of fields."""
        cls_map = self.discover_all_globals_classes()
        # Ensure all default aliases are included too
        for k, v in DEFAULT_GLOBALS_CLASSES.items():
            cls_map.setdefault(k, v)

        all_fields: set[str] = set()
        for flist in field_lists.values():
            all_fields.update(flist)

        rva_to_name = self._build_string_rva_map(all_fields)
        resolved_fields: dict[str, GlobalFieldSpec] = {}

        # Path B (single-pass .data): pre-initialized cTkMetaDataMember structs (V2: +0x0C..+0x1C and V1: +0x1C..+0x2C)
        for sname, _sva, raw in self._sections:
            if sname != ".data":
                continue
            for pos in range(0, len(raw) - 0x30, 8):
                va = struct.unpack_from("<Q", raw, pos)[0]
                rva = va - self._ib
                fname = rva_to_name.get(rva)
                if not fname or fname in resolved_fields:
                    continue
                # Check V1 layout first (+0x10 is category VA > ImageBase)
                cat_va = struct.unpack_from("<Q", raw, pos + 0x10)[0]
                if cat_va > self._ib:
                    mtype, _minner, msize, mcount, moffset = struct.unpack_from("<IIIII", raw, pos + 0x1C)
                    if msize in (1, 4, 8) and mcount == 1 and 0 <= moffset < 0x40000:
                        ftype = _NMS_TYPE_MAP.get(mtype) or {1: "bool", 4: "f32", 8: "u64"}[msize]
                        resolved_fields[fname] = GlobalFieldSpec(
                            name=fname, offset=moffset, size=msize, field_type=ftype, confidence=96
                        )
                        continue
                # Check V2 layout (+0x0C..+0x1C)
                _q0, _h, mtype, _minner, msize, mcount, moffset = struct.unpack_from("<QIIIIII", raw, pos)
                if msize in (1, 4, 8) and mcount == 1 and 0 <= moffset < 0x40000:
                    ftype = _NMS_TYPE_MAP.get(mtype) or {1: "bool", 4: "f32", 8: "u64"}[msize]
                    resolved_fields[fname] = GlobalFieldSpec(
                        name=fname, offset=moffset, size=msize, field_type=ftype, confidence=96
                    )

        # Path A (single-pass .text): `lea rax, [rip+disp32]` (48 8D 05 xx xx xx xx)
        # Supports both V2 (delta 0x0C/0x14/0x18/0x1C) and V1 (delta 0x1C/0x24/0x28/0x2C)
        text_sec = next(((sva, raw) for sname, sva, raw in self._sections if sname == ".text"), None)
        if text_sec is not None:
            t_rva, t_raw = text_sec
            idx = 0
            needle = b"\x48\x8d\x05"
            while True:
                pos = t_raw.find(needle, idx)
                if pos < 0 or pos + 7 > len(t_raw):
                    break
                idx = pos + 1
                disp = struct.unpack_from("<i", t_raw, pos + 3)[0]
                target_rva = t_rva + pos + 7 + disp
                fname = rva_to_name.get(target_rva)
                if not fname or fname in resolved_fields:
                    continue
                dec = Decoder(64, t_raw[pos : pos + 0x90], ip=self._ib + t_rva + pos)
                insns = list(dec)
                if len(insns) < 8 or insns[1].mnemonic != Mnemonic.MOV or not insns[1].ip_rel_memory_address:
                    continue
                member_base = int(insns[1].ip_rel_memory_address)
                writes: dict[int, int] = {}
                for ins in insns[2:14]:
                    if ins.mnemonic != Mnemonic.MOV or not ins.ip_rel_memory_address:
                        continue
                    if ins.op1_kind not in (OpKind.IMMEDIATE32, OpKind.IMMEDIATE32TO64, OpKind.IMMEDIATE64):
                        continue
                    delta = int(ins.ip_rel_memory_address) - member_base
                    if 0 <= delta <= 0x38:
                        writes[delta] = int(ins.immediate(1)) & 0xFFFFFFFF

                mtype = msize = mcount = moffset = None
                if 0x2C in writes and 0x24 in writes:  # V1 layout (+0x10 category)
                    mtype = writes.get(0x1C)
                    msize = writes.get(0x24)
                    mcount = writes.get(0x28)
                    moffset = writes.get(0x2C)
                elif 0x1C in writes and 0x14 in writes:  # V2 layout
                    mtype = writes.get(0x0C)
                    msize = writes.get(0x14)
                    mcount = writes.get(0x18)
                    moffset = writes.get(0x1C)

                if moffset is not None and msize in (1, 4, 8) and mcount == 1:
                    ftype = _NMS_TYPE_MAP.get(mtype or -1) or {1: "bool", 4: "f32", 8: "u64"}[msize]
                    resolved_fields[fname] = GlobalFieldSpec(
                        name=fname, offset=moffset, size=msize, field_type=ftype, confidence=98
                    )

        results: dict[str, GlobalSingletonSpec] = {}
        for alias, cls_name in sorted(cls_map.items()):
            found = self.find_singleton_rva(cls_name)
            if not found:
                continue
            rva, xref_rva = found
            spec = GlobalSingletonSpec(
                alias=alias,
                class_name=cls_name,
                rva=rva,
                xref_rva=xref_rva,
                confidence=98,
            )
            for fname in field_lists.get(alias, []):
                fspec = resolved_fields.get(fname)
                if fspec is not None:
                    spec.fields[fname] = fspec
            results[alias] = spec
        return results

