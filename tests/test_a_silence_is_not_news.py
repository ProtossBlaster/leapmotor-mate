"""While a car is out of touch the cloud serves its last frame at every poll. That is a silence, not news.

The same days are lived twice: once with no answer through every silence, once with the last frame served again. Trips,
charges, events, the side of the meridian the car is on and the energy it gave to a load must come out the same: a
frame read a second time says nothing it did not say the first time.
"""
import time
from datetime import datetime, timedelta, timezone

import client
import db as D
import mqtt
import recorder as R

VIN = "VINSILENCE0000001"
T0 = datetime(2026, 9, 20, 6, 0, tzinfo=timezone.utc)
PARKED = {"100003": 80.0, "1010": 0, "1319": 0, "1318": 12000, "2": -1.9, "3": 52.7, "3724": 1.9, "3725": 52.7,
          "1298": 1, "1255": 2, "1258": 0, "1149": 0, "47": 0, "1177": 390.0, "1178": 0.4,
          "1277": 0, "1278": 0, "1279": 0, "1280": 0, "1281": 0, "1693": 0, "1695": 0}


def days():
    """(seconds since the frame before, frame): what the car sent, and nothing for the hours it did not."""
    car = dict(PARKED)

    def sent(after, **signals):
        car.update({k.lstrip("s"): v for k, v in signals.items()})
        return after, dict(car)

    def drive(minutes, soc, lost_in_drive=False):
        odo, start = car["1318"], car["100003"]
        yield sent(60, s1258=1, s1298=0, s1277=1)
        yield sent(30, s1277=0)
        for k in range(1, minutes * 6 + 1):
            share = k / (minutes * 6)
            yield sent(10, s1010=3, s1319=60, s1318=odo + round(minutes * share), s100003=round(start - soc * share, 1),
                       s1178=-20.0 if k % 6 == 0 else 45.0, s3=52.7 + 0.009 * minutes * share)
        if not lost_in_drive:
            yield sent(20, s1010=0, s1319=0, s1178=0.4)
            yield sent(60, s1258=0, s1298=1)
            for _ in range(8):
                yield sent(60)

    for _ in range(5):
        yield sent(60)
    yield from drive(20, 8.0, lost_in_drive=True)
    yield sent(9600, s1319=0, s1178=0.4)                                       # heard again as it drives on (#487)
    yield from drive(15, 6.0)
    yield sent(60, s2=1.9)                                                    # a minus lost on the last frame (#458)
    yield sent(3000, s2=-1.9)
    yield sent(60, s1149=2, s47=1)
    for k in range(1, 61):                                                    # an hour on the wallbox
        yield sent(60, s1149=1, s1178=-18.0, s100003=round(66.0 + 0.2 * k, 1), s1200=60 - k)
    yield sent(60, s1149=0, s47=0, s1178=0.4, s1200=0)
    yield sent(28_800, s100003=95.0)                                          # charged behind a silent cloud (#501)
    yield sent(60, s47=2, s1178=3.0)                                          # feeding a load, out of touch for an hour
    yield sent(60, s1178=3.1)
    yield sent(3600, s1178=3.0)
    yield sent(60, s47=0, s1178=0.4)
    yield from drive(10, 4.0)


def live(tmp_path, monkeypatch, repeated):
    """The days above through the poller: what it has recorded at the end."""
    clock = {"now": T0}
    monkeypatch.setattr(D, "_now_iso", lambda: clock["now"].isoformat())
    monkeypatch.setattr(R, "_now_iso", lambda: clock["now"].isoformat())
    monkeypatch.setattr(time, "time", lambda: clock["now"].timestamp())
    monkeypatch.setattr(time, "monotonic", lambda: clock["now"].timestamp())
    client._gps.clear()
    path = str(tmp_path / f"{repeated}.db")
    db = D.Database(path)
    vid = db.ensure_vehicle(VIN, "B10")
    recorder = R.Recorder(db, vehicle_id=vid)
    bridge = mqtt.MqttService("broker", 1883)
    loads, frame = [], None

    def poll(sent):
        data = client._parse_signal(VIN, sent)
        recorder.process(data)
        recorder.mark_online()
        loads.append(bridge._v2l_live(data)[1:])

    for after, signals in days():
        arrives = clock["now"] + timedelta(seconds=after)
        while frame and clock["now"] + timedelta(seconds=90) < arrives:
            clock["now"] += timedelta(seconds=30)
            if repeated:
                poll(frame)
            else:
                recorder.mark_offline()
        clock["now"] = arrives
        frame = {**signals, "1": int(arrives.timestamp() * 1000)}
        poll(frame)
    db.derive_events(vid, 100_000)

    def rows(sql):
        return [tuple(round(v, 2) if isinstance(v, float) else v for v in r) for r in db._conn.execute(sql)]

    return {
        "trips": rows("SELECT started_at, ended_at, distance_km, start_soc, end_soc, regen_kwh FROM trips ORDER BY id"),
        "charges": rows("SELECT started_at, ended_at, start_soc, end_soc, energy_added_kwh FROM charges ORDER BY id"),
        "events": rows("SELECT kind, state, at FROM events ORDER BY id"),
        "offline stretches": rows("SELECT distance_km FROM offline_gaps ORDER BY id"),
        "side of the meridian": rows("SELECT DISTINCT longitude < 0 FROM positions"),
        "what a load was given": max(load_wh for _, load_wh, _ in loads),
        "what the battery gave it": max(battery_wh for *_, battery_wh in loads),
    }


def test_a_frame_served_again_changes_nothing(tmp_path, monkeypatch):
    silent, repeated = live(tmp_path, monkeypatch, False), live(tmp_path, monkeypatch, True)
    assert len(silent["trips"]) >= 3 and len(silent["charges"]) >= 2 and silent["events"], silent
    wrong = [f"{what}:\n  silent   {silent[what]}\n  repeated {repeated[what]}" for what in silent
             if silent[what] != repeated[what]]
    assert not wrong, "the same days read differently when the last frame is served through the silences:\n" + "\n".join(wrong)
