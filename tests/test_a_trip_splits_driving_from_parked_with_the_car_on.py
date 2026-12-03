"""A trip's consumption leaves out the time spent parked with the car on (D#512, @nico89612).

Since 4.8.0 a trip lasts until the car is switched off, so a short drive followed by a long wait in P
with the heating on reads 82 kWh/100km: 0.6 km driven in 2 minutes, then 16 minutes in P at about
1 kW. The trip's energy stays what it is (and so its cost, the getEC comparison and every total);
the battery power Mate records at each reading splits it into the part used while moving or not in P
and the part used standing in P, and the consumption the trip shows is the driving part over the
distance, with the parked part said beside it.

The power readings are integrated over time, each span after a reading taking that reading's power
and class (driving: moving above walking pace, or a gear other than P; parked: in P and still), and
the trip's energy is shared out in the proportion of the two integrals, so the two parts add up to
the energy printed. The gear is the one the poll recorded in `positions`. A reading without its power,
or still with no gear to say whether it was in P, leaves the trip without a split: absent, not 0.
"""
import re
from datetime import datetime, timedelta, timezone

import db as D
import db_reader
import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")

START = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)
KM = 0.6
ENERGY = 0.5                     # what the trip used: getEC, or ΔSoC × capacity — stored as km × eff
EFF = ENERGY / KM * 100          # 83.33 kWh/100km, the figure the reporter saw


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


@pytest.fixture
def car(tmp_path, monkeypatch):
    import main
    from starlette.testclient import TestClient
    path = str(tmp_path / "t.db")
    db = D.Database(path)
    for var in ("MATE_AUTH_PASSWORD", "SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    db.vid = db.ensure_vehicle("VINPARKED0000001", "B10")
    for key, value in (("setup_complete", "1"), ("timezone", "UTC"), ("language", "en"), ("is_reev", "0")):
        db.set_setting(key, value)
    db_reader._lang_memo[0] = None
    db.client = TestClient(main.app)
    return db


def readings(drive_kw=3.0, parked_kw=1.5):
    """Every 10 s: 2 minutes in D (stopped at a light at 50-60 s, still in D), then 16 minutes in P.
    (seconds, gear, km/h, kW)."""
    out = []
    for s in range(0, 120, 10):
        out.append((s, "D", 0.0 if s in (50, 60) else 18.0, drive_kw))
    for s in range(120, 1081, 10):
        out.append((s, "P", 0.0, parked_kw))
    return out


def drive(db, points, gears=True, efficiency=EFF):
    end = START + timedelta(seconds=points[-1][0])
    cur = db._conn.execute(
        "INSERT INTO trips (vehicle_id, started_at, ended_at, distance_km, duration_min, start_soc, end_soc,"
        " efficiency_kwh_100km, efficiency_soc) VALUES (?,?,?,?,?,80,79,?,?)",
        (db.vid, START.isoformat(), end.isoformat(), KM, points[-1][0] / 60, efficiency, efficiency))
    tid = cur.lastrowid
    for s, gear, kmh, kw in points:
        at = (START + timedelta(seconds=s)).isoformat()
        db._conn.execute("INSERT INTO trip_positions (trip_id, recorded_at, latitude, longitude, speed_kmh, soc,"
                         " power_kw) VALUES (?,?,?,?,?,?,?)", (tid, at, 45.0 + s * 1e-5, 9.0, kmh, 80.0, kw))
        if gears:
            db._conn.execute("INSERT INTO positions (vehicle_id, recorded_at, latitude, longitude, speed_kmh, soc,"
                             " gear, charging) VALUES (?,?,?,?,?,?,?,0)", (db.vid, at, 45.0, 9.0, kmh, 80.0, gear))
    db._conn.commit()
    return tid


def row(db):
    html = db.client.get(f"/api/trips/calendar/day?year={START.year}&month={START.month}&day={START.day}").text
    return text(re.split(r'<a href="trips/\d+"', html, maxsplit=1)[1].split("</a>")[0])


def test_the_energy_splits_into_driving_and_parked_in_the_proportion_of_the_power(car):
    tid = drive(car, readings())
    split = db_reader.get_trip_detail(tid)["energy_split"]
    assert split["parked_kwh"] == pytest.approx(0.4)
    assert split["driving_kwh"] == pytest.approx(0.1)
    assert split["driving_kwh"] + split["parked_kwh"] == pytest.approx(ENERGY)
    assert split["driving_kwh_100km"] == pytest.approx(0.1 / KM * 100)


def test_the_share_not_the_integral_is_what_is_kept(car):
    """The readings integrate to 0.25 kWh, the trip used 0.5: the split is 4/5 of the trip's own figure."""
    tid = drive(car, readings(drive_kw=1.5, parked_kw=0.75))
    split = db_reader.get_trip_detail(tid)["energy_split"]
    assert split["parked_kwh"] == pytest.approx(0.4)
    assert split["driving_kwh_100km"] == pytest.approx(0.1 / KM * 100)


def test_the_row_shows_the_driving_consumption_and_the_parked_part(car):
    drive(car, readings())
    line = row(car)
    assert "0.6 km 0.5 kWh" in line
    assert "of which 0.4 kWh parked" in line
    assert "16.7 kWh/100km" in line and "83.3 kWh/100km" not in line


def test_the_trip_page_shows_both_consumptions(car):
    tid = drive(car, readings())
    page = text(car.client.get(f"/trips/{tid}").text)
    assert "16.7 kWh/100km" in page
    assert "of which 0.4 kWh parked" in page
    assert "whole trip 83.3 kWh/100km" in page


def test_the_overview_rows_show_it_too(car):
    drive(car, readings())
    page = text(car.client.get("/").text)
    assert "of which 0.4 kWh parked" in page and "16.7 kWh/100km" in page


def test_the_stored_energy_and_the_days_total_do_not_move(car):
    tid = drive(car, readings())
    html = car.client.get(f"/api/trips/calendar/day?year={START.year}&month={START.month}&day={START.day}").text
    heading = text(re.split(r'<a href="trips/\d+"', html, maxsplit=1)[0])
    assert "0.5 kWh" in heading
    stored = car._conn.execute("SELECT efficiency_kwh_100km FROM trips WHERE id=?", (tid,)).fetchone()[0]
    assert stored == EFF


def test_a_reading_without_its_power_leaves_no_split(car):
    points = readings()
    s, gear, kmh, _ = points[30]
    points[30] = (s, gear, kmh, None)
    tid = drive(car, points)
    assert db_reader.get_trip_detail(tid)["energy_split"] is None
    line = row(car)
    assert "parked" not in line and "83.3 kWh/100km" in line


def test_a_still_reading_with_no_gear_leaves_no_split(car):
    """The positions of the trip are gone (retention): a reading at 0 km/h cannot say whether it was in P."""
    tid = drive(car, readings(), gears=False)
    assert db_reader.get_trip_detail(tid)["energy_split"] is None
    assert "83.3 kWh/100km" in row(car)


def test_a_trip_never_parked_shows_what_it_always_did(car):
    points = [(s, "D", 18.0, 3.0) for s in range(0, 121, 10)]
    tid = drive(car, points)
    assert db_reader.get_trip_detail(tid)["energy_split"] is None
    line = row(car)
    assert "parked" not in line and "83.3 kWh/100km" in line


def test_a_range_extender_is_left_as_it_is(car):
    car.set_setting("is_reev", "1")
    tid = drive(car, readings())
    assert db_reader.get_trip_detail(tid)["energy_split"] is None


def test_a_parked_part_below_what_the_energy_can_tell_shows_what_it_always_did(car):
    """The trip's energy comes in tenths of a kWh: a parked share under half of one is below what
    that figure can tell. On the test car (03/12/2026) most trips had 0.00–0.04 kWh in P, and the row
    would have said «of which 0.0 kWh parked» and moved the consumption by a hair."""
    points = [(s, "D", 18.0, 3.0) for s in range(0, 121, 10)] + [(130, "P", 0.0, 3.0), (140, "P", 0.0, 3.0)]
    tid = drive(car, points)
    assert db_reader.get_trip_detail(tid)["energy_split"] is None
    assert "parked" not in row(car)
