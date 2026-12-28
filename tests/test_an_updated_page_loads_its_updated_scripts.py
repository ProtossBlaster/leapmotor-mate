"""A browser keeps a script it has already loaded for a time it chooses itself, so after an update a page could run
with the script of the version before: its charts lost the buttons the new page expects the script to make. The
address of each of Mate's own scripts carries a digest of the file, so a changed script is one the browser has not
seen."""
import hashlib
import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
from fastapi.testclient import TestClient

import db_reader

STATIC = Path(__file__).resolve().parents[1] / "web" / "static"


def test_the_address_of_a_script_follows_its_content(tmp_path, monkeypatch):
    import schema
    import sqlite3
    db = tmp_path / "mate.db"
    with sqlite3.connect(db) as conn:
        schema.ensure_schema(conn)
        conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1, 'TESTVIN0000000001', 'B10')")
        conn.execute("INSERT INTO settings (key, value) VALUES ('setup_complete', '1')")
    monkeypatch.setattr(db_reader, "DB_PATH", str(db))
    import main

    client = TestClient(main.app)
    address = re.search(r'src="(static/band-chart\.js\?v=(\w+))"', client.get("/charges").text)
    assert address, "the script's address stays the same when the script changes"
    script = client.get("/" + address[1])
    assert script.status_code == 200 and script.content == (STATIC / "band-chart.js").read_bytes()
    assert hashlib.sha256(script.content).hexdigest().startswith(address[2])
