"""The T03 does not take the defrost command: its Commands page has no Defrost tile (#510, @chengler).

Measured by the reporter on a T03: cmd 170 with `wshld` 0 / 1 / 2 changes nothing in the car, and the
official app has no defrost for it either. The tile sent a command the car ignores. Every other car
keeps it.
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
# The tile itself: an element posting the command (the page's CSS also names it, in a selector list).
TILE = re.compile(r'<[a-z]+\b[^>]*hx-post="api/command/windshield_defrost"')


@pytest.fixture
def page(tmp_path, monkeypatch):
    def render(car_type, path="/api/cmd-grid"):
        db = str(tmp_path / f"{car_type}.db")
        c = D.Database(db)._conn
        c.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,?,?)", (VIN, car_type))
        for key, value in (("timezone", "UTC"), ("setup_complete", "1"), ("language", "en")):
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
        c.execute("INSERT INTO positions (vehicle_id, recorded_at, soc, gear, speed_kmh) VALUES (1,?,60,'P',0)",
                  (dt.datetime.now(dt.timezone.utc).isoformat(),))
        c.commit()
        c.close()
        monkeypatch.setattr(db_reader, "DB_PATH", db)
        monkeypatch.setattr(db_reader, "_current_vehicle_id", lambda: 1)
        return TestClient(main.app).get(path).text
    return render


@pytest.mark.parametrize("path", ["/api/cmd-grid", "/commands"])
def test_the_t03_has_no_defrost_tile(page, path):
    html = page("T03", path)
    assert "quick_heat" in html, "the climate tiles are there"
    assert not TILE.search(html)


@pytest.mark.parametrize("car_type", ["B10", "C10", "B05"])
def test_the_other_cars_keep_it(page, car_type):
    assert TILE.search(page(car_type))
