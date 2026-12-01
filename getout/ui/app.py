"""The GETOUT! window: title bar (FILE and Help menus), startup sequence, and the four tabs.

Startup order (every launch): boot screen -> PRESS START (jingle) -> Light or Dark? ->
Take a short tour? -> Build tab.
"""

import os
import tkinter as tk
from tkinter import filedialog
from types import SimpleNamespace

from .. import APP_NAME, VERSION
from .boot import BootScreen
from ..engine import stadium as stadium_gen
from ..engine.layout import Layout
from ..files import project as gp
from .dialogs import RetroDialog, error, info
from .editor import Editor
from .pixelart import PixelArt
from .runner import RunController
from .sound import Sound
from .tabs import build_tab, compare_tab, report_tab, run_tab
from .theme import Theme
from .widgets import UI, Pages, PixelLabel, RetroButton, TabBar

MIN_W, MIN_H = 1280, 800
TABS = [("build", "BUILD", build_tab), ("run", "RUN", run_tab),
        ("report", "REPORT", report_tab), ("compare", "COMPARE", compare_tab)]

TOUR = [
    ("build", "1 / 6  BUILD", "Draw your floor plan here. The toolbox on the left has walls, obstacles, doors, "
                              "stairs, and people. Edit whatever you select on the right."),
    ("build", "2 / 6  QUICK START", "Try PRESETS → VALIDATION CASE: a 50 × 50 ft room, one 6 ft exit, and "
                                    "500 people. The status bar at the bottom counts errors and warnings."),
    ("run", "3 / 6  RUN", "Press ▶ RUN. People walk to the nearest exit and queue at doors and stairs, colored by "
                          "how long they've waited. The ● REC chart records the people remaining."),
    ("run", "4 / 6  CONTROLS", "Pause, Resume, and Reset are along the top. Animation speed only changes "
                               "playback, never the results. After a normal (baseline) run, the Emergency panel "
                               "below unlocks: add up to 10 events and press RUN SCENARIO."),
    ("report", "5 / 6  REPORT", "When everyone is out, the report opens here: evacuation times, the bottleneck "
                                "map, the final chart, the heat map Replay, scenario results, and the details. "
                                "PRINT REPORT saves a one-page PDF."),
    ("compare", "6 / 6  COMPARE", "Change a door or the layout and run again. The last 5 runs line up here as "
                                  "cards, a table, and overlaid curves."),
]


class App:
    def __init__(self):
        self.root = root = tk.Tk()
        root.title(APP_NAME)
        root.minsize(MIN_W, MIN_H)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{MIN_W}x{MIN_H}+{max(0, (sw - MIN_W) // 2)}+{max(0, (sh - MIN_H) // 3)}")

        self.theme = Theme(root, "light")   # until the planner picks Light or Dark
        self.art = PixelArt(root)
        self.ui = UI(root, self.theme, self.art)
        self.sound = Sound()
        self.ui.on_click = lambda: self.sound.play("click")
        self.theme.style(root, bg="base")
        self.menu = None
        self.menu_btn = None
        self.lock = None
        root.protocol("WM_DELETE_WINDOW", self._quit)

        self._title_bar().pack(fill="x")
        self.stage = self.ui.frame(root, bg="base")
        self.stage.pack(fill="both", expand=True)
        self.boot = BootScreen(self.stage, self.ui, on_start=self._press_start)
        self.boot.pack(fill="both", expand=True)

    def _quit(self, force=False):
        if not force and hasattr(self, "editor") and self.editor.dirty:
            self._ask_save(lambda: self._quit(force=True))
            return
        if hasattr(self, "runs"):
            self.runs.shutdown()
        self.sound.stop()
        self.root.destroy()

    # ---------- title bar (always visible) ----------
    def _title_bar(self):
        ui = self.ui
        bar = ui.frame(self.root, bg="title_bg", padx=8, pady=4)
        icon = tk.Label(bar, image=self.art.icon("runner", 2), bd=0)
        self.theme.style(icon, bg="title_bg")
        icon.pack(side="left")
        PixelLabel(bar, ui, APP_NAME, scale=3, fg="title_text", bg="title_bg").pack(side="left", padx=(8, 6))
        ui.label(bar, f"v{VERSION}", fg="title_text", bg="title_bg", font="mono_small").pack(side="left", anchor="s")

        self.help_btn = RetroButton(bar, ui, text="HELP", command=lambda: self._toggle_menu(self.help_btn, [
            ("Take the tour", self.start_tour), ("About GETOUT!", self._about)]))
        self.help_btn.pack(side="right")
        self.file_btn = RetroButton(bar, ui, text="FILE", command=lambda: self._toggle_menu(self.file_btn, [
            ("New", self.file_new), ("Open…", self.file_open), ("Save", self.file_save),
            ("Save As…", self.file_save_as)]))
        self.file_btn.pack(side="right", padx=(0, 6))
        self.theme_btn = RetroButton(bar, ui, text="LIGHT", icon="sun", icon_scale=2,
                                     command=self._toggle_theme)
        self.theme_btn.pack(side="right", padx=6)
        self.sound_btn = RetroButton(bar, ui, text="SOUND ON", icon="speaker_on", icon_scale=2,
                                     command=self._toggle_sound)
        self.sound_btn.pack(side="right")
        self._sync_sound_btn()
        return bar

    def _toggle_sound(self):
        if not self.sound.available:
            info(self.ui, "NO SOUND", "Sound isn't available on this computer (pygame-ce isn't installed "
                                      "or there's no audio device). Everything else works normally.")
            return
        self.sound.toggle()
        self._sync_sound_btn()

    def _sync_sound_btn(self):
        if not self.sound.available:
            self.sound_btn.set_text("NO SOUND", "speaker_off")
        else:
            on = self.sound.enabled
            self.sound_btn.set_text("SOUND ON" if on else "SOUND OFF", "speaker_on" if on else "speaker_off")

    def _toggle_theme(self):
        self.theme.toggle()
        self._sync_theme_btn()

    def _sync_theme_btn(self):
        dark = self.theme.mode == "dark"
        self.theme_btn.set_text("DARK" if dark else "LIGHT", "moon" if dark else "sun")

    # ---------- Help menu (a Win95 drop-down drawn by the app) ----------
    def _toggle_menu(self, button, items):
        if self.menu is not None:
            same = self.menu_btn is button
            self._close_menu()
            if same:
                return
        ui, t = self.ui, self.theme
        self.menu_btn = button
        self.menu = m = t.style(tk.Frame(self.root, relief="raised", bd=2, highlightthickness=1),
                                bg="panel", highlightbackground="outline")
        for text, action in items:
            lab = ui.label(m, "  " + text + "  ", anchor="w", padx=6, pady=4)
            lab.pack(fill="x")
            lab.bind("<Enter>", lambda _e, w=lab: w.configure(bg=t["select_bg"], fg=t["select_text"]))
            lab.bind("<Leave>", lambda _e, w=lab: w.configure(bg=t["panel"], fg=t["text"]))
            lab.bind("<ButtonRelease-1>", lambda _e, a=action: (self._close_menu(), a()))
        self.root.update_idletasks()
        x = button.winfo_rootx() - self.root.winfo_rootx() + button.winfo_width()
        y = button.winfo_rooty() - self.root.winfo_rooty() + button.winfo_height() + 2
        m.place(x=x, y=y, anchor="ne")
        m.lift()
        self.root.after(1, lambda: self.root.bind_all("<ButtonPress-1>", self._click_away, add="+"))

    def _click_away(self, e):
        if self.menu is None:
            return
        w = e.widget
        while w is not None:
            if w is self.menu or w is self.menu_btn:
                return
            w = getattr(w, "master", None)
        self._close_menu()

    def _close_menu(self):
        if self.menu is not None:
            self.menu.destroy()
            self.menu = None
        self.root.unbind_all("<ButtonPress-1>")

    def _about(self):
        info(self.ui, "ABOUT GETOUT!",
             f"{APP_NAME} v{VERSION}\nEvacuation planning for venues and facilities.",
             footnote="Results are planning estimates from a simplified walking and door-flow "
                      "model. They do not replace a code-compliant egress analysis "
                      "(for example NFPA 101 / IBC).", width=420)

    # ---------- FILE menu: New, Open…, Save, Save As… (spec Inputs -> Saving and opening) ----------
    def _file_ready(self, action):
        if not hasattr(self, "editor"):
            info(self.ui, "NOT YET", "Press START first.")
            return False
        if action != "save" and self.runs.running:
            info(self.ui, "RUN GOING", "A run is going. Press RESET on the Run tab (or wait for it to finish) "
                                       "before starting a new project or opening a file.")
            return False
        return True

    def file_name(self):
        return os.path.basename(self.editor.path) if self.editor.path else "Untitled"

    def update_title(self):
        if not hasattr(self, "editor"):
            return
        self.root.title(f"{APP_NAME} – {self.file_name()}{' *' if self.editor.dirty else ''}")

    def _ask_save(self, then):
        """Unsaved changes: Save / Don't save / Cancel, then carry on with `then`."""
        def save_then():
            if self.file_save():
                then()
        RetroDialog(self.ui, "SAVE CHANGES?", f"Save changes to {self.file_name()}?", icon="warn",
                    buttons=[("SAVE", save_then), ("DON'T SAVE", then), ("CANCEL", None)],
                    default=None, closable=False, width=400,
                    footnote="Unsaved changes are lost if you don't save them.")

    def _apply_project(self, proj, path):
        ed = self.editor
        self.runs.clear_history()
        ed.stadium_settings = proj.stadium_settings or stadium_gen.defaults()
        if hasattr(ed, "reload_stadium_box"):
            ed.reload_stadium_box()
        ed.load_project(proj.layout)
        self.ctx.run_view.emergency.set_scenario(proj.scenario_name, proj.events)
        ed.mark_saved(path)
        ed.path = path
        self.update_title()
        self.show_tab("build")

    def file_new(self, force=False):
        if not self._file_ready("new"):
            return
        if not force and self.editor.dirty:
            self._ask_save(lambda: self.file_new(force=True))
            return
        self._apply_project(gp.Project(Layout.blank()), None)
        self.editor.say("New project: a blank grid.")

    def file_open(self, force=False):
        if not self._file_ready("open"):
            return
        if not force and self.editor.dirty:
            self._ask_save(lambda: self.file_open(force=True))
            return
        path = filedialog.askopenfilename(parent=self.root, title="Open a GETOUT! project",
                                          filetypes=[("GETOUT! project", "*" + gp.EXT), ("All files", "*.*")])
        if path:
            self.open_path(path)

    def open_path(self, path):
        """Open a project file; if it can't be used, say why and change nothing."""
        try:
            proj = gp.load(path)
        except gp.ProjectError as ex:
            error(self.ui, "CAN'T OPEN FILE", f"{os.path.basename(path)} couldn't be opened.",
                  footnote=str(ex), width=440)
            return False
        self._apply_project(proj, path)
        lay = proj.layout
        self.editor.say(f"Opened {os.path.basename(path)}: {len(lay.levels)} level"
                        f"{'s' if len(lay.levels) != 1 else ''}, {len(lay.people):,} people"
                        + (f", scenario with {len(proj.events)} event{'s' if len(proj.events) != 1 else ''}"
                           if proj.events else "") + ".")
        return True

    def file_save(self):
        if not self._file_ready("save"):
            return False
        if not self.editor.path:
            return self.file_save_as()
        return self.save_path(self.editor.path)

    def file_save_as(self):
        if not self._file_ready("save"):
            return False
        start = self.file_name() if self.editor.path else "Untitled" + gp.EXT
        path = filedialog.asksaveasfilename(parent=self.root, title="Save the project",
                                            defaultextension=gp.EXT, initialfile=start,
                                            filetypes=[("GETOUT! project", "*" + gp.EXT)])
        if not path:
            return False
        return self.save_path(path)

    def save_path(self, path):
        ed = self.editor
        name, events = self.ctx.run_view.emergency.get_scenario()
        try:
            gp.save(path, gp.Project(ed.layout, name, events, dict(ed.stadium_settings)))
        except Exception as ex:      # noqa: BLE001
            error(self.ui, "CAN'T SAVE", f"The project couldn't be saved: {ex}")
            return False
        ed.mark_saved(path)
        self.update_title()
        ed.say(f"Saved {os.path.basename(path)}.")
        return True

    # ---------- tour (optional; restart from Help) ----------
    def start_tour(self, step=0):
        if not hasattr(self, "tabs"):
            return
        if step >= len(TOUR):
            self.show_tab("build")
            return
        tab, title, text = TOUR[step]
        self.show_tab(tab)
        last = step == len(TOUR) - 1
        RetroDialog(self.ui, title, text, icon="info", width=440, default=0,
                    buttons=[("DONE" if last else "NEXT", lambda: self.start_tour(step + 1)),
                             ("END TOUR", lambda: self.show_tab("build"))] if not last else
                    [("DONE", lambda: self.start_tour(step + 1))],
                    footnote="Restart the tour any time from the Help menu.")

    # ---------- startup prompts ----------
    def _press_start(self):
        self.sound.play("startup")     # sound may only start after a click, so the jingle starts here
        self._ask_theme()

    def _ask_theme(self):
        RetroDialog(self.ui, "WELCOME", "Light or Dark mode?", icon="question",
                    buttons=[("LIGHT", lambda: self._start("light")),
                             ("DARK", lambda: self._start("dark"))],
                    default=None, closable=False,
                    footnote="GETOUT! asks every time it opens. You can switch any time "
                             "from the title bar.")

    def _start(self, mode):
        self.theme.set_mode(mode)
        self._sync_theme_btn()
        self.boot.destroy()
        self._build_tabs()
        self.root.after(150, self._ask_tour)

    def _ask_tour(self):
        RetroDialog(self.ui, "TOUR", "Take a short tour?", icon="question",
                    buttons=[("YES", self.start_tour), ("NO THANKS", None)],
                    default=None, closable=False,
                    footnote="The tour can be restarted from the Help menu.")

    # ---------- the four tabs ----------
    def _build_tabs(self):
        ui = self.ui
        bar = TabBar(self.stage, ui, on_select=lambda k: self.pages.show(k), arrows=True)
        bar.pack(fill="x", padx=6, pady=(6, 0))
        holder = ui.frame(self.stage, relief="raised", bd=2)
        holder.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.pages = Pages(holder, ui)
        self.pages.pack(fill="both", expand=True)
        self.editor = Editor(self.root)     # each session starts from a blank grid
        self.runs = RunController(self.root, self.editor, self.sound)
        self.ctx = SimpleNamespace(ui=ui, root=self.root, editor=self.editor, runs=self.runs, sound=self.sound,
                                   show_tab=self.show_tab, show_on_run_map=self.show_on_run_map)
        for key, text, module in TABS:
            bar.add(key, text)
            if module is build_tab:
                module.build(ui, self.pages.add(key), self.editor)
            else:
                module.build(ui, self.pages.add(key), self.ctx)
        self.tabs = bar
        bar.select("build")
        for ev in ("start", "reset", "finished"):
            self.runs.on(ev, lambda *_a: self._sync_lock())
        self.editor.on("file", lambda: self.update_title())
        self.update_title()

    def show_tab(self, key):
        self.tabs.select(key)

    def show_on_run_map(self, level, x, y):
        self.show_tab("run")
        view = self.ctx.run_view
        view.map.center_on(level, x, y)
        view.level_cb.current(level)

    def _sync_lock(self):
        """Editing is locked during a run; Reset (or the run ending) unlocks it."""
        if self.runs.running and self.lock is None:
            page = self.pages.pages["build"]
            self.lock = self.ui.frame(page, relief="raised", bd=2, padx=20, pady=16)
            self.ui.pixel(self.lock, "EDITING LOCKED", scale=3).pack()
            self.ui.label(self.lock, "A run is going. Press RESET on the Run tab to unlock editing,\n"
                                     "or wait for the run to finish.", justify="center").pack(pady=(8, 10))
            self.ui.button(self.lock, "GO TO RUN TAB", command=lambda: self.show_tab("run")).pack()
            cover = self.ui.frame(page, bg="base")
            cover.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.lock.place(relx=0.5, rely=0.4, anchor="center")
            self.lock.lift()
            self._cover = cover
        elif not self.runs.running and self.lock is not None:
            self.lock.destroy()
            self._cover.destroy()
            self.lock = None

    def run(self):
        self.root.mainloop()


def run():
    App().run()
