"""#188 (@adoewa): a charge you TYPED IN can be corrected — times, SoC, energy, cost.

Two things had to be true before the form could exist. Mate has to know which rows were typed,
and `location_type='MANUAL'` cannot answer that: it doubles as the COST BASIS a user picks to
type the price of a real, measured session. Gating on it would have handed out the timestamps and
SoC the car reported, to be rewritten by a form. Hence `manual_entry`, and hence the second half
of these tests, which check what the edit REFUSES rather than what it changes.

The other half is the display: a typed-in charge carries no SoC, and the card used to draw the
missing value as a measured `0.0% → 0.0%` with a yellow `+0.0%` beside it.

Poller schema + db_reader on a tmp DB → CI-safe.
"""
import pathlib
import sqlite3

import pytest

import db as D
import db_reader

TEMPLATES = pathlib.Path(__file__).resolve().parent.parent / "web" / "templates"


def _setup(tmp_path, monkeypatch):
    pdb = D.Database(str(tmp_path / "t.db"))
    pdb.set_battery_capacity(67.0)
    pdb.ensure_vehicle("LVIN0000000000001", "C10", 2025)
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "t.db"))
    return pdb


def _row(pdb, cid):
    return pdb._conn.execute("SELECT * FROM charges WHERE id=?", (cid,)).fetchone()


def _measured(pdb, cid, location_type=None):
    """A charge the poller recorded: it has telemetry — lat/lon at the start, duration and peak
    power at the end. `location_type` is free to be anything the user picked, MANUAL included."""
    pdb._conn.execute(
        "INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc,"
        " energy_added_kwh, duration_min, latitude, longitude, max_power_kw, charge_type,"
        " location_type, cost) VALUES (?,1,'2026-07-02T04:45:00+00:00','2026-07-02T06:15:00+00:00',"
        " 40,72,20.5,90.0,45.46,9.19,7.4,'AC',?,12.5)", (cid, location_type))
    pdb._conn.commit()


# ── the marker ───────────────────────────────────────────────────────────────
def test_migration_adds_manual_entry_column(tmp_path):
    pdb = D.Database(str(tmp_path / "t.db"))
    cols = {r[1] for r in pdb._conn.execute("PRAGMA table_info(charges)").fetchall()}
    assert "manual_entry" in cols


def test_typed_in_charge_is_marked(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-05-01T12:00:00", 24.5, cost=6.0)
    assert _row(pdb, cid)["manual_entry"] == 1


def test_measured_charge_tagged_manual_for_its_cost_is_not_marked(tmp_path, monkeypatch):
    """The whole reason the column exists. Picking "Manual" on the badge means "I'll type the
    price" — it must never make the car's own timestamps editable."""
    pdb = _setup(tmp_path, monkeypatch)
    _measured(pdb, 7, location_type="MANUAL")
    assert (_row(pdb, 7)["manual_entry"] or 0) == 0


def test_backfill_marks_old_typed_rows_and_leaves_measured_ones(tmp_path):
    """Existing installs have no marker, so the migration reconstructs it from the signature a
    typed-in row has always had. @adoewa's imported history has to come out marked, and the
    charge he tagged MANUAL to type its price has to come out unmarked."""
    path = str(tmp_path / "t.db")
    pdb = D.Database(path)
    # Simulate a pre-#188 database: drop the marker and write both kinds of row without it.
    pdb._conn.execute("ALTER TABLE charges RENAME TO charges_old")
    cols = [r[1] for r in pdb._conn.execute("PRAGMA table_info(charges_old)").fetchall()]
    keep = [c for c in cols if c != "manual_entry"]
    pdb._conn.execute(f"CREATE TABLE charges AS SELECT {', '.join(keep)} FROM charges_old")
    pdb._conn.execute("DROP TABLE charges_old")
    pdb._conn.execute(
        "INSERT INTO charges (id, vehicle_id, started_at, ended_at, energy_added_kwh,"
        " charge_type, location_type, cost) VALUES"
        " (1,1,'2026-07-02T04:45:00+00:00','2026-07-02T04:45:00+00:00',46.3,'AC','MANUAL',14.0)")
    pdb._conn.execute(
        "INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc,"
        " energy_added_kwh, duration_min, latitude, longitude, max_power_kw, charge_type,"
        " location_type, cost) VALUES (2,1,'2026-07-03T04:45:00+00:00','2026-07-03T06:15:00+00:00',"
        " 40,72,20.5,90.0,45.46,9.19,7.4,'AC','MANUAL',12.5)")
    pdb._conn.commit()
    pdb._conn.close()

    reopened = D.Database(path)        # the migration runs here
    rows = {r["id"]: r["manual_entry"] for r in
            reopened._conn.execute("SELECT id, manual_entry FROM charges").fetchall()}
    assert rows[1] == 1                # typed in: MANUAL basis and no telemetry at all
    assert (rows[2] or 0) == 0         # measured: has lat/lon, duration and peak power


# ── the edit ─────────────────────────────────────────────────────────────────
def test_edit_rewrites_every_field(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 46.3, cost=14.0, charge_type="AC")
    assert db_reader.update_manual_charge(
        cid, "2026-07-02T04:45:00+00:00", 41.0, cost=12.30, charge_type="DC",
        ended_at="2026-07-02T06:15:00+00:00", start_soc=18.0, end_soc=80.0) is None
    r = _row(pdb, cid)
    assert r["energy_added_kwh"] == 41.0
    assert r["cost"] == 12.30
    assert r["charge_type"] == "DC"
    assert r["ended_at"] == "2026-07-02T06:15:00+00:00"
    assert (r["start_soc"], r["end_soc"]) == (18.0, 80.0)


def test_edit_refuses_a_measured_charge(tmp_path, monkeypatch):
    """Even when it carries the MANUAL cost basis — the guard is the marker, not the basis."""
    pdb = _setup(tmp_path, monkeypatch)
    _measured(pdb, 7, location_type="MANUAL")
    before = dict(_row(pdb, 7))
    assert db_reader.update_manual_charge(7, "2020-01-01T00:00:00+00:00", 999.0,
                                          start_soc=1.0, end_soc=2.0) == "charge_edit_not_manual"
    after = dict(_row(pdb, 7))
    assert after == before             # nothing moved


def test_an_edit_leaves_what_it_does_not_name(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:12+00:00", 42.357, cost=14.0, ended_at="2026-07-02T06:15:33+00:00",
                                      charge_type="HPC", start_soc=18.0, end_soc=80.0, odometer_km=5000)
    before = dict(_row(pdb, cid))
    assert db_reader.update_manual_charge(cid) is None
    assert dict(_row(pdb, cid)) == before
    assert db_reader.update_manual_charge(cid, end_soc=81.0) is None
    assert dict(_row(pdb, cid)) == {**before, "end_soc": 81.0}


def test_an_edit_of_one_time_keeps_the_other(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:12+00:00", 20.0, ended_at="2026-07-02T06:15:12+00:00")
    db_reader.update_manual_charge(cid, started_at="2026-07-02T05:15:12+00:00")
    r = _row(pdb, cid)
    assert (r["ended_at"], r["duration_min"]) == ("2026-07-02T06:15:12+00:00", 60.0)
    assert db_reader.update_manual_charge(cid, started_at="2026-07-02T07:00:00+00:00") == "charge_times_order"
    assert dict(_row(pdb, cid)) == dict(r)
    db_reader.update_manual_charge(cid, ended_at=None)          # the end is not known: it follows the start
    db_reader.update_manual_charge(cid, started_at="2026-07-02T07:00:00+00:00")
    r = _row(pdb, cid)
    assert (r["ended_at"], r["duration_min"]) == ("2026-07-02T07:00:00+00:00", None)


def test_a_price_mate_computed_follows_the_edit_and_a_typed_one_does_not(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    for key, price in (("price_ac_kwh", 0.20), ("price_hpc_kwh", 0.60)):
        db_reader.update_charge_price(key, price)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 10.0, cost=9.0)
    def paid():
        r = _row(pdb, cid)
        return r["cost"], r["cost_manual"]
    db_reader.update_manual_charge(cid, energy_kwh=20.0)
    assert paid() == (9.0, 1)
    db_reader.set_charge_cost(cid, None)                        # the pencil's reset: Mate's own price
    assert paid() == (4.0, 0)
    db_reader.update_manual_charge(cid, energy_kwh=30.0)
    assert paid() == (6.0, 0)
    db_reader.update_manual_charge(cid, charge_type="HPC")
    assert paid() == (18.0, 0)
    db_reader.update_manual_charge(cid, end_soc=80.0)
    assert paid() == (18.0, 0)
    db_reader.update_manual_charge(cid, cost=7.77, energy_kwh=40.0)     # typed: a later change of the type keeps it
    assert paid() == (7.77, 1)
    db_reader.update_charge_type(cid, "AC")
    assert paid() == (7.77, 1)


def test_an_edit_and_its_price_are_saved_together_or_not_at_all(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    db_reader.update_charge_price("price_ac_kwh", 0.50)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 10.0)
    db_reader.set_charge_cost(cid, None)
    before = dict(_row(pdb, cid))
    pdb._conn.execute("CREATE TRIGGER no_price BEFORE UPDATE OF cost ON charges BEGIN SELECT RAISE(ABORT, 'x'); END")
    pdb._conn.commit()
    with pytest.raises(sqlite3.Error):
        db_reader.update_manual_charge(cid, energy_kwh=30.0)
    assert dict(_row(pdb, cid)) == before


def test_a_start_moved_earlier_is_priced_over_the_whole_charge(tmp_path, monkeypatch):
    """The price is read while the charge is still stored with its old start: that one is no next charge."""
    import ha_client
    pdb = _setup(tmp_path, monkeypatch)
    db_reader.update_charge_price("price_home_kwh", 0.50)
    monkeypatch.setattr(db_reader, "get_cost_config", lambda: {"modes": {"HOME": "custom_kwh"}})
    monkeypatch.setattr(db_reader, "get_custom_kwh_entity_for", lambda ctype: "sensor.bought")
    asked = []
    monkeypatch.setattr(ha_client, "get_history", lambda eid, lo, hi: asked.append((lo, hi)) or [(0.0, 8.0)])
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 10.0, ended_at="2026-07-02T08:00:00+00:00", charge_type="HOME")
    db_reader.set_charge_cost(cid, None)
    db_reader.update_manual_charge(cid, started_at="2026-07-02T03:00:00+00:00")
    assert asked[-1] == ("2026-07-02T03:00:00+00:00", "2026-07-02T08:00:00+00:00")
    assert _row(pdb, cid)["cost"] == 4.0


def test_the_poller_can_write_while_an_edit_waits_for_its_price(tmp_path, monkeypatch):
    """Home Assistant may take eight seconds to answer, and the poller gives up on a locked database after five."""
    import ha_client
    pdb = _setup(tmp_path, monkeypatch)
    db_reader.update_charge_price("price_home_kwh", 0.50)
    monkeypatch.setattr(db_reader, "get_cost_config", lambda: {"modes": {"HOME": "custom_kwh"}})
    monkeypatch.setattr(db_reader, "get_custom_kwh_entity_for", lambda ctype: "sensor.bought")
    monkeypatch.setattr(ha_client, "get_history", lambda *a: [(0.0, 8.0)])
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 10.0, ended_at="2026-07-02T08:00:00+00:00", charge_type="HOME")
    db_reader.set_charge_cost(cid, None)

    def answer(*_):
        with sqlite3.connect(tmp_path / "t.db", timeout=0.1) as other:          # a price typed with the pencil
            other.execute("UPDATE charges SET cost=7.77, cost_manual=1 WHERE id=?", (cid,))
        return [(0.0, 8.0)]
    monkeypatch.setattr(ha_client, "get_history", answer)
    assert db_reader.update_manual_charge(cid, energy_kwh=30.0) is None
    r = _row(pdb, cid)
    assert (r["energy_added_kwh"], r["cost"], r["cost_manual"]) == (30.0, 7.77, 1)


def test_a_free_charge_at_home_moved_elsewhere_is_no_longer_free(tmp_path, monkeypatch):
    """As when the type is picked on the badge."""
    pdb = _setup(tmp_path, monkeypatch)
    db_reader.update_charge_price("price_hpc_kwh", 0.60)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 10.0, charge_type="HOME")
    pdb._conn.execute("UPDATE charges SET is_free=1, cost=0, cost_manual=0 WHERE id=?", (cid,))
    pdb._conn.commit()
    db_reader.update_manual_charge(cid, charge_type="HPC")
    assert (_row(pdb, cid)["is_free"], _row(pdb, cid)["cost"]) == (0, 6.0)


def test_a_merged_charge_is_not_edited(tmp_path, monkeypatch):
    """Its card shows the sums of the pieces, and the form sent them back: 10 + 5 kWh became 15 + 5 by a save
    that changed nothing, and splitting the charge again did not undo it."""
    pdb = _setup(tmp_path, monkeypatch)
    first = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 10.0, cost=4.0, ended_at="2026-07-02T05:45:00+00:00")
    second = db_reader.add_manual_charge("2026-07-02T05:50:00+00:00", 5.0, cost=2.0, ended_at="2026-07-02T06:45:00+00:00")
    assert db_reader.merge_charges(first, second)["ok"]
    before = [dict(_row(pdb, c)) for c in (first, second)]
    for cid in (first, second):                 # a form left open from before the merge can send either
        assert db_reader.update_manual_charge(cid, "2026-07-02T04:45:00+00:00", 15.0, cost=6.0) == "charge_times_merged"
    assert [dict(_row(pdb, c)) for c in (first, second)] == before


def test_end_time_gives_the_card_a_duration(tmp_path, monkeypatch):
    """An end time the user finally gets to enter has to produce the ⏱ duration too, or the card
    prints two times with nothing between them."""
    pdb = _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 46.3)
    assert _row(pdb, cid)["duration_min"] is None          # no end given → no span
    db_reader.update_manual_charge(cid, "2026-07-02T04:45:00+00:00", 46.3,
                                   ended_at="2026-07-02T06:15:00+00:00")
    assert _row(pdb, cid)["duration_min"] == 90.0


def test_no_end_means_no_invented_duration(tmp_path, monkeypatch):
    pdb = _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-07-02T04:45:00+00:00", 46.3,
                                      ended_at="2026-07-02T06:15:00+00:00")
    assert _row(pdb, cid)["duration_min"] == 90.0
    db_reader.update_manual_charge(cid, "2026-07-02T04:45:00+00:00", 46.3, ended_at=None)
    r = _row(pdb, cid)
    assert r["duration_min"] is None
    assert r["ended_at"] == r["started_at"]     # still "ended" so it counts in the totals


def test_edited_charge_still_counts_in_the_totals(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    cid = db_reader.add_manual_charge("2026-05-01T12:00:00", 24.5, cost=6.0)
    db_reader.update_manual_charge(cid, "2026-05-01T12:00:00", 30.0, cost=9.0)
    s = db_reader.get_stats_summary()
    assert s["charge_count"] == 1
    assert abs((s["total_kwh_charged"] or 0) - 30.0) < 0.01
    assert abs((s["total_cost"] or 0) - 9.0) < 0.01


# ── the display (#188, second half) ──────────────────────────────────────────
jinja2 = pytest.importorskip("jinja2", reason="needs jinja2 to render the partial")


def _card(**over):
    c = {"id": 1, "started_at": "2026-07-02T06:45:00+02:00", "ended_at": "2026-07-02T06:45:00+02:00",
         "start_soc": None, "end_soc": None, "energy_added_kwh": 46.3, "cost": 14.0,
         "duration_min": None, "max_power_kw": None, "charge_type": "AC", "location_type": "MANUAL",
         "manual_entry": 1, "ac_energy_kwh": None, "is_free": 0, "reconstructed": 0, "note": ""}
    c.update(over)
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), autoescape=True)
    env.filters["money"] = lambda v: f"{v:.2f} €"
    env.filters["dec"] = lambda v, n=1: "\u2014" if v is None else f"{float(v):.{n}f}"
    env.filters["end_time"] = lambda end, start: end[11:16]
    return env.get_template("partials/charge_card.html").render(
        # `gross_kwh_ok` is a template GLOBAL in the app (templates.env.globals), not a route
        # variable — that is what stopped the pencil vanishing from the day drawer. A test
        # environment has to mirror it, or the card renders against a Jinja that does not
        # have it.
        gross_kwh_ok=lambda: True,
        charge_energy=db_reader.charge_energy_view, charge_is_dc=db_reader.charge_is_dc,
        billed_kwh=db_reader._billed_kwh,
        billed_basis=db_reader.billed_basis,
        solar_kwh_ok=lambda: True, solar_mode_on=lambda: False,
        # The price box is labelled in the reader's own money, so every context that
        # renders this card carries the currency — including the four routes that did not.
        currency=db_reader.CURRENCIES["EUR"],
        c=c, t=lambda k: k, charge_types=db_reader.CHARGE_TYPES,
        fmt_dur=lambda v: "—" if v is None else f"{v:.0f} min")


def test_missing_soc_is_not_drawn_as_zero(tmp_path, monkeypatch):
    """@adoewa's screenshot: SOC 0.0% → 0.0%, +0.0%, on a charge that never carried a SoC.
    Correct values, invented measurement."""
    out = _card()
    assert "0.0%" not in out
    assert "+0.0" not in out
    assert "soc_unknown_hint" in out          # the em dash carries the explanation
    assert "soc-bar" not in out               # and no gain bar is painted


def test_known_soc_still_shows_the_numbers_and_the_bar(tmp_path, monkeypatch):
    out = _card(start_soc=18.0, end_soc=80.0)
    assert "18.0%" in out and "80.0%" in out
    assert "+62.0" in out
    assert "soc-bar" in out


def test_a_real_zero_soc_is_still_shown(tmp_path, monkeypatch):
    """0 is a legitimate reading — only None is unknown. `or 0` could not tell them apart, which
    is exactly how the invented value got in."""
    out = _card(start_soc=0.0, end_soc=12.0)
    assert "0.0%" in out and "12.0%" in out
    assert "soc_unknown_hint" not in out


def test_edit_form_is_offered_on_a_typed_in_charge(tmp_path, monkeypatch):
    out = _card()
    assert 'hx-post="api/charges/1/edit"' in out
    for field in ('name="date"', 'name="time"', 'name="end_date"', 'name="end_time"',
                  'name="energy"', 'name="cost"', 'name="start_soc"', 'name="end_soc"',
                  'name="charge_type"'):
        assert field in out


def test_edit_form_is_absent_on_a_measured_charge(tmp_path, monkeypatch):
    """The UI must not offer what the backend would refuse."""
    out = _card(manual_entry=0, start_soc=40.0, end_soc=72.0, duration_min=90.0)
    assert "/edit" not in out
    assert 'name="start_soc"' not in out


def test_edit_form_is_absent_on_a_merged_charge():
    assert "/edit" not in _card(is_merged=True, merged_count=2)


def test_edit_form_is_prefilled_with_what_is_there(tmp_path, monkeypatch):
    out = _card(start_soc=18.0, end_soc=80.0, ended_at="2026-07-02T08:15:00+02:00")
    assert 'value="2026-07-02"' in out         # date
    assert 'value="06:45"' in out              # start time
    assert 'value="08:15"' in out              # end time, since it differs from the start
    assert 'value="46.3"' in out               # energy
    assert 'value="18.0"' in out and 'value="80.0"' in out


def test_absent_end_is_not_prefilled_as_the_start(tmp_path, monkeypatch):
    """add_manual_charge stores ended_at = started_at when no end is known. Showing that back as
    an end time would turn "unknown" into a claim the charge lasted zero minutes."""
    out = _card()                              # started_at == ended_at
    assert out.count('value="06:45"') == 1     # the start only
