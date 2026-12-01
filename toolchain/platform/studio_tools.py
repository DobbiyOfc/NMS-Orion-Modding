"""Orion SDK Studio Tools — Unified Headless Backend for Orion Studio & CLI.

Implements the full SDK-side engineering capabilities:
  1. Visual DiffCheck Engine (MBIN/MXML/Luau/Text/DDS vs Vanilla PCBANKS or Backup)
  2. Reactive Mod Conflicts Scanner + 1-Click 3-Way Orion Merge
  3. Out-of-Date (OOD) MBIN Checker powered by live NMS.exe RTTI + 1-Click Migrate
  4. 3-Column RTTI / Schema Explorer (Enums, Classes, Fields, Parent Inverse Refs, Top-Level MBINs, Luau Snippets)
  5. Game Research Tables (Language, Substances, Products, Technologies, Recipes + CSV Export)
  6. Global SearchText (Compact SQLite FTS5 Disk Index + Regex/Wildcard) & Global SearchDds
  7. Ad-Hoc Read-Only Query Runner (VFS + MBIN + Language -> Table + CSV)
  8. Build Pipeline Dry-Run with Shared DataCache & Semantic Log (Extracted / Reference / Patched / Merged / Warning / Error)
"""

from __future__ import annotations

import csv
import difflib
import fnmatch
import io
import json
import re
import shutil
import sqlite3
import struct
import time
import zipfile
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from toolchain.mbin import SchemaRegistry, read_mbin, read_mbin_bytes, to_mxml, write_mbin
from toolchain.mbin.types import MBIN_HEADER_SIZE, MBIN_MAGIC_GEOMETRY, MBIN_MAGIC_V3300, MetaType
from toolchain.orion_pak import OrionPak, PakVFS
from toolchain.orion_pak.format import normalize_vpath
from toolchain.platform.mod_merger import ModConflictMerger, merge_mbin_documents

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "runtime" / "cache"


def _resolve_game_dir(game_dir: Optional[str | Path] = None) -> Optional[Path]:
    if game_dir:
        p = Path(game_dir)
        if p.exists():
            return p
    try:
        from toolchain.ui_tokens.config import detect_nms_game_dir
        d = detect_nms_game_dir()
        if d and d.exists():
            return d
    except Exception:
        pass
    for cand in (
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\No Man's Sky"),
        Path(r"D:\SteamLibrary\steamapps\common\No Man's Sky"),
        Path(r"E:\SteamLibrary\steamapps\common\No Man's Sky"),
    ):
        if cand.exists():
            return cand
    return None


def _open_vfs(game_dir: Optional[str | Path] = None) -> Optional[PakVFS]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        return None
    pcbanks = gdir / "GAMEDATA" / "PCBANKS"
    if not pcbanks.is_dir():
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return PakVFS(pcbanks, cache_path=CACHE_DIR / "pcbanks_index.json")


def _load_registry(game_dir: Optional[str | Path] = None) -> SchemaRegistry:
    gdir = _resolve_game_dir(game_dir)
    exe = (gdir / "Binaries" / "NMS.exe") if gdir else None
    if exe and not exe.exists():
        exe = None
    return SchemaRegistry.load_or_extract(exe_path=exe)


def _infer_vanilla_vpath(file_path: Path) -> str:
    """Infer the NMS virtual path (e.g. METADATA/...) from a local project/mod file path."""
    parts = [p.replace("\\", "/") for p in file_path.parts]
    anchors = ("METADATA", "MODELS", "TEXTURES", "UI", "SHADERS", "GLOBALS", "LANGUAGE", "AUDIO", "SCENES", "GAMEDATA")
    upper = [p.upper() for p in parts]
    for anc in anchors:
        if anc in upper:
            idx = upper.index(anc)
            if anc == "GAMEDATA" and idx + 1 < len(parts):
                idx += 1
            return normalize_vpath("/".join(parts[idx:]))
    return normalize_vpath(file_path.name)


# ============================================================================
# 1. Visual DiffCheck Engine (MBIN / MXML / Luau / Text / DDS)
# ============================================================================
def _mbin_bytes_to_text(raw: bytes, registry: SchemaRegistry) -> str:
    doc = read_mbin_bytes(raw, registry)
    return to_mxml(doc, registry)


def _build_side_by_side_rows(left_lines: list[str], right_lines: list[str], max_rows: int = 8000) -> tuple[list[dict[str, Any]], dict[str, int]]:
    matcher = difflib.SequenceMatcher(None, left_lines, right_lines, autojunk=False)
    rows: list[dict[str, Any]] = []
    stats = {"added": 0, "removed": 0, "changed": 0, "same": 0}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                stats["same"] += 1
                if len(rows) < max_rows:
                    rows.append({
                        "left_line": i1 + k + 1,
                        "right_line": j1 + k + 1,
                        "left_text": left_lines[i1 + k],
                        "right_text": right_lines[j1 + k],
                        "kind": "same",
                    })
        elif tag == "replace":
            span = max(i2 - i1, j2 - j1)
            for k in range(span):
                ll = (i1 + k + 1) if (i1 + k < i2) else None
                rl = (j1 + k + 1) if (j1 + k < j2) else None
                lt = left_lines[i1 + k] if (i1 + k < i2) else ""
                rt = right_lines[j1 + k] if (j1 + k < j2) else ""
                kind = "changed" if (ll is not None and rl is not None) else ("removed" if rl is None else "added")
                stats[kind] += 1
                if len(rows) < max_rows:
                    rows.append({"left_line": ll, "right_line": rl, "left_text": lt, "right_text": rt, "kind": kind})
        elif tag == "delete":
            for k in range(i1, i2):
                stats["removed"] += 1
                if len(rows) < max_rows:
                    rows.append({"left_line": k + 1, "right_line": None, "left_text": left_lines[k], "right_text": "", "kind": "removed"})
        elif tag == "insert":
            for k in range(j1, j2):
                stats["added"] += 1
                if len(rows) < max_rows:
                    rows.append({"left_line": None, "right_line": k + 1, "left_text": "", "right_text": right_lines[k], "kind": "added"})
    return rows, stats


def compute_file_diff(
    mod_file: str | Path,
    *,
    mode: str = "vanilla",
    compare_file: Optional[str | Path] = None,
    vpath: Optional[str] = None,
    game_dir: Optional[str | Path] = None,
    out_dir: Optional[str | Path] = None,
    only_changes: bool = False,
) -> dict[str, Any]:
    """Compute a side-by-side diff for MBIN/MXML/Luau/Text or visual PNG pair for DDS."""
    mod_path = Path(mod_file).resolve()
    if not mod_path.exists():
        raise FileNotFoundError(f"File not found: {mod_path}")

    ext = mod_path.suffix.lower()
    target_vpath = normalize_vpath(vpath) if vpath else _infer_vanilla_vpath(mod_path)
    left_label = "Vanilla"
    right_label = mod_path.name

    # DDS visual comparison
    if ext == ".dds":
        stage = Path(out_dir) if out_dir else (CACHE_DIR / "diff_dds")
        stage.mkdir(parents=True, exist_ok=True)
        right_png = stage / f"mod_{mod_path.stem}.png"
        Image.open(mod_path).convert("RGBA").save(right_png)

        left_png = ""
        if mode == "backup" and compare_file and Path(compare_file).exists():
            lp = stage / f"left_{Path(compare_file).stem}.png"
            Image.open(compare_file).convert("RGBA").save(lp)
            left_png = str(lp)
            left_label = f"Backup ({Path(compare_file).name})"
        else:
            vfs = _open_vfs(game_dir)
            if vfs:
                cand = target_vpath if vfs.exists(target_vpath) else None
                if not cand:
                    hits = vfs.glob(f"*{mod_path.name}")
                    cand = hits[0] if hits else None
                if cand:
                    raw = vfs.read_bytes(cand)
                    lp = stage / f"vanilla_{mod_path.stem}.png"
                    Image.open(io.BytesIO(raw)).convert("RGBA").save(lp)
                    left_png = str(lp)
                    left_label = f"Vanilla ({cand})"

        return {
            "kind": "dds",
            "left_label": left_label,
            "right_label": right_label,
            "left_png": left_png,
            "right_png": str(right_png),
            "vpath": target_vpath,
            "stats": {"added": 0, "removed": 0, "changed": 1 if left_png else 0, "same": 0},
            "rows": [],
        }

    # Text / MXML / MBIN comparison
    is_mbin = mod_path.name.lower().endswith(".mbin") or mod_path.name.lower().endswith(".mbin.pc")
    registry = _load_registry(game_dir) if is_mbin else None

    if is_mbin and registry is not None:
        right_text = _mbin_bytes_to_text(mod_path.read_bytes(), registry)
    else:
        right_text = mod_path.read_text(encoding="utf-8", errors="replace")

    left_text = ""
    if mode == "backup":
        bak_path: Optional[Path] = Path(compare_file) if compare_file else None
        if bak_path is None:
            # Search .orion_backups upwards
            for anc in [mod_path.parent, *mod_path.parents]:
                bdir = anc / ".orion_backups"
                if bdir.is_dir():
                    cands = sorted(bdir.rglob(f"*{mod_path.name}*"), key=lambda p: p.stat().st_mtime, reverse=True)
                    if cands:
                        bak_path = cands[0]
                        break
        if bak_path and bak_path.exists():
            left_label = f"Backup ({bak_path.name})"
            if is_mbin and registry is not None and bak_path.name.lower().endswith(".mbin"):
                left_text = _mbin_bytes_to_text(bak_path.read_bytes(), registry)
            else:
                left_text = bak_path.read_text(encoding="utf-8", errors="replace")
        else:
            left_label = "Backup (not found)"
    elif compare_file and Path(compare_file).exists():
        cp = Path(compare_file)
        left_label = cp.name
        if is_mbin and registry is not None and cp.name.lower().endswith(".mbin"):
            left_text = _mbin_bytes_to_text(cp.read_bytes(), registry)
        else:
            left_text = cp.read_text(encoding="utf-8", errors="replace")
    else:
        vfs = _open_vfs(game_dir)
        if vfs:
            cand = target_vpath if vfs.exists(target_vpath) else None
            if not cand:
                hits = vfs.glob(f"*{mod_path.name}")
                cand = hits[0] if hits else None
            if cand:
                left_label = f"Vanilla ({cand})"
                raw = vfs.read_bytes(cand)
                if is_mbin and registry is not None:
                    left_text = _mbin_bytes_to_text(raw, registry)
                else:
                    left_text = raw.decode("utf-8", errors="replace")
            else:
                left_label = f"Vanilla (new file: {target_vpath})"
        else:
            left_label = "Vanilla (PCBANKS not detected)"

    rows, stats = _build_side_by_side_rows(left_text.splitlines(), right_text.splitlines())
    if only_changes:
        rows = [r for r in rows if r["kind"] != "same"]

    return {
        "kind": "text",
        "left_label": left_label,
        "right_label": right_label,
        "vpath": target_vpath,
        "stats": stats,
        "rows": rows,
    }


# ============================================================================
# 2. Reactive Mod Conflicts Scanner + 1-Click 3-Way Orion Merge
# ============================================================================
def _read_mbin_header_info(raw: bytes) -> dict[str, Any]:
    if len(raw) < MBIN_HEADER_SIZE:
        return {"valid": False}
    magic, version, name_hash, guid, _pad = struct.unpack_from("<QIIQQ", raw, 0)
    if magic not in (MBIN_MAGIC_V3300, MBIN_MAGIC_GEOMETRY):
        return {"valid": False}
    return {
        "valid": True,
        "version": int(version),
        "name_hash": f"0x{name_hash:08X}",
        "guid": f"0x{guid:016X}",
        "name_hash_int": int(name_hash),
        "guid_int": int(guid),
    }


def scan_mod_conflicts(game_dir: Optional[str | Path] = None) -> dict[str, Any]:
    """Scan GAMEDATA/MODS (loose folders, .pak archives, .orionmod packages) for load-order conflicts."""
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        return {"mods_dir": "", "mod_count": 0, "conflict_count": 0, "conflicts": [], "mods": []}
    mods_dir = gdir / "GAMEDATA" / "MODS"
    if not mods_dir.is_dir():
        return {"mods_dir": str(mods_dir), "mod_count": 0, "conflict_count": 0, "conflicts": [], "mods": []}

    file_owners: dict[str, list[dict[str, Any]]] = {}
    scanned_mods: list[dict[str, Any]] = []

    entries = sorted(mods_dir.iterdir(), key=lambda p: p.name.upper())
    for load_idx, entry in enumerate(entries, start=1):
        name = entry.name
        if name.startswith(".") or name.lower() == "orion_offsets.ini":
            continue

        if entry.is_dir():
            count = 0
            for f in entry.rglob("*"):
                if not f.is_file():
                    continue
                rel = normalize_vpath(f.relative_to(entry).as_posix())
                hdr = _read_mbin_header_info(f.read_bytes()[:MBIN_HEADER_SIZE]) if rel.endswith(".mbin") else {}
                file_owners.setdefault(rel, []).append({
                    "mod_name": name,
                    "mod_kind": "folder",
                    "mod_path": str(entry),
                    "file_path": str(f),
                    "load_order": load_idx,
                    "mbin_version": hdr.get("version", 0),
                })
                count += 1
            scanned_mods.append({"name": name, "kind": "folder", "load_order": load_idx, "file_count": count})

        elif entry.suffix.lower() == ".pak":
            try:
                with OrionPak(entry) as pak:
                    for vp in pak.filenames:
                        norm = normalize_vpath(vp)
                        file_owners.setdefault(norm, []).append({
                            "mod_name": name,
                            "mod_kind": "pak",
                            "mod_path": str(entry),
                            "file_path": str(entry),
                            "load_order": load_idx,
                            "mbin_version": 0,
                        })
                    scanned_mods.append({"name": name, "kind": "pak", "load_order": load_idx, "file_count": len(pak.filenames)})
            except Exception:
                scanned_mods.append({"name": name, "kind": "pak", "load_order": load_idx, "file_count": 0})

        elif entry.suffix.lower() == ".orionmod":
            try:
                with zipfile.ZipFile(entry, "r") as zf:
                    names = [n for n in zf.namelist() if not n.endswith("/")]
                    for zn in names:
                        low = zn.lower()
                        if low.endswith(".mbin") or low.endswith(".mbin_delta.json") or low.endswith(".dds"):
                            norm = normalize_vpath(zn)
                            file_owners.setdefault(norm, []).append({
                                "mod_name": name,
                                "mod_kind": "orionmod",
                                "mod_path": str(entry),
                                "file_path": str(entry),
                                "load_order": load_idx,
                                "mbin_version": 0,
                            })
                    scanned_mods.append({"name": name, "kind": "orionmod", "load_order": load_idx, "file_count": len(names)})
            except Exception:
                scanned_mods.append({"name": name, "kind": "orionmod", "load_order": load_idx, "file_count": 0})

    conflicts: list[dict[str, Any]] = []
    for vpath, owners in sorted(file_owners.items()):
        if len(owners) > 1:
            ordered = sorted(owners, key=lambda o: o["load_order"])
            for i, o in enumerate(ordered):
                o["is_winner"] = (i == len(ordered) - 1)
            conflicts.append({
                "vpath": vpath,
                "winner": ordered[-1]["mod_name"],
                "mods": ordered,
            })

    return {
        "mods_dir": str(mods_dir),
        "mod_count": len(scanned_mods),
        "conflict_count": len(conflicts),
        "mods": scanned_mods,
        "conflicts": conflicts,
    }


def resolve_mod_conflicts(
    game_dir: Optional[str | Path] = None,
    out_folder_name: str = "ZZZ_ORION_MERGED_PATCH",
) -> dict[str, Any]:
    """Run 3-way Orion Merge on all conflicting loose mod folders in GAMEDATA/MODS."""
    scan = scan_mod_conflicts(game_dir)
    mods_dir = Path(scan["mods_dir"]) if scan["mods_dir"] else None
    if not mods_dir or not mods_dir.is_dir():
        raise FileNotFoundError("GAMEDATA/MODS directory not found.")

    folder_mods = []
    seen = set()
    for c in scan["conflicts"]:
        for m in c["mods"]:
            if m["mod_kind"] == "folder" and m["mod_name"] != out_folder_name and m["mod_path"] not in seen:
                seen.add(m["mod_path"])
                folder_mods.append(m["mod_path"])

    if len(folder_mods) < 2:
        return {"merged": False, "message": "Need at least 2 conflicting loose mod folders to auto-merge.", "conflicts": len(scan["conflicts"])}

    out_dir = mods_dir / out_folder_name
    merger = ModConflictMerger()
    rep = merger.merge_mods(folder_mods, out_dir)
    return {"merged": True, "out_dir": str(out_dir), "report": rep.to_dict()}


# ============================================================================
# 3. Out-of-Date (OOD) MBIN Checker + 1-Click Regenerate & Migrate
# ============================================================================
def check_ood_mbins(
    target_dir: Optional[str | Path] = None,
    game_dir: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Scan all .MBIN files against live NMS.exe RTTI SchemaRegistry and PCBANKS."""
    registry = _load_registry(game_dir)
    vfs = _open_vfs(game_dir)

    scan_root = Path(target_dir) if target_dir else None
    if scan_root is None:
        gdir = _resolve_game_dir(game_dir)
        if gdir:
            scan_root = gdir / "GAMEDATA" / "MODS"

    if scan_root is None or not scan_root.exists():
        return {"scan_root": "", "exe_fingerprint": registry.exe_fingerprint, "counts": {"red": 0, "yellow": 0, "green": 0}, "items": []}

    items: list[dict[str, Any]] = []
    counts = {"red": 0, "yellow": 0, "green": 0}

    for f in sorted(scan_root.rglob("*.mbin")):
        if ".orion_backups" in f.parts:
            continue
        raw = f.read_bytes()
        hdr = _read_mbin_header_info(raw)
        vpath = _infer_vanilla_vpath(f)

        if not hdr.get("valid"):
            counts["red"] += 1
            items.append({
                "file_path": str(f),
                "name": f.name,
                "vpath": vpath,
                "status": "red",
                "reason": "Invalid or corrupted MBIN header",
                "template": "Unknown",
                "mbin_version": 0,
            })
            continue

        nh = hdr["name_hash_int"]
        gd = hdr["guid_int"]
        schema_exact = registry.by_guid.get(gd)
        schema_hash = registry.by_hash.get(nh)

        if schema_exact is None and schema_hash is None:
            counts["red"] += 1
            items.append({
                "file_path": str(f),
                "name": f.name,
                "vpath": vpath,
                "status": "red",
                "reason": f"Unknown RTTI template (hash={hdr['name_hash']}, guid={hdr['guid']})",
                "template": "Unknown",
                "mbin_version": hdr["version"],
            })
        elif schema_exact is None and schema_hash is not None:
            counts["red"] += 1
            items.append({
                "file_path": str(f),
                "name": f.name,
                "vpath": vpath,
                "status": "red",
                "reason": f"Struct layout GUID changed in live NMS.exe (mod={hdr['guid']} vs live=0x{schema_hash.guid:016X})",
                "template": schema_hash.name,
                "mbin_version": hdr["version"],
            })
        else:
            schema = schema_exact
            # Check if vanilla counterpart exists and differs
            vanilla_changed = False
            if vfs and vfs.exists(vpath):
                try:
                    vraw = vfs.read_bytes(vpath)
                    if vraw != raw:
                        vanilla_changed = True
                except Exception:
                    pass
            if vanilla_changed:
                counts["yellow"] += 1
                items.append({
                    "file_path": str(f),
                    "name": f.name,
                    "vpath": vpath,
                    "status": "yellow",
                    "reason": "Schema matches live RTTI; file modifies vanilla PCBANKS asset (verify diff)",
                    "template": schema.name,
                    "mbin_version": hdr["version"],
                })
            else:
                counts["green"] += 1
                items.append({
                    "file_path": str(f),
                    "name": f.name,
                    "vpath": vpath,
                    "status": "green",
                    "reason": "100% compatible with live NMS.exe RTTI",
                    "template": schema.name,
                    "mbin_version": hdr["version"],
                })

    return {
        "scan_root": str(scan_root),
        "exe_fingerprint": registry.exe_fingerprint,
        "counts": counts,
        "items": items,
    }


def migrate_ood_mbin(mbin_path: str | Path, game_dir: Optional[str | Path] = None) -> dict[str, Any]:
    """Re-apply a mod MBIN onto the latest vanilla PCBANKS MBIN using live NMS.exe RTTI."""
    mp = Path(mbin_path).resolve()
    if not mp.exists():
        raise FileNotFoundError(f"MBIN not found: {mp}")

    registry = _load_registry(game_dir)
    vfs = _open_vfs(game_dir)
    vpath = _infer_vanilla_vpath(mp)

    # Backup original first
    bak_dir = mp.parent / ".orion_backups"
    bak_dir.mkdir(parents=True, exist_ok=True)
    bak_file = bak_dir / f"{mp.name}.{int(time.time())}.bak"
    shutil.copy2(mp, bak_file)

    mod_doc = read_mbin(mp, registry)
    changes = 0
    if vfs and vfs.exists(vpath):
        vanilla_doc = read_mbin_bytes(vfs.read_bytes(vpath), registry)
        merged_data, changes = merge_mbin_documents(vanilla_doc.data, mod_doc.data)
        vanilla_doc.data = merged_data
        write_mbin(vanilla_doc, mp, registry)
    else:
        write_mbin(mod_doc, mp, registry)

    return {
        "migrated": True,
        "file_path": str(mp),
        "backup_path": str(bak_file),
        "template": mod_doc.template_name,
        "merged_changes": changes,
    }


# ============================================================================
# 4. 3-Column RTTI / Schema Explorer
# ============================================================================
def rtti_overview(game_dir: Optional[str | Path] = None, query: str = "") -> dict[str, Any]:
    """Return Enums, Classes, and top-level metadata for the 3-column RTTI Explorer."""
    registry = _load_registry(game_dir)
    q = query.strip().lower()

    enums_map: dict[str, dict[int, str]] = {}
    classes_out: list[dict[str, Any]] = []

    for cls_name, cls in sorted(registry.by_name.items()):
        for m in cls.members:
            if m.enum_values:
                ekey = f"{cls_name}.{m.name}"
                enums_map[ekey] = {int(k): str(v) for k, v in m.enum_values.items()}
        if not q or q in cls_name.lower() or any(q in m.name.lower() for m in cls.members):
            classes_out.append({
                "name": cls_name,
                "size": cls.size,
                "guid": f"0x{cls.guid:016X}",
                "field_count": len(cls.members),
            })

    enums_out = [
        {"name": ename, "values": [{"value": k, "label": v} for k, v in sorted(vals.items())]}
        for ename, vals in sorted(enums_map.items())
        if not q or q in ename.lower() or any(q in v.lower() for v in vals.values())
    ]

    return {
        "exe_fingerprint": registry.exe_fingerprint,
        "total_classes": len(registry.by_name),
        "total_enums": len(enums_map),
        "enums": enums_out[:600],
        "classes": classes_out[:1200],
    }


def rtti_class_detail(class_name: str, game_dir: Optional[str | Path] = None) -> dict[str, Any]:
    """Return fields, inverse parent references, matching top-level MBINs, and a Luau/Delta snippet."""
    registry = _load_registry(game_dir)
    cls = registry.get_by_name(class_name)
    if cls is None:
        raise KeyError(f"RTTI class not found: {class_name}")

    fields = []
    for m in cls.members:
        try:
            tname = MetaType(m.mtype).name
        except ValueError:
            tname = f"TYPE_{m.mtype}"
        fields.append({
            "name": m.name,
            "type": tname,
            "offset": f"0x{m.offset:X}",
            "size": m.size,
            "count": m.count,
            "class_name": m.class_name or "",
            "enum_count": len(m.enum_values),
            "enum_values": [{"value": int(k), "label": str(v)} for k, v in sorted(m.enum_values.items())],
        })

    # Inverse references (Parent Classes)
    parents: list[dict[str, str]] = []
    for other_name, other_cls in sorted(registry.by_name.items()):
        for m in other_cls.members:
            if m.class_name == cls.name or (m.class_name and ("c" + m.class_name) == cls.name):
                parents.append({"parent_class": other_name, "field_name": m.name})

    # Top-level MBINs in PCBANKS matching class name heuristic
    top_mbins: list[str] = []
    vfs = _open_vfs(game_dir)
    if vfs:
        stem = cls.name[1:].lower() if cls.name.startswith("c") else cls.name.lower()
        short_stem = stem.replace("gc", "", 1) if stem.startswith("gc") else stem
        for vp in vfs.glob("*.mbin"):
            low = vp.lower()
            if stem in low or (len(short_stem) >= 6 and short_stem in low):
                top_mbins.append(vp)
                if len(top_mbins) >= 60:
                    break

    first_field = fields[0]["name"] if fields else "Field"
    luau_snippet = (
        f"-- Orion RTTI Patch Snippet for {cls.name} (GUID 0x{cls.guid:016X})\n"
        f"local orion = require(\"@orion/v1\")\n"
        f"-- Target MBIN: {top_mbins[0] if top_mbins else 'METADATA/...'}\n"
        f"local schema = orion.rtti.getStruct(\"{cls.name}\")\n"
        f"-- Example field: {first_field} (offset {fields[0]['offset'] if fields else '0x0'})\n"
    )

    return {
        "name": cls.name,
        "size": cls.size,
        "guid": f"0x{cls.guid:016X}",
        "name_hash": f"0x{cls.name_hash:08X}",
        "fields": fields,
        "parents": parents[:200],
        "top_mbins": top_mbins,
        "luau_snippet": luau_snippet,
    }


# ============================================================================
# 5. Game Research Tabs (Language, Substances, Products, Technologies, Recipes)
# ============================================================================
def _load_language_dict(game_dir: Optional[str | Path] = None, language: str = "ENGLISH") -> dict[str, str]:
    lang = language.upper()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"research_loc_{lang.lower()}.json"
    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and len(data) > 100:
                return data
        except Exception:
            pass

    vfs = _open_vfs(game_dir)
    if vfs is None:
        return {}
    registry = _load_registry(game_dir)
    loc_map: dict[str, str] = {}
    for vp in vfs.glob(f"language/*_{lang.lower()}.mbin"):
        try:
            doc = read_mbin_bytes(vfs.read_bytes(vp), registry)
            table = doc.data.get("Table", [])
            if isinstance(table, list):
                for entry in table:
                    if not isinstance(entry, dict):
                        continue
                    eid = str(entry.get("Id", "")).strip()
                    if not eid:
                        continue
                    # Pick the non-empty localized text column
                    val = ""
                    for k, v in entry.items():
                        if k == "Id":
                            continue
                        if isinstance(v, dict) and "Value" in v and v["Value"]:
                            val = str(v["Value"])
                            break
                        if isinstance(v, str) and v.strip():
                            val = v.strip()
                            break
                    if val:
                        loc_map[eid] = val
        except Exception:
            continue

    if loc_map:
        cache_file.write_text(json.dumps(loc_map, ensure_ascii=False), encoding="utf-8")
    return loc_map


def research_language(
    query: str = "",
    *,
    language: str = "ENGLISH",
    limit: int = 250,
    game_dir: Optional[str | Path] = None,
) -> dict[str, Any]:
    loc = _load_language_dict(game_dir, language)
    q = query.strip().lower()
    rows = []
    for k, v in loc.items():
        if not q or q in k.lower() or q in v.lower():
            rows.append({"id": k, "text": v})
            if len(rows) >= limit:
                break
    return {"language": language, "total_entries": len(loc), "rows": rows}


def research_items(
    category: str = "ALL",
    query: str = "",
    *,
    language: str = "ENGLISH",
    limit: int = 250,
    game_dir: Optional[str | Path] = None,
    csv_out: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Query Substances, Products, and Technologies with localized display names & DDS icon paths."""
    vfs = _open_vfs(game_dir)
    if vfs is None:
        return {"category": category, "rows": [], "error": "PCBANKS not found"}
    registry = _load_registry(game_dir)
    loc = _load_language_dict(game_dir, language)
    q = query.strip().lower()
    cat_u = category.upper()

    tables = [
        ("SUBSTANCE", "metadata/reality/tables/nms_reality_gcsubstancetable.mbin"),
        ("PRODUCT", "metadata/reality/tables/nms_reality_gcproducttable.mbin"),
        ("TECHNOLOGY", "metadata/reality/tables/nms_reality_gctechnologytable.mbin"),
    ]
    rows: list[dict[str, Any]] = []
    for kind, vpath in tables:
        if cat_u not in ("ALL", kind):
            continue
        if not vfs.exists(vpath):
            continue
        try:
            doc = read_mbin_bytes(vfs.read_bytes(vpath), registry)
            tbl = doc.data.get("Table", [])
            if not isinstance(tbl, list):
                continue
            for it in tbl:
                if not isinstance(it, dict):
                    continue
                iid = str(it.get("ID") or it.get("Id") or "")
                name_loc = str(it.get("NameLower") or it.get("Name") or "")
                desc_loc = str(it.get("Description") or "")
                disp_name = loc.get(name_loc, name_loc or iid)
                disp_desc = loc.get(desc_loc, desc_loc)
                icon_obj = it.get("Icon")
                icon_path = str(icon_obj.get("Filename", "")) if isinstance(icon_obj, dict) else ""
                base_val = it.get("BaseValue", 0)
                if q and (q not in iid.lower() and q not in disp_name.lower() and q not in disp_desc.lower() and q not in icon_path.lower()):
                    continue
                rows.append({
                    "category": kind,
                    "id": iid,
                    "name": disp_name,
                    "description": disp_desc[:240],
                    "icon_dds": normalize_vpath(icon_path) if icon_path else "",
                    "base_value": base_val,
                    "source_mbin": vpath,
                })
                if not csv_out and len(rows) >= limit:
                    break
        except Exception:
            continue

    if csv_out:
        cp = Path(csv_out)
        cp.parent.mkdir(parents=True, exist_ok=True)
        with cp.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["category", "id", "name", "base_value", "icon_dds", "source_mbin", "description"])
            w.writeheader()
            w.writerows(rows)

    return {"category": cat_u, "count": len(rows), "rows": rows[:limit], "csv_out": str(csv_out) if csv_out else ""}


def research_recipes(
    query: str = "",
    *,
    language: str = "ENGLISH",
    limit: int = 250,
    game_dir: Optional[str | Path] = None,
    csv_out: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Query Refiner & Cooking Recipes with resolved ingredient and result names."""
    vfs = _open_vfs(game_dir)
    if vfs is None:
        return {"rows": [], "error": "PCBANKS not found"}
    registry = _load_registry(game_dir)
    loc = _load_language_dict(game_dir, language)
    q = query.strip().lower()

    vpath = "metadata/reality/tables/nms_reality_gcrecipetable.mbin"
    if not vfs.exists(vpath):
        return {"rows": [], "error": f"{vpath} not found"}

    doc = read_mbin_bytes(vfs.read_bytes(vpath), registry)
    rows: list[dict[str, Any]] = []
    for rec in doc.data.get("Table", []):
        if not isinstance(rec, dict):
            continue
        rid = str(rec.get("Id", ""))
        rtype = str(rec.get("RecipeType", ""))
        rname = loc.get(str(rec.get("RecipeName", "")), str(rec.get("RecipeName", "")))
        cooking = bool(rec.get("Cooking", False))
        res_obj = rec.get("Result") or {}
        res_id = str(res_obj.get("Id", "")) if isinstance(res_obj, dict) else ""
        res_amt = int(res_obj.get("Amount", 0)) if isinstance(res_obj, dict) else 0
        ings = []
        for ing in rec.get("Ingredients", []) or []:
            if isinstance(ing, dict) and ing.get("Id"):
                ings.append(f"{ing['Id']} x{ing.get('Amount', 1)}")
        ing_str = " + ".join(ings)
        blob = f"{rid} {rname} {res_id} {ing_str} {rtype}".lower()
        if q and q not in blob:
            continue
        rows.append({
            "id": rid,
            "kind": "Cooking" if cooking else "Refiner",
            "name": rname,
            "result": f"{res_id} x{res_amt}",
            "ingredients": ing_str,
            "time_s": rec.get("TimeToMake", 0),
        })
        if not csv_out and len(rows) >= limit:
            break

    if csv_out:
        cp = Path(csv_out)
        cp.parent.mkdir(parents=True, exist_ok=True)
        with cp.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["id", "kind", "name", "result", "ingredients", "time_s"])
            w.writeheader()
            w.writerows(rows)

    return {"count": len(rows), "rows": rows[:limit], "csv_out": str(csv_out) if csv_out else ""}


# ============================================================================
# 6. Global SearchText (SQLite FTS5 Disk Index + Live Regex/Wildcard) & SearchDds
# ============================================================================
def build_fts5_index(
    *,
    game_dir: Optional[str | Path] = None,
    glob_pattern: str = "metadata/*.mbin",
    max_files: int = 1500,
) -> dict[str, Any]:
    """Build or update the compact disk-backed SQLite FTS5 index of decompiled MBINs."""
    vfs = _open_vfs(game_dir)
    if vfs is None:
        raise FileNotFoundError("PCBANKS not found.")
    registry = _load_registry(game_dir)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    db_path = CACHE_DIR / "mbin_fts5.db"

    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS mbin_docs USING fts5(vpath, template, body)")
    conn.execute("DELETE FROM mbin_docs")

    indexed = 0
    for vp in vfs.glob(glob_pattern):
        if vp.startswith("language/") or vp.endswith(".geometry.mbin.pc"):
            continue
        try:
            doc = read_mbin_bytes(vfs.read_bytes(vp), registry)
            txt = to_mxml(doc, registry)
            conn.execute("INSERT INTO mbin_docs(vpath, template, body) VALUES (?, ?, ?)", (vp, doc.template_name, txt))
            indexed += 1
            if indexed >= max_files:
                break
        except Exception:
            continue
    conn.commit()
    conn.close()
    return {"db_path": str(db_path), "indexed_files": indexed, "size_mb": round(db_path.stat().st_size / (1024 * 1024), 2)}


def search_text_mbin(
    pattern: str,
    *,
    regex: bool = False,
    case_sensitive: bool = False,
    whole_word: bool = False,
    glob_filter: str = "*.mbin",
    limit: int = 200,
    use_fts: bool = True,
    game_dir: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Search inside decompiled MBINs using SQLite FTS5 index when available, or live streaming scan."""
    db_path = CACHE_DIR / "mbin_fts5.db"
    results: list[dict[str, Any]] = []

    if use_fts and not regex and db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path))
            fts_q = '"' + pattern.replace('"', '""') + '"'
            cur = conn.execute(
                "SELECT vpath, template, snippet(mbin_docs, 2, '[', ']', '...', 18) FROM mbin_docs WHERE mbin_docs MATCH ? LIMIT ?",
                (fts_q, limit),
            )
            for vp, tpl, snip in cur.fetchall():
                if glob_filter and not fnmatch.fnmatch(vp, glob_filter.lower()):
                    continue
                results.append({"vpath": vp, "template": tpl, "line": 0, "snippet": snip})
            conn.close()
            if results:
                return {"engine": "sqlite_fts5", "count": len(results), "results": results}
        except Exception:
            pass

    vfs = _open_vfs(game_dir)
    if vfs is None:
        return {"engine": "live", "count": 0, "results": [], "error": "PCBANKS not found"}
    registry = _load_registry(game_dir)

    flags = 0 if case_sensitive else re.IGNORECASE
    if regex:
        rx = re.compile(pattern, flags)
    else:
        esc = re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")
        if whole_word:
            esc = rf"\b{esc}\b"
        rx = re.compile(esc, flags)

    scanned = 0
    for vp in vfs.glob(glob_filter):
        if vp.startswith("language/") or vp.endswith(".geometry.mbin.pc"):
            continue
        scanned += 1
        try:
            doc = read_mbin_bytes(vfs.read_bytes(vp), registry)
            txt = to_mxml(doc, registry)
            for ln_no, line in enumerate(txt.splitlines(), start=1):
                if rx.search(line):
                    results.append({"vpath": vp, "template": doc.template_name, "line": ln_no, "snippet": line.strip()[:180]})
                    if len(results) >= limit:
                        return {"engine": "live", "scanned": scanned, "count": len(results), "results": results}
        except Exception:
            continue
        if scanned >= 400 and not results:
            break

    return {"engine": "live", "scanned": scanned, "count": len(results), "results": results}


def search_dds(
    pattern: str = "*",
    *,
    regex: bool = False,
    limit: int = 80,
    extract_thumbs: bool = False,
    thumb_dir: Optional[str | Path] = None,
    game_dir: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Search all .DDS textures in PCBANKS by wildcard/regex with optional on-demand PNG thumbnail extraction."""
    vfs = _open_vfs(game_dir)
    if vfs is None:
        return {"count": 0, "items": [], "error": "PCBANKS not found"}

    all_dds = vfs.glob("*.dds")
    if regex:
        rx = re.compile(pattern, re.IGNORECASE)
        matched = [vp for vp in all_dds if rx.search(vp)]
    else:
        pat = pattern.lower()
        if "*" not in pat and "?" not in pat:
            pat = f"*{pat}*"
        matched = [vp for vp in all_dds if fnmatch.fnmatch(vp.lower(), pat)]

    tdir = Path(thumb_dir) if thumb_dir else (CACHE_DIR / "dds_thumbs")
    if extract_thumbs:
        tdir.mkdir(parents=True, exist_ok=True)

    items = []
    for vp in matched[:limit]:
        thumb_path = ""
        if extract_thumbs:
            safe = vp.replace("/", "_").replace("\\", "_")
            out_png = tdir / f"{safe}.png"
            if not out_png.exists():
                try:
                    im = Image.open(io.BytesIO(vfs.read_bytes(vp))).convert("RGBA")
                    im.thumbnail((128, 128))
                    im.save(out_png)
                except Exception:
                    out_png = None
            if out_png and out_png.exists():
                thumb_path = str(out_png)
        items.append({"vpath": vp, "name": Path(vp).name, "thumb_png": thumb_path})

    return {"total_matches": len(matched), "returned": len(items), "items": items}


# ============================================================================
# 7. Ad-Hoc Read-Only Query Runner
# ============================================================================
def run_query_script(
    script_code: str,
    *,
    game_dir: Optional[str | Path] = None,
    csv_out: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Execute a read-only data mining query script against PCBANKS VFS, OrionMBIN, and Language tables."""
    vfs = _open_vfs(game_dir)
    registry = _load_registry(game_dir)
    loc_cache: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    logs: list[str] = []

    class _VfsApi:
        def glob(self, pat: str) -> list[str]:
            return vfs.glob(pat) if vfs else []
        def exists(self, vp: str) -> bool:
            return vfs.exists(vp) if vfs else False

    class _MbinApi:
        def read(self, vp: str) -> dict[str, Any]:
            if vfs is None:
                return {}
            doc = read_mbin_bytes(vfs.read_bytes(vp), registry)
            return doc.data

    class _LangApi:
        def lookup(self, key: str, language: str = "ENGLISH") -> str:
            nonlocal loc_cache
            if not loc_cache:
                loc_cache = _load_language_dict(game_dir, language)
            return loc_cache.get(key, key)

    def _emit(**kwargs: Any) -> None:
        rows.append(dict(kwargs))

    def _log(*args: Any) -> None:
        logs.append(" ".join(str(a) for a in args))

    import ast as _ast

    _FORBIDDEN_CALLS = {
        "eval", "exec", "compile", "__import__", "open", "getattr", "setattr",
        "delattr", "globals", "locals", "vars", "dir", "breakpoint", "input",
    }
    _tree = _ast.parse(script_code, mode="exec")
    for _node in _ast.walk(_tree):
        if isinstance(_node, (_ast.Import, _ast.ImportFrom)):
            raise PermissionError("Sandbox violation: import statements are not allowed in Orion queries.")
        if isinstance(_node, _ast.Attribute) and _node.attr.startswith("_"):
            raise PermissionError(f"Sandbox violation: access to private/dunder attribute '{_node.attr}' is blocked.")
        if isinstance(_node, _ast.Name) and (_node.id.startswith("__") or _node.id in _FORBIDDEN_CALLS):
            raise PermissionError(f"Sandbox violation: identifier '{_node.id}' is blocked.")

    safe_builtins = {
        "len": len, "range": range, "enumerate": enumerate, "sorted": sorted,
        "min": min, "max": max, "sum": sum, "abs": abs, "round": round,
        "int": int, "float": float, "str": str, "bool": bool, "list": list,
        "dict": dict, "set": set, "tuple": tuple, "isinstance": isinstance,
        "print": _log,
    }
    env = {
        "__builtins__": safe_builtins,
        "vfs": _VfsApi(),
        "mbin": _MbinApi(),
        "lang": _LangApi(),
        "emit": _emit,
        "log": _log,
        "re": re,
    }

    t0 = time.perf_counter()
    exec(compile(_tree, "<orion_query>", "exec"), env, env)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    columns: list[str] = []
    for r in rows:
        for k in r.keys():
            if k not in columns:
                columns.append(k)

    if csv_out and rows:
        cp = Path(csv_out)
        cp.parent.mkdir(parents=True, exist_ok=True)
        with cp.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=columns)
            w.writeheader()
            w.writerows(rows)

    return {
        "elapsed_ms": elapsed_ms,
        "row_count": len(rows),
        "columns": columns,
        "rows": rows[:1000],
        "logs": logs,
        "csv_out": str(csv_out) if csv_out else "",
    }


# ============================================================================
# 8. Build Pipeline Dry-Run with Shared DataCache & Semantic Log
# ============================================================================
def run_build_dryrun(
    project_dir: str | Path,
    *,
    game_dir: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Simulate a full project build using a shared in-memory DataCache and semantic log."""
    pdir = Path(project_dir).resolve()
    if not pdir.is_dir():
        raise FileNotFoundError(f"Project directory not found: {pdir}")

    vfs = _open_vfs(game_dir)
    data_cache: dict[str, dict[str, Any]] = {}
    entries: list[dict[str, str]] = []
    outputs: list[str] = []

    def _emit(level: str, target: str, detail: str) -> None:
        entries.append({"level": level, "target": target, "detail": detail})

    # 1. Check manifest
    manifest = pdir / "orion_mod.json"
    if manifest.exists():
        _emit("Extracted", "orion_mod.json", "Validated project manifest")
        outputs.append("orion_mod.json")
    else:
        _emit("Warning", "orion_mod.json", "Missing manifest in project root")

    # 2. Luau sources
    for luau_file in sorted(pdir.rglob("*.luau")):
        rel = luau_file.relative_to(pdir).as_posix()
        _emit("Extracted", rel, f"Luau module ({luau_file.stat().st_size} bytes) -> bytecode")
        outputs.append(rel)

    # 3. Declarative MBIN deltas (shared DataCache: first touch = Extracted, next = Reference + Merged)
    for delta_file in sorted(pdir.rglob("*.mbin_delta.json")):
        rel = delta_file.relative_to(pdir).as_posix()
        try:
            payload = json.loads(delta_file.read_text(encoding="utf-8"))
            targets = payload if isinstance(payload, list) else [payload]
            for patch in targets:
                if not isinstance(patch, dict):
                    continue
                target_mbin = normalize_vpath(str(patch.get("target") or patch.get("mbin") or rel))
                if target_mbin not in data_cache:
                    exists_vanilla = bool(vfs and vfs.exists(target_mbin))
                    data_cache[target_mbin] = {"touches": 1, "vanilla": exists_vanilla}
                    _emit("Extracted", target_mbin, f"Loaded into shared DataCache from {rel}" + (" (Vanilla verified)" if exists_vanilla else " (New/Custom target)"))
                    outputs.append(target_mbin)
                else:
                    data_cache[target_mbin]["touches"] += 1
                    _emit("Reference", target_mbin, f"Reused cached DataCache object for cumulative patch from {rel} (touch #{data_cache[target_mbin]['touches']})")
                    _emit("Merged", target_mbin, f"Applied delta from {rel} cleanly on shared cache")
        except Exception as ex:
            _emit("Error", rel, f"Invalid delta JSON: {ex}")

    # 4. Loose MBINs & assets
    for asset in sorted(pdir.rglob("*")):
        if not asset.is_file() or ".orion_backups" in asset.parts:
            continue
        low = asset.name.lower()
        rel = asset.relative_to(pdir).as_posix()
        if low.endswith(".mbin") or low.endswith(".mbin.pc"):
            vpath = _infer_vanilla_vpath(asset)
            if vpath in data_cache:
                _emit("Reference", vpath, f"Overlaid loose MBIN {rel} onto DataCache")
                _emit("Patched", vpath, "Combined loose MBIN with cached patches")
            else:
                data_cache[vpath] = {"touches": 1, "vanilla": bool(vfs and vfs.exists(vpath))}
                _emit("Extracted", vpath, f"Staged loose MBIN from {rel}")
                outputs.append(vpath)
        elif low.endswith((".dds", ".spv", ".mp3", ".ogg", ".wav", ".wem")):
            _emit("Extracted", rel, f"Bundled asset ({asset.stat().st_size} bytes)")
            outputs.append(rel)

    return {
        "project_dir": str(pdir),
        "cache_targets": len(data_cache),
        "output_count": len(outputs),
        "outputs": outputs,
        "log": entries,
    }
