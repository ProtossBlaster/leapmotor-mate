"""A drive the car sends again hours later is the drive the cloud history already has.

Silvio, 01/12/2026, on mate-test: out 17:22–17:43 (5 km) and back 18:13–19:22 (8 km). The frames
froze from 14:23 to 20:07; at 20:07 and again at 20:44 the car sent the afternoon's frames one by
one, each stamped with the time it was SENT, so Mate built two drives that never happened then
(20:07–20:22, 5 km, and 20:44–21:32, 8 km). The cloud history had the two real ones, with the
right times and no route. The import only refuses a record whose time overlaps a local trip, and
a replay never overlaps the drive it repeats: every drive showed twice.

A trip from frames is that cloud record when, all together: it started after the record, within
24 h; their kilometres differ by at most 1; and it started on the odometer the car had when the
record began — the record's kilometres are not in it yet. Two real drives of the same length are
told apart by the last condition: between them the odometer moved.

They become one: the record's number and times, the frames' route, odometer, battery and
kilometres, every point moved back by the gap between the two starts. Either may arrive first.
"""
import json
import sqlite3

import pytest

import schema  # poller/ is on sys.path via tests/conftest.py
import mate_api  # noqa: F401  (puts the cloud runtime on the path)
import migrate_cloud_trips
import replayed_trips

VIN = "LVIN0000000000001"
# 01/12/2026, as on mate-test (UTC).
OUT = ("2026-12-01T16:22:39+00:00", "2026-12-01T16:43:03+00:00", 5.0)
BACK = ("2026-12-01T17:13:38+00:00", "2026-12-01T18:22:04+00:00", 8.0)
HOME, AWAY = (45.443413, 9.124849), (45.475582, 9.145173)


def _ms(iso):
    from datetime import datetime
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    schema.ensure_schema(conn)
    conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1, ?, 'B10')", (VIN,))
    conn.execute("CREATE TABLE IF NOT EXISTS api_lab_cloud_history_records (kind TEXT NOT NULL,"
                 " record_sha256 TEXT NOT NULL, source TEXT NOT NULL, imported_at TEXT NOT NULL,"
                 " payload_json TEXT NOT NULL, PRIMARY KEY(kind, record_sha256))")
    # The car parked at home on 7562 km since the evening before; the frame froze at 14:23.
    for at in ("2026-12-01T13:23:05+00:00", "2026-12-01T16:00:00+00:00", "2026-12-01T18:12:00+00:00"):
        conn.execute("INSERT INTO positions (vehicle_id, recorded_at, latitude, longitude, odometer_km,"
                     " soc) VALUES (1, ?, ?, ?, 7562, 68.8)", (at, *HOME))
    conn.commit()
    yield conn
    conn.close()


def _cloud(db, trip):
    start, end, km = trip
    payload = {"vin": VIN, "routeStartTs": _ms(start), "routeEndTs": _ms(end), "totalMileage": km,
               "totalEnergy": 1.3, "maxSpeed": 79, "zone": "UTC+1"}
    db.execute("INSERT INTO api_lab_cloud_history_records VALUES ('mileage', ?, 'test', 'now', ?)",
               (f"{start}", json.dumps(payload)))
    db.commit()
    migrate_cloud_trips.migrate(db)
    db.row_factory = sqlite3.Row


def _replay(db, start, minutes, odo_from, km, frm, to, soc=(68.8, 66.4)):
    """A trip the recorder built from frames sent late: points every 10 s along a straight line."""
    from datetime import datetime, timedelta
    t0 = datetime.fromisoformat(start)
    end = (t0 + timedelta(minutes=minutes)).isoformat()
    cur = db.execute(
        "INSERT INTO trips (vehicle_id, started_at, ended_at, start_lat, start_lon, end_lat, end_lon,"
        " start_soc, end_soc, start_odometer_km, end_odometer_km, distance_km, duration_min)"
        " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (start, end, *frm, *to, *soc, odo_from, odo_from + km, km, minutes))
    n = minutes * 6
    for i in range(n + 1):
        f = i / n
        db.execute("INSERT INTO trip_positions (trip_id, recorded_at, latitude, longitude, soc)"
                   " VALUES (?, ?, ?, ?, ?)",
                   (cur.lastrowid, (t0 + timedelta(seconds=10 * i)).isoformat(),
                    frm[0] + (to[0] - frm[0]) * f, frm[1] + (to[1] - frm[1]) * f, soc[0]))
    db.commit()
    return cur.lastrowid


def _trips(db):
    return db.execute("SELECT * FROM trips WHERE merged_into_id IS NULL ORDER BY started_at").fetchall()


def _linked(db):
    return {r[0] for r in db.execute("SELECT trip_id FROM api_lab_cloud_trip_links")}


def _check_the_afternoon(db):
    trips = _trips(db)
    assert [(t["started_at"], t["ended_at"]) for t in trips] == [OUT[:2], BACK[:2]]
    assert {t["id"] for t in trips} == _linked(db)                      # the records' own rows
    out, back = trips
    assert (out["start_odometer_km"], out["end_odometer_km"]) == (7562, 7567)
    assert (back["start_odometer_km"], back["end_odometer_km"]) == (7567, 7575)
    assert (out["start_lat"], out["end_lat"]) == (HOME[0], AWAY[0])
    assert (back["start_lat"], back["end_lat"]) == (AWAY[0], HOME[0])
    for t in trips:
        first, last = db.execute("SELECT MIN(recorded_at), MAX(recorded_at) FROM trip_positions"
                                 " WHERE trip_id=?", (t["id"],)).fetchone()
        assert first.startswith(t["started_at"][:19])                   # moved back onto the record
        assert t["started_at"] <= first <= last <= t["ended_at"]
    assert db.execute("SELECT COUNT(*) FROM trip_positions WHERE trip_id NOT IN"
                      " (SELECT id FROM trips)").fetchone()[0] == 0


def test_the_history_first_and_the_replay_after(db):
    _cloud(db, OUT)
    l1 = _replay(db, "2026-12-01T19:07:39+00:00", 15, 7562, 5, HOME, AWAY)
    assert replayed_trips.unite(db) == [(l1, _trips(db)[0]["id"])]
    _cloud(db, BACK)
    l2 = _replay(db, "2026-12-01T19:44:20+00:00", 48, 7567, 8, AWAY, HOME, soc=(66.3, 62.3))
    replayed_trips.unite(db)
    _check_the_afternoon(db)                    # SQLite reuses a freed number: checked by link


def test_the_replay_first_and_the_history_after(db):
    _replay(db, "2026-12-01T19:07:39+00:00", 15, 7562, 5, HOME, AWAY)
    _replay(db, "2026-12-01T19:44:20+00:00", 48, 7567, 8, AWAY, HOME, soc=(66.3, 62.3))
    _cloud(db, OUT)
    _cloud(db, BACK)
    assert len(_trips(db)) == 4                                         # the import let them in
    replayed_trips.unite(db)
    _check_the_afternoon(db)


def test_a_second_drive_of_the_same_length_stays_a_drive(db):
    """Out at 17:22 for 5 km, and the car showed it: 7567 at 17:50. At 20:07 another 5 km from 7567."""
    _cloud(db, OUT)
    db.execute("INSERT INTO positions (vehicle_id, recorded_at, latitude, longitude, odometer_km, soc)"
               " VALUES (1, '2026-12-01T16:50:00+00:00', ?, ?, 7567, 66.4)", AWAY)
    again = _replay(db, "2026-12-01T19:07:39+00:00", 15, 7567, 5, AWAY, HOME)
    assert replayed_trips.unite(db) == []
    assert db.execute("SELECT 1 FROM trips WHERE id=?", (again,)).fetchone()


def test_a_record_a_day_older_is_not_this_drive(db):
    _cloud(db, ("2026-11-30T16:22:39+00:00", "2026-11-30T16:43:03+00:00", 5.0))
    db.execute("INSERT INTO positions (vehicle_id, recorded_at, latitude, longitude, odometer_km, soc)"
               " VALUES (1, '2026-11-30T10:00:00+00:00', ?, ?, 7562, 70)", HOME)   # same odometer
    replay = _replay(db, "2026-12-01T19:07:39+00:00", 15, 7562, 5, HOME, AWAY)
    assert replayed_trips.unite(db) == []
    assert db.execute("SELECT 1 FROM trips WHERE id=?", (replay,)).fetchone()


def test_kilometres_that_disagree_are_two_drives(db):
    _cloud(db, OUT)
    replay = _replay(db, "2026-12-01T19:07:39+00:00", 15, 7562, 7, HOME, AWAY)
    assert replayed_trips.unite(db) == []
    assert db.execute("SELECT 1 FROM trips WHERE id=?", (replay,)).fetchone()


def test_nothing_to_unite_without_the_cloud_history(db):
    _replay(db, "2026-12-01T19:07:39+00:00", 15, 7562, 5, HOME, AWAY)
    assert replayed_trips.unite(db) == []
