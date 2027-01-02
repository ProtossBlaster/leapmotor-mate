"""The Commands page's own script, run in a real browser.

Every other test reads the HTML a TestClient returns. Most of what the Commands page does happens
after that, in its script: commands sent from a tile, the grid refetched under them, sliders that
move and snap. None of it is in the string, so this file serves a real Mate and drives the page.
Commands are caught at the network and answered here; nothing leaves for the car.

The steering heat slider, Off | 1 | 2, may show level I but never ask for it: the remote command
only switches the wheel off or on at II (test_steering_heat_shows_its_level.py has the signal and
the command). The tests move the thumb the way a finger does, one `input` per position crossed,
and the way a keyboard does, arrow keys, which also commit the change and send it.

A sunshade stopped part-way offers both of its commands, so the page cannot read the end of one
from the other's button appearing; it waits for the percent the command asked for.

It needs fastapi, uvicorn, playwright and a Chromium, none of them in CI's minimal env, so it
skips there and guards the laptop it runs on.
"""
import contextlib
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
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("uvicorn", reason="the page has to be SERVED, not rendered in-process")
sync_api = pytest.importorskip(
    "playwright.sync_api",
    reason="needs playwright + `playwright install chromium`",
)

ROOT = pathlib.Path(__file__).resolve().parent.parent
VIN = "LVIN0000000000001"
VIN_B = "LVIN0000000000002"          # the account's other car
MIRROR = 'form[hx-post="api/command/mirror_heat_on"] button'
SLIDER = 'input[hx-post="api/command/steering_heat_on"]'
ACCEPTED = '<span data-warn="1" data-accepted="1">Cloud accepted; vehicle unconfirmed</span>'
DONE = '<span data-ok="1" style="color:#22c55e">✓ Completed</span>'      # what run_command answers on success
REFUSED = '<span data-warn="1" style="color:#fbbf24">⏳ Not sent — retry in 4s</span>'


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _seed(db_path: pathlib.Path) -> None:
    """Two set-up B10s, parked, with a position — enough for the Commands page to draw their comfort tiles."""
    import schema  # poller/ is on sys.path via tests/conftest.py

    conn = sqlite3.connect(db_path)
    try:
        schema.ensure_schema(conn)
        for vid, vin in ((1, VIN), (2, VIN_B)):
            conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (?, ?, 'B10')", (vid, vin))
            conn.execute(
                "INSERT INTO positions (vehicle_id, recorded_at, latitude, longitude, soc, "
                "odometer_km, range_km, gear, speed_kmh, charging) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (vid, datetime.now(timezone.utc).isoformat(), 45.4642, 9.1900, 62.0, 12345.0, 280.0, "P", 0.0),
            )
        conn.execute("INSERT INTO settings (key, value) VALUES ('setup_complete', '1')")
        conn.commit()
    finally:
        conn.close()


@pytest.fixture(scope="module")
def mate(tmp_path_factory):
    """A real Mate, serving a database of our own, on a port of its own."""
    data = tmp_path_factory.mktemp("mate-steering")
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


def _setting(db, key, value):
    conn = sqlite3.connect(db)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()


def _report(db, raw, vin=VIN):
    """The poller's side: write what the car reports on 1816, as it does after every poll."""
    _setting(db, f"comfort_state_{vin.lower()}", json.dumps({"steering_heat": raw}))


@pytest.fixture
def choose_car(mate):
    """Pick the car the whole interface follows, as the picker in another tab does; back to the first after."""
    yield lambda vin: _setting(mate.db, "active_vehicle_vin", vin)
    _setting(mate.db, "active_vehicle_vin", VIN)


@pytest.fixture(scope="module")
def browser():
    """One Chromium for the file: each page opens in a context of its own, so no test sees another's."""
    with sync_api.sync_playwright() as pw:
        chromium = pw.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def commands(mate, browser):
    """Open the Commands page with the wheel reporting `raw` on 1816. Returns (page, sent commands)."""
    # Explicit synthetic owner snapshots satisfy the independent client's rights gate.
    # All command requests remain intercepted below; no cloud calls are made.
    from cloud_access_fixture import ABILITIES
    from ui_command_access import account_hash, snapshot_key
    # This is an invented account name, not a secret. Keep it plaintext so the
    # subprocess can read it: the parent test runner uses a DIFFERENT secret.key.
    user = 'synthetic-layout-account'
    _setting(mate.db, 'leapmotor_user', user)
    for vin in (VIN, VIN_B):
        _setting(mate.db, snapshot_key(vin), json.dumps({
            'account': account_hash(user), 'at': time.time(), 'shared': False,
            'vehicle': {'vin': vin, 'carType': 'B10', 'abilities': ABILITIES}}))
    pages = []

    def open_with(raw, fake_clock=False, answer=DONE):
        _report(mate.db, raw)
        page = browser.new_page()
        pages.append(page)
        if fake_clock:
            page.clock.install()
        errors, sent, held = [], [], []

        def command(route):
            sent.append(route.request.url.rsplit("/", 1)[1])
            if page.hold:                 # the cloud is still working on it
                held.append(route)
            else:
                route.fulfill(status=200, content_type="text/html", body=answer)
        page.hold, page.held = False, held
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/api/command/**", command)
        response = page.goto(mate.url + "/commands")
        assert response.status == 200, mate.log.read_text()[-3000:]
        page.wait_for_selector("#cmd-grid")
        # Fail promptly at the authorization seam instead of timing out on
        # every later click when a fixture accidentally hides the controls.
        assert page.locator(SLIDER).is_visible(), mate.log.read_text()[-3000:]
        assert page.locator(MIRROR).first.is_visible(), mate.log.read_text()[-3000:]
        # How many grid refetches are out (the page's clock can be fake, the network never is: _grid_back),
        # how many came back with the grid, and how many command answers the page heard.
        page.evaluate("""() => {
            window.gridOut = window.gridsIn = window.cmdAnswers = 0;
            const path = e => (e.detail.pathInfo || {}).requestPath || '';
            const grid = e => path(e).indexOf('cmd-grid') !== -1, cmd = e => path(e).indexOf('api/command/') !== -1;
            document.addEventListener('htmx:beforeRequest', e => { if (grid(e)) window.gridOut++; });
            document.addEventListener('htmx:afterRequest', e => {
                if (grid(e)) { window.gridOut--; if (e.detail.successful) window.gridsIn++; }
                if (cmd(e)) window.cmdAnswers++;
            });
        }""")
        page.errors = errors
        return page, sent

    yield open_with
    for page in pages:
        page.close()                         # and its context with it


def _grid_back(page):
    """The page's clock is fake, the network is not: wait, in real time, for every refetch to be in."""
    deadline = time.time() + 10
    while page.evaluate("window.gridOut") and time.time() < deadline:
        page.wait_for_timeout(50)
    assert page.evaluate("window.gridOut") == 0, "a grid refetch never came back"


def _tick(page, ms):
    """Advance the page's clock, let the refetches it fired come back, then let htmx settle them."""
    page.clock.run_for(ms)
    _grid_back(page)
    page.clock.run_for(100)


def _status(page, anchor):
    """The line under a comfort tile's control, where the command's progress is told."""
    return page.eval_on_selector(anchor, "el => el.closest('.w-full.mt-auto').textContent.replace(/\\s+/g, ' ')")


def _said(page):
    """The line under the controls: the command begun last and what came of it."""
    return page.evaluate("""() => [...document.querySelectorAll('#cmd-now, #cmd-rows .cmd-row')]
        .filter(el => el.offsetParent).map(el => el.innerText.replace(/\\s+/g, ' ').trim()).join(' | ')""")


def _log(db, action, outcome, vin=VIN, ago=0, code=None):
    """What Mate writes down for a command: the page's own requests never get that far here."""
    import db_reader
    with contextlib.closing(sqlite3.connect(db)) as conn, conn:
        conn.row_factory = sqlite3.Row
        db_reader._ensure_command_log(conn)
        conn.execute("INSERT INTO command_log (ts, action, outcome, vin, code) VALUES (?, ?, ?, ?, ?)",
                     ((datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat(), action, outcome, vin, code))


def _level(page):
    """What the slider shows: its value and the readout under it."""
    return page.eval_on_selector(SLIDER, "el => el.value"), page.text_content("#sm-steering_heat")


def _drag(page, *positions):
    """Move the thumb through `positions` the way a finger does: one `input` per position, no `change`."""
    for p in positions:
        page.eval_on_selector(SLIDER, "(el, p) => { el.value = p; "
                              "el.dispatchEvent(new Event('input', {bubbles: true})); }", p)
    return page.eval_on_selector(SLIDER, "el => el.value")


def _drag_by_mouse(page, to, steps):
    """A real pointer drag from the thumb to `to` (0..1 of the track) in `steps` moves, then a release.
    Returns the values the page showed along the way: the browser fires input wherever its reading
    differs from the value, many times over one spot when the page keeps changing the value under it."""
    page.locator(SLIDER).scroll_into_view_if_needed()
    box = page.locator(SLIDER).bounding_box()
    y = box["y"] + box["height"] / 2

    def x(frac):                                                 # thumb centre at 0 and 1 of the track
        return box["x"] + 2 + (box["width"] - 4) * frac

    start = int(page.eval_on_selector(SLIDER, "el => el.value")) / 2
    page.evaluate("s => { window.shown = []; document.querySelector(s)"
                  ".addEventListener('input', e => window.shown.push(e.target.value)); }", SLIDER)
    page.mouse.move(x(start), y)
    page.mouse.down()
    for i in range(1, steps + 1):
        page.mouse.move(x(start + (to - start) * i / steps), y)
    page.mouse.up()
    page.wait_for_timeout(300)
    return page.evaluate("window.shown")


def _ask_for_two(page, sent):
    page.focus(SLIDER)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert sent == ["steering_heat_on"]


def test_a_refetch_asked_for_while_another_is_out_does_not_stop_the_grid(commands):
    """Two refetches overlap whenever one is asked for before the last is back. htmx queued the second
    with the #cmd-grid the first swapped out of the page; the swap into that detached element threw,
    and htmx never released the source again: no refetch ever after, until a reload."""
    page, _ = commands(0)
    held = []
    page.route("**/api/cmd-grid", lambda route: held.append(route))
    page.evaluate("refreshCmdGrid()")
    page.wait_for_timeout(300)
    page.evaluate("refreshCmdGrid()")              # asked for while the first is still out
    page.wait_for_timeout(300)
    page.unroute("**/api/cmd-grid")
    for route in held:
        route.continue_()
    _grid_back(page)
    page.evaluate("refreshCmdGrid()")              # and the grid still refreshes after it
    _grid_back(page)
    assert page.errors == []


def test_a_busy_tile_keeps_saying_so_through_a_refetch(commands):
    """htmx settles a swap 20 ms later by putting an id'd element's fresh attributes back, the busy
    look of #spin- among them. Re-applied only on the page's next 300 ms tick, the "Command in
    progress" blinked off at every refetch."""
    page, sent = commands(0, fake_clock=True)
    page.evaluate("""() => {
        window.gaps = 0;
        new MutationObserver(() => {
            const sp = document.getElementById('spin-mirror_heat_left');
            if ((sending || isBusy()) && sp && sp.classList.contains('htmx-indicator')) window.gaps++;
        }).observe(document.body, {subtree: true, childList: true, attributes: true});
    }""")
    page.click(MIRROR)
    page.wait_for_timeout(300)
    assert sent == ["mirror_heat_on"]
    _tick(page, 1_600)                   # the 1.5 s refetch
    _tick(page, 3_500)                   # the 5 s one
    assert page.evaluate("isBusy()"), "the busy floor should still be on"
    assert page.evaluate("window.gaps") == 0


@pytest.mark.parametrize("anchor, press", [
    (SLIDER, lambda page: (page.focus(SLIDER), page.keyboard.press("ArrowRight"))),
    (MIRROR, lambda page: page.click(MIRROR)),
], ids=["steering slider", "mirror toggle"])
def test_a_comfort_tile_is_in_progress_until_its_command_is_answered(commands, anchor, press):
    """What came of the command is said in the line under the tiles. "Command in progress" beside "Completed"
    would contradict it: after the answer the tile keeps its ⏳ alone, until the next command can be sent."""
    page, sent = commands(1, fake_clock=True)
    page.hold = True
    press(page)
    page.wait_for_timeout(300)
    assert sent, "the command never left"
    _tick(page, 400)
    assert "Command in progress" in _status(page, anchor)
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(300)
    for ms in (400, 1_600):              # the page's own tick, then the first refetch
        _tick(page, ms)
        status = _status(page, anchor)
        assert "⏳" in status and "Command in progress" not in status and "✓ Completed" not in status, status
        assert "✓ Completed" in _said(page) and page.evaluate("isBusy()")
    _tick(page, 10_000)                  # the floor is over
    assert not page.evaluate("isBusy()")


def test_the_overview_is_in_progress_until_the_command_is_answered(commands, mate):
    page, _ = commands(0, fake_clock=True)
    page.goto(mate.url + "/")
    ready = lambda: page.eval_on_selector("#cmd-ready", "el => el.textContent")
    page.hold = True
    page.click('[hx-post="api/command/lock"]')
    page.keyboard.press("Enter")             # the in-app "are you sure?"
    page.wait_for_timeout(300)
    assert ready() == "Command in progress… (not yet completed)"
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(300)
    page.clock.run_for(400)
    assert ready() == "\u00a0" and page.evaluate("isBusy()")
    page.clock.run_for(10_000)
    assert ready() == "Ready for a new command"


def test_a_refetch_does_not_land_while_a_command_is_out(commands):
    """htmx reports the end of a request on the tile that sent it. A refetch landing meanwhile replaced the
    grid, tile included, and the answer reached a tile no longer in the page: "Command in progress" stayed
    for the watchdog's 60 s, no refetch followed the answer, and the car's state sat stale under it."""
    page, sent = commands(0, fake_clock=True)
    page.click(MIRROR)                   # taken: refetches follow at 1.5, 5, 9, 15, 23 and 31 s
    page.wait_for_timeout(300)
    _tick(page, 12_000)                  # past the busy floor
    page.hold = True
    page.click(MIRROR)                   # the cloud slow on this one
    page.wait_for_timeout(300)
    assert sent == ["mirror_heat_on", "mirror_heat_on"]
    _tick(page, 4_000)                   # the first command's 15 s refetch comes round
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(500)
    assert (page.evaluate("sending"), page.evaluate("window.cmdAnswers")) == (False, 2), "the page never heard the answer"
    _tick(page, 11_000)                  # the floor after the answer is over; the wait was not 60 s
    assert "Command in progress" not in _status(page, MIRROR)


def test_a_refetch_already_out_when_a_command_leaves_does_not_land_either(commands):
    """The refetch may be out before the command leaves; its swap would land during the request the same
    way. The page aborts it, and refetches again once the answer is in."""
    page, _ = commands(0, fake_clock=True)
    held = []
    page.route("**/api/cmd-grid", lambda route: held.append(route))
    page.evaluate("refreshCmdGrid()")
    page.wait_for_timeout(300)
    page.hold = True
    page.click(MIRROR)                   # while the refetch is out
    page.wait_for_timeout(300)
    page.unroute("**/api/cmd-grid")
    for route in held:
        try:
            route.continue_()            # too late: the page has let go of it
        except sync_api.Error:
            pass
    page.wait_for_timeout(300)
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(500)
    assert (page.evaluate("sending"), page.evaluate("window.cmdAnswers")) == (False, 1), "the page never heard the answer"
    assert page.errors == []             # the aborted refetch's promise rejected, and that was handled
    _tick(page, 2_000)                   # and the grid is refetched after the answer
    assert page.evaluate("window.gridsIn") >= 1


def test_a_command_whose_answer_never_comes_lets_the_page_go(commands):
    """A request the browser neither answers nor fails held the request lock past the watchdog, and the grid
    was never refetched again. The page gives up on it, says the outcome is unknown, does not resend, and
    re-reads the car's state."""
    page, sent = commands(0, fake_clock=True)
    page.hold = True
    page.click(MIRROR)
    page.wait_for_timeout(300)
    _tick(page, 181_000)                 # past the watchdog, past the page's own limit
    page.wait_for_timeout(300)
    assert sent == ["mirror_heat_on"]    # not resent
    assert page.evaluate("sending") is False and "Command in progress" not in _status(page, MIRROR)
    _tick(page, 7_000)                   # the grid is re-read, and what is said stays
    assert page.evaluate("window.gridsIn") >= 1
    assert "No answer from Mate" in _said(page)
    assert page.errors == []


def test_the_overview_gives_up_on_an_answer_that_never_comes_too(commands, mate):
    page, sent = commands(0, fake_clock=True)
    page.goto(mate.url + "/")
    page.hold = True
    page.click('[hx-post="api/command/lock"]')
    page.keyboard.press("Enter")             # the in-app "are you sure?"
    page.wait_for_timeout(300)
    assert "Sending…" in _said(page)
    page.clock.run_for(181_000)
    page.wait_for_timeout(300)
    assert sent == ["lock"] and "No answer from Mate" in _said(page)


def test_a_command_mate_failed_on_is_not_offered_again(commands):
    """It may have reached the car: the page says so and reads the car's state, with no "Try again"."""
    page, sent = commands(0)
    page.hold = True
    page.click(MIRROR)
    page.wait_for_timeout(300)
    page.held[0].fulfill(status=500, content_type="text/html", body="boom")
    page.wait_for_timeout(800)
    assert "No answer from Mate" in _said(page) and page.locator(".lm-load-error").count() == 0
    assert sent == ["mirror_heat_on"] and page.evaluate("window.gridsIn") >= 1
    assert page.errors == []


def test_a_refusal_stays_until_the_next_command(commands):
    """It used to go after 6 seconds, or with the next refresh of the tiles."""
    page, sent = commands(0, fake_clock=True, answer=REFUSED)
    page.click(MIRROR)
    page.wait_for_timeout(300)
    assert sent == ["mirror_heat_on"] and "Command in progress" not in _status(page, MIRROR)
    assert "Turn mirror heating on" in _said(page) and "Not sent" in _said(page)
    for _ in range(3):
        _tick(page, 30_000)
    assert page.evaluate("window.gridsIn") >= 2 and "Not sent" in _said(page)
    page.hold = True
    page.click(MIRROR)
    page.wait_for_timeout(300)
    assert "Sending…" in _said(page) and "Not sent" not in _said(page)


def test_the_line_follows_what_the_log_says_of_the_command(commands, mate):
    """Accepted at first, then what the car's own state showed, in the same place."""
    _log(mate.db, "lock", "confirmed", ago=60)
    page, _ = commands(0, fake_clock=True, answer=ACCEPTED)
    page.wait_for_timeout(300)
    assert "Lock" in _said(page) and "Completed" in _said(page)
    named = _row(mate.db, "mirror_heat_on", "accepted_unconfirmed")
    page.route("**/api/command/**", lambda r: r.fulfill(content_type="text/html", body=ACCEPTED, headers=named))
    page.click(MIRROR)
    page.wait_for_timeout(500)
    assert "Accepted, not confirmed" in _said(page) and "|" not in _said(page)
    with contextlib.closing(sqlite3.connect(mate.db)) as conn, conn:
        conn.execute("UPDATE command_log SET outcome = 'car_state_confirmed', latency_ms = 8200 WHERE outcome = 'accepted_unconfirmed'")
    _tick(page, 6_000)
    page.wait_for_timeout(500)
    assert "Completed, confirmed after 8 s" in _said(page)
    assert page.evaluate("isBusy()") and "⏳" in _status(page, MIRROR)
    assert "Command in progress" not in _status(page, MIRROR), "the tile does not contradict the line"
    page.click("#cmd-more")
    assert "| " in _said(page) and "Lock" in _said(page)
    _tick(page, 30_000)
    page.wait_for_timeout(300)
    assert "| " in _said(page), "a refresh does not close the list"


def test_an_answer_that_comes_after_a_later_command_began_does_not_take_the_line(commands, climate_on):
    page, _ = commands(0)
    held = []
    for path in ("climate-temp", "climate-fan"):
        page.route(f"**/api/{path}", held.append)
    _move(page, "#clim-temp-slider", "24")
    page.wait_for_timeout(200)
    _move(page, "#clim-fan-slider", "5")
    page.wait_for_timeout(200)
    held[1].fulfill(content_type="text/html", body=REFUSED)
    page.wait_for_timeout(200)
    held[0].fulfill(content_type="text/html", body="<span>✓ 24°C</span>")
    page.wait_for_timeout(300)
    assert "Change A/C settings" in _said(page) and "Not sent" in _said(page)


def _row(db, *what, **more):
    """A row written to the log, and the header an answer names it by."""
    _log(db, *what, **more)
    with contextlib.closing(sqlite3.connect(db)) as conn:
        return {"X-Command-Row": str(conn.execute("SELECT MAX(id) FROM command_log").fetchone()[0])}


def test_an_earlier_command_that_ends_last_does_not_take_the_line(commands, mate, climate_on):
    """Both are in the log by then, the earlier one newer than the later."""
    page, _ = commands(0)
    held = []
    for path in ("climate-temp", "climate-fan"):
        page.route(f"**/api/{path}", held.append)
    _move(page, "#clim-temp-slider", "24")
    page.wait_for_timeout(200)
    _move(page, "#clim-fan-slider", "5")
    page.wait_for_timeout(200)
    held[1].fulfill(content_type="text/html", body='<span data-warn="1" data-logged="1">✗</span>',
                    headers=_row(mate.db, "set_climate_fan", "rejected", code=71))
    page.wait_for_timeout(300)
    held[0].fulfill(content_type="text/html", body="<span>✓ 24°C</span>", headers=_row(mate.db, "set_climate_temp", "confirmed"))
    page.wait_for_timeout(400)
    assert "code 71" in _said(page) and "|" not in _said(page)
    page.click("#cmd-more")
    assert "code 71" in _said(page) and "Completed" in _said(page), "and both are in the list"


def test_a_reason_the_log_does_not_keep_hides_no_command_of_the_log(commands, mate):
    page, _ = commands(0, answer=REFUSED)
    page.click(MIRROR)
    page.wait_for_timeout(300)
    _log(mate.db, "mirror_heat_on", "confirmed")                  # sent from another window
    page.evaluate("refreshCmdGrid()")
    page.wait_for_timeout(400)
    page.click("#cmd-more")
    assert "Not sent" in _said(page) and "Completed" in _said(page)


@pytest.mark.parametrize("width, height", [(1280, 800), (390, 780), (667, 375)])
def test_the_line_hides_no_tile(commands, mate, width, height):
    """The tiles end above it, and a page read to its end stays there when the line comes and when it opens."""
    with contextlib.closing(sqlite3.connect(mate.db)) as conn, conn:
        conn.execute("DELETE FROM command_log")
    page, _ = commands(0)
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("document.querySelector('main').scrollTo(0, 1e6)")
    at = lambda what, side: page.eval_on_selector(what, f"el => Math.round(el.getBoundingClientRect().{side})")
    assert at("main", "bottom") == height and not page.locator("#cmd-bar").is_visible()
    for n in range(5):
        _log(mate.db, "close_trunk", "no_answer")
    page.evaluate("refreshCmdGrid()")
    page.wait_for_timeout(400)
    for opened in (False, True):
        if opened:
            page.click("#cmd-more")
            page.wait_for_timeout(100)
        assert at("#cmd-bar", "height") > 40 and at("#cmd-bar", "bottom") == height
        assert at("#cmd-more", "height") >= 40, "high enough for a finger"
        assert at("#cmd-grid", "bottom") <= at("main", "bottom") == at("#cmd-bar", "top")
        assert at("main", "height") > 90, "and there is room left to read them"


def test_an_answer_without_its_row_does_not_turn_into_another_commands(commands, mate):
    """The log could not be written: a row of the same name is not this command's."""
    page, _ = commands(0, answer='<span data-warn="1" data-logged="1">✗ Rejected (code 71)</span>')
    page.click(MIRROR)
    page.wait_for_timeout(300)
    _log(mate.db, "mirror_heat_on", "confirmed")
    page.evaluate("refreshCmdGrid()")
    page.wait_for_timeout(400)
    assert "code 71" in _said(page) and "|" not in _said(page)


@pytest.mark.parametrize("where, press", [("/commands", MIRROR), ("/", '[hx-post="api/command/lock"]')])
@pytest.mark.parametrize("list_first", [True, False])
def test_an_answer_does_not_stay_under_the_other_car(commands, mate, choose_car, where, press, list_first):
    """Nor when the command was sent before the list had come."""
    page, _ = commands(0, answer=REFUSED)
    held = []
    if not list_first:
        page.route("**/api/cmd-log", held.append)
    page.goto(mate.url + where)
    page.click(press)
    if where == "/":
        page.keyboard.press("Enter")             # the in-app "are you sure?"
    page.wait_for_timeout(300)
    page.unroute("**/api/cmd-log")
    for route in held:
        route.continue_()
    page.wait_for_timeout(300)
    assert "Not sent" in _said(page)
    choose_car(VIN_B)
    page.evaluate("window.refreshCmdGrid ? refreshCmdGrid() : refreshHero()")
    page.wait_for_timeout(400)
    assert "Not sent" not in _said(page)


@pytest.mark.parametrize("status, answer", [(200, REFUSED), (500, "boom")], ids=["refused", "server error"])
def test_a_slider_being_dragged_is_not_taken_from_under_the_finger(commands, climate_on, status, answer):
    page, _ = commands(0)
    held = []
    page.route("**/api/climate-temp", held.append)
    _move(page, "#clim-temp-slider", "24")
    page.wait_for_timeout(200)
    page.evaluate("refreshCmdGrid()")                             # asked for while the command is out
    page.locator("#clim-temp-slider").scroll_into_view_if_needed()
    box = page.locator("#clim-temp-slider").bounding_box()
    y = box["y"] + box["height"] / 2
    low, high = (float(page.get_attribute("#clim-temp-slider", a)) for a in ("min", "max"))
    at = lambda v: box["x"] + 8 + (box["width"] - 16) * (v - low) / (high - low)
    page.mouse.move(at(24), y)
    page.mouse.down()
    page.mouse.move(at(28), y, steps=4)
    held[0].fulfill(status=status, content_type="text/html", body=answer)
    page.wait_for_timeout(500)
    page.mouse.move(at(30), y, steps=4)
    page.mouse.up()
    page.wait_for_timeout(300)
    assert [r.request.post_data for r in held] == ["temp=24", "temp=30"]


def test_the_page_does_not_reload_itself_while_a_slow_command_is_completing(commands):
    """The layout reloads an idle page every 30 s, and a command the cloud is slow to answer makes the
    page look idle: no interaction for 20 s, and the refetch after the answer takes the focus off the
    control pressed. The reload would drop the busy state, so the page opts out of it."""
    page, _ = commands(0, fake_clock=True)
    page.clock.pause_at(page.evaluate("Date.now()") / 1000 + 1)   # a second ahead: pausing at the time just read races the page's 300 ms tick
    page.evaluate("window.samePage = true")
    page.hold = True                     # the cloud is still on it
    page.click(MIRROR)
    page.wait_for_timeout(300)
    _tick(page, 21_000)                  # longer than an interaction counts for; a second shorter for the second the pause skipped
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(300)
    for ms in (2_000, 3_500, 2_600):     # the refetches after the answer (+1.5 s, +5 s) rebuild the grid one
        _tick(page, ms)                  # at a time, and none is out when the layout's 30 s come round
    page.wait_for_timeout(300)
    assert page.evaluate("window.samePage") is True, "the page reloaded"
    assert page.evaluate("isBusy()") and "⏳" in _status(page, MIRROR)


def test_from_off_the_thumb_goes_straight_to_two(commands):
    page, _ = commands(0)
    assert _drag(page, 1) == "2"
    assert _level(page) == ("2", "Lv 2")


def test_from_two_the_thumb_goes_straight_to_off(commands):
    page, _ = commands(3)
    assert _drag(page, 1) == "0"
    assert _level(page) == ("0", "Off")


def test_level_one_the_car_reports_is_shown(commands):
    page, _ = commands(1)
    assert _level(page) == ("1", "Lv 1")


def test_once_the_thumb_has_left_one_it_cannot_come_back(commands):
    page, _ = commands(1)
    assert _drag(page, 2, 1) == "0"          # right to II, then back over 1: on to Off
    page, _ = commands(1)
    assert _drag(page, 0, 1) == "2"          # left to Off, then back over 1: on to II
    assert page.errors == []


@pytest.mark.parametrize("steps", [20, 21])
def test_a_finger_that_stops_over_one_still_ends_where_it_was_heading(commands, steps):
    """The browser reads 1 under a finger held over the middle and fires input again after every snap.
    A thumb that took each snap as the start of a new move would flip 2, 0, 2, 0 under the finger and
    end wherever the count of moves left it."""
    page, sent = commands(0)
    shown = _drag_by_mouse(page, 0.5, steps)
    assert "0" not in shown[shown.index("2"):], shown
    assert (_level(page), sent) == (("2", "Lv 2"), ["steering_heat_on"])

    page, sent = commands(3)
    shown = _drag_by_mouse(page, 0.5, steps)
    assert "2" not in shown[shown.index("0"):], shown
    assert (_level(page), sent) == (("0", "Off"), ["steering_heat_off"])


def test_the_keyboard_sends_the_existing_commands(commands):
    page, sent = commands(0)
    page.focus(SLIDER)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(500)
    assert (_level(page), sent) == (("2", "Lv 2"), ["steering_heat_on"])

    page, sent = commands(1)
    page.focus(SLIDER)
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(500)
    assert sent == ["steering_heat_off"]
    assert page.errors == []


@pytest.mark.parametrize("status, answer", [(200, DONE), (500, "boom")], ids=["taken", "server error"])
def test_the_keys_cannot_move_the_thumb_while_its_command_is_still_out(commands, status, answer):
    """htmx queues a second change behind the request out, and the page's request lock
    (htmx:beforeRequest) never sees a queued one. The slider refuses the move itself, and a change
    while its own request is out is dropped, not queued: after an error there is no busy floor to
    refuse the repeat."""
    page, sent = commands(0)
    page.hold = True
    page.focus(SLIDER)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert sent == ["steering_heat_on"] and len(page.held) == 1
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    assert _level(page) == ("2", "Lv 2")

    page.hold = False
    page.held[0].fulfill(status=status, content_type="text/html", body=answer)
    page.wait_for_timeout(500)
    assert sent == ["steering_heat_on"], sent    # nothing was queued behind it
    assert page.errors == []


def test_the_keys_cannot_move_the_thumb_while_a_command_is_in_progress(commands):
    """The busy look stops the pointer, not the keys. A refused move goes back to what the tile stood
    on: the level held for the command in progress, or the car's own when the command was another
    tile's."""
    page, sent = commands(0)
    _ask_for_two(page, sent)
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    assert (_level(page), sent) == (("2", "Lv 2"), ["steering_heat_on"])

    page, sent = commands(0)
    page.click(MIRROR)
    page.wait_for_timeout(300)
    page.focus(SLIDER)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert (_level(page), sent) == (("0", "Off"), ["mirror_heat_on"])
    assert page.errors == []


@pytest.mark.parametrize("answer", [DONE, ACCEPTED], ids=["done", "accepted-unconfirmed"])
def test_the_thumb_stays_on_the_level_asked_for_until_the_car_reports_it(commands, mate, answer):
    """"Done" is the cloud taking the command, not the car acting on it: the refetch 1.5 s later still
    drew the car's old level, and the thumb went back, then forward again."""
    page, sent = commands(1, fake_clock=True, answer=answer)
    _ask_for_two(page, sent)
    _tick(page, 2_000)                   # the first refetch: the car has not answered yet
    assert _level(page) == ("2", "Lv 2")

    _report(mate.db, 3)                  # it answers
    _tick(page, 4_000)
    assert _level(page) == ("2", "Lv 2")
    assert "(turned on remotely)" in page.content()

    _report(mate.db, 1)                  # and is then turned down in the car: the hold is over
    _tick(page, 31_000)
    assert _level(page) == ("1", "Lv 1")


def test_a_late_answer_starts_the_wait_for_the_car(commands, mate):
    """The cloud can answer after the page's 60 s lock, and after the two minutes a hold lasts. The page
    must still hear the answer — no refetch may replace the slider meanwhile, and the periodic refresh
    runs again once the slider has lost focus — and the wait for the car starts at the answer."""
    page, sent = commands(0, fake_clock=True)
    page.hold = True
    _ask_for_two(page, sent)
    page.evaluate("document.activeElement.blur()")
    for _ in range(5):
        _tick(page, 31_000)              # 155 s: the lock let go at 60 s, the hold ran out at 120 s
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(500)
    assert page.evaluate("window.cmdAnswers") == 1, "the page never heard the answer"
    _tick(page, 6_000)                   # the refetches after the answer, the car still off
    assert _level(page) == ("2", "Lv 2")

    _report(mate.db, 3)                  # the car acts on it
    _tick(page, 10_000)
    assert "(turned on remotely)" in page.content()
    _report(mate.db, 0)                  # and is turned off in the car: the hold is over
    _tick(page, 31_000)
    assert _level(page) == ("0", "Off")


def test_a_car_that_never_answers_gets_its_own_state_back(commands, mate):
    page, sent = commands(0, fake_clock=True)
    _ask_for_two(page, sent)
    _tick(page, 2_000)
    assert _level(page) == ("2", "Lv 2")
    _tick(page, 125_000)                 # past the hold, the car still off
    _tick(page, 31_000)
    assert _level(page) == ("0", "Off")


def test_the_tile_catches_up_with_a_car_that_answers_late(commands, mate):
    """The car's answer can reach Mate long after the last post-command refetch (31 s); only the 30 s
    refresh brings it in, and that one stands down while an input has focus. A slider with an id kept
    the focus htmx handed back after every swap, and the tile sat on "Lv 1" beside a car on II."""
    page, sent = commands(1, fake_clock=True)
    _ask_for_two(page, sent)
    _tick(page, 40_000)                  # every post-command refetch, the car still on I
    assert "(turned on remotely)" not in page.content()

    _report(mate.db, 3)                  # the car's answer arrives late
    _tick(page, 31_000)                  # one 30 s refresh
    assert _level(page) == ("2", "Lv 2")
    assert "(turned on remotely)" in page.content()   # drawn by the server only: a refresh brought it


@pytest.mark.parametrize("status, answer", [(500, "boom"), (200, REFUSED)], ids=["server error", "refused"])
def test_a_command_the_cloud_did_not_take_puts_the_thumb_back(commands, status, answer):
    """The answer itself puts the thumb back: no refetch follows a failed request, and the 30 s
    refresh waits while the slider has focus."""
    page, sent = commands(2, fake_clock=True)
    page.hold = True
    page.focus(SLIDER)
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    assert sent == ["steering_heat_off"] and _level(page) == ("0", "Off")
    page.hold = False
    page.held[0].fulfill(status=status, content_type="text/html", body=answer)
    page.wait_for_timeout(500)          # the clock is fake: no refetch can have run
    assert _level(page) == ("2", "Lv 2")


def test_a_new_command_takes_over_from_the_level_held_for_the_last_one(commands, mate):
    """Off was taken and held while the car had not answered; then 2 is asked for. The hold names 2
    from the moment the command leaves, and the refetches after its answer draw 2, not the Off held
    for the last one."""
    page, sent = commands(3, fake_clock=True)
    page.focus(SLIDER)
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    _tick(page, 12_000)                  # past the busy floor; the car still reports II
    assert _level(page) == ("0", "Off")

    page.hold = True
    page.focus(SLIDER)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert sent == ["steering_heat_off", "steering_heat_on"]
    assert _level(page) == ("2", "Lv 2")
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)
    page.wait_for_timeout(300)
    _tick(page, 6_000)                   # the refetches after the answer, the car still on II
    assert _level(page) == ("2", "Lv 2")


def test_the_level_held_for_one_car_is_not_put_on_the_other(commands, mate, choose_car):
    """The picker moves the whole interface to the other car, and a page left open on the first gets
    that car's grid at its next refetch. The level held for the first car's command was put on the
    slider of the second, which has its own state."""
    page, sent = commands(0, fake_clock=True)
    _report(mate.db, 0, VIN_B)
    _ask_for_two(page, sent)
    choose_car(VIN_B)                    # in another tab
    _tick(page, 2_000)                   # the first refetch draws the other car
    assert _level(page) == ("0", "Off")


def test_the_old_level_a_refetch_still_draws_is_not_the_car_answering(commands, mate):
    """2 → off → on: the grid draws the 2 the car had until it has acted on the off, so a refetch after
    the on met the level asked for and let the hold go. Then the off landed, and the thumb stood on
    Off with an on out for the car. A level the grid already showed when the command left must first
    give way before it counts as the answer."""
    page, sent = commands(3, fake_clock=True)
    page.focus(SLIDER)
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    _tick(page, 12_000)                  # past the busy floor; the car still reports II
    page.focus(SLIDER)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert sent == ["steering_heat_off", "steering_heat_on"]
    _tick(page, 6_000)                   # refetches land, the grid still on the old 2
    _report(mate.db, 0)                  # the car has acted on the off
    _tick(page, 5_000)
    assert _level(page) == ("2", "Lv 2")

    _report(mate.db, 3)                  # and on the on
    _tick(page, 10_000)
    assert _level(page) == ("2", "Lv 2")
    assert "(turned on remotely)" in page.content()


def test_the_thumb_cannot_move_while_its_request_is_still_out_after_the_lock_let_go(commands):
    """The page lets go of a request after 60 s, since a tile a refetch swapped out never reports its
    end. The slider's own request may still be out then: its change was dropped, not sent, and the
    thumb stood on Off for a command that never left."""
    page, sent = commands(0, fake_clock=True)
    page.hold = True
    _ask_for_two(page, sent)
    _tick(page, 61_000)
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    assert (_level(page), sent) == (("2", "Lv 2"), ["steering_heat_on"])
    page.hold = False
    page.held[0].fulfill(status=200, content_type="text/html", body=DONE)


def test_the_slider_is_named_for_a_screen_reader(commands):
    """The button it replaces was announced as "Turn On"; a slider with no name is announced as "0"."""
    page, _ = commands(0)
    assert page.get_by_role("slider", name="Steering heat").count() == 1


@pytest.fixture
def shade(mate):
    """The poller's side: the sunshade's percent in the newest position, back to unknown after."""
    def report(pct):
        conn = sqlite3.connect(mate.db)
        conn.execute("UPDATE positions SET sunshade_pct = ? WHERE vehicle_id = 1", (pct,))
        conn.commit()
        conn.close()
    yield report
    report(None)


@pytest.mark.parametrize("press, moving, end", [("open_sunshade", 70, 100), ("close_sunshade", 35, 0)])
def test_a_sunshade_command_from_part_way_is_busy_until_the_end_it_asked_for(commands, shade, press, moving, end):
    shade(50)
    page, sent = commands(0, fake_clock=True)
    page.click(f'[hx-post="api/command/{press}"]')
    page.keyboard.press("Enter")                 # the in-app "are you sure?"
    page.wait_for_timeout(300)
    assert sent == [press]
    _tick(page, 1_600)                           # both buttons are still there
    shade(moving)
    _tick(page, 10_000)                          # past the 10 s floor, the sunshade on its way
    assert page.evaluate("isBusy()")
    shade(end)
    _tick(page, 6_000)                           # the 15 s refetch brings the end
    assert not page.evaluate("isBusy()")
    assert page.errors == []


@pytest.fixture
def climate_on(mate):
    """The poller's side: the climate cooling at 22 degrees and fan 3, so its sliders can be moved."""
    def report(*values, vehicle=1):
        conn = sqlite3.connect(mate.db)
        conn.execute("UPDATE positions SET climate_on = ?, climate_mode = ?, climate_target_temp = ?, fan_level = ?"
                     " WHERE vehicle_id = ?", (*values, vehicle))
        conn.commit()
        conn.close()
    report(1, 1, 22, 3)
    yield report
    for vehicle in (1, 2):
        report(None, None, None, None, vehicle=vehicle)


def _slider(page, path):
    """The slider that sends `path`."""
    of_script = {"api/windows": '[data-post="api/windows"] input', "api/sunshade": 'input[onchange^="shadeSet"]'}
    return of_script.get(path) or f'input[hx-post="{path}"]'


def _move(page, slider, value):
    """The thumb let go at `value`: the readout follows and the setting is sent."""
    page.eval_on_selector(slider, "(el, v) => { el.value = v; el.dispatchEvent(new Event('input'));"
                                  " el.dispatchEvent(new Event('change', {bubbles: true})); }", value)
    page.wait_for_timeout(300)
    if "windows" in slider and value != "0":
        page.keyboard.press("Enter")             # the in-app "are you sure?"
        page.wait_for_timeout(300)


def _temperature(page):
    return page.input_value("#clim-temp-slider"), page.text_content("#clim-temp-val")


def test_a_temperature_just_set_stays_until_the_car_reports_it(commands, climate_on):
    page, _ = commands(0, fake_clock=True)
    page.route("**/api/climate-temp", lambda r: r.fulfill(content_type="text/html", body="<span>✓ 24°C</span>"))
    _move(page, "#clim-temp-slider", "24")
    for ms in (2_000, 4_000, 4_000):             # refetch after refetch, the car still reporting 22
        _tick(page, ms)
        assert _temperature(page) == ("24", "24")
    climate_on(1, 1, 24, 3)
    _tick(page, 6_000)
    climate_on(1, 1, 20, 3)                      # from here on the car is what the slider shows
    _tick(page, 8_000)
    assert _temperature(page) == ("20", "20")


def test_a_temperature_kept_for_one_car_is_not_put_on_the_other(commands, climate_on, choose_car):
    page, _ = commands(0, fake_clock=True)
    page.route("**/api/climate-temp", lambda r: r.fulfill(content_type="text/html", body="<span>✓ 24°C</span>"))
    climate_on(1, 1, 19, 2, vehicle=2)
    _move(page, "#clim-temp-slider", "24")
    choose_car(VIN_B)                            # in another tab
    _tick(page, 2_000)
    assert _temperature(page) == ("19", "19")


@pytest.mark.parametrize("path, slider, label, before", [
    ("api/climate-temp", "#clim-temp-slider", "#clim-temp-val", "22"),
    ("api/climate-fan", "#clim-fan-slider", "#clim-fan-val", "3"),
])
def test_a_setting_the_car_never_reports_is_given_up_in_a_slider_still_focused(
        commands, climate_on, path, slider, label, before):
    """The page does not refresh by itself while a slider has the focus."""
    page, _ = commands(0, fake_clock=True)
    page.route("**/" + path, lambda r: r.fulfill(content_type="text/html", body="<span>✓</span>"))
    page.focus(slider)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    for ms in (2_000, 4_000, 4_000, 6_000, 8_000, 8_000):
        _tick(page, ms)
    assert page.input_value(slider) != before    # still kept after 32 seconds
    _tick(page, 9_000)
    assert (page.input_value(slider), page.text_content(label)) == (before, before)


@pytest.fixture
def failed(mate, monkeypatch):
    """Mate's own answer for a command or a setting that failed."""
    import db_reader
    import main
    monkeypatch.setattr(db_reader, "DB_PATH", str(mate.db))
    return main._cmd_error_html("PIN refused")


@pytest.mark.parametrize("where, command", [("/", "lock"), ("/commands", "quick_cool")])
def test_a_command_that_failed_says_why_and_is_not_in_progress(commands, mate, failed, where, command):
    """On both pages that send one: the reason stays up to be read, and the page does not wait for the car."""
    page, sent = commands(0, answer=failed)
    page.goto(mate.url + where)
    page.click(f'[hx-post="api/command/{command}"]')
    if command == "lock":
        page.keyboard.press("Enter")             # the in-app "are you sure?"
    page.wait_for_timeout(3_000)
    assert sent == [command]
    assert _said(page).endswith("✗ PIN refused") and not page.evaluate("isBusy()")
    assert page.errors == []


@pytest.mark.parametrize("path, readout, stood_at, asked", [
    ("api/climate-temp", "#clim-temp-val", "22", "26"), ("api/climate-fan", "#clim-fan-val", "3", "5"),
    ("api/windows", "#wins-pct", "0", "1"), ("api/sunshade", "#shade-pct", "35", "100"),
    ("api/seat/heat/driver", "#sm-heat-driver", "0", "2")])
def test_a_slider_whose_setting_failed_goes_back_and_says_why(commands, climate_on, shade, path, readout, stood_at, asked):
    """The failure is answered with a 200, as a success is; only the answer itself says which it was."""
    shade(35)
    page, _ = commands(0, fake_clock=True)
    page.route(f"**/{path}", lambda r: r.fulfill(content_type="text/html", body=REFUSED))
    slider = _slider(page, path)
    state = lambda: (page.input_value(slider), page.text_content(readout))
    before = state()
    assert before[0] == stood_at
    _move(page, slider, asked)
    _tick(page, 3_000)
    assert state() == before and "Not sent" in _said(page)
    assert page.errors == []


def test_a_temperature_that_failed_goes_back_to_the_last_one_set(commands, climate_on):
    """And the refetches the one before it asked for do not take the reason away."""
    page, _ = commands(0, fake_clock=True)
    answers = ["<span>✓ 24°C</span>", REFUSED, REFUSED]
    page.route("**/api/climate-temp", lambda r: r.fulfill(content_type="text/html", body=answers.pop(0)))
    _move(page, "#clim-temp-slider", "24")       # the car still reports 22
    for _ in range(2):
        _tick(page, 800)
        _move(page, "#clim-temp-slider", "28")
        assert _temperature(page) == ("24", "24")
        _tick(page, 4_000)
        assert "Not sent" in _said(page)
    assert page.errors == []


@pytest.mark.parametrize("set_before", [False, True])
def test_a_late_failure_leaves_a_slider_moved_on_since_alone(commands, climate_on, set_before):
    page, _ = commands(0, fake_clock=True)
    held = []
    page.route("**/api/climate-temp", held.append)
    if set_before:
        _move(page, "#clim-temp-slider", "24")
        held.pop().fulfill(content_type="text/html", body="<span>✓ 24°C</span>")
        page.wait_for_timeout(300)
    _move(page, "#clim-temp-slider", "28")
    page.eval_on_selector("#clim-temp-slider", "el => { el.value = 30; el.dispatchEvent(new Event('input')); }")
    held.pop().fulfill(content_type="text/html", body=REFUSED)
    page.wait_for_timeout(300)
    assert _temperature(page) == ("30", "30")


def test_a_refetch_already_out_does_not_take_the_reason_of_a_setting_that_failed(commands, climate_on):
    page, _ = commands(0, fake_clock=True)
    grids = []
    page.route("**/api/cmd-grid", grids.append, times=1)
    page.evaluate("refreshCmdGrid()")
    page.wait_for_timeout(300)
    assert len(grids) == 1
    page.route("**/api/climate-temp", lambda r: r.fulfill(content_type="text/html", body=REFUSED))
    _move(page, "#clim-temp-slider", "28")
    with contextlib.suppress(sync_api.Error):    # given up on by the page, which is the point
        grids[0].continue_()
    page.wait_for_timeout(500)
    _tick(page, 1_000)                           # the refetch given up on is made up for
    assert page.evaluate("window.gridsIn") >= 1
    assert "Not sent" in _said(page) and _temperature(page) == ("22", "22")
    assert page.errors == []


@pytest.mark.parametrize("path, accepted, taken, refused", [
    ("api/windows", "✓ 20%", "1", "0"), ("api/seat/heat/driver", "✓ Lv 1", "1", "2"), ("api/sunshade", "⏳ → 50%", "50", "60")])
def test_a_slider_goes_back_to_the_last_one_set_before_the_grid_shows_it(commands, climate_on, shade, path, accepted, taken, refused):
    shade(35)
    page, _ = commands(0, fake_clock=True)
    answers = [f"<span>{accepted}</span>", REFUSED]
    page.route(f"**/{path}", lambda r: r.fulfill(content_type="text/html", body=answers.pop(0)))
    slider = _slider(page, path)
    _move(page, slider, taken)
    _move(page, slider, refused)
    page.wait_for_timeout(300)                   # the clock is fake: no refresh has come
    assert answers == [] and page.input_value(slider) == taken and "Not sent" in _said(page)


@pytest.mark.parametrize("path, asked", [("api/climate-temp", "28"), ("api/windows", "1"), ("api/sunshade", "100")])
def test_a_slider_whose_answer_never_comes_says_so(commands, climate_on, shade, path, asked):
    shade(35)
    page, _ = commands(0, fake_clock=True)
    page.route(f"**/{path}", lambda r: None)
    slider = _slider(page, path)
    _move(page, slider, asked)
    _tick(page, 181_000)
    page.wait_for_timeout(300)
    _tick(page, 1_000)                           # the grid is drawn again
    assert "No answer from Mate" in _said(page) and page.evaluate("window.gridsIn") >= 1
    assert page.errors == []


def test_another_sliders_answer_does_not_end_the_wheels_wait_for_the_car(commands, climate_on):
    page, sent = commands(0, fake_clock=True)
    held = []
    page.route("**/api/climate-temp", held.append)
    _move(page, "#clim-temp-slider", "24")
    _ask_for_two(page, sent)
    held[0].fulfill(content_type="text/html", body="<span>✓ 24°C</span>")
    page.wait_for_timeout(300)
    _tick(page, 2_400)                           # the car still reports the wheel off
    assert _level(page) == ("2", "Lv 2")


def test_a_late_failure_does_not_bring_back_a_temperature_already_given_up(commands, climate_on):
    page, _ = commands(0, fake_clock=True)
    held = []
    page.route("**/api/climate-temp", held.append)
    _move(page, "#clim-temp-slider", "24")
    held.pop().fulfill(content_type="text/html", body="<span>✓ 24°C</span>")
    page.wait_for_timeout(300)
    _move(page, "#clim-temp-slider", "28")       # before the first refetch
    _tick(page, 41_000)
    held.pop().fulfill(content_type="text/html", body=REFUSED)
    page.wait_for_timeout(300)
    assert _temperature(page) == ("22", "22")


def test_a_temperature_is_given_up_while_another_setting_keeps_the_page_from_refreshing(commands, climate_on):
    page, _ = commands(0, fake_clock=True)
    held = []
    page.route("**/api/climate-temp", lambda r: r.fulfill(content_type="text/html", body="<span>✓ 24°C</span>"))
    page.route("**/api/climate-fan", held.append)
    _move(page, "#clim-temp-slider", "24")
    _tick(page, 3_000)
    _move(page, "#clim-fan-slider", "4")
    _tick(page, 41_000)
    assert len(held) == 1 and _temperature(page) == ("22", "22")
