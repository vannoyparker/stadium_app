"""Layout input checks (spec.md, Inputs -> Input checks).

check_layout() lists every problem. Errors block Run; warnings let it run.
Each problem says where it is (level and rectangles/cells) so the map can
highlight it. Pure Python + numpy, no tkinter.
"""

from dataclasses import dataclass, field

import numpy as np

from . import constants as C
from .layout import label_regions, rects_overlap

OUTSIDE = ("outside",)


@dataclass
class Problem:
    kind: str                       # "error" or "warning"
    message: str
    level: int = None               # 0-based level index, or None for the whole layout
    rects: list = field(default_factory=list)   # (x0, y0, x1, y1) to highlight on that level
    mask: np.ndarray = None         # cells to highlight on that level


def _far(value, default):
    return value < default * C.FAR_LOW or value > default * C.FAR_HIGH


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _where(mask):
    x0, y0, x1, y1 = _bbox(mask)
    return f"around x {x0}–{x1} ft, y {y0}–{y1} ft"


def check_layout(lay):
    problems = []
    E = lambda *a, **k: problems.append(Problem("error", *a, **k))
    W = lambda *a, **k: problems.append(Problem("warning", *a, **k))
    n_levels = len(lay.levels)

    # ---- people count and settings ----
    if len(lay.people) > lay.people_max:
        E(f"{len(lay.people):,} people placed; {lay.mode.title()} mode allows up to {lay.people_max:,}.")
    lo, hi = C.WALK_SPEED_RANGE_FPS
    if not (lo <= lay.walk_speed <= hi):
        E(f"Walking speed {lay.walk_speed:g} ft/s is outside {lo:g}–{hi:g} ft/s.")
    elif _far(lay.walk_speed, C.WALK_SPEED_DEFAULT_FPS):
        W(f"Walking speed {lay.walk_speed:g} ft/s is far from the default {C.WALK_SPEED_DEFAULT_FPS} ft/s.")
    if not (C.PREMOVE_RANGE_MIN[0] <= lay.premove_min <= C.PREMOVE_RANGE_MIN[1]):
        E(f"Pre-movement time {lay.premove_min:.2f} min is outside 0–{C.PREMOVE_RANGE_MIN[1]} min.")

    # ---- doors ----
    door_ok = {}
    for d in lay.doors:
        lv = lay.levels[d.level]
        r = d.rect()
        cells = d.cells()
        inside = lay.in_floor(d.level, r)
        on_wall = inside and all(lv.walls[y, x] for x, y in cells)
        ok = True
        if not inside:
            E(f"{d.label} goes past the edge of the floor on Level {d.level + 1}.", d.level, [r])
            ok = False
        elif not on_wall:
            mid = cells[len(cells) // 2]
            if lv.walls[mid[1], mid[0]]:
                E(f"{d.label} ({d.width:g} ft) is wider than the straight wall it sits on.", d.level, [r])
            else:
                E(f"{d.label} isn't on a wall.", d.level, [r])
            ok = False
        if d.kind == "exit" and (d.level != 0 or (inside and not lay.on_outside_wall(d.level, d))):
            E(f"{d.label} is an exit door, but exits can only go on Level 1's outside wall.", d.level, [r])
            ok = False
        if d.kind == "interior" and ok:
            # both sides of an interior door must be open floor
            for side in _door_sides(lay, d):
                if side is OUTSIDE or side is None:
                    E(f"{d.label} doesn't connect two spaces (a wall or the floor edge is on one side).",
                      d.level, [r])
                    ok = False
                    break
        for o in lay.doors:
            if o.id < d.id and o.level == d.level and rects_overlap(o.rect(), r):
                E(f"{d.label} overlaps {o.label}.", d.level, [r, o.rect()])
        if _far(d.flow, C.DOOR_FLOW_DEFAULT):
            W(f"{d.label}: flow rate {d.flow:g} people/ft/min is far from the default "
              f"{C.DOOR_FLOW_DEFAULT}.", d.level, [r])
        door_ok[d.id] = ok

    # ---- stairs ----
    stair_ok = {}
    for s in lay.stairs:
        r = lay.stair_rect(s)
        ok = True
        if s.upper == 0:
            E(f"{s.label} is on Level 1, which has no level below.", 0, [r])
            ok = False
        if s.upper >= n_levels:
            E(f"{s.label} connects to a level that doesn't exist.", None)
            ok = False
        for lv in lay.stair_levels(s):
            if not lay.in_floor(lv, r):
                E(f"{s.label} goes past the edge of the floor on Level {lv + 1}.", lv, [r])
                ok = False
                continue
            x0, y0, x1, y1 = r
            if lay.levels[lv].walls[y0:y1, x0:x1].any() or lay.obstacle_mask(lv)[y0:y1, x0:x1].any():
                E(f"{s.label} has a wall or obstacle in its footprint on Level {lv + 1}.", lv, [r])
                ok = False
            for d in lay.doors:
                if d.level == lv and rects_overlap(d.rect(), r):
                    E(f"{s.label} overlaps {d.label} on Level {lv + 1}.", lv, [r, d.rect()])
                    ok = False
            for t in lay.stairs_on(lv):
                if t.id < s.id and rects_overlap(lay.stair_rect(t), r):
                    E(f"{s.label} overlaps {t.label} on Level {lv + 1}.", lv, [r, lay.stair_rect(t)])
                    ok = False
        table = C.SFPE_STAIRS[s.row]
        if _far(s.flow_value(), table["flow"]):
            W(f"{s.label}: flow rate {s.flow_value():g} people/ft/min is far from the table value "
              f"{table['flow']}.", s.upper, [r])
        if _far(s.speed_value(), table["speed"]):
            W(f"{s.label}: walking speed {s.speed_value():g} ft/s is far from the table value "
              f"{table['speed']}.", s.upper, [r])
        stair_ok[s.id] = ok

    # ---- stadium: vomitories, aisle stairs, seat rows ----
    vom_ok = {}
    for v in lay.voms:
        ok = True
        if not (0 <= v.level < n_levels):
            E(f"{v.label} is on a level that doesn't exist.")
            vom_ok[v.id] = False
            continue
        lv = lay.levels[v.level]
        obst = lay.obstacle_mask(v.level)
        for what, r, cells in (("mouth", v.rect(), v.cells()), ("concourse opening", v.out_rect(), v.out_cells())):
            if not lay.in_floor(v.level, r):
                E(f"{v.label}'s {what} goes past the edge of the floor on Level {v.level + 1}.", v.level, [r])
                ok = False
            elif any(lv.walls[y, x] or obst[y, x] for x, y in cells):
                E(f"{v.label}'s {what} is covered by a wall or obstacle on Level {v.level + 1}.", v.level, [r])
                ok = False
        if ok:
            for d in lay.doors:
                if d.level == v.level and (rects_overlap(d.rect(), v.rect()) or rects_overlap(d.rect(), v.out_rect())):
                    E(f"{v.label} overlaps {d.label}.", v.level, [v.rect(), d.rect()])
                    ok = False
            for t in lay.stairs_on(v.level):
                r = lay.stair_rect(t)
                if rects_overlap(r, v.rect()) or rects_overlap(r, v.out_rect()):
                    E(f"{v.label} overlaps {t.label} on Level {v.level + 1}.", v.level, [v.rect(), r])
                    ok = False
            for o in lay.voms:
                if o.id < v.id and o.level == v.level and (
                        rects_overlap(o.rect(), v.rect()) or rects_overlap(o.out_rect(), v.out_rect())):
                    E(f"{v.label} overlaps {o.label}.", v.level, [v.rect(), o.rect()])
                    ok = False
        if _far(v.flow, C.DOOR_FLOW_DEFAULT):
            W(f"{v.label}: flow rate {v.flow:g} people/ft/min is far from the default {C.DOOR_FLOW_DEFAULT}.",
              v.level, [v.rect()])
        vom_ok[v.id] = ok
    for a in lay.aisles:
        if not (0 <= a.level < n_levels) or not lay.in_floor(a.level, a.rect()):
            E(f"{a.label} goes past the edge of the floor.", a.level if 0 <= a.level < n_levels else None)
            continue
        table = C.SFPE_STAIRS[a.row]
        if _far(a.flow_value(), table["flow"]):
            W(f"{a.label}: flow rate {a.flow_value():g} people/ft/min is far from the table value "
              f"{table['flow']}.", a.level, [a.rect()])
    if lay.stadium and lay.aisles:
        from .stadium import aisle_steps, nfpa_rows
        st = lay.stadium
        steps = aisle_steps(st["row_rise"], st["row_depth"])
        if not steps["in_table"]:
            W(f"Aisle stairs: each {st['row_rise']:g} in seating row splits into {steps['steps']} step{'s' if steps['steps'] != 1 else ''} of "
              f"{steps['riser']:.1f} in, outside the SFPE stair table (6.5–7.5 in risers); the closest row "
              f"({C.SFPE_STAIRS[steps['row']]['label']}) is used.")
        msg = nfpa_rows(int(st["seats"]), st["row_depth"])
        if msg:
            W(msg)

    # ---- exits ----
    exits = [d for d in lay.doors if d.kind == "exit" and door_ok.get(d.id)]
    open_exits = [d for d in exits if not d.blocked]
    if not exits:
        E("No exit. Add an exit door on Level 1's outside wall (the edge of the floor).", 0)
    elif not open_exits:
        E("All exits are blocked.", 0, [d.rect() for d in exits])

    # ---- density, per room ----
    rooms = []
    for i in range(n_levels):
        lab, count = lay.room_regions(i)
        rooms.append((lab, count))
        if not count:
            continue
        open_area = lay.placeable(i) | _seat_rows(lay, i)
        area = np.bincount(lab[open_area & (lab >= 0)], minlength=count)
        p = lay.people_on(i)
        if len(p):
            xs = np.clip(p[:, 1].astype(int), 0, lab.shape[1] - 1)
            ys = np.clip(p[:, 2].astype(int), 0, lab.shape[0] - 1)
            ids = lab[ys, xs]
            people = np.bincount(ids[ids >= 0], minlength=count)
        else:
            people = np.zeros(count, dtype=int)
        for rid in np.flatnonzero(people):
            n, a = int(people[rid]), int(area[rid])
            name = _room_name(lay, i, lab, rid)
            cap = a // C.DENSITY_ERROR_SQFT
            m = lab == rid
            if n > cap:
                E(f"{name} on Level {i + 1} holds at most {cap:,} people at the density limit "
                  f"(1 per {C.DENSITY_ERROR_SQFT} sq ft of {a:,} sq ft open floor and seat rows); it has {n:,}.",
                  i, [_bbox(m)])
            elif n * C.DENSITY_WARN_SQFT > a:
                W(f"{name} on Level {i + 1}: {n:,} people in {a:,} sq ft is denser than "
                  f"1 per {C.DENSITY_WARN_SQFT} sq ft.", i, [_bbox(m)])

    # ---- people inside walls or obstacles (after later edits) ----
    for i in range(n_levels):
        p = lay.people_on(i)
        if not len(p):
            continue
        ok_cells = lay.placeable(i)
        xs = np.clip(p[:, 1].astype(int), 0, ok_cells.shape[1] - 1)
        ys = np.clip(p[:, 2].astype(int), 0, ok_cells.shape[0] - 1)
        bad = ~ok_cells[ys, xs]
        if bad.any():
            m = np.zeros(ok_cells.shape, dtype=bool)
            m[ys[bad], xs[bad]] = True
            E(f"{int(bad.sum())} people on Level {i + 1} are inside a wall, obstacle, or stairs.", i, mask=m)

    # ---- paths to an exit ----
    if open_exits:
        _check_paths(lay, problems, rooms, door_ok, stair_ok, vom_ok)
    return problems


def _seat_rows(lay, level):
    """Cells covered by fixed seat rows (counted as floor area in the density check,
    since the people sitting there occupy them)."""
    lv = lay.levels[level]
    m = np.zeros(lv.walls.shape, dtype=bool)
    for o in lay.obstacles:
        if o.level == level and o.kind == "Fixed seat row":
            x0, y0, x1, y1 = o.rect()
            m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = True
    return m & ~lv.walls


def _room_name(lay, level, lab, rid):
    for r in lay.rooms:
        if r.level == level and 0 <= r.y < lab.shape[0] and 0 <= r.x < lab.shape[1] and lab[r.y, r.x] == rid:
            return f'"{r.text}"'
    return "A room"


def _door_sides(lay, d):
    """The two cells a door leads between, or OUTSIDE when a side is past the floor edge."""
    lv = lay.levels[d.level]
    cells = d.cells()
    mx, my = cells[len(cells) // 2]
    if d.orient == "h":
        sides = [(mx, my - 1), (mx, my + 1)]
    else:
        sides = [(mx - 1, my), (mx + 1, my)]
    out = []
    for x, y in sides:
        if not (0 <= x < lv.width and 0 <= y < lv.depth):
            out.append(OUTSIDE)
        elif lv.walls[y, x]:
            out.append(None)
        else:
            out.append((x, y))
    return out


def _check_paths(lay, problems, rooms, door_ok, stair_ok, vom_ok=None):
    """Connect movement areas through open doors and stairs, then find what can't reach an exit."""
    n_levels = len(lay.levels)
    move_lab = []
    for i in range(n_levels):
        free = ~lay.levels[i].walls & ~lay.obstacle_mask(i)
        move_lab.append(label_regions(free))

    # union-find over (level, region) nodes plus OUTSIDE
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    def node(level, x, y):
        lab = move_lab[level][0]
        rid = lab[y, x]
        return (level, int(rid)) if rid >= 0 else None

    for d in lay.doors:
        if d.blocked or not door_ok.get(d.id):
            continue
        lv = lay.levels[d.level]
        cells = d.cells()
        nodes = []
        for x, y in cells:
            for sx, sy in ((x, y - 1), (x, y + 1)) if d.orient == "h" else ((x - 1, y), (x + 1, y)):
                if not (0 <= sx < lv.width and 0 <= sy < lv.depth):
                    if d.kind == "exit":
                        nodes.append(OUTSIDE)
                elif not lv.walls[sy, sx]:
                    nd = node(d.level, sx, sy)
                    if nd:
                        nodes.append(nd)
        for a in nodes[1:]:
            union(nodes[0], a)

    for s in lay.stairs:
        if s.upper < 1 or s.upper >= n_levels:
            continue
        x0, y0, x1, y1 = lay.stair_rect(s)
        nodes = []
        for lv in (s.upper, s.upper - 1):
            if not lay.in_floor(lv, (x0, y0, x1, y1)):
                continue
            lab = move_lab[lv][0][y0:y1, x0:x1]
            nodes += [(lv, int(r)) for r in np.unique(lab[lab >= 0])]
        for a in nodes[1:]:
            union(nodes[0], a)

    for v in lay.voms:
        if not (vom_ok or {}).get(v.id):
            continue
        lab = move_lab[v.level][0]
        nodes = []
        for x, y in v.cells() + v.out_cells():
            if lab[y, x] >= 0:
                nodes.append((v.level, int(lab[y, x])))
        for a in nodes[1:]:
            union(nodes[0], a)

    out_root = find(OUTSIDE)
    reach = [np.array([find((i, r)) == out_root for r in range(move_lab[i][1])], dtype=bool)
             for i in range(n_levels)]

    for i in range(n_levels):
        lab, count = move_lab[i]
        if count == 0:
            continue
        reachable_cells = np.zeros(lab.shape, dtype=bool)
        if reach[i].any():
            reachable_cells[lab >= 0] = reach[i][lab[lab >= 0]]
        stuck_cells = (lab >= 0) & ~reachable_cells

        p = lay.people_on(i)
        trapped = 0
        if len(p):
            xs = np.clip(p[:, 1].astype(int), 0, lab.shape[1] - 1)
            ys = np.clip(p[:, 2].astype(int), 0, lab.shape[0] - 1)
            trapped = int(stuck_cells[ys, xs].sum())

        if not reach[i].any():
            msg = f"Level {i + 1} has no path to an exit"
            msg += f"; {trapped:,} people there are trapped." if trapped else "."
            problems.append(Problem("error", msg, i, mask=stuck_cells))
            continue

        # rooms (enclosed by walls) with no path at all
        rlab, rcount = rooms[i]
        reported = np.zeros(lab.shape, dtype=bool)
        for rid in range(rcount):
            room = rlab == rid
            if not (room & reachable_cells).any() and (room & (lab >= 0)).any():
                n = int(stuck_cells[ys, xs][rlab[ys, xs] == rid].sum()) if len(p) else 0
                name = _room_name(lay, i, rlab, rid)
                msg = f"{name} on Level {i + 1} ({_where(room)}) has no path to an exit"
                msg += f"; {n:,} people trapped." if n else "."
                problems.append(Problem("error", msg, i, mask=room))
                reported |= room
        # people cut off inside a reachable room (e.g. boxed in by obstacles)
        if len(p):
            extra = stuck_cells & ~reported
            n = int(extra[ys, xs].sum())
            if n:
                problems.append(Problem("error", f"{n:,} people on Level {i + 1} are boxed in with no "
                                        f"path to an exit ({_where(extra & _cells(lab.shape, xs, ys))}).",
                                        i, mask=extra))


def _cells(shape, xs, ys):
    m = np.zeros(shape, dtype=bool)
    m[ys, xs] = True
    return m
