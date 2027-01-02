"""The MQTT port is a number from 1 to 65535, or empty for the usual one.

"1883a" was saved with "✓ Saved — restart not needed". The bridge then closed, could not be built again, and
the error ended every poll of the car halfway."""
import types

import db as D
import db_reader
import pytest

pytest.importorskip("fastapi", reason="web.main needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")

import main
from starlette.testclient import TestClient
from test_mqtt_two_instances import pmain

FORM = {"mqtt_enabled": "1", "mqtt_broker": "broker.test", "mqtt_port": "1883", "mqtt_prefix": "leapmotor"}


@pytest.fixture
def mate(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db")
    pdb = D.Database(path)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    return pdb, TestClient(main.app)


def _save(client, **fields):
    return client.post("/api/settings/mqtt", data={**FORM, **fields})


@pytest.mark.parametrize("port", ["1883a", "0", "-1", "65536", "18.83"])
def test_a_port_that_is_not_one_is_refused_and_nothing_is_saved(mate, port):
    pdb, client = mate
    assert _save(client).status_code == 200
    answer = _save(client, mqtt_broker="other.test", mqtt_port=port)
    assert answer.status_code == 400 and "65535" in answer.text
    assert (pdb.get_setting("mqtt_broker"), pdb.get_setting("mqtt_port")) == ("broker.test", "1883")


@pytest.mark.parametrize("port", ["", "1", " 8883 ", "65535"])
def test_a_port_or_an_empty_field_is_saved(mate, port):
    pdb, client = mate
    _save(client, mqtt_port="1234")
    assert _save(client, mqtt_port=port).status_code == 200
    assert pdb.get_setting("mqtt_port") == port.strip()


def test_the_bridge_can_be_switched_off_whatever_the_port_says(mate):
    pdb, client = mate
    _save(client)
    assert client.post("/api/settings/mqtt", data={**FORM, "mqtt_enabled": "", "mqtt_port": "x"}).status_code == 200
    assert pdb.get_setting("mqtt_enabled") == "0"
    assert client.post("/api/settings/mqtt", data={"mqtt_enabled": "1"}).status_code == 400     # the saved port is still "x"
    assert pdb.get_setting("mqtt_enabled") == "0"


def test_a_bad_port_saved_before_does_not_end_the_poll(mate, caplog):
    pdb, _ = mate
    for key, value in {**FORM, "mqtt_port": "1883a"}.items():
        pdb.set_setting(key, value)
    pmain._mqtt_tick(pdb, None, types.SimpleNamespace(vin="LVIN0000000000001"), None)
    assert "1883a" in caplog.text
