"""What the same driving would have cost in a combustion car (Settings → Petrol car comparison).

Off by default: nothing shows anywhere until it is switched on.

Each trip is priced twice:
  * electric — the trip's own cost exactly as the Trips page and Statistics price it
    (db_reader._localized_trips). A trip from before the first priced charge has no rate to be
    priced at; it falls back to the home price from Settings → Prices and is counted as estimated,
    so the page can say how much of the figure stands on that;
  * combustion — distance × the chosen l/100 km × the fuel price IN FORCE ON THE TRIP'S DAY.
    Fuel prices are a list of "from this date, this price"; a trip before the first entry uses the
    first one. Old months therefore keep the price they were driven at instead of being repriced
    every time the price is updated.

Settings:
  ice_compare_enabled   "1" to show it (default off)
  ice_l_100km           consumption of the car compared against (default 6.5)
  ice_fuel_prices       JSON [{"from": "YYYY-MM-DD", "price": 35.9}, ...]
"""
from __future__ import annotations

import bisect
import json
from datetime import date

DEFAULT_L_100KM = 6.5


def enabled(get_setting) -> bool:
    return get_setting("ice_compare_enabled", "0") == "1"


def _float(value, default=None):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def fuel_prices(get_setting) -> list[tuple[str, float]]:
    """The price list, sorted by date; bad rows are skipped."""
    try:
        raw = json.loads(get_setting("ice_fuel_prices", "") or "[]")
    except ValueError:
        raw = []
    out = []
    for row in raw if isinstance(raw, list) else []:
        try:
            day = date.fromisoformat(str(row.get("from")))
        except (TypeError, ValueError, AttributeError):
            continue
        price = _float(row.get("price"))
        if price is not None and price > 0:
            out.append((day.isoformat(), price))
    return sorted(out)


def parse_price_lines(text: str) -> tuple[list[dict], list[str]]:
    """The Settings textarea: one "YYYY-MM-DD price" per line. Returns (rows, bad lines)."""
    rows, bad = {}, []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.replace(";", " ").replace("\t", " ").split()
        try:
            day = date.fromisoformat(parts[0]).isoformat()
            price = _float(parts[1])
            if price is None or price <= 0:
                raise ValueError
        except (ValueError, IndexError):
            bad.append(line)
            continue
        rows[day] = price
    return [{"from": d, "price": p} for d, p in sorted(rows.items())], bad


def price_lines(get_setting) -> str:
    return "\n".join(f"{d} {p:g}" for d, p in fuel_prices(get_setting))


def price_on(prices: list[tuple[str, float]], day: str):
    """The price in force on `day` (YYYY-MM-DD); before the first entry, the first one."""
    if not prices:
        return None
    i = bisect.bisect_right([d for d, _ in prices], day[:10]) - 1
    return prices[max(i, 0)][1]


def _energy(t: dict) -> float:
    km = t.get("distance_km") or 0
    if t.get("energy_source") and t.get("energy_kwh"):
        return float(t["energy_kwh"])
    eff = t.get("efficiency_kwh_100km")
    return (eff * km / 100) if (eff and km) else 0.0


def compare(trips: list[dict], get_setting) -> dict:
    """Per month and in total: km, electric cost, combustion cost, the difference.

    `trips` are db_reader._localized_trips() rows (local `_dt`, `cost`)."""
    l100 = _float(get_setting("ice_l_100km", ""), DEFAULT_L_100KM) or DEFAULT_L_100KM
    prices = fuel_prices(get_setting)
    home = _float(get_setting("price_home_kwh", ""), 0.0) or 0.0
    months: dict[str, dict] = {}
    total = {"km": 0.0, "elec": 0.0, "ice": 0.0, "litres": 0.0, "trips": 0, "estimated": 0}
    if not prices:
        return {"ready": False, "l_100km": l100, "months": [], "total": total, "prices": prices}
    for t in trips:
        km = t.get("distance_km") or 0
        dt = t.get("_dt")
        if km <= 0 or dt is None:
            continue
        litres = km * l100 / 100
        ice = litres * price_on(prices, dt.date().isoformat())
        # The electric side as the other pages count it: the charge price, plus on a range-extender
        # the petrol it bought (`fuel_cost`). Estimated at the home price only when no charge
        # priced the trip at all: a free charge or a generator-only drive costs 0, not "unknown".
        elec = (t.get("cost") or 0) + (t.get("fuel_cost") or 0)
        estimated = 0
        if not elec and not t.get("cost_priced", False):
            elec = _energy(t) * home
            estimated = 1 if elec else 0
        m = months.setdefault(dt.strftime("%Y-%m"), {"key": dt.strftime("%Y-%m"), "_dt": dt, "km": 0.0,
                                                     "elec": 0.0, "ice": 0.0, "litres": 0.0, "trips": 0,
                                                     "estimated": 0})
        for node in (m, total):
            node["km"] += km
            node["elec"] += elec
            node["ice"] += ice
            node["litres"] += litres
            node["trips"] += 1
            node["estimated"] += estimated
    for node in list(months.values()) + [total]:
        node["saving"] = node["ice"] - node["elec"]
        node["elec_100"] = node["elec"] / node["km"] * 100 if node["km"] else 0
        node["ice_100"] = node["ice"] / node["km"] * 100 if node["km"] else 0
        node["saving_pct"] = (node["saving"] / node["ice"] * 100) if node["ice"] else 0
    ordered = sorted(months.values(), key=lambda m: m["key"])
    running = 0.0
    for m in ordered:
        running += m["saving"]
        m["cumulative"] = running
    return {"ready": True, "l_100km": l100, "months": ordered[::-1], "total": total, "prices": prices}


def trip_ice_cost(trip: dict, get_setting):
    """One trip's combustion cost, or None when the comparison is off or has no price."""
    if not enabled(get_setting):
        return None
    prices = fuel_prices(get_setting)
    started = str(trip.get("started_at") or "")
    km = trip.get("distance_km") or 0
    if not prices or not started or km <= 0:
        return None
    l100 = _float(get_setting("ice_l_100km", ""), DEFAULT_L_100KM) or DEFAULT_L_100KM
    return km * l100 / 100 * price_on(prices, local_day(started, get_setting))


def _zone(get_setting=None):
    """Mate's zone: Settings, else TZ; None means the system's own. The web process of the
    desktop app runs on UTC, so the process clock alone files things under the wrong day."""
    import os
    name = (((get_setting("timezone", "") if get_setting else "") or "") or os.environ.get("TZ", "")).strip()
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:  # noqa: BLE001 — an unknown zone falls back
            pass
    return None


def local_now(get_setting=None):
    from datetime import datetime
    zone = _zone(get_setting)
    return datetime.now(zone) if zone else datetime.now().astimezone()


def local_day(utc_iso: str, get_setting=None) -> str:
    """The local date of a UTC timestamp, in Mate's zone — the day Statistics files the trip under,
    so a trip just after midnight is priced the same on its own page as in the month table."""
    from datetime import datetime, timezone
    try:
        dt = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    except ValueError:
        return utc_iso[:10]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    zone = _zone(get_setting)
    return (dt.astimezone(zone) if zone else dt.astimezone()).date().isoformat()
