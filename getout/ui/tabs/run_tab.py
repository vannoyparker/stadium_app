"""Run tab: controls on top, the animated map, the ● REC chart and counters, and the
Emergency panel (emergency.py), which unlocks after a baseline run.

RUN shows the check-list first: errors block the run, warnings ask to confirm.
While a run is going, editing is locked; RESET unlocks it.
"""

import time
import tkinter as tk
from tkinter import ttk

from ...engine.inputs import parse_number
from ...engine.speed import group_size
from .. import fmt
from ..charts import RecorderChart
from ..dialogs import checklist, confirm
from ..run_map import RunMap
from ..theme import RECORDER, WAIT_COLORS, WAIT_LABELS
from ..widgets import ToggleGroup, ValidatedField, dashed_line



def build(ui, page, ctx):
    page.grid_columnconfigure(0, weight=1)
    page.grid_rowconfigure(1, weight=1)
    view = RunView(ui, page, ctx)
    ctx.run_view = view
    return view


class RunView:
    def __init__(self, ui, page, ctx):
        self.ui, self.ctx = ui, ctx
        self.ed, self.runs = ctx.editor, ctx.runs
        self._controls(page).grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(6, 4))
        self._map(page).grid(row=1, column=0, sticky="nsew", padx=(6, 4))
        self._side(page).grid(row=1, column=1, sticky="ns", padx=(0, 6))
        from ..emergency import EmergencyPanel
        self.emergency = EmergencyPanel(ui, page, ctx, self)
        self.emergency.group.grid(row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(4, 6))
        r = self.runs
        r.on("start", self._on_start)
        r.on("frame", self._on_frame)
        r.on("paused", self._sync_buttons)
        r.on("finished", self._on_finished)
        r.on("reset", self._on_reset)
        self.ed.on("layout", self._on_layout)
        self._blink()
        self._on_reset()

    # ---------------------------------------------------------------- controls
    def _controls(self, parent):
        ui = self.ui
        bar = ui.frame(parent)
        self.run_btn = ui.button(bar, "▶ RUN", command=self.press_run)
        self.run_btn.pack(side="left")
        self.pause_btn = ui.button(bar, "❚❚ PAUSE", disabled=True, command=self.runs.toggle_pause)
        self.pause_btn.pack(side="left", padx=4)
        self.reset_btn = ui.button(bar, "■ RESET", disabled=True, command=self.runs.reset)
        self.reset_btn.pack(side="left")

        ui.pixel(bar, "SPEED").pack(side="left", padx=(20, 6))
        speed_lbl = ui.label(bar, "5×", font="mono_bold", width=4)

        def set_speed(v):
            self.runs.speed = round(float(v))
            speed_lbl.configure(text=f"{self.runs.speed}×")
        scale = ttk.Scale(bar, from_=1, to=20, length=150, command=set_speed)
        scale.set(self.runs.speed)
        scale.pack(side="left")
        speed_lbl.pack(side="left", padx=(6, 0))

        ui.pixel(bar, "TARGET").pack(side="left", padx=(16, 6))

        def parse_target(t):
            if not t.strip():
                return None, None
            return parse_number(t, 0.5, 60, unit="min")

        def set_target(v):
            self.runs.target = v
        self.target = ValidatedField(bar, ui, "", None, parse_target, set_target, unit="min (optional)",
                                     width=6, label_width=0, name="Target evacuation time",
                                     report=self.ed.set_field_error, fmt=lambda v: "" if v is None else f"{v:g}")
        self.target.msg.configure(wraplength=180)
        self.target.pack(side="left", anchor="n")

        self.level_cb = ttk.Combobox(bar, state="readonly", width=16, font=ui.theme.fonts["mono"])
        self.level_cb.pack(side="right")
        self.level_cb.bind("<<ComboboxSelected>>", lambda _e: self.map.set_level(self.level_cb.current()))
        ui.button(bar, "FIT", command=lambda: self.map.fit()).pack(side="right", padx=6)
        ui.pixel(bar, "VIEW").pack(side="right", padx=(0, 6))
        return bar

    def press_run(self):
        if self.runs.running:
            return
        self.target.commit()
        problems = self.ed.run_checks()
        errors = [p for p in problems if p.kind == "error"]
        if errors:
            def back_to_build():
                self.ed.show_highlights(problems)
                self.ctx.show_tab("build")
            checklist(self.ui, problems, on_ok=back_to_build)
            return
        if problems:
            confirm(self.ui, "WARNINGS", f"{len(problems)} warning{'s' if len(problems) != 1 else ''}. "
                                         "Warnings let the run go ahead. Run anyway?",
                    bullets=[p.message for p in problems[:10]], on_ok=self.runs.start, ok_label="RUN", width=520)
            return
        self.runs.start()

    def _sync_buttons(self):
        st = self.runs.state
        self.run_btn.set_disabled(st in ("running", "paused"))
        self.pause_btn.set_disabled(st not in ("running", "paused"))
        self.pause_btn.set_text("▶ RESUME" if st == "paused" else "❚❚ PAUSE")
        self.reset_btn.set_disabled(st == "idle")

    def _levels(self):
        lay = self.map.lay
        self.level_cb.configure(values=[lay.level_title(i) for i in range(len(lay.levels))])
        if self.map.level >= len(lay.levels):
            self.map.level = 0
        self.level_cb.current(self.map.level)

    # ---------------------------------------------------------------- map
    def _map(self, parent):
        ui = self.ui
        holder = ui.sunken(parent, bg="map_outside")
        self.map_holder = holder
        canvas = ui.canvas(holder, bg="map_outside")
        canvas.pack(fill="both", expand=True)
        self.map = RunMap(ui, canvas, holder, self.runs, self.ed)
        legend = ui.theme.style(tk.Frame(holder, relief="raised", bd=2, padx=6, pady=4), bg="panel")
        legend.place(x=10, rely=1.0, y=-10, anchor="sw")
        ui.pixel(legend, "WAIT TIME", scale=1).pack(anchor="w", pady=(0, 3))
        for color, text in zip(WAIT_COLORS, WAIT_LABELS):
            row = ui.frame(legend)
            row.pack(anchor="w")
            tk.Frame(row, width=12, height=12, bg=color, highlightthickness=1,
                     highlightbackground="#1B1B1F").pack(side="left", pady=1)
            ui.label(row, " " + text, font="mono_small").pack(side="left")
        self.dot_lbl = ui.label(legend, "", font="mono_bold")
        self.status_lbl = ui.theme.style(tk.Label(holder, font=ui.theme.fonts["mono_bold"], padx=8, pady=4,
                                                  relief="raised", bd=2), bg="panel", fg="text")
        return holder

    def _show_dots(self, n_people):
        """'1 dot = N people' under the legend whenever people are grouped (more than 5,000)."""
        g = group_size(n_people)
        if g > 1:
            self.dot_lbl.configure(text=f"1 dot = {g} people")
            self.dot_lbl.pack(anchor="w", pady=(4, 0))
        else:
            self.dot_lbl.pack_forget()

    def _show_status(self, text, kind="prep"):
        self._status_kind = kind
        if text:
            self.status_lbl.configure(text=text)
            self.status_lbl.place(relx=0.5, y=10, anchor="n")
        else:
            self.status_lbl.place_forget()

    def flash(self, text):
        """A scenario event just started: name it over the map for a few seconds."""
        self._show_status("⚠ " + text.upper(), kind="flash")
        self._flash_n = getattr(self, "_flash_n", 0) + 1
        n = self._flash_n
        self.status_lbl.after(4000, lambda: self._show_status(None) if getattr(self, "_flash_n", 0) == n
                              and self._status_kind == "flash" else None)

    # ---------------------------------------------------------------- recorder + counters
    def _side(self, parent):
        ui = self.ui
        side = ui.frame(parent, width=440)
        side.pack_propagate(False)
        g = ui.group(side, "PEOPLE REMAINING")
        g.pack(fill="both", expand=True)
        head = ui.frame(g.body)
        head.pack(fill="x", pady=(0, 4))
        self.rec = tk.Label(head, bd=0)
        ui.theme.style(self.rec, bg="panel")
        self.rec.pack(side="left")
        self.rec_time = ui.label(head, "  00:00", font="mono_big")
        self.rec_time.pack(side="left")
        views = ToggleGroup(on_change=lambda b: self.chart.set_view(pct=b is pct_btn))
        pct_btn = ui.button(head, "%", toggle=True, group=views, padx=6)
        pct_btn.pack(side="right")
        ui.button(head, "COUNT", toggle=True, group=views, selected=True, padx=6).pack(side="right", padx=(0, 2))
        self.shown = ui.frame(g.body)
        self.shown.pack(fill="x", pady=(0, 4))
        frame = tk.Frame(g.body, relief="sunken", bd=2, bg=RECORDER["bg"])
        frame.pack(fill="both", expand=True)
        self.chart = RecorderChart(frame)
        self.chart.widget.pack(fill="both", expand=True)

        g = ui.group(side, "COUNTERS")
        g.pack(fill="x", pady=(6, 0))
        clock = ui.frame(g.body)
        clock.pack(fill="x")
        self.clock_px = ui.pixel(clock, "0 MIN 0 S", scale=3)
        self.clock_px.pack(side="left")
        self.clock_dec = ui.label(clock, "  (0.00 min)", fg="text_dim")
        self.clock_dec.pack(side="left", anchor="s")
        self.out_lbl = ui.readout(g.body, "People out", "0 people", label_width=18)
        self.out_lbl.pack(anchor="w", pady=(6, 1))
        self.rem_lbl = ui.readout(g.body, "People remaining", "", label_width=18)
        self.rem_lbl.pack(anchor="w", pady=1)
        self.level_rows = ui.frame(g.body)
        self.level_rows.pack(fill="x")
        return side

    def _set_readout(self, row, text):
        row.winfo_children()[1].configure(text=text)

    def _build_level_toggles(self, n_levels):
        for w in self.shown.winfo_children():
            w.destroy()
        self._show_vars = []
        for i, name in enumerate(["Total"] + [f"Level {k + 1}" for k in range(n_levels)]):
            v = tk.BooleanVar(value=True)
            cb = ttk.Checkbutton(self.shown, text=name, variable=v, command=self._apply_toggles)
            cb.pack(side="left", padx=(0, 8))
            self._show_vars.append(v)
        for w in self.level_rows.winfo_children():
            w.destroy()
        self._level_lbls = []
        for i in range(n_levels):
            row = self.ui.readout(self.level_rows, f"  Level {i + 1}", "", label_width=18)
            row.pack(anchor="w", pady=1)
            self._level_lbls.append(row)

    def _apply_toggles(self):
        self.chart.set_view(show=[v.get() for v in self._show_vars])

    def _counters(self, t_s, out, n, level_now):
        m = t_s / 60
        self.rec_time.configure(text="  " + fmt.clock(m))
        self.clock_px.set_text(fmt.min_sec(m).upper())
        self.clock_dec.configure(text=f"  {fmt.decimal(m)}")
        rem = n - out
        pct = 100 * rem / n if n else 0
        self._set_readout(self.out_lbl, f"{out:,} people")
        self._set_readout(self.rem_lbl, f"{rem:,} people ({pct:.0f}%)")
        for i, row in enumerate(self._level_lbls):
            c = level_now[i] if i < len(level_now) else 0
            self._set_readout(row, f"{c:,} people ({100 * c / n:.0f}%)" if n else "0 people")

    def _blink(self):
        if not self.rec.winfo_exists():
            return
        st = self.runs.state
        on = getattr(self, "_rec_on", True)
        if st in ("running", "paused"):
            self._rec_on = not on if st == "running" else True
            dot = RECORDER["rec"] if self._rec_on else self.ui.theme["panel"]
            img = self.ui.art.compose([self.ui.art.text("●", dot, 2), self.ui.art.text("REC", self.ui.theme["text"], 2)],
                                      gap=4, key=("rec", dot, self.ui.theme["text"]))
        elif st == "finished":
            img = self.ui.art.compose([self.ui.art.text("■", self.ui.theme["text"], 2),
                                       self.ui.art.text("STOPPED", self.ui.theme["text"], 2)],
                                      gap=4, key=("stopped", self.ui.theme["text"]))
        else:
            img = self.ui.art.compose([self.ui.art.text("●", self.ui.theme["text_dim"], 2),
                                       self.ui.art.text("READY", self.ui.theme["text_dim"], 2)],
                                      gap=4, key=("ready", self.ui.theme["text_dim"]))
        self.rec.configure(image=img)
        self.rec.image = img
        self.rec.after(500, self._blink)

    # ---------------------------------------------------------------- controller events
    def _on_start(self):
        lay = self.runs.layout
        self._build_level_toggles(len(lay.levels))
        self.chart.reset(len(lay.people), len(lay.levels))
        self._show_dots(len(lay.people))
        self._show_status("PREPARING ROUTES…")
        self._sync_buttons()
        self._levels()
        self.map.redraw(force=True)
        self._last_points = 0

    def _on_frame(self, snap, force=False):
        """Every frame redraws the map; counters refresh ~7 times a second and the
        recorder ~2.5 times a second, so the animation stays smooth at 20×."""
        if self.status_lbl.winfo_ismapped() and getattr(self, "_status_kind", "") == "prep":
            self._show_status(None)
        self.map.redraw()
        now = time.perf_counter()
        if force or now - getattr(self, "_last_counters", 0) >= 0.15:
            self._last_counters = now
            self._counters(snap["t"], snap["out"], snap.get("n", len(snap["x"])), snap["level_now"])
        if (force or now - getattr(self, "_last_chart", 0) >= 0.4) and \
                len(snap["times_s"]) != getattr(self, "_last_points", 0):
            self._last_chart = now
            self._last_points = len(snap["times_s"])
            self.chart.update(snap["times_s"], snap["remaining"], snap["by_level"])

    def _on_finished(self, entry):
        res = entry["results"]
        snap = self.runs.snap
        if snap:
            self._on_frame(snap, force=True)
        self.chart.update(res.times_s, res.remaining, res.remaining_by_level)
        self._sync_buttons()
        self.map.redraw(force=True)
        self.ui.root.after(1200, lambda: self.ctx.show_tab("report"))

    def _on_reset(self):
        lay = self.ed.layout
        self._build_level_toggles(len(lay.levels))
        self.chart.reset(len(lay.people), len(lay.levels))
        self._show_dots(len(lay.people))
        self._show_status(None)
        self._counters(0, 0, len(lay.people), [int((lay.people[:, 0] == i).sum()) if len(lay.people) else 0
                                               for i in range(len(lay.levels))])
        self._sync_buttons()
        self._levels()
        self.map.redraw(force=True)

    def _on_layout(self):
        if not self.rec.winfo_exists():
            return False
        if not self.runs.running:
            if self.runs.state == "finished":
                self.runs.state = "idle"      # the results stay in the Report tab, greyed out
                self._sync_buttons()
            self._on_reset()
        return True
