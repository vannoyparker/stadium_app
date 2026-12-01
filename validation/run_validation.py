"""Run every validation case in validation/test_cases.md through the app's own
calculations, without opening a window, and print PASS or FAIL for each.

    python validation/run_validation.py

Exits with status 1 if any case fails.
"""

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from getout.engine import constants as C                     # noqa: E402
from getout.engine.checks import check_layout                 # noqa: E402
from getout.engine.geometry import effective_width, stair_geometry   # noqa: E402
from getout.engine.inputs import parse_number                 # noqa: E402
from getout.engine.layout import Layout, Level                # noqa: E402
from getout.engine.simulate import run_simulation             # noqa: E402
from getout.engine.speed import (FLAT_K, group_size, max_specific_flow,   # noqa: E402
                                 sfpe_speed, top_speed_fps)

TOL_BUILDING = 0.02
TOL_STADIUM = 0.02     # ±2%: the hand calculation does not count the aisle stairs
results = []          # (status, id, text)
all_runs = {}         # case id -> Results, for U8 and U11


def report(status, cid, text):
    results.append((status, cid, text))
    print(f"{status:<14} {cid:<4} {text}")


def check(cid, ok, text):
    report("PASS" if ok else "FAIL", cid, text)


def fmt3(ts):
    return " / ".join("—" if t is None else f"{t:.2f}" for t in ts)


# ---------------------------------------------------------------- layouts
def room(people=500, exits=("bottom",), exit_width=6.0, premove=0.0):
    """The 50 x 50 ft room (52 x 52 ft floor, 1 ft walls) with exits centered on walls."""
    lay = Layout(mode="building")
    walls = np.zeros((52, 52), dtype=bool)
    walls[0, :] = walls[-1, :] = walls[:, 0] = walls[:, -1] = True
    lay.levels.append(Level("", C.HEIGHT_DEFAULT_FT["building"], walls))
    for side in exits:
        y = 51 if side == "bottom" else 0
        (x, y, orient), _ = lay.door_at(0, 26, y, exit_width, "exit")
        lay.add_door(0, x, y, orient, width=exit_width, kind="exit")
    lay.spread(0, lay.placeable(0), people)
    lay.premove_min = premove
    return lay


def two_levels():
    """V5: 500 people on Level 2; one 4 ft 7/11 stair; Level 1 room with a 6 ft exit."""
    lay = room(people=0)
    walls = np.zeros((52, 52), dtype=bool)
    walls[0, :] = walls[-1, :] = walls[:, 0] = walls[:, -1] = True
    lay.levels.append(Level("", C.HEIGHT_DEFAULT_FT["building"], walls))
    st = lay.add_stair(1, 24, 10, "S")
    st.width, st.row = 4.0, 1
    lay.stairs.append(st)
    lay.spread(1, lay.placeable(1), 500)
    return lay


# ---------------------------------------------------------------- A. evacuation times
def time_case(cid, name, lay, expected):
    problems = [p for p in check_layout(lay) if p.kind == "error"]
    if problems:
        check(cid, False, f"{name}: layout has errors: {problems[0].message}")
        return None
    res = run_simulation(lay, flow_only=True)
    all_runs[cid] = res
    sim = (res.t50, res.t90, res.t100)
    ok = all(s is not None and abs(s - e) <= TOL_BUILDING for s, e in zip(sim, expected))
    check(cid, ok, f"{name}: t50/t90/t100 sim {fmt3(sim)} min   expected {fmt3(expected)} min "
                   f"(±{TOL_BUILDING})")
    return res


print("GETOUT! validation  (flow-only test mode for V and S cases)\n")
print("A. Evacuation-time cases")
time_case("V1", "one 6 ft exit", room(), (2.08, 3.75, 4.17))
time_case("V2", "one 3 ft exit", room(exit_width=3.0), (5.21, 9.38, 10.42))
time_case("V3", "two 6 ft exits, opposite walls", room(exits=("bottom", "top")), (1.04, 1.88, 2.08))
time_case("V4", "V1 + 1 min 30 s pre-movement", room(premove=1.5), (3.58, 5.25, 5.67))
time_case("V5", "two levels, 4 ft stair controls", two_levels(), (4.50, 8.11, 9.01))


def stadium_case():
    """V6: the Stadium preset (generator defaults, one person per seat at 100%)."""
    from getout.engine import stadium
    st = stadium.defaults()
    lay = stadium.preset()
    seats = len(lay.seats)
    problems = [p for p in check_layout(lay) if p.kind == "error"]
    if problems:
        check("V6", False, f"stadium defaults: layout has errors: {problems[0].message}")
        return
    res = run_simulation(lay, flow_only=True)
    all_runs["V6"] = res
    ranked = sorted(res.bottlenecks, key=lambda b: (-b["load_min"], -b["longest_wait_min"]))
    top = ranked[0]
    expected = 13.90
    ok = (seats == 28800 == stadium.seat_count(st) and res.t100 is not None
          and abs(res.t100 - expected) <= TOL_STADIUM * expected and top["kind"] == "stair" and res.group == 6)
    check("V6", ok, f"stadium defaults: {seats:,} seats, 1 dot = {res.group} people, t100 sim "
                    f"{fmt3([res.t100])} min   expected {expected:.2f} min (±{TOL_STADIUM:.0%}); "
                    f"#1 bottleneck {top['label']} ({top['kind']}, {top['through']:,} people)   expected the "
                    f"concourse stairs")


stadium_case()

print("\nB. Emergency-scenario cases")
from getout.engine.scenario import new_event, pack_mask, zone_radius   # noqa: E402
from getout.engine.simulate import target_badge                         # noqa: E402


def scenario_case(cid, name, lay, events, expected):
    base = check_layout(lay)
    if any(p.kind == "error" for p in base):
        check(cid, False, f"{name}: layout has errors: {[p.message for p in base if p.kind == 'error'][0]}")
        return None
    res = run_simulation(lay, flow_only=True, events=events)
    all_runs[cid] = res
    if expected is not None:
        sim = (res.t50, res.t90, res.t100)
        ok = all(s is not None and abs(s - e) <= TOL_BUILDING for s, e in zip(sim, expected))
        check(cid, ok, f"{name}: t50/t90/t100 sim {fmt3(sim)} min   expected {fmt3(expected)} min (±{TOL_BUILDING})")
    return res


# S1: no events = exactly the baseline
v1 = run_simulation(room(), flow_only=True)
s1 = run_simulation(room(), flow_only=True, events=[])
all_runs["S1"] = s1
same = (s1.out_times == v1.out_times and s1.remaining == v1.remaining
        and [b["through"] for b in s1.bottlenecks] == [b["through"] for b in v1.bottlenecks])
check("S1", same, f"V1 then a scenario with no events: t50/t90/t100 {fmt3((s1.t50, s1.t90, s1.t100))} min vs "
                  f"baseline {fmt3((v1.t50, v1.t90, v1.t100))}; every exit time identical: {same}")

# S2: V3 with Exit B blocked at 0:00
lay = room(exits=("bottom", "top"))
exit_b = [d for d in lay.doors if d.label == "Exit B"][0]
scenario_case("S2", "V3 with Exit B blocked at 0:00", lay,
              [new_event(1, "blocked", target=("door", exit_b.id))], (2.08, 3.75, 4.17))

# S3: the only exit blocked at 0:00
lay = room()
res = run_simulation(lay, flow_only=True, events=[new_event(1, "blocked", target=("door", lay.doors[0].id))])
all_runs["S3"] = res
badge = target_badge(res, 5.0)
ok = res.stuck == 500 and res.stopped_reason == "no movement" and abs(res.duration_min - 1.0) <= 0.01 \
    and badge == "FAIL" and res.conservation_ok
check("S3", ok, f"V1 with its only exit blocked: {res.stuck} trapped, stopped '{res.stopped_reason}' at "
                f"{res.duration_min:.2f} min, badge {badge} (target 5 min)   expected 500 trapped, stop after 60 s, FAIL")

# S4: fire radius
fire = new_event(1, "fire", 0, 25, 25, r0=5, growth=2)
fire.start = 1.0
r = zone_radius(fire, 3.5 * 60)
check("S4", abs(r - 10) < 1e-9, f"fire r0 5 ft, growth 2 ft/min, started 1:00 -> radius at 3:30 = {r:g} ft   "
                                f"expected 10 ft")

# S5: power outage x 0.7 on Level 1
scenario_case("S5", "V1 with a power outage (× 0.7) on Level 1", room(),
              [new_event(1, "power", 0, levels=[0], mult=0.7)], (2.08, 3.75, 4.17))


# S6: severe weather; the room's 6 ft door opens into a marked shelter room
def shelter_case():
    lay = Layout(mode="building")
    walls = np.zeros((80, 52), dtype=bool)
    walls[0, :] = walls[-1, :] = walls[:, 0] = walls[:, -1] = True
    walls[51, :] = True                                  # the wall between the room and the shelter
    lay.levels.append(Level("", C.HEIGHT_DEFAULT_FT["building"], walls))
    (x, y, o), _ = lay.door_at(0, 26, 51, 6.0, "interior")
    lay.add_door(0, x, y, o, width=6.0, kind="interior")
    (x, y, o), _ = lay.door_at(0, 26, 79, 6.0, "exit")
    lay.add_door(0, x, y, o, width=6.0, kind="exit")     # the shelter room's own exit (unused in the scenario)
    room_mask = np.zeros(walls.shape, dtype=bool)
    room_mask[1:51, 1:51] = True
    lay.spread(0, room_mask & lay.placeable(0), 500)
    shelter = np.zeros(walls.shape, dtype=bool)
    shelter[52:79, 1:51] = True
    return lay, [new_event(1, "weather", 0, shelter=[(0, pack_mask(shelter))])]


lay, evs = shelter_case()
res = scenario_case("S6", "severe weather, time to shelter", lay, evs, (2.08, 3.75, 4.17))
if res is not None and not res.shelter:
    check("S6", False, "the run wasn't reported as time to shelter")

# ---------------------------------------------------------------- C. unit checks
print("\nC. Unit checks")
ew = [effective_width(w) for w in (6, 3, 2)]
check("U1", ew == [5, 2, 1], f"effective width 6/3/2 ft -> {ew[0]:g}/{ew[1]:g}/{ew[2]:g} ft   expected 5/2/1")

fsm = [round(max_specific_flow(r["k"]), 1) for r in C.SFPE_STAIRS]
flat = round(max_specific_flow(FLAT_K), 1)
table = [r["flow"] for r in C.SFPE_STAIRS]
check("U2", fsm == [17.1, 18.5, 20.0, 21.2] and flat == 24.0 and fsm == table and flat == C.DOOR_FLOW_DEFAULT,
      f"Fsm for k=196/212/229/242 -> {fsm}, flat {flat}   expected [17.1, 18.5, 20.0, 21.2], flat 24.0 "
      f"(matches the stair table and the 24 door default)")

v_flat, v_stair = round(top_speed_fps(FLAT_K), 1), round(top_speed_fps(C.SFPE_STAIRS[1]["k"]), 1)
check("U3", (v_flat, v_stair) == (3.9, 3.0) and v_flat == C.WALK_SPEED_DEFAULT_FPS,
      f"top speed flat {v_flat} ft/s, 7/11 stairs {v_stair} ft/s   expected 3.9 and 3.0")

sp = [round(sfpe_speed(FLAT_K, d), 2) for d in (0.02, 0.20, 0.35)]
check("U4", sp == [233.75, 117.7, 0.0], f"S at D=0.02/0.20/0.35 -> {sp} ft/min   expected [233.75, 117.7, 0]")

g = stair_geometry(12, 1)
check("U5", (g["risers"], round(g["run_ft"], 2), round(g["slope_ft"], 2), g["landings"]) == (21, 18.33, 21.91, 0),
      f"H=12 ft 7/11 -> n={g['risers']}, run={g['run_ft']:.2f} ft, length={g['slope_ft']:.2f} ft, "
      f"landings={g['landings']}   expected 21, 18.33, 21.91, 0")
g = stair_geometry(20, 1)
check("U6", (g["risers"], g["landings"]) == (35, 1),
      f"H=20 ft 7/11 -> n={g['risers']}, landings={g['landings']}   expected 35, 1")


def density_kinds(n):
    return {p.kind for p in check_layout(room(people=n)) if "denser" in p.message or "density limit" in p.message}


d833, d834, d500, d501 = (density_kinds(n) for n in (833, 834, 500, 501))
check("U7", "error" not in d833 and "error" in d834 and not d500 and d501 == {"warning"},
      f"2,500 sq ft room: 833 -> {sorted(d833) or 'OK'}, 834 -> {sorted(d834)}, 500 -> {sorted(d500) or 'OK'}, "
      f"501 -> {sorted(d501)}   expected 833 no error, 834 error, 500 no warning, 501 warning")


def nfpa_row(cid, kind):
    return [r for r in all_runs[cid].nfpa if r["kind"] == kind] if cid in all_runs else []


if all(c in all_runs for c in ("V1", "V3", "V5")):
    v1 = nfpa_row("V1", "door")
    v3 = nfpa_row("V3", "door")
    v5 = nfpa_row("V5", "stair")
    ok = (len(v1) == 1 and math.isclose(v1[0]["required_in"], 100) and not v1[0]["passes"]
          and len(v3) == 2 and all(math.isclose(r["required_in"], 50) and r["passes"] for r in v3)
          and len(v5) == 1 and math.isclose(v5[0]["required_in"], 150) and not v5[0]["passes"])
    desc = lambda r: (f"{r['people']}×{r['in_per_person']} in = {r['required_in']:.0f} in ({r['required_ft']:.2f} ft) "
                      f"vs {r['provided_ft']:g} ft {'PASS' if r['passes'] else 'FAIL'}")
    check("U8", ok, "NFPA: V1 " + "; ".join(map(desc, v1)) + " | V3 " + "; ".join(map(desc, v3))
                    + " | V5 stair " + "; ".join(map(desc, v5)))
else:
    check("U8", False, "NFPA check needs V1, V3, and V5 to run")

g1, g2 = group_size(5000), group_size(28800)
check("U9", (g1, g2) == (1, 6), f"group size N=5,000 -> {g1}, N=28,800 -> {g2}   expected 1 and 6")

msgs = []
bad = [("blank people count", "", (1, 2000, True, "people")), ("−5", "-5", (1, 2000, True, "people")),
       ("2.5", "2.5", (1, 2000, True, "people")), ('"1,000"', "1,000", (1, 2000, True, "people")),
       ("0 ft door", "0", (*C.DOOR_WIDTH_RANGE_FT, False, "ft")), ("0 flow rate", "0", (*C.FLOW_RANGE, False, ""))]
ok = True
for name, text, (lo, hi, whole, unit) in bad:
    v, m = parse_number(text, lo, hi, whole, unit)
    ok &= v is None and bool(m)
    msgs.append(f"{name}: {m}")
lay = room(people=0)
lay.add_level()
lay.levels[1].walls[0, :] = True
before = len(lay.doors)
reason = lay.door_fits(1, 20, 0, "h", 3, "exit")
ok &= bool(reason) and len(lay.doors) == before
msgs.append(f"exit on Level 2: {reason}")
check("U10", ok, "rejected with a message: " + " | ".join(msgs))

again = run_simulation(room(), flow_only=True)
same = all_runs.get("V1") is not None and again.out_times == all_runs["V1"].out_times
cons = all(r.conservation_ok for r in all_runs.values())
check("U11", cons and same, f"inside + out = N at every step in {len(all_runs)} runs: {cons}; "
                            f"V1 run twice gives identical results: {same}")

normal = run_simulation(room(), flow_only=False)
fo = all_runs["V1"].t100 if "V1" in all_runs else None
ok = normal.t100 is not None and fo is not None and fo - 1e-9 <= normal.t100 <= fo + 0.5 and normal.conservation_ok
check("U12", ok, f"V1 normal mode t100 {normal.t100:.2f} min vs flow-only {fo:.2f} min   expected between "
                 f"{fo:.2f} and {fo + 0.5:.2f}" if normal.t100 and fo else "V1 normal mode did not finish")

# ---------------------------------------------------------------- files (Stage 7)
import datetime                                                        # noqa: E402
import json                                                            # noqa: E402
import tempfile                                                        # noqa: E402

from getout.files import project as gp                                 # noqa: E402
from getout.files.report_data import rank_bottlenecks                  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="getout-validation-"))


def same_layout(a, b):
    sa, sb = a.snapshot(), b.snapshot()
    for key in ("mode", "doors", "stairs", "obstacles", "rooms", "aisles", "voms", "walk_speed", "premove_min",
                "next_id", "stadium"):
        if sa[key] != sb[key]:
            return f"{key} differ"
    if [(n, h, sh, bits.tobytes()) for n, h, sh, bits in sa["levels"]] != \
            [(n, h, sh, bits.tobytes()) for n, h, sh, bits in sb["levels"]]:
        return "levels differ"
    for key in ("people", "seats"):
        if not np.array_equal(sa[key], sb[key]):
            return f"{key} differ"
    za, zb = sa["zones"], sb["zones"]
    if (za is None) != (zb is None) or (za is not None and not all(np.array_equal(x, y) for x, y in zip(za, zb))):
        return "zones differ"
    return None


def round_trip(name, lay, events=(), flow=True):
    path = tmp / f"{name}.getout"
    gp.save(path, gp.Project(lay, "Scenario 1", list(events), None))
    back = gp.load(path)
    diff = same_layout(lay, back.layout)
    ev_same = [gp._event_dict(e) for e in events] == [gp._event_dict(e) for e in back.events]
    r1_ = run_simulation(lay, flow_only=flow, events=list(events) or None)
    r2_ = run_simulation(back.layout, flow_only=flow, events=list(back.events) or None)
    same = r1_.out_times == r2_.out_times and r1_.stuck == r2_.stuck
    kb = path.stat().st_size / 1024
    return diff is None and ev_same and same, f"{name} {kb:,.0f} KB: layout {'same' if diff is None else diff}" \
        f", events {'same' if ev_same else 'differ'}, results {'identical' if same else 'differ'}"


from getout.engine import stadium as _st                               # noqa: E402
v1_lay = room()
scen = [new_event(1, "fire", 0, 26, 45, r0=5, growth=2), new_event(2, "smoke", 0, None, None, fire_id=1),
        new_event(3, "threat", 0, 10, 10, radius=5, buffer=5), new_event(4, "package", 0, 40, 10, radius=10),
        new_event(5, "medical", 0, 30, 30), new_event(6, "alarm", 0, 20, 20, scope="level"),
        new_event(7, "power", 0, levels=[0]), new_event(8, "structural", 0, rect=(5, 30, 15, 34)),
        new_event(9, "weather", 0, shelter=[(0, pack_mask(np.eye(52, dtype=bool)))]),
        new_event(10, "blocked", 0, target=("door", v1_lay.doors[0].id))]
scen[0].start = 0.5
checks = [round_trip("V1", room()), round_trip("V5", two_levels()), round_trip("Stadium preset", _st.preset()),
          round_trip("V1 + 10-event scenario", v1_lay, scen, flow=False)]
check("U13", all(c[0] for c in checks), "save then open: " + " | ".join(c[1] for c in checks))

# U14: bad files are refused, and nothing changes
good = tmp / "V1.getout"
data = json.loads(good.read_text())
bad = {"not a GETOUT! file": "hello, world",
       "damaged file": good.read_text()[: len(good.read_text()) // 2],
       "newer format version": json.dumps({**data, "version": 99}),
       "0 ft door": json.dumps({**data, "layout": {**data["layout"], "doors": [
           {**data["layout"]["doors"][0], "width": 0}]}})}
msgs, ok = [], True
current = room()
before = current.snapshot()
for name, text in bad.items():
    f = tmp / f"bad {name}.getout"
    f.write_text(text)
    try:
        gp.load(f)
        ok = False
        msgs.append(f"{name}: OPENED (should be refused)")
    except gp.ProjectError as ex:
        msgs.append(f"{name}: {ex}")
after = current.snapshot()
ok &= all(np.array_equal(before[k], after[k]) if isinstance(before[k], np.ndarray) else before[k] == after[k]
          for k in ("people", "doors", "walk_speed"))
check("U14", ok, "refused with a message: " + " | ".join(msgs))

# U15: Excel export of V1, read back
try:
    import openpyxl
    from getout.files.excel import export
    res = all_runs["V1"]
    ranked = rank_bottlenecks(res)
    entry = {"n": 1, "name": "Run 1", "time": datetime.datetime.now(), "results": res, "layout": room(),
             "target": None, "badge": None, "worst": ranked[0]["label"], "version": 0,
             "summary": "500 people · 1 exit · 1 level", "scenario": False, "events": [], "baseline": None}
    xl = tmp / "V1.xlsx"
    export(xl, entry, [entry])
    wb = openpyxl.load_workbook(xl)
    summ = {row[0]: row[1] for row in wb["Summary"].iter_rows(min_row=2, values_only=True) if row and row[0]}
    times = (summ.get("t50 · half out"), summ.get("t90 · 90% out"), summ.get("t100 · everyone out"))
    bn = list(wb["Bottlenecks"].iter_rows(min_row=2, max_row=2, values_only=True))[0]
    rem_rows = sum(1 for r in wb["Remaining"].iter_rows(min_row=2, values_only=True) if r[0] is not None)
    expected_rows = len(res.times_s)
    ok = times == (2.08, 3.75, 4.17) and bn[1] == "Exit A" and bn[4] == 500 and \
        rem_rows == expected_rows and expected_rows == int(round(res.t100 * 60)) + 1
    check("U15", ok, f"Excel export of V1 read back: sheets {wb.sheetnames}; Summary t50/t90/t100 {times}; "
                     f"Bottlenecks #1 {bn[1]} with {bn[4]} through; Remaining {rem_rows} rows "
                     f"(0 to {res.t100 * 60:.0f} s, one per second)   expected 2.08/3.75/4.17, Exit A 500, "
                     f"{int(round(res.t100 * 60)) + 1} rows")
except ImportError:
    check("U15", False, "openpyxl isn't installed (pip install -r requirements.txt)")

n_pass = sum(s == "PASS" for s, _, _ in results)
n_fail = sum(s == "FAIL" for s, _, _ in results)
n_nb = sum(s == "NOT BUILT YET" for s, _, _ in results)
print(f"\n{n_pass} passed, {n_fail} failed, {n_nb} not built yet")
sys.exit(1 if n_fail else 0)
