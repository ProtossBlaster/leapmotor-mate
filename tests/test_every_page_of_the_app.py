"""Every page of the app on the demo's database, read for what no page may show.

One failure lists every page it happens on. See whole_app.py for how the pages are found.
"""
import re
import sqlite3

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")

import whole_app  # noqa: E402

# A dot between digits, but not a version, a date, an address, a file name or a language that writes it so.
# Nor a thousands separator, which a dot is in many of them.
_DOT = re.compile(r"(?<![\w.,:/-])[-−±+~≈]?(?![1-9]\d{0,2}(?:\.\d{3})+(?!\d))\d+\.\d+(?![\w.:/-]*\.\w|[\d/])")
_LEFTOVER = re.compile(r"\b(?:None|nan|undefined|NaN)\b|\{\{|\}\}|\{%|<built-in|object at 0x")


def _found(got, look):
    """What `look` finds in the words of the pages, each with the first page it is on."""
    found = {}
    for address, answer in got.items():
        if "html" in answer.headers.get("content-type", "") and "/logs" not in address:     # a log is for the maintainer
            for what in look(whole_app.read(answer.text)):
                found.setdefault(what, address)
    return sorted(f"{address}: {what}" for what, address in found.items())


@pytest.mark.parametrize("range_extender", [False, True])
def test_every_page_opens(tmp_path, monkeypatch, range_extender):
    got = whole_app.pages(whole_app.web(whole_app.demo(tmp_path, range_extender), monkeypatch))
    failed = sorted(f"{address}: {a.status_code}" for address, a in got.items()
                    if whole_app.crashed(a) and "stale" not in a.text and "no live signals" not in a.text)
    assert not failed, "\n".join(failed)


@pytest.mark.parametrize("range_extender", [False, True])
def test_a_number_on_a_page_has_the_languages_decimal_mark(tmp_path, monkeypatch, range_extender):
    path = whole_app.demo(tmp_path, range_extender)
    import main
    main.templates.env.cache.clear()
    whole_app.pages(whole_app.web(path, monkeypatch))         # compiled for an English reader: nothing of it may stay
    got = whole_app.pages(whole_app.web(path, monkeypatch, lang="pl"))
    found = _found(got, lambda page: {m.group() + words[m.end():m.end() + 14] for words in page.words
                                                      for m in _DOT.finditer(words)})
    assert not found, "print the number through a filter (nice, dec, dist, money …), it knows the language:\n" + "\n".join(found)


@pytest.mark.parametrize("stored", ["", "2,5", "off"])
def test_settings_opens_over_a_threshold_that_is_no_number(tmp_path, monkeypatch, stored):
    """It is the page the threshold is put right on."""
    path = whole_app.demo(tmp_path)
    con = sqlite3.connect(path)
    con.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    [(key, stored) for key in ("charge_detect_min_a", "charge_reconstruct_min_pct", "vampire_min_drop_pct",
                                               "vampire_min_hours", "charge_dc_min_kw", "soh_temp_min_c")])
    con.commit()
    assert whole_app.web(path, monkeypatch, lang="pl").get("/settings").status_code == 200


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_no_page_shows_what_was_meant_for_the_code(tmp_path, monkeypatch, lang):
    got = whole_app.pages(whole_app.web(whole_app.demo(tmp_path), monkeypatch, lang=lang))
    found = _found(got, lambda page: {words[:80] for words in page.words if _LEFTOVER.search(words)})
    assert not found, "a missing value or a piece of template reached the reader:\n" + "\n".join(found)


def test_text_in_the_database_is_never_markup(tmp_path, monkeypatch):
    """A name, a note or an address is somebody's text: typed, or a geocoder's, the broker's or the cloud's."""
    path = whole_app.demo(tmp_path)
    con = sqlite3.connect(path)
    for table, in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        for _, column, kind, *_ in con.execute(f"PRAGMA table_info({table})").fetchall():
            if kind == "TEXT" and re.search(r"name|note|address|url|label|error|detail|message|text|provider|reason|desc", column):
                con.execute(f"UPDATE {table} SET {column} = '\"''><mate-was-here>'")
    con.commit()
    got = whole_app.pages(whole_app.web(path, monkeypatch))
    assert any("mate-was-here" in a.text for a in got.values()), "the text is on no page: nothing was tested"
    found = sorted(address for address, a in got.items() if "mate-was-here" in whole_app.read(a.text).tags)
    assert not found, "text from the database runs as markup on:\n" + "\n".join(found)
