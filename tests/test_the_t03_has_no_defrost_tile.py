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


# One rule for every surface (capability_profile.MODEL_ABSENT): the Commands tile above, the climate
# schedule's preset, the Home Assistant button and the command route.

def test_the_climate_schedule_offers_no_defrost_preset_on_a_t03(page):
    t03 = page("T03", "/scheduling")
    assert 'id="cls-preset-heat"' in t03 and 'id="cls-preset-defrost"' not in t03
    assert 'id="cls-preset-defrost"' in page("B10", "/scheduling")


@pytest.mark.parametrize("command", ["windshield_defrost", "climate_defrost"])
def test_the_command_is_not_shown_nor_sent_on_a_t03(command, monkeypatch):
    """`command_shown` is what the command route checks before sending (and what hides the button)."""
    import capability_profile as cp
    import ui_command_access
    monkeypatch.setattr(ui_command_access, "command_allowed", lambda vin, key, gs: True)
    assert not cp.command_shown(VIN, command, lambda *a, **k: None, car_type="T03")
    assert cp.command_shown(VIN, command, lambda *a, **k: None, car_type="B10")


def test_home_assistant_gets_no_defrost_button_on_a_t03(monkeypatch):
    pytest.importorskip("paho.mqtt.client", reason="poller MQTT bridge needs paho")
    from types import SimpleNamespace
    import mqtt as M
    import ui_command_access
    monkeypatch.setattr(ui_command_access, "command_allowed", lambda vin, key, gs: True)
    for car_type, shown in (("T03", False), ("B10", True)):
        bridge = SimpleNamespace(_facts=lambda vin, ct=car_type: (None, ct), get_setting=lambda *a, **k: None)
        assert M.MqttService._command_visible(bridge, VIN, "climate_defrost") is shown, car_type
