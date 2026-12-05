"""Every word of the Overview's State box, Speed box and Gear box ends inside its box, in every language.

#523: the three boxes shared one row, a third of the status card each. On a 1280 px screen the card
sits in a narrow column and a box is 84 px wide, 60 of them for text: «Zaparkováno» ran 26 px past
it, «Datos desactualizados» 52, and even «Charging» spilled into the padding. Twenty of the 28 state
words of the ten languages did not fit. State now has the row to itself, Speed and Gear share the
one below. Each state word of the language is written into the box in turn, because the demo car
is in one state only; measured in a real browser, because only layout says where a word ends.
"""
import json
import pathlib

import pytest

pytest.importorskip("fastapi", reason="web.main needs fastapi")
from events_fixture import Car, serve, web

LANGS = ("en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr")
STATES = ("state_parked", "state_charging", "state_driving", "state_stale")
LOCALES = pathlib.Path(__file__).resolve().parent.parent / "web" / "locales"

# For the box whose label reads `label`: each word in `words` written as its value, and how many pixels
# the text ends outside the box's content area on either side (padding is not room for text).
_OUTSIDE = """([label, words]) => {
  const head = [...document.querySelectorAll('.stat-label')].find(e => e.textContent.trim() === label);
  if (!head) return 'no box labelled ' + label;
  const box = head.parentElement, value = head.nextElementSibling, kept = value.innerHTML;
  const style = getComputedStyle(box), edge = box.getBoundingClientRect();
  const left = edge.left + parseFloat(style.paddingLeft), right = edge.right - parseFloat(style.paddingRight);
  const outside = (el) => {
    const r = document.createRange(); r.selectNodeContents(el);
    const rects = [...r.getClientRects()];
    return Math.round(Math.max(left - Math.min(...rects.map(x => x.left)), Math.max(...rects.map(x => x.right)) - right));
  };
  const past = [];
  for (const w of words) { value.textContent = w; const o = outside(value); if (o > 0) past.push([w, o]); }
  value.innerHTML = kept;
  const o = outside(head); if (o > 0) past.push([label, o]);
  return past;
}"""


@pytest.mark.parametrize("width", (375, 1280))
@pytest.mark.parametrize("lang", LANGS)
def test_the_state_speed_and_gear_words_end_inside_their_boxes(tmp_path, monkeypatch, lang, width):
    pw = pytest.importorskip("playwright.sync_api")
    import db_reader
    words = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))["translations"]
    car = Car(tmp_path)
    car.frame()
    monkeypatch.setattr(db_reader, "_lang_memo", [None])
    client = web(car, monkeypatch, lang=lang)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.route("**/*", serve(client))
        page.goto("http://mate.test/")
        page.locator(".stat-label").first.wait_for()
        past = {
            "state": page.evaluate(_OUTSIDE, [words["state"], [words[k] for k in STATES]]),
            "speed": page.evaluate(_OUTSIDE, [words["speed"], ["120 km/h"]]),
            "gear": page.evaluate(_OUTSIDE, [words["gear"], ["P"]]),
        }
        browser.close()
    assert past == {"state": [], "speed": [], "gear": []}
