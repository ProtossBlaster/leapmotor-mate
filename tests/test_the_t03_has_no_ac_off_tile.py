"""The T03's Commands page has no *A/C Off* tile (#510, @chengler).

It sent the same full-off command (`command_client.ac_off`) as *Turn Off* on any lit climate tile, and
the T03 lights one: it reports Vent, Cool or Heat (`acCoolingAndHeating`), and `climate_on` is read
from its 1938. The official app shows no such button either. No other car ever had the tile.
"""
import datetime as dt
import re

import pytest

pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import main
from starlette.testclient import TestClient

VIN = "LVIN0000000000510"
AC_OFF_TILE = re.compile(r'<[a-z]+\b[^>]*hx-post="api/command/ac_off"')


@pytest.fixture
def page(tmp_path, monkeypatch):
    def render(car_type, path="/api/cmd-grid", climate_on=None, climate_mode=None):
        db = str(tmp_path / f"{car_type}.db")
        c = D.Database(db)._conn
        c.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,?,?)", (VIN, car_type))
        for key, value in (("timezone", "UTC"), ("setup_complete", "1"), ("language", "en")):
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
        c.execute("INSERT INTO positions (vehicle_id, recorded_at, soc, gear, speed_kmh, climate_on, climate_mode) "
                  "VALUES (1,?,60,'P',0,?,?)",
                  (dt.datetime.now(dt.timezone.utc).isoformat(), climate_on, climate_mode))
        c.commit()
        c.close()
        monkeypatch.setattr(db_reader, "DB_PATH", db)
        monkeypatch.setattr(db_reader, "_current_vehicle_id", lambda: 1)
        return TestClient(main.app).get(path).text
    return render


@pytest.mark.parametrize("path", ["/api/cmd-grid", "/commands"])
def test_the_t03_has_no_ac_off_tile(page, path):
    html = page("T03", path)
    assert "quick_heat" in html, "the climate tiles are there"
    assert not AC_OFF_TILE.search(html)


@pytest.mark.parametrize("car_type", ["B10", "C10", "B05"])
def test_no_other_car_has_it(page, car_type):
    assert not AC_OFF_TILE.search(page(car_type))


@pytest.mark.parametrize("mode, tile", [(1, "quick_cool"), (3, "quick_heat"), (4, "quick_vent")])
def test_a_t03_with_the_climate_on_has_a_lit_tile_that_turns_it_off(page, mode, tile):
    """The way off that is left: the tile of the mode the car reports reads *Turn Off*."""
    html = page("T03", climate_on=1, climate_mode=mode)
    btn = re.search(r'<button\b[^>]*hx-post="api/command/' + tile + r'".*?</button>', html, re.S)
    assert btn and "Turn Off" in btn.group(0)
