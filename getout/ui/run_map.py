"""The Run tab's map: the evacuation animated over the floor plan.

  - Zoomed in, people are small walking sprites (3 frames); zoomed out, dots.
  - Each person is colored by how long they've been waiting in a queue.
  - People on stairs are drawn moving down the stair footprint, and people in a
    vomitory moving through its tunnel.
  - Every door and stair is labeled with its current queue length (vomitories
    and aisles too, once zoomed in).
  - Above 5,000 people each dot stands for a group (shown on screen as
    "1 dot = N people"); small dots are drawn straight into the image array.
  - Emergency events are drawn under the people: planned ones before a scenario
    runs, live ones (growing fire and smoke, threats, cordons...) during it.
Mouse: wheel or trackpad zooms; drag (any button) pans; the mini-map jumps.
While an event is being placed, a left click (or drag, for areas) places it.
"""

import math
import tkinter as tk

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from ..engine.layout import group_dots
from ..engine.simulate import QUEUE, STAIR, WAIT, WALK
from ..engine.speed import DOTS_MAX, group_size
from .event_art import EventArt
from .pixelart import mix
from .render import SKIN, base_rgb, render_view, rgb
from .theme import STATUS, WAIT_COLORS

ZOOMS = [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32, 40]
WAIT_BINS = (30, 60, 120)        # seconds: <30, 30-60, 60-120, >120


def wait_index(waiting, wait_s):
    """0 = moving; 1-4 = waiting <30 s, 30-60 s, 1-2 min, >2 min."""
    idx = np.where(waiting, 1 + np.searchsorted(WAIT_BINS, wait_s, side="right"), 0)
    return np.clip(idx, 0, 4)


class RunMap:
    def __init__(self, ui, canvas, holder, controller, editor):
        self.ui, self.c, self.runs, self.ed = ui, canvas, controller, editor
        self.theme = ui.theme
        self.level = 0
        self.s, self.ox, self.oy = 10, 0, 0
        self._fitted = False
        self._static = None
        self._static_key = None
        self._photo = None
        self._item = None
        self._frame_no = 0
        self.drag = None
        self._acc = 0
        self.art = EventArt()
        self.planned = []              # events of the scenario being set up
        self.selected = None           # selected planned event id
        self.on_click = None           # on_click(level, wx, wy): a left click without dragging
        self.drag_tool = None          # drag_tool(level, wx, wy, phase): left drags place areas instead of panning
        self._press = None
        self.mini_frame = ui.theme.style(tk.Frame(holder, relief="raised", bd=2), bg="panel")
        ui.pixel(self.mini_frame, "MAP", scale=1).pack(anchor="w", padx=3, pady=(2, 1))
        self.mini = ui.canvas(self.mini_frame, width=150, height=110, bg="map_outside")
        self.mini.pack(padx=3, pady=(0, 3))
        self._mini_photo = None
        self.mini.bind("<ButtonPress-1>", self._mini_jump)
        self.mini.bind("<B1-Motion>", self._mini_jump)

        c = canvas
        c.bind("<Configure>", self._configure)
        for b in ("2", "3"):
            c.bind(f"<ButtonPress-{b}>", self._pan_start)
            c.bind(f"<B{b}-Motion>", self._pan_move)
            c.bind(f"<ButtonRelease-{b}>", lambda _e: setattr(self, "drag", None))
        c.bind("<ButtonPress-1>", self._left_press)
        c.bind("<B1-Motion>", self._left_move)
        c.bind("<ButtonRelease-1>", self._left_release)
        c.bind("<MouseWheel>", self._wheel)
        c.bind("<Button-4>", lambda e: self.zoom(e.x, e.y, 1))
        c.bind("<Button-5>", lambda e: self.zoom(e.x, e.y, -1))
        try:
            c.bind("<TouchpadScroll>", self._touchpad)
        except tk.TclError:
            pass
        c.configure(cursor="fleur")
        ui.theme.listen(lambda: self.redraw(force=True) if c.winfo_exists() else False)

    # ---------------------------------------------------------------- source
    def live(self):
        """True when the map should show the run (not the layout being edited)."""
        r = self.runs
        return r.running or (r.state == "finished" and r.version == self.ed.version and r.snap is not None)

    @property
    def lay(self):
        return self.runs.layout if self.live() else self.ed.layout

    # ---------------------------------------------------------------- view
    def _configure(self, _e):
        if not self._fitted:
            self._fitted = True
            self.fit()
        else:
            self.redraw()

    def set_level(self, i):
        self.level = i
        self.fit()

    def fit(self):
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        if cw < 20:
            return
        if self.level >= len(self.lay.levels):
            self.level = 0
        lv = self.lay.levels[self.level]
        s = ZOOMS[0]
        for z in ZOOMS:
            if lv.width * z <= cw - 24 and lv.depth * z <= ch - 24:
                s = z
        self.s = s
        self.ox = (cw - lv.width * s) // 2
        self.oy = (ch - lv.depth * s) // 2
        self.redraw(force=True)

    def center_on(self, level, x, y):
        self.level = level
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        self.s = max(self.s, 8)
        self.ox = round(cw / 2 - x * self.s)
        self.oy = round(ch / 2 - y * self.s)
        self.redraw(force=True)
        px, py = self.ox + x * self.s, self.oy + y * self.s
        r = 3 * self.s
        self.c.create_oval(px - r, py - r, px + r, py + r, outline=STATUS["error"], width=3, tags="ov")

    def zoom(self, x, y, step):
        i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - self.s))
        j = max(0, min(len(ZOOMS) - 1, i + step))
        if ZOOMS[j] == self.s:
            return
        wx, wy = (x - self.ox) / self.s, (y - self.oy) / self.s
        self.s = ZOOMS[j]
        self.ox, self.oy = round(x - wx * self.s), round(y - wy * self.s)
        self.redraw(force=True)

    def _wheel(self, e):
        if not e.delta:
            return
        th = 120 if abs(e.delta) >= 60 else 10
        self._acc += e.delta
        while abs(self._acc) >= th:
            step = 1 if self._acc > 0 else -1
            self._acc -= step * th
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

    def world(self, e):
        return (e.x - self.ox) / self.s, (e.y - self.oy) / self.s

    def _left_press(self, e):
        self._press = (e.x, e.y)
        if self.drag_tool:
            self.drag_tool(self.level, *self.world(e), "start")
        else:
            self._pan_start(e)

    def _left_move(self, e):
        if self.drag_tool:
            self.drag_tool(self.level, *self.world(e), "move")
        else:
            self._pan_move(e)

    def _left_release(self, e):
        self.drag = None
        if self.drag_tool:
            self.drag_tool(self.level, *self.world(e), "end")
            return
        if self._press and abs(e.x - self._press[0]) + abs(e.y - self._press[1]) < 5 and self.on_click:
            self.on_click(self.level, *self.world(e))

    def _pan_start(self, e):
        self.drag = (e.x, e.y)

    def _pan_move(self, e):
        if self.drag:
            self.ox += e.x - self.drag[0]
            self.oy += e.y - self.drag[1]
            self.drag = (e.x, e.y)
            self.redraw(force=True)

    def _mini_jump(self, e):
        f = getattr(self, "_mini_f", None)
        if not f:
            return
        wx, wy = (e.x - self._mini_off[0]) / f, (e.y - self._mini_off[1]) / f
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        self.ox, self.oy = round(cw / 2 - wx * self.s), round(ch / 2 - wy * self.s)
        self.redraw(force=True)

    # ---------------------------------------------------------------- drawing
    def _view(self):
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        lv = self.lay.levels[self.level]
        s = self.s
        cx0 = max(0, int(math.floor(-self.ox / s)))
        cy0 = max(0, int(math.floor(-self.oy / s)))
        cx1 = min(lv.width, int(math.ceil((cw - self.ox) / s)))
        cy1 = min(lv.depth, int(math.ceil((ch - self.oy) / s)))
        return cx0, cy0, cx1, cy1

    def redraw(self, force=False):
        c = self.c
        if c.winfo_width() < 20:
            return
        if self.level >= len(self.lay.levels):
            self.level = 0
        p = self.theme.p
        c.configure(bg=p["map_outside"])
        view = self._view()
        key = (id(self.lay), self.ed.version if not self.live() else -1, self.level, self.s, view,
               self.theme.mode)
        if force or key != self._static_key:
            if view[2] > view[0] and view[3] > view[1]:
                self._static = render_view(self.lay, self.level, p, self.s, view, show_people=False)
            else:
                self._static = None
            self._static_key = key
            self._draw_minimap(view)
        self._draw_people(view)
        self._draw_overlay()

    def _draw_people(self, view):
        c = self.c
        if self._static is None:
            if self._item:
                c.delete(self._item)
                self._item = None
            return
        img = self._static.copy()
        dr = ImageDraw.Draw(img)
        cx0, cy0, _, _ = view
        s = self.s
        self._frame_no += 1
        snap = self.runs.snap if self.live() else None
        img = self._draw_events(img, view, snap)
        dr = ImageDraw.Draw(img)
        if snap is None:
            P = self.lay.people
            if len(P) > DOTS_MAX:
                P, _w = group_dots(P, group_size(len(P)))
            on = P[:, 0] == self.level if len(P) else np.zeros(0, dtype=bool)
            xs, ys = (P[on, 1], P[on, 2]) if len(P) else (np.zeros(0), np.zeros(0))
            colors = np.zeros(len(xs), dtype=int)
            moving = np.zeros(len(xs), dtype=bool)
            ids = np.flatnonzero(on) if len(P) else np.zeros(0, dtype=int)
        else:
            st = snap["state"]
            on = (snap["lvl"] == self.level) & ((st == WAIT) | (st == WALK) | (st == QUEUE))
            xs, ys = snap["x"][on], snap["y"][on]
            colors = wait_index(st[on] == QUEUE, snap["wait"][on])
            moving = st[on] == WALK
            ids = np.flatnonzero(on)
            sx, sy, sc = self._stair_people(snap)
            if len(sx):
                xs = np.concatenate([xs, sx])
                ys = np.concatenate([ys, sy])
                colors = np.concatenate([colors, np.zeros(len(sx), dtype=int)])
                moving = np.concatenate([moving, np.ones(len(sx), dtype=bool)])
                ids = np.concatenate([ids, sc])
        pal = [rgb(col) for col in WAIT_COLORS]
        skins = [rgb(col) for col in SKIN]
        px = (xs - cx0) * s
        py = (ys - cy0) * s
        W, H = img.size
        vis = (px > -s) & (py > -s) & (px < W + s) & (py < H + s)
        if s < 6:
            # small dots: set the pixels directly (fast for thousands of dots)
            r = max(1, round(s * 0.45))
            size = 2 * r + (1 if s >= 3 else 0)
            arr = np.array(img)
            x0s = np.floor(px[vis]).astype(int) - r
            y0s = np.floor(py[vis]).astype(int) - r
            cols = np.array(pal, dtype=np.uint8)[colors[vis]]
            for oy in range(size):
                yy = y0s + oy
                for ox in range(size):
                    xx = x0s + ox
                    ok = (xx >= 0) & (yy >= 0) & (xx < W) & (yy < H)
                    arr[yy[ok], xx[ok]] = cols[ok]
            img = Image.fromarray(arr, "RGB")
        else:
            body = max(3, round(s * 0.7))
            head = max(2, body // 2)
            leg = max(1, body // 3)
            outline = (27, 27, 31) if s >= 10 else None
            f = self._frame_no // 3
            for x, y, k, mv, i in zip(px[vis].tolist(), py[vis].tolist(), colors[vis].tolist(),
                                      moving[vis].tolist(), ids[vis].tolist()):
                bx0 = round(x - body / 2)
                by0 = round(y - body / 2)
                frame = (f + i) % 3 if mv else 0
                lx = [0, -1, 1][frame]
                dr.rectangle((bx0 + lx, by0 + body, bx0 + lx + leg - 1, by0 + body + leg), fill=(40, 40, 46))
                dr.rectangle((bx0 + body - leg - lx, by0 + body, bx0 + body - 1 - lx, by0 + body + leg),
                             fill=(40, 40, 46))
                dr.rectangle((bx0, by0, bx0 + body - 1, by0 + body - 1), fill=pal[k], outline=outline)
                hx0 = round(x - head / 2)
                dr.rectangle((hx0, by0 - head, hx0 + head - 1, by0 - 1), fill=skins[(i * 7) % 5], outline=outline)
        self._photo = ImageTk.PhotoImage(img, master=c)
        x0, y0 = self.ox + view[0] * s, self.oy + view[1] * s
        if self._item is None:
            self._item = c.create_image(x0, y0, image=self._photo, anchor="nw")
        else:
            c.coords(self._item, x0, y0)
            c.itemconfigure(self._item, image=self._photo)
        c.tag_lower(self._item)

    def _draw_events(self, img, view, snap):
        """Planned events before a scenario runs; the live ones during (and after) it."""
        sim = self.runs.sim
        if self.live() and sim is not None and sim.scn is not None:
            t = snap["t"] if snap else 0.0
            return self.art.draw(img, self.lay, self.level, sim.scn.events, t, view, self.s, self._frame_no // 2,
                                 scn=sim.scn)
        if not self.live() and self.planned:
            return self.art.draw(img, self.lay, self.level, self.planned, 0.0, view, self.s, self._frame_no // 2,
                                 planned=True, selected=self.selected)
        return img

    def _stair_people(self, snap):
        """People partway down a stair, placed along its footprint (shown on both levels)."""
        st = snap["state"]
        on = np.flatnonzero(st == STAIR)
        if not len(on) or self.runs.sim is None:
            return np.zeros(0), np.zeros(0), np.zeros(0, dtype=int)
        R = self.runs.sim.R
        xs, ys, ids = [], [], []
        for i in on.tolist():
            b = snap["stair_bn"][i]
            if b < 0:
                continue
            bott = R.bottlenecks[b]
            if self.level not in (bott.level, bott.lower):
                continue
            x0, y0, x1, y1 = bott.seg
            ex, ey = (x0 + x1) / 2, (y0 + y1) / 2
            ax = sum(c[0] for c in bott.arrival) / len(bott.arrival) + 0.5
            ay = sum(c[1] for c in bott.arrival) / len(bott.arrival) + 0.5
            t = snap["stair_prog"][i]
            across = (i % max(1, len(bott.arrival))) - (len(bott.arrival) - 1) / 2
            vx, vy = ax - ex, ay - ey
            n = math.hypot(vx, vy) or 1
            xs.append(ex + vx * t - vy / n * across * 0.8)
            ys.append(ey + vy * t + vx / n * across * 0.8)
            ids.append(i)
        return np.array(xs), np.array(ys), np.array(ids, dtype=int)

    def _draw_overlay(self):
        c, p, s = self.c, self.theme.p, self.s
        c.delete("ov")
        lay = self.lay
        lv = lay.levels[self.level]
        W, H = lv.width, lv.depth
        px = lambda x, y: (self.ox + x * s, self.oy + y * s)
        a, b = px(0, 0)
        c2, d = px(W, H)
        c.create_rectangle(a - 1, b - 1, c2, d, outline=p["outline"], tags="ov")
        queues = {}
        snap = self.runs.snap if self.live() else None
        if snap is not None and self.runs.sim is not None:
            for bott, q in zip(self.runs.sim.R.bottlenecks, snap["queues"]):
                queues[(bott.kind, bott.obj_id)] = q
        font = self.theme.fonts["mono_small"]

        def tag(x, y, text, fg, bg):
            t = c.create_text(x, y, text=text, fill=fg, font=font, tags="ov")
            bx = c.bbox(t)
            r = c.create_rectangle(bx[0] - 3, bx[1] - 1, bx[2] + 3, bx[3] + 1, fill=bg, outline=p["outline"],
                                   tags="ov")
            c.tag_lower(r, t)

        for door in lay.doors:
            if door.level != self.level:
                continue
            x0, y0, x1, y1 = door.rect()
            if door.kind == "exit":
                self._exit_sign(door, W, H, px)
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            off = 1.0 + 12 / s
            if door.orient == "h":
                my = my - off if (door.kind == "interior" or y0 == H - 1) else my + off
            else:
                mx = mx - off if (door.kind == "interior" or x0 == W - 1) else mx + off
            q = queues.get(("door", door.id))
            text = door.label + (f" · {q}" if q is not None else "") + ("  BLOCKED" if door.blocked else "")
            exitc = door.kind == "exit"
            tag(*px(mx, my), text, "#FFFFFF" if exitc else p["text"],
                mix(p["exit"], "#000000", 0.25) if exitc else p["panel"])
        for stair in lay.stairs_on(self.level):
            x0, y0, x1, y1 = lay.stair_rect(stair)
            q = queues.get(("stair", stair.id))
            top = stair.upper == self.level
            text = stair.label + (f" · {q}" if (q is not None and top) else "") + (" DN" if top else " UP")
            tag(*px((x0 + x1) / 2, y0 - 0.6 - 8 / s), text, p["text"], p["panel"])
        if s >= 3:
            for v in lay.voms:
                if v.level == self.level:
                    x0, y0, x1, y1 = v.rect()
                    q = queues.get(("vom", v.id))
                    tag(*px((x0 + x1) / 2, (y0 + y1) / 2), v.label + (f" · {q}" if q is not None else ""),
                        "#FFFFFF", "#18181C")
        if s >= 6:
            for a in lay.aisles:
                if a.level == self.level:
                    x0, y0, x1, y1 = a.rect()
                    q = queues.get(("aisle", a.id))
                    tag(*px((x0 + x1) / 2, (y0 + y1) / 2), a.label + (f" · {q}" if q is not None else ""),
                        p["text"], p["panel"])

    def _exit_sign(self, door, W, H, px):
        c, p, s = self.c, self.theme.p, self.s
        x0, y0, x1, y1 = door.rect()
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        gap = max(0.8, 10 / s)
        if door.orient == "h":
            my = -gap if y0 == 0 else H + gap
        else:
            mx = -gap - 1 if x0 == 0 else W + gap + 1
        x, y = px(mx, my)
        img = self.ui.art.text("EXIT", p["exit_text"], 2 if s >= 6 else 1)
        w, h = img.width() + 8, img.height() + 6
        if p["night"]:
            for i, t in enumerate((0.15, 0.3, 0.5)):
                g = 9 - i * 3
                c.create_rectangle(x - w / 2 - g, y - h / 2 - g, x + w / 2 + g, y + h / 2 + g,
                                   fill=mix(p["map_outside"], p["exit"], t), outline="", tags="ov")
        c.create_rectangle(x - w / 2, y - h / 2, x + w / 2, y + h / 2, fill=p["exit"], outline=p["wall_lo"],
                           tags="ov")
        c.create_image(x, y, image=img, tags="ov")

    def _draw_minimap(self, view):
        lv = self.lay.levels[self.level]
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        if view == (0, 0, lv.width, lv.depth) and self.ox >= 0 and self.oy >= 0 \
                and self.ox + lv.width * self.s <= cw and self.oy + lv.depth * self.s <= ch:
            self.mini_frame.place_forget()
            return
        self.mini_frame.place(relx=1.0, rely=1.0, x=-10, y=-10, anchor="se")
        base = base_rgb(self.lay, self.level, self.theme.p)
        mw, mh = 150, 110
        f = min(mw / lv.width, mh / lv.depth)
        size = (max(1, int(lv.width * f)), max(1, int(lv.depth * f)))
        img = Image.fromarray(base, "RGB").resize(size, Image.Resampling.NEAREST if f >= 1 else Image.Resampling.BOX)
        self._mini_photo = ImageTk.PhotoImage(img, master=self.mini)
        m = self.mini
        m.delete("all")
        offx, offy = (mw - size[0]) // 2, (mh - size[1]) // 2
        m.create_image(offx, offy, image=self._mini_photo, anchor="nw")
        self._mini_f, self._mini_off = f, (offx, offy)
        vx0, vy0 = -self.ox / self.s, -self.oy / self.s
        m.create_rectangle(offx + vx0 * f, offy + vy0 * f, offx + (vx0 + cw / self.s) * f,
                           offy + (vy0 + ch / self.s) * f, outline=STATUS["error"], width=2)
