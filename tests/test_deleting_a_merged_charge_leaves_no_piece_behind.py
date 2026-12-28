"""Deleting a merged charge deletes every piece of it, as deleting a merged trip does (#558, @mrskizzex).

Only the first row was deleted. The others kept pointing at it, so the Charges page never listed them and
nothing could delete them, while the cost per 100 km counted them («price missing on 1 of 30 charges» beside
29 charges) and the energy in the battery added them up. Mate joins the pieces of a charge the wallbox paused
by itself, so this reached people who never merged anything. A piece left behind by an older version comes
back as a charge of its own: nothing is lost, and it can be seen and deleted.
"""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

import db as poller_db
import db_reader

T0 = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)


@pytest.fixture
def mate(tmp_path, monkeypatch):
    path = str(tmp_path / "c.db")
    poller_db.Database(path).close()
    con = sqlite3.connect(path)
    con.execute("INSERT INTO vehicles (id, vin) VALUES (1, 'V1')")
    con.execute("INSERT INTO trips (vehicle_id, started_at, ended_at, distance_km, duration_min, start_soc, end_soc)"
                " VALUES (1, ?, ?, 100, 60, 90, 40)", (_at(-600), _at(-540)))
    # 5 on its own; 6, 7 and 8 one plug-in in three pieces, the last two without a price.
    for cid, start, soc, cost, parent in ((5, -300, 20, 3.0, None), (6, 0, 50, 2.0, None), (7, 70, 60, None, 6), (8, 140, 70, None, 6)):
        con.execute("INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh,"
                    " charge_type, location_type, cost, merged_into_id) VALUES (?,1,?,?,?,?,3.6,'AC','HOME',?,?)",
                    (cid, _at(start), _at(start + 60), soc, soc + 10, cost, parent))
    con.commit()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    yield con
    con.close()


def _at(minutes):
    return (T0 + timedelta(minutes=minutes)).isoformat()


def _ids(con):
    return [r[0] for r in con.execute("SELECT id FROM charges ORDER BY id")]


def _agree(shown):
    """The list, the cost card and the energy total speak of the same charges."""
    assert [c["id"] for c in db_reader.get_charges()] == shown
    assert db_reader.cost_per_100km()["total_charges"] == len(shown)
    stats = db_reader.get_charge_stats()
    assert stats["battery_kwh"] == pytest.approx(stats["total_kwh"])


def test_every_piece_goes_with_the_charge(mate):
    _agree([6, 5])
    assert db_reader.delete_charge(6) is True
    assert _ids(mate) == [5]
    _agree([5])


def test_a_charge_on_its_own_takes_nothing_else_with_it(mate):
    assert db_reader.delete_charge(5) is True
    assert _ids(mate) == [6, 7, 8]
    assert db_reader.delete_charge(5) is False


def test_the_pieces_an_older_version_left_behind_come_back(mate):
    mate.execute("DELETE FROM charges WHERE id = 6")          # what 5.15.0 and before did
    mate.commit()
    assert db_reader.repair_charge_pieces_left_behind() == 2
    _agree([8, 7, 5])
    assert db_reader.repair_charge_pieces_left_behind() == 0


def test_the_repair_leaves_a_whole_charge_joined(mate):
    assert db_reader.repair_charge_pieces_left_behind() == 0
    _agree([6, 5])


def test_the_repair_runs_when_mate_starts():
    import pathlib
    main = (pathlib.Path(__file__).resolve().parents[1] / "web" / "main.py").read_text(encoding="utf-8")
    assert "\n_repair_charge_pieces_left_behind()\n" in main
