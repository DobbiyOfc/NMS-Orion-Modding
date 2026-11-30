"""Zero-Day Schema Extractor: Reads all cTkMetaDataClass & cTkMetaDataMember tables directly from NMS.exe."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Optional

import pefile

from .types import ClassSchema, MemberSchema

DEFAULT_CACHE_PATH = Path(__file__).resolve().parent / "cache" / "mbin_schemas.json"


def _exe_fingerprint(exe_path: Path) -> str:
    st = exe_path.stat()
    h = hashlib.sha256()
    h.update(f"{exe_path.name}:{st.st_size}:{int(st.st_mtime)}".encode("utf-8"))
    with exe_path.open("rb") as f:
        h.update(f.read(65536))
    return h.hexdigest()[:16]


class SchemaRegistry:
    """In-memory index of all NMS cTkMetaDataClass schemas by name, name_hash, and guid."""

    def __init__(self, classes: dict[str, ClassSchema], exe_fingerprint: str = "") -> None:
        self.exe_fingerprint = exe_fingerprint
        self.by_name: dict[str, ClassSchema] = dict(classes)
        self.by_hash: dict[int, ClassSchema] = {}
        self.by_guid: dict[int, ClassSchema] = {}
        for cls in classes.values():
            self.by_hash[cls.name_hash] = cls
            self.by_guid[cls.guid] = cls

    def get_by_name(self, name: str) -> Optional[ClassSchema]:
        c = self.by_name.get(name)
        if c is not None:
            return c
        if not name.startswith("c"):
            return self.by_name.get("c" + name)
        return None

    def get_by_header(self, name_hash: int, guid: int = 0) -> Optional[ClassSchema]:
        if guid and guid in self.by_guid:
            return self.by_guid[guid]
        return self.by_hash.get(name_hash)

    def save(self, path: Path = DEFAULT_CACHE_PATH) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "exe_fingerprint": self.exe_fingerprint,
            "count": len(self.by_name),
            "classes": {k: v.to_dict() for k, v in sorted(self.by_name.items())},
        }
        path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path = DEFAULT_CACHE_PATH) -> "SchemaRegistry":
        raw = json.loads(path.read_text(encoding="utf-8"))
        classes = {k: ClassSchema.from_dict(v) for k, v in raw["classes"].items()}
        return cls(classes=classes, exe_fingerprint=raw.get("exe_fingerprint", ""))

    @classmethod
    def load_or_extract(
        cls,
        exe_path: Optional[Path] = None,
        cache_path: Path = DEFAULT_CACHE_PATH,
        force: bool = False,
    ) -> "SchemaRegistry":
        if exe_path is None:
            try:
                from toolchain.ui_tokens.config import detect_nms_game_dir
                gdir = detect_nms_game_dir()
                if gdir is not None:
                    cand = gdir / "Binaries" / "NMS.exe"
                    if cand.exists():
                        exe_path = cand
            except Exception:
                pass

        fp = _exe_fingerprint(exe_path) if (exe_path and exe_path.exists()) else ""
        if not force and cache_path.exists():
            reg = cls.load(cache_path)
            if not fp or reg.exe_fingerprint == fp:
                return reg

        if exe_path is None or not exe_path.exists():
            raise FileNotFoundError("NMS.exe not found and no schema cache available.")
        reg = extract_schemas_from_exe(exe_path)
        reg.save(cache_path)
        return reg


def extract_schemas_from_exe(exe_path: Path | str) -> SchemaRegistry:
    """Scan NMS.exe .rdata/.data and extract all cTkMetaDataClass + cTkMetaDataMember definitions."""
    exe = Path(exe_path)
    pe = pefile.PE(str(exe), fast_load=True)
    ib = int(pe.OPTIONAL_HEADER.ImageBase)
    sec_map: dict[str, tuple[int, bytes]] = {
        s.Name.decode(errors="ignore").strip("\x00"): (int(s.VirtualAddress), s.get_data())
        for s in pe.sections
    }

    rdata_sva, rdata = sec_map[".rdata"]
    data_sva, data_sec = sec_map.get(".data", (0, b""))
    rdata_end = rdata_sva + len(rdata)
    data_end = data_sva + len(data_sec)

    def resolve_va(va: int) -> tuple[Optional[bytes], int]:
        rva = va - ib
        if rdata_sva <= rva < rdata_end:
            return rdata, rva - rdata_sva
        if data_sva <= rva < data_end:
            return data_sec, rva - data_sva
        return None, -1

    def read_cstr(va: int, max_len: int = 128) -> Optional[str]:
        buf, off = resolve_va(va)
        if buf is None:
            return None
        end = buf.find(b"\x00", off, off + max_len)
        if end <= off:
            return None
        try:
            return buf[off:end].decode("ascii")
        except UnicodeDecodeError:
            return None

    def is_valid_class_name(s: Optional[str]) -> bool:
        if not s or len(s) < 4 or s[0] != "c":
            return False
        if s[1:3] not in ("Tk", "Gc"):
            return False
        return all(ch.isalnum() or ch == "_" for ch in s)

    # First pass: locate all cTkMetaDataClass headers in .rdata (0x28 bytes each)
    # Supports both V2 (2025-2026: 32-bit hash, 0x58 member stride) and V1 (2022-2024: 64-bit/32-bit hash, size=0, 0x60 member stride)
    raw_classes: dict[int, tuple[str, int, int, int, int, int]] = {}  # va -> (name, hash, guid, members_va, count, size)
    for pos in range(0, len(rdata) - 0x28, 8):
        name_va, name_hash, guid, members_va, num_members, size = struct.unpack_from("<QQQQII", rdata, pos)
        if name_hash == 0:
            continue
        if not (0 <= num_members <= 2000) or not (0 <= size <= 0x100000):
            continue
        if size == 0 and num_members == 0:
            continue
        cname = read_cstr(name_va, 96)
        if not is_valid_class_name(cname):
            continue
        if num_members > 0:
            mbuf, moff = resolve_va(members_va)
            if mbuf is None or moff + num_members * 0x58 > len(mbuf):
                continue
            first_mname_va = struct.unpack_from("<Q", mbuf, moff)[0]
            if not read_cstr(first_mname_va, 96):
                continue
        elif members_va != 0:
            continue
        cls_va = ib + rdata_sva + pos
        raw_classes[cls_va] = (cname, name_hash & 0xFFFFFFFF, guid, members_va, num_members, size)

    def _detect_member_v1(mbuf: bytes, moff: int, num_members: int) -> bool:
        """Detect V1 cTkMetaDataMember layout (0x60 stride, +0x10 category_va string) vs V2 (0x58 stride)."""
        if moff + 0x60 > len(mbuf):
            return False
        cat_va = struct.unpack_from("<Q", mbuf, moff + 0x10)[0]
        cat_s = read_cstr(cat_va, 64)
        if cat_s is not None and len(cat_s) >= 1 and all(32 <= ord(c) < 127 for c in cat_s):
            if num_members == 1:
                return True
            if moff + 0x60 + 8 <= len(mbuf):
                next_va = struct.unpack_from("<Q", mbuf, moff + 0x60)[0]
                if read_cstr(next_va, 96):
                    return True
        return False

    # Second pass: decode all cTkMetaDataMember entries (auto-detecting V1 0x60 vs V2 0x58 stride)
    classes: dict[str, ClassSchema] = {}
    for cls_va, (cname, name_hash, guid, members_va, num_members, size) in raw_classes.items():
        members_list: list[MemberSchema] = []
        if num_members > 0:
            mbuf, moff = resolve_va(members_va)
            assert mbuf is not None
            is_v1 = _detect_member_v1(mbuf, moff, num_members)
            stride = 0x60 if is_v1 else 0x58
            if moff + num_members * stride > len(mbuf):
                is_v1 = False
                stride = 0x58
            for i in range(num_members):
                base = moff + i * stride
                if is_v1:
                    m_name_va = struct.unpack_from("<Q", mbuf, base)[0]
                    m_hash = struct.unpack_from("<I", mbuf, base + 0x08)[0]
                    m_type, m_inner, m_size, m_count, m_offset = struct.unpack_from("<IIIII", mbuf, base + 0x1C)
                    m_cls_va, _m_inner_cls_va = struct.unpack_from("<QQ", mbuf, base + 0x30)
                    m_enum_va, m_enum_cnt = 0, 0
                else:
                    (
                        m_name_va,
                        m_hash,
                        m_type,
                        m_inner,
                        m_size,
                        m_count,
                        m_offset,
                        m_cls_va,
                        _m_inner_cls_va,
                        m_enum_va,
                        m_enum_cnt,
                    ) = struct.unpack_from("<QIIIIIIQQQI", mbuf, base)
                mname = read_cstr(m_name_va, 96) or f"Field_{i}"

                sub_cls_name: Optional[str] = None
                if m_cls_va in raw_classes:
                    sub_cls_name = raw_classes[m_cls_va][0]
                elif m_cls_va > ib:
                    cbuf, coff = resolve_va(m_cls_va)
                    if cbuf is not None and coff + 8 <= len(cbuf):
                        sub_name_va = struct.unpack_from("<Q", cbuf, coff)[0]
                        cand = read_cstr(sub_name_va, 96)
                        if is_valid_class_name(cand):
                            sub_cls_name = cand

                enum_map: dict[int, str] = {}
                if m_enum_va > ib and 0 < m_enum_cnt < 4096:
                    ebuf, eoff = resolve_va(m_enum_va)
                    if ebuf is not None and eoff + m_enum_cnt * 16 <= len(ebuf):
                        for j in range(m_enum_cnt):
                            ev, es_va = struct.unpack_from("<qQ", ebuf, eoff + j * 16)
                            es = read_cstr(es_va, 128)
                            if es is not None:
                                enum_map[ev] = es

                members_list.append(
                    MemberSchema(
                        name=mname,
                        name_hash=m_hash,
                        mtype=m_type,
                        inner_type=m_inner,
                        size=m_size,
                        count=m_count,
                        offset=m_offset,
                        class_name=sub_cls_name,
                        enum_values=enum_map,
                    )
                )

        inferred_size = size
        if inferred_size == 0 and members_list:
            max_end = max(m.offset + max(1, m.size) * max(1, m.count) for m in members_list)
            inferred_size = (max_end + 7) & ~7

        classes[cname] = ClassSchema(
            name=cname,
            name_hash=name_hash,
            guid=guid,
            size=inferred_size,
            members=tuple(members_list),
        )

    return SchemaRegistry(classes=classes, exe_fingerprint=_exe_fingerprint(exe))

