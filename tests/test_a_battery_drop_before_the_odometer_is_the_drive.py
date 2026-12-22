"""A battery that fell while the odometer stood still is the drive, not a new starting point.

THE BUG (#551, @adoewa's C10, 22/12/2026, Belgian time):

    21/12 17:00   last fresh reading: 5888 km, 69.2 %, P — then one frozen frame until 07:05
    22/12 07:05   fresh readings again: 5888 km, 69.0 %
    22/12 07:08   fresh readings: 5888 km, 50.5 %, P, 0 km/h — for an hour
    22/12 08:04   the odometer arrives: 5957 km

    Trip #380 reconstructed — 69.0 km | SOC 50.3→50.3% | ~0.00 kWh

WHY. The odometer baseline moves on every fresh reading that carries an odometer. The car sent
fresh readings with the battery already down and the odometer not yet up, so the baseline moved
onto the far side of the drive: 69 km for 0 kWh.

THE FIX. A fresh reading with the same odometer and the battery down by at least the
reconstruction threshold (the same SoC step that counts as a missed charge the other way) does
not move the baseline: that drop is the drive's. The trip then carries the battery from before
it. When was it driven cannot be told from these readings, so its duration stays empty.

CI-safe: pure recorder / db logic, no fastapi.
"""
from datetime import datetime, timedelta, timezone

import db as D
import recorder as R
from client import VehicleData

T0 = datetime(2026, 12, 21, 16, 0, 24, tzinfo=timezone.utc)


def _vd(soc, *, odo, ts_ms):
    return VehicleData(
        vin="TESTVIN", timestamp_ms=ts_ms, soc=soc, range_km=270, odometer_km=odo,
        speed_kmh=0.0, gear="P", vehicle_state="parked",
        charging_status=0, charge_power_kw=0.0, latitude=51.2, longitude=4.4,
        outside_temp=5.0, inside_temp=17.0, climate_target_temp=22.0, battery_min_temp=16.0,
        is_locked=True, climate_on=False, climate_cooling=False, climate_heating=False,
        climate_defrost=False, trunk_open=False, windows_open=False, sunshade_pct=0,
        any_door_open=False, plug_connected=False, remaining_charge_min=0,
        charge_voltage_v=0.0, charge_current_a=0.0,
    )


def _ms(when):
    return int(when.timestamp() * 1000)


class _Clock:
    def __init__(self, monkeypatch):
        self.now = T0.isoformat()
        monkeypatch.setattr(D, "_now_iso", lambda: self.now)
        monkeypatch.setattr(R, "_now_iso", lambda: self.now)

    def at(self, when, rec, data):
        self.now = when.isoformat()
        rec.process(data)


def _rec(tmp_path, monkeypatch):
    db = D.Database(str(tmp_path / "t.db"))
    db.set_battery_capacity(82.1)
    vid = db.ensure_vehicle("TESTVIN", "C10")
    return db, R.Recorder(db, vehicle_id=vid), _Clock(monkeypatch)


def _trip(db):
    row = db._conn.execute(
        "SELECT started_at, start_soc, end_soc, distance_km, duration_min, efficiency_kwh_100km,"
        "       reconstructed FROM trips ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def _fresh(rec, clock, start, minutes, *, soc, odo):
    """A fresh frame every minute: the car is talking, each frame is new."""
    for i in range(minutes):
        t = start + timedelta(minutes=i)
        clock.at(t, rec, _vd(soc, odo=odo, ts_ms=_ms(t)))


def _adoewa(rec, clock):
    """#551 as the bundle shows it, minute by minute."""
    t = T0
    while t <= T0 + timedelta(hours=15):                 # one frozen frame all night
        clock.at(t, rec, _vd(69.2, odo=5888.0, ts_ms=_ms(T0)))
        t += timedelta(minutes=1)
    back = datetime(2026, 12, 22, 6, 5, 31, tzinfo=timezone.utc)
    _fresh(rec, clock, back, 3, soc=69.0, odo=5888.0)
    _fresh(rec, clock, back + timedelta(minutes=3), 23, soc=50.5, odo=5888.0)
    _fresh(rec, clock, back + timedelta(minutes=26), 31, soc=50.4, odo=5888.0)
    _fresh(rec, clock, back + timedelta(minutes=57), 2, soc=50.3, odo=5888.0)
    jump = datetime(2026, 12, 22, 7, 4, 10, tzinfo=timezone.utc)
    clock.at(jump, rec, _vd(50.3, odo=5957.0, ts_ms=_ms(jump) - 36000))
    return back


def test_the_drive_keeps_the_battery_from_before_it(tmp_path, monkeypatch):
    db, rec, clock = _rec(tmp_path, monkeypatch)
    _adoewa(rec, clock)
    t = _trip(db)
    assert t is not None and t["reconstructed"] == 1
    assert t["distance_km"] == 69.0
    assert t["start_soc"] == 69.0, "the drop to 50.5 % with the odometer still at 5888 is the drive's"
    assert t["end_soc"] == 50.3
    assert t["efficiency_kwh_100km"] is not None


def test_its_duration_stays_empty(tmp_path, monkeypatch):
    """The baseline is the last reading before the drop, 07:07, itself taken after the drive;
    07:07 → 08:04 would read as 57 minutes at 73 km/h, plausible and invented."""
    db, rec, clock = _rec(tmp_path, monkeypatch)
    back = _adoewa(rec, clock)
    t = _trip(db)
    assert t["started_at"] == (back + timedelta(minutes=2)).isoformat()
    assert t["duration_min"] is None


def test_a_small_drop_still_moves_the_baseline(tmp_path, monkeypatch):
    """Standby drain under the threshold is not a drive: the baseline follows it as before."""
    db, rec, clock = _rec(tmp_path, monkeypatch)
    _fresh(rec, clock, T0, 30, soc=70.0, odo=1000.0)
    _fresh(rec, clock, T0 + timedelta(minutes=30), 30, soc=69.5, odo=1000.0)
    t_last = T0 + timedelta(minutes=59)
    back = T0 + timedelta(minutes=90)
    clock.at(back, rec, _vd(66.0, odo=1020.0, ts_ms=_ms(back)))
    t = _trip(db)
    assert t["start_soc"] == 69.5
    assert t["started_at"] == t_last.isoformat()


def test_after_a_trip_the_baseline_moves_again(tmp_path, monkeypatch):
    """Once the drop has been spent on a trip, the next readings are a new starting point."""
    db, rec, clock = _rec(tmp_path, monkeypatch)
    _adoewa(rec, clock)
    later = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
    _fresh(rec, clock, later, 5, soc=50.0, odo=5957.0)
    back = later + timedelta(minutes=40)
    clock.at(back, rec, _vd(45.0, odo=5980.0, ts_ms=_ms(back)))
    t = _trip(db)
    assert t["start_soc"] == 50.0
    assert t["duration_min"] == 36.0
