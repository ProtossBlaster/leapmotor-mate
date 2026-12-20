"""Settings → Petrol car comparison (web/ice_compare.py).

  * off by default — nothing is computed or shown until it is switched on;
  * each trip's petrol cost uses the fuel price in force ON ITS DAY, so updating the price does not
    reprice the months already driven;
  * the electric side is the trip's own cost; a trip Mate could not price (before the first priced
    charge) falls back to the home price and is counted as estimated;
  * the Settings textarea accepts "YYYY-MM-DD price" lines and names the ones it could not read.
"""
import json
from datetime import datetime

import ice_compare


def _settings(**kw):
    s = {"ice_compare_enabled": "1", "ice_l_100km": "6", "price_home_kwh": "4",
         "ice_fuel_prices": json.dumps([{"from": "2026-11-01", "price": 30},
                                        {"from": "2026-12-15", "price": 40}])}
    s.update(kw)
    return lambda k, d="": s.get(k, d)


def _trip(day, km, cost=0.0, kwh=None):
    t = {"_dt": datetime.fromisoformat(day), "started_at": day, "distance_km": km, "cost": cost}
    if kwh is not None:
        t.update(energy_source="car", energy_kwh=kwh)
    return t


def test_off_by_default():
    assert not ice_compare.enabled(lambda k, d="": d)
    assert ice_compare.trip_ice_cost(_trip("2026-12-01T08:00", 100), lambda k, d="": d) is None


def test_each_trip_uses_the_price_of_its_own_day():
    res = ice_compare.compare([_trip("2026-12-01T08:00", 100, cost=50),
                               _trip("2026-12-20T08:00", 100, cost=50)], _settings())
    m = res["months"][0]
    # 6 L each: 6 × 30 before the 15th, 6 × 40 after it
    assert round(m["ice"], 2) == 180 + 240
    assert round(m["elec"], 2) == 100
    assert round(m["saving"], 2) == 320


def test_a_trip_before_the_first_price_uses_the_first_price():
    assert ice_compare.price_on([("2026-11-01", 30.0)], "2026-01-01") == 30.0


def test_an_unpriced_trip_falls_back_to_the_home_price_and_says_so():
    res = ice_compare.compare([_trip("2026-12-01T08:00", 100, cost=0, kwh=20)], _settings())
    assert round(res["total"]["elec"], 2) == 80          # 20 kWh × 4
    assert res["total"]["estimated"] == 1


def test_no_prices_means_not_ready():
    res = ice_compare.compare([_trip("2026-12-01T08:00", 100)], _settings(ice_fuel_prices=""))
    assert res["ready"] is False


def test_months_are_newest_first_with_a_running_total():
    res = ice_compare.compare([_trip("2026-11-05T08:00", 100, cost=10),
                               _trip("2026-12-05T08:00", 100, cost=10)], _settings())
    assert [m["key"] for m in res["months"]] == ["2026-12", "2026-11"]
    assert round(res["months"][0]["cumulative"], 2) == round(res["total"]["saving"], 2)


def test_the_settings_lines_are_parsed_and_bad_ones_named():
    rows, bad = ice_compare.parse_price_lines("2026-12-01 35,9\n2026-01-01;33.5\n\nyesterday 30\n2026-02-01 -1")
    assert rows == [{"from": "2026-01-01", "price": 33.5}, {"from": "2026-12-01", "price": 35.9}]
    assert bad == ["yesterday 30", "2026-02-01 -1"]



def test_a_trip_priced_at_zero_is_not_re_estimated():
    """A free charge or a generator-only drive costs 0, not "unknown"; a range-extender's petrol
    counts on the electric side, as cost_total does."""
    free = {**_trip("2026-12-01T08:00", 100, cost=0, kwh=20), "cost_priced": True}
    unknown = _trip("2026-12-01T08:00", 100, cost=0, kwh=20)
    reev = {**free, "fuel_cost": 120.0}
    assert ice_compare.compare([free], _settings())["total"]["elec"] == 0
    assert round(ice_compare.compare([unknown], _settings())["total"]["elec"], 2) == 80
    assert ice_compare.compare([reev], _settings())["total"]["elec"] == 120.0


def test_a_trip_page_prices_on_the_local_day():
    # 23:30 UTC on 14 December is 00:30 on the 15th in Prague: the 40 price, as Statistics files it.
    trip = {"started_at": "2026-12-14T23:30:00+00:00", "distance_km": 100}
    assert ice_compare.trip_ice_cost(trip, _settings(timezone="Europe/Prague")) == 6 * 40
    assert ice_compare.trip_ice_cost(trip, _settings(timezone="UTC")) == 6 * 30
