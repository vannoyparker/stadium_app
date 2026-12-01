"""Saving and opening GETOUT! project files (.getout) (spec.md, Inputs -> Saving and opening).

Pure Python + numpy (no tkinter), so the validation script can test it.

A project file is readable JSON:
    {"format": "getout-project", "version": 1, "app": "1.0",
     "layout": {...}, "scenario": {"name": ..., "events": [...]}, "stadium_settings": {...}}
Large grids (walls, zones, people, seats, shelter areas) are packed: bool grids as
bits, then zlib-compressed and base64-encoded, with their dtype and shape, so a
100,000-person stadium stays a small file and loads back exactly.

Saved: everything on the Build tab, the STADIUM box settings, walking speed and
pre-movement, and the scenario being set up. Not saved: run results and history,
undo history, light/dark, sound, zoom.

Opening checks the whole file first and raises ProjectError (with a plain message)
if anything is wrong. Nothing is half-loaded: the caller only swaps in the new
layout once load() has returned.
"""

import base64
import json
import math
import os
import tempfile
import zlib
from dataclasses import asdict, dataclass, field

import numpy as np

from .. import VERSION
from ..engine import constants as C
from ..engine.layout import Aisle, Door, Layout, Level, Obstacle, RoomLabel, Stair, Vomitory
from ..engine.scenario import Event

FORMAT = "getout-project"
FORMAT_VERSION = 1
EXT = ".getout"


class ProjectError(Exception):
    """A project file that can't be opened; str(e) says why, in plain words."""


@dataclass
class Project:
    layout: Layout
    scenario_name: str = "Scenario 1"
    events: list = field(default_factory=list)
    stadium_settings: dict = None


# ---------------------------------------------------------------- packing arrays
def pack(arr):
    arr = np.asarray(arr)
    if arr.dtype == bool:
        raw = np.packbits(arr.ravel()).tobytes()
        kind = "bits"
    else:
        raw = np.ascontiguousarray(arr).tobytes()
        kind = str(arr.dtype)
    return {"dtype": kind, "shape": list(arr.shape),
            "data": base64.b64encode(zlib.compress(raw, 6)).decode("ascii")}


def unpack(d, what):
    try:
        shape = tuple(int(v) for v in d["shape"])
        raw = zlib.decompress(base64.b64decode(d["data"]))
        n = int(np.prod(shape)) if shape else 1
        if d["dtype"] == "bits":
            return np.unpackbits(np.frombuffer(raw, dtype=np.uint8), count=n).astype(bool).reshape(shape)
        if d["dtype"] not in ("float64", "int8"):
            raise ValueError(d["dtype"])
        arr = np.frombuffer(raw, dtype=np.dtype(d["dtype"]))
        if arr.size != n:
            raise ValueError("size")
        return arr.reshape(shape).copy()
    except Exception as ex:                       # noqa: BLE001
        raise ProjectError(f"The file is damaged: {what} couldn't be read.") from ex


# ---------------------------------------------------------------- saving
def _event_dict(ev):
    p = {}
    for k, v in ev.params.items():
        if k == "shelter":
            p[k] = [{"level": int(lv), "mask": pack(np.unpackbits(bits, count=shape[0] * shape[1])
                                                   .astype(bool).reshape(shape))}
                    for lv, (shape, bits) in v]
        elif k in ("target", "rect") and v is not None:
            p[k] = list(v)
        else:
            p[k] = v
    return {"id": ev.id, "kind": ev.kind, "start": ev.start, "level": ev.level, "x": ev.x, "y": ev.y,
            "params": p}


def to_dict(project):
    lay = project.layout
    d = {
        "mode": lay.mode,
        "levels": [{"name": lv.name, "height": lv.height, "walls": pack(lv.walls)} for lv in lay.levels],
        "doors": [asdict(o) for o in lay.doors],
        "stairs": [asdict(o) for o in lay.stairs],
        "obstacles": [asdict(o) for o in lay.obstacles],
        "rooms": [asdict(o) for o in lay.rooms],
        "aisles": [asdict(o) for o in lay.aisles],
        "voms": [asdict(o) for o in lay.voms],
        "people": pack(np.asarray(lay.people, dtype=float).reshape(-1, 3)),
        "seats": pack(np.asarray(lay.seats, dtype=float).reshape(-1, 3)),
        "zones": [pack(z.astype(np.int8)) for z in lay.zones] if lay.zones is not None else None,
        "stadium": lay.stadium,
        "walk_speed": lay.walk_speed,
        "premove_min": lay.premove_min,
        "next_id": lay.next_id,
    }
    return {"format": FORMAT, "version": FORMAT_VERSION, "app": VERSION, "layout": d,
            "scenario": {"name": project.scenario_name, "events": [_event_dict(e) for e in project.events]},
            "stadium_settings": project.stadium_settings}


def save(path, project):
    """Write the project to path (via a temporary file, so a failed save never leaves a
    half-written file behind)."""
    text = json.dumps(to_dict(project), indent=1, allow_nan=False)
    folder = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".getout-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# ---------------------------------------------------------------- opening
class _Check:
    """Collects the first problem as a ProjectError with a plain message."""

    @staticmethod
    def num(value, lo, hi, what, unit="", whole=False):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ProjectError(f"{what} isn't a number.")
        if whole and value != int(value):
            raise ProjectError(f"{what} must be a whole number.")
        if not (lo - 1e-9 <= value <= hi + 1e-9):
            u = f" {unit}" if unit else ""
            raise ProjectError(f"{what} is {value:g}{u}, outside {lo:g}–{hi:g}{u}.")
        return value

    @staticmethod
    def choice(value, options, what):
        if value not in options:
            raise ProjectError(f"{what} is {value!r}, which isn't allowed.")
        return value


def _build(cls, d, what):
    try:
        return cls(**d)
    except TypeError as ex:
        raise ProjectError(f"The file is damaged: {what} has missing or unknown fields.") from ex


def load(path):
    """Read and check a project file. Returns a Project, or raises ProjectError."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError as ex:
        raise ProjectError("The file couldn't be found.") from ex
    except (UnicodeDecodeError, json.JSONDecodeError) as ex:
        raise ProjectError("This file couldn't be read: it isn't a GETOUT! project file, or it's damaged.") from ex
    except OSError as ex:
        raise ProjectError(f"The file couldn't be opened: {ex.strerror or ex}.") from ex
    return from_dict(data)


def from_dict(data):
    K = _Check
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ProjectError("This isn't a GETOUT! project file.")
    ver = data.get("version")
    if not isinstance(ver, int) or ver < 1:
        raise ProjectError("The file is damaged: its format version is missing.")
    if ver > FORMAT_VERSION:
        raise ProjectError(f"This file was saved by a newer version of GETOUT! (format {ver}); this app opens "
                           f"format {FORMAT_VERSION} files.")
    try:
        d = data["layout"]
        mode = K.choice(d["mode"], ("building", "stadium"), "The mode")
        lay = Layout(mode=mode)
        fmax = C.FLOOR_MAX_FT[mode]
        if not isinstance(d["levels"], list):
            raise ProjectError("The file is damaged: the levels couldn't be read.")
        K.num(len(d["levels"]), 1, C.LEVELS_MAX, "The number of levels", whole=True)
        for i, ld in enumerate(d["levels"]):
            walls = unpack(ld["walls"], f"Level {i + 1}'s walls")
            if walls.ndim != 2 or walls.dtype != bool:
                raise ProjectError(f"The file is damaged: Level {i + 1}'s walls couldn't be read.")
            h, w = walls.shape
            K.num(w, C.FLOOR_MIN_FT, fmax, f"Level {i + 1}'s floor width", "ft", whole=True)
            K.num(h, C.FLOOR_MIN_FT, fmax, f"Level {i + 1}'s floor depth", "ft", whole=True)
            K.num(ld["height"], *C.HEIGHT_RANGE_FT, f"Level {i + 1}'s floor-to-floor height", "ft")
            name = ld.get("name", "")
            if not isinstance(name, str) or len(name) > 30:
                raise ProjectError(f"Level {i + 1}'s name isn't valid.")
            lay.levels.append(Level(name, float(ld["height"]), walls))
        n_lv = len(lay.levels)
        lvl = lambda v, what: K.num(v, 0, n_lv - 1, what, whole=True)

        for od in d["doors"]:
            o = _build(Door, od, "a door")
            what = o.label or "A door"
            lvl(o.level, f"{what}'s level")
            K.choice(o.kind, ("exit", "interior"), f"{what}'s type")
            K.choice(o.orient, ("h", "v"), f"{what}'s direction")
            K.num(o.width, *(C.GATE_WIDTH_RANGE_FT if o.gate else C.DOOR_WIDTH_RANGE_FT), f"{what}'s clear width", "ft")
            K.num(o.flow, *C.FLOW_RANGE, f"{what}'s flow rate", "people/ft/min")
            lay.doors.append(o)
        for od in d["stairs"]:
            o = _build(Stair, od, "a stair")
            what = o.label or "A stair"
            lvl(o.upper, f"{what}'s level")
            K.choice(o.direction, ("N", "E", "S", "W"), f"{what}'s direction")
            K.num(o.width, *C.STAIR_WIDTH_RANGE_FT, f"{what}'s clear width", "ft")
            K.num(o.row, 0, len(C.SFPE_STAIRS) - 1, f"{what}'s stair table row", whole=True)
            if o.flow is not None:
                K.num(o.flow, *C.FLOW_RANGE, f"{what}'s flow rate", "people/ft/min")
            if o.speed is not None:
                K.num(o.speed, *C.STAIR_SPEED_RANGE_FPS, f"{what}'s speed", "ft/s")
            lay.stairs.append(o)
        for od in d["obstacles"]:
            o = _build(Obstacle, od, "an obstacle")
            K.choice(o.kind, C.OBSTACLES, "An obstacle's type")
            lvl(o.level, f"The {o.kind}'s level")
            K.num(o.w, *C.OBSTACLE_SIZE_RANGE_FT, f"The {o.kind}'s width", "ft", whole=True)
            K.num(o.d, *C.OBSTACLE_SIZE_RANGE_FT, f"The {o.kind}'s depth", "ft", whole=True)
            K.choice(o.rot, (0, 90, 180, 270), f"The {o.kind}'s rotation")
            lay.obstacles.append(o)
        for od in d["rooms"]:
            o = _build(RoomLabel, od, "a room label")
            lvl(o.level, "A room label's level")
            lay.rooms.append(o)
        for od in d.get("aisles", []):
            o = _build(Aisle, od, "an aisle")
            lvl(o.level, f"{o.label}'s level")
            K.choice(o.down, ("N", "E", "S", "W"), f"{o.label}'s direction")
            K.num(o.row, 0, len(C.SFPE_STAIRS) - 1, f"{o.label}'s stair table row", whole=True)
            if o.flow is not None:
                K.num(o.flow, *C.FLOW_RANGE, f"{o.label}'s flow rate", "people/ft/min")
            if o.speed is not None:
                K.num(o.speed, *C.STAIR_SPEED_RANGE_FPS, f"{o.label}'s speed", "ft/s")
            lay.aisles.append(o)
        for od in d.get("voms", []):
            o = _build(Vomitory, od, "a vomitory")
            lvl(o.level, f"{o.label}'s level")
            K.choice(o.orient, ("h", "v"), f"{o.label}'s direction")
            K.num(o.width, *C.VOM_WIDTH_RANGE_FT, f"{o.label}'s clear width", "ft")
            K.num(o.flow, *C.FLOW_RANGE, f"{o.label}'s flow rate", "people/ft/min")
            lay.voms.append(o)

        people = unpack(d["people"], "the people")
        seats = unpack(d["seats"], "the seats")
        for arr, what in ((people, "people"), (seats, "seats")):
            if arr.ndim != 2 or arr.shape[1] != 3:
                raise ProjectError(f"The file is damaged: the {what} couldn't be read.")
        K.num(len(people), 0, C.PEOPLE_MAX[mode], f"The number of people ({mode.title()} mode)", whole=True)
        for arr, what in ((people, "person"), (seats, "seat")):
            if len(arr):
                lv = arr[:, 0]
                if not np.all(np.isfinite(arr)) or (lv != np.round(lv)).any() or lv.min() < 0 or lv.max() >= n_lv:
                    raise ProjectError(f"A {what} is on a level that doesn't exist.")
                for i in range(n_lv):
                    on = arr[lv == i]
                    if len(on):
                        L = lay.levels[i]
                        if on[:, 1].min() < 0 or on[:, 2].min() < 0 or on[:, 1].max() >= L.width \
                                or on[:, 2].max() >= L.depth:
                            raise ProjectError(f"A {what} on Level {i + 1} is outside the floor.")
        lay.people = people
        lay.seats = seats
        if d.get("zones") is not None:
            zones = [unpack(z, f"Level {i + 1}'s stadium colors") for i, z in enumerate(d["zones"])]
            if len(zones) != n_lv or any(z.shape != lay.levels[i].walls.shape for i, z in enumerate(zones)):
                raise ProjectError("The file is damaged: the stadium colors don't match the levels.")
            lay.zones = zones
        st = d.get("stadium")
        if st is not None:
            if not isinstance(st, dict):
                raise ProjectError("The file is damaged: the stadium settings couldn't be read.")
            if st.get("colors") is not None:
                K.choice(st["colors"], C.COLOR_PACKAGES, "The color package")
            lay.stadium = st
        lay.walk_speed = float(K.num(d["walk_speed"], *C.WALK_SPEED_RANGE_FPS, "The walking speed", "ft/s"))
        lay.premove_min = float(K.num(d["premove_min"], *C.PREMOVE_RANGE_MIN, "The pre-movement time", "min"))
        ids = [o.id for o in lay.doors + lay.stairs + lay.obstacles + lay.aisles + lay.voms]
        lay.next_id = max([int(K.num(d["next_id"], 1, 10 ** 9, "The next id", whole=True))] + [i + 1 for i in ids])

        sc = data.get("scenario") or {}
        name = sc.get("name", "Scenario 1")
        if not isinstance(name, str) or not name.strip() or len(name) > 30:
            raise ProjectError("The scenario name isn't valid (1–30 characters).")
        evs = []
        raw_events = sc.get("events", [])
        if not isinstance(raw_events, list):
            raise ProjectError("The file is damaged: the scenario events couldn't be read.")
        K.num(len(raw_events), 0, C.EVENTS_MAX, "The number of scenario events", whole=True)
        for ed in raw_events:
            evs.append(_event(ed, lay, n_lv))
        settings = data.get("stadium_settings")
        if settings is not None and not isinstance(settings, dict):
            raise ProjectError("The file is damaged: the STADIUM box settings couldn't be read.")
        if settings:
            for key, (lo, hi, _d, whole, unit) in C.STADIUM_RANGES.items():
                if key in settings:
                    K.num(settings[key], lo, hi, f"The stadium setting '{key}'", unit, whole)
            if "shape" in settings:
                K.choice(settings["shape"], C.STADIUM_SHAPES, "The stadium shape")
    except ProjectError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as ex:
        raise ProjectError("The file is damaged: some of its contents are missing or in the wrong form.") from ex
    return Project(lay, name.strip(), evs, settings)


def _event(ed, lay, n_lv):
    K = _Check
    kind = K.choice(ed["kind"], C.EVENT_NAMES, "A scenario event's type")
    what = C.EVENT_NAMES[kind]
    lo, hi = C.ALARM_RANGE_MIN if kind == "alarm" else C.EVENT_START_RANGE_MIN
    start = K.num(ed["start"], lo, hi, f"{what}'s start time", "min")
    level = K.num(ed["level"], 0, n_lv - 1, f"{what}'s level", whole=True)
    x, y = ed.get("x"), ed.get("y")
    if x is not None:
        L = lay.levels[level]
        K.num(x, 0, L.width, f"{what}'s x position", "ft")
        K.num(y, 0, L.depth, f"{what}'s y position", "ft")
    p = dict(ed["params"])
    for key, (plo, phi, _d, unit) in C.EVENT_PARAMS.get(kind, {}).items():
        if key in p:
            K.num(p[key], plo, phi, f"{what}: {key}", "" if unit == "×" else unit)
    if "shelter" in p:
        sh = []
        for item in p["shelter"]:
            lv = int(K.num(item["level"], 0, n_lv - 1, "A shelter area's level", whole=True))
            m = unpack(item["mask"], "a shelter area")
            if m.shape != lay.levels[lv].walls.shape:
                raise ProjectError("The file is damaged: a shelter area doesn't match its level.")
            sh.append((lv, (m.shape, np.packbits(m))))
        p["shelter"] = sh
    if p.get("target") is not None:
        p["target"] = (K.choice(p["target"][0], ("door", "stair", "vom"), f"{what}'s element"), int(p["target"][1]))
    if p.get("rect") is not None:
        p["rect"] = tuple(int(v) for v in p["rect"])
    if "levels" in p:
        p["levels"] = [int(K.num(v, 0, n_lv - 1, f"{what}'s level", whole=True)) for v in p["levels"]]
    if kind == "smoke" and p.get("heavy") is not None:
        p["heavy"] = bool(p["heavy"])
    if p.get("scope") is not None:
        K.choice(p["scope"], ("venue", "level", "room"), f"{what}'s area")
    return Event(int(ed["id"]), kind, float(start), int(level), x, y, p)
