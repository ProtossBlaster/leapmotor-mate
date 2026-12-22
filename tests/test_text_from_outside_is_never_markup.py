"""Text that comes from outside Mate does not become markup by another door.

The car's address is OpenStreetMap's text (anyone can edit it), and /api/nav/current-address returned
it as text/html: the Navigation page put it in as text, but a visit to the URL itself rendered it.
And the Costs page put its bands and modes into a <script> as json.dumps, which leaves "</script>"
as it is. Both found in the 4.24.0 security review.

The other direction had the same door: the place a search finds is the geocoder's text too, and the
Navigation page wrote it as HTML under the box and in the pin's popup. In Mate's own page a script
there can send the car a command.
"""
import json

import pytest

pytest.importorskip("fastapi", reason="web.main needs the production web dependencies")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

from starlette.testclient import TestClient  # noqa: E402

import main  # noqa: E402


def test_the_current_address_is_plain_text(monkeypatch):
    for var in ("MATE_AUTH_PASSWORD", "SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(main.db_reader, "get_latest_status", lambda: {"latitude": 45.1, "longitude": 9.2})
    monkeypatch.setattr(main.geocode, "reverse_geocode", lambda *a, **k: '<img src=x onerror="alert(1)">')
    response = TestClient(main.app).get("/api/nav/current-address", headers={"Host": "192.168.1.5:4000"})
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == '<img src=x onerror="alert(1)">'


def test_json_in_a_script_cannot_close_the_script():
    value = [{"name": "</script><script>alert(1)</script>", "price": 0.2}]
    out = main._script_json(value)
    assert "</script>" not in out and "<" not in out
    assert json.loads(out) == value


def test_the_place_a_search_finds_is_text_on_the_navigation_page(tmp_path, monkeypatch):
    from events_fixture import Car, serve, web
    pw = pytest.importorskip("playwright.sync_api")
    client = web(Car(tmp_path), monkeypatch)
    name = '<img src=x onerror="window.RAN=1">'
    monkeypatch.setattr(main.geocode, "_get", lambda url: {"features": [{
        "geometry": {"coordinates": [9.2, 45.1]}, "properties": {"name": name, "city": "Pavia"}}]})
    ingress = "/api/hassio_ingress/tok"
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.route("**/*", serve(client, ingress))
        page.goto(f"http://mate.test{ingress}/navigation")
        page.fill("#nav-address", "Bar")
        page.evaluate("navSearch()")
        page.wait_for_selector(".leaflet-popup-content")
        assert page.locator("#nav-result").inner_text() == f"📍 {name}, Pavia"
        assert page.locator(".leaflet-popup-content").inner_text() == f"{name}, Pavia"
        assert page.locator("#nav-result img, .leaflet-popup-content img").count() == 0
        assert page.evaluate("window.RAN === undefined")
        browser.close()
