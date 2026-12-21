"""A charge the car pauses stays one charge.

The car's charge state (signal 1149) reads 6 while a charge is paused: the car stops drawing with the
cable still in, for half a minute or so, and goes back to 1 when it resumes. Mate read 6 as the cable
out, so each pause closed the charge and the resume opened another, and one plug-in was recorded as
several charges. Whatever the pack current does during the pause, the session holds until the cable
really comes out, and a charge closed on a later reading (the car found on the road, or Mate started
again after the unplug) ends where the charging after the pause ended, also when it went on with a current
under the detection floor.
"""
from datetime import datetime, timedelta, timezone

import pytest

import recorder as R
from client import _parse_signal
from test_a_charge_records_why_it_closed import car  # noqa: F401  (car: fixture)

T0 = datetime(2026, 10, 31, 13, 0, tzinfo=timezone.utc)


def _frame(minute, code, amps, soc, **signals):
    at = int((T0 + timedelta(minutes=minute)).timestamp() * 1000)
    return {"1010": 0, "1319": 0, "1318": 1000, "100003": soc, "1149": code, "47": 1, "1177": 430,
            "1178": amps, "1200": 790, "1": at, **signals}


@pytest.mark.parametrize("amps", [2.2, 0.7], ids=["the pack supplying a load", "a current under the floor"])
def test_a_pause_keeps_the_charge_open(car, amps):
    db, rec, clock, _ = car
    for frame in (_frame(0, 1, -4.0, 60.0), _frame(10, 1, -4.0, 61.0), _frame(11, 6, amps, 61.0),
                  _frame(12, 1, -4.0, 61.0), _frame(22, 1, -4.0, 62.0),
                  {**_frame(23, 0, 0.0, 62.0), "47": 0}):
        clock.poll(rec, _parse_signal("TESTVIN", frame))
    assert db._conn.execute("SELECT COUNT(*) FROM charges").fetchone()[0] == 1


def _driven_away_while_offline(db, rec, clock, vid, minute):
    for _ in range(3):
        rec.mark_offline()
    clock.poll(rec, _parse_signal("TESTVIN", _frame(minute, 0, 0.0, 68.0, **{
        "1010": 3, "1319": 50, "1318": 1010, "47": 0})))


def _mate_started_after_the_unplug(db, rec, clock, vid, minute):
    clock.poll(R.Recorder(db, vehicle_id=vid), _parse_signal("TESTVIN", _frame(minute, 0, 0.0, 70.0, **{"47": 0})))


@pytest.mark.parametrize("close", [_driven_away_while_offline, _mate_started_after_the_unplug],
                         ids=["driven away while Mate was offline", "Mate started again after the unplug"])
@pytest.mark.parametrize("before", [1, 2, 5])
@pytest.mark.parametrize("amps", [-4.0, -1.7], ids=["resumed", "resumed under the detection floor"])
def test_a_charge_closed_later_ends_after_its_pause(car, amps, before, close):
    db, rec, clock, vid = car
    for minute in range(before):
        clock.poll(rec, _parse_signal("TESTVIN", _frame(minute, 1, -4.0, 60.0)))
    clock.poll(rec, _parse_signal("TESTVIN", _frame(before, 6, 0.7, 60.0)))
    for k in range(1, 11):
        clock.poll(rec, _parse_signal("TESTVIN", _frame(before + k, 1, amps, 60.0 + k)))
    close(db, rec, clock, vid, before + 70)
    rows = db._conn.execute("SELECT start_soc, end_soc, energy_added_kwh FROM charges").fetchall()
    assert [(r["start_soc"], r["end_soc"]) for r in rows] == [(60.0, 70.0)]
    assert rows[0]["energy_added_kwh"] == pytest.approx(0.1 * 69.9, abs=0.01)
