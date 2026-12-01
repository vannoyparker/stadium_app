"""Stadium mode: the seating-bowl generator (spec.md, Inputs -> Stadium mode; Calculations 6).

Pure Python + numpy (no tkinter). The bowl is built from the normal layout parts,
so every piece can be edited afterward with the normal tools:

  - Each deck is one level. All decks share one footprint (stacked), so the stairs
    between concourses line up from level to level.
  - Seen from the field outward, each side of the bowl is:
        field (walled off, drawn plain) | railing | cross-aisle | rows of seats |
        back wall | concourse | outer wall (the floor edge)
  - Rows are "Fixed seat row" obstacles with a 1-2 ft walkway in front of them, so
    people walk along their row, single file, to the nearest aisle.
  - Aisles cross the rows. They are aisle stairs (Aisle objects): each seating row
    is split into equal steps of at most 8 in, the closest SFPE stair-table row
    sets their speed and flow, and capacity comes from the aisle's effective width.
  - Aisles lead down to the cross-aisle, where vomitories (Vomitory objects) run
    under the seats to the concourse: corridors with capacity 24 x We. With 0
    vomitories per section, the aisles lead up through openings in the back wall
    straight onto the concourse instead.
  - Stairs between concourses connect each deck to the one below. Gates (exit doors
    with a 4-40 ft width range) sit in Level 1's outer wall.

Even loads (so the hand calculation in validation case V6 holds): when the sections
divide evenly among the stairs (or among the gates, for one deck), sections are
dealt to the four sides in whole groups, and each stair and gate sits at the
center of its own group of sections, with the stair's entry at that center.
"""

import math

import numpy as np

from . import constants as C
from .geometry import cells_for_width
from .layout import Aisle, Layout, Level, Obstacle, Stair, Vomitory

# drawing zones (int8 per cell; used only to color the map)
ZONE_NONE, ZONE_FIELD, ZONE_APRON, ZONE_RAIL, ZONE_CROSS, ZONE_SEATING, ZONE_AISLE, \
    ZONE_CONCOURSE, ZONE_TRIM, ZONE_VOID = range(10)

SIDES = ("top", "bottom", "left", "right")
INWARD = {"top": "S", "bottom": "N", "left": "E", "right": "W"}      # toward the field
OUTWARD = {"top": "N", "bottom": "S", "left": "W", "right": "E"}
_EPS = 1e-9


def defaults(shape=C.STADIUM_DEFAULT_SHAPE):
    s = {k: v[2] for k, v in C.STADIUM_RANGES.items()}
    s["shape"] = shape
    s["field_w"], s["field_d"] = C.STADIUM_SHAPES[shape]["field"]
    s["colors"] = C.COLOR_DEFAULT
    return s


def seat_count(st):
    return int(st["decks"] * st["sections"] * st["rows"] * st["seats"])


def aisle_steps(rise_in, depth_in):
    """Aisle stair steps for one seating row: n equal steps of at most 8 in.
    The SFPE table row is the one with the closest riser (then the closest tread);
    `in_table` is False when the riser falls outside the table's risers."""
    n = max(1, math.ceil(rise_in / C.AISLE_STEP_MAX_IN - _EPS))
    riser, tread = rise_in / n, depth_in / n
    row = min(range(len(C.SFPE_STAIRS)),
              key=lambda i: (abs(C.SFPE_STAIRS[i]["riser"] - riser), abs(C.SFPE_STAIRS[i]["tread"] - tread)))
    lo = min(r["riser"] for r in C.SFPE_STAIRS)
    hi = max(r["riser"] for r in C.SFPE_STAIRS)
    return {"steps": n, "riser": riser, "tread": tread, "row": row,
            "in_table": lo - _EPS <= riser <= hi + _EPS}


def nfpa_rows(seats, row_depth_in):
    """NFPA 101 seat rows with aisles at both ends. Returns a problem message or None."""
    if seats > C.NFPA_ROW_MAX_SEATS:
        return (f"{seats} seats between aisles is more than the {C.NFPA_ROW_MAX_SEATS} NFPA 101 allows "
                f"in a row with aisles at both ends.")
    need = min(C.NFPA_ROW_CLEAR_CAP_IN,
               C.NFPA_ROW_CLEAR_BASE_IN + C.NFPA_ROW_CLEAR_PER_SEAT_IN * max(0, seats - 14))
    clear = row_depth_in - C.SEAT_DEPTH_IN
    if clear < need - _EPS:
        return (f"Rows of {seats} seats need {need:.1f} in clear between rows (NFPA 101); "
                f"a {row_depth_in:g} in row depth leaves about {clear:.1f} in "
                f"(assuming {C.SEAT_DEPTH_IN} in seats).")
    return None


def _alloc(n, weights, min_each=0):
    """Split n whole items over len(weights) parts in proportion (largest remainder)."""
    k = len(weights)
    out = [0] * k
    if min_each and n >= min_each * k:
        out = [min_each] * k
        n -= min_each * k
    total = sum(weights)
    if n <= 0 or total <= 0:
        return out
    quota = [n * w / total for w in weights]
    base = [math.floor(q + _EPS) for q in quota]
    rest = n - sum(base)
    order = sorted(range(k), key=lambda i: (-(quota[i] - base[i]), i))
    for i in order[:rest]:
        base[i] += 1
    return [a + b for a, b in zip(out, base)]


def plan(st):
    """All the sizes the generator needs, without building anything. Includes the
    floor size, so the screen can show it before generating."""
    rd = st["row_depth"] / 12
    sw = st["seat_width"] / 12
    awc = cells_for_width(st["aisle_width"])
    swc = math.ceil(st["seats"] * sw - _EPS)
    ca = awc                                            # cross-aisle depth = aisle width
    rows_d = math.ceil(st["rows"] * rd - _EPS)
    cd = math.ceil(st["concourse"] - _EPS)
    margin = 1 + ca + rows_d + 1 + cd + 1               # railing .. outer wall
    fw, fd = st["field_w"], st["field_d"]
    weights = [fw, fw, fd, fd]
    S = st["sections"]
    driver = st["stairs"] if st["decks"] >= 2 else st["gates"]
    if driver and S % driver == 0:
        groups = _alloc(driver, weights)
        per_side = [g * (S // driver) for g in groups]
    else:
        per_side = _alloc(S, weights, min_each=1)
    span = [n * swc + (n + 1) * awc if n else 0 for n in per_side]
    inner_w = max(math.ceil(fw - _EPS) + 2 * C.FIELD_APRON_FT, span[0], span[1])
    inner_d = max(math.ceil(fd - _EPS) + 2 * C.FIELD_APRON_FT, span[2], span[3])
    return {
        "rd": rd, "sw": sw, "awc": awc, "swc": swc, "ca": ca, "rows_d": rows_d, "cd": cd,
        "margin": margin, "per_side": per_side, "span": span,
        "inner_w": inner_w, "inner_d": inner_d,
        "W": inner_w + 2 * margin, "D": inner_d + 2 * margin,
        "seats": seat_count(st),
        "steps": aisle_steps(st["row_rise"], st["row_depth"]),
    }


class _Frame:
    """Maps a side's local coordinates to the grid. u runs along the side (in +x or +y);
    v runs outward from the railing (v = 0 is the first cell past the railing)."""

    def __init__(self, side, ix0, iy0, ix1, iy1):
        self.side, self.ix0, self.iy0, self.ix1, self.iy1 = side, ix0, iy0, ix1, iy1
        self.length = (ix1 - ix0) if side in ("top", "bottom") else (iy1 - iy0)

    def point(self, u, v):
        """Grid point (floats) for local point (u, v)."""
        s = self.side
        if s == "bottom":
            return self.ix0 + u, self.iy1 + 1 + v
        if s == "top":
            return self.ix0 + u, self.iy0 - 1 - v
        if s == "right":
            return self.ix1 + 1 + v, self.iy0 + u
        return self.ix0 - 1 - v, self.iy0 + u

    def rect(self, u0, v0, u1, v1):
        """Grid rect (x0, y0, x1, y1) for local cells u0 <= u < u1, v0 <= v < v1."""
        ax, ay = self.point(u0, v0)
        bx, by = self.point(u1, v1)
        return int(round(min(ax, bx))), int(round(min(ay, by))), int(round(max(ax, bx))), int(round(max(ay, by)))

    @property
    def along_x(self):
        return self.side in ("top", "bottom")


def generate(st):
    """Build the bowl. Returns (layout, None), or (None, reason) when it can't be built."""
    P = plan(st)
    W, D, M = P["W"], P["D"], P["margin"]
    fmax = C.FLOOR_MAX_FT["stadium"]
    if W > fmax or D > fmax:
        return None, (f"This bowl would need a {W:,} × {D:,} ft floor; Stadium mode allows up to "
                      f"{fmax:,} ft per side. Use fewer sections, rows, or seats between aisles, "
                      f"or a smaller field.")
    ca, rows_d, cd, awc, swc = P["ca"], P["rows_d"], P["cd"], P["awc"], P["swc"]
    rd, sw = P["rd"], P["sw"]
    ix0, iy0 = M, M
    ix1, iy1 = M + P["inner_w"], M + P["inner_d"]
    decks = int(st["decks"])
    steps = P["steps"]
    height = C.HEIGHT_DEFAULT_FT["stadium"]

    # ---- ring distance: 0 inside the field area, 1 railing, 2.. seating band, ...
    yy, xx = np.indices((D, W))
    dist = np.maximum.reduce([ix0 - xx, xx - (ix1 - 1), iy0 - yy, yy - (iy1 - 1), np.zeros_like(xx)])
    back = 1 + ca + rows_d + 1                          # ring distance of the back wall
    walls = np.ones((D, W), dtype=bool)
    zones = np.full((D, W), ZONE_VOID, dtype=np.int8)
    zones[dist == 0] = ZONE_APRON
    fw, fd = math.ceil(st["field_w"] - _EPS), math.ceil(st["field_d"] - _EPS)
    fx0 = ix0 + (P["inner_w"] - fw) // 2
    fy0 = iy0 + (P["inner_d"] - fd) // 2
    zones[fy0:fy0 + fd, fx0:fx0 + fw] = ZONE_FIELD
    zones[dist == 1] = ZONE_RAIL
    zones[dist == back] = ZONE_TRIM
    conc = (dist > back) & (dist < M)
    walls[conc] = False
    zones[conc] = ZONE_CONCOURSE
    zones[dist == M] = ZONE_TRIM

    lay = Layout(mode="stadium")
    lay.stadium = dict(st)
    frames = {side: _Frame(side, ix0, iy0, ix1, iy1) for side in SIDES}

    # ---- seating band, rows, aisles, vomitories (the same on every deck)
    row_bands = []
    for r in range(int(st["rows"])):
        v0 = ca + math.floor(r * rd + _EPS)
        v1 = ca + (rows_d if r == st["rows"] - 1 else math.floor((r + 1) * rd + _EPS))
        row_bands.append((v0, v1))
    vom_cells = cells_for_width(st["vom_width"])
    side_plan = {}
    for k, side in enumerate(SIDES):
        n = P["per_side"][k]
        if not n:
            continue
        f = frames[side]
        su0 = (f.length - P["span"][k]) // 2
        aisles = [su0 + j * (swc + awc) for j in range(n + 1)]
        sections = [a + awc for a in aisles[:-1]]
        side_plan[side] = (f, su0, P["span"][k], aisles, sections)

    seats_xy = []                                       # (x, y) on one deck
    obstacles, aisle_defs, vom_defs = [], [], []
    for side in SIDES:
        if side not in side_plan:
            continue
        f, su0, span, aisles, sections = side_plan[side]
        x0, y0, x1, y1 = f.rect(su0, 0, su0 + span, ca + rows_d)
        walls[y0:y1, x0:x1] = False
        zones[y0:y1, x0:x1] = ZONE_SEATING
        x0, y0, x1, y1 = f.rect(su0, 0, su0 + span, ca)
        zones[y0:y1, x0:x1] = ZONE_CROSS
        for s0 in sections:
            for v0, v1 in row_bands:
                ox0, oy0, ox1, oy1 = f.rect(s0, v1 - 1, s0 + swc, v1)
                obstacles.append((ox0, oy0, swc, f.along_x))
                for q in range(int(st["seats"])):
                    seats_xy.append(f.point(s0 + (q + 0.5) * sw, v1 - 1.5))
        for a0 in aisles:
            v_end = ca + rows_d + (1 if st["voms"] == 0 else 0)
            x0, y0, x1, y1 = f.rect(a0, ca, a0 + awc, v_end)
            walls[y0:y1, x0:x1] = False
            zones[y0:y1, x0:x1] = ZONE_AISLE
            down = INWARD[side] if st["voms"] else OUTWARD[side]
            aisle_defs.append((x0, y0, x1 - x0, y1 - y0, down))
        if st["voms"]:
            for s0 in sections:
                for j in range(int(st["voms"])):
                    c = s0 + swc * (j + 1) / (st["voms"] + 1)
                    u0 = int(round(c - vom_cells / 2))
                    mx0, my0, _, _ = f.rect(u0, ca - 1, u0 + vom_cells, ca)
                    px0, py0, _, _ = f.rect(u0, ca + rows_d + 1, u0 + vom_cells, ca + rows_d + 2)
                    vom_defs.append((mx0, my0, "h" if f.along_x else "v", px0, py0, rows_d + 2))

    # vomitories may not overlap each other
    taken = set()
    for mx0, my0, orient, *_ in vom_defs:
        cells = [(mx0 + i, my0) if orient == "h" else (mx0, my0 + i) for i in range(vom_cells)]
        if taken.intersection(cells):
            return None, (f"The vomitories overlap: {st['voms']} per section at {st['vom_width']:g} ft wide "
                          f"don't fit in a {swc} ft section. Use narrower vomitories or fewer per section.")
        taken.update(cells)

    # ---- levels (decks)
    for d in range(decks):
        lay.levels.append(Level(f"Deck {d + 1}", height, walls.copy()))
    lay.zones = [zones.copy() for _ in range(decks)]
    for d in range(decks):
        for ox0, oy0, length, horiz in obstacles:
            o = Obstacle(lay.new_id(), d, "Fixed seat row", ox0, oy0, length, 1, 0 if horiz else 90)
            lay.obstacles.append(o)
        for x, y, w, h, down in aisle_defs:
            a = Aisle(lay.new_id(), d, x, y, w, h, down, float(st["aisle_width"]), steps["riser"],
                      steps["tread"], steps["row"], label=f"Aisle {len(lay.aisles) + 1}")
            lay.aisles.append(a)
        for mx0, my0, orient, px0, py0, length in vom_defs:
            v = Vomitory(lay.new_id(), d, mx0, my0, orient, px0, py0, float(st["vom_width"]), float(length),
                         label=f"Vom {len(lay.voms) + 1}")
            lay.voms.append(v)
    if seats_xy:
        one = np.array(seats_xy, dtype=float)
        lay.seats = np.vstack([np.column_stack([np.full(len(one), d, dtype=float), one]) for d in range(decks)])

    # ---- stairs between concourses and gates, each at the center of its group of sections
    def centers(count):
        """(side, u) positions: count items dealt to the sides by their sections, each at the
        center of an equal share of that side's seating."""
        weights = [P["per_side"][k] for k in range(4)]
        if sum(weights) == 0:
            weights = [1, 1, 1, 1]
        share = _alloc(count, weights)
        out = []
        for k, side in enumerate(SIDES):
            m = share[k]
            if not m:
                continue
            if side in side_plan:
                f, su0, span, _a, secs = side_plan[side]
            else:
                f, su0, span, secs = frames[side], 0, frames[side].length, []
            if secs and len(secs) % m == 0:
                g = len(secs) // m                      # whole groups: the exact middle of each group
                for j in range(m):
                    out.append((side, (secs[j * g] + secs[(j + 1) * g - 1] + swc) / 2))
            else:
                for j in range(m):
                    out.append((side, su0 + (j + 0.5) * span / m))
        return out

    across = cells_for_width(st["stair_width"])
    for upper in range(1, decks):
        for side, uc in centers(int(st["stairs"])):
            f = frames[side]
            probe = Stair(0, upper, 0, 0, "E" if f.along_x else "S", float(st["stair_width"]))
            length = lay.stair_geometry(probe)["footprint_ft"]
            shift = ((upper - 1) % 2) * (length + 4)
            u0 = int(round(uc)) + shift
            v0 = back + 1 + (cd - across) // 2 - 2      # local v of the stair's inner edge
            x0, y0, _, _ = f.rect(u0, v0, u0 + length, v0 + across) if f.along_x else \
                f.rect(u0, v0, u0 + length, v0 + across)
            st_obj = lay.add_stair(upper, x0, y0, "E" if f.along_x else "S")
            st_obj.width = float(st["stair_width"])
            reason = lay.stair_fits(st_obj)
            if reason:
                return None, (f"{st_obj.label} doesn't fit in the concourse ({reason}) Use fewer or narrower "
                              f"stairs, or a deeper concourse.")
            lay.stairs.append(st_obj)

    gate_w = float(st["gate_width"])
    n_cells = cells_for_width(gate_w)
    for side, uc in centers(int(st["gates"])):
        f = frames[side]
        gx, gy = f.point(uc, 0)
        if side == "top":
            x, y, orient = int(round(gx)) - n_cells // 2, 0, "h"
        elif side == "bottom":
            x, y, orient = int(round(gx)) - n_cells // 2, D - 1, "h"
        elif side == "left":
            x, y, orient = 0, int(round(gy)) - n_cells // 2, "v"
        else:
            x, y, orient = W - 1, int(round(gy)) - n_cells // 2, "v"
        reason = lay.door_fits(0, x, y, orient, gate_w, "exit")
        if reason:
            return None, f"A gate doesn't fit on the outer wall ({reason}) Use fewer or narrower gates."
        lay.add_door(0, x, y, orient, width=gate_w, kind="exit", gate=True)
    return lay, None


def preset():
    """The Stadium preset: generator defaults, one person per seat at 100% occupancy."""
    st = defaults()
    lay, reason = generate(st)
    if lay is None:
        raise RuntimeError(reason)
    lay.fill_seats(st["occupancy"])
    return lay
