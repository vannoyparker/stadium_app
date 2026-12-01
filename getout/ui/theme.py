"""Colors, fonts, and live light/dark switching.

Widgets register which palette color each option uses, e.g.
    theme.style(label, bg="panel", fg="text")
and switching modes re-applies every registered widget at once.
Canvases and pixel-font images register a redraw callback with theme.listen().
"""

import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

PALETTES = {
    "light": {
        "base": "#F5EEDC",        # cream base
        "panel": "#E7DDC4",       # darker cream panels
        "panel_hi": "#FFFBF0",
        "panel_lo": "#A79B80",
        "outline": "#4A4136",
        "text": "#3A342E",        # dark brown-grey text
        "text_dim": "#9C927E",
        "field": "#FFFDF7",
        "field_text": "#2E2925",
        "toggle_on": "#F7F1E2",
        "title_bg": "#1F2F5C",    # navy title bars
        "title_text": "#F5EEDC",
        "select_bg": "#1F2F5C",
        "select_text": "#F5EEDC",
        "accent": "#B8860B",
        "map_outside": "#D6CBB0",
        "map_floor": "#F1E8D2",
        "map_floor2": "#EBE0C6",
        "map_grid": "#E0D4B8",
        "map_grid_major": "#CDBE9A",
        "wall": "#5A4E42",
        "wall_hi": "#8A7B69",
        "wall_lo": "#2F2822",
        "exit": "#2E9E58",
        "exit_text": "#FFFFFF",
        "night": False,
    },
    "dark": {
        "base": "#1B1C1F",
        "panel": "#2A2C30",
        "panel_hi": "#44474D",
        "panel_lo": "#0F1012",
        "outline": "#060708",
        "text": "#E4E1DA",
        "text_dim": "#6E6B66",
        "field": "#141518",
        "field_text": "#E4E1DA",
        "toggle_on": "#373A40",
        "title_bg": "#26324F",
        "title_text": "#E4E1DA",
        "select_bg": "#3A4D78",
        "select_text": "#FFFFFF",
        "accent": "#E0B341",
        "map_outside": "#0E0F12",
        "map_floor": "#2B2E36",
        "map_floor2": "#282B32",
        "map_grid": "#31343C",
        "map_grid_major": "#3B3F49",
        "wall": "#121317",
        "wall_hi": "#4A4F5C",
        "wall_lo": "#000000",
        "exit": "#39E07A",
        "exit_text": "#04160A",
        "night": True,
    },
}

# Same in both modes (colorblind-safe Okabe-Ito colors, always shown with a word or icon).
STATUS = {"PASS": "#009E73", "CHECK": "#E69F00", "FAIL": "#D55E00",
          "warning": "#E69F00", "error": "#D55E00"}

# Wait-time scale, "moving" to "long wait" (colorblind-safe Okabe-Ito order).
WAIT_COLORS = ["#56B4E9", "#009E73", "#F0E442", "#E69F00", "#D55E00"]
WAIT_LABELS = ["moving", "< 30 s", "30–60 s", "1–2 min", "> 2 min"]

# Fruin level of service A-F for the heat map (light-to-dark sequential).
LOS_COLORS = ["#F7F4B6", "#FDD98B", "#FBAE5E", "#F07D45", "#D44A3A", "#8E1B3A"]
LOS_LABELS = ["A  < 0.03", "B  0.03–0.04", "C  0.04–0.07", "D  0.07–0.10",
              "E  0.10–0.20", "F  > 0.20"]

# Up to 5 runs in the Compare chart (Okabe-Ito).
RUN_COLORS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9"]

# The data-recorder chart is always a dark grid, in both modes.
RECORDER = {"bg": "#0B1611", "grid": "#17311F", "grid_major": "#225033",
            "text": "#7FD39C", "total": "#F0E442", "level": "#56B4E9", "rec": "#FF3B30"}


def _pick_mono():
    families = set(tkfont.families())
    for name in ("Menlo", "Consolas", "SF Mono", "DejaVu Sans Mono", "Courier New"):
        if name in families:
            return name
    return "TkFixedFont"


class Theme:
    def __init__(self, root, mode="light"):
        self.root = root
        self.mode = mode
        self.p = PALETTES[mode]
        self._items = []
        self._listeners = []
        mono = _pick_mono()
        base = 11 if sys.platform == "darwin" else 9
        self.fonts = {
            "mono": tkfont.Font(root=root, family=mono, size=base),
            "mono_small": tkfont.Font(root=root, family=mono, size=base - 1),
            "mono_bold": tkfont.Font(root=root, family=mono, size=base, weight="bold"),
            "mono_big": tkfont.Font(root=root, family=mono, size=base + 5, weight="bold"),
            "boot": tkfont.Font(root=root, family=mono, size=base + 3),
        }
        self.style_ttk = ttk.Style(root)
        self.style_ttk.theme_use("clam")
        self._apply_ttk()

    def __getitem__(self, key):
        return self.p[key]

    # ---------- registration ----------
    def style(self, widget, **opts):
        """Color widget options from the palette now and after every mode switch."""
        self._items.append((widget, opts))
        self._apply_one(widget, opts)
        return widget

    def listen(self, fn):
        """Call fn() after every mode switch (for canvases and pixel images)."""
        self._listeners.append(fn)
        return fn

    def _apply_one(self, widget, opts):
        widget.configure(**{k: self.p[v] for k, v in opts.items()})

    # ---------- switching ----------
    def set_mode(self, mode):
        self.mode = mode
        self.p = PALETTES[mode]
        alive = []
        for widget, opts in self._items:
            try:
                if widget.winfo_exists():
                    self._apply_one(widget, opts)
                    alive.append((widget, opts))
            except tk.TclError:
                pass
        self._items = alive
        self._apply_ttk()
        keep = []
        for fn in self._listeners:
            try:
                if fn() is not False:
                    keep.append(fn)
            except tk.TclError:
                pass  # its widget is gone
        self._listeners = keep

    def toggle(self):
        self.set_mode("dark" if self.mode == "light" else "light")

    # ---------- ttk widgets (clam, recolored) ----------
    def _apply_ttk(self):
        p, s = self.p, self.style_ttk
        mono = self.fonts["mono"]
        s.configure(".", background=p["panel"], foreground=p["text"], font=mono,
                    bordercolor=p["outline"], darkcolor=p["panel_lo"], lightcolor=p["panel_hi"],
                    troughcolor=p["panel_lo"], fieldbackground=p["field"],
                    selectbackground=p["select_bg"], selectforeground=p["select_text"],
                    insertcolor=p["field_text"])
        s.configure("Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["field_text"], rowheight=mono.metrics("linespace") + 6,
                    borderwidth=2, relief="sunken")
        s.map("Treeview", background=[("selected", p["select_bg"])],
              foreground=[("selected", p["select_text"])])
        s.configure("Treeview.Heading", background=p["panel"], foreground=p["text"],
                    font=self.fonts["mono_bold"], relief="raised", borderwidth=2)
        s.map("Treeview.Heading", background=[("active", p["panel_hi"])])
        s.configure("TCombobox", fieldbackground=p["field"], foreground=p["field_text"],
                    background=p["panel"], arrowcolor=p["text"], arrowsize=14)
        s.map("TCombobox", fieldbackground=[("readonly", p["field"])],
              foreground=[("readonly", p["field_text"])],
              selectbackground=[("readonly", p["field"])],
              selectforeground=[("readonly", p["field_text"])])
        self.root.option_add("*TCombobox*Listbox.background", p["field"])
        self.root.option_add("*TCombobox*Listbox.foreground", p["field_text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", p["select_bg"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", p["select_text"])
        self.root.option_add("*TCombobox*Listbox.font", mono)
        s.configure("Horizontal.TScale", background=p["panel"], troughcolor=p["field"],
                    sliderthickness=16, gripcount=0)
        s.configure("TCheckbutton", background=p["panel"], foreground=p["text"],
                    indicatorbackground=p["field"], indicatorforeground=p["text"])
        s.map("TCheckbutton", background=[("active", p["panel"])],
              indicatorbackground=[("selected", p["field"]), ("disabled", p["panel"])],
              foreground=[("disabled", p["text_dim"])])
        s.configure("TRadiobutton", background=p["panel"], foreground=p["text"],
                    indicatorbackground=p["field"], indicatorforeground=p["text"])
        s.map("TRadiobutton", background=[("active", p["panel"])],
              indicatorbackground=[("selected", p["field"])],
              foreground=[("disabled", p["text_dim"])])
        s.configure("Vertical.TScrollbar", background=p["panel"], troughcolor=p["base"],
                    arrowcolor=p["text"], gripcount=0)
