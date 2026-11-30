--!strict
-- OrionScreen v2.0 — Modular Interactive UI & Cursor Framework (@orion/screen)
-- Zero Python, zero .MBIN required. Works natively in any Orion NLM mod!
--
-- Features:
--   1. Modular `OrionScreen.Cursor` controller (unlocks mouse from 3D camera, freezes camera/multitool,
--      applies Hello Games SlowCursorOnHover magnetic dampening, renders circular NMS cursor).
--   2. Interactive Widgets: clickable `addActionButton`, draggable `addSlider`, `addToggle`, `addTabStrip`.
--   3. 100% backward-compatible with HUD-only screens (`interactive = false` by default).

local orion = require("@orion/v1")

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
    x: number,
    y: number,
    px: number,
    py: number,
    rawX: number,
    rawY: number,
    leftDown: boolean,
    rightDown: boolean,
    leftClicked: boolean,
    rightClicked: boolean,
    captured: boolean,
}

export type CursorController = {
    style: CursorStyle,
    hoverDamping: number,
    normalDamping: number,
    smoothX: number,
    smoothY: number,
    initialized: boolean,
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

export type WidgetNode = {
    id: string,
    kind: "panel" | "label" | "badge" | "bar" | "button" | "slider" | "toggle",
    x: number,
    y: number,
    w: number,
    h: number,
    parentId: string?,
    visible: boolean,
    bgColor: number?,
    hoverBgColor: number?,
    borderColor: number?,
    accentColor: number?,
    textColor: number?,
    fillColor: number?,
    text: string?,
    subText: string?,
    fillPct: number?,
    borderPx: number?,
    -- Interactive widget state
    onClick: (() -> ())?,
    onChange: ((val: any) -> ())?,
    minVal: number?,
    maxVal: number?,
    stepVal: number?,
    numValue: number?,
    boolValue: boolean?,
    formatFn: ((val: number) -> string)?,
}

export type ScreenObject = {
    id: string,
    visible: boolean,
    interactive: boolean,
    playAudio: boolean,
    cursor: CursorController,
    hoveredId: string?,
    draggingId: string?,
    widgets: { WidgetNode },
    byId: { [string]: WidgetNode },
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

-- Official Hello Games RGBA8888 Color Palette
local PALETTE: PaletteMap = {
    glass_bg  = 0x0A121CE0,
    card_bg   = 0x0F1724EB,
    slot_bg   = 0x2E3D57C7,
    btn_bg    = 0x242E3DEB,
    btn_hover = 0x2B5E8AF2,
    amber     = 0xEEC924FF,
    cyan      = 0x38C7EBFF,
    green     = 0x3DE073FF,
    coral     = 0xF55738FF,
    magenta   = 0xE040FBFF,
    white     = 0xFFFFFFFF,
    muted     = 0xC7D6E6BF,
    border    = 0xFFFFFF48,
    bar_track = 0x1A293DFF,
}

local function rgbaWithAlpha(rgba: number, alphaByte: number): number
    local rgb = math.floor(rgba / 256) * 256
    return rgb + math.clamp(math.floor(alphaByte), 0, 255)
end

local function drawBorder(x: number, y: number, w: number, h: number, thickness: number, rgba: number)
    if thickness <= 0 or (rgba % 256) == 0 then
        return
    end
    orion.overlay.drawRect(x, y, w, thickness, rgba)
    orion.overlay.drawRect(x, y + h - thickness, w, thickness, rgba)
    orion.overlay.drawRect(x, y, thickness, h, rgba)
    orion.overlay.drawRect(x + w - thickness, y, thickness, h, rgba)
end

local function drawCircleRing(cx: number, cy: number, radius: number, thickness: number, rgba: number)
    -- Crisp 16-segment approximated ring using small overlay rects (GPU-fast, resolution-independent)
    local segs = 16
    local step = (math.pi * 2.0) / segs
    local halfT = math.max(1, math.floor(thickness * 0.5))
    for i = 0, segs - 1 do
        local a = i * step
        local px = math.floor(cx + math.cos(a) * radius) - halfT
        local py = math.floor(cy + math.sin(a) * radius) - halfT
        orion.overlay.drawRect(px, py, thickness, thickness, rgba)
    end
end

-- =============================================================================
-- MODULAR CURSOR CONTROLLER (`OrionScreen.Cursor`)
-- Reusable standalone by any mod or automatically managed by `OrionScreen.new`
-- =============================================================================
local CursorMT = {}
CursorMT.__index = CursorMT

function CursorMT:capture()
    if orion.cursor then
        orion.cursor.setUseOSCursor(self.style == "os_arrow")
        orion.cursor.setCaptured(true)
    end
    self.initialized = false
end

function CursorMT:release()
    if orion.cursor then
        orion.cursor.setCaptured(false)
    end
    self.initialized = false
end

function CursorMT:isCaptured(): boolean
    if orion.cursor then
        return orion.cursor.isCaptured()
    end
    return false
end

function CursorMT:setStyle(style: CursorStyle)
    self.style = style
    if orion.cursor and orion.cursor.isCaptured() then
        orion.cursor.setUseOSCursor(style == "os_arrow")
    end
end

function CursorMT:poll(vw: number, vh: number, isHovering: boolean?): CursorFrame
    if not orion.cursor then
        return {
            x = 50, y = 50, px = vw * 0.5, py = vh * 0.5,
            rawX = 50, rawY = 50,
            leftDown = false, rightDown = false,
            leftClicked = false, rightClicked = false,
            captured = false,
        }
    end
    local st = orion.cursor.getState()
    local rx = math.clamp(st.x or 50, 0, 100)
    local ry = math.clamp(st.y or 50, 0, 100)

    if not self.initialized then
        self.smoothX = rx
        self.smoothY = ry
        self.initialized = true
    else
        -- Hello Games SlowCursorOnHover magnetic feel
        local alpha = if isHovering then self.hoverDamping else self.normalDamping
        self.smoothX = self.smoothX + (rx - self.smoothX) * alpha
        self.smoothY = self.smoothY + (ry - self.smoothY) * alpha
    end

    return {
        x = self.smoothX,
        y = self.smoothY,
        px = (self.smoothX / 100.0) * vw,
        py = (self.smoothY / 100.0) * vh,
        rawX = rx,
        rawY = ry,
        leftDown = st.leftDown == true,
        rightDown = st.rightDown == true,
        leftClicked = (st.leftClicks or 0) > 0,
        rightClicked = (st.rightClicks or 0) > 0,
        captured = st.captured == true,
    }
end

function CursorMT:draw(frame: CursorFrame, isHovering: boolean?, isPressed: boolean?)
    if self.style == "hidden" or self.style == "os_arrow" then
        return
    end
    local cx = math.floor(frame.px)
    local cy = math.floor(frame.py)

    if self.style == "crosshair" then
        local col = if isPressed then PALETTE.amber elseif isHovering then PALETTE.cyan else PALETTE.white
        orion.overlay.drawRect(cx - 10, cy - 1, 21, 2, col)
        orion.overlay.drawRect(cx - 1, cy - 10, 2, 21, col)
        return
    end

    -- Default "nms_ring": Official Hello Games concentric circular reticle
    local outerRadius = if isPressed then 10 elseif isHovering then 15 else 13
    local ringCol = if isPressed then PALETTE.amber elseif isHovering then PALETTE.cyan else 0xFFFFFFEA
    local shadowCol = 0x050A10B0
    -- Soft dark halo for visibility on bright snowy/white planets
    drawCircleRing(cx, cy, outerRadius + 1, 4, shadowCol)
    drawCircleRing(cx, cy, outerRadius, 3, ringCol)
    -- Crisp inner center dot
    orion.overlay.drawRect(cx - 3, cy - 3, 6, 6, shadowCol)
    orion.overlay.drawRect(cx - 2, cy - 2, 4, 4, PALETTE.white)
end

local CursorFactory = {}
function CursorFactory.new(opts: { style: CursorStyle?, hoverDamping: number?, normalDamping: number? }?): CursorController
    local o = opts or {}
    local self = setmetatable({
        style = o.style or "nms_ring",
        hoverDamping = o.hoverDamping or 0.45,
        normalDamping = o.normalDamping or 0.90,
        smoothX = 50.0,
        smoothY = 50.0,
        initialized = false,
    }, CursorMT)
    return (self :: any) :: CursorController
end

-- =============================================================================
-- DECLARATIVE INTERACTIVE SCREEN (`OrionScreen`)
-- =============================================================================
local ScreenMT = {}
ScreenMT.__index = ScreenMT

local function addWidget(self: ScreenObject, node: WidgetNode): string
    table.insert(self.widgets, node)
    self.byId[node.id] = node
    return node.id
end

local function playUiSfx(self: ScreenObject, eventName: string)
    if self.playAudio and orion.capabilities.has("audio.nativeSfx") then
        orion.audio.playNativeSFX(eventName)
    end
end

function ScreenMT:addPanel(id: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?): string
    local o = opts or {}
    return addWidget(self, {
        id = id,
        kind = "panel",
        x = x, y = y, w = w, h = h,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        bgColor = o.bg or PALETTE.glass_bg,
        borderColor = o.border or PALETTE.border,
        accentColor = o.accent,
        borderPx = o.borderPx or 1,
    })
end

function ScreenMT:addLabel(id: string, text: string, x: number, y: number, opts: { [string]: any }?): string
    local o = opts or {}
    return addWidget(self, {
        id = id,
        kind = "label",
        x = x, y = y, w = 0, h = 0,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        text = text,
        textColor = o.color or PALETTE.white,
    })
end

function ScreenMT:addStatusBadge(id: string, text: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?): string
    local o = opts or {}
    local col = o.color or PALETTE.green
    return addWidget(self, {
        id = id,
        kind = "badge",
        x = x, y = y, w = w, h = h,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        text = text,
        textColor = col,
        borderColor = col,
        bgColor = o.bg or rgbaWithAlpha(col, 48),
        borderPx = 1,
    })
end

function ScreenMT:addProgressBar(id: string, label: string, valueText: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?): string
    local o = opts or {}
    return addWidget(self, {
        id = id,
        kind = "bar",
        x = x, y = y, w = w, h = h,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        text = label,
        subText = valueText,
        fillPct = o.fillPct or 0,
        fillColor = o.color or PALETTE.cyan,
        bgColor = o.bg or PALETTE.bar_track,
        borderColor = o.border or PALETTE.border,
        textColor = o.textColor or PALETTE.white,
        borderPx = 1,
    })
end

function ScreenMT:addActionButton(id: string, label: string, x: number, y: number, w: number, h: number, opts: { [string]: any }?): string
    local o = opts or {}
    return addWidget(self, {
        id = id,
        kind = "button",
        x = x, y = y, w = w, h = h,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        text = label,
        bgColor = o.bg or PALETTE.btn_bg,
        hoverBgColor = o.hoverBg or PALETTE.btn_hover,
        borderColor = o.border or PALETTE.amber,
        textColor = o.color or PALETTE.white,
        borderPx = o.borderPx or 1,
        onClick = o.onClick,
    })
end

function ScreenMT:addSlider(id: string, label: string, minVal: number, maxVal: number, value: number, x: number, y: number, w: number, h: number, opts: { [string]: any }?): string
    local o = opts or {}
    local clamped = math.clamp(value, minVal, maxVal)
    local pct = ((clamped - minVal) / math.max(maxVal - minVal, 1e-5)) * 100.0
    local fmt = o.format
    local valText = if fmt then fmt(clamped) else string.format("%.2f", clamped)
    return addWidget(self, {
        id = id,
        kind = "slider",
        x = x, y = y, w = w, h = h,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        text = label,
        subText = valText,
        fillPct = pct,
        fillColor = o.color or PALETTE.cyan,
        bgColor = o.bg or PALETTE.bar_track,
        hoverBgColor = o.hoverBg or 0x1F3550FF,
        borderColor = o.border or PALETTE.border,
        textColor = o.textColor or PALETTE.white,
        borderPx = 1,
        minVal = minVal,
        maxVal = maxVal,
        stepVal = o.step or 0.01,
        numValue = clamped,
        formatFn = fmt,
        onChange = o.onChange,
    })
end

function ScreenMT:addToggle(id: string, label: string, value: boolean, x: number, y: number, w: number, h: number, opts: { [string]: any }?): string
    local o = opts or {}
    return addWidget(self, {
        id = id,
        kind = "toggle",
        x = x, y = y, w = w, h = h,
        parentId = o.parent,
        visible = if o.visible ~= nil then o.visible else true,
        text = label,
        boolValue = value,
        bgColor = o.bg or PALETTE.btn_bg,
        hoverBgColor = o.hoverBg or PALETTE.btn_hover,
        borderColor = o.border or PALETTE.border,
        textColor = o.color or PALETTE.white,
        fillColor = o.activeColor or PALETTE.green,
        borderPx = 1,
        onChange = o.onChange,
    })
end

function ScreenMT:addTabStrip(tabs: { { id: string, label: string } }, x: number, y: number, w: number, h: number, opts: { [string]: any }?)
    local o = opts or {}
    local activeIdx: number = o.activeIndex or 1
    local count = math.max(1, #tabs)
    local gap = 1.0
    local tw = (w - gap * (count - 1)) / count
    local onSelect = o.onSelect
    for i, tab in ipairs(tabs) do
        local isAct = (i == activeIdx)
        self:addActionButton(tab.id, tab.label, x + (i - 1) * (tw + gap), y, tw, h, {
            parent = o.parent,
            border = if isAct then PALETTE.cyan else PALETTE.border,
            bg = if isAct then 0x1E3D5CF2 else PALETTE.btn_bg,
            onClick = if onSelect then function() onSelect(tab.id, i) end else nil,
        })
    end
end

function ScreenMT:addSlotGrid(prefix: string, cols: number, rows: number, x: number, y: number, slotW: number, slotH: number, opts: { [string]: any }?)
    local o = opts or {}
    local gapX = o.gapX or 1.2
    local gapY = o.gapY or 2.0
    for r = 0, rows - 1 do
        for c = 0, cols - 1 do
            local sid = prefix .. "_" .. tostring(r) .. "_" .. tostring(c)
            self:addActionButton(sid, "", x + c * (slotW + gapX), y + r * (slotH + gapY), slotW, slotH, {
                parent = o.parent,
                bg = PALETTE.slot_bg,
                border = PALETTE.border,
            })
        end
    end
end

function ScreenMT:setText(id: string, text: string)
    local node = self.byId[id]
    if node then node.text = text end
end

function ScreenMT:setBadge(id: string, text: string, color: number?)
    local node = self.byId[id]
    if node then
        node.text = text
        if color then
            node.textColor = color
            node.borderColor = color
            node.bgColor = rgbaWithAlpha(color, 52)
        end
    end
end

function ScreenMT:setBar(id: string, fillPct: number, valueText: string?, fillColor: number?)
    local node = self.byId[id]
    if node then
        node.fillPct = math.clamp(fillPct, 0, 100)
        if valueText ~= nil then node.subText = valueText end
        if fillColor ~= nil then node.fillColor = fillColor end
    end
end

function ScreenMT:setSliderValue(id: string, value: number, valueText: string?)
    local node = self.byId[id]
    if node then
        local mn = node.minVal or 0.0
        local mx = node.maxVal or 1.0
        local clamped = math.clamp(value, mn, mx)
        node.numValue = clamped
        node.fillPct = ((clamped - mn) / math.max(mx - mn, 1e-5)) * 100.0
        if valueText ~= nil then
            node.subText = valueText
        elseif node.formatFn then
            node.subText = node.formatFn(clamped)
        else
            node.subText = string.format("%.2f", clamped)
        end
    end
end

function ScreenMT:setToggleValue(id: string, value: boolean)
    local node = self.byId[id]
    if node then node.boolValue = value end
end

function ScreenMT:setColor(id: string, color: number)
    local node = self.byId[id]
    if node then
        if node.kind == "panel" then
            node.accentColor = color
        elseif node.kind == "bar" or node.kind == "slider" then
            node.fillColor = color
        else
            node.textColor = color
        end
    end
end

function ScreenMT:setElementVisible(id: string, visible: boolean)
    local node = self.byId[id]
    if node then node.visible = visible end
end

function ScreenMT:setVisible(visible: boolean)
    if self.visible == visible then
        return
    end
    self.visible = visible
    self.draggingId = nil
    self.hoveredId = nil
    if self.interactive then
        if visible then
            self.cursor:capture()
        else
            self.cursor:release()
        end
    end
    if not visible and orion.capabilities.has("ui.overlay") then
        orion.overlay.setVisible(false)
    end
end

function ScreenMT:render()
    if not orion.capabilities.has("ui.overlay") then
        return
    end
    local diag = orion.game.getDiagnostics()
    if not self.visible or not diag.inWorld then
        if self.interactive and self.cursor:isCaptured() then
            self.cursor:release()
        end
        orion.overlay.setVisible(false)
        return
    end

    local vw = if diag.width and diag.width > 320 then diag.width else 1920
    local vh = if diag.height and diag.height > 200 then diag.height else 1080

    -- 1. Compute absolute pixel rectangles for every widget (supports nested parent panels)
    local rects: { [string]: { x: number, y: number, w: number, h: number, vis: boolean } } = {}

    local function resolveRect(node: WidgetNode): (number, number, number, number, boolean)
        local cached = rects[node.id]
        if cached then
            return cached.x, cached.y, cached.w, cached.h, cached.vis
        end
        local px, py, pw, ph, pvis = 0, 0, vw, vh, true
        if node.parentId then
            local parent = self.byId[node.parentId]
            if parent then
                px, py, pw, ph, pvis = resolveRect(parent)
            end
        end
        local ax = math.floor(px + pw * (node.x / 100.0))
        local ay = math.floor(py + ph * (node.y / 100.0))
        local aw = math.floor(pw * (node.w / 100.0))
        local ah = math.floor(ph * (node.h / 100.0))
        local avis = pvis and node.visible
        rects[node.id] = { x = ax, y = ay, w = aw, h = ah, vis = avis }
        return ax, ay, aw, ah, avis
    end

    for _, node in ipairs(self.widgets) do
        resolveRect(node)
    end

    -- 2. Poll modular cursor & process hover / clicks / slider drags if interactive
    local cursorFrame: CursorFrame? = nil
    local prevHovered = self.hoveredId
    local newHovered: string? = nil

    if self.interactive then
        local cf = self.cursor:poll(vw, vh, prevHovered ~= nil)
        cursorFrame = cf

        -- Hit-test interactive widgets (topmost wins -> reverse order)
        for i = #self.widgets, 1, -1 do
            local node = self.widgets[i]
            if node.kind == "button" or node.kind == "slider" or node.kind == "toggle" then
                local r = rects[node.id]
                if r and r.vis and cf.px >= r.x and cf.px <= r.x + r.w and cf.py >= r.y and cf.py <= r.y + r.h then
                    newHovered = node.id
                    break
                end
            end
        end

        if newHovered ~= prevHovered then
            self.hoveredId = newHovered
            if newHovered ~= nil then
                playUiSfx(self, "FE_HOVER")
            end
        end

        -- Release slider drag when LMB is released
        if not cf.leftDown then
            self.draggingId = nil
        end

        -- Handle left-click start
        if cf.leftClicked and newHovered then
            local target = self.byId[newHovered]
            if target then
                if target.kind == "button" and target.onClick then
                    playUiSfx(self, "FE_CLICK")
                    target.onClick()
                elseif target.kind == "toggle" then
                    playUiSfx(self, "FE_CLICK")
                    local nextBool = not (target.boolValue == true)
                    target.boolValue = nextBool
                    if target.onChange then
                        target.onChange(nextBool)
                    end
                elseif target.kind == "slider" then
                    playUiSfx(self, "FE_CLICK")
                    self.draggingId = target.id
                end
            end
        end

        -- Handle live slider scrubbing while dragging
        if self.draggingId and cf.leftDown then
            local sNode = self.byId[self.draggingId]
            local sr = rects[self.draggingId]
            if sNode and sr and sr.w > 8 then
                local trackX = sr.x + 4
                local trackW = math.max(1, sr.w - 8)
                local frac = math.clamp((cf.px - trackX) / trackW, 0.0, 1.0)
                local mn = sNode.minVal or 0.0
                local mx = sNode.maxVal or 1.0
                local st = sNode.stepVal or 0.01
                local rawVal = mn + frac * (mx - mn)
                local snapped = mn + math.floor(((rawVal - mn) / st) + 0.5) * st
                snapped = math.clamp(snapped, mn, mx)
                snapped = math.floor(snapped * 1000.0 + 0.5) / 1000.0
                if sNode.numValue ~= snapped then
                    self:setSliderValue(sNode.id, snapped)
                    if sNode.onChange then
                        sNode.onChange(snapped)
                    end
                end
            end
        end
    end

    -- 3. Draw all widgets via Vulkan overlay
    orion.overlay.setVisible(true)
    orion.overlay.beginFrame()

    for _, node in ipairs(self.widgets) do
        local r = rects[node.id]
        if not r or not r.vis then
            continue
        end
        local x, y, w, h = r.x, r.y, r.w, r.h
        local isHov = (self.hoveredId == node.id) or (self.draggingId == node.id)

        if node.kind == "panel" then
            if node.bgColor then
                orion.overlay.drawRect(x, y, w, h, node.bgColor)
            end
            if node.borderColor then
                drawBorder(x, y, w, h, node.borderPx or 1, node.borderColor)
            end
            if node.accentColor then
                orion.overlay.drawRect(x, y, w, 3, node.accentColor)
                orion.overlay.drawRect(x, y, 4, h, node.accentColor)
            end
        elseif node.kind == "label" then
            if node.text and node.text ~= "" then
                orion.overlay.drawText(x, y, node.textColor or PALETTE.white, node.text)
            end
        elseif node.kind == "badge" then
            if node.bgColor then
                orion.overlay.drawRect(x, y, w, h, node.bgColor)
            end
            if node.borderColor then
                drawBorder(x, y, w, h, node.borderPx or 1, node.borderColor)
            end
            if node.text and node.text ~= "" then
                local ty = y + math.max(2, math.floor((h - 16) * 0.5))
                orion.overlay.drawText(x + 8, ty, node.textColor or PALETTE.white, node.text)
            end
        elseif node.kind == "bar" or node.kind == "slider" then
            local trackBg = if isHov and node.hoverBgColor then node.hoverBgColor else (node.bgColor or PALETTE.bar_track)
            orion.overlay.drawRect(x, y, w, h, trackBg)
            local bCol = if isHov then PALETTE.cyan else (node.borderColor or PALETTE.border)
            drawBorder(x, y, w, h, if isHov then 2 else 1, bCol)

            local barTop = y + math.floor(h * 0.58)
            local barH = math.max(6, h - (barTop - y) - 3)
            local innerW = math.max(0, w - 8)
            local pct = math.clamp(node.fillPct or 0, 0, 100) / 100.0
            local fillW = math.floor(innerW * pct)
            orion.overlay.drawRect(x + 4, barTop, innerW, barH, 0x0C1522FF)
            if fillW > 0 then
                orion.overlay.drawRect(x + 4, barTop, fillW, barH, node.fillColor or PALETTE.cyan)
            end
            -- Slider thumb indicator for draggable sliders
            if node.kind == "slider" then
                local thumbX = math.clamp(x + 4 + fillW - 3, x + 2, x + w - 8)
                orion.overlay.drawRect(thumbX, barTop - 2, 6, barH + 4, if isHov then PALETTE.white else PALETTE.amber)
            end
            if node.text and node.text ~= "" then
                orion.overlay.drawText(x + 6, y + 4, if isHov then PALETTE.white else PALETTE.muted, node.text)
            end
            if node.subText and node.subText ~= "" then
                local valX = x + math.max(8, w - (#node.subText * 9) - 10)
                orion.overlay.drawText(valX, y + 4, node.textColor or PALETTE.white, node.subText)
            end
        elseif node.kind == "button" then
            local bg = if isHov then (node.hoverBgColor or PALETTE.btn_hover) else (node.bgColor or PALETTE.btn_bg)
            local bc = if isHov then PALETTE.cyan else (node.borderColor or PALETTE.border)
            orion.overlay.drawRect(x, y, w, h, bg)
            drawBorder(x, y, w, h, if isHov then 2 else (node.borderPx or 1), bc)
            if node.text and node.text ~= "" then
                local ty = y + math.max(2, math.floor((h - 16) * 0.5))
                orion.overlay.drawText(x + 10, ty, if isHov then PALETTE.white else (node.textColor or PALETTE.white), node.text)
            end
        elseif node.kind == "toggle" then
            local bg = if isHov then (node.hoverBgColor or PALETTE.btn_hover) else (node.bgColor or PALETTE.btn_bg)
            local bc = if isHov then PALETTE.cyan else (node.borderColor or PALETTE.border)
            orion.overlay.drawRect(x, y, w, h, bg)
            drawBorder(x, y, w, h, if isHov then 2 else 1, bc)
            if node.text and node.text ~= "" then
                local ty = y + math.max(2, math.floor((h - 16) * 0.5))
                orion.overlay.drawText(x + 10, ty, node.textColor or PALETTE.white, node.text)
            end
            local isOn = node.boolValue == true
            local pillW = 54
            local pillH = math.max(16, h - 10)
            local pillX = x + w - pillW - 8
            local pillY = y + math.floor((h - pillH) * 0.5)
            orion.overlay.drawRect(pillX, pillY, pillW, pillH, if isOn then (node.fillColor or PALETTE.green) else 0x1A2636FF)
            drawBorder(pillX, pillY, pillW, pillH, 1, if isOn then PALETTE.white else PALETTE.border)
            orion.overlay.drawText(pillX + 12, pillY + math.max(1, math.floor((pillH - 14) * 0.5)), PALETTE.white, if isOn then "ON" else "OFF")
        end
    end

    -- 4. Draw modular cursor strictly on top of all UI panels
    if self.interactive and cursorFrame then
        self.cursor:draw(cursorFrame, self.hoveredId ~= nil or self.draggingId ~= nil, cursorFrame.leftDown)
    end

    orion.overlay.endFrame()
end

-- =============================================================================
-- 1:1 NATIVE HELLO GAMES NGUI CONTROLLER (`OrionScreen.native`)
-- Renders using real NMS cGcNGuiLayer + official CURSOR.OUTEREMPTY.DDS / CURSOR.CENTER.DDS
-- Supports clickable buttons + real-time mouse-draggable native sliders!
-- =============================================================================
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

type NativeSliderBinding = {
    id: string,
    rect: NativeRect,
    min: number,
    max: number,
    step: number,
    value: number,
    format: ((val: number) -> string)?,
    onChange: ((val: number) -> ())?,
}

export type NativeScreenObject = {
    layer: string,
    layout: NativeLayout,
    visible: boolean,
    ready: boolean,
    draggingId: string?,
    sliders: { [string]: NativeSliderBinding },
    setVisible: (self: NativeScreenObject, visible: boolean) -> (),
    setText: (self: NativeScreenObject, elemId: string, text: string) -> (),
    setElementVisible: (self: NativeScreenObject, elemId: string, visible: boolean) -> (),
    setElementWidth: (self: NativeScreenObject, elemId: string, wPct: number) -> (),
    setSliderValue: (self: NativeScreenObject, sliderId: string, val: number, labelText: string?) -> (),
    onClick: (self: NativeScreenObject, btnId: string, cb: () -> ()) -> (),
    onSlider: (self: NativeScreenObject, sliderId: string, opts: NativeSliderOpts) -> (),
    step: (self: NativeScreenObject) -> (),
}

local NativeMT = {}
NativeMT.__index = NativeMT

function NativeMT:setVisible(visible: boolean)
    self.visible = visible
    self.draggingId = nil
    if self.ready then
        orion.ui.setVisible(self.layer, visible)
    end
end

function NativeMT:setText(elemId: string, text: string)
    if self.ready then
        orion.ui.setText(self.layer, elemId, text)
    end
end

function NativeMT:setElementVisible(elemId: string, visible: boolean)
    if self.ready then
        orion.ui.setElementVisible(self.layer, elemId, visible)
    end
end

function NativeMT:setElementWidth(elemId: string, wPct: number)
    if self.ready then
        orion.ui.setElementWidth(self.layer, elemId, wPct)
    end
end

function NativeMT:setSliderValue(sliderId: string, val: number, labelText: string?)
    local sb = self.sliders[sliderId]
    local mn = if sb then sb.min else 0.0
    local mx = if sb then sb.max else 1.0
    local clamped = math.clamp(val, mn, mx)
    if sb then
        sb.value = clamped
    end
    local pct = ((clamped - mn) / math.max(mx - mn, 1e-5)) * 95.0
    if self.ready then
        orion.ui.setElementWidth(self.layer, sliderId .. "_F", math.clamp(pct, 0.0, 95.0))
        local txt = if labelText ~= nil then labelText
            elseif sb and sb.format then sb.format(clamped)
            else string.format("%.2f", clamped)
        orion.ui.setText(self.layer, sliderId .. "_V", txt)
    end
end

function NativeMT:onClick(btnId: string, cb: () -> ())
    if not self.ready then return end
    local rect = self.layout.hitboxes[btnId]
    if rect then
        orion.ui.bindButton(self.layer, btnId, rect, function(_clicks: number)
            if self.visible then
                cb()
            end
        end)
    end
end

function NativeMT:onSlider(sliderId: string, opts: NativeSliderOpts)
    local slidersTbl = self.layout.sliders or self.layout.hitboxes
    local rect = slidersTbl[sliderId]
    if not rect then return end
    local binding: NativeSliderBinding = {
        id = sliderId,
        rect = rect,
        min = opts.min,
        max = opts.max,
        step = opts.step or 0.01,
        value = opts.value or opts.min,
        format = opts.format,
        onChange = opts.onChange,
    }
    self.sliders[sliderId] = binding
    -- Register hitbox with native NGUI so Hello Games SlowCursorOnHover + FE_HOVER/FE_CLICK work automatically!
    if self.ready then
        orion.ui.bindButton(self.layer, sliderId, rect, function(_clicks: number)
            if self.visible then
                self.draggingId = sliderId
            end
        end)
    end
    self:setSliderValue(sliderId, binding.value)
end

function NativeMT:step()
    if not self.visible or not self.ready or not orion.cursor then
        self.draggingId = nil
        return
    end
    local st = orion.cursor.getState()
    local clicked = (st.leftClicks or 0) > 0
    if not st.leftDown and not clicked then
        self.draggingId = nil
        return
    end

    -- Start dragging / scrubbing if mouse clicked or held over any slider
    if not self.draggingId then
        for sid, sb in pairs(self.sliders) do
            local r = sb.rect
            if st.x >= r.x and st.x <= r.x + r.w and st.y >= r.y and st.y <= r.y + r.h then
                self.draggingId = sid
                break
            end
        end
    end

    if self.draggingId then
        local sb = self.sliders[self.draggingId]
        if sb and sb.rect.w > 0.5 then
            local pad = sb.rect.w * 0.025
            local frac = math.clamp((st.x - (sb.rect.x + pad)) / math.max(sb.rect.w - pad * 2.0, 0.1), 0.0, 1.0)
            local raw = sb.min + frac * (sb.max - sb.min)
            local snapped = sb.min + math.floor(((raw - sb.min) / sb.step) + 0.5) * sb.step
            snapped = math.clamp(snapped, sb.min, sb.max)
            snapped = math.floor(snapped * 1000.0 + 0.5) / 1000.0
            if snapped ~= sb.value then
                self:setSliderValue(sb.id, snapped)
                if sb.onChange then
                    sb.onChange(snapped)
                end
            end
        end
        if not st.leftDown then
            self.draggingId = nil
        end
    end
end

local OrionScreen = {
    PALETTE = PALETTE,
    Cursor = CursorFactory,
}

function OrionScreen.native(layerName: string, layout: NativeLayout, opts: { captureMouse: boolean? }?): NativeScreenObject
    local o = opts or {}
    local cap = if o.captureMouse ~= nil then o.captureMouse else true
    local ready = false
    if orion.capabilities.has("ui.nativeLayers") then
        ready = orion.ui.registerLayer(layerName, layout.mbin, { captureMouse = cap })
        if ready then
            orion.ui.setVisible(layerName, false)
        end
    end
    local self = setmetatable({
        layer = layerName,
        layout = layout,
        visible = false,
        ready = ready,
        draggingId = nil,
        sliders = {},
    }, NativeMT)
    return (self :: any) :: NativeScreenObject
end

function OrionScreen.new(id: string, opts: ScreenOptions?): ScreenObject
    local o = opts or {}
    local isInteractive = if o.interactive ~= nil then o.interactive else false
    local self = setmetatable({
        id = id,
        visible = if o.visible ~= nil then o.visible else false,
        interactive = isInteractive,
        playAudio = if o.playAudio ~= nil then o.playAudio else true,
        cursor = CursorFactory.new({ style = o.cursorStyle or "nms_ring" }),
        hoveredId = nil,
        draggingId = nil,
        widgets = {},
        byId = {},
    }, ScreenMT)
    if self.visible and self.interactive then
        self.cursor:capture()
    end
    return (self :: any) :: ScreenObject
end

return OrionScreen
