"""Pilar 4: OrionUI v2 — High-Level Hello Games Native UI Widget Kit.

Builds complex multi-panel, multi-tab, animated native NMS UIs (.MXML -> .MBIN)
using Hello Games' authentic visual tokens, unclipped text rules, and automatic
screen-space hitbox computation for OrionCore.dll.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from toolchain.ui_tokens.ui_builder import NativeUIBuilder, _get_prop, _set_prop, _set_rgba

# Official Hello Games Color Palette (extracted from NMS MXMLs)
PALETTE = {
    "glass_bg": (0.04, 0.07, 0.11, 0.88),
    "card_bg": (0.06, 0.09, 0.14, 0.92),
    "slot_bg": (0.18, 0.24, 0.34, 0.78),
    "btn_bg": (0.14, 0.18, 0.24, 0.92),
    "btn_hover": (0.24, 0.58, 0.95, 0.95),
    "amber": (0.9333, 0.7882, 0.1412, 1.0),
    "cyan": (0.22, 0.78, 0.92, 1.0),
    "green": (0.24, 0.88, 0.45, 1.0),
    "coral": (0.96, 0.34, 0.22, 1.0),
    "white": (1.0, 1.0, 1.0, 1.0),
    "muted": (0.78, 0.84, 0.90, 0.75),
    "border": (1.0, 1.0, 1.0, 0.28),
}


@dataclass
class Hitbox:
    btn_id: str
    x_pct: float
    y_pct: float
    w_pct: float
    h_pct: float


class OrionScreenBuilder:
    """High-level builder for complex native NMS modal screens & HUD panels."""

    def __init__(self, root_id: str = "ORION_ROOT", hidden_by_default: bool = True) -> None:
        self.ui = NativeUIBuilder()
        self.hitboxes: dict[str, Hitbox] = {}
        self.ui.configure_root(
            root_id,
            x=0.0, y=0.0, w=100.0, h=100.0,
            bg_rgba=(0.0, 0.0, 0.0, 0.0),
            stroke_rgba=(0.0, 0.0, 0.0, 0.0),
            hidden=hidden_by_default,
            h_align="Left", v_align="Top",
        )
        root_style = _get_prop(self.ui.root, "Style")
        if root_style is not None:
            for st_name in ("Default", "Highlight", "Active"):
                st = _get_prop(root_style, st_name)
                if st is not None:
                    _set_prop(st, "Solid Colour", "false")
                    _set_prop(st, "Has Drop Shadow", "false")
                    _set_prop(st, "Stroke Size", "0.000000")
        self._root_children = _get_prop(self.ui.root, "Children")
        assert self._root_children is not None

    def _new_layer(
        self,
        elem_id: str,
        x: float, y: float, w: float, h: float,
        bg_rgba: tuple[float, float, float, float],
        stroke_rgba: tuple[float, float, float, float] = PALETTE["border"],
        stroke_size: float = 1.0,
        drop_shadow: bool = False,
        h_align: str = "Left",
        v_align: str = "Top",
        hidden: bool = False,
        parent_children: Optional[ET.Element] = None,
        highlight_bg: Optional[tuple[float, float, float, float]] = None,
        corner_radius: float = 0.0,
        grad_rgba: Optional[tuple[float, float, float, float]] = None,
        grad_mode: str = "None",
        slow_cursor_on_hover: bool = False,
    ) -> tuple[ET.Element, ET.Element]:
        node = copy.deepcopy(self.ui._layer_child_proto)
        inner = node.find("Property")
        assert inner is not None
        self.ui._configure_element(inner, elem_id, x, y, w, h, hidden=hidden, h_align=h_align, v_align=v_align)
        if slow_cursor_on_hover:
            ed = _get_prop(inner, "Element Data")
            lay = _get_prop(ed, "Layout") if ed is not None else None
            if lay is not None:
                _set_prop(lay, "SlowCursorOnHover", "true")
        self.ui._configure_graphic_style(
            inner, bg_rgba, stroke_rgba, stroke_size=stroke_size, drop_shadow=drop_shadow,
            highlight_bg=highlight_bg, corner_radius=corner_radius, grad_rgba=grad_rgba, grad_mode=grad_mode,
        )
        _set_prop(inner, "DataFilename", "")
        target = parent_children if parent_children is not None else self._root_children
        target.append(node)
        ch = _get_prop(inner, "Children")
        assert ch is not None
        return inner, ch

    def add_sub_mbin(
        self,
        elem_id: str,
        data_filename: str,
        x: float, y: float, w: float, h: float,
        parent_children: Optional[ET.Element] = None,
        hidden: bool = False,
    ) -> ET.Element:
        """Embed a real official Hello Games sub-MBIN widget (e.g. 'UI/SLOT.MBIN', 'UI/COMPONENTS/ACTIONBUTTON.MBIN')."""
        inner, _ = self._new_layer(
            elem_id, x, y, w, h, (0.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0),
            stroke_size=0.0, hidden=hidden, parent_children=parent_children, slow_cursor_on_hover=True,
        )
        st_wrap = _get_prop(inner, "Style")
        if st_wrap is not None:
            for sn in ("Default", "Highlight", "Active"):
                st = _get_prop(st_wrap, sn)
                if st is not None:
                    _set_prop(st, "Solid Colour", "false")
        _set_prop(inner, "DataFilename", data_filename)
        return inner

    def add_backdrop(self, elem_id: str = "BG_GLASS", alpha: float = 0.40) -> None:
        gnode = copy.deepcopy(self.ui._graphic_child_proto)
        gin = gnode.find("Property")
        assert gin is not None
        self.ui._configure_element(gin, elem_id, 0.0, 0.0, 100.0, 100.0, hidden=False, h_align="Left", v_align="Top")
        _set_prop(gin, "Image", "TEXTURES/UI/FRONTEND/BACKGROUNDS/INVENTORYBG.DDS")
        st_wrap = _get_prop(gin, "Style")
        if st_wrap is not None:
            for sn in ("Default", "Highlight", "Active"):
                st = _get_prop(st_wrap, sn)
                if st is not None:
                    _set_rgba(_get_prop(st, "Colour"), 1.0, 1.0, 1.0, alpha)
                    _set_prop(st, "Solid Colour", "false")
                    _set_prop(st, "Stroke Size", "0.000000")
        self._root_children.append(gnode)

    def add_panel(
        self,
        elem_id: str,
        x: float, y: float, w: float, h: float,
        bg_rgba: tuple[float, float, float, float] = PALETTE["glass_bg"],
        stroke_rgba: tuple[float, float, float, float] = PALETTE["border"],
        accent_rgba: Optional[tuple[float, float, float, float]] = None,
        hidden: bool = False,
        parent_children: Optional[ET.Element] = None,
    ) -> ET.Element:
        _, ch = self._new_layer(
            elem_id, x, y, w, h, bg_rgba, stroke_rgba, stroke_size=1.5, drop_shadow=True,
            hidden=hidden, parent_children=parent_children,
        )
        if accent_rgba is not None:
            self._new_layer(
                f"{elem_id}_ACC", 0.0, 0.0, 100.0, 1.5, accent_rgba, (0, 0, 0, 0),
                stroke_size=0.0, parent_children=ch,
            )
        return ch

    def add_label(
        self,
        elem_id: str,
        text: str,
        x: float, y: float,
        font_height: float = 16.0,
        rgba: tuple[float, float, float, float] = PALETTE["white"],
        parent_children: Optional[ET.Element] = None,
        v_align: str = "Top",
        font_index: int = 0,
    ) -> ET.Element:
        return self.ui.add_text(
            elem_id, text, x, y, 0.0, 0.0, font_height, rgba,
            parent_children=parent_children, v_align=v_align, font_index=font_index,
        )

    def add_status_badge(
        self,
        badge_id: str,
        text: str,
        x: float, y: float, w: float, h: float,
        badge_rgba: tuple[float, float, float, float] = PALETTE["green"],
        parent_children: Optional[ET.Element] = None,
        corner_radius: float = 10.0,
    ) -> ET.Element:
        bg = (badge_rgba[0] * 0.22, badge_rgba[1] * 0.22, badge_rgba[2] * 0.22, 0.90)
        _, ch = self._new_layer(
            badge_id, x, y, w, h, bg, badge_rgba, stroke_size=1.5,
            corner_radius=corner_radius, parent_children=parent_children,
        )
        self.add_label(f"{badge_id}_TXT", text, 50.0, 50.0, 13.0, badge_rgba, parent_children=ch, v_align="Middle", font_index=1)
        return ch

    def add_progress_bar(
        self,
        bar_id: str,
        label_text: str,
        value_text: str,
        x: float, y: float, w: float, h: float,
        fill_pct: float = 50.0,
        fill_rgba: tuple[float, float, float, float] = PALETTE["cyan"],
        parent_children: Optional[ET.Element] = None,
    ) -> ET.Element:
        _, ch = self._new_layer(
            bar_id, x, y, w, h, (0.03, 0.05, 0.08, 0.88), PALETTE["border"],
            stroke_size=1.0, parent_children=parent_children,
        )
        # Animated fill bar (update width live via Orion_SetElementWidthPct(layer, f"{bar_id}_FILL", pct))
        self._new_layer(
            f"{bar_id}_FILL", 0.0, 62.0, max(0.0, min(100.0, fill_pct)), 38.0,
            fill_rgba, (0, 0, 0, 0), stroke_size=0.0, parent_children=ch,
        )
        self.add_label(f"{bar_id}_LBL", label_text, 25.0, 14.0, 13.0, PALETTE["muted"], parent_children=ch)
        self.add_label(f"{bar_id}_VAL", value_text, 80.0, 14.0, 14.0, PALETTE["white"], parent_children=ch)
        return ch

    def add_action_button(
        self,
        btn_id: str,
        label_text: str,
        x: float, y: float, w: float, h: float,
        stroke_rgba: tuple[float, float, float, float] = PALETTE["amber"],
        bg_rgba: tuple[float, float, float, float] = (0.07, 0.09, 0.12, 0.94),
        parent_children: Optional[ET.Element] = None,
        screen_bounds: Optional[tuple[float, float, float, float]] = None,
        corner_radius: float = 6.0,
    ) -> Hitbox:
        # Authentic Hello Games RefinerPage button vertical gradient (#12171F -> #172136)
        _, ch = self._new_layer(
            btn_id, x, y, w, h, bg_rgba, stroke_rgba, stroke_size=1.5,
            highlight_bg=PALETTE["btn_hover"], corner_radius=corner_radius,
            grad_rgba=(0.09, 0.13, 0.21, 0.96), grad_mode="Vertical",
            slow_cursor_on_hover=True, parent_children=parent_children,
        )
        self.add_label(f"{btn_id}_TXT", label_text, 50.0, 50.0, 15.0, PALETTE["white"], parent_children=ch, v_align="Middle", font_index=1)
        if screen_bounds is not None:
            px, py, pw, ph = screen_bounds
            hb = Hitbox(btn_id, px + pw * (x / 100.0), py + ph * (y / 100.0), pw * (w / 100.0), ph * (h / 100.0))
        else:
            hb = Hitbox(btn_id, x, y, w, h)
        self.hitboxes[btn_id] = hb
        return hb

    def add_tab_strip(
        self,
        tabs: list[tuple[str, str]],
        x: float, y: float, w: float, h: float,
        active_index: int = 0,
        parent_children: Optional[ET.Element] = None,
        screen_bounds: Optional[tuple[float, float, float, float]] = None,
    ) -> list[Hitbox]:
        n = max(1, len(tabs))
        gap = 1.0
        tw = (w - gap * (n - 1)) / n
        out: list[Hitbox] = []
        for idx, (tid, tlabel) in enumerate(tabs):
            tx = x + idx * (tw + gap)
            is_act = idx == active_index
            hb = self.add_action_button(
                tid, tlabel, tx, y, tw, h,
                stroke_rgba=PALETTE["cyan"] if is_act else PALETTE["border"],
                bg_rgba=(0.12, 0.24, 0.36, 0.95) if is_act else PALETTE["btn_bg"],
                parent_children=parent_children,
                screen_bounds=screen_bounds,
            )
            out.append(hb)
        # Animated Hello Games sliding active-tab indicator bar (driven at 60 FPS by OrionCore tween engine)
        act_x = x + active_index * (tw + gap)
        self._new_layer(
            "TAB_ACTIVE_BAR", act_x, y + h + 0.45, tw, 0.85,
            PALETTE["cyan"], (1.0, 1.0, 1.0, 0.65), stroke_size=0.0,
            drop_shadow=False, corner_radius=2.0, parent_children=parent_children,
        )
        return out

    def add_slot_grid(
        self,
        prefix: str,
        cols: int,
        rows: int,
        x: float, y: float, slot_w: float, slot_h: float,
        gap_x: float = 1.2, gap_y: float = 2.0,
        parent_children: Optional[ET.Element] = None,
        screen_bounds: Optional[tuple[float, float, float, float]] = None,
    ) -> list[Hitbox]:
        boxes: list[Hitbox] = []
        for r in range(rows):
            for c in range(cols):
                sid = f"{prefix}_{r}_{c}"
                sx = x + c * (slot_w + gap_x)
                sy = y + r * (slot_h + gap_y)
                hb = self.add_action_button(
                    sid, "", sx, sy, slot_w, slot_h,
                    stroke_rgba=(1.0, 1.0, 1.0, 0.75),
                    bg_rgba=PALETTE["slot_bg"],
                    parent_children=parent_children,
                    screen_bounds=screen_bounds,
                )
                boxes.append(hb)
        return boxes

    def add_official_cursor(self) -> None:
        # Exact Hello Games circular white cursor (concentric ring + center dot, clean & constant like vanilla NMS)
        self.ui.add_graphic("CURSOR_RING", "TEXTURES/UI/FRONTEND/COMPONENTS/CURSOR.OUTEREMPTY.DDS", 50.0, 50.0, 2.2, 3.91, (0.95, 0.95, 0.95, 0.92))
        self.ui.add_graphic("CURSOR_CENTER", "TEXTURES/UI/FRONTEND/COMPONENTS/CURSOR.CENTER.DDS", 50.0, 50.0, 2.2, 3.91, (1.0, 1.0, 1.0, 0.98))

    def build(self, mxml_out: Path, mbin_out_dir: Path) -> Path:
        return self.ui.write_and_compile(mxml_out, mbin_out_dir)


def build_platform_showcase_ui(out_dir: Path) -> tuple[Path, Path]:
    """Build a multi-tab, progress-bar, slot-grid showcase UI proving OrionUI v2 end-to-end."""
    scr = OrionScreenBuilder("ORION_SHOWCASE", hidden_by_default=False)
    scr.add_backdrop(alpha=0.45)

    win_bounds = (15.0, 12.0, 70.0, 74.0)
    win = scr.add_panel("MAIN_WIN", *win_bounds, accent_rgba=PALETTE["cyan"])
    scr.add_label("HDR_TITLE", "ORION PLATFORM v3  —  CENTRAL DE CONTROLE", 32.0, 4.0, 22.0, PALETTE["white"], parent_children=win)
    scr.add_status_badge("BADGE_PWR", "REDE ONLINE  +420 kP", 76.0, 3.5, 20.0, 5.5, PALETTE["green"], parent_children=win)

    scr.add_tab_strip(
        [("TAB_ENV", "AMBIENTE"), ("TAB_PROJ", "PROJETOS"), ("TAB_ENT", "CONSTRUCTS")],
        x=3.0, y=12.0, w=56.0, h=6.5, active_index=0, parent_children=win, screen_bounds=win_bounds,
    )

    # Left telemetry progress bars
    scr.add_progress_bar("BAR_TEMP", "TEMPERATURA", "24.5 C", 3.0, 23.0, 44.0, 11.0, fill_pct=62.0, fill_rgba=PALETTE["amber"], parent_children=win)
    scr.add_progress_bar("BAR_TOX", "TOXICIDADE", "18.0%", 3.0, 37.0, 44.0, 11.0, fill_pct=18.0, fill_rgba=PALETTE["green"], parent_children=win)
    scr.add_progress_bar("BAR_WEA", "ESTABILIDADE CLIMATICA", "84.0%", 3.0, 51.0, 44.0, 11.0, fill_pct=84.0, fill_rgba=PALETTE["cyan"], parent_children=win)
    scr.add_progress_bar("BAR_PRJ", "PROJETO: PURIFICACAO", "71.5%", 3.0, 65.0, 44.0, 11.0, fill_pct=71.5, fill_rgba=PALETTE["coral"], parent_children=win)

    # Right slot grid + action buttons
    scr.add_label("LBL_SLOTS", "RECURSOS E MODULOS", 73.0, 23.0, 15.0, PALETTE["muted"], parent_children=win)
    scr.add_slot_grid("SLOT", cols=4, rows=2, x=52.0, y=28.0, slot_w=10.0, slot_h=15.0, parent_children=win, screen_bounds=win_bounds)

    scr.add_action_button("BTN_START", "INICIAR PROJETO", 52.0, 66.0, 21.0, 10.0, stroke_rgba=PALETTE["green"], parent_children=win, screen_bounds=win_bounds)
    scr.add_action_button("BTN_PAUSE", "PAUSAR", 75.0, 66.0, 21.0, 10.0, stroke_rgba=PALETTE["amber"], parent_children=win, screen_bounds=win_bounds)

    scr.add_label("FTR_HINT", "OrionUI v2  |  Compilacao Nativa .MXML -> .MBIN  |  [ESC] Fechar", 50.0, 88.0, 13.0, PALETTE["muted"], parent_children=win)
    scr.add_official_cursor()

    mxml_path = out_dir / "mxml" / "ORION_SHOWCASE.MXML"
    mbin_path = scr.build(mxml_path, out_dir / "mbin")
    return mxml_path, mbin_path

