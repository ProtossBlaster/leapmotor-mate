"""A frame the cloud serves again says nothing new.

While the car sleeps the cloud answers every poll with the last frame it holds, and the poller stores
it every time (one frame 433 times in a night). Those rows carry the same `frame_ts`, and a level
seen once in a frame served twice was seen once: the sunshade did not stop there. A row without a
car clock — the history before `frame_ts` existed — has no way of being a repeat, so it counts.
"""
import db_reader
from events_fixture import Car, signal


def _moving(car):
    car.frame(**{"1724": 100})
    car.frame(**{"1724": 100})
    car.frame(**{"1724": 50})          # the sunshade seen half open once
    car.derive()
    assert car.events() == []


def test_the_same_frame_served_again_is_not_a_stop(tmp_path):
    car = Car(tmp_path)
    _moving(car)
    car.repeat(**{"1724": 50})
    car.repeat(**{"1724": 50})
    car.derive()
    assert car.events() == [], "two copies of one frame are one frame"
    car.frame(**{"1724": 50})
    car.derive()
    assert [(k, s) for k, s, _ in car.events()] == [("sunshade_level", 50)]


def test_a_row_without_a_car_clock_always_counts(tmp_path):
    car = Car(tmp_path)
    _moving(car)
    car.repeat(**{"1724": 50})
    car.db._conn.execute("UPDATE positions SET frame_ts = NULL WHERE id = "
                         "(SELECT MAX(id) FROM positions)")
    car.db._conn.commit()
    car.derive()
    assert [(k, s) for k, s, _ in car.events()] == [("sunshade_level", 50)]


def test_the_webs_copy_of_the_frame_is_skipped_too(tmp_path, monkeypatch):
    """The web stores a row from the frame it reads after a command — the same frame the poller
    just stored, with the same car clock."""
    car = Car(tmp_path)
    _moving(car)
    monkeypatch.setattr(db_reader, "DB_PATH", car.path)
    db_reader.save_fresh_signals(signal(car.t, **{"1724": 50}))
    assert car.db._conn.execute("SELECT COUNT(*) FROM positions WHERE frame_ts = ?",
                                (int(car.t.timestamp() * 1000),)).fetchone()[0] == 2
    car.derive()
    assert car.events() == []
