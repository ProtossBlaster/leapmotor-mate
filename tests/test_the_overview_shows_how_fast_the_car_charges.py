"""The charging chip on the Overview has a second line: the battery level gained per hour and the range
the car gained with it.

Both are measured: between the first and the last reading of the last half hour of the charge in
progress. The line waits until the level has risen by half a per cent over them, and the range part
is there when the car's range rose too.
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


def test_the_pace_is_what_the_level_and_the_range_gained_over_the_time_between_readings(car):
    assert _line(car, [(20, 15.0, 60), (10, 15.4, 61), (0, 15.8, 63)]) == "+2.4 %/h · Range +9 km/h"


def test_a_fast_charge_reads_in_whole_per_cents(car):
    assert _line(car, [(3, 40.0, 160), (0, 44.0, 176)], charge_began=3) == "+80 %/h · Range +320 km/h"


def test_miles_where_mate_shows_miles(car):
    db_reader.set_setting("unit_system", "imperial_uk")
    assert _line(car, [(20, 15.0, 60), (0, 15.8, 63)]) == "+2.4 %/h · Range +6 mi/h"


def test_readings_older_than_half_an_hour_do_not_count(car):
    assert _line(car, [(90, 10.0, 40), (24, 15.0, 60), (0, 16.0, 64)]) == "+2.5 %/h · Range +10 km/h"


def test_readings_from_before_the_charge_do_not_count(car):
    assert _line(car, [(25, 15.0, 60), (10, 15.0, 60), (0, 16.0, 64)], charge_began=10) == "+6.0 %/h · Range +24 km/h"


@pytest.mark.parametrize("readings, charge_began", [
    ([(20, 15.0, 60), (0, 15.4, 61)], 120),
    ([(0, 15.8, 63)], 120),
    ([(20, 15.0, 60), (0, 15.8, 63)], None),
], ids=["the level rose too little", "one reading", "no charge in progress"])
def test_no_line_until_there_is_a_rise_to_measure(car, readings, charge_began):
    assert _line(car, readings, charge_began) is None


def test_a_range_of_zero_is_a_reading(car):
    assert _line(car, [(15, 0.0, 0), (0, 1.0, 4)]) == "+4.0 %/h · Range +16 km/h"


@pytest.mark.parametrize("was, now", [(60, 60), (None, None), (None, 63), (60, None)],
                         ids=["the same", "none", "none at first", "none at last"])
def test_the_range_is_left_out_when_it_did_not_rise(car, was, now):
    assert _line(car, [(20, 15.0, was), (0, 15.8, now)]) == "+2.4 %/h"
