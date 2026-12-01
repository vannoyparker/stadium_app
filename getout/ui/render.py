"""Draws one level of the floor plan into a Pillow image, for the visible area only.

Cells become s x s pixel blocks (s = whole pixels per foot, so pixel art stays
crisp). Walls get a light top/left and dark bottom/right edge; every obstacle,
door, stair, and person has its own shaded sprite.

Stadium mode: the field is drawn plain (no markings); the color package recolors
the seats, concourse floors, railings, and trim (never the wait-time colors).
At night, four floodlight towers light the bowl and path lights line the aisles
and concourses.
"""

import math

import numpy as np
from PIL import Image, ImageDraw

from ..engine.constants import SFPE_STAIRS
from ..engine.layout import group_dots
from ..engine.speed import DOTS_MAX, group_size
from ..engine import stadium as SZ
from .theme import STATUS

SHIRTS = ["#2F6FDE", "#C0392B", "#2E9E58", "#E67E22", "#8E44AD", "#16A085", "#7F8C8D", "#D4AC0D"]
SKIN = ["#F2C29B", "#D9A27A", "#A86F4C", "#7A4A2E", "#F5D3B5"]

# obstacle name -> (pattern, fill, accent)
STYLE = {
    "Column": ("column", "#9AA0A6", "#5F6368"),
    "Stair core / shaft": ("hatch", "#8C8378", "#5A5148"),
    "Planter": ("planter", "#7A5230", "#3E8E41"),
    "Bench": ("slats", "#B07A44", "#7A5230"),
    "Vending machine": ("machine", "#C0392B", "#F5EEDC"),
    "Water fountain": ("fountain", "#B8C4CC", "#2F6FDE"),
    "Trash can": ("round", "#6E7378", "#3C4043"),
    "Student desk": ("desk", "#C8955C", "#8A5A2B"),
    "Table": ("desk", "#B07A44", "#7A5230"),
    "Chair row": ("seats", "#3B6FB5", "#1C3F8C"),
    "Teacher desk": ("desk", "#8A5A2B", "#5A3A1B"),
    "Podium": ("desk", "#6B4423", "#3E2612"),
    "Lab bench": ("desk", "#E8E4DA", "#4D4B47"),
    "Cabinet": ("box", "#9AA0A6", "#5F6368"),
    "Workstation / cubicle": ("cubicle", "#7D8C9A", "#C8955C"),
    "Partition": ("solid", "#7D8C9A", "#4A5560"),
    "Conference table": ("desk", "#6B4423", "#3E2612"),
    "Filing cabinet": ("drawers", "#9AA0A6", "#5F6368"),
    "Copier": ("machine", "#D9D6CF", "#4D4B47"),
    "Reception desk": ("desk", "#B07A44", "#7A5230"),
    "Fixed seat row": ("seats", "#2F6FDE", "#1C3F8C"),
    "Railing": ("rail", "#B8C4CC", "#5F6368"),
    "Concession stand": ("counter", "#E0B341", "#8E1B2B"),
    "Merchandise kiosk": ("grid", "#8E44AD", "#F5EEDC"),
    "Bar counter": ("counter", "#6B4423", "#E0B341"),
    "Turnstile bank": ("turnstile", "#9AA0A6", "#3C4043"),
    "Security screening lane": ("lane", "#4D4B47", "#E0B341"),
    "Barrier / stanchion line": ("stanchion", "#D4AC0D", "#3C4043"),
    "Camera platform": ("grid", "#3C4043", "#9AA0A6"),
    "Stage": ("stage", "#5A3A1B", "#8A5A2B"),
}


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def shade(h, f):
    """f > 0 lightens toward white, f < 0 darkens toward black."""
    c = rgb(h)
    if f >= 0:
        return tuple(round(v + (255 - v) * f) for v in c)
    return tuple(round(v * (1 + f)) for v in c)


def mix_rgb(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def stadium_colors(lay, p):
    """Colors for the stadium zones and seats (from the color package), or None."""
    pk = lay.stadium_colors()
    if pk is None:
        return None
    seat, trim = rgb(pk[0]), rgb(pk[1])
    night = p["night"]
    arena = (lay.stadium or {}).get("shape") == "arena"
    field = rgb("#C99A5B") if arena else rgb("#4C9A44")
    apron = rgb("#8E9096") if arena else rgb("#3B7F37")
    concrete = rgb("#3A3D44") if night else rgb("#D8D2C4")
    if night:
        field, apron = shade("#%02x%02x%02x" % field, -0.55), shade("#%02x%02x%02x" % apron, -0.55)
    return {
        "seat": seat, "seat_hi": mix_rgb(seat, (255, 255, 255), 0.25), "trim": trim,
        SZ.ZONE_FIELD: field, SZ.ZONE_APRON: apron,
        SZ.ZONE_RAIL: trim, SZ.ZONE_TRIM: mix_rgb(seat, (0, 0, 0), 0.45),
        SZ.ZONE_VOID: rgb(p["map_outside"]),
        SZ.ZONE_CROSS: concrete, SZ.ZONE_SEATING: mix_rgb(concrete, (0, 0, 0), 0.08),
        SZ.ZONE_AISLE: mix_rgb(concrete, (255, 255, 255), 0.10),
        SZ.ZONE_CONCOURSE: mix_rgb(concrete, seat, 0.14),
    }


def _stadium_base(lay, level, p, out, walls):
    """Recolor a level's cells by the stadium zones; at night add floodlights and path lights."""
    zones = lay.zones[level] if lay.zones and level < len(lay.zones) else None
    if zones is None or zones.shape != walls.shape:
        return
    col = stadium_colors(lay, p)
    open_z = (SZ.ZONE_CROSS, SZ.ZONE_SEATING, SZ.ZONE_AISLE, SZ.ZONE_CONCOURSE)
    wall_z = (SZ.ZONE_FIELD, SZ.ZONE_APRON, SZ.ZONE_RAIL, SZ.ZONE_TRIM, SZ.ZONE_VOID)
    for z in open_z:
        out[(zones == z) & ~walls] = col[z]
    for z in wall_z:
        out[(zones == z) & walls] = col[z]
    seats = np.zeros(walls.shape, dtype=bool)
    for o in lay.obstacles:
        if o.level == level and o.kind == "Fixed seat row":
            x0, y0, x1, y1 = o.rect()
            seats[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = True
    out[seats & ~walls] = col["seat"]
    # floodlight towers in the four corners of the bowl
    inner = np.isin(zones, (SZ.ZONE_FIELD, SZ.ZONE_APRON))
    if not inner.any():
        return
    ys, xs = np.nonzero(inner)
    ix0, ix1, iy0, iy1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    band = 0
    while iy0 - 2 - band >= 0 and zones[iy0 - 2 - band, ix0 + (ix1 - ix0) // 2] in (SZ.ZONE_CROSS, SZ.ZONE_SEATING,
                                                                                      SZ.ZONE_AISLE):
        band += 1
    off = max(3, band // 2 + 1)
    towers = [(ix0 - off, iy0 - off), (ix1 - 1 + off, iy0 - off), (ix0 - off, iy1 - 1 + off),
              (ix1 - 1 + off, iy1 - 1 + off)]
    h, w = walls.shape
    night = p["night"]
    if night:
        lit = inner | seats | np.isin(zones, (SZ.ZONE_SEATING, SZ.ZONE_AISLE, SZ.ZONE_CROSS, SZ.ZONE_RAIL))
        R = math.hypot(ix1 - ix0, iy1 - iy0) * 0.75      # each tower reaches past the middle
        yy, xx = np.indices((h, w))
        light = np.zeros((h, w))
        for tx, ty in towers:
            light += np.clip(1 - np.hypot(xx - tx, yy - ty) / R, 0, 1)
        light = np.clip(light, 0, 1) * 0.32
        warm = np.array([255, 244, 214], dtype=float)
        o = out.astype(float)
        out[lit] = (o[lit] * (1 - light[lit, None]) + warm * light[lit, None]).astype(np.uint8)
        # path lights: along each aisle every 3 ft, and along the concourse walls every 12 ft
        lamp = (255, 214, 102)
        for a in lay.aisles:
            if a.level != level:
                continue
            x0, y0, x1, y1 = a.rect()
            if a.down in ("N", "S"):
                cx = (x0 + x1) // 2
                for y in range(y0 + 1, y1 - 1, 3):
                    if 0 <= y < h and 0 <= cx < w and not walls[y, cx]:
                        out[y, cx] = lamp
            else:
                cy = (y0 + y1) // 2
                for x in range(x0 + 1, x1 - 1, 3):
                    if 0 <= cy < h and 0 <= x < w and not walls[cy, x]:
                        out[cy, x] = lamp
        conc = (zones == SZ.ZONE_CONCOURSE) & ~walls
        pad = np.pad(walls, 1, constant_values=True)
        edge = conc & (pad[:-2, 1:-1] | pad[2:, 1:-1] | pad[1:-1, :-2] | pad[1:-1, 2:])
        yy, xx = np.indices((h, w))
        out[edge & ((xx + yy) % 12 == 0)] = lamp
    yy, xx = np.indices((h, w))
    for tx, ty in towers:
        if not (3 <= tx < w - 3 and 3 <= ty < h - 3):
            continue
        if night:                                   # glow around the lamp head
            d = np.hypot(xx - tx, yy - ty)
            halo = (d < 9) & walls
            t = (0.55 * (1 - d[halo] / 9))[:, None]
            out[halo] = (out[halo] * (1 - t) + np.array([255, 240, 190]) * t).astype(np.uint8)
        out[ty - 2:ty + 3, tx - 2:tx + 3] = (62, 66, 74)                  # tower frame
        out[ty - 1:ty + 2, tx - 1:tx + 2] = (255, 250, 225) if night else (196, 200, 208)   # lamp bank
        out[ty, tx] = (255, 255, 255) if night else (150, 154, 162)


def base_rgb(lay, level, p):
    """Per-cell colors for a level: floor (5 ft checker), walls, obstacle cells."""
    lv = lay.levels[level]
    h, w = lv.walls.shape
    out = np.empty((h, w, 3), dtype=np.uint8)
    out[:] = rgb(p["map_floor"])
    yy, xx = np.indices((h, w))
    out[((yy // 5) + (xx // 5)) % 2 == 1] = rgb(p["map_floor2"])
    for o in lay.obstacles:
        if o.level == level:
            x0, y0, x1, y1 = o.rect()
            out[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = rgb(STYLE[o.kind][1])
    out[lv.walls] = rgb(p["wall"])
    if lay.zones:
        _stadium_base(lay, level, p, out, lv.walls)
    return out


def plain_walls(lay, level):
    """Wall cells drawn flat (the field, its apron, and empty space in a stadium), or None."""
    if not lay.zones or level >= len(lay.zones):
        return None
    return np.isin(lay.zones[level], (SZ.ZONE_FIELD, SZ.ZONE_APRON, SZ.ZONE_VOID))


def render_view(lay, level, p, s, view, highlight=None, show_people=True):
    """view = (cx0, cy0, cx1, cy1) visible cells. Returns a PIL image of that area."""
    cx0, cy0, cx1, cy1 = view
    lv = lay.levels[level]
    base = base_rgb(lay, level, p)
    sub = base[cy0:cy1, cx0:cx1].copy()
    if highlight is not None:
        hm = highlight[cy0:cy1, cx0:cx1]
        sub[hm] = (sub[hm] * 0.45 + np.array(rgb(STATUS["error"])) * 0.55).astype(np.uint8)
    h, w = sub.shape[:2]
    arr = np.repeat(np.repeat(sub, s, axis=0), s, axis=1)
    cells = arr.reshape(h, s, w, s, 3).transpose(0, 2, 1, 3, 4)   # (cy, cx, py, px, rgb)

    walls = lv.walls[cy0:cy1, cx0:cx1]
    obst = lay.obstacle_mask(level)[cy0:cy1, cx0:cx1]
    floor = ~walls & ~obst
    if s >= 4:
        ys = np.arange(cy0, cy1)[:, None] % 10 == 0
        xs = np.arange(cx0, cx1)[None, :] % 10 == 0
        minor, major = rgb(p["map_grid"]), rgb(p["map_grid_major"])
        cells[:, :, 0, :][floor & ~ys] = minor
        cells[:, :, :, 0][floor & ~xs] = minor
        cells[:, :, 0, :][floor & ys] = major
        cells[:, :, :, 0][floor & xs] = major
    if s >= 3:
        full = np.pad(lv.walls, 1, constant_values=False)
        win = full[cy0:cy1 + 2, cx0:cx1 + 2]
        up, down = ~win[:-2, 1:-1], ~win[2:, 1:-1]
        left, right = ~win[1:-1, :-2], ~win[1:-1, 2:]
        hi, lo = rgb(p["wall_hi"]), rgb(p["wall_lo"])
        bev = walls
        flat = plain_walls(lay, level)
        if flat is not None:
            bev = walls & ~flat[cy0:cy1, cx0:cx1]
        cells[:, :, 0, :][bev & up] = hi
        cells[:, :, :, 0][bev & left] = hi
        cells[:, :, s - 1, :][bev & down] = lo
        cells[:, :, :, s - 1][bev & right] = lo

    img = Image.fromarray(arr, "RGB")
    dr = ImageDraw.Draw(img)

    def px(x0, y0, x1, y1):
        return ((x0 - cx0) * s, (y0 - cy0) * s, (x1 - cx0) * s - 1, (y1 - cy0) * s - 1)

    visible = lambda r: r[0] < cx1 and r[2] > cx0 and r[1] < cy1 and r[3] > cy0
    col = stadium_colors(lay, p) if lay.stadium else None
    if s >= 3:
        for o in lay.obstacles:
            if o.level == level and visible(o.rect()):
                _draw_obstacle(dr, o, px(*o.rect()), s, col)
    if s >= 3:
        for a in lay.aisles:
            if a.level == level and visible(a.rect()):
                _draw_aisle(dr, a, px(*a.rect()), s, p)
    for v in lay.voms:
        if v.level == level and visible(v.tunnel_rect()):
            _draw_vom(dr, v, px, s, p)
    for st in lay.stairs_on(level):
        r = lay.stair_rect(st)
        if visible(r):
            _draw_stair(dr, lay, st, level, px(*r), s, p)
    for d in lay.doors:
        if d.level == level and visible(d.rect()):
            _draw_door(dr, lay, d, px(*d.rect()), s, p)
    if show_people:
        _draw_people(dr, lay, level, s, view)
    return img


# ---------------------------------------------------------------- obstacles
def _bevel(dr, r, fill, s):
    x0, y0, x1, y1 = r
    dr.rectangle(r, fill=rgb(fill))
    if s >= 4:
        dr.line([(x0, y1), (x0, y0), (x1, y0)], fill=shade(fill, 0.35))
        dr.line([(x0, y1), (x1, y1), (x1, y0)], fill=shade(fill, -0.4))


def _draw_obstacle(dr, o, r, s, col=None):
    pattern, fill, accent = STYLE[o.kind]
    if col is not None and o.kind == "Fixed seat row":
        fill = "#%02x%02x%02x" % col["seat"]
        accent = "#%02x%02x%02x" % mix_rgb(col["seat"], col["trim"], 0.6)
    x0, y0, x1, y1 = r
    w, h = x1 - x0 + 1, y1 - y0 + 1
    horiz = w >= h
    acc = rgb(accent)
    ins = max(1, s // 4)
    _bevel(dr, r, fill, s)
    if pattern == "column":
        dr.rectangle((x0 + ins, y0 + ins, x1 - ins, y1 - ins), outline=acc)
        dr.line([(x0, y0), (x1, y1)], fill=acc)
        dr.line([(x0, y1), (x1, y0)], fill=acc)
    elif pattern == "hatch":
        step = max(3, s // 2)
        for k in range(-h, w, step):
            dr.line([(x0 + k, y1), (x0 + k + h, y0)], fill=acc)
        dr.rectangle(r, outline=acc)
    elif pattern == "planter":
        dr.ellipse((x0 + ins, y0 + ins, x1 - ins, y1 - ins), fill=acc, outline=shade(accent, -0.4))
        if s >= 6:
            for fx, fy in ((0.35, 0.35), (0.6, 0.45), (0.45, 0.65)):
                cx, cy = x0 + w * fx, y0 + h * fy
                dr.rectangle((cx - 1, cy - 1, cx + 1, cy + 1), fill=shade(accent, 0.35))
    elif pattern == "slats":
        n = max(2, (h if horiz else w) // max(2, s // 2))
        for k in range(1, n):
            if horiz:
                y = y0 + k * h // n
                dr.line([(x0 + 1, y), (x1 - 1, y)], fill=acc)
            else:
                x = x0 + k * w // n
                dr.line([(x, y0 + 1), (x, y1 - 1)], fill=acc)
    elif pattern == "machine":
        if horiz:
            dr.rectangle((x0 + ins, y1 - max(2, h // 3), x1 - ins, y1 - ins), fill=acc)
        else:
            dr.rectangle((x1 - max(2, w // 3), y0 + ins, x1 - ins, y1 - ins), fill=acc)
    elif pattern in ("fountain", "round"):
        dr.ellipse((x0 + ins, y0 + ins, x1 - ins, y1 - ins), fill=acc if pattern == "fountain" else rgb(fill),
                   outline=shade(accent, -0.3))
        if pattern == "round":
            dr.ellipse((x0 + 2 * ins, y0 + 2 * ins, x1 - 2 * ins, y1 - 2 * ins), outline=acc)
    elif pattern == "desk":
        if horiz:
            dr.rectangle((x0 + 1, y1 - max(1, h // 4), x1 - 1, y1 - 1), fill=acc)
        else:
            dr.rectangle((x1 - max(1, w // 4), y0 + 1, x1 - 1, y1 - 1), fill=acc)
        dr.rectangle((x0 + ins, y0 + ins, x1 - ins, y1 - ins), outline=shade(fill, 0.2))
    elif pattern == "seats":
        seat = max(2, int(1.67 * s))
        length = w if horiz else h
        for k in range(0, length - 1, seat):
            if horiz:
                dr.rectangle((x0 + k + 1, y0 + 1, x0 + k + seat - 2, y1 - 1), fill=shade(fill, 0.15),
                             outline=acc)
            else:
                dr.rectangle((x0 + 1, y0 + k + 1, x1 - 1, y0 + k + seat - 2), fill=shade(fill, 0.15),
                             outline=acc)
        if horiz:
            dr.line([(x0, y0), (x1, y0)], fill=acc, width=max(1, s // 5))
        else:
            dr.line([(x0, y0), (x0, y1)], fill=acc, width=max(1, s // 5))
    elif pattern == "box":
        dr.rectangle((x0 + ins, y0 + ins, x1 - ins, y1 - ins), outline=acc)
    elif pattern == "cubicle":
        t = max(1, s // 4)
        dr.rectangle((x0, y0, x1, y0 + t), fill=acc)
        dr.rectangle((x0, y0, x0 + t, y1), fill=acc)
        dr.rectangle((x1 - t, y0, x1, y1), fill=acc)
        dr.rectangle((x0 + t, y0 + t, x0 + t + max(2, w // 3), y1 - 2 * t), fill=rgb("#C8955C"))
    elif pattern == "drawers":
        n = max(2, h // max(2, s // 2))
        for k in range(1, n):
            y = y0 + k * h // n
            dr.line([(x0 + 1, y), (x1 - 1, y)], fill=acc)
            dr.point((x0 + w // 2, y - max(1, h // n // 2)), fill=acc)
    elif pattern == "rail":
        if horiz:
            dr.line([(x0, y0 + h // 2), (x1, y0 + h // 2)], fill=acc, width=max(1, s // 4))
        else:
            dr.line([(x0 + w // 2, y0), (x0 + w // 2, y1)], fill=acc, width=max(1, s // 4))
    elif pattern == "counter":
        if horiz:
            dr.rectangle((x0 + 1, y1 - max(2, h // 3), x1 - 1, y1 - 1), fill=acc)
        else:
            dr.rectangle((x1 - max(2, w // 3), y0 + 1, x1 - 1, y1 - 1), fill=acc)
    elif pattern == "grid":
        step = max(3, s * 2)
        for k in range(step, w, step):
            dr.line([(x0 + k, y0 + 1), (x0 + k, y1 - 1)], fill=acc)
        for k in range(step, h, step):
            dr.line([(x0 + 1, y0 + k), (x1 - 1, y0 + k)], fill=acc)
    elif pattern == "turnstile":
        n = max(2, (w if horiz else h) // max(4, 2 * s))
        for k in range(n):
            if horiz:
                cx, cy = x0 + (k + 0.5) * w / n, y0 + h / 2
            else:
                cx, cy = x0 + w / 2, y0 + (k + 0.5) * h / n
            rad = max(1, min(w, h) // 3)
            dr.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=acc)
    elif pattern == "lane":
        step = max(3, s // 2)
        if horiz:
            for k in range(x0 + step, x1, step):
                dr.line([(k, y0 + ins), (k, y1 - ins)], fill=acc)
        else:
            for k in range(y0 + step, y1, step):
                dr.line([(x0 + ins, k), (x1 - ins, k)], fill=acc)
    elif pattern == "stanchion":
        if horiz:
            dr.line([(x0, y0 + h // 2), (x1, y0 + h // 2)], fill=rgb("#B03A2E"), width=max(1, s // 5))
            pts = [(x, y0 + h // 2) for x in range(x0, x1 + 1, max(3, 3 * s))]
        else:
            dr.line([(x0 + w // 2, y0), (x0 + w // 2, y1)], fill=rgb("#B03A2E"), width=max(1, s // 5))
            pts = [(x0 + w // 2, y) for y in range(y0, y1 + 1, max(3, 3 * s))]
        rad = max(1, s // 3)
        for cx, cy in pts:
            dr.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=acc)
    elif pattern == "stage":
        step = max(3, s)
        for k in range(y0 + step, y1, step):
            dr.line([(x0 + 1, k), (x1 - 1, k)], fill=acc)
        dr.rectangle(r, outline=shade(fill, -0.5))
    if s >= 6:
        dr.rectangle(r, outline=shade(fill, -0.55))


# ---------------------------------------------------------------- stadium aisles and vomitories
def _draw_aisle(dr, a, r, s, p):
    """Aisle stairs: a tread line at every step (each seating row is split into equal steps)."""
    x0, y0, x1, y1 = r
    edge = (30, 32, 37) if p["night"] else (120, 113, 100)
    step = a.tread / 12 * s
    if step < 2:
        step *= math.ceil(2 / max(step, 0.1))
    if a.down in ("N", "S"):
        q = y0 + step
        while q < y1:
            dr.line([(x0, q), (x1, q)], fill=edge)
            q += step
        dr.line([(x0, y0), (x0, y1)], fill=edge)
        dr.line([(x1, y0), (x1, y1)], fill=edge)
    else:
        q = x0 + step
        while q < x1:
            dr.line([(q, y0), (q, y1)], fill=edge)
            q += step
        dr.line([(x0, y0), (x1, y0)], fill=edge)
        dr.line([(x0, y1), (x1, y1)], fill=edge)


def _draw_vom(dr, v, px, s, p):
    """Vomitory: a dark mouth, a dashed tunnel outline under the seats, and the concourse opening."""
    dark = (24, 24, 28)
    mx = px(*v.rect())
    ox = px(*v.out_rect())
    dr.rectangle(mx, fill=dark)
    dr.rectangle(ox, fill=(60, 62, 70))
    if s >= 2:
        tx0, ty0, tx1, ty1 = px(*v.tunnel_rect())
        dash = max(2, s)
        col = (235, 235, 225) if p["night"] else (40, 40, 46)
        if v.orient == "h":
            for x in (tx0, tx1):
                y = ty0
                while y < ty1:
                    dr.line([(x, y), (x, min(ty1, y + dash))], fill=col)
                    y += 2 * dash
        else:
            for y in (ty0, ty1):
                x = tx0
                while x < tx1:
                    dr.line([(x, y), (min(tx1, x + dash), y)], fill=col)
                    x += 2 * dash
    if s >= 4:
        # a small arrow in the mouth pointing into the tunnel
        cx, cy = (mx[0] + mx[2]) / 2, (mx[1] + mx[3]) / 2
        ux, uy = np.sign((ox[0] + ox[2]) / 2 - cx), np.sign((ox[1] + ox[3]) / 2 - cy)
        a = max(2, s // 2)
        dr.polygon([(cx + ux * a, cy + uy * a), (cx - uy * a - ux * a, cy + ux * a - uy * a),
                    (cx + uy * a - ux * a, cy - ux * a - uy * a)], fill=(240, 240, 230))


# ---------------------------------------------------------------- stairs
def _draw_stair(dr, lay, st, level, r, s, p):
    x0, y0, x1, y1 = r
    night = p["night"]
    tread_fill = "#4A4D55" if night else "#CFC9BC"
    edge = "#1E2024" if night else "#6E675C"
    dr.rectangle(r, fill=rgb(tread_fill), outline=rgb(edge))
    geo = lay.stair_geometry(st)
    row = SFPE_STAIRS[st.row]
    t_px = row["tread"] / 12 * s
    vertical = st.direction in ("N", "S")
    length_px = (y1 - y0 + 1) if vertical else (x1 - x0 + 1)
    # intermediate landings split the flight into equal runs
    nl = geo["landings"]
    land_px = 4 * s
    flight_px = (length_px - nl * land_px) / (nl + 1)
    pos = 0.0
    segments = []
    for k in range(nl + 1):
        segments.append(("flight", pos, pos + flight_px))
        pos += flight_px
        if k < nl:
            segments.append(("landing", pos, pos + land_px))
            pos += land_px
    step = t_px if t_px >= 3 else t_px * math.ceil(3 / max(t_px, 0.1))
    reverse = st.direction in ("N", "W")
    for kind, a, b in segments:
        if reverse:
            a, b = length_px - b, length_px - a
        if kind == "landing":
            if vertical:
                dr.rectangle((x0 + 1, y0 + a, x1 - 1, y0 + b), fill=shade(tread_fill, 0.15))
            else:
                dr.rectangle((x0 + a, y0 + 1, x0 + b, y1 - 1), fill=shade(tread_fill, 0.15))
            continue
        q = a + step
        while q < b - 1:
            if vertical:
                dr.line([(x0 + 1, y0 + q), (x1 - 1, y0 + q)], fill=rgb(edge))
            else:
                dr.line([(x0 + q, y0 + 1), (x0 + q, y1 - 1)], fill=rgb(edge))
            q += step
    # top landing on the upper level, bottom landing on the lower level
    band = max(2, s)
    is_top = level == st.upper
    start_end = (not reverse) == is_top     # where the band goes: start of travel or end
    hi = shade(tread_fill, 0.3) if not night else shade(tread_fill, 0.2)
    if vertical:
        yb = (y0, y0 + band) if start_end else (y1 - band, y1)
        dr.rectangle((x0 + 1, yb[0], x1 - 1, yb[1]), fill=hi)
    else:
        xb = (x0, x0 + band) if start_end else (x1 - band, x1)
        dr.rectangle((xb[0], y0 + 1, xb[1], y1 - 1), fill=hi)
    # arrow pointing down the stairs
    if s >= 4:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        a = min(x1 - x0, y1 - y0) * 0.35
        L = (length_px * 0.3)
        dirs = {"S": (0, 1), "N": (0, -1), "E": (1, 0), "W": (-1, 0)}
        ux, uy = dirs[st.direction]
        tail = (cx - ux * L, cy - uy * L)
        tip = (cx + ux * L, cy + uy * L)
        col = rgb("#2E2A25") if not night else rgb("#E4E1DA")
        dr.line([tail, tip], fill=col, width=max(1, s // 5))
        px_, py_ = -uy, ux
        dr.polygon([tip, (tip[0] - ux * a + px_ * a * 0.6, tip[1] - uy * a + py_ * a * 0.6),
                    (tip[0] - ux * a - px_ * a * 0.6, tip[1] - uy * a - py_ * a * 0.6)], fill=col)


# ---------------------------------------------------------------- doors
def _draw_door(dr, lay, d, r, s, p):
    x0, y0, x1, y1 = r
    lv = lay.levels[d.level]
    floor = rgb(p["map_floor"])
    exitc = rgb(p["exit"])
    dr.rectangle(r, fill=floor)
    if d.kind == "exit":
        dr.rectangle(r, fill=tuple(round(a * 0.55 + b * 0.45) for a, b in zip(floor, exitc)))
    jamb = rgb(p["wall_lo"])
    t = max(1, s // 4)
    if d.orient == "h":
        dr.rectangle((x0, y0, x0 + t - 1, y1), fill=jamb)
        dr.rectangle((x1 - t + 1, y0, x1, y1), fill=jamb)
        mid = (y0 + y1) / 2
        if d.kind == "exit":
            dr.line([(x0 + t, mid), (x1 - t, mid)], fill=exitc, width=max(1, s // 4))
        else:
            dr.line([(x0 + t, mid), (x0 + t + (x1 - x0) * 0.5, mid)], fill=rgb("#8A5A2B"), width=max(1, s // 4))
            if s >= 6:
                rad = (x1 - x0) * 0.5
                dr.arc((x0 + t - rad, mid - rad, x0 + t + rad, mid + rad), 0, 90, fill=rgb(p["wall_hi"]))
    else:
        dr.rectangle((x0, y0, x1, y0 + t - 1), fill=jamb)
        dr.rectangle((x0, y1 - t + 1, x1, y1), fill=jamb)
        mid = (x0 + x1) / 2
        if d.kind == "exit":
            dr.line([(mid, y0 + t), (mid, y1 - t)], fill=exitc, width=max(1, s // 4))
        else:
            dr.line([(mid, y0 + t), (mid, y0 + t + (y1 - y0) * 0.5)], fill=rgb("#8A5A2B"), width=max(1, s // 4))
            if s >= 6:
                rad = (y1 - y0) * 0.5
                dr.arc((mid - rad, y0 + t - rad, mid + rad, y0 + t + rad), 0, 90, fill=rgb(p["wall_hi"]))
    if d.blocked:
        red = rgb(STATUS["error"])
        wdt = max(1, s // 4)
        dr.line([(x0, y0), (x1, y1)], fill=red, width=wdt)
        dr.line([(x0, y1), (x1, y0)], fill=red, width=wdt)
        dr.rectangle(r, outline=red)


# ---------------------------------------------------------------- people
def _draw_people(dr, lay, level, s, view):
    cx0, cy0, cx1, cy1 = view
    p = lay.people
    if not len(p):
        return
    if len(p) > DOTS_MAX:          # grouped dots: each dot stands for g people
        p, _w = group_dots(p, group_size(len(p)))
    idx = np.flatnonzero((p[:, 0] == level) & (p[:, 1] >= cx0 - 1) & (p[:, 1] < cx1 + 1)
                         & (p[:, 2] >= cy0 - 1) & (p[:, 2] < cy1 + 1))
    if not len(idx):
        return
    body = max(2, round(s * 0.75))
    head = max(1, body // 2 + (1 if s >= 10 else 0))
    outline = (27, 27, 31) if s >= 9 else None
    shirts = [rgb(c) for c in SHIRTS]
    skins = [rgb(c) for c in SKIN]
    if s < 4:
        for i in idx.tolist():
            x = (p[i, 1] - cx0) * s
            y = (p[i, 2] - cy0) * s
            dr.rectangle((x - 1, y - 1, x + max(0, s // 2), y + max(0, s // 2)), fill=shirts[i % 8])
        return
    for i in idx.tolist():
        x = (p[i, 1] - cx0) * s
        y = (p[i, 2] - cy0) * s
        bx0 = round(x - body / 2)
        by0 = round(y - body / 2 + head / 2)
        dr.rectangle((bx0, by0, bx0 + body - 1, by0 + body - 1), fill=shirts[i % 8], outline=outline)
        hx0 = round(x - head / 2)
        dr.rectangle((hx0, by0 - head, hx0 + head - 1, by0 - 1), fill=skins[(i * 7) % 5], outline=outline)
