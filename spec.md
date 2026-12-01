# GETOUT!

## Purpose
**GETOUT!** is a desktop planning tool (Python / Tkinter) that helps venue and facility
planners estimate how long it takes to evacuate a space, and compare layouts to
find the one that empties fastest.

Planners build a floor plan on a grid, one level at a time, or switch to stadium
mode, which generates a seating bowl of one or more decks, each with its own
concourse. Each level can be split into rooms or sections connected by interior
doors. Levels are linked by stairs, and exit doors on the ground level lead outside.
Next they place people (up to 2,000 in building mode or 100,000 in stadium mode)
anywhere on any level, either by hand or spread evenly. On **Run**, the app animates
pixel-art people as they walk to the nearest route out, queue at doors and stairs,
move down between levels, and leave through the exits. Each door lets people
through at 24 people per foot of effective width per minute. Stairs have their own flow rate
and a slower walking speed.

The app reports the time for 50%, 90%, and 100% of the people to get out. It also
shows the flow rate at each door and stair, where queues build up, and a plot of
people remaining (count and %) over time, overall and per level. Changing door or
stair sizes, their positions, or the layout and running again shows how each change
affects evacuation time.

After a normal run, planners can replay a congestion heat map that shows how
crowding builds and clears over time. They can also run emergency scenarios on the
same layout and compare the results with the normal run. A scenario can include a
fire and its smoke, blocked exits, structural damage, a security threat, a
suspicious package, severe weather (shelter in place), a power outage, a medical
emergency, or a delayed alarm.

Planners can save their work as a file and open it again later, and export a run's
results to an Excel workbook.

Results are planning estimates from a simplified walking and door-flow model. They
do not replace a code-compliant egress analysis (for example NFPA 101 / IBC).

## Platform
GETOUT! is a desktop application written in Python, with a user interface built
in **Tkinter** (Python's standard GUI toolkit). It runs in one window on the
user's own computer: no web browser, no server, no internet connection needed.

### Supported systems
- **Operating systems:** macOS 13 (Ventura) or later, and Windows 10 / 11
- **Python:** 3.11 or later, with Tk 8.6 or later
  - macOS: use the python.org installer or Homebrew Python (`brew install python-tk`),
    not the Apple system Python, whose Tk is outdated
  - Windows: the python.org installer, with "tcl/tk and IDLE" checked (the default)
- **Screen:** at least 1280 × 800. The window opens at 1280 × 800 or larger, can be
  resized and maximized, and won't shrink below that size.
- High-DPI / Retina screens: pixel art is scaled by whole numbers so it stays crisp

### Libraries
All pinned to exact versions in `requirements.txt`:

| Library | Used for |
|---|---|
| tkinter / ttk (built in) | Windows, menus, tabs, dialogs, widgets, and the map Canvas |
| numpy | The simulation: grids, travel-time maps, people's positions and speeds |
| Pillow | Loading sprites, and drawing the floor, crowds, and heat map into images shown on the Canvas |
| matplotlib | The ● REC chart, the final chart, and the Compare chart (embedded with `FigureCanvasTkAgg`), and the PDF print report |
| pygame-ce (mixer only) | Playing the short sound effects on both macOS and Windows. pygame-ce is the community edition of pygame; it's used because it has builds for current Python versions (3.11 through 3.15) |
| tkextrafont (optional) | Loading the bundled pixel font without installing it on the computer |
| openpyxl | Writing the Excel export (`.xlsx`): several sheets, bold headers, frozen header rows, column widths |

- If the pixel font can't be loaded, the app falls back to a system monospace font
  and keeps working.
- If sound can't start, the app stays silent and keeps working; the sound button
  shows that sound is unavailable.
- No other libraries are added without asking.

### Project structure
```
stadium_app/
  main.py                  start the app: python main.py
  requirements.txt
  README.md
  prompts.md
  getout/
    engine/                the calculations: pure Python + numpy, never imports tkinter
    files/                 saving and opening .getout files, and the Excel export (no tkinter)
    ui/                    Tkinter screens, theme, dialogs, map drawing
    assets/
      sprites/             pixel-art PNGs
      fonts/               the pixel font
      sounds/              short WAV files
  validation/
    test_cases.md
    run_validation.py
```
- The engine never imports tkinter or anything in `ui/`, so the validation script
  can run it without opening a window. The same goes for `files/`, so saving,
  opening, and exporting can be tested without a window too.
- The UI only calls the engine; no calculations live in the UI code.

### Drawing and speed
- The map is one Tk `Canvas`.
- The floor, walls, and obstacles are drawn once into a cached image and redrawn
  only when the layout changes.
- People are drawn each frame into one image (dots or sprites), not as one Canvas
  item per person, so large crowds stay smooth.
- The animation refreshes about 30 times a second using Tk's `after()` timer.
- Pixel art is always scaled with nearest-neighbor, never smoothed.
- Target: 100,000 people (grouped dots) animate at 20 frames per second or better
  on a typical recent laptop.

### Running a simulation
- The engine runs in a background worker thread, so the window stays responsive.
- The worker sends snapshots to the UI through a queue. The UI picks them up with
  `after()`, because Tkinter may only be touched from the main thread.
- Pause, Resume, and Reset are sent to the worker as signals.
- Results depend only on the 0.1 s simulation step, never on frame rate, animation
  speed, or computer speed.

### Look
- The Win95/98 style is built from classic `tk` widgets (raised and sunken bevels)
  plus a custom ttk theme, with one palette for light (cream) and one for dark.
- The light/dark switch restyles every open screen immediately.
- The app looks the same on macOS and Windows; it doesn't use the native system look.

### Mouse, trackpad, and keyboard
- Zoom: the mouse wheel and trackpad scroll, with the different scroll values from
  macOS and Windows handled so zoom speed feels the same on both
- Pan: click and drag on the map
- Right-click: Button-3 on Windows, Button-2 or Control-click on macOS
- No keyboard shortcuts for now (see Look and Feel)

### Sound
- Short WAV files bundled in `getout/assets/sounds/`
- The startup jingle plays once the user clicks **Press START**
- The sound on/off button mutes everything instantly

### Print report
- **Print report** builds the one-page report as a PDF, using matplotlib.
- A Save dialog asks where to save it. The app then opens it in the computer's
  default PDF viewer, where it can be printed.

### Files the app writes
- Only three kinds, and only where the planner picks in a Save dialog:
  - the print report (`.pdf`)
  - project files (`.getout`, see Inputs → Saving and opening)
  - the Excel export (`.xlsx`, see Outputs → Excel export)
- Nothing is written anywhere else: no settings files, caches, or autosaves.

### Install and run
These steps also go in `README.md`.

macOS (Terminal):
```
git clone <repo-url>
cd stadium_app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Windows (PowerShell):
```
git clone <repo-url>
cd stadium_app
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Validation (either system, with the virtual environment active):
```
python validation/run_validation.py
```

### Distribution
- The source code goes on GitHub, with a `README.md` covering:
  - What the app does, and the planning-estimate disclaimer
  - Requirements (OS, Python, screen size)
  - Install and run steps for macOS and Windows
  - How to run the validation
  - A short how-to: load a preset, run it, read the report
- Users run it from source. There are no installers or packaged .exe / .app files.
- `.venv/`, `__pycache__/`, and saved PDFs are kept out of the repo with `.gitignore`.

## Inputs
All units are US customary. Defaults are in [brackets]. The app has two modes:
**Building** (classrooms, offices, arenas drawn by hand) and **Stadium** (a
generated seating bowl, editable afterward).

### Grid and drawing tools
- Grid cell: fixed 1 ft × 1 ft
- Tools:
  - Paintbrush, 1–20 ft size [3 ft]
  - Line
  - Rectangle
  - Fill
  - Eraser
  - Select and move
  - Undo and redo
- Floor size per level:
  - Building: 10–600 ft per side [60 × 40 ft]
  - Stadium: up to 1,200 ft per side, enough for NFL and soccer stadiums
- Levels: 1–12 [1], numbered up from the ground level (Level 1); each can be named
- Floor-to-floor height: 8–40 ft per level [12 ft in Building, 20 ft in Stadium]

### Layout (per level)
- Walls: drawn with the tools above
- Rooms and sections: areas enclosed by walls, with an optional label (e.g. "Room 204")
- Obstacles: block movement, and can be rotated and resized from their default size
  - **General:** column, stair core / shaft, planter, bench, vending machine, water fountain, trash can
  - **Classroom:** student desk, table, chair row, teacher desk, podium, lab bench, cabinet
  - **Office:** workstation / cubicle, partition, conference table, filing cabinet, copier, reception desk
  - **Assembly / stadium:** fixed seat row, railing, concession stand, merchandise kiosk, bar counter, turnstile bank, security screening lane, barrier / stanchion line, camera platform, stage

### Doors
- Type:
  - **Exit:** leads outside; only on the outside wall of Level 1
  - **Interior:** between rooms on the same level
- Position: must sit on a wall cell
- Clear width: 2–20 ft [3 ft]
- Effective width = clear width − 1 ft (6 in each side), used for flow
- Flow rate: 1–40 people/ft of effective width/min [24]
- Status: open or blocked [open]
  - Blocked doors can't be used; people take the next nearest open route

### Stairs
- Placed on an upper level; matching stairs appear on the level below automatically
  (top landing above, bottom landing below)
- Moving, resizing, or deleting the stairs on either level updates both levels
- Clear width: 3–20 ft [4 ft]; effective width = clear width − 1 ft
- Riser / tread: one of the SFPE stair table rows (see Calculations) [7 / 11 in]
- The app works out the number of risers from the floor-to-floor height, then the
  stair's footprint length and its travel length along the slope
- Flow rate: 1–40 people/ft of effective width/min [from the SFPE stair table; 18.5 for 7/11]
- Walking speed on stairs, along the slope: 0.5–4 ft/s [from the SFPE stair table; 3.0 for 7/11]

### Stadium mode (generator)
Each deck is one level with its own concourse. A deck's rows are stepped seating on
that level. Aisle stairs lead down to vomitories, which open onto the concourse.
Stairs connect each concourse to the one below. Gates on the Level 1 concourse are
the exits.

Settings:
- Venue shape: football/soccer bowl or basketball/hockey arena [football/soccer]
- Field or court size: set by the shape, editable
- Decks: 1–5 [2]
- Sections per deck: 4–60 [24]
- Rows per deck: 5–60 [25]
- Seats between aisles: 2–100 [24]
- Seat width: 18–24 in [20 in]
- Row depth: 30–40 in [33 in]
- Row rise: 4–32 in [14 in]
- Aisle width: 3–10 ft [4 ft]
- Vomitories per section: 0–2 [1]
- Vomitory width: 4–20 ft [8 ft]
- Concourse depth: 20–80 ft [40 ft]
- Stairs between concourses: number [8] and clear width [8 ft]
- Exit gates: number 2–40 [8] and clear width 4–40 ft [16 ft]
- Color package: one of 8 (Navy & Gold, Crimson & Cream, Forest & White, Royal & Silver, Orange & Black, Purple & Gold, Teal & Coral, Graphite & Lime) [Navy & Gold]

After generating, every part can be edited with the normal tools.

### People
- Count:
  - Building: 1–2,000
  - Stadium: 1–100,000
- Placement:
  - **Paintbrush:** paint people onto open floor
  - **Click:** place one person at a time
  - **Even spread:** across a selected room, section, or level
  - **One per seat:** Stadium only, with an occupancy of 1–100% [100%]
    - This sets the people count to seats × occupancy
- The people count always equals the number of people placed
- Density:
  - Error above 1 person per 3 sq ft
  - Warning above 1 person per 5 sq ft
- Walking speed on flat floors: 0.5–6 ft/s [3.9]
- Pre-movement time: 0–15 min [0], the delay before anyone starts moving
  - Entered as minutes and seconds (e.g. 1 min 30 s); stored and reported as
    decimal minutes (1.5 min)
- Display: each dot is 1 person up to 5,000 people; above that, each dot stands for a group
  (the group size is shown on screen); the calculations always count every person

### Run settings
- Exit choice: nearest route to an exit [default], or assign a room or section to a specific exit
- Animation speed: 1×–20× [5×]
- Controls: Run, Pause, Reset
- Target evacuation time (optional): 0.5–60 min [none]. If left blank, no PASS/CHECK/FAIL badge or target line is shown.

### Presets
- **Validation case:** Building mode, one level, a 50 × 50 ft room, one 6 ft exit
  centered on one wall, and 500 people spread evenly; all other values at their
  defaults
- **Stadium:** Stadium mode with the generator defaults above

### Saving and opening
Work is saved as a project file (`.getout`), one file per project, from the **FILE**
menu in the title bar: **New**, **Open…**, **Save**, and **Save As…** (no keyboard
shortcuts).

- **Saved in the file:**
  - Everything on the Build tab: mode, levels (name, floor-to-floor height, floor
    size, walls), doors and gates, stairs, obstacles, room labels, and people
  - Stadium parts: aisle stairs, vomitories, seats, the map's color zones, the
    STADIUM box settings, and the color package
  - Walking speed and pre-movement time
  - The scenario being set up: its name and all its events, including painted
    shelter areas
- **Not saved:** run results and the run history, undo history, light/dark mode,
  sound on/off, and zoom. Runs always give the same results for the same layout, so
  opening a file and pressing **Run** gives the same numbers as before.
- **Format:** readable JSON text with a format version number. Large grids (walls,
  zones, people, seats) are packed compactly, so a 100,000-person stadium stays a
  small file.
- **The window title** shows the file name (or "Untitled"), with a `*` while there
  are unsaved changes.
- **Unsaved changes:** New, Open, and closing the app first ask "Save changes?" with
  **Save**, **Don't save**, and **Cancel**.
- **New** starts from a blank grid, as at startup.
- **Opening a file:**
  - The whole file is checked before anything changes. If it can't be used, a
    pop-up says why and the current work stays exactly as it was; a file is never
    half-loaded.
  - After a good file opens, the normal input checks run and show any errors or
    warnings as usual.
  - Opening (or New) clears the run history, since those results belong to the
    previous layout; scenarios lock until a new baseline run; Undo starts fresh.

### Emergency scenarios
Available after a baseline run on the current layout. Up to 10 events per scenario.
Start times are entered in minutes and seconds after the alarm: 0–60 min [0].

- **Fire:** start point; starting radius 1–50 ft [5]; growth 0–10 ft/min [2]
- **Smoke:** linked to a fire or placed on its own; starting radius 1–100 ft [10];
  growth 0–30 ft/min [10]; thickness light or heavy [light]; speed multiplier
  0.1–1.0 [0.7 light, 0.3 heavy]
- **Blocked exit:** pick a door, stair, gate, or vomitory
- **Structural damage:** pick a stair, or draw an area
- **Security threat:** center point; danger radius 5–200 ft [30]; avoidance buffer
  0–300 ft [50]; speed multiplier near the threat 1.0–2.0 [1.3]
- **Suspicious package:** center point; cordon radius 10–500 ft [100]; areas
  alarmed: whole venue or selected areas [whole venue]
- **Severe weather:** paint shelter areas (concourses, interior rooms); people head
  to the nearest shelter instead of an exit
- **Power outage:** pick one or more levels; speed multiplier 0.1–1.0 [0.7]
- **Medical emergency:** location; obstruction size 1–10 ft [3]; duration 0–30 min [5]
- **Alarm timing:** an alarm time for each room, section, or level, 0–15 min [0]

The speed multipliers and growth rates are planning values, not measured fire
data. Planners should set them to suit their own project.

### Input checks
Each field is checked when it's typed in: wrong values get a red message beside the
field and are never silently changed. Before each run, a check-list shows every
problem and highlights where it is. **Errors** block Run; **warnings** let it run.

Errors:
- A number that is blank, not numeric, not a whole number where one is required, or outside its range
- More people than the space holds at the density limit (the message gives the capacity)
- No open exit, or all exits blocked (baseline layout only; scenario events may block every exit, and the run reports who is trapped)
- Any person, room, section, or level with no path to an exit; trapped areas are
  highlighted and their people counted
- A door not on a wall, wider than the straight wall it sits on, or an exit door
  anywhere but Level 1's outside wall
- Stairs whose footprint has a wall or obstacle on either connected level, or that
  overlap a door or other stairs
- Stairs on Level 1 with no level below
- A scenario event placed outside the floor, or a scenario started without a finished baseline run
- A project file that can't be opened: not a GETOUT! file, damaged, saved by a newer
  format version, or holding a value outside its range (the message names the
  problem; nothing is changed)

Prevented by the app:
- People can't be placed in walls, obstacles, or outside the floor
- Doors and stairs can't be placed overlapping
- Deleting a level, wall, door, or stairs that other things depend on asks to
  confirm, then also removes those things
- Editing is locked during a run; Reset unlocks it
- Scenario events can't be added or moved during a run

Run safeguards:
- Flow rates and speeds have minimums above 0, so no step divides by zero
- A run stops at 120 min of simulated time and reports anyone still inside

Warnings:
- Density above 1 person per 5 sq ft
- A rate or speed far from its default
- Rows with more seats between aisles than NFPA 101 allows
- Shelter areas that can't hold everyone sent to them at the density limit

## Calculations
All units are US customary: ft, ft/s, ft/min, min, people.

### 1. Geometry
- Effective width: We = clear width − 1 ft, for doors, stairs, aisles, and vomitories
- Stair geometry, from floor-to-floor height H (ft), riser R (in), and tread T (in):
  - Number of risers: n = ceil(12·H / R)
  - Horizontal run = (n − 1)·T / 12 ft
  - Travel length along the slope = √(H² + run²)
  - Intermediate landings: ceil(H ÷ 12) − 1, each adding 4 ft of travel (IBC 1011.8: at most 12 ft of rise between landings)

### 2. Routing (shortest route out)
- Each level's grid gets a travel-time map, built outward from the exits
- Moves go in 8 directions; a diagonal step costs √2 ft
- Walls and obstacles can't be crossed; blocked doors count as walls
- Stairs link the maps between levels, at a cost of stair travel length ÷ stair speed
- Each person follows the map downhill to the nearest exit by time
- When an area is assigned to an exit, the app makes a separate map for that exit
- The maps are rebuilt before each run, whenever the layout has changed

### 3. Movement
- Everyone waits the pre-movement time, then starts walking
- Speed drops as crowds get denser (SFPE): S = k·(1 − 2.86·D)
  - D = people per sq ft around the person; S is in ft/min
  - Below D = 0.05, S is capped at 0.85·k
  - At D = 0.35, S drops to 0 (the crowd has stopped)
- k = 275 ft/min on flat floors, in corridors, at doors, and in vomitories (top speed 3.9 ft/s)
- On stairs, k comes from the SFPE stair table (section 5)
- Time step: 0.1 s of simulated time; the animation speed only changes how fast this is shown, never the results

### 4. Bottlenecks (doors, stair entries, vomitories)
- Capacity: Fc = Fs × We people/min, where Fs is that element's flow rate (24 for
  doors and vomitories; the stair table value for stairs)
- Each step, at most Fc·dt people pass; fractions carry over to the next step
- Anyone else waits in a queue that forms in front
- Where two flows meet (floor traffic joining a stair that already has people
  coming down it), they take turns 50/50 while both are queued, and the combined
  flow stays at or under the stair's Fc

### 5. SFPE stair table
Stair speed and flow come from this table (SFPE Handbook):

| Riser / tread | k (ft/min) | Max speed (0.85k) | Max flow Fsm (people/ft eff. width/min) |
|---|---|---|---|
| 7.5 / 10 in | 196 | 2.8 ft/s | 17.1 |
| 7 / 11 in | 212 | 3.0 ft/s | 18.5 |
| 6.5 / 12 in | 229 | 3.2 ft/s | 20.0 |
| 6.5 / 13 in | 242 | 3.4 ft/s | 21.2 |

- Picking a row in Inputs sets that stair's default speed and flow; planners can still override them
- Stadium aisle stairs:
  - Each seating row is split into equal steps of at most 8 in
  - They use the table row with the closest riser height
  - If the aisle stairs fall outside the table, the app warns
- Check: Fsm = k × (1 − 2.86 × 0.175) × 0.175. For 7/11 stairs: 212 × 0.4995 × 0.175 = 18.5

### 6. Stadium mode
- Rows: people walk along their row to the nearest aisle, single file, at flat speed
- Aisle stairs: treated as stairs, using the seating rise and row depth; capacity comes from the aisle's effective width
- Vomitories: treated as corridors, with capacity 24 × We
- Concourses: flat floor; stairs lead down to the next deck, and gates on Level 1 are the exits

### 7. Grouped dots (more than 5,000 people)
- Group size: g = ceil(N / 5000), so each dot carries g people
- Density and bottleneck counts use people, not dots
- A dot passes a door only once the door's built-up allowance (Fc·dt each step) covers g people
- Totals stay exact

### 8. Results computed
- t50, t90, t100: the first time the number of people out reaches 50%, 90%, and
  100% of N. Counted from the alarm, so pre-movement time is included.
- People remaining over time: N − out, as a count and as a %, overall and per level, recorded every 1 s
- Flow at each door and stair: people/min, averaged over 10 s
- Peak queue length and longest wait at each door and stair
- Walking time: unimpeded walking time for the nearest and the farthest person (travel-time map value), shown next to the actual times
- Travel distance per person: average and maximum
- NFPA 101 capacity check (informational), for each exit route:
  - Required width = the people using it × 0.3 in on stairs, or × 0.2 in on level routes and doors
  - Compared with the clear width provided, with a pass or fail
  - Labeled "Informational, not a code review"; uses the standard capacity factors, not the smoke-protected assembly seating tables
- Scenario runs only: people overtaken by fire, people exposed to smoke (count,
  average and maximum exposure time), people trapped, and crush-risk hotspots

### 9. Checks during every run
- People are never created or lost: inside + out = N at every step; if not, the run stops with an error
- The same layout gives the same result every time; the even spread uses a fixed random seed
- A run stops at 120 min, or if nobody has moved for 60 s, and reports the people stuck and where
- **Flow-only test mode** (validation script only): walking is instant, so people reach the next bottleneck immediately; bottlenecks still limit flow at Fc. Pre-movement and alarm times still apply.

### 10. Emergency events
- **Growing zones** (fire, smoke): radius r(t) = r0 + growth × (t − t_start) for
  t ≥ t_start. A zone spreads only through open cells and open doors: walls hold it
  back, and doors inside it become blocked.
- **Fire:** its cells can't be crossed. A person caught by the fire's edge is moved to
  the nearest cell outside it and counted as "overtaken by fire".
- **Smoke:** speed × the smoke multiplier while in smoke. Each person's time in smoke
  is added up (exposure).
- **Security threat:**
  - Cells inside the danger radius can't be crossed
  - Cells in the avoidance buffer cost 10× in routing, so people avoid them unless
    there's no other way
  - Exits inside the buffer are closed
  - People in the buffer move at speed × the threat multiplier, capped at 6 ft/s
- **Suspicious package:** the cordon can't be crossed, and the chosen areas are
  alarmed at the start time.
- **Blocked exit / structural damage / medical:** the element or area can't be
  crossed from t_start. A medical obstruction clears after its duration.
- **Severe weather:** shelter cells become the destinations in place of exits.
  t50, t90, and t100 become time to shelter.
- **Power outage:** speed × the outage multiplier on the affected levels.
- **Alarm timing:** each area's pre-movement time starts at its own alarm time.
- **Re-routing:** the travel-time maps are rebuilt when an event starts, and each time
  a growing zone expands by another 1 ft. People re-plan their route immediately.
- **Same as baseline:** a scenario with no events gives exactly the baseline results.

### 11. Heat map recording and crush risk
- Every 1 s: density per 5 × 5 ft patch per level = people in the patch ÷ 25 sq ft,
  stored for replay along with each patch's peak
- **Crush-risk hotspot:** a patch at or above 0.35 people/sq ft (the SFPE density at
  which crowds stop moving) for 10 s or longer

## Outputs
Outputs come in two parts: a **live view** while the evacuation runs, and a **final
report** when it ends.

### Live view (during the run)
- **Animation:** the pixel-art people placed on the map walk toward their exits,
  slow down in crowds, wait in line at doors and stairs, go down stairs between
  levels, and disappear as they leave through an exit. With grouped dots the
  screen shows "1 dot = N people".
- **Labels:** every door and stair is labeled on the map (Exit A, B…; Door 1, 2…;
  Stair 1, 2…). Each label shows its current queue length while the run goes.
- **Counters:** clock (min:s), people out, and people remaining (count and %),
  overall and per level.
- **Recording chart:** the people-remaining chart draws in real time like a data
  recorder:
  - A blinking **● REC** light and a running timer
  - The line traces from left to right as time passes
  - Total line, plus one line per level (each can be turned on or off)
  - Toggle between count and %
- **Emergency events:** each event appears on the map at its start time and grows
  as the run goes. A message line names it (e.g. "1:30 Fire started near Exit B").
- **Level picker:** switch which level the animation shows. Counters for every
  level stay visible.
- **Controls:** Pause, Resume, Reset. Animation speed changes only the playback,
  never the results.

### Final report (when the run ends)
The recording stops (**■ STOPPED**) and the report opens.

**1. Evacuation times**
- **t100, everyone out:** shown large, e.g. "4 min 10 s (4.17 min)"
- **t50 and t90:** shown beside it
- **Target badge:** only if a target time was entered. **PASS** if everyone is out
  by the target, **CHECK** if up to 25% over, **FAIL** if more than 25% over or
  anyone is trapped.

**2. Bottleneck map**
- A picture of each level's floor plan, with every door and stair labeled
- Each label is colored by the delay it caused, from low to high, with a legend
- The worst bottleneck is outlined and marked "#1"
- A ranked list beside the map uses the same labels. Columns:
  - Label
  - People through
  - Clear width (ft)
  - Average flow (people/min)
  - Busy % (share of time with a queue)
  - Longest wait (min:s)
  - Last person through (min:s)
- Clicking a row or a label highlights it in both places

**3. People-remaining chart (final)**
- The complete recorded curve
- Dashed markers at t50, t90, and t100
- A target line, if a target time was set
- Lines per level, toggled the same way as in the live view

**4. Congestion heat map replay**
- The replayable heat map (see Features), in Over time and Peak views
- Crush-risk hotspots outlined and listed with their level, location, and duration

**5. Details** (collapsed)
- Walking time (unimpeded) for the nearest and the farthest person; average and
  maximum travel distance
- Time each level was emptied
- NFPA 101 capacity table: route, people, required width, provided width, and pass
  or fail. Labeled "Informational, not a code review."
- Assumptions used:
  - Flow rates
  - Walking speeds
  - Stair table row
  - Pre-movement time
  - Dot group size
  - Target time, if set

**6. Problems**
- Trapped people: how many, and where (click to show on the map)
- Runs that stopped early, and why (120 min limit, or no movement for 60 s)

**6a. Scenario results** (scenario runs only)
- Scenario name and its event list (type, location, start time)
- Baseline vs scenario table:
  - t50, t90, t100 (or time to shelter)
  - The change in time and %
  - People trapped
  - People overtaken by fire
  - Smoke exposure (count, average and maximum time)
  - The #1 bottleneck in each run
  - Crush-risk hotspots

**7. Print report**
- A "Print report" button saves a one-page PDF and opens it in the computer's PDF
  viewer, where planners can print it (see Platform).
- The report includes items 1–4, the NFPA table, the assumptions, and, for scenario runs, the scenario results and event list.
- Header: date, mode, people count

**8. Run history**
- Each finished run's times, badge, and #1 bottleneck are added to the run
  history: the last 5 runs, kept in memory only. It's cleared when the app closes,
  and when a project file is opened or New is chosen. Its own tab is laid out in
  Look and Feel. Scenario runs are labeled with the scenario name.

**9. Excel export**
- An **Export to Excel** button beside **Print report** saves the run being shown in
  the Report tab as an Excel workbook (`.xlsx`), after a Save dialog.
- Sheets:
  - **Summary:** run name and type (baseline or scenario), date, mode, people, dot
    group size, t50 / t90 / t100 (min:s and decimal minutes), target time and badge,
    people trapped, why the run stopped (if it stopped early), walking times, travel
    distances, the time each level emptied, and the planning-estimate disclaimer
  - **Bottlenecks:** the ranked list with every column from the report, plus type,
    level, capacity, and peak queue
  - **Remaining:** every 1 s: time, people remaining (count and %), overall and per level
  - **Flows:** people/min at each door, stair, aisle, and vomitory, averaged over 10 s
  - **NFPA 101:** route, people, required width, provided width, and pass or fail,
    labeled "Informational, not a code review"
  - **Hotspots:** each crush-risk hotspot's level, location, how long it lasted,
    start time, and peak density
  - **Assumptions:** the same list as the report
  - **Scenario** (scenario runs only): the event list, the messages during the run,
    and the baseline vs scenario table
  - **Compare:** every run in the run history, with the same rows as the Compare tab
- Numbers are stored as numbers (not text), so they can be sorted and charted.
  They follow the rounding rules in Look and Feel → Text, and every column header
  names its unit.
- Headers are bold, the header row is frozen, and columns are sized to fit.
- A greyed-out report ("Layout changed — run again") can still be exported; the
  Summary sheet says the layout has changed since that run.

## Look and Feel
The app is called **GETOUT!** (no logo for now). It looks like a 90s computer
program: the windows and menus are styled like Windows 95/98, and the map and
people are 16-bit game-style pixel art. Everything is pixelated but highly
detailed. Edges are crisp, nothing is blurry, and every object has its own shaded
sprite.

### Startup screen
- A very retro boot screen:
  - Text-mode lines type out ("GETOUT! v1.0 … CHECKING EXITS… OK"), with a
    blinking cursor
  - A pixel title card and a short chiptune jingle
  - A **Skip** button
- **Press START** to continue. The jingle starts on that click.
- The app then asks, every time it opens:
  - **Light or Dark** mode (no default; the choice isn't remembered)
  - Take a short tour? **Yes / No thanks**. The tour is optional and can be
    restarted from the Help menu.

### Screen layout
One desktop window, at least 1280 × 800 (see Platform). Four tabs across the top,
each filling the window: **Build → Run → Report → Compare**.

- **Title bar (always visible):**
  - The app name
  - The **FILE** menu (New, Open…, Save, Save As…), a 90s drop-down like Help
  - The **sound on/off** button
  - The light/dark switch
  - The Help menu
- **Window title:** "GETOUT! – file name" (or "Untitled"), with a `*` while there are
  unsaved changes
- **Build tab:**
  - Left: the toolbox (drawing tools, obstacle palette, doors, stairs, people)
  - Center: the map, with the level picker
  - Right: properties of the selected item
  - Bottom: the status bar (cursor position in ft, total people, error and warning counts)
  - **Undo** and **Redo** buttons in the toolbar. No keyboard shortcuts for now.
- **Run tab:**
  - The map large in the center
  - The ● REC chart and counters beside it
  - Run / Pause / Reset and the speed control along the top
  - **Emergency panel** (unlocks after a baseline run): event palette, scenario name,
    a timeline with event icons, and a **Run scenario** button
- **Report tab:** the final report from Outputs, with **Print report** and
  **Export to Excel** at the top
- **Compare tab:** three sub-tabs for the last 5 runs:
  - **Cards:** side-by-side summaries
  - **Table:** all values in rows
  - **Chart:** all 5 people-remaining curves overlaid

### Map and animation
- **View:** flat top-down
  - Mouse-wheel or trackpad zoom, and drag to pan
  - A mini-map in the corner for large layouts
- **People:**
  - Zoomed in: small walking sprites with 2–3 animation frames
  - Zoomed out: dots
- **Wait-time colors:** each person is colored by how long they've been waiting
  - Colorblind-safe scale, from "moving" to "long wait"
  - A legend is always shown
- **Queues:** no extra markers; the line of colored people shows the queue
- **Stadium mode:**
  - The bowl, field, or court is drawn plain, with no turf lines or court markings
  - Planners pick one of 8 stadium color packages (see Inputs). It recolors the
    seats, concourse floors, railings, and trim, but never the wait-time colors.
- **Emergency visuals:**
  - Fire: animated pixel flames
  - Smoke: a drifting grey see-through overlay
  - Security threat: a red striped zone with a dashed buffer outline
  - Suspicious package: a yellow-and-black cordon tape line
  - Shelter areas: blue outline
  - Blocked elements: a red X
  - Medical: a red-cross sprite
  - Power outage: the level goes dark (in light mode too), with only exit signs and
    path lights lit
- **Replay player:** a VCR-style bar (◀◀ ▶ ❚❚ ▶▶) with a timeline and event markers

### Colors
- **Light mode:**
  - Cream base (about #F5EEDC)
  - Darker cream panels with beveled edges
  - Navy title bars and dark brown-grey text
- **Dark mode**, which changes the screen in two ways:
  - **The UI:** the same style in dark greys with light text
  - **The map, at night:**
    - Darker floors
    - Glowing exit signs over every exit
    - Stadium mode only: floodlight towers lighting the bowl, and path lights
      along the aisles and concourses
- **Stadium color packages** (8, generic names):
  - Navy & Gold
  - Crimson & Cream
  - Forest & White
  - Royal & Silver
  - Orange & Black
  - Purple & Gold
  - Teal & Coral
  - Graphite & Lime
- **Status colors** (PASS / CHECK / FAIL, warnings, errors) are colorblind-safe and
  always come with a word or icon

### Text
- **Pixel font** for headings, tabs, and buttons
- **Clean monospace font** for numbers, tables, and inputs
- **Times:** shown as "4 min 10 s", with decimal minutes in smaller text
  (4.17 min)
- **Rounding:** times to 0.01 min, people whole, flows whole people/min, widths to
  0.1 ft
- **Units:** every number shows its unit
- **Tooltips:** every output has an "ⓘ" tooltip with one plain sentence

### Sound
- Retro sound effects:
  - The startup jingle
  - A beep on clicks
  - An alarm when a run starts
  - A chime when everyone is out
  - A warning tone when an emergency event starts
- Sound is **on** by default
- The sound on/off button stays in the title bar, visible on every tab and screen

### Messages
- Errors and warnings appear as 90s-style pop-up dialogs, with an icon, the
  message, and an **OK** button
- Errors that block Run also list each problem and highlight it on the map after OK
- Once the layout is edited, results grey out with "Layout changed — run again"
- Unsaved changes: a 90s pop-up, "Save changes to (file name)?", with **Save**,
  **Don't save**, and **Cancel**
- A project file that can't be opened: an error pop-up naming the problem

### Recording chart
- During a run:
  - A blinking red **● REC** light and a running timer
  - The line traces left to right like a data recorder, on a dark grid
- At the end it switches to **■ STOPPED** and opens the Report tab

### Print report
- A clean, professional deliverable: black on white with standard fonts and no
  retro styling
- Laid out on one page and saved as a PDF, ready to print

## Features
Both features work in Building and Stadium mode.

### Feature 1: Replayable congestion heat map
- Recorded during every run, but not shown live: crowd density in each 5 × 5 ft patch
  on every level, once per second of simulated time
- After the run, the Report tab has a **Replay** player that plays the heat map as a
  changing map:
  - Play, pause, and a draggable timeline
  - Replay speed 1×–20×
  - Level picker
  - Fruin level-of-service legend A–F
  - Two views: **Over time** (density at each moment) and **Peak** (the worst density each patch reached)
  - Timeline markers for t50, t90, t100, and every emergency event
- Works for baseline and scenario runs, so the two can be replayed one after the other

### Feature 2: Emergency scenario simulator
- Unlocks when a baseline run (no events) has finished on the current layout. Editing
  the layout clears the baseline and locks scenarios again.
- In the Run tab's **Emergency** panel, the planner picks events, places them on the
  map, and sets when each starts (time after the alarm). Up to 10 events can be
  stacked in one scenario, which the planner can name.
- **Run scenario** uses the exact same layout, people, and random seed as the
  baseline, so every difference comes from the events.
- Results are reported next to the baseline (see Outputs → Scenario results), and
  each scenario run is added to the Compare tab.
- Event types:

| Event | What it represents | Effect in the simulation |
|---|---|---|
| Fire | A fire starting at a point | A growing zone that can't be crossed; doors and stairs inside it become blocked |
| Smoke | Smoke spreading from a fire or a source | A faster-growing zone that people can walk through, at reduced speed |
| Blocked exit | A door, stair, gate, or vomitory that is locked, jammed, or obstructed | The element becomes blocked at the start time |
| Structural damage | A stair or an area that fails | That stair or drawn area can't be crossed from the start time |
| Security threat | Violence or an active threat at a location | A fixed danger zone: people stay out of it, avoid a buffer around it, don't use exits inside the buffer, and move faster when near it |
| Suspicious package | A suspected device | A cordon zone that can't be crossed; chosen areas (or the whole venue) are alarmed |
| Severe weather | Lightning or a tornado: shelter in place | People go to marked shelter areas instead of the exits |
| Power outage | Lights out on one or more levels | Slower walking on those levels |
| Medical emergency | A person down, or a blocked aisle | A small obstruction for a set duration |
| Alarm timing | A delayed or partial alarm | Each area starts its pre-movement time when its own alarm sounds |

## Validation
Hand calculations ignore walking time: they count only the time to pass through the
controlling bottleneck, N ÷ Fc, plus any pre-movement time.

To compare like with like, the evacuation-time and scenario cases run in
**flow-only test mode** (see Calculations, section 9):
- Walking is instant, so people reach the next bottleneck immediately
- Every bottleneck still limits flow at its Fc
- This mode is only used by the validation script; normal runs never use it

**Tolerance**
- Building cases (flow-only mode): within ±0.02 min of the hand value
- Stadium case (flow-only mode): within ±2%, because the hand calculation does not
  count the aisle stairs
- Unit checks (geometry, constants, input checks): exact match, to the rounding shown

Unless a case says otherwise:
- Building mode, one level, 50 × 50 ft room
- 500 people spread evenly (fixed seed)
- 0 pre-movement time
- Door flow 24 people/ft eff./min
- Effective width = clear width − 1 ft

### A. Evacuation-time cases

| # | Case | Hand calculation | Expected t50 / t90 / t100 (min) |
|---|---|---|---|
| V1 | **Spec case:** one 6 ft exit centered on one wall | Fc = 24 × (6 − 1) = 120 people/min; t = n ÷ 120 for n = 250, 450, 500 | **2.08 / 3.75 / 4.17** |
| V2 | Same as V1 with a 3 ft exit | Fc = 24 × 2 = 48; n ÷ 48 | 5.21 / 9.38 / 10.42 |
| V3 | Two 6 ft exits, centered on opposite walls | Fc = 2 × 120 = 240; 250 people per exit; n ÷ 240 | 1.04 / 1.88 / 2.08 |
| V4 | V1 with pre-movement of 1 min 30 s | V1 + 1.50 | 3.58 / 5.25 / 5.67 |
| V5 | **Two levels:** 500 people on Level 2 (50 × 50 ft); one 4 ft stair, 7/11, 12 ft floor-to-floor; Level 1 room with V1's 6 ft exit | Stair Fc = 18.5 × (4 − 1) = 55.5 people/min, which controls (the exit allows 120); n ÷ 55.5 | 4.50 / 8.11 / 9.01 |
| V6 | **Stadium defaults** at 100% occupancy | Seats = 2 decks × 24 sections × 25 rows × 24 = 28,800. Gates: 8 × 15 ft × 24 = 2,880 people/min → 10.0 min. Vomitories, per deck: 24 × 7 ft × 24 = 4,032 people/min → 3.57 min. Concourse stairs (upper deck, 14,400 people): 8 × 7 ft × 18.5 = 1,036 people/min → **13.90 min**, which controls. Aisle stairs are not counted. | t100 ≈ **13.90**; #1 bottleneck: the concourse stairs |

### B. Emergency-scenario cases

| # | Case | Expected |
|---|---|---|
| S1 | V1 baseline, then a scenario with **no events** | Exactly the same results as the baseline |
| S2 | V3, then a scenario with **Exit B blocked at 0:00** | Same as V1, 2.08 / 3.75 / 4.17: t100 doubles from 2.08 |
| S3 | V1, then a scenario with **the only exit blocked at 0:00** | 500 trapped. The run stops after 60 s with no movement. Badge FAIL (if a target is set). No crash. |
| S4 | Fire: starting radius 5 ft, growth 2 ft/min, started at 1:00 | Radius at 3:30 = 5 + 2 × 2.5 = 10 ft |
| S5 | V1, then a scenario with a power outage (× 0.7) on Level 1 | Same as V1 in flow-only mode, since only walking speed changes |
| S6 | Severe weather: the V1 room's 6 ft exit opens into a marked shelter room | Time to shelter = V1 values, 2.08 / 3.75 / 4.17 |

### C. Unit checks

| # | Check | Expected |
|---|---|---|
| U1 | Effective width for 6 / 3 / 2 ft | 5 / 2 / 1 ft |
| U2 | SFPE stair table: Fsm = k(1 − 2.86 × 0.175)(0.175) for k = 196, 212, 229, 242; flat k = 275 | 17.1, 18.5, 20.0, 21.2; flat 24.0 |
| U3 | Top speed 0.85k ÷ 60 for flat, and for 7/11 stairs | 3.9 ft/s and 3.0 ft/s |
| U4 | Speed vs density, S = 275(1 − 2.86D): D = 0.02, 0.20, 0.35 | 233.75 ft/min (capped at 0.85k), 117.7 ft/min, 0 |
| U5 | Stair geometry for H = 12 ft, 7/11: n = ceil(144 ÷ 7); run = (n − 1) × 11 ÷ 12; length = √(H² + run²) | n = 21, run = 18.33 ft, length = 21.91 ft, 0 intermediate landings |
| U6 | Stair geometry for H = 20 ft, 7/11 | n = 35, 1 intermediate landing |
| U7 | Density limits for the 2,500 sq ft room | Up to 833 people OK; 834 is an error. Up to 500, no warning; 501 gives a warning. |
| U8 | NFPA 101 check (informational) | V1: needs 500 × 0.2 in = 100 in (8.33 ft) vs 6 ft provided → FAIL. V3: 250 × 0.2 = 50 in (4.17 ft) per exit vs 6 ft → PASS. V5 stair: 500 × 0.3 in = 150 in (12.5 ft) vs 4 ft → FAIL |
| U9 | Grouped dots | N = 5,000 → 1 person per dot; N = 28,800 → 6 per dot |
| U10 | Input checks reject: a blank people count, −5, 2.5, "1,000", a 0 ft door, a 0 flow rate, an exit on Level 2 | Each is rejected with a message; nothing is silently changed |
| U11 | Conservation, in every case above | People inside + people out = N at every step |
| U12 | V1 run in **normal mode** (with walking) | t100 is at least the flow-only t100 and no more than 0.5 min longer. This confirms walking adds time, but not too much. |
| U13 | Save, then open: V1, V5, the Stadium preset, and V1 with a 10-event scenario | The opened layout and events are identical to the saved ones, and running them gives identical results |
| U14 | Opening bad project files: not a GETOUT! file, a damaged file, a newer format version, a value outside its range (e.g. a 0 ft door) | Each is refused with a message; the current layout is unchanged |
| U15 | Excel export of V1, read back | Summary shows 2.08 / 3.75 / 4.17; Bottlenecks shows Exit A with 500 people through; Remaining has one row per second of the run |

### How validation is run
- `validation/test_cases.md` holds the tables above, with the hand calculations.
- `validation/run_validation.py`:
  - Runs every case through the app's calculations, without opening a window, using
    `python validation/run_validation.py`
  - Prints PASS or FAIL for each case, with the simulated value next to the
    expected value
  - Nothing is added to the app's screens for validation
- The calculation code (`getout/engine/`) must never import tkinter, so the script
  can run it on its own.
- Per AGENTS.md, it is rerun after every change, and any FAIL is reported.

### Validation results
Results from `python validation/run_validation.py` on December 1, 2026, after Stage 7
(27 passed, 0 failed). Times are in minutes; the tolerances are the ones above.

| # | Case | Expected | Actual | Result |
|---|---|---|---|---|
| V1 | One 6 ft exit | 2.08 / 3.75 / 4.17 | 2.08 / 3.75 / 4.17 | PASS |
| V2 | One 3 ft exit | 5.21 / 9.38 / 10.42 | 5.21 / 9.38 / 10.42 | PASS |
| V3 | Two 6 ft exits, opposite walls | 1.04 / 1.88 / 2.08 | 1.04 / 1.88 / 2.08 | PASS |
| V4 | V1 + 1 min 30 s pre-movement | 3.58 / 5.25 / 5.67 | 3.57 / 5.24 / 5.66 | PASS (within ±0.02) |
| V5 | Two levels, 4 ft stair controls | 4.50 / 8.11 / 9.01 | 4.50 / 8.11 / 9.01 | PASS |
| V6 | Stadium defaults, 28,800 seats | t100 ≈ 13.90; #1 bottleneck the concourse stairs | t100 13.90; #1 bottleneck Stair 7 (concourse stair, 1,800 people) | PASS |
| S2 | V3 with Exit B blocked at 0:00 | 2.08 / 3.75 / 4.17 | 2.08 / 3.75 / 4.17 | PASS |
| S3 | V1 with its only exit blocked | 500 trapped, stops after 60 s, FAIL badge | 500 trapped, stopped "no movement" at 1.00 min, FAIL badge | PASS |
| S4 | Fire radius at 3:30 | 10 ft | 10 ft | PASS |
| U12 | V1 in normal mode (with walking) | t100 between 4.17 and 4.67 | 4.17 | PASS |
| U15 | Excel export of V1, read back | 2.08 / 3.75 / 4.17; Exit A 500 through; one row per second | 2.08 / 3.75 / 4.17; Exit A 500 through; 251 rows (0–250 s) | PASS |

The other cases (V and S cases not listed, U1–U11, U13, U14) also passed; the full
output is printed by the validation script.

**Checked in the app:** I have run these tests myself in the app, and they came out
clean: the app's results matched the expected values above.

## Out of Scope
If something isn't described in this spec, don't build it. Ask first. In particular:

### Data and accounts
- Saving run results, the run history, or the heat map in project files (run again
  instead; results are repeatable)
- Autosave, a recent-files list, or opening a file by double-clicking it
- User accounts, logins, cloud storage, sharing links, or multi-user editing
- Any server or backend; the app runs entirely on the user's computer
- Remembering settings between visits; light/dark mode is asked every time

### Importing and exporting
- Importing floor plans from CAD, PDF, images, BIM/IFC, or maps
- Exports other than the print report PDF and the Excel workbook: no CSV, PNG, JSON
  (beyond the project file), or video
- Importing anything from Excel or CSV back into the app
- Printing anything other than the one-page report

### Platform
- Phones, tablets, and web browsers; macOS and Windows desktops and laptops only
- Linux (it may work, but isn't tested or supported)
- Installers or packaged .exe / .app builds; users run it from source (see Platform)
- Metric units or a units switch; US customary only
- Languages other than English

### Modeling
- Elevators, escalators, ramps, and moving walkways
- People with disabilities, wheelchairs, or different speeds within one run
- Groups that stay together (families), people heading back in, or first responders
  coming in against the flow
- Ingress (fans arriving), ticket gates, and lines to get in
- Anything outside the exits: parking, streets, transit, or crowds outside
- Staff or stewards directing people, PA announcements, or signage choices
- Live data, such as sensors, cameras, or ticket counts
- Automatic layout design: the app does not suggest or create "better" layouts; it
  reports results only
- AI or machine-learning predictions
- 3D or angled views; flat top-down only

### Emergencies
- Real fire and smoke physics (no CFD); zones grow at the rates the planner sets
- Sprinklers, fire suppression, or firefighting
- How a security threat or attacker moves or behaves
- Injuries and casualties beyond the exposure and "overtaken by fire" counts
- Crowd psychology beyond the speed multipliers and alarm timing
- Live weather data or real alarm systems

### Codes and professional use
- A full code review or certification; the NFPA 101 check is informational only
- Occupant-load calculations from code tables, or exit-sign and lighting design
- Any claim that results are code-compliant or engineer-approved

### Look and feel
- A logo, for now
- Keyboard shortcuts, for now
- Real team names, logos, or trademarked colors; the 8 color packages use generic names
- Custom color packages beyond the 8 provided
- Field or court markings; the bowl stays plain

### Other
- Analytics, tracking, ads, or payments

### While building (rules for agents)
- Don't edit `spec_init.xlsx` or `AGENTS.md`, and change `spec.md` only when asked
  (logging in `prompts.md` is still required)
- Don't push to GitHub, deploy, or publish unless asked; commit only when asked
- Don't add features, refactors, or redesigns that weren't requested; note
  suggestions in `prompts.md` instead
- Use only the libraries listed in Platform; ask before adding any other

## Build Plan
### Overview
**GETOUT!** is a desktop (Python / Tkinter) evacuation planner for venue and facility planners,
styled like a 90s computer program: Windows 95/98-style windows, 16-bit pixel art,
a cream light mode, and a night-time dark mode.

1. **Build:** the planner draws a floor plan on a 1 ft grid, one level at a time:
   - Walls, obstacles, interior and exit doors, and stairs that link two levels
   - Or Stadium mode, which generates a seating bowl with up to 5 decks
   - People are placed by brush, by click, spread evenly, or one per seat. That's
     up to 2,000 in Building mode or 100,000 in Stadium mode.
2. **Run:** pixel people walk to the nearest exit, slowing down in crowds (SFPE
   speed–density). They queue at doors and stairs, which each let people through
   at a capped flow rate (24 people/ft/min for doors, the SFPE table for stairs).
   A live "● REC" chart records the people remaining.
3. **Report:**
   - t50, t90, and t100
   - An optional PASS/CHECK/FAIL target badge
   - A labeled bottleneck map with a ranked list
   - The final chart and a replayable congestion heat map
   - The NFPA 101 check (informational)
   - A professional one-page print report
4. **Emergency scenarios:** after a baseline run, the planner adds up to 10 events
   (fire, smoke, blocked exits, a threat, weather, a power outage, …) and re-runs
   the same crowd. The results are compared side by side.
5. **Compare:** the last 5 runs, shown as cards, a table, and overlaid curves.
6. **Files:** the planner saves work as a project file and opens it later, and
   exports a run's results to an Excel workbook.
7. **Validation:** a Python script checks the calculations against hand calculations
   (V1: 500 people through a 6 ft door = 2.08 / 3.75 / 4.17 min), and is rerun
   after every change.

### Build stages
Each stage ends with: the validation cases rerun (from Stage 3 on), a `prompts.md`
entry, and a commit **only when you ask**. You check a stage before the next one
starts.

#### Stage 1: Page layout mockup (no working logic)
**Built:**
- `main.py`, the `getout/` folders, and `requirements.txt` (see Platform)
- The Tkinter window with the full screen layout, and fake placeholder content:
  - Startup boot screen, then Press START, then the Light/Dark and tour prompts
  - The always-visible title bar (name, sound button, light/dark switch, Help)
  - Four tabs: **Build** (toolbox, map area, properties panel, status bar, undo and
    redo), **Run** (map, ● REC chart area, counters, controls, Emergency panel),
    **Report** (each report block as a placeholder), and **Compare** (Cards, Table,
    and Chart sub-tabs)
- The 90s styling: cream and dark themes, beveled panels, pixel font plus monospace
  numbers, and one sample 90s pop-up dialog

**You check:**
- `python main.py` opens the window on macOS (and Windows) at 1280 × 800 or
  larger, and the tabs and sub-tabs switch.
- Light and dark both look right, and the style feels "90s but highly detailed".
- Every panel the spec lists is where you expect it. This is the cheapest point to
  move things around.

#### Stage 2: Build tab: the floor-plan editor
**Built:**
- The 1 ft grid, with zoom, pan, and a mini-map
- Levels: add, rename, set height, pick
- Drawing tools: brush, line, rectangle, fill, eraser, and select/move, with undo
  and redo
- The obstacle palette (general, classroom, office, stadium), which can rotate and
  resize
- Doors: exit or interior, width, blocked toggle, and auto labels
- Stairs: placed once and appearing on both levels, with the SFPE riser/tread row
- People: brush, click, and even spread, with the density limits
- The properties panel, the status bar, every input check and pop-up dialog, and
  the **Validation case** preset

**You check:**
- Load the Validation case preset: a 50 × 50 ft room, a 6 ft exit centered on one
  wall, and 500 people spread evenly.
- Bad inputs are rejected with a message, not silently changed. Try a blank
  people count, −5, 2.5, "1,000", a 0 ft door, and an exit on Level 2.
- Stairs drawn on Level 2 appear on Level 1. Moving them on either level updates
  both. A wall in the footprint gives an error.
- 834 people in the room gives an error, and 501 gives a warning.

#### Stage 3: Calculation engine and validation script (headless)
**Built:**
- The simulation engine in `getout/engine/`, with no tkinter code, so it runs
  without a window:
  - Effective widths and stair geometry
  - Travel-time routing maps across levels
  - SFPE speed–density movement on a 0.1 s step
  - Door and stair flow caps with queues and 50/50 merging
  - The stair table
  - The results: t50, t90, t100, remaining over time, flows, queues, walking times,
    the NFPA check
  - The run checks: conservation, a fixed seed, and stop rules
  - Flow-only test mode
- `validation/test_cases.md` and `validation/run_validation.py`
- The app and the validation script import the same engine package, so they always
  use the same code.

**You check:**
- `python validation/run_validation.py` shows PASS for V1–V5 and U1–U12, with the
  simulated value next to each expected value. Stadium and scenario cases show as
  "not built yet".
- Spot-check one by hand. V1 should print 2.08 / 3.75 / 4.17.

#### Stage 4: Run tab and final report (Building mode end to end)
**Built:**
- The engine connected to the screen
- The live animation: walking sprites when zoomed in and dots when zoomed out,
  wait-time colors with a legend, queues, people going down stairs, and the level
  picker
- Door and stair labels with live queue counts, the counters, and the ● REC chart,
  which switches to ■ STOPPED at the end
- The Report tab: times and the target badge, the bottleneck map and list, the
  final chart, details, and problems
- The print report, the Compare tab with 5-run history, the sound effects and
  mute button, the optional tour, and "Layout changed — run again" greying-out
- `README.md` with the install, run, and validation steps from Platform

**You check:**
- Run the Validation case. People queue at the door, and t100 is a little over
  4.17 min, because walking is on in normal mode.
- The report's numbers match the validation script.
- Widening the door and running again shows both runs in Compare.
- The print report PDF opens in the PDF viewer and looks like a clean black-on-white
  deliverable.
- Following README.md in a fresh virtual environment installs and starts the app.
- Sound plays after START and the mute button always works.

#### Stage 5: Stadium mode
**Built:**
- The bowl generator (shape, decks, sections, rows, seats, aisles, vomitories,
  concourses, stairs, gates) and the 8 color packages
- One person per seat with occupancy %
- Aisle stairs and vomitory rules
- Grouped dots above 5,000 people
- The dark-mode floodlights and path lights
- Speed work so 100,000 people still animate smoothly

**You check:**
- Generate the default stadium. It should have 28,800 seats, and validation case
  V6 should pass (about 13.90 min, limited by the concourse stairs).
- The generated bowl can be edited with the normal tools.
- The screen shows "1 dot = 6 people".
- Each color package recolors the seats and trim, but not the wait-time colors.
- Dark mode shows the stadium lights.

#### Stage 6: Features: heat map replay and emergency scenarios
**Built:**
- Heat map recording (5 × 5 ft patches, every 1 s) and the VCR-style replay player
  (Over time and Peak views, event markers), plus crush-risk hotspots
- The Emergency panel in the Run tab, which unlocks after a baseline run, with all
  10 event types, their pixel visuals, and the warning tone
- Re-routing when an event starts or a zone grows
- Scenario results compared with the baseline, plus scenario entries in the print
  report and Compare tab

**You check:**
- The validation script shows S1–S6 passing, and the full suite is now all PASS.
- Block one of two exits and confirm t100 roughly doubles. Add a fire and watch
  people re-route around it.
- Replay the heat map: drag the timeline, switch between Over time and Peak, and
  check that the event markers line up.
- The scenario-vs-baseline table shows the change in times, the people trapped, and
  smoke exposure.

#### Stage 7: Saving, opening, and Excel export
**Built:**
- `getout/files/`, with no tkinter, so the validation script can test it:
  - `project.py`: saving and opening `.getout` project files (format version, the
    full check before anything changes, packed grids)
  - `excel.py`: the Excel export with every sheet from Outputs → Excel export
- The **FILE** menu (New, Open…, Save, Save As…), the window title with the file
  name and `*`, and the "Save changes?" pop-ups on New, Open, and closing
- The **Export to Excel** button in the Report tab
- openpyxl added to `requirements.txt` and the Platform library list; `README.md`
  updated
- Validation checks U13–U15

**You check:**
- Build or load a layout with a scenario, save it, quit, start the app again, and
  open the file: everything is back, and Run gives the same numbers as before.
- Opening a damaged or hand-edited file shows a clear message and leaves the current
  work untouched.
- Closing with unsaved changes asks first.
- Export the Validation case run: it opens in Excel with 2.08 / 3.75 / 4.17 on the
  Summary sheet, and every column header has its unit.
- Export a scenario run: the Scenario and Compare sheets show it next to the baseline.
- `python validation/run_validation.py` passes every case, including U13–U15.
