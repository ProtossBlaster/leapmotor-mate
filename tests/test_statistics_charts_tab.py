"""The Charts tab of Statistics: its period, what it draws and the links that change either, all in its address.

The period is a range ending now, or from–to in Mate's zone as the browser's date-and-time field gives it; a
wrong one is the last 7 days, said so. What is drawn are the car's parameters it has readings of, at most six
bands of them and four event strips. Each change is a link to a new address, so Back goes back.
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import db as D
import i18n
import main
import pytest
from test_a_days_heading_sums_up_its_trips import _client, _install, _sql
from test_statistics_tabs import LANGS

WARSAW = ZoneInfo("Europe/Warsaw")
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=WARSAW)


def _window(**q):
    return main._charts_window(q, NOW, WARSAW)


def test_a_range_ends_now():
    w = _window(range="24h")
    assert (w["lo"], w["hi"], w["range"], w["bad"]) == (NOW - timedelta(hours=24), NOW, "24h", False)


def test_a_period_is_90_days_at_the_longest_and_keeps_its_end():
    w = _window(**{"from": "2026-01-01T00:00", "to": "2026-11-01T00:00"})
    assert (w["hi"], w["hi"].timestamp() - w["lo"].timestamp(), w["bad"]) == (
        datetime(2026, 11, 1, tzinfo=WARSAW), 90 * 86400, False)
    assert NOW.timestamp() - _window(range="90d")["lo"].timestamp() == 90 * 86400


def test_from_to_is_in_mates_zone_and_a_day_across_the_clock_change_is_25_hours():
    w = _window(**{"from": "2026-10-25T00:00", "to": "2026-10-26T00:00"})
    assert w["lo"] == datetime(2026, 10, 24, 22, tzinfo=timezone.utc)
    assert w["hi"].timestamp() - w["lo"].timestamp() == 25 * 3600 and not w["bad"]


def test_from_without_to_runs_to_now_and_nothing_runs_past_it():
    assert _window(**{"from": "2026-11-28T12:00"})["hi"] == NOW
    assert _window(**{"from": "2026-11-28T12:00", "to": "2026-12-31T00:00"})["hi"] == NOW


def test_a_range_is_as_long_across_the_clock_change():
    """24 hours back from noon the day the clock goes back are 24 hours, not to noon the day before (25)."""
    now = datetime(2026, 10, 25, 12, 0, tzinfo=WARSAW)
    w = main._charts_window({"range": "24h"}, now, WARSAW)
    assert w["hi"].timestamp() - w["lo"].timestamp() == 24 * 3600


# 2026-03-29 02:45 never happened in Warsaw: the clock went from 02:00 to 03:00.
@pytest.mark.parametrize("q", [{"range": "5y"}, {"range": "all"}, {"range": "129601m"}, {"from": "yesterday"}, {"from": "2026-11-20T10:00", "to": "2026-11-19T10:00"},
                               {"from": "2026-12-01T00:00"}, {"from": "2026-03-29T02:45", "to": "2026-03-29T03:15"},
                               {"from": "0001-01-01T00:00"}])
def test_a_wrong_period_is_the_last_7_days_and_says_so(q):
    w = _window(**q)
    assert (w["lo"], w["hi"], w["bad"]) == (NOW - timedelta(days=7), NOW, True)


def _nav(lo, hi, now=NOW, earliest=NOW - timedelta(days=60)):
    return main._charts_nav(lo, hi, now, earliest)


def _length(period):
    return period[1].timestamp() - period[0].timestamp()


def test_the_arrows_keep_the_periods_length_across_the_clock_change():
    now = datetime(2026, 10, 26, 12, 0, tzinfo=WARSAW)
    lo, hi = datetime(2026, 10, 25, 12, 0, tzinfo=WARSAW), datetime(2026, 10, 25, 18, 0, tzinfo=WARSAW)
    nav = _nav(lo, hi, now)
    assert _length(nav["prev"]) == _length(nav["next"]) == _length(nav["now"]) == 6 * 3600
    assert nav["prev"][1] == lo


def test_the_longer_period_is_twice_as_long_up_to_90_days():
    nav, lengths = _nav(NOW - timedelta(days=1), NOW, earliest=NOW - timedelta(days=400)), []
    while nav["out"]:
        lengths.append(_length(nav["out"]) / 86400)
        nav = _nav(*nav["out"], earliest=NOW - timedelta(days=400))
    assert lengths == [2, 4, 8, 16, 32, 64, 90]


def test_nothing_goes_back_past_the_cars_first_row():
    """The longer period stops at the car's first row, 60 days ago, and the earlier one at that row."""
    nav = _nav(NOW - timedelta(days=32), NOW)
    assert nav["out"] == (NOW - timedelta(days=60), NOW)
    assert _nav(*nav["out"])["out"] is None and _nav(*nav["out"])["prev"] is None
    assert _nav(NOW - timedelta(days=70), NOW - timedelta(days=65))["prev"] is None
    assert _nav(datetime(1000, 1, 1, 12, tzinfo=WARSAW), NOW)["prev"] is None    # a period as long before it: no year
    # 20 minutes after it, the earlier period is as long, from that row.
    first = NOW - timedelta(days=60)
    prev = _nav(first + timedelta(minutes=20), first + timedelta(hours=4, minutes=20))["prev"]
    assert prev == (first, first + timedelta(hours=4))


def test_a_shorter_period_is_half_as_long_and_an_hour_at_least():
    assert _length(_nav(NOW - timedelta(hours=4), NOW)["in"]) == 2 * 3600
    assert _nav(NOW - timedelta(minutes=90), NOW)["in"] == (NOW - timedelta(hours=1), NOW)
    lo = NOW - timedelta(hours=5)
    assert _nav(lo, lo + timedelta(minutes=90))["in"] == (lo + timedelta(minutes=15), lo + timedelta(minutes=75))


def test_now_is_the_next_minute_in_utc_also_when_the_clock_goes_back():
    """At 01:15:25 UTC on 25.10.2026 Warsaw's clock shows 02:15 for the second time: now is 01:16 UTC, not the
    first 02:16, an hour earlier."""
    now = main._charts_now(datetime(2026, 10, 25, 1, 15, 25, tzinfo=timezone.utc), WARSAW)
    assert now.timestamp() == datetime(2026, 10, 25, 1, 16, tzinfo=timezone.utc).timestamp()


# ── the page ─────────────────────────────────────────────────────────────────────────────────────────


def _car(tmp_path, monkeypatch, **cols):
    """A car with readings every 10 minutes over the last two days, `cols` on each (None: none of it)."""
    _install(tmp_path, monkeypatch, [])
    _sql("INSERT OR REPLACE INTO settings (key, value) VALUES ('setup_complete', '1')")
    now = datetime.now(timezone.utc)
    cols = {"soc": 60.0, "range_km": 300.0, "battery_min_temp": 12.0, **cols}
    names = ", ".join(cols)
    rows = []
    for i in range(288):
        t = now - timedelta(minutes=10 * i)
        vals = ["NULL" if v is None else str(v) for v in cols.values()]
        rows.append(f"(1, '{t.isoformat()}', {int(t.timestamp() * 1000)}, {', '.join(vals)})")
    _sql(f"INSERT INTO positions (vehicle_id, recorded_at, frame_ts, {names}) VALUES {', '.join(rows)}")


def _page(path):
    r = _client().get(path)
    assert r.status_code == 200, path
    return html.unescape(r.text)


def _chips(page):
    return re.findall(r'aria-label="Remove ([^"]+)"', page)


def test_without_a_choice_it_opens_on_the_first_view(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    page = _page("/statistics/charts")
    assert _chips(page) == ["SOC", "Battery temp", "Range", "READY", "Climate on", "Unlocked"]
    assert 'aria-current="true">7 days<' in page
    # A view of events alone is offered as one of quantities the car has.
    assert 'href="statistics/charts?range=7d&p=&e=unlocked,doors,trunk,windows"' in page


def test_the_first_view_is_the_one_its_button_opens(tmp_path, monkeypatch):
    """A car without range readings: the tab opens on the first view as its button does, without Range."""
    _car(tmp_path, monkeypatch, range_km=None)
    page = _page("/statistics/charts")
    button = re.search(r'href="([^"]*)" class="[^"]*" aria-current="true">Parked drain<', page).group(1)
    assert _chips(page) == _chips(_page("/" + button)) == ["SOC", "Battery temp", "READY", "Climate on", "Unlocked"]


def test_a_view_changes_what_is_drawn_and_keeps_the_period(tmp_path, monkeypatch):
    """The period and what is drawn are two choices: a view's button changes only the second, and the view
    drawn is the one marked."""
    _car(tmp_path, monkeypatch)
    page = _page("/statistics/charts?range=3d&p=soc&fold=1")
    assert 'href="statistics/charts?range=3d&p=&e=unlocked,doors,trunk,windows&fold=1"' in page
    assert 'aria-current="true">Security<' not in page
    page = _page("/statistics/charts?range=3d&p=&e=windows,doors,trunk,unlocked")
    assert re.findall(r'aria-current="true">([^<]+)<', page) == ["3 days", "Security"]
    for changed in ("p=soc&e=windows,doors,trunk,unlocked", "p=&e=doors,trunk,unlocked"):
        assert re.findall(r'aria-current="true">([^<]+)<', _page(f"/statistics/charts?range=3d&{changed}")) == ["3 days"]


def test_only_known_parameters_are_chosen_once_each_and_those_the_car_has_drawn(tmp_path, monkeypatch):
    """Fuel on a car without its readings stays chosen, to be removed, but draws no line."""
    _car(tmp_path, monkeypatch)
    q = "range=24h&p=range,bogus,soc,fuel_pct,soc&e=cable,nope"
    assert _chips(_page(f"/statistics/charts?{q}")) == ["SOC", "Range", "Fuel level", "Cable connected"]
    chart = _page(f"/api/stats-chart?{q}&w=600")
    lines = json.loads(re.search(r'id="stats-chart-data">(.*?)</script>', chart, re.S).group(1))["lines"]
    assert [x["key"] for x in lines] == ["soc", "range"]


def test_at_most_six_bands_and_the_rest_is_said(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch, speed_kmh=0, charge_voltage_v=400, charge_current_a=1, tire_fl_bar=2.5, odometer_km=1000,
         remaining_charge_min=30, outside_temp=3.0)
    ten_bands = "soc,speed,power,voltage,current,battery_temp,tyre_fl,range,odometer,time_to_full"
    page = _page(f"/statistics/charts?range=24h&p={ten_bands}")
    assert _chips(page) == ["SOC", "Speed", "Battery power", "Voltage", "Current", "Battery temp"]
    assert "One chart holds at most 6 bands" in page

    # With six bands drawn, Add offers what joins one of them, and no seventh.
    page = _page("/statistics/charts?range=24h&p=soc,speed,power,voltage,current,battery_temp")
    add = page.split("+ Add</summary>", 1)[1].split("</details>", 1)[0]
    picks = [parse_qs(urlsplit(h).query)["p"][0].split(",") for h in re.findall(r'href="([^"]+)"', add)]
    offered = [p[-1] for p in picks if len(p) == 7]          # the parameters' links; the strips' keep six
    assert offered == ["outside_temp"]                         # a temperature: the band is drawn
    assert "One chart holds at most 6 bands" in add


def test_each_change_is_an_address_that_keeps_the_rest(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    page = _page("/statistics/charts?range=24h&p=soc,range&e=ready")

    def q(h):
        return {k: v[0] for k, v in parse_qs(urlsplit(h).query, keep_blank_values=True).items()}
    remove_range = q(re.search(r'href="([^"]+)"[^>]*aria-label="Remove Range"', page).group(1))
    assert remove_range == {"range": "24h", "p": "soc", "e": "ready"}
    earlier = q(re.search(r'href="([^"]+)"[^>]*aria-label="Earlier"', page).group(1))
    lo, hi = (datetime.fromisoformat(earlier[k]) for k in ("from", "to"))
    assert hi - lo == timedelta(days=1) and earlier["p"] == "soc,range" and earlier["e"] == "ready"
    assert 'aria-label="Later"' not in page          # the period ends now: nothing later yet


def test_a_period_ending_now_is_named_by_its_length(tmp_path, monkeypatch):
    """A shorter period from the last 24 hours ends now too: its address, and so the view remembered, names 12
    hours, not when they began, and is as long whenever it is opened."""
    _car(tmp_path, monkeypatch)

    def shorter(path):
        return parse_qs(urlsplit(re.search(r'href="([^"]+)"[^>]*aria-label="Shorter period"', _page(path)).group(1)).query)
    half, quarter = shorter("/statistics/charts?range=24h&p=soc"), shorter("/statistics/charts?range=720m&p=soc")
    assert (half["range"], quarter["range"]) == (["720m"], ["360m"]) and "from" not in half
    w = _window(range="720m")
    assert (w["lo"], w["hi"], w["bad"]) == (NOW - timedelta(hours=12), NOW, False)
    assert 'aria-label="Later"' not in _page("/statistics/charts?range=720m&p=soc")
    assert _window(range="0m")["bad"] and _window(range="12x")["bad"]


def test_folding_stops_is_a_switch_in_the_address_that_every_other_link_keeps(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    _sql(f"INSERT INTO trips (vehicle_id, started_at, ended_at) VALUES (1, '{(datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()}', "
         f"'{(datetime.now(timezone.utc) - timedelta(hours=4)).isoformat()}')")
    plain = _page("/statistics/charts?range=24h&p=soc&e=")
    switch = re.search(r'href="([^"]+)"[^>]*role="switch" aria-checked="false"', plain)
    assert "fold=1" in switch.group(1) and "range=24h" in switch.group(1)
    page = _page("/" + html.unescape(switch.group(1)))
    assert 'role="switch" aria-checked="true"' in page
    links = re.findall(r'href="(statistics/charts\?[^"]+)"', page)
    off = [h for h in links if "fold=1" not in h]
    assert len(off) == 1 and re.search(r'href="([^"]+)"[^>]*role="switch"', page).group(1) == off[0]
    assert 'name="fold" value="1"' in page                     # the form keeps it too
    chart = _page("/api/stats-chart?range=24h&p=soc&e=&fold=1&w=600")
    d = json.loads(re.search(r'id="stats-chart-data">(.*?)</script>', chart, re.S).group(1))
    assert len(d["folds"]) == 2 and i18n.get_t("en")("charts_folded").split("{")[0] in chart


def test_the_longer_period_link_stops(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    path, seen = "/statistics/charts?range=24h&p=soc&e=", []
    while path and len(seen) < 10:
        page = _page(path)
        seen.append(path)
        link = re.search(r'href="([^"]+)"[^>]*aria-label="Longer period"', page)
        path = "/" + link.group(1) if link else None
    assert 1 < len(seen) < 10


@pytest.mark.parametrize("lang", LANGS)
def test_the_tab_and_its_chart_are_translated(tmp_path, monkeypatch, lang):
    _car(tmp_path, monkeypatch)
    monkeypatch.setattr(main.db_reader, "get_language", lambda: lang)
    t = i18n.get_t(lang)
    page = _page("/statistics/charts?range=24h&p=soc&e=cable")
    chart = _page("/api/stats-chart?range=24h&p=soc&e=cable&w=600")
    assert t("stats_tab_charts") in page and t("charts_coverage").split("{")[0] in chart
    for text in (page, chart):
        assert not re.findall(r"\bcharts_[a-z_]+", re.sub(r"<script.*?</script>", "", text, flags=re.S))


def test_the_chart_is_drawn_from_the_cars_readings(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    chart = _page("/api/stats-chart?range=24h&p=soc&w=600")
    data = re.search(r'<script type="application/json" id="stats-chart-data">(.*?)</script>', chart, re.S)
    d = json.loads(data.group(1))
    assert [l["key"] for l in d["lines"]] == ["soc"] and 60.0 in d["lines"][0]["data"]
    assert len(d["times"]) == 600


def test_without_the_cars_clock_the_cover_says_what_it_cannot_tell(tmp_path, monkeypatch):
    """A repeated frame is told by the car's clock on it: without one, the cover of fresh readings says so."""
    _car(tmp_path, monkeypatch)
    said = i18n.get_t("en")("charts_coverage_no_clock")
    assert said not in _page("/api/stats-chart?range=24h&p=soc&w=600")
    _sql("UPDATE positions SET frame_ts = NULL")
    assert said in _page("/api/stats-chart?range=24h&p=soc&w=600")


def test_nothing_picked_says_how_to_pick(tmp_path, monkeypatch):
    """Also an address naming only what Mate does not know: its links would name nothing."""
    _car(tmp_path, monkeypatch)
    for q in ("p=&e=", "p=xyz&e="):
        assert i18n.get_t("en")("charts_pick") in _page(f"/api/stats-chart?range=24h&{q}&w=600"), q


def test_a_car_without_readings_is_told_so(tmp_path, monkeypatch):
    _install(tmp_path, monkeypatch, [])
    assert i18n.get_t("en")("charts_no_readings_yet") in _page("/api/stats-chart?w=600")


def test_a_car_whose_rows_retention_removed_keeps_its_stops(tmp_path, monkeypatch):
    """A car last heard two days ago, with retention of a day: its rows go, its trips stay, and so do the
    stops between them, also in a view of nothing but its SOC, whose readings went with the rows."""
    _install(tmp_path, monkeypatch, [])
    now = datetime.now(timezone.utc)
    _sql("INSERT OR REPLACE INTO settings (key, value) VALUES ('setup_complete', '1')")
    _sql(f"UPDATE vehicles SET created_at = '{(now - timedelta(days=5)):%Y-%m-%d %H:%M:%S}'")
    rows = [now - timedelta(days=2, minutes=10 * i) for i in range(288)]
    _sql("INSERT INTO positions (vehicle_id, recorded_at, frame_ts, soc) VALUES "
         + ", ".join(f"(1, '{t.isoformat()}', {int(t.timestamp() * 1000)}, 60)" for t in rows))
    for d in (3, 2):
        _sql(f"INSERT INTO trips (vehicle_id, started_at, ended_at) VALUES (1, '{(now - timedelta(days=d, hours=5)).isoformat()}', "
             f"'{(now - timedelta(days=d, hours=4)).isoformat()}')")

    def stops(e):
        """Where the folded stops begin and end, but for the last end: the period's, now."""
        chart = _page(f"/api/stats-chart?range=7d&p=soc&e={e}&fold=1&w=600")
        assert i18n.get_t("en")("charts_no_readings_yet") not in chart
        folds = json.loads(re.search(r'id="stats-chart-data">(.*?)</script>', chart, re.S).group(1))["folds"]
        return [x for f in folds for x in (f["from"], f["to"])][:-1]
    kept = stops("unlocked")
    assert D.Database(main.db_reader.DB_PATH).prune_positions(1) == 288
    _sql("INSERT OR REPLACE INTO settings (key, value) VALUES ('positions_retention_days', '1')")
    assert stops("unlocked") == stops("") == kept and len(kept) == 5


def test_an_address_is_one_instant_also_when_the_clock_goes_back(tmp_path, monkeypatch):
    """25.10.2026 in Warsaw the clock goes back from 03:00 to 02:00, so 02:00–03:00 comes twice. Earlier from
    03:00–04:00 is the hour before it, the second 02:00–03:00: its address says which."""
    _car(tmp_path, monkeypatch)
    _sql("UPDATE settings SET value = 'Europe/Warsaw' WHERE key = 'timezone'")
    _sql("INSERT INTO positions (vehicle_id, recorded_at, soc) VALUES (1, '2026-10-20T12:00:00+00:00', 60)")
    page = _page("/statistics/charts?from=2026-10-25T03:00&to=2026-10-25T04:00&p=soc&e=")
    earlier = re.search(r'href="statistics/charts\?([^"]+)"[^>]*aria-label="Earlier"', page).group(1)
    chart = _page("/api/stats-chart?" + earlier + "&w=600")
    d = json.loads(re.search(r'id="stats-chart-data">(.*?)</script>', chart, re.S).group(1))
    assert d["span"] == 3600 and d["times"][0] == datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc).timestamp() * 1000


def test_the_demo_has_the_tab(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "_IS_DEMO", True)
    assert 'href="statistics/charts"' in _page("/statistics")
    assert _chips(_page("/statistics/charts"))


def _follow(path, label):
    """The address the page's link named `label` leads to, and its query."""
    link = re.search(rf'href="([^"]+)"[^>]*aria-label="{label}"', _page(path)).group(1)
    return "/" + link, parse_qs(urlsplit(link).query)


@pytest.mark.parametrize("minutes", [1, 7])
def test_earlier_and_back_again_ends_now_however_long_the_pages_were_open(tmp_path, monkeypatch, minutes):
    """◀ from the last 12 hours and ▶ on the page it opens, a minute or seven later, is the last 12 hours again,
    not the 12 hours that ended when ◀ was pressed; so is ◀ ◀ ▶ ▶, and a change of what is drawn between."""
    _car(tmp_path, monkeypatch)
    at = [datetime.now(timezone.utc).replace(second=0, microsecond=0)]
    monkeypatch.setattr(main, "_charts_now", lambda _at, tz: at[0].astimezone(tz))
    once, q1 = _follow("/statistics/charts?range=720m&p=soc", "Earlier")
    twice, q2 = _follow(once, "Earlier")
    assert "range" not in q1 and (q1["back"], q2["back"]) == (["1"], ["2"])
    at[0] += timedelta(minutes=minutes)
    other = once.replace("p=soc", "p=soc,range")              # another parameter added on the way
    assert _follow(other, "Later")[1]["range"] == ["720m"] and "from" not in _follow(once, "Later")[1]
    middle, q = _follow(twice, "Later")
    assert q["back"] == ["1"] and q["from"] == q1["from"]
    assert _follow(middle, "Later")[1]["range"] == ["720m"]
    # A period typed in, as far back, steps as it did: nothing says it came from one ending now.
    typed = "/statistics/charts?" + urlsplit(once).query.replace("&back=1", "")
    assert "range" not in _follow(typed, "Later")[1]


def test_a_set_end_stays_set_and_an_empty_one_goes_on_with_the_time(tmp_path, monkeypatch):
    """10:00–12:00 set at noon: Fold stops, opened seven minutes later, still ends at 12:00; from 10:00 with no
    end, or one still to come, reaches 12:07."""
    _car(tmp_path, monkeypatch)
    noon = datetime.now(main.db_reader._local_tz()).replace(hour=12, minute=0, second=0, microsecond=0)
    at = [noon]
    monkeypatch.setattr(main, "_charts_now", lambda _at, tz: at[0].astimezone(tz))
    ten = noon.replace(hour=10)
    ends = {}
    for to in (f"{noon:%Y-%m-%dT%H:%M}", "", f"{noon + timedelta(days=1):%Y-%m-%dT%H:%M}"):
        page = _page(f"/statistics/charts?from={ten:%Y-%m-%dT%H:%M}&to={to}&p=soc")
        q = parse_qs(urlsplit(re.search(r'href="([^"]+)" role="switch"', page).group(1)).query)
        at[0] = noon + timedelta(minutes=7)
        ends[to] = main._charts_window({k: v[0] for k, v in q.items()}, at[0], main.db_reader._local_tz())["hi"]
        at[0] = noon
    assert list(ends.values()) == [noon, noon + timedelta(minutes=7), noon + timedelta(minutes=7)]


def test_a_start_long_ago_opens_the_last_90_days(tmp_path, monkeypatch):
    _car(tmp_path, monkeypatch)
    assert "could not be read" not in _page("/statistics/charts?from=1000-01-01T00:00&p=soc")
    assert _follow("/statistics/charts?from=1000-01-01T00:00&p=soc", "Shorter period")[1]["range"] == ["64800m"]


@pytest.mark.parametrize("path, known_s", [("range=24h", 24 * 3600 + 25), ("range=1m", 2 * 86400)],
                         ids=["the history a little longer than the period", "a period of a minute"])
def test_the_way_back_is_there_when_the_earlier_period_ends_within_a_minute_of_now(tmp_path, monkeypatch, path, known_s):
    """◀ at the start of the history, or from a period of a minute, opens one that ends a minute before now: ▶
    there leads back to the period ending now all the same."""
    _car(tmp_path, monkeypatch)
    # 40 s into a minute: the earlier period's end, on the minute in the address, is then a minute before now.
    now = datetime.now(timezone.utc).replace(second=40, microsecond=0)
    real = main._charts_now
    monkeypatch.setattr(main, "_charts_now", lambda _at, tz: real(now, tz))
    monkeypatch.setattr(main.db_reader, "chart_known_since", lambda vid: (now - timedelta(seconds=known_s),) * 2)
    earlier, q = _follow(f"/statistics/charts?{path}&p=soc", "Earlier")
    assert q["back"] == ["1"]
    assert _follow(earlier, "Later")[1]["range"] == [path.split("=")[1]]


def test_a_period_from_a_set_start_to_now_reaches_now_again_after_earlier_and_later(tmp_path, monkeypatch):
    """From midnight with the end left empty, at noon: ◀, and ▶ seven minutes later, is from midnight again with
    no end, so it reaches 12:07 and goes on with the day."""
    _car(tmp_path, monkeypatch)
    noon = datetime.now(main.db_reader._local_tz()).replace(hour=12, minute=0, second=0, microsecond=0)
    at = [noon]
    monkeypatch.setattr(main, "_charts_now", lambda _at, tz: at[0].astimezone(tz))
    midnight = noon.replace(hour=0)
    earlier, q = _follow(f"/statistics/charts?from={midnight:%Y-%m-%dT%H:%M}&p=soc", "Earlier")
    assert q["back"] == ["1"] and "to" in q
    at[0] += timedelta(minutes=7)
    q = _follow(earlier.replace("p=soc", "p=soc,range"), "Later")[1]
    assert "to" not in q and "range" not in q and "back" not in q
    w = main._charts_window({"from": q["from"][0]}, at[0], main.db_reader._local_tz())
    assert (w["lo"], w["hi"]) == (midnight, noon + timedelta(minutes=7))
    # Two steps back keep the start to return to.
    twice, q2 = _follow(earlier, "Earlier")
    back_once = _follow(twice, "Later")[1]
    assert (q2["back"], back_once["back"]) == (["2"], ["1"]) and back_once["since"] == q2["since"]
