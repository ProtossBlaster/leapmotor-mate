"""A charge that reached 100 % while Mate could not see it counts the points it was not shown (#530).

The snap-to-full guard (#41) counts a 100 %-ending charge only up to the last SoC seen while current
was flowing: the BMS snaps the shown SoC from ~99 to 100.0 in the very reading where charging stops,
with no energy behind it. That holds when Mate watched the end. @68pandreas' B03X lost the network
for 6 h 45 min halfway: Mate last saw it charging at 74.5 % and next saw it at 100 %, so the guard
counted 65.6 → 74.5 = 4.63 kWh of a charge the app put at 19.8 kWh. Those 25.5 points are energy.

Mate watched the end when no gap between its readings, from the last one with current flowing to the
first at 100 %, is longer than 15 minutes (the slowest polling cadence is 10). The cable on the reading
after a gap does not change that: a car charged to full and unplugged while Mate was blind comes back
with it out.
"""
import types
from datetime import timedelta

import pytest
from test_a_trip_ends_when_the_car_last_spoke import T0, _ms, _vd, make_rig

import db as D


def _setup(tmp_path, start_soc, started_at):
    db = D.Database(str(tmp_path / "t.db"))
    db.set_battery_capacity(52.0)
    db._conn.execute("INSERT INTO charges (id,vehicle_id,started_at,start_soc) VALUES (1,1,?,?)",
                     (started_at, start_soc))
    db._conn.commit()
    return db


def _pos(db, recorded_at, soc, current, plug=1):
    db._conn.execute(
        "INSERT INTO positions (vehicle_id,recorded_at,soc,charging,plug_connected,charge_current_a)"
        " VALUES (1,?,?,?,?,?)", (recorded_at, soc, 1 if current < 0 else 0, plug, current))
    db._conn.commit()


def _energy(db):
    return db._conn.execute("SELECT energy_added_kwh FROM charges WHERE id=1").fetchone()[0]


def test_his_charge_counts_the_points_charged_while_mate_was_blind(tmp_path):
    db = _setup(tmp_path, 65.6, "2026-12-04T21:24:53+00:00")
    _pos(db, "2026-12-04T21:24:53+00:00", 65.6, -9.0)
    _pos(db, "2026-12-04T22:45:49+00:00", 74.5, -9.0)      # last reading before the network went
    _pos(db, "2026-12-05T05:31:10+00:00", 100.0, 0.1)      # back, 6 h 45 min later, full
    _pos(db, "2026-12-05T08:29:03+00:00", 100.0, 0.6)
    db.finalize_charge(1, types.SimpleNamespace(soc=100.0), reason="drove_away")
    assert _energy(db) == round((100.0 - 65.6) / 100 * 52.0, 3)      # 17.888, not 4.628


def test_a_snap_mate_watched_is_still_not_counted(tmp_path):
    db = _setup(tmp_path, 92.3, "2026-06-01T08:00:00+00:00")
    _pos(db, "2026-06-01T08:50:00+00:00", 99.1, -3.0)
    _pos(db, "2026-06-01T08:50:30+00:00", 99.1, -3.0)
    _pos(db, "2026-06-01T08:51:00+00:00", 100.0, 0.0)
    db.finalize_charge(1, types.SimpleNamespace(soc=100.0), reason="full")
    assert _energy(db) == round((99.1 - 92.3) / 100 * 52.0, 3)


def test_a_snap_mate_watched_is_not_counted_with_the_cable_out_either(tmp_path):
    db = _setup(tmp_path, 92.3, "2026-06-01T08:00:00+00:00")
    _pos(db, "2026-06-01T08:50:00+00:00", 99.1, -3.0)
    _pos(db, "2026-06-01T08:50:30+00:00", 100.0, 0.0, plug=0)
    db.finalize_charge(1, types.SimpleNamespace(soc=100.0), reason="unplugged")
    assert _energy(db) == round((99.1 - 92.3) / 100 * 52.0, 3)


def test_a_watched_pause_before_the_snap_is_still_a_snap(tmp_path):
    # Current stops at 99.1 and the car sits there for an hour, read every 10 minutes, then shows 100.
    db = _setup(tmp_path, 92.3, "2026-06-01T08:00:00+00:00")
    _pos(db, "2026-06-01T08:50:00+00:00", 99.1, -3.0)
    for m in range(0, 60, 10):
        _pos(db, f"2026-06-01T09:{m:02d}:00+00:00", 99.1, 0.0)
    _pos(db, "2026-06-01T10:00:00+00:00", 100.0, 0.0)
    db.finalize_charge(1, types.SimpleNamespace(soc=100.0), reason="full")
    assert _energy(db) == round((99.1 - 92.3) / 100 * 52.0, 3)


def test_a_gap_after_the_snap_does_not_matter(tmp_path):
    # Mate saw the snap, then lost sight of a car already full.
    db = _setup(tmp_path, 92.3, "2026-06-01T08:00:00+00:00")
    _pos(db, "2026-06-01T08:50:00+00:00", 99.1, -3.0)
    _pos(db, "2026-06-01T08:50:30+00:00", 100.0, 0.0)
    _pos(db, "2026-06-01T15:00:00+00:00", 100.0, 0.0)
    db.finalize_charge(1, types.SimpleNamespace(soc=100.0), reason="drove_away")
    assert _energy(db) == round((99.1 - 92.3) / 100 * 52.0, 3)


def test_a_charge_that_ends_below_full_is_untouched_by_a_gap(tmp_path):
    db = _setup(tmp_path, 60.0, "2026-06-01T08:00:00+00:00")
    _pos(db, "2026-06-01T08:10:00+00:00", 62.0, -9.0)
    _pos(db, "2026-06-01T12:00:00+00:00", 80.0, -9.0)
    db.finalize_charge(1, types.SimpleNamespace(soc=80.0), reason="target")
    assert _energy(db) == round((80.0 - 60.0) / 100 * 52.0, 3)


# ── through the recorder: back at 100 % with the cable out ──────────────────

def _frame(at, soc, *, charging, plug):
    d = _vd(ts=_ms(at), soc=soc, gear="P", speed=0.0)
    d.plug_connected = plug
    if charging:
        d.charging_status = 1
        d.charge_power_kw, d.charge_current_a, d.charge_voltage_v = 7.0, -17.0, 400.0
    return d


@pytest.mark.parametrize("readings", [1, 2, 5])
def test_a_charge_unplugged_while_mate_was_blind_counts_to_full(tmp_path, monkeypatch, readings):
    # Seen charging from 50 %, then nothing for 6 h, then full with the cable out and not a metre driven.
    db, _rec, poll, wall = make_rig(tmp_path, monkeypatch, tick=timedelta(milliseconds=1))
    poll(0, _frame(T0, 50.0, charging=False, plug=False))
    for k in range(readings):
        poll(30, _frame(wall["now"], 50.0 + 0.1 * k, charging=True, plug=True))
    poll(6 * 3600, _frame(wall["now"], 100.0, charging=False, plug=False))
    row = db._conn.execute("SELECT start_soc, end_soc, energy_added_kwh FROM charges").fetchone()
    assert row is not None
    assert (row["start_soc"], row["end_soc"]) == (50.0, 100.0)
    assert row["energy_added_kwh"] == round(50.0 / 100 * db.get_battery_capacity(1), 3)


# ── the charges already stored ──────────────────────────────────────────────

def _stored(tmp_path, energy, cost=None, ac=None, loc="HOME"):
    path = str(tmp_path / "s.db")
    db = D.Database(path)
    db.set_battery_capacity(52.0)
    db._conn.execute(
        "INSERT INTO charges (id,vehicle_id,started_at,ended_at,start_soc,end_soc,energy_added_kwh,cost,"
        "ac_energy_kwh,location_type) VALUES (1,1,'2026-12-04T21:24:53+00:00','2026-12-05T08:29:03+00:00',"
        "65.6,100.0,?,?,?,?)", (energy, cost, ac, loc))
    _pos(db, "2026-12-04T21:24:53+00:00", 65.6, -9.0)
    _pos(db, "2026-12-04T22:45:49+00:00", 74.5, -9.0)
    _pos(db, "2026-12-05T05:31:10+00:00", 100.0, 0.1)
    db._conn.execute("DELETE FROM settings WHERE key='charges_blind_to_full_repair_v1'")
    db._conn.commit()
    db._conn.close()
    return path


def _reopen(path):
    return D.Database(path)._conn.execute("SELECT energy_added_kwh, cost FROM charges WHERE id=1").fetchone()


def test_his_stored_charge_is_recomputed_once_with_its_cost(tmp_path):
    row = _reopen(_stored(tmp_path, 4.628, cost=1.85))
    assert row["energy_added_kwh"] == 17.888
    assert row["cost"] == round(1.85 / 4.628 * 17.888, 2)


def test_a_cost_measured_at_the_wallbox_is_kept(tmp_path):
    row = _reopen(_stored(tmp_path, 4.628, cost=5.0, ac=19.8))
    assert row["energy_added_kwh"] == 17.888 and row["cost"] == 5.0
