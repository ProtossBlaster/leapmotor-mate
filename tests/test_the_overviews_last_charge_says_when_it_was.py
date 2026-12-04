"""The Overview's Last charge card says when the charge was.

Its first line is the day and the times, as the charge's row on Charges says them: the local day,
then start → end, the end with its own day when the charge ran past midnight. A charge typed in
without an end has only its start, and one whose start is no date Mate can read has no such line.
"""
import re
import sqlite3

import db_reader
import pytest

pytest.importorskip("fastapi", reason="web.main needs fastapi (absent in the minimal CI env)")

from test_a_typed_charge_needs_a_date_mate_can_read import mate  # noqa: E402,F401  (the fixture)


def _lines(client):
    """The lines of the Last charge card above its energy, tags removed."""
    card = client.get("/").text.split('<a href="charges" class="text-brand', 1)[1].split("Energy", 1)[0]
    return " ".join(re.sub(r"<[^>]+>", " ", card.split(">", 1)[1]).split()).removeprefix("All →").strip()


def _charge(path, started, ended, zone="Europe/Warsaw"):
    con = sqlite3.connect(path)
    con.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('timezone', ?)", (zone,))
    con.execute("INSERT INTO charges (vehicle_id, started_at, ended_at, energy_added_kwh, start_soc, end_soc)"
                " VALUES (1, ?, ?, 12.0, 40, 60)", (started, ended))
    con.commit()
    con.close()


def test_it_says_the_local_day_and_the_times(mate):
    path, client = mate
    _charge(path, "2026-12-03T09:10:00+00:00", "2026-12-03T11:40:00+00:00")
    assert _lines(client) == "03 Dec 2026 10:10 → 12:40"


def test_an_end_on_another_day_carries_its_day(mate):
    path, client = mate
    _charge(path, "2026-12-03T20:10:00+00:00", "2026-12-04T04:40:00+00:00")
    assert _lines(client) == "03 Dec 2026 21:10 → 04 Dec 05:40"


def test_a_charge_typed_in_without_an_end_has_only_its_start(mate):
    _, client = mate
    db_reader.add_manual_charge("2026-03-20T11:35:00+00:00", 19.81, charge_type="DC")
    assert _lines(client) == "20 Mar 2026 11:35"


@pytest.mark.parametrize("started", ["72026-03-20T11:35:00", None])
def test_a_start_that_is_no_date_leaves_the_line_out(mate, started):
    """A row stored with an unreadable year, or with no start: the card still says the rest."""
    path, client = mate
    _charge(path, started, "2026-03-20T12:00:00+00:00", zone="UTC")
    assert _lines(client) == ""
    assert "+12.0 kWh" in client.get("/").text


def test_an_end_that_is_no_date_is_left_out(mate):
    path, client = mate
    _charge(path, "2026-03-20T12:35:00+00:00", "72026-03-20T13:40:00", zone="UTC")
    assert _lines(client) == "20 Mar 2026 12:35"
