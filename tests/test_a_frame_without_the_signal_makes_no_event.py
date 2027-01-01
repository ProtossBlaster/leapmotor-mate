"""A frame that says nothing about a state neither opens nor closes it.

READY is stored as NULL when the car did not send it; such a row is skipped for that kind, and the
first row that does say something is the baseline, not a change. The same holds for the lock, the
doors, the tailgate and the windows, from either writer of `positions`: a frame without the lock's
signal, or with an empty one, is not an unlocked car, and one without a door's is not that door shut.
"""
import db_reader
import events as E
import pytest
from events_fixture import Car, signal

_SAID_NOTHING = ("is_locked", "door_driver_open", "trunk_open", "window_fl_open", "window_fr_open", "thermal_request")


def test_a_null_ready_is_skipped_and_the_first_reading_is_the_baseline(tmp_path):
    car = Car(tmp_path)
    for _ in range(3):
        car.frame(**{"1258": None})
    car.frame(**{"1258": 1})
    car.frame(**{"1258": 1})
    car.derive()
    assert car.events() == [], "the first frame that reports READY is where counting starts"
    off = car.frame(**{"1258": 0})
    car.frame(**{"1258": 0})
    car.derive()
    assert car.events() == [("ready", 0, off["recorded_at"])]


def test_the_rules_say_nothing_about_a_null_column():
    row = {"is_locked": None, "plug_connected": None, "ac_port_mode": None,
           "gear": "P", "speed_kmh": 0, "climate_on": None, "ready": None, "trunk_open": None,
           "tire_rr_alarm": None}
    for kind in ("unlocked", "cable", "v2l", "climate", "ready", "trunk", "tyre_rr"):
        assert E.RULES[kind](row) is None, kind


@pytest.mark.parametrize("nothing", [None, ""], ids=["left out", "empty"])
def test_a_frame_without_the_lock_or_a_door_changes_neither(tmp_path, nothing):
    car = Car(tmp_path)
    car.frame()
    car.frame()
    opened = car.frame(**{"1277": 1})
    car.frame(**{"1277": 1})
    for _ in range(2):
        row = car.frame(**{"1298": nothing, "1277": nothing, "1281": nothing, "1693": nothing, "1694": nothing, "1186": nothing})
        assert [row[c] for c in _SAID_NOTHING] == [None] * 6
    car.derive()
    assert car.events() == [("door_driver", 1, opened["recorded_at"])], "still locked, the door still open"


@pytest.mark.parametrize("nothing", [None, ""], ids=["left out", "empty"])
def test_the_webs_row_of_such_a_frame_says_nothing_either(tmp_path, monkeypatch, nothing):
    car = Car(tmp_path)
    car.frame()
    monkeypatch.setattr(db_reader, "DB_PATH", car.path)
    db_reader.save_fresh_signals(signal(car.t, **{"1298": nothing, "1277": nothing, "1281": nothing, "1693": nothing, "1694": nothing, "1186": nothing}))
    row = car.db._conn.execute("SELECT * FROM positions ORDER BY id DESC LIMIT 1").fetchone()
    assert [row[c] for c in _SAID_NOTHING] == [None] * 6
    assert (row["door_passenger_open"], row["window_rl_open"], row["window_rr_open"]) == (0, 0, 0), "what it did say is stored"


def test_a_zero_is_a_reading_for_both_writers(tmp_path, monkeypatch):
    car = Car(tmp_path)
    zeros = {"1298": 0, "1277": 0, "1281": 0, "1693": 0, "1694": 0, "1186": 0}
    row = car.frame(**zeros)
    assert [row[c] for c in _SAID_NOTHING] == [0] * 6
    monkeypatch.setattr(db_reader, "DB_PATH", car.path)
    db_reader.save_fresh_signals(signal(car.t, **zeros))
    row = car.db._conn.execute("SELECT * FROM positions ORDER BY id DESC LIMIT 1").fetchone()
    assert [row[c] for c in _SAID_NOTHING] == [0] * 6
