"""A day's cost, a month's cost — with the petrol in them (@michapr, beta #11, 05/08/26).

*"Sorry..... but now is missing right costs.... 8.3 litres and 3.5 kWh used - should be more as
0.05€"* — his 28 July read **129 km · 8.3 L · 0.08 €**, and his July strip **416 km · 9.6 L · 9.02 €**
against the ~33 € he worked out by hand.

Neither figure was broken today. `_totals_add` has summed `trip["cost"]` since long before, and the
code says what that field is in its own comment: *"`cost` stays the electric line"*. The petrol lives
in `fuel_cost`, and the sum of the two — `cost_total` — has existed since **v3.2.0** and was read in
exactly **one** place: the trip detail page. Open a trip and the number was right; look at the day,
the month or the calendar and you saw the electric half alone.

What changed is that we put the LITRES next to it (v3.6.9). "8.3 L" beside "0.08 €" is unreadable in
a way that "0.08 €" on its own never was — the defect did not appear, it became visible.

On a BEV nothing moves: `fuel_cost` is None there, so `cost_total` IS `cost`.
"""
import db as D
import db_reader
import pytest


@pytest.fixture
def reev(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db")
    pdb = D.Database(path)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    pdb._conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,'V','B10')")
    pdb.set_setting("is_reev", "1")
    pdb._conn.commit()
    return pdb


def _trip(cost=None, fuel_cost=None, km=100.0, eff=None, fuel_l=None):
    """A trip as `get_trips` hands it to the folders — the shape the totals actually see."""
    return {"distance_km": km, "efficiency_kwh_100km": eff, "regen_kwh": 0.0,
            "cost": cost, "fuel_cost": fuel_cost, "fuel_used_l": fuel_l,
            "cost_total": round(sum(c for c in (cost, fuel_cost) if c is not None), 2)
                          if (cost is not None or fuel_cost is not None) else None}


# ── the day and the month ────────────────────────────────────────────────────

def test_a_days_cost_includes_the_petrol(reev):
    """His 28 July in miniature: a battery hop that cost 0.08 € and a generator drive that burned
    8.3 L at 1.93 €/L. The day is not 0.08 €."""
    t = db_reader.trips_totals([
        _trip(cost=0.08, km=2.0, eff=15.0),
        _trip(cost=None, fuel_cost=16.02, km=127.0, fuel_l=8.3),
    ])
    assert t["cost"] == pytest.approx(16.10, abs=0.01)


def test_a_bev_day_is_untouched(reev):
    """No fuel_cost anywhere, so the total is exactly what it always was."""
    t = db_reader.trips_totals([_trip(cost=3.50, km=100.0, eff=15.0),
                                _trip(cost=1.25, km=40.0, eff=14.0)])
    assert t["cost"] == pytest.approx(4.75, abs=0.01)


def test_a_trip_with_petrol_and_no_electricity_still_counts(reev):
    """The generator trip has NO efficiency, so Mate stores no electric cost for it — which is why
    the day could come out at pennies while the tank emptied."""
    t = db_reader.trips_totals([_trip(cost=None, fuel_cost=16.02, km=127.0, fuel_l=8.3)])
    assert t["cost"] == pytest.approx(16.02, abs=0.01)


def test_a_trip_with_neither_adds_nothing(reev):
    t = db_reader.trips_totals([_trip(km=40.0)])
    assert t["cost"] is None


# ── the same trips, read from a database ─────────────────────────────────────

def _seed(reev, tid, day, ec_kwh=None, litres=None):
    reev._conn.execute(
        "INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, duration_min, start_soc, end_soc, ec_kwh,"
        " ec_stable, fuel_start_l, fuel_end_l) VALUES (?, 1, ?, ?, 50, 60, 60, 50, ?, 1, 40, ?)",
        (tid, f"2026-07-{day:02d}T10:00:00+00:00", f"2026-07-{day:02d}T11:00:00+00:00", ec_kwh, 40 - (litres or 0)))
    reev._conn.commit()


def _charge(reev, day, cost):
    reev._conn.execute(
        "INSERT INTO charges (vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh, cost)"
        " VALUES (1, ?, ?, 20, 80, 40, ?)", (f"2026-07-{day:02d}T01:00:00+00:00", f"2026-07-{day:02d}T05:00:00+00:00", cost))
    reev._conn.commit()


def test_the_calendar_adds_the_petrol_to_the_electricity(reev):
    _charge(reev, 1, 8.0)                                       # 0.20 a kWh
    db_reader.add_fuel_purchase("2026-07-02T08:00:00+00:00", 20, price_per_l=2.0)
    _seed(reev, 1, 5, ec_kwh=10, litres=3)
    assert db_reader.get_trip_detail(1)["cost_total"] == pytest.approx(8.0)
    assert db_reader.get_trips_calendar_month(2026, 7)["total"]["cost"] == pytest.approx(8.0)


def test_a_refuel_that_names_no_car_prices_the_trip_in_the_lists_too(reev):
    db_reader.add_fuel_purchase("2026-07-02T08:00:00+00:00", 20, price_per_l=2.0)
    reev._conn.execute("UPDATE fuel_purchases SET vehicle_id = NULL")
    _seed(reev, 1, 5, ec_kwh=10, litres=3)                      # also commits
    assert db_reader.get_trip_detail(1)["fuel_cost"] == 6.0
    assert db_reader.search_trips()[0]["fuel_cost"] == 6.0


def test_a_drive_after_an_unpriced_charge_has_no_known_cost(reev):
    """Nobody has typed a price yet: the electricity is not free, its cost is not known."""
    _charge(reev, 1, None)
    _seed(reev, 1, 5, ec_kwh=10)
    _charge(reev, 10, 8.0)
    _seed(reev, 2, 12, ec_kwh=10)
    trips = {t["id"]: t["cost"] for t in db_reader.search_trips()}
    assert trips == {1: None, 2: pytest.approx(2.0)}
    assert db_reader.get_trip_detail(1)["cost"] is None


def test_the_trip_detail_page_still_reads_the_same_field():
    """It was the only surface that had it right, and it stays the reference: whatever the day
    shows must be the same quantity a trip shows."""
    import pathlib
    tpl = (pathlib.Path(__file__).resolve().parent.parent / "web" / "templates"
           / "trip_detail.html").read_text()
    assert "trip.cost_total | money" in tpl


# ── and the same thing through the REAL query ────────────────────────────────

def test_the_petrol_reaches_the_day_total_through_the_actual_query(reev):
    """The test that was missing, and the reason a green suite still shipped nothing.

    Everything above builds trip dicts by hand and puts `fuel_cost` in them — so the fold was proved
    and the WIRING was not. Measured against the released code on Silvio's own database, the trips
    the calendar folds carry `fuel_used_l` and **no** `fuel_cost` at all: nobody computed it outside
    the detail page. The day total went on being the electric half with every test green.

    So this one goes through `get_trips_calendar_day` — the path the page uses — with a real refuel
    and a real engine-on trip in the database."""
    reev.set_setting("battery_capacity_kwh", "50.0")
    reev._conn.execute(
        "CREATE TABLE IF NOT EXISTS fuel_purchases (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " vehicle_id INTEGER, ts TEXT NOT NULL, liters REAL NOT NULL, price_per_l REAL NOT NULL,"
        " total_cost REAL, fuel_before_pct REAL, note TEXT, created_at TEXT)")
    reev._conn.execute(
        "INSERT INTO fuel_purchases (vehicle_id, ts, liters, price_per_l, total_cost, fuel_before_pct)"
        " VALUES (1,'2026-07-01T08:00:00+00:00', 40.0, 1.80, 72.0, 5.0)")
    reev._conn.execute(
        "INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, start_soc, end_soc,"
        " fuel_start_pct, fuel_end_pct) VALUES (1,1,'2026-07-05T08:00:00+00:00',"
        "'2026-07-05T09:00:00+00:00', 120.0, 60, 58, 80.0, 70.0)")     # 10 % of a 50 L tank = 5 L
    reev._conn.commit()

    trips = db_reader.get_trips_calendar_day(2026, 7, 5)
    assert trips and trips[0].get("fuel_used_l"), "the fixture has to burn something"
    assert "fuel_cost" in trips[0], \
        "the calendar's trips carry no fuel_cost — the day total cannot include the petrol"
    assert trips[0]["fuel_cost"] > 0

    day = db_reader.trips_totals(trips)
    # 5 L at the blended 1.80 €/L
    assert day["cost"] == pytest.approx(9.0, abs=0.3), \
        "the day total still shows the electric half alone"


def test_a_bev_day_never_grows_a_fuel_cost(tmp_path, monkeypatch):
    """The other half of the same check: nothing on a car with no tank."""
    path = str(tmp_path / "b.db")
    pdb = D.Database(path)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    pdb._conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,'W','B10')")
    pdb._conn.execute(
        "INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, start_soc, end_soc,"
        " efficiency_kwh_100km) VALUES (1,1,'2026-07-05T08:00:00+00:00',"
        "'2026-07-05T09:00:00+00:00',100,80,70,16.0)")
    pdb._conn.commit()
    trips = db_reader.get_trips_calendar_day(2026, 7, 5)
    assert trips and not trips[0].get("fuel_cost")
