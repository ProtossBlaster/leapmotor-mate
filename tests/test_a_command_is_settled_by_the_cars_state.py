"""A command the cloud only accepted is settled by the car's own state (D#511, @chengler).

The cloud answers code 0 to a climate command whether the car acts or not, so the command's row
in the log stayed «accepted, not confirmed» for ever — while Mate was already reading the car's
state after the command to refresh the tile (`_post_command_refresh`). That reading now settles
the row: seen in the car's state after n seconds, or not seen within the wait. The wait is 60 s:
on a T03 the climate state came back 6–25 s after the command (measured by the reporter).

Only a row the cloud left open is settled, and only by a field Mate can read back: a command
with nothing to check against proves nothing, and a newer command owns the state."""
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import main
from starlette.testclient import TestClient

VIN = "LVIN0000000000511"


@pytest.fixture
def log(tmp_path, monkeypatch):
    D.Database(str(tmp_path / "t.db")).ensure_vehicle(VIN, "T03", 2025)
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "t.db"))
    return db_reader


def _row(db_reader, row_id):
    return dict(db_reader._conn_rw().execute(
        "SELECT outcome, latency_ms FROM command_log WHERE id = ?", (row_id,)).fetchone())


def test_logging_a_command_gives_back_its_row(log):
    first = log.log_command("ac_on", "accepted_unconfirmed", 800, vin=VIN)
    second = log.log_command("ac_off", "confirmed", 700, vin=VIN)
    assert isinstance(first, int) and second == first + 1


def test_an_open_row_is_settled_by_the_cars_state(log):
    row = log.log_command("quick_heat", "accepted_unconfirmed", 800, vin=VIN)
    log.settle_command(row, "car_state_confirmed", 12_000)
    assert _row(log, row) == {"outcome": "car_state_confirmed", "latency_ms": 12_000}


def test_a_row_the_car_already_answered_is_not_touched(log):
    row = log.log_command("lock", "confirmed", 900, vin=VIN)
    log.settle_command(row, "car_state_not_seen", 60_000)
    assert _row(log, row) == {"outcome": "confirmed", "latency_ms": 900}


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _verify(monkeypatch, readings, expected, *, epoch=3, current=3, log_id: "int | None" = 41):
    clock = _Clock()
    monkeypatch.setattr(main, "time", SimpleNamespace(time=clock.time, sleep=clock.sleep))
    answers = iter(readings)
    monkeypatch.setattr(main.command_client, "get_fresh_signals", lambda vin=None: next(answers))
    monkeypatch.setattr(main.db_reader, "save_fresh_signals", lambda s, vin=None: None)
    monkeypatch.setattr(main.db_reader, "clear_optimistic_status", lambda: None)
    monkeypatch.setattr(main.db_reader, "extend_optimistic_status", lambda: None)
    settled = []
    monkeypatch.setattr(main.db_reader, "settle_command", lambda *a: settled.append(a))
    main._command_epoch = current
    main._post_command_refresh(expected, epoch, 2, deadline_s=60, vin=VIN, log_id=log_id)
    return settled


def test_the_reading_that_shows_the_change_settles_it_with_the_seconds(monkeypatch):
    off, on = {"1938": 0}, {"1938": 1}
    # first reading at 2 s, then one every 4 s: the third (10 s) shows the A/C on
    assert _verify(monkeypatch, [off, off, on], {"climate_on": True}) == \
        [(41, "car_state_confirmed", 10_000)]


def test_a_change_never_seen_is_settled_as_not_seen(monkeypatch):
    off = {"1938": 0}
    [(row, outcome, ms)] = _verify(monkeypatch, [off] * 40, {"climate_on": True})
    assert (row, outcome) == (41, "car_state_not_seen") and ms >= 60_000


def test_nothing_to_read_back_settles_nothing(monkeypatch):
    assert _verify(monkeypatch, [{"1938": 1}], {}) == []
    assert _verify(monkeypatch, [{"1938": 1}], {"no_such_field": True}) == []


def test_a_newer_command_leaves_the_row_open(monkeypatch):
    assert _verify(monkeypatch, [{"1938": 1}], {"climate_on": True}, epoch=3, current=4) == []


def test_without_a_row_there_is_nothing_to_settle(monkeypatch):
    assert _verify(monkeypatch, [{"1938": 1}], {"climate_on": True}, log_id=None) == []


def test_the_events_page_says_what_the_car_showed(log):
    t = __import__("i18n").get_t("en")
    assert t("events_outcome_car_state_confirmed").format(s=12) == "seen in the car's state after 12 s"
    assert t("events_outcome_car_state_not_seen") == "not seen in the car's state within 60 s"
    assert log.command_outcome_text("car_state_confirmed", 12_400, t) == "seen in the car's state after 12 s"
    assert log.command_outcome_text("car_state_not_seen", 61_000, t) == "not seen in the car's state within 60 s"
    assert log.command_outcome_text("confirmed", 900, t) == "confirmed"
    assert log.command_outcome_text("something_new", None, t) == "something_new"


@pytest.fixture
def web(tmp_path, monkeypatch):
    D.Database(str(tmp_path / "t.db")).ensure_vehicle(VIN, "B10", 2025)
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "t.db"))
    db_reader.set_setting("setup_complete", "1")
    from cloud_access_fixture import settings
    from ui_command_access import snapshot_key
    access = settings(VIN)
    for key in ('leapmotor_user', snapshot_key(VIN)):
        db_reader.set_setting(key, access(key))
    calls = []
    monkeypatch.setattr(main, "_post_command_refresh", lambda *a, **k: calls.append(k))
    monkeypatch.setattr(main, "_last_command_at", 0.0)
    monkeypatch.setattr(main.command_client, "last_command_log_id", lambda: 77)
    return TestClient(main.app), calls


def test_the_route_hands_an_accepted_climate_command_to_the_reading(web, monkeypatch):
    client, calls = web
    monkeypatch.setitem(main._COMMANDS, "ac_on",
                        lambda: (True, main.command_client.Answer("Cloud accepted", "accepted_unconfirmed")))
    assert client.post("/api/command/ac_on").status_code == 200
    [k] = calls
    assert (k["log_id"], k["deadline_s"]) == (77, 60)


def test_a_command_the_car_confirmed_is_not_handed_a_row(web, monkeypatch):
    client, calls = web
    monkeypatch.setitem(main._COMMANDS, "ac_on", lambda: (True, ""))
    assert client.post("/api/command/ac_on").status_code == 200
    [k] = calls
    assert k.get("log_id") is None


def test_a_reading_without_the_signal_settles_nothing(monkeypatch):
    """A T03 may not send the field a tile is checked on: an absent signal is not «off», so it
    neither confirms a switch-off nor proves a switch-on was not seen — the row stays open."""
    assert _verify(monkeypatch, [{"1349": 20}] * 40, {"climate_on": False}) == []
    assert _verify(monkeypatch, [{"1349": 20}] * 40, {"climate_cooling": True}) == []


def test_a_switch_off_is_seen_in_a_reading_that_carries_it(monkeypatch):
    assert _verify(monkeypatch, [{"1938": 0}], {"climate_on": False}) == \
        [(41, "car_state_confirmed", 2_000)]
