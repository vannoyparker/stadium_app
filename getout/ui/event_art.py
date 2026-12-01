"""Pixel visuals for emergency events, drawn into the Run map's image (spec Look and Feel):

  fire       animated pixel flames over the fire zone
  smoke      a drifting, see-through grey overlay
  threat     a red striped danger zone with a dashed buffer outline
  package    a yellow-and-black cordon tape line, and the package
  shelter    blue outline (severe weather)
  blocked    a red X over the element (blocked exit, damaged stairs)
  medical    a red-cross sprite on the obstruction
  power      the level goes dark (in light mode too); exit signs and path lights stay lit
Planned events (before a scenario runs) are drawn as they will be when they start.
"""

import math

import numpy as np
from PIL import Image, ImageDraw

from ..engine.scenario import geodesic, unpack_mask, zone_radius

FLAME = np.array([(120, 18, 10), (196, 34, 16), (236, 88, 22), (250, 146, 30), (255, 214, 72),
                  (250, 146, 30), (214, 56, 18)], dtype=np.uint8)
LAMP = (255, 214, 102)


def element_rect(lay, target, level):
    """Rect of a door, stair, or vomitory on this level (None if it isn't on it)."""
    kind, oid = target
    if kind == "door":
        for d in lay.doors:
            if d.id == oid and d.level == level:
                return d.rect()
    elif kind == "stair":
        for s in lay.stairs:
            if s.id == oid and level in lay.stair_levels(s):
                return lay.stair_rect(s)
    elif kind == "vom":
        for v in lay.voms:
            if v.id == oid and v.level == level:
                return v.tunnel_rect()
    return None


class EventArt:
    def __init__(self):
        self._geo = {}

    def zone(self, lay, ev, t_s, scn=None, events=()):
        """Cells of a fire/smoke zone at t_s (planned events: at their start). (level, mask) or None."""
        if scn is not None and ev.id in scn.dist:
            m = scn.zone(ev, t_s)
            return (scn.center[ev.id][0], m) if m is not None else None
        src = ev
        if ev.kind == "smoke" and ev.params.get("fire_id") is not None:
            src = next((e for e in events if e.id == ev.params["fire_id"]), ev)
        if src.x is None:
            return None
        r = zone_radius(ev, max(t_s, ev.start * 60))
        lv = src.level
        if lv >= len(lay.levels):
            return None
        key = (ev.id, lv, round(src.x, 2), round(src.y, 2), math.floor(r), id(lay.levels[lv].walls))
        m = self._geo.get(key)
        if m is None:
            open_ = ~lay.levels[lv].walls & ~lay.obstacle_mask(lv) | lay.door_mask(lv, open_only=True)
            m = geodesic(open_, src.x, src.y, r + 1) <= math.floor(r)
            if len(self._geo) > 40:
                self._geo.clear()
            self._geo[key] = m
        return lv, m

    def draw(self, img, lay, level, events, t_s, view, s, frame, scn=None, planned=False, selected=None):
        """Draw the events active at t_s (all of them when planned) onto img (the view's image)."""
        if not events:
            return img
        cx0, cy0, cx1, cy1 = view
        arr = np.array(img)
        H, W = arr.shape[:2]

        def active(ev):
            if planned:
                return True
            if ev.kind == "alarm":
                return False
            if t_s < ev.start * 60 - 1e-9:
                return False
            if ev.kind == "medical" and t_s >= (ev.start + ev.params["duration"]) * 60:
                return False
            return True

        def cells_to_px(mask):
            sub = mask[cy0:cy1, cx0:cx1]
            return np.repeat(np.repeat(sub, s, axis=0), s, axis=1)[:H, :W]

        evs = [e for e in events if active(e)]
        # power outage first: the whole level goes dark, path lights stay lit
        for e in evs:
            if e.kind == "power" and level in e.params.get("levels", []):
                lamp = (arr == np.array(LAMP, dtype=np.uint8)).all(axis=2)
                dark = (arr * (0.35 * e.params["mult"] + 0.1)).astype(np.uint8)
                dark[lamp] = LAMP
                arr = dark
                break
        yy, xx = np.indices((H, W))
        for e in evs:
            k = e.kind
            if k in ("fire", "smoke"):
                z = self.zone(lay, e, t_s, scn, events)
                if z is None or z[0] != level:
                    continue
                m = cells_to_px(z[1])
                if not m.any():
                    continue
                if k == "fire":
                    cell = max(1, s // 2)
                    idx = ((xx // cell) * 7 + (yy // cell) * 13 + frame * 3 + ((xx // cell) * (yy // cell)) % 5) % len(FLAME)
                    arr[m] = FLAME[idx[m]]
                else:
                    heavy = e.params.get("heavy")
                    drift = ((xx + frame * 2) // max(4, 3 * s) + (yy + frame) // max(4, 3 * s)) % 2
                    a = (0.62 if heavy else 0.45) + 0.1 * drift
                    grey = np.array([170, 172, 178], dtype=float)
                    sel = m
                    arr[sel] = (arr[sel] * (1 - a[sel, None]) + grey * a[sel, None]).astype(np.uint8)
            elif k == "threat" and e.level == level and e.x is not None:
                cx, cy = (e.x - cx0) * s, (e.y - cy0) * s
                r = e.params["radius"] * s
                d = np.hypot(xx + 0.5 - cx, yy + 0.5 - cy)
                inside = d <= r
                stripe = ((xx + yy) // max(3, s)) % 2 == 0
                red = np.array([214, 40, 40], dtype=float)
                arr[inside & stripe] = (214, 40, 40)
                sel = inside & ~stripe
                arr[sel] = (arr[sel] * 0.6 + red * 0.4).astype(np.uint8)
                rb = (e.params["radius"] + e.params["buffer"]) * s
                ring = (np.abs(d - rb) <= max(1, s / 3)) & ((np.arctan2(yy - cy, xx - cx) * rb / max(6, 3 * s)).astype(int) % 2 == 0)
                arr[ring] = (214, 40, 40)
            elif k == "package" and e.level == level and e.x is not None:
                cx, cy = (e.x - cx0) * s, (e.y - cy0) * s
                r = e.params["radius"] * s
                d = np.hypot(xx + 0.5 - cx, yy + 0.5 - cy)
                band = np.abs(d - r) <= max(1.5, s * 0.6)
                ang = np.arctan2(yy - cy, xx - cx)
                seg = ((ang + math.pi) * r / max(6, 2.5 * s)).astype(int) % 2
                arr[band & (seg == 0)] = (250, 210, 30)
                arr[band & (seg == 1)] = (20, 20, 20)
                b = max(2, s)
                x0, y0 = int(cx - b), int(cy - b)
                arr[max(0, y0):max(0, y0 + 2 * b), max(0, x0):max(0, x0 + 2 * b)] = (140, 96, 50)
            elif k == "weather":
                for lv, packed in e.params.get("shelter", []):
                    if lv != level:
                        continue
                    m = unpack_mask(packed)
                    pm = cells_to_px(m)
                    if not pm.any():
                        continue
                    blue = np.array([40, 110, 230], dtype=float)
                    arr[pm] = (arr[pm] * 0.85 + blue * 0.15).astype(np.uint8)
                    edge = pm & ~(np.roll(pm, 1, 0) & np.roll(pm, -1, 0) & np.roll(pm, 1, 1) & np.roll(pm, -1, 1))
                    t = max(1, s // 3)
                    for _ in range(t - 1):
                        edge = edge | (np.roll(edge, 1, 0) & pm) | (np.roll(edge, 1, 1) & pm)
                    arr[edge] = (40, 110, 230)
            elif k == "medical" and e.level == level and e.x is not None:
                sz = int(round(e.params["size"]))
                x0 = int(math.floor(e.x - sz / 2 + 0.5)) - cx0
                y0 = int(math.floor(e.y - sz / 2 + 0.5)) - cy0
                px0, py0, px1, py1 = x0 * s, y0 * s, (x0 + sz) * s, (y0 + sz) * s
                arr[max(0, py0):max(0, py1), max(0, px0):max(0, px1)] = (250, 250, 250)
                c = max(1, (px1 - px0) // 6)
                mx, my = (px0 + px1) // 2, (py0 + py1) // 2
                arr[max(0, my - c):max(0, my + c + 1), max(0, px0 + c):max(0, px1 - c)] = (210, 30, 30)
                arr[max(0, py0 + c):max(0, py1 - c), max(0, mx - c):max(0, mx + c + 1)] = (210, 30, 30)
            elif k == "structural" and not e.params.get("target") and e.level == level:
                x0, y0, x1, y1 = e.params["rect"]
                m = np.zeros(lay.levels[level].walls.shape, dtype=bool)
                m[max(0, y0):y1, max(0, x0):x1] = True
                pm = cells_to_px(m)
                hatch = ((xx - yy) // max(2, s // 2)) % 3 == 0
                arr[pm] = (80, 76, 72)
                arr[pm & hatch] = (200, 60, 40)
        out = Image.fromarray(arr, "RGB")
        dr = ImageDraw.Draw(out)
        for e in evs:
            tgt = e.params.get("target") if e.kind in ("blocked", "structural") else None
            if tgt:
                r = element_rect(lay, tgt, level)
                if r:
                    x0, y0 = (r[0] - cx0) * s, (r[1] - cy0) * s
                    x1, y1 = (r[2] - cx0) * s, (r[3] - cy0) * s
                    w = max(2, s // 2)
                    dr.line([(x0, y0), (x1, y1)], fill=(220, 30, 30), width=w)
                    dr.line([(x0, y1), (x1, y0)], fill=(220, 30, 30), width=w)
                    dr.rectangle((x0, y0, x1, y1), outline=(220, 30, 30), width=max(1, s // 4))
            if e.kind == "alarm" and e.level == level and e.x is not None and planned:
                cx, cy = (e.x - cx0) * s, (e.y - cy0) * s
                b = max(4, s)
                dr.rectangle((cx - b, cy - b, cx + b, cy + b), fill=(250, 200, 40), outline=(40, 30, 10))
                dr.line([(cx, cy - b * 0.6), (cx, cy + b * 0.2)], fill=(40, 30, 10), width=max(1, b // 4))
            if planned and selected is not None and e.id == selected:
                bb = self.bbox(lay, e, level)
                if bb:
                    x0, y0 = (bb[0] - cx0) * s - 3, (bb[1] - cy0) * s - 3
                    x1, y1 = (bb[2] - cx0) * s + 3, (bb[3] - cy0) * s + 3
                    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
                        dr.line([a, b], fill=(255, 255, 255), width=2)
                        dr.line([a, b], fill=(31, 47, 92), width=1)
        return out

    def bbox(self, lay, e, level):
        """Rough area (ft) of an event on this level, for selecting and highlighting it."""
        k, p = e.kind, e.params
        if k in ("blocked", "structural") and p.get("target"):
            return element_rect(lay, p["target"], level)
        if k == "structural":
            return p["rect"] if e.level == level else None
        if k == "weather":
            for lv, packed in p.get("shelter", []):
                if lv == level:
                    ys, xs = np.nonzero(unpack_mask(packed))
                    if len(xs):
                        return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
            return None
        if k == "power":
            return None
        if e.x is None or e.level != level:
            return None
        r = {"fire": p.get("r0", 3), "smoke": p.get("r0", 3), "threat": p.get("radius", 5) + p.get("buffer", 0),
             "package": p.get("radius", 5), "medical": p.get("size", 2) / 2}.get(k, 3)
        return e.x - r, e.y - r, e.x + r, e.y + r
