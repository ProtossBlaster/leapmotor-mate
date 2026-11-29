"""Statistics reads in tabs, each its own page: Totals, Consumption, Energy, Months and Charts.

Each tab has an address of its own, so its scroll position and Back are its own, and it works out only
the figures it shows. The bar marks the tab being read. Energy is all cloud cards, which the demo does
not have, so the demo has no Energy tab and its address leads back to Totals.
"""
import html
import re

import i18n
import main
import pytest
from test_a_days_heading_sums_up_its_trips import _client, _install, _sql

LANGS = ("en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr")
TABS = {"/statistics": "totals", "/statistics/consumption": "consumption",
        "/statistics/energy": "energy", "/statistics/months": "months", "/statistics/charts": "charts"}


def _a_car_with_a_july(tmp_path, monkeypatch):
    _install(tmp_path, monkeypatch, [("08:00", "08:40", 90, 84)])
    _sql("INSERT OR REPLACE INTO settings (key, value) VALUES ('setup_complete', '1')")


def _current(page):
    m = re.search(r'<a [^>]*aria-current="page"[^>]*>(.*?)</a>', page, re.S)
    return m and m.group(1).strip()


@pytest.mark.parametrize("lang", LANGS)
def test_every_tab_opens_in_every_language_and_marks_itself(tmp_path, monkeypatch, lang):
    _a_car_with_a_july(tmp_path, monkeypatch)
    monkeypatch.setattr(main.db_reader, "get_language", lambda: lang)
    t = i18n.get_t(lang)
    for path, tab in TABS.items():
        r = _client().get(path)
        assert r.status_code == 200, path
        page = html.unescape(r.text)
        assert _current(page) == t(f"stats_tab_{tab}"), path
        assert t(f"stats_tab_{tab}_sub") in page, path
        assert not re.findall(r"\bstats_tabs?_\w+", page), f"{path}: every string translated"


def test_each_section_is_on_one_tab(tmp_path, monkeypatch):
    _a_car_with_a_july(tmp_path, monkeypatch)
    pages = {tab: _client().get(path).text for path, tab in TABS.items()}
    where = {
        'stat-label">Energy Used<': "totals",
        'id="sm-2026-07"': "months",
        'hx-get="api/plugin-consumption"': "consumption",
        'hx-get="api/cumulative-summary"': "energy",
        'hx-get="api/energy-since-charge"': "energy",
        'hx-get="api/consumption-rank"': "consumption",
        'id="stats-chart"': "charts",
    }
    for marker, tab in where.items():
        assert [t for t, page in pages.items() if marker in page] == [tab], marker


# What each tab alone works out; the costliest is the month tree, which drew every month's charts behind Totals.
OWN = {"/statistics": ("get_stats_summary", "offline_gaps_summary"),
       "/statistics/consumption": ("get_efficiency_vs_temp",),
       "/statistics/energy": (),
       "/statistics/months": ("get_stats_grouped",),
       "/statistics/charts": (),
       "/api/stats-chart?w=600": ("stats_chart",)}      # the Charts tab's chart comes on its own


@pytest.mark.parametrize("path", OWN)
def test_a_tab_works_out_none_of_the_others_figures(tmp_path, monkeypatch, path):
    _a_car_with_a_july(tmp_path, monkeypatch)

    def _not_here(*a, **k):
        raise AssertionError(f"{path} works out another tab's figures")
    for other, names in OWN.items():
        for name in names if other != path else ():
            monkeypatch.setattr(main.db_reader, name, _not_here)
    assert _client().get(path).status_code == 200


def test_the_recorded_since_line_is_on_totals_only(tmp_path, monkeypatch):
    """It says that no figure under it is the car's own lifetime total; Energy shows exactly that total."""
    _a_car_with_a_july(tmp_path, monkeypatch)
    pages = {tab: _client().get(path).text for path, tab in TABS.items()}
    since = i18n.get_t("en")("stats_recorded_since").split("{", 1)[0]
    assert [t for t, page in pages.items() if since in page] == ["totals"]


def test_the_demo_has_no_energy_tab(tmp_path, monkeypatch):
    _a_car_with_a_july(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "_IS_DEMO", True)
    assert 'href="statistics/energy"' not in _client().get("/statistics").text
    r = _client().get("/statistics/energy", follow_redirects=False)
    assert r.status_code in (302, 303, 307) and r.headers["location"].endswith("/statistics")


def test_a_new_install_is_told_on_totals_when_its_statistics_begin(tmp_path, monkeypatch):
    _install(tmp_path, monkeypatch, [])
    _sql("INSERT OR REPLACE INTO settings (key, value) VALUES ('setup_complete', '1')")
    after_a_trip = i18n.get_t("en")("stats_after_trip")
    assert after_a_trip in _client().get("/statistics").text
    assert after_a_trip in _client().get("/statistics/months").text
