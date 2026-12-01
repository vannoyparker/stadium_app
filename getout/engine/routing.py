"""Travel-time maps (spec.md, Calculations 2).

One map covers every level. It is built outward from the open exit doors with
Dijkstra's method. Moves go in 8 directions, and a diagonal step costs sqrt(2) ft;
a diagonal can't cut a wall corner. Walls, obstacles, and blocked doors can't be
crossed. Stairs link the levels, at a cost of stair travel length / stair speed.
Map values are seconds of unimpeded walking to an exit.

Bottlenecks are the places where flow is capped: every open door, the top
(entry) end of every stair, and in Stadium mode the discharge edge of every
aisle stair and the mouth of every vomitory.
  - On the stair's upper level, its footprint is the stairwell: only the entry
    row (the top landing edge) can be stepped onto.
  - On the lower level, people arrive on the footprint's bottom row.
  - Aisle stairs are walked like floor, but slower: each aisle cell costs
    (flat speed / aisle speed along the floor) times as much time.
  - A vomitory is a tunnel on one level: people enter at its mouth and come out
    at its opening onto the concourse, after tunnel length / walking speed.
  - Seating rows (stadium): people walk along their row to the nearest aisle
    (spec.md, Calculations 6). So the map is built in two passes: first without
    the row walkways, then each row cell is given the closest way out of its row
    (by distance along the row), and its time is that exit's time plus the walk.
"""

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

from .constants import SFPE_STAIRS
from .geometry import cells_for_width, effective_width

SQ2 = math.sqrt(2)
NEIGHBORS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, SQ2), (-1, 1, SQ2), (1, -1, SQ2), (-1, -1, SQ2)]


@dataclass
class Bottleneck:
    id: int
    kind: str                   # "door", "stair", "aisle" (aisle stair), or "vom" (vomitory)
    label: str
    level: int                  # level where people queue for it
    cells: list                 # (x, y) cells people pass through
    seg: tuple                  # (x0, y0, x1, y1): the line people cross
    flow: float                 # people / ft effective width / min
    clear_width: float
    is_exit: bool = False
    capacity: float = 0.0       # Fc = flow x effective width, people / min
    # doors and aisles
    sides: tuple = ()           # (cells on side A, cells on side B)
    # stairs and vomitories (a vomitory's "lower" level is its own level)
    lower: int = -1
    arrival: list = field(default_factory=list)   # (x, y) cells on the lower level
    travel_ft: float = 0.0
    speed_fps: float = 0.0
    k: float = 0.0
    obj_id: int = 0
    closed: bool = False        # scenario: blocked, so nobody can use it (kept so numbering stays stable)


def seg_distance(px, py, seg):
    """Distance from points (arrays) to a line segment."""
    x0, y0, x1, y1 = seg
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    t = np.clip(((px - x0) * dx + (py - y0) * dy) / L2, 0, 1) if L2 > 0 else 0
    return np.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


class Routes:
    def __init__(self, lay, walk_speed_fps, mods=None):
        """mods (emergency scenarios): {"block": per-level bool arrays of cells that can't
        be crossed, "cost": per-level cost multipliers, "closed": {(kind, obj_id)} doors,
        stairs, and vomitories that can't be used, "shelter": per-level shelter cells
        that replace the exits as destinations (or None)}."""
        self.lay = lay
        self.v = walk_speed_fps
        mods = mods or {}
        self.closed_set = set(mods.get("closed") or ())
        self.block = mods.get("block")
        self.shelter = mods.get("shelter")
        n = len(lay.levels)
        self.shape = [lv.walls.shape for lv in lay.levels]
        self.bottlenecks = []
        self.bn_map = [np.full(s, -1, dtype=np.int32) for s in self.shape]
        self.passable = []
        for i, lv in enumerate(lay.levels):
            p = ~lv.walls & ~lay.obstacle_mask(i)
            if self.block is not None:
                p &= ~self.block[i]
            self.passable.append(p)
        # time multiplier per cell (1 on flat floors; more on aisle stairs) and the
        # SFPE k (ft/min along the floor) on aisle-stair cells, 0 elsewhere
        self.cost = [np.ones(s) for s in self.shape]
        if mods.get("cost") is not None:
            self.cost = [np.array(c, dtype=float) for c in mods["cost"]]
        self.aisle_k = [np.zeros(s) for s in self.shape]
        self.row_cells = [np.zeros(s, dtype=bool) for s in self.shape]
        self._add_doors()
        self._add_stairs()
        self._add_aisles()
        self._add_voms()
        self._mark_rows()
        self._dijkstra()
        self._next_bottleneck()
        self._directions()
        # cells people may walk on (bottleneck cells are only crossed by being let through)
        self.walkable = [self.passable[i] & (self.bn_map[i] < 0) for i in range(n)]

    def _blocked(self, lv, cells):
        return self.block is not None and any(self.block[lv][y, x] for x, y in cells)

    # ------------------------------------------------------------ bottlenecks
    def _add_doors(self):
        lay = self.lay
        for d in lay.doors:
            lv = lay.levels[d.level]
            cells = [(x, y) for x, y in d.cells() if 0 <= x < lv.width and 0 <= y < lv.depth]
            if d.blocked or not cells or not all(lv.walls[y, x] for x, y in cells):
                continue        # blocked doors count as walls
            x0, y0, x1, y1 = d.rect()
            if d.orient == "h":
                seg = (x0, y0 + 0.5, x1, y0 + 0.5)
                sides = ([(x, y0 - 1) for x, _ in cells], [(x, y0 + 1) for x, _ in cells])
            else:
                seg = (x0 + 0.5, y0, x0 + 0.5, y1)
                sides = ([(x0 - 1, y) for _, y in cells], [(x0 + 1, y) for _, y in cells])
            b = Bottleneck(len(self.bottlenecks), "door", d.label, d.level, cells, seg, d.flow, d.width,
                           is_exit=(d.kind == "exit"), sides=sides, obj_id=d.id)
            b.capacity = d.flow * effective_width(d.width)
            self.bottlenecks.append(b)
            if ("door", d.id) in self.closed_set or self._blocked(d.level, cells):
                b.closed = True
                continue
            for x, y in cells:
                self.passable[d.level][y, x] = True
                self.bn_map[d.level][y, x] = b.id

    def _add_stairs(self):
        lay = self.lay
        for s in lay.stairs:
            up, low = s.upper, s.upper - 1
            if low < 0 or up >= len(lay.levels):
                continue
            x0, y0, x1, y1 = lay.stair_rect(s)
            if not (lay.in_floor(up, (x0, y0, x1, y1)) and lay.in_floor(low, (x0, y0, x1, y1))):
                continue
            across = cells_for_width(s.width)
            if s.direction == "S":
                entry = [(x0 + i, y0) for i in range(across)]
                arrive = [(x0 + i, y1 - 1) for i in range(across)]
                seg = (x0, y0, x1, y0)
            elif s.direction == "N":
                entry = [(x0 + i, y1 - 1) for i in range(across)]
                arrive = [(x0 + i, y0) for i in range(across)]
                seg = (x0, y1, x1, y1)
            elif s.direction == "E":
                entry = [(x0, y0 + i) for i in range(across)]
                arrive = [(x1 - 1, y0 + i) for i in range(across)]
                seg = (x0, y0, x0, y1)
            else:
                entry = [(x1 - 1, y0 + i) for i in range(across)]
                arrive = [(x0, y0 + i) for i in range(across)]
                seg = (x1, y0, x1, y1)
            geo = lay.stair_geometry(s)
            b = Bottleneck(len(self.bottlenecks), "stair", s.label, up, entry, seg, s.flow_value(), s.width,
                           lower=low, arrival=arrive, travel_ft=geo["travel_ft"], speed_fps=s.speed_value(),
                           k=SFPE_STAIRS[s.row]["k"], obj_id=s.id)
            b.capacity = s.flow_value() * effective_width(s.width)
            self.bottlenecks.append(b)
            # the stairwell on the upper level: only the entry row can be stepped onto
            open_up = self.passable[up].copy()
            self.passable[up][y0:y1, x0:x1] = False
            if ("stair", s.id) in self.closed_set or self._blocked(up, entry) or self._blocked(low, arrive):
                b.closed = True
                continue
            for x, y in entry:
                if open_up[y, x]:
                    self.passable[up][y, x] = True
                    self.bn_map[up][y, x] = b.id

    def _add_aisles(self):
        """Aisle stairs: slower cells, and a flow cap at the discharge edge (like a door
        across the aisle, with the stair-table flow rate)."""
        lay = self.lay
        for a in lay.aisles:
            if not (0 <= a.level < len(lay.levels)) or not lay.in_floor(a.level, a.rect()):
                continue
            lv = a.level
            x0, y0, x1, y1 = a.rect()
            P = self.passable[lv]
            line = [(x, y) for x, y in a.discharge_cells() if P[y, x] and self.bn_map[lv][y, x] < 0]
            if not line:
                if self.block is not None:      # a scenario blocked its whole discharge edge: keep its number
                    b = Bottleneck(len(self.bottlenecks), "aisle", a.label, lv, a.discharge_cells(),
                                   (x0, y0, x1, y0), a.flow_value(), a.width, obj_id=a.id, closed=True)
                    self.bottlenecks.append(b)
                continue
            row = SFPE_STAIRS[a.row]
            k_floor = row["k"] * a.slope_factor()            # ft/min along the floor
            v_floor = a.speed_value() * a.slope_factor()     # top speed along the floor, ft/s
            area = np.zeros(self.shape[lv], dtype=bool)
            area[y0:y1, x0:x1] = True
            area &= P
            self.cost[lv][area] = np.maximum(1.0, self.v / max(v_floor, 0.05))
            self.aisle_k[lv][area] = k_floor
            dx, dy = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}[a.down]
            # the line people cross: through the middle of the discharge cells
            if a.down in ("N", "S"):
                seg = (x0, line[0][1] + 0.5, x1, line[0][1] + 0.5)
            else:
                seg = (line[0][0] + 0.5, y0, line[0][0] + 0.5, y1)
            sides = ([(x + dx, y + dy) for x, y in line], [(x - dx, y - dy) for x, y in line])
            b = Bottleneck(len(self.bottlenecks), "aisle", a.label, lv, line, seg, a.flow_value(), a.width,
                           sides=sides, k=row["k"], speed_fps=a.speed_value(), obj_id=a.id)
            b.capacity = a.flow_value() * effective_width(a.width)
            self.bottlenecks.append(b)
            for x, y in line:
                self.bn_map[lv][y, x] = b.id

    def _add_voms(self):
        """Vomitories: tunnels on one level, from the mouth to the concourse opening."""
        lay = self.lay
        for v in lay.voms:
            if not (0 <= v.level < len(lay.levels)):
                continue
            lv = v.level
            if not (lay.in_floor(lv, v.rect()) and lay.in_floor(lv, v.out_rect())):
                continue
            P = self.passable[lv]
            x0, y0, x1, y1 = v.rect()
            mouth = [(x, y) for x, y in v.cells() if P[y, x] and self.bn_map[lv][y, x] < 0]
            out = [(x, y) for x, y in v.out_cells() if P[y, x]]
            if not mouth or not out or ("vom", v.id) in self.closed_set:
                if self.block is not None or ("vom", v.id) in self.closed_set:
                    b = Bottleneck(len(self.bottlenecks), "vom", v.label, lv, v.cells(), (x0, y0, x1, y0),
                                   v.flow, v.width, lower=lv, arrival=v.out_cells(), obj_id=v.id, closed=True)
                    self.bottlenecks.append(b)
                continue
            seg = (x0, y0 + 0.5, x1, y0 + 0.5) if v.orient == "h" else (x0 + 0.5, y0, x0 + 0.5, y1)
            b = Bottleneck(len(self.bottlenecks), "vom", v.label, lv, mouth, seg, v.flow, v.width,
                           lower=lv, arrival=out, travel_ft=max(v.length, 1.0), speed_fps=self.v,
                           k=0.0, obj_id=v.id)
            b.capacity = v.flow * effective_width(v.width)
            self.bottlenecks.append(b)
            for x, y in mouth:
                self.bn_map[lv][y, x] = b.id

    def _mark_rows(self):
        """Row walkways: open seating cells outside the aisles (from the stadium zones)."""
        lay = self.lay
        if not lay.zones:
            return
        from .stadium import ZONE_SEATING
        for i in range(len(self.shape)):
            if i >= len(lay.zones) or lay.zones[i].shape != self.shape[i]:
                continue
            m = (lay.zones[i] == ZONE_SEATING) & self.passable[i] & (self.bn_map[i] < 0)
            for a in lay.aisles:
                if a.level == i:
                    x0, y0, x1, y1 = a.rect()
                    m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
            self.row_cells[i] = m

    # ------------------------------------------------------------ map
    def _dijkstra(self):
        """Dijkstra over flat Python lists (much faster than indexing numpy arrays cell by
        cell). Cells are numbered column by column, code = level * size + x * depth + y,
        so ties are settled in (level, x, y) order."""
        n = len(self.shape)
        H = [s[0] for s in self.shape]
        Wd = [s[1] for s in self.shape]
        size = max(h * w for h, w in self.shape)
        self._size = size
        inf = math.inf
        Pl = [p.T.ravel().tolist() for p in self.passable]
        Rl = [r.T.ravel().tolist() for r in self.row_cells]
        Pm = [[a and not b for a, b in zip(Pl[k], Rl[k])] for k in range(n)]   # pass 1: no row cells
        Cl = [c.T.ravel().tolist() for c in self.cost]
        Tl = [[inf] * (H[k] * Wd[k]) for k in range(n)]
        par = [[-1] * (H[k] * Wd[k]) for k in range(n)]
        done = [bytearray(H[k] * Wd[k]) for k in range(n)]
        arrivals = {}
        for b in self.bottlenecks:
            if b.kind in ("stair", "vom") and not b.closed:
                tt = b.travel_ft / b.speed_fps
                for k, (x, y) in enumerate(b.arrival):
                    ex, ey = b.cells[min(k, len(b.cells) - 1)]     # entry cell k pairs with arrival cell k
                    arrivals.setdefault(b.lower * size + x * H[b.lower] + y, []).append(
                        (b.level, ex * H[b.level] + ey, tt))
        heap = []
        if self.shelter is not None:
            # severe weather: shelter cells are the destinations in place of exits
            for k in range(n):
                ys, xs = np.nonzero(self.shelter[k] & self.passable[k] & (self.bn_map[k] < 0))
                for x, y in zip(xs.tolist(), ys.tolist()):
                    i = x * H[k] + y
                    Tl[k][i] = 0.0
                    heap.append((0.0, k * size + i))
        else:
            for b in self.bottlenecks:
                if b.is_exit and b.level == 0 and not b.closed:
                    for x, y in b.cells:
                        i = x * H[0] + y
                        Tl[0][i] = 0.0
                        heap.append((0.0, i))
        heapq.heapify(heap)
        order = []
        inv_v = 0.5 / self.v
        steps = [(dx, dy, dist * inv_v) for dx, dy, dist in NEIGHBORS]
        pop, push = heapq.heappop, heapq.heappush
        while heap:
            t, code = pop(heap)
            lv, i = divmod(code, size)
            D = done[lv]
            if D[i]:
                continue
            D[i] = 1
            order.append(code)
            h, w = H[lv], Wd[lv]
            x, y = divmod(i, h)
            P, T, Cc, pa = Pm[lv], Tl[lv], Cl[lv], par[lv]
            c0 = Cc[i]
            base = lv * size
            for dx, dy, cst in steps:
                nx, ny = x + dx, y + dy
                if nx < 0 or ny < 0 or nx >= w or ny >= h:
                    continue
                j = i + dx * h + dy
                if not P[j] or D[j]:
                    continue
                if dx and dy and not (P[i + dx * h] and P[i + dy]):
                    continue        # no cutting wall corners
                nt = t + cst * (c0 + Cc[j])
                if nt < T[j]:
                    T[j] = nt
                    pa[j] = code
                    push(heap, (nt, base + j))
            links = arrivals.get(code)
            if links:
                for up, j, tt in links:
                    if not Pm[up][j] or done[up][j]:
                        continue
                    nt = t + tt
                    if nt < Tl[up][j]:
                        Tl[up][j] = nt
                        par[up][j] = code
                        push(heap, (nt, up * size + j))
        # pass 2: each row cell takes the nearest way out of its row (by distance along the
        # row; ties go to the quicker exit), then adds that walk to the exit's time
        if any(any(r) for r in Rl):
            heap = []
            for k in range(n):
                h, w = H[k], Wd[k]
                R_, P_, T_ = Rl[k], Pl[k], Tl[k]
                for i in (j for j, r in enumerate(R_) if r):
                    x, y = divmod(i, h)
                    for dx, dy, dist in NEIGHBORS:
                        nx, ny = x + dx, y + dy
                        if nx < 0 or ny < 0 or nx >= w or ny >= h:
                            continue
                        j = i + dx * h + dy
                        if R_[j] or not P_[j] or T_[j] == inf:
                            continue
                        if dx and dy and not (P_[i + dx * h] and P_[i + dy]):
                            continue
                        heap.append((dist, T_[j], k * size + i, k * size + j))
            heapq.heapify(heap)
            dist_l = [dict() for _ in range(n)]
            while heap:
                d, te, code, frm = pop(heap)
                lv, i = divmod(code, size)
                if done[lv][i]:
                    continue
                done[lv][i] = 1
                order.append(code)
                flv, fi = divmod(frm, size)
                Tl[lv][i] = Tl[flv][fi] + (d - dist_l[flv].get(fi, 0.0)) / self.v
                par[lv][i] = frm
                dist_l[lv][i] = d
                h, w = H[lv], Wd[lv]
                x, y = divmod(i, h)
                R_, P_ = Rl[lv], Pl[lv]
                for dx, dy, dist in NEIGHBORS:
                    nx, ny = x + dx, y + dy
                    if nx < 0 or ny < 0 or nx >= w or ny >= h:
                        continue
                    j = i + dx * h + dy
                    if not R_[j] or done[lv][j]:
                        continue
                    if dx and dy and not (P_[i + dx * h] and P_[i + dy]):
                        continue
                    push(heap, (d + dist, te, lv * size + j, code))
        self.T = [np.array(Tl[k]).reshape(Wd[k], H[k]).T.copy() for k in range(n)]
        self.parent = [np.array(par[k], dtype=np.int64).reshape(Wd[k], H[k]).T.copy() for k in range(n)]
        self.order = order
        self._par_l, self._H = par, H

    def decode(self, code):
        lv, rest = divmod(int(code), self._size)
        x, y = divmod(rest, self.shape[lv][0])
        return lv, x, y

    def _next_bottleneck(self):
        """For every cell, the first bottleneck on its route out (-1 if none)."""
        n, size, H = len(self.shape), self._size, self._H
        BN = [b.T.ravel().tolist() for b in self.bn_map]
        NB = [[-1] * len(BN[k]) for k in range(n)]
        par = self._par_l
        for code in self.order:
            lv, i = divmod(code, size)
            own = BN[lv][i]
            if own >= 0:
                NB[lv][i] = own
                continue
            p = par[lv][i]
            if p >= 0:
                plv, pi = divmod(p, size)
                NB[lv][i] = NB[plv][pi]
        self.next_bn = [np.array(NB[k], dtype=np.int32).reshape(self.shape[k][1], H[k]).T.copy() for k in range(n)]

    def _directions(self):
        """Walking direction per cell: down the map's slope, else toward the next cell."""
        self.dir_x, self.dir_y = [], []
        for lv in range(len(self.shape)):
            T = self.T[lv]
            Tp = np.pad(T, 1, constant_values=np.inf)
            c = T
            with np.errstate(invalid="ignore"):      # inf - inf next to walls is expected
                fx, bx = Tp[1:-1, 2:] - c, c - Tp[1:-1, :-2]
                fy, by = Tp[2:, 1:-1] - c, c - Tp[:-2, 1:-1]
                gx = np.where(np.isfinite(fx) & np.isfinite(bx), (fx + bx) / 2,
                              np.where(np.isfinite(fx), fx, np.where(np.isfinite(bx), bx, 0.0)))
                gy = np.where(np.isfinite(fy) & np.isfinite(by), (fy + by) / 2,
                              np.where(np.isfinite(fy), fy, np.where(np.isfinite(by), by, 0.0)))
            gx = np.where(np.isfinite(c), gx, 0.0)
            gy = np.where(np.isfinite(c), gy, 0.0)
            # parent direction (toward the next cell on the route)
            h, w = self.shape[lv]
            par = self.parent[lv]
            px = np.zeros(self.shape[lv])
            py = np.zeros(self.shape[lv])
            has = par >= 0
            if has.any():
                codes = par[has] - lv * self._size
                same = (codes >= 0) & (codes < h * w)
                yy, xx = np.nonzero(has)
                tx, ty = np.divmod(np.where(same, codes, 0), h)
                px[yy[same], xx[same]] = tx[same] - xx[same]
                py[yy[same], xx[same]] = ty[same] - yy[same]
            dx, dy = -gx, -gy
            norm = np.hypot(dx, dy)
            weak = norm < 1e-9
            dx = np.where(weak, px, dx)
            dy = np.where(weak, py, dy)
            norm = np.hypot(dx, dy)
            norm[norm == 0] = 1
            self.dir_x.append(dx / norm)
            self.dir_y.append(dy / norm)
            pn = np.hypot(px, py)
            pn[pn == 0] = 1
            if lv == 0:
                self.pdir_x, self.pdir_y = [], []
            self.pdir_x.append(px / pn)
            self.pdir_y.append(py / pn)
