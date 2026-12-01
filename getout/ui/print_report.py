"""The one-page print report: a clean black-on-white PDF (no retro styling).

Contents: header (date, mode, people count); 1 evacuation times and target badge;
2 bottleneck map and ranked list; 3 people-remaining chart; 4 the heat map (Peak
view) and crush-risk hotspots; for scenario runs, the scenario results next to the
baseline and the event list; the NFPA 101 table; and the assumptions.
"""

import os
import subprocess
import sys

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from . import fmt
from .render import render_view
from .replay import peak_image
from ..files.report_data import rank_bottlenecks
from .runner import label_spots
from .theme import PALETTES

FONT = "DejaVu Sans"
PRINT_PALETTE = dict(PALETTES["light"], map_floor="#FFFFFF", map_floor2="#F4F4F4", map_grid="#E6E6E6",
                     map_grid_major="#CFCFCF", wall="#333333", wall_hi="#666666", wall_lo="#111111",
                     exit="#2E7D4F")
BADGE = {"PASS": "PASS ✔", "CHECK": "CHECK !", "FAIL": "FAIL ✖"}


def _t(m):
    return f"{fmt.min_sec(m)} ({m:.2f} min)" if m is not None else "—"


def _mmss(m):
    if m is None:
        return "—"
    s = round(m * 60)
    return f"{s // 60}:{s % 60:02d}"


def write_pdf(entry, path):
    from ..files.report_data import assumptions
    res, lay = entry["results"], entry["layout"]
    fig = Figure(figsize=(8.5, 11), dpi=100)
    fig.set_facecolor("white")
    def T(x, y, s, **k):
        k.setdefault("color", "black")
        return fig.text(x, y, s, fontfamily=FONT, **k)

    # header
    T(0.06, 0.965, "GETOUT! Evacuation Report", fontsize=17, weight="bold")
    T(0.06, 0.945, f"{entry['time']:%B %d, %Y  %H:%M}   ·   {lay.mode.title()} mode   ·   {res.n:,} people   ·   "
                   f"{entry['name']}", fontsize=9)
    fig.add_artist(_hline(fig, 0.935))

    # 1. times
    T(0.06, 0.912, "1  Evacuation times", fontsize=11, weight="bold")
    scen = bool(entry.get("scenario"))
    T(0.06, 0.888, "Everyone in shelter (t100):" if res.shelter else "Everyone out (t100):", fontsize=9)
    T(0.25, 0.884, _t(res.t100) if res.t100 is not None else f"Not everyone got out ({res.stuck:,} trapped)",
      fontsize=13, weight="bold")
    T(0.06, 0.866, f"Half out (t50): {_t(res.t50)}      90% out (t90): {_t(res.t90)}", fontsize=9)
    if entry["badge"]:
        T(0.60, 0.884, f"Target {fmt.min_sec(entry['target'])}:  {BADGE[entry['badge']]}", fontsize=11,
          weight="bold")
    T(0.06, 0.850, "Times are counted from the alarm, so pre-movement time is included.", fontsize=7.5,
      color="#444444")

    # 2. bottleneck map + list
    T(0.06, 0.826, "2  Bottlenecks", fontsize=11, weight="bold")
    ranked = rank_bottlenecks(res)
    worst = ranked[0] if ranked and ranked[0]["through"] else None
    level = worst["level"] if worst else 0
    lv = lay.levels[level]
    s = max(1, min(400 // lv.width, 300 // lv.depth))
    img = render_view(lay, level, PRINT_PALETTE, s, (0, 0, lv.width, lv.depth), show_people=False)
    ax = fig.add_axes((0.06, 0.615, 0.40, 0.195))
    ax.imshow(np.asarray(img), interpolation="nearest")
    ax.set_axis_off()
    for label, mx, my in label_spots(lay, level, ranked):
        _map_label(ax, s, mx, my, label, worst)
    ax.set_title(lay.level_title(level) + ("   (#1 = worst bottleneck, boxed)" if worst else ""),
                 fontsize=7.5, fontfamily=FONT)
    tab = fig.add_axes((0.50, 0.615, 0.45, 0.195))
    tab.set_axis_off()
    rows = [[("#1 " if b is worst else "") + b["label"], f"{b['through']:,}", f"{b['clear_width_ft']:.1f}",
             f"{round(b['avg_flow']):,}", f"{b['busy_pct']:.0f}%", _mmss(b["longest_wait_min"]),
             _mmss(b["last_through_min"])] for b in ranked[:9]]
    if rows:
        t = tab.table(cellText=rows, colLabels=["Label", "People\nthrough", "Clear\nwidth (ft)", "Avg flow\n(p/min)",
                                                "Busy", "Longest\nwait", "Last\nthrough"],
                      loc="upper center", cellLoc="center")
        _style_table(t, 7)

    # 3. chart
    T(0.06, 0.585, "3  People remaining", fontsize=11, weight="bold")
    ch = fig.add_axes((0.10, 0.405, 0.37, 0.16))
    tm = [x / 60 for x in res.times_s]
    ch.plot(tm, res.remaining, color="black", linewidth=1.6, label="Total")
    if len(res.remaining_by_level) > 1:
        for i, series in enumerate(res.remaining_by_level):
            ch.plot(tm, series, linewidth=0.9, linestyle=(0, (3, 2)), color="#555555")
    for name, val in (("t50", res.t50), ("t90", res.t90), ("t100", res.t100)):
        if val is not None:
            ch.axvline(val, color="black", linestyle=(0, (4, 3)), linewidth=0.8)
            ch.text(val, max(res.remaining) * 0.97 if res.remaining else 1, f" {name}", fontsize=7, va="top",
                    fontfamily=FONT)
    if entry["target"] is not None:
        ch.axvline(entry["target"], color="black", linewidth=1.6)
        ch.text(entry["target"], (max(res.remaining) if res.remaining else 1) * 0.6, " target", fontsize=7,
                fontfamily=FONT)
    ch.set_xlabel("minutes after the alarm", fontsize=8, fontfamily=FONT, labelpad=2)
    ch.set_ylabel("people", fontsize=8, fontfamily=FONT)
    ch.tick_params(labelsize=7)
    ch.grid(True, color="#DDDDDD", linewidth=0.6)
    ch.set_xlim(0, max(tm[-1] if tm else 1, entry["target"] or 0) * 1.05)
    ch.set_ylim(0, None)

    # 4. heat map (Peak) and crush-risk hotspots
    T(0.53, 0.585, "4  Congestion heat map (peak)", fontsize=11, weight="bold")
    heat = res.heat
    hs = res.hotspots
    if heat is not None and heat.times:
        hl = hs[0]["level"] if hs else level
        hlv = lay.levels[hl]
        hsz = max(1, min(400 // hlv.width, 300 // hlv.depth))
        himg = peak_image(lay, heat, hl, PRINT_PALETTE, hsz)
        hx = fig.add_axes((0.53, 0.405, 0.42, 0.16))
        hx.imshow(np.asarray(himg), interpolation="nearest")
        hx.set_axis_off()
        from matplotlib.patches import Rectangle
        for h in hs:
            if h["level"] == hl:
                x0, y0, x1, y1 = h["rect"]
                hx.add_patch(Rectangle((x0 * hsz, y0 * hsz), (x1 - x0) * hsz, (y1 - y0) * hsz, fill=False,
                                       edgecolor="black", linewidth=1.4))
        hx.set_title(lay.level_title(hl) + "   (boxed: crush-risk hotspots)", fontsize=7, fontfamily=FONT)
        T(0.53, 0.392, "A < 0.03 · B 0.03–0.04 · C 0.04–0.07 · D 0.07–0.10 · E 0.10–0.20 · F > 0.20", fontsize=6.5,
          color="#444444")
    if hs:
        lines = [f"{len(hs)} crush-risk hotspot{'s' if len(hs) != 1 else ''} (≥ 0.35 people/sq ft for 10 s or more):"]
        for h in hs[:2]:
            x0, y0, x1, y1 = h["rect"]
            lines.append(f"  Level {h['level'] + 1}, x {x0}–{x1} ft, y {y0}–{y1} ft, {_mmss(h['duration_s'] / 60)}")
        T(0.53, 0.378, "\n".join(lines), fontsize=7, va="top")
    else:
        T(0.53, 0.378, "No crush-risk hotspots (≥ 0.35 people/sq ft for 10 s or more).", fontsize=7, va="top")

    # 6a. scenario results
    if scen:
        from ..files.report_data import scenario_rows
        from ..engine.scenario import describe
        base = entry.get("baseline")
        T(0.06, 0.335, f"Scenario results: {entry['name']}", fontsize=11, weight="bold")
        evs = sorted(entry.get("events") or [], key=lambda ev: ev.start)
        ev_lines = [f"{_mmss(ev.start)}  {ev.name} – {describe(lay, ev)}" for ev in evs[:7]]
        if len(evs) > 7:
            ev_lines.append(f"… and {len(evs) - 7} more")
        T(0.06, 0.318, "Events:\n" + ("\n".join(ev_lines) if ev_lines else "none (same as the baseline)"),
          fontsize=7, va="top")
        sx = fig.add_axes((0.40, 0.19, 0.55, 0.14))
        sx.set_axis_off()
        srows = scenario_rows(base["results"] if base else None, res, base["worst"] if base else "—",
                              entry["worst"])
        t = sx.table(cellText=[list(r) for r in srows], colLabels=["", "Baseline", "Scenario", "Change"],
                     colWidths=[0.38, 0.19, 0.19, 0.24], loc="upper center", cellLoc="center")
        _style_table(t, 6.5)
        for (_r, _c), cell in t.get_celld().items():
            cell.set_height(0.085)
        y_nf, nf_rows, a_rows = 0.178, 2, 6
    else:
        y_nf, nf_rows, a_rows = 0.31, 6, 15

    # NFPA + assumptions
    T(0.06, y_nf, "NFPA 101 capacity check", fontsize=11, weight="bold")
    T(0.06, y_nf - 0.008, "Informational, not a code review. Required width: 0.2 in per\nperson on level routes "
                          "and doors, 0.3 in per person on stairs.", fontsize=6.5, style="italic", va="top")
    n_nf = max(1, min(nf_rows, len(_nfpa_groups(res.nfpa))))
    nf = fig.add_axes((0.06, y_nf - 0.04 - 0.017 * (n_nf + 1), 0.46, 0.017 * (n_nf + 1)))
    nf.set_axis_off()
    nrows = [[route, f"{r['people']:,}", f"{r['required_ft']:.1f} ft ({r['required_in']:.0f} in)",
              f"{r['provided_ft']:.1f} ft", "PASS" if r["passes"] else "FAIL"] for route, r in
             _nfpa_groups(res.nfpa)[:nf_rows]]
    if nrows:
        t = nf.table(cellText=nrows, colLabels=["Route", "People", "Required", "Provided", "Result"],
                     colWidths=[0.27, 0.12, 0.29, 0.16, 0.12], loc="upper center", cellLoc="center")
        _style_table(t, 7)
        for (_r, _c), cell in t.get_celld().items():
            cell.set_height(1 / (len(nrows) + 1))
    T(0.58, y_nf, "Assumptions", fontsize=11, weight="bold")
    y = y_nf - 0.018
    for k, v in assumptions(entry)[:a_rows]:
        T(0.58, y, k, fontsize=7.5)
        T(0.78, y, v, fontsize=7.5)
        y -= 0.0115

    fig.add_artist(_hline(fig, 0.072))
    T(0.06, 0.055, "Results are planning estimates from a simplified walking and door-flow model. They do not "
                   "replace a code-compliant", fontsize=7.5, color="#444444")
    T(0.06, 0.042, "egress analysis (for example NFPA 101 / IBC).", fontsize=7.5, color="#444444")
    with PdfPages(path) as pdf:
        pdf.savefig(fig)


def _nfpa_groups(rows):
    """Merge NFPA rows that are identical apart from the route (e.g. 8 equal gates)
    into one row named like "Gate A–H (8, each)", so a stadium fits on the page."""
    out = []
    for r in rows:
        key = (r["kind"], r["people"], r["required_in"], r["provided_ft"], r["passes"])
        if out and out[-1][0] == key:
            out[-1][1].append(r)
        else:
            out.append((key, [r]))
    merged = []
    for _key, group in out:
        if len(group) == 1:
            merged.append((group[0]["route"], group[0]))
        else:
            first, last = group[0]["route"], group[-1]["route"]
            head = first.rsplit(" ", 1)
            tail = last.rsplit(" ", 1)[-1]
            name = f"{head[0]} {head[1]}–{tail}" if len(head) == 2 else f"{first}–{last}"
            merged.append((f"{name} ({len(group)}, each)", group[0]))
    return merged


def _hline(fig, y):
    from matplotlib.lines import Line2D
    return Line2D([0.06, 0.94], [y, y], transform=fig.transFigure, color="black", linewidth=0.8)


def _map_label(ax, s, mx, my, label, worst):
    is1 = worst is not None and worst["label"] == label
    ax.text(mx * s, my * s, ("#1 " if is1 else "") + label, fontsize=6.5, fontfamily=FONT, ha="center", va="center",
            bbox=dict(boxstyle="square,pad=0.25", fc="white", ec="black", lw=1.6 if is1 else 0.6))


def _style_table(t, size):
    t.auto_set_font_size(False)
    t.set_fontsize(size)
    for (r, _c), cell in t.get_celld().items():
        cell.set_edgecolor("#999999")
        cell.set_linewidth(0.5)
        cell.get_text().set_fontfamily(FONT)
        if r == 0:
            cell.set_facecolor("#EEEEEE")
            cell.get_text().set_weight("bold")
            cell.set_height(cell.get_height() * 1.6)


def open_file(path):
    """Open the saved PDF in the computer's default viewer. Returns False if that failed."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
        elif sys.platform.startswith("win"):
            os.startfile(path)                       # noqa: S606 (Windows only)
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:                                # noqa: BLE001
        return False
