"""Win95/98-style widgets shared by every screen.

Buttons are beveled tk.Labels (not tk.Button), because macOS ignores button
colors. Text on buttons, tabs, and headings uses the pixel font; numbers, tables,
and inputs use the monospace font.
"""

import tkinter as tk
from tkinter import ttk

from .theme import STATUS


class UI:
    """Bundles the theme and pixel art so screens can build widgets in one line."""

    def __init__(self, root, theme, art):
        self.root, self.theme, self.art = root, theme, art
        self.on_click = None        # set by the app: the click beep

    def click(self):
        if self.on_click:
            self.on_click()

    # ---- plain widgets ----
    def frame(self, parent, bg="panel", **kw):
        return self.theme.style(tk.Frame(parent, **kw), bg=bg)

    def label(self, parent, text="", font="mono", fg="text", bg="panel", **kw):
        w = tk.Label(parent, text=text, font=self.theme.fonts[font], **kw)
        return self.theme.style(w, fg=fg, bg=bg)

    def entry(self, parent, value="", width=6, state="normal", **kw):
        e = tk.Entry(parent, width=width, font=self.theme.fonts["mono"], relief="sunken",
                     bd=2, highlightthickness=0, **kw)
        e.insert(0, value)
        self.theme.style(e, bg="field", fg="field_text", insertbackground="field_text",
                         disabledbackground="panel", disabledforeground="text_dim",
                         readonlybackground="panel", selectbackground="select_bg",
                         selectforeground="select_text")
        e.configure(state=state)
        return e

    def field(self, parent, label, value, unit="", width=6, label_width=16, state="normal"):
        """A row: label, sunken entry, unit."""
        row = self.frame(parent)
        self.label(row, label, width=label_width, anchor="w").pack(side="left")
        e = self.entry(row, value, width=width, state=state)
        e.pack(side="left")
        if unit:
            self.label(row, unit, fg="text").pack(side="left", padx=(4, 0))
        return row, e

    def readout(self, parent, label, value, label_width=16):
        """A row: label and a read-only value."""
        row = self.frame(parent)
        self.label(row, label, width=label_width, anchor="w").pack(side="left")
        self.label(row, value, font="mono_bold").pack(side="left")
        return row

    def pixel(self, parent, text, scale=2, fg="text", bg="panel", **kw):
        return PixelLabel(parent, self, text, scale=scale, fg=fg, bg=bg, **kw)

    def button(self, parent, text=None, icon=None, command=None, **kw):
        return RetroButton(parent, self, text=text, icon=icon, command=command, **kw)

    def group(self, parent, title, **kw):
        return GroupBox(parent, self, title, **kw)

    def sunken(self, parent, bg="field", **kw):
        return self.theme.style(tk.Frame(parent, relief="sunken", bd=2, **kw), bg=bg)

    def canvas(self, parent, bg="field", **kw):
        c = tk.Canvas(parent, highlightthickness=0, bd=0, **kw)
        return self.theme.style(c, bg=bg)


class PixelLabel(tk.Label):
    """Text drawn in the pixel font. Re-renders itself when the theme changes."""

    def __init__(self, parent, ui, text, scale=2, fg="text", bg="panel", fixed_fg=None, **kw):
        super().__init__(parent, bd=0, **kw)
        self.ui, self._text, self.scale = ui, text, scale
        self.fg_key, self.bg_key, self.fixed_fg = fg, bg, fixed_fg
        self._render()
        ui.theme.listen(self._render)

    def _render(self):
        if not self.winfo_exists():
            return False
        t = self.ui.theme
        color = self.fixed_fg or t[self.fg_key]
        img = self.ui.art.text(self._text, color, self.scale)
        self.configure(image=img, bg=t[self.bg_key] if self.bg_key in t.p else self.bg_key)
        self.image = img
        return True

    def set_text(self, text):
        self._text = text
        self._render()


class RetroButton(tk.Label):
    """A beveled Win95 push button: raised, sunken while pressed.

    toggle=True makes it stay sunken while selected (tool pickers, view switches).
    """

    def __init__(self, parent, ui, text=None, icon=None, command=None, scale=2,
                 icon_scale=2, bg="panel", fg="text", padx=8, pady=4, width=None,
                 disabled=False, selected=False, toggle=False, group=None, anchor="center"):
        super().__init__(parent, relief="raised", bd=2, padx=padx, pady=pady,
                         highlightthickness=1, takefocus=0, anchor=anchor)
        self.ui, self._text, self._icon = ui, text, icon
        self.command, self.scale, self.icon_scale = command, scale, icon_scale
        self.bg_key, self.fg_key = bg, fg
        self.disabled, self.selected, self.toggle = disabled, selected, toggle
        self.group = group
        if width:
            self.configure(width=width)
        if group is not None:
            group.add(self)
        self._render()
        ui.theme.listen(self._render)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)

    def _render(self):
        if not self.winfo_exists():
            return False
        t, art = self.ui.theme, self.ui.art
        fg = t["text_dim"] if self.disabled else t[self.fg_key]
        parts = []
        if self._icon:
            parts.append(art.icon(self._icon, self.icon_scale, fg=fg,
                                  dim=t[self.bg_key] if self.disabled else None))
        if self._text:
            parts.append(art.text(self._text, fg, self.scale))
        img = art.compose(parts, gap=6, key=(self._icon, self._text, fg, self.scale,
                                              self.icon_scale, self.disabled, t[self.bg_key]))
        bg = t["toggle_on"] if (self.selected and self.toggle) else t[self.bg_key]
        self.configure(image=img, bg=bg, highlightbackground=t["outline"],
                       highlightcolor=t["outline"],
                       relief="sunken" if self.selected else "raised")
        self.image = img
        return True

    def _press(self, _e):
        if not self.disabled:
            self.configure(relief="sunken")

    def _release(self, e):
        if self.disabled:
            return
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if inside:
            self.ui.click()
        if self.toggle and inside:
            if self.group is not None:
                self.group.select(self)
            else:
                self.set_selected(not self.selected)
        else:
            self.configure(relief="sunken" if self.selected else "raised")
        if inside and self.command:
            self.command()

    def set_selected(self, value):
        self.selected = value
        self._render()

    def set_disabled(self, value):
        self.disabled = value
        self._render()

    def set_text(self, text=None, icon=None):
        if text is not None:
            self._text = text
        if icon is not None:
            self._icon = icon
        self._render()


class ToggleGroup:
    """Only one toggle button in the group is selected at a time."""

    def __init__(self, on_change=None):
        self.buttons, self.on_change, self.current = [], on_change, None

    def add(self, button):
        self.buttons.append(button)
        if button.selected:
            self.current = button

    def select(self, button):
        for b in self.buttons:
            b.set_selected(b is button)
        self.current = button
        if self.on_change:
            self.on_change(button)


class GroupBox(tk.Frame):
    """A Win95 group box: an etched border with a pixel-font title on its top edge."""

    def __init__(self, parent, ui, title, pad=8, bg="panel"):
        super().__init__(parent, bd=0)
        ui.theme.style(self, bg=bg)
        self.border = ui.theme.style(tk.Frame(self, relief="groove", bd=2), bg=bg)
        self.border.pack(fill="both", expand=True, pady=(8, 0))
        self.body = ui.theme.style(tk.Frame(self.border, bd=0), bg=bg)
        self.body.pack(fill="both", expand=True, padx=pad, pady=(12, pad))
        self.title = PixelLabel(self, ui, " " + title + " ", scale=2, bg=bg)
        self.title.place(x=10, y=0)


class TabBar(tk.Frame):
    """Win95 tabs. The selected tab is taller and joins the page below it."""

    def __init__(self, parent, ui, on_select=None, arrows=False, scale=2, bg="base"):
        super().__init__(parent, bd=0)
        ui.theme.style(self, bg=bg)
        self.ui, self.on_select, self.arrows, self.scale, self.bg_key = ui, on_select, arrows, scale, bg
        self.tabs, self.current = {}, None

    def add(self, key, text):
        if self.arrows and self.tabs:
            PixelLabel(self, self.ui, "→", scale=self.scale, fg="text_dim", bg=self.bg_key).pack(
                side="left", anchor="s", padx=4, pady=(0, 6))
        tab = tk.Label(self, relief="raised", bd=2, padx=14, takefocus=0)
        tab.pack(side="left", anchor="s")
        tab.bind("<ButtonRelease-1>", lambda _e, k=key: (self.ui.click(), self.select(k)))
        self.tabs[key] = (tab, text)
        self.ui.theme.listen(lambda k=key: self._render(k))
        self._render(key)
        return tab

    def _render(self, key):
        tab, text = self.tabs[key]
        if not tab.winfo_exists():
            return False
        t = self.ui.theme
        on = key == self.current
        img = self.ui.art.text(text, t["text"], self.scale)
        tab.configure(image=img, bg=t["panel"] if on else t["base"],
                      pady=7 if on else 4)
        tab.image = img
        return True

    def select(self, key):
        self.current = key
        for k in self.tabs:
            self._render(k)
        if self.on_select:
            self.on_select(key)


class Pages(tk.Frame):
    """Stacked pages; show() raises one. Used under a TabBar."""

    def __init__(self, parent, ui, bg="panel", **kw):
        super().__init__(parent, **kw)
        ui.theme.style(self, bg=bg)
        self.ui, self.bg_key, self.pages = ui, bg, {}
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

    def add(self, key):
        page = self.ui.theme.style(tk.Frame(self, bd=0), bg=self.bg_key)
        page.grid(row=0, column=0, sticky="nsew")
        self.pages[key] = page
        return page

    def show(self, key):
        self.pages[key].tkraise()


class ScrollFrame(tk.Frame):
    """A vertically scrolling area (mouse wheel and trackpad, macOS and Windows)."""

    def __init__(self, parent, ui, bg="panel"):
        super().__init__(parent, bd=0)
        ui.theme.style(self, bg=bg)
        self.canvas = ui.canvas(self, bg=bg)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = ui.theme.style(tk.Frame(self.canvas, bd=0), bg=bg)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.bind("<Enter>", self._bind_wheel)
        self.bind("<Leave>", self._unbind_wheel)

    def _bind_wheel(self, _e):
        self.bind_all("<MouseWheel>", self._wheel)
        self.bind_all("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units"))
        self.bind_all("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"))

    def _unbind_wheel(self, _e):
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.unbind_all(seq)

    def _wheel(self, e):
        if e.delta:
            self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")


class Badge(tk.Label):
    """PASS / CHECK / FAIL badge: a colorblind-safe color plus the word and an icon."""

    ICON = {"PASS": "✔", "CHECK": "!", "FAIL": "✖"}

    def __init__(self, parent, ui, status, scale=3):
        super().__init__(parent, relief="raised", bd=2, padx=10, pady=6,
                         bg=STATUS[status], highlightthickness=1, highlightbackground="#000000")
        img = ui.art.text(f"{self.ICON[status]} {status}", "#FFFFFF", scale, shadow="#000000")
        self.configure(image=img)
        self.image = img


class ValidatedField(tk.Frame):
    """A labeled entry that is checked as it's typed in.

    Wrong values get a red message under the field and are never applied or changed.
    A valid value is applied with Return or by leaving the field.

    parse(text)  -> (value, None) or (None, message)
    check(value) -> None, or a message when a valid number still can't be used here
    on_commit(value) applies it.
    """

    def __init__(self, parent, ui, label, value, parse, on_commit, unit="", width=7,
                 label_width=15, name=None, check=None, report=None, fmt=None):
        super().__init__(parent, bd=0)
        ui.theme.style(self, bg="panel")
        self.ui, self.parse, self.on_commit, self.check = ui, parse, on_commit, check
        self.name = name or label
        self.report = report            # report(name, message_or_None): feeds the check-list
        self.fmt = fmt or (lambda v: f"{v:g}" if isinstance(v, (int, float)) else str(v))
        self.current = value
        row = ui.frame(self)
        row.pack(anchor="w")
        if label:
            ui.label(row, label, width=label_width, anchor="w").pack(side="left")
        self.entry = ui.entry(row, self.fmt(value), width=width)
        self.entry.pack(side="left")
        if unit:
            ui.label(row, unit).pack(side="left", padx=(4, 0))
        self.msg = tk.Label(self, font=ui.theme.fonts["mono_small"], fg=STATUS["error"],
                            justify="left", anchor="w", wraplength=230)
        ui.theme.style(self.msg, bg="panel")
        self.entry.bind("<KeyRelease>", lambda _e: self.validate())
        self.entry.bind("<Return>", lambda _e: self.commit())
        self.entry.bind("<FocusOut>", lambda _e: self.commit())
        self.bind("<Destroy>", self._gone)

    def _show(self, message):
        if message:
            self.msg.configure(text="✖ " + message)
            self.msg.pack(anchor="w", fill="x")
        else:
            self.msg.pack_forget()
        if self.report:
            self.report(self.name, message)

    def validate(self):
        value, message = self.parse(self.entry.get())
        if message is None and self.check and value != self.current:
            message = self.check(value)
        self._show(message)
        return value, message

    def commit(self):
        if not self.winfo_exists():
            return
        value, message = self.validate()
        if message is None and value != self.current:
            self.current = value
            self.on_commit(value)

    def set(self, value):
        self.current = value
        self.entry.delete(0, "end")
        self.entry.insert(0, self.fmt(value))
        self._show(None)

    def _gone(self, e):
        if e.widget is self and self.report:
            self.report(self.name, None)


def dashed_line(canvas, x0, y0, x1, y1, color, dash=6, gap=4, width=1, tags=()):
    """Pixel-exact dashed line (Tk's own dash patterns differ between macOS and Windows)."""
    import math
    length = math.hypot(x1 - x0, y1 - y0)
    if length == 0:
        return
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    pos = 0.0
    while pos < length:
        end = min(pos + dash, length)
        canvas.create_line(x0 + ux * pos, y0 + uy * pos, x0 + ux * end, y0 + uy * end,
                           fill=color, width=width, tags=tags)
        pos = end + gap
