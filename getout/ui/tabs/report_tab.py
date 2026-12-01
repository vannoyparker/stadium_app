"""Report tab: the final report for the latest run (spec.md, Outputs -> Final report).

Once the layout is edited, the results grey out with "Layout changed — run again".
Block 4 is the heat map Replay player (replay.py); block 6a compares a scenario
run with its baseline.
"""

import tkinter as tk
from tkinter import filedialog, ttk

import numpy as np
from PIL import ImageTk

from ...engine.constants import SFPE_STAIRS
from .. import fmt
from ..charts import RemainingChart
from ..dialogs import error, info
from ..print_report import open_file, write_pdf
from ..replay import HeatReplay
from ..render import render_view
from ..runner import label_spots, rank_bottlenecks
from ..theme import STATUS
from ..widgets import Badge, ScrollFrame, ToggleGroup

DELAY_COLORS = ["#56B4E9", "#9AD0C2", "#F0E442", "#E69F00", "#D55E00"]   # low -> high, colorblind-safe


def build(ui, page, ctx):
    view = ReportView(ui, page, ctx)
    ctx.report_view = view
    return view


def mmss(minutes):
    if minutes is None:
        return "—"
    total = round(minutes * 60)
    return f"{total // 60}:{total % 60:02d}"


def delay_color(wait, worst):
    if worst <= 0:
        return DELAY_COLORS[0]
    return DELAY_COLORS[min(4, int(4.999 * wait / worst))]


class ReportView:
    def __init__(self, ui, page, ctx):
        self.ui, self.ctx, self.page = ui, ctx, page
        self.ed, self.runs = ctx.editor, ctx.runs
        self.scroll = ScrollFrame(page, ui)
        self.scroll.pack(fill="both", expand=True, padx=6, pady=6)
        self._dim = False
        self.selected = None
        self.shown = None               # a run picked in the header (None = the latest)
        self.runs.on("finished", lambda _e: (setattr(self, "shown", None), self.rebuild()))
        self.ed.on("layout", self._on_layout)
        ui.theme.listen(lambda: self.rebuild() if self.page.winfo_exists() else False)
        self.rebuild()

    def _entry(self):
        if self.shown is not None and any(e is self.shown for e in self.runs.history):
            return self.shown
        return self.runs.current

    def _on_layout(self):
        if not self.page.winfo_exists():
            return False
        cur = self._entry()
        dim = cur is not None and cur["version"] != self.ed.version
        if dim != self._dim:
            self.rebuild()
        return True

    # ---------------------------------------------------------------- build
    def rebuild(self):
        root = self.scroll.inner
        for w in root.winfo_children():
            w.destroy()
        entry = self._entry()
        ui = self.ui
        if getattr(self, "replay", None) is not None:
            self.replay.pause()
        if entry is None:
            box = ui.frame(root)
            box.pack(fill="both", expand=True, pady=60)
            ui.pixel(box, "NO RESULTS YET", scale=3, fg="text_dim").pack()
            ui.label(box, "Run the evacuation on the Run tab; the report opens here when it ends.",
                     fg="text_dim").pack(pady=(10, 0))
            self._dim = False
            return
        self._dim = entry["version"] != self.ed.version
        self.entry = entry
        self.res = entry["results"]
        root.grid_columnconfigure((0, 1), weight=1, uniform="col")
        row = 0
        if self._dim:
            banner = tk.Frame(root, bg=STATUS["warning"], padx=10, pady=6)
            banner.grid(row=row, column=0, columnspan=2, sticky="ew", padx=4, pady=(0, 6))
            tk.Label(banner, text="⚠  Layout changed — run again. These results are from the layout before "
                                  "your edits.", bg=STATUS["warning"], fg="#1B1B1F",
                     font=ui.theme.fonts["mono_bold"]).pack(anchor="w")
            row += 1
        self._header(root).grid(row=row, column=0, columnspan=2, sticky="ew", padx=4, pady=(0, 4))
        self._times(root).grid(row=row + 1, column=0, sticky="nsew", padx=4, pady=2)
        self._chart(root).grid(row=row + 1, column=1, rowspan=2, sticky="nsew", padx=4, pady=2)
        self._problems(root).grid(row=row + 2, column=0, sticky="nsew", padx=4, pady=2)
        self._bottlenecks(root).grid(row=row + 3, column=0, columnspan=2, sticky="ew", padx=4, pady=2)
        self._heatmap(root).grid(row=row + 4, column=0, columnspan=2, sticky="ew", padx=4, pady=2)
        self._scenario(root).grid(row=row + 5, column=0, columnspan=2, sticky="ew", padx=4, pady=2)
        self._details(root).grid(row=row + 6, column=0, columnspan=2, sticky="ew", padx=4, pady=(2, 8))

    def _fg(self):
        return "text_dim" if self._dim else "text"

    # ---------------------------------------------------------------- header
    def _header(self, parent):
        ui, e = self.ui, self.entry
        bar = ui.frame(parent)
        ui.pixel(bar, "FINAL REPORT", scale=3, fg=self._fg()).pack(side="left")
        kind = "Scenario" if e.get("scenario") else "Baseline"
        ui.label(bar, f"   {e['name']} ({kind}) · {e['time']:%H:%M} · {e['layout'].mode.title()} mode · "
                      f"{e['summary']}",
                 fg="text_dim").pack(side="left", anchor="s")
        ui.button(bar, "PRINT REPORT", command=self.print_report).pack(side="right")
        hist = self.runs.history
        if len(hist) > 1:
            cb = ttk.Combobox(bar, values=[h["name"] for h in hist], state="readonly", width=18,
                              font=ui.theme.fonts["mono"])
            cb.current(next(i for i, h in enumerate(hist) if h is e))

            def pick(_e):
                self.shown = hist[cb.current()]
                self.selected = None
                self.rebuild()
            cb.bind("<<ComboboxSelected>>", pick)
            cb.pack(side="right", padx=8)
            ui.label(bar, "Show run", font="mono_small").pack(side="right")
        return bar

    def print_report(self):
        e = self.entry
        default = f"GETOUT report {e['time']:%Y-%m-%d %H%M}.pdf"
        path = filedialog.asksaveasfilename(parent=self.ui.root, title="Save the report as a PDF",
                                            defaultextension=".pdf", initialfile=default,
                                            filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        try:
            write_pdf(e, path)
        except Exception as ex:      # noqa: BLE001
            error(self.ui, "CAN'T SAVE REPORT", f"The PDF couldn't be saved: {ex}")
            return
        if not open_file(path):
            info(self.ui, "REPORT SAVED", f"Saved to {path}. Open it in a PDF viewer to print it.")

    # ---------------------------------------------------------------- 1. times
    def _times(self, parent):
        ui, res, e = self.ui, self.res, self.entry
        g = ui.group(parent, "1  EVACUATION TIMES")
        top = ui.frame(g.body)
        top.pack(fill="x")
        left = ui.frame(top)
        left.pack(side="left", fill="x", expand=True)
        ui.label(left, "t100 · everyone in shelter" if res.shelter else "t100 · everyone out",
                 fg="text_dim").pack(anchor="w")
        if res.t100 is not None:
            ui.pixel(left, fmt.min_sec(res.t100).upper(), scale=4, fg=self._fg()).pack(anchor="w", pady=(2, 0))
            ui.label(left, fmt.decimal(res.t100), fg="text_dim").pack(anchor="w")
        else:
            ui.pixel(left, "NOT EVERYONE", scale=3, fg=self._fg()).pack(anchor="w", pady=(2, 0))
            ui.label(left, f"{res.stuck:,} people never got out (see Problems)", fg="text_dim").pack(anchor="w")
        right = ui.frame(top)
        right.pack(side="right", anchor="n")
        if e["badge"]:
            Badge(right, ui, e["badge"]).pack(anchor="e")
            ui.label(right, f"target {fmt.min_sec(e['target'])} {fmt.decimal(e['target'])}",
                     font="mono_small", fg="text_dim").pack(anchor="e", pady=(4, 0))
        else:
            ui.label(right, "No target time set", font="mono_small", fg="text_dim").pack(anchor="e")
        row = ui.frame(g.body)
        row.pack(fill="x", pady=(10, 0))
        for name, val in (("t50 · half out", res.t50), ("t90 · 90% out", res.t90)):
            cell = ui.sunken(row, bg="panel", padx=8, pady=4)
            cell.pack(side="left", fill="x", expand=True, padx=(0, 6))
            ui.label(cell, name, fg="text_dim", font="mono_small").pack(anchor="w")
            ui.label(cell, fmt.min_sec(val) if val is not None else "—", font="mono_big", fg=self._fg()).pack(anchor="w")
            ui.label(cell, fmt.decimal(val) if val is not None else "", fg="text_dim", font="mono_small").pack(anchor="w")
        ui.label(g.body, "Counted from the alarm, so pre-movement time is included.", font="mono_small",
                 fg="text_dim").pack(anchor="w", pady=(6, 0))
        return g

    # ---------------------------------------------------------------- 2. bottlenecks
    def _bottlenecks(self, parent):
        ui, res = self.ui, self.res
        g = ui.group(parent, "2  BOTTLENECK MAP")
        ranked = rank_bottlenecks(res)
        self.ranked = ranked
        worst_wait = max((b["longest_wait_min"] for b in ranked), default=0)
        self.worst_label = ranked[0]["label"] if ranked and ranked[0]["through"] else None
        lay = self.entry["layout"]
        top = ui.frame(g.body)
        top.pack(fill="x")
        left = ui.frame(top)
        left.pack(side="left", anchor="n")
        if len(lay.levels) > 1:
            row = ui.frame(left)
            row.pack(anchor="w", pady=(0, 4))
            ui.label(row, "Level ", font="mono_small").pack(side="left")
            cb = ttk.Combobox(row, values=[lay.level_title(i) for i in range(len(lay.levels))], state="readonly",
                              width=16, font=ui.theme.fonts["mono"])
            worst_lv = next((b["level"] for b in ranked if b["label"] == self.worst_label), 0)
            cb.current(worst_lv)
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda _e: self._draw_bn_map(cb.current()))
            self.bn_level = worst_lv
        else:
            self.bn_level = 0
        holder = ui.sunken(left, bg="map_outside")
        holder.pack()
        self.bn_canvas = ui.canvas(holder, bg="map_outside", width=380, height=300)
        self.bn_canvas.pack()
        self.bn_canvas.bind("<ButtonRelease-1>", self._click_map)
        legend = ui.frame(left)
        legend.pack(anchor="w", pady=(4, 0))
        ui.label(legend, "Delay caused: low ", font="mono_small", fg="text_dim").pack(side="left")
        for c in DELAY_COLORS:
            tk.Frame(legend, width=18, height=12, bg=c, highlightthickness=1,
                     highlightbackground="#1B1B1F").pack(side="left")
        ui.label(legend, " high   #1 = worst, outlined", font="mono_small", fg="text_dim").pack(side="left")

        right = ui.frame(top)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        cols = ("label", "through", "width", "flow", "busy", "wait", "last")
        heads = ("Label", "People through", "Clear width (ft)", "Average flow (people/min)", "Busy %",
                 "Longest wait (min:s)", "Last person through (min:s)")
        widths = (90, 110, 120, 180, 70, 150, 200)
        tv = ttk.Treeview(right, columns=cols, show="headings", height=min(10, max(3, len(ranked))))
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c == "label" else "e", stretch=True)
        for k, b in enumerate(ranked):
            tag = f"#1 {b['label']}" if b["label"] == self.worst_label else b["label"]
            tv.insert("", "end", iid=b["label"], values=(
                tag, f"{b['through']:,}", f"{b['clear_width_ft']:.1f}", f"{round(b['avg_flow']):,}",
                f"{b['busy_pct']:.0f}%", mmss(b["longest_wait_min"]), mmss(b["last_through_min"])))
        tv.pack(fill="both", expand=True)
        tv.bind("<<TreeviewSelect>>", lambda _e: self._select(tv.selection()[0] if tv.selection() else None,
                                                              from_table=True))
        self.bn_table = tv
        ui.label(right, "Ranked by the time each one needs to let its people through at full capacity "
                        "(people through ÷ capacity), so #1 is the one that holds the evacuation back; ties go "
                        "to the longest wait. Labels are colored by the longest wait. Click a row or a label "
                        "on the map to highlight it in both places.", font="mono_small", fg="text_dim",
                 justify="left", wraplength=760).pack(anchor="w", pady=(4, 0))
        self._worst_wait = worst_wait
        self.bn_canvas.after_idle(lambda: self._draw_bn_map(self.bn_level))
        return g

    def _draw_bn_map(self, level):
        self.bn_level = level
        c = self.bn_canvas
        if not c.winfo_exists():
            return
        lay = self.entry["layout"]
        p = self.ui.theme.p
        lv = lay.levels[level]
        cw, ch = int(c["width"]), int(c["height"])
        s = max(1, min((cw - 30) // lv.width, (ch - 40) // lv.depth))
        img = render_view(lay, level, p, s, (0, 0, lv.width, lv.depth), show_people=False)
        if self._dim:
            img = img.convert("L").convert("RGB")
        self._bn_photo = ImageTk.PhotoImage(img, master=c)
        c.delete("all")
        ox, oy = (cw - lv.width * s) // 2, (ch - lv.depth * s) // 2
        c.create_image(ox, oy, image=self._bn_photo, anchor="nw")
        self._bn_hits = {}
        stats = {b["label"]: b for b in self.res.bottlenecks}
        font = self.ui.theme.fonts["mono_small"]
        items = label_spots(lay, level, self.ranked)
        if self.selected and self.selected not in {i[0] for i in items}:
            for o in lay.voms + lay.aisles:          # a vomitory or aisle picked in the table
                if o.level == level and o.label == self.selected:
                    x0, y0, x1, y1 = o.rect()
                    items.append((o.label, (x0 + x1) / 2, (y0 + y1) / 2))
        for label, mx, my in items:
            b = stats.get(label)
            wait = b["longest_wait_min"] if b else 0
            color = "#BBBBBB" if self._dim else delay_color(wait, self._worst_wait)
            x, y = ox + mx * s, oy + my * s
            text = ("#1 " if label == self.worst_label else "") + label
            t = c.create_text(x, y, text=text, font=font, fill="#1B1B1F")
            bx = c.bbox(t)
            sel = label == self.selected
            r = c.create_rectangle(bx[0] - 4, bx[1] - 2, bx[2] + 4, bx[3] + 2, fill=color,
                                   outline=p["select_bg"] if sel else "#1B1B1F", width=3 if sel else 1)
            c.tag_lower(r, t)
            if label == self.worst_label:
                c.create_rectangle(bx[0] - 8, bx[1] - 6, bx[2] + 8, bx[3] + 6, outline=STATUS["FAIL"], width=3)
            self._bn_hits[label] = (bx[0] - 8, bx[1] - 6, bx[2] + 8, bx[3] + 6)

    def _click_map(self, e):
        for label, (x0, y0, x1, y1) in self._bn_hits.items():
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                self._select(label)
                return

    def _select(self, label, from_table=False):
        if label is None or label == self.selected:
            return
        self.selected = label
        if not from_table and self.bn_table.exists(label):
            self.bn_table.selection_set(label)
            self.bn_table.see(label)
        self._draw_bn_map(self.bn_level)

    # ---------------------------------------------------------------- 3. chart
    def _chart(self, parent):
        ui, res, e = self.ui, self.res, self.entry
        g = ui.group(parent, "3  PEOPLE REMAINING")
        head = ui.frame(g.body)
        head.pack(fill="x", pady=(0, 4))
        state = {"pct": False}
        n_lv = len(res.remaining_by_level)
        vars_ = [tk.BooleanVar(value=True) for _ in range(n_lv + 1)]

        def redraw():
            chart.draw(res, e["target"], pct=state["pct"], show=[v.get() for v in vars_], dim=self._dim)
        views = ToggleGroup(on_change=lambda b: (state.update(pct=b is pct_btn), redraw()))
        pct_btn = ui.button(head, "%", toggle=True, group=views, padx=6)
        pct_btn.pack(side="right")
        ui.button(head, "COUNT", toggle=True, group=views, selected=True, padx=6).pack(side="right", padx=(0, 2))
        names = ["Total"] + ([f"Level {i + 1}" for i in range(n_lv)] if n_lv > 1 else [])
        for i, name in enumerate(names):
            ttk.Checkbutton(head, text=name, variable=vars_[i], command=redraw).pack(side="left", padx=(0, 8))
        holder = ui.sunken(g.body)
        holder.pack(fill="both", expand=True)
        chart = RemainingChart(holder, ui.theme.p)
        chart.widget.pack(fill="both", expand=True)
        redraw()
        return g

    # ---------------------------------------------------------------- 4. heat map replay
    def _heatmap(self, parent):
        g = self.ui.group(parent, "4  CONGESTION HEAT MAP REPLAY")
        self.replay = HeatReplay(self.ui, g.body, self.entry, dim=self._dim)
        self.replay.frame.pack(fill="x")
        return g

    # ---------------------------------------------------------------- 6a. scenario results
    def _scenario(self, parent):
        ui, e, res = self.ui, self.entry, self.res
        g = ui.group(parent, "6A  SCENARIO RESULTS")
        if not e.get("scenario"):
            ui.label(g.body, "Scenario runs only. This is a baseline run: add events in the Run tab's Emergency "
                             "panel and press RUN SCENARIO to compare.", fg="text_dim").pack(anchor="w")
            return g
        from ...engine.scenario import describe
        lay = e["layout"]
        base = e.get("baseline")
        top = ui.frame(g.body)
        top.pack(fill="x")
        left = ui.frame(top)
        left.pack(side="left", anchor="n")
        ui.pixel(left, e["name"].upper(), scale=2, fg=self._fg()).pack(anchor="w")
        events = e.get("events") or []
        ui.label(left, f"{len(events)} event{'s' if len(events) != 1 else ''} · compared with "
                       f"{base['name'] if base else 'the baseline'}", fg="text_dim").pack(anchor="w", pady=(2, 6))
        tv = ttk.Treeview(left, columns=("type", "where", "start"), show="headings",
                          height=max(1, min(10, len(events))))
        for c, h, w in (("type", "Event", 150), ("where", "Location", 200), ("start", "Starts", 70)):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w")
        for ev in sorted(events, key=lambda ev: ev.start):
            tv.insert("", "end", values=(ev.name, describe(lay, ev), mmss(ev.start)))
        if events:
            tv.pack(anchor="w")
        else:
            ui.label(left, "No events: the results are exactly the baseline's.").pack(anchor="w")
        if res.log:
            ui.label(left, "Messages during the run:", font="mono_bold").pack(anchor="w", pady=(6, 0))
            for _t, text in res.log[:10]:
                ui.label(left, "  " + text, font="mono_small").pack(anchor="w")

        right = ui.frame(top)
        right.pack(side="left", fill="both", expand=True, padx=(16, 0))
        rows = scenario_rows(base["results"] if base else None, res, base["worst"] if base else "—", e["worst"])
        tv = ttk.Treeview(right, columns=("v", "b", "s", "d"), show="headings", height=len(rows))
        for c, h, w in (("v", "", 230), ("b", "Baseline", 120), ("s", "Scenario", 120), ("d", "Change", 150)):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c == "v" else "e")
        for r in rows:
            tv.insert("", "end", values=r)
        tv.pack(anchor="w", fill="x")
        if res.shelter:
            ui.label(right, "Severe weather: the scenario's times are time to shelter.", font="mono_small",
                     fg="text_dim").pack(anchor="w", pady=(4, 0))
        return g

    # ---------------------------------------------------------------- 6. problems
    def _problems(self, parent):
        ui, res = self.ui, self.res
        g = ui.group(parent, "6  PROBLEMS")
        if not res.stuck and not res.stopped_reason:
            row = ui.frame(g.body)
            row.pack(anchor="w")
            ui.theme.style(tk.Label(row, image=ui.art.icon("info", 1), bd=0), bg="panel").pack(side="left")
            ui.label(row, "  No trapped people. The run finished normally.").pack(side="left")
            return g
        reasons = {"time limit": "it reached the 120 min limit",
                   "no movement": "nobody moved for 60 s",
                   "conservation error": "people were created or lost (an internal error)"}
        if res.stopped_reason:
            row = ui.frame(g.body)
            row.pack(anchor="w")
            ui.theme.style(tk.Label(row, image=ui.art.icon("err", 1), bd=0), bg="panel").pack(side="left")
            ui.label(row, f"  The run stopped early: {reasons.get(res.stopped_reason, res.stopped_reason)}.",
                     font="mono_bold").pack(side="left")
        if res.stuck:
            ui.label(g.body, f"{res.stuck:,} people never got out:", fg=self._fg()).pack(anchor="w", pady=(6, 2))
            groups = {}
            for lv, x, y in res.stuck_where:
                groups.setdefault((lv, int(x) // 10, int(y) // 10), []).append((x, y))
            for (lv, _gx, _gy), pts in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:6]:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                cx, cy = float(np.mean(xs)), float(np.mean(ys))
                row = ui.frame(g.body)
                row.pack(anchor="w", pady=1)
                ui.label(row, f"  {len(pts)} on Level {lv + 1} near x {cx:.0f} ft, y {cy:.0f} ft  ",
                         font="mono_small").pack(side="left")
                ui.button(row, "SHOW ON MAP", scale=1, padx=4, pady=1,
                          command=lambda lv=lv, cx=cx, cy=cy: self.ctx.show_on_run_map(lv, cx, cy)).pack(side="left")
        return g

    # ---------------------------------------------------------------- 5. details
    def _details(self, parent):
        ui, res, e = self.ui, self.res, self.entry
        lay = e["layout"]
        g = ui.group(parent, "5  DETAILS")
        body = ui.frame(g.body)
        opened = {"v": False}
        btn = ui.button(g.body, "▶ SHOW DETAILS", anchor="w")

        def toggle():
            opened["v"] = not opened["v"]
            btn.set_text("◀ HIDE DETAILS" if opened["v"] else "▶ SHOW DETAILS")
            if opened["v"]:
                body.pack(fill="x", pady=(6, 0))
            else:
                body.pack_forget()
        btn.command = toggle
        btn.pack(anchor="w")
        body.grid_columnconfigure((0, 1, 2), weight=1, uniform="d")
        LW = 21

        c1 = ui.frame(body)
        c1.grid(row=0, column=0, sticky="nw")
        ui.label(c1, "Walking time (unimpeded)", font="mono_bold").pack(anchor="w")
        f = lambda m: f"{fmt.min_sec(m)} {fmt.decimal(m)}" if m is not None else "—"
        for k, v in (("Nearest person", f(res.walk_nearest_min)), ("Farthest person", f(res.walk_farthest_min)),
                     ("Avg travel distance", f"{res.travel_avg_ft:.1f} ft" if res.travel_avg_ft is not None else "—"),
                     ("Max travel distance", f"{res.travel_max_ft:.1f} ft" if res.travel_max_ft is not None else "—")):
            ui.readout(c1, k, v, label_width=LW).pack(anchor="w")
        ui.label(c1, "\nTime each level emptied", font="mono_bold").pack(anchor="w")
        for i, m in enumerate(res.level_empty_min):
            ui.readout(c1, lay.level_title(i)[:LW], f(m) if m is not None else "not emptied",
                       label_width=LW).pack(anchor="w")

        c2 = ui.frame(body)
        c2.grid(row=0, column=1, sticky="nw", padx=8)
        ui.label(c2, "NFPA 101 capacity check", font="mono_bold").pack(anchor="w")
        ui.label(c2, "Informational, not a code review.", font="mono_small", fg="text_dim").pack(anchor="w")
        tv = ttk.Treeview(c2, columns=("r", "p", "req", "prov", "res"), show="headings",
                          height=max(1, min(8, len(res.nfpa))))
        for c, h, w in (("r", "Route", 70), ("p", "People", 60), ("req", "Required width", 150),
                        ("prov", "Provided", 70), ("res", "Result", 60)):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w")
        for r in res.nfpa:
            tv.insert("", "end", values=(r["route"], f"{r['people']:,}",
                                         f"{r['required_ft']:.1f} ft ({r['required_in']:.0f} in)",
                                         f"{r['provided_ft']:.1f} ft", "PASS" if r["passes"] else "FAIL"))
        tv.pack(anchor="w", pady=(4, 0))
        ui.label(c2, "0.2 in per person on level routes and doors, 0.3 in on stairs (standard capacity factors, "
                     "not the smoke-protected assembly seating tables).", font="mono_small", fg="text_dim",
                 justify="left", wraplength=300).pack(anchor="w", pady=(4, 0))

        c3 = ui.frame(body)
        c3.grid(row=0, column=2, sticky="nw")
        ui.label(c3, "Assumptions used", font="mono_bold").pack(anchor="w")
        for k, v in assumptions(e):
            ui.readout(c3, k[:LW], v, label_width=LW).pack(anchor="w")
        return g


def assumptions(entry):
    """(name, value) rows: flow rates, walking speeds, stair rows, pre-movement, dot size, target.
    Values shared by every door (or stair, vomitory, aisle) are shown once."""
    lay = entry["layout"]
    rows = []

    def group(items, what, value, unit):
        if not items:
            return
        vals = [value(o) for o in items]
        if len(set(vals)) == 1:
            name = f"{what} ({len(items)})" if len(items) > 1 else f"{items[0].label}"
            rows.append((f"{name} {unit[0]}", f"{vals[0]:g} {unit[1]}" if isinstance(vals[0], (int, float))
                         else vals[0]))
        else:
            for o, v in zip(items, vals):
                rows.append((f"{o.label} {unit[0]}", f"{v:g} {unit[1]}" if isinstance(v, (int, float)) else v))

    group(lay.doors, "All doors", lambda d: d.flow, ("flow", "p/ft/min"))
    group(lay.stairs, "All stairs", lambda s: s.flow_value(), ("flow", "p/ft/min"))
    group(lay.voms, "All vomitories", lambda v: v.flow, ("flow", "p/ft/min"))
    group(lay.aisles, "All aisles", lambda a: a.flow_value(), ("flow", "p/ft/min"))
    rows.append(("Walking speed (flat)", f"{lay.walk_speed:g} ft/s"))
    group(lay.stairs, "All stairs", lambda s: s.speed_value(), ("speed", "ft/s"))
    group(lay.stairs, "All stairs", lambda s: SFPE_STAIRS[s.row]["label"], ("stair row", ""))
    if lay.aisles:
        a = lay.aisles[0]
        rows.append(("Aisle steps", f"{a.riser:.1f} / {a.tread:.1f} in ({SFPE_STAIRS[a.row]['label']} row)"))
        group(lay.aisles, "All aisles", lambda x: x.speed_value(), ("speed", "ft/s"))
    rows.append(("Pre-movement time", f"{fmt.min_sec(lay.premove_min)} ({lay.premove_min:.2f} min)"))
    g = getattr(entry["results"], "group", 1)
    rows.append(("Dot group size", "1 person per dot" if g == 1 else f"1 dot = {g} people"))
    if entry["target"] is not None:
        rows.append(("Target time", f"{fmt.min_sec(entry['target'])} ({entry['target']:.2f} min)"))
    return rows


def scenario_rows(b, s, b_worst, s_worst):
    """Baseline vs scenario rows: (value, baseline, scenario, change)."""
    def t(v):
        return mmss(v) if v is not None else "not all out"

    def change(x, y):
        if x is None or y is None:
            return "—"
        d = y - x
        pct = f" ({100 * d / x:+.0f}%)" if x else ""
        return f"{'+' if d >= 0 else '−'}{mmss(abs(d))}{pct}"
    tname = "to shelter" if s.shelter else "out"
    rows = []
    for name, key in (("t50 · half", "t50"), ("t90 · 90%", "t90"), ("t100 · everyone", "t100")):
        x = getattr(b, key) if b else None
        y = getattr(s, key)
        rows.append((f"{name} {tname}", t(x) if b else "—", t(y), change(x, y)))
    gb = lambda attr, f=str: f(getattr(b, attr)) if b else "—"
    rows += [
        ("People trapped", gb("stuck", lambda v: f"{v:,}"), f"{s.stuck:,}",
         f"{s.stuck - b.stuck:+,}" if b else "—"),
        ("People overtaken by fire", "0", f"{s.overtaken:,}", f"{s.overtaken:+,}"),
        ("Smoke exposure: people", "0", f"{s.smoke_exposed:,}", f"{s.smoke_exposed:+,}"),
        ("Smoke exposure: avg / max", "—", f"{mmss(s.smoke_avg_s / 60)} / {mmss(s.smoke_max_s / 60)}", ""),
        ("#1 bottleneck", b_worst, s_worst, ""),
        ("Crush-risk hotspots", gb("hotspots", lambda v: str(len(v))), str(len(s.hotspots)),
         f"{len(s.hotspots) - len(b.hotspots):+d}" if b else "—"),
    ]
    return rows
