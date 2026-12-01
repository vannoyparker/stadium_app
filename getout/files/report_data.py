"""Report data shared by the Report tab, the print report, and the Excel export:
the bottleneck ranking, the assumptions list, and the baseline-vs-scenario rows.
Pure Python (no tkinter), so the Excel export can be tested without a window.
"""

from ..engine.constants import SFPE_STAIRS


def min_sec(minutes):
    """4.26 -> '4 min 16 s'."""
    total = round(minutes * 60)
    return f"{total // 60} min {total % 60} s"


def mmss(minutes):
    if minutes is None:
        return "—"
    total = round(minutes * 60)
    return f"{total // 60}:{total % 60:02d}"


def rank_bottlenecks(res):
    """Bottlenecks, worst first: the one that needs the longest time to let its people
    through at full capacity (people through / Fc, so the one that controls the
    evacuation), then the longest wait, then the most people through."""
    return sorted(res.bottlenecks, key=lambda b: (-round(b.get("load_min", 0.0), 6), -b["longest_wait_min"],
                                                  -b["through"], b["label"]))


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
    rows.append(("Pre-movement time", f"{min_sec(lay.premove_min)} ({lay.premove_min:.2f} min)"))
    g = getattr(entry["results"], "group", 1)
    rows.append(("Dot group size", "1 person per dot" if g == 1 else f"1 dot = {g} people"))
    if entry["target"] is not None:
        rows.append(("Target time", f"{min_sec(entry['target'])} ({entry['target']:.2f} min)"))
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
