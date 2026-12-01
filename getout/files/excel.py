"""The Excel export (spec.md, Outputs -> 9. Excel export). Pure Python (no tkinter).

export(path, entry, history) writes the run being shown in the Report tab as an
.xlsx workbook with openpyxl. Sheets: Summary, Bottlenecks, Remaining, Flows,
NFPA 101, Hotspots, Assumptions, Scenario (scenario runs only), and Compare (every
run in the history).

Numbers are stored as numbers (so they can be sorted and charted), rounded per the
spec's Text rules: times to 0.01 min, people whole, flows whole people/min, widths
to 0.1 ft. Every column header names its unit. Headers are bold, the header row is
frozen, and columns are sized to fit.
"""

from .report_data import assumptions, mmss, rank_bottlenecks

DISCLAIMER = ("Results are planning estimates from a simplified walking and door-flow model. They do not "
              "replace a code-compliant egress analysis (for example NFPA 101 / IBC).")
KIND = {"door": "Door", "stair": "Stair", "aisle": "Aisle stairs", "vom": "Vomitory"}


class ExcelUnavailable(Exception):
    """openpyxl isn't installed."""


def _openpyxl():
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font
        from openpyxl.utils import get_column_letter
    except ImportError as ex:
        raise ExcelUnavailable("The Excel export needs the openpyxl package. Install it with "
                               "pip install -r requirements.txt.") from ex
    return openpyxl, Font, Alignment, get_column_letter


def r2(v):
    return None if v is None else round(float(v), 2)


def r1(v):
    return None if v is None else round(float(v), 1)


def whole(v):
    return None if v is None else int(round(float(v)))


class _Book:
    def __init__(self):
        self.openpyxl, self.Font, self.Alignment, self.letter = _openpyxl()
        self.wb = self.openpyxl.Workbook()
        self.wb.remove(self.wb.active)

    def sheet(self, title, header, rows, notes=(), widths=None):
        ws = self.wb.create_sheet(title)
        ws.append(list(header))
        for c in ws[1]:
            c.font = self.Font(bold=True)
            c.alignment = self.Alignment(wrap_text=True, vertical="top")
        for row in rows:
            ws.append(list(row))
        if notes:
            ws.append([])
            for n in notes:
                ws.append([n])
                ws.cell(ws.max_row, 1).font = self.Font(italic=True)
        ws.freeze_panes = "A2"
        for i, h in enumerate(header, start=1):
            longest = max([len(str(h))] + [len(f"{r[i - 1]}") for r in rows if i - 1 < len(r) and r[i - 1] is not None])
            ws.column_dimensions[self.letter(i)].width = min(60, max(9, longest + 2))
        return ws

    def save(self, path):
        self.wb.save(path)


def export(path, entry, history=(), layout_changed=False):
    """Write the run `entry` (and the Compare sheet for `history`) to an .xlsx file."""
    res, lay = entry["results"], entry["layout"]
    book = _Book()
    _summary(book, entry, layout_changed)
    _bottlenecks(book, res)
    _remaining(book, res, lay)
    _flows(book, res)
    _nfpa(book, res)
    _hotspots(book, res)
    book.sheet("Assumptions", ["Item", "Value"], assumptions(entry))
    if entry.get("scenario"):
        _scenario(book, entry)
    _compare(book, list(history) or [entry])
    book.save(path)


# ---------------------------------------------------------------- sheets
def _summary(book, e, layout_changed):
    res, lay = e["results"], e["layout"]
    to = "in shelter" if res.shelter else "out"
    rows = [
        ("Run", e["name"], ""),
        ("Run type", "Scenario" if e.get("scenario") else "Baseline", ""),
        ("Date and time", e["time"].strftime("%Y-%m-%d %H:%M"), ""),
        ("Mode", lay.mode.title(), ""),
        ("People", res.n, "people"),
        ("Dot group size", res.group, "people per dot"),
        ("Levels", len(lay.levels), "levels"),
        (f"t50 · half {to}", r2(res.t50), "min"),
        (f"t90 · 90% {to}", r2(res.t90), "min"),
        (f"t100 · everyone {to}", r2(res.t100), "min"),
        ("t100 (min:s)", mmss(res.t100) if res.t100 is not None else "not everyone got out", "min:s"),
        ("Target time", r2(e["target"]), "min"),
        ("Target badge", e["badge"] or "no target set", ""),
        ("People trapped", res.stuck, "people"),
        ("Run stopped early because", {"time limit": "it reached the 120 min limit",
                                       "no movement": "nobody moved for 60 s"}.get(res.stopped_reason,
                                                                                   res.stopped_reason or "it didn't"), ""),
        ("Walking time, nearest person (unimpeded)", r2(res.walk_nearest_min), "min"),
        ("Walking time, farthest person (unimpeded)", r2(res.walk_farthest_min), "min"),
        ("Average travel distance", r1(res.travel_avg_ft), "ft"),
        ("Maximum travel distance", r1(res.travel_max_ft), "ft"),
        ("#1 bottleneck", e["worst"], ""),
    ]
    for i, m in enumerate(res.level_empty_min):
        rows.append((f"{lay.level_title(i)} emptied", r2(m) if m is not None else "not emptied", "min"))
    notes = []
    if layout_changed:
        notes.append("The layout has changed since this run: run again for results that match the current layout.")
    notes.append("Times are counted from the alarm, so pre-movement time is included.")
    notes.append(DISCLAIMER)
    book.sheet("Summary", ["Item", "Value", "Unit"], rows, notes)


def _bottlenecks(book, res):
    ranked = rank_bottlenecks(res)
    rows = []
    for k, b in enumerate(ranked, start=1):
        rows.append((k, b["label"], KIND.get(b["kind"], b["kind"]) + (" (exit)" if b["is_exit"] else ""),
                     b["level"] + 1, b["through"], r1(b["clear_width_ft"]), whole(b["capacity"]),
                     whole(b["avg_flow"]), r1(b["busy_pct"]), b["peak_queue"], r2(b["longest_wait_min"]),
                     mmss(b["longest_wait_min"]), r2(b["last_through_min"]), mmss(b["last_through_min"]),
                     "closed by an event" if b.get("closed") else ""))
    book.sheet("Bottlenecks", ["Rank", "Label", "Type", "Level", "People through (people)", "Clear width (ft)",
                               "Capacity (people/min)", "Average flow (people/min)", "Busy (%)",
                               "Peak queue (people)", "Longest wait (min)", "Longest wait (min:s)",
                               "Last person through (min)", "Last person through (min:s)", "Note"], rows,
               ["Ranked by the time each needs to let its people through at full capacity "
                "(people through / capacity), then by the longest wait."])


def _remaining(book, res, lay):
    n = res.n or 1
    multi = len(res.remaining_by_level) > 1
    header = ["Time (s)", "Time (min)", "People remaining (people)", "People remaining (%)"]
    if multi:
        header += [f"{lay.level_title(i)} (people)" for i in range(len(res.remaining_by_level))]
    rows = []
    for k, t in enumerate(res.times_s):
        row = [whole(t), r2(t / 60), res.remaining[k], r1(100 * res.remaining[k] / n)]
        if multi:
            row += [series[k] if k < len(series) else None for series in res.remaining_by_level]
        rows.append(row)
    book.sheet("Remaining", header, rows)


def _flows(book, res):
    used = [b for b in res.bottlenecks if b["flow_series"]]
    n = max((len(b["flow_series"]) for b in used), default=0)
    header = ["From (s)", "To (s)"] + [f"{b['label']} (people/min)" for b in used]
    rows = [[k * 10, k * 10 + 10] + [whole(b["flow_series"][k]) if k < len(b["flow_series"]) else 0 for b in used]
            for k in range(n)]
    book.sheet("Flows", header, rows, ["Flow through each door, stair, aisle, and vomitory, averaged over 10 s."])


def _nfpa(book, res):
    rows = [(r["route"], "Stair" if r["kind"] == "stair" else "Door / exit", r["people"], r["in_per_person"],
             whole(r["required_in"]), r2(r["required_ft"]), r1(r["provided_ft"]), "PASS" if r["passes"] else "FAIL")
            for r in res.nfpa]
    book.sheet("NFPA 101", ["Route", "Type", "People (people)", "Width per person (in)", "Required width (in)",
                            "Required width (ft)", "Provided width (ft)", "Result"], rows,
               ["Informational, not a code review. Standard capacity factors: 0.2 in per person on level "
                "routes and doors, 0.3 in on stairs (not the smoke-protected assembly seating tables)."])


def _hotspots(book, res):
    rows = []
    for k, h in enumerate(res.hotspots, start=1):
        x0, y0, x1, y1 = h["rect"]
        rows.append((k, h["level"] + 1, x0, x1, y0, y1, h["duration_s"], mmss(h["duration_s"] / 60),
                     r2(h["start_s"] / 60), r2(h["peak"]), h["patches"]))
    book.sheet("Hotspots", ["#", "Level", "From x (ft)", "To x (ft)", "From y (ft)", "To y (ft)", "Lasted (s)",
                            "Lasted (min:s)", "Started (min)", "Peak density (people/sq ft)",
                            "5 x 5 ft patches (count)"], rows,
               ["Crush-risk hotspot: at or above 0.35 people/sq ft for 10 s or longer."] if rows else
               ["No crush-risk hotspots (0.35 people/sq ft or more for 10 s or longer)."])


def _scenario_compare(b, s):
    """Numeric baseline vs scenario rows: (value, unit, baseline, scenario, change, change %)."""
    def ch(x, y):
        return (r2(y - x), r1(100 * (y - x) / x) if x else None) if x is not None and y is not None else (None, None)
    to = "to shelter" if s.shelter else "out"
    rows = []
    for name, key in (("t50 · half", "t50"), ("t90 · 90%", "t90"), ("t100 · everyone", "t100")):
        x = getattr(b, key) if b else None
        y = getattr(s, key)
        rows.append((f"{name} {to}", "min", r2(x), r2(y), *ch(x, y)))
    bs = b.stuck if b else None
    rows += [
        ("People trapped", "people", bs, s.stuck, (s.stuck - bs) if b else None, None),
        ("People overtaken by fire", "people", 0, s.overtaken, s.overtaken, None),
        ("Smoke exposure: people", "people", 0, s.smoke_exposed, s.smoke_exposed, None),
        ("Smoke exposure: average time", "s", None, whole(s.smoke_avg_s), None, None),
        ("Smoke exposure: longest time", "s", None, whole(s.smoke_max_s), None, None),
        ("Crush-risk hotspots", "count", len(b.hotspots) if b else None, len(s.hotspots),
         (len(s.hotspots) - len(b.hotspots)) if b else None, None),
    ]
    return rows


def _scenario(book, e):
    from ..engine.scenario import describe
    lay, res = e["layout"], e["results"]
    base = e.get("baseline")
    ws = book.sheet("Scenario", ["Start (min:s)", "Start (min)", "Event", "Location"],
                    [(mmss(ev.start), r2(ev.start), ev.name, describe(lay, ev))
                     for ev in sorted(e.get("events") or [], key=lambda ev: ev.start)])
    bold = book.Font(bold=True)
    ws.append([])
    ws.append(["Messages during the run"])
    ws.cell(ws.max_row, 1).font = bold
    ws.append(["Time (min:s)", "Message"])
    for c in ws[ws.max_row]:
        c.font = bold
    for t, msg in res.log:
        ws.append([mmss(t / 60), msg])
    ws.append([])
    ws.append([f"{e['name']} compared with {base['name'] if base else 'the baseline'}"])
    ws.cell(ws.max_row, 1).font = bold
    ws.append(["Value", "Unit", "Baseline", "Scenario", "Change", "Change (%)"])
    for c in ws[ws.max_row]:
        c.font = bold
    for row in _scenario_compare(base["results"] if base else None, res):
        ws.append(list(row))
    ws.append(["#1 bottleneck", "", base["worst"] if base else None, e["worst"], None, None])
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["D"].width = max(ws.column_dimensions["D"].width or 0, 40)


def _compare(book, runs):
    header = ["Value", "Unit"] + [r["name"] for r in runs]
    R = lambda r: r["results"]
    rows = [
        ("Time", "", *[r["time"].strftime("%Y-%m-%d %H:%M:%S") for r in runs]),
        ("Run type", "", *["Scenario" if r.get("scenario") else "Baseline" for r in runs]),
        ("Events", "count", *[len(r.get("events") or []) for r in runs]),
        ("Layout", "", *[r["summary"] for r in runs]),
        ("People", "people", *[R(r).n for r in runs]),
        ("t50", "min", *[r2(R(r).t50) for r in runs]),
        ("t90", "min", *[r2(R(r).t90) for r in runs]),
        ("t100", "min", *[r2(R(r).t100) for r in runs]),
        ("Times are", "", *["time to shelter" if R(r).shelter else "time out" for r in runs]),
        ("Target", "min", *[r2(r["target"]) for r in runs]),
        ("Target badge", "", *[r["badge"] or "" for r in runs]),
        ("#1 bottleneck", "", *[r["worst"] for r in runs]),
        ("People trapped", "people", *[R(r).stuck for r in runs]),
        ("Overtaken by fire", "people", *[R(r).overtaken for r in runs]),
        ("Smoke exposure", "people", *[R(r).smoke_exposed for r in runs]),
        ("Crush-risk hotspots", "count", *[len(R(r).hotspots) for r in runs]),
        ("Pre-movement time", "min", *[r2(r["layout"].premove_min) for r in runs]),
        ("Walking speed", "ft/s", *[r1(r["layout"].walk_speed) for r in runs]),
    ]
    book.sheet("Compare", header, rows)
