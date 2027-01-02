"""A form the server refuses says WHY, in the form — run in a real browser.

#501 (@matttiaromano, 27/11): moving the end of a recovered charge from 03:00 AM to 03:01 PM widened
it, and 5.4.0 refuses that on purpose. The server answered 400 with the reason, «The times must stay
inside the span the charge has now.», and the page showed «This part did not load. (400) Retry»
instead: htmx swaps nothing on a 4xx, so every refusal the routes write as a red line for the form's
own message slot (thirty of them) never reached it, and since #240 the generic strip took its place
— with a Retry that only sends the same refused values again.

A 400 that carries HTML is the server's answer for that slot: it goes there, and no strip. It stays
a failure for the form, so a form that reloads the page on success does not reload on it.

The typed-in charge's own form (#188) and the forms of Charge Prices and Maintenance answer their refusals the same way:
what was typed stays on the page, and what was saved stays saved.

A command that failed is answered with a 200 that carries the reason, so the page reads the answer itself: the
charge limit it shows stays as it was, and after a success it is the one that was sent.

It needs fastapi, uvicorn, playwright and a Chromium, none of them in CI's minimal env, so it
skips there and guards the laptop it runs on.
"""
import json
import os
import pathlib
import socket
import sqlite3
import subprocess
import sys
import time
import types
import urllib.error
import urllib.request

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("uvicorn", reason="the page has to be SERVED, not rendered in-process")
sync_api = pytest.importorskip(
    "playwright.sync_api",
    reason="needs playwright + `playwright install chromium`",
)

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECOVERED, TYPED = 1, 2


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _seed(db_path: pathlib.Path) -> None:
    """A T03 with one recovered charge (22:00 → 03:00, as on #501) and one typed in by hand."""
    import schema  # poller/ is on sys.path via tests/conftest.py

    conn = sqlite3.connect(db_path)
    try:
        schema.ensure_schema(conn)
        conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1, 'LVIN0000000000001', 'T03')")
        conn.execute(
            "INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh,"
            " duration_min, charge_type, location_type, reconstructed) VALUES (?, 1, '2026-11-20T22:00:00+00:00',"
            " '2026-11-21T03:00:00+00:00', 41, 76, 12.6, 300.0, 'AC', 'HOME', 1)", (RECOVERED,))
        conn.execute(
            "INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh,"
            " duration_min, charge_type, location_type, manual_entry) VALUES (?, 1, '2026-11-10T08:00:00+00:00',"
            " '2026-11-10T10:00:00+00:00', 30, 60, 10.0, 120.0, 'AC', 'HOME', 1)", (TYPED,))
        for key, value in (("setup_complete", "1"), ("language", "en"), ("timezone", "UTC")):
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
        conn.commit()
    finally:
        conn.close()


@pytest.fixture(scope="module")
def mate(tmp_path_factory):
    """A real Mate, serving a database of our own, on a port of its own."""
    data = tmp_path_factory.mktemp("mate-refusal")
    db = data / "leapmotor_mate.db"
    _seed(db)

    port = _free_port()
    env = {**os.environ,
           "DB_PATH": str(db),
           "WEB_PORT": str(port),
           "PYTHONPATH": str(ROOT / "web"),
           "MATE_RESEARCH": "0"}
    for leak in ("MATE_AUTH_PASSWORD", "MATE_DEMO", "SUPERVISOR_TOKEN", "HASSIO_TOKEN",
                 "LEAPMOTOR_USER", "LEAPMOTOR_PASSWORD", "LEAPMOTOR_PIN"):
        env.pop(leak, None)

    log = data / "web.log"
    proc = subprocess.Popen([sys.executable, str(ROOT / "tests" / "no_internet.py"),
                             str(ROOT / "web" / "main.py")], env=env,
                            stdout=log.open("w"), stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 30
        while time.time() < deadline:
            if proc.poll() is not None:
                pytest.fail(f"the web process died before it served anything:\n{log.read_text()}")
            try:
                urllib.request.urlopen(url, timeout=1).read()
                break
            except urllib.error.HTTPError:
                break
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                time.sleep(0.2)
        else:
            pytest.fail(f"the web process never answered:\n{log.read_text()}")
        yield types.SimpleNamespace(url=url, db=db, log=log)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        chromium = pw.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = context.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.loads = 0
    pg.on("load", lambda: setattr(pg, "loads", pg.loads + 1))
    yield pg
    context.close()


def _open(page, mate, cid, button):
    page.goto(f"{mate.url}/charges?highlight={cid}", wait_until="networkidle")
    card = page.locator(f"#charge-card-{cid}")
    card.wait_for()
    if not card.evaluate("e => e.open"):
        card.locator("summary").click()
    card.get_by_text(button).first.click()
    return card


def _times(mate, cid):
    conn = sqlite3.connect(mate.db)
    try:
        return conn.execute("SELECT started_at, ended_at, energy_added_kwh FROM charges WHERE id=?", (cid,)).fetchone()
    finally:
        conn.close()


def test_a_widened_recovered_charge_says_why_it_was_refused(page, mate):
    before = _times(mate, RECOVERED)
    card = _open(page, mate, RECOVERED, "Correct the times")
    card.locator("input[name=end_time]").fill("15:01")          # 03:00 AM → 03:01 PM, as on #501
    loads = page.loads
    with page.expect_response(lambda r: r.url.endswith(f"/api/charges/{RECOVERED}/times")) as answer:
        card.locator("form[hx-post$='/times'] button[type=submit]").click()
    assert answer.value.status == 400
    msg = page.locator(f"#ctimes-msg-{RECOVERED}")
    msg.get_by_text("The times must stay inside the span the charge has now.").wait_for(timeout=5000)
    page.wait_for_timeout(1500)                                 # past the 900 ms a success would reload after
    assert page.locator(".lm-load-error").count() == 0
    assert page.loads == loads                                  # a refusal is not a save: no reload
    assert _times(mate, RECOVERED) == before
    assert page.errors == []


def test_a_typed_charge_refused_says_why(page, mate):
    before = _times(mate, TYPED)
    card = _open(page, mate, TYPED, "Edit")
    card.locator(f"#cedit-{TYPED} input[name=energy]").fill("0")
    loads = page.loads
    with page.expect_response(lambda r: r.url.endswith(f"/api/charges/{TYPED}/edit")) as answer:
        card.locator(f"#cedit-{TYPED} button[type=submit]").click()
    assert answer.value.status == 400
    page.locator(f"#cedit-msg-{TYPED}").get_by_text("Date and energy are required").wait_for(timeout=5000)
    page.wait_for_timeout(1500)
    assert page.locator(".lm-load-error").count() == 0
    assert page.loads == loads
    assert _times(mate, TYPED) == before
    assert page.errors == []


def _limit_shown(page):
    return page.locator("#cl-badge").text_content().strip(), page.evaluate("window._clLimit")


def test_a_charge_limit_that_was_not_set_is_not_shown_as_set(page, mate):
    page.route("**/api/charge-plan", lambda r: r.fulfill(json={"charge_limit_percent": 80}))
    page.goto(f"{mate.url}/charges", wait_until="networkidle")
    field, send = page.locator("#cl-input"), page.locator("form[hx-post='api/charge-limit'] button")
    assert _limit_shown(page) == ("80%", 80)

    field.fill("90")
    with page.expect_response("**/api/charge-limit") as answer:
        send.click()                                            # no account here, so the command fails
    assert answer.value.status == 200 and "✓" not in answer.value.text()
    page.wait_for_function("document.getElementById('cl-result').textContent.trim() !== ''")
    assert _limit_shown(page) == ("80%", 80)

    held = []
    page.route("**/api/charge-limit", held.append)
    with page.expect_request("**/api/charge-limit"):
        send.click()
    field.fill("70")                                            # typed while the command is out, never sent
    held[0].fulfill(content_type="text/html", body="<span>✓ Limit set to 90%</span>")
    page.wait_for_function("document.getElementById('cl-result').textContent.includes('90%')")
    page.wait_for_function("window._clLimit === 90", timeout=3000)
    assert _limit_shown(page) == ("90%", 90)
    assert page.errors == []


def _settings(mate, **values):
    """Write these settings, and return every stored one."""
    conn = sqlite3.connect(mate.db)
    try:
        conn.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", values.items())
        conn.commit()
        return dict(conn.execute("SELECT key, value FROM settings"))
    finally:
        conn.close()


NIGHT = {"start": "23:00", "end": "07:00", "days": [0, 1, 2, 3, 4, 5, 6],
         "prices": {"HOME": 0.15, "AC": None, "FAST": None, "HPC": None}}


def test_a_band_that_cannot_be_saved_as_shown_is_not_saved(page, mate):
    _settings(mate, cost_modes=json.dumps({"HOME": "tou"}), tou_bands=json.dumps([{**NIGHT, "days": []}]))
    page.goto(f"{mate.url}/costs", wait_until="networkidle")
    save = page.locator("#tou-form button[type=submit]")
    page.locator("#tou-section").get_by_text("Add band").click()
    band = page.locator(".band-block").nth(1)
    assert {d.get_attribute("data-on") for d in page.locator(".band-block").first.locator(".day-toggle").all()} == {"1"}
    band.locator(".band-start").fill("12:00")
    band.locator(".band-price[data-type=HOME]").fill("0.30245")
    asked = []
    page.on("request", lambda r: asked.append(r.url) if r.url.endswith("/api/costs/tou") else None)
    save.click()                                                # no end time: the browser points at the field
    assert band.locator(".band-end").evaluate("e => e === document.activeElement && !e.validity.valid")
    assert asked == []
    band.locator(".band-end").fill("14:00")
    for day in band.locator(".day-toggle").all():
        day.click()
    save.click()
    page.locator("#tou-feedback").get_by_text("choose at least one day for every band").wait_for(timeout=5000)
    assert band.locator(".band-start").input_value() == "12:00"
    assert json.loads(_settings(mate)["tou_bands"]) == [{**NIGHT, "days": []}]      # priced as every day, and shown so
    band.locator(".day-toggle").nth(5).click()
    save.click()
    page.locator("#tou-feedback").get_by_text("✓ Saved").wait_for(timeout=5000)
    noon = json.loads(_settings(mate)["tou_bands"])[1]
    assert (noon["start"], noon["end"], noon["days"], noon["prices"]["HOME"]) == ("12:00", "14:00", [5], 0.30245)
    assert page.errors == []


def test_an_emptied_base_price_is_gone_from_the_bands_too(page, mate):
    _settings(mate, cost_modes=json.dumps({"HOME": "tou"}), tou_bands=json.dumps([NIGHT]), price_home_kwh="0.31")
    page.goto(f"{mate.url}/costs", wait_until="networkidle")
    cell = page.locator(".band-price[data-type=HOME]")
    assert cell.get_attribute("placeholder") == "0.31"
    page.locator("#price-input-HOME").fill("")
    held = []
    page.route("**/api/settings/prices", held.append)
    with page.expect_request("**/api/settings/prices"):
        page.locator("#prices-form button[type=submit]").click()
    page.locator("#price-input-HOME").fill("0.7")               # typed after the save, not part of it
    held[0].continue_()
    page.locator("#prices-feedback").get_by_text("Saved").wait_for(timeout=5000)
    assert cell.get_attribute("placeholder") == ""
    assert "price_home_kwh" not in _settings(mate)
    assert page.errors == []


def test_a_type_on_bands_without_a_base_price_says_what_that_means(page, mate):
    _settings(mate, cost_modes=json.dumps({"HOME": "tou"}), tou_bands=json.dumps([NIGHT]), price_home_kwh="0.31")
    page.goto(f"{mate.url}/costs", wait_until="networkidle")
    note = page.locator("#no-base-note-HOME")
    save = page.locator("#prices-form button[type=submit]")
    for typed, shown in (("", True), ("0.31", False), ("0", True)):     # zero is not a price either
        before = note.is_visible()
        page.locator("#price-input-HOME").fill(typed)
        assert note.is_visible() == before, "what is not saved yet prices nothing"
        with page.expect_response("**/api/settings/prices"):
            save.click()
        note.wait_for(state="visible" if shown else "hidden", timeout=5000)
    page.reload(wait_until="networkidle")
    assert note.is_visible() and "stays without a cost" in note.inner_text()
    assert not page.locator("#no-base-note-AC").is_visible()            # a fixed price, no bands
    page.locator("select[name=cost_mode_HOME]").select_option("flat")
    note.wait_for(state="hidden", timeout=5000)
    assert page.errors == []


def _services(mate):
    conn = sqlite3.connect(mate.db)
    try:
        return conn.execute("SELECT id, service_type, done_date, done_odometer_km, cost FROM maintenance_logs"
                            " ORDER BY id").fetchall()
    finally:
        conn.close()


def test_a_refused_visit_keeps_everything_that_was_typed(page, mate):
    page.goto(f"{mate.url}/maintenance", wait_until="networkidle")
    page.locator("[aria-controls=visit-form]").click()
    form = page.locator("#visit-form")
    assert not form.locator(".form-error").is_visible()
    form.locator("input[name=date]").fill("2026-11-20")
    form.locator("input[name=km]").fill("15200")
    form.locator("input[name=note]").fill("first service")
    form.locator("input[name=cost]").fill("89zl")
    done = form.locator("input[name=service_type]").nth(1)
    done.check()
    form.locator("button").click()
    form.get_by_text("The cost must be a number").wait_for(timeout=5000)
    assert [form.locator(f"input[name={n}]").input_value() for n in ("date", "km", "note", "cost")] == [
        "2026-11-20", "15200", "first service", "89zl"]
    assert done.is_checked()
    assert _services(mate) == []
    assert page.locator(".lm-load-error").count() == 0
    form.locator("input[name=cost]").fill("89,50")
    form.locator("button").click()
    page.get_by_text("first service").wait_for(timeout=5000)        # the page is redrawn with the visit in it
    visit, item = _services(mate)
    assert visit[1:] == ("event_service", "2026-11-20", 15200, 89.5) and item[2:4] == ("2026-11-20", 15200)
    page.locator("#visit-form").wait_for(state="hidden", timeout=5000)
    assert page.locator("#maint-content").count() == 1
    assert page.errors == []


def test_one_service_is_refused_saved_and_deleted_from_its_own_card(page, mate):
    page.goto(f"{mate.url}/maintenance", wait_until="networkidle")
    before = _services(mate)
    card = page.locator("[id^=maint-log-]", has=page.locator("input[type=hidden][value=coolant_inspect]"))
    button = page.locator(f"[aria-controls={card.get_attribute('id')}]")
    button.click()
    card.locator("input[name=cost]").fill("-15")
    card.locator("input[name=note]").fill("topped up")
    card.get_by_text("Save").click()
    card.get_by_text("The cost must be a number").wait_for(timeout=5000)
    assert card.locator("input[name=note]").input_value() == "topped up" and _services(mate) == before
    card.locator("input[name=cost]").fill("15")
    card.get_by_text("Save").click()
    card.wait_for(state="hidden", timeout=5000)                 # the page is redrawn, every form closed
    assert [row[1] for row in _services(mate)[len(before):]] == ["coolant_inspect"]
    button = page.locator(f"[aria-controls={card.get_attribute('id')}]")    # its place in the list may be another
    button.click()
    card.locator("input[name=note]").fill("the next one")
    for answer, left in (("Escape", 1), ("Enter", 0)):          # asked first: the button stands beside Save
        card.get_by_title("Delete").click()
        page.get_by_text("Delete the last entry of this service?").wait_for(timeout=5000)
        page.keyboard.press(answer)
        page.wait_for_timeout(400)
        assert len(_services(mate)) == len(before) + left
        assert not left or card.locator("input[name=note]").input_value() == "the next one"
    card.wait_for(state="hidden", timeout=5000)
    assert _services(mate) == before
    assert page.errors == []
