"""The Build tab's map: a 1 ft grid with zoom, pan, a mini-map, and the drawing tools.

Mouse:
  left button        use the current tool
  wheel / trackpad   zoom around the cursor
  right-drag         pan (also middle-drag, or Control-drag on macOS)
  mini-map           click or drag to move the view
"""

import math
import tkinter as tk

import numpy as np
from PIL import Image, ImageTk

from ..engine import constants as C
from ..engine.layout import label_regions
from .dialogs import warning
from .pixelart import mix
from .render import base_rgb, render_view
from .theme import STATUS

ZOOMS = [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32, 40]
PEOPLE_SPACING = math.sqrt(C.DENSITY_WARN_SQFT)   # the people brush paints 1 person per 5 sq ft

HINTS = {
    "brush": "Paintbrush: drag to draw walls.",
    "line": "Line: drag to draw a straight wall.",
    "rect": "Rectangle: drag to draw a rectangle of walls.",
    "fill": "Fill: click open floor to fill that area with wall.",
    "eraser": "Eraser: drag to erase walls, obstacles, and people.",
    "select": "Select: click an item to edit it, drag it to move. Drag on empty floor to select an area "
              "(the way to move aisles and vomitories).",
    "exit": "Exit door: click a wall on the edge of Level 1.",
    "interior": "Interior door: click a wall between two rooms.",
    "stairs": "Stairs: click on an upper level; matching stairs appear on the level below.",
    "obstacle": "Obstacle: click to place it.",
    "people_brush": "People brush: drag to paint people (1 per 5 sq ft).",
    "people_click": "Click: place one person.",
    "spread": "Even spread: click a room to spread the people count evenly in it.",
}
NAV = "   Wheel: zoom · Right-drag: pan"


def line_cells(x0, y0, x1, y1):
    """Bresenham line from (x0, y0) to (x1, y1), inclusive."""
    cells = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        cells.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return cells
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


class MapEditor:
    def __init__(self, ui, editor, canvas, holder):
        self.ui, self.ed, self.c = ui, editor, canvas
        self.theme = ui.theme
        self.s, self.ox, self.oy = 10, 0, 0
        self._fitted = False
        self._photo = None
        self._img_item = None
        self.drag = None
        self.hover = None
        self.on_cursor = None
        self.on_zoom = None
        self._acc = 0

        # mini-map, shown when the level doesn't fit in the view
        self.mini_frame = ui.theme.style(tk.Frame(holder, relief="raised", bd=2), bg="panel")
        ui.pixel(self.mini_frame, "MAP", scale=1).pack(anchor="w", padx=3, pady=(2, 1))
        self.mini = ui.canvas(self.mini_frame, width=150, height=110, bg="map_outside")
        self.mini.pack(padx=3, pady=(0, 3))
        self._mini_photo = None
        self.mini.bind("<ButtonPress-1>", self._mini_jump)
        self.mini.bind("<B1-Motion>", self._mini_jump)

        c = canvas
        c.bind("<Configure>", self._configure)
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion1)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Control-ButtonPress-1>", self._pan_start)
        for b in ("2", "3"):
            c.bind(f"<ButtonPress-{b}>", self._pan_start)
            c.bind(f"<B{b}-Motion>", self._pan_move)
            c.bind(f"<ButtonRelease-{b}>", self._pan_end)
        c.bind("<Motion>", self._hover)
        c.bind("<Leave>", self._leave)
        c.bind("<MouseWheel>", self._wheel)
        c.bind("<Button-4>", lambda e: self.zoom(e.x, e.y, 1))
        c.bind("<Button-5>", lambda e: self.zoom(e.x, e.y, -1))
        try:
            c.bind("<TouchpadScroll>", self._touchpad)
        except tk.TclError:
            pass

        editor.on("layout", self._alive(self.redraw))
        editor.on("level", self._alive(self.fit))
        editor.on("selection", self._alive(self.draw_overlay))
        editor.on("tool", self._alive(self._on_tool))
        ui.theme.listen(self._alive(self.redraw))
        self._on_tool()

    def _alive(self, fn):
        def wrapped():
            if not self.c.winfo_exists():
                return False
            fn()
            return True
        return wrapped

    # ---------------------------------------------------------------- view
    @property
    def lay(self):
        return self.ed.layout

    @property
    def lv(self):
        return self.lay.levels[self.ed.level]

    def world(self, e):
        return (e.x - self.ox) / self.s, (e.y - self.oy) / self.s

    def cell(self, e):
        wx, wy = self.world(e)
        return int(math.floor(wx)), int(math.floor(wy))

    def _configure(self, _e):
        if not self._fitted:
            self._fitted = True
            self.fit()
        else:
            self.redraw()

    def fit(self):
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        if cw < 20:
            return
        lv = self.lv
        s = ZOOMS[0]
        for z in ZOOMS:
            if lv.width * z <= cw - 24 and lv.depth * z <= ch - 24:
                s = z
        self.s = s
        self.ox = (cw - lv.width * s) // 2
        self.oy = (ch - lv.depth * s) // 2
        self.redraw()

    def zoom(self, x, y, step):
        i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - self.s))
        j = max(0, min(len(ZOOMS) - 1, i + step))
        if ZOOMS[j] == self.s:
            return
        wx, wy = (x - self.ox) / self.s, (y - self.oy) / self.s
        self.s = ZOOMS[j]
        self.ox = round(x - wx * self.s)
        self.oy = round(y - wy * self.s)
        self._clamp()
        self.redraw()

    def _clamp(self):
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        W, H = self.lv.width * self.s, self.lv.depth * self.s
        keep = 60
        self.ox = min(max(self.ox, keep - W), cw - keep)
        self.oy = min(max(self.oy, keep - H), ch - keep)

    def _wheel(self, e):
        if not e.delta:
            return
        threshold = 120 if abs(e.delta) >= 60 else 10
        self._acc += e.delta
        while abs(self._acc) >= threshold:
            step = 1 if self._acc > 0 else -1
            self._acc -= step * threshold
            self.zoom(e.x, e.y, step)

    def _touchpad(self, e):
        dy = e.delta & 0xFFFF
        if dy >= 0x8000:
            dy -= 0x10000
        self._acc += dy
        while abs(self._acc) >= 24:
            step = 1 if self._acc > 0 else -1
            self._acc -= step * 24
            self.zoom(e.x, e.y, step)

    def _pan_start(self, e):
        self.drag = {"type": "pan", "x": e.x, "y": e.y}
        self.c.configure(cursor="fleur")

    def _pan_move(self, e):
        if self.drag and self.drag["type"] == "pan":
            self.ox += e.x - self.drag["x"]
            self.oy += e.y - self.drag["y"]
            self.drag["x"], self.drag["y"] = e.x, e.y
            self._clamp()
            self.redraw()

    def _pan_end(self, _e):
        if self.drag and self.drag["type"] == "pan":
            self.drag = None
            self._set_cursor()

    def _set_cursor(self):
        self.c.configure(cursor="arrow" if self.ed.tool == "select" else "crosshair")

    def _mini_jump(self, e):
        f = getattr(self, "_mini_f", None)
        if not f:
            return
        wx = (e.x - self._mini_off[0]) / f
        wy = (e.y - self._mini_off[1]) / f
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        self.ox = round(cw / 2 - wx * self.s)
        self.oy = round(ch / 2 - wy * self.s)
        self._clamp()
        self.redraw()

    # ---------------------------------------------------------------- drawing
    def _highlight_mask(self):
        hm = None
        for pr in self.ed.highlight:
            if pr.level != self.ed.level:
                continue
            if hm is None:
                hm = np.zeros(self.lv.walls.shape, dtype=bool)
            if pr.mask is not None and pr.mask.shape == hm.shape:
                hm |= pr.mask
        return hm

    def redraw(self):
        c, p = self.c, self.theme.p
        cw, ch = c.winfo_width(), c.winfo_height()
        if cw < 20 or self.ed.level >= len(self.lay.levels):
            return
        s, lv = self.s, self.lv
        c.configure(bg=p["map_outside"])
        cx0 = max(0, int(math.floor(-self.ox / s)))
        cy0 = max(0, int(math.floor(-self.oy / s)))
        cx1 = min(lv.width, int(math.ceil((cw - self.ox) / s)))
        cy1 = min(lv.depth, int(math.ceil((ch - self.oy) / s)))
        if cx1 <= cx0 or cy1 <= cy0:
            if self._img_item:
                c.delete(self._img_item)
                self._img_item = None
        else:
            img = render_view(self.lay, self.ed.level, p, s, (cx0, cy0, cx1, cy1), self._highlight_mask())
            self._photo = ImageTk.PhotoImage(img, master=c)
            x, y = self.ox + cx0 * s, self.oy + cy0 * s
            if self._img_item is None:
                self._img_item = c.create_image(x, y, image=self._photo, anchor="nw")
            else:
                c.coords(self._img_item, x, y)
                c.itemconfigure(self._img_item, image=self._photo)
            c.tag_lower(self._img_item)
        self.draw_overlay()
        self._draw_minimap()
        if self.on_zoom:
            self.on_zoom(s)

    def _px(self, x, y):
        return self.ox + x * self.s, self.oy + y * self.s

    def _rect(self, r, **kw):
        a, b = self._px(r[0], r[1])
        c2, d = self._px(r[2], r[3])
        return self.c.create_rectangle(a, b, c2, d, tags="ov", **kw)

    def _tag(self, x, y, text, fg, bg, outline, anchor="center", font="mono_small"):
        c = self.c
        t = c.create_text(x, y, text=text, fill=fg, font=self.theme.fonts[font], anchor=anchor, tags="ov")
        bx = c.bbox(t)
        if bx:
            r = c.create_rectangle(bx[0] - 3, bx[1] - 1, bx[2] + 3, bx[3] + 1, fill=bg, outline=outline,
                                   tags="ov")
            c.tag_lower(r, t)
        return t

    def draw_overlay(self):
        c, p, s = self.c, self.theme.p, self.s
        c.delete("ov")
        if self.ed.level >= len(self.lay.levels):
            return
        lay, level, lv = self.lay, self.ed.level, self.lv
        W, H = lv.width, lv.depth
        a, b = self._px(0, 0)
        c2, d = self._px(W, H)
        c.create_rectangle(a - 1, b - 1, c2, d, outline=p["outline"], tags="ov")

        # exit signs outside the floor edge, glowing at night
        for door in lay.doors:
            if door.level == level and door.kind == "exit":
                self._exit_sign(door, W, H)

        # room labels
        for r in lay.rooms:
            if r.level == level and r.text:
                x, y = self._px(r.x + 0.5, r.y + 0.5)
                self._tag(x, y, r.text, p["text"], p["panel"], p["outline"], font="mono_bold")

        # door and stair labels
        for door in lay.doors:
            if door.level != level:
                continue
            x0, y0, x1, y1 = door.rect()
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            off = 1.0 + 12 / s
            if door.orient == "h":
                my = my - off if (door.kind == "interior" or y0 == H - 1) else my + off
            else:
                mx = mx - off if (door.kind == "interior" or x0 == W - 1) else mx + off
            fg = "#FFFFFF" if door.kind == "exit" else p["text"]
            bg = mix(p["exit"], "#000000", 0.25) if door.kind == "exit" else p["panel"]
            text = door.label + ("  BLOCKED" if door.blocked else "")
            self._tag(*self._px(mx, my), text, fg, bg, p["outline"])
        for st in lay.stairs_on(level):
            x0, y0, x1, y1 = lay.stair_rect(st)
            top = st.upper == level
            text = f"{st.label}  {'DN to L' + str(st.upper) if top else 'UP to L' + str(st.upper + 1)}"
            if st.upper == 0:
                text = f"{st.label}  (no level below)"
            self._tag(*self._px((x0 + x1) / 2, y0 - 0.6 - 8 / s), text, p["text"], p["panel"], p["outline"])

        # stadium: vomitory labels when zoomed in a little, aisle labels when zoomed in more
        if s >= 3:
            for v in lay.voms:
                if v.level == level:
                    x0, y0, x1, y1 = v.rect()
                    self._tag(*self._px((x0 + x1) / 2, (y0 + y1) / 2), v.label, "#FFFFFF", "#18181C", p["outline"])
        if s >= 6:
            for a in lay.aisles:
                if a.level == level:
                    x0, y0, x1, y1 = a.rect()
                    self._tag(*self._px((x0 + x1) / 2, (y0 + y1) / 2), a.label, p["text"], p["panel"], p["outline"])

        # highlighted problems
        for pr in self.ed.highlight:
            if pr.level == level:
                for r in pr.rects:
                    self._rect((r[0] - 0.3, r[1] - 0.3, r[2] + 0.3, r[3] + 0.3),
                               outline=STATUS["error"], width=3)

        self._draw_selection()
        self._draw_gesture()

    def _exit_sign(self, door, W, H):
        c, p, s = self.c, self.theme.p, self.s
        x0, y0, x1, y1 = door.rect()
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        gap = max(0.8, 10 / s)
        if door.orient == "h":
            my = -gap if y0 == 0 else H + gap
        else:
            mx = -gap - 1 if x0 == 0 else W + gap + 1
        x, y = self._px(mx, my)
        img = self.ui.art.text("EXIT", p["exit_text"], 2 if s >= 6 else 1)
        w, h = img.width() + 8, img.height() + 6
        if p["night"]:
            for i, t in enumerate((0.15, 0.3, 0.5)):
                g = 9 - i * 3
                c.create_rectangle(x - w / 2 - g, y - h / 2 - g, x + w / 2 + g, y + h / 2 + g,
                                   fill=mix(p["map_outside"], p["exit"], t), outline="", tags="ov")
        c.create_rectangle(x - w / 2, y - h / 2, x + w / 2, y + h / 2, fill=p["exit"],
                           outline=p["wall_lo"], tags="ov")
        c.create_image(x, y, image=img, tags="ov")

    def _sel_rect(self):
        sel = self.ed.selection
        if not sel:
            return None
        kind = sel[0]
        if kind == "door":
            d = self.ed.find("door", sel[1])
            return d.rect() if d and d.level == self.ed.level else None
        if kind == "stair":
            st = self.ed.find("stair", sel[1])
            return self.lay.stair_rect(st) if st and self.ed.level in (st.upper, st.upper - 1) else None
        if kind == "obstacle":
            o = self.ed.find("obstacle", sel[1])
            return o.rect() if o and o.level == self.ed.level else None
        if kind == "aisle":
            a = self.ed.find("aisle", sel[1])
            return a.rect() if a and a.level == self.ed.level else None
        if kind == "vom":
            v = self.ed.find("vom", sel[1])
            return v.tunnel_rect() if v and v.level == self.ed.level else None
        if kind == "region" and sel[1] == self.ed.level:
            return sel[2]
        return None

    def _draw_selection(self):
        c, p = self.c, self.theme.p
        sel = self.ed.selection
        if not sel:
            return
        if sel[0] == "person":
            i = sel[1]
            if i < len(self.lay.people) and int(self.lay.people[i, 0]) == self.ed.level:
                x, y = self._px(self.lay.people[i, 1], self.lay.people[i, 2])
                r = max(5, self.s * 0.7)
                c.create_oval(x - r, y - r, x + r, y + r, outline=p["select_bg"], width=2, tags="ov")
            return
        if sel[0] == "room" and sel[1] == self.ed.level:
            lab, _ = self.lay.room_regions(self.ed.level)
            x, y = sel[2], sel[3]
            if 0 <= y < lab.shape[0] and 0 <= x < lab.shape[1] and lab[y, x] >= 0:
                ys, xs = np.nonzero(lab == lab[y, x])
                self._rect((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1), outline=p["select_bg"], width=2)
            return
        r = self._sel_rect()
        if r is None:
            return
        self._rect(r, outline=p["select_bg"], width=2)
        a, b = self._px(r[0], r[1])
        c2, d = self._px(r[2], r[3])
        for hx, hy in ((a, b), (c2, b), (a, d), (c2, d)):
            c.create_rectangle(hx - 3, hy - 3, hx + 3, hy + 3, fill=p["select_bg"], outline=p["panel_hi"],
                               tags="ov")

    def _brush_rect(self, cx, cy, size=None):
        b = size or self.ed.brush
        x0, y0 = cx - (b - 1) // 2, cy - (b - 1) // 2
        return x0, y0, x0 + b, y0 + b

    def _draw_gesture(self):
        p = self.theme.p
        dg = self.drag
        tool = self.ed.tool
        if dg and dg["type"] in ("line", "rect"):
            (x0, y0), (x1, y1) = dg["start"], dg["end"]
            if dg["type"] == "line":
                for cx, cy in line_cells(x0, y0, x1, y1):
                    self._rect((cx, cy, cx + 1, cy + 1), fill=p["wall_hi"], outline="")
            else:
                self._rect((min(x0, x1), min(y0, y1), max(x0, x1) + 1, max(y0, y1) + 1),
                           outline=p["wall_hi"], width=max(2, self.s))
            return
        if dg and dg["type"] == "marquee":
            (x0, y0), (x1, y1) = dg["start"], dg["end"]
            self._rect((min(x0, x1), min(y0, y1), max(x0, x1) + 1, max(y0, y1) + 1),
                       outline=p["select_bg"], width=1)
            return
        if dg and dg["type"] == "move_region":
            r, (dx, dy) = dg["rect"], dg["d"]
            self._rect((r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy), outline=p["select_bg"], width=2)
            return
        if self.hover is None or (dg and dg["type"] == "pan"):
            return
        cx, cy = self.hover
        if tool in ("brush", "eraser", "people_brush"):
            color = STATUS["error"] if tool == "eraser" else p["select_bg"]
            self._rect(self._brush_rect(cx, cy), outline=color, width=1)
        elif tool in ("exit", "interior"):
            r, ok = self._door_preview(cx, cy, tool)
            if r:
                self._rect(r, outline=p["exit"] if ok else STATUS["error"], width=2)
        elif tool == "stairs":
            st = self.lay.add_stair(self.ed.level, cx, cy)
            ok = self.lay.stair_fits(st) is None
            self._rect(self.lay.stair_rect(st), outline=p["select_bg"] if ok else STATUS["error"], width=2)
        elif tool == "obstacle" and self.ed.obstacle_kind:
            ob = self._new_obstacle(cx, cy)
            ok = self.lay.obstacle_fits(ob) is None
            self._rect(ob.rect(), outline=p["select_bg"] if ok else STATUS["error"], width=2)

    def _door_preview(self, cx, cy, tool):
        kind = "exit" if tool == "exit" else "interior"
        pos, reason = self.lay.door_at(self.ed.level, cx, cy, C.DOOR_WIDTH_DEFAULT_FT, kind)
        if pos is None:
            return None, False
        x, y, orient = pos
        from ..engine.layout import Door
        probe = Door(0, self.ed.level, x, y, orient, C.DOOR_WIDTH_DEFAULT_FT, kind)
        ok = self.lay.door_fits(self.ed.level, x, y, orient, C.DOOR_WIDTH_DEFAULT_FT, kind) is None
        return probe.rect(), ok

    def _draw_minimap(self):
        lv = self.lv
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        W, H = lv.width * self.s, lv.depth * self.s
        if W <= cw and H <= ch and self.ox >= 0 and self.oy >= 0 and self.ox + W <= cw and self.oy + H <= ch:
            self.mini_frame.place_forget()
            return
        self.mini_frame.place(relx=1.0, rely=1.0, x=-10, y=-10, anchor="se")
        base = base_rgb(self.lay, self.ed.level, self.theme.p)
        mw, mh = 150, 110
        f = min(mw / lv.width, mh / lv.depth)
        size = (max(1, int(lv.width * f)), max(1, int(lv.depth * f)))
        img = Image.fromarray(base, "RGB").resize(
            size, Image.Resampling.NEAREST if f >= 1 else Image.Resampling.BOX)
        self._mini_photo = ImageTk.PhotoImage(img, master=self.mini)
        m = self.mini
        m.delete("all")
        offx, offy = (mw - size[0]) // 2, (mh - size[1]) // 2
        m.create_image(offx, offy, image=self._mini_photo, anchor="nw")
        self._mini_f, self._mini_off = f, (offx, offy)
        vx0, vy0 = -self.ox / self.s, -self.oy / self.s
        vx1, vy1 = vx0 + cw / self.s, vy0 + ch / self.s
        m.create_rectangle(offx + vx0 * f, offy + vy0 * f, offx + vx1 * f, offy + vy1 * f,
                           outline=STATUS["error"], width=2)

    # ---------------------------------------------------------------- hover
    def _hover(self, e):
        wx, wy = self.world(e)
        cell = (int(math.floor(wx)), int(math.floor(wy)))
        if self.on_cursor:
            inside = 0 <= wx < self.lv.width and 0 <= wy < self.lv.depth
            self.on_cursor(wx, wy, inside)
        if cell != self.hover:
            self.hover = cell
            if not self.drag:
                self.draw_overlay()

    def _leave(self, _e):
        self.hover = None
        if self.on_cursor:
            self.on_cursor(None, None, False)
        if not self.drag:
            self.draw_overlay()

    def _on_tool(self):
        self._set_cursor()
        self.ed.say(HINTS.get(self.ed.tool, "") + NAV)
        self.draw_overlay()

    # ---------------------------------------------------------------- mouse: tools
    def _press(self, e):
        if self.drag and self.drag["type"] == "pan":
            return
        wx, wy = self.world(e)
        cx, cy = int(math.floor(wx)), int(math.floor(wy))
        tool = self.ed.tool
        if tool in ("brush", "eraser", "people_brush"):
            self.ed.begin()
            self.drag = {"type": "stroke", "last": (cx, cy), "changed": False, "skipped": 0, "capped": False}
            if tool == "people_brush":
                self.drag["placeable"] = self.lay.placeable(self.ed.level)
            self._stroke_at(cx, cy)
            self.redraw()
        elif tool in ("line", "rect"):
            self.drag = {"type": tool, "start": (cx, cy), "end": (cx, cy)}
            self.draw_overlay()
        elif tool == "fill":
            self._fill(cx, cy)
        elif tool == "select":
            self._select_press(wx, wy, cx, cy)
        elif tool in ("exit", "interior"):
            self._place_door(cx, cy, tool)
        elif tool == "stairs":
            self._place_stairs(cx, cy)
        elif tool == "obstacle":
            self._place_obstacle(cx, cy)
        elif tool == "people_click":
            self._add_person(wx, wy)
        elif tool == "spread":
            self._spread_room(cx, cy)

    def _motion1(self, e):
        dg = self.drag
        if not dg:
            return
        if dg["type"] == "pan":
            self._pan_move(e)
            return
        self._hover(e)
        wx, wy = self.world(e)
        cx, cy = int(math.floor(wx)), int(math.floor(wy))
        if dg["type"] == "stroke":
            if (cx, cy) != dg["last"]:
                for c in line_cells(*dg["last"], cx, cy)[1:]:
                    self._stroke_at(*c)
                dg["last"] = (cx, cy)
                self.redraw()
        elif dg["type"] in ("line", "rect", "marquee"):
            dg["end"] = (cx, cy)
            self.draw_overlay()
        elif dg["type"] == "move_region":
            dg["d"] = (cx - dg["start"][0], cy - dg["start"][1])
            self.draw_overlay()
        elif dg["type"] == "move_obj":
            self._move_obj(dg, wx, wy, cx, cy)

    def _release(self, e):
        dg = self.drag
        if not dg:
            return
        if dg["type"] == "pan":
            self._pan_end(e)
            return
        self.drag = None
        t = dg["type"]
        if t == "stroke":
            self._finish_stroke(dg)
        elif t in ("line", "rect"):
            self._finish_shape(dg)
        elif t == "marquee":
            self._finish_marquee(dg)
        elif t == "move_region":
            self._finish_region_move(dg)
        elif t == "move_obj":
            self.ed.end(dg["moved"])
            if not dg["moved"]:
                self.draw_overlay()

    # ---------- strokes: walls, eraser, people brush ----------
    def _stroke_at(self, cx, cy):
        lay, level, lv, dg = self.lay, self.ed.level, self.lv, self.drag
        x0, y0, x1, y1 = self._brush_rect(cx, cy)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(lv.width, x1), min(lv.depth, y1)
        if x1 <= x0 or y1 <= y0:
            return
        tool = self.ed.tool
        if tool == "brush":
            mask = np.zeros(lv.walls.shape, dtype=bool)
            mask[y0:y1, x0:x1] = True
            before = int(lv.walls.sum())
            dg["skipped"] += lay.set_walls(level, mask, True)
            dg["changed"] |= int(lv.walls.sum()) != before
        elif tool == "eraser":
            if lv.walls[y0:y1, x0:x1].any():
                lv.walls[y0:y1, x0:x1] = False
                dg["changed"] = True
            keep = [o for o in lay.obstacles
                    if not (o.level == level and o.rect()[0] < x1 and o.rect()[2] > x0
                            and o.rect()[1] < y1 and o.rect()[3] > y0)]
            if len(keep) != len(lay.obstacles):
                lay.obstacles = keep
                dg["changed"] = True
            if len(lay.people):
                p = lay.people
                hit = (p[:, 0] == level) & (p[:, 1] >= x0) & (p[:, 1] < x1) & (p[:, 2] >= y0) & (p[:, 2] < y1)
                if hit.any():
                    lay.remove_people(~hit)
                    dg["changed"] = True
        elif tool == "people_brush":
            sp = PEOPLE_SPACING
            gx = np.arange(math.ceil((x0 - sp / 2) / sp) * sp + sp / 2, x1, sp)
            gy = np.arange(math.ceil((y0 - sp / 2) / sp) * sp + sp / 2, y1, sp)
            if not len(gx) or not len(gy):
                return
            X, Y = np.meshgrid(gx, gy)
            pts = np.column_stack([X.ravel(), Y.ravel()])
            pts = pts[(pts[:, 0] >= x0) & (pts[:, 1] >= y0)]
            ok = dg["placeable"][pts[:, 1].astype(int), pts[:, 0].astype(int)]
            pts = pts[ok]
            here = lay.people_on(level)
            if len(here) and len(pts):
                d2 = ((pts[:, None, 0] - here[None, :, 1]) ** 2 + (pts[:, None, 1] - here[None, :, 2]) ** 2)
                pts = pts[d2.min(axis=1) >= 1.0]
            if len(pts):
                added = lay.add_people(level, [tuple(q) for q in pts])
                dg["changed"] |= added > 0
                if added < len(pts):
                    dg["capped"] = True

    def _finish_stroke(self, dg):
        tool = self.ed.tool
        if tool == "eraser" and dg["changed"]:
            lost = self.lay.unsupported_doors()
            if lost:
                from .dialogs import confirm
                names = ", ".join(d.label for d in lost)

                def ok():
                    ids = {d.id for d in lost}
                    self.lay.doors = [d for d in self.lay.doors if d.id not in ids]
                    self.ed.end(True)
                    self.ed.say(f"Erased walls and removed {names}.")

                confirm(self.ui, "ERASE WALLS",
                        f"Erasing these walls also removes {names}, which sat on them. Continue?",
                        on_ok=ok, on_cancel=lambda: (self.ed.cancel(), self.ed.say("Nothing was erased.")))
                return
        self.ed.end(dg["changed"])
        if dg["skipped"]:
            self.ed.say("Walls aren't drawn over people; those cells were left open. "
                        "Erase or move the people first.", "error")
        elif dg["capped"]:
            self.ed.say(f"{self.lay.mode.title()} mode allows up to {self.lay.people_max:,} people.", "error")
        else:
            self._on_tool()

    def _finish_shape(self, dg):
        lv = self.lv
        (x0, y0), (x1, y1) = dg["start"], dg["end"]
        mask = np.zeros(lv.walls.shape, dtype=bool)
        if dg["type"] == "line":
            for cx, cy in line_cells(x0, y0, x1, y1):
                if 0 <= cx < lv.width and 0 <= cy < lv.depth:
                    mask[cy, cx] = True
        else:
            ax, bx = sorted((x0, x1))
            ay, by = sorted((y0, y1))
            for cx in range(ax, bx + 1):
                for cy in (ay, by):
                    if 0 <= cx < lv.width and 0 <= cy < lv.depth:
                        mask[cy, cx] = True
            for cy in range(ay, by + 1):
                for cx in (ax, bx):
                    if 0 <= cx < lv.width and 0 <= cy < lv.depth:
                        mask[cy, cx] = True
        if not mask.any():
            self.draw_overlay()
            return
        before = int(lv.walls.sum())
        self.ed.begin()
        skipped = self.lay.set_walls(self.ed.level, mask, True)
        self.ed.end(int(lv.walls.sum()) != before)
        if skipped:
            self.ed.say("Walls aren't drawn over people; those cells were left open.", "error")

    def _fill(self, cx, cy):
        lv = self.lv
        if not (0 <= cx < lv.width and 0 <= cy < lv.depth) or lv.walls[cy, cx]:
            self.ed.say("Fill: click open floor to fill that area with wall.", "error")
            return
        lab, _ = label_regions(~lv.walls)
        region = lab == lab[cy, cx]
        if (region & self.lay.people_cells(self.ed.level)).any():
            self.ed.say("That area has people in it. Erase or move them before filling it.", "error")
            return
        with self.ed.change():
            lv.walls[region] = True
        self.ed.say(f"Filled {int(region.sum()):,} sq ft with wall.")

    # ---------- select and move ----------
    def _hit(self, wx, wy, cx, cy):
        lay, level = self.lay, self.ed.level
        inside = lambda r: r[0] <= cx < r[2] and r[1] <= cy < r[3]
        p = lay.people
        if len(p):
            on = np.flatnonzero(p[:, 0] == level)
            if len(on):
                d2 = (p[on, 1] - wx) ** 2 + (p[on, 2] - wy) ** 2
                k = int(np.argmin(d2))
                if d2[k] <= 0.7 ** 2:
                    return ("person", int(on[k]))
        for d in lay.doors:
            if d.level == level and inside(d.rect()):
                return ("door", d.id)
        for st in lay.stairs_on(level):
            if inside(lay.stair_rect(st)):
                return ("stair", st.id)
        for v in lay.voms:
            if v.level == level and (inside(v.rect()) or inside(v.out_rect())):
                return ("vom", v.id)
        for o in reversed(lay.obstacles):
            if o.level == level and inside(o.rect()):
                return ("obstacle", o.id)
        for a in lay.aisles:
            if a.level == level and inside(a.rect()):
                return ("aisle", a.id)
        return None

    def _select_press(self, wx, wy, cx, cy):
        sel = self.ed.selection
        if sel and sel[0] == "region" and sel[1] == self.ed.level:
            r = sel[2]
            if r[0] <= cx < r[2] and r[1] <= cy < r[3]:
                self.drag = {"type": "move_region", "start": (cx, cy), "rect": r, "d": (0, 0)}
                return
        hit = self._hit(wx, wy, cx, cy)
        if hit and hit[0] in ("aisle", "vom"):
            self.ed.select(hit)              # moved only as part of an area selection
            return
        if hit:
            self.ed.select(hit)
            if hit[0] == "person":
                orig = (self.lay.people[hit[1], 1], self.lay.people[hit[1], 2])
            else:
                o = self.ed.find(hit[0], hit[1])
                orig = (o.x, o.y) if hit[0] != "door" else (o.x, o.y, o.orient)
            self.ed.begin()
            self.drag = {"type": "move_obj", "sel": hit, "start": (cx, cy), "start_w": (wx, wy),
                         "orig": orig, "moved": False}
        else:
            self.drag = {"type": "marquee", "start": (cx, cy), "end": (cx, cy)}

    def _move_obj(self, dg, wx, wy, cx, cy):
        lay, level = self.lay, self.ed.level
        kind, oid = dg["sel"]
        dx, dy = cx - dg["start"][0], cy - dg["start"][1]
        if kind == "person":
            nx = dg["orig"][0] + wx - dg["start_w"][0]
            ny = dg["orig"][1] + wy - dg["start_w"][1]
            lv = self.lv
            ix, iy = int(math.floor(nx)), int(math.floor(ny))
            if 0 <= ix < lv.width and 0 <= iy < lv.depth and lay.placeable(level)[iy, ix]:
                lay.people[oid, 1], lay.people[oid, 2] = nx, ny
                dg["moved"] = True
                self.redraw()
            return
        o = self.ed.find(kind, oid)
        if o is None:
            return
        if kind == "door":
            ox, oy, orient = dg["orig"]
            n = len(o.cells())
            ccx = ox + (n // 2 if orient == "h" else 0) + dx
            ccy = oy + (n // 2 if orient == "v" else 0) + dy
            pos, _ = lay.door_at(level, ccx, ccy, o.width, o.kind)
            if pos and (pos[0], pos[1], pos[2]) != (o.x, o.y, o.orient):
                if lay.door_fits(level, *pos, o.width, o.kind, exclude=o.id) is None:
                    o.x, o.y, o.orient = pos
                    dg["moved"] = True
                    self.redraw()
            return
        nx, ny = dg["orig"][0] + dx, dg["orig"][1] + dy
        if (nx, ny) == (o.x, o.y):
            return
        old = (o.x, o.y)
        o.x, o.y = nx, ny
        reason = lay.stair_fits(o, exclude=o.id) if kind == "stair" else lay.obstacle_fits(o)
        if reason:
            o.x, o.y = old
            self.ed.say(reason, "error")
        else:
            dg["moved"] = True
            self.redraw()

    def _finish_marquee(self, dg):
        (x0, y0), (x1, y1) = dg["start"], dg["end"]
        lv = self.lv
        if (x0, y0) == (x1, y1):
            if 0 <= x0 < lv.width and 0 <= y0 < lv.depth and not lv.walls[y0, x0]:
                self.ed.select(("room", self.ed.level, x0, y0))
            else:
                self.ed.select(None)
            return
        ax, bx = sorted((x0, x1))
        ay, by = sorted((y0, y1))
        r = (max(0, ax), max(0, ay), min(lv.width, bx + 1), min(lv.depth, by + 1))
        if r[2] > r[0] and r[3] > r[1]:
            self.ed.select(("region", self.ed.level, r))
        else:
            self.ed.select(None)

    def _finish_region_move(self, dg):
        dx, dy = dg["d"]
        if (dx, dy) == (0, 0):
            self.draw_overlay()
            return
        self.ed.begin()
        reason = self.lay.move_region(self.ed.level, dg["rect"], dx, dy)
        if reason:
            self.ed.end(False)
            self.ed.say(reason, "error")
            self.draw_overlay()
            return
        r = dg["rect"]
        self.ed.selection = ("region", self.ed.level, (r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy))
        self.ed.end(True)
        self.ed.emit("selection")

    # ---------- placing ----------
    def _place_door(self, cx, cy, tool):
        kind = "exit" if tool == "exit" else "interior"
        level = self.ed.level
        title = "CAN'T PLACE EXIT" if kind == "exit" else "CAN'T PLACE DOOR"
        if kind == "exit" and level != 0:
            warning(self.ui, title, "Exit doors can only go on Level 1's outside wall "
                                    "(the edge of the floor).")
            return
        width = C.DOOR_WIDTH_DEFAULT_FT
        pos, reason = self.lay.door_at(level, cx, cy, width, kind)
        if reason is None:
            reason = self.lay.door_fits(level, *pos, width, kind)
        if reason:
            warning(self.ui, title, reason)
            return
        with self.ed.change():
            d = self.lay.add_door(level, *pos, width=width, kind=kind)
        self.ed.select(("door", d.id))
        self.ed.say(f"Placed {d.label}. Set its width and flow rate on the right.")

    def _place_stairs(self, cx, cy):
        level = self.ed.level
        st = self.lay.add_stair(level, cx, cy)
        reason = self.lay.stair_fits(st)
        if reason:
            warning(self.ui, "CAN'T PLACE STAIRS", reason)
            return
        with self.ed.change():
            self.lay.stairs.append(st)
        self.ed.select(("stair", st.id))
        if level == 0:
            self.ed.say(f"{st.label} is on Level 1, which has no level below. Place stairs on an "
                        "upper level.", "error")
        else:
            self.ed.say(f"Placed {st.label} on Level {level + 1}; it also appears on Level {level}.")

    def _new_obstacle(self, cx, cy):
        kind = self.ed.obstacle_kind
        _cat, w, d = C.OBSTACLES[kind]
        return self.lay.add_obstacle(self.ed.level, kind, cx - (w - 1) // 2, cy - (d - 1) // 2)

    def _place_obstacle(self, cx, cy):
        if not self.ed.obstacle_kind:
            self.ed.say("Pick an obstacle from the list first.", "error")
            return
        ob = self._new_obstacle(cx, cy)
        reason = self.lay.obstacle_fits(ob)
        if reason:
            self.ed.say(reason, "error")
            return
        with self.ed.change():
            self.lay.obstacles.append(ob)
        self.ed.select(("obstacle", ob.id))

    def _add_person(self, wx, wy):
        lay, level, lv = self.lay, self.ed.level, self.lv
        cx, cy = int(math.floor(wx)), int(math.floor(wy))
        if not (0 <= cx < lv.width and 0 <= cy < lv.depth) or not lay.placeable(level)[cy, cx]:
            self.ed.say("People can't be placed in walls, obstacles, stairs, or outside the floor.", "error")
            return
        if len(lay.people) >= lay.people_max:
            self.ed.say(f"{lay.mode.title()} mode allows up to {lay.people_max:,} people.", "error")
            return
        with self.ed.change():
            lay.add_people(level, [(wx, wy)])

    def _spread_room(self, cx, cy):
        lv = self.lv
        if not (0 <= cx < lv.width and 0 <= cy < lv.depth) or lv.walls[cy, cx]:
            self.ed.say("Even spread: click inside a room.", "error")
            return
        lab, _ = self.lay.room_regions(self.ed.level)
        self.spread(lab == lab[cy, cx], "this room")

    def spread(self, region, where):
        """Spread the people count evenly over region (a mask on the current level)."""
        lay, level = self.lay, self.ed.level
        if "People count" in self.ed.field_errors:
            self.ed.say("Fix the people count first.", "error")
            return
        n = self.ed.spread_n
        mask = region & lay.placeable(level)
        if not mask.any():
            self.ed.say("There's no open floor there.", "error")
            return
        p = lay.people
        already = 0
        if len(p):
            xs = np.clip(p[:, 1].astype(int), 0, mask.shape[1] - 1)
            ys = np.clip(p[:, 2].astype(int), 0, mask.shape[0] - 1)
            already = int(((p[:, 0] == level) & region[ys, xs]).sum())
        total = len(p) - already + n
        if total > lay.people_max:
            warning(self.ui, "TOO MANY PEOPLE",
                    f"That would make {total:,} people; {lay.mode.title()} mode allows up to "
                    f"{lay.people_max:,}.")
            return
        with self.ed.change():
            lay.spread(level, mask, n)
        self.ed.say(f"Spread {n:,} people evenly over {where} ({int(mask.sum()):,} sq ft).")
