"""V2L shows two numbers: what left the battery, measured, and what reached the load, an estimate.

28 December 2026, a B10 feeding a house in a blackout, for 11 min 47 s, through a meter of its own: the meter counted
45 Wh and Mate said 101. The car had been asleep until the first reading, so Mate took 84 W for its own use where it
was using some 400, and called the rest load. The readings below are that session's, second and pack current.
"""
import re
import sqlite3
import types
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

import db as poller_db
import db_reader
import v2l_meter
from web_in_a_browser import seed_database, served

START = datetime(2026, 12, 28, 17, 8, 22, tzinfo=timezone.utc)
VOLTS = 421.7
AMPS = [2.3, 2.0, .5, 1.3, 2.6, .6, 1.1, .5, 2.1, .9, 2.1, 2.4, .5, 2.7, .8, 2.8, .5, 1.9, .5, 2.0, .5, .5, 2.8, 2.6,
        1.1, 1.7, 2.0, .5, 1.1, 2.6, 1.8, 1.3, 1.5, .6, 2.2, 2.0, .9, .8, 1.3, 2.7, .5, 2.5, 1.2, 2.3, 1.6, 2.0, 2.0,
        .6, .5, .5, .5, .5, .5, 1.0, .5, 1.5, 1.7, 2.7, .6, .5, 1.7, 2.5, .5, .5, 1.1, .5, 2.2, 3.4, 5.9]
SESSION = [(round(k * 707 / 68), a) for k, a in enumerate(AMPS)]


@pytest.fixture
def mate(tmp_path, monkeypatch):
    path = str(tmp_path / "v.db")
    poller_db.Database(path).close()
    con = sqlite3.connect(path)
    con.execute("INSERT INTO vehicles (id, vin) VALUES (1, 'V1')")
    con.commit()
    monkeypatch.setattr(db_reader, "DB_PATH", path)

    def log(second, amps, mode=2, frame=None):
        con.execute("INSERT INTO positions (vehicle_id, recorded_at, soc, charge_current_a, charge_voltage_v, ac_port_mode, "
                    "frame_ts) VALUES (1, ?, 94.6, ?, ?, ?, ?)",
                    ((START + timedelta(seconds=second)).isoformat(), amps, VOLTS, mode, frame or 1_000_000 + second))
        con.commit()
    yield log
    con.close()


def _last():
    return db_reader.get_v2l_sessions(lookback_days=36500)["sessions"][-1]


def test_the_session_that_fed_the_house(mate):
    mate(-30, 0.2, mode=0)                       # asleep: 84 W
    for second, amps in SESSION:
        mate(second, amps)
    mate(900, 0.2, mode=0)
    s = _last()
    assert s["own_w"] == 300, "a car that was asleep is not what it uses while it feeds a house"
    assert 116 < s["battery_wh"] < 120
    assert 55 < s["load_wh"] < 62, "the meter said 45, Mate said 101"
    assert s["peak_w"] < 1000, "one reading said 2484 W with 228 on the meter: the peak is a minute's average"


def test_a_car_that_was_using_more_is_taken_at_its_word(mate):
    """The A/C on before the session, 1.5 A: it is not the load's."""
    mate(-10, 1.5, mode=0)
    for second in range(0, 130, 10):
        mate(second, 4.0)
    s = _last()
    assert s["own_w"] == round(1.5 * VOLTS) and s["load_w"] == round(2.5 * VOLTS)


def test_a_car_gone_silent_adds_nothing(mate):
    """Behind a dead network the cloud repeats the last reading, and Mate records it at every poll: an hour of it at
    2 A was 844 Wh nobody had seen."""
    for second in range(0, 70, 10):
        mate(second, 2.0)
    before = _last()
    for second in range(90, 3690, 30):
        mate(second, 2.0, frame=1_000_060)
    after = _last()
    assert (after["battery_wh"], after["load_wh"]) == (before["battery_wh"], before["load_wh"])
    assert after["battery_wh"] == pytest.approx(2.0 * VOLTS / 60, abs=0.1)


def test_a_reading_after_a_long_silence_starts_counting_again(mate):
    for second in (0, 10, 2000, 2010):
        mate(second, 2.0)
    assert _last()["battery_wh"] == pytest.approx(2.0 * VOLTS * 20 / 3600, abs=0.1)


def test_the_power_is_the_last_minutes(mate):
    """The readings jump from 0.5 to 2.6 A under a steady load."""
    for k in range(12):
        mate(k * 10, (0.5, 2.6)[k % 2])
    status = db_reader.get_v2l_status(lookback_days=36500)
    assert status["active"] and status["battery_w"] == round((0.5 + 2.6) / 2 * VOLTS)
    assert status["load_w"] == round((0.5 + 2.6) / 2 * VOLTS - 300)


def test_the_totals_carry_both(mate):
    for second, amps in SESSION:
        mate(second, amps * 10)
    mate(900, 0.2, mode=0)
    totals, s = db_reader.get_v2l_totals_kwh(), _last()
    assert totals == {"battery": round(s["battery_wh"] / 1000, 2), "load": round(s["load_wh"] / 1000, 2)}
    assert totals["battery"] > totals["load"] > 0


def test_mqtt_and_the_page_say_the_same(mate, monkeypatch):
    """They were two copies of the sums, and said 110 and 101 Wh of the same session."""
    pytest.importorskip("paho.mqtt.client", reason="poller MQTT bridge needs paho")
    import mqtt
    svc = mqtt.MqttService("broker", 1883, topic_prefix="t", get_setting=lambda k, d="": d)
    clock = {}
    monkeypatch.setattr(mqtt.time, "monotonic", lambda: clock["t"])
    frame = types.SimpleNamespace(vin="V1", charge_voltage_v=VOLTS)
    for second, amps in SESSION:
        mate(second, amps)
        clock["t"] = second
        frame.ac_port_mode, frame.charge_current_a, frame.timestamp_ms = 2, amps, 1_000_000 + second
        live = svc._v2l_live(frame)
    s = _last()
    assert s["ongoing"] and live == (True, s["load_w"], s["load_wh"], s["battery_wh"])


def test_the_pages_of_the_real_process_show_both(tmp_path):
    """In a process of its own, as in the image: the poller's folder is not on the path of the pages."""
    path, now = tmp_path / "p.db", datetime.now(timezone.utc) - timedelta(minutes=30)
    seed_database(path, "LVIN0000000000001", [
        ("INSERT INTO positions (vehicle_id, recorded_at, soc, charge_current_a, charge_voltage_v, ac_port_mode, frame_ts)"
         " VALUES (1, ?, 94.6, ?, ?, ?, ?)", ((now + timedelta(seconds=s)).isoformat(), a, VOLTS, m, 1_000_000 + s))
        for s, a, m in [(s, a, 2) for s, a in SESSION] + [(900, 0.2, 0)]])
    with served(tmp_path, path) as url:
        card, stats = (urllib.request.urlopen(url + p, timeout=20).read().decode() for p in ("/api/v2l-card", "/statistics"))
    (measured, battery), (estimated, load) = re.findall(r"(~?)([\d.]+) Wh", card)
    assert (measured, estimated) == ("", "~") and 116 < float(battery) < 120 and 55 < float(load) < 62
    assert "~0.06 kWh" in stats


def test_the_energy_of_a_session_never_goes_down():
    m, seen = v2l_meter.Session(), 0.0
    for k in range(200):
        m.add(k * 10, (6.0, 0.1, 0.1)[k % 3], 400.0)
        assert m.load_wh >= seen
        seen = m.load_wh
