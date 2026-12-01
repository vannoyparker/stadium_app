"""SFPE speed-density relation and related constants (spec.md, Calculations 3, 5, 7)."""

import math

FLAT_K = 275.0          # ft/min on flat floors, corridors, doors, vomitories
SPEED_A = 2.86          # S = k (1 - 2.86 D), D in people / sq ft
FREE_CAP = 0.85         # below D = 0.05, S is capped at 0.85 k
STOP_DENSITY = 0.35     # S = 0 here: the crowd has stopped
OPTIMUM_DENSITY = 0.175  # density of maximum flow
DOTS_MAX = 5000         # above this many people, each dot stands for a group


def sfpe_speed(k, density):
    """Walking speed (ft/min) at a crowd density (people/sq ft)."""
    s = k * (1 - SPEED_A * density)
    return max(0.0, min(FREE_CAP * k, s))


def top_speed_fps(k):
    """0.85 k, in ft/s."""
    return FREE_CAP * k / 60


def max_specific_flow(k):
    """Fsm = k (1 - 2.86 x 0.175) x 0.175, people / ft effective width / min."""
    return k * (1 - SPEED_A * OPTIMUM_DENSITY) * OPTIMUM_DENSITY


def k_for_top_speed(speed_fps):
    """The k that gives this top speed (so a planner's walking speed scales the curve)."""
    return speed_fps * 60 / FREE_CAP


def group_size(n_people):
    """People per dot: g = ceil(N / 5000), at least 1."""
    return max(1, math.ceil(n_people / DOTS_MAX))
