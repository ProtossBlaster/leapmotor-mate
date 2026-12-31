"""What an edit puts back on a card is what the page draws when it is opened again.

Every form and button on a charge's card, or in a block the card fetches, is found and sent as it stands, a list once
for each of its choices. Its answer is put where htmx would put it, and the card is compared with the one a fresh page
draws: a part the answer forgot, or worked out in a way of its own, differs.
"""
import json
import re
import sqlite3
from html.parser import HTMLParser

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")

import whole_app  # noqa: E402
from test_a_history_in_pieces_reads_as_the_whole import in_pieces  # noqa: E402

VOID = {"area", "br", "col", "hr", "img", "input", "link", "meta", "source", "wbr", "path", "circle", "line", "rect"}
# They ask the network, or take the card away or into another one.
NOT_AN_EDIT = re.compile(r"locate|address|merge|import|manual$")


class _Card(HTMLParser):
    """`.texts`: {id: [its own words, or what a field holds, the ids it is inside of]}; `.forms`: what each element with hx-post sends;
    `.fetched`: the blocks it asks for."""

    def __init__(self, markup, inside=None):
        super().__init__()
        self.open, self.texts, self.forms, self.fetched = [], {}, [], []
        self.top, self.out_of_band = [], set()               # ids of the answer's own elements; those sent out of band
        if inside:
            self.handle_starttag("div", [("id", inside)])
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.texts[attrs["id"]] = ["", [i for _, i, _ in self.open if i]]
            if not self.open:
                self.top.append(attrs["id"])
            if "hx-swap-oob" in attrs:
                self.out_of_band.add(attrs["id"])
            if tag == "input":
                self.texts[attrs["id"]][0] = attrs.get("value") or ""
        if attrs.get("hx-get"):
            self.fetched.append(attrs["hx-get"])
        if tag == "option" and self.forms and self.forms[-1].get("list"):
            self.forms.append({**self.forms[-1], "data": {**self.forms[-1]["data"], self.forms[-1]["list"]: attrs.get("value", "")}})
        if tag == "select" and self.forms:
            self.forms[-1]["list"] = attrs.get("name")
        form = None
        if attrs.get("hx-post"):
            form = {"url": attrs["hx-post"], "target": attrs.get("hx-target", ""), "swap": attrs.get("hx-swap", "innerHTML"),
                    "data": json.loads(attrs.get("hx-vals") or "{}") if not (attrs.get("hx-vals") or "").startswith("js:") else {}}
            self.forms.append(form)
        if tag == "input" and attrs.get("name") and attrs.get("type") != "checkbox":
            for *_, around in reversed(self.open):
                if around is not None:
                    around["data"].setdefault(attrs["name"], attrs.get("value") or ("30" if attrs.get("type") == "number" else ""))
                    break
        if tag not in VOID:
            self.open.append((tag, attrs.get("id"), form))

    def handle_endtag(self, tag):
        if any(t == tag for t, *_ in self.open):
            while self.open.pop()[0] != tag:
                pass

    def handle_data(self, data):
        inside = [i for _, i, _ in self.open if i]
        if inside and not any(t in ("script", "style") for t, *_ in self.open):
            self.texts[inside[-1]][0] = " ".join(f"{self.texts[inside[-1]][0]} {data}".split())


def _put(card, answer, form):
    """`card`'s texts after htmx has put the answer in its place, and what it marks as out of band in theirs. What it
    sends beside those without the mark lands inside the target, where a second element with the same id is wrong."""
    target = form["target"].lstrip("#")
    sent = _Card(answer)
    parts = sent.texts
    stray = [i for i in sent.top if i != target and i not in sent.out_of_band]
    assert not any(i in card for i in stray), f"{form['url']} sends {stray} without hx-swap-oob: it is drawn twice"
    if target and target not in parts:
        parts = _Card(answer, inside=target).texts
    gone = {i for i, (_, around) in card.items() if i in parts or any(a in parts for a in around)}
    return {**{i: words for i, (words, _) in card.items() if i not in gone}, **{i: words for i, (words, _) in parts.items()}}


@pytest.mark.parametrize("home_type", ["HOME", "AC", None])
def test_an_edit_leaves_the_card_as_the_page_draws_it(tmp_path, monkeypatch, home_type):
    path = whole_app.demo(tmp_path)
    in_pieces(path)
    client = whole_app.web(path, monkeypatch, timezone="UTC")
    con = sqlite3.connect(path)
    con.execute("UPDATE charges SET location_type = ?, cost = CASE WHEN ? IS NULL THEN NULL ELSE cost END "
                "WHERE location_type = 'HOME'", (home_type, home_type))
    con.commit()
    charge, day = con.execute("SELECT id, date(started_at) FROM charges c WHERE location_type IS ? AND EXISTS (SELECT 1 FROM "
                              "charges WHERE merged_into_id = c.id) ORDER BY id LIMIT 1", (home_type,)).fetchone()
    # The charger's figure typed on one piece only: until the others have theirs, the charge is not shown by it.
    con.execute("UPDATE charges SET gross_kwh = CASE WHEN merged_into_id IS NULL THEN NULL ELSE 23 END, "
                "gross_kwh_from = CASE WHEN merged_into_id IS NULL THEN NULL ELSE id END WHERE ? IN (id, merged_into_id)", (charge,))
    con.commit()
    address = "/api/charges/calendar/day?year={}&month={}&day={}".format(*map(int, day.split("-")))
    snapshot = path + ".before"
    con.execute("VACUUM INTO ?", (snapshot,))

    def drawn():
        page = client.get(address)
        assert page.status_code == 200, f"{address} answers {page.status_code}"
        card = _Card(page.text)
        assert f"charge-card-{charge}" in card.texts, f"{address} has no card of charge {charge}"
        return card

    own = re.compile(rf"[-_]{charge}(?![0-9])")
    card = drawn()
    fetched = [form for address in card.fetched if own.search(address.replace("/", "-")) and not NOT_AN_EDIT.search(address)
               for form in _Card(client.get("/" + address).text).forms]
    forms = [f for f in card.forms + fetched if re.search(rf"/{charge}(?:/|$)", f["url"]) and not NOT_AN_EDIT.search(f["url"])]
    assert len({f["url"] for f in forms}) >= 2, f"found {forms} on the card of charge {charge}"
    wrong = []
    for form in forms:
        source = sqlite3.connect(snapshot)
        source.backup(con)                                   # every edit starts from the same card
        source.close()
        before = drawn().texts
        answer = client.post("/" + form["url"].lstrip("/"), data=form["data"])
        assert answer.status_code < 500, f"{form['url']} {form['data']} answers {answer.status_code}"
        if answer.status_code != 200 or "HX-Refresh" in answer.headers or "HX-Redirect" in answer.headers:
            continue
        left = _put(before, answer.text, form)
        for i, (words, _) in drawn().texts.items():
            if own.search(i) and left.get(i) != words and "-msg-" not in i:             # "✓ Saved" is the answer's own
                wrong.append(f"{form['url']} {form['data']}: #{i} is left with {left.get(i, 'nothing')!r}, the page says {words!r}")
    assert not wrong, "\n".join(wrong)
