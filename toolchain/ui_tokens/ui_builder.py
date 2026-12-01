"""Programmatic Native NMS UI Builder (OrionMBIN / NGui).

Clones schema-exact cGcNGuiLayerData and GcNGuiTextData templates for
clean serialization via OrionMBIN.
"""

from __future__ import annotations

import copy
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from toolchain.ui_tokens.config import ORION_ROOT

ROOT = ORION_ROOT
TEMPLATE_MXML = Path(__file__).resolve().parent / "templates" / "hudnotification.MXML"

_MINIMAL_NGUI_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<Data template="cGcNGuiLayerData">
  <Property name="Element Data" value="GcNGuiElementData">
    <Property name="ID" value="ROOT" />
    <Property name="Is Hidden" value="false" />
    <Property name="IgnoreInput" value="false" />
    <Property name="Layout" value="GcNGuiLayoutData">
      <Property name="Position X" value="0.000000" />
      <Property name="Position Y" value="0.000000" />
      <Property name="Width" value="100.000000" />
      <Property name="Height" value="100.000000" />
      <Property name="Anchor" value="GcVAlign" />
    </Property>
  </Property>
  <Property name="Style" value="GcNGuiStyleData">
    <Property name="Default" value="GcNGuiStyle" >
      <Property name="Background Colour" value="Colour">
        <Property name="R" value="0.000000" />
        <Property name="G" value="0.000000" />
        <Property name="B" value="0.000000" />
        <Property name="A" value="0.000000" />
      </Property>
    </Property>
  </Property>
  <Property name="Children">
    <Property name="Children" value="GcNGuiLayerData">
      <Property name="GcNGuiLayerData" value="GcNGuiLayerData">
        <Property name="Element Data" value="GcNGuiElementData">
          <Property name="ID" value="LAYER_PROTO" />
          <Property name="Is Hidden" value="false" />
          <Property name="IgnoreInput" value="false" />
          <Property name="Layout" value="GcNGuiLayoutData">
            <Property name="Position X" value="0.000000" />
            <Property name="Position Y" value="0.000000" />
            <Property name="Width" value="50.000000" />
            <Property name="Height" value="50.000000" />
          </Property>
        </Property>
        <Property name="Children" />
      </Property>
    </Property>
    <Property name="Children" value="GcNGuiTextData">
      <Property name="GcNGuiTextData" value="GcNGuiTextData">
        <Property name="Element Data" value="GcNGuiElementData">
          <Property name="ID" value="TEXT_PROTO" />
          <Property name="Is Hidden" value="false" />
          <Property name="IgnoreInput" value="false" />
          <Property name="Layout" value="GcNGuiLayoutData">
            <Property name="Position X" value="0.000000" />
            <Property name="Position Y" value="0.000000" />
            <Property name="Width" value="50.000000" />
            <Property name="Height" value="10.000000" />
          </Property>
        </Property>
        <Property name="Text" value="" />
      </Property>
    </Property>
    <Property name="Children" value="GcNGuiGraphicData">
      <Property name="GcNGuiGraphicData" value="GcNGuiGraphicData">
        <Property name="Element Data" value="GcNGuiElementData">
          <Property name="ID" value="GRAPHIC_PROTO" />
          <Property name="Is Hidden" value="false" />
          <Property name="IgnoreInput" value="false" />
          <Property name="Layout" value="GcNGuiLayoutData">
            <Property name="Position X" value="0.000000" />
            <Property name="Position Y" value="0.000000" />
            <Property name="Width" value="50.000000" />
            <Property name="Height" value="50.000000" />
          </Property>
        </Property>
      </Property>
    </Property>
  </Property>
</Data>
"""


def _set_prop(elem: ET.Element, name: str, value: str) -> None:
    for p in elem.findall("Property"):
        if p.attrib.get("name") == name:
            p.attrib["value"] = value
            return


def _get_prop(elem: ET.Element, name: str) -> Optional[ET.Element]:
    for p in elem.findall("Property"):
        if p.attrib.get("name") == name:
            return p
    return None


def _set_rgba(color_prop: Optional[ET.Element], r: float, g: float, b: float, a: float) -> None:
    if color_prop is None:
        return
    _set_prop(color_prop, "R", f"{r:.6f}")
    _set_prop(color_prop, "G", f"{g:.6f}")
    _set_prop(color_prop, "B", f"{b:.6f}")
    _set_prop(color_prop, "A", f"{a:.6f}")


class NativeUIBuilder:
    """Builds 100% native NMS cGcNGuiLayerData MXMLs and compiles them to .MBIN."""

    def __init__(self, template_mxml: Optional[Path] = None):
        if template_mxml is not None and template_mxml.exists():
            src_root = ET.parse(template_mxml).getroot()
        elif TEMPLATE_MXML.exists():
            src_root = ET.parse(TEMPLATE_MXML).getroot()
        else:
            src_root = ET.fromstring(_MINIMAL_NGUI_TEMPLATE)

        # Extract clean prototype for root layer, child layer, and child text
        self._root_proto = copy.deepcopy(src_root)
        children_prop = _get_prop(self._root_proto, "Children")
        if children_prop is not None:
            children_prop.clear()
            children_prop.attrib["name"] = "Children"

        self._layer_child_proto = None
        self._text_child_proto = None
        self._graphic_child_proto = None
        for node in src_root.iter("Property"):
            if node.attrib.get("name") == "Children":
                val = node.attrib.get("value")
                if val == "GcNGuiLayerData" and self._layer_child_proto is None:
                    self._layer_child_proto = copy.deepcopy(node)
                    inner = self._layer_child_proto.find("Property")
                    if inner is not None:
                        ch = _get_prop(inner, "Children")
                        if ch is not None:
                            ch.clear()
                            ch.attrib["name"] = "Children"
                elif val == "GcNGuiTextData" and self._text_child_proto is None:
                    self._text_child_proto = copy.deepcopy(node)
                elif val == "GcNGuiGraphicData" and self._graphic_child_proto is None:
                    self._graphic_child_proto = copy.deepcopy(node)
            if self._layer_child_proto is not None and self._text_child_proto is not None and self._graphic_child_proto is not None:
                break

        if self._layer_child_proto is None or self._text_child_proto is None:
            raise RuntimeError(f"Could not extract prototypes from {template_mxml}")

        self.root = copy.deepcopy(self._root_proto)

    @staticmethod
    def _configure_element(
        container: ET.Element,
        elem_id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        hidden: bool = False,
        h_align: str = "Center",
        v_align: str = "Top",
    ) -> None:
        ed = _get_prop(container, "Element Data")
        if ed is None:
            return
        _set_prop(ed, "ID", elem_id)
        _set_prop(ed, "Is Hidden", "true" if hidden else "false")
        _set_prop(ed, "IgnoreInput", "false")
        lay = _get_prop(ed, "Layout")
        if lay is not None:
            _set_prop(lay, "Position X", f"{x:.6f}")
            _set_prop(lay, "Position Y", f"{y:.6f}")
            _set_prop(lay, "Width", f"{w:.6f}")
            _set_prop(lay, "Height", f"{h:.6f}")
            _set_prop(lay, "Width Percentage", "true")
            _set_prop(lay, "Height Percentage", "true")
            _set_prop(lay, "Anchor", "true")
            _set_prop(lay, "AnchorPercent", "true")
            al = _get_prop(lay, "Align")
            if al is not None:
                _set_prop(al, "Horizontal", h_align)
                _set_prop(al, "Vertical", v_align)

    @staticmethod
    def _configure_graphic_style(
        container: ET.Element,
        bg_rgba: tuple[float, float, float, float],
        stroke_rgba: tuple[float, float, float, float],
        stroke_size: float = 2.0,
        drop_shadow: bool = True,
        highlight_bg: Optional[tuple[float, float, float, float]] = None,
        corner_radius: float = 0.0,
        grad_rgba: Optional[tuple[float, float, float, float]] = None,
        grad_mode: str = "None",
    ) -> None:
        style = _get_prop(container, "Style")
        if style is None:
            return
        for state_name in ("Default", "Highlight", "Active"):
            st = _get_prop(style, state_name)
            if st is None:
                continue
            rgba = highlight_bg if (state_name == "Highlight" and highlight_bg is not None) else bg_rgba
            _set_rgba(_get_prop(st, "Colour"), *rgba)
            _set_rgba(_get_prop(st, "Stroke Colour"), *stroke_rgba)
            _set_prop(st, "Stroke Size", f"{stroke_size:.6f}")
            _set_prop(st, "Corner Radius", f"{corner_radius:.6f}")
            _set_prop(st, "Solid Colour", "true")
            _set_prop(st, "Has Drop Shadow", "true" if drop_shadow else "false")
            _set_prop(st, "Shape", "Rectangle")
            if grad_rgba is not None and grad_mode != "None":
                _set_rgba(_get_prop(st, "Gradient Colour"), *grad_rgba)
                _set_prop(st, "Gradient", grad_mode)
                _set_prop(st, "Gradient Start Offset", "0.000000")
                _set_prop(st, "Gradient End Offset", "0.000000")
                _set_prop(st, "Gradient Offset Percent", "false")

    def configure_root(
        self,
        elem_id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        bg_rgba: tuple[float, float, float, float],
        stroke_rgba: tuple[float, float, float, float],
        hidden: bool = True,
        h_align: str = "Center",
        v_align: str = "Top",
    ) -> None:
        self._configure_element(self.root, elem_id, x, y, w, h, hidden=hidden, h_align=h_align, v_align=v_align)
        self._configure_graphic_style(self.root, bg_rgba, stroke_rgba, stroke_size=2.0, drop_shadow=True)
        _set_prop(self.root, "DataFilename", "")

    def add_text(
        self,
        elem_id: str,
        text: str,
        x: float,
        y: float,
        w: float,
        h: float,
        font_height: float,
        rgba: tuple[float, float, float, float],
        parent_children: Optional[ET.Element] = None,
        v_align: str = "Top",
        font_index: int = 0,
    ) -> ET.Element:
        node = copy.deepcopy(self._text_child_proto)
        inner = node.find("Property")
        assert inner is not None
        self._configure_element(inner, elem_id, x, y, w, h, hidden=False, h_align="Center", v_align=v_align)
        # If w == 0, use Hello Games' native unclipped auto-width single-line text mode (Width Percentage = false)
        if w == 0.0:
            ed = _get_prop(inner, "Element Data")
            lay = _get_prop(ed, "Layout") if ed is not None else None
            if lay is not None:
                _set_prop(lay, "Width Percentage", "false")
                _set_prop(lay, "Height Percentage", "false")
        _set_prop(inner, "Text", text)
        _set_prop(inner, "Special", "false")
        style = _get_prop(inner, "Style")
        if style is not None:
            for st_name in ("Default", "Highlight", "Active"):
                st = _get_prop(style, st_name)
                if st is None:
                    continue
                _set_rgba(_get_prop(st, "Colour"), *rgba)
                _set_prop(st, "Font Height", f"{font_height:.6f}")
                _set_prop(st, "Font Index", str(int(font_index)))
                _set_prop(st, "Has Drop Shadow", "true")
                _set_prop(st, "Has Outline", "false")
                _set_prop(st, "Is Paragraph", "false")
                _set_prop(st, "Auto Adjust Height", "false")
                _set_prop(st, "Auto Adjust Font Height", "false")
                al = _get_prop(st, "Align")
                if al is not None:
                    _set_prop(al, "Horizontal", "Center")
                    _set_prop(al, "Vertical", v_align)
        target = parent_children if parent_children is not None else _get_prop(self.root, "Children")
        assert target is not None
        target.append(node)
        return node

    def add_graphic(
        self,
        elem_id: str,
        image_path: str,
        x: float,
        y: float,
        w: float,
        h: float,
        tint_rgba: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
    ) -> ET.Element:
        assert self._graphic_child_proto is not None
        node = copy.deepcopy(self._graphic_child_proto)
        inner = node.find("Property")
        assert inner is not None
        self._configure_element(inner, elem_id, x, y, w, h, hidden=False, h_align="Center", v_align="Middle")
        _set_prop(inner, "Image", image_path)
        style = _get_prop(inner, "Style")
        if style is not None:
            for st_name in ("Default", "Highlight", "Active"):
                st = _get_prop(style, st_name)
                if st is None:
                    continue
                _set_rgba(_get_prop(st, "Colour"), *tint_rgba)
                _set_rgba(_get_prop(st, "Icon Colour"), *tint_rgba)
                _set_prop(st, "Solid Colour", "false")
                _set_prop(st, "Stroke Size", "0.000000")
        root_children = _get_prop(self.root, "Children")
        assert root_children is not None
        root_children.append(node)
        return node

    def add_button(
        self,
        btn_id: str,
        label_id: str,
        label_text: str,
        x: float,
        y: float,
        w: float,
        h: float,
        bg_rgba: tuple[float, float, float, float],
        hover_rgba: tuple[float, float, float, float],
        stroke_rgba: tuple[float, float, float, float],
    ) -> ET.Element:
        node = copy.deepcopy(self._layer_child_proto)
        inner = node.find("Property")
        assert inner is not None
        self._configure_element(inner, btn_id, x, y, w, h, hidden=False)
        self._configure_graphic_style(inner, bg_rgba, stroke_rgba, stroke_size=1.5, drop_shadow=False, highlight_bg=hover_rgba)
        _set_prop(inner, "DataFilename", "")
        btn_children = _get_prop(inner, "Children")
        self.add_text(
            label_id,
            label_text,
            50.0,
            50.0,
            95.0,
            90.0,
            18.0,
            (1.0, 1.0, 1.0, 1.0),
            parent_children=btn_children,
            v_align="Middle",
        )
        root_children = _get_prop(self.root, "Children")
        assert root_children is not None
        root_children.append(node)
        return node

    def write_and_compile(self, mxml_out: Path, mbin_out_dir: Path) -> Path:
        mxml_out.parent.mkdir(parents=True, exist_ok=True)
        mbin_out_dir.mkdir(parents=True, exist_ok=True)
        ET.indent(self.root, space="\t")
        tree = ET.ElementTree(self.root)
        tree.write(mxml_out, encoding="utf-8", xml_declaration=True)

        from toolchain.mbin import SchemaRegistry, from_mxml, write_mbin

        reg = SchemaRegistry.load_or_extract()
        doc = from_mxml(mxml_out.read_text(encoding="utf-8"), reg)
        out_mbin = mbin_out_dir / mxml_out.with_suffix(".MBIN").name
        return write_mbin(doc, out_mbin, reg)


def build_nanite_terminal() -> Path:
    ui = NativeUIBuilder()
    # Full-screen transparent root aligned Top-Left (0, 0) so 0..100% maps 1:1 to screen!
    ui.configure_root(
        "NANITE_ROOT",
        x=0.0,
        y=0.0,
        w=100.0,
        h=100.0,
        bg_rgba=(0.0, 0.0, 0.0, 0.0),
        stroke_rgba=(0.0, 0.0, 0.0, 0.0),
        hidden=True,
        h_align="Left",
        v_align="Top",
    )
    # Turn off Solid Colour and Drop Shadow on transparent full-screen root
    root_style = _get_prop(ui.root, "Style")
    if root_style is not None:
        for st_name in ("Default", "Highlight", "Active"):
            st = _get_prop(root_style, st_name)
            if st is not None:
                _set_prop(st, "Solid Colour", "false")
                _set_prop(st, "Has Drop Shadow", "false")
                _set_prop(st, "Stroke Size", "0.000000")

    # Main Hello Games modal card (exact palette from popup_build.MXML + actionbutton.MXML + hudnotification.MXML)
    card_node = copy.deepcopy(ui._layer_child_proto)
    card = card_node.find("Property")
    assert card is not None
    ui._configure_element(card, "PANEL_CARD", 50.0, 6.5, 24.0, 15.0, hidden=False)
    ui._configure_graphic_style(card, (0.0, 0.0, 0.0, 0.85), (1.0, 1.0, 1.0, 0.28), stroke_size=1.0, drop_shadow=True)
    _set_prop(card, "DataFilename", "")
    card_ch = _get_prop(card, "Children")
    assert card_ch is not None

    # Helper to append graphic/button into card_ch
    def add_card_graphic(eid, img, x, y, w, h, rgba):
        gnode = copy.deepcopy(ui._graphic_child_proto)
        gin = gnode.find("Property")
        ui._configure_element(gin, eid, x, y, w, h, hidden=False, h_align="Center", v_align="Middle")
        _set_prop(gin, "Image", img)
        st_wrap = _get_prop(gin, "Style")
        for sn in ("Default", "Highlight", "Active"):
            st = _get_prop(st_wrap, sn)
            if st is not None:
                _set_rgba(_get_prop(st, "Colour"), *rgba)
                _set_rgba(_get_prop(st, "Icon Colour"), *rgba)
                _set_prop(st, "Solid Colour", "false")
                _set_prop(st, "Stroke Size", "0.000000")
        card_ch.append(gnode)

    # Top Hello Games amber accent strip
    top_node = copy.deepcopy(ui._layer_child_proto)
    top_in = top_node.find("Property")
    ui._configure_element(top_in, "TOP_BAR", 50.0, 0.0, 100.0, 2.5, hidden=False)
    ui._configure_graphic_style(top_in, (0.9333, 0.7882, 0.1412, 1.0), (0.9333, 0.7882, 0.1412, 0.0), stroke_size=0.0, drop_shadow=False)
    _set_prop(top_in, "DataFilename", "")
    card_ch.append(top_node)

    # Official Hello Games HUD icon badge stack with the REAL Nanite currency icon!
    add_card_graphic("ICON_GLOW", "TEXTURES/UI/HUD/ICONGLOW.DDS", 11.0, 30.0, 14.0, 36.0, (0.9333, 0.7882, 0.1412, 0.45))
    add_card_graphic("ICON_BG", "TEXTURES/UI/HUD/ICONCIRCLEBG.DDS", 11.0, 30.0, 11.0, 28.0, (0.08, 0.10, 0.12, 0.92))
    add_card_graphic("ICON_FG", "TEXTURES/UI/FRONTEND/ICONS/CURRENCY.NANITES.DDS", 11.0, 30.0, 8.0, 20.0, (1.0, 1.0, 1.0, 1.0))

    ui.add_text("TITLE", "TERMINAL DE NANITOS   [L]", 55.0, 10.0, 0.0, 0.0, 15.0, (1.0, 1.0, 1.0, 0.88), parent_children=card_ch)
    ui.add_text("NANITE_VAL", "NANITOS: 0", 55.0, 29.0, 0.0, 0.0, 26.0, (0.9333, 0.7882, 0.1412, 1.0), parent_children=card_ch)

    # Official #333333 action button inside card
    btn_node = copy.deepcopy(ui._layer_child_proto)
    btn_in = btn_node.find("Property")
    ui._configure_element(btn_in, "BTN_NANITES", 50.0, 57.0, 88.0, 24.0, hidden=False)
    ui._configure_graphic_style(
        btn_in,
        (0.20, 0.20, 0.20, 0.90),
        (0.9333, 0.7882, 0.1412, 0.90),
        stroke_size=1.5,
        drop_shadow=False,
        highlight_bg=(0.2431, 0.5765, 0.9529, 0.95),
    )
    _set_prop(btn_in, "DataFilename", "")
    ui.add_text("BTN_LABEL", "+ 1.000 NANITOS   [CLIQUE / ENTER]", 50.0, 50.0, 0.0, 0.0, 16.0, (1.0, 1.0, 1.0, 1.0), parent_children=_get_prop(btn_in, "Children"), v_align="Middle")
    card_ch.append(btn_node)

    ui.add_text("STATUS_TXT", "Clique ou pressione [ENTER]  |  [L] fechar", 50.0, 85.0, 0.0, 0.0, 13.0, (1.0, 1.0, 1.0, 0.65), parent_children=card_ch)

    root_ch = _get_prop(ui.root, "Children")
    assert root_ch is not None
    root_ch.append(card_node)

    # Official NMS Inventory circular cursor (CURSOR.CENTER.DDS + CURSOR.OUTEREMPTY.DDS)
    ui.add_graphic("CURSOR_CENTER", "TEXTURES/UI/FRONTEND/COMPONENTS/CURSOR.CENTER.DDS", 50.0, 50.0, 2.0, 3.55, (1.0, 1.0, 1.0, 0.90))
    ui.add_graphic("CURSOR_RING", "TEXTURES/UI/FRONTEND/COMPONENTS/CURSOR.OUTEREMPTY.DDS", 50.0, 50.0, 2.5, 4.44, (1.0, 1.0, 1.0, 0.95))

    from toolchain.ui_tokens.config import detect_nms_game_dir

    nms_dir = detect_nms_game_dir()
    if nms_dir is None:
        raise FileNotFoundError("Could not detect No Man's Sky installation directory (set NMS_GAME_DIR)")
    mxml_path = ROOT / "mods_projects" / "NaniteHud" / "mxml" / "UI" / "HUD" / "NANITE_TERMINAL.MXML"
    mbin_dir = nms_dir / "GAMEDATA" / "MODS" / "NaniteHud" / "UI" / "HUD"
    return ui.write_and_compile(mxml_path, mbin_dir)


if __name__ == "__main__":
    out = build_nanite_terminal()
    print(f"Compiled native NMS UI MBIN: {out} ({out.stat().st_size} bytes)")

