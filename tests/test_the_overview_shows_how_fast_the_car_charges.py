"""The charging chip on the Overview has a second line: the battery level gained per hour and the range
the car gained with it.

Both are measured over the last half hour of the charge in progress, each between the first and the last
reading at which it rose: a car reports its level in steps (tenths of a per cent, or whole ones), and only
from one step to another is the time known that the gain took. The line waits until the level has risen
twice, by half a per cent between them, and is gone once the battery is full; the range part is there
when the range rose twice too.
"""
import datetime as dt
import re
import sqlite3

import pytest

pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db_reader
from test_the_cable_shows_while_the_charger_holds import car  # noqa: F401  (the fixture)


def _line(car, readings, charge_began=120):
    """The chip's second line after these (minutes ago, level, range) readings of a charge begun that long ago."""
    now = dt.datetime.now(dt.timezone.utc)
    ago = lambda minutes: (now - dt.timedelta(minutes=minutes)).isoformat()  # noqa: E731
    if charge_began is not None:
        with sqlite3.connect(db_reader.DB_PATH) as c:
            c.execute("INSERT INTO charges (vehicle_id, started_at, start_soc) VALUES (1, ?, 10)", (ago(charge_began),))
    for minutes, soc, range_km in readings:
        car.frame(recorded_at=ago(minutes), charging=1, plug_connected=1, soc=soc, range_km=range_km)
    hero = car.get("/api/overview-hero")
    assert "hero-chip--charge" in hero
    found = re.search(r"\+[\d.,]+ %/h[^<]*", hero)
    return found and found.group(0).strip()


def test_the_pace_is_what_the_level_and_the_range_gained_between_their_rises(car):
    # The range rose later than the level did: its two km took ten minutes, not the level's twenty.
    assert _line(car, [(25, 15.0, 60), (20, 15.2, 60), (10, 15.6, 61), (0, 16.0, 63)]) == "+2.4 %/h · Range +12 km/h"


def test_a_level_in_whole_per_cents_is_measured_from_one_step_to_another(car):
    # Two points in the seven minutes between the first step and the last; not three in nine, nor one in one.
    steps = [(9, 15.0, 45), (8, 16.0, 48), (6, 16.0, 48), (4.5, 17.0, 51), (2, 17.0, 51), (1, 18.0, 54), (0, 18.0, 54)]
    assert _line(car, steps, charge_began=9) == "+17 %/h · Range +51 km/h"


def test_a_fast_charge_reads_in_whole_per_cents(car):
    assert _line(car, [(4, 40.0, 160), (3, 41.0, 164), (0, 45.0, 180)], charge_began=4) == "+80 %/h · Range +320 km/h"


def test_miles_where_mate_shows_miles(car):
    db_reader.set_setting("unit_system", "imperial_uk")
    assert _line(car, [(25, 15.0, 60), (20, 15.2, 61), (0, 16.0, 64)]) == "+2.4 %/h · Range +6 mi/h"


def test_readings_older_than_half_an_hour_do_not_count(car):
    readings = [(90, 10.0, 40), (40, 12.0, 50), (24, 15.0, 60), (12, 15.5, 62), (0, 16.0, 64)]
    assert _line(car, readings) == "+2.5 %/h · Range +10 km/h"


def test_readings_from_before_the_charge_do_not_count(car):
    readings = [(25, 14.0, 56), (12, 15.0, 60), (10, 15.0, 60), (5, 15.5, 62), (0, 16.0, 64)]
    assert _line(car, readings, charge_began=10) == "+6.0 %/h · Range +24 km/h"


@pytest.mark.parametrize("readings, charge_began", [
    ([(9, 15.0, 45), (8, 16.0, 48), (7, 16.0, 48)], 120),
    ([(20, 15.0, 60), (10, 15.2, 61), (0, 15.4, 62)], 120),
    ([(0, 15.8, 63)], 120),
    ([(20, 98.0, 392), (10, 98.4, 394), (9, 98.5, 394), (8, 100.0, 400), (0, 100.0, 400)], 120),
    ([(20, 15.0, 60), (10, 15.4, 61), (0, 16.0, 63)], None),
], ids=["the level rose once", "it rose too little between two rises", "one reading",
        "the battery is full", "no charge in progress"])
def test_no_line_without_a_rise_to_measure(car, readings, charge_began):
    assert _line(car, readings, charge_began) is None


def test_a_range_of_zero_is_a_reading(car):
    assert _line(car, [(15, 0.0, 0), (10, 1.0, 4), (0, 2.0, 8)]) == "+6.0 %/h · Range +24 km/h"


@pytest.mark.parametrize("ranges", [(60, 60, 60), (None, None, None), (60, 60, 63), (None, 61, 63)],
                         ids=["the same", "none", "it rose once", "none before its only rise"])
def test_the_range_is_left_out_until_it_rose_twice(car, ranges):
    assert _line(car, list(zip((20, 10, 0), (15.0, 15.4, 16.0), ranges))) == "+3.6 %/h"
