"""What the Charts tab of Statistics can draw: the car's readings, the bands they share, the strips of
events and the ready-made views. No database here; db_reader reads the columns named in it.

A band holds one quantity, not one unit: range and odometer are both kilometres, and on one scale a
300 km range would vanish under a 12,000 km odometer.
"""
import re
from typing import NamedTuple

import units


class Param(NamedTuple):
    key: str        # in the address
    label: str      # translation key of its name
    tip: str        # translation key of the sentence in its ⓘ
    band: str       # the quantity: the lines of one band share its scale
    column: str     # an SQL expression over positions, or "ha:<kind>" for a Home Assistant sample
    slow: bool      # changes slowly, so a gap is bridged by a faint dashed line instead of left open
    dec: int        # decimals in the hover box, in metric
    color: str      # #rrggbb
    group: str      # translation key of its heading in the list to add from


PARAMS = (
    Param("soc", "soc", "charts_tip_soc", "pct", "soc", True, 1, "#22c55e", "charts_group_battery"),
    Param("power", "charts_battery_power", "chart_power_help", "power",
          "charge_voltage_v * charge_current_a / 1000.0", False, 1, "#f87171", "charts_group_battery"),
    Param("voltage", "voltage", "charts_tip_voltage", "voltage", "charge_voltage_v", False, 0, "#fbbf24",
          "charts_group_battery"),
    Param("current", "current_a", "charts_tip_current", "current", "charge_current_a", False, 1, "#fb7185",
          "charts_group_battery"),
    Param("battery_temp", "battery_temp", "chart_battery_temp_help", "temp", "battery_min_temp", True, 0,
          "#facc15", "charts_group_battery"),
    Param("wallbox", "wb_series_wallbox", "charts_tip_wallbox", "power", "ha:wallbox_power_kw", False, 2,
          "#34d399", "events_group_charging"),
    Param("time_to_full", "time_remaining", "chart_time_remaining_help", "minutes", "remaining_charge_min",
          False, 0, "#f472b6", "events_group_charging"),
    Param("speed", "speed", "charts_tip_speed", "speed", "speed_kmh", False, 0, "#38bdf8", "events_group_driving"),
    Param("outside_temp", "outside_temp_label", "chart_outside_temp_help", "temp", "outside_temp", True, 1,
          "#7dd3fc", "charts_group_temperatures"),
    Param("cabin_temp", "temp_cabin", "charts_tip_cabin", "temp", "inside_temp", True, 1, "#f97316",
          "charts_group_temperatures"),
    Param("climate_target", "ac_target", "charts_tip_climate_target", "temp", "climate_target_temp", True, 1,
          "#fdba74", "charts_group_temperatures"),
    Param("tyre_fl", "tyre_fl", "charts_tip_tyre", "pressure", "tire_fl_bar", True, 2, "#60a5fa", "tyre_pressure"),
    Param("tyre_fr", "tyre_fr", "charts_tip_tyre", "pressure", "tire_fr_bar", True, 2, "#a78bfa", "tyre_pressure"),
    Param("tyre_rl", "tyre_rl", "charts_tip_tyre", "pressure", "tire_rl_bar", True, 2, "#2dd4bf", "tyre_pressure"),
    Param("tyre_rr", "tyre_rr", "charts_tip_tyre", "pressure", "tire_rr_bar", True, 2, "#f9a8d4", "tyre_pressure"),
    Param("range", "range", "charts_tip_range", "range", "range_km", True, 0, "#a78bfa", "charts_group_distance"),
    Param("fuel_range", "reev_fuel_range", "charts_tip_fuel_range", "range", "fuel_range_km", True, 0, "#fb923c",
          "charts_group_distance"),
    Param("combined_range", "reev_combined_range", "charts_tip_combined_range", "range", "combined_range_km", True,
          0, "#c4b5fd", "charts_group_distance"),
    Param("odometer", "odometer", "charts_tip_odometer", "odometer", "odometer_km", True, 0, "#94a3b8",
          "charts_group_distance"),
    Param("fuel_pct", "reev_fuel_level", "charts_tip_fuel_pct", "pct", "fuel_level_pct", True, 0, "#fb923c",
          "charts_group_fuel"),
    Param("fuel_l", "charts_fuel_in_tank", "charts_tip_fuel_l", "litres", "fuel_liters", True, 1, "#fdba74",
          "charts_group_fuel"),
)
BY_KEY = {p.key: p for p in PARAMS}
GROUPS = tuple(dict.fromkeys(p.group for p in PARAMS))

# The bands top to bottom, so the same set always looks the same, whatever order it was picked in.
BANDS = ("pct", "speed", "power", "voltage", "current", "temp", "pressure", "range", "odometer", "minutes", "litres")
MAX_BANDS = 6
MAX_STRIPS = 4


class Strip(NamedTuple):
    key: str
    kinds: tuple    # events kinds; on while any of them is
    label: str
    color: str


STRIPS = (
    Strip("cable", ("cable",), "events_kind_cable", "#22c55e"),
    Strip("ready", ("ready",), "events_kind_ready", "#14b8a6"),
    Strip("climate", ("climate",), "events_kind_climate", "#f97316"),
    Strip("defrost", ("defrost",), "events_kind_defrost", "#7dd3fc"),
    Strip("rapid_heat", ("rapid_heat",), "events_kind_rapid_heat", "#ef4444"),
    Strip("rapid_cool", ("rapid_cool",), "events_kind_rapid_cool", "#38bdf8"),
    Strip("v2l", ("v2l",), "events_kind_v2l", "#eab308"),
    Strip("battery_heat", ("battery_heat",), "events_kind_battery_heat", "#fb923c"),
    Strip("unlocked", ("unlocked",), "events_kind_unlocked", "#e879f9"),
    Strip("doors", ("door_driver", "door_passenger", "door_rear_left", "door_rear_right"), "events_group_doors",
          "#60a5fa"),
    Strip("trunk", ("trunk",), "events_kind_trunk", "#fbbf24"),
    Strip("windows", ("window_fl", "window_fr", "window_rl", "window_rr"), "events_group_windows", "#84cc16"),
    Strip("tyres", ("tyre_fl", "tyre_fr", "tyre_rl", "tyre_rr"), "events_strip_tyres", "#f43f5e"),
)
STRIP_BY_KEY = {s.key: s for s in STRIPS}

# The car's state along the top, lowest first: where two overlap, the later one is shown.
STATES = ("parked", "asleep", "removed", "driving", "charging_ac", "charging_dc", "charging", "silent",
          "out_of_contact", "no_readings")
STATE_LABELS = {"parked": "state_parked", "driving": "state_driving", "charging": "state_charging",
                **{c: "charts_state_" + c for c in ("asleep", "charging_ac", "charging_dc", "silent",
                                                     "out_of_contact", "no_readings", "removed")}}
STATE_COLORS = {"parked": "#334155", "asleep": "#3730a3", "driving": "#38bdf8", "charging_ac": "#22c55e",
                "charging_dc": "#16a34a", "charging": "#4ade80", "silent": "#64748b", "out_of_contact": "#0ea5e9",
                "no_readings": "#7f1d1d", "removed": "#1e293b"}

MAX_PERIOD_S = 90 * 86400     # the longest period drawn: its read walks every row of the period
RANGES = ("24h", "3d", "7d", "30d", "90d")
RANGE_S = {"24h": 86400, "3d": 3 * 86400, "7d": 7 * 86400, "30d": 30 * 86400, "90d": MAX_PERIOD_S}
RANGE_LABELS = {"24h": "charts_range_24h", "3d": "events_range_3d", "7d": "events_range_7d", "30d": "events_range_30d",
                "90d": "tyre_history_90d"}

def range_seconds(rng):
    """How long the period `range` names in an address is: one of RANGE_S, or any other as minutes ("720m");
    None for what is neither or longer than MAX_PERIOD_S."""
    if rng in RANGE_S:
        return RANGE_S[rng]
    m = re.fullmatch(r"([1-9]\d{0,7})m", rng or "")
    return int(m.group(1)) * 60 if m and int(m.group(1)) * 60 <= MAX_PERIOD_S else None


def range_of(seconds) -> str:
    """The `range` of a period this long that ends now: it keeps its length as time goes on."""
    return next((k for k, v in RANGE_S.items() if v == round(seconds)), f"{max(1, round(seconds / 60))}m")

# Ready-made views: (label, params, strips). The first is what the tab opens on, over DEFAULT_RANGE; a view
# changes only what is drawn, the period stays the reader's.
DEFAULT_RANGE = "7d"
PRESETS = (
    ("charts_view_parked_drain", ("soc", "range", "battery_temp"), ("ready", "climate", "unlocked")),
    ("events_group_charging", ("power", "wallbox", "soc", "battery_temp", "outside_temp"), ("cable", "battery_heat")),
    ("tyre_pressure", ("tyre_fl", "tyre_fr", "tyre_rl", "tyre_rr", "outside_temp"), ("tyres",)),
    ("temp_cabin", ("cabin_temp", "climate_target", "outside_temp", "power"), ("climate",)),
    ("events_group_driving", ("speed", "power", "soc"), ()),
    ("events_group_security", (), ("unlocked", "doors", "trunk", "windows")),
)

# A band's numbers in the reader's units: the units.py conversion and its label; the rest have one unit.
_CONVERT = {"speed": (units.speed_val, units.speed_unit), "temp": (units.temp_val, units.temp_unit),
            "pressure": (units.pressure_val, units.pressure_unit), "range": (units.dist_val, units.dist_unit),
            "odometer": (units.dist_val, units.dist_unit)}
_UNIT = {"pct": "%", "power": "kW", "voltage": "V", "current": "A", "minutes": "min", "litres": "L"}


# A band's least span on its scale, so a flat line does not fill the band with noise, and the
# decimals its scale prints with (niceScale's steps must print exactly at that many).
_MIN_SPAN = {"pct": 10, "speed": 20, "power": 4, "voltage": 10, "current": 10, "temp": 4, "pressure": 0.2,
             "range": 20, "odometer": 10, "minutes": 30, "litres": 5}
SIGNED = ("power", "current")    # a rule at zero: above it out of the battery, below it into it


def bounds(band: str) -> tuple:
    """The least and the most a band's scale may print (None: any): no speed under zero, no charge over 100 %."""
    return (None if band in SIGNED or band == "temp" else 0, 100 if band == "pct" else None)


def min_span(band: str, system: str) -> float:
    return 3 if band == "pressure" and system != "metric" else _MIN_SPAN[band]


def axis_decimals(band: str, system: str) -> int:
    return 2 if band == "pressure" and system == "metric" else 0


def unit(band: str, system: str) -> str:
    return _CONVERT[band][1](system) if band in _CONVERT else _UNIT[band]


def decimals(p: Param, system: str) -> int:
    """psi are a fifteenth of a bar: a decimal less says as much."""
    return p.dec - 1 if p.band == "pressure" and system != "metric" else p.dec


def convert(p: Param, value, system: str):
    """A stored (metric) reading in the reader's units, to the decimals the hover box prints."""
    if value is None:
        return None
    if p.band in _CONVERT:
        return _CONVERT[p.band][0](value, decimals(p, system), system)
    return round(value, p.dec)


def picked(params: list, strips: list, available: set) -> tuple[list, list, bool]:
    """The params and strips the address asks for that this car has, known and once each, in the bands'
    order; at most MAX_BANDS bands and MAX_STRIPS strips. The last item says whether any was left out
    for the limit."""
    want = [BY_KEY[k] for k in dict.fromkeys(params) if k in BY_KEY and k in available]
    bands = [b for b in BANDS if any(p.band == b for p in want)]
    cut = len(bands) > MAX_BANDS
    keep = set(bands[:MAX_BANDS])
    out = [p for b in BANDS for p in want if p.band == b and b in keep]
    strip_keys = [k for k in dict.fromkeys(strips) if k in STRIP_BY_KEY]
    cut = cut or len(strip_keys) > MAX_STRIPS
    return out, [STRIP_BY_KEY[k] for k in strip_keys[:MAX_STRIPS]], cut
