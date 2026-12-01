"""90s-style pop-up dialogs: navy title bar, icon, message, buttons.

Dialogs are modal and drawn entirely by the app (no OS window frame), so they
look the same on macOS and Windows. Drag the title bar to move one.
"""

import tkinter as tk

from .widgets import PixelLabel, RetroButton


class RetroDialog(tk.Toplevel):
    """buttons: list of (label, callback_or_None). The dialog closes before the callback runs.

    default: index of the button that Return activates, or None for no default.
    closable: show the [X] on the title bar (closing runs no callback).
    """

    def __init__(self, ui, title, message, icon="info", buttons=(("OK", None),),
                 default=0, closable=True, bullets=None, footnote=None, width=380):
        super().__init__(ui.root)
        self.ui = ui
        t = ui.theme
        self.withdraw()
        self.overrideredirect(True)
        self.transient(ui.root)

        outer = t.style(tk.Frame(self, relief="raised", bd=2, highlightthickness=1),
                        bg="panel", highlightbackground="outline")
        outer.pack(fill="both", expand=True)

        # title bar
        bar = t.style(tk.Frame(outer, padx=4, pady=3), bg="title_bg")
        bar.pack(fill="x", padx=2, pady=2)
        PixelLabel(bar, ui, title, scale=2, fg="title_text", bg="title_bg").pack(side="left", padx=2)
        if closable:
            RetroButton(bar, ui, text="×", scale=2, padx=3, pady=0,
                        command=self.close).pack(side="right")
        for w in (bar,) + tuple(bar.winfo_children()):
            if not isinstance(w, RetroButton):
                w.bind("<ButtonPress-1>", self._start_drag)
                w.bind("<B1-Motion>", self._drag)

        # body: icon + message
        body = t.style(tk.Frame(outer, padx=16, pady=14), bg="panel")
        body.pack(fill="both", expand=True)
        if icon:
            ic = t.style(tk.Label(body, image=ui.art.icon(icon, 2), bd=0), bg="panel")
            ic.pack(side="left", anchor="n", padx=(0, 14))
        text = t.style(tk.Frame(body), bg="panel")
        text.pack(side="left", fill="both", expand=True)
        ui.label(text, message, wraplength=width - 90, justify="left", anchor="w").pack(anchor="w")
        for line in bullets or ():
            ui.label(text, "• " + line, wraplength=width - 100, justify="left",
                     anchor="w").pack(anchor="w", padx=(8, 0), pady=(4, 0))
        if footnote:
            ui.label(text, footnote, font="mono_small", fg="text_dim", wraplength=width - 90,
                     justify="left", anchor="w").pack(anchor="w", pady=(10, 0))

        # buttons
        row = t.style(tk.Frame(outer, pady=10), bg="panel")
        row.pack()
        self._buttons = []
        for i, (label, cb) in enumerate(buttons):
            b = RetroButton(row, ui, text=label, padx=14,
                            command=lambda cb=cb: self.close(cb))
            b.pack(side="left", padx=6)
            self._buttons.append(b)
        if default is not None:
            self.bind("<Return>", lambda _e: self.close(buttons[default][1]))
        if closable:
            self.bind("<Escape>", lambda _e: self.close())

        self.update_idletasks()
        w = max(width, self.winfo_reqwidth())
        h = self.winfo_reqheight()
        r = ui.root
        x = r.winfo_rootx() + (r.winfo_width() - w) // 2
        y = r.winfo_rooty() + (r.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        self.deiconify()
        self.lift()
        try:
            self.wait_visibility()
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _start_drag(self, e):
        self._dx, self._dy = e.x_root - self.winfo_x(), e.y_root - self.winfo_y()

    def _drag(self, e):
        self.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def close(self, callback=None):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        if callback:
            callback()


def info(ui, title, message, **kw):
    return RetroDialog(ui, title, message, icon="info", **kw)


def error(ui, title, message, **kw):
    return RetroDialog(ui, title, message, icon="err", **kw)


def warning(ui, title, message, **kw):
    return RetroDialog(ui, title, message, icon="warn", **kw)


def confirm(ui, title, message, on_ok, on_cancel=None, ok_label="OK", bullets=None, width=420):
    """OK / CANCEL. Has no [X], so one of the two callbacks always runs."""
    return RetroDialog(ui, title, message, icon="warn", bullets=bullets, width=width,
                       buttons=[(ok_label, on_ok), ("CANCEL", on_cancel)],
                       default=None, closable=False)


def checklist(ui, problems, on_ok=None, max_lines=12):
    """The check-list: every problem, errors first. Errors block Run; warnings let it run."""
    errors = [p for p in problems if p.kind == "error"]
    warns = [p for p in problems if p.kind == "warning"]
    if not problems:
        return RetroDialog(ui, "CHECK LAYOUT", "No problems found.", icon="info",
                           buttons=[("OK", on_ok)])
    lines = [("ERROR: " if p.kind == "error" else "WARNING: ") + p.message for p in errors + warns]
    if len(lines) > max_lines:
        extra = len(lines) - max_lines
        lines = lines[:max_lines] + [f"…and {extra} more."]
    e, w = len(errors), len(warns)
    msg = (f"{e} error{'s' if e != 1 else ''} and {w} warning{'s' if w != 1 else ''}. "
           "Errors block Run; warnings let it run.")
    return RetroDialog(ui, "CHECK LAYOUT", msg, icon="err" if errors else "warn", bullets=lines,
                       buttons=[("OK", on_ok)], width=560,
                       footnote="After OK, the problems are highlighted on the map.")
