"""D#513: a drivers log needs, per trip, whether it was business or private, what for, and whom it
visited. They sit with the trip's note — same form, same route — and leave in the trips CSV export,
which is where a log kept at the end of the week is assembled.

Classification is a closed set (business / private / not set): anything else is REFUSED and nothing
is written, so a typo cannot silently turn a business trip into an unclassified one."""
import asyncio
import csv
import io
import sqlite3

import pytest

import db as D
import db_reader
import schema as S

FIELDS = ("classification", "purpose", "business_partner")


def _setup(tmp_path, monkeypatch):
    pdb = D.Database(str(tmp_path / "t.db"))
    pdb.set_battery_capacity(67.0)
    pdb.ensure_vehicle("LVIN0000000000001", "B10", 2025)
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "t.db"))
    for var in ("MATE_AUTH_PASSWORD", "SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    db_reader.set_setting("setup_complete", "1")
    return pdb


def _trip(pdb, tid=1, started="2026-11-20T08:00:00+00:00"):
    pdb._conn.execute(
        "INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, start_soc, end_soc,"
        " efficiency_kwh_100km, duration_min) VALUES (?,1,?,?,20.0,80,70,15.0,30.0)",
        (tid, started, started))
    pdb._conn.commit()
    return tid


def _row(tid):
    return dict(db_reader._get().execute(
        "SELECT note, classification, purpose, business_partner FROM trips WHERE id=?", (tid,)).fetchone())


# ── migration ────────────────────────────────────────────────────────────────────────────────

def test_an_old_database_gets_the_three_columns_and_keeps_its_note(tmp_path):
    """An install from before D#513: trips has its note but none of the three. The migration adds
    them, leaves the existing note alone, and running it twice is harmless."""
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript(S.SCHEMA)
    S.ensure_schema(conn)
    try:
        for c in FIELDS:
            if c in {r[1] for r in conn.execute("PRAGMA table_info(trips)")}:
                conn.execute(f"ALTER TABLE trips DROP COLUMN {c}")
    except sqlite3.OperationalError:            # pragma: no cover - older SQLite
        pytest.skip("SQLite here cannot drop a column")
    conn.execute("INSERT INTO trips (id, vehicle_id, started_at, note) VALUES (7, 1, '2026-01-01', 'old')")
    conn.commit()
    assert not set(FIELDS) & {r[1] for r in conn.execute("PRAGMA table_info(trips)")}

    S.ensure_schema(conn)
    S.ensure_schema(conn)

    assert set(FIELDS) <= {r[1] for r in conn.execute("PRAGMA table_info(trips)")}
    assert conn.execute("SELECT note, classification, purpose, business_partner FROM trips WHERE id=7"
                        ).fetchone() == ("old", None, None, None)


# ── save / read through the route ──────────────────────────────────────────────────────────

def test_the_route_saves_them_with_the_note_and_the_trip_page_shows_them(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import main
    tid = _trip(_setup(tmp_path, monkeypatch))
    with TestClient(main.app) as client:
        r = client.post(f"/api/trips/{tid}/note", data={
            "note": "traffico", "classification": "business",
            "purpose": "  Customer meeting  ", "business_partner": "ACME S.p.A."})
        assert r.status_code == 200
        page = client.get(f"/trips/{tid}").text
    assert _row(tid) == {"note": "traffico", "classification": "business",
                         "purpose": "Customer meeting", "business_partner": "ACME S.p.A."}
    assert 'name="classification"' in page
    assert '<option value="business" selected' in page
    assert 'value="Customer meeting"' in page and 'value="ACME S.p.A."' in page


def test_not_set_clears_them(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import main
    tid = _trip(_setup(tmp_path, monkeypatch))
    with TestClient(main.app) as client:
        client.post(f"/api/trips/{tid}/note", data={"classification": "private", "purpose": "x",
                                                    "business_partner": "y"})
        client.post(f"/api/trips/{tid}/note", data={"classification": "", "purpose": " ",
                                                    "business_partner": ""})
    assert _row(tid) == {"note": None, "classification": None, "purpose": None, "business_partner": None}


def test_purpose_and_partner_are_capped_like_the_note(tmp_path, monkeypatch):
    tid = _trip(_setup(tmp_path, monkeypatch))
    db_reader.save_trip_note(tid, "", classification="business", purpose="p" * 5000,
                             business_partner="b" * 5000)
    row = _row(tid)
    assert len(row["purpose"]) == db_reader.TRIP_LOG_TEXT_MAX
    assert len(row["business_partner"]) == db_reader.TRIP_LOG_TEXT_MAX


def test_a_classification_outside_the_set_is_refused_and_nothing_is_written(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import main
    tid = _trip(_setup(tmp_path, monkeypatch))
    db_reader.save_trip_note(tid, "kept", classification="private")
    with TestClient(main.app) as client:
        r = client.post(f"/api/trips/{tid}/note", data={
            "note": "overwritten?", "classification": "busines", "purpose": "typo"})
    assert r.status_code == 400
    assert "✗" in r.text
    assert _row(tid) == {"note": "kept", "classification": "private", "purpose": None,
                         "business_partner": None}


# ── the CSV export ─────────────────────────────────────────────────────────────────────────

def test_the_trips_csv_carries_the_three_columns(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    import main
    pdb = _setup(tmp_path, monkeypatch)
    _trip(pdb, 1, "2026-11-20T08:00:00+00:00")
    _trip(pdb, 2, "2026-11-21T08:00:00+00:00")
    db_reader.save_trip_note(1, "", classification="business", purpose="Site visit",
                             business_partner="=Rossi srl")
    reader = csv.DictReader(io.StringIO(asyncio.run(main.export_trips_csv()).body.decode()))
    assert set(FIELDS) <= set(reader.fieldnames)
    rows = {r["id"]: r for r in reader}
    assert (rows["1"]["classification"], rows["1"]["purpose"]) == ("business", "Site visit")
    assert rows["1"]["business_partner"] == "'=Rossi srl"          # a formula stays text
    assert (rows["2"]["classification"], rows["2"]["purpose"], rows["2"]["business_partner"]) == ("", "", "")
