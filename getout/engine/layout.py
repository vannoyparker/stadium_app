"""The floor-plan data: levels, walls, obstacles, doors, stairs, rooms, and people.

Pure Python + numpy (no tkinter). Coordinates are feet on a 1 ft grid:
cell (x, y) covers x..x+1, y..y+1, with x to the right and y downward.
Levels are stored 0-based (index 0 is Level 1, the ground level).

The edge of each level's floor is the building's outside. Exit doors go on
Level 1 wall cells along that edge.

Stadium mode adds aisle stairs and vomitories (bottlenecks inside a level), the
seats that "one per seat" fills, and color zones used only for drawing (field,
seating, concourse, railings). See stadium.py for the generator.
"""

import copy
import math
from dataclasses import dataclass, field

import numpy as np

from . import constants as C
from .geometry import cells_for_width, stair_geometry


# ---------------------------------------------------------------- objects
@dataclass
class Door:
    id: int
    level: int
    x: int
    y: int
    orient: str                     # "h": runs along x (wall is horizontal); "v": runs along y
    width: float = C.DOOR_WIDTH_DEFAULT_FT
    kind: str = "interior"          # "exit" or "interior"
    flow: float = C.DOOR_FLOW_DEFAULT
    blocked: bool = False
    label: str = ""
    gate: bool = False              # a stadium gate: an exit door with a 4-40 ft width range

    def cells(self):
        n = cells_for_width(self.width)
        if self.orient == "h":
            return [(self.x + i, self.y) for i in range(n)]
        return [(self.x, self.y + i) for i in range(n)]

    def rect(self):
        n = cells_for_width(self.width)
        if self.orient == "h":
            return self.x, self.y, self.x + n, self.y + 1
        return self.x, self.y, self.x + 1, self.y + n


@dataclass
class Stair:
    id: int
    upper: int                      # level index of the top landing; the bottom is upper - 1
    x: int
    y: int
    direction: str = "S"            # direction of travel going down: N, E, S, W
    width: float = C.STAIR_WIDTH_DEFAULT_FT
    row: int = C.SFPE_DEFAULT_ROW   # SFPE stair table row
    flow: float = None              # None = the table value
    speed: float = None             # None = the table value
    label: str = ""

    def flow_value(self):
        return C.SFPE_STAIRS[self.row]["flow"] if self.flow is None else self.flow

    def speed_value(self):
        return C.SFPE_STAIRS[self.row]["speed"] if self.speed is None else self.speed


@dataclass
class Aisle:
    """A stadium aisle stair: a strip crossing the seating rows on one level.

    People walk along their row into it, then down (or up) the steps to its
    discharge edge (the side named by `down`), where flow is capped like a stair:
    Fc = flow x effective width. The steps use the SFPE table row with the closest riser."""
    id: int
    level: int
    x: int
    y: int
    w: int
    d: int
    down: str                       # discharge edge: N, E, S, W
    width: float                    # clear width, ft
    riser: float                    # in, each step
    tread: float                    # in, each step
    row: int                        # SFPE stair table row (closest riser)
    flow: float = None              # None = the table value
    speed: float = None             # None = the table value (along the slope)
    label: str = ""

    def rect(self):
        return self.x, self.y, self.x + self.w, self.y + self.d

    def flow_value(self):
        return C.SFPE_STAIRS[self.row]["flow"] if self.flow is None else self.flow

    def speed_value(self):
        return C.SFPE_STAIRS[self.row]["speed"] if self.speed is None else self.speed

    def slope_factor(self):
        """Horizontal distance per distance along the slope (run / slope length)."""
        return self.tread / math.hypot(self.tread, self.riser)

    def discharge_cells(self):
        x0, y0, x1, y1 = self.rect()
        if self.down == "N":
            return [(x, y0) for x in range(x0, x1)]
        if self.down == "S":
            return [(x, y1 - 1) for x in range(x0, x1)]
        if self.down == "W":
            return [(x0, y) for y in range(y0, y1)]
        return [(x1 - 1, y) for y in range(y0, y1)]


@dataclass
class Vomitory:
    """A stadium vomitory: a tunnel under the seats from a mouth (in the cross-aisle)
    to an opening onto the concourse. Treated as a corridor: capacity 24 x We."""
    id: int
    level: int
    x: int                          # mouth: first cell
    y: int
    orient: str                     # "h": mouth and opening run along x; "v": along y
    ox: int                         # opening onto the concourse: first cell
    oy: int
    width: float = 8.0              # clear width, ft
    length: float = 0.0             # tunnel travel length, ft
    flow: float = C.DOOR_FLOW_DEFAULT
    label: str = ""

    def _line(self, x, y):
        n = cells_for_width(self.width)
        return [(x + i, y) for i in range(n)] if self.orient == "h" else [(x, y + i) for i in range(n)]

    def cells(self):
        return self._line(self.x, self.y)

    def out_cells(self):
        return self._line(self.ox, self.oy)

    def rect(self):
        c = self.cells()
        return c[0][0], c[0][1], c[-1][0] + 1, c[-1][1] + 1

    def out_rect(self):
        c = self.out_cells()
        return c[0][0], c[0][1], c[-1][0] + 1, c[-1][1] + 1

    def tunnel_rect(self):
        a, b = self.rect(), self.out_rect()
        return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


@dataclass
class Obstacle:
    id: int
    level: int
    kind: str
    x: int
    y: int
    w: int
    d: int
    rot: int = 0                    # 0, 90, 180, 270

    def size(self):
        return (self.w, self.d) if self.rot in (0, 180) else (self.d, self.w)

    def rect(self):
        w, d = self.size()
        return self.x, self.y, self.x + w, self.y + d


@dataclass
class RoomLabel:
    level: int
    x: int
    y: int
    text: str


@dataclass
class Level:
    name: str
    height: float
    walls: np.ndarray               # bool, shape (depth, width)

    @property
    def width(self):
        return self.walls.shape[1]

    @property
    def depth(self):
        return self.walls.shape[0]


def rects_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def label_regions(open_mask):
    """4-connected regions of True cells. Returns (labels, count); labels is -1 off-region.

    Works on runs of cells in each row (union-find), so big floors stay fast.
    """
    h, w = open_mask.shape
    labels = np.full((h, w), -1, dtype=np.int32)
    parent = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    prev = []
    for y in range(h):
        row = open_mask[y]
        if not row.any():
            prev = []
            continue
        d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        runs, j = [], 0
        for s, e in zip(starts.tolist(), ends.tolist()):
            rid = len(parent)
            parent.append(rid)
            while j < len(prev) and prev[j][1] <= s:
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < e:
                a, b = find(rid), find(prev[k][2])
                if a != b:
                    parent[a] = b
                k += 1
            runs.append((s, e, rid))
            labels[y, s:e] = rid
        prev = runs
    if not parent:
        return labels, 0
    roots = np.array([find(i) for i in range(len(parent))])
    _, compact = np.unique(roots, return_inverse=True)
    m = labels >= 0
    labels[m] = compact[labels[m]]
    return labels, int(compact.max()) + 1


# ---------------------------------------------------------------- layout
@dataclass
class Layout:
    mode: str = "building"
    levels: list = field(default_factory=list)
    doors: list = field(default_factory=list)
    stairs: list = field(default_factory=list)
    obstacles: list = field(default_factory=list)
    rooms: list = field(default_factory=list)       # RoomLabel
    people: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))  # rows: level, x, y
    walk_speed: float = C.WALK_SPEED_DEFAULT_FPS    # ft/s on flat floors
    premove_min: float = 0.0                         # pre-movement time, decimal minutes
    next_id: int = 1
    # stadium mode
    aisles: list = field(default_factory=list)      # Aisle
    voms: list = field(default_factory=list)        # Vomitory
    seats: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))   # rows: level, x, y
    zones: list = None              # one int8 array per level (drawing only), or None
    stadium: dict = None            # the generator settings used, incl. the color package

    # ---------- construction ----------
    @classmethod
    def blank(cls, mode="building"):
        lay = cls(mode=mode)
        w, d = C.FLOOR_DEFAULT_FT
        lay.levels.append(Level("", C.HEIGHT_DEFAULT_FT[mode], np.zeros((d, w), dtype=bool)))
        return lay

    @classmethod
    def validation_case(cls):
        """Preset: one level, a 50 x 50 ft room, one 6 ft exit centered on one wall,
        500 people spread evenly; everything else at its default."""
        lay = cls(mode="building")
        walls = np.zeros((52, 52), dtype=bool)
        walls[0, :] = walls[-1, :] = walls[:, 0] = walls[:, -1] = True
        lay.levels.append(Level("", C.HEIGHT_DEFAULT_FT["building"], walls))
        lay.add_door(0, 23, 51, "h", width=6, kind="exit")
        lay.spread(0, lay.placeable(0), 500)
        return lay

    def new_id(self):
        self.next_id += 1
        return self.next_id - 1

    @property
    def people_max(self):
        return C.PEOPLE_MAX[self.mode]

    @property
    def floor_max(self):
        return C.FLOOR_MAX_FT[self.mode]

    def level_title(self, i):
        name = self.levels[i].name
        return f"Level {i + 1}" + (f" – {name}" if name else (" – Ground" if i == 0 else ""))

    # ---------- undo snapshots (walls packed to keep history small) ----------
    def snapshot(self):
        return {
            "mode": self.mode,
            "levels": [(l.name, l.height, l.walls.shape, np.packbits(l.walls)) for l in self.levels],
            "doors": copy.deepcopy(self.doors),
            "stairs": copy.deepcopy(self.stairs),
            "obstacles": copy.deepcopy(self.obstacles),
            "rooms": copy.deepcopy(self.rooms),
            "people": self.people.copy(),
            "walk_speed": self.walk_speed,
            "premove_min": self.premove_min,
            "next_id": self.next_id,
            "aisles": copy.deepcopy(self.aisles),
            "voms": copy.deepcopy(self.voms),
            "seats": self.seats,                     # never changed in place, so shared
            "zones": list(self.zones) if self.zones is not None else None,   # arrays never changed in place
            "stadium": copy.deepcopy(self.stadium),
        }

    def restore(self, snap):
        self.mode = snap["mode"]
        self.levels = []
        for name, height, shape, packed in snap["levels"]:
            n = shape[0] * shape[1]
            walls = np.unpackbits(packed, count=n).astype(bool).reshape(shape)
            self.levels.append(Level(name, height, walls))
        self.doors = copy.deepcopy(snap["doors"])
        self.stairs = copy.deepcopy(snap["stairs"])
        self.obstacles = copy.deepcopy(snap["obstacles"])
        self.rooms = copy.deepcopy(snap["rooms"])
        self.people = snap["people"].copy()
        self.walk_speed = snap.get("walk_speed", C.WALK_SPEED_DEFAULT_FPS)
        self.premove_min = snap.get("premove_min", 0.0)
        self.next_id = snap["next_id"]
        self.aisles = copy.deepcopy(snap.get("aisles", []))
        self.voms = copy.deepcopy(snap.get("voms", []))
        self.seats = snap.get("seats", np.zeros((0, 3)))
        z = snap.get("zones")
        self.zones = list(z) if z is not None else None
        self.stadium = copy.deepcopy(snap.get("stadium"))

    # ---------- masks ----------
    def in_floor(self, level, rect):
        lv = self.levels[level]
        return rect[0] >= 0 and rect[1] >= 0 and rect[2] <= lv.width and rect[3] <= lv.depth

    def obstacle_mask(self, level):
        lv = self.levels[level]
        m = np.zeros(lv.walls.shape, dtype=bool)
        for o in self.obstacles:
            if o.level == level:
                x0, y0, x1, y1 = o.rect()
                m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = True
        return m

    def stair_mask(self, level):
        lv = self.levels[level]
        m = np.zeros(lv.walls.shape, dtype=bool)
        for s in self.stairs_on(level):
            x0, y0, x1, y1 = self.stair_rect(s)
            m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = True
        return m

    def door_mask(self, level, open_only=False):
        lv = self.levels[level]
        m = np.zeros(lv.walls.shape, dtype=bool)
        for d in self.doors:
            if d.level == level and not (open_only and d.blocked):
                for x, y in d.cells():
                    if 0 <= x < lv.width and 0 <= y < lv.depth:
                        m[y, x] = True
        return m

    def placeable(self, level):
        """Cells where people may stand: not wall, obstacle, or stair."""
        return ~self.levels[level].walls & ~self.obstacle_mask(level) & ~self.stair_mask(level)

    def people_on(self, level):
        return self.people[self.people[:, 0] == level] if len(self.people) else self.people

    def people_cells(self, level):
        lv = self.levels[level]
        m = np.zeros(lv.walls.shape, dtype=bool)
        p = self.people_on(level)
        if len(p):
            xs = np.clip(p[:, 1].astype(int), 0, lv.width - 1)
            ys = np.clip(p[:, 2].astype(int), 0, lv.depth - 1)
            m[ys, xs] = True
        return m

    def room_regions(self, level):
        """Rooms: areas enclosed by walls (door cells count as wall)."""
        return label_regions(~self.levels[level].walls)

    def stadium_colors(self):
        """(seat color, trim color) of the stadium color package, or None."""
        if not self.stadium:
            return None
        return C.COLOR_PACKAGES.get(self.stadium.get("colors"), C.COLOR_PACKAGES[C.COLOR_DEFAULT])

    def seats_on(self, level):
        return self.seats[self.seats[:, 0] == level] if len(self.seats) else self.seats

    def open_seats(self):
        """Seats still usable after edits: on open floor (not under a wall or obstacle)."""
        if not len(self.seats):
            return self.seats
        keep = np.zeros(len(self.seats), dtype=bool)
        for lv in range(len(self.levels)):
            on = self.seats[:, 0] == lv
            if not on.any():
                continue
            ok = self.placeable(lv)
            h, w = ok.shape
            xs = self.seats[on, 1].astype(int)
            ys = self.seats[on, 2].astype(int)
            inside = (xs >= 0) & (ys >= 0) & (xs < w) & (ys < h)
            good = np.zeros(len(xs), dtype=bool)
            good[inside] = ok[ys[inside], xs[inside]]
            keep[on] = good
        return self.seats[keep]

    def fill_seats(self, occupancy_pct, seed=C.SPREAD_SEED):
        """One person per seat at this occupancy: replaces everyone with round(seats x occupancy)
        people, picked evenly (fixed seed) from the open seats. Returns the people count."""
        seats = self.open_seats()
        n = int(round(len(seats) * occupancy_pct / 100))
        if n >= len(seats):
            chosen = seats
        else:
            rng = np.random.default_rng(seed)
            chosen = seats[np.sort(rng.choice(len(seats), n, replace=False))]
        self.people = chosen[:self.people_max].copy()
        return len(self.people)

    # ---------- stairs ----------
    def stairs_on(self, level):
        """Stairs whose top (upper == level) or bottom (upper - 1 == level) is on this level."""
        return [s for s in self.stairs if s.upper == level or s.upper - 1 == level]

    def stair_height(self, s):
        """Floor-to-floor height the stair climbs: the height of the level below its top."""
        below = s.upper - 1 if s.upper >= 1 else s.upper
        return self.levels[below].height

    def stair_geometry(self, s):
        return stair_geometry(self.stair_height(s), s.row)

    def stair_rect(self, s):
        length = self.stair_geometry(s)["footprint_ft"]
        across = cells_for_width(s.width)
        if s.direction in ("N", "S"):
            return s.x, s.y, s.x + across, s.y + length
        return s.x, s.y, s.x + length, s.y + across

    def stair_levels(self, s):
        return [lv for lv in (s.upper, s.upper - 1) if 0 <= lv < len(self.levels)]

    # ---------- placement rules (things the app prevents) ----------
    def door_at(self, level, cx, cy, width, kind):
        """Where a door clicked at (cx, cy) would go: (x, y, orient) or (None, reason)."""
        lv = self.levels[level]
        if not (0 <= cx < lv.width and 0 <= cy < lv.depth) or not lv.walls[cy, cx]:
            return None, "Doors must sit on a wall cell."
        if cy in (0, lv.depth - 1) and 0 < cx < lv.width - 1:
            orient = "h"
        elif cx in (0, lv.width - 1) and 0 < cy < lv.depth - 1:
            orient = "v"
        else:
            left = cx > 0 and lv.walls[cy, cx - 1]
            right = cx < lv.width - 1 and lv.walls[cy, cx + 1]
            orient = "h" if (left or right) else "v"
        n = cells_for_width(width)
        if orient == "h":
            return (cx - n // 2, cy, "h"), None
        return (cx, cy - n // 2, "v"), None

    def door_fits(self, level, x, y, orient, width, kind, exclude=None):
        """None if a door can go here, else the reason it can't."""
        lv = self.levels[level]
        probe = Door(0, level, x, y, orient, width, kind)
        rect = probe.rect()
        if not self.in_floor(level, rect):
            return "The door doesn't fit inside the floor."
        cells = probe.cells()
        if not all(lv.walls[cy, cx] for cx, cy in cells):
            if lv.walls[cells[len(cells) // 2][1], cells[len(cells) // 2][0]]:
                return f"A {width:g} ft door is wider than the straight wall it sits on."
            return "Doors must sit on a wall."
        if kind == "exit":
            if level != 0:
                return "Exit doors can only go on Level 1."
            if not self.on_outside_wall(level, probe):
                return "Exit doors can only go on Level 1's outside wall (the edge of the floor)."
        for d in self.doors:
            if d.level == level and d.id != exclude and rects_overlap(d.rect(), rect):
                return f"It would overlap {d.label}."
        for s in self.stairs_on(level):
            if rects_overlap(self.stair_rect(s), rect):
                return f"It would overlap {s.label}."
        for v in self.voms:
            if v.level == level and (rects_overlap(v.rect(), rect) or rects_overlap(v.out_rect(), rect)):
                return f"It would overlap {v.label}."
        return None

    def on_outside_wall(self, level, door):
        lv = self.levels[level]
        x0, y0, x1, y1 = door.rect()
        if door.orient == "h":
            return y0 in (0, lv.depth - 1) and x0 > 0 and x1 < lv.width
        return x0 in (0, lv.width - 1) and y0 > 0 and y1 < lv.depth

    def stair_fits(self, stair, exclude=None):
        rect = self.stair_rect(stair)
        for lv in self.stair_levels(stair):
            if not self.in_floor(lv, rect):
                return f"The stairs don't fit inside the floor on Level {lv + 1}."
            for d in self.doors:
                if d.level == lv and rects_overlap(d.rect(), rect):
                    return f"They would overlap {d.label} on Level {lv + 1}."
            for s in self.stairs_on(lv):
                if s.id != exclude and rects_overlap(self.stair_rect(s), rect):
                    return f"They would overlap {s.label} on Level {lv + 1}."
            x0, y0, x1, y1 = rect
            if self.people_cells(lv)[y0:y1, x0:x1].any():
                return f"People are standing there on Level {lv + 1}. Move or erase them first."
        return None

    def obstacle_fits(self, ob):
        rect = ob.rect()
        if not self.in_floor(ob.level, rect):
            return "It doesn't fit inside the floor."
        pc = self.people_cells(ob.level)
        x0, y0, x1, y1 = rect
        if pc[y0:y1, x0:x1].any():
            return "People are standing there. Move or erase them first."
        return None

    # ---------- adding ----------
    def _next_label(self, prefix, existing, letters=False):
        used = set(existing)
        i = 0
        while True:
            name = f"{prefix} {self._letters(i) if letters else i + 1}"
            if name not in used:
                return name
            i += 1

    @staticmethod
    def _letters(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s

    def add_door(self, level, x, y, orient, width=C.DOOR_WIDTH_DEFAULT_FT, kind="interior", gate=False):
        labels = [d.label for d in self.doors]
        if gate:
            label = self._next_label("Gate", labels, True)
        else:
            label = self._next_label("Exit", labels, True) if kind == "exit" else self._next_label("Door", labels)
        d = Door(self.new_id(), level, x, y, orient, width, kind, label=label, gate=gate)
        self.doors.append(d)
        return d

    def relabel_door(self, d):
        labels = [o.label for o in self.doors if o is not d]
        d.label = self._next_label("Exit", labels, True) if d.kind == "exit" else self._next_label("Door", labels)

    def add_stair(self, upper, x, y, direction="S"):
        s = Stair(self.new_id(), upper, x, y, direction,
                  label=self._next_label("Stair", [t.label for t in self.stairs]))
        return s

    def add_obstacle(self, level, kind, x, y):
        _cat, w, d = C.OBSTACLES[kind]
        return Obstacle(self.new_id(), level, kind, x, y, w, d)

    # ---------- walls ----------
    def set_walls(self, level, mask, value=True, skip_people=True):
        """Paint (value=True) or erase walls where mask is True. Returns cells skipped for people."""
        lv = self.levels[level]
        skipped = 0
        if value and skip_people:
            pc = self.people_cells(level)
            skipped = int((mask & pc & ~lv.walls).sum())
            mask = mask & ~pc
        lv.walls[mask] = value
        return skipped

    def unsupported_doors(self):
        """Doors whose cells are no longer all wall (e.g. after erasing)."""
        out = []
        for d in self.doors:
            lv = self.levels[d.level]
            cells = d.cells()
            if not all(0 <= x < lv.width and 0 <= y < lv.depth and lv.walls[y, x] for x, y in cells):
                out.append(d)
        return out

    # ---------- people ----------
    def add_people(self, level, points):
        """Add people at (x, y) points; stops at the mode's maximum. Returns how many were added."""
        room = self.people_max - len(self.people)
        pts = list(points)[:max(0, room)]
        if pts:
            arr = np.array([(level, x, y) for x, y in pts], dtype=float)
            self.people = np.vstack([self.people, arr]) if len(self.people) else arr
        return len(pts)

    def remove_people(self, keep_mask):
        self.people = self.people[keep_mask]

    def spread(self, level, mask, n, seed=C.SPREAD_SEED):
        """Replace the people inside mask (on this level) with n people spread evenly.

        People go on a square lattice sized to the area, shrunk until n points fit,
        then n of them are picked evenly. A fixed seed adds a small jitter, so the
        same layout always gives the same spread."""
        if len(self.people):
            p = self.people
            on = p[:, 0] == level
            xs = np.clip(p[:, 1].astype(int), 0, mask.shape[1] - 1)
            ys = np.clip(p[:, 2].astype(int), 0, mask.shape[0] - 1)
            inside = on & mask[ys, xs]
            self.people = p[~inside]
        pts = even_points(mask, n, seed)
        return self.add_people(level, pts)

    # ---------- levels ----------
    def add_level(self):
        base = self.levels[-1]
        self.levels.append(Level("", C.HEIGHT_DEFAULT_FT[self.mode],
                                 np.zeros(base.walls.shape, dtype=bool)))
        if self.zones is not None:
            self.zones = self.zones + [np.zeros(base.walls.shape, dtype=np.int8)]
        return len(self.levels) - 1

    def _drop_seats(self, drop):
        if len(self.seats) and drop.any():
            self.seats = self.seats[~drop]

    def level_dependents(self, i):
        doors = [d for d in self.doors if d.level == i]
        obs = [o for o in self.obstacles if o.level == i]
        stairs = [s for s in self.stairs if i in (s.upper, s.upper - 1)]
        people = int((self.people[:, 0] == i).sum()) if len(self.people) else 0
        return doors, obs, stairs, people

    def delete_level(self, i):
        self.doors = [d for d in self.doors if d.level != i]
        self.obstacles = [o for o in self.obstacles if o.level != i]
        self.stairs = [s for s in self.stairs if i not in (s.upper, s.upper - 1)]
        self.rooms = [r for r in self.rooms if r.level != i]
        self.aisles = [a for a in self.aisles if a.level != i]
        self.voms = [v for v in self.voms if v.level != i]
        if len(self.people):
            self.people = self.people[self.people[:, 0] != i]
        if len(self.seats):
            seats = self.seats[self.seats[:, 0] != i].copy()
            seats[seats[:, 0] > i, 0] -= 1
            self.seats = seats
        if self.zones is not None:
            self.zones = self.zones[:i] + self.zones[i + 1:]
        del self.levels[i]
        for a in self.aisles + self.voms:
            if a.level > i:
                a.level -= 1
        for d in self.doors:
            if d.level > i:
                d.level -= 1
        for o in self.obstacles:
            if o.level > i:
                o.level -= 1
        for r in self.rooms:
            if r.level > i:
                r.level -= 1
        for s in self.stairs:
            if s.upper > i:
                s.upper -= 1
        if len(self.people):
            self.people[self.people[:, 0] > i, 0] -= 1

    def resize_dependents(self, i, width, depth):
        """What a floor resize would remove: objects and people outside the new size."""
        inside = lambda r: r[0] >= 0 and r[1] >= 0 and r[2] <= width and r[3] <= depth
        doors = [d for d in self.doors if d.level == i and not inside(d.rect())]
        obs = [o for o in self.obstacles if o.level == i and not inside(o.rect())]
        stairs = [s for s in self.stairs if i in self.stair_levels(s) and not inside(self.stair_rect(s))]
        people = 0
        if len(self.people):
            p = self.people
            people = int(((p[:, 0] == i) & ((p[:, 1] >= width) | (p[:, 2] >= depth))).sum())
        return doors, obs, stairs, people

    def resize_level(self, i, width, depth):
        lv = self.levels[i]
        doors, obs, stairs, _ = self.resize_dependents(i, width, depth)
        drop = {id(o) for o in doors + obs + stairs}
        self.doors = [d for d in self.doors if id(d) not in drop]
        self.obstacles = [o for o in self.obstacles if id(o) not in drop]
        self.stairs = [s for s in self.stairs if id(s) not in drop]
        self.rooms = [r for r in self.rooms if not (r.level == i and (r.x >= width or r.y >= depth))]
        inside = lambda r: r[2] <= width and r[3] <= depth
        self.aisles = [a for a in self.aisles if a.level != i or inside(a.rect())]
        self.voms = [v for v in self.voms if v.level != i or (inside(v.rect()) and inside(v.out_rect()))]
        if len(self.people):
            p = self.people
            self.people = p[~((p[:, 0] == i) & ((p[:, 1] >= width) | (p[:, 2] >= depth)))]
        if len(self.seats):
            q = self.seats
            self._drop_seats((q[:, 0] == i) & ((q[:, 1] >= width) | (q[:, 2] >= depth)))
        new = np.zeros((depth, width), dtype=bool)
        h, w = min(depth, lv.depth), min(width, lv.width)
        new[:h, :w] = lv.walls[:h, :w]
        lv.walls = new
        if self.zones is not None:
            z = np.zeros((depth, width), dtype=np.int8)
            z[:h, :w] = self.zones[i][:h, :w]
            self.zones = self.zones[:i] + [z] + self.zones[i + 1:]

    # ---------- moving a selected area ----------
    def move_region(self, level, rect, dx, dy):
        """Move walls, obstacles, doors, people, and room labels inside rect by (dx, dy).

        Returns None on success, or the reason nothing was moved."""
        lv = self.levels[level]
        x0, y0, x1, y1 = rect
        nr = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        if not self.in_floor(level, nr):
            return "The selection would go outside the floor."
        inside = lambda r: r[0] >= x0 and r[1] >= y0 and r[2] <= x1 and r[3] <= y1
        doors = [d for d in self.doors if d.level == level and inside(d.rect())]
        obs = [o for o in self.obstacles if o.level == level and inside(o.rect())]
        for s in self.stairs_on(level):
            if rects_overlap(self.stair_rect(s), rect) or rects_overlap(self.stair_rect(s), nr):
                return f"{s.label} is in the way. Move stairs on their own with Select."
        moved_ids = {d.id for d in doors}
        for d in self.doors:
            if d.level == level and d.id not in moved_ids and rects_overlap(d.rect(), nr):
                return f"{d.label} is in the way."
        aisles, voms = [], []
        for a in self.aisles:
            if a.level == level and rects_overlap(a.rect(), rect):
                if not inside(a.rect()):
                    return f"{a.label} is only partly selected. Select all of it, or none of it."
                aisles.append(a)
        for v in self.voms:
            if v.level == level and (rects_overlap(v.rect(), rect) or rects_overlap(v.out_rect(), rect)):
                if not (inside(v.rect()) and inside(v.out_rect())):
                    return f"{v.label} is only partly selected (its mouth and its concourse opening " \
                           "both have to be inside). Select all of it, or none of it."
                voms.append(v)
        pin = np.zeros(0, dtype=bool)
        if len(self.people):
            p = self.people
            pin = (p[:, 0] == level) & (p[:, 1] >= x0) & (p[:, 1] < x1) & (p[:, 2] >= y0) & (p[:, 2] < y1)
        src = lv.walls[y0:y1, x0:x1].copy()
        # people who aren't moving must not end up inside moved walls
        if len(self.people):
            stay = self.people[(self.people[:, 0] == level) & ~pin]
            xs, ys = stay[:, 1].astype(int) - nr[0], stay[:, 2].astype(int) - nr[1]
            hit = (xs >= 0) & (ys >= 0) & (xs < x1 - x0) & (ys < y1 - y0)
            if hit.any() and src[ys[hit], xs[hit]].any():
                return "Moved walls would land on people who aren't selected."
        lv.walls[y0:y1, x0:x1] = False
        lv.walls[nr[1]:nr[3], nr[0]:nr[2]] = src
        for d in doors:
            d.x += dx
            d.y += dy
        for o in obs:
            o.x += dx
            o.y += dy
        for r in self.rooms:
            if r.level == level and x0 <= r.x < x1 and y0 <= r.y < y1:
                r.x += dx
                r.y += dy
        if pin.any():
            self.people[pin, 1] += dx
            self.people[pin, 2] += dy
        for a in aisles:
            a.x += dx
            a.y += dy
        for v in voms:
            v.x += dx
            v.y += dy
            v.ox += dx
            v.oy += dy
        if len(self.seats):
            q = self.seats
            sin = (q[:, 0] == level) & (q[:, 1] >= x0) & (q[:, 1] < x1) & (q[:, 2] >= y0) & (q[:, 2] < y1)
            if sin.any():
                q = q.copy()                         # seats are shared with undo snapshots
                q[sin, 1] += dx
                q[sin, 2] += dy
                self.seats = q
        if self.zones is not None:
            z = self.zones[level].copy()
            src_z = z[y0:y1, x0:x1].copy()
            z[y0:y1, x0:x1] = 0
            z[nr[1]:nr[3], nr[0]:nr[2]] = src_z
            self.zones = self.zones[:level] + [z] + self.zones[level + 1:]
        return None


def even_points(mask, n, seed=C.SPREAD_SEED):
    """n points spread evenly over the True cells of mask (deterministic).

    The lattice is centered on the area, the points kept are picked evenly from
    both ends, and the jitter (fixed seed) is applied in mirrored pairs. So in a
    symmetric room the spread is exactly symmetric, and two exits centered on
    opposite walls each get exactly half the people."""
    ys, xs = np.nonzero(mask)
    area = len(xs)
    if n <= 0 or area == 0:
        return []
    x_lo, x_hi, y_lo, y_hi = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    cx, cy = (x_lo + x_hi) / 2, (y_lo + y_hi) / 2
    spacing = math.sqrt(area / n)
    pts = None
    for _ in range(300):
        mx = max(1, int((x_hi - x_lo) / spacing))
        my = max(1, int((y_hi - y_lo) / spacing))
        gx = cx + (np.arange(mx) - (mx - 1) / 2) * spacing
        gy = cy + (np.arange(my) - (my - 1) / 2) * spacing
        X, Y = np.meshgrid(gx, gy)
        X, Y = X.ravel(), Y.ravel()
        ok = mask[np.clip(Y.astype(int), 0, mask.shape[0] - 1), np.clip(X.astype(int), 0, mask.shape[1] - 1)]
        if ok.sum() >= n:
            pts = np.column_stack([X[ok], Y[ok]])
            break
        spacing *= 0.97
    if pts is None:  # extremely crowded: one point per cell center
        pts = np.column_stack([xs + 0.5, ys + 0.5])
    m = len(pts)
    k = min(n, m)
    idx = np.floor(np.linspace(0, m - 1, k) + 0.5).astype(int) if k > 1 else np.array([m // 2])
    pts = pts[np.unique(idx)]
    # mirrored-pair jitter: point i and point (k-1-i) move in opposite directions
    rng = np.random.default_rng(seed)
    k = len(pts)
    for i in range(k // 2):
        j = rng.uniform(-0.15, 0.15, 2) * spacing
        a, b = pts[i] + j, pts[k - 1 - i] - j
        inside = all(0 <= q[1] < mask.shape[0] and 0 <= q[0] < mask.shape[1] and mask[int(q[1]), int(q[0])]
                     for q in (a, b))
        if inside:
            pts[i], pts[k - 1 - i] = a, b
    return [tuple(p) for p in pts.tolist()]


def group_dots(people, g):
    """Grouped dots (spec.md, Calculations 7): consecutive people on the same level,
    in the order they were placed (seat by seat along a row), form one dot of g people;
    the last dot on a level may carry fewer. Each dot sits where its middle member is.

    Returns (dots, weights): dots rows are (level, x, y); weights are people per dot,
    and they always add up to the number of people."""
    n = len(people)
    if n == 0:
        return np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
    if g <= 1:
        return people.astype(float).copy(), np.ones(n, dtype=np.int64)
    order = np.argsort(people[:, 0], kind="stable")
    lv = people[order, 0]
    picks, weights = [], []
    starts = np.flatnonzero(np.concatenate(([True], lv[1:] != lv[:-1])))
    ends = np.concatenate((starts[1:], [n]))
    for s, e in zip(starts.tolist(), ends.tolist()):
        a = np.arange(s, e, g)
        b = np.minimum(a + g, e)
        picks.append(order[a + (b - a - 1) // 2])
        weights.append(b - a)
    return people[np.concatenate(picks)].astype(float), np.concatenate(weights).astype(np.int64)
