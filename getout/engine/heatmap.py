"""Heat map recording and crush risk (spec.md, Calculations 11; Feature 1).

Every 1 s of simulated time: crowd density in each 5 x 5 ft patch of every level
(people in the patch / 25 sq ft), plus each patch's peak. Frames are stored
compressed (zlib, 0.01 people/sq ft steps), so even long stadium runs stay small.

Crush-risk hotspot: a patch at or above 0.35 people/sq ft for 10 s or longer.
Touching hotspot patches are reported together, with their level, location, how
long the longest stretch lasted, and when it started.

Grouped dots (more than 5,000 people) carry several people each, so a single dot
would read as a dense patch on its own. With g people per dot, each patch's
density is averaged over the k x k patches around it (k = ceil(sqrt(g)), odd), the
same scaling the simulation uses for walking speed. With one person per dot (every
Building-mode run) it is exactly people / 25 sq ft.
"""

import math
import zlib

import numpy as np

from . import constants as C
from .layout import label_regions

SCALE = 100                     # stored as 0.01 people/sq ft steps (uint8, up to 2.55)


class HeatMap:
    def __init__(self, shapes, g=1):
        P = C.HEAT_PATCH_FT
        self.patch = P
        self.g = g
        self.k = 1 if g <= 1 else (lambda k: k if k % 2 else k + 1)(math.ceil(math.sqrt(g)))
        self.shapes = [(-(-h // P), -(-w // P)) for h, w in shapes]
        self.times = []                                  # seconds
        self.frames = []                                 # per time: list of compressed bytes, one per level
        self.peak = [np.zeros(s, dtype=np.float32) for s in self.shapes]
        self.run = [np.zeros(s, dtype=np.int32) for s in self.shapes]       # current seconds at >= 0.35
        self.best = [np.zeros(s, dtype=np.int32) for s in self.shapes]      # longest stretch, seconds
        self.first = [np.full(s, -1.0) for s in self.shapes]                # when that stretch began

    def _density(self, lv, xs, ys, w):
        hb, wb = self.shapes[lv]
        P = self.patch
        px = np.clip(np.floor(xs / P).astype(int), 0, wb - 1)
        py = np.clip(np.floor(ys / P).astype(int), 0, hb - 1)
        grid = np.bincount(py * wb + px, weights=w, minlength=hb * wb).reshape(hb, wb)
        k = self.k
        if k > 1:
            r = k // 2
            g = np.pad(grid, ((r + 1, r), (r + 1, r)))
            cs = g.cumsum(0).cumsum(1)
            grid = (cs[k:, k:] - cs[:-k, k:] - cs[k:, :-k] + cs[:-k, :-k]) / (k * k)
        return grid / (P * P)

    def record(self, t, lvl, xs, ys, w):
        """Record one frame. lvl, xs, ys, w: level, position, and people of each dot still inside."""
        frame = []
        for lv in range(len(self.shapes)):
            on = lvl == lv
            d = self._density(lv, xs[on], ys[on], w[on]) if on.any() else np.zeros(self.shapes[lv])
            np.maximum(self.peak[lv], d, out=self.peak[lv])
            hot = d >= C.CRUSH_DENSITY - 1e-9
            starting = hot & (self.run[lv] == 0)
            self.run[lv] = np.where(hot, self.run[lv] + 1, 0)
            longer = self.run[lv] > self.best[lv]
            begin = t - (self.run[lv] - 1)
            self.first[lv] = np.where(longer, begin, self.first[lv])
            self.best[lv] = np.where(longer, self.run[lv], self.best[lv])
            q = np.clip(np.round(d * SCALE), 0, 255).astype(np.uint8)
            frame.append(zlib.compress(q.tobytes(), 1))
            del starting
        self.times.append(t)
        self.frames.append(frame)

    def frame(self, i, lv):
        """Density (people/sq ft) per patch at recorded frame i on level lv."""
        raw = zlib.decompress(self.frames[i][lv])
        return np.frombuffer(raw, dtype=np.uint8).reshape(self.shapes[lv]).astype(np.float32) / SCALE

    def index_at(self, t):
        if not self.times:
            return 0
        return int(min(len(self.times) - 1, max(0, np.searchsorted(self.times, t + 1e-9, side="right") - 1)))

    def hotspots(self):
        """Crush-risk hotspots: touching patches that stayed at or above 0.35 people/sq ft
        for 10 s or longer. Each: level, rect in ft, longest stretch (s), start (s), peak."""
        out = []
        P = self.patch
        for lv in range(len(self.shapes)):
            mask = self.best[lv] >= C.CRUSH_SECONDS
            if not mask.any():
                continue
            lab, n = label_regions(mask)
            for rid in range(n):
                m = lab == rid
                ys, xs = np.nonzero(m)
                out.append({
                    "level": lv,
                    "rect": (int(xs.min()) * P, int(ys.min()) * P, (int(xs.max()) + 1) * P, (int(ys.max()) + 1) * P),
                    "duration_s": int(self.best[lv][m].max()),
                    "start_s": float(self.first[lv][m][self.best[lv][m] == self.best[lv][m].max()].min()),
                    "peak": float(self.peak[lv][m].max()),
                    "patches": int(m.sum()),
                })
        out.sort(key=lambda h: (-h["duration_s"], h["level"]))
        return out


def los_index(d):
    """Fruin level of service A-F (0-5) from density in people/sq ft."""
    return np.searchsorted([0.03, 0.04, 0.07, 0.10, 0.20], d, side="right")
