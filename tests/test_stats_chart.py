"""What the Charts tab of Statistics draws for a car over a period (db_reader.stats_chart).

A reading is a fresh frame, never a row that repeats the car's last one; each slot keeps its lowest and
highest reading; a gap is bridged only for a slow quantity, and only by a dashed line; the strip on top
says what the car was doing and why nothing came. The day below is 24 slots of an hour, two places each.
"""
from datetime import datetime, timedelta, timezone

import pytest

import db_reader
from test_missed_charge_scan import _seed

LO = datetime(2026, 11, 15, tzinfo=timezone.utc)
HI = LO + timedelta(days=1)


def _at(h, m=0, day=0):
    return LO + timedelta(days=day, hours=h, minutes=m)


def _ms(dt):
    return int(dt.timestamp() * 1000)


@pytest.fixture
def db(tmp_path, monkeypatch):
    d = _seed(tmp_path, monkeypatch)
    d._conn.execute("INSERT INTO vehicles (id, vin) VALUES (2, 'VIN2')")
    d._conn.commit()
    return d


def _row(db, dt, frame=None, vehicle=1, **cols):
    """A positions row at `dt`; `frame` is the car's clock (an instant, or None for a car without one)."""
    cols = {"soc": 60.0, "speed_kmh": 0, "gear": "P", "charging": 0, **cols}
    names = ", ".join(cols)
    db._conn.execute(f"INSERT INTO positions (vehicle_id, recorded_at, frame_ts, {names}) VALUES (?, ?, ?{', ?' * len(cols)})",
                     (vehicle, dt.isoformat(), None if frame is None else _ms(frame), *cols.values()))


def _every(db, start, end, step_min=1, frame: str | None = "fresh", **cols):
    """A row each `step_min` minutes in [start, end): a fresh frame each time, or "same" — the frame of `start`."""
    t = start
    while t < end:
        _row(db, t, t if frame == "fresh" else start if frame == "same" else None, **cols)
        t += timedelta(minutes=step_min)


def _chart(keys=("soc",), strips=(), buckets=24, system="metric", lo=LO, hi=HI, fold=False):
    return db_reader.stats_chart(1, lo, hi, list(keys), list(strips), buckets, system, now=hi, fold=fold)


def _slot(series, h):
    return series[2 * h], series[2 * h + 1]


# ── readings ─────────────────────────────────────────────────────────────────────────────────────────


def test_the_axis_has_the_slots_asked_for_whatever_the_period_in_seconds(db):
    # A period ending now cut from one ending at the next minute: 86353 / (86353 / 300) is just above 300.
    d = _chart(buckets=300, lo=HI - timedelta(seconds=86353))
    assert len(d["times"]) == 600 and d["times"][-1] < _ms(HI)


def test_a_row_repeating_the_cars_frame_is_not_a_reading(db):
    """The row Mate writes right after a command copies the last frame with the commanded field changed:
    the car said none of it, inside the period or as the last row before it."""
    _row(db, _at(10), _at(10), soc=60.0)
    _row(db, _at(10, 10), _at(10), soc=99.0)
    _row(db, _at(10, 20), _at(10, 20), soc=59.0)
    db._conn.commit()
    assert _slot(_chart()["lines"]["soc"]["data"], 10) == (60.0, 59.0)
    assert _chart(buckets=12, lo=_at(10, 15), hi=_at(10, 45))["lines"]["soc"]["tip"][:4] == [60.0] * 4


def test_without_the_cars_clock_a_row_is_a_reading_only_when_it_differs(db):
    """Rows the same as the one before (the cloud re-serving the frame) leave a gap between real readings."""
    _row(db, _at(10), soc=60.0)
    _every(db, _at(10, 10), _at(13), step_min=10, frame=None, soc=60.0)
    _row(db, _at(13), soc=58.0)
    db._conn.commit()
    line = _chart()["lines"]["soc"]
    assert [line["data"][i] for i in range(22, 26)] == [None] * 4
    assert line["dashed"][21] == 60.0 and line["dashed"][26] == 58.0


def test_a_row_without_the_cars_clock_is_told_from_the_row_just_before_it(db):
    """50 % without the car's clock, 52 % with it, then 50 % without it again: the third differs from the row
    before it, so it is a reading."""
    _row(db, _at(10), soc=50.0)
    _row(db, _at(10, 10), _at(10, 10), soc=52.0)
    _row(db, _at(10, 20), soc=50.0)
    db._conn.commit()
    assert _slot(_chart(buckets=144)["lines"]["soc"]["data"], 62) == (50.0, 50.0)


def test_a_single_high_reading_in_a_slot_stays_on_the_chart(db):
    _every(db, _at(0), _at(24), step_min=5, soc=60.0)
    db._conn.execute("UPDATE positions SET soc = 100 WHERE recorded_at = ?", (_at(12, 5).isoformat(),))
    db._conn.commit()
    data = _chart()["lines"]["soc"]["data"]
    assert _slot(data, 12) == (60.0, 100.0) and max(data) == 100.0


def test_a_slow_reading_is_carried_across_a_gap_and_a_fast_one_is_not(db):
    _row(db, _at(8), _at(8), soc=60.0, speed_kmh=0)
    _every(db, _at(8, 1), _at(12), frame="same", soc=60.0)          # the car silent, its frame re-served
    db._conn.execute("UPDATE positions SET frame_ts = ? WHERE recorded_at > ?", (_ms(_at(8)), _at(8).isoformat()))
    _row(db, _at(12), _at(12), soc=50.0, speed_kmh=0)
    db._conn.commit()
    lines = _chart(("soc", "speed"))["lines"]
    soc, speed = lines["soc"], lines["speed"]
    assert all(soc["data"][i] is None for i in range(18, 24))
    assert soc["dashed"][17] == 60.0 and soc["dashed"][24] == 50.0
    assert all(50.0 < soc["dashed"][i] < 60.0 for i in range(18, 24))
    assert all(speed["data"][i] is None for i in range(18, 24)) and speed["dashed"] is None


def test_an_empty_slot_between_close_readings_is_drawn_through(db):
    """Readings 20 min apart on slots of 10 min: no gap, the line goes on and the hover box gives the last reading."""
    for i, soc in enumerate((60.0, 58.0, 56.0)):
        _row(db, _at(10, 20 * i), _at(10, 20 * i), soc=soc)
    db._conn.commit()
    line = _chart(buckets=144)["lines"]["soc"]
    k = 61                                                   # 10:10, between 10:00 and 10:20
    assert 58.0 < line["data"][2 * k] < 60.0 and line["tip"][2 * k] == 60.0
    assert line["dashed"][2 * k] is None


def test_a_gap_stays_a_gap_with_the_stops_folded(db):
    """Nothing between 03:00 and 06:00, in a stop that folds: SOC is dashed across it and the speed breaks,
    whether the stops are folded or not, never a solid line from one reading to the other."""
    _every(db, _at(0), _at(3, 10), step_min=10, soc=60.0)
    _every(db, _at(6), _at(24), step_min=10, soc=50.0)
    _trip(db, _at(1), _at(1, 30))
    _trip(db, _at(12), _at(13))
    db._conn.commit()
    for fold in (False, True):
        lines = _chart(("soc", "speed"), buckets=48, fold=fold)["lines"]
        soc, speed = lines["soc"], lines["speed"]
        last, first = max(i for i, v in enumerate(soc["data"]) if v == 60.0), soc["data"].index(50.0)
        assert first > last + 1, fold
        assert all(soc["data"][i] is None and speed["data"][i] is None for i in range(last + 1, first)), fold
        assert all(soc["dashed"][i] is not None for i in range(last, first + 1)), fold


def test_a_line_breaks_across_a_folded_stop_however_close_the_readings_around_it(db):
    """A stop of an hour between two long trips folds, and its readings either side are closer than the gap
    of the wide slots around it: the speed still breaks across it and SOC is dashed."""
    _every(db, _at(0), _at(10, 31), step_min=10, soc=60.0, speed_kmh=50)
    _every(db, _at(11, 30), _at(24), step_min=10, soc=55.0, speed_kmh=30)
    _trip(db, _at(0), _at(10, 30))
    _trip(db, _at(11, 30), _at(24))
    db._conn.commit()
    c = _chart(("soc", "speed"), fold=True)
    soc, speed = c["lines"]["soc"], c["lines"]["speed"]
    folded = [i for i, f in enumerate(c["fold_of"]) if f is not None]
    assert c["folds"] == [(_ts(10, 40), _ts(11, 20))]
    assert all(speed["data"][i] is None and soc["data"][i] is None for i in folded)
    assert all(soc["dashed"][i] is not None for i in folded) and speed["dashed"] is None


def test_a_frame_without_the_value_breaks_the_line(db):
    _row(db, _at(8), _at(8), outside_temp=5.0)
    _row(db, _at(8, 20), _at(8, 20), outside_temp=None)
    _row(db, _at(8, 40), _at(8, 40), outside_temp=7.0)
    db._conn.commit()
    line = _chart(("outside_temp",), buckets=144)["lines"]["outside_temp"]
    assert line["data"][2 * 50] is None and line["dashed"][2 * 50] is None   # 08:20, the frame without it


def test_another_car_is_not_drawn(db):
    _every(db, _at(6), _at(7), soc=60.0)
    _every(db, _at(6, 0.5), _at(7), soc=10.0, vehicle=2)         # its own clock, so not a repeat of car 1's frame
    db._conn.commit()
    assert min(v for v in _chart()["lines"]["soc"]["data"] if v is not None) == 60.0


def test_the_wallbox_comes_from_home_assistant(db):
    _every(db, _at(6), _at(7))
    db._conn.execute("INSERT INTO ha_samples (vehicle_id, recorded_at, kind, value) VALUES (1, ?, 'wallbox_power_kw', 7.9)",
                     (_at(6, 30).isoformat(),))
    db._conn.commit()
    assert _slot(_chart(("wallbox",))["lines"]["wallbox"]["data"], 6) == (7.9, 7.9)


def test_only_what_the_car_sends_can_be_added(db):
    _every(db, _at(6), _at(7), tire_fl_bar=2.5)
    db._conn.commit()
    have = db_reader.chart_available(1)
    assert {"soc", "tyre_fl"} <= have and not have & {"fuel_pct", "wallbox", "tyre_fr"}
    db._conn.execute("INSERT INTO ha_samples (vehicle_id, recorded_at, kind, value) VALUES (1, ?, 'wallbox_power_kw', 7.9)",
                     (_at(6, 30).isoformat(),))
    db._conn.commit()
    assert "wallbox" in db_reader.chart_available(1)


def test_what_the_car_sends_only_charging_or_awake_can_be_added_long_after(db, monkeypatch):
    """Time to full comes only in a charge and the tyres only awake: both can be added after more rows without
    them than the latest ones looked at, from the car's last charge (all 38 hours of it, the time to full coming
    in its 30th) and its last trip."""
    monkeypatch.setattr(db_reader, "_CHART_AVAILABLE_ROWS", 30)
    _row(db, _at(8, day=-1), _at(8, day=-1), remaining_charge_min=40)
    _charge(db, _at(2, day=-2), _at(16, day=-1), "AC")
    _every(db, _at(4), _at(5), tire_fl_bar=2.5)
    _trip(db, _at(4), _at(5))
    _every(db, _at(6), _at(8))
    db._conn.commit()
    assert {"time_to_full", "tyre_fl"} <= db_reader.chart_available(1)


def test_the_numbers_are_in_the_readers_units(db):
    _row(db, _at(6), _at(6), tire_fl_bar=2.0, speed_kmh=100, outside_temp=0.0)
    db._conn.commit()
    lines = _chart(("tyre_fl", "speed", "outside_temp"), system="imperial_us")["lines"]
    assert lines["tyre_fl"]["data"][12] == 29.0             # psi, a decimal less than bar
    assert lines["speed"]["data"][12] == 62
    assert lines["outside_temp"]["data"][12] == 32.0


# ── the car's state ──────────────────────────────────────────────────────────────────────────────────


def _trip(db, a, b, reconstructed=0):
    db._conn.execute("INSERT INTO trips (vehicle_id, started_at, ended_at, reconstructed) VALUES (1, ?, ?, ?)",
                     (a.isoformat(), b.isoformat(), reconstructed))


def _charge(db, a, b, kind):
    db._conn.execute("INSERT INTO charges (vehicle_id, started_at, ended_at, charge_type) VALUES (1, ?, ?, ?)",
                     (a.isoformat(), b.isoformat(), kind))


def test_the_state_is_what_mate_recorded_and_parked_the_rest(db):
    _every(db, _at(0), _at(24))
    _trip(db, _at(9), _at(10))
    _charge(db, _at(13), _at(15), "AC")
    _charge(db, _at(16), _at(16, 45), "DC")
    _charge(db, _at(20), _at(21), None)                      # from the cloud's history, of no known kind
    db._conn.commit()
    c = _chart()
    states = c["states"][::2]
    assert states[9] == "driving" and states[13] == states[14] == "charging_ac"
    assert states[16] == "charging_dc" and states[20] == "charging"
    assert states[0] == states[12] == states[23] == "parked"
    assert c["totals"]["driving"] == 3600 and c["coverage"] == 1.0


def test_a_slot_shared_equally_goes_to_the_state_that_wins_an_overlap(db):
    """A trip from 00:30 to 01:30 is half of each hour: both are driving, not the first parked."""
    _every(db, _at(0), _at(24))
    _trip(db, _at(0, 30), _at(1, 30))
    db._conn.commit()
    assert _chart()["states"][:4:2] == ["driving", "driving"]


def test_a_frame_standing_still_while_parked_is_the_car_asleep_and_no_rows_is_no_readings(db):
    _every(db, _at(0), _at(2))
    _every(db, _at(2), _at(5), frame="same")                  # 02:00 re-served for three hours
    _every(db, _at(5), _at(7))
    _every(db, _at(8), _at(24))                                # nothing written 07:00–08:00
    db._conn.execute("INSERT INTO poll_log (at, vehicle_id, kind, outcome) VALUES (?, 1, 'poll', 'answer')",
                     (_at(0).isoformat(),))
    db._conn.commit()
    c = _chart()
    states = c["states"][::2]
    assert states[3] == states[4] == "asleep" and states[1] == "parked"
    assert states[7] == "no_readings"
    assert c["reasons"] == {"not_running": pytest.approx(3600, abs=60)}
    assert c["coverage"] == pytest.approx(1 - (3 * 3600 + 3600) / 86400, abs=0.002)


def test_a_frame_standing_still_in_a_trip_is_the_car_sending_nothing_and_a_charge_shows_through_its_sleep(db):
    _every(db, _at(0), _at(2))
    _every(db, _at(2), _at(12), frame="same")                 # 02:00 re-served for ten hours
    _every(db, _at(12), _at(24))
    _trip(db, _at(3), _at(5))
    _charge(db, _at(8), _at(10), "AC")
    db._conn.commit()
    states = _chart()["states"][::2]
    assert states[2] == states[6] == states[11] == "asleep"
    assert states[3] == states[4] == "silent"
    assert states[8] == states[9] == "charging_ac"


def test_the_cover_of_fresh_readings_does_not_count_a_charge_the_car_said_nothing_through(db):
    """Three hours of an AC charge with one frame re-served: the strip says charging, as Mate recorded it,
    and the readings cover the rest of the day only."""
    _every(db, _at(0), _at(2))
    _every(db, _at(2), _at(5), frame="same", charging=1)
    _every(db, _at(5), _at(24))
    _charge(db, _at(2), _at(5), "AC")
    db._conn.commit()
    c = _chart()
    assert c["states"][4:10:2] == ["charging_ac"] * 3
    assert c["coverage"] == pytest.approx(21 / 24, abs=0.002)


def test_a_failing_cloud_is_said_to_be_why(db):
    _every(db, _at(0), _at(7))
    _every(db, _at(8), _at(24))
    db._conn.execute("INSERT INTO poll_log (at, vehicle_id, kind, outcome) VALUES (?, 1, 'poll', 'answer'), "
                     "(?, 1, 'poll', 'failed')", (_at(0).isoformat(), _at(7, 30).isoformat()))
    db._conn.commit()
    assert set(_chart()["reasons"]) == {"failed"}


def test_older_than_mates_log_of_polls_the_reason_is_unknown(db):
    _every(db, _at(0), _at(7))
    _every(db, _at(8), _at(24))
    db._conn.execute("INSERT INTO poll_log (at, vehicle_id, kind, outcome) VALUES (?, 1, 'poll', 'answer')",
                     (_at(12).isoformat(),))
    db._conn.commit()
    assert set(_chart()["reasons"]) == {"unknown"}


def test_no_rows_while_driving_is_the_car_sending_nothing(db):
    """Driving, the poller writes no row for a repeated frame: no rows then means no fresh frame."""
    _every(db, _at(0), _at(9, 30))
    _every(db, _at(10, 30), _at(24))
    _trip(db, _at(9), _at(11))
    db._conn.commit()
    states = _chart()["states"][::2]
    assert states[10] == "silent" and "no_readings" not in states


def test_driving_out_of_contact(db):
    _every(db, _at(0), _at(24))
    _trip(db, _at(9), _at(10), reconstructed=1)
    db._conn.execute("INSERT INTO offline_gaps (vehicle_id, started_at, ended_at, distance_km) VALUES (1, ?, ?, 12)",
                     (_at(14).isoformat(), _at(15).isoformat()))
    db._conn.commit()
    states = _chart()["states"][::2]
    assert states[9] == states[14] == "out_of_contact"


def test_what_retention_removed_except_the_charges_it_keeps(db):
    lo = HI - timedelta(days=3)
    _every(db, lo + timedelta(hours=2), lo + timedelta(hours=22), charging=1)
    _charge(db, lo + timedelta(hours=2), lo + timedelta(hours=22), "AC")
    _every(db, HI - timedelta(days=1), HI)
    db._conn.execute("INSERT INTO settings (key, value) VALUES ('positions_retention_days', '1')")
    db._conn.commit()
    c = _chart(buckets=3, lo=lo)
    assert c["states"][::2] == ["charging_ac", "removed", "parked"]


def test_retention_keeps_an_open_trip_from_its_start_and_so_does_the_chart(db):
    """As the poller prunes: a car's trip still open keeps that car's rows from its start, however old."""
    lo = HI - timedelta(days=3)
    _every(db, lo, HI)
    db._conn.execute("INSERT INTO trips (vehicle_id, started_at) VALUES (1, ?)", (lo.isoformat(),))
    db._conn.execute("INSERT INTO settings (key, value) VALUES ('positions_retention_days', '1')")
    db._conn.commit()
    c = _chart(buckets=3, lo=lo)
    assert "removed" not in c["states"] and c["coverage"] == 1.0


def test_retention_leaves_a_day_as_it_was_known(db):
    """A day of the car added to Mate the day before, with two trips: retention removes its rows and keeps the
    trips, so its stops fold as before and its time is still said."""
    db._conn.execute("UPDATE vehicles SET created_at = ? WHERE id = 1", ((LO - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),))
    _every(db, _at(0), _at(24), step_min=10)
    _trip(db, _at(8), _at(9))
    _trip(db, _at(17), _at(18))
    db.set_setting("poll_parked", "300")        # a row every 10 minutes is then no gap
    db._conn.commit()

    def day():
        return db_reader.stats_chart(1, LO, HI, ["soc"], [], 48, "metric", fold=True)
    kept = day()
    assert db.prune_positions(1) == 144
    db.set_setting("positions_retention_days", "1")
    pruned = day()
    assert pruned["folds"] == kept["folds"] and len(kept["folds"]) == 3
    assert pruned["totals"] == {"removed": 22 * 3600, "driving": 7200}
    assert pruned["states"] == [{"parked": "removed"}.get(s, s) for s in kept["states"]]   # the trips show through


def test_rows_older_than_the_retention_keeps_are_drawn_until_they_are_removed(db):
    """The retention set to a day and nothing pruned yet: the day before is what its rows say, not removed."""
    _every(db, _at(0, day=-1), HI)
    db.set_setting("positions_retention_days", "1")
    db._conn.commit()
    c = _chart(lo=_at(0, day=-1))
    assert c["totals"] == {"parked": 2 * 86400} and c["coverage"] == 1.0


def test_rows_without_the_cars_clock_after_one_with_it_are_covered_as_they_are_drawn(db):
    """One frame with the car's clock, then two hours of rows without it, the SOC changing every minute: each
    is a reading on the line and in the cover, and that the car's clock is missing is said."""
    _row(db, _at(10), _at(10), soc=80.0)
    for i in range(1, 120):
        _row(db, _at(10, i), soc=80.0 - i / 10)
    db._conn.commit()
    c = _chart(buckets=24, lo=_at(10), hi=_at(12))
    assert c["coverage"] == 1.0 and "asleep" not in c["states"] and c["no_clock"] is True


def test_nothing_is_said_before_the_cars_first_row(db):
    _every(db, _at(12), _at(24))
    db._conn.commit()
    states = _chart()["states"][::2]
    assert states[:12] == [None] * 12 and states[12] == "parked"
    assert _chart(lo=datetime(1, 1, 1, 0, 5, tzinfo=timezone.utc))["totals"] == {"parked": 12 * 3600}


def test_a_charge_from_before_the_car_was_added_is_drawn(db):
    """A charge entered by hand from the day before Mate had the car: Mate knows the car since then, and from
    its end to the car's first row it has no readings. Nor is that a stop: what folds is from the car's adding."""
    db._conn.execute("UPDATE vehicles SET created_at = ? WHERE id = 1", (_at(0).strftime("%Y-%m-%d %H:%M:%S"),))
    _charge(db, _at(4, day=-1), _at(6, day=-1), "AC")
    _every(db, _at(1), _at(2))
    db._conn.commit()
    c = _chart(buckets=4, lo=_at(3, day=-1), hi=_at(7, day=-1))
    assert c["states"][::2] == [None, "charging_ac", "charging_ac", "no_readings"]
    assert _chart(buckets=48, lo=_at(3, day=-1), hi=_at(2), fold=True)["folds"] == [(_ts(0), _ts(2))]


@pytest.mark.parametrize("record, since", [
    ("INSERT INTO ha_samples (vehicle_id, recorded_at, kind, value) VALUES (1, :at, 'wallbox_power_kw', 7.2)", _at(6)),
    ("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, 'unlocked', :at, NULL, 1)", _at(6)),
    ("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, 'cable', :at, :frame, 1)", _at(5, 20)),
    ("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, 'cable', :at, :ahead, 1)", _at(6)),
    ("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, 'cable', :at, :micro, 1)", _at(6)),
    ("INSERT INTO offline_gaps (vehicle_id, started_at, ended_at, distance_km) VALUES (1, :at, :at, 12)", _at(6))])
def test_mate_knows_the_car_from_any_record_the_chart_draws(db, record, since):
    """Its rows gone and no trip or charge left: a wallbox sample, an event (where the strip puts it: the cable
    went in at 05:20 by the car's clock, written at 06:00, or at 06:00 when that clock said 06:05 or a time
    no calendar has) or a drive out of contact is still the car's history, the chart has the car from it."""
    assert _chart()["start"] == HI.timestamp()
    db._conn.execute(record, {"at": _at(6).isoformat(), "frame": _ms(_at(5, 20)), "ahead": _ms(_at(6, 5)),
                              "micro": _ms(_at(6)) * 1000})
    db._conn.commit()
    assert _chart()["start"] == since.timestamp()


def test_a_stretch_without_rows_or_fresh_frames_is_the_same_however_short_the_period(db):
    """The car added at midnight and first heard at 06:00, nothing written 06:00–06:30, and the 07:00 frame
    re-served for two hours: a minute or ten of any of them, shorter than the waits that tell them, is what
    the day says it is."""
    db._conn.execute("UPDATE vehicles SET created_at = ? WHERE id = 1", (_at(0).strftime("%Y-%m-%d %H:%M:%S"),))
    _row(db, _at(6), _at(6))
    _every(db, _at(6, 30), _at(7))
    _every(db, _at(7), _at(9), frame="same")
    _every(db, _at(9), _at(10))
    db._conn.commit()
    s = timedelta(seconds=30)
    for lo, hi, state in ((_at(5), _at(5, 1), "no_readings"), (_at(6) + s, _at(6, 1) + s, "no_readings"),
                          (_at(7, 10), _at(7, 20), "asleep")):
        c = _chart(buckets=2, lo=lo, hi=hi)
        assert c["totals"] == {state: (hi - lo).total_seconds()} and c["coverage"] == 0.0, lo


def test_a_frame_that_came_late_still_tells_the_period_before_it(db):
    """The car's 12:05 frame came at 12:31 and was re-served until the next one at 14:00: ten minutes from 12:10
    are the car asleep, as the afternoon says, though a fresh row came after them before its clock passed them."""
    _every(db, _at(12), _at(12, 31), frame="same")
    for m in range(31, 120):
        _row(db, _at(12, m), _at(12, 5))
    _every(db, _at(14), _at(15))
    db._conn.commit()
    afternoon = db_reader.stats_chart(1, _at(12), _at(15), ["soc"], [], 36, "metric", now=HI)   # slots of 5 min
    ten = db_reader.stats_chart(1, _at(12, 10), _at(12, 20), ["soc"], [], 2, "metric", now=HI)
    assert afternoon["states"][4:8:2] == ["asleep"] * 2
    assert ten["totals"] == {"asleep": 600} and ten["coverage"] == 0.0


@pytest.mark.parametrize("served", ["older", "again"])
def test_a_frame_served_again_is_no_reading(db, served):
    """Fresh frames each minute, and at 12:41 the cloud serves 12:00's again: after newer ones, or after a row
    without the car's clock that follows the 12:00 frame re-served through a sleep. Neither is a reading, so no
    silence goes back to 12:00, and a period ending before 12:41 or beginning just after it draws its time as
    the hour does."""
    if served == "older":
        for m in range(180):
            if m != 101:
                _row(db, _at(11, m), _at(11, m), soc=80 - m / 10)
        _row(db, _at(12, 41), _at(12), soc=74.0)
    else:
        _every(db, _at(11), _at(12))
        _every(db, _at(12), _at(12, 41), frame="same")
        _row(db, _at(12, 40) + timedelta(seconds=30))
        _row(db, _at(12, 41), _at(12))
        _every(db, _at(12, 42), _at(14))
    db._conn.commit()

    def chart(lo, hi):
        return db_reader.stats_chart(1, lo, hi, ["soc"], [], int((hi - lo).total_seconds() // 30), "metric", now=HI)
    hour = chart(_at(12), _at(13))
    asleep = 0 if served == "older" else 40 * 60 + 30            # 12:00 till the row without the clock
    assert hour["totals"] == {"parked": 3600 - asleep, **({"asleep": asleep} if asleep else {})}
    for lo, hi in ((_at(12, 10), _at(12, 30)), (_at(12, 41) + timedelta(seconds=30), _at(12, 44))):
        c, k = chart(lo, hi), int((lo - _at(12)).total_seconds() // 30) * 2
        assert c["states"] == hour["states"][k:k + len(c["states"])], lo
        assert c["lines"]["soc"]["data"][0] == hour["lines"]["soc"]["data"][k], lo
    if served == "older":
        assert _slot(hour["lines"]["soc"]["data"], 82) == (69.9, 69.9)   # on from 12:40 to 12:42, not 12:00's 74


@pytest.mark.parametrize("served, lo", [
    ({101: (None, 69.85), 102: (_at(12), 74.0)}, _at(12, 41) + timedelta(seconds=30)),
    ({101: (_at(12), 74.0), 102: (_at(12, 10), 73.0)}, _at(12, 42) + timedelta(seconds=30)),
    ({101: (_at(12), 74.0), 102: (None, 69.85), 103: (_at(12, 10), 73.0)}, _at(12, 42) + timedelta(seconds=30)),
    ({100: (_at(12, 44), 70.0), 101: (None, 69.85)}, _at(12, 41) + timedelta(seconds=30))],
    ids=["after a row without the clock", "twice", "twice around a row without the clock",
         "after a clock ahead of Mate's and a row without one"])
def test_a_period_begins_knowing_the_newest_frame_read_before_it(db, served, lo):
    """Fresh frames each minute, and from 12:41 the cloud serves older ones again: 12:00's after a row without
    the car's clock, 12:10's after 12:00's, or after 12:00's and such a row; or the frames after such a row are
    older than the one before it, of 12:40 with the car's clock at 12:44. A period beginning before the next
    fresh frame draws the car's state and its SOC as the hour does."""
    for m in range(180):
        t = _at(11, m)
        frame, soc = served.get(m, (t, 80 - m / 10))
        _row(db, t, frame, soc=soc)
    db._conn.commit()

    def chart(lo, hi):
        return db_reader.stats_chart(1, lo, hi, ["soc"], [], int((hi - lo).total_seconds() // 30), "metric", now=HI)
    hour, c = chart(_at(12), _at(13)), chart(lo, _at(12, 45))
    k = int((lo - _at(12)).total_seconds() // 30) * 2
    assert hour["totals"] == {"parked": 3600}
    assert c["states"] == hour["states"][k:k + len(c["states"])]
    assert c["lines"]["soc"]["data"] == hour["lines"]["soc"]["data"][k:k + len(c["states"])]


@pytest.mark.parametrize("clock", ["on its first row", "on none", "back in the period", "back just after it"])
def test_a_short_period_does_not_read_the_history_without_the_cars_clock(db, clock):
    """Rows without the car's clock each half a minute, the SOC changing: the last ten minutes take the same
    work after 20,000 of them as after 200, with the car's clock on the first or on none, or on the first and
    back in the period's third minute or in the first row after it."""
    back = {"back in the period": HI - timedelta(minutes=7), "back just after it": HI}.get(clock)
    for vehicle, rows in ((1, 200), (2, 20000)):
        for i in range(rows + 1):
            t = HI - timedelta(seconds=30 * (rows - i))
            _row(db, t, t if i == 0 and clock != "on none" or t == back else None, vehicle=vehicle, soc=50 + i % 400 / 10)
    db._conn.commit()

    def work(vehicle):
        steps = []
        db_reader._get().set_progress_handler(lambda: steps.append(1), 100)
        try:
            db_reader.stats_chart(vehicle, HI - timedelta(minutes=10), HI, ["soc"], [], 20, "metric", now=HI)
        finally:
            db_reader._get().set_progress_handler(None, 0)
        return len(steps)
    assert work(2) <= work(1) + 5


def test_a_late_frame_after_rows_without_the_clock_leaves_them_covered(db):
    """Fresh frames till noon, rows without the car's clock each minute after it, the SOC changing, and at 12:41
    the car's 12:01 frame before fresh ones again: the twenty minutes from 12:10 are covered, as a period ending
    before the late frame says, not the car asleep since 12:01."""
    _every(db, _at(11), _at(12, 1))
    for m in range(1, 41):
        _row(db, _at(12, m), soc=60 - m / 10)
    _row(db, _at(12, 41), _at(12, 1), soc=59.9)
    _every(db, _at(12, 42), _at(14))
    db._conn.commit()
    short, long = (_chart(buckets=int((hi - _at(12, 10)).total_seconds() // 30), lo=_at(12, 10), hi=hi)
                   for hi in (_at(12, 30), _at(12, 50)))
    assert short["coverage"] == 1.0 and long["totals"] == {"parked": 2400}
    assert long["states"][:len(short["states"])] == short["states"]


def test_a_frame_served_again_is_told_by_its_own_clock_also_ahead_of_mates(db):
    """The car's clock 48 s ahead of Mate's, and at 12:41 its 12:40 frame served again after a row without the
    clock: the hour, and a period beginning just before it, are what they are without that row."""
    for m in range(120):
        if m != 41:
            _row(db, _at(12, m), _at(12, m) + timedelta(seconds=48), soc=80 - m / 10)
    _row(db, _at(12, 40) + timedelta(seconds=30), soc=75.95)
    db._conn.commit()

    def charts():
        return [_chart(buckets=int((hi - lo).total_seconds() // 30), lo=lo, hi=hi)
                for lo, hi in ((_at(12), _at(13)), (_at(12, 40) + timedelta(seconds=30), _at(12, 45)))]
    without = charts()
    _row(db, _at(12, 41), _at(12, 40) + timedelta(seconds=48), soc=76.0)
    db._conn.commit()
    for c, w in zip(charts(), without):
        assert (c["lines"], c["states"], c["coverage"]) == (w["lines"], w["states"], w["coverage"])


def test_a_car_clock_far_ahead_of_mates_orders_no_frames(db):
    """The car's clock an hour ahead till noon, then set right. As for the car's position (gps_position), a
    frame more than five minutes ahead of Mate's clock cannot be ordered, so it is one without the car's clock:
    the frames after noon are readings, not the car asleep until its clock passes 13:00 again, and the hour from
    noon draws them as the two hours do."""
    for m in range(120):
        t = _at(11, m)
        _row(db, t, t + timedelta(hours=1) if t < _at(12) else t, soc=80 - m / 10)
    db._conn.commit()
    two, noon = _chart(buckets=240, lo=_at(11), hi=_at(13)), _chart(buckets=120, lo=_at(12), hi=_at(13))
    assert two["totals"] == {"parked": 7200} and two["coverage"] == 1.0 and two["no_clock"] is True
    assert (noon["states"], noon["lines"]["soc"]["data"]) == (two["states"][240:], two["lines"]["soc"]["data"][240:])


# ── event strips ─────────────────────────────────────────────────────────────────────────────────────


def _event(db, kind, state, dt):
    db._conn.execute("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, ?, ?, ?, ?)",
                     (kind, dt.isoformat(), _ms(dt), state))


def test_an_event_begun_before_the_period_shows_from_its_start(db):
    _every(db, _at(0), _at(24))
    _event(db, "cable", 1, _at(0, day=-1))
    _event(db, "cable", 0, _at(5, 30))
    db._conn.commit()
    strip = _chart(strips=("cable",))["strips"]["cable"][::2]
    assert strip[:6] == [1] * 6 and strip[6:] == [None] * 18


def test_an_event_is_in_the_period_by_the_clock_it_is_drawn_by(db):
    """The cable plugged in by the car's clock at 00:55 and written by Mate at 01:01: a chart to 01:00 has it
    from 00:55, as one to 02:00 does. Its end at 01:30 came in a frame without the clock: Mate's time."""
    _every(db, _at(0), _at(2))
    db._conn.execute("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, 'cable', ?, ?, 1), "
                     "(1, 'cable', ?, NULL, 0)", (_at(1, 1).isoformat(), _ms(_at(0, 55)), _at(1, 30).isoformat()))
    db._conn.commit()
    to_one = _chart(strips=("cable",), buckets=12, lo=_at(0), hi=_at(1))["strips"]["cable"][::2]
    to_two = _chart(strips=("cable",), buckets=24, lo=_at(0), hi=_at(2))["strips"]["cable"][::2]
    assert to_one == [None] * 11 + [1] and to_two == [None] * 11 + [1] * 7 + [None] * 6


@pytest.mark.parametrize("ahead_min, out_min", [(60, 5), (4, 2)])
def test_an_event_is_never_placed_after_mate_wrote_it(db, ahead_min, out_min):
    """The cable went in at 12:00 with the car's clock an hour, or four minutes, ahead, and came out once the
    clock was set right: it is drawn from 12:00 until it came out, not lost to a start after its end."""
    _every(db, _at(11), _at(14))
    db._conn.execute("INSERT INTO events (vehicle_id, kind, at, frame_ts, state) VALUES (1, 'cable', ?, ?, 1), "
                     "(1, 'cable', ?, ?, 0)", (_at(12).isoformat(), _ms(_at(12, ahead_min)),
                                              _at(12, out_min).isoformat(), _ms(_at(12, out_min))))
    db._conn.commit()
    strip = _chart(strips=("cable",), buckets=180, lo=_at(11), hi=_at(14))["strips"]["cable"][::2]
    assert strip == [None] * 60 + [1] * out_min + [None] * (120 - out_min)


def test_an_event_is_paired_in_the_order_it_was_written_before_the_period_cuts_it(db):
    """Two cables written one after the other, 10:10–10:50 and then 10:05–10:15 (a host clock stepped back):
    the ten minutes from 10:20 are inside the first, plugged in, as the hour around them shows."""
    _every(db, _at(10), _at(11))
    for state, m in ((1, 10), (0, 50), (1, 5), (0, 15)):
        _event(db, "cable", state, _at(10, m))
    db._conn.commit()
    hour = _chart(strips=("cable",), buckets=12, lo=_at(10), hi=_at(11))["strips"]["cable"][::2]
    ten = _chart(strips=("cable",), buckets=10, lo=_at(10, 20), hi=_at(10, 30))["strips"]["cable"][::2]
    assert hour[4:6] == [1, 1] and ten == [1] * 10


def test_a_door_open_for_a_minute_shows_in_a_long_period(db):
    _every(db, _at(0), _at(24), step_min=10)
    _event(db, "door_rear_left", 1, _at(14, 2))
    _event(db, "door_rear_left", 0, _at(14, 3))
    db._conn.commit()
    lo = HI - timedelta(days=30)
    strip = _chart(strips=("doors",), buckets=30, lo=lo)["strips"]["doors"][::2]
    assert strip.count(1) == 1 and strip[-1] == 1


def test_a_period_in_mates_zone_reads_from_its_first_minute(db):
    """Times are stored in UTC: a period given in Mate's zone is the same instants, not an hour later."""
    from zoneinfo import ZoneInfo
    _every(db, _at(0, 10), _at(0, 50), step_min=10, soc=61.0)
    db._conn.commit()
    warsaw = ZoneInfo("Europe/Warsaw")
    chart = _chart(lo=LO.astimezone(warsaw), hi=HI.astimezone(warsaw))
    assert _slot(chart["lines"]["soc"]["data"], 0) == (61.0, 61.0)


def test_a_slow_line_runs_to_the_periods_edges_from_the_readings_around_it(db):
    """The car asleep across both edges: its last reading before the period and its first after it carry the
    dashed line to the edges, as across any gap inside the period. The last row before the period repeats
    a frame of hours before, so that frame is the reading, not the row."""
    _row(db, _at(-3), _at(-3), soc=70.0)
    _every(db, _at(-2), _at(1), step_min=30, frame=None, soc=70.0)
    db._conn.execute("UPDATE positions SET frame_ts = ? WHERE frame_ts IS NULL", (_ms(_at(-3)),))
    _row(db, _at(1), _at(1), soc=65.0)                         # 1h30 after the last row, 4 h after its frame
    _every(db, _at(1, 30), _at(27), step_min=30, frame=None, soc=65.0)
    db._conn.execute("UPDATE positions SET frame_ts = ? WHERE frame_ts IS NULL", (_ms(_at(1)),))
    _row(db, _at(27), _at(27), soc=50.0)
    db._conn.commit()
    soc = db_reader.stats_chart(1, LO, HI, ["soc"], [], 24, "metric", now=HI + timedelta(days=1))["lines"]["soc"]
    assert soc["data"][0] is None and 65.0 < soc["dashed"][0] < 70.0
    assert soc["data"][-1] is None and 50.0 < soc["dashed"][-1] < 65.0


def test_the_dashed_line_is_the_same_straight_line_however_far_one_zooms_in(db):
    """100 % at midnight, 52 % a day later and nothing between: an hour of that day lies on the line between
    the two, whether the period is the day or the hour (each end of the line is where it is drawn: a place
    in the period, or the reading itself beyond its edge)."""
    _row(db, _at(0), _at(0), soc=100.0)
    _row(db, _at(24), _at(24), soc=52.0)
    db._conn.commit()
    day = db_reader.stats_chart(1, LO, HI, ["soc"], [], 24, "metric", now=HI + timedelta(hours=1))
    hour = db_reader.stats_chart(1, _at(8), _at(9), ["soc"], [], 4, "metric", now=HI + timedelta(hours=1))
    dashed = hour["lines"]["soc"]["dashed"]
    assert dashed[0] == pytest.approx(84.0, abs=0.1) and dashed[-1] == pytest.approx(82.25, abs=0.1)
    assert day["lines"]["soc"]["dashed"][16] == pytest.approx(dashed[0], abs=1.0)   # within half an hour's slot


def test_without_the_cars_clock_the_readings_around_the_period_are_fresh_ones_too(db):
    """Three hours of one row repeated: ten minutes in their middle have no reading, and the rows either
    side of them, repeats too, are not readings ten minutes apart that a line goes on across."""
    _every(db, _at(10), _at(13), frame=None, speed_kmh=0, soc=60.0)
    _row(db, _at(13), soc=59.0, speed_kmh=0)
    db._conn.commit()
    d = _chart(keys=("speed", "soc"), buckets=40, lo=_at(11, 25), hi=_at(11, 35))
    assert all(v is None for v in d["lines"]["speed"]["data"])
    assert all(v is None for v in d["lines"]["soc"]["data"]) and 59.0 < d["lines"]["soc"]["dashed"][0] < 60.0


def test_the_readings_around_a_short_period_are_the_ones_a_longer_one_draws(db):
    """Rows with the car's clock and without it in turn: the reading just after 12:05–12:15 is the new clock
    at 12:20, and the one before 12:41–12:44 the 12:20 row the 12:40 one repeats. Each instant of the short
    period is drawn as the hour around it draws it, on slots of the same 30 s."""
    _row(db, _at(12), soc=60.0)
    _row(db, _at(12, 20), _at(12, 20), soc=60.0)
    _row(db, _at(12, 40), soc=60.0)
    _row(db, _at(12, 45), _at(12, 45), soc=54.0)
    db._conn.commit()

    def drawn(lo, hi, at):
        soc = db_reader.stats_chart(1, lo, hi, ["soc"], [], int((hi - lo).total_seconds() // 30), "metric",
                                    now=HI)["lines"]["soc"]
        i = int((at - lo).total_seconds() // 30) * 2
        return soc["data"][i], soc["dashed"][i]
    for lo, hi, at in ((_at(12, 5), _at(12, 15), _at(12, 10)), (_at(12, 41), _at(12, 44), _at(12, 42))):
        assert drawn(lo, hi, at) == drawn(_at(12), _at(13), at), at
    assert drawn(_at(12, 41), _at(12, 44), _at(12, 42)) == (54.7, None)


# ── folded stops ─────────────────────────────────────────────────────────────────────────────────────


def _ts(h, m=0):
    return _at(h, m).timestamp()


def test_a_long_stop_folds_to_a_few_slots_and_the_trips_take_the_rest(db):
    """Stops longer than half an hour, outside ten minutes either side of a trip or charge, fold; the trips
    then share the other slots evenly in time."""
    _every(db, _at(0), _at(24))
    _trip(db, _at(8), _at(9))
    _charge(db, _at(17), _at(18), "AC")
    db._conn.commit()
    plain, c = _chart(buckets=48), _chart(buckets=48, fold=True)
    assert c["folds"] == [(_ts(0), _ts(7, 50)), (_ts(9, 10), _ts(16, 50)), (_ts(18, 10), _ts(24))]
    assert [c["fold_of"].count(i) for i in range(3)] == [2 * db_reader.CHART_FOLD_SLOTS] * 3
    assert c["times"] == sorted(c["times"]) and c["times"][0] == _ms(LO)
    assert c["states"][::2].count("driving") > 5 * plain["states"][::2].count("driving")
    assert c["totals"] == plain["totals"] and c["coverage"] == plain["coverage"]   # in time, as ever


def test_a_short_stop_stays_in_scale(db):
    _every(db, _at(0), _at(24))
    _trip(db, _at(10), _at(10, 30))
    _trip(db, _at(11), _at(11, 30))                            # 10:40–10:50 between their margins
    db._conn.commit()
    assert _chart(buckets=48, fold=True)["folds"] == [(_ts(0), _ts(9, 50)), (_ts(11, 40), _ts(24))]


def test_the_longest_stops_fold_while_they_take_half_the_axis_at_most(db):
    _every(db, _at(0), _at(24))
    for h in (2, 5, 9, 14, 20):
        _trip(db, _at(h), _at(h, 20))
    db._conn.commit()
    # 24 slots: half of them is three stops of four; the longest are 14:30–19:50, 09:30–13:50, 20:30–24:00.
    assert _chart(buckets=24, fold=True)["folds"] == [(_ts(9, 30), _ts(13, 50)), (_ts(14, 30), _ts(19, 50)),
                                                       (_ts(20, 30), _ts(24))]


def test_nothing_folds_before_the_cars_first_row_nor_while_it_drove_out_of_contact(db):
    """The car's first row at 10:00, 12 km driven out of contact until 11:00 and a trip from 12:00: the stops
    are 11:10–11:50 and from 13:10; the time before 10:00 is none."""
    _every(db, _at(10), _at(24))
    db._conn.execute("INSERT INTO offline_gaps (vehicle_id, started_at, ended_at, distance_km) VALUES (1, ?, ?, 12)",
                     (_at(10).isoformat(), _at(11).isoformat()))
    _trip(db, _at(12), _at(13))
    db._conn.commit()
    assert _chart(buckets=48, fold=True)["folds"] == [(_ts(11, 10), _ts(11, 50)), (_ts(13, 10), _ts(24))]


def test_a_trip_or_charge_just_outside_the_period_keeps_its_margin_inside(db):
    _every(db, _at(0), _at(24))
    _trip(db, _at(7), _at(7, 58))
    _trip(db, _at(12), _at(13))
    _charge(db, _at(16, 5), _at(17), "AC")
    db._conn.commit()
    c = db_reader.stats_chart(1, _at(8), _at(16), ["soc"], [], 48, "metric", now=HI, fold=True)
    assert c["folds"] == [(_ts(8, 8), _ts(11, 50)), (_ts(13, 10), _ts(15, 55))]


def test_a_stop_folds_only_while_it_is_half_of_the_axis_as_drawn_at_most(db):
    """10:00–12:00 after a trip that ended at 09:51: its margin leaves a minute of the period, two slots of the
    least width, so a fold of four would be two thirds of the axis. Nothing folds."""
    _every(db, _at(8), _at(12))
    _trip(db, _at(9), _at(9, 51))
    db._conn.commit()
    c = db_reader.stats_chart(1, _at(10), _at(12), ["soc"], [], 240, "metric", now=HI, fold=True)
    assert c["folds"] == [] and len(c["times"]) == 2 * 240


def test_with_no_trip_or_charge_nothing_folds(db):
    _every(db, _at(0), _at(24))
    db._conn.commit()
    c = _chart(buckets=48, fold=True)
    assert c["folds"] == [] and c["times"] == _chart(buckets=48)["times"]


def test_a_fold_leaves_the_axis_its_number_of_slots(db):
    """Two short stretches between folds each get a slot their share would not give them: the long one gives
    them up, so the axis still has the slots it was asked for."""
    edges, folds = db_reader._chart_fold(0, 80601, [(0, 36000), (50000, 50001), (80000, 80001)], 16)
    assert len(folds) == 2 and len(edges) == 17 and edges == sorted(edges)


def test_the_slots_given_up_come_from_whichever_stretch_is_then_most_over_its_share(db):
    """Eight short stretches are owed a slot each beyond their share; two equal long ones give those up in
    turn and stay equal."""
    m, h = db_reader.CHART_FOLD_MARGIN_S, 3600
    kept, x = [], 0
    for length in [72 * h] * 2 + [25 * 60] * 8:
        kept.append((x, x + length))
        x += length + 2 * h
    edges, folds = db_reader._chart_fold(0, kept[-1][1], [(a + m, b - m) for a, b in kept], 150)
    slots = [sum(a <= e < b for e in edges[:-1]) for a, b in kept]
    assert len(folds) == 9 and slots == [53, 53] + [1] * 8


def test_an_event_is_drawn_whatever_was_written_after_it_with_the_clock_set_back(db):
    """The cable was in from 10:00 to 11:00; a later pair was written with the host clock two days behind."""
    _every(db, _at(9), _at(12))
    for state, dt in ((1, _at(10)), (0, _at(11)), (1, _at(10) - timedelta(days=2)), (0, _at(11) - timedelta(days=2))):
        _event(db, "cable", state, dt)
    db._conn.commit()
    strip = _chart(strips=("cable",), buckets=3, lo=_at(9), hi=_at(12))["strips"]["cable"][::2]
    assert strip == [None, 1, None]


def test_a_day_without_events_reads_the_end_written_with_the_clock_set_back(db):
    """The cable went in at 10:00 and came out after the host clock was set back, written as 09:00: two days
    later it is not in."""
    later = _at(9) + timedelta(days=2)
    _every(db, later, later + timedelta(hours=3))
    _event(db, "cable", 1, _at(10))
    _event(db, "cable", 0, _at(9))
    db._conn.commit()
    strip = _chart(strips=("cable",), buckets=3, lo=later, hi=later + timedelta(hours=3))["strips"]["cable"][::2]
    assert strip == [None, None, None]


def test_a_strip_reads_the_events_of_its_period_not_the_kinds_history(db, monkeypatch):
    """A thousand cable events written after the day drawn: none of them is read for its strip."""
    _every(db, _at(9), _at(12))
    later = _at(10) + timedelta(days=3)
    for state, dt in [(1, _at(10)), (0, _at(11))] + [(1 - k % 2, later + timedelta(minutes=k)) for k in range(1000)]:
        _event(db, "cable", state, dt)
    db._conn.commit()
    real, read = db_reader._utc, []
    monkeypatch.setattr(db_reader, "_utc", lambda value: (read.append(value), real(value))[1])
    assert _chart(strips=("cable",), buckets=3, lo=_at(9), hi=_at(12))["strips"]["cable"][::2] == [None, 1, None]
    assert not [value for value in read if isinstance(value, str) and "T" in value and value >= later.isoformat()]
