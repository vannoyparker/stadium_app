"""The Report tab's congestion heat map Replay player (spec Feature 1).

A VCR-style bar (◀◀ ▶ ❚❚ ▶▶) with a draggable timeline, replay speed 1×–20×, a
level picker, the Fruin level-of-service legend A–F, and two views: Over time
(density at each moment) and Peak (the worst density each patch reached). The
timeline is marked at t50, t90, t100 and at every emergency event. Crush-risk
hotspots are outlined on the map and listed.
"""

import time
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageTk

from ..engine.heatmap import los_index
from . import fmt
from .render import render_view, rgb
from .theme import LOS_COLORS, LOS_LABELS, STATUS
from .widgets import ToggleGroup, dashed_line

MAP_W, MAP_H = 560, 330
TL_H = 40


def overlay(base, d, patch, s):
    """Color each patch of a faded base image (array) by its Fruin level of service."""
    H, W = base.shape[:2]
    colors = np.array([rgb(c_) for c_ in LOS_COLORS], dtype=np.float32)
    idx = los_index(d)
    show = d >= 0.005
    big = patch * s
    col = np.repeat(np.repeat(np.where(show[..., None], colors[idx], 0), big, 0), big, 1)[:H, :W]
    alpha = np.repeat(np.repeat(show, big, 0), big, 1)[:H, :W, None] * 0.85
    return (base * (1 - alpha) + col * alpha).astype(np.uint8)


def faded(img, night=False):
    arr = np.asarray(img).astype(np.float32)
    grey = arr.mean(axis=2, keepdims=True)
    tone = 40 if night else 255
    return (grey * 0.45 + tone * 0.55).repeat(3, axis=2)


def peak_image(lay, heat, level, palette, s):
    """The Peak view as a PIL image (for the print report)."""
    lv = lay.levels[level]
    base = faded(render_view(lay, level, palette, s, (0, 0, lv.width, lv.depth), show_people=False))
    return Image.fromarray(overlay(base, heat.peak[level], heat.patch, s), "RGB")


class HeatReplay:
    def __init__(self, ui, parent, entry, dim=False):
        self.ui, self.entry, self.dim = ui, entry, dim
        self.res = res = entry["results"]
        self.heat = res.heat
        self.lay = entry["layout"]
        self.level = 0
        self.view = "time"
        self.speed = 5
        self.t = 0.0
        self.playing = False
        self._base = {}
        self._job = None
        self.frame = f = ui.frame(parent)
        if self.heat is None or not self.heat.times:
            ui.label(f, "No heat map was recorded for this run.", fg="text_dim").pack(anchor="w")
            return
        self.t_end = self.heat.times[-1]
        hs = res.hotspots
        if hs:
            worst = hs[0]
            self.level = worst["level"]

        top = ui.frame(f)
        top.pack(fill="x", pady=(0, 4))
        views = ToggleGroup(on_change=lambda b: self.set_view("peak" if b is peak else "time"))
        ui.button(top, "OVER TIME", toggle=True, group=views, selected=True, padx=6).pack(side="left")
        peak = ui.button(top, "PEAK", toggle=True, group=views, padx=6)
        peak.pack(side="left", padx=(2, 12))
        if len(self.lay.levels) > 1:
            ui.label(top, "Level ", font="mono_small").pack(side="left")
            cb = ttk.Combobox(top, values=[self.lay.level_title(i) for i in range(len(self.lay.levels))],
                              state="readonly", width=16, font=ui.theme.fonts["mono"])
            cb.current(self.level)
            cb.bind("<<ComboboxSelected>>", lambda _e: self.set_level(cb.current()))
            cb.pack(side="left")
        self.time_lbl = ui.label(top, "", font="mono_bold")
        self.time_lbl.pack(side="right")

        mid = ui.frame(f)
        mid.pack(fill="x")
        holder = ui.sunken(mid, bg="map_outside")
        holder.pack(side="left")
        self.c = ui.canvas(holder, bg="map_outside", width=MAP_W, height=MAP_H)
        self.c.pack()
        side = ui.frame(mid)
        side.pack(side="left", fill="both", expand=True, padx=(10, 0))
        ui.pixel(side, "LEVEL OF SERVICE", scale=1).pack(anchor="w", pady=(0, 3))
        ui.label(side, "Fruin, people / sq ft", font="mono_small", fg="text_dim").pack(anchor="w")
        for color, text in zip(LOS_COLORS, LOS_LABELS):
            row = ui.frame(side)
            row.pack(anchor="w")
            tk.Frame(row, width=14, height=12, bg=color, highlightthickness=1,
                     highlightbackground="#1B1B1F").pack(side="left", pady=1)
            ui.label(row, " " + text, font="mono_small").pack(side="left")
        row = ui.frame(side)
        row.pack(anchor="w", pady=(4, 0))
        tk.Frame(row, width=14, height=12, bg=ui.theme["panel"], highlightthickness=2,
                 highlightbackground=STATUS["FAIL"]).pack(side="left")
        ui.label(row, " crush-risk hotspot", font="mono_small").pack(side="left")
        ui.label(side, f"\nCrush-risk hotspots: {len(hs)}", font="mono_bold").pack(anchor="w")
        ui.label(side, "≥ 0.35 people/sq ft for 10 s or longer", font="mono_small", fg="text_dim").pack(anchor="w")
        if hs:
            tv = ttk.Treeview(side, columns=("n", "lv", "where", "dur", "peak"), show="headings",
                              height=min(6, len(hs)))
            for col, h, w in (("n", "#", 28), ("lv", "Level", 50), ("where", "Location (ft)", 130),
                              ("dur", "Lasted", 60), ("peak", "Peak", 60)):
                tv.heading(col, text=h)
                tv.column(col, width=w, anchor="w")
            for k, h in enumerate(hs):
                x0, y0, x1, y1 = h["rect"]
                tv.insert("", "end", iid=str(k), values=(k + 1, h["level"] + 1, f"x {x0}–{x1}, y {y0}–{y1}",
                                                         fmt.clock(h["duration_s"] / 60), f"{h['peak']:.2f}"))
            tv.pack(anchor="w", pady=(4, 0), fill="x")

            def pick(_e):
                if tv.selection():
                    h = hs[int(tv.selection()[0])]
                    self.set_level(h["level"])
                    self.seek(h["start_s"])
            tv.bind("<<TreeviewSelect>>", pick)

        bar = ui.frame(f)
        bar.pack(fill="x", pady=(6, 0))
        ui.button(bar, "◀◀", padx=6, command=lambda: self.seek(0)).pack(side="left")
        self.play_btn = ui.button(bar, "▶", padx=8, command=self.play)
        self.play_btn.pack(side="left", padx=2)
        ui.button(bar, "❚❚", padx=6, command=self.pause).pack(side="left")
        ui.button(bar, "▶▶", padx=6, command=lambda: self.seek(self.t_end)).pack(side="left", padx=(2, 10))
        ui.pixel(bar, "SPEED", scale=1).pack(side="left")
        sp = ui.label(bar, "5×", font="mono_bold", width=4)

        def set_speed(v):
            self.speed = round(float(v))
            sp.configure(text=f"{self.speed}×")
        sc = ttk.Scale(bar, from_=1, to=20, length=110, command=set_speed)
        sc.set(self.speed)
        sc.pack(side="left", padx=4)
        sp.pack(side="left")
        self.tl = ui.canvas(f, bg="panel", height=TL_H)
        self.tl.pack(fill="x", pady=(4, 0))
        self.tl.bind("<Configure>", lambda _e: self.draw_timeline())
        self.tl.bind("<ButtonPress-1>", self._scrub)
        self.tl.bind("<B1-Motion>", self._scrub)
        self.frame.bind("<Destroy>", lambda e: self.pause() if e.widget is self.frame else None)
        self.c.after_idle(self.draw)

    # ---------------------------------------------------------------- controls
    def set_view(self, v):
        self.view = v
        self.draw()

    def set_level(self, lv):
        self.level = lv
        self.draw()

    def seek(self, t):
        self.t = max(0.0, min(self.t_end, t))
        self.draw()
        self.draw_timeline()

    def play(self):
        if self.t >= self.t_end:
            self.t = 0.0
        self.playing = True
        self._last = time.perf_counter()
        self._tick()

    def pause(self):
        self.playing = False
        if self._job is not None:
            try:
                self.c.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _tick(self):
        if not self.playing or not self.c.winfo_exists():
            return
        now = time.perf_counter()
        self.t = min(self.t_end, self.t + (now - self._last) * self.speed)
        self._last = now
        self.draw()
        self.draw_timeline()
        if self.t >= self.t_end:
            self.playing = False
            return
        self._job = self.c.after(66, self._tick)

    def _tx(self, t):
        w = self.tl.winfo_width()
        return 12 + (w - 24) * (t / self.t_end if self.t_end else 0)

    def _scrub(self, e):
        w = self.tl.winfo_width()
        self.seek((e.x - 12) / max(1, w - 24) * self.t_end)

    # ---------------------------------------------------------------- drawing
    def draw_timeline(self):
        tl = self.tl
        if not tl.winfo_exists():
            return
        tl.delete("all")
        p = self.ui.theme.p
        w = tl.winfo_width()
        y = 14
        tl.create_rectangle(12, y - 4, w - 12, y + 4, fill=p["field"], outline=p["panel_lo"])
        tl.create_rectangle(12, y - 4, self._tx(self.t), y + 4, fill=p["select_bg"], outline="")
        font = self.ui.theme.fonts["mono_small"]
        res = self.res
        for name, v in (("t50", res.t50), ("t90", res.t90), ("t100", res.t100)):
            if v is not None:
                x = self._tx(v * 60)
                dashed_line(tl, x, y - 10, x, y + 10, p["text"], dash=3, gap=2)
                tl.create_text(x + 2, y + 12, text=name, anchor="nw", fill=p["text_dim"], font=font)
        self._icons = []
        for ev in self.entry.get("events") or []:
            t0 = ev.start * 60
            if t0 <= self.t_end:
                x = self._tx(t0)
                img = self.ui.art.icon(ev.kind, 1)
                tl.create_image(x, y - 1, image=img)
                self._icons.append(img)
        x = self._tx(self.t)
        tl.create_polygon(x - 5, y - 11, x + 5, y - 11, x, y - 4, fill=STATUS["error"], outline="")
        self.time_lbl.configure(text=f"{fmt.clock(self.t / 60)} / {fmt.clock(self.t_end / 60)}")

    def _base_img(self, s):
        key = (self.level, s, self.ui.theme.mode)
        img = self._base.get(key)
        if img is None:
            lv = self.lay.levels[self.level]
            img = render_view(self.lay, self.level, self.ui.theme.p, s, (0, 0, lv.width, lv.depth), show_people=False)
            img = faded(img, self.ui.theme.p["night"])        # faded, so the colors read clearly
            self._base[key] = img
        return img

    def draw(self):
        c = self.c
        if not c.winfo_exists():
            return
        lv = self.lay.levels[self.level]
        s = max(1, min(MAP_W // lv.width, MAP_H // lv.depth))
        scale_down = None
        if lv.width > MAP_W or lv.depth > MAP_H:
            scale_down = min(MAP_W / lv.width, MAP_H / lv.depth)
        base = self._base_img(s)
        H, W = base.shape[:2]
        heat = self.heat
        if self.view == "peak":
            d = heat.peak[self.level]
        else:
            d = heat.frame(heat.index_at(self.t), self.level)
        img = Image.fromarray(overlay(base, d, heat.patch, s), "RGB")
        if self.dim:
            img = img.convert("L").convert("RGB")
        f = 1.0
        if scale_down:
            f = scale_down
            img = img.resize((max(1, int(W * f)), max(1, int(H * f))), Image.Resampling.BOX)
        self._photo = ImageTk.PhotoImage(img, master=c)
        c.delete("all")
        ox, oy = (MAP_W - img.width) // 2, (MAP_H - img.height) // 2
        c.create_image(ox, oy, image=self._photo, anchor="nw")
        k = s * f
        for h in self.res.hotspots:
            if h["level"] == self.level:
                x0, y0, x1, y1 = h["rect"]
                c.create_rectangle(ox + x0 * k - 1, oy + y0 * k - 1, ox + x1 * k + 1, oy + y1 * k + 1,
                                   outline=STATUS["FAIL"], width=2)
        label = "PEAK DENSITY" if self.view == "peak" else f"DENSITY AT {fmt.clock(self.t / 60)}"
        t = c.create_text(10, 8, text=label, anchor="nw", fill="#FFFFFF", font=self.ui.theme.fonts["mono_bold"])
        bx = c.bbox(t)
        c.tag_lower(c.create_rectangle(bx[0] - 4, bx[1] - 2, bx[2] + 4, bx[3] + 2, fill="#1F2F5C", outline=""), t)
