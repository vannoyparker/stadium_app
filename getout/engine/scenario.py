"""Emergency scenarios (spec.md, Inputs -> Emergency scenarios; Calculations 10; Feature 2).

Pure Python + numpy (no tkinter). A scenario is a list of up to 10 Events on the
same layout, people, and seed as the baseline run. ScenarioState tells the
simulation, at any moment, what the events change:

  block     cells that can't be crossed (fire, threat danger zone, package cordon,
            structural damage area, medical obstruction)
  cost      routing cost multipliers (smoke 1 / its speed multiplier; threat buffer 10x)
  closed    doors, stairs, and vomitories that can't be used (blocked exit, structural
            damage, anything inside a fire, exits inside a threat's buffer)
  shelter   severe weather: shelter cells become the destinations in place of exits
  speed     walking speed multipliers (smoke, power outage, near a threat)
  alarm     each person's alarm time (alarm timing events, suspicious package areas)

Growing zones (fire, smoke): r(t) = r0 + growth x (t - t_start), measured through
open cells and open doors only (walls hold a zone back). The maps are rebuilt when an
event starts or ends, and each time a growing zone expands by another 1 ft.
The speed multipliers and growth rates are planning values, not measured fire data.
"""

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

from . import constants as C
from .layout import label_regions

SQ2 = math.sqrt(2)


@dataclass
class Event:
    id: int
    kind: str                       # one of constants.EVENT_NAMES
    start: float = 0.0              # minutes after the alarm (alarm timing: that area's alarm time)
    level: int = 0
    x: float = None                 # point events: where it is (ft)
    y: float = None
    params: dict = field(default_factory=dict)

    @property
    def name(self):
        return C.EVENT_NAMES[self.kind]


def new_event(eid, kind, level=0, x=None, y=None, **params):
    """An event with the spec defaults for its parameters."""
    p = {k: v[2] for k, v in C.EVENT_PARAMS.get(kind, {}).items()}
    if kind == "smoke":
        p.update(heavy=False, fire_id=None)
    if kind == "package":
        p.update(scope="venue")
    if kind == "alarm":
        p.update(scope="room")
    if kind == "power":
        p.update(levels=[level])
    p.update(params)
    return Event(eid, kind, 0.0, level, x, y, p)


def zone_radius(ev, t_s):
    """Radius (ft) of a growing zone at t_s seconds, or None before it starts."""
    t0 = ev.start * 60
    if t_s < t0 - 1e-9:
        return None
    return ev.params["r0"] + ev.params["growth"] * (t_s - t0) / 60


def pack_mask(m):
    return (m.shape, np.packbits(m))


def unpack_mask(packed):
    shape, bits = packed
    return np.unpackbits(bits, count=shape[0] * shape[1]).astype(bool).reshape(shape)


def target_label(lay, target):
    kind, oid = target
    items = {"door": lay.doors, "stair": lay.stairs, "vom": lay.voms}.get(kind, [])
    for o in items:
        if o.id == oid:
            return o.label
    return "?"


def target_level(lay, target):
    kind, oid = target
    for o in {"door": lay.doors, "stair": lay.stairs, "vom": lay.voms}.get(kind, []):
        if o.id == oid:
            return o.upper if kind == "stair" else o.level
    return 0


def near_label(lay, level, x, y):
    """The nearest door or stair label on that level ("near Exit B")."""
    best, label = None, None
    for d in lay.doors:
        if d.level == level:
            x0, y0, x1, y1 = d.rect()
            dd = math.hypot((x0 + x1) / 2 - x, (y0 + y1) / 2 - y)
            if best is None or dd < best:
                best, label = dd, d.label
    for s in lay.stairs_on(level):
        x0, y0, x1, y1 = lay.stair_rect(s)
        dd = math.hypot((x0 + x1) / 2 - x, (y0 + y1) / 2 - y)
        if best is None or dd < best:
            best, label = dd, s.label
    return label


def describe(lay, ev):
    """Where the event is, in words (for the event list and messages)."""
    k = ev.kind
    if k == "blocked" or (k == "structural" and ev.params.get("target")):
        return target_label(lay, ev.params["target"])
    if k == "structural":
        x0, y0, x1, y1 = ev.params["rect"]
        return f"area {x1 - x0} × {y1 - y0} ft on Level {ev.level + 1}"
    if k == "power":
        return "Level " + ", ".join(str(i + 1) for i in ev.params["levels"])
    if k == "weather":
        n = sum(int(unpack_mask(m).sum()) for _lv, m in ev.params.get("shelter", []))
        return f"{n:,} sq ft of shelter"
    if k == "alarm":
        if ev.params.get("scope") == "level":
            return f"Level {ev.level + 1}"
        near = near_label(lay, ev.level, ev.x, ev.y) if ev.x is not None else None
        return f"the room near {near}" if near else f"a room on Level {ev.level + 1}"
    if k == "smoke" and ev.params.get("fire_id") is not None:
        return "spreading from its fire"
    if ev.x is None:
        return ""
    near = near_label(lay, ev.level, ev.x, ev.y)
    return f"near {near}" if near else f"Level {ev.level + 1}"


def check_events(lay, events):
    """Problems that block a scenario run (events outside the floor, missing targets...)."""
    probs = []
    if len(events) > C.EVENTS_MAX:
        probs.append(f"A scenario can have up to {C.EVENTS_MAX} events; this one has {len(events)}.")
    for ev in events:
        name = ev.name
        lo, hi = C.ALARM_RANGE_MIN if ev.kind == "alarm" else C.EVENT_START_RANGE_MIN
        if not (lo <= ev.start <= hi):
            probs.append(f"{name}: the start time must be {lo}–{hi} min.")
        if not (0 <= ev.level < len(lay.levels)):
            probs.append(f"{name} is on a level that doesn't exist.")
            continue
        lv = lay.levels[ev.level]
        if ev.x is not None and not (0 <= ev.x < lv.width and 0 <= ev.y < lv.depth):
            probs.append(f"{name} is placed outside the floor.")
        tgt = ev.params.get("target")
        if tgt and target_label(lay, tgt) == "?":
            probs.append(f"{name}: the element it blocks no longer exists.")
        if ev.kind == "structural" and not tgt:
            x0, y0, x1, y1 = ev.params.get("rect", (0, 0, 0, 0))
            if x1 <= x0 or y1 <= y0 or x0 < 0 or y0 < 0 or x1 > lv.width or y1 > lv.depth:
                probs.append(f"{name}: the area is outside the floor.")
        if ev.kind == "weather" and not ev.params.get("shelter"):
            probs.append("Severe weather: paint at least one shelter area.")
        if ev.kind == "smoke" and ev.params.get("fire_id") is not None and \
                not any(e.id == ev.params["fire_id"] for e in events):
            probs.append("Smoke is linked to a fire that's no longer in the scenario.")
        if ev.kind == "power" and not ev.params.get("levels"):
            probs.append("Power outage: pick at least one level.")
    return probs


def shelter_warnings(lay, events):
    """Shelter areas that can't hold everyone sent to them at the density limit."""
    out = []
    for ev in events:
        if ev.kind != "weather":
            continue
        area = sum(int((unpack_mask(m) & lay.placeable(lv)).sum()) for lv, m in ev.params.get("shelter", []))
        cap = area // C.DENSITY_ERROR_SQFT
        if cap < len(lay.people):
            out.append(f"Shelter areas hold at most {cap:,} people at the density limit (1 per "
                       f"{C.DENSITY_ERROR_SQFT} sq ft of {area:,} sq ft), but {len(lay.people):,} are sent there.")
    return out


def geodesic(open_mask, x, y, limit):
    """Distance (ft) from (x, y) through open cells (8 directions), up to `limit`."""
    h, w = open_mask.shape
    dist = np.full((h, w), np.inf)
    sx, sy = int(math.floor(x)), int(math.floor(y))
    if not (0 <= sx < w and 0 <= sy < h):
        return dist
    O = open_mask.ravel().tolist()
    D = [math.inf] * (h * w)
    start = sy * w + sx
    D[start] = 0.0
    heap = [(0.0, start)]
    steps = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, SQ2), (-1, 1, SQ2), (1, -1, SQ2), (-1, -1, SQ2)]
    while heap:
        d, i = heapq.heappop(heap)
        if d > D[i] or d > limit:
            continue
        cy, cx = divmod(i, w)
        for dx, dy, c in steps:
            nx, ny = cx + dx, cy + dy
            if nx < 0 or ny < 0 or nx >= w or ny >= h:
                continue
            j = ny * w + nx
            if not O[j]:
                continue
            if dx and dy and not (O[cy * w + nx] and O[ny * w + cx]):
                continue
            nd = d + c
            if nd < D[j]:
                D[j] = nd
                heapq.heappush(heap, (nd, j))
    return np.array(D).reshape(h, w)


def area_mask(lay, level, x, y, scope):
    """The area an alarm or package covers: the room around (x, y), or the whole level."""
    lv = lay.levels[level]
    if scope == "level" or x is None:
        return np.ones(lv.walls.shape, dtype=bool)
    lab, _ = label_regions(~lv.walls)
    cx, cy = int(math.floor(x)), int(math.floor(y))
    if 0 <= cy < lv.depth and 0 <= cx < lv.width and lab[cy, cx] >= 0:
        return lab == lab[cy, cx]
    return np.zeros(lv.walls.shape, dtype=bool)


class ScenarioState:
    """What the events change at each moment (see the module notes)."""

    def __init__(self, lay, events):
        self.lay = lay
        self.events = list(events)
        self.shapes = [lv.walls.shape for lv in lay.levels]
        self.dist = {}
        self.center = {}
        fires = {e.id: e for e in self.events if e.kind == "fire"}
        for e in self.events:
            if e.kind in ("fire", "smoke"):
                src = e
                if e.kind == "smoke" and e.params.get("fire_id") in fires:
                    src = fires[e.params["fire_id"]]      # linked smoke spreads from its fire
                lv = src.level
                open_ = ~lay.levels[lv].walls & ~lay.obstacle_mask(lv) | lay.door_mask(lv, open_only=True)
                limit = e.params["r0"] + e.params["growth"] * 120 + 2
                self.dist[e.id] = geodesic(open_, src.x, src.y, limit)
                self.center[e.id] = (lv, src.x, src.y)
        yy = [np.indices(s) for s in self.shapes]
        self._yy = yy
        self.key = None
        self.mods = None
        self.log = []                    # (t_s, message)
        self._logged = set()

    # ---------- timing ----------
    def _active(self, e, t_s):
        if e.kind == "alarm":
            return False
        if t_s < e.start * 60 - 1e-9:
            return False
        if e.kind == "medical" and t_s >= (e.start + e.params["duration"]) * 60 - 1e-9:
            return False
        return True

    def pending(self, t_s):
        """True while an event is still to start or end (so a run isn't stopped as stalled)."""
        for e in self.events:
            if e.kind == "alarm":
                continue
            if t_s < e.start * 60 - 1e-9:
                return True
            if e.kind == "medical" and t_s < (e.start + e.params["duration"]) * 60 - 1e-9:
                return True
        return False

    def update(self, t_s):
        """Recompute the changes if anything moved on since last time. Returns True if so."""
        parts = []
        for e in self.events:
            if e.kind == "alarm" and t_s >= e.start * 60 - 1e-9 and (e.id, "start") not in self._logged:
                self._logged.add((e.id, "start"))
                self.log.append((e.start * 60, self._message(e)))
            a = self._active(e, t_s)
            r = None
            if a and e.kind in ("fire", "smoke"):
                r = math.floor(zone_radius(e, t_s) + 1e-9)
            parts.append((a, r))
            if a and (e.id, "start") not in self._logged:
                self._logged.add((e.id, "start"))
                self.log.append((e.start * 60, self._message(e)))
            if e.kind == "medical" and not a and t_s >= e.start * 60 and (e.id, "end") not in self._logged \
                    and (e.id, "start") in self._logged:
                self._logged.add((e.id, "end"))
                self.log.append(((e.start + e.params["duration"]) * 60, "Medical emergency cleared"))
        key = tuple(parts)
        if key == self.key:
            return False
        self.key = key
        self.mods = self._build(t_s)
        return True

    def _message(self, e):
        s = round(e.start * 60)
        where = describe(self.lay, e)
        if e.id in self.center:                       # zones: where they spread from (linked smoke: its fire)
            lv, cx, cy = self.center[e.id]
            near = near_label(self.lay, lv, cx, cy)
            where = f"near {near}" if near else f"on Level {lv + 1}"
        text = {
            "fire": f"Fire started {where}",
            "smoke": f"Smoke spreading {where}",
            "blocked": f"{where} blocked",
            "structural": f"Structural damage: {where}",
            "threat": f"Security threat {where}",
            "package": f"Suspicious package found {where}",
            "weather": f"Severe weather: shelter in place ({where})",
            "power": f"Power outage: {where}",
            "medical": f"Medical emergency {where}",
            "alarm": f"Alarm sounded in {where}",
        }[e.kind]
        return f"{s // 60}:{s % 60:02d} {text}"

    # ---------- the changes ----------
    def zone(self, e, t_s):
        """Cells of a fire or smoke zone at t_s (on its level), or None."""
        r = zone_radius(e, t_s)
        if r is None or e.id not in self.dist:
            return None
        return self.dist[e.id] <= math.floor(r + 1e-9)

    def circle(self, level, x, y, r):
        yy, xx = self._yy[level]
        return np.hypot(xx + 0.5 - x, yy + 0.5 - y) <= r

    def _build(self, t_s):
        lay = self.lay
        n = len(self.shapes)
        block = [np.zeros(s, dtype=bool) for s in self.shapes]
        fire = [np.zeros(s, dtype=bool) for s in self.shapes]
        smoke = [np.zeros(s) for s in self.shapes]        # speed multiplier in smoke (0 = no smoke)
        buffer = [np.zeros(s, dtype=bool) for s in self.shapes]
        threat_mult = [np.ones(s) for s in self.shapes]
        cost = [np.ones(s) for s in self.shapes]
        closed = set()
        shelter = None
        power = [1.0] * n
        for e in self.events:
            if not self._active(e, t_s):
                continue
            k, p = e.kind, e.params
            if k in ("fire", "smoke"):
                z = self.zone(e, t_s)
                lv = self.center[e.id][0]
                if k == "fire":
                    fire[lv] |= z
                    block[lv] |= z
                else:
                    m = C.SMOKE_MULT["heavy"] if p.get("heavy") else p["mult"]
                    cur = smoke[lv]
                    smoke[lv] = np.where(z, np.where(cur > 0, np.minimum(cur, m), m), cur)
            elif k == "threat":
                danger = self.circle(e.level, e.x, e.y, p["radius"])
                buf = self.circle(e.level, e.x, e.y, p["radius"] + p["buffer"]) & ~danger
                block[e.level] |= danger
                buffer[e.level] |= buf
                threat_mult[e.level] = np.where(buf, np.maximum(threat_mult[e.level], p["mult"]),
                                                threat_mult[e.level])
                cost[e.level] = np.where(buf, cost[e.level] * C.THREAT_BUFFER_COST, cost[e.level])
                for d in lay.doors:
                    if d.kind == "exit" and d.level == e.level and any(
                            buf[y, x] or danger[y, x] for x, y in d.cells()
                            if 0 <= y < buf.shape[0] and 0 <= x < buf.shape[1]):
                        closed.add(("door", d.id))
            elif k == "package":
                block[e.level] |= self.circle(e.level, e.x, e.y, p["radius"])
            elif k == "blocked":
                closed.add(tuple(p["target"]))
            elif k == "structural":
                if p.get("target"):
                    closed.add(tuple(p["target"]))
                else:
                    x0, y0, x1, y1 = p["rect"]
                    block[e.level][max(0, y0):y1, max(0, x0):x1] = True
            elif k == "medical":
                s = int(round(p["size"]))
                x0, y0 = int(math.floor(e.x - s / 2 + 0.5)), int(math.floor(e.y - s / 2 + 0.5))
                block[e.level][max(0, y0):max(0, y0 + s), max(0, x0):max(0, x0 + s)] = True
            elif k == "weather":
                shelter = [np.zeros(s_, dtype=bool) for s_ in self.shapes]
                for lv, m in p.get("shelter", []):
                    if lv < n:
                        shelter[lv] |= unpack_mask(m)
            elif k == "power":
                for lv in p.get("levels", []):
                    if lv < n:
                        power[lv] *= p["mult"]
        for lv in range(n):
            cost[lv] = np.where(smoke[lv] > 0, cost[lv] / np.maximum(smoke[lv], 0.05), cost[lv])
        # anything inside a fire becomes blocked: doors, stairs, vomitories
        for d in lay.doors:
            if any(0 <= y < fire[d.level].shape[0] and 0 <= x < fire[d.level].shape[1] and fire[d.level][y, x]
                   for x, y in d.cells()):
                closed.add(("door", d.id))
        for s in lay.stairs:
            x0, y0, x1, y1 = lay.stair_rect(s)
            for lv in lay.stair_levels(s):
                if fire[lv][max(0, y0):max(0, y1), max(0, x0):max(0, x1)].any():
                    closed.add(("stair", s.id))
        for v in lay.voms:
            for r in (v.rect(), v.out_rect()):
                x0, y0, x1, y1 = r
                if fire[v.level][max(0, y0):max(0, y1), max(0, x0):max(0, x1)].any():
                    closed.add(("vom", v.id))
        return {"block": block, "fire": fire, "smoke": smoke, "buffer": buffer, "threat_mult": threat_mult,
                "cost": cost, "closed": closed, "shelter": shelter, "power": power}

    def routing_mods(self):
        m = self.mods
        return {"block": m["block"], "cost": m["cost"], "closed": m["closed"], "shelter": m["shelter"]}

    def speed_mult(self, lv, ix, iy):
        """Walking speed multiplier for people in cells (ix, iy) on level lv, and whether
        they're in a threat buffer (capped at 6 ft/s there)."""
        m = self.mods
        mult = np.full(len(ix), m["power"][lv])
        sm = m["smoke"][lv][iy, ix]
        mult = np.where(sm > 0, mult * sm, mult)
        inbuf = m["buffer"][lv][iy, ix]
        mult = np.where(inbuf, mult * m["threat_mult"][lv][iy, ix], mult)
        return mult, inbuf

    def alarm_times(self, lvl, x, y):
        """Each person's alarm time (seconds): 0, unless an alarm timing event or a
        suspicious package's alarmed area sets it."""
        out = np.zeros(len(lvl))
        if not len(lvl):
            return out
        xs = np.floor(x).astype(int)
        ys = np.floor(y).astype(int)
        for e in self.events:
            if e.kind == "alarm":
                scope = e.params.get("scope", "room")
            elif e.kind == "package":
                scope = e.params.get("scope", "venue")
            else:
                continue
            t = e.start * 60
            if scope == "venue":
                out[:] = t
                continue
            m = area_mask(self.lay, e.level, e.x, e.y, scope)
            on = lvl == e.level
            h, w = m.shape
            inside = on & (xs >= 0) & (ys >= 0) & (xs < w) & (ys < h)
            hit = np.zeros(len(lvl), dtype=bool)
            hit[inside] = m[ys[inside], xs[inside]]
            out[hit] = t
        return out
