"""The retro startup screen: text-mode lines type out, then the pixel title card.

Skip jumps straight to the title card. Clicking PRESS START continues.
(The chiptune jingle that plays on that click is added with the sounds in Stage 4.)
"""

import sys
import tkinter as tk

from .widgets import RetroButton

GREY = "#C0C0C0"
WHITE = "#FFFFFF"
GREEN = "#55FF55"
TITLE_ROWS = ["#FFE680", "#FFD24D", "#FFB833", "#FF9A1F", "#FF7A1A", "#F05A1E", "#D8401E"]


def _dots(label, width=38):
    return (label + " ").ljust(width, ".") + " "


class BootScreen(tk.Frame):
    def __init__(self, parent, ui, on_start):
        super().__init__(parent, bg="#000000")
        self.ui, self.on_start = ui, on_start
        self.c = tk.Canvas(self, bg="#000000", highlightthickness=0, bd=0)
        self.c.pack(fill="both", expand=True)
        self.font = ui.theme.fonts["boot"]
        self.lines = [
            ("GETOUT! v1.0   EVACUATION PLANNING SYSTEM", WHITE, False),
            ("(C) 2026  Planning estimates only. Not a code review.", GREY, False),
            ("", GREY, False),
            (f"PYTHON {sys.version.split()[0]}   TK {tk.TkVersion}   GRID 1 FT x 1 FT", GREY, False),
            ("MEMORY TEST: 640K", GREY, True),
            (_dots("LOADING PIXEL FONT"), GREY, True),
            (_dots("LOADING SPRITES"), GREY, True),
            (_dots("CALIBRATING DOOR FLOW (24 P/FT/MIN)"), GREY, True),
            (_dots("CHECKING STAIRS"), GREY, True),
            (_dots("CHECKING EXITS"), GREY, True),
            ("", GREY, False),
            ("READY.", WHITE, False),
        ]
        self.items = []
        self.li, self.ci = 0, 0
        self.typing = True
        self.cursor_on = True
        self._afters = set()
        self.cursor = self.c.create_text(0, 0, text="_", fill=GREY, font=self.font, anchor="nw")
        self.skip = RetroButton(self, ui, text="SKIP >>", command=self.finish)
        self.skip.place(relx=1.0, rely=1.0, x=-20, y=-20, anchor="se")
        self.c.bind("<Configure>", lambda _e: self._layout_card())
        self._later(350, self._type)
        self._later(450, self._blink_cursor)

    # ---------- timers (all cancelled on destroy) ----------
    def _later(self, ms, fn):
        aid = None

        def run():
            self._afters.discard(aid)
            fn()
        aid = self.after(ms, run)
        self._afters.add(aid)

    def destroy(self):
        for aid in list(self._afters):
            try:
                self.after_cancel(aid)
            except tk.TclError:
                pass
        super().destroy()

    # ---------- typing ----------
    def _line_y(self, i):
        return 28 + i * (self.font.metrics("linespace") + 6)

    def _type(self):
        if not self.typing:
            return
        if self.li >= len(self.lines):
            self.finish()
            return
        text, color, ok = self.lines[self.li]
        if self.ci == 0:
            self.items.append(self.c.create_text(28, self._line_y(self.li), text="",
                                                 fill=color, font=self.font, anchor="nw"))
        self.ci = min(len(text), self.ci + 3)
        self.c.itemconfigure(self.items[-1], text=text[:self.ci])
        self._move_cursor()
        if self.ci >= len(text):
            if ok:
                self._add_ok(self.li)
            self.li, self.ci = self.li + 1, 0
            self._later(160 if ok else 70, self._type)
        else:
            self._later(16, self._type)

    def _add_ok(self, i):
        bx = self.c.bbox(self.items[i])
        x = bx[2] + 6 if bx else 28
        self.c.create_text(x, self._line_y(i), text="OK", fill=GREEN, font=self.font, anchor="nw")

    def _move_cursor(self):
        if not self.items:
            return
        bx = self.c.bbox(self.items[-1])
        x = bx[2] + 2 if bx and self.ci else 28
        self.c.coords(self.cursor, x, self._line_y(len(self.items) - 1))

    def _blink_cursor(self):
        self.cursor_on = not self.cursor_on
        self.c.itemconfigure(self.cursor, state="normal" if self.cursor_on else "hidden")
        self._later(450, self._blink_cursor)

    # ---------- title card ----------
    def finish(self):
        """Show every line at once, then the title card and PRESS START."""
        if not self.typing:
            return
        self.typing = False
        for item in self.items:
            self.c.delete(item)
        self.c.delete("all")
        self.items = []
        for i, (text, color, ok) in enumerate(self.lines):
            self.items.append(self.c.create_text(28, self._line_y(i), text=text, fill=color,
                                                 font=self.font, anchor="nw"))
            if ok:
                self._add_ok(i)
        self.cursor = self.c.create_text(0, 0, text="_", fill=GREY, font=self.font, anchor="nw")
        self.ci = 1
        self._move_cursor()
        self.skip.place_forget()
        self._layout_card()
        self._later(500, self._blink_start)

    def _layout_card(self):
        if self.typing:
            return
        c, art = self.c, self.ui.art
        c.delete("card")
        w, h = c.winfo_width(), c.winfo_height()
        top = self._line_y(len(self.lines)) + 10
        base_w, _ = art.text_size("GETOUT!", 1)

        def card_height(sc):
            s_ = max(2, sc // 3)
            return (8 * sc + 24 + 7 * s_ + 22 + 7 * max(1, s_ - 1) + 8 + 12 * (s_ + 1)
                    + 30 + 7 * s_ + 20)

        scale = max(4, min(14, int(w * 0.55 / base_w)))
        while scale > 4 and card_height(scale) > h - top - 16:
            scale -= 1
        title = art.text("GETOUT!", None, scale, shadow="#5A1500", row_colors=TITLE_ROWS)
        y_top = top + max(0, (h - top - card_height(scale)) // 2)
        cy = y_top + title.height() // 2
        c.create_image(w // 2, cy, image=title, tags="card")
        sub = art.text("EVACUATION PLANNER", GREY, max(2, scale // 3))
        sub_y = cy + title.height() // 2 + 24 + sub.height() // 2
        c.create_image(w // 2, sub_y, image=sub, tags="card")

        # little scene: people heading for the exit
        s = max(2, scale // 3)
        runner = art.icon("runner", s)
        door = art.icon("exit_door", s + 1)
        exit_txt = art.text("EXIT", "#39E07A", max(1, s - 1))
        n = 6
        gap = runner.width() + 6 * s
        row_w = n * gap + door.width()
        x0 = w // 2 - row_w // 2
        y = sub_y + sub.height() // 2 + 22 + exit_txt.height() + 8 + door.height() // 2
        for i in range(n):
            c.create_image(x0 + i * gap, y + (door.height() - runner.height()) // 2,
                           image=runner, anchor="w", tags="card")
        dx = x0 + n * gap
        c.create_image(dx, y, image=door, anchor="w", tags="card")
        c.create_image(dx + door.width() // 2, y - door.height() // 2 - 8,
                       image=exit_txt, anchor="s", tags="card")
        c.create_line(x0 - 20, y + door.height() // 2 + 2, dx + door.width() + 20,
                      y + door.height() // 2 + 2, fill="#404040", width=2, tags="card")

        # PRESS START
        self._start_imgs = (art.text("PRESS START", WHITE, max(2, scale // 3), shadow="#303030"),
                            art.text("PRESS START", "#5A5A5A", max(2, scale // 3), shadow="#202020"))
        sy = y + door.height() // 2 + 30 + self._start_imgs[0].height() // 2 + 10
        self.start_item = c.create_image(w // 2, sy, image=self._start_imgs[0], tags=("card", "start"))
        bw, bh = self._start_imgs[0].width(), self._start_imgs[0].height()
        hit = c.create_rectangle(w // 2 - bw // 2 - 16, sy - bh // 2 - 10, w // 2 + bw // 2 + 16,
                                 sy + bh // 2 + 10, outline="#808080", width=2, tags=("card", "start"))
        c.tag_lower(hit, self.start_item)
        c.itemconfigure(hit, fill="#000000")
        c.tag_bind("start", "<ButtonRelease-1>", lambda _e: self.on_start())
        c.tag_bind("start", "<Enter>", lambda _e: c.configure(cursor="hand2"))
        c.tag_bind("start", "<Leave>", lambda _e: c.configure(cursor=""))
        self._start_bright = True

    def _blink_start(self):
        if hasattr(self, "start_item"):
            self._start_bright = not self._start_bright
            try:
                self.c.itemconfigure(self.start_item,
                                     image=self._start_imgs[0 if self._start_bright else 1])
            except tk.TclError:
                return
        self._later(500, self._blink_start)
