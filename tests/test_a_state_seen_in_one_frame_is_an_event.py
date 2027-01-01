"""A change of the car's state is an event at the first frame that shows it.

A door is open for less time than two polls are apart: the frame that shows it open, with the next
showing it closed again, is somebody getting in, and makes both events. The event's time is that
frame's, and so are the position, charge level, odometer and temperatures stored with it. Both ends
are stored, state 1 when the state begins and 0 when it ends.
"""
import json

import events as E
from events_fixture import Car


def _settle(car):
    """Two frames of the default state: the baseline every kind is confirmed in."""
    car.frame()
    car.frame()
    car.derive()
    assert car.events() == []


def test_a_state_seen_in_one_frame_begins_and_ends(tmp_path):
    car = Car(tmp_path)
    _settle(car)
    opened = car.frame(**{"1277": 1})          # a front door open for one poll
    closed = car.frame()
    car.frame()
    car.derive()
    assert car.events() == [("door_driver", 1, opened["recorded_at"]),
                            ("door_driver", 0, closed["recorded_at"])]


def test_a_state_held_for_several_frames_is_one_span(tmp_path):
    car = Car(tmp_path)
    _settle(car)
    opened = car.frame(**{"1277": 1})
    car.frame(**{"1277": 1})
    car.frame(**{"1277": 1})
    closed = car.frame()
    car.derive()
    assert car.events() == [("door_driver", 1, opened["recorded_at"]),
                            ("door_driver", 0, closed["recorded_at"])]


def test_the_event_keeps_its_frames_readings(tmp_path):
    """The climate's end says what it did from these: the cabin when it started and when it ended."""
    car = Car(tmp_path)
    _settle(car)
    first = car.frame(**{"1938": 1, "1349": 14.0, "2183": 21.0})
    car.db._conn.execute("UPDATE positions SET outside_temp = 8.5 WHERE id = ?", (first["id"],))
    car.db._conn.commit()
    car.frame(**{"1938": 1, "1349": 15.0, "2183": 22.0})
    car.derive()
    (row,) = car.db._conn.execute("SELECT * FROM events").fetchall()
    assert (row["kind"], row["at"], row["soc"], row["odometer_km"]) == ("climate", first["recorded_at"], 80.0, 12345.0)
    assert (row["inside_temp"], row["climate_target_temp"], row["outside_temp"]) == (14.0, 21.0, 8.5)


def test_the_first_frame_of_a_kind_is_its_baseline_not_an_event(tmp_path):
    """Mate starting on a car with a door open learns that the door is open; it does not report
    the door opening at the moment it started."""
    car = Car(tmp_path)
    car.frame(**{"1277": 1})
    car.derive()
    assert car.events() == []


def test_a_kind_an_update_adds_starts_from_the_frame_a_sleeping_car_repeats(tmp_path):
    """The update finds the car asleep and the cloud serving the frame read before it. That frame is
    where the new kind starts, so the first thing the car reports on waking is listed."""
    car = Car(tmp_path)
    _settle(car)
    key = E.STATE_KEY.format(vehicle_id=car.vid)
    state = json.loads(car.db.get_setting(key))
    del state["kinds"]["trunk"]                      # as the version before the kind left it
    car.db.set_setting(key, json.dumps(state))
    car.repeat()
    car.derive()
    assert car.events() == []
    opened = car.frame(**{"1281": 1})
    closed = car.frame()
    car.derive()
    assert car.events() == [("trunk", 1, opened["recorded_at"]), ("trunk", 0, closed["recorded_at"])]


def test_every_kind_of_the_table_is_detected(tmp_path):
    """One frame per signal, so a rule that reads the wrong column shows up by name."""
    car = Car(tmp_path)
    _settle(car)
    opened = {"unlocked": {"1298": 0}, "door_driver": {"1277": 1}, "door_passenger": {"1278": 1},
              "door_rear_left": {"1279": 1}, "door_rear_right": {"1280": 1}, "trunk": {"1281": 1},
              "window_fl": {"1693": 2}, "window_fr": {"1694": 2}, "window_rl": {"1695": 2}, "window_rr": {"1696": 2},
              "tyre_fl": {"2641": 1}, "tyre_fr": {"2648": 1}, "tyre_rl": {"2655": 1}, "tyre_rr": {"2662": 1},
              "cable": {"1149": 1}, "v2l": {"47": 2}, "battery_heat": {"1186": 4}, "climate": {"1938": 1}, "defrost": {"1945": 2},
              "rapid_heat": {"2681": 2}, "rapid_cool": {"2669": 2}, "ready": {"1258": 1}}
    for kind, sig in opened.items():
        car.frame(**sig)
        car.frame()
        car.derive()
        assert [(k, s) for k, s, _ in car.events()][-2:] == [(kind, 1), (kind, 0)], kind


def test_only_the_request_to_heat_is_battery_heating(tmp_path):
    """The battery asks for other things on the same signal: a 1, seen after fast charging, is not heating."""
    car = Car(tmp_path)
    _settle(car)
    car.frame(**{"1186": 1})
    on = car.frame(**{"1186": 4})
    off = car.frame(**{"1186": 1})
    car.derive()
    assert car.events() == [("battery_heat", 1, on["recorded_at"]), ("battery_heat", 0, off["recorded_at"])]
