"""SaveGuard backup, list, and restore commands."""

from __future__ import annotations

import argparse
import json

from sdk.cli import common  # noqa: F401 - ensures repo root on sys.path


def cmd_backup_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    sg = SaveGuard(save_dir=args.save_dir, backup_root=args.backup_root)
    rec = sg.create_backup(tag=args.tag, profile=args.profile)
    print(json.dumps({
        "backup_id": rec.backup_id,
        "path": str(rec.path),
        "files": rec.file_count,
        "bytes": rec.total_bytes,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_list_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    print(json.dumps(SaveGuard(backup_root=args.backup_root).list_backups(), indent=2, ensure_ascii=False))
    return 0


def cmd_restore_saves(args: argparse.Namespace) -> int:
    from toolchain.platform.save_guard import SaveGuard

    sg = SaveGuard(save_dir=args.save_dir, backup_root=args.backup_root)
    res = sg.restore_backup(args.backup_id, create_pre_restore_safety=not args.no_safety)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


_HG_BLOCK_MAGIC = 0xFEEDA1E5
_MAX_BLOCK_SIZE = 0x80000


def _decode_lz4_block(src: bytes, expected_len: int) -> bytes:
    out = bytearray()
    ip = 0
    n = len(src)
    while ip < n:
        token = src[ip]
        ip += 1
        lit_len = token >> 4
        if lit_len == 15:
            while ip < n:
                b = src[ip]
                ip += 1
                lit_len += b
                if b != 255:
                    break
        out.extend(src[ip:ip + lit_len])
        ip += lit_len
        if ip >= n:
            break
        offset = src[ip] | (src[ip + 1] << 8)
        ip += 2
        match_len = (token & 0x0F) + 4
        if match_len == 19:
            while ip < n:
                b = src[ip]
                ip += 1
                match_len += b
                if b != 255:
                    break
        pos = len(out) - offset
        for i in range(match_len):
            out.append(out[pos + i])
    return bytes(out[:expected_len])


def _encode_lz4_literals_block(src: bytes) -> bytes:
    out = bytearray()
    lit_len = len(src)
    token = min(15, lit_len) << 4
    out.append(token)
    if lit_len >= 15:
        rem = lit_len - 15
        while rem >= 255:
            out.append(255)
            rem -= 255
        out.append(rem)
    out.extend(src)
    return bytes(out)


def decompress_hg_save(data: bytes) -> str:
    import struct
    if data[:1] == b"{":
        return data.decode("utf-8", errors="replace").rstrip("\x00 \r\n\t")
    pos = 0
    chunks: list[bytes] = []
    while pos + 16 <= len(data):
        magic, comp_sz, uncomp_sz, _ = struct.unpack_from("<IIII", data, pos)
        if magic != _HG_BLOCK_MAGIC:
            raise ValueError(f"Invalid HG block magic 0x{magic:08X} at offset {pos}")
        pos += 16
        chunks.append(_decode_lz4_block(data[pos:pos + comp_sz], uncomp_sz))
        pos += comp_sz
    return b"".join(chunks).decode("utf-8", errors="replace").rstrip("\x00 \r\n\t")


def compress_hg_save(json_text: str) -> bytes:
    import struct
    raw = json_text.encode("utf-8") + b"\x00"
    out = bytearray()
    for off in range(0, len(raw), _MAX_BLOCK_SIZE):
        block = raw[off:off + _MAX_BLOCK_SIZE]
        comp = _encode_lz4_literals_block(block)
        out.extend(struct.pack("<IIII", _HG_BLOCK_MAGIC, len(comp), len(block), 0))
        out.extend(comp)
    return bytes(out)


def _load_save_json(save_path: Path) -> dict:
    raw = save_path.read_bytes()
    text = decompress_hg_save(raw) if save_path.suffix.lower() == ".hg" else raw.decode("utf-8").rstrip("\x00 \r\n\t")
    return json.loads(text)


def cmd_save(args: argparse.Namespace) -> int:
    import os
    from pathlib import Path
    action = args.save_action
    root_dir = common.resolve_attr("ROOT")

    if action == "list":
        nms_root = Path(os.environ.get("APPDATA", "")) / "HelloGames" / "NMS"
        hg_saves = []
        if nms_root.is_dir():
            for p in sorted(nms_root.rglob("*.hg")):
                if not p.name.lower().startswith("mf_"):
                    hg_saves.append({"kind": "NMS_SAVE", "path": str(p), "size": p.stat().st_size})
        mod_saves = []
        mods_data = root_dir / "runtime" / "mods_data"
        if mods_data.is_dir():
            for p in sorted(mods_data.rglob("*.json")):
                mod_saves.append({"kind": "ORION_MOD_SAVE", "path": str(p), "size": p.stat().st_size})
        print(json.dumps({"ok": True, "nms_saves": hg_saves, "orion_mod_saves": mod_saves}, indent=2))
        return 0

    target = Path(args.target).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Save file not found: {target}")

    if action == "inspect":
        doc = _load_save_json(target)
        ps = doc.get("PlayerStateData") or doc.get("BaseContext", {}).get("PlayerStateData") or {}
        if not ps and isinstance(doc.get("6f="), dict):
            ps = doc["6f="]
        summary = {
            "ok": True,
            "path": str(target),
            "top_keys": list(doc.keys())[:20],
            "units": ps.get("Units", ps.get("yhJ")),
            "nanites": ps.get("Nanites", ps.get("7QL")),
            "quicksilver": ps.get("Specials", ps.get("kYd")),
        }
        print(json.dumps(summary, indent=2))
        return 0

    if action == "export-json":
        doc = _load_save_json(target)
        out_p = Path(args.out).resolve() if args.out else target.with_suffix(target.suffix + ".json")
        out_p.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"ok": True, "exported": str(out_p)}))
        return 0

    if action == "import-json":
        src_json = Path(args.source).resolve()
        if not src_json.is_file():
            raise FileNotFoundError(f"JSON file not found: {src_json}")
        parsed = json.loads(src_json.read_text(encoding="utf-8"))
        pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
        from toolchain.platform.save_guard import SaveGuard
        SaveGuard(save_dir=target.parent).create_backup(tag="pre_import")
        if target.suffix.lower() == ".hg":
            target.write_bytes(compress_hg_save(pretty))
        else:
            target.write_text(pretty, encoding="utf-8")
        print(json.dumps({"ok": True, "imported_into": str(target)}))
        return 0

    return 1
