"""The Charts tab of Statistics in a real browser: what is drawn, and every change of it a new address.

The car's state is a strip on top, each quantity a band with one scale for its lines (four tyres share
one), each event a strip at the bottom. Add, ✕ and the period's arrows are links, so Back returns to the
chart before, and the tab entered bare opens on the last choice made in this browser. A phone has no
mouse to draw a selection with and no room to scroll sideways.
"""
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi", reason="web.main needs fastapi")
from events_fixture import Car, event_row, serve, web

NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)


def _open(tmp_path, monkeypatch, p, path, width=1000, since_days=None, charges_days_ago=(), readings=576, zone="Europe/Warsaw"):
    """Two days of readings every 5 minutes, with three hours missing and a charge on the cable; `since_days`: the
    car added that long ago; `charges_days_ago`: a half-hour charge that many days ago, each; `readings`: how many."""
    import main
    car = Car(tmp_path)
    rows = []
    for i in range(readings):
        t = NOW - timedelta(minutes=5 * i)
        if timedelta(hours=20) < NOW - t < timedelta(hours=23):
            continue
        rows.append((t.isoformat(), int(t.timestamp() * 1000), 50 + i / 20, 2.4 + i / 5000, 2.5, 2.45, 2.5, 8.0, 3.0, 12600 - i / 10,
                     int(timedelta(hours=30) < NOW - t < timedelta(hours=32))))
    car.db._conn.executemany(
        "INSERT INTO positions (vehicle_id, recorded_at, frame_ts, soc, tire_fl_bar, tire_fr_bar, tire_rl_bar,"
        " tire_rr_bar, battery_min_temp, outside_temp, odometer_km, charging, speed_kmh) VALUES (1,?,?,?,?,?,?,?,?,?,?,?,0)", rows)
    car.db._conn.execute("INSERT INTO charges (vehicle_id, started_at, ended_at, charge_type) VALUES (1, ?, ?, 'AC')",
                         ((NOW - timedelta(hours=32)).isoformat(), (NOW - timedelta(hours=30)).isoformat()))
    car.db._conn.commit()
    car.db.set_setting("poll_parked", "300")        # a row every 5 minutes is then no gap
    for days in charges_days_ago:
        car.db._conn.execute("INSERT INTO charges (vehicle_id, started_at, ended_at, charge_type) VALUES (1, ?, ?, 'AC')",
                             ((NOW - timedelta(days=days)).isoformat(), (NOW - timedelta(days=days, minutes=-30)).isoformat()))
    if since_days:
        car.db._conn.execute("UPDATE vehicles SET created_at = ?", ((NOW - timedelta(days=since_days)).isoformat(),))
        car.db._conn.commit()
    event_row(car, "cable", NOW - timedelta(hours=33))
    event_row(car, "cable", NOW - timedelta(hours=29), state=0)
    import db_reader
    monkeypatch.setattr(db_reader, "_lang_memo", [None])
    client = web(car, monkeypatch, zone=zone)
    monkeypatch.setattr(main.command_client, "get_fresh_signals", lambda: None)
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": width, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/api/car-picture*", lambda r: r.abort())
    page.route("**/*", serve(client))
    _go(page, lambda: page.goto(f"http://mate.test{path}"))
    return browser, page, errors


def _go(page, act):
    """Does `act`, then waits for the new page's chart (or its sentence where there is nothing to draw)."""
    act()
    page.wait_for_load_state()
    page.wait_for_function("(p => !document.querySelector('#stats-chart [data-loading]') && (!p || p._c || p.style.display === 'none'))"
                           "(document.getElementById('stats-chart-plot'))")


def _drawn(page):
    """The chart's lines by name, its height, and the address's choice."""
    return page.evaluate("""() => { const w = document.getElementById('stats-chart-plot')._c.w;
        return { lines: w.config.series.map(s => s.name).filter(n => !n.startsWith('_') && !n.endsWith('__dash')),
                 height: w.config.chart.height,
                 p: new URLSearchParams(location.search).get('p'), e: new URLSearchParams(location.search).get('e') }; }""")


STATES = ["Parked", "Charging AC", "No readings"]


def test_add_remove_move_back_and_reload(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=7d&p=soc,tyre_fl,tyre_fr&e=cable")
        first = _drawn(page)
        assert first["lines"] == STATES + ["SOC", "Front left", "Front right", "Cable connected"]
        assert first["height"] == 36 + 25 * (1 + 5 + 5 + 2)       # state, percent, pressure, one event strip with its name

        # A third tyre joins the pressure band: no band more.
        page.get_by_text("+ Add").click()
        _go(page, lambda: page.get_by_role("link", name="Rear left").click())
        added = _drawn(page)
        assert added["p"] == "soc,tyre_fl,tyre_fr,tyre_rl" and "Rear left" in added["lines"]
        assert added["height"] == first["height"]

        # A temperature is a band of its own.
        page.get_by_text("+ Add").click()
        _go(page, lambda: page.get_by_role("link", name="Battery temp").click())
        assert _drawn(page)["height"] == first["height"] + 125

        _go(page, lambda: page.get_by_role("link", name="Remove Front left").click())
        removed = _drawn(page)
        assert "Front left" not in removed["lines"] and removed["p"] == "soc,battery_temp,tyre_fr,tyre_rl"

        # Entered bare, the tab opens on the last choice made here.
        _go(page, lambda: page.goto("http://mate.test/statistics/charts"))
        assert _drawn(page)["p"] == removed["p"] and "range=7d" in page.url

        # Nothing earlier than the car's first row, two days ago; the day before, the choice still in the address.
        assert page.get_by_role("link", name="Earlier").count() == 0
        _go(page, lambda: page.get_by_role("link", name="24 hours").click())
        _go(page, lambda: page.get_by_role("link", name="Earlier").click())
        assert "from=" in page.url and f"p={removed['p'].replace(',', '%2C')}" in page.url.replace(",", "%2C")
        _go(page, page.go_back)
        assert "range=24h" in page.url and _drawn(page)["p"] == removed["p"]
        assert errors == []
        browser.close()


@pytest.mark.parametrize("width", [390, 1000])
def test_a_scales_numbers_are_whole_and_no_two_labels_of_the_axis_are_the_same(tmp_path, monkeypatch, width):
    """An odometer's five digits are printed in full, no speed is under zero, and three days' labels, less than a
    day apart, have the time."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=3d&p=odometer,speed", width=width)
        scale, axis = (page.eval_on_selector_all(f"#stats-chart-plot .apexcharts-{a}axis-label tspan",
                                                 "els => els.map(e => e.textContent.trim()).filter(Boolean)") for a in "yx")
        assert any(len(n) == 5 and n.isdigit() for n in scale) and not any("." in n or "…" in n for n in scale), scale
        assert "km/h" in scale and not any(n.startswith("-") for n in scale), scale       # a car standing: from 0 up
        assert len(axis) > 1 and len(set(axis)) == len(axis), axis
        assert errors == []
        browser.close()


@pytest.mark.parametrize("path, has", [
    ("range=90d&p=soc&e=cable&fold=1", ":"),               # two days of readings in 90
    ("range=30d&p=soc&e=cable&fold=1&few", ":"),           # four half-hour charges a week apart, and an hour of readings
    ("from=2026-10-25T00:00%2B02:00&to=2026-10-25T06:00%2B01:00&p=soc", "GMT+2"),   # the hour that comes twice
    ("from=2026-04-05T00:00%2B11:00&to=2026-04-05T02:00%2B10:30&p=soc&zone=Australia/Lord_Howe", "01:30 GMT+10:30"),
], ids=["90 days", "a month", "the clock going back", "the clock going back half an hour"])
def test_no_two_labels_of_the_axis_are_the_same_whatever_stops_fold(tmp_path, monkeypatch, path, has):
    """Folded stops bring the axis's marks hours apart in a month or three: the labels have the time then. In
    the hour the clock goes back to, the offset from UTC tells 02:00 from 02:00, and 01:30 from 01:30 where it goes back half an hour."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, f"/statistics/charts?{path}", since_days=400,
                                      charges_days_ago=(7, 14, 21, 28), readings=12 if "few" in path else 576,
                                      zone=path.partition("&zone=")[2] or "Europe/Warsaw")
        axis = [t for t in page.locator("#stats-chart .apexcharts-xaxis-label tspan").all_text_contents() if t]
        assert len(axis) > 2 and len(set(axis)) == len(axis) and any(has in t for t in axis), axis
        browser.close()
    assert errors == []


def test_a_strip_with_nothing_in_the_period_keeps_its_row(tmp_path, monkeypatch):
    """The cable was in 33 to 29 hours ago: the last 24 hours are as tall as the three days with it."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=3d&p=soc&e=cable")
        with_it = _drawn(page)
        _go(page, lambda: page.goto("http://mate.test/statistics/charts?range=24h&p=soc&e=cable"))
        without = _drawn(page)
        assert "Cable connected" in without["lines"] and without["height"] == with_it["height"], (with_it, without)
        browser.close()
    assert errors == []


def test_back_returns_to_the_first_view_and_an_address_is_never_overridden(tmp_path, monkeypatch):
    """Entered bare with no choice made yet, the tab is its first view; Back from another period returns to
    it. A choice made here does not override the period an address names, and an address naming only a
    period is the choice the tab entered bare opens on next."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts")
        assert "range=7d" in page.url and _drawn(page)["p"]
        _go(page, lambda: page.get_by_role("link", name="24 hours").click())
        _go(page, page.go_back)
        assert "range=7d" in page.url
        _go(page, lambda: page.goto("http://mate.test/statistics/charts?range=3d"))
        assert page.evaluate("location.search") == "?range=3d"
        _go(page, lambda: page.goto("http://mate.test/statistics/charts"))
        assert "range=3d" in page.url and _drawn(page)["p"]
        assert errors == []
        browser.close()


def test_a_choice_without_readings_now_stays_chosen_and_so_does_none(tmp_path, monkeypatch):
    """A quantity the car has no readings of now (retention took them) stays chosen through another period,
    Show and the tab entered bare, and can be removed; a choice of nothing stays one too."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=7d&p=soc,range&e=")
        assert _drawn(page)["lines"] == STATES + ["SOC"] and page.get_by_role("link", name="Remove Range").count() == 1
        _go(page, lambda: page.get_by_role("link", name="3 days").click())
        assert _drawn(page)["p"] == "soc,range"
        page.locator("summary").first.click()
        _go(page, lambda: page.get_by_role("button", name="Show").click())
        assert "from=" in page.url and _drawn(page)["p"] == "soc,range"
        _go(page, lambda: page.goto("http://mate.test/statistics/charts"))
        assert _drawn(page)["p"] == "soc,range"

        pick = "Pick what to draw"
        _go(page, lambda: page.goto("http://mate.test/statistics/charts?range=7d&p=&e="))
        assert page.get_by_text(pick).count() == 1
        _go(page, lambda: page.get_by_role("link", name="3 days").click())
        assert "range=3d&p=&e=" in page.url and page.get_by_text(pick).count() == 1
        _go(page, lambda: page.goto("http://mate.test/statistics/charts"))
        assert "range=3d&p=&e=" in page.url and page.get_by_text(pick).count() == 1
        assert errors == []
        browser.close()


def test_show_keeps_the_instant_of_a_field_left_as_it_was(tmp_path, monkeypatch):
    """25.10.2026 02:00–03:00 +01:00 is the second such hour in Warsaw. The date-and-time field has no offset
    from UTC, so Show with both fields as they were must not make it the first; a field edited is as typed."""
    pw = pytest.importorskip("playwright.sync_api")
    from urllib.parse import parse_qs, urlsplit
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p,
                                      "/statistics/charts?from=2026-10-25T02:00%2B01:00&to=2026-10-25T03:00%2B01:00&p=soc&e=")

        def show(edit=None):
            page.locator("summary", has_text=" – ").first.click()
            if edit:
                page.fill("input[name=to]", edit)
            _go(page, lambda: page.get_by_role("button", name="Show").click())
            q = parse_qs(urlsplit(page.url).query)
            return q["from"][0], q["to"][0]
        assert show() == ("2026-10-25T02:00+01:00", "2026-10-25T03:00+01:00")
        assert show("2026-10-25T04:00") == ("2026-10-25T02:00+01:00", "2026-10-25T04:00")
        assert errors == []
        browser.close()


def test_a_period_with_its_end_cleared_in_the_form_reaches_now_again_after_earlier_and_later(tmp_path, monkeypatch):
    """At noon, from midnight with the end field cleared, then Show: ◀, and ▶ seven minutes later, is from
    midnight to 12:07."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=24h&p=soc&e=")
        import main
        noon = NOW.astimezone(main.db_reader._local_tz()).replace(hour=12, minute=0)
        at = [noon]
        monkeypatch.setattr(main, "_charts_now", lambda _at, tz: at[0].astimezone(tz))
        _go(page, lambda: page.reload())
        page.locator("summary", has_text=" – ").first.click()
        page.fill("input[name=from]", f"{noon:%Y-%m-%d}T00:00")
        page.fill("input[name=to]", "")
        _go(page, lambda: page.get_by_role("button", name="Show").click())
        at[0] += timedelta(minutes=7)
        _go(page, lambda: page.get_by_role("link", name="Earlier").click())
        _go(page, lambda: page.get_by_role("link", name="Later").click())
        period = [page.input_value(f"input[name={name}]")[-5:] for name in ("from", "to")]
        assert period == ["00:00", "12:07"], (period, page.url)
        assert errors == []
        browser.close()


def test_a_period_wholly_between_two_readings_draws_the_dashed_line(tmp_path, monkeypatch):
    """An hour in the three without rows: no reading in it, the SOC carried across it all the same."""
    pw = pytest.importorskip("playwright.sync_api")
    from zoneinfo import ZoneInfo
    warsaw = ZoneInfo("Europe/Warsaw")
    lo, hi = ((NOW - timedelta(hours=h)).astimezone(warsaw).strftime("%Y-%m-%dT%H:%M") for h in (22, 21))
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, f"/statistics/charts?from={lo}&to={hi}&p=soc&e=")
        assert "SOC" in _drawn(page)["lines"]
        assert errors == []
        browser.close()


def test_the_hover_box_says_when_and_what_the_car_was_doing(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=7d&p=soc&e=cable")
        box = page.locator("#stats-chart-plot").bounding_box()
        page.mouse.move(box["x"] + box["width"] * 0.85, box["y"] + box["height"] / 2)   # the last two days of 7
        tip = page.locator("#stats-chart-plot .apexcharts-tooltip")
        tip.filter(has_text="SOC").wait_for()
        text = tip.inner_text()
        assert "Parked" in text and "%" in text and any(d in text for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
        assert " AM" not in text and " PM" not in text           # Mate's 24-hour clock
        assert errors == []
        browser.close()


def test_a_phone_does_not_scroll_sideways(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p,
                                      "/statistics/charts?range=7d&p=soc,tyre_fl,tyre_fr,tyre_rl,tyre_rr,battery_temp&e=cable",
                                      width=390)
        page.get_by_text("+ Add").click()
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert errors == []
        browser.close()


def test_a_charge_tints_its_stretch_of_the_axis_also_on_a_phone(tmp_path, monkeypatch):
    """The charge 32–30 hours ago on a three-day axis, then with the window narrowed to a phone's."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=3d&p=soc&e=")
        tint = """() => { const w = document.getElementById('stats-chart-plot')._c.w.globals.gridWidth;
            return [w, [...document.querySelectorAll('#stats-chart-plot .apexcharts-annotation-rect')]
                .map(r => [+r.getAttribute('x') / w, +r.getAttribute('width') / w])]; }"""
        wide, shade = page.evaluate(tint)
        assert shade == [pytest.approx([40 / 72, 2 / 72], abs=0.01)]
        page.set_viewport_size({"width": 390, "height": 900})
        page.wait_for_function(f"() => {{ const [w, s] = ({tint})(); return w < {wide} / 2 && s.length; }}")
        assert page.evaluate(tint)[1] == [pytest.approx([40 / 72, 2 / 72], abs=0.01)]
        assert errors == []
        browser.close()


def test_a_folded_stop_says_when_and_how_long_it_was(tmp_path, monkeypatch):
    """The charge 32–30 hours ago is the only busy time: the stops either side of it fold, and the hover box
    over one gives its start, end and length."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(tmp_path, monkeypatch, p, "/statistics/charts?range=3d&p=soc&e=&fold=1")
        folds = page.evaluate("JSON.parse(document.getElementById('stats-chart-data').textContent).folds")
        assert len(folds) == 2
        # The charge tints the bands behind it, and each folded stop has its rule across them.
        drawn = page.evaluate("""() => ['rect', 'line'].map(t =>
            document.querySelectorAll('#stats-chart-plot .apexcharts-xaxis-annotations ' + t).length)""")
        assert drawn == [1, 2]
        # The middle place of the stop since the charge, where the chart puts it.
        x = page.evaluate("""() => { const D = JSON.parse(document.getElementById('stats-chart-data').textContent);
            const g = document.getElementById('stats-chart-plot')._c.w.globals, last = D.folds.length - 1;
            const places = D.fold_of.map((f, i) => f === last ? i : -1).filter(i => i >= 0);
            const i = places[Math.floor(places.length / 2)];
            return g.translateX + i * g.gridWidth / (D.times.length - 1); }""")
        box = page.locator("#stats-chart-plot").bounding_box()
        page.mouse.move(box["x"] + x, box["y"] + box["height"] / 2)
        tip = page.locator("#stats-chart-plot .apexcharts-tooltip")
        tip.filter(has_text=folds[-1]["d"]).wait_for()
        assert " – " in tip.inner_text()
        assert errors == []
        browser.close()

