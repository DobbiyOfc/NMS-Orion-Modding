"""Automatic No Man's Sky-Style 256x256 `.DDS` Icon Generator (`icon_generator.py`).

Generates crisp, game-ready uncompressed BGRA8 `.DDS` icons for items, technologies,
and buildables with zero external dependencies (pure Python + Pillow):
  - Auto-selects sci-fi vector emblem (`preset="auto"`) from item name/ID/description
  - 10 built-in vector emblems: crystal, orion, chip, droid, weapon, fuel, shield, scanner, pet, cube
  - 7 NMS-inspired rarity/tier frames: common, uncommon, rare, epic, legendary, exotic, tech
  - Optional PNG/JPG/WEBP framing mode (adds sci-fi NMS card frame + glow + converts to .DDS)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Union

from PIL import Image, ImageDraw, ImageFilter

from toolchain.platform.procedural_3d import save_image_as_dds

# (background_rgb, border_rgb, glow_rgb, accent_rgb)
TIER_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "common":    ((24, 30, 40), (150, 165, 185), (120, 140, 165), (210, 220, 235)),
    "uncommon":  ((18, 36, 28), (75, 220, 130),  (45, 195, 105),  (135, 255, 175)),
    "rare":      ((16, 30, 50), (80, 185, 255),  (50, 155, 245),  (145, 225, 255)),
    "epic":      ((34, 20, 48), (190, 105, 255), (155, 70, 235),  (225, 165, 255)),
    "legendary": ((44, 32, 14), (255, 200, 65),  (245, 170, 35),  (255, 232, 135)),
    "s_class":   ((44, 32, 14), (255, 200, 65),  (245, 170, 35),  (255, 232, 135)),
    "exotic":    ((44, 16, 24), (255, 75, 95),   (235, 45, 70),   (255, 155, 165)),
    "orion":     ((44, 16, 24), (255, 75, 95),   (235, 45, 70),   (255, 155, 165)),
    "tech":      ((22, 34, 44), (255, 165, 55),  (230, 130, 30),  (255, 210, 120)),
}

_AUTO_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("crystal", ("crystal", "cristal", "kyber", "gem", "shard", "fragmento", "quartz", "ore", "minerio", "minério")),
    ("orion",   ("orion", "orb", "orbe", "core", "nucleo", "núcleo", "anomaly", "anomalia", "seed", "semente")),
    ("scanner", ("scan", "visor", "radar", "sensor", "signal", "sinal", "beacon", "sonda")),
    ("fuel",    ("fuel", "combust", "warp", "dobra", "cell", "celula", "célula", "battery", "bateria", "plasma", "hyper")),
    ("shield",  ("shield", "escudo", "armor", "armadura", "defend", "defesa", "ward", "barrier")),
    ("weapon",  ("blaster", "gun", "arma", "rifle", "laser", "cannon", "canhao", "canhão", "bolt", "combat", "combate")),
    ("droid",   ("droid", "droide", "robot", "robo", "robô", "mech", "sentinel", "sentinela", "automaton", "r2", "b1")),
    ("pet",     ("pet", "egg", "ovo", "grogu", "companion", "companheiro", "creature", "criatura", "fauna")),
    ("chip",    ("chip", "tech", "tecnolog", "module", "modulo", "módulo", "circuit", "circuito", "upgrade", "processor")),
    ("cube",    ("cube", "cubo", "box", "caixa", "artifact", "artefato", "relic", "reliquia", "relíquia", "statue")),
]


def infer_icon_preset(text: str) -> str:
    """Automatically choose the best sci-fi vector emblem from item ID/name/description."""
    low = text.lower()
    for preset, words in _AUTO_KEYWORDS:
        if any(w in low for w in words):
            return preset
    return "orion"


def _draw_emblem(draw: ImageDraw.ImageDraw, preset: str, s: int, accent: tuple[int, int, int], border: tuple[int, int, int]) -> None:
    cx, cy = s // 2, s // 2
    hi = (min(255, accent[0] + 45), min(255, accent[1] + 45), min(255, accent[2] + 45), 255)
    mid = (*accent, 240)
    dark = (accent[0] // 2, accent[1] // 2, accent[2] // 2, 235)
    line = (255, 255, 255, 220)

    if preset == "crystal":
        # Faceted vertical sci-fi crystal
        pts = [(cx, 44), (cx + 46, cy - 12), (cx + 32, s - 50), (cx, s - 38), (cx - 32, s - 50), (cx - 46, cy - 12)]
        draw.polygon(pts, fill=mid, outline=line)
        draw.polygon([(cx, 44), (cx + 46, cy - 12), (cx, cy + 16), (cx - 46, cy - 12)], fill=hi)
        draw.polygon([(cx, cy + 16), (cx + 46, cy - 12), (cx + 32, s - 50), (cx, s - 38)], fill=dark)
        draw.line([(cx, 44), (cx, s - 38)], fill=line, width=2)

    elif preset == "fuel":
        # Warp cell energy cylinder
        draw.rounded_rectangle([cx - 38, 52, cx + 38, s - 52], radius=16, fill=dark, outline=line, width=3)
        draw.rounded_rectangle([cx - 26, 76, cx + 26, s - 76], radius=10, fill=mid)
        draw.rounded_rectangle([cx - 18, 86, cx + 18, cy], radius=6, fill=hi)
        draw.rectangle([cx - 22, 42, cx + 22, 56], fill=(*border, 255), outline=line, width=2)
        draw.rectangle([cx - 22, s - 56, cx + 22, s - 42], fill=(*border, 255), outline=line, width=2)

    elif preset == "scanner":
        # Radar rings + sweep beam
        for rad in (70, 48, 26):
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=mid, width=4)
        draw.pieslice([cx - 68, cy - 68, cx + 68, cy + 68], start=-65, end=-10, fill=(*accent, 130))
        draw.line([(cx - 76, cy), (cx + 76, cy)], fill=line, width=2)
        draw.line([(cx, cy - 76), (cx, cy + 76)], fill=line, width=2)
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=hi, outline=line, width=2)

    elif preset == "shield":
        # Hexagonal energy shield
        pts = [(cx, 44), (cx + 62, 74), (cx + 52, cy + 36), (cx, s - 42), (cx - 52, cy + 36), (cx - 62, 74)]
        draw.polygon(pts, fill=dark, outline=line)
        inner = [(cx, 62), (cx + 46, 84), (cx + 38, cy + 28), (cx, s - 58), (cx - 38, cy + 28), (cx - 46, 84)]
        draw.polygon(inner, fill=mid)
        draw.polygon([(cx, 62), (cx + 46, 84), (cx, cy + 10), (cx - 46, 84)], fill=hi)

    elif preset == "weapon":
        # Tactical reticle / blaster crosshair
        draw.ellipse([cx - 58, cy - 58, cx + 58, cy + 58], outline=mid, width=6)
        draw.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], outline=hi, width=3)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            draw.line([(cx + dx * 34, cy + dy * 34), (cx + dx * 76, cy + dy * 76)], fill=line, width=5)
        draw.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=hi)

    elif preset == "droid":
        # Astromech / robotic head + optic lens
        draw.pieslice([cx - 54, cy - 64, cx + 54, cy + 44], start=180, end=360, fill=hi, outline=line, width=3)
        draw.rounded_rectangle([cx - 54, cy - 12, cx + 54, cy + 62], radius=12, fill=mid, outline=line, width=3)
        draw.ellipse([cx - 18, cy - 42, cx + 18, cy - 6], fill=(15, 22, 34, 255), outline=line, width=3)
        draw.ellipse([cx - 8, cy - 32, cx + 8, cy - 16], fill=(*border, 255))
        draw.rectangle([cx - 34, cy + 12, cx + 34, cy + 24], fill=dark)
        draw.rectangle([cx - 24, cy + 34, cx + 24, cy + 44], fill=dark)

    elif preset == "pet":
        # Glowing companion egg / floating pod
        draw.ellipse([cx - 48, 52, cx + 48, s - 48], fill=mid, outline=line, width=4)
        draw.ellipse([cx - 30, 74, cx + 30, cy + 22], fill=hi)
        draw.ellipse([cx - 18, cy - 20, cx - 4, cy - 4], fill=(15, 20, 30, 255))
        draw.ellipse([cx + 4, cy - 20, cx + 18, cy - 4], fill=(15, 20, 30, 255))
        draw.arc([cx - 60, s - 64, cx + 60, s - 28], start=0, end=180, fill=(*border, 240), width=5)

    elif preset == "chip":
        # Sci-fi tech microchip
        for offset in (-36, -12, 12, 36):
            draw.line([(cx + offset, 44), (cx + offset, s - 44)], fill=(*border, 230), width=6)
            draw.line([(44, cy + offset), (s - 44, cy + offset)], fill=(*border, 230), width=6)
        draw.rounded_rectangle([cx - 50, cy - 50, cx + 50, cy + 50], radius=12, fill=dark, outline=line, width=4)
        draw.rounded_rectangle([cx - 28, cy - 28, cx + 28, cy + 28], radius=6, fill=mid, outline=hi, width=2)
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=hi)

    elif preset == "cube":
        # Isometric 3D artifact cube
        r = 62
        top = [(cx, cy - r), (cx + r * 0.86, cy - r * 0.5), (cx, cy), (cx - r * 0.86, cy - r * 0.5)]
        left = [(cx - r * 0.86, cy - r * 0.5), (cx, cy), (cx, cy + r), (cx - r * 0.86, cy + r * 0.5)]
        right = [(cx + r * 0.86, cy - r * 0.5), (cx, cy), (cx, cy + r), (cx + r * 0.86, cy + r * 0.5)]
        draw.polygon(top, fill=hi, outline=line)
        draw.polygon(left, fill=mid, outline=line)
        draw.polygon(right, fill=dark, outline=line)

    else:
        # "orion" diamond + glowing crimson/accent core orb
        outer = [(cx, 38), (cx + 58, cy), (cx, s - 38), (cx - 58, cy)]
        draw.polygon(outer, fill=dark, outline=line)
        draw.polygon([(cx, 38), (cx + 58, cy), (cx, cy), (cx - 58, cy)], fill=mid)
        draw.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=hi, outline=line, width=3)


def generate_nms_icon(
    out_dds: Union[str, Path],
    *,
    preset: str = "auto",
    tier: str = "rare",
    hint_text: str = "",
    accent_rgb: Optional[tuple[int, int, int]] = None,
    source_image: Optional[Union[str, Path]] = None,
    size: int = 256,
    also_save_png: Optional[Union[str, Path]] = None,
) -> Path:
    """Generate a polished 256x256 NMS-style `.DDS` icon (vector emblem or framed image)."""
    bg_rgb, border_rgb, glow_rgb, default_accent = TIER_PALETTES.get(tier.lower(), TIER_PALETTES["rare"])
    accent = accent_rgb or default_accent

    # 1. Base transparent canvas + soft radial glow
    card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    glow_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    gd.ellipse([24, 24, size - 25, size - 25], fill=(*glow_rgb, 145))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=size // 12))
    card.alpha_composite(glow_layer)

    # 2. Sci-fi hexagonal/rounded NMS frame
    draw = ImageDraw.Draw(card)
    pad = 14
    draw.rounded_rectangle(
        [pad, pad, size - pad - 1, size - pad - 1],
        radius=30,
        fill=(*bg_rgb, 232),
        outline=(*border_rgb, 245),
        width=5,
    )
    # Inner subtle corner accents
    draw.rounded_rectangle(
        [pad + 10, pad + 10, size - pad - 11, size - pad - 11],
        radius=22,
        outline=(255, 255, 255, 55),
        width=2,
    )

    # 3. Foreground: framed user image OR vector sci-fi emblem
    if source_image:
        src_p = Path(source_image)
        if src_p.suffix.lower() == ".dds":
            out_p = Path(out_dds)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(src_p.read_bytes())
            return out_p
        im = Image.open(src_p).convert("RGBA")
        inner_sz = size - 52
        im.thumbnail((inner_sz, inner_sz), Image.Resampling.LANCZOS)
        ox = (size - im.width) // 2
        oy = (size - im.height) // 2
        card.alpha_composite(im, (ox, oy))
    else:
        chosen = infer_icon_preset(hint_text) if preset.lower() == "auto" else preset.lower()
        _draw_emblem(draw, chosen, size, accent, border_rgb)

    if also_save_png:
        png_p = Path(also_save_png)
        png_p.parent.mkdir(parents=True, exist_ok=True)
        card.save(png_p)

    return save_image_as_dds(card, out_dds)

