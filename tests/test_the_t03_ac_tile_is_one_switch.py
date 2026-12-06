"""On the T03 the A/C tile is one switch, as in the official app (#510, @chengler).

The T03 has no AUTO mode: it ignores `operate=auto` (#67), so the old *A/C AUTO* tile sent Cool and
never lit, as the car never reports AUTO. The official app for the T03 has one A/C switch that starts the
last mode and stops the climate. On the T03 the tile is now *A/C*: lit whenever the climate is on, in any
mode; *Turn Off* sends the full off; *Turn On* sends the last mode Mate read from the car while its climate
was on (Cool, Heat or Vent, commands the T03 obeys), and Cool when Mate never read one.
Every other car keeps *A/C AUTO* as it was.
"""
import datetime as dt
import re

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import main
from starlette.testclient import TestClient

VIN = "LVIN0000000000510"


@pytest.fixture
def car(tmp_path, monkeypatch):
    """A car of the given model whose positions are the given (climate_on, climate_mode) rows, oldest first."""
    import ui_command_access
    # The account's command rights are not under test: every command is the account's.
    monkeypatch.setattr(ui_command_access, "command_allowed", lambda vin, key, gs: True)

    def make(car_type, rows):
        db = str(tmp_path / f"{car_type}.db")
        c = D.Database(db)._conn
        c.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,?,?)", (VIN, car_type))
        for key, value in (("timezone", "UTC"), ("setup_complete", "1"), ("language", "en")):
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
        now = dt.datetime.now(dt.timezone.utc)
        for i, (on, mode) in enumerate(rows):
            c.execute("INSERT INTO positions (vehicle_id, recorded_at, soc, gear, speed_kmh, climate_on, climate_mode) "
                      "VALUES (1,?,60,'P',0,?,?)",
                      ((now - dt.timedelta(minutes=len(rows) - i)).isoformat(), on, mode))
        c.commit()
        c.close()
        monkeypatch.setattr(db_reader, "DB_PATH", db)
        monkeypatch.setattr(db_reader, "_current_vehicle_id", lambda: 1)
        return TestClient(main.app)
    return make


def _tile(html, cmd):
    """The tile posting `cmd`: its label, its state badge and its button text."""
    btn = re.search(r'<button\b[^>]*hx-post="api/command/' + cmd + r'"', html)
    assert btn, cmd
    start = html.rfind('<div class="rounded-lg border', 0, btn.start())
    text = re.sub(r"<[^>]+>", " ", html[start:html.find("</button>", btn.start())])
    return " ".join(text.split())


# ── the tile ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode", [1, 3, 4])
def test_on_a_t03_with_the_climate_on_the_ac_tile_is_lit_whatever_the_mode(car, mode):
    tile = _tile(car("T03", [(1, mode)]).get("/api/cmd-grid").text, "ac_on")
    assert tile.startswith("A/C ") and "AUTO" not in tile
    assert "On" in tile and tile.endswith("Turn Off")


def test_on_a_t03_with_the_climate_off_the_ac_tile_reads_off(car):
    tile = _tile(car("T03", [(0, 3)]).get("/api/cmd-grid").text, "ac_on")
    assert "AUTO" not in tile and tile.endswith("Turn On")


@pytest.mark.parametrize("car_type", ["B10", "C10", "B05"])
def test_the_other_cars_keep_ac_auto_lit_only_in_auto(car, car_type):
    tile = _tile(car(car_type, [(1, 3)]).get("/api/cmd-grid").text, "ac_on")
    assert tile.startswith("A/C AUTO") and tile.endswith("Turn On")


# ── what the press sends ────────────────────────────────────────────────────

@pytest.fixture
def press(monkeypatch):
    sent = []
    for name in ("ac_on", "quick_cool", "quick_heat", "quick_vent"):
        monkeypatch.setitem(main._COMMANDS, name, lambda n=name: sent.append(n) or (True, "ok"))
    monkeypatch.setattr(main.command_client, "ac_off", lambda: sent.append("ac_off") or (True, "ok"))
    monkeypatch.setattr(main, "_post_command_refresh", lambda *_a, **_k: None)
    monkeypatch.setattr(main.db_reader, "boost_selected_car", lambda *_a, **_k: None)
    monkeypatch.setattr(main, "_last_command_at", 0)

    def go(client):
        r = client.post("/api/command/ac_on")
        assert r.status_code == 200, r.text
        return sent
    return go


@pytest.mark.parametrize("last_mode, command", [(1, "quick_cool"), (3, "quick_heat"), (4, "quick_vent")])
def test_turning_a_t03_on_starts_the_last_mode_read_while_the_climate_was_on(car, press, last_mode, command):
    # Its last run was in `last_mode`; since then it was off, and while off it read another mode.
    client = car("T03", [(1, 1), (1, last_mode), (0, last_mode), (0, 1 if last_mode != 1 else 3)])
    assert press(client) == [command]


def test_turning_a_t03_on_with_no_mode_ever_read_starts_cool(car, press):
    assert press(car("T03", [(0, None), (0, None)])) == ["quick_cool"]


@pytest.mark.parametrize("mode", [1, 3, 4])
def test_turning_a_t03_off_sends_the_full_off(car, press, mode):
    assert press(car("T03", [(1, mode)])) == ["ac_off"]


def test_a_b10_on_in_heat_engages_auto(car, press):
    assert press(car("B10", [(1, 3)])) == ["ac_on"]


def test_a_b10_on_in_auto_is_turned_off(car, press):
    assert press(car("B10", [(1, 0)])) == ["ac_off"]
