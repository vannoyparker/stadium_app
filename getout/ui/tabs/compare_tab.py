"""Compare tab: the last 5 runs as Cards, a Table, and an overlaid Chart.

The run history is kept in memory only and is cleared when the app closes.
"""

import tkinter as tk
from tkinter import ttk

from .. import fmt
from ..charts import CompareChart
from ..theme import RUN_COLORS
from ..widgets import Badge, Pages, TabBar


def build(ui, page, ctx):
    return CompareView(ui, page, ctx)


class CompareView:
    def __init__(self, ui, page, ctx):
        self.ui, self.page, self.runs = ui, page, ctx.runs
        head = ui.frame(page)
        head.pack(fill="x", padx=8, pady=(8, 0))
        ui.pixel(head, "LAST 5 RUNS", scale=3).pack(side="left")
        ui.label(head, "   kept in memory only, cleared when the app closes", fg="text_dim").pack(side="left", anchor="s")
        bar = TabBar(page, ui, on_select=lambda key: self.pages.show(key), bg="panel")
        for key, text in (("cards", "CARDS"), ("table", "TABLE"), ("chart", "CHART")):
            bar.add(key, text)
        bar.pack(fill="x", padx=8, pady=(8, 0))
        holder = ui.frame(page, relief="raised", bd=2)
        holder.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.pages = Pages(holder, ui)
        self.pages.pack(fill="both", expand=True, padx=6, pady=6)
        self.cards = self.pages.add("cards")
        self.table = self.pages.add("table")
        self.chart_page = self.pages.add("chart")
        self.chart = CompareChart(self.chart_page, ui.theme.p)
        self.chart.widget.pack(fill="both", expand=True)
        bar.select("cards")
        self.runs.on("history", self.rebuild)
        ui.theme.listen(lambda: self.rebuild() if page.winfo_exists() else False)
        self.rebuild()

    def rebuild(self):
        runs = self.runs.history
        for frame in (self.cards, self.table):
            for w in frame.winfo_children():
                w.destroy()
        if not runs:
            for frame in (self.cards, self.table):
                self.ui.label(frame, "No runs yet. Finished runs appear here (the last 5).",
                              fg="text_dim").pack(pady=40)
        else:
            self._cards(runs)
            self._table(runs)
        self.chart.p = self.ui.theme.p
        self.chart.draw(runs)

    def _cards(self, runs):
        ui = self.ui
        for i, run in enumerate(runs):
            res = run["results"]
            self.cards.grid_columnconfigure(i, weight=1, uniform="card")
            card = ui.frame(self.cards, relief="raised", bd=2, padx=10, pady=8)
            card.grid(row=0, column=i, sticky="new", padx=4, pady=4)
            tk.Frame(card, bg=RUN_COLORS[i % 5], height=6).pack(fill="x", pady=(0, 6))
            ui.pixel(card, run["name"].upper(), scale=2).pack(anchor="w")
            kind = (f"SCENARIO · {len(run.get('events') or [])} event"
                    f"{'s' if len(run.get('events') or []) != 1 else ''}") if run.get("scenario") else "BASELINE"
            ui.label(card, kind, font="mono_bold").pack(anchor="w", pady=(2, 0))
            ui.label(card, f"{run['time']:%H:%M} · {run['summary']}", fg="text_dim", wraplength=200,
                     justify="left").pack(anchor="w", pady=(2, 8))
            ui.label(card, "time to shelter" if res.shelter else "t100", fg="text_dim",
                     font="mono_small").pack(anchor="w")
            if res.t100 is not None:
                ui.pixel(card, fmt.min_sec(res.t100).upper(), scale=2).pack(anchor="w")
                ui.label(card, fmt.decimal(res.t100), fg="text_dim", font="mono_small").pack(anchor="w")
            else:
                ui.pixel(card, "NOT ALL OUT", scale=2).pack(anchor="w")
                ui.label(card, f"{res.stuck:,} trapped", fg="text_dim", font="mono_small").pack(anchor="w")
            for name, v in (("t50", res.t50), ("t90", res.t90)):
                ui.readout(card, name, fmt.min_sec(v) if v is not None else "—", label_width=5).pack(anchor="w")
            if run["badge"]:
                Badge(card, ui, run["badge"], scale=2).pack(anchor="w", pady=(10, 4))
            else:
                ui.label(card, "No target set", font="mono_small", fg="text_dim").pack(anchor="w", pady=(10, 4))
            ui.label(card, f"#1 bottleneck: {run['worst']}", font="mono_small").pack(anchor="w")
            if run.get("scenario"):
                ui.label(card, f"Overtaken by fire: {res.overtaken:,}\nSmoke exposure: {res.smoke_exposed:,}",
                         font="mono_small", justify="left").pack(anchor="w", pady=(4, 0))
            ui.label(card, f"Crush-risk hotspots: {len(res.hotspots)}", font="mono_small").pack(anchor="w")

    def _table(self, runs):
        cols = ["value"] + [f"c{i}" for i in range(len(runs))]
        tv = ttk.Treeview(self.table, columns=cols, show="headings", height=17)
        tv.heading("value", text="Value")
        tv.column("value", width=220, anchor="w")
        for i, r in enumerate(runs):
            tv.heading(f"c{i}", text=r["name"])
            tv.column(f"c{i}", width=170, anchor="e")
        t = lambda v: f"{v:.2f}" if v is not None else "—"
        rows = [
            ("Time", [f"{r['time']:%H:%M:%S}" for r in runs]),
            ("Run type", [("Scenario" if r.get("scenario") else "Baseline") for r in runs]),
            ("Events", [str(len(r.get("events") or [])) for r in runs]),
            ("Layout", [r["summary"] for r in runs]),
            ("t50 (min)", [t(r["results"].t50) for r in runs]),
            ("t90 (min)", [t(r["results"].t90) for r in runs]),
            ("t100 (min)", [t(r["results"].t100) for r in runs]),
            ("t100", [fmt.min_sec(r["results"].t100) if r["results"].t100 is not None else "—" for r in runs]),
            ("Target (min)", [t(r["target"]) for r in runs]),
            ("Target badge", [r["badge"] or "—" for r in runs]),
            ("#1 bottleneck", [r["worst"] for r in runs]),
            ("People trapped", [f"{r['results'].stuck:,}" for r in runs]),
            ("Overtaken by fire", [f"{r['results'].overtaken:,}" for r in runs]),
            ("Smoke exposure (people)", [f"{r['results'].smoke_exposed:,}" for r in runs]),
            ("Smoke exposure avg / max", [f"{fmt.clock(r['results'].smoke_avg_s / 60)} / "
                                          f"{fmt.clock(r['results'].smoke_max_s / 60)}" for r in runs]),
            ("Crush-risk hotspots", [str(len(r["results"].hotspots)) for r in runs]),
            ("Times are", ["time to shelter" if r["results"].shelter else "time out" for r in runs]),
            ("Pre-movement (min)", [f"{r['layout'].premove_min:.2f}" for r in runs]),
            ("Walking speed (ft/s)", [f"{r['layout'].walk_speed:g}" for r in runs]),
        ]
        for name, values in rows:
            tv.insert("", "end", values=[name] + values)
        tv.pack(fill="both", expand=True)
