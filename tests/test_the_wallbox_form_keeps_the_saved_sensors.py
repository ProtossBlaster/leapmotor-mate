"""Settings → Wallbox, the sensor of each role: saving the form as it was opened changes nothing.

The form offered only what Home Assistant listed at that moment and what its filters let through. A saved
sensor outside that list was drawn as "none", and the next save removed it with "✓ Saved". Charges at home
then went without the wallbox's reading, which is what they are billed on."""
import json
import re

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import ha_client
import main
from starlette.testclient import TestClient


def _state(eid, unit="", dclass=""):
    return {"entity_id": eid, "state": "1",
            "attributes": {"friendly_name": eid, "unit_of_measurement": unit, "device_class": dclass}}


POWER, ENERGY = _state("sensor.goe_power", "kW", "power"), _state("sensor.goe_energy", "kWh", "energy")
STATUS = _state("sensor.garage_mode")                   # another device: outside the list the form narrows to
SAVED = {"power": "sensor.goe_power", "energy": "sensor.goe_energy", "status": "sensor.garage_mode"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db")
    D.Database(path).close()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    db_reader.set_setting("setup_complete", "1")
    return TestClient(main.app)


def _form(client, query=""):
    """What a browser would send for the form as it is drawn: every enabled select with its choice."""
    html = client.get("/api/wallbox/entities" + query).text
    sent = {}
    for name, attrs, options in re.findall(r'<select name="(\w+)"([^>]*)>(.*?)</select>', html, re.S):
        if not re.search(r"\bdisabled\b", attrs):
            sent[name] = (re.findall(r'<option value="([^"]*)" selected', options) or [""])[0]
    return sent


def _mapped(client, form):
    assert "✓" in client.post("/api/settings/wallbox-entities", data=form).text
    return ha_client.get_mapping()


@pytest.mark.parametrize("states, keywords", [([], ""), ([POWER, ENERGY, STATUS], ""), ([POWER], ""), ([POWER, ENERGY, STATUS], "zappi")],
                         ids=["no answer", "another device", "sensor missing", "other keywords"])
def test_saving_the_form_as_it_was_opened_keeps_every_sensor(client, monkeypatch, states, keywords):
    db_reader.set_setting("wallbox_entities", json.dumps(SAVED))
    db_reader.set_setting("wb_keywords", keywords)
    monkeypatch.setattr(ha_client, "_fetch_states", lambda: states)
    for query in ("", "?show_all=1"):
        assert _mapped(client, _form(client, query)) == SAVED


def test_a_sensor_taken_off_stays_off(client, monkeypatch):
    """It was guessed again the next time the form was opened, and came back with the next save."""
    db_reader.set_setting("wallbox_entities", json.dumps(SAVED))
    monkeypatch.setattr(ha_client, "_fetch_states", lambda: [POWER, ENERGY, STATUS])
    form = _form(client)
    left = _mapped(client, {**form, "energy": ""})
    assert "energy" not in left and left["power"] == "sensor.goe_power"
    assert _mapped(client, _form(client)) == left


def test_a_form_opened_while_home_assistant_was_silent_leaves_the_guesses_for_later(client, monkeypatch):
    monkeypatch.setattr(ha_client, "_fetch_states", lambda: [])
    assert _mapped(client, _form(client)) == {}
    monkeypatch.setattr(ha_client, "_fetch_states", lambda: [POWER, ENERGY])
    assert _form(client)["energy"] == "sensor.goe_energy"
