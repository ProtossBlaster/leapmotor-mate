"""The forms that correct a charge send only the fields changed in them.

The edit of a typed charge sent all of them, as they were when the card was drawn. A price set with the pencil, or a type set on the
badge, was undone by correcting the time in the form below; 42.357 kWh came back as 42.36. The start of a recovered
charge came back without its seconds, and so before the span it has to stay in."""
import sqlite3
from urllib.parse import parse_qs

from test_a_refusal_says_why_in_a_browser import RECOVERED, TYPED, _open, browser, mate, page  # noqa: F401  (fixtures)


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


def test_the_end_of_a_recovered_charge_can_be_corrected_alone(page, mate):  # noqa: F811
    start = "2026-11-20T22:00:42.512000+00:00"
    _db(mate, "UPDATE charges SET started_at=?, ended_at='2026-11-21T03:00:08+00:00' WHERE id=?", start, RECOVERED)
    form = _open(page, mate, RECOVERED, "Correct the times").locator(f"#ctimes-{RECOVERED} form")
    form.locator("input[name=end_time]").fill("02:30")
    assert _save(page, form, f"/api/charges/{RECOVERED}/times") == {"end_date": ["2026-11-21"], "end_time": ["02:30"]}
    row = _db(mate, "SELECT * FROM charges WHERE id=?", RECOVERED)[0]
    assert (row["started_at"], row["ended_at"]) == (start, "2026-11-21T02:30:00+00:00")
    assert page.errors == []
