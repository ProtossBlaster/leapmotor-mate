"""A charge's own opening frame is inside the charge, as a trip's is.

The recorder saves every frame to `positions` first and only then lets the state machine decide what it
means, so the row of the frame that opens a charge is written a moment BEFORE the charge exists. Stamped
with its own clock read, the charge started after that row, so its chart and its figures began at the
second reading.

The test rig reads one fixed time per poll unless told otherwise, so the row and the charge would share a
timestamp and the defect could not show. This clock ticks on every read, as a real one does.
"""
from datetime import timedelta

import pytest
from test_a_trip_ends_when_the_car_last_spoke import T0, _ms, _vd, make_rig


@pytest.fixture
def ticking(tmp_path, monkeypatch):
    return make_rig(tmp_path, monkeypatch, tick=timedelta(milliseconds=1))


def _frame(at, soc, *, charging):
    d = _vd(ts=_ms(at), soc=soc, gear="P", speed=0.0)
    if charging:
        d.charging_status, d.plug_connected = 1, True
        d.charge_power_kw, d.charge_current_a, d.charge_voltage_v = 7.0, -17.0, 400.0
    return d


def test_the_opening_row_is_inside_the_charge(ticking):
    db, rec, poll, wall = ticking
    poll(0, _frame(T0, 50.0, charging=False))
    poll(30, _frame(wall["now"], 50.0, charging=True))
    charge = db._conn.execute("SELECT started_at FROM charges WHERE id = ?", (rec._active_charge_id,)).fetchone()
    opening = db._conn.execute("SELECT MIN(recorded_at) FROM positions WHERE charging = 1").fetchone()[0]
    assert charge["started_at"] <= opening, "the frame that opened the charge is not in it"
