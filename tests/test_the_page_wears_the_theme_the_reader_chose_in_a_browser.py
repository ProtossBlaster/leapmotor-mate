"""Mate comes dark, light, or as the device is, and the reader picks which in the menu.

The colours live once, in partials/_palette.html, and Tailwind's slate/amber/green… classes point at them, so a page
turns over without naming a theme. What can go wrong is what these tests look at: a colour written by hand that stays
behind (text nobody can read), the wrong theme painted first, and a choice that is lost on the next page.
"""
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("uvicorn", reason="the page has to be SERVED, not rendered in-process")
sync_api = pytest.importorskip("playwright.sync_api",
                               reason="needs playwright + `playwright install chromium`")

from web_in_a_browser import CHARGE_SQL, TRIP_SQL, chromium, seed_database, served

WEB = Path(__file__).resolve().parent.parent / "web"
TEMPLATES = WEB / "templates"
SHOWN = "document.documentElement.dataset.theme"

# Every visible text whose colour is under 4.5:1 (3:1 when large) on what is painted behind it.
UNREADABLE = r"""() => {
  const cv = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = c => { cv.clearRect(0, 0, 1, 1); cv.fillStyle = c; cv.fillRect(0, 0, 1, 1);
                      const d = cv.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const light = c => { const f = c.slice(0, 3).map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
                       return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const bad = [], texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const text = texts.currentNode.data.trim(), el = texts.currentNode.parentElement;
    if (!/[\p{L}\p{N}]/u.test(text) || el.closest('svg, script, style, [disabled], .leaflet-container')) continue;
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const behind = [];
    let picture = false;
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e), b = rgba(s.backgroundColor);
      if (s.backgroundImage !== 'none' || +s.opacity < 1) picture = true;
      if (b[3] > 0) behind.push(b);
      if (b[3] === 1) break;
    }
    if (picture) continue;
    const ground = behind.reduceRight((under, c) => over(c, under), [255, 255, 255, 1]);
    const s = getComputedStyle(el), a = light(over(rgba(s.color), ground)), b = light(ground);
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), size = parseFloat(s.fontSize);
    if (ratio < (size >= 24 || (size >= 18.6 && +s.fontWeight >= 700) ? 3 : 4.4)) bad.push(ratio.toFixed(1) + ' ' + text.slice(0, 40));
  }
  return bad;
}"""


@pytest.fixture(scope="module")
def mate(tmp_path_factory):
    data = tmp_path_factory.mktemp("mate-theme")
    db = data / ("leapmotor_mate" + ".db")
    # The Wallbox page with no Home Assistant, and ABRP on with two cars and no token: each shows a notice of its own.
    on = "INSERT OR REPLACE INTO settings (key, value) VALUES (?, '1')"
    seed_database(db, "LVIN0000000000001", [
        (on, ("wallbox_enabled",)), (on, ("abrp_enabled",)),
        ("INSERT INTO vehicles (id, vin, car_type) VALUES (2, ?, 'T03')", ("LVIN0000000000002",)),
        (CHARGE_SQL, (1, "2026-07-03T08:00:00+00:00", "2026-07-03T09:00:00+00:00")),
        ("UPDATE charges SET location_type = 'HOME', cost = 2.5", ()),
        (TRIP_SQL, (1, "2026-07-02T08:00:00+00:00", "2026-07-02T08:30:00+00:00")),
        *[("INSERT INTO trip_positions (trip_id, recorded_at, latitude, longitude) VALUES (1, ?, ?, ?)",
           (f"2026-07-02T08:0{i}:00+00:00", 45.46 + i / 1000, 9.19 + i / 1000)) for i in range(5)]])
    with served(data, db) as url:
        yield url


@pytest.fixture(scope="module")
def _chromium():
    pw, b = chromium(sync_api)
    yield b
    b.close()
    pw.stop()


@pytest.fixture
def browser(_chromium):
    """One browser for the file, and no page left open after the test that opened it: each one still open slows the next."""
    yield _chromium
    for context in _chromium.contexts:
        context.close()


def _page(browser, device="light", chosen=None, width=1280):
    context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=device)
    # Nothing here is about the map's tiles or an address: a page is not kept waiting for the internet.
    context.route(lambda url: urlsplit(url).hostname != "127.0.0.1", lambda route: route.abort())
    if chosen:
        context.add_init_script(f"localStorage.lm_theme ??= '{chosen}'")
    return context.new_page()


def test_mate_stays_dark_until_the_reader_says_otherwise(mate, browser):
    page = _page(browser, device="light")
    page.goto(mate + "/")
    assert page.evaluate(SHOWN) == "dark"
    assert page.get_attribute(".nav-theme [data-theme-choice=dark]", "aria-pressed") == "true"


def test_the_choice_is_kept_on_the_next_page(mate, browser):
    page = _page(browser, device="dark")
    page.goto(mate + "/settings")
    page.click(".nav-theme [data-theme-choice=light]")
    assert page.evaluate(SHOWN) == "light"
    page.goto(mate + "/trips")
    assert page.evaluate(SHOWN) == "light"


def test_as_the_device_follows_the_device(mate, browser):
    page = _page(browser, device="dark", chosen="auto")
    page.goto(mate + "/settings")
    assert page.evaluate(SHOWN) == "dark"
    page.emulate_media(color_scheme="light")
    page.wait_for_function(f"{SHOWN} === 'light'")


PRICE, NOTE, ENERGY, SEARCH = "#cm-in-1", "#cnote-1", "form[hx-post='api/charges/manual'] [name=energy]", "#charges-search-q"


def _charges(mate, page):
    """Charges with its charts and a row open, and the reader idle for as long as the rule asks: only what they have
    typed holds the reload back. The row scrolls into view on its own, which counts as the reader moving."""
    page.goto(mate + "/charges?highlight=1")
    page.locator(PRICE).wait_for(state="attached")
    page.locator(".apexcharts-canvas").first.wait_for(state="attached")
    page.evaluate("window.samePage = true; setInterval(() => { lmLastInteraction = window.busy ? Date.now() : 0; }, 20)")
    page.wait_for_function("lmLastInteraction === 0")


def _changed(mate, page, by):
    if by == "the device":
        page.emulate_media(color_scheme="light")
    elif by == "another tab":
        other = page.context.new_page()
        other.goto(mate + "/costs")
        other.click(".nav-theme [data-theme-choice=light]")
    else:
        page.click(".nav-theme [data-theme-choice=light]")


@pytest.mark.parametrize("field, typed", [(PRICE, "7.31"), (NOTE, "not sent"), (ENERGY, "12.5"), (SEARCH, "office")])
@pytest.mark.parametrize("by", ["the device", "another tab", "the reader, here"])
def test_a_change_of_theme_leaves_what_is_being_typed(mate, browser, by, field, typed):
    page = _page(browser, device="dark", chosen="auto" if by == "the device" else "dark")
    _charges(mate, page)
    page.evaluate("([field, typed]) => { document.querySelector(field).value = typed; }", [field, typed])
    _changed(mate, page, by)
    page.wait_for_timeout(1500)
    assert page.evaluate("window.samePage") is True, "the page was loaded again"
    assert page.input_value(field) == typed
    assert page.evaluate(SHOWN) == ("light" if by == "the reader, here" else "dark"), "a click is answered at once"
    page.evaluate("field => { const f = document.querySelector(field); f.value = f.defaultValue; }", field)
    page.wait_for_function(f"!window.samePage && {SHOWN} === 'light'")


@pytest.mark.parametrize("by", ["the device", "another tab", "the reader, here"])
def test_a_destination_being_typed_stays_as_the_theme_changes(mate, browser, by):
    """Navigation has a map and no chart: the theme turns over with no reload."""
    page = _page(browser, device="dark", chosen="auto" if by == "the device" else "dark")
    page.goto(mate + "/navigation")
    page.evaluate("window.samePage = true")
    page.fill("#nav-address", "Via Roma 1")
    _changed(mate, page, by)
    page.wait_for_function(f"{SHOWN} === 'light'")
    page.wait_for_timeout(300)
    assert page.evaluate("window.samePage") is True and page.input_value("#nav-address") == "Via Roma 1"


@pytest.mark.parametrize("by", ["the device", "another tab", "the reader, here"])
def test_a_popup_on_the_map_stays_open_as_the_theme_changes(mate, browser, by):
    """The Map draws the trips on a canvas, and that is not a chart: nothing to draw again."""
    page = _page(browser, device="dark", chosen="auto" if by == "the device" else "dark")
    page.goto(mate + "/map")
    page.locator("#map canvas").wait_for(state="attached")
    page.evaluate("""() => { window.samePage = true; map.openPopup('Open', map.getCenter());
                             setInterval(() => { lmLastInteraction = 0; }, 20); }""")
    _changed(mate, page, by)
    page.wait_for_function(f"{SHOWN} === 'light'")
    page.wait_for_timeout(1500)
    assert page.evaluate("window.samePage") is True, "the page was loaded again"
    assert page.locator("#map .leaflet-popup-content").inner_text() == "Open"


def test_a_theme_that_came_back_needs_no_reload(mate, browser):
    page = _page(browser, device="dark", chosen="auto")
    _charges(mate, page)
    page.evaluate("""() => { window.busy = true; window.heard = 0; lmLastInteraction = Date.now();
                             matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => heard++); }""")
    page.emulate_media(color_scheme="light")
    page.wait_for_function("window.heard === 1")
    page.emulate_media(color_scheme="dark")
    page.wait_for_function("window.heard === 2")
    page.evaluate("window.busy = false")
    page.wait_for_timeout(1500)
    assert page.evaluate("window.samePage") is True and page.evaluate(SHOWN) == "dark"


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("path", ["/settings", "/navigation", "/costs", "/"])
def test_a_browser_without_color_mix_shows_the_buttons(mate, browser, theme, path):
    page = _page(browser, chosen=theme)

    def older(route):
        got = route.fetch()
        route.fulfill(response=got, body=got.text().replace("color-mix(", "not-in-this-browser("))
    page.route(mate + path, older)
    page.goto(mate + path)
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    page.wait_for_timeout(400)
    clear = page.evaluate(r"""[...document.querySelectorAll('.bg-brand')].filter(e => /, 0\)$|^transparent$/.test(getComputedStyle(e).backgroundColor))
        .map(e => e.textContent.trim())""")
    assert clear == []
    assert page.evaluate(UNREADABLE) == []


def test_on_a_phone_the_version_is_on_the_line_of_the_name(mate, browser):
    page = _page(browser, width=390)
    page.goto(mate + "/")
    middle = """e => { const b = e.getBoundingClientRect(); return b.top + b.height / 2; }"""
    name = page.locator("body > header a[href='.'] > span").evaluate(middle)
    version = page.locator("body > header span", has_text=re.compile(r"^v\d")).first.evaluate(middle)
    assert abs(version - name) <= 4


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_notice_that_anyone_can_open_the_car_is_red(mate, browser, theme):
    page = _page(browser, chosen=theme)
    page.goto(mate + "/")
    assert page.evaluate("getComputedStyle(document.getElementById('auth-bar')).backgroundColor") == "rgb(127, 29, 29)"


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("path", ["/", "/trips", "/charges", "/statistics", "/commands", "/vehicle", "/events", "/battery",
                                  "/report", "/costs", "/scheduling", "/prepare-car", "/navigation", "/maintenance",
                                  "/settings", "/setup", "/map", "/wallbox"])
def test_every_text_can_be_read(mate, browser, theme, path):
    page = _page(browser, chosen=theme)
    assert page.goto(mate + path).status == 200
    assert page.url.split("?")[0] == mate + path, "sent to another page"      # the Map writes its view in the address
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    page.wait_for_timeout(400)          # Tailwind writes its classes in the page
    assert page.evaluate(SHOWN) == theme
    assert page.evaluate(UNREADABLE) == []


def test_the_menu_folds_to_its_icons_and_stays_folded(mate, browser):
    page = _page(browser)
    page.goto(mate + "/")
    wide = page.locator("#sidebar").bounding_box()["width"]
    page.click("#nav-fold")
    assert page.locator("#sidebar").bounding_box()["width"] < wide / 2
    assert page.get_attribute(".nav-link[href=charges]", "title") == "Charges", "an icon alone says its name"
    page.goto(mate + "/charges")
    assert page.locator("#sidebar").bounding_box()["width"] < wide / 2


def test_a_folded_menu_is_whole_again_on_a_phone(mate, browser):
    page = _page(browser, width=390)
    page.add_init_script("localStorage.lm_menu_folded = '1'")
    page.goto(mate + "/")
    page.click("#mobile-menu-btn")
    assert page.locator(".nav-link[href=charges] .nav-name").is_visible()


def test_the_greys_are_named_not_written():
    """A slate written by hand is a spot the light theme cannot reach."""
    slate = re.compile(r"#(?:0f172a|1e293b|334155|475569|64748b|94a3b8|cbd5e1|e2e8f0|f1f5f9)", re.I)
    left = [f"{p.relative_to(TEMPLATES)}: {m}" for p in sorted(TEMPLATES.rglob("*.html")) for m in slate.findall(p.read_text())]
    assert left == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_map_popup_can_be_read(mate, browser, theme):
    """Leaflet's popup is white in both themes, whatever the page around it is."""
    page = _page(browser, chosen=theme)
    page.goto(mate + "/navigation")
    names = sorted(set(re.findall(r"color:var\(--([\w-]+)\)", (TEMPLATES / "navigation.html").read_text())) - {"line"})
    lines = "".join(f"<p style='color:var(--{n})'>{n}</p>" for n in names)
    page.evaluate("""html => document.body.insertAdjacentHTML('beforeend',
        `<div class="leaflet-popup"><div class="leaflet-popup-content-wrapper" id="popup">${html}</div></div>`)""", lines)
    assert page.locator("#popup p").count() == len(names) > 1
    assert page.evaluate("getComputedStyle(document.getElementById('popup')).backgroundColor") == "rgb(255, 255, 255)"
    assert page.evaluate(UNREADABLE) == []


def _light(colour):
    digits = colour[1:] if len(colour) > 4 else "".join(c * 2 for c in colour[1:])
    part = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    part = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in part]
    return 0.2126 * part[0] + 0.7152 * part[1] + 0.0722 * part[2]


def test_no_box_keeps_a_dark_ground_and_no_text_stays_white():
    """The notices and small forms a page shows only at times, which the pages above may not be showing."""
    left = []
    for p in sorted(TEMPLATES.rglob("*.html")):
        if p.name == "consent.html":        # a page of its own, with its own colours
            continue
        for n, line in enumerate(p.read_text().splitlines(), 1):
            if 'id="auth-bar"' in line:     # red in both themes, with its own text: anyone can open the car
                continue
            left += [f"{p.name}:{n} {c}" for c in re.findall(r"background(?:-color)?:\s*(#[0-9a-fA-F]{3,6})\b", line) if _light(c) < 0.15]
            if re.search(r"(?<![-\w])color:\s*#fff(?:fff)?\b", line) and not re.search(r"background:\s*#", line):
                left.append(f"{p.name}:{n} white text")
    left += [f"main.py {c}" for c in re.findall(r"(?<![-\w])color:\s*#[0-9a-fA-F]{3,6}", (WEB / "main.py").read_text())]
    assert left == []
