"""The demo's record ends at the moment it is seeded, as a real car's does.

Nothing is written after that moment, and the car, charging at home then, is in a charge in progress: the
one its story had under way, or else one begun at the wallbox since, its battery rising from where the story
left it.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

POLLER = Path(__file__).resolve().parent.parent / "poller"
# Its own process, as run.sh starts it, with the clock at `at`.
SEED_AT = """
import sys
from datetime import datetime
sys.path.insert(0, sys.argv[1])
import seed_demo
at = datetime.fromisoformat(sys.argv[2])
class At(datetime):
    @classmethod
    def now(cls, tz=None):
        return at.astimezone(tz) if tz else at.replace(tzinfo=None)
seed_demo.datetime = At
seed_demo.main()
"""


@pytest.mark.parametrize("at", [
    "2026-11-28T03:00:00+00:00",  # during a night's charge
    "2026-11-29T03:00:00+00:00",  # during one after a day parked, the park's samples running on into it
    "2026-11-29T03:45:00+00:00",  # two minutes after it ended, at 03:43
    "2026-11-29T03:50:00+00:00",  # seven minutes after, its settling recorded
    "2026-11-29T04:00:00+00:00",  # a new charge after it
    "2026-11-29T06:00:00+00:00",  # hours after
    "2026-11-24T05:30:00+00:00",  # at dawn, the night's park sampled in the new charge's time
    "2026-11-23T12:00:00+00:00",  # at midday after a night without
])
def test_the_demos_record_ends_when_it_is_seeded_with_a_charge_in_progress(tmp_path, at):
    path = str(tmp_path / "demo.db")
    subprocess.run([sys.executable, "-c", SEED_AT, str(POLLER), at], env={**os.environ, "DB_PATH": path},
                   check=True, capture_output=True)
    con = sqlite3.connect(path)
    assert con.execute("SELECT COUNT(*) FROM positions WHERE recorded_at > ?", (at,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM charges WHERE started_at > ? OR ended_at > ?", (at, at)).fetchone()[0] == 0

    (started, start_soc), = con.execute("SELECT started_at, start_soc FROM charges WHERE ended_at IS NULL").fetchall()
    assert started >= con.execute("SELECT MAX(ended_at) FROM charges").fetchone()[0]
    rows = con.execute("SELECT recorded_at, soc, gear, charging FROM positions ORDER BY recorded_at").fetchall()
    first = next(i for i, r in enumerate(rows) if r[0] >= started)
    during = rows[first:]
    assert len(during) >= 2 and all(r[3] for r in during)
    # The charge goes on from the battery the story left (its first row up to a poll into it), and only up.
    assert during[0][1] == pytest.approx(start_soc, abs=0.2) == pytest.approx(rows[first - 1][1], abs=0.2)
    assert [r[1] for r in during] == sorted(r[1] for r in during)
    # Current into the pack is negative, as the car reports it, on AC and on DC.
    for kind in ("AC", "DC"):
        amps = [a for a, in con.execute(
            "SELECT p.charge_current_a FROM positions p JOIN charges c ON c.charge_type = ? AND p.recorded_at > "
            "c.started_at AND p.recorded_at < COALESCE(c.ended_at, ?) WHERE p.charging = 1 AND "
            "p.charge_current_a IS NOT NULL", (kind, at))]
        assert amps and all(a < 0 for a in amps), kind
    # Since the last charge over, the parked car's battery only drains, as the story left it.
    since = con.execute("SELECT MAX(started_at) FROM charges WHERE ended_at IS NOT NULL").fetchone()[0]
    tail = [r for r in rows if r[0] >= since]
    assert all(b[1] > a[1] - 1 for a, b in zip(tail, tail[1:]) if a[2] == b[2] == "P")
