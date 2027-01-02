"""What a trip cost, and per 100 km: on its row, on its page, and in the day, the month and the search.

An amount is shown when any part of the bill is known. Per 100 km only when all of it is, so a period divides
the cost of those trips by their own kilometres and says how many they are.
"""
import re

import db as D
import db_reader
import main
import pytest
from starlette.testclient import TestClient


@pytest.fixture
def car(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db")
    pdb = D.Database(path)
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    pdb._conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1, 'V', 'B10')")
    for key, value in (("battery_capacity_kwh", "50"), ("is_reev", "0"), ("language", "en"), ("setup_complete", "1")):
        pdb.set_setting(key, value)
    pdb._conn.commit()
    return pdb


def _trip(car, tid, day, km=20.0, tank=(None, None, None, None)):
    """4 kWh of a 50 kWh pack. `tank`: litres at the start and the end, then percent."""
    car._conn.execute(
        "INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, duration_min, start_soc, end_soc,"
        " efficiency_kwh_100km, ec_kwh, ec_stable, fuel_start_l, fuel_end_l, fuel_start_pct, fuel_end_pct)"
        " VALUES (?, 1, ?, ?, ?, 30, 60, 52, ?, 4, 1, ?, ?, ?, ?)",
        (tid, f"2026-07-{day:02d}T10:00:00+00:00", f"2026-07-{day:02d}T10:30:00+00:00", km, 400 / km if km else None, *tank))
    car._conn.commit()


def _charge(car, day, cost):
    """40 kWh into the pack."""
    car._conn.execute(
        "INSERT INTO charges (vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh, cost)"
        " VALUES (1, ?, ?, 10, 90, 40, ?)", (f"2026-07-{day:02d}T01:00:00+00:00", f"2026-07-{day:02d}T05:00:00+00:00", cost))
    car._conn.commit()


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("\xa0", " ")


def test_the_row_the_page_and_the_day_give_the_same_figures(car):
    _charge(car, 1, 10.0)                       # 0.25 a kWh
    _trip(car, 1, 5)
    web = TestClient(main.app)
    day = _text(web.get("/api/trips/calendar/day?year=2026&month=7&day=5").text)
    assert day.count("1.00 €") == 2 and day.count("5.00 €/100 km") == 2           # the heading and the row
    assert "4 kWh · 1.00 €" in day
    assert "5.00 €/100 km" in _text(web.get("/trips/1").text)


def test_a_period_divides_only_by_the_kilometres_it_can_price(car):
    _trip(car, 1, 1, km=80.0)
    _charge(car, 2, 10.0)
    _trip(car, 2, 5)
    total = db_reader.get_trips_calendar_month(2026, 7)["total"]
    assert (total["cost"], total["cost_100km"], total["cost_km"], total["km"]) == (1.0, pytest.approx(5.0), 20.0, 100.0)
    month = _text(TestClient(main.app).get("/api/trips/calendar?year=2026&month=7").text)
    assert "5.00 €/100 km" in month and "over 20 km of 100 km" in month


def test_a_few_hundred_metres_have_an_amount_and_no_cost_per_100_km(car):
    _charge(car, 1, 10.0)
    _trip(car, 1, 5, km=0.4)
    assert db_reader.get_trip_detail(1)["cost_total"] == 1.0
    assert db_reader.get_trip_detail(1)["cost_100km"] is None


def test_a_trip_that_went_nowhere_is_in_the_amount_and_not_in_the_cost_per_100_km(car):
    _charge(car, 1, 10.0)
    _trip(car, 1, 5)
    _trip(car, 2, 6, km=0)                      # the car stood with the heating on
    total = db_reader.trips_totals(db_reader.search_trips())
    assert (total["cost"], total["cost_100km"], total["cost_partial"], total["cost_km"]) == (2.0, pytest.approx(5.0), False, None)


@pytest.mark.parametrize("tank, price, cost, per_100km", [
    ((30, 28, 50, 46), 2.0, 5.0, 25.0),             # electricity and petrol
    ((30, 28, 50, 46), None, 1.0, None),            # petrol burned, no refuel entered
    ((30, 30, 50, 50), None, 1.0, 5.0),             # the tank did not move
    ((None, None, 50, 50), None, 1.0, 5.0),         # the same, on a car that reports percent alone
    ((None, None, 50, 90), 2.0, 1.0, None),         # filled up on the way: nobody knows what it burned
    ((30, 50, None, None), 2.0, 1.0, None),         # the same, in litres alone
    ((None, None, None, None), None, 1.0, None),    # the tank was not read
])
def test_a_range_extender_needs_its_petrol_priced_too(car, tank, price, cost, per_100km):
    car.set_setting("is_reev", "1")
    _charge(car, 1, 10.0)
    if price:
        db_reader.add_fuel_purchase("2026-07-02T08:00:00+00:00", 20, price_per_l=price)
    _trip(car, 1, 5, tank=tank)
    for trip in (db_reader.search_trips()[0], db_reader.get_trip_detail(1)):
        assert trip["cost_total"] == pytest.approx(cost)
        assert trip["cost_100km"] == (None if per_100km is None else pytest.approx(per_100km))
    web = TestClient(main.app)
    for path, times in (("/trips/1", 1), ("/api/trips/calendar/day?year=2026&month=7&day=5", 2)):     # the heading, the row
        assert web.get(path).text.count("data-cost-partial") == (times if per_100km is None else 0)


def test_energy_without_a_price_makes_the_amount_a_part_and_names_no_generator(car):
    """1 kWh of the paid charge is left at the next one, which nobody priced: 3 of the trip's 4 kWh are from that one."""
    car.set_setting("is_reev", "1")
    for day, soc, kwh, cost in ((1, 0, 10, 2.5), (2, 2, 29, None)):
        car._conn.execute(
            "INSERT INTO charges (vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh, cost)"
            " VALUES (1, ?, ?, ?, 60, ?, ?)", (f"2026-07-0{day}T01:00:00+00:00", f"2026-07-0{day}T05:00:00+00:00", soc, kwh, cost))
    _trip(car, 1, 5, tank=(30, 30, 50, 50))
    for trip in (db_reader.search_trips()[0], db_reader.get_trip_detail(1)):
        assert (trip["cost_total"], trip["cost_whole"], trip["cost_100km"]) == (0.25, False, None)
    assert db_reader.get_trip_detail(1)["free_kwh"] is None


def test_nothing_paid_and_petrol_unpriced_is_no_amount(car):
    car.set_setting("is_reev", "1")
    _charge(car, 1, 0.0)
    _trip(car, 1, 5, tank=(30, 28, 50, 46))
    assert db_reader.get_trip_detail(1)["cost_total"] is None
    assert db_reader.get_trips_calendar_month(2026, 7)["total"]["cost"] is None


def test_petrol_burned_standing_makes_the_day_a_part_too(car):
    car.set_setting("is_reev", "1")
    _charge(car, 1, 10.0)
    _trip(car, 1, 5, km=0, tank=(30, 29, 50, 48))
    page = TestClient(main.app).get("/api/trips/calendar/day?year=2026&month=7&day=5").text
    assert page.count("data-cost-partial") == 2                     # the heading and the row


def test_a_free_part_of_a_month_has_a_cost_per_100_km_and_no_amount(car):
    _trip(car, 1, 1)                            # before the first price
    _charge(car, 2, 0.0)
    _trip(car, 2, 5)
    total = db_reader.get_trips_calendar_month(2026, 7)["total"]
    assert (total["cost"], total["cost_100km"], total["cost_km"]) == (None, 0.0, 20.0)


def test_a_short_trip_without_a_price_is_named_too(car):
    _trip(car, 1, 1, km=0.4)                    # before the first price
    _charge(car, 2, 10.0)
    _trip(car, 2, 5, km=0.6)
    total = db_reader.get_trips_calendar_month(2026, 7)["total"]
    assert (total["cost_partial"], total["cost_km"], total["km"]) == (True, 0.6, 1.0)
    page = TestClient(main.app).get("/report?month=2026-07").text
    assert re.search(r"over 0\.6\skm of 1(\.0)?\skm", page), re.findall(r"over [^<]*", page)


@pytest.mark.parametrize("charged, soc, cost, per_100km", [
    (False, (59, 64), 4.0, 20.0),           # the generator charged the pack: the trip took nothing from it
    (True, (59, 64), 4.0, 20.0),            # what was bought stays in the pack for the trips after
    (False, (None, None), 4.0, 20.0),       # nobody read the pack, and nothing bought is in it
    (True, (None, None), 4.0, None),        # nobody read it, and it may have given some of what was bought
])
def test_a_trip_the_generator_drove_costs_its_petrol(car, charged, soc, cost, per_100km):
    car.set_setting("is_reev", "1")
    if charged:
        _charge(car, 1, 10.0)
    db_reader.add_fuel_purchase("2026-07-02T08:00:00+00:00", 20, price_per_l=2.0)
    _trip(car, 1, 5, tank=(30, 28, 50, 46))
    car._conn.execute("UPDATE trips SET ec_kwh = NULL, ec_stable = 0, efficiency_kwh_100km = NULL, start_soc = ?, end_soc = ?", soc)
    car._conn.commit()
    for trip in (db_reader.search_trips()[0], db_reader.get_trip_detail(1)):
        assert (trip["cost_total"], trip["cost_100km"]) == (cost, per_100km)
    assert db_reader.get_monthly_report("2026-07")["cur"]["cost_100km"] == per_100km
