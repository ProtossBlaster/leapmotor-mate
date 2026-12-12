"""«Always charging in public» (disc #536, @rzuidhof): the sibling of «always at home» (disc #255).

Home can be written when a charge starts. AC or DC is known only when it closes, from its peak, so a
public charge gets its type there: AC, or DC. HPC is the station's category and Mate only sees what
the car draws, so it is left to the owner, like Free.

It works forward only, never over an answer already given: the owner's, a saved place's, or the home
wallbox's, which measured the energy and so was there.
"""
import asyncio
import json
import pathlib
import types

import db as D
import pytest

import db_reader

ROOT = pathlib.Path(__file__).resolve().parent.parent
BOX_HTML = (ROOT / "web/templates/partials/home_default_box.html").read_text(encoding="utf-8")
LANGS = ("en", "it", "fr", "de", "pl", "pt-PT", "nl", "es", "cs", "hr")


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db")
    d = D.Database(path)
    d._conn.execute("INSERT OR IGNORE INTO vehicles (id, vin, car_type) VALUES (1,'V','C10')")
    d._conn.commit()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    for key, price in (("price_ac_kwh", 0.45), ("price_fast_kwh", 0.50), ("price_hpc_kwh", 0.75)):
        db_reader.update_charge_price(key, price)
    d.set_setting("home_charges_default", "2")
    return d


def _charge(db, peak_kw, before_close=None):
    cid = db.create_charge(1, types.SimpleNamespace(soc=40, latitude=None, longitude=None))
    if before_close:
        db._conn.execute(f"UPDATE charges SET {before_close} WHERE id = ?", (cid,))
        db._conn.commit()
    db.finalize_charge(cid, types.SimpleNamespace(soc=60.0), max_power_kw=peak_kw, reason="target")
    return cid


def _row(db, cid):
    return dict(db._conn.execute("SELECT * FROM charges WHERE id = ?", (cid,)).fetchone())


# ── the type, at the close ───────────────────────────────────────────────────

def test_a_public_charge_has_no_type_until_it_closes(db):
    cid = db.create_charge(1, types.SimpleNamespace(soc=40, latitude=None, longitude=None))
    assert _row(db, cid)["location_type"] is None


@pytest.mark.parametrize("peak_kw, expected", [(7.4, "AC"), (60.0, "FAST"), (150.0, "FAST")])
def test_the_peak_decides_ac_or_dc_and_never_hpc(db, peak_kw, expected):
    assert _row(db, _charge(db, peak_kw))["location_type"] == expected


def test_the_advanced_threshold_is_the_one_that_decides(db):
    db.set_setting("charge_dc_min_kw", "22")
    assert _row(db, _charge(db, 20.0))["location_type"] == "AC"


@pytest.mark.parametrize("value, expected", [("0", None), ("1", "HOME")])
def test_the_other_two_choices_are_unchanged(db, value, expected):
    db.set_setting("home_charges_default", value)
    assert _row(db, _charge(db, 60.0))["location_type"] == expected


@pytest.mark.parametrize("answer", ["HPC", "FREE", "HOME"])
def test_a_type_already_given_is_kept(db, answer):
    assert _row(db, _charge(db, 60.0, f"location_type='{answer}'"))["location_type"] == answer


def test_a_charge_the_home_wallbox_measured_is_not_public(db):
    assert _row(db, _charge(db, 7.4, "ac_energy_kwh=9.5"))["location_type"] is None


# ── the price ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("peak_kw, price", [(7.4, 0.45), (60.0, 0.50)])
def test_it_is_priced_at_its_own_type(db, peak_kw, price):
    cid = _charge(db, peak_kw)
    assert db_reader.price_default_charges() == 1
    row = _row(db, cid)
    assert row["cost"] == pytest.approx(row["energy_added_kwh"] * price, abs=0.006)
    assert db_reader.price_default_charges() == 0


def test_a_type_without_a_price_is_left_alone(db):
    db_reader.update_charge_price("price_fast_kwh", 0.0)
    _charge(db, 60.0)
    ac = _charge(db, 7.4)
    assert db_reader.price_default_charges() == 1
    assert _row(db, ac)["cost"] is not None


def _save(value):
    import main
    class Request:
        async def form(self):
            return {"home_charges_default": value}
    main._ctx, kept = (lambda **kw: kw), main._ctx
    main.templates.TemplateResponse, render = (lambda *a, **k: None), main.templates.TemplateResponse
    try:
        asyncio.run(main.save_home_charges_default(Request()))
    finally:
        main._ctx, main.templates.TemplateResponse = kept, render


def test_the_history_is_not_typed_nor_priced(db):
    """A charge from before the switch keeps what it had: no type, or a type and no cost."""
    db.set_setting("home_charges_default", "0")
    untyped = _charge(db, 7.4)
    unpriced = _charge(db, 7.4, "location_type='AC'")
    _save("2")
    new = _charge(db, 7.4)
    assert db_reader.price_default_charges() == 1
    assert _row(db, untyped)["location_type"] is None
    assert _row(db, unpriced)["cost"] is None
    assert _row(db, new)["cost"] is not None


def test_a_charge_typed_in_without_a_cost_keeps_none(db):
    cid = _charge(db, 7.4)
    db._conn.execute("UPDATE charges SET manual_entry=1 WHERE id=?", (cid,))
    db._conn.commit()
    assert db_reader.price_default_charges() == 0
    assert _row(db, cid)["cost"] is None


# ── the setting ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sent, stored", [("2", "2"), ("1", "1"), ("0", "0"), ("7", "0"), ("on", "1")])
def test_the_route_stores_one_of_three(db, sent, stored):
    _save(sent)
    assert db_reader.get_setting("home_charges_default") == stored


def test_turning_it_on_asks_first():
    import re
    tag = next((b for b in re.findall(r"<button\b[^>]*>", BOX_HTML) if '"home_charges_default":"2"' in b), "")
    assert "hx-confirm=" in tag and "public_default_warn" in tag


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_has_the_words_and_the_warning_names_hpc(lang):
    d = json.loads((ROOT / "web/locales" / f"{lang}.json").read_text(encoding="utf-8"))["translations"]
    assert d.get("public_default_enable") and d.get("public_default_on")
    assert "HPC" in d.get("public_default_warn", "")
