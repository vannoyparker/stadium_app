"""Build tab, right side: properties of the selected item, and of the current level.

Every number is a ValidatedField: wrong values get a red message beside the field
and are never applied. Values that are valid numbers but can't be used here
(for example a door too wide for its wall) get a red message too.
"""

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..engine import constants as C
from ..engine.geometry import cells_for_width, effective_width
from ..engine.inputs import parse_number, parse_text
from ..engine.layout import RoomLabel, rects_overlap
from .dialogs import confirm, warning
from .widgets import ScrollFrame, ValidatedField

LW = 15
DIRECTIONS = {"N": "North", "E": "East", "S": "South", "W": "West"}


class PropertiesPanel:
    def __init__(self, ui, editor, parent, map_editor):
        self.ui, self.ed, self.map = ui, editor, map_editor
        self.scroll = ScrollFrame(parent, ui)
        self.body = self.scroll.inner
        self._job = None
        self.fields = []
        for ev in ("selection", "level", "layout"):
            editor.on(ev, self._schedule)
        self.rebuild()

    # ---------- rebuild (keeps focus and any not-yet-valid typing) ----------
    def _schedule(self):
        if not self.body.winfo_exists():
            return False
        if self._job is None:
            self._job = self.body.after_idle(self.rebuild)
        return True

    def rebuild(self):
        self._job = None
        focus = self.body.focus_get()
        focus_name = None
        pending = {}
        for f in self.fields:
            if f.winfo_exists():
                if focus is f.entry:
                    focus_name = f.name
                if f.msg.winfo_ismapped():
                    pending[f.name] = f.entry.get()
        for w in self.body.winfo_children():
            w.destroy()
        self.fields = []
        sel = self.ed.selection
        kind = sel[0] if sel else None
        builders = {"door": self._door, "stair": self._stair, "obstacle": self._obstacle,
                    "person": self._person, "room": self._room, "region": self._region,
                    "aisle": self._aisle, "vom": self._vom}
        if kind in builders:
            builders[kind](sel)
        else:
            self._nothing()
        self._level()
        for f in self.fields:
            if f.name in pending:
                f.entry.delete(0, "end")
                f.entry.insert(0, pending[f.name])
                f.validate()
            if f.name == focus_name:
                f.entry.focus_set()
                f.entry.icursor("end")

    # ---------- helpers ----------
    @property
    def lay(self):
        return self.ed.layout

    def _group(self, title):
        g = self.ui.group(self.body, title)
        g.pack(fill="x", pady=(0, 6), padx=(0, 4))
        return g.body

    def _head(self, parent, icon, text):
        row = self.ui.frame(parent)
        row.pack(fill="x", pady=(0, 6))
        if icon:
            self.ui.theme.style(tk.Label(row, image=self.ui.art.icon(icon, 2), bd=0), bg="panel").pack(side="left")
        self.ui.label(row, "  " + text, font="mono_big").pack(side="left")

    def _num(self, parent, label, value, lo, hi, unit, commit, whole=False, check=None, name=None):
        f = ValidatedField(parent, self.ui, label, value,
                           lambda t: parse_number(t, lo, hi, whole, unit), commit, unit=unit,
                           label_width=LW, name=name or label, check=check,
                           report=self.ed.set_field_error)
        f.pack(anchor="w", pady=1)
        self.fields.append(f)
        return f

    def _text(self, parent, label, value, commit, name, allow_blank=False, check=None):
        f = ValidatedField(parent, self.ui, label, value,
                           lambda t: parse_text(t, 30, allow_blank), commit, width=14,
                           label_width=LW, name=name, check=check, report=self.ed.set_field_error,
                           fmt=str)
        f.pack(anchor="w", pady=1)
        self.fields.append(f)
        return f

    def _read(self, parent, label, value):
        self.ui.readout(parent, label, value, label_width=LW).pack(anchor="w", pady=1)

    def _note(self, parent, text):
        self.ui.label(parent, text, font="mono_small", fg="text_dim", justify="left",
                      wraplength=240).pack(anchor="w", pady=(4, 0))

    def _radio(self, parent, label, options, current, on_pick):
        row = self.ui.frame(parent)
        row.pack(anchor="w", pady=(2, 1))
        self.ui.label(row, label, width=LW, anchor="w").pack(side="left")
        var = tk.StringVar(value=current)
        for value, text in options:
            ttk.Radiobutton(row, text=text, value=value, variable=var,
                            command=lambda: on_pick(var.get(), var)).pack(side="left", padx=(0, 6))
        return var

    def _label_check(self, own):
        def check(v):
            lay = self.lay
            labels = [o.label for o in lay.doors + lay.stairs + lay.aisles + lay.voms]
            if v != own and v in labels:
                return "Another door, stair, aisle, or vomitory already uses that label."
            return None
        return check

    def _edit(self, fn):
        with self.ed.change():
            fn()

    # ---------- nothing selected ----------
    def _nothing(self):
        b = self._group("PROPERTIES")
        self.ui.label(b, "Nothing selected.", font="mono_bold").pack(anchor="w")
        self._note(b, "Pick the Select tool and click a door, stairs, obstacle, person, or room "
                      "to edit it. Drag on empty floor to select an area.")

    # ---------- door ----------
    def _door(self, sel):
        d = self.ed.find("door", sel[1])
        b = self._group("DOOR")
        self._head(b, "exit_door" if d.kind == "exit" else "interior_door", d.label)
        self._text(b, "Label", d.label, lambda v: self._edit(lambda: setattr(d, "label", v)),
                   f"{d.label} label", check=self._label_check(d.label))

        def pick_kind(v, var):
            if v == d.kind:
                return
            reason = self.lay.door_fits(d.level, d.x, d.y, d.orient, d.width, v, exclude=d.id)
            if reason:
                var.set(d.kind)
                warning(self.ui, "CAN'T CHANGE TYPE", reason)
                return

            def apply():
                d.kind = v
                self.lay.relabel_door(d)
            self._edit(apply)
        self._radio(b, "Type", [("exit", "Exit"), ("interior", "Interior")], d.kind, pick_kind)
        where = "outside wall" if self.lay.on_outside_wall(d.level, d) else "wall"
        self._read(b, "Sits on", f"Level {d.level + 1}, {where}")

        def recentred(width):
            n_old, n_new = cells_for_width(d.width), cells_for_width(width)
            if d.orient == "h":
                return d.x + n_old // 2 - n_new // 2, d.y
            return d.x, d.y + n_old // 2 - n_new // 2

        def check_width(v):
            x, y = recentred(v)
            return self.lay.door_fits(d.level, x, y, d.orient, v, d.kind, exclude=d.id)

        def set_width(v):
            def apply():
                d.x, d.y = recentred(v)
                d.width = v
            self._edit(apply)
        wr = C.GATE_WIDTH_RANGE_FT if d.gate else C.DOOR_WIDTH_RANGE_FT
        self._num(b, "Clear width", d.width, *wr, "ft", set_width,
                  check=check_width, name=f"{d.label} clear width")
        if d.gate:
            self._note(b, "A stadium gate: an exit door with a 4–40 ft width range.")
        self._read(b, "Effective width", f"{effective_width(d.width):.1f} ft")
        self._num(b, "Flow rate", d.flow, *C.FLOW_RANGE, "p/ft/min",
                  lambda v: self._edit(lambda: setattr(d, "flow", v)), name=f"{d.label} flow rate")
        self._read(b, "Capacity", f"{round(d.flow * effective_width(d.width)):,} people/min")
        self._radio(b, "Status", [("open", "Open"), ("blocked", "Blocked")],
                    "blocked" if d.blocked else "open",
                    lambda v, _var: self._edit(lambda: setattr(d, "blocked", v == "blocked")))

        def delete():
            self._edit(lambda: self.lay.doors.remove(d))
            self.ed.select(None)
        self.ui.button(b, "DELETE DOOR", command=delete).pack(anchor="e", pady=(8, 0))

    # ---------- stairs ----------
    def _stair(self, sel):
        s = self.ed.find("stair", sel[1])
        lay = self.lay
        b = self._group("STAIRS")
        self._head(b, "stairs", s.label)
        self._text(b, "Label", s.label, lambda v: self._edit(lambda: setattr(s, "label", v)),
                   f"{s.label} label", check=self._label_check(s.label))
        if s.upper >= 1:
            self._read(b, "Connects", f"Level {s.upper + 1} ↓ Level {s.upper}")
        else:
            self._read(b, "Connects", "Level 1 (no level below)")

        def try_change(**changes):
            old = {k: getattr(s, k) for k in changes}
            for k, v in changes.items():
                setattr(s, k, v)
            reason = lay.stair_fits(s, exclude=s.id)
            for k, v in old.items():
                setattr(s, k, v)
            return reason

        def apply(**changes):
            def go():
                for k, v in changes.items():
                    setattr(s, k, v)
            self._edit(go)

        row = self.ui.frame(b)
        row.pack(anchor="w", pady=1)
        self.ui.label(row, "Going down", width=LW, anchor="w").pack(side="left")
        dcb = ttk.Combobox(row, values=list(DIRECTIONS.values()), state="readonly", width=8,
                           font=self.ui.theme.fonts["mono"])
        dcb.set(DIRECTIONS[s.direction])
        dcb.pack(side="left")

        def pick_dir(_e):
            new = [k for k, v in DIRECTIONS.items() if v == dcb.get()][0]
            reason = try_change(direction=new)
            if reason:
                dcb.set(DIRECTIONS[s.direction])
                warning(self.ui, "CAN'T TURN STAIRS", reason)
            else:
                apply(direction=new)
        dcb.bind("<<ComboboxSelected>>", pick_dir)

        self._num(b, "Clear width", s.width, *C.STAIR_WIDTH_RANGE_FT, "ft", lambda v: apply(width=v),
                  check=lambda v: try_change(width=v), name=f"{s.label} clear width")
        self._read(b, "Effective width", f"{effective_width(s.width):.1f} ft")

        row = self.ui.frame(b)
        row.pack(anchor="w", pady=1)
        self.ui.label(row, "Riser / tread", width=LW, anchor="w").pack(side="left")
        rcb = ttk.Combobox(row, values=[r["label"] for r in C.SFPE_STAIRS], state="readonly", width=12,
                           font=self.ui.theme.fonts["mono"])
        rcb.set(C.SFPE_STAIRS[s.row]["label"])
        rcb.pack(side="left")

        def pick_row(_e):
            new = rcb.current()
            reason = try_change(row=new)
            if reason:
                rcb.set(C.SFPE_STAIRS[s.row]["label"])
                warning(self.ui, "CAN'T CHANGE STAIRS", reason)
            else:
                apply(row=new, flow=None, speed=None)   # the new row sets the default flow and speed
        rcb.bind("<<ComboboxSelected>>", pick_row)

        g = lay.stair_geometry(s)
        x0, y0, x1, y1 = lay.stair_rect(s)
        self._read(b, "Climbs", f"{lay.stair_height(s):g} ft")
        self._read(b, "Risers", f"{g['risers']}")
        self._read(b, "Footprint", f"{max(x1 - x0, y1 - y0)} × {min(x1 - x0, y1 - y0)} ft")
        self._read(b, "Travel length", f"{g['travel_ft']:.2f} ft")
        self._read(b, "Landings", f"{g['landings']} intermediate")

        def set_flow(v):
            apply(flow=None if v == C.SFPE_STAIRS[s.row]["flow"] else v)

        def set_speed(v):
            apply(speed=None if v == C.SFPE_STAIRS[s.row]["speed"] else v)
        self._num(b, "Flow rate", s.flow_value(), *C.FLOW_RANGE, "p/ft/min", set_flow,
                  name=f"{s.label} flow rate")
        self._num(b, "Speed (slope)", s.speed_value(), *C.STAIR_SPEED_RANGE_FPS, "ft/s", set_speed,
                  name=f"{s.label} speed")
        row = self.ui.frame(b)
        row.pack(fill="x", pady=(8, 0))
        self.ui.button(row, "TABLE VALUES", command=lambda: apply(flow=None, speed=None)).pack(side="left")

        def delete():
            self._edit(lambda: lay.stairs.remove(s))
            self.ed.select(None)
            self.ed.say(f"Deleted {s.label} from both levels.")
        self.ui.button(row, "DELETE", command=delete).pack(side="right")
        self._note(b, "Stairs appear on both levels they connect. Moving, resizing, or deleting "
                      "them on either level changes both.")

    # ---------- obstacle ----------
    def _obstacle(self, sel):
        o = self.ed.find("obstacle", sel[1])
        lay = self.lay
        b = self._group("OBSTACLE")
        self._head(b, None, o.kind)
        self._read(b, "Category", C.OBSTACLES[o.kind][0])

        def try_size(**ch):
            old = {k: getattr(o, k) for k in ch}
            for k, v in ch.items():
                setattr(o, k, v)
            reason = lay.obstacle_fits(o)
            for k, v in old.items():
                setattr(o, k, v)
            return reason

        def apply(**ch):
            def go():
                for k, v in ch.items():
                    setattr(o, k, v)
            self._edit(go)
        self._num(b, "Width", o.w, *C.OBSTACLE_SIZE_RANGE_FT, "ft", lambda v: apply(w=v), whole=True,
                  check=lambda v: try_size(w=v), name=f"{o.kind} width")
        self._num(b, "Depth", o.d, *C.OBSTACLE_SIZE_RANGE_FT, "ft", lambda v: apply(d=v), whole=True,
                  check=lambda v: try_size(d=v), name=f"{o.kind} depth")
        self._read(b, "Rotation", f"{o.rot}°")
        row = self.ui.frame(b)
        row.pack(fill="x", pady=(8, 0))

        def rotate():
            new = (o.rot + 90) % 360
            reason = try_size(rot=new)
            if reason:
                self.ed.say(reason, "error")
            else:
                apply(rot=new)
        self.ui.button(row, "ROTATE 90°", command=rotate).pack(side="left")

        def delete():
            self._edit(lambda: lay.obstacles.remove(o))
            self.ed.select(None)
        self.ui.button(row, "DELETE", command=delete).pack(side="right")

    # ---------- stadium: aisle stairs ----------
    def _aisle(self, sel):
        a = self.ed.find("aisle", sel[1])
        lay = self.lay
        b = self._group("AISLE STAIRS")
        self._head(b, "stairs", a.label)
        self._text(b, "Label", a.label, lambda v: self._edit(lambda: setattr(a, "label", v)),
                   f"{a.label} label", check=self._label_check(a.label))
        x0, y0, x1, y1 = a.rect()
        self._read(b, "On", f"Level {a.level + 1}")
        self._read(b, "Clear width", f"{a.width:g} ft")
        self._read(b, "Effective width", f"{effective_width(a.width):.1f} ft")
        self._read(b, "Each step", f"{a.riser:.1f} in riser / {a.tread:.1f} in tread")
        self._read(b, "Stair table row", C.SFPE_STAIRS[a.row]["label"] + " (closest riser)")
        self._read(b, "Length", f"{max(x1 - x0, y1 - y0)} ft")

        def apply(**ch):
            def go():
                for k, v in ch.items():
                    setattr(a, k, v)
            self._edit(go)
        row = C.SFPE_STAIRS[a.row]
        self._num(b, "Flow rate", a.flow_value(), *C.FLOW_RANGE, "p/ft/min",
                  lambda v: apply(flow=None if v == row["flow"] else v), name=f"{a.label} flow rate")
        self._num(b, "Speed (slope)", a.speed_value(), *C.STAIR_SPEED_RANGE_FPS, "ft/s",
                  lambda v: apply(speed=None if v == row["speed"] else v), name=f"{a.label} speed")
        self._read(b, "Capacity", f"{round(a.flow_value() * effective_width(a.width)):,} people/min")
        btns = self.ui.frame(b)
        btns.pack(fill="x", pady=(8, 0))
        self.ui.button(btns, "TABLE VALUES", command=lambda: apply(flow=None, speed=None)).pack(side="left")

        def delete():
            self._edit(lambda: lay.aisles.remove(a))
            self.ed.select(None)
            self.ed.say(f"Deleted {a.label}: its cells are plain floor now.")
        self.ui.button(btns, "DELETE", command=delete).pack(side="right")
        self._note(b, "People walk along their row to the nearest aisle, then down the steps. "
                      "Move it with an area selection.")

    # ---------- stadium: vomitories ----------
    def _vom(self, sel):
        v = self.ed.find("vom", sel[1])
        lay = self.lay
        b = self._group("VOMITORY")
        self._head(b, "exit_door", v.label)
        self._text(b, "Label", v.label, lambda t: self._edit(lambda: setattr(v, "label", t)),
                   f"{v.label} label", check=self._label_check(v.label))
        self._read(b, "On", f"Level {v.level + 1}")
        self._read(b, "Tunnel length", f"{v.length:g} ft")

        def try_width(w):
            old = v.width
            v.width = w
            bad = None
            lv = lay.levels[v.level]
            obst = lay.obstacle_mask(v.level)
            for r, cells in ((v.rect(), v.cells()), (v.out_rect(), v.out_cells())):
                if not lay.in_floor(v.level, r) or any(lv.walls[y, x] or obst[y, x] for x, y in cells):
                    bad = "That width runs into a wall or obstacle (or past the floor)."
            for o in lay.voms:
                if o is not v and o.level == v.level and (
                        rects_overlap(o.rect(), v.rect()) or rects_overlap(o.out_rect(), v.out_rect())):
                    bad = f"That width would overlap {o.label}."
            v.width = old
            return bad
        self._num(b, "Clear width", v.width, *C.VOM_WIDTH_RANGE_FT, "ft",
                  lambda w: self._edit(lambda: setattr(v, "width", w)), check=try_width,
                  name=f"{v.label} clear width")
        self._read(b, "Effective width", f"{effective_width(v.width):.1f} ft")
        self._num(b, "Flow rate", v.flow, *C.FLOW_RANGE, "p/ft/min",
                  lambda f: self._edit(lambda: setattr(v, "flow", f)), name=f"{v.label} flow rate")
        self._read(b, "Capacity", f"{round(v.flow * effective_width(v.width)):,} people/min")

        def delete():
            self._edit(lambda: lay.voms.remove(v))
            self.ed.select(None)
        self.ui.button(b, "DELETE", command=delete).pack(anchor="e", pady=(8, 0))
        self._note(b, "A tunnel under the seats from its mouth (in the cross-aisle) to the concourse. "
                      "Treated as a corridor: capacity = flow rate × effective width.")

    # ---------- person ----------
    def _person(self, sel):
        i = sel[1]
        p = self.lay.people[i]
        b = self._group("PERSON")
        self._head(b, "person", f"Person {i + 1:,}")
        self._read(b, "Position", f"x {p[1]:.1f} ft, y {p[2]:.1f} ft")
        self._read(b, "Level", f"Level {int(p[0]) + 1}")

        def delete():
            self._edit(lambda: self.lay.remove_people(np.arange(len(self.lay.people)) != i))
            self.ed.select(None)
        self.ui.button(b, "DELETE PERSON", command=delete).pack(anchor="e", pady=(8, 0))

    # ---------- room ----------
    def _room(self, sel):
        _k, level, x, y = sel
        lay = self.lay
        lab, _ = lay.room_regions(level)
        if not (0 <= y < lab.shape[0] and 0 <= x < lab.shape[1]) or lab[y, x] < 0:
            self._nothing()
            return
        region = lab == lab[y, x]
        existing = [r for r in lay.rooms if r.level == level and 0 <= r.y < lab.shape[0]
                    and 0 <= r.x < lab.shape[1] and region[r.y, r.x]]
        label = existing[0] if existing else None
        b = self._group("ROOM")
        self._head(b, None, label.text if label else "Room")

        def set_label(v):
            def go():
                if label and not v:
                    lay.rooms.remove(label)
                elif label:
                    label.text = v
                elif v:
                    lay.rooms.append(RoomLabel(level, x, y, v))
            self._edit(go)
        self._text(b, "Label", label.text if label else "", set_label, "Room label", allow_blank=True)
        area = int((region & lay.placeable(level)).sum())
        p = lay.people_on(level)
        n = 0
        if len(p):
            xs = np.clip(p[:, 1].astype(int), 0, lab.shape[1] - 1)
            ys = np.clip(p[:, 2].astype(int), 0, lab.shape[0] - 1)
            n = int(region[ys, xs].sum())
        self._read(b, "Open floor", f"{area:,} sq ft")
        self._read(b, "People", f"{n:,}")
        self._read(b, "Density", f"1 per {area / n:.1f} sq ft" if n else "no people")
        self._read(b, "Holds (limit)", f"{area // C.DENSITY_ERROR_SQFT:,} people")
        self._read(b, "No warning to", f"{area // C.DENSITY_WARN_SQFT:,} people")
        self.ui.button(b, f"SPREAD {self.ed.spread_n:,} HERE",
                       command=lambda: self.map.spread(region, "this room")).pack(anchor="w", pady=(8, 0))
        self._note(b, "Spreads the people count (in the toolbox) evenly over this room, replacing "
                      "anyone already in it. Density limits: error above 1 person per "
                      f"{C.DENSITY_ERROR_SQFT} sq ft, warning above 1 per {C.DENSITY_WARN_SQFT} sq ft.")

    # ---------- selected area ----------
    def _region(self, sel):
        _k, level, r = sel
        lay = self.lay
        b = self._group("SELECTED AREA")
        self._read(b, "Size", f"{r[2] - r[0]} × {r[3] - r[1]} ft")
        self._read(b, "From", f"x {r[0]}, y {r[1]} ft")
        self._note(b, "Drag inside the box to move walls, obstacles, doors, and people in it.")

        def delete():
            inside = lambda q: q[0] >= r[0] and q[1] >= r[1] and q[2] <= r[2] and q[3] <= r[3]
            doors = [d for d in lay.doors if d.level == level and inside(d.rect())]

            def go():
                lay.levels[level].walls[r[1]:r[3], r[0]:r[2]] = False
                lay.obstacles = [o for o in lay.obstacles if not (o.level == level and inside(o.rect()))]
                lay.doors = [d for d in lay.doors if d not in doors]
                if len(lay.people):
                    p = lay.people
                    hit = (p[:, 0] == level) & (p[:, 1] >= r[0]) & (p[:, 1] < r[2]) & \
                          (p[:, 2] >= r[1]) & (p[:, 2] < r[3])
                    lay.remove_people(~hit)
            if doors:
                confirm(self.ui, "DELETE AREA",
                        f"This also removes {', '.join(d.label for d in doors)}. Continue?",
                        on_ok=lambda: (self._edit(go), self.ed.select(None)))
            else:
                self._edit(go)
                self.ed.select(None)
        self.ui.button(b, "DELETE CONTENTS", command=delete).pack(anchor="e", pady=(8, 0))

    # ---------- level ----------
    def _level(self):
        lay, i = self.lay, self.ed.level
        lv = lay.levels[i]
        b = self._group(f"LEVEL {i + 1}")
        self._text(b, "Name", lv.name, lambda v: self._edit(lambda: setattr(lv, "name", v)),
                   f"Level {i + 1} name", allow_blank=True)

        def check_height(v):
            old = lv.height
            lv.height = v
            try:
                for s in lay.stairs:
                    if s.upper - 1 == i:
                        reason = lay.stair_fits(s, exclude=s.id)
                        if reason:
                            return f"{s.label} would no longer fit: {reason}"
            finally:
                lv.height = old
            return None
        self._num(b, "Floor-to-floor", lv.height, *C.HEIGHT_RANGE_FT, "ft",
                  lambda v: self._edit(lambda: setattr(lv, "height", v)), check=check_height,
                  name=f"Level {i + 1} floor-to-floor height")

        def resize(width, depth):
            doors, obs, stairs, people = lay.resize_dependents(i, width, depth)
            lost = [d.label for d in doors] + [s.label for s in stairs]
            if obs:
                lost.append(f"{len(obs)} obstacle{'s' if len(obs) != 1 else ''}")
            if people:
                lost.append(f"{people:,} people")
            if lost:
                confirm(self.ui, "RESIZE FLOOR",
                        f"Making Level {i + 1} {width} × {depth} ft also removes what's outside it:",
                        bullets=lost, on_ok=lambda: self._do_resize(width, depth),
                        on_cancel=self.rebuild)
            else:
                self._do_resize(width, depth)
        fmax = lay.floor_max
        self._num(b, "Floor width", lv.width, C.FLOOR_MIN_FT, fmax, "ft",
                  lambda v: resize(v, lv.depth), whole=True, name=f"Level {i + 1} floor width")
        self._num(b, "Floor depth", lv.depth, C.FLOOR_MIN_FT, fmax, "ft",
                  lambda v: resize(lv.width, v), whole=True, name=f"Level {i + 1} floor depth")
        if len(lay.levels) > 1:
            self.ui.button(b, "DELETE LEVEL", command=self._delete_level).pack(anchor="e", pady=(8, 0))

    def _do_resize(self, width, depth):
        self._edit(lambda: self.lay.resize_level(self.ed.level, width, depth))
        self.map.fit()

    def _delete_level(self):
        lay, i = self.lay, self.ed.level
        doors, obs, stairs, people = lay.level_dependents(i)
        lost = []
        if doors:
            lost.append(", ".join(d.label for d in doors))
        if stairs:
            lost.append(", ".join(s.label for s in stairs) + " (on both levels)")
        if obs:
            lost.append(f"{len(obs)} obstacle{'s' if len(obs) != 1 else ''}")
        if people:
            lost.append(f"{people:,} people")

        def go():
            self.ed.selection = None
            self._edit(lambda: lay.delete_level(i))
            if self.ed.level != max(0, i - 1) and i > 0:
                self.ed.set_level(i - 1)
        msg = f"Delete Level {i + 1}? Levels above it move down one."
        if lost:
            msg += " This also removes:"
        confirm(self.ui, "DELETE LEVEL", msg, bullets=lost or None, on_ok=go, ok_label="DELETE")
