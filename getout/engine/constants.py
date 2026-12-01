"""Input ranges, defaults, and tables from spec.md (all US customary units).

This is the one place these numbers live; the UI and the checks both read them.
"""

# ---- grid and levels ----
FLOOR_MIN_FT = 10
FLOOR_MAX_FT = {"building": 600, "stadium": 1200}
FLOOR_DEFAULT_FT = (60, 40)            # width x depth, Building mode
LEVELS_MAX = 12
HEIGHT_RANGE_FT = (8, 40)
HEIGHT_DEFAULT_FT = {"building": 12, "stadium": 20}
BRUSH_RANGE_FT = (1, 20)
BRUSH_DEFAULT_FT = 3

# ---- doors ----
DOOR_WIDTH_RANGE_FT = (2, 20)
DOOR_WIDTH_DEFAULT_FT = 3
FLOW_RANGE = (1, 40)                   # people / ft of effective width / min
DOOR_FLOW_DEFAULT = 24
EDGE_LOSS_FT = 1.0                     # effective width = clear width - 1 ft (6 in each side)

# ---- stairs ----
STAIR_WIDTH_RANGE_FT = (3, 20)
STAIR_WIDTH_DEFAULT_FT = 4
STAIR_SPEED_RANGE_FPS = (0.5, 4)
LANDING_EVERY_FT = 12                  # IBC 1011.8: at most 12 ft of rise between landings
LANDING_TRAVEL_FT = 4                  # each intermediate landing adds 4 ft of travel

# SFPE stair table: riser / tread (in), k (ft/min), max speed 0.85k (ft/s), max flow Fsm.
SFPE_STAIRS = [
    {"label": "7.5 / 10 in", "riser": 7.5, "tread": 10, "k": 196, "speed": 2.8, "flow": 17.1},
    {"label": "7 / 11 in", "riser": 7.0, "tread": 11, "k": 212, "speed": 3.0, "flow": 18.5},
    {"label": "6.5 / 12 in", "riser": 6.5, "tread": 12, "k": 229, "speed": 3.2, "flow": 20.0},
    {"label": "6.5 / 13 in", "riser": 6.5, "tread": 13, "k": 242, "speed": 3.4, "flow": 21.2},
]
SFPE_DEFAULT_ROW = 1                   # 7 / 11 in

# ---- people ----
PEOPLE_MAX = {"building": 2000, "stadium": 100000}
WALK_SPEED_RANGE_FPS = (0.5, 6)
WALK_SPEED_DEFAULT_FPS = 3.9
PREMOVE_RANGE_MIN = (0, 15)
DENSITY_ERROR_SQFT = 3                 # error above 1 person per 3 sq ft
DENSITY_WARN_SQFT = 5                  # warning above 1 person per 5 sq ft
SPREAD_SEED = 220                      # fixed seed, so even spread is the same every time

# ---- obstacles ----
OBSTACLE_SIZE_RANGE_FT = (1, 100)

# A rate or speed is "far from its default" outside 50%-150% of it (warning only).
FAR_LOW, FAR_HIGH = 0.5, 1.5

# Obstacle palette: name -> (category, default width ft, default depth ft)
OBSTACLES = {
    # General
    "Column": ("General", 2, 2),
    "Stair core / shaft": ("General", 10, 10),
    "Planter": ("General", 3, 3),
    "Bench": ("General", 6, 2),
    "Vending machine": ("General", 3, 3),
    "Water fountain": ("General", 2, 2),
    "Trash can": ("General", 2, 2),
    # Classroom
    "Student desk": ("Classroom", 2, 2),
    "Table": ("Classroom", 6, 3),
    "Chair row": ("Classroom", 12, 2),
    "Teacher desk": ("Classroom", 5, 3),
    "Podium": ("Classroom", 2, 2),
    "Lab bench": ("Classroom", 8, 3),
    "Cabinet": ("Classroom", 3, 2),
    # Office
    "Workstation / cubicle": ("Office", 6, 6),
    "Partition": ("Office", 6, 1),
    "Conference table": ("Office", 10, 4),
    "Filing cabinet": ("Office", 2, 2),
    "Copier": ("Office", 3, 3),
    "Reception desk": ("Office", 8, 3),
    # Assembly / stadium
    "Fixed seat row": ("Assembly / stadium", 20, 3),
    "Railing": ("Assembly / stadium", 10, 1),
    "Concession stand": ("Assembly / stadium", 12, 6),
    "Merchandise kiosk": ("Assembly / stadium", 8, 8),
    "Bar counter": ("Assembly / stadium", 16, 3),
    "Turnstile bank": ("Assembly / stadium", 12, 4),
    "Security screening lane": ("Assembly / stadium", 4, 12),
    "Barrier / stanchion line": ("Assembly / stadium", 12, 1),
    "Camera platform": ("Assembly / stadium", 8, 8),
    "Stage": ("Assembly / stadium", 30, 16),
}
OBSTACLE_CATEGORIES = ["General", "Classroom", "Office", "Assembly / stadium"]

# ---- stadium mode (generator) ----
# Each setting: (low, high, default, whole number?, unit)
STADIUM_SHAPES = {
    "bowl": {"label": "Football / soccer bowl", "field": (360, 160)},    # NFL field with end zones
    "arena": {"label": "Basketball / hockey arena", "field": (200, 85)},  # hockey rink (fits a basketball court)
}
STADIUM_DEFAULT_SHAPE = "bowl"
FIELD_RANGE_FT = (20, 800)
STADIUM_RANGES = {
    "decks": (1, 5, 2, True, ""),
    "sections": (4, 60, 24, True, ""),
    "rows": (5, 60, 25, True, ""),
    "seats": (2, 100, 24, True, ""),              # seats between aisles
    "seat_width": (18, 24, 20, False, "in"),
    "row_depth": (30, 40, 33, False, "in"),
    "row_rise": (4, 32, 14, False, "in"),
    "aisle_width": (3, 10, 4, False, "ft"),
    "voms": (0, 2, 1, True, ""),                  # vomitories per section
    "vom_width": (4, 20, 8, False, "ft"),
    "concourse": (20, 80, 40, False, "ft"),
    "stairs": (1, 40, 8, True, ""),               # stairs between concourses
    "stair_width": (3, 20, 8, False, "ft"),
    "gates": (2, 40, 8, True, ""),
    "gate_width": (4, 40, 16, False, "ft"),
    "occupancy": (1, 100, 100, False, "%"),
}
GATE_WIDTH_RANGE_FT = (4, 40)
VOM_WIDTH_RANGE_FT = (4, 20)
AISLE_STEP_MAX_IN = 8                  # each seating row is split into equal steps of at most 8 in
FIELD_APRON_FT = 10                    # open strip between the field and the railing

# 8 stadium color packages: seats, seat trim, railings, concourse floor tint
COLOR_PACKAGES = {
    "Navy & Gold": ("#1F3A7A", "#E0B341"),
    "Crimson & Cream": ("#9E1B32", "#F3E9D2"),
    "Forest & White": ("#1E6B3A", "#F4F4F0"),
    "Royal & Silver": ("#2B4BB8", "#B8BCC2"),
    "Orange & Black": ("#E8641B", "#1C1C1C"),
    "Purple & Gold": ("#5B2C91", "#E0B341"),
    "Teal & Coral": ("#0F8B8D", "#F2765B"),
    "Graphite & Lime": ("#3A3D42", "#A4D233"),
}
COLOR_DEFAULT = "Navy & Gold"

# NFPA 101 (12.2.5.5.5) rows with aisles at both ends: at most 100 seats, and a clear
# width between rows of 12 in plus 0.3 in per seat beyond 14 (need never exceed 22 in).
NFPA_ROW_MAX_SEATS = 100
NFPA_ROW_CLEAR_BASE_IN = 12
NFPA_ROW_CLEAR_PER_SEAT_IN = 0.3
NFPA_ROW_CLEAR_CAP_IN = 22
SEAT_DEPTH_IN = 18                     # assumed depth of a seat (tip-up seat, measured down); model choice

# ---- emergency scenarios ----
EVENTS_MAX = 10
EVENT_START_RANGE_MIN = (0, 60)        # start time after the alarm
ALARM_RANGE_MIN = (0, 15)              # alarm timing events
EVENT_NAMES = {
    "fire": "Fire", "smoke": "Smoke", "blocked": "Blocked exit", "structural": "Structural damage",
    "threat": "Security threat", "package": "Suspicious package", "weather": "Severe weather",
    "power": "Power outage", "medical": "Medical emergency", "alarm": "Alarm timing",
}
# event parameter: (low, high, default, unit)
EVENT_PARAMS = {
    "fire": {"r0": (1, 50, 5, "ft"), "growth": (0, 10, 2, "ft/min")},
    "smoke": {"r0": (1, 100, 10, "ft"), "growth": (0, 30, 10, "ft/min"), "mult": (0.1, 1.0, 0.7, "×")},
    "threat": {"radius": (5, 200, 30, "ft"), "buffer": (0, 300, 50, "ft"), "mult": (1.0, 2.0, 1.3, "×")},
    "package": {"radius": (10, 500, 100, "ft")},
    "power": {"mult": (0.1, 1.0, 0.7, "×")},
    "medical": {"size": (1, 10, 3, "ft"), "duration": (0, 30, 5, "min")},
}
SMOKE_MULT = {"light": 0.7, "heavy": 0.3}
THREAT_BUFFER_COST = 10                # routing cost multiplier inside a threat's avoidance buffer
THREAT_SPEED_CAP_FPS = 6.0

# ---- heat map ----
HEAT_PATCH_FT = 5
CRUSH_DENSITY = 0.35                   # people / sq ft: the SFPE density at which crowds stop
CRUSH_SECONDS = 10
