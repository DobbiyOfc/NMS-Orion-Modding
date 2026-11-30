-- Orion NLM SDK — Modular Interactive UI & Cursor Framework (`@orion/screen` v2.0)
-- Drop-in strict type definitions for VS Code Luau LSP.

export type PaletteMap = {
    glass_bg: number,
    card_bg: number,
    slot_bg: number,
    btn_bg: number,
    btn_hover: number,
    amber: number,
    cyan: number,
    green: number,
    coral: number,
    magenta: number,
    white: number,
    muted: number,
    border: number,
    bar_track: number,
}

export type CursorStyle = "nms_ring" | "crosshair" | "os_arrow" | "hidden"

export type CursorFrame = {
    x: number,       -- smoothed screen X % (0..100)
    y: number,       -- smoothed screen Y % (0..100)
    px: number,      -- smoothed pixel X
    py: number,      -- smoothed pixel Y
    rawX: number,    -- raw OS screen X %
    rawY: number,    -- raw OS screen Y %
    leftDown: boolean,
    rightDown: boolean,
    leftClicked: boolean,
    rightClicked: boolean,
    captured: boolean,
}

export type CursorController = {
    style: CursorStyle,
    capture: (self: CursorController) -> (),
    release: (self: CursorController) -> (),
    isCaptured: (self: CursorController) -> boolean,
    setStyle: (self: CursorController, style: CursorStyle) -> (),
    poll: (self: CursorController, vw: number, vh: number, isHovering: boolean?) -> CursorFrame,
    draw: (self: CursorController, frame: CursorFrame, isHovering: boolean?, isPressed: boolean?) -> (),
}

export type ScreenOptions = {
    visible: boolean?,
    interactive: boolean?,
    cursorStyle: CursorStyle?,
    playAudio: boolean?,
}

export type ScreenObject = {
    id: string,
    visible: boolean,
    interactive: boolean,
    cursor: CursorController,
    hoveredId: string?,
    addPanel: (self: ScreenObject, id: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> string,
    addLabel: (self: ScreenObject, id: string, text: string, x: number, y: number, opts: { [string]: any }?) -> string,
    addStatusBadge: (self: ScreenObject, id: string, text: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> string,
    addProgressBar: (self: ScreenObject, id: string, label: string, valueText: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> string,
    addActionButton: (self: ScreenObject, id: string, label: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> string,
    addSlider: (self: ScreenObject, id: string, label: string, min: number, max: number, value: number, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> string,
    addToggle: (self: ScreenObject, id: string, label: string, value: boolean, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> string,
    addTabStrip: (self: ScreenObject, tabs: { { id: string, label: string } }, x: number, y: number, w: number, h: number, opts: { [string]: any }?) -> (),
    addSlotGrid: (self: ScreenObject, prefix: string, cols: number, rows: number, x: number, y: number, slotW: number, slotH: number, opts: { [string]: any }?) -> (),
    setText: (self: ScreenObject, id: string, text: string) -> (),
    setBadge: (self: ScreenObject, id: string, text: string, color: number?) -> (),
    setBar: (self: ScreenObject, id: string, fillPct: number, valueText: string?, fillColor: number?) -> (),
    setSliderValue: (self: ScreenObject, id: string, value: number, valueText: string?) -> (),
    setToggleValue: (self: ScreenObject, id: string, value: boolean) -> (),
    setColor: (self: ScreenObject, id: string, color: number) -> (),
    setElementVisible: (self: ScreenObject, id: string, visible: boolean) -> (),
    setVisible: (self: ScreenObject, visible: boolean) -> (),
    render: (self: ScreenObject) -> (),
}

export type NativeRect = { x: number, y: number, w: number, h: number }

export type NativeLayout = {
    mbin: string,
    hitboxes: { [string]: NativeRect },
    sliders: { [string]: NativeRect }?,
}

export type NativeSliderOpts = {
    min: number,
    max: number,
    step: number?,
    value: number?,
    format: ((val: number) -> string)?,
    onChange: ((val: number) -> ())?,
}

export type NativeScreenObject = {
    layer: string,
    visible: boolean,
    ready: boolean,
    setVisible: (self: NativeScreenObject, visible: boolean) -> (),
    setText: (self: NativeScreenObject, elemId: string, text: string) -> (),
    setElementVisible: (self: NativeScreenObject, elemId: string, visible: boolean) -> (),
    setElementWidth: (self: NativeScreenObject, elemId: string, wPct: number) -> (),
    setSliderValue: (self: NativeScreenObject, sliderId: string, val: number, labelText: string?) -> (),
    onClick: (self: NativeScreenObject, btnId: string, cb: () -> ()) -> (),
    onSlider: (self: NativeScreenObject, sliderId: string, opts: NativeSliderOpts) -> (),
    step: (self: NativeScreenObject) -> (),
}

export type OrionScreenModule = {
    PALETTE: PaletteMap,
    Cursor: {
        new: (opts: { style: CursorStyle?, hoverDamping: number?, normalDamping: number? }?) -> CursorController,
    },
    new: (id: string, opts: ScreenOptions?) -> ScreenObject,
    native: (layerName: string, layout: NativeLayout, opts: { captureMouse: boolean? }?) -> NativeScreenObject,
}

return {} :: OrionScreenModule
