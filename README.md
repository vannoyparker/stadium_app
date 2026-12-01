# GETOUT!

**GETOUT!** is a desktop evacuation planner. Draw a floor plan, place people,
and press **Run**. Pixel-art people walk to the nearest exit and queue at doors
and stairs, and the app reports how long it takes for 50%, 90%, and 100% of
them to get out. It also shows where the bottlenecks are. Change a door or the
layout, run again, and compare the results side by side.

It looks like a 90s computer program: Windows 95/98-style windows and 16-bit pixel
art, with a cream light mode and a night-time dark mode.

> **Planning estimates only.** Results come from a simplified walking and
> door-flow model (SFPE speed–density, 24 people per foot of effective door
> width per minute). They do not replace a code-compliant egress analysis
> (for example NFPA 101 / IBC).

## Requirements

- macOS 13 or later, or Windows 10 / 11
- Python 3.11 or later, with Tk 8.6 or later
  - macOS: use the [python.org](https://www.python.org/downloads/) installer or
    Homebrew Python (`brew install python python-tk`), not the Apple system Python
  - Windows: the python.org installer, with "tcl/tk and IDLE" checked (the default)
- A screen at least 1280 × 800

Python packages (installed by the steps below, pinned in `requirements.txt`):
numpy, Pillow, matplotlib, pygame-ce (sound only), and openpyxl (the Excel export).

## Install and run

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

If sound can't start (no audio device, or pygame-ce missing), the app stays
silent and everything else still works.

## Quick start

1. Click **Press START**, pick **Light** or **Dark**, and take the optional tour.
2. On the **Build** tab, click **PRESETS → VALIDATION CASE**. This loads a
   50 × 50 ft room with one 6 ft exit and 500 people spread evenly.
3. Go to the **Run** tab. Optionally type a target time (e.g. `5`), then press
   **▶ RUN**. Use the speed slider (1×–20×) to change the playback speed; it
   doesn't change the results.
4. When everyone is out, the **Report** tab opens. It shows:
   - t50 / t90 / t100
   - the PASS / CHECK / FAIL badge (if you set a target)
   - the bottleneck map and ranked list
   - the people-remaining chart
   - the details (including the informational NFPA 101 check)

   **PRINT REPORT** saves a one-page PDF and opens it for printing.
5. Back on **Build**, select the exit (Select tool), widen it, and run again.
   Both runs appear on the **Compare** tab.

Stadium mode:
1. On the **Build** tab, click **PRESETS → STADIUM** for the default bowl: 2 decks,
   28,800 seats, one person per seat. Or switch **MODE** to **STADIUM**, set up the
   bowl in the **STADIUM** box (shape, decks, sections, rows, aisles, vomitories,
   concourses, stairs, gates, and one of 8 color packages), press **GENERATE BOWL**,
   then **PER SEAT** to fill the seats at the occupancy you enter.
2. Every part of the bowl can be edited with the normal tools afterward.
3. Above 5,000 people, each dot on the map stands for a group; the screen shows
   "1 dot = N people". The calculations always count every person.

Emergency scenarios and the heat map:
1. After a normal (baseline) run, the **Emergency** panel at the bottom of the **Run**
   tab unlocks. Pick an event (fire, smoke, blocked exit, structural damage, security
   threat, suspicious package, severe weather, power outage, medical emergency, alarm
   timing), place it on the map, and set when it starts in the **EVENT** box. Stack up
   to 10, name the scenario, and press **RUN SCENARIO**.
2. The **Report** tab compares the scenario with the baseline (block 6a), and every run
   gets a **Replay** of its congestion heat map (block 4): play, pause, drag the
   timeline, and switch between **Over time** and **Peak**. Crush-risk hotspots are
   outlined and listed.
3. Editing the layout locks scenarios again until the next baseline run.

Saving, opening, and Excel:
1. **FILE** (title bar) → **Save** / **Save As…** saves your work as a `.getout`
   project file: the whole layout, the stadium settings, walking speed and
   pre-movement, and the scenario's events. Run results aren't saved; open the file
   and press **▶ RUN** to get the same numbers again.
2. **FILE → Open…** opens a project; **New** starts a blank one. Both ask first if
   there are unsaved changes (the window title shows a `*`).
3. **Report → EXPORT TO EXCEL** saves the run being shown as an `.xlsx` workbook:
   Summary, Bottlenecks, Remaining (every second), Flows, NFPA 101, Hotspots,
   Assumptions, Scenario (scenario runs), and Compare (every run so far).

Mouse controls on the maps:
- Wheel or trackpad: zoom.
- Build tab: right-drag pans (Control-drag on macOS).
- Run tab: any drag pans.

## Validation

The calculations are checked against hand calculations (for example 500 people
through a 6 ft door: 2.08 / 3.75 / 4.17 min): evacuation times V1–V6 (building and
stadium), emergency scenarios S1–S6, and unit checks U1–U15 (including saving,
opening, and the Excel export). Run:

```
python validation/run_validation.py
```

It prints PASS or FAIL for each case, with the simulated value next to the
expected value. The cases and hand calculations are in
[`validation/test_cases.md`](validation/test_cases.md).

## Project layout

```
main.py              start the app
getout/engine/       calculations (pure Python + numpy, no screen code)
getout/files/        saving and opening project files, and the Excel export
getout/ui/           Tkinter screens
getout/assets/       pixel font, sprites, sounds
validation/          validation cases and script
spec.md              the full specification
```
