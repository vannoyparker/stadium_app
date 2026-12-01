# GETOUT! validation cases

Run them with:

```
python validation/run_validation.py
```

Hand calculations ignore walking time. They count only the time to pass through
the controlling bottleneck, N ÷ Fc, plus any pre-movement time. So the
evacuation-time and scenario cases run in **flow-only test mode**: walking is
instant, people reach the next bottleneck immediately, and every bottleneck still
limits flow at its Fc. Normal runs never use this mode.

**Tolerance**
- Building cases (flow-only mode): within ±0.02 min of the hand value
- Stadium case (flow-only mode): within ±2%, because the hand calculation does not
  count the aisle stairs
- Unit checks (geometry, constants, input checks): exact match, to the rounding shown

**Defaults unless a case says otherwise:** Building mode, one level, a 50 × 50 ft
room, 500 people spread evenly (fixed seed), 0 pre-movement time, door flow 24
people/ft eff./min, effective width = clear width − 1 ft.

**How the cases are built:** the 50 × 50 ft room is a 52 × 52 ft floor with 1 ft
walls around it. Exits are centered on the bottom wall; V3's second exit is
centered on the top wall.

## A. Evacuation-time cases

| # | Case | Hand calculation | Expected t50 / t90 / t100 (min) |
|---|---|---|---|
| V1 | **Spec case:** one 6 ft exit centered on one wall | Fc = 24 × (6 − 1) = 120 people/min; t = n ÷ 120 for n = 250, 450, 500 | **2.08 / 3.75 / 4.17** |
| V2 | Same as V1 with a 3 ft exit | Fc = 24 × 2 = 48; n ÷ 48 | 5.21 / 9.38 / 10.42 |
| V3 | Two 6 ft exits, centered on opposite walls | Fc = 2 × 120 = 240; 250 people per exit; n ÷ 240 | 1.04 / 1.88 / 2.08 |
| V4 | V1 with pre-movement of 1 min 30 s | V1 + 1.50 | 3.58 / 5.25 / 5.67 |
| V5 | **Two levels:** 500 people on Level 2 (50 × 50 ft); one 4 ft stair, 7/11, 12 ft floor-to-floor; Level 1 room with V1's 6 ft exit | Stair Fc = 18.5 × (4 − 1) = 55.5 people/min, which controls (the exit allows 120); n ÷ 55.5 | 4.50 / 8.11 / 9.01 |
| V6 | **Stadium defaults** at 100% occupancy | Seats = 2 × 24 × 25 × 24 = 28,800. Gates 8 × 15 × 24 = 2,880/min → 10.0 min. Vomitories per deck 24 × 7 × 24 = 4,032/min → 3.57 min. Concourse stairs (upper deck, 14,400 people): 8 × 7 × 18.5 = 1,036/min → **13.90 min**, which controls. | t100 ≈ **13.90** (±2%); 28,800 seats; 1 dot = 6 people; #1 bottleneck: the concourse stairs |

**How V6 is built:** the Stadium preset (generator defaults, one person per seat at
100%). Each deck is one level; the 24 sections per deck are dealt to the four sides in
groups of 3 (9 / 9 / 3 / 3), so each of the 8 concourse stairs and 8 gates sits at the
center of its own 3 sections and carries an equal share (1,800 people per stair,
3,600 per gate). People walk along their row to the nearest aisle (aisle stairs:
4 ft, 2 steps of 7 in per row, the 7/11 table row, 55.5 people/min each), down to the
cross-aisle, through a vomitory (8 ft, 168 people/min), then to a stair or gate. The
script also checks that the #1 bottleneck (ranked by people through ÷ capacity) is a
concourse stair.

## B. Emergency-scenario cases

| # | Case | Expected |
|---|---|---|
| S1 | V1 baseline, then a scenario with **no events** | Exactly the same results as the baseline |
| S2 | V3, then **Exit B blocked at 0:00** | Same as V1, 2.08 / 3.75 / 4.17 |
| S3 | V1, then **the only exit blocked at 0:00** | 500 trapped; the run stops after 60 s with no movement; badge FAIL (if a target is set); no crash |
| S4 | Fire: starting radius 5 ft, growth 2 ft/min, started at 1:00 | Radius at 3:30 = 5 + 2 × 2.5 = 10 ft |
| S5 | V1, then a power outage (× 0.7) on Level 1 | Same as V1 in flow-only mode |
| S6 | Severe weather: the V1 room's 6 ft exit opens into a marked shelter room | Time to shelter = 2.08 / 3.75 / 4.17 |

## C. Unit checks

| # | Check | Expected |
|---|---|---|
| U1 | Effective width for 6 / 3 / 2 ft | 5 / 2 / 1 ft |
| U2 | Fsm = k(1 − 2.86 × 0.175)(0.175) for k = 196, 212, 229, 242; flat k = 275 | 17.1, 18.5, 20.0, 21.2; flat 24.0 |
| U3 | Top speed 0.85k ÷ 60 for flat, and for 7/11 stairs | 3.9 ft/s and 3.0 ft/s |
| U4 | S = 275(1 − 2.86D) for D = 0.02, 0.20, 0.35 | 233.75 ft/min (capped at 0.85k), 117.7 ft/min, 0 |
| U5 | Stair geometry, H = 12 ft, 7/11: n = ceil(144 ÷ 7); run = (n − 1) × 11 ÷ 12; length = √(H² + run²) | n = 21, run = 18.33 ft, length = 21.91 ft, 0 intermediate landings |
| U6 | Stair geometry, H = 20 ft, 7/11 | n = 35, 1 intermediate landing |
| U7 | Density limits for the 2,500 sq ft room | Up to 833 people OK; 834 is an error. Up to 500, no warning; 501 gives a warning. |
| U8 | NFPA 101 check (informational) | V1: 500 × 0.2 in = 100 in (8.33 ft) vs 6 ft → FAIL. V3: 250 × 0.2 = 50 in (4.17 ft) per exit vs 6 ft → PASS. V5 stair: 500 × 0.3 in = 150 in (12.5 ft) vs 4 ft → FAIL |
| U9 | Grouped dots | N = 5,000 → 1 person per dot; N = 28,800 → 6 per dot |
| U10 | Input checks reject a blank people count, −5, 2.5, "1,000", a 0 ft door, a 0 flow rate, an exit on Level 2 | Each is rejected with a message; nothing is silently changed |
| U11 | Conservation, in every case above | People inside + people out = N at every step (and the same layout gives the same result twice) |
| U12 | V1 run in **normal mode** (with walking) | t100 is at least the flow-only t100 and no more than 0.5 min longer |

**How the scenario cases are built:** each runs the baseline layout through the same
engine with a list of events (flow-only mode). S1 runs V1 with an empty event list and
compares every exit time. S3 also checks the run stops after 60 s with no movement
(within one 0.1 s step) and the badge is FAIL against a 5 min target. S6 is a 52 × 80 ft
floor: the V1 room on top, and below it a shelter room behind the room's 6 ft door
(the shelter room has its own exit so the baseline layout is valid); severe weather at
0:00 marks the shelter room, and people count as safe once through the door.

