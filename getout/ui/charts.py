"""People-remaining charts, drawn with matplotlib and embedded in Tk.

  RecorderChart   the live ● REC chart: dark grid, traces left to right
  RemainingChart  the final chart on the Report tab, with t50/t90/t100 and target lines
  CompareChart    up to 5 runs' curves overlaid on the Compare tab
"""

import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg   # noqa: E402
from matplotlib.figure import Figure                              # noqa: E402

from .theme import RECORDER, RUN_COLORS, STATUS                   # noqa: E402

MONO = "DejaVu Sans Mono"
LEVEL_COLORS = ["#56B4E9", "#E69F00", "#009E73", "#CC79A7", "#F0E442", "#0072B2",
                "#D55E00", "#999999", "#88CCEE", "#AA4499", "#44AA99", "#DDCC77"]


class _Chart:
    def __init__(self, parent, width=4.2, height=2.6, dpi=100):
        self.fig = Figure(figsize=(width, height), dpi=dpi)
        self.ax = self.fig.add_axes((0.13, 0.17, 0.83, 0.74))
        self.canvas = FigureCanvasTkAgg(self.fig, master=parent)
        self.widget = self.canvas.get_tk_widget()
        self.widget.configure(highlightthickness=0, bd=0)

    def style(self, bg, grid, text):
        self.fig.set_facecolor(bg)
        ax = self.ax
        ax.set_facecolor(bg)
        for sp in ax.spines.values():
            sp.set_color(grid)
        ax.tick_params(colors=text, labelsize=8)
        for lab in ax.get_xticklabels() + ax.get_yticklabels():
            lab.set_fontfamily(MONO)
        ax.grid(True, color=grid, linewidth=0.8)
        ax.xaxis.label.set_color(text)
        ax.yaxis.label.set_color(text)
        self.widget.configure(bg=bg)


def _y(series, n, pct):
    return [100 * v / n for v in series] if pct and n else series


class RecorderChart(_Chart):
    """Live chart: total plus one line per level; count or %."""

    def __init__(self, parent):
        super().__init__(parent)
        self.style(RECORDER["bg"], RECORDER["grid_major"], RECORDER["text"])
        self.lines = []
        self.n = 1
        self.reset(1, 1)

    def reset(self, n_people, n_levels):
        ax = self.ax
        ax.cla()
        self.style(RECORDER["bg"], RECORDER["grid_major"], RECORDER["text"])
        self.n = max(1, n_people)
        self.total, = ax.plot([], [], color=RECORDER["total"], linewidth=2, label="Total")
        self.levels = [ax.plot([], [], color=LEVEL_COLORS[i % 12], linewidth=1.3, label=f"Level {i + 1}")[0]
                       for i in range(n_levels)]
        ax.set_xlabel("min", fontfamily=MONO, fontsize=8)
        self.pct = False
        self.show = [True] * (n_levels + 1)
        self._data = ([], [], [[] for _ in range(n_levels)])
        self._axes(1.0)
        self.canvas.draw_idle()

    def _axes(self, x_max):
        self.ax.set_xlim(0, x_max)
        self.ax.set_ylim(0, 100 if self.pct else self.n * 1.02)
        self.ax.set_ylabel("%" if self.pct else "people", fontfamily=MONO, fontsize=8)

    def update(self, times_s, remaining, by_level):
        self._data = (times_s, remaining, by_level)
        t = [s / 60 for s in times_s]
        self.total.set_data(t, _y(remaining, self.n, self.pct))
        self.total.set_visible(self.show[0])
        for i, line in enumerate(self.levels):
            if i < len(by_level):
                line.set_data(t, _y(by_level[i], self.n, self.pct))
                line.set_visible(self.show[i + 1])
        x_max = max(1.0, (t[-1] if t else 0) * 1.15)
        self._axes(x_max)
        self.canvas.draw_idle()

    def set_view(self, pct=None, show=None):
        if pct is not None:
            self.pct = pct
        if show is not None:
            self.show = show
        self.update(*self._data)


class RemainingChart(_Chart):
    """Final chart: the complete curve, dashed markers at t50/t90/t100, target line."""

    def __init__(self, parent, palette, width=5.2, height=2.8):
        super().__init__(parent, width, height)
        self.p = palette

    def draw(self, res, target=None, pct=False, show=None, dim=False):
        ax, p = self.ax, self.p
        ax.cla()
        text = p["text_dim"] if dim else p["text"]
        self.style(p["field"], p["map_grid_major"], text)
        n = max(1, res.n)
        t = [s / 60 for s in res.times_s]
        show = show or [True] * (len(res.remaining_by_level) + 1)
        main = p["text_dim"] if dim else ("#0072B2" if not p["night"] else "#F0E442")
        if show[0]:
            ax.plot(t, _y(res.remaining, n, pct), color=main, linewidth=2, label="Total")
        if len(res.remaining_by_level) > 1:
            for i, series in enumerate(res.remaining_by_level):
                if i + 1 < len(show) and show[i + 1]:
                    ax.plot(t, _y(series, n, pct), color=LEVEL_COLORS[i % 12], linewidth=1.2,
                            label=f"Level {i + 1}", alpha=0.5 if dim else 1)
        x_max = max(t[-1] if t else 1, (target or 0) * 1.05, 0.5) * 1.05
        y_top = 100 if pct else n * 1.02
        for k, (name, val) in enumerate((("t50", res.t50), ("t90", res.t90), ("t100", res.t100))):
            if val is not None:
                ax.axvline(val, color=text, linestyle=(0, (4, 3)), linewidth=1)
                ax.text(val, y_top * (0.95 - 0.1 * k), f" {name} {val:.2f}", color=text, fontsize=7,
                        fontfamily=MONO, va="top", ha="left")
        if target is not None:
            ax.axvline(target, color=STATUS["CHECK"], linestyle=(0, (8, 3)), linewidth=2)
            ax.text(target, y_top * 0.62, f" target {target:.2f}", color=STATUS["CHECK"], fontsize=7,
                    fontfamily=MONO, va="top")
        ax.set_xlim(0, x_max)
        ax.set_ylim(0, y_top)
        ax.set_xlabel("min", fontfamily=MONO, fontsize=8)
        ax.set_ylabel("%" if pct else "people", fontfamily=MONO, fontsize=8)
        if len(ax.get_lines()) > 1 and len(res.remaining_by_level) > 1:
            leg = ax.legend(fontsize=7, loc="upper right", frameon=False, labelcolor=text)
            for tx in leg.get_texts():
                tx.set_fontfamily(MONO)
        self.canvas.draw_idle()


class CompareChart(_Chart):
    def __init__(self, parent, palette, width=8, height=3.6):
        super().__init__(parent, width, height)
        self.ax.set_position((0.08, 0.14, 0.9, 0.8))
        self.p = palette

    def draw(self, runs):
        ax, p = self.ax, self.p
        ax.cla()
        self.style(p["field"], p["map_grid_major"], p["text"])
        x_max = 0.5
        for i, run in enumerate(runs):
            res = run["results"]
            t = [s / 60 for s in res.times_s]
            ax.plot(t, res.remaining, color=RUN_COLORS[i % 5], linewidth=2, label=run["name"])
            x_max = max(x_max, t[-1] if t else 0)
        ax.set_xlim(0, x_max * 1.05)
        ax.set_ylim(0, None)
        ax.set_xlabel("min", fontfamily=MONO, fontsize=8)
        ax.set_ylabel("people remaining", fontfamily=MONO, fontsize=8)
        if runs:
            leg = ax.legend(fontsize=8, loc="upper right", frameon=False, labelcolor=p["text"])
            for tx in leg.get_texts():
                tx.set_fontfamily(MONO)
        self.canvas.draw_idle()
