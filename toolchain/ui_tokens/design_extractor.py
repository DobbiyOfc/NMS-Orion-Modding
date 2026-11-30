"""Hello Games Native UI Design Token Extractor.

Reads decompiled vanilla No Man's Sky UI .MXML files and extracts:
- Official RGBA color palettes (backgrounds, strokes, gradients, highlights, text)
- Typography metrics (Font Height, Font Spacing, Drop Shadow, Outline)
- Official UI textures (.DDS/.PNG) and graphic shapes/corner radii
Saves a structured design library to orion_core/nms_design_tokens.json.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_MXML = ROOT / "workspace_mxml" / "ui"
OUT_JSON = ROOT / "orion_core" / "nms_design_tokens.json"


def _prop_val(elem: ET.Element, name: str, default: str = "") -> str:
    for p in elem.findall("Property"):
        if p.attrib.get("name") == name:
            return p.attrib.get("value", default)
    return default


def _prop_rgba(elem: ET.Element, name: str) -> list[float] | None:
    for p in elem.findall("Property"):
        if p.attrib.get("name") == name:
            try:
                return [
                    round(float(_prop_val(p, "R", "0")), 4),
                    round(float(_prop_val(p, "G", "0")), 4),
                    round(float(_prop_val(p, "B", "0")), 4),
                    round(float(_prop_val(p, "A", "0")), 4),
                ]
            except ValueError:
                return None
    return None


def _rgba_hex(rgba: list[float]) -> str:
    r, g, b, a = [max(0, min(255, int(round(c * 255)))) for c in rgba]
    return f"#{r:02X}{g:02X}{b:02X} (a={rgba[3]:.2f})"


def extract_design_tokens(mxml_dir: Path = WORKSPACE_MXML) -> dict[str, Any]:
    files = sorted(mxml_dir.rglob("*.MXML"))
    bg_colors: Counter[tuple[float, float, float, float]] = Counter()
    stroke_colors: Counter[tuple[float, float, float, float]] = Counter()
    text_colors: Counter[tuple[float, float, float, float]] = Counter()
    grad_colors: Counter[tuple[float, float, float, float]] = Counter()
    textures: Counter[str] = Counter()
    fonts: Counter[tuple[float, float, int, bool, bool]] = Counter()
    graphic_presets: list[dict[str, Any]] = []

    for f in files:
        try:
            root = ET.parse(f).getroot()
        except Exception:
            continue

        rel = str(f.relative_to(mxml_dir))
        for node in root.iter("Property"):
            val = node.attrib.get("value", "")
            name = node.attrib.get("name", "")

            if name == "Image" and val and val != "0" and ("." in val or "/" in val or "\\" in val):
                textures[val] += 1

            if val == "TkNGuiGraphicStyleData":
                c = _prop_rgba(node, "Colour")
                sc = _prop_rgba(node, "Stroke Colour")
                gc = _prop_rgba(node, "Gradient Colour")
                stroke_sz = float(_prop_val(node, "Stroke Size", "0") or 0)
                corner = float(_prop_val(node, "Corner Radius", "0") or 0)
                solid = _prop_val(node, "Solid Colour", "false") == "true"
                shadow = _prop_val(node, "Has Drop Shadow", "false") == "true"
                grad_mode = _prop_val(node, "Gradient", "None")
                shape = _prop_val(node, "Shape", "Rectangle")

                if c and c[3] > 0.05:
                    bg_colors[tuple(c)] += 1
                if sc and sc[3] > 0.05 and stroke_sz > 0:
                    stroke_colors[tuple(sc)] += 1
                if gc and gc[3] > 0.05 and grad_mode != "None":
                    grad_colors[tuple(gc)] += 1

                if solid and c and c[3] > 0.15 and len(graphic_presets) < 25:
                    graphic_presets.append({
                        "source": rel,
                        "state": name,
                        "bg_rgba": c,
                        "bg_hex": _rgba_hex(c),
                        "stroke_rgba": sc,
                        "stroke_size": stroke_sz,
                        "corner_radius": corner,
                        "gradient": grad_mode,
                        "gradient_rgba": gc,
                        "shape": shape,
                        "drop_shadow": shadow,
                    })

            elif val == "TkNGuiTextStyleData":
                tc = _prop_rgba(node, "Colour")
                fh = round(float(_prop_val(node, "Font Height", "0") or 0), 1)
                fs = round(float(_prop_val(node, "Font Spacing", "0") or 0), 2)
                fi = int(_prop_val(node, "Font Index", "0") or 0)
                sh = _prop_val(node, "Has Drop Shadow", "false") == "true"
                ol = _prop_val(node, "Has Outline", "false") == "true"
                if tc and tc[3] > 0.05:
                    text_colors[tuple(tc)] += 1
                if fh > 0:
                    fonts[(fh, fs, fi, sh, ol)] += 1

    result = {
        "scanned_files": [str(f.relative_to(mxml_dir)) for f in files],
        "top_bg_colors": [{"rgba": list(k), "hex": _rgba_hex(list(k)), "count": v} for k, v in bg_colors.most_common(12)],
        "top_stroke_colors": [{"rgba": list(k), "hex": _rgba_hex(list(k)), "count": v} for k, v in stroke_colors.most_common(10)],
        "top_gradient_colors": [{"rgba": list(k), "hex": _rgba_hex(list(k)), "count": v} for k, v in grad_colors.most_common(10)],
        "top_text_colors": [{"rgba": list(k), "hex": _rgba_hex(list(k)), "count": v} for k, v in text_colors.most_common(10)],
        "top_typography": [
            {"font_height": k[0], "font_spacing": k[1], "font_index": k[2], "drop_shadow": k[3], "outline": k[4], "count": v}
            for k, v in fonts.most_common(12)
        ],
        "official_textures": [{"path": k, "count": v} for k, v in textures.most_common(30)],
        "sample_graphic_presets": graphic_presets[:12],
    }
    OUT_JSON.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    data = extract_design_tokens()
    print(f"Scanned {len(data['scanned_files'])} MXML files -> {OUT_JSON}")
    print("Top BG colors:", [x["hex"] for x in data["top_bg_colors"][:5]])
    print("Top Text colors:", [x["hex"] for x in data["top_text_colors"][:5]])
    print("Official textures found:", len(data["official_textures"]))
