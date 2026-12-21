"""The Charges page's "Charging status" says when the car expects the charge to end (D#444, @banolka),
and the charging chip over the car on Overview says it on hover or tap.

The car sends the minutes left; the panel showed only those. The time is the moment the car
measured them plus the minutes: the car's own clock (`frame_ts`) when it is not after our reading,
otherwise when Mate read them. Counting from "now" would push the end later by however old the
reading is. Shown in the zone every other time is shown in, with its day when that is not today.
"""
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import db as poller_db
import db_reader
import pytest

T0 = datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)          # 10:00 in Rome


@pytest.fixture
def car(tmp_path, monkeypatch):
    path = str(tmp_path / "d444.db")
    poller_db.Database(path)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    monkeypatch.setattr(db_reader, "_current_vehicle_id", lambda: 1)
    con = sqlite3.connect(path)
    con.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1, 'LB10000000000001', 'B10')")
    con.execute("INSERT INTO charges (id, vehicle_id, started_at, start_soc) VALUES (1, 1, ?, 40)",
                (T0.isoformat(),))
    con.commit()
    con.close()
    db_reader.set_setting("language", "en")
    db_reader.set_setting("timezone", "Europe/Rome")
    return path


def _reading(path, recorded, remaining, frame=None, charging=1):
    con = sqlite3.connect(path)
    con.execute("INSERT INTO positions (vehicle_id, recorded_at, soc, charging, plug_connected, "
                "charge_voltage_v, charge_current_a, remaining_charge_min, frame_ts, latitude, longitude) "
                "VALUES (1, ?, 50, ?, 1, 400, -16, ?, ?, 52.0, 7.0)",
                (recorded.isoformat(), charging, remaining,
                 int(frame.timestamp() * 1000) if frame else None))
    con.commit()
    con.close()


def _panel():
    pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")
    import main
    from starlette.testclient import TestClient
    return TestClient(main.app).get("/api/charging-live").text


def _hero():
    pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")
    import main
    from starlette.testclient import TestClient
    return TestClient(main.app).get("/api/overview-hero").text


def _finish():
    import main
    return main._charge_finish(db_reader.get_latest_status())


def test_the_end_is_the_reading_plus_the_minutes_in_local_time(car):
    _reading(car, T0, 135)                                   # 10:00 + 2h15 → 12:15 in Rome
    assert _finish() == "12:15"
    assert "Est. end 12:15" in _panel()
    assert 'tabindex="0" data-tip="Est. end 12:15"' in _hero()


def test_an_older_frame_counts_from_when_the_car_measured(car):
    """Read at 09:20 UTC a frame the car took at 09:00: its minutes are from 09:00."""
    _reading(car, T0 + timedelta(minutes=20), 135, frame=T0)
    assert _finish() == "12:15"


def test_a_car_clock_ahead_of_ours_is_not_taken(car):
    """A frame stamped after we read it cannot be when it was measured: our reading is."""
    _reading(car, T0, 135, frame=T0 + timedelta(minutes=7))
    assert _finish() == "12:15"


def test_an_end_on_another_day_carries_its_day(car):
    _reading(car, T0.replace(hour=22, minute=30), 100)       # 23:30 Rome + 1h40 → 01:10 on the 29th
    assert _finish() == "29 Oct 01:10"
    assert 'data-tip="Est. end 29 Oct 01:10"' in _hero()


@pytest.fixture
def system_zone(monkeypatch):
    """Auto chosen after the one-shot pin, on the system's own zone, as a container without a named TZ has:
    Rome's rules written as a POSIX rule, which needs no zone files and is not a name the app can look up."""
    import main  # noqa: F401  its import pins Auto to a zone once; choosing Auto afterwards is what leaves the system's
    old = os.environ.get("TZ")
    os.environ["TZ"] = "CET-1CEST,M3.5.0,M10.5.0/3"
    time.tzset()
    db_reader.set_setting(db_reader.TZ_PINNED_KEY, "1")
    db_reader.set_setting("timezone", "")
    monkeypatch.setattr(db_reader, "_TZ_CACHE", {"key": "\x00", "tz": None})   # the zone the Auto setting had is not this one
    yield
    if old is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = old
    time.tzset()


@pytest.mark.parametrize("zone", ["Europe/Rome", "system"])
@pytest.mark.parametrize("read, ends", [
    (datetime(2026, 3, 29, 0, 30, tzinfo=timezone.utc), "04:00"),   # 01:30 CET, clocks go forward at 02:00
    (datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc), "03:00"),  # 02:30 CEST, clocks go back at 03:00
])
def test_an_end_across_a_dst_change_is_the_minutes_that_pass(car, request, zone, read, ends):
    """90 minutes left at the reading: the end is 90 real minutes later, whatever the wall clock did, in a
    zone chosen by name and in the system's own."""
    if zone == "system":
        request.getfixturevalue("system_zone")
    _reading(car, read, 90)
    assert _finish() == ends


def test_no_minutes_no_end(car):
    _reading(car, T0, None)
    assert _finish() is None
    assert "Est. end" not in _panel()
    assert "Est. end" not in _hero()


def test_not_charging_no_end(car):
    """Unplugged: the panel says nothing is charging, so it gives no end either, minutes or not."""
    _reading(car, T0, 135, charging=0)
    con = sqlite3.connect(car)
    con.execute("UPDATE positions SET plug_connected = 0, charge_current_a = 0")
    con.commit()
    con.close()
    assert "Est. end" not in _panel()
