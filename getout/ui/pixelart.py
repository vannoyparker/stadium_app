"""Pixel font and pixel-art icons, drawn into Tk PhotoImages.

Both come from text files in getout/assets so no font has to be installed:
  - fonts/getout_pixel_5x7.txt : the 5 x 7 bitmap font
  - sprites/icons.txt          : the icons

Images are scaled by whole numbers only, so every pixel stays crisp.
Rendered images are cached, which also keeps Tk from garbage-collecting them.
"""

import tkinter as tk
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_FILE = ASSETS / "fonts" / "getout_pixel_5x7.txt"
ICON_FILE = ASSETS / "sprites" / "icons.txt"

GLYPH_HEIGHT = 7


def _read_sections(path):
    """Yield (directive_or_None, key, rows) from a [key] / @directive text file.

    Comments start with "# " (hash then space). A bare "#" is a glyph row, not a comment.
    """
    key, rows = None, []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("# "):
            continue
        if line.startswith("@"):
            if key is not None:
                yield None, key, rows
                key, rows = None, []
            yield line, None, None
        elif line.startswith("[") and line.endswith("]") and len(line) >= 3:
            if key is not None:
                yield None, key, rows
            key, rows = line[1:-1], []
        elif key is not None:
            rows.append(line)
    if key is not None:
        yield None, key, rows


def _mix(c1, c2, t):
    """Blend two #rrggbb colors: t=0 gives c1, t=1 gives c2."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class PixelArt:
    def __init__(self, root):
        self.root = root
        self.glyphs = {}
        self.colors = {}
        self.icons = {}
        self._cache = {}
        self._load_font()
        self._load_icons()

    # ---------- loading ----------
    def _load_font(self):
        for directive, key, rows in _read_sections(FONT_FILE):
            if directive or not rows:
                continue
            ch = " " if key == "space" else key
            self.glyphs[ch] = rows[:GLYPH_HEIGHT]

    def _load_icons(self):
        for directive, key, rows in _read_sections(ICON_FILE):
            if directive:
                parts = directive.split()
                if parts[0] == "@color" and len(parts) == 3:
                    self.colors[parts[1]] = parts[2]
                elif parts[0] == "@mirror" and len(parts) == 3 and parts[2] in self.icons:
                    self.icons[parts[1]] = [r[::-1] for r in self.icons[parts[2]]]
            elif rows:
                self.icons[key] = rows

    # ---------- drawing helpers ----------
    @staticmethod
    def _put_runs(img, grid_rows, color_of, scale, ox=0, oy=0):
        """Draw a grid of palette letters, merging horizontal runs to save calls."""
        for y, row in enumerate(grid_rows):
            x = 0
            n = len(row)
            while x < n:
                ch = row[x]
                if ch == ".":
                    x += 1
                    continue
                end = x
                while end < n and row[end] == ch:
                    end += 1
                color = color_of(ch, y)
                if color:
                    img.put(color, to=(ox + x * scale, oy + y * scale,
                                       ox + end * scale, oy + (y + 1) * scale))
                x = end

    def _glyph(self, ch):
        g = self.glyphs.get(ch) or self.glyphs.get(ch.upper())
        return g if g else self.glyphs["?"]

    def text_size(self, text, scale=2):
        if not text:
            return 0, GLYPH_HEIGHT * scale
        w = sum(len(self._glyph(c)[0]) + 1 for c in text) - 1
        return w * scale, GLYPH_HEIGHT * scale

    def text(self, text, color, scale=2, shadow=None, row_colors=None):
        """Render text in the pixel font. row_colors (7 colors) gives a top-to-bottom gradient."""
        key = ("t", text, color, scale, shadow, tuple(row_colors) if row_colors else None)
        if key in self._cache:
            return self._cache[key]
        w, h = self.text_size(text, scale)
        pad = scale if shadow else 0
        img = tk.PhotoImage(master=self.root, width=max(1, w + pad), height=h + pad)
        x = 0
        for c in text:
            rows = self._glyph(c)
            if shadow:
                self._put_runs(img, rows, lambda _c, _y: shadow, scale, x + scale, scale)
            if row_colors:
                self._put_runs(img, rows, lambda _c, y: row_colors[y], scale, x, 0)
            else:
                self._put_runs(img, rows, lambda _c, _y: color, scale, x, 0)
            x += (len(rows[0]) + 1) * scale
        self._cache[key] = img
        return img

    def icon(self, name, scale=2, fg="#000000", dim=None):
        """Render an icon. 'F' pixels use fg. dim=#color fades the icon toward that color."""
        key = ("i", name, scale, fg, dim)
        if key in self._cache:
            return self._cache[key]
        rows = self.icons[name]
        w = max(len(r) for r in rows)
        img = tk.PhotoImage(master=self.root, width=w * scale, height=len(rows) * scale)

        def color_of(ch, _y):
            c = fg if ch == "F" else self.colors.get(ch)
            if c and dim:
                c = _mix(c, dim, 0.6)
            return c

        self._put_runs(img, rows, color_of, scale)
        self._cache[key] = img
        return img

    def compose(self, images, gap=6, key=None):
        """Place images side by side, centered vertically, into one image."""
        images = [i for i in images if i is not None]
        if len(images) == 1:
            return images[0]
        if key is not None and ("c", key) in self._cache:
            return self._cache[("c", key)]
        w = sum(i.width() for i in images) + gap * (len(images) - 1)
        h = max(i.height() for i in images)
        out = tk.PhotoImage(master=self.root, width=w, height=h)
        x = 0
        for i in images:
            out.tk.call(out, "copy", i, "-to", x, (h - i.height()) // 2)
            x += i.width() + gap
        if key is not None:
            self._cache[("c", key)] = out
        return out


mix = _mix
