"""Statistics' Months opens the newest month, with its year, the first time it is shown: on a first visit, and when
a new month begins after its year was closed. Once shown, it stays as it was left, closed too. Skips where it cannot
run (no playwright, no Chromium), like the other browser tests.

Last month: a trip on the 10th. This month: a trip on the 3rd.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("uvicorn", reason="the page has to be SERVED, not rendered in-process")
sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright + `playwright install chromium`")

from web_in_a_browser import TRIP_SQL, chromium, seed_database, served

_THIS_MONTH = datetime.now(timezone.utc).date().replace(day=1)
_LAST_MONTH = (_THIS_MONTH - timedelta(days=1)).replace(day=1)


def _at(month, day, hour):
    return f"{month.replace(day=day)}T{hour:02d}:00:00+00:00"


@pytest.fixture(scope="module")
def mate(tmp_path_factory):
    data = tmp_path_factory.mktemp("months-open")
    db = data / "leapmotor_mate.db"
    seed_database(db, "LVIN0000000000001", [
        ("INSERT INTO settings (key, value) VALUES ('timezone', 'UTC')", ()),
        (TRIP_SQL, (1, _at(_LAST_MONTH, 10, 8), _at(_LAST_MONTH, 10, 9))),
        (TRIP_SQL, (2, _at(_THIS_MONTH, 3, 8), _at(_THIS_MONTH, 3, 9))),
    ])
    with served(data, db) as url:
        yield url


@pytest.fixture
def browser():
    pw, b = chromium(sync_api)
    try:
        yield b
    finally:
        b.close()
        pw.stop()


THIS, LAST = f"sm-{_THIS_MONTH:%Y-%m}", f"sm-{_LAST_MONTH:%Y-%m}"
YEAR = f"sy-{_THIS_MONTH.year}"


def _open(page):
    return page.eval_on_selector_all("#stats-tree details", "ds => Object.fromEntries(ds.map(d => [d.id, d.open]))")


def _toggle(page, id_, to):
    """Clicks the header of `id_` and waits for the state it leaves behind (the toggle event comes after the click)."""
    page.click(f"#{id_} > summary")
    page.wait_for_function(f"JSON.parse(localStorage.getItem('lm_stats_open') || '{{}}')['{id_}'] === {str(to).lower()}")


def test_a_new_month_opens_with_its_year_after_everything_was_closed(mate, browser):
    page = browser.new_page()
    page.goto(f"{mate}/statistics/months")
    page.wait_for_function(f"JSON.parse(localStorage.getItem('lm_stats_open') || '{{}}')['{THIS}'] === true")
    closed = json.dumps(dict.fromkeys((YEAR, f"sy-{_LAST_MONTH.year}", LAST), False))     # in January two years
    page.evaluate(f"localStorage.setItem('lm_stats_open', '{closed}')")
    page.reload()
    shown = _open(page)
    assert shown[THIS] and shown[YEAR]
    assert not shown[LAST], "an older month stays as it was left"
    if _LAST_MONTH.year != _THIS_MONTH.year:
        assert not shown[f"sy-{_LAST_MONTH.year}"]


def test_the_newest_month_stays_closed_once_it_was_closed(mate, browser):
    page = browser.new_page()
    page.goto(f"{mate}/statistics/months")
    assert _open(page)[THIS], "a first visit opens it"
    page.click("#collapse-all-stats")
    _toggle(page, YEAR, True)
    page.reload()
    shown = _open(page)
    assert shown[YEAR] and not shown[THIS]
    _toggle(page, THIS, True)
    _toggle(page, YEAR, False)
    page.reload()
    shown = _open(page)
    assert shown[THIS] and not shown[YEAR], "a year closed over its open newest month stays closed"
