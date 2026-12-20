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


# ── Weekly fuel prices from the Czech Statistical Office (ČSÚ) ────────────────────────────────────
# Czech-only, opt-in, and offered in Settings only while the interface is in Czech. ČSÚ publishes the
# average consumer price of each fuel every week (valid on that week's Monday) as open data:
# https://data.csu.gov.cz/opendata/sady/CENPHMT — one CSV, ~300 kB, every week since 2016.
# A sync writes each week as a "Monday price" line into the same list the user edits by hand, from
# the week before the first recorded trip on; a hand-typed line on any other date stays. So the
# list stays the one source of truth, readable in Settings, and turning the sync off keeps it.
#
# Settings:  ice_csu_enabled "1" · ice_csu_fuel "0722201" (Natural 95) | "0722101" (diesel)
#            ice_csu_sync_at (unix time of the last attempt) · ice_csu_last (JSON result)

CSU_URL = "https://data.csu.gov.cz/opendata/sady/CENPHMT/distribuce/csv"
CSU_FUELS = {"0722201": "Natural 95", "0722101": "Motorová nafta"}
CSU_PRICE_INDICATOR = "6621T"          # průměrná cena v Kč/litr (6621TI is the index in %)
CSU_TTL_S = 24 * 3600                   # published on Fridays; a daily look is plenty

import threading as _threading
import time as _time

_csu_lock = _threading.Lock()
_prices_lock = _threading.Lock()     # the price list: the sync's merge and a Settings save
_csu_running = False


def csu_parse(text: str, fuel: str) -> list[tuple[str, float]]:
    """[(Monday YYYY-MM-DD, Kč/l)] for one fuel from the ČSÚ CSV, oldest first."""
    import csv
    import io
    out = []
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        if row.get("CENPHM") != fuel or row.get("IndicatorType") != CSU_PRICE_INDICATOR:
            continue
        try:
            year, week = row["CASTPHM"].split("-W")
            monday = date.fromisocalendar(int(year), int(week), 1)
            price = float(row["Hodnota"])
        except (KeyError, ValueError):
            continue
        if price > 0:
            out.append((monday.isoformat(), price))
    return sorted(out)


def csu_merge(current: list[tuple[str, float]], weekly: list[tuple[str, float]],
              since: str | None) -> list[dict]:
    """The user's list with ČSÚ's weeks written in from `since` on (a ČSÚ week replaces a line on
    the same Monday; every other line is kept)."""
    rows = dict(current)
    for day, price in weekly:
        if not since or day >= since:
            rows[day] = price
    return [{"from": d, "price": p} for d, p in sorted(rows.items())]


def csu_sync(get_setting, set_setting, first_trip_day: str | None, fetch=None) -> dict:
    """Download, merge, store. Never raises: the result says what happened."""
    fuel = get_setting("ice_csu_fuel", "0722201") or "0722201"
    result = {"ok": False, "at": datetime_now_iso(get_setting), "fuel": fuel, "weeks": 0, "latest": None, "error": ""}
    try:
        text = (fetch or _csu_download)()
        weekly = csu_parse(text, fuel)
        if not weekly:
            raise ValueError("no prices for this fuel in the ČSÚ file")
        since = None
        if first_trip_day:
            since = (date.fromisoformat(first_trip_day[:10]).toordinal() - 7)
            since = date.fromordinal(since).isoformat()
        with _prices_lock:        # re-read under the lock: a Settings save meanwhile is kept
            merged = csu_merge(fuel_prices(get_setting), weekly, since)
            set_setting("ice_fuel_prices", json.dumps(merged))
        result.update(ok=True, weeks=sum(1 for d, _ in weekly if not since or d >= since),
                      latest={"from": weekly[-1][0], "price": weekly[-1][1]})
    except Exception as e:  # noqa: BLE001 — a sync must never take a page down
        result["error"] = f"{type(e).__name__}: {e}"[:300]
    set_setting("ice_csu_last", json.dumps(result, ensure_ascii=False))
    return result


def datetime_now_iso(get_setting=None) -> str:
    """Now in Mate's own zone (Settings, else TZ, else the system's): the web process of the desktop
    app runs on UTC, and "last sync 22:16" an hour off was what the first version showed."""
    return local_now(get_setting).isoformat(timespec="seconds")


def _csu_download() -> str:
    import urllib.request
    req = urllib.request.Request(CSU_URL, headers={"User-Agent": "LeapMotor-Mate (fuel price sync)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def csu_last(get_setting) -> dict | None:
    try:
        return json.loads(get_setting("ice_csu_last", "") or "null")
    except ValueError:
        return None


def maybe_csu_sync(get_setting, set_setting, first_trip_day_fn) -> None:
    """Cheap on every page render: bail unless on and a day has passed; then sync in a thread."""
    global _csu_running
    try:
        if get_setting("ice_csu_enabled", "0") != "1":
            return
        now = _time.time()
        with _csu_lock:
            if _csu_running or now - float(get_setting("ice_csu_sync_at", "0") or 0) < CSU_TTL_S:
                return
            set_setting("ice_csu_sync_at", str(now))
            _csu_running = True
    except Exception:  # noqa: BLE001
        return

    def run():
        global _csu_running
        try:
            csu_sync(get_setting, set_setting, first_trip_day_fn())
        finally:
            _csu_running = False
    _threading.Thread(target=run, daemon=True).start()
