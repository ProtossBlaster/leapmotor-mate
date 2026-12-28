"""A home charge priced by a Home Assistant sensor, or by time bands, is not left without a cost (#559, @mrskizzex).

With Dynamic the fixed price is hidden, so whoever picks the sensor from the start has none. Then:

- «I always charge at home» priced a charge only if a fixed price was set, and never looked at the sensor or at
  the bands;
- a charge Home Assistant did not answer for stayed without a cost for good;
- the cost was worked out when somebody opened Mate, and Home Assistant keeps ten days of history by default.

Now the sensor and the bands count as a price, a silent Home Assistant is asked again, the pricing runs on a
timer too, and the page says when there is no fallback price and shows where to enter it.
"""
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

import db as poller_db
import db_reader
import ha_client

T0 = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)
LANGS = ["en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr"]


class HomeAssistant:
    """The sensor's history: what it answers, and how often it was asked. None is no answer, [] is no history."""

    def __init__(self):
        self.answer = [(T0.timestamp() - 60, 0.5)]
        self.asked = 0

    def read_history(self, entity, start, end):
        self.asked += 1
        return self.answer


@pytest.fixture
def ha(monkeypatch):
    home = HomeAssistant()
    monkeypatch.setattr(ha_client, "read_history", home.read_history)
    return home


@pytest.fixture
def mate(tmp_path, monkeypatch, ha):
    path = str(tmp_path / "c.db")
    poller_db.Database(path).close()
    con = sqlite3.connect(path)
    con.execute("INSERT INTO vehicles (id, vin) VALUES (1, 'V1')")
    con.commit()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    monkeypatch.setattr(db_reader, "_unanswered", set())
    monkeypatch.setattr(db_reader, "_unpriceable", {"prices": None, "charges": set()})
    monkeypatch.setattr(db_reader, "_sensor_ask_at", 0.0)
    db_reader.save_dynamic_price_entity_for("HOME", "sensor.tariff")
    db_reader.save_cost_modes({"HOME": "dynamic"})
    yield con
    con.close()


def _charge(con, cid, start=0, kind=None, cost=None, parent=None):
    """An hour at 4 kW, 4 kWh on the wallbox: 2.00 at 0.50."""
    at = lambda m: (T0 + timedelta(minutes=start + m)).isoformat()
    con.execute("INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh, ac_energy_kwh,"
                " charge_type, location_type, cost, merged_into_id) VALUES (?,1,?,?,40,50,3.6,4.0,'AC',?,?,?)",
                (cid, at(0), at(60), kind, cost, parent))
    con.executemany("INSERT INTO positions (vehicle_id, recorded_at, charging, charge_voltage_v, charge_current_a, speed_kmh, gear)"
                    " VALUES (1,?,1,400,-10,0,'P')", [(at(m),) for m in range(0, 61, 10)])
    con.commit()


def _costs(con):
    return dict(con.execute("SELECT id, cost FROM charges"))


def _later(monkeypatch):
    monkeypatch.setattr(db_reader, "_sensor_ask_at", 0.0)


# ── «I always charge at home» ────────────────────────────────────────────────

def test_a_charge_born_home_is_priced_by_the_sensor(mate):
    db_reader.set_setting("home_charges_default", "1")
    _charge(mate, 1, kind="HOME")
    assert db_reader.price_default_charges() == 1
    assert _costs(mate) == {1: 2.0}


def test_a_charge_born_home_is_priced_by_the_bands(mate):
    db_reader.set_setting("home_charges_default", "1")
    db_reader.save_cost_config("tou", "split", [{"start": "00:00", "end": "23:59", "days": list(range(7)), "prices": {"HOME": 0.25}}])
    db_reader.save_cost_modes({"HOME": "tou"})
    _charge(mate, 1, kind="HOME")
    assert db_reader.price_default_charges() == 1
    assert _costs(mate) == {1: 1.0}


def test_a_charge_nothing_can_price_is_asked_for_once(mate, ha):
    """It runs on every page: a charge older than Home Assistant's history would ask for it every time."""
    db_reader.set_setting("home_charges_default", "1")
    _charge(mate, 1, kind="HOME")
    ha.answer = []
    assert [db_reader.price_default_charges() for _ in range(3)] == [0, 0, 0]
    assert ha.asked == 1 and _costs(mate) == {1: None}
    # A price entered since is a reason to look again.
    db_reader.update_charge_price("price_home_kwh", 0.30)
    assert db_reader.price_default_charges() == 1
    assert _costs(mate) == {1: 1.2}


# ── Home Assistant does not answer ───────────────────────────────────────────

def test_a_charge_home_assistant_did_not_answer_for_is_priced_later(mate, ha, monkeypatch):
    db_reader.set_setting("wallbox_auto_home", "1")
    _charge(mate, 1)
    answer, ha.answer = ha.answer, None
    assert db_reader.auto_confirm_home_charges() == 1
    assert _costs(mate) == {1: None}
    assert db_reader.price_charges_the_sensor_missed() == 0 and ha.asked == 2
    ha.answer = answer
    assert db_reader.price_charges_the_sensor_missed() == 0 and ha.asked == 2, "not on every page: some minutes later"
    monkeypatch.setattr(db_reader, "_unanswered", set())           # Mate restarted meanwhile
    _later(monkeypatch)
    assert db_reader.price_charges_the_sensor_missed() == 1
    assert _costs(mate) == {1: 2.0}
    _later(monkeypatch)
    assert db_reader.price_charges_the_sensor_missed() == 0 and ha.asked == 3


def test_a_silent_home_assistant_is_asked_for_one_charge_at_a_time(mate, ha, monkeypatch):
    """Each question waits up to eight seconds: twenty in a row would hold the page for minutes."""
    db_reader.set_setting("home_charges_default", "1")
    for cid in range(1, 6):
        _charge(mate, cid, start=cid * 100, kind="HOME")
    ha.answer = None
    assert db_reader.price_default_charges() == 0 and ha.asked == 1
    assert db_reader.price_default_charges() == 0 and ha.asked == 1
    _later(monkeypatch)
    ha.answer = [(T0.timestamp() - 60, 0.5)]
    assert db_reader.price_charges_the_sensor_missed() + db_reader.price_default_charges() == 5
    assert set(_costs(mate).values()) == {2.0}


def test_no_history_is_an_answer_and_ends_the_wait(mate, ha, monkeypatch):
    db_reader.set_setting("wallbox_auto_home", "1")
    _charge(mate, 1)
    ha.answer = None
    db_reader.auto_confirm_home_charges()
    ha.answer = []
    _later(monkeypatch)
    db_reader.price_charges_the_sensor_missed()
    asked = ha.asked
    _later(monkeypatch)
    assert db_reader.price_charges_the_sensor_missed() == 0 and ha.asked == asked


@pytest.mark.parametrize("edit", [lambda: db_reader.set_charge_cost(1, 7.5), lambda: db_reader.set_charge_free(1, True),
                                  lambda: db_reader.update_charge_type(1, "AC"), lambda: db_reader.delete_charge(1)])
def test_what_the_owner_said_meanwhile_stands(mate, ha, monkeypatch, edit):
    db_reader.set_setting("wallbox_auto_home", "1")
    _charge(mate, 1)
    answer, ha.answer = ha.answer, None
    db_reader.auto_confirm_home_charges()
    edit()
    before = list(mate.execute("SELECT location_type, cost, is_free FROM charges"))
    ha.answer = answer
    _later(monkeypatch)
    assert db_reader.price_charges_the_sensor_missed() == 0
    assert list(mate.execute("SELECT location_type, cost, is_free FROM charges")) == before


def test_a_piece_is_priced_alone_and_not_beside_a_total_typed_for_the_group(mate, ha, monkeypatch):
    _charge(mate, 1, kind="HOME", cost=9.0)
    _charge(mate, 2, start=70, kind="HOME", parent=1)
    db_reader.set_setting("sensor_price_waiting", "[2]")
    ha.answer = [(T0.timestamp() - 60, 0.5)]
    assert db_reader.price_charges_the_sensor_missed() == 1
    assert _costs(mate) == {1: 9.0, 2: 2.0}, "the piece that has its price keeps it"

    mate.execute("UPDATE charges SET cost = NULL WHERE id = 2")
    mate.execute("UPDATE charges SET cost_manual = 1 WHERE id = 1")
    mate.commit()
    db_reader.set_setting("sensor_price_waiting", "[2]")
    _later(monkeypatch)
    assert db_reader.price_charges_the_sensor_missed() == 0
    assert _costs(mate) == {1: 9.0, 2: None}, "the total typed for the group already pays for the piece"


def test_with_a_fallback_price_nothing_waits(mate, ha):
    db_reader.update_charge_price("price_home_kwh", 0.30)
    db_reader.set_setting("wallbox_auto_home", "1")
    _charge(mate, 1)
    ha.answer = None
    db_reader.auto_confirm_home_charges()
    assert _costs(mate) == {1: 1.2} and db_reader.get_setting("sensor_price_waiting", "[]") == "[]"


def test_a_charge_confirmed_before_the_sensor_was_chosen_is_left_as_it_is(mate, ha):
    """A price chosen later is for new charges only."""
    _charge(mate, 1, kind="HOME")
    db_reader.set_setting("wallbox_auto_home", "1")
    assert db_reader.auto_confirm_home_charges() == 0 and db_reader.price_charges_the_sensor_missed() == 0
    assert ha.asked == 0 and _costs(mate) == {1: None}


# ── On a timer, not only when a page is opened ───────────────────────────────

def test_the_pricing_runs_without_a_page_being_opened(mate):
    import charge_pricing
    db_reader.set_setting("wallbox_auto_home", "1")
    _charge(mate, 1)
    assert charge_pricing.sweep() == 1
    assert _costs(mate) == {1: 2.0}


# ── The page and the bundle ──────────────────────────────────────────────────

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")


def _page(monkeypatch):
    import main
    from fastapi.testclient import TestClient
    monkeypatch.setattr(ha_client, "is_configured", lambda: True)
    db_reader.set_setting("setup_complete", "1")
    html = TestClient(main.app).get("/costs").text
    block = re.search(r'<div id="price-block-HOME" class="([^"]*)"', html).group(1).split()
    note = re.search(r'<div id="no-fallback-note-HOME" class="([^"]*)"', html).group(1).split()
    return "hidden" not in block, "hidden" not in note


def test_the_page_asks_for_the_fallback_price_only_when_there_is_none(mate, monkeypatch):
    assert _page(monkeypatch) == (True, True)
    db_reader.update_charge_price("price_home_kwh", 0.30)
    assert _page(monkeypatch) == (False, False), "a price that is there stays hidden beside the sensor"
    db_reader.save_cost_modes({"HOME": "flat"})
    assert _page(monkeypatch) == (True, False)


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_has_the_note(lang):
    import i18n
    assert i18n.get_t(lang)("cost_dynamic_no_fallback") != "cost_dynamic_no_fallback"


def test_the_bundle_says_what_prices_a_home_charge(mate):
    import diagnostics
    db_reader.set_setting("home_charges_default", "1")
    db_reader.set_setting("sensor_price_waiting", json.dumps([1, 2]))
    text = diagnostics._cost_wallbox_section()
    assert "New charges  : 1" in text and "2 waiting for the price sensor" in text
    assert "HOME has no fallback price" in text
