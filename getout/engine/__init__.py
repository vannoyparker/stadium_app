"""The calculation engine: layout data, input checks, routing, and the simulation.

Pure Python + numpy. It must never import tkinter or anything in getout.ui,
so validation/run_validation.py can run it without opening a window.

  constants.py  input ranges, defaults, SFPE stair table, obstacle palette
  geometry.py   effective width, stair geometry
  speed.py      SFPE speed-density, Fsm, top speed, dot group size
  inputs.py     checking typed numbers
  layout.py     levels, walls, doors, stairs, obstacles, people
  checks.py     input checks (errors block Run, warnings let it run)
  routing.py    travel-time maps and bottlenecks
  simulate.py   the 0.1 s simulation, flow-only test mode, results
"""
