"""Offline No Man's Sky UI (.MXML) & Texture (.DDS) Previewer.

- Extracts official .DDS textures directly from NMS .pak archives (cached as .PNG)
- Parses any cGcNGuiLayerData .MXML and renders a 1920x1080 preview PNG
  using NMS's exact layout rules (Percentage, Align, Anchor, Stroke, DDS icons, Text).
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - optional dependency for headless environments
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]

if TYPE_CHECKING:
    from PIL import Image as PILImage

from toolchain.ui_tokens.config import ORION_ROOT, RE_DB_PATH, TELEMETRY_DIR, detect_nms_game_dir
from toolchain.orion_pak import OrionPak

DDS_CACHE_DIR = TELEMETRY_DIR / "dds_cache"
PREVIEW_OUT = TELEMETRY_DIR / "ui_preview.png"
_NMS_DIR = detect_nms_game_dir()
PCBANKS_DIR = (_NMS_DIR / "GAMEDATA" / "PCBANKS") if _NMS_DIR else (ORION_ROOT / "PCBANKS")
TEXUI_PAK = PCBANKS_DIR / "NMSARC.TexUI.pak"
WORKSPACE_MXML_DIR = ORION_ROOT / "workspace_mxml"
RAW_MBIN_CACHE_DIR = TELEMETRY_DIR / "mbin_cache"
LOC_EN_PATH = ORION_ROOT / "runtime" / "cache" / "loc_en_ui.json"
_TEXUI_INDEX: Optional[dict[str, str]] = None
_MXML_TREE_CACHE: dict[str, Optional[ET.Element]] = {}
_LOC_EN: Optional[dict[str, str]] = None
_SHARED_VFS: Optional[object] = None
_SHARED_REG: Optional[object] = None

RENDER_TARGET_IDS = {"RENDERFRONT", "RENDERBACK"}
# Runtime-mutually-exclusive state layers that are both Is Hidden=false in static templates:
# in a clean "idle/empty" preview, hide BROKEN/ITEM/STOPGRP so slots & buttons don't overlap.
RUNTIME_MUTEX_HIDE_IDS = {"BROKEN", "ITEM", "INACTIVE", "BEGINGRP"}


def _get_loc_en() -> dict[str, str]:
    global _LOC_EN
    if _LOC_EN is not None:
        return _LOC_EN
    if LOC_EN_PATH.exists():
        try:
            _LOC_EN = json.loads(LOC_EN_PATH.read_text(encoding="utf-8"))
            return _LOC_EN
        except Exception:
            _LOC_EN = {}

    # Build English localization cache directly from PCBANKS language/*_english.mbin
    loc: dict[str, str] = {}
    try:
        import tempfile
        from toolchain.orion_pak import PakVFS
        from toolchain.platform.nms_previewer import read_mbin, SchemaRegistry

        if PCBANKS_DIR.exists():
            cache_idx = ORION_ROOT / "runtime" / "cache" / "pcbanks_index.json"
            reg = SchemaRegistry.load_or_extract()
            with PakVFS(PCBANKS_DIR, cache_path=cache_idx) as vfs:
                with tempfile.TemporaryDirectory() as td:
                    for vp in vfs.glob("language/*_english.mbin"):
                        tmp_f = Path(td) / Path(vp).name
                        tmp_f.write_bytes(vfs.read_bytes(vp))
                        doc = read_mbin(tmp_f, reg)
                        for row in doc.data.get("Table", []) or []:
                            rid = str(row.get("Id", "")).strip()
                            eng = str(row.get("English", "")).strip()
                            if rid and eng:
                                loc[rid] = eng
        if loc:
            LOC_EN_PATH.parent.mkdir(parents=True, exist_ok=True)
            LOC_EN_PATH.write_text(json.dumps(loc, separators=(",", ":")), encoding="utf-8")
    except Exception:
        pass
    _LOC_EN = loc
    return _LOC_EN


def _localize(text: str) -> str:
    if not text:
        return text
    loc = _get_loc_en()
    if text in loc:
        text = loc[text]
    elif text.upper() in loc:
        text = loc[text.upper()]
    # Clean NMS inline icon tags like <IMG>EXITMENU<> -> [ESC]
    text = re.sub(r"<IMG>EXITMENU<>", "[ESC]", text, flags=re.IGNORECASE)
    text = re.sub(r"<IMG>([^<>]+)<>", r"[\1]", text)
    text = re.sub(r"<[A-Z_]+>([^<>]+)<>", r"\1", text)
    return text


def _norm_mbin_vpath(vpath: str) -> str:
    clean = vpath.strip().lstrip("/\\").replace("\\", "/").replace("//", "/").lower()
    if clean.endswith(".mxml"):
        clean = clean[:-5] + ".mbin"
    return clean


def resolve_sub_mxml_root(virtual_path: str) -> Optional[ET.Element]:
    """Resolve a DataFilename (.MBIN/.MXML) to a cached ElementTree root, auto-extracting & decompiling if needed."""
    vpath = _norm_mbin_vpath(virtual_path)
    if not vpath or not vpath.endswith(".mbin"):
        return None
    if vpath in _MXML_TREE_CACHE:
        return _MXML_TREE_CACHE[vpath]

    rel_mxml = vpath[:-5] + ".MXML"
    local_mxml = WORKSPACE_MXML_DIR / rel_mxml
    if not local_mxml.exists():
        # Try lowercase variant as well
        alt_mxml = WORKSPACE_MXML_DIR / (vpath[:-5] + ".mxml")
        if alt_mxml.exists():
            local_mxml = alt_mxml

    if not local_mxml.exists() and PCBANKS_DIR.exists():
        try:
            global _SHARED_VFS, _SHARED_REG
            from toolchain.mbin import SchemaRegistry, read_mbin_bytes, to_mxml
            from toolchain.orion_pak import PakVFS

            if _SHARED_VFS is None:
                _SHARED_VFS = PakVFS(PCBANKS_DIR, cache_path=ORION_ROOT / "runtime" / "cache" / "pcbanks_index.json")
            if _SHARED_REG is None:
                _SHARED_REG = SchemaRegistry.load_or_extract()

            if _SHARED_VFS.locate(vpath):  # type: ignore[attr-defined]
                raw = _SHARED_VFS.read_bytes(vpath)  # type: ignore[attr-defined]
                doc = read_mbin_bytes(raw, _SHARED_REG)  # type: ignore[arg-type]
                local_mxml.parent.mkdir(parents=True, exist_ok=True)
                local_mxml.write_text(to_mxml(doc, _SHARED_REG), encoding="utf-8")  # type: ignore[arg-type]
        except Exception:
            pass

    # Re-check after extraction/decompilation (preserving original MBIN stem casing)
    if not local_mxml.exists():
        cand = WORKSPACE_MXML_DIR / Path(vpath).parent
        if cand.exists():
            stem_l = Path(vpath).stem.lower()
            for f in cand.iterdir():
                if f.suffix.lower() == ".mxml" and f.stem.lower() == stem_l:
                    local_mxml = f
                    break

    if not local_mxml.exists():
        _MXML_TREE_CACHE[vpath] = None
        return None

    try:
        root = ET.parse(local_mxml).getroot()
        _MXML_TREE_CACHE[vpath] = root
        return root
    except Exception:
        _MXML_TREE_CACHE[vpath] = None
        return None


def _get_texui_index() -> dict[str, str]:
    global _TEXUI_INDEX
    if _TEXUI_INDEX is None:
        with OrionPak(TEXUI_PAK) as pak:
            _TEXUI_INDEX = {f.lower().replace("\\", "/"): f for f in pak.filenames}
    return _TEXUI_INDEX


def extract_dds_as_png(virtual_path: str) -> Optional[Path]:
    """Extract a .DDS texture directly from NMSARC.TexUI.pak and save a viewable .PNG copy."""
    clean = virtual_path.strip().lstrip("/\\").replace("\\", "/").replace("//", "/").lower()
    if not clean or clean == "0" or not clean.endswith(".dds"):
        return None
    DDS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = clean.replace("/", "__")
    png_path = DDS_CACHE_DIR / (safe_name + ".png")
    if png_path.exists():
        return png_path

    try:
        idx = _get_texui_index()
        real_name = idx.get(clean)
        if not real_name:
            return None
        raw_dir = DDS_CACHE_DIR / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        with OrionPak(TEXUI_PAK) as pak:
            pak.extract([real_name], raw_dir)
        dds_path = raw_dir / real_name
        if not dds_path.exists():
            return None
        try:
            img = Image.open(dds_path).convert("RGBA")
        except Exception:
            from toolchain.platform.nms_previewer import decode_dds_file

            img = decode_dds_file(dds_path).image.convert("RGBA")
        img.save(png_path)
        return png_path
    except Exception:
        return None


def _prop(elem: ET.Element, name: str) -> Optional[ET.Element]:
    for p in elem.findall("Property"):
        if p.attrib.get("name") == name:
            return p
    return None


def _val(elem: ET.Element, name: str, default: str = "") -> str:
    p = _prop(elem, name)
    return p.attrib.get("value", default) if p is not None else default


def _rgba(elem: ET.Element, name: str, default=(0, 0, 0, 0)) -> tuple[int, int, int, int]:
    p = _prop(elem, name)
    if p is None:
        return default
    try:
        rf = float(_val(p, "R", "0"))
        gf = float(_val(p, "G", "0"))
        bf = float(_val(p, "B", "0"))
        af = float(_val(p, "A", "0"))
        # Support both 0..255 integer channels and 0.0..1.0 normalized float channels for cTkColour
        if max(rf, gf, bf, af) > 1.0:
            return (
                int(round(max(0.0, min(255.0, rf)))),
                int(round(max(0.0, min(255.0, gf)))),
                int(round(max(0.0, min(255.0, bf)))),
                int(round(max(0.0, min(255.0, af)))),
            )
        return (
            int(round(max(0.0, min(1.0, rf)) * 255)),
            int(round(max(0.0, min(1.0, gf)) * 255)),
            int(round(max(0.0, min(1.0, bf)) * 255)),
            int(round(max(0.0, min(1.0, af)) * 255)),
        )
    except ValueError:
        return default


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, max(10, size))
            except Exception:
                pass
    return ImageFont.load_default()


def _tint_image(img: Image.Image, rgba: tuple[int, int, int, int]) -> Image.Image:
    r_t, g_t, b_t, a_t = [c / 255.0 for c in rgba]
    px = img.convert("RGBA")
    r, g, b, a = px.split()
    r = r.point(lambda v: int(v * r_t))
    g = g.point(lambda v: int(v * g_t))
    b = b.point(lambda v: int(v * b_t))
    a = a.point(lambda v: int(v * a_t))
    return Image.merge("RGBA", (r, g, b, a))


def _compute_rect(
    elem_data: ET.Element,
    parent_rect: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    px0, py0, pw, ph = parent_rect
    lay = _prop(elem_data, "Layout")
    if lay is None:
        return parent_rect

    pos_x = float(_val(lay, "Position X", "0") or 0)
    pos_y = float(_val(lay, "Position Y", "0") or 0)
    w_raw = float(_val(lay, "Width", "100") or 100)
    h_raw = float(_val(lay, "Height", "100") or 100)
    w_pct = _val(lay, "Width Percentage", "true") == "true"
    h_pct = _val(lay, "Height Percentage", "true") == "true"
    anchor_pct = _val(lay, "AnchorPercent", "true") == "true"

    al = _prop(lay, "Align")
    h_align = _val(al, "Horizontal", "Left") if al is not None else "Left"
    v_align = _val(al, "Vertical", "Top") if al is not None else "Top"

    w = (pw * w_raw / 100.0) if w_pct else w_raw
    h = (ph * h_raw / 100.0) if h_pct else h_raw

    constrain_props = _val(lay, "Constrain Proportions", "false") == "true"
    constrain_aspect = float(_val(lay, "Constrain Aspect", "1") or 1)
    if constrain_props and constrain_aspect > 0 and w > 0 and h > 0:
        # Preserve aspect ratio within the computed box
        if w / h > constrain_aspect:
            w = h * constrain_aspect
        else:
            h = w / constrain_aspect

    ax = px0 + (pw * pos_x / 100.0 if anchor_pct else pos_x)
    ay = py0 + (ph * pos_y / 100.0 if anchor_pct else pos_y)

    if h_align == "Center":
        x = ax - w * 0.5
    elif h_align == "Right":
        x = ax - w
    else:
        x = ax

    if v_align == "Middle":
        y = ay - h * 0.5
    elif v_align == "Bottom":
        y = ay - h
    else:
        y = ay

    return (x, y, w, h)


def _draw_gradient_rect(
    canvas: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    c1: tuple[int, int, int, int],
    c2: tuple[int, int, int, int],
    mode: str,
    start_off: float = 0.0,
    end_off: float = 0.0,
    offset_pct: bool = False,
) -> None:
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad, "RGBA")
    horiz = mode.startswith("Horizontal")
    bounce = mode.endswith("Bounce")
    steps = w if horiz else h
    if offset_pct:
        s_norm = max(0.0, min(1.0, start_off / 100.0))
        e_norm = 1.0 if end_off <= 0 else max(0.0, min(1.0, end_off / 100.0))
    else:
        s_norm = max(0.0, min(1.0, start_off / max(1, steps)))
        e_norm = 1.0 if end_off <= 0 else max(0.0, min(1.0, end_off / max(1, steps)))
    if e_norm <= s_norm:
        e_norm = 1.0
    span = max(0.001, e_norm - s_norm)
    for i in range(steps):
        raw_t = i / max(1, steps - 1)
        t = max(0.0, min(1.0, (raw_t - s_norm) / span))
        if bounce:
            t = 1.0 - abs(2.0 * t - 1.0)
        col = (
            int(c1[0] + (c2[0] - c1[0]) * t),
            int(c1[1] + (c2[1] - c1[1]) * t),
            int(c1[2] + (c2[2] - c1[2]) * t),
            int(c1[3] + (c2[3] - c1[3]) * t),
        )
        if horiz:
            gdraw.line([(i, 0), (i, h - 1)], fill=col)
        else:
            gdraw.line([(0, i), (w - 1, i)], fill=col)
    canvas.alpha_composite(grad, (x0, y0))


def _render_layer_style_and_children(
    canvas: Image.Image,
    node: ET.Element,
    rect: tuple[float, float, float, float],
    visited: frozenset[str],
    depth: int,
    stats: dict[str, int],
    elem_id: str = "",
    hidden_paths: Optional[set[str]] = None,
    node_path: str = "0",
    tree_out: Optional[list[dict[str, Any]]] = None,
    skip_draw: bool = False,
) -> None:
    x, y, w, h = rect
    x0, y0, x1, y1 = int(round(x)), int(round(y)), int(round(x + w)), int(round(y + h))
    draw = ImageDraw.Draw(canvas, "RGBA")

    style = _prop(node, "Style")
    default_st = _prop(style, "Default") if style is not None else None
    if default_st is not None and not skip_draw:
        bg = _rgba(default_st, "Colour")
        gc = _rgba(default_st, "Gradient Colour")
        grad_mode = _val(default_st, "Gradient", "None")
        grad_start = float(_val(default_st, "Gradient Start Offset", "0") or 0)
        grad_end = float(_val(default_st, "Gradient End Offset", "0") or 0)
        grad_pct = _val(default_st, "Gradient Offset Percent", "false") == "true"
        sc = _rgba(default_st, "Stroke Colour")
        stroke_sz = int(round(float(_val(default_st, "Stroke Size", "0") or 0)))
        corner_r = int(round(float(_val(default_st, "Corner Radius", "0") or 0)))
        shape = _val(default_st, "Shape", "Rectangle")
        solid = _val(default_st, "Solid Colour", "false") == "true"
        shadow = _val(default_st, "Has Drop Shadow", "false") == "true"

        img_path = _val(node, "Image", "")
        has_img = bool(img_path and img_path != "0")
        is_rt = elem_id.upper() in RENDER_TARGET_IDS

        # In NMS, Solid Colour == true enables background fill; Solid Colour == false is an invisible container
        # (unless it has an Image or Stroke). Skip solid fill when Image is set or on 3D render target placeholders.
        if solid and not has_img and not is_rt and (bg[3] > 0 or (grad_mode != "None" and gc[3] > 0)) and x1 > x0 and y1 > y0:
            if shadow:
                if shape == "Ellipse":
                    draw.ellipse([x0 + 4, y0 + 5, x1 + 4, y1 + 5], fill=(0, 0, 0, 110))
                elif corner_r > 0:
                    draw.rounded_rectangle([x0 + 4, y0 + 5, x1 + 4, y1 + 5], radius=corner_r, fill=(0, 0, 0, 110))
                else:
                    draw.rectangle([x0 + 4, y0 + 5, x1 + 4, y1 + 5], fill=(0, 0, 0, 110))
            if grad_mode != "None" and (gc != bg):
                _draw_gradient_rect(canvas, x0, y0, x1, y1, bg, gc, grad_mode, grad_start, grad_end, grad_pct)
            elif bg[3] > 0:
                if shape == "Ellipse":
                    draw.ellipse([x0, y0, x1, y1], fill=bg)
                elif corner_r > 0:
                    draw.rounded_rectangle([x0, y0, x1, y1], radius=corner_r, fill=bg)
                else:
                    draw.rectangle([x0, y0, x1, y1], fill=bg)

        if has_img and x1 > x0 and y1 > y0:
            png = extract_dds_as_png(img_path)
            if png is not None:
                tex = Image.open(png).convert("RGBA").resize((max(1, x1 - x0), max(1, y1 - y0)), Image.Resampling.LANCZOS)
                tint = _rgba(default_st, "Colour", (255, 255, 255, 255))
                if tint[3] > 0:
                    tex = _tint_image(tex, tint)
                canvas.alpha_composite(tex, (x0, y0))

        if stroke_sz > 0 and sc[3] > 0 and x1 > x0 and y1 > y0 and not is_rt:
            if shape == "Ellipse":
                draw.ellipse([x0, y0, x1, y1], outline=sc, width=stroke_sz)
            elif corner_r > 0:
                draw.rounded_rectangle([x0, y0, x1, y1], radius=corner_r, outline=sc, width=stroke_sz)
            else:
                draw.rectangle([x0, y0, x1, y1], outline=sc, width=stroke_sz)

    # Recursively expand referenced sub-MBIN via DataFilename (e.g. UI/SLOT.MBIN, REFINERINPUT.MBIN)
    data_fn = _norm_mbin_vpath(_val(node, "DataFilename", ""))
    if data_fn and data_fn not in visited and depth < 6:
        sub_root = resolve_sub_mxml_root(data_fn)
        if sub_root is not None:
            stats["expanded_sub_mbins"] = stats.get("expanded_sub_mbins", 0) + 1
            _render_layer_style_and_children(
                canvas, sub_root, rect, visited | {data_fn}, depth + 1, stats, elem_id="",
                hidden_paths=hidden_paths, node_path=f"{node_path}/sub", tree_out=tree_out, skip_draw=skip_draw,
            )

    children = _prop(node, "Children")
    if children is not None:
        for c_idx, ch in enumerate(children.findall("Property")):
            ctype = ch.attrib.get("value", "")
            inner = ch if (_prop(ch, "Element Data") is not None or _prop(ch, "ElementData") is not None) else ch.find("Property")
            if inner is not None:
                _render_node(
                    canvas, inner, ctype, rect, show_hidden_root=False, visited=visited, depth=depth, stats=stats,
                    hidden_paths=hidden_paths, node_path=f"{node_path}.{c_idx}", tree_out=tree_out, parent_hidden=skip_draw,
                )


def _render_node(
    canvas: Image.Image,
    node: ET.Element,
    node_type: str,
    parent_rect: tuple[float, float, float, float],
    show_hidden_root: bool = False,
    visited: frozenset[str] = frozenset(),
    depth: int = 0,
    stats: Optional[dict[str, int]] = None,
    hidden_paths: Optional[set[str]] = None,
    node_path: str = "0",
    tree_out: Optional[list[dict[str, Any]]] = None,
    parent_hidden: bool = False,
) -> None:
    if stats is None:
        stats = {}
    ed = _prop(node, "Element Data")
    if ed is None:
        ed = _prop(node, "ElementData")
    if ed is None:
        return
    is_hidden = _val(ed, "Is Hidden", "false") == "true"
    if is_hidden and not show_hidden_root:
        return
    elem_id = _val(ed, "ID", "")
    if elem_id.upper() in RUNTIME_MUTEX_HIDE_IDS and not show_hidden_root:
        return

    user_hidden = bool(hidden_paths and (node_path in hidden_paths or (elem_id and elem_id in hidden_paths)))
    skip_draw = parent_hidden or user_hidden
    child_tree: Optional[list[dict[str, Any]]] = [] if tree_out is not None else None
    if tree_out is not None:
        short_type = node_type.replace("cGcNGui", "").replace("GcNGui", "").replace("Data", "") or "Layer"
        tree_out.append({
            "id": elem_id or f"({short_type})",
            "node_path": node_path,
            "type": short_type,
            "is_hidden": user_hidden,
            "children": child_tree,
        })

    rect = _compute_rect(ed, parent_rect)
    x, y, w, h = rect
    draw = ImageDraw.Draw(canvas, "RGBA")

    if node_type in ("cGcNGuiLayerData", "GcNGuiLayerData", "GcNGuiGraphicData"):
        _render_layer_style_and_children(
            canvas, node, rect, visited, depth, stats, elem_id=elem_id,
            hidden_paths=hidden_paths, node_path=node_path, tree_out=child_tree, skip_draw=skip_draw,
        )

    elif node_type == "GcNGuiTextData":
        if skip_draw:
            return
        text = _localize(_val(node, "Text", ""))
        if not text:
            return
        style = _prop(node, "Style")
        default_st = _prop(style, "Default") if style is not None else None
        color = _rgba(default_st, "Colour", (255, 255, 255, 255)) if default_st is not None else (255, 255, 255, 255)
        fh = int(round(float(_val(default_st, "Font Height", "18") or 18))) if default_st is not None else 18
        is_para = (_val(default_st, "Is Paragraph", "false") == "true") if default_st is not None else False
        al = _prop(default_st, "Align") if default_st is not None else None
        h_align = _val(al, "Horizontal", "Center") if al is not None else "Center"
        v_align = _val(al, "Vertical", "Top") if al is not None else "Top"

        font = _load_font(fh)

        # Simulate NMS's real cGcNGuiText behavior:
        # - If Width > 0 and Is Paragraph == true: wrap lines to box width
        # - If Width > 0 and Is Paragraph == false: clip text strictly to [x, x+w] (just like NMS!)
        # - If Width == 0 (auto-width): render unclipped centered on anchor point (x, y)
        lines = [text]
        if is_para and w > 10:
            words = text.split()
            wrapped: list[str] = []
            cur = ""
            for wd in words:
                cand = (cur + " " + wd).strip()
                cb = draw.textbbox((0, 0), cand, font=font)
                if cur and (cb[2] - cb[0]) > w:
                    wrapped.append(cur)
                    cur = wd
                else:
                    cur = cand
            if cur:
                wrapped.append(cur)
            lines = wrapped or [text]

        line_h = int(fh * 1.25)
        total_h = line_h * len(lines)
        base_y = y + (h - total_h) * 0.5 if v_align == "Middle" else (y + h - total_h if v_align == "Bottom" else y)

        if w > 1:
            # Render onto a clipped scratch layer matching NMS's scissor box
            cw, ch = max(1, int(round(w))), max(1, int(round(max(h, total_h + 8))))
            layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            ldraw = ImageDraw.Draw(layer, "RGBA")
            for idx, ln in enumerate(lines):
                bb = ldraw.textbbox((0, 0), ln, font=font)
                tw = bb[2] - bb[0]
                lx = (cw - tw) * 0.5 if h_align == "Center" else (cw - tw if h_align == "Right" else 0)
                ly = (ch - total_h) * 0.5 + idx * line_h if v_align == "Middle" else idx * line_h
                ldraw.text((lx + 2, ly + 2), ln, fill=(0, 0, 0, 160), font=font)
                ldraw.text((lx, ly), ln, fill=color, font=font)
            canvas.alpha_composite(layer, (int(round(x)), int(round(y))))
        else:
            for idx, ln in enumerate(lines):
                bb = draw.textbbox((0, 0), ln, font=font)
                tw = bb[2] - bb[0]
                tx = x - tw * 0.5 if h_align == "Center" else (x - tw if h_align == "Right" else x)
                ty = base_y + idx * line_h
                draw.text((tx + 2, ty + 2), ln, fill=(0, 0, 0, 160), font=font)
                draw.text((tx, ty), ln, fill=color, font=font)


def render_mxml_preview(
    mxml_path: Path,
    out_path: Path = PREVIEW_OUT,
    bg_image: Optional[Path] = None,
    hidden_paths: Optional[set[str]] = None,
    tree_out: Optional[list[dict[str, Any]]] = None,
) -> Path:
    if Image is None or ImageDraw is None or ImageFont is None:
        raise ImportError("Pillow (PIL) is required to render UI previews")
    if bg_image and bg_image.exists():
        canvas = Image.open(bg_image).convert("RGBA").resize((1920, 1080))
    else:
        # Clean dark space/planet backdrop for contrast checking
        canvas = Image.new("RGBA", (1920, 1080), (18, 28, 42, 255))

    root = ET.parse(mxml_path).getroot()
    root_df = _norm_mbin_vpath(_val(root, "DataFilename", ""))
    init_visited = frozenset({root_df}) if root_df else frozenset()
    stats: dict[str, int] = {"expanded_sub_mbins": 0}
    _render_node(
        canvas,
        root,
        root.attrib.get("template", "cGcNGuiLayerData"),
        (0.0, 0.0, 1920.0, 1080.0),
        show_hidden_root=True,
        visited=init_visited,
        depth=0,
        stats=stats,
        hidden_paths=hidden_paths,
        node_path="0",
        tree_out=tree_out,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    print(f"[ui_previewer] Expanded sub-MBINs: {stats['expanded_sub_mbins']}")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline NMS DDS extractor & MXML UI previewer")
    parser.add_argument("--mxml", default=str(ROOT / "mods_projects" / "NaniteHud" / "mxml" / "UI" / "HUD" / "NANITE_TERMINAL.MXML"))
    parser.add_argument("--out", default=str(PREVIEW_OUT))
    parser.add_argument("--bg", default=None)
    parser.add_argument("--dds", nargs="*", default=[], help="Extract specific .DDS virtual paths to PNG")
    args = parser.parse_args()

    for d in args.dds:
        p = extract_dds_as_png(d)
        print(f"DDS {d} -> {p}")

    out = render_mxml_preview(Path(args.mxml), Path(args.out), Path(args.bg) if args.bg else None)
    print(f"Rendered UI preview: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

