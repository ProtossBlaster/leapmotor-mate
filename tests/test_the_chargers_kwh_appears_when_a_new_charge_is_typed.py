"""D#505 @synb10se — the charger's-kWh field appears as soon as a just-recorded charge gets its type.

A charge Mate has just recorded is born with no type (`location_type` NULL), and the card offers the
charger's own kWh only on a charge that has one. The owner opens the day, picks the type (DC) and
types the price: the type menu and the cost cell redraw, but the field stayed missing until the day
was drawn again (another date in the calendar, then back) — the card had no element for the type
route to redraw. The card now always carries the slot of the typed-kWh fields, and every route that
changes the type redraws it.

Through the real routes, on a temp DB with the charge as Mate records it.
"""
import re
import sqlite3

import db as poller_db
import db_reader
import pytest
from web_in_a_browser import wired

STAMP_START, STAMP_END = "2026-11-27T17:04:00+00:00", "2026-11-27T17:49:00+00:00"   # 18:04 Rome


@pytest.fixture
def cli(tmp_path, monkeypatch):
    pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")
    pytest.importorskip("fastapi")
    path = str(tmp_path / "d505.db")
    poller_db.Database(path)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    con = sqlite3.connect(path)
    con.execute("INSERT INTO vehicles (id, vin) VALUES (1, 'LFZD505000000001')")
    # As create_charge + the end of session leave it: no location_type, the car's DC flag.
    con.execute(
        "INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc, "
        "energy_added_kwh, charge_type, location_type) VALUES (1, 1, ?, ?, 65.1, 100.0, 22.1, 'DC', NULL)",
        (STAMP_START, STAMP_END))
    con.commit()
    con.close()
    db_reader.set_setting("timezone", "Europe/Rome")
    db_reader.set_setting("setup_complete", "1")
    import main
    from starlette.testclient import TestClient
    return TestClient(main.app)


def _day(cli) -> str:
    return cli.get("/api/charges/calendar/day", params={"year": 2026, "month": 11, "day": 27}).text


def _oob_slot(html: str) -> str:
    m = re.search(r'<div id="typed-kwh-1"[^>]*hx-swap-oob="true"[^>]*>', html)
    assert m, "the response does not redraw the typed-kWh slot of the card"
    return html[m.start():]


def test_the_card_of_an_untyped_charge_carries_the_slot_the_type_route_redraws(cli):
    html = _day(cli)
    assert 'id="typed-kwh-1"' in html, "no element on the card for the type route to redraw"
    assert 'name="gross_kwh"' not in html          # untyped: still not offered, as before


def test_picking_the_type_brings_the_field_without_redrawing_the_day(cli):
    out = cli.post("/api/charges/1/type", data={"location_type": "FAST"}).text   # the menu's "⚡ DC"
    assert 'name="gross_kwh"' in _oob_slot(out), \
        "the type is set, but the charger's-kWh field only appears after the day is drawn again"
    # The redrawn slot holds what a fresh drawing of the day holds.
    assert 'id="gk-1"' in _day(cli)
    # One cost cell, not two: the slot must not bring its own copy of the one the route already sends.
    assert out.count('id="cost-1"') == 1


def test_assigning_a_place_that_types_the_charge_brings_the_field_too(cli):
    con = sqlite3.connect(db_reader.DB_PATH)
    pid = con.execute(
        "INSERT INTO charging_places (vehicle_id, name, latitude, longitude, radius_m, rate, charge_type) "
        "VALUES (1, 'Achern', 48.6, 8.07, 150, 0.31, 'FAST')").lastrowid
    con.commit()
    con.close()
    out = cli.post("/api/charges/1/place", data={"place_id": str(pid)})
    assert out.status_code == 200, out.text
    assert 'name="gross_kwh"' in _oob_slot(out.text)
    assert out.text.count('id="cost-1"') == 1


def test_in_the_page_picking_dc_shows_the_pencil_without_leaving_the_day(cli, tmp_path):
    """What @synb10se did, in a browser: open the day, pick ⚡ DC from the type menu; the pencil for
    the charger's kWh is on the card at once."""
    pw = pytest.importorskip("playwright.sync_api")
    db_reader.set_setting("language", "en")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def serve(route):
            req = route.request
            if not req.url.startswith("http://mate.test/"):
                return route.fulfill(status=204)
            r = cli.request(req.method, req.url.replace("http://mate.test", ""), content=req.post_data,
                            headers={"content-type": req.headers.get("content-type", "")})
            route.fulfill(status=r.status_code, body=r.content,
                          headers={"content-type": r.headers.get("content-type", "text/html")})
        page.route("**/*", serve)
        page.goto("http://mate.test/charges?highlight=1")
        page.wait_for_selector("#typed-kwh-1", state="attached")
        assert page.locator("#gk-1").count() == 0
        wired(page.locator("#ct-menu-1 form:has(input[value=FAST]) button")).evaluate("b => b.click()")
        page.wait_for_selector("#gk-1", state="attached", timeout=5000)
        assert page.locator("#typed-kwh-1").count() == 1 and page.locator("#cost-1").count() == 1
        assert errors == []
        browser.close()


def test_re_tagging_to_home_under_solar_pricing_takes_the_field_away_again(cli):
    """The slot follows the type both ways: under solar pricing a Home charge does not offer it."""
    import json
    db_reader.set_setting("cost_modes", json.dumps({"HOME": "solar_manual"}))
    assert 'name="gross_kwh"' in _oob_slot(
        cli.post("/api/charges/1/type", data={"location_type": "FAST"}).text)
    out = cli.post("/api/charges/1/type", data={"location_type": "HOME"}).text
    assert 'name="gross_kwh"' not in _oob_slot(out)
    assert 'name="gross_kwh"' not in _day(cli)
