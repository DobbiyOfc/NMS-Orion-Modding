"""OrionMBIN CLI — Zero-day binary .MBIN compiler and schema extractor backed by NMS.exe metadata."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .mxml import from_mxml_file, to_mxml_file
from .reader import read_mbin
from .schema_extractor import DEFAULT_CACHE_PATH, SchemaRegistry
from .writer import write_mbin


def cmd_extract(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    exe = Path(args.exe) if args.exe else None
    reg = SchemaRegistry.load_or_extract(exe_path=exe, cache_path=Path(args.cache), force=True)
    dt = time.perf_counter() - t0
    print(f"[OrionMBIN] Extracted {len(reg.by_name)} cTkMetaDataClass schemas in {dt:.2f}s -> {args.cache}")
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    reg = SchemaRegistry.load_or_extract(cache_path=Path(args.cache))
    src = Path(args.input)
    if not src.exists():
        print(f"[OrionMBIN] Error: input not found: {src}", file=sys.stderr)
        return 1

    t0 = time.perf_counter()
    low = src.name.lower()
    if low.endswith(".mbin"):
        doc = read_mbin(src, reg)
        out = Path(args.output) if args.output else src.with_suffix(".MXML")
        to_mxml_file(doc, out, reg)
        dt = time.perf_counter() - t0
        print(f"[OrionMBIN] Decompiled {src.name} ({doc.template_name}) -> {out} ({dt:.3f}s)")
    elif low.endswith(".mxml") or low.endswith(".exml"):
        doc = from_mxml_file(src, reg)
        out = Path(args.output) if args.output else src.with_suffix(".MBIN")
        write_mbin(doc, out, reg)
        dt = time.perf_counter() - t0
        print(f"[OrionMBIN] Compiled {src.name} ({doc.template_name}) -> {out} ({dt:.3f}s)")
    else:
        print(f"[OrionMBIN] Unsupported extension: {src.suffix}", file=sys.stderr)
        return 2
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    reg = SchemaRegistry.load_or_extract(cache_path=Path(args.cache))
    src = Path(args.input)
    doc = read_mbin(src, reg)
    schema = reg.get_by_name(doc.template_name)
    print(f"File:     {src}")
    print(f"Template: {doc.template_name}")
    print(f"Version:  {doc.header.version}")
    print(f"NameHash: 0x{doc.header.name_hash:08X}")
    print(f"GUID:     0x{doc.header.guid:016X}")
    if schema:
        print(f"Size:     0x{schema.size:X} ({schema.size} bytes), {len(schema.members)} fields")
    print(f"Top-level keys: {list(doc.data.keys())[:15]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orion_mbin", description="OrionMBIN — Zero-Day NMS MBIN Compiler")
    parser.add_argument("--cache", default=str(DEFAULT_CACHE_PATH), help="Path to schema cache JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("extract-schemas", help="Extract all cTkMetaDataClass schemas from NMS.exe")
    p_ext.add_argument("--exe", default=None, help="Path to NMS.exe (auto-detected if omitted)")
    p_ext.set_defaults(func=cmd_extract)

    p_conv = sub.add_parser("convert", help="Convert .MBIN <-> .MXML")
    p_conv.add_argument("input", help="Input .MBIN or .MXML file")
    p_conv.add_argument("-o", "--output", default=None, help="Output file path")
    p_conv.set_defaults(func=cmd_convert)

    p_ins = sub.add_parser("inspect", help="Inspect a .MBIN file header and root structure")
    p_ins.add_argument("input", help="Input .MBIN file")
    p_ins.set_defaults(func=cmd_inspect)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
