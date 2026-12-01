"""The Run tab's Emergency panel (spec Feature 2).

Unlocks when a baseline run (no events) has finished on the current layout; editing
the layout locks it again. The planner picks an event from the palette, places it on
the map, sets when it starts and its settings in the EVENT box over the map, and
stacks up to 10 events in a named scenario. RUN SCENARIO uses the exact same layout,
people, and seed as the baseline. During a scenario run, a message line names each
event as it starts, and the warning tone plays.

Placing:  fire, smoke, threat, package, medical, alarm  click a point
          blocked exit                                   click a door, stair, gate, or vomitory
          structural damage                              click stairs, or drag an area
          severe weather                                 drag to paint shelter areas
          power outage                                   added for the level being shown
"""

import copy
import math
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..engine import constants as C
from ..engine.inputs import parse_number, parse_text
from ..engine.scenario import (check_events, describe, new_event, pack_mask, shelter_warnings,
                               unpack_mask)
from .dialogs import confirm, error, warning
from .widgets import ValidatedField, dashed_line

EVENTS = [("fire", "FIRE"), ("smoke", "SMOKE"), ("blocked", "BLOCKED"), ("structural", "STRUCTURE"),
          ("threat", "THREAT"), ("package", "PACKAGE"), ("weather", "WEATHER"), ("power", "POWER"),
          ("medical", "MEDICAL"), ("alarm", "ALARM")]
HINTS = {
    "fire": "FIRE: click the map where it starts.",
    "smoke": "SMOKE: click where it starts (link it to a fire afterward if you like).",
    "blocked": "BLOCKED EXIT: click a door, stair, gate, or vomitory.",
    "structural": "STRUCTURAL DAMAGE: click stairs, or drag an area.",
    "threat": "SECURITY THREAT: click its center.",
    "package": "SUSPICIOUS PACKAGE: click where it is.",
    "weather": "SEVERE WEATHER: drag to paint shelter areas (5 ft brush); press DONE when finished.",
    "medical": "MEDICAL EMERGENCY: click where it is.",
    "alarm": "ALARM TIMING: click a room (switch it to the whole level afterward if you like).",
}
SHELTER_BRUSH = 5
LW = 13


class EmergencyPanel:
    def __init__(self, ui, parent, ctx, run_view):
        self.ui, self.ctx, self.rv = ui, ctx, run_view
        self.ed, self.runs = ctx.editor, ctx.runs
        self.events = []
        self.next_id = 1
        self.selected = None
        self.tool = None
        self._drag = None
        self.group = g = ui.group(parent, "EMERGENCY SCENARIOS")
        top = ui.frame(g.body)
        top.pack(fill="x")
        self.lock_icon = ui.theme.style(tk.Label(top, image=ui.art.icon("lock", 2), bd=0), bg="panel")
        self.lock_icon.pack(side="left")
        self.status = ui.label(top, "", font="mono_bold")
        self.status.pack(side="left", padx=(6, 0))
        self.count = ui.label(top, "", fg="text_dim")
        self.count.pack(side="right")
        self.msg = ui.label(top, "", font="mono_bold", fg="text")
        self.msg.pack(side="right", padx=(0, 16))
        row = ui.frame(g.body)
        row.pack(fill="x", pady=(6, 0))
        self.palette = {}
        for key, text in EVENTS:
            b = ui.button(row, text, icon=key, scale=1, icon_scale=2, padx=6,
                          command=lambda k=key: self.pick(k))
            b.pack(side="left", padx=(0, 3))
            self.palette[key] = b
        row = ui.frame(g.body)
        row.pack(fill="x", pady=(6, 0))
        ui.pixel(row, "NAME").pack(side="left", padx=(0, 6))
        self.name = ui.entry(row, "Scenario 1", width=18)
        self.name.pack(side="left")
        self.name.bind("<KeyRelease>", lambda _e: self._dirty())
        self.run_btn = ui.button(row, "RUN SCENARIO", command=self.run_scenario)
        self.run_btn.pack(side="right")
        self.timeline = ui.canvas(row, bg="panel", height=34)
        self.timeline.pack(side="left", fill="x", expand=True, padx=12)
        self.timeline.bind("<Configure>", lambda _e: self.draw_timeline())
        self.timeline.bind("<ButtonRelease-1>", self._timeline_click)
        ui.theme.listen(lambda: self.draw_timeline() if self.timeline.winfo_exists() else False)

        # the EVENT box, over the map's top-right corner
        self.box = ui.theme.style(tk.Frame(run_view.map_holder, relief="raised", bd=2, padx=8, pady=6), bg="panel")
        m = run_view.map
        m.on_click = self._map_click
        r = self.runs
        for ev in ("start", "finished", "reset"):
            r.on(ev, lambda *_a: self.sync())
        r.on("event", self._on_event)
        r.on("cleared", lambda: self.sync() if self.status.winfo_exists() else False)
        self.ed.on("layout", lambda: self.sync() if self.status.winfo_exists() else False)
        self.sync()

    # ---------------------------------------------------------------- state
    @property
    def unlocked(self):
        return self.runs.baseline is not None and not self.runs.running

    def sync(self):
        base = self.runs.baseline
        running = self.runs.running
        if running and self.runs.events is not None:
            text = f"Running scenario “{self.runs.scenario_name}”…"
        elif running:
            text = "A run is going. Scenario events can't be added or moved during a run."
        elif base is None:
            text = "Locked – finish a baseline run (no events) on this layout to unlock scenarios."
        else:
            t = base["results"].t100
            text = f"Unlocked – baseline {base['name']}" + (f" (t100 {t:.2f} min)." if t is not None else ".")
        self.status.configure(text=text)
        if not running:
            self.msg.configure(text="")
        self.lock_icon.configure(image=self.ui.art.icon("lock" if (base is None or running) else "info", 2))
        full = len(self.events) >= C.EVENTS_MAX
        for b in self.palette.values():
            b.set_disabled(not self.unlocked or full)
        self.run_btn.set_disabled(not self.unlocked)
        self.count.configure(text=f"{len(self.events)} / {C.EVENTS_MAX} events")
        if running or not self.unlocked:
            if self.tool is not None:
                self.set_tool(None)
            if self.selected is not None:
                self.select(None)
        self.rv.map.planned = self.events
        self.draw_timeline()
        if self.rv.map.c.winfo_width() > 20:
            self.rv.map.redraw(force=True)

    # ---------------------------------------------------------------- placing
    def pick(self, kind):
        if not self.unlocked:
            return
        if len(self.events) >= C.EVENTS_MAX:
            warning(self.ui, "TOO MANY EVENTS", f"A scenario can have up to {C.EVENTS_MAX} events.")
            return
        if kind == "power":
            ev = self._add(new_event(0, "power", self.rv.map.level, levels=[self.rv.map.level]))
            self.say(f"Added a power outage on Level {ev.level + 1}. Set its levels and speed in the EVENT box.")
            return
        if kind == "weather":
            existing = next((e for e in self.events if e.kind == "weather"), None)
            if existing:
                self.select(existing.id)
        self.set_tool(kind)

    def set_tool(self, kind):
        self.tool = kind
        m = self.rv.map
        m.drag_tool = self._drag_tool if kind in ("structural", "weather") else None
        for k, b in self.palette.items():
            b.set_selected(k == kind) if hasattr(b, "set_selected") else None
        m.c.configure(cursor="crosshair" if kind else "fleur")
        if kind:
            self.say(HINTS[kind])
            self.rv._show_status(HINTS[kind].split(":")[0] + ": PLACE ON THE MAP")
        else:
            self.rv._show_status(None)

    def say(self, text, kind="info"):
        self.msg.configure(text=text if len(text) < 90 else text[:88] + "…",
                           fg="#D55E00" if kind == "error" else self.ui.theme["text"])

    def _dirty(self):
        self.ed.scenario_changed()

    def get_scenario(self):
        """(name, events) for saving to a project file."""
        return (self.name.get().strip() or "Scenario 1"), list(self.events)

    def set_scenario(self, name, events):
        """Restore a scenario opened from a project file."""
        self.set_tool(None)
        self.events = list(events)
        self.next_id = max([e.id for e in self.events] + [0]) + 1
        self.name.delete(0, "end")
        self.name.insert(0, name)
        self.select(None)
        self.sync()

    def _add(self, ev):
        self._dirty()
        ev.id = self.next_id
        self.next_id += 1
        self.events.append(ev)
        self.select(ev.id)
        self.sync()
        return ev

    def _map_click(self, level, wx, wy):
        if self.runs.running:
            return
        lay = self.ed.layout
        lv = lay.levels[level]
        inside = 0 <= wx < lv.width and 0 <= wy < lv.depth
        k = self.tool
        if k is None:
            for e in reversed(self.events):
                bb = self.rv.map.art.bbox(lay, e, level)
                if bb and bb[0] - 1 <= wx <= bb[2] + 1 and bb[1] - 1 <= wy <= bb[3] + 1:
                    self.select(e.id)
                    return
            self.select(None)
            return
        if not inside:
            self.say("Place events inside the floor.", "error")
            return
        if k in ("fire", "smoke", "threat", "package", "medical", "alarm"):
            ev = new_event(0, k, level, round(wx, 1), round(wy, 1))
            self._add(ev)
            self.set_tool(None)
            self.say(f"Placed {ev.name.lower()} {describe(lay, ev)}. Set when it starts in the EVENT box.")
        elif k == "blocked":
            tgt = self._element_at(level, wx, wy, stairs_only=False)
            if tgt is None:
                self.say("Click a door, stair, gate, or vomitory.", "error")
                return
            ev = self._add(new_event(0, "blocked", level, target=tgt))
            self.set_tool(None)
            self.say(f"{describe(lay, ev)} will be blocked. Set when in the EVENT box.")

    def _element_at(self, level, wx, wy, stairs_only):
        lay = self.ed.layout
        near = lambda r, pad=1.5: r[0] - pad <= wx <= r[2] + pad and r[1] - pad <= wy <= r[3] + pad
        if not stairs_only:
            for d in lay.doors:
                if d.level == level and near(d.rect()):
                    return ("door", d.id)
            for v in lay.voms:
                if v.level == level and (near(v.rect()) or near(v.out_rect())):
                    return ("vom", v.id)
        for s in lay.stairs_on(level):
            if near(lay.stair_rect(s), 0.5):
                return ("stair", s.id)
        return None

    def _drag_tool(self, level, wx, wy, phase):
        lay = self.ed.layout
        m = self.rv.map
        if self.tool == "structural":
            if phase == "start":
                self._drag = (level, wx, wy)
            elif phase == "move" and self._drag:
                m.c.delete("evdrag")
                _l, x0, y0 = self._drag
                a = (m.ox + min(x0, wx) * m.s, m.oy + min(y0, wy) * m.s)
                b = (m.ox + max(x0, wx) * m.s, m.oy + max(y0, wy) * m.s)
                m.c.create_rectangle(*a, *b, outline="#D55E00", width=2, dash=(4, 3), tags="evdrag")
            elif phase == "end" and self._drag:
                m.c.delete("evdrag")
                _l, x0, y0 = self._drag
                self._drag = None
                lv = lay.levels[level]
                if abs(wx - x0) < 1.5 and abs(wy - y0) < 1.5:
                    tgt = self._element_at(level, wx, wy, stairs_only=True)
                    if tgt is None:
                        self.say("Click stairs, or drag an area.", "error")
                        return
                    ev = self._add(new_event(0, "structural", level, target=tgt))
                else:
                    r = (max(0, int(math.floor(min(x0, wx)))), max(0, int(math.floor(min(y0, wy)))),
                         min(lv.width, int(math.ceil(max(x0, wx)))), min(lv.depth, int(math.ceil(max(y0, wy)))))
                    ev = self._add(new_event(0, "structural", level, rect=r))
                self.set_tool(None)
                self.say(f"Structural damage: {describe(lay, ev)}.")
        elif self.tool == "weather":
            ev = next((e for e in self.events if e.kind == "weather"), None)
            if ev is None and phase == "start":
                ev = self._add(new_event(0, "weather", level, shelter=[]))
                self.set_tool("weather")
            if ev is None:
                return
            lv = lay.levels[level]
            masks = {l: unpack_mask(p) for l, p in ev.params["shelter"]}
            mk = masks.get(level, np.zeros(lv.walls.shape, dtype=bool))
            cx, cy = int(math.floor(wx)), int(math.floor(wy))
            h = SHELTER_BRUSH // 2
            mk[max(0, cy - h):max(0, cy + h + 1), max(0, cx - h):max(0, cx + h + 1)] = True
            mk &= ~lv.walls
            masks[level] = mk
            ev.params["shelter"] = [(l, pack_mask(mm)) for l, mm in sorted(masks.items()) if mm.any()]
            self._dirty()
            m.redraw(force=True)
            if phase == "end":
                self._show_editor()

    # ---------------------------------------------------------------- selecting and editing
    def select(self, eid):
        self.selected = eid
        self.rv.map.selected = eid
        self._show_editor()
        self.draw_timeline()
        if self.rv.map.c.winfo_width() > 20:
            self.rv.map.redraw(force=True)

    def _event(self, eid):
        return next((e for e in self.events if e.id == eid), None)

    def _changed(self):
        self._dirty()
        self.draw_timeline()
        self.rv.map.redraw(force=True)

    def _show_editor(self):
        box = self.box
        for w in box.winfo_children():
            w.destroy()
        ev = self._event(self.selected)
        if ev is None or self.runs.running:
            box.place_forget()
            return
        ui = self.ui
        lay = self.ed.layout
        head = ui.frame(box)
        head.pack(fill="x")
        ui.theme.style(tk.Label(head, image=ui.art.icon(ev.kind, 2), bd=0), bg="panel").pack(side="left")
        ui.label(head, "  " + ev.name.upper(), font="mono_bold").pack(side="left")
        where = describe(lay, ev)
        if where:
            ui.label(box, where, font="mono_small", fg="text_dim", wraplength=250, justify="left").pack(anchor="w")

        # start time, entered as min + s
        lo, hi = C.ALARM_RANGE_MIN if ev.kind == "alarm" else C.EVENT_START_RANGE_MIN
        row = ui.frame(box)
        row.pack(anchor="w", pady=(4, 0))
        ui.label(row, "Alarm at" if ev.kind == "alarm" else "Starts at", width=LW, anchor="w").pack(side="left",
                                                                                                    anchor="n")
        total = int(round(ev.start * 60))

        def commit(mn, sc):
            if mn * 60 + sc > hi * 60:
                return
            ev.start = (mn * 60 + sc) / 60
            self._changed()
        fm = ValidatedField(row, ui, "", total // 60, lambda t: parse_number(t, lo, hi, whole=True, unit="min"),
                            lambda v: commit(v, fs.current), unit="min", width=3, label_width=0,
                            check=lambda v: None if v * 60 + fs.current <= hi * 60 else f"At most {hi} min.")
        fm.pack(side="left", anchor="n")
        fs = ValidatedField(row, ui, "", total % 60, lambda t: parse_number(t, 0, 59, whole=True, unit="s"),
                            lambda v: commit(fm.current, v), unit="s", width=3, label_width=0,
                            check=lambda v: None if fm.current * 60 + v <= hi * 60 else f"At most {hi} min.")
        fs.pack(side="left", anchor="n", padx=(4, 0))
        ui.label(box, "after the alarm" if ev.kind != "alarm" else "this area's alarm time (0–15 min)",
                 font="mono_small", fg="text_dim").pack(anchor="w")

        names = {"r0": "Start radius", "growth": "Growth", "mult": "Speed ×", "radius": "Radius",
                 "buffer": "Avoid buffer", "size": "Size", "duration": "Duration"}
        if ev.kind == "threat":
            names["radius"] = "Danger radius"
        if ev.kind == "package":
            names["radius"] = "Cordon radius"
        if ev.kind == "power":
            names["mult"] = "Speed ×"
        for key, (plo, phi, _d, unit) in C.EVENT_PARAMS.get(ev.kind, {}).items():
            if ev.kind == "smoke" and key == "mult" and ev.params.get("heavy"):
                ui.readout(box, "Speed ×", f"{C.SMOKE_MULT['heavy']:g} (heavy)", label_width=LW).pack(anchor="w")
                continue

            def set_param(v, key=key):
                ev.params[key] = v
                self._changed()
            f = ValidatedField(box, ui, names.get(key, key), ev.params[key],
                               lambda t, a=plo, b=phi, u=unit: parse_number(t, a, b, unit=u), set_param,
                               unit=unit, width=5, label_width=LW)
            f.pack(anchor="w")

        if ev.kind == "smoke":
            def thick(v):
                ev.params["heavy"] = v == "heavy"
                ev.params["mult"] = C.SMOKE_MULT[v]
                self._changed()
                self._show_editor()
            self._radio(box, "Thickness", [("light", "Light"), ("heavy", "Heavy")],
                        "heavy" if ev.params.get("heavy") else "light", thick)
            fires = [e for e in self.events if e.kind == "fire"]
            row = ui.frame(box)
            row.pack(anchor="w", pady=(2, 0))
            ui.label(row, "Linked to", width=LW, anchor="w").pack(side="left")
            vals = ["On its own"] + [f"Fire {k + 1}: {describe(lay, f)}" for k, f in enumerate(fires)]
            cb = ttk.Combobox(row, values=vals, state="readonly", width=16, font=ui.theme.fonts["mono_small"])
            cur = ev.params.get("fire_id")
            cb.current(next((k + 1 for k, f in enumerate(fires) if f.id == cur), 0))
            cb.pack(side="left")

            def link(_e):
                i = cb.current()
                ev.params["fire_id"] = fires[i - 1].id if i > 0 else None
                self._changed()
            cb.bind("<<ComboboxSelected>>", link)
        if ev.kind in ("package", "alarm"):
            opts = [("venue", "Venue"), ("level", "Level"), ("room", "Room")] if ev.kind == "package" else \
                [("room", "Room"), ("level", "Level")]

            def scope(v):
                ev.params["scope"] = v
                self._changed()
            self._radio(box, "Alarmed" if ev.kind == "package" else "Area", opts, ev.params["scope"], scope)
        if ev.kind == "power":
            row = ui.frame(box)
            row.pack(anchor="w", pady=(2, 0))
            ui.label(row, "Levels", width=LW, anchor="w").pack(side="left")
            for i in range(len(lay.levels)):
                var = tk.BooleanVar(value=i in ev.params["levels"])

                def toggle(i=i, var=var):
                    lv = set(ev.params["levels"])
                    (lv.add if var.get() else lv.discard)(i)
                    ev.params["levels"] = sorted(lv)
                    self._changed()
                ttk.Checkbutton(row, text=f"L{i + 1}", variable=var, command=toggle).pack(side="left")
        if ev.kind == "weather":
            area = sum(int(unpack_mask(mk).sum()) for _l, mk in ev.params.get("shelter", []))
            ui.readout(box, "Shelter area", f"{area:,} sq ft", label_width=LW).pack(anchor="w")
            row = ui.frame(box)
            row.pack(anchor="w", pady=(4, 0))
            painting = self.tool == "weather"
            ui.button(row, "DONE" if painting else "PAINT MORE",
                      command=lambda: (self.set_tool(None if painting else "weather"), self._show_editor())
                      ).pack(side="left")

            def clear():
                ev.params["shelter"] = []
                self._changed()
                self._show_editor()
            ui.button(row, "CLEAR", command=clear).pack(side="left", padx=4)
        if ev.kind == "medical":
            ui.label(box, "A square obstruction that clears after the duration.", font="mono_small",
                     fg="text_dim").pack(anchor="w")
        row = ui.frame(box)
        row.pack(fill="x", pady=(8, 0))
        ui.button(row, "DELETE", command=lambda: self.delete(ev.id)).pack(side="left")
        ui.button(row, "DONE", command=lambda: (self.set_tool(None), self.select(None))).pack(side="right")
        box.place(relx=1.0, x=-10, y=10, anchor="ne")
        box.lift()

    def _radio(self, parent, label, options, current, on_pick):
        row = self.ui.frame(parent)
        row.pack(anchor="w", pady=(2, 0))
        self.ui.label(row, label, width=LW, anchor="w").pack(side="left")
        var = tk.StringVar(value=current)
        for value, text in options:
            ttk.Radiobutton(row, text=text, value=value, variable=var,
                            command=lambda: on_pick(var.get())).pack(side="left", padx=(0, 4))

    def delete(self, eid):
        self._dirty()
        ev = self._event(eid)
        self.events = [e for e in self.events if e.id != eid]
        for e in self.events:
            if e.kind == "smoke" and e.params.get("fire_id") == eid:
                e.params["fire_id"] = None
        self.set_tool(None)
        self.select(None)
        self.sync()
        if ev:
            self.say(f"Deleted {ev.name.lower()}.")

    # ---------------------------------------------------------------- timeline
    def _tx(self, minutes):
        w = self.timeline.winfo_width()
        return 10 + (w - 20) * min(minutes, 60) / 60

    def draw_timeline(self):
        tl = self.timeline
        if not tl.winfo_exists():
            return False
        tl.delete("all")
        w = tl.winfo_width()
        p = self.ui.theme.p
        x0, x1, y = 10, w - 10, 14
        tl.create_rectangle(x0, y - 4, x1, y + 4, fill=p["field"], outline=p["panel_lo"])
        for m in range(0, 61, 5):
            x = self._tx(m)
            tl.create_line(x, y + 4, x, y + 9 if m % 15 else y + 12, fill=p["text_dim"])
            if m % 15 == 0:
                tl.create_text(x, y + 13, text=f"{m}:00", anchor="n", fill=p["text_dim"],
                               font=self.ui.theme.fonts["mono_small"])
        dashed_line(tl, x0, y, x1, y, p["text_dim"], dash=3, gap=3)
        self._icons = []
        placed = {}
        for e in self.events:
            x = self._tx(e.start)
            k = placed.get(round(x / 6), 0)
            placed[round(x / 6)] = k + 1
            img = self.ui.art.icon(e.kind, 1)
            yy = y - 2 * k
            if e.id == self.selected:
                tl.create_rectangle(x - 10, yy - 10, x + 10, yy + 10, outline=p["select_bg"], width=2)
            tl.create_image(x, yy, image=img)
            self._icons.append((e.id, x, yy))
        return True

    def _timeline_click(self, e):
        if self.runs.running:
            return
        best = min(self._icons or [], key=lambda it: abs(it[1] - e.x) + abs(it[2] - e.y), default=None)
        if best and abs(best[1] - e.x) <= 12 and abs(best[2] - e.y) <= 14:
            self.select(best[0])

    # ---------------------------------------------------------------- running
    def run_scenario(self):
        if not self.unlocked:
            return
        lay = self.ed.layout
        name, msg = parse_text(self.name.get(), 30, False)
        if msg:
            error(self.ui, "SCENARIO NAME", f"Scenario name: {msg}")
            return
        probs = check_events(lay, self.events)
        if probs:
            error(self.ui, "CAN'T RUN SCENARIO", "Fix these first:", bullets=probs[:10])
            return
        events = copy.deepcopy(self.events)
        self.set_tool(None)
        self.select(None)

        def go():
            self.runs.start(events=events, name=name)
        warns = shelter_warnings(lay, self.events)
        if not self.events:
            warns = warns + ["This scenario has no events, so it gives exactly the baseline results."]
        if warns:
            confirm(self.ui, "WARNINGS", "Run the scenario anyway?", bullets=warns, on_ok=go, ok_label="RUN")
            return
        go()

    def _on_event(self, new):
        if not self.msg.winfo_exists():
            return False
        text = " · ".join(m for _t, m in new)
        self.msg.configure(text="⚠ " + (text if len(text) < 90 else text[:88] + "…"), fg="#D55E00")
        self.rv.flash(text if len(text) < 110 else text[:108] + "…")
        return True
