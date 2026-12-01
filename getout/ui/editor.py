"""Editor state for the Build tab: the layout, current level and tool, selection,
undo/redo, input-check results, and status messages.

Screens subscribe with editor.on(event, fn). Events:
  layout     the layout changed (after a finished edit, undo, or redo)
  level      the current level changed
  selection  the selected item changed
  tool       the current tool changed
  checks     new check results are ready
  status     the status-bar message changed
  file       the file name or the unsaved-changes state changed (window title)
"""

from contextlib import contextmanager

from ..engine import constants as C
from ..engine.checks import Problem, check_layout
from ..engine.layout import Layout

UNDO_LIMIT = 100
UNDO_PEOPLE_ROWS = 3_000_000     # also cap the people kept across all undo steps (big stadiums)


class Editor:
    def __init__(self, root):
        self.root = root
        self.layout = Layout.blank()
        self.level = 0
        self.tool = "brush"
        self.brush = C.BRUSH_DEFAULT_FT
        self.obstacle_kind = None
        self.spread_n = 100
        self.selection = None
        self.undo_stack, self.redo_stack = [], []
        self._pending = None
        self.problems = []
        self.highlight = []
        self.field_errors = {}
        self.message = ("", "info")
        self.version = 0            # goes up on every layout change ("Layout changed — run again")
        self.path = None            # the project file this work was opened from or saved to
        self.saved_version = 0      # layout version at the last save, open, or New
        self.scenario_dirty = False  # the scenario's events or name changed since then
        self._listeners = {}
        self._check_job = None
        self.schedule_checks()

    # ---------- events ----------
    def on(self, event, fn):
        self._listeners.setdefault(event, []).append(fn)

    def emit(self, event):
        keep = []
        for fn in self._listeners.get(event, []):
            try:
                if fn() is not False:
                    keep.append(fn)
            except Exception:
                keep.append(fn)
                raise
        self._listeners[event] = keep

    # ---------- files ----------
    @property
    def dirty(self):
        """Unsaved changes since the last save, open, or New."""
        return self.version != self.saved_version or self.scenario_dirty

    def mark_saved(self, path=None):
        if path is not None:
            self.path = path
        self.saved_version = self.version
        self.scenario_dirty = False
        self.emit("file")

    def scenario_changed(self):
        if not self.scenario_dirty:
            self.scenario_dirty = True
            self.emit("file")

    def load_project(self, layout):
        """Swap in an opened (or new) layout: no undo step, and Undo starts fresh."""
        self.layout.restore(layout.snapshot())
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._pending = None
        self.level = 0
        self.selection = None
        self.highlight = []
        self.changed()
        self.emit("level")
        self.emit("selection")

    # ---------- edits with undo ----------
    def begin(self):
        if self._pending is None:
            self._pending = self.layout.snapshot()

    def end(self, changed=True):
        if self._pending is None:
            return
        if changed:
            self.undo_stack.append(self._pending)
            del self.undo_stack[:-UNDO_LIMIT]
            while len(self.undo_stack) > 1 and \
                    sum(len(snap["people"]) for snap in self.undo_stack) > UNDO_PEOPLE_ROWS:
                del self.undo_stack[0]
            self.redo_stack.clear()
        self._pending = None
        if changed:
            self.changed()

    def cancel(self):
        if self._pending is not None:
            self.layout.restore(self._pending)
            self._pending = None
            self.changed()

    @contextmanager
    def change(self):
        self.begin()
        try:
            yield
        except Exception:
            self.cancel()
            raise
        self.end(True)

    def changed(self):
        self.version += 1
        self.emit("file")
        self.highlight = []
        level_moved = self.level >= len(self.layout.levels)
        if level_moved:
            self.level = len(self.layout.levels) - 1
            self.selection = None
        self._fix_selection()
        self.emit("layout")
        if level_moved:
            self.emit("level")
            self.emit("selection")
        self.schedule_checks()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.layout.snapshot())
            self.layout.restore(self.undo_stack.pop())
            self._after_history()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.layout.snapshot())
            self.layout.restore(self.redo_stack.pop())
            self._after_history()

    def _after_history(self):
        self.changed()

    def replace_layout(self, layout):
        """Load a preset (undoable)."""
        with self.change():
            self.layout.restore(layout.snapshot())
        self.level = 0
        self.selection = None
        self.emit("level")
        self.emit("selection")

    # ---------- level, tool, selection ----------
    def set_level(self, i):
        if i != self.level and 0 <= i < len(self.layout.levels):
            self.level = i
            self.selection = None
            self.emit("level")
            self.emit("selection")

    def set_tool(self, tool):
        self.tool = tool
        self.emit("tool")

    def select(self, sel):
        self.selection = sel
        self.emit("selection")

    def find(self, kind, oid):
        items = {"door": self.layout.doors, "stair": self.layout.stairs,
                 "obstacle": self.layout.obstacles, "aisle": self.layout.aisles,
                 "vom": self.layout.voms}[kind]
        for o in items:
            if o.id == oid:
                return o
        return None

    def _fix_selection(self):
        sel = self.selection
        if sel is None:
            return
        kind = sel[0]
        if kind in ("door", "stair", "obstacle", "aisle", "vom") and self.find(kind, sel[1]) is None:
            self.selection = None
        elif kind == "person" and sel[1] >= len(self.layout.people):
            self.selection = None
        elif kind in ("room", "region") and sel[1] >= len(self.layout.levels):
            self.selection = None

    # ---------- checks ----------
    def schedule_checks(self, delay=250):
        if self._check_job is not None:
            self.root.after_cancel(self._check_job)
        self._check_job = self.root.after(delay, self.run_checks)

    def run_checks(self):
        self._check_job = None
        problems = check_layout(self.layout)
        for name, msg in self.field_errors.items():
            problems.insert(0, Problem("error", f"{name}: {msg}"))
        problems.sort(key=lambda p: p.kind != "error")
        self.problems = problems
        self.emit("checks")
        return problems

    def set_field_error(self, name, msg):
        if msg:
            self.field_errors[name] = msg
        else:
            self.field_errors.pop(name, None)
        self.schedule_checks(100)

    def counts(self):
        e = sum(p.kind == "error" for p in self.problems)
        return e, len(self.problems) - e

    def show_highlights(self, problems):
        self.highlight = [p for p in problems if p.level is not None]
        if self.highlight and self.highlight[0].level != self.level:
            self.set_level(self.highlight[0].level)
        self.emit("layout")

    # ---------- status bar ----------
    def say(self, text, kind="info"):
        self.message = (text, kind)
        self.emit("status")
