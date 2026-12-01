"""The evacuation simulation (spec.md, Calculations 3, 4, 6, 7, 8, 9).

Time advances in 0.1 s steps; animation speed never changes results.

Normal mode
  - Everyone waits the pre-movement time, then walks down the travel-time map.
  - Speed follows SFPE: S = k (1 - 2.86 D), capped at 0.85 k, with D the people
    per sq ft in the 5 x 5 ft area around the person, centered 2.5 ft ahead of them
    in their walking direction and leaving out their own 1 ft cell (so the front of
    a crowd moves off first and a crowd can never lock itself in place). k = 275 ft/min on flat
    floors (scaled so the top speed equals the planner's walking speed). On stadium
    aisle stairs, k is the stair-table k of the aisle's steps, along the floor.
  - Doors, stair entries, aisle-stair discharge edges, and vomitory mouths are
    bottlenecks. People queue in front of them; each step at most Fc x dt people
    pass (Fc = flow rate x effective width), and the fraction carries over. Where
    people coming down a stair meet floor traffic at the next stair, the two take
    turns 50/50 while both are queued.
  - On a stair, people move at the stair-table speed, slowed by the crowd on it.
    In a vomitory tunnel they move at the walking speed, slowed the same way.
Grouped dots (more than 5,000 people)
  - Each dot carries g = ceil(N / 5000) people (the last dot on a level may carry
    fewer). Density, queues, and every count use people, not dots. A dot passes a
    bottleneck only once its built-up allowance covers the dot's people.
  - Density is measured over a window about sqrt(g) times wider (14 x 14 ft for
    g = 6, counted on a 2 ft grid), so one dot weighs in like one person does in
    the 5 x 5 ft window.
Flow-only test mode (validation only)
  - Walking is instant, so people reach their next bottleneck immediately.
    Bottlenecks still limit flow at Fc. Pre-movement still applies.
Emergency scenarios (scenario.py)
  - Events block cells, close doors/stairs/vomitories, slow people down, move the
    destinations to shelters, or set alarm times. The routes are rebuilt whenever
    the events change (a start, an end, or a growing zone's next foot), and
    everyone queued re-plans at once.
  - Someone caught by a fire's edge is moved to the nearest cell outside it and
    counted as overtaken; time spent in smoke is added up per person.
  - With no events, a scenario takes exactly the baseline's code path.
Heat map (heatmap.py): density per 5 x 5 ft patch, recorded every 1 s.
Run checks
  - People are never created or lost: inside + out = N at every step.
  - The same layout always gives the same result (no unseeded randomness).
  - A run stops at 120 min, or after 60 s with no movement, and reports who is stuck.

Model choices the spec leaves open (noted in prompts.md):
  - People join a queue when they come within 1.2 ft of the bottleneck plus the
    radius a queue of that many people fills at 4 sq ft per person; queued people
    shuffle forward at no less than 10% of k so a packed queue never freezes.
  - In normal mode, someone is let through only from within 2.5 ft of the door
    or stair line, so an idle door can't serve people who are still walking.
  - Someone the crowd has brought to a stop on the way to a bottleneck has joined
    its line, wherever they are (e.g. far up a narrow aisle), so they shuffle
    forward with the queue instead of standing still for good.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from . import constants as C
from .geometry import effective_width
from .heatmap import HeatMap
from .layout import group_dots
from .scenario import ScenarioState
from .routing import Routes
from .speed import FREE_CAP, SPEED_A, group_size, k_for_top_speed

WAIT, WALK, QUEUE, STAIR, OUT = range(5)
DT = 0.1
QUEUE_AREA = 4.0
JOIN_MARGIN = 1.2
SERVE_RADIUS = 2.5
QUEUE_CREEP = 0.10
WINDOW = 5
AHEAD = 2.5
NFPA_IN_PER_PERSON = {"door": 0.2, "stair": 0.3}
PASSAGES = ("stair", "vom")         # bottlenecks people travel through to an arrival line


def seg_nearest(px, py, seg):
    """Distance from points to a segment, and the nearest point on it."""
    x0, y0, x1, y1 = seg
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    t = np.clip(((px - x0) * dx + (py - y0) * dy) / L2, 0, 1) if L2 > 0 else np.zeros_like(px)
    nx, ny = x0 + t * dx, y0 + t * dy
    return np.hypot(px - nx, py - ny), nx, ny


def segs_nearest(px, py, S):
    """Like seg_nearest, with one segment per point (S has shape (n, 4))."""
    x0, y0, x1, y1 = S[:, 0], S[:, 1], S[:, 2], S[:, 3]
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    with np.errstate(invalid="ignore", divide="ignore"):
        t = np.where(L2 > 0, np.clip(((px - x0) * dx + (py - y0) * dy) / np.where(L2 > 0, L2, 1), 0, 1), 0.0)
    nx, ny = x0 + t * dx, y0 + t * dy
    return np.hypot(px - nx, py - ny), nx, ny


def speeds_fpm(k, density):
    """Vectorized SFPE speed (ft/min); k may be a number or an array."""
    return np.clip(np.minimum(FREE_CAP * k, k * (1 - SPEED_A * density)), 0.0, None)


@dataclass
class Results:
    n: int
    flow_only: bool
    t50: float = None           # minutes from the alarm (pre-movement included)
    t90: float = None
    t100: float = None
    out_times: list = field(default_factory=list)       # minutes, sorted (one per person)
    times_s: list = field(default_factory=list)         # recording times, every 1 s
    remaining: list = field(default_factory=list)       # N - out, every 1 s
    remaining_by_level: list = field(default_factory=list)   # one list per level
    bottlenecks: list = field(default_factory=list)
    walk_nearest_min: float = None
    walk_farthest_min: float = None
    travel_avg_ft: float = None
    travel_max_ft: float = None
    level_empty_min: list = field(default_factory=list)
    nfpa: list = field(default_factory=list)
    stopped_reason: str = None  # None (everyone out), "time limit", "no movement"
    stuck: int = 0
    stuck_where: list = field(default_factory=list)     # (level, x, y)
    conservation_ok: bool = True
    duration_min: float = 0.0
    group: int = 1              # people per dot
    heat: object = None         # HeatMap
    hotspots: list = field(default_factory=list)
    # scenario runs
    scenario: bool = False
    shelter: bool = False       # severe weather: times are time to shelter
    overtaken: int = 0          # people overtaken by fire
    smoke_exposed: int = 0
    smoke_avg_s: float = 0.0
    smoke_max_s: float = 0.0
    log: list = field(default_factory=list)       # (t_s, message)


class Simulation:
    def __init__(self, lay, flow_only=False, dt=DT, max_minutes=120, stall_seconds=60, events=None):
        self.lay = lay
        self.flow_only = flow_only
        self.dt = dt
        self.scn = ScenarioState(lay, events) if events else None
        if self.scn:
            self.scn.update(0.0)
        self.R = R = Routes(lay, lay.walk_speed, self.scn.routing_mods() if self.scn else None)
        self.k = k_for_top_speed(lay.walk_speed)
        self.g = g = group_size(len(lay.people))
        dots, w = group_dots(lay.people, g)
        self.w = w                                       # people per dot
        self.N = N = int(w.sum())                        # people
        self.n = n = len(dots)                           # dots
        self.w_min = int(w.min()) if n else 1
        self.lvl = dots[:, 0].astype(int) if n else np.zeros(0, dtype=int)
        self.x = dots[:, 1].astype(float).copy() if n else np.zeros(0)
        self.y = dots[:, 2].astype(float).copy() if n else np.zeros(0)
        self.state = np.full(n, WAIT, dtype=np.int8)
        self.bn = np.full(n, -1, dtype=np.int32)
        self.join_t = np.zeros(n)
        self.stair_until = np.zeros(n)
        self.stair_t0 = np.zeros(n)
        self.stair_bn = np.full(n, -1, dtype=np.int32)
        self.came_stair = np.zeros(n, dtype=bool)
        self.out_t = np.full(n, np.nan)
        self.dist = np.zeros(n)
        self.start_T = np.array([self._T_at(self.lvl[i], self.x[i], self.y[i]) for i in range(n)])
        self.premove_s = lay.premove_min * 60
        # each person starts moving at their alarm time + pre-movement (alarm 0 unless a scenario sets it)
        alarm = self.scn.alarm_times(self.lvl, self.x, self.y) if self.scn else np.zeros(n)
        self.start_s = alarm + self.premove_s
        self.exposure = np.zeros(n)
        self.overtaken = np.zeros(n, dtype=bool)
        self.shelter = None
        nb = len(R.bottlenecks)
        self.segs = np.array([b.seg for b in R.bottlenecks], dtype=float).reshape(nb, 4)
        self.queues = [[] for _ in range(nb)]
        self.qw = np.zeros(nb)                           # people in each queue
        self.carry = np.zeros(nb)
        self.last_source = [None] * nb
        self.cycle = [0] * nb
        self.stats = [{"through": 0, "first": None, "first_w": 0, "last": None, "peak": 0, "max_wait": 0.0,
                       "busy": 0, "passes": [], "pass_w": []} for _ in range(nb)]
        # upstream bottlenecks first, so someone let through can reach the next one in the same step
        def bn_T(b):
            vals = [R.T[b.level][y, x] for x, y in b.cells]
            vals = [v for v in vals if np.isfinite(v)]
            return max(vals) if vals else -1
        self.order = sorted(range(nb), key=lambda i: -bn_T(R.bottlenecks[i]))
        self.t = 0.0
        self.steps = 0
        self.max_t = max_minutes * 60
        self.stall_s = stall_seconds
        self.last_progress = 0.0
        self.done = n == 0
        self.reason = None
        self.conservation_ok = True
        self.n_levels = len(lay.levels)
        self.times_s = [0.0]
        self.remaining = [N]
        self.by_level = [[int(w[self.lvl == i].sum())] for i in range(self.n_levels)]
        self.rec_every = max(1, round(1.0 / dt))
        # density window: 5 x 5 ft, scaled by sqrt(g) for grouped dots (odd number of cells)
        sq = math.sqrt(self.g)
        self.block = 1 if self.g == 1 else 2               # density grid cell, ft
        self.win_r = WINDOW // 2 if self.g == 1 else max(1, int(round(WINDOW / 2 * sq / self.block)))
        self.ahead = AHEAD * (1.0 if self.g == 1 else sq)
        self.stalled = np.zeros(0, dtype=np.int64)
        self.heat = HeatMap([lv.walls.shape for lv in lay.levels], self.g)
        self.heat.record(0.0, self.lvl, self.x, self.y, self.w)
        if self.scn:
            self._apply_events(first=True)

    # ------------------------------------------------------------ helpers
    def _cell(self, lv, x, y):
        h, w = self.R.shape[lv]
        return min(max(int(math.floor(x)), 0), w - 1), min(max(int(math.floor(y)), 0), h - 1)

    def _T_at(self, lv, x, y):
        cx, cy = self._cell(lv, x, y)
        return self.R.T[lv][cy, cx]

    def _join(self, i, b):
        self.state[i] = QUEUE
        self.bn[i] = b
        self.join_t[i] = self.t
        self.queues[b].append(i)
        self.qw[b] += self.w[i]

    def _enter(self, i):
        """Flow-only: go straight into the queue of the next bottleneck on the route."""
        cx, cy = self._cell(self.lvl[i], self.x[i], self.y[i])
        b = self.R.next_bn[self.lvl[i]][cy, cx]
        if self.shelter is not None and self._on_shelter(np.array([i]))[0]:
            self.state[i] = OUT       # severe weather: already in a shelter area
            self.out_t[i] = self.t
            return
        if b < 0:
            self.state[i] = WALK      # no route: stuck where they are
            return
        self._join(i, b)

    # ------------------------------------------------------------ scenarios
    def _apply_events(self, first=False):
        """The events changed: rebuild the routes and let everyone re-plan."""
        scn = self.scn
        if not first:
            self.R = Routes(self.lay, self.lay.walk_speed, scn.routing_mods())
            R = self.R
            self.segs = np.array([b.seg for b in R.bottlenecks], dtype=float).reshape(len(R.bottlenecks), 4)

            def bn_T(b):
                vals = [R.T[b.level][y, x] for x, y in b.cells if 0 <= y < R.shape[b.level][0]
                        and 0 <= x < R.shape[b.level][1]]
                vals = [v for v in vals if np.isfinite(v)]
                return max(vals) if vals else -1
            self.order = sorted(range(len(R.bottlenecks)), key=lambda i: -bn_T(R.bottlenecks[i]))
        sh = scn.mods["shelter"]
        self.shelter = sh
        self._push_out(scn.mods["block"], scn.mods["fire"])
        # everyone queued (and, in flow-only mode, anyone stuck) re-plans now
        queued = [i for q in self.queues for i in q]
        for b in range(len(self.queues)):
            self.queues[b] = []
        self.qw[:] = 0
        if self.flow_only:
            redo = sorted(set(queued) | set(np.flatnonzero(self.state == WALK).tolist()),
                          key=lambda i: (self.join_t[i], i))
            for i in redo:
                keep = self.join_t[i]
                self._enter(i)
                if self.state[i] == QUEUE:
                    self.join_t[i] = keep
        else:
            for i in queued:
                self.state[i] = WALK
                self.bn[i] = -1
        if sh is not None:
            self._shelter_arrivals()

    def _push_out(self, block, fire):
        """People standing where they can no longer be (a fire's edge reached them, a cordon
        went up) move to the nearest open cell; those caught by fire are counted."""
        here = np.flatnonzero((self.state == WAIT) | (self.state == WALK) | (self.state == QUEUE))
        for lv in range(self.n_levels):
            B = block[lv]
            if not B.any():
                continue
            idx = here[self.lvl[here] == lv]
            if not len(idx):
                continue
            h, w = B.shape
            ix = np.clip(np.floor(self.x[idx]).astype(int), 0, w - 1)
            iy = np.clip(np.floor(self.y[idx]).astype(int), 0, h - 1)
            caught = idx[B[iy, ix]]
            if not len(caught):
                continue
            free = self.R.walkable[lv] & ~B
            for i in caught.tolist():
                cx, cy = int(self.x[i]), int(self.y[i])
                if fire[lv][min(max(cy, 0), h - 1), min(max(cx, 0), w - 1)]:
                    self.overtaken[i] = True
                for r in (4, 10, 25, 60, 150, max(h, w)):
                    x0, x1 = max(0, cx - r), min(w, cx + r + 1)
                    y0, y1 = max(0, cy - r), min(h, cy + r + 1)
                    ys, xs = np.nonzero(free[y0:y1, x0:x1])
                    if len(xs):
                        k = int(np.argmin((xs + x0 + 0.5 - self.x[i]) ** 2 + (ys + y0 + 0.5 - self.y[i]) ** 2))
                        self.x[i], self.y[i] = xs[k] + x0 + 0.5, ys[k] + y0 + 0.5
                        break
                if self.state[i] == QUEUE:
                    b = self.bn[i]
                    if i in self.queues[b]:
                        self.queues[b].remove(i)
                        self.qw[b] -= self.w[i]
                    self.state[i] = WALK
                    self.bn[i] = -1

    def _on_shelter(self, idx):
        if self.shelter is None or not len(idx):
            return np.zeros(len(idx), dtype=bool)
        out = np.zeros(len(idx), dtype=bool)
        for lv in range(self.n_levels):
            m = self.lvl[idx] == lv
            if m.any():
                h, w = self.shelter[lv].shape
                ix = np.clip(np.floor(self.x[idx[m]]).astype(int), 0, w - 1)
                iy = np.clip(np.floor(self.y[idx[m]]).astype(int), 0, h - 1)
                out[m] = self.shelter[lv][iy, ix]
        return out

    def _shelter_arrivals(self):
        """Severe weather: people who reach a shelter area are safe (counted like out)."""
        idx = np.flatnonzero((self.state == WALK) | (self.state == QUEUE))
        hit = idx[self._on_shelter(idx)]
        for i in hit.tolist():
            if self.state[i] == QUEUE:
                b = self.bn[i]
                if i in self.queues[b]:
                    self.queues[b].remove(i)
                    self.qw[b] -= self.w[i]
            self.state[i] = OUT
            self.out_t[i] = self.t
            self.bn[i] = -1
        return len(hit) > 0

    def people_out(self):
        return int(self.w[self.state == OUT].sum())

    # ------------------------------------------------------------ one step
    def step(self):
        if self.done:
            return
        self.steps += 1
        self.t = self.steps * self.dt
        t = self.t
        progress = False
        if self.scn is not None:
            if self.scn.update(t):
                self._apply_events()          # a growing zone isn't movement: a stalled run still stops
            progress |= self.scn.pending(t)

        waiting = np.flatnonzero(self.state == WAIT)
        if len(waiting):
            ready = waiting[self.start_s[waiting] <= t + 1e-9]
            if len(ready):
                if self.flow_only:
                    for i in ready[np.argsort(self.start_T[ready], kind="stable")]:
                        self._enter(i)
                else:
                    self.state[ready] = WALK
            progress = True       # pre-movement still running counts as progress

        if not self.flow_only:
            arriving = np.flatnonzero((self.state == STAIR) & (self.stair_until <= t + 1e-9))
            if len(arriving):
                self.state[arriving] = WALK
                progress = True
            if (self.state == STAIR).any():
                progress = True
            progress |= self._move()
            if self.shelter is not None:
                progress |= self._shelter_arrivals()
            self._join_queues()
            # distance from each queued person to their own bottleneck's line, measured once
            # per step for every queue (who is close enough to be let through)
            qd = np.flatnonzero(self.state == QUEUE)
            self._dserve = np.full(self.n, np.inf)
            if len(qd):
                self._dserve[qd] = segs_nearest(self.x[qd], self.y[qd], self.segs[self.bn[qd]])[0]

        for b in self.order:
            progress |= self._serve(b)
        if self.scn is not None:
            self._expose()

        out_mask = self.state == OUT
        out = int(self.w[out_mask].sum())
        inside = int(self.w[~out_mask].sum())
        if inside + out != self.N or np.isnan(self.out_t[out_mask]).any():
            self.conservation_ok = False
            self.done, self.reason = True, "conservation error"
            return

        if self.steps % self.rec_every == 0:
            self._record()

        if out == self.N:
            self.done = True
            if self.steps % self.rec_every:
                self._record()
        elif t >= self.max_t - 1e-9:
            self.done, self.reason = True, "time limit"
        elif progress:
            self.last_progress = t
        elif t - self.last_progress >= self.stall_s - 1e-9:
            self.done, self.reason = True, "no movement"

    def _level_counts(self):
        present = self.state != OUT
        if not present.any():
            return np.zeros(self.n_levels, dtype=np.int64)
        return np.bincount(self.lvl[present], weights=self.w[present], minlength=self.n_levels).astype(np.int64)

    def _expose(self):
        """Add up each person's time in smoke."""
        sm = self.scn.mods["smoke"]
        here = np.flatnonzero((self.state == WAIT) | (self.state == WALK) | (self.state == QUEUE))
        for lv in range(self.n_levels):
            if not (sm[lv] > 0).any():
                continue
            idx = here[self.lvl[here] == lv]
            if len(idx):
                h, w = sm[lv].shape
                ix = np.clip(np.floor(self.x[idx]).astype(int), 0, w - 1)
                iy = np.clip(np.floor(self.y[idx]).astype(int), 0, h - 1)
                self.exposure[idx[sm[lv][iy, ix] > 0]] += self.dt

    def _record(self):
        inside = self.state != OUT
        self.heat.record(round(self.t, 6), self.lvl[inside], self.x[inside], self.y[inside], self.w[inside])
        self.times_s.append(round(self.t, 6))
        counts = self._level_counts()
        self.remaining.append(int(counts.sum()))
        for i in range(self.n_levels):
            self.by_level[i].append(int(counts[i]))

    # ------------------------------------------------------------ walking
    def _move(self):
        R, dt = self.R, self.dt
        movers = np.flatnonzero((self.state == WALK) | (self.state == QUEUE))
        if not len(movers):
            return False
        present = np.flatnonzero((self.state == WAIT) | (self.state == WALK) | (self.state == QUEUE))
        moved_any = False
        stalled = []
        r, B = self.win_r, self.block
        area = ((2 * r + 1) * B) ** 2
        for lv in range(self.n_levels):
            idx = movers[self.lvl[movers] == lv]
            if not len(idx):
                continue
            h, w = R.shape[lv]
            # density: people per sq ft in the 5 x 5 ft area around each cell
            pres = present[self.lvl[present] == lv]
            hb, wb = -(-h // B), -(-w // B)
            px = np.clip(np.floor(self.x[pres]).astype(int), 0, w - 1) // B
            py = np.clip(np.floor(self.y[pres]).astype(int), 0, h - 1) // B
            grid = np.bincount(py * wb + px, weights=self.w[pres], minlength=hb * wb).reshape(hb, wb)
            x, y = self.x[idx], self.y[idx]
            ix = np.clip(np.floor(x).astype(int), 0, w - 1)
            iy = np.clip(np.floor(y).astype(int), 0, h - 1)
            dx, dy = R.dir_x[lv][iy, ix], R.dir_y[lv][iy, ix]
            # density in the 5 x 5 ft area just ahead (centered 2.5 ft along the walking
            # direction), so the front of a crowd can always move off first
            ax = np.clip(np.floor(x + dx * self.ahead).astype(int), 0, w - 1)
            ay = np.clip(np.floor(y + dy * self.ahead).astype(int), 0, h - 1)
            box = self._window_sums(grid, ax // B, ay // B, r)
            # leave out people in the person's own 1 ft cell, so a group standing on one
            # spot (e.g. just through a door) can't hold itself in place (grouped dots:
            # leave out the dot itself)
            own = (np.abs(ax // B - ix // B) <= r) & (np.abs(ay // B - iy // B) <= r)
            mine = grid[iy, ix] if B == 1 else self.w[idx]
            d_here = (box - np.where(own, mine, 0)) / area
            kk = R.aisle_k[lv][iy, ix]
            kk = np.where(kk > 0, kk, self.k)
            v = speeds_fpm(kk, np.maximum(d_here, 0.0)) / 60.0
            if self.scn is not None:
                mult, inbuf = self.scn.speed_mult(lv, ix, iy)
                v = v * mult
                v = np.where(inbuf, np.minimum(v, C.THREAT_SPEED_CAP_FPS), v)
            queued = self.state[idx] == QUEUE
            stalled.append(idx[~queued & (v <= 0)])
            if queued.any():
                v[queued] = np.maximum(v[queued], QUEUE_CREEP * kk[queued] / 60.0)
                qi = idx[queued]
                bq = self.bn[qi]
                d_to, tx, ty = segs_nearest(self.x[qi], self.y[qi], self.segs[bq])
                # people in a queue follow the map when it leads to their own bottleneck
                # (e.g. around a stairwell), otherwise head straight for its line
                ux, uy = tx - self.x[qi], ty - self.y[qi]
                un = np.hypot(ux, uy)
                un[un == 0] = 1
                own_route = R.next_bn[lv][iy[queued], ix[queued]] == bq
                dxq, dyq = dx.copy(), dy.copy()
                dxq[queued] = np.where(own_route, dx[queued], ux / un)
                dyq[queued] = np.where(own_route, dy[queued], uy / un)
                dx, dy = dxq, dyq
                # keep back by how many people in the same queue are closer to its line,
                # so whoever is closest can always step up
                order = np.lexsort((d_to, bq))
                wq = self.w[qi][order].astype(float)
                bs = bq[order]
                csum = np.cumsum(wq) - wq                    # people ahead, counted over all queues
                first = np.concatenate(([True], bs[1:] != bs[:-1]))
                start = np.maximum.accumulate(np.where(first, np.arange(len(bs)), 0))
                ahead = csum - csum[start]
                closer = np.empty(len(qi))
                closer[order] = ahead
                target = np.sqrt(2 * closer * QUEUE_AREA / math.pi)
                vq = v[queued]
                vq[d_to <= target] = 0.0
                v[queued] = vq
            stepl = v * dt
            nx, ny = x + dx * stepl, y + dy * stepl
            ok = self._free(lv, ix, iy, nx, ny)
            # blocked: slide along x or y, then fall back to the next cell on the route
            sx_ok = ~ok & self._free(lv, ix, iy, nx, y)
            nx2 = np.where(ok, nx, np.where(sx_ok, nx, x))
            ny2 = np.where(ok, ny, np.where(sx_ok, y, ny))
            sy_ok = ~ok & ~sx_ok & self._free(lv, ix, iy, x, ny)
            nx2 = np.where(~ok & ~sx_ok & ~sy_ok, x, nx2)
            ny2 = np.where(~ok & ~sx_ok & ~sy_ok, y, ny2)
            stuck = ~ok & ~sx_ok & ~sy_ok & (stepl > 0)
            if stuck.any():
                pdx, pdy = R.pdir_x[lv][iy, ix], R.pdir_y[lv][iy, ix]
                fx, fy = x + pdx * stepl, y + pdy * stepl
                p_ok = stuck & self._free(lv, ix, iy, fx, fy)
                nx2 = np.where(p_ok, fx, nx2)
                ny2 = np.where(p_ok, fy, ny2)
            moved = np.hypot(nx2 - x, ny2 - y)
            self.x[idx], self.y[idx] = nx2, ny2
            self.dist[idx] += moved
            moved_any |= bool((moved > 1e-9).any())
        self.stalled = np.concatenate(stalled) if stalled else np.zeros(0, dtype=np.int64)
        return moved_any

    @staticmethod
    def _window_sums(grid, ax, ay, r):
        """People in the (2r+1) x (2r+1) cells around each (ax, ay). Small crowds add up
        the window cells directly; big ones use prefix sums along each row."""
        h, w = grid.shape
        n = 2 * r + 1
        if len(ax) * n * n < h * w:
            total = np.zeros(len(ax))
            for oy in range(-r, r + 1):
                yy = ay + oy
                oky = (yy >= 0) & (yy < h)
                yyc = np.clip(yy, 0, h - 1)
                for ox in range(-r, r + 1):
                    xx = ax + ox
                    okc = oky & (xx >= 0) & (xx < w)
                    total += np.where(okc, grid[yyc, np.clip(xx, 0, w - 1)], 0.0)
            return total
        cs = np.zeros((h, w + 1))
        np.cumsum(grid, axis=1, out=cs[:, 1:])
        lo = np.clip(ax - r, 0, w)
        hi = np.clip(ax + r + 1, 0, w)
        total = np.zeros(len(ax))
        for oy in range(-r, r + 1):
            yy = ay + oy
            ok = (yy >= 0) & (yy < h)
            yyc = np.clip(yy, 0, h - 1)
            total += np.where(ok, cs[yyc, hi] - cs[yyc, lo], 0.0)
        return total

    def _free(self, lv, ix, iy, nx, ny):
        """Can people step from cell (ix, iy) to point (nx, ny)? No walls, no corner cutting."""
        Wk = self.R.walkable[lv]
        h, w = Wk.shape
        cx, cy = np.floor(nx).astype(int), np.floor(ny).astype(int)
        inside = (cx >= 0) & (cy >= 0) & (cx < w) & (cy < h)
        cxc, cyc = np.clip(cx, 0, w - 1), np.clip(cy, 0, h - 1)
        ok = inside & Wk[cyc, cxc]
        diag = (cx != ix) & (cy != iy)
        if diag.any():
            ok &= ~diag | (Wk[iy, cxc] | Wk[cyc, ix])
        return ok

    def _join_queues(self):
        R = self.R
        walkers = np.flatnonzero(self.state == WALK)
        if not len(walkers):
            return
        bns = np.empty(len(walkers), dtype=np.int32)
        for lv in range(self.n_levels):
            m = self.lvl[walkers] == lv
            if m.any():
                h, w = R.shape[lv]
                ix = np.clip(np.floor(self.x[walkers[m]]).astype(int), 0, w - 1)
                iy = np.clip(np.floor(self.y[walkers[m]]).astype(int), 0, h - 1)
                bns[m] = R.next_bn[lv][iy, ix]
        has = bns >= 0
        if not has.any():
            return
        ids, b_of = walkers[has], bns[has]
        d, _, _ = segs_nearest(self.x[ids], self.y[ids], self.segs[b_of])
        radius = JOIN_MARGIN + np.sqrt(2 * self.qw[b_of] * QUEUE_AREA / math.pi)
        close = d <= radius
        if len(self.stalled):
            close |= np.isin(ids, self.stalled)          # stopped by the crowd: already in the line
        if not close.any():
            return
        ids, b_of, d = ids[close], b_of[close], d[close]
        order = np.lexsort((d, b_of))                     # by bottleneck, then nearest first
        ids, b_of = ids[order], b_of[order]
        self.state[ids] = QUEUE
        self.bn[ids] = b_of
        self.join_t[ids] = self.t
        cuts = np.flatnonzero(np.concatenate(([True], b_of[1:] != b_of[:-1], [True])))
        for a, z in zip(cuts[:-1].tolist(), cuts[1:].tolist()):
            b = int(b_of[a])
            grp = ids[a:z]
            self.queues[b].extend(grp.tolist())
            self.qw[b] += self.w[grp].sum()

    # ------------------------------------------------------------ bottlenecks
    def _serve(self, b):
        q = self.queues[b]
        st = self.stats[b]
        bott = self.R.bottlenecks[b]
        if q:
            st["busy"] += 1
            if self.qw[b] > st["peak"]:
                st["peak"] = int(self.qw[b])
        a = self.carry[b] + bott.capacity * self.dt / 60.0
        served = 0
        if q and a >= self.w_min - 1e-9:
            if self.flow_only:
                eligible = list(q)
            else:
                ids = np.array(q)
                eligible = ids[self._dserve[ids] <= SERVE_RADIUS].tolist()
            while eligible:
                i, source = self._pick(b, eligible)
                if a < self.w[i] - 1e-9:
                    break
                if source is not None:
                    self.last_source[b] = source
                eligible.remove(i)
                q.remove(i)
                self.qw[b] -= self.w[i]
                self._pass(i, b)
                a -= self.w[i]
                served += 1
        self.carry[b] = min(a, float(self.g))
        return served > 0

    def _pick(self, b, eligible):
        """First come, first served; at a stair, alternate 50/50 between people already
        coming down a stair and people joining from the floor while both are waiting.
        Returns (dot, source to remember if that dot passes)."""
        if self.R.bottlenecks[b].kind != "stair":
            return eligible[0], None
        from_stair = [i for i in eligible if self.came_stair[i]]
        from_floor = [i for i in eligible if not self.came_stair[i]]
        if from_stair and from_floor:
            pick = from_floor[0] if self.last_source[b] == "stair" else from_stair[0]
        else:
            pick = eligible[0]
        return pick, ("stair" if self.came_stair[pick] else "floor")

    def _pass(self, i, b):
        bott = self.R.bottlenecks[b]
        st = self.stats[b]
        t = self.t
        wi = int(self.w[i])
        st["through"] += wi
        if st["first"] is None:
            st["first"], st["first_w"] = t, wi
        st["last"] = t
        st["max_wait"] = max(st["max_wait"], t - self.join_t[i])
        st["passes"].append(t)
        st["pass_w"].append(wi)
        self.bn[i] = -1
        if bott.is_exit:
            self.state[i] = OUT
            self.out_t[i] = t
            return
        k = self.cycle[b]
        self.cycle[b] += 1
        if bott.kind in ("door", "aisle"):
            T = self.R.T[bott.level]
            sides = [s for s in bott.sides if s]
            def side_T(cells):
                v = [T[y, x] for x, y in cells if 0 <= y < T.shape[0] and 0 <= x < T.shape[1]]
                v = [z for z in v if np.isfinite(z)]
                return min(v) if v else np.inf
            far = min(sides, key=side_T)
            cx, cy = far[k % len(far)]
            self.x[i], self.y[i] = cx + 0.5, cy + 0.5
            self.came_stair[i] = False
            if self.flow_only:
                self._enter(i)
            else:
                self.state[i] = WALK
            return
        # stairs and vomitory tunnels
        ax, ay = bott.arrival[k % len(bott.arrival)]
        self.lvl[i] = bott.lower
        self.x[i], self.y[i] = ax + 0.5, ay + 0.5
        self.came_stair[i] = bott.kind == "stair"
        self.dist[i] += bott.travel_ft
        if self.flow_only:
            self._enter(i)
            return
        on_it = (self.state == STAIR) & (self.stair_bn == b)
        on = float(self.w[on_it].sum())
        we = max(effective_width(bott.clear_width), 0.5)
        dens = on / (we * max(bott.travel_ft, 1.0))
        v = bott.speed_fps * max(0.0, 1 - SPEED_A * dens) / FREE_CAP
        v = min(bott.speed_fps, max(v, QUEUE_CREEP * bott.speed_fps))
        self.state[i] = STAIR
        self.stair_t0[i] = t
        self.stair_bn[i] = b
        self.stair_until[i] = t + bott.travel_ft / v

    # ------------------------------------------------------------ for the screen
    def snapshot(self):
        """A copy of what the animation needs right now (safe to hand to another thread)."""
        st = self.state
        on_stair = st == STAIR
        prog = np.zeros(self.n)
        if on_stair.any():
            span = np.maximum(self.stair_until[on_stair] - self.stair_t0[on_stair], 1e-9)
            prog[on_stair] = np.clip((self.t - self.stair_t0[on_stair]) / span, 0, 1)
        counts = self._level_counts()
        return {
            "t": self.t, "lvl": self.lvl.copy(), "x": self.x.copy(), "y": self.y.copy(),
            "state": st.copy(), "wait": np.where(st == QUEUE, self.t - self.join_t, 0.0),
            "stair_bn": self.stair_bn.copy(), "stair_prog": prog,
            "queues": [int(v) for v in self.qw], "out": int(self.N - counts.sum()),
            "level_now": counts.tolist(), "times_s": list(self.times_s),
            "remaining": list(self.remaining), "by_level": [list(r) for r in self.by_level],
            "done": self.done, "group": self.g, "n": self.N,
            "log": list(self.scn.log) if self.scn else [], "events_key": self.scn.key if self.scn else None,
        }

    # ------------------------------------------------------------ results
    def run(self):
        while not self.done:
            self.step()
        return self.results()

    def results(self):
        N = self.N
        res = Results(n=N, flow_only=self.flow_only, group=self.g)
        res.conservation_ok = self.conservation_ok
        res.stopped_reason = self.reason
        res.duration_min = self.t / 60
        gone = ~np.isnan(self.out_t)
        order = np.argsort(self.out_t[gone], kind="stable")
        outs = self.out_t[gone][order]
        wts = self.w[gone][order]
        res.out_times = (np.repeat(outs, wts) / 60).tolist()
        cum = np.cumsum(wts)
        for name, frac in (("t50", 0.5), ("t90", 0.9), ("t100", 1.0)):
            need = max(1, math.ceil(frac * N - 1e-9)) if N else 0
            if N and len(cum) and cum[-1] >= need:
                setattr(res, name, float(outs[np.searchsorted(cum, need)] / 60))
        res.times_s = list(self.times_s)
        res.remaining = list(self.remaining)
        res.remaining_by_level = [list(r) for r in self.by_level]
        fin = np.isfinite(self.start_T)
        if fin.any():
            res.walk_nearest_min = float(self.start_T[fin].min() / 60)
            res.walk_farthest_min = float(self.start_T[fin].max() / 60)
        travel = self.dist.copy()
        if self.flow_only:
            travel = np.where(fin, self.start_T * self.lay.walk_speed, 0.0)
        if self.n:
            res.travel_avg_ft = float((travel * self.w).sum() / N)
            res.travel_max_ft = float(travel.max())
        for i, series in enumerate(self.by_level):
            last_nonzero = max((k for k, c in enumerate(series) if c > 0), default=None)
            if last_nonzero is None:
                res.level_empty_min.append(0.0 if series and series[0] == 0 else None)
            elif last_nonzero + 1 < len(series):
                res.level_empty_min.append(self.times_s[last_nonzero + 1] / 60)
            else:
                res.level_empty_min.append(None)
        total_steps = max(1, self.steps)
        for b, st in zip(self.R.bottlenecks, self.stats):
            passes = np.array(st["passes"])
            series = []
            if len(passes):
                edges = np.arange(0, self.t + 10, 10.0)
                counts, _ = np.histogram(passes, bins=edges, weights=np.array(st["pass_w"], dtype=float))
                series = (counts * 6.0).tolist()          # people / min, averaged over 10 s
            span = (st["last"] - st["first"]) if len(passes) > 1 else 0
            avg = (st["through"] - st["first_w"]) / (span / 60) if span > 0 else float(st["through"])
            res.bottlenecks.append({
                "closed": b.closed,
                "label": b.label, "kind": b.kind, "is_exit": b.is_exit, "level": b.level,
                "through": st["through"], "clear_width_ft": b.clear_width, "capacity": b.capacity,
                "avg_flow": avg, "busy_pct": 100 * st["busy"] / total_steps,
                "peak_queue": st["peak"], "longest_wait_min": st["max_wait"] / 60,
                "last_through_min": (st["last"] / 60) if st["last"] is not None else None,
                "load_min": st["through"] / b.capacity if b.capacity > 0 else 0.0,
                "flow_series": series, "obj_id": b.obj_id,
            })
            if b.is_exit or b.kind == "stair":
                per = NFPA_IN_PER_PERSON[b.kind]
                req = st["through"] * per
                prov = b.clear_width * 12
                res.nfpa.append({"route": b.label, "kind": b.kind, "people": st["through"],
                                 "in_per_person": per, "required_in": req, "required_ft": req / 12,
                                 "provided_ft": b.clear_width, "passes": prov >= req - 1e-9})
        res.heat = self.heat
        res.hotspots = self.heat.hotspots()
        if self.scn is not None:
            res.scenario = True
            res.shelter = any(e.kind == "weather" for e in self.scn.events)
            res.overtaken = int(self.w[self.overtaken].sum())
            exp = self.exposure > 0
            res.smoke_exposed = int(self.w[exp].sum())
            if exp.any():
                res.smoke_avg_s = float((self.exposure[exp] * self.w[exp]).sum() / self.w[exp].sum())
                res.smoke_max_s = float(self.exposure[exp].max())
            res.log = list(self.scn.log)
        stuck = np.flatnonzero(self.state != OUT)
        res.stuck = int(self.w[stuck].sum())
        res.stuck_where = [(int(self.lvl[i]), float(self.x[i]), float(self.y[i])) for i in stuck[:200]]
        return res


def target_badge(res, target_min):
    """PASS if everyone is out by the target, CHECK if up to 25% over, FAIL if more than
    25% over or anyone is trapped. None when no target was entered."""
    if target_min is None:
        return None
    if res.stuck or res.t100 is None:
        return "FAIL"
    if res.t100 <= target_min + 1e-9:
        return "PASS"
    if res.t100 <= 1.25 * target_min + 1e-9:
        return "CHECK"
    return "FAIL"


def run_simulation(lay, flow_only=False, **kw):
    return Simulation(lay, flow_only=flow_only, **kw).run()
