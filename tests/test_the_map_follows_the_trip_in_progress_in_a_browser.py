"""The Map draws the trip in progress in red over the routes, and follows it (D#518, @Kejanj).

The Overview's small map drew the trip under way; the full-size Map drew only the routes, blue, as
they were when the page was opened — someone following a family member's drive had the small map
or nothing. The Map's poll already received the same line as the Overview's (main._last_position,
db_reader.get_todays_track) and threw its points away. Now, while the newest trip has not ended,
the Map draws it red, as one trip is drawn everywhere (trip-track.js), with the dashed gaps; the line
grows with each poll and goes when the trip ends. It belongs to the car: the box that hides the car
hides it too, as it stops the poll that keeps it current.

Measured in a browser, because only a browser draws the line and runs the poll.
"""
import datetime as dt
import sqlite3

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("uvicorn", reason="the page has to be SERVED, not rendered in-process")
sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright + `playwright install chromium`")

from web_in_a_browser import chromium, seed_database, served  # noqa: E402

RED = "#e63946"   # trip-track.js: one trip's solid line
_OLD = ("INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, duration_min, start_soc, end_soc)"
        " VALUES (1,1,'2026-07-04T08:00:00+00:00','2026-07-04T08:30:00+00:00',12,30,84,70)")
_POINT = "INSERT INTO trip_positions (trip_id, recorded_at, latitude, longitude) VALUES (?, ?, ?, ?)"
_POSITION = ("INSERT INTO positions (vehicle_id, recorded_at, latitude, longitude, soc, gear, speed_kmh, charging)"
             " VALUES (1, ?, ?, ?, 70, 'D', 40, 0)")

# The points of the red line, or [] when there is none.
_RED = """() => {
  const pts = [];
  map.eachLayer(l => { if (l instanceof L.Polyline && l.options.color === '%s')
    l.getLatLngs().forEach(p => pts.push([p.lat, p.lng])); });
  return pts; }""" % RED


def _at(minutes_ago):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutes_ago)).isoformat()


def _driving(db_path):
    """An older trip, and one under way now with two points."""
    return [(_OLD, ()),
            (_POINT, (1, "2026-07-04T08:00:00+00:00", 45.40, 9.10)),
            (_POINT, (1, "2026-07-04T08:30:00+00:00", 45.41, 9.11)),
            ("INSERT INTO trips (id, vehicle_id, started_at, start_soc) VALUES (2,1,?,80)", (_at(10),)),
            (_POINT, (2, _at(10), 45.46, 9.19)),
            (_POINT, (2, _at(5), 45.47, 9.20)),
            (_POSITION, (_at(0), 45.47, 9.20))]


@pytest.fixture
def mate(tmp_path):
    db = tmp_path / "leapmotor_mate.db"
    seed_database(db, "LVIN0000000000518", _driving(db))
    with served(tmp_path, db) as url:
        yield url, db


@pytest.fixture
def page(mate):
    url, _ = mate
    pw, browser = chromium(sync_api)
    p = browser.new_page(viewport={"width": 1366, "height": 800})
    p.errors = []
    p.on("pageerror", lambda e: p.errors.append(str(e)))
    assert p.goto(f"{url}/map").status == 200
    p.wait_for_function("typeof map !== 'undefined' && document.querySelector('#map .leaflet-pane')")
    yield p
    browser.close()
    pw.stop()


def _poll(page):
    with page.expect_response(lambda r: "api/last-position" in r.url):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


def test_the_trip_in_progress_is_drawn_red_and_grows(page, mate):
    _, db = mate
    assert page.evaluate(_RED) == [[45.46, 9.19], [45.47, 9.20]]
    with sqlite3.connect(db) as conn:
        conn.execute(_POINT, (2, _at(0), 45.48, 9.21))
    _poll(page)
    page.wait_for_function(f"({_RED})().length === 3")
    assert page.evaluate(_RED)[-1] == [45.48, 9.21]
    assert page.errors == []


def test_the_red_line_goes_when_the_trip_ends(page, mate):
    _, db = mate
    assert page.evaluate(_RED)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE trips SET ended_at = ? WHERE id = 2", (_at(0),))
    _poll(page)
    page.wait_for_function(f"({_RED})().length === 0")
    assert page.errors == []


def test_the_box_that_hides_the_car_hides_its_trip(page):
    assert page.evaluate(_RED)
    page.get_by_role("checkbox", name="Last Known Position").uncheck()
    assert page.evaluate(_RED) == []
    page.get_by_role("checkbox", name="Last Known Position").check()
    assert page.evaluate(_RED)
