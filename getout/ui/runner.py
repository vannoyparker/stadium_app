"""Runs the simulation in a background thread and hands snapshots to the screen.

The worker first builds the simulation (its travel-time maps take a few
seconds for a big stadium, so the window never freezes), then steps it so
simulated time keeps pace with animation speed x real time. It never touches Tk: it leaves its latest snapshot
behind a lock, and the main thread picks it up with after() (Tkinter may only
be used from the main thread). Animation speed only changes the pacing, never
the results.

Events (controller.on(name, fn)):
  start     a run began            frame      a new snapshot is ready
  paused    paused / resumed       finished   the run ended (results ready)
  reset     back to the start      history    the run history changed
"""

import copy
import threading
import time
from datetime import datetime

from ..engine.layout import Layout
from ..engine.simulate import Simulation, target_badge

HISTORY_MAX = 5
POLL_MS = 33


def rank_bottlenecks(res):
    """Bottlenecks, worst first: the one that needs the longest time to let its people
    through at full capacity (people through / Fc, so the one that controls the
    evacuation), then the longest wait, then the most people through."""
    return sorted(res.bottlenecks, key=lambda b: (-round(b.get("load_min", 0.0), 6), -b["longest_wait_min"],
                                                  -b["through"], b["label"]))


def label_spots(lay, level, ranked, top=5):
    """(label, x, y) for the bottleneck-map labels on one level: every door and stair,
    plus any vomitory or aisle among the `top` worst (a stadium has dozens of them)."""
    spots = []
    for d in lay.doors:
        if d.level == level:
            x0, y0, x1, y1 = d.rect()
            spots.append((d.label, (x0 + x1) / 2, (y0 + y1) / 2))
    for st in lay.stairs:
        if st.upper == level:
            x0, y0, x1, y1 = lay.stair_rect(st)
            spots.append((st.label, (x0 + x1) / 2, (y0 + y1) / 2))
    worst = {b["label"] for b in ranked[:top] if b["kind"] in ("vom", "aisle")}
    for o in lay.voms + lay.aisles:
        if o.level == level and o.label in worst:
            x0, y0, x1, y1 = o.rect()
            spots.append((o.label, (x0 + x1) / 2, (y0 + y1) / 2))
    return spots


class RunController:
    def __init__(self, root, editor, sound):
        self.root, self.editor, self.sound = root, editor, sound
        self.state = "idle"             # idle, running, paused, finished
        self.speed = 5
        self.target = None              # minutes, or None
        self.sim = None
        self.layout = None
        self.version = None
        self.snap = None
        self.history = []
        self.events = None              # the running scenario's events (None for a baseline run)
        self.scenario_name = None
        self._logged = 0
        self.current = None
        self.run_count = 0
        self._listeners = {}
        self._lock = threading.Lock()
        self._latest = None
        self._final = None
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._thread = None

    def on(self, event, fn):
        self._listeners.setdefault(event, []).append(fn)

    def emit(self, event, *args):
        keep = []
        for fn in self._listeners.get(event, []):
            if fn(*args) is not False:
                keep.append(fn)
        self._listeners[event] = keep

    @property
    def running(self):
        return self.state in ("running", "paused")

    @property
    def baseline(self):
        """The latest finished baseline run (no events) on the layout as it is now, or None.
        Emergency scenarios unlock only when there is one; editing the layout clears it."""
        for e in reversed(self.history):
            if not e.get("scenario") and e["version"] == self.editor.version:
                return e
        return None

    # ---------------------------------------------------------------- control
    def start(self, events=None, name=None):
        """Start a run. With events, it's an emergency scenario on the same layout, people,
        and seed as the baseline."""
        if self.running:
            return
        self.events = copy.deepcopy(events) if events is not None else None
        self.scenario_name = name if events is not None else None
        self._logged = 0
        self.layout = Layout()
        self.layout.restore(self.editor.layout.snapshot())
        self.version = self.editor.version
        self.sim = None                   # built by the worker; the map shows the layout until then
        self.snap = None
        self._latest, self._final, self._new_sim = None, None, None
        self._stop = threading.Event()    # a fresh event per run, so an old worker can't be restarted
        self._pause.clear()
        self.state = "running"
        self._thread = threading.Thread(target=self._work, args=(self.layout, self._stop), daemon=True)
        self._thread.start()
        self.sound.play("alarm")
        self.emit("start")
        self.root.after(POLL_MS, self._poll)

    def toggle_pause(self):
        if self.state == "running":
            self._pause.set()
            self.state = "paused"
        elif self.state == "paused":
            self._pause.clear()
            self.state = "running"
        self.emit("paused")

    def reset(self):
        self._stop.set()
        self._pause.clear()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._thread = None
        self.sim = None
        self.snap = None
        self.state = "idle"
        self.emit("reset")

    def shutdown(self):
        self._stop.set()

    # ---------------------------------------------------------------- worker thread
    @property
    def preparing(self):
        return self.running and self.sim is None

    def _work(self, layout, stop):
        sim = Simulation(layout, events=self.events)
        if stop.is_set():
            return
        with self._lock:
            self._new_sim = (stop, sim)            # tagged with its run, so a reset run's sim is ignored
        last = time.perf_counter()
        target_t = 0.0
        while not stop.is_set():
            now = time.perf_counter()
            if self._pause.is_set():
                last = now
                time.sleep(0.02)
                continue
            target_t += (now - last) * self.speed
            last = now
            steps = 0
            while sim.t < target_t and not sim.done and steps < 600 and not stop.is_set():
                sim.step()
                steps += 1
            snap = sim.snapshot()
            if sim.done:
                res = sim.results()
                with self._lock:
                    if not stop.is_set():
                        self._latest, self._final = snap, res
                return
            with self._lock:
                if not stop.is_set():
                    self._latest = snap
            time.sleep(0.01)

    # ---------------------------------------------------------------- main thread
    def _poll(self):
        if self.state not in ("running", "paused"):
            return
        with self._lock:
            snap, final = self._latest, self._final
            self._latest = None
            new_sim, self._new_sim = getattr(self, "_new_sim", None), None
        if new_sim is not None and new_sim[0] is self._stop and self.sim is None:
            self.sim = new_sim[1]
        if snap is not None:
            self.snap = snap
            log = snap.get("log") or []
            if len(log) > self._logged:
                new = log[self._logged:]
                self._logged = len(log)
                self.sound.play("warning")
                self.emit("event", new)
            self.emit("frame", snap)
        if final is not None:
            self._finish(final)
            return
        self.root.after(POLL_MS, self._poll)

    def _finish(self, res):
        self.run_count += 1
        ranked = rank_bottlenecks(res)
        worst = ranked[0]["label"] if ranked and ranked[0]["through"] else "—"
        exits = sum(1 for d in self.layout.doors if d.kind == "exit")
        n_lv = len(self.layout.levels)
        scenario = self.events is not None
        entry = {
            "n": self.run_count, "time": datetime.now(),
            "name": (self.scenario_name or f"Scenario {self.run_count}") if scenario else f"Run {self.run_count}",
            "scenario": scenario, "events": copy.deepcopy(self.events) if scenario else [],
            "baseline": self.baseline if scenario else None,
            "results": res, "layout": self.layout, "target": self.target,
            "badge": target_badge(res, self.target), "worst": worst, "version": self.version,
            "summary": f"{res.n:,} people · {exits} exit{'s' if exits != 1 else ''} · "
                       f"{n_lv} level{'s' if n_lv != 1 else ''}",
        }
        self.current = entry
        self.history.append(entry)
        del self.history[:-HISTORY_MAX]
        self.state = "finished"
        if res.stuck == 0:
            self.sound.play("chime")
        self.events = None
        self.emit("finished", entry)
        self.emit("history")
