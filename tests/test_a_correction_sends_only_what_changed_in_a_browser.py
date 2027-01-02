"""The edit form of a typed charge sends only the fields changed in it.

It sent all of them, as they were when the card was drawn. A price set with the pencil, or a type set on the
badge, was undone by correcting the time in the form below; 42.357 kWh came back as 42.36."""
import sqlite3
from urllib.parse import parse_qs

from test_a_refusal_says_why_in_a_browser import TYPED, _open, browser, mate, page  # noqa: F401  (fixtures)


def _db(mate, sql, *args):
    conn = sqlite3.connect(mate.db)
    try:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(sql, args)]
        conn.commit()
        return rows
    finally:
        conn.close()


def _save(page, form, path):
    """Saves the form; the fields it sent."""
    with page.expect_request(f"**{path}") as sent:
        form.locator("button[type=submit]").click()
    answer = sent.value.response()
    assert answer.status == 200, answer.text()
    page.wait_for_load_state("load")
    return parse_qs(sent.value.post_data or "", keep_blank_values=True)


def test_a_price_and_a_type_set_after_the_card_was_drawn_stay(page, mate):  # noqa: F811
    _db(mate, "UPDATE charges SET cost=4, cost_manual=1, location_type='AC', energy_added_kwh=42.357 WHERE id=?", TYPED)
    form = _open(page, mate, TYPED, "Edit").locator(f"#cedit-{TYPED} form")
    assert form.locator("input[name=energy]").input_value() == "42.357"
    _db(mate, "UPDATE charges SET cost=7.77, location_type='FAST' WHERE id=?", TYPED)
    form.locator("input[name=end_time]").fill("11:30")
    form.locator("input[name=cost]").fill("4")                  # drawn as 4.00: the same price
    assert _save(page, form, f"/api/charges/{TYPED}/edit") == {"end_date": ["2026-11-10"], "end_time": ["11:30"]}
    row = _db(mate, "SELECT * FROM charges WHERE id=?", TYPED)[0]
    assert (row["cost"], row["location_type"], row["energy_added_kwh"]) == (7.77, "FAST", 42.357)
    assert (row["started_at"], row["ended_at"]) == ("2026-11-10T08:00:00+00:00", "2026-11-10T11:30:00+00:00")
    assert page.errors == []


def test_an_emptied_field_is_sent_as_empty(page, mate):  # noqa: F811
    _db(mate, "UPDATE charges SET start_soc=30, end_soc=60 WHERE id=?", TYPED)
    form = _open(page, mate, TYPED, "Edit").locator(f"#cedit-{TYPED} form")
    form.locator("input[name=start_soc]").fill("")
    form.locator("select[name=charge_type]").select_option("HPC")
    assert _save(page, form, f"/api/charges/{TYPED}/edit") == {"start_soc": [""], "charge_type": ["HPC"]}
    row = _db(mate, "SELECT * FROM charges WHERE id=?", TYPED)[0]
    assert (row["start_soc"], row["end_soc"], row["location_type"]) == (None, 60.0, "HPC")
