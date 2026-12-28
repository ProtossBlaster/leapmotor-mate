"""Put poller/ and web/ on sys.path so tests can import their modules by bare name
(the two dirs are separate import roots in the container, mirrored here) — and keep the suite's
database out of whatever directory it happens to be run from."""
import os
import pathlib
import sys
import tempfile

import no_internet  # noqa: F401 — before web/main.py starts its threads at import

ROOT = pathlib.Path(__file__).resolve().parent.parent
for _d in ("poller", "web"):
    p = str(ROOT / _d)
    if p not in sys.path:
        sys.path.insert(0, p)

# `db_reader.DB_PATH` and `Database()` default to a RELATIVE "leapmotor_mate.db", so a test that
# forgets to point them somewhere opens whatever sits in the current directory. Running the suite
# from the repo, 30 files created and wrote a 610 KB database there; run from a folder holding a
# real Mate database — a bind-mount, a copy taken for triage — the same tests would write into
# that one. Set at session start, and NOT in a fixture, because it has to be true before the first
# import: db_reader reads the variable at module level, once. `setdefault` leaves an explicit
# DB_PATH alone, which is how a test that wants a specific file still gets it.
# → tests/test_the_suite_never_writes_into_the_working_directory.py
def pytest_sessionstart(session):
    # A controller that hands tests to workers ("dsession", registered by xdist at configure) imports
    # nothing itself, and a file chosen there would reach every worker. Every other process chooses.
    if not session.config.pluginmanager.hasplugin("dsession"):
        os.environ.setdefault("DB_PATH", str(pathlib.Path(tempfile.mkdtemp(prefix="mate-suite-")) / "leapmotor_mate.db"))
        # web/main.py starts six background sweepers at import. In the suite they outlive the test
        # that imported main and read whatever file a LATER test has pointed db_reader.DB_PATH at: a
        # tick inside a restore test held a second connection on its backup, so the WAL was never
        # folded into it ("missing tables", CI on 1b6d931). Marked as started, they never start.
        # After the DB_PATH line above: these import db_reader, which reads it once.
        # → tests/test_the_suite_runs_no_background_sweeper.py
        import charge_pricing
        import ec_enrich
        import efftemp_trend
        import elevation_enrich
        import place_lookup
        import trip_weather
        for sweeper in (charge_pricing, ec_enrich, efftemp_trend, elevation_enrich, place_lookup, trip_weather):
            sweeper._bg_started = True

# Whatever databases were sitting in the repository when the suite started, and when they were last
# written. A test compares against this: the suite must leave every one of them untouched, because
# one of them might be somebody's real data.
DB_FILES_AT_START = {p.name: p.stat().st_mtime for p in ROOT.glob("*.db")}
