"""Display formatting, per the spec's Text rules (times to 0.01 min, US units)."""


def min_sec(minutes):
    """4.26 -> '4 min 16 s'."""
    total = round(minutes * 60)
    return f"{total // 60} min {total % 60} s"


def decimal(minutes):
    """4.26 -> '(4.26 min)'."""
    return f"({minutes:.2f} min)"


def clock(minutes):
    """2.5 -> '02:30'."""
    total = round(minutes * 60)
    return f"{total // 60:02d}:{total % 60:02d}"
