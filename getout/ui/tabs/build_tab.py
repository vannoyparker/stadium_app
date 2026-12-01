"""Build tab: toolbox (left), map with level picker (center), properties (right), status bar.

Stadium mode: the MODE switch, the STADIUM box (the seating-bowl generator and the
8 color packages), PER SEAT (one person per seat at an occupancy %), and the
Stadium preset.
"""

import tkinter as tk
from tkinter import ttk

from ...engine import constants as C
from ...engine import stadium
from ...engine.inputs import parse_number
from ...engine.layout import Layout
from ...engine.speed import group_size
from ..dialogs import checklist, confirm, warning
from ..map_editor import MapEditor
from ..properties import PropertiesPanel
from ..theme import STATUS
from ..widgets import ScrollFrame, ToggleGroup, ValidatedField


def build(ui, page, editor):
    page.grid_columnconfigure(1, weight=1)
    page.grid_rowconfigure(0, weight=1)
    center, map_editor = _center(ui, page, editor)
    _toolbox(ui, page, editor, map_editor).grid(row=0, column=0, sticky="ns", padx=(6, 0), pady=6)
    center.grid(row=0, column=1, sticky="nsew", padx=6, pady=6)
    _right(ui, page, editor, map_editor).grid(row=0, column=2, sticky="ns", padx=(0, 6), pady=6)
    _status_bar(ui, page, editor, map_editor).grid(row=1, column=0, columnspan=3, sticky="ew",
                                                   padx=6, pady=(0, 6))


# ---------------------------------------------------------------- toolbox
def _toolbox(ui, parent, ed, map_editor):
    outer = ui.frame(parent, width=262)
    outer.pack_propagate(False)
    scroll = ScrollFrame(outer, ui)
    scroll.pack(fill="both", expand=True)
    box = scroll.inner

    g = ui.group(box, "MODE")
    g.pack(fill="x", padx=(0, 4))
    mode_box = g
    modes = ToggleGroup()
    row = ui.frame(g.body)
    row.pack(fill="x")
    b_building = ui.button(row, "BUILDING", toggle=True, group=modes, selected=ed.layout.mode == "building")
    b_building.pack(side="left", expand=True, fill="x")
    b_stadium = ui.button(row, "STADIUM", toggle=True, group=modes, selected=ed.layout.mode == "stadium")
    b_stadium.pack(side="left", expand=True, fill="x", padx=(4, 0))
    ed.stadium_settings = stadium.defaults()
    stadium_box = _stadium_box(ui, box, ed, map_editor)
    ed.reload_stadium_box = stadium_box.reload           # after opening a project file
    seat_row = {}

    def sync_mode():
        """Show the mode the layout is in (after undo, redo, presets)."""
        if not b_stadium.winfo_exists():
            return False
        st = ed.layout.mode == "stadium"
        b_stadium.set_selected(st)
        b_building.set_selected(not st)
        modes.current = b_stadium if st else b_building
        if st and not stadium_box.winfo_ismapped():
            stadium_box.pack(fill="x", pady=(4, 0), padx=(0, 4), after=mode_box)
        elif not st and stadium_box.winfo_ismapped():
            stadium_box.pack_forget()
        if seat_row:
            if st and not seat_row["frame"].winfo_ismapped():
                seat_row["frame"].pack(fill="x", pady=(4, 0), after=seat_row["anchor"])
            elif not st and seat_row["frame"].winfo_ismapped():
                seat_row["frame"].pack_forget()
        return True

    def set_mode(button):
        mode = "stadium" if button is b_stadium else "building"
        lay = ed.layout
        if mode == lay.mode:
            return
        if mode == "building":
            big = [i + 1 for i, lv in enumerate(lay.levels) if max(lv.width, lv.depth) > C.FLOOR_MAX_FT["building"]]
            if len(lay.people) > C.PEOPLE_MAX["building"] or big:
                why = []
                if len(lay.people) > C.PEOPLE_MAX["building"]:
                    why.append(f"it has {len(lay.people):,} people (Building mode allows up to "
                               f"{C.PEOPLE_MAX['building']:,})")
                if big:
                    why.append(f"Level {big[0]} is wider than {C.FLOOR_MAX_FT['building']} ft")
                warning(ui, "CAN'T SWITCH MODE", "This layout doesn't fit Building mode: " + " and ".join(why) + ".")
                sync_mode()
                return
        with ed.change():
            lay.mode = mode
        sync_mode()
        if mode == "stadium":
            ed.say(f"Stadium mode: up to {C.PEOPLE_MAX['stadium']:,} people and {C.FLOOR_MAX_FT['stadium']:,} ft "
                   "floors. Set up a bowl in the STADIUM box and press GENERATE BOWL.")
        else:
            ed.say(f"Building mode: up to {C.PEOPLE_MAX['building']:,} people and "
                   f"{C.FLOOR_MAX_FT['building']} ft floors.")
    modes.on_change = set_mode

    listbox = {}

    def picked(button):
        if listbox.get("lb"):
            listbox["lb"].selection_clear(0, "end")
        ed.obstacle_kind = None
        ed.set_tool(button.tool_key)
    tools = ToggleGroup(on_change=picked)

    def tool_button(parent, key, text=None, icon=None, **kw):
        b = ui.button(parent, text, icon=icon, toggle=True, group=tools, selected=(key == ed.tool), **kw)
        b.tool_key = key
        return b

    g = ui.group(box, "DRAW WALLS")
    g.pack(fill="x", pady=(4, 0), padx=(0, 4))
    grid = ui.frame(g.body)
    grid.pack()
    for i, key in enumerate(["brush", "line", "rect", "fill", "eraser", "select"]):
        tool_button(grid, key, icon=key, padx=16, pady=4).grid(row=i // 3, column=i % 3, padx=1, pady=1)
    names = ui.label(g.body, "Brush · Line · Rectangle\nFill · Eraser · Select and move", font="mono_small",
                     fg="text_dim", justify="left")
    names.pack(anchor="w", pady=(2, 4))

    def set_brush(v):
        ed.brush = v
        map_editor.draw_overlay()
    f = ValidatedField(g.body, ui, "Brush size", ed.brush,
                       lambda t: parse_number(t, *C.BRUSH_RANGE_FT, whole=True, unit="ft"), set_brush,
                       unit="ft", width=4, label_width=11, name="Brush size", report=ed.set_field_error)
    f.pack(anchor="w")

    g = ui.group(box, "OBSTACLES")
    g.pack(fill="x", pady=(4, 0), padx=(0, 4))
    cat = ttk.Combobox(g.body, values=C.OBSTACLE_CATEGORIES, state="readonly", font=ui.theme.fonts["mono"])
    cat.set(C.OBSTACLE_CATEGORIES[0])
    cat.pack(fill="x")
    lb = tk.Listbox(g.body, height=6, font=ui.theme.fonts["mono"], relief="sunken", bd=2,
                    highlightthickness=0, activestyle="none", exportselection=False)
    ui.theme.style(lb, bg="field", fg="field_text", selectbackground="select_bg",
                   selectforeground="select_text")
    lb.pack(fill="x", pady=(4, 0))
    listbox["lb"] = lb
    size_lbl = ui.label(g.body, "Pick one, then click the map.", font="mono_small", fg="text_dim")
    size_lbl.pack(anchor="w")

    def show_category(_e=None):
        lb.delete(0, "end")
        for name, (category, _w, _d) in C.OBSTACLES.items():
            if category == cat.get():
                lb.insert("end", name)
    show_category()
    cat.bind("<<ComboboxSelected>>", show_category)

    def pick_obstacle(_e):
        if not lb.curselection():
            return
        name = lb.get(lb.curselection()[0])
        _c, w, d = C.OBSTACLES[name]
        size_lbl.configure(text=f"Default size {w} × {d} ft; resize and rotate after placing.")
        for b in tools.buttons:
            b.set_selected(False)
        tools.current = None
        ed.obstacle_kind = name
        ed.set_tool("obstacle")
    lb.bind("<<ListboxSelect>>", pick_obstacle)

    g = ui.group(box, "DOORS & STAIRS")
    g.pack(fill="x", pady=(4, 0), padx=(0, 4))
    for key, icon, text in (("exit", "exit_door", "EXIT DOOR"), ("interior", "interior_door", "INTERIOR DOOR"),
                            ("stairs", "stairs", "STAIRS")):
        tool_button(g.body, key, text, icon=icon, anchor="w").pack(fill="x", pady=1)

    g = ui.group(box, "PEOPLE")
    g.pack(fill="x", pady=(4, 0), padx=(0, 4))
    grid = ui.frame(g.body)
    grid.pack(fill="x")
    grid.grid_columnconfigure((0, 1), weight=1)
    tool_button(grid, "people_brush", "BRUSH").grid(row=0, column=0, sticky="ew", padx=1, pady=1)
    tool_button(grid, "people_click", "CLICK").grid(row=0, column=1, sticky="ew", padx=1, pady=1)
    tool_button(grid, "spread", "SPREAD").grid(row=1, column=0, sticky="ew", padx=1, pady=1)

    def per_seat():
        lay = ed.layout
        if lay.mode != "stadium":
            warning(ui, "STADIUM MODE ONLY", "One person per seat is for Stadium mode. Switch MODE to STADIUM "
                                             "and generate a seating bowl first.")
            return
        if not len(lay.seats):
            warning(ui, "NO SEATS", "There are no seats yet. Generate a seating bowl in the STADIUM box first.")
            return
        if "Occupancy" in ed.field_errors:
            ed.say("Fix the occupancy first.", "error")
            return
        occ = occupancy.current
        seats = len(lay.open_seats())
        n = int(round(seats * occ / 100))
        if n > lay.people_max:
            warning(ui, "TOO MANY PEOPLE", f"{seats:,} seats at {occ:g}% would be {n:,} people; Stadium mode "
                                           f"allows up to {lay.people_max:,}. Lower the occupancy.")
            return
        with ed.change():
            lay.fill_seats(occ)
        g = group_size(n)
        ed.say(f"One person per seat at {occ:g}% occupancy: {n:,} people on {seats:,} seats."
               + (f" Shown as dots: 1 dot = {g} people." if g > 1 else ""))
    per_seat_btn = ui.button(grid, "PER SEAT", command=per_seat)
    per_seat_btn.grid(row=1, column=1, sticky="ew", padx=1, pady=1)
    seat_frame = ui.frame(g.body)
    lo, hi, dflt, _whole, _unit = C.STADIUM_RANGES["occupancy"]
    occupancy = ValidatedField(seat_frame, ui, "Occupancy", dflt,
                               lambda t: parse_number(t, lo, hi, unit="%"), lambda v: None, unit="%", width=5,
                               label_width=13, name="Occupancy", report=ed.set_field_error)
    occupancy.pack(anchor="w")
    ui.label(seat_frame, "Used by PER SEAT: one person per\nseat, people = seats × occupancy.",
             font="mono_small", fg="text_dim", justify="left").pack(anchor="w")
    seat_row.update(frame=seat_frame, anchor=grid)

    def set_count(v):
        ed.spread_n = v
        ed.emit("selection")       # refresh the room's "SPREAD n HERE" button
    f = ValidatedField(g.body, ui, "People count", ed.spread_n,
                       lambda t: parse_number(t, 1, ed.layout.people_max, whole=True, unit="people"),
                       set_count, unit="", width=6, label_width=13, name="People count",
                       report=ed.set_field_error)
    f.pack(anchor="w", pady=(6, 0))
    ui.label(g.body, "Used by SPREAD (click a room)\nand SPREAD ON LEVEL.", font="mono_small",
             fg="text_dim", justify="left").pack(anchor="w")
    ui.button(g.body, "SPREAD ON LEVEL",
              command=lambda: map_editor.spread(ed.layout.placeable(ed.level),
                                                f"Level {ed.level + 1}")).pack(fill="x", pady=(4, 0))
    placed = ui.label(g.body, "", font="mono_bold")
    placed.pack(anchor="w", pady=(4, 0))
    _people_settings(ui, g.body, ed)

    def update_placed():
        if not placed.winfo_exists():
            return False
        n = len(ed.layout.people)
        g = group_size(n)
        placed.configure(text=f"{n:,} people placed (max {ed.layout.people_max:,})"
                              + (f"\nShown as dots: 1 dot = {g} people" if g > 1 else ""), justify="left")
        return True
    ed.on("layout", update_placed)
    ed.on("layout", sync_mode)
    update_placed()
    sync_mode()

    g = ui.group(box, "PRESETS")
    g.pack(fill="x", pady=(4, 0), padx=(0, 4))

    def load_validation():
        def go():
            ed.replace_layout(Layout.validation_case())
            map_editor.fit()
            ed.say("Loaded the Validation case: a 50 × 50 ft room, one 6 ft exit centered on one wall, "
                   "and 500 people spread evenly.")
        confirm(ui, "LOAD PRESET", "Load the Validation case? It replaces the current layout "
                                   "(Undo brings it back).", on_ok=go)
    ui.button(g.body, "VALIDATION CASE", command=load_validation).pack(fill="x", pady=1)

    def load_stadium():
        def go():
            lay = stadium.preset()
            ed.stadium_settings = stadium.defaults()
            stadium_box.reload()
            ed.replace_layout(lay)
            map_editor.fit()
            n = len(lay.people)
            ed.say(f"Loaded the Stadium preset: {len(lay.seats):,} seats on {len(lay.levels)} decks, one person "
                   f"per seat (100%). Shown as dots: 1 dot = {group_size(n)} people.")
        confirm(ui, "LOAD PRESET", "Load the Stadium preset (the generator defaults, one person per seat)? "
                                   "It replaces the current layout (Undo brings it back).", on_ok=go)
    ui.button(g.body, "STADIUM", command=load_stadium).pack(fill="x", pady=1)
    return outer


STADIUM_FIELDS = [
    ("decks", "Decks"), ("sections", "Sections/deck"), ("rows", "Rows/deck"), ("seats", "Seats btw aisles"),
    ("seat_width", "Seat width"), ("row_depth", "Row depth"), ("row_rise", "Row rise"),
    ("aisle_width", "Aisle width"), ("voms", "Voms/section"), ("vom_width", "Vom width"),
    ("concourse", "Concourse depth"), ("stairs", "Concourse stairs"), ("stair_width", "Stair width"),
    ("gates", "Exit gates"), ("gate_width", "Gate width"),
]


def _stadium_box(ui, parent, ed, map_editor):
    """The seating-bowl generator: shape, field size, every setting from Inputs, and the
    color package. Not packed until the layout is in Stadium mode."""
    g = ui.group(parent, "STADIUM")
    body = g.body
    settings = ed.stadium_settings
    fields = {}
    mono = ui.theme.fonts["mono"]
    shapes = list(C.STADIUM_SHAPES)
    row = ui.frame(body)
    row.pack(fill="x")
    ui.label(row, "Shape", width=7, anchor="w").pack(side="left")
    shape_cb = ttk.Combobox(row, values=[C.STADIUM_SHAPES[k]["label"] for k in shapes], state="readonly",
                            font=mono, width=22)
    shape_cb.pack(side="left", fill="x", expand=True)
    plan_lbl = ui.label(body, "", font="mono_small", fg="text_dim", justify="left")

    def update_plan():
        if "Stadium" in " ".join(k for k in ed.field_errors if k.startswith("Stadium")):
            plan_lbl.configure(text="Fix the settings above to see\nthe bowl's size.")
            return
        P = stadium.plan(settings)
        steps = P["steps"]
        sides = "/".join(str(n) for n in P["per_side"])
        plan_lbl.configure(text=f"{P['seats']:,} seats · floor {P['W']:,} × {P['D']:,} ft\n"
                                f"Sections per side {sides}\n"
                                f"Aisle steps: {steps['steps']} × {steps['riser']:.1f} in riser")

    def num(key, label, lo, hi, whole, unit):
        def commit(v):
            settings[key] = v
            update_plan()
        f = ValidatedField(body, ui, label, settings[key],
                           lambda t: parse_number(t, lo, hi, whole=whole, unit=unit), commit, unit=unit,
                           width=5, label_width=16, name=f"Stadium {label.lower()}", report=ed.set_field_error)
        f.pack(anchor="w")
        fields[key] = f

    num("field_w", "Field width", *C.FIELD_RANGE_FT, False, "ft")
    num("field_d", "Field depth", *C.FIELD_RANGE_FT, False, "ft")
    for key, label in STADIUM_FIELDS:
        lo, hi, _d, whole, unit = C.STADIUM_RANGES[key]
        num(key, label, lo, hi, whole, unit)

    def pick_shape(_e=None):
        shape = shapes[shape_cb.current()]
        settings["shape"] = shape
        settings["field_w"], settings["field_d"] = C.STADIUM_SHAPES[shape]["field"]
        fields["field_w"].set(settings["field_w"])
        fields["field_d"].set(settings["field_d"])
        update_plan()
    shape_cb.bind("<<ComboboxSelected>>", pick_shape)

    row = ui.frame(body)
    row.pack(fill="x", pady=(4, 0))
    ui.label(row, "Colors", width=7, anchor="w").pack(side="left")
    color_cb = ttk.Combobox(row, values=list(C.COLOR_PACKAGES), state="readonly", font=mono, width=22)
    color_cb.pack(side="left", fill="x", expand=True)
    swatch = ui.canvas(body, width=230, height=14, bg="panel")
    swatch.pack(anchor="w", pady=(2, 0))

    def draw_swatch():
        swatch.delete("all")
        seat, trim = C.COLOR_PACKAGES[settings["colors"]]
        swatch.create_rectangle(1, 1, 150, 13, fill=seat, outline="#1B1B1F")
        swatch.create_rectangle(150, 1, 229, 13, fill=trim, outline="#1B1B1F")

    def pick_colors(_e=None):
        settings["colors"] = color_cb.get()
        draw_swatch()
        lay = ed.layout
        if lay.stadium is not None and lay.stadium.get("colors") != settings["colors"]:
            with ed.change():
                lay.stadium["colors"] = settings["colors"]
            ed.say(f"Color package: {settings['colors']}. It recolors the seats, concourse floors, railings, "
                   "and trim; the wait-time colors never change.")
    color_cb.bind("<<ComboboxSelected>>", pick_colors)
    plan_lbl.pack(anchor="w", pady=(4, 0))

    def generate():
        if any(k.startswith("Stadium") for k in ed.field_errors):
            ed.say("Fix the stadium settings first (see the red messages).", "error")
            return
        lay, why = stadium.generate(dict(settings))
        if lay is None:
            warning(ui, "CAN'T GENERATE", why)
            return

        def go():
            ed.replace_layout(lay)
            map_editor.fit()
            ed.say(f"Generated a seating bowl: {len(lay.seats):,} seats on {len(lay.levels)} deck"
                   f"{'s' if len(lay.levels) != 1 else ''}, floor {lay.levels[0].width:,} × "
                   f"{lay.levels[0].depth:,} ft. Press PER SEAT to fill it; every part can be edited.")
        confirm(ui, "GENERATE BOWL", "Generate a new seating bowl? It replaces the current layout "
                                     "(Undo brings it back).", on_ok=go)
    ui.button(body, "GENERATE BOWL", command=generate).pack(fill="x", pady=(6, 0))

    def reload():
        """Show ed.stadium_settings (after the preset)."""
        s = dict(ed.stadium_settings)
        settings.clear()
        settings.update(s)
        ed.stadium_settings = settings
        shape_cb.current(shapes.index(settings["shape"]))
        color_cb.set(settings["colors"])
        for key, f in fields.items():
            f.set(settings[key])
        draw_swatch()
        update_plan()
    g.reload = reload
    reload()
    ui.theme.listen(lambda: draw_swatch() if swatch.winfo_exists() else False)
    return g


def _people_settings(ui, parent, ed):
    """Walking speed on flat floors, and pre-movement time entered as min + s
    (stored and reported as decimal minutes)."""
    ui.label(parent, "Everyone in this run:", font="mono_small", fg="text_dim").pack(anchor="w", pady=(8, 0))

    def set_speed(v):
        with ed.change():
            ed.layout.walk_speed = v
    speed = ValidatedField(parent, ui, "Walk speed", ed.layout.walk_speed,
                           lambda t: parse_number(t, *C.WALK_SPEED_RANGE_FPS, unit="ft/s"), set_speed,
                           unit="ft/s", width=5, label_width=11, name="Walking speed", report=ed.set_field_error)
    speed.pack(anchor="w")

    row = ui.frame(parent)
    row.pack(anchor="w", pady=(2, 0))
    ui.label(row, "Pre-move", width=11, anchor="w").pack(side="left", anchor="n")
    max_s = C.PREMOVE_RANGE_MIN[1] * 60
    split = lambda m: (int(round(m * 60)) // 60, int(round(m * 60)) % 60)
    mins0, secs0 = split(ed.layout.premove_min)

    def total_check(m, s):
        return None if m * 60 + s <= max_s else f"Pre-movement can be at most {C.PREMOVE_RANGE_MIN[1]} min."

    def commit(m, s):
        with ed.change():
            ed.layout.premove_min = (m * 60 + s) / 60
        decimal.configure(text=f"= {ed.layout.premove_min:.2f} min")

    mins = ValidatedField(row, ui, "", mins0,
                          lambda t: parse_number(t, *C.PREMOVE_RANGE_MIN, whole=True, unit="min"),
                          lambda m: commit(m, secs.current), unit="min", width=3, label_width=0,
                          name="Pre-movement minutes", report=ed.set_field_error,
                          check=lambda m: total_check(m, secs.current))
    mins.msg.configure(wraplength=110)
    mins.pack(side="left", anchor="n")
    secs = ValidatedField(row, ui, "", secs0,
                          lambda t: parse_number(t, 0, 59, whole=True, unit="s"),
                          lambda s: commit(mins.current, s), unit="s", width=3, label_width=0,
                          name="Pre-movement seconds", report=ed.set_field_error,
                          check=lambda s: total_check(mins.current, s))
    secs.msg.configure(wraplength=110)
    secs.pack(side="left", anchor="n", padx=(6, 0))
    decimal = ui.label(parent, f"= {ed.layout.premove_min:.2f} min", font="mono_small", fg="text_dim")
    decimal.pack(anchor="w", padx=(0, 0))

    def refresh():
        """Keep the fields in step with undo, redo, and presets."""
        if not decimal.winfo_exists():
            return False
        focus = parent.focus_get()
        if focus is not speed.entry and ed.layout.walk_speed != speed.current:
            speed.set(ed.layout.walk_speed)
        m, s = split(ed.layout.premove_min)
        if focus not in (mins.entry, secs.entry) and (m, s) != (mins.current, secs.current):
            mins.set(m)
            secs.set(s)
        decimal.configure(text=f"= {ed.layout.premove_min:.2f} min")
        return True
    ed.on("layout", refresh)


# ---------------------------------------------------------------- center
def _center(ui, parent, ed):
    col = ui.frame(parent)
    bar = ui.frame(col)
    bar.pack(fill="x", pady=(0, 4))
    undo = ui.button(bar, "UNDO", icon="undo", disabled=True, command=ed.undo)
    undo.pack(side="left")
    redo = ui.button(bar, "REDO", icon="redo", disabled=True, command=ed.redo)
    redo.pack(side="left", padx=(4, 12))
    ui.pixel(bar, "LEVEL").pack(side="left", padx=(0, 6))
    lvl = ttk.Combobox(bar, state="readonly", width=16, font=ui.theme.fonts["mono"])
    lvl.pack(side="left")
    lvl.bind("<<ComboboxSelected>>", lambda _e: ed.set_level(lvl.current()))

    def add_level():
        if len(ed.layout.levels) >= C.LEVELS_MAX:
            warning(ui, "CAN'T ADD LEVEL", f"A layout can have up to {C.LEVELS_MAX} levels.")
            return
        with ed.change():
            i = ed.layout.add_level()
        ed.set_level(i)
        ed.say(f"Added Level {i + 1}. Draw its walls, then place stairs here to connect it to "
               f"Level {i}.")
    ui.button(bar, "+ LEVEL", command=add_level).pack(side="left", padx=4)
    zoom_lbl = ui.label(bar, "", fg="text_dim")
    holder = ui.sunken(col, bg="map_outside")
    canvas = ui.canvas(holder, bg="map_outside")
    canvas.pack(fill="both", expand=True)
    map_editor = MapEditor(ui, ed, canvas, holder)
    ui.button(bar, "FIT", command=map_editor.fit).pack(side="right")
    zoom_lbl.pack(side="right", padx=(0, 6))
    holder.pack(fill="both", expand=True)
    map_editor.on_zoom = lambda s: zoom_lbl.configure(text=f"{s} px/ft")

    def refresh():
        if not lvl.winfo_exists():
            return False
        undo.set_disabled(not ed.undo_stack)
        redo.set_disabled(not ed.redo_stack)
        lvl.configure(values=[ed.layout.level_title(i) for i in range(len(ed.layout.levels))])
        lvl.current(ed.level)
        return True
    ed.on("layout", refresh)
    ed.on("level", refresh)
    refresh()
    return col, map_editor


# ---------------------------------------------------------------- right side
def _right(ui, parent, ed, map_editor):
    box = ui.frame(parent, width=300)
    box.pack_propagate(False)
    checks = ui.group(box, "CHECKS")
    checks.pack(side="bottom", fill="x")
    props = PropertiesPanel(ui, ed, box, map_editor)
    props.scroll.pack(side="top", fill="both", expand=True)

    rows = {}
    for key, icon in (("error", "err"), ("warning", "warn")):
        row = ui.frame(checks.body)
        row.pack(anchor="w", pady=1)
        ui.theme.style(tk.Label(row, image=ui.art.icon(icon, 1), bd=0), bg="panel").pack(side="left")
        rows[key] = ui.label(row, "")
        rows[key].pack(side="left")
    first = ui.label(checks.body, "", font="mono_small", fg="text_dim", justify="left", wraplength=260)
    first.pack(anchor="w", pady=(2, 0))

    def open_checklist():
        problems = ed.run_checks()
        checklist(ui, problems, on_ok=lambda: ed.show_highlights(problems))
    ui.button(checks.body, "CHECK LAYOUT", command=open_checklist).pack(anchor="e", pady=(6, 0))

    def update():
        if not first.winfo_exists():
            return False
        e, w = ed.counts()
        rows["error"].configure(text=f"  {e} error{'s' if e != 1 else ''} (block Run)")
        rows["warning"].configure(text=f"  {w} warning{'s' if w != 1 else ''}")
        top = ed.problems[0].message if ed.problems else "No problems found."
        first.configure(text=(top[:110] + "…") if len(top) > 110 else top)
        return True
    ed.on("checks", update)
    update()
    return box


# ---------------------------------------------------------------- status bar
def _status_bar(ui, parent, ed, map_editor):
    bar = ui.frame(parent)
    cells = {}
    for key, width in (("cursor", 24), ("people", 26), ("errors", 10), ("warnings", 12)):
        cell = ui.sunken(bar, bg="panel")
        cell.pack(side="left", padx=(0, 3))
        cells[key] = ui.label(cell, "", width=width, anchor="w", padx=4)
        cells[key].pack()
    cell = ui.sunken(bar, bg="panel")
    cell.pack(side="left", fill="x", expand=True)
    msg = tk.Label(cell, anchor="w", padx=4, font=ui.theme.fonts["mono"], width=1)  # width=1: never widens the window
    ui.theme.style(msg, bg="panel")
    msg.pack(fill="x")

    def cursor(wx, wy, inside):
        if wx is None or not inside:
            cells["cursor"].configure(text="Cursor: –")
        else:
            cells["cursor"].configure(text=f"Cursor: {wx:.1f} ft, {wy:.1f} ft")
    map_editor.on_cursor = cursor
    cursor(None, None, False)

    def counts():
        if not msg.winfo_exists():
            return False
        e, w = ed.counts()
        n = len(ed.layout.people)
        g = group_size(n)
        cells["people"].configure(text=f"People: {n:,}" + (f" (1 dot = {g})" if g > 1 else ""))
        cells["errors"].configure(text=f"Errors: {e}", fg=STATUS["error"] if e else ui.theme["text"])
        cells["warnings"].configure(text=f"Warnings: {w}", fg=STATUS["warning"] if w else ui.theme["text"])
        return True

    def status():
        if not msg.winfo_exists():
            return False
        text, kind = ed.message
        msg.configure(text=("✖ " + text) if kind == "error" else text,
                      fg=STATUS["error"] if kind == "error" else ui.theme["text"])
        return True
    ed.on("checks", counts)
    ed.on("layout", counts)
    ed.on("status", status)
    ui.theme.listen(lambda: (counts(), status()) and None)
    counts()
    status()
    return bar
