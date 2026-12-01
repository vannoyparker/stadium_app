"""Effective widths and stair geometry (spec.md, Calculations section 1)."""

import math

from .constants import EDGE_LOSS_FT, LANDING_EVERY_FT, LANDING_TRAVEL_FT, SFPE_STAIRS

_EPS = 1e-9


def effective_width(clear_width_ft):
    """We = clear width - 1 ft (6 in each side)."""
    return clear_width_ft - EDGE_LOSS_FT


def stair_geometry(height_ft, row_index):
    """Stair geometry from floor-to-floor height H (ft) and an SFPE table row.

    risers     n = ceil(12 H / R)
    run        (n - 1) T / 12 ft
    slope      sqrt(H^2 + run^2) ft
    landings   ceil(H / 12) - 1, each adding 4 ft of travel (and of footprint)
    travel     slope + 4 ft per landing
    footprint  ceil(run + 4 ft per landing), whole feet on the 1 ft grid
    """
    row = SFPE_STAIRS[row_index]
    risers = math.ceil(12 * height_ft / row["riser"] - _EPS)
    run = (risers - 1) * row["tread"] / 12
    landings = max(0, math.ceil(height_ft / LANDING_EVERY_FT - _EPS) - 1)
    slope = math.hypot(height_ft, run)
    return {
        "risers": risers,
        "run_ft": run,
        "landings": landings,
        "slope_ft": slope,
        "travel_ft": slope + LANDING_TRAVEL_FT * landings,
        "footprint_ft": math.ceil(run + LANDING_TRAVEL_FT * landings - _EPS),
    }


def cells_for_width(width_ft):
    """Grid cells a door or stair of this clear width covers (1 ft cells, rounded up)."""
    return max(1, math.ceil(width_ft - _EPS))
