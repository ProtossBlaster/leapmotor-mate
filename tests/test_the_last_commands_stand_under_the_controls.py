"""The last commands and what came of them, under the controls that send them.

The Commands page and the Overview used to show an answer for five or six seconds and then drop it. They
now show the last one until the next, from the log Events reads; the browser's half is in
test_the_commands_page_in_a_browser.py.
"""
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import main
from starlette.testclient import TestClient

VIN = "LVIN0000000000001"


@pytest.fixture
def line(tmp_path, monkeypatch):
    """Write commands down as sent `ago` seconds ago, then read the lines the page shows."""
    path = str(tmp_path / "t.db")
    D.Database(path).ensure_vehicle(VIN, "B10", 2025)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    db_reader.set_setting("setup_complete", "1")

    def _line(*commands):
        for ago, action, outcome, more in commands:
            row = db_reader.log_command(action, outcome, vin=more.pop("vin", VIN), **more)
            with sqlite3.connect(path) as con:
                con.execute("UPDATE command_log SET ts = ? WHERE id = ?",
                            ((datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat(), row))
        page = TestClient(main.app).get("/api/cmd-log").text
        rows = [" ".join(re.sub(r"<[^>]+>", " ", r).split()) for r in page.split('<div class="cmd-row"')[1:]]
        return [r.split(" ", 2)[2] for r in rows], page          # without the id and the time
    return _line


def test_the_newest_first_and_no_more_than_five(line):
    rows, _ = line(*[(60 - i, "lock", "confirmed", {}) for i in range(6)], (5, "close_trunk", "rejected", {"code": 71}))
    assert rows == ["Close the tailgate ✗ Rejected by the Leapmotor cloud (code 71)"] + ["Lock ✓ Completed"] * 4


def test_a_command_waits_for_the_car_only_while_its_state_is_being_read(line, monkeypatch):
    """A slider's setting is never looked for on the car: it must not promise a confirmation."""
    seen = []
    monkeypatch.setattr(main, "_post_command_refresh", lambda *a, **k: seen.append(line()))
    rows, page = line((10, "lock", "accepted_unconfirmed", {}))
    assert rows == ["Lock ◐ Accepted, not confirmed"] and "every 5s" not in page
    [row] = [int(i) for i in re.findall(r'data-id="(\d+)"', page)]
    main._settling.add(row)
    main._follow_command(row, {}, 1)
    [(rows, page)] = seen
    assert rows == ["Lock ◐ Accepted, awaiting confirmation"] and "every 5s" in page
    assert "every 5s" not in line()[1]


def test_a_command_that_may_have_run_says_so(line):
    assert line((10, "lock", "no_answer", {}))[0] == [
        "Lock ⚠ No response from the Leapmotor cloud The command may have been carried out."]


def test_another_cars_and_yesterdays_commands_are_not_listed(line):
    assert line((10, "lock", "confirmed", {"vin": "LVIN0000000000002"}), (13 * 3600, "lock", "confirmed", {}))[0] == []


def test_every_command_the_pages_send_has_a_name():
    assert [path for path, name in main._cmd_labels().items() if not name] == []


def test_a_timed_shade_move_names_the_rows_it_writes(line, monkeypatch):
    """It is answered before its commands are sent: the answer's name leads the line to them, not to others'."""
    import sunshade_timing
    from command_client import Answer
    line()
    asks, press = [], lambda pct: TestClient(main.app).post("/api/sunshade", data={"pct": pct})

    def sent(value):
        said = Answer("no", "rejected", "71")
        said.log_id = db_reader.log_command("set_sunshade", said.outcome, vin=VIN, code=said.code)
        return False, said

    class Now:
        def __init__(self, target, daemon):
            self.start = target
    monkeypatch.setattr(main.threading, "Thread", Now)
    monkeypatch.setattr(main.command_client, "set_sunshade", sent)
    monkeypatch.setattr(sunshade_timing, "supported", lambda car: True)
    monkeypatch.setattr(sunshade_timing, "goto", lambda car, at, to, send, read: (send(10), asks.append("every 5s" in line()[1]), refused.append(press("60").text)))
    refused = []
    moves = [press(pct).headers["X-Command-Row"] for pct in ("35", "45")]
    db_reader.log_command("set_sunshade", "confirmed", vin=VIN)          # someone else's
    page = line()[1]
    assert re.findall(r'data-move="([^"]+)"', page) == moves[::-1]
    assert asks == [True, True] and "every 5s" not in page, "the list is read again until the shade has stopped"
    assert all("Not sent: the previous sunshade command is still in progress" in said for said in refused) and len(refused) == 2
