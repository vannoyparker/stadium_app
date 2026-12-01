# Prompt Log

## 2026-11-30 — Review the project folder
**Asked:** Read through everything in the folder and report what's there.

**Changed:** Created this `prompts.md` file (it didn't exist yet). No other files were changed. `spec.md`, `spec_init.xlsx`, and `AGENTS.md` were only read.

**Worked?** Yes. All three files were read in full, and the findings were reported in chat. I couldn't rerun the validation cases because no app code or `validation/` folder exists yet.

**Suggestions noted (not acted on):**
- `spec_init.xlsx` Validation sheet gives 3.47 min, using the full 6 ft door width. `spec.md` V1 gives 4.17 min, using the 5 ft effective width. Pick one as the reference before Stage 3.
- `spec_init.xlsx` says 100–2,000 people; `spec.md` says 1–2,000.
- S6 (shelter room behind the exit) conflicts with the baseline input checks: an "exit" has to lead outside, and every person needs a path to an exit.
- The default stadium's aisle-stair tread (33 in ÷ 2 steps = 16.5 in) falls outside the SFPE table, so the "outside the table" warning would fire on the default stadium.
- The 1 ft grid vs sub-foot sizes (20 in seats, 33 in row depth, possibly fractional door widths) isn't resolved.
- Stadium maximums (5 decks × 60 sections × 60 rows × 100 seats) can exceed the 100,000-person cap with "one per seat". There's no rule for that case.

## 2026-11-30 — Switch to a Tkinter desktop app; add a Platform section
**Asked:** Update the spec: the app will be a desktop app built with Tkinter instead of a web page. Add a detailed Platform section.

**Choices (from questions):** Edit spec.md only. Target macOS and Windows. Common pip packages are allowed. Shared on GitHub with a README; run from source (`python main.py`), no packaged .exe or .app.

**Changed (spec.md only):**
- New `## Platform` section after Purpose. It covers supported systems (macOS 13+, Windows 10/11, Python 3.11+, Tk 8.6+, a 1280 × 800 minimum window); a library table (tkinter/ttk, numpy, Pillow, matplotlib, pygame mixer, optional tkextrafont) with fallbacks; the project folder structure, with an engine that never imports tkinter; drawing and speed; a background worker thread with a queue and `after()`; the Win95 look; mouse and trackpad handling; sound; the print report as a PDF; install and run steps for macOS and Windows; and GitHub distribution.
- Rewrote every browser or web mention: Purpose, the Startup jingle note, Screen layout, map zoom, both print report sections, How validation is run (now `python validation/run_validation.py`), Out of Scope (no browser, Linux unsupported, no installers, only the listed libraries), and the Build Plan overview and Stages 1, 3, and 4 (main.py instead of index.html, a Python engine and validation script, README.md and requirements.txt).
- The calculations, validation numbers, and test tables are unchanged.

**Worked?** Yes. A grep for browser/html/js/node/web/px finds only the two intended "not a browser" lines. spec_init.xlsx and AGENTS.md were not touched. Validation couldn't be rerun because no code exists yet.

**Suggestions noted (not acted on):** pygame is a large install just for sound. If it causes trouble, a smaller audio library could replace it (ask first).
