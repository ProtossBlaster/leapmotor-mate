"""Every signal of a frame, left out one at a time and set to one value after another.

Two rules, for every signal the parser reads, a new one included (the list is taken from the parser itself):

- a signal the car did not send is not a reading of 0: what it feeds is stored as NULL and published as nothing or
  as unknown, never as the value a sent 0 gives;
- the poller and the web, which writes a row of its own after a command, store the same row from the same frame.
"""
import sqlite3

import client
import db as D
import db_reader
import mqtt
import pytest

VIN = "VINFRAMESWEEP0001"
FRAME = {"1": 1_790_000_000_000, "100003": 80.0, "1010": 0, "1319": 0, "1318": 12345, "2": -9.0, "3": 45.0,
         "3724": 9.0, "3725": 45.0, "1177": 390.0, "1178": 1.0}
PROBES = (0, 1, 2, 3, 4, 47, 240)
# Not a reading of the car, or a frame that is not stored without it.
NO_READING = {"100003", "1204", "3260", "1", "sts"}

# Read as 0 today when the car does not send it. Take a line out when it is fixed; none may be added.
STILL_READ_AS_ZERO = {
    "stored": {"ac_port_mode", "charge_completed", "climate_cooling", "climate_defrost", "climate_heating", "climate_on",
               "gear", "plug_connected", "recirculation", "windows_open", "windows_open_count",
               "latitude", "longitude"},        # the two zeros together mean no fix, and every reader knows (has_gps_fix)
    "published": {"any_door_open", "charge_power", "charge_time_remaining", "climate_on", "door_driver", "door_passenger",
                  "door_rear_left", "door_rear_right", "evcc/climate", "evcc/plugged", "gear", "locked", "mirror_heat_left",
                  "mirror_heat_right", "plug_connected", "ready", "recirculation", "seat_heat_driver", "seat_heat_passenger",
                  "seat_vent_driver", "seat_vent_passenger", "speed", "state", "steering_heat", "sunshade_open",
                  "trunk_open", "v2l_active", "v2l_power", "window_fl", "window_fr", "window_rl", "window_rr",
                  "windows_open"},
}


class Asked(dict):
    """A frame that remembers which signals were looked up."""

    def __init__(self, *args):
        super().__init__(*args)
        self.keys_read = set()

    def get(self, key, default=None):
        self.keys_read.add(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.keys_read.add(key)
        return super().__getitem__(key)


def signals():
    frame = Asked(FRAME)
    client._parse_signal(VIN, frame)
    assert len(frame.keys_read) > 50, "the parser read next to nothing: is it still _parse_signal?"
    return sorted(frame.keys_read - NO_READING, key=lambda k: (len(k), k))


class Broker:
    def __init__(self):
        self.sent = {}

    def publish(self, topic, payload=None, **_):
        self.sent[topic.split(VIN + "/")[-1]] = payload

    def is_connected(self):
        return True


class Car:
    def __init__(self, path):
        self.db = D.Database(path)
        self.vid = self.db.ensure_vehicle(VIN, "B10")
        self.con = sqlite3.connect(path)
        self.con.row_factory = sqlite3.Row
        self.last = 0

    def new_row(self):
        """The one row stored since the last call."""
        rows = [dict(r) for r in self.con.execute("SELECT * FROM positions WHERE id > ?", (self.last,))]
        assert len(rows) == 1, f"{len(rows)} rows stored for one frame"
        self.last, row = rows[0]["id"], rows[0]
        return {k: v for k, v in row.items() if k not in ("id", "recorded_at")}

    def stored(self, frame):
        self.db.save_position(self.vid, client._parse_signal(VIN, dict(frame)))
        return self.new_row()

    def stored_by_the_web(self, frame):
        db_reader.save_fresh_signals(dict(frame), VIN)
        return self.new_row()

    def published(self, frame):
        broker = Broker()
        bridge = mqtt.MqttService("broker", 1883)
        bridge.client = broker
        bridge._publish_sensors(client._parse_signal(VIN, dict(frame)))
        return {k: v for k, v in broker.sent.items() if k not in ("last_seen", "data_age", "frame_ts")}


@pytest.fixture
def car(tmp_path, monkeypatch):
    path = str(tmp_path / "sweep.db")
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    c = Car(path)
    # A car west of Greenwich, whose sign the poller has learned and filed under the car.
    client.seed_coord_signs(VIN, 1.0, -1.0)
    c.db.set_gps_signs(VIN, "1.0", "-1.0")
    yield c
    client._gps.clear()
    client.set_charge_current_min(2.0)


def read_as_zero(show):
    """The columns or topics where a missing signal comes out as a sent 0 does, though they do depend on it."""
    # A frame with nothing but its clock and its charge level, beside one that says 0 to everything.
    bare = {k: v for k, v in FRAME.items() if k in NO_READING}
    missing, zero, sent = show(bare), show({**bare, **dict.fromkeys(signals(), 0)}), show(FRAME)
    out = {name for name in missing if missing[name] not in (None, "") and missing[name] == zero.get(name) != sent.get(name)}
    for key in signals():
        rest = {k: v for k, v in FRAME.items() if k != key}
        missing, zero = show(rest), show({**rest, key: 0})
        others = [show({**rest, key: v}) for v in PROBES[1:]]
        sent = show(FRAME) if FRAME.get(key) else {}        # another signal of the frame gave the same reading
        out |= {name for name in missing
                if missing[name] not in (None, "") and missing[name] == zero.get(name) != sent.get(name)
                and any(o.get(name) != missing[name] for o in others)}
    return out


@pytest.mark.parametrize("where", ["stored", "published"])
def test_a_signal_the_car_did_not_send_is_not_a_zero(car, where):
    found = read_as_zero(getattr(car, where))
    known = STILL_READ_AS_ZERO[where]
    assert not found - known, ("a frame without the signal reads as if the car had said 0; store NULL, publish nothing:\n"
                               + "\n".join(sorted(found - known)))
    assert not known - found, "fixed, so take it out of STILL_READ_AS_ZERO:\n" + "\n".join(sorted(known - found))


@pytest.mark.parametrize("floor", [2.0, 5.0])
def test_the_poller_and_the_web_store_the_same_row(car, floor):
    car.db.set_setting("charge_detect_min_a", str(floor))
    client.set_charge_current_min(floor)
    differ = {}
    frames = [("nothing changed", FRAME)]
    for key in signals():
        frames.append((f"{key} missing", {k: v for k, v in FRAME.items() if k != key}))
        frames += [(f"{key} = {v}", {**FRAME, key: v}) for v in (*PROBES, -4.0, -40.0)]
    for name, frame in frames:
        # Plugged in, so that a current is a charge or is not one.
        frame = {"1149": 1, **frame}
        ours, webs = car.stored(frame), car.stored_by_the_web(frame)
        for column in ours:
            if ours[column] != webs[column]:
                differ.setdefault(column, f"{name}: the poller stores {ours[column]!r}, the web {webs[column]!r}")
    assert not differ, ("two rules for one column; let both writers read it with one:\n"
                        + "\n".join(f"{c}: {w}" for c, w in sorted(differ.items())))
