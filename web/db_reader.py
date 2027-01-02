"""Read-only DB queries for the web layer."""
import bisect
import json
import logging
import math
import re
import sqlite3
import statistics
import time
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timezone, timedelta
from itertools import groupby, pairwise
from pathlib import Path
from typing import Any, Optional
import os
import sys
import contextlib
import threading

import i18n
import crypto  # hard import at module top: a missing crypto dep must fail web boot loudly,
              # never silently degrade a per-request secret read
import capability_profile
import gps_position

# The poller's reading of a frame and of a charge's kind, on the path for one import: the two
# directories share module names.
_POLLER_DIR = str(Path(__file__).resolve().parent.parent / "poller")
sys.path.insert(0, _POLLER_DIR)
try:
    import battery
    import charge_kind
    from charge_signals import _sf, _si, is_charging, is_plugged_in
    import v2l_meter
finally:
    sys.path.remove(_POLLER_DIR)

# Timestamps are stored in UTC (poller uses datetime.now(timezone.utc)); the UI must show
# LOCAL time. The zone is resolved with this precedence (see _local_tz):
#   1. the user's explicit choice in Settings → settings['timezone'] (an IANA name)
#   2. else the container's TZ env (standalone Docker compose sets it)
#   3. else None → astimezone(None) honours the system local time (HA add-on /etc/localtime)
# #145: layer 1 exists because a bare Docker container is UTC — and an HA whose zone Mate can't
# see reads UTC too — so the user MUST be able to override it. No hardcoded Europe/Rome (that once
# made every non-Italian user see the wrong time). Display-only: the DB always stays UTC.
try:
    from zoneinfo import ZoneInfo, available_timezones
    _ZONEINFO_OK = True
except Exception:                        # no zoneinfo/tzdata → Auto (system-local) only
    _ZONEINFO_OK = False
    def available_timezones():           # type: ignore
        return set()


def _env_tz():
    """The container timezone: explicit TZ env → its ZoneInfo, else None (= system local time)."""
    env = os.environ.get("TZ")
    if env and _ZONEINFO_OK:
        try:
            return ZoneInfo(env)
        except Exception:
            pass
    return None


# _local_dt runs in tight loops (100+ trips per page) and ZoneInfo() parses a tzdata file, so the
# resolved zone is memoised and rebuilt only when the stored 'timezone' setting changes. Keyed by
# the raw setting string ('' = Auto); the fresh get_setting read makes a change self-detect (no
# explicit invalidation needed — set_timezone in another request just changes the stored value).
_TZ_CACHE = {"key": "\x00", "tz": None}   # '\x00' sentinel = not yet computed


def _resolve_tz(name: str):
    """User's explicit IANA choice wins; '' (Auto) or a stale/unknown name → container/system tz."""
    if name and _ZONEINFO_OK:
        try:
            return ZoneInfo(name)
        except Exception:
            pass           # a zone that vanished from tzdata must never wedge every date render
    return _env_tz()


# How long the zone's NAME is held before it is read again. The ZoneInfo was already memoised; the
# read that says which zone was not, and it happens once per timestamp localised: profiled on a
# real database, one open of the Statistics page issued 1207 queries and 1172 of them were this
# one, each on its own SQLite connection. A zone changes when someone changes it in Settings, never
# while a page is being drawn, and a change made through this process drops the cache at once — so
# the only thing this window can delay is a change made by the OTHER process.
# → tests/test_the_clock_is_not_read_once_per_row.py
def _invalidate_timezone() -> None:
    """Kept for callers that used to drop a held zone name. Nothing is held any more: the zone is
    resolved once per loop and handed down (see `_local_dt(tz=...)`), so there is no cache to
    invalidate and a setting written by the OTHER process is never served stale."""
    return None


def _local_tz():
    """The zone every timestamp is displayed in — precedence UI setting > env TZ > system local.
    One indexed settings read + a memoised ZoneInfo. Never raises (broken DB → container tz).

    🔴 It is one read PER CALL, and callers that localise many rows must not call it per row: that
    cost 1172 reads to open the Statistics page once, each on its own SQLite connection. Resolve it
    once and pass it to `_local_dt(tz=...)`. → tests/test_the_clock_is_not_read_once_per_row.py"""
    try:
        name = get_setting("timezone", "")
    except Exception:
        return _env_tz()
    if _TZ_CACHE["key"] != name:
        _TZ_CACHE["tz"] = _resolve_tz(name)
        _TZ_CACHE["key"] = name
    return _TZ_CACHE["tz"]


def _local_dt(s, tz=None) -> Optional[datetime]:
    """Parse a stored UTC timestamp and return it as an aware datetime in the local timezone.
    Returns None if the value is missing/unparseable.

    `tz` is for loops: resolving the zone reads a setting, and a page that localises a thousand
    rows must read it once, not a thousand times."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace(" ", "T").rstrip("Z"))
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz or _local_tz())


def local_to_utc_iso(s, tz=None):
    """A wall-clock time the user typed → the UTC ISO string the DB stores. The inverse of _local_dt
    above, and the reason it exists: _local_dt reads a zone-less value AS UTC, so a hand-entered time
    saved verbatim comes back on screen pushed forward by the whole offset — +7 h for the reporter of
    #181, on all 150 of his imported charges, and quietly on every manually added charge before that.

    Returns the value UNCHANGED when it already carries a zone, which makes this idempotent: running
    the repair twice cannot shift anything twice. The offset used is the one in force ON THAT DATE
    (ZoneInfo resolves it per instant), so a January charge gets +01:00 and a July one +02:00 —
    a blanket "add today's offset" would fix one half of the year and break the other."""
    if not s:
        return s
    try:
        dt = datetime.fromisoformat(str(s).replace(" ", "T").replace("Z", "+00:00"))
    except Exception:
        return s
    if dt.tzinfo is not None:
        return s
    return dt.replace(tzinfo=tz or _local_tz()).astimezone(timezone.utc).isoformat()


TZ_PINNED_KEY = "timezone_pinned_v1"     # one-shot: Auto turned into an explicit, recorded zone


def detected_tz_name() -> str:
    """The container's zone as an IANA NAME — what "Automatic" silently resolves to. 'UTC' when
    there is nothing to read, which is what a bare Docker container actually runs on."""
    try:
        known = available_timezones()
    except Exception:  # noqa: BLE001
        known = set()
    env = (os.environ.get("TZ") or "").strip()
    if env and (not known or env in known):
        return env
    try:                                    # Debian/Alpine write the name here
        name = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if name and (not known or name in known):
            return name
    except Exception:  # noqa: BLE001
        pass
    try:                                    # …otherwise /etc/localtime points into the tz database
        p = Path("/etc/localtime").resolve()
        parts = p.parts
        if "zoneinfo" in parts:
            name = "/".join(parts[parts.index("zoneinfo") + 1:])
            if name and (not known or name in known):
                return name
    except Exception:  # noqa: BLE001
        pass
    return "UTC"


def display_tz_name() -> str:
    """The IANA name of the zone every time on screen is shown in, for the browser to format a time
    itself: each moment then gets its own offset, which a drive across a clock change needs."""
    return getattr(_local_tz(), "key", None) or detected_tz_name()


def pin_auto_timezone() -> str:
    """One-shot: turn "Automatic" into the zone it was already resolving to, and RECORD it.

    Auto was never wrong so much as UNRECORDED. `_local_tz` fell back to the container's zone while
    the setting stayed '', so a charge you typed or imported was anchored to a clock nobody had
    named — and `repair_manual_charge_timezones` (rightly) refuses to run without a chosen zone, so
    it could never put those rows back either. If the container ran on neither UTC nor your real
    zone, the offset was baked in and unrecoverable. Writing the resolved name down closes that:
    every write from here on anchors to a zone that is known, and can be re-anchored if it changes.

    Nothing moves and nobody's times change — the zone stored is exactly the one already in use.
    What DOES change is that the setting stops following the container: on Home Assistant, altering
    HA's zone no longer silently re-interprets what you typed. That is the point, and it is in the
    CHANGELOG. Runs once, guarded by a flag, and never overrides an explicit choice."""
    if get_setting("timezone", "").strip() or get_setting(TZ_PINNED_KEY, "") == "1":
        set_setting(TZ_PINNED_KEY, "1")
        return ""
    name = detected_tz_name()
    set_timezone(name)
    set_setting(TZ_PINNED_KEY, "1")
    return name


def get_timezone() -> str:
    """The user's chosen IANA zone name, or '' for Auto (container/system tz). Display-only."""
    return get_setting("timezone", "")


def set_timezone(name: str) -> None:
    """Persist the display zone. '' = Auto. Validated against the tz database so a typo can't wedge
    every date render; the next _local_tz() re-resolves (its key check self-detects the change)."""
    name = (name or "").strip()
    if name and name not in available_timezones():
        name = ""                        # unknown zone → Auto, never store garbage
    set_setting("timezone", name)


# The 10 canonical IANA continent prefixes. Everything else available_timezones() returns is a
# legacy alias we DELIBERATELY drop from the picker: country-name aliases (US/*, Brazil/*, Canada/*
# — redundant with America/*), SystemV, bare GB/Eire, and Etc/GMT±N whose sign is INVERTED
# (Etc/GMT+1 is UTC−1 — a trap). A plain 'UTC' is offered separately for the unambiguous case.
_TZ_REGIONS = ("Africa", "America", "Antarctica", "Arctic", "Asia",
               "Atlantic", "Australia", "Europe", "Indian", "Pacific")


def timezone_options() -> dict:
    """Canonical IANA zones grouped by continent for the Settings <select>, as
    {region: [(value, label), …]} sorted by label, plus a standalone 'UTC' group. Legacy aliases
    and the sign-inverted Etc/GMT±N zones are excluded (see _TZ_REGIONS) so the picker can't mislead."""
    groups: dict = {}
    for z in available_timezones():
        region, _, rest = z.partition("/")
        if region not in _TZ_REGIONS:
            continue
        label = rest.replace("_", " ").replace("/", " / ")
        groups.setdefault(region, []).append((z, label))
    out = {k: sorted(groups[k], key=lambda t: t[1]) for k in sorted(groups)}
    out["UTC"] = [("UTC", "UTC")]     # universal, unambiguous fallback for anyone who wants it
    return out


def _local_iso(s, tz=None):
    """Convert a stored UTC timestamp string to a local-time ISO string, so that
    template slices like started_at[11:16] display local time. Falls back to input.

    `tz` is for loops, exactly like `_local_dt`: resolving the zone reads a setting, and a page
    that localises a thousand rows must read it once — the monthly report was reading it 1280
    times. → tests/test_the_clock_is_not_read_once_per_row.py"""
    dt = _local_dt(s, tz)
    return dt.isoformat() if dt else s


def today_local() -> date:
    """Today's calendar date in the user's configured timezone — the Charges calendar's
    default Month view opens here."""
    return datetime.now(_local_tz()).date()


def get_charge_local_date(charge_id: int) -> "date | None":
    """The local calendar date a charge falls on, or None if it doesn't exist — used to
    open the Charges calendar on the right month when following a ?highlight=<id> link
    (e.g. from a map popup) that may point at a charge outside the current month."""
    row = _get().execute("SELECT started_at FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not row or not row["started_at"]:
        return None
    dt = _local_dt(row["started_at"])
    return dt.date() if dt else None

# In-memory optimistic overlay: after a command, keep the expected state for
# _OPT_TTL seconds so the poller can't overwrite it before the UI refreshes.
# Per VEHICLE: {vehicle_id: (overrides, expires_at)}. The row this overlay mirrors is already
# scoped when it is written (see write_optimistic_status) — the in-memory copy was not, so a command
# sent to one car was replayed onto whichever car was selected next, for up to _OPT_TTL seconds.
_opt_by_vehicle: dict = {}
_OPT_TTL = 30


# AC, DC and HPC are acronyms and mean the same in every language Mate speaks — those stay.
# ⚠️ The comment that used to sit here said ALL of these were "intentionally language-neutral", and
# that was the wrong half of the rule: **Home and FREE are ordinary English words**. On a
# Polish interface the charge badge read "Home" while the monthly report, using its own key, read
# "Dom" — the app contradicting itself on one screen (@konrad300, #210).
#
# 🔑 Both already existed, translated by native speakers, so they are REUSED: `report_home` is the
# very key whose "Dom" exposed the mismatch, and `charge_free` was already there.
#
# 'MANUAL' used to be a seventh member of this dict — a pricing-basis flag wearing a location's
# name, not a real type. It no longer is: `location_type` is always one of the five below now, and
# "was this priced by hand" lives in its own column, `cost_manual`. See db migration + charges.
_CHARGE_TYPE_LABEL_KEY = {"HOME": "report_home", "FREE": "charge_free"}
CHARGE_TYPES = {
    "HOME": {"label": "Home", "icon": "🏠", "color": "#22c55e"},
    "AC":   {"label": "AC",   "icon": "🔌", "color": "#60a5fa"},
    "FAST": {"label": "DC",   "icon": "⚡", "color": "#fb923c"},
    "HPC":  {"label": "HPC",  "icon": "🚀", "color": "#e879f9"},
    "FREE": {"label": "FREE", "icon": "🆓", "color": "#a3e635"},
}

def manual_charge_type(charge_type) -> tuple:
    """(location_type, charge_type) for a charge the user types in or edits — #309.

    Both halves used to fold every answer into AC or FAST, because both forms could only offer AC
    and DC: a charge typed as Home, HPC or Free came back **AC** the moment its owner corrected a
    cost or a time. The type is what the price (`PRICE_KEYS`), the statistics and the Charges
    filter are all keyed on, so that is a charge moving from one column of the accounts to another
    because somebody fixed a typo.

    Any of the five real types is kept. "DC" is still accepted and still means FAST, so an older
    page or a script keeps working, and anything unknown falls back to AC as it always did. The
    AC/DC tag stays DERIVED — it describes the socket, not the place: Home and Free are AC, HPC and
    DC are DC.
    """
    chosen = {"DC": "FAST"}.get(str(charge_type or "").upper(), str(charge_type or "").upper())
    loc = chosen if chosen in CHARGE_TYPES else "AC"
    return loc, ("DC" if loc in ("FAST", "HPC") else "AC")


def charge_types_localised() -> dict:
    """CHARGE_TYPES with the three English WORDS in the reader's language (#210).

    Translated HERE, at the single source, rather than in the nine routes that inject
    `charge_types` into a template: a fix applied per-route is a fix one route forgets.

    🔴 Returns a COPY. Writing the label into the module dict would translate it once, for whoever
    loaded a page first, and leave it that way for every other language on the same process.
    """
    from i18n import get_t
    t = get_t(get_language())
    out = {}
    for code, meta in CHARGE_TYPES.items():
        key = _CHARGE_TYPE_LABEL_KEY.get(code)
        label = t(key) if key else meta["label"]
        out[code] = {**meta, "label": label or meta["label"]}
    return out


def is_manual_charge(charge) -> bool:
    """A charge the owner priced by hand and never gave a real type — "✎ Manual" on its badge, and
    NOT a charge waiting to be confirmed.

    Until v3.15.18 Manual was a type in the menu: pick it, type the receipt's total, done. v3.16.0
    moved the price into its own column (`cost_manual`), which was right, and let every charge with
    no real type read "❓ To confirm" — which was a regression for everyone who had used Manual:
    their old charges came back asking to be confirmed, and a price typed on a new one no longer
    settled it (add-on #2, @termy91it; measured on a v3.15.18 database opened by v3.17.2). The
    owner already answered, with the price: this is what they said.

    One definition for the badge, the banner, the Home vs Public card, the monthly report and the
    search — a count that disagrees with the badge is the bug #240 was. Both the legacy 'MANUAL'
    placeholder and NULL qualify; a charge with a real type is that type, priced by hand or not.
    Works on a dict or a sqlite3.Row; a row read before the poller's migration has no cost_manual
    and is not Manual."""
    return (charge["location_type"] not in CHARGE_TYPES
            and "cost_manual" in charge.keys() and bool(charge["cost_manual"]))


PRICE_KEYS = {
    "HOME": "price_home_kwh",
    "AC":   "price_ac_kwh",
    "FAST": "price_fast_kwh",
    "HPC":  "price_hpc_kwh",
}

# REEV Phase C — the minimum fuel-% drop over a trip that counts as the engine having run (the 3235
# signal steps at 0.1% ≈ 50 mL; 0.2% guards the single-tick noise). A real range-extender drive drops
# several %.
_REEV_FUEL_MIN_DROP = 0.2   # % — the floor for signal 3235, whose own step is 0.1 %
# …and the floor for signal 3263, which counts in millilitres. 5 mL is a hundredth of the smallest
# step the percentage can express, and well under any real generator burn: it exists only so a
# 1 mL wobble in the counter does not become a "trip that used fuel".
_REEV_FUEL_MIN_L = 0.005

# The WHERE clause for "this trip may have burned fuel" — EITHER signal is enough. It exists because
# v3.6.6 fixed the litres in `_reev_trip_fuel` and left this filter behind in two aggregates, which
# dropped the row before the fine signal could be read: @michapr's all-time total stayed at 5.9 L
# against 9.64 measured off his own car, on the very release that was about this. The floors belong
# to the reader, which knows which signal it is looking at; a query's job is only to avoid loading
# the trips that cannot possibly qualify.
_REEV_FUEL_ANY_DROP_SQL = (
    "((fuel_start_l IS NOT NULL AND fuel_end_l IS NOT NULL AND fuel_start_l > fuel_end_l)"
    " OR (fuel_start_pct IS NOT NULL AND fuel_end_pct IS NOT NULL"
    "     AND fuel_start_pct - fuel_end_pct > ?))")

# Tank size, per model — the FALLBACK for turning a percentage into litres. Prefer the car's own
# litre count (signal 3263, positions.fuel_liters / trips.fuel_start_l|fuel_end_l): where that is
# present nothing here is used at all.
#
# It used to be one number, 50 L, "C10/B10 REEV both 50 L, confirmed" — confirmed from spec sheets,
# never measured. Signal 3263 measures it, and the two models differ: dividing 3263 by 3235 across
# seven bundles from three owners gives 47.5 L on a C10 and 50.0 L on a B10, each constant to
# ±0.05 L. So every litre Mate ever showed a C10 owner was 5.3 % too big. Decoded by @gm27271
# (beta #10).
#
# ⚠️ This is what the CAR calls a full tank, not what the tank holds. 3263 is the percentage scaled
# by this constant, so the two stop together — 100.0 % and 47 500 mL in the same frame, and never a
# millilitre more across 22 459 readings. @pdifeo's C10 took 10.51 L off the pump into 9.204 L of
# nominal room (beta #21, 03/08/26), so the physical tank holds at least 48.81 L. A fill that tops
# the gauge out is therefore a LOWER bound, and `_fill_is_capped` is what says so.
_REEV_TANK_L_BY_MODEL = {"C10": 47.5, "B10": 50.0}
_REEV_TANK_L = 50.0        # last resort: an unknown range-extender model


def reev_tank_l(car_type: Optional[str] = None) -> float:
    """Assumed tank litres for `car_type` (default: the current vehicle's). Only ever reached when
    the car has not reported its own litres."""
    if car_type is None:
        try:
            v, _ = get_vehicle()
            car_type = (v or {}).get("car_type") or ""
        except Exception:      # noqa: BLE001 — a fallback must never be the thing that raises
            car_type = ""
    return _REEV_TANK_L_BY_MODEL.get((car_type or "").strip().upper()[:3], _REEV_TANK_L)

# Signal 3736 is named chargeCompleted, and no car seen sets it at a completed charge, so it is not read as
# one. The official app interprets it as isHaveFullCharge and shows only a tip on it (with healthy charging
# on, the charge must reach 100 % to calibrate the battery).
#
# Its note said "validate on a real charge". Nobody had. Nine
# complete charges over sixteen days from a B10 REEV (beta #12, michapr) say it is the opposite:
#
#   flag → 1   cable just connected, current −2.0…−3.8 A, 85 to 915 minutes remaining, SoC 15-76 %
#   flag → 0   current back to 0.1 A, minutes at 5, and three times SoC exactly 90 % — his limit
#
# Nine out of nine, no exception. On this car 3736 is "a charge is running", and Mate was printing
# "Fully charged" for precisely the hours the car was filling.
#
# What stood here before was a tolerance: ignore the flag when the SoC is more than 15 points below
# the charge limit. That was fitted to the first report — the flag seen at 23 % with the limit at
# 90 % — and it did hide the lie at the start of every charge, which is why this looked like a rare
# leftover rather than an inversion. It could not hide it past 75 %, so the claim came back exactly
# when a charge was nearly done and a user was most likely to look. A tolerance is the wrong shape
# of fix for a signal read backwards.
#
# No BEV seen sets it either, so "Charge complete" is the battery at the car's limit (get_latest_status),
# within a point: cars stop on it or a point under.
_AT_THE_LIMIT_PCT = 1.0


def _reev_engine_on(db, vehicle_id, started_at, ended_at) -> Optional[dict]:
    """REEV Phase C — the range-extender's DRIVING footprint over a trip, walked from the positions
    log (per-sample odometer + fuel %). Sums only the intervals where the car was MOVING *and* the
    generator was running — odometer rising AND fuel % falling. Deliberately excludes:
      • pure-electric stretches (fuel % flat) → they'd dilute the L/100 km (this is the bug we fix), and
      • stationary battery-charging (odometer flat, fuel % falling) → that fuel burned over zero km and
        must NOT be blamed on the driving distance (it inflates the figure ~3× if counted).
    So {engine_km, engine_fuel_pct} describe fuel-while-driving over distance-while-driving — the number
    the car itself shows. Returns None when the trail lacks odometer/fuel (old, pruned trips) so the
    caller can fall back to the whole-trip distance.

    🔑 **Which fuel column decides is a question of UNITS, and it changes the answer by a third.**
    The test is per-sample — odometer up AND fuel down in the SAME row — so the resolution of the
    fuel signal sets how many rows survive. The car reports its tank twice: 3235 as a percentage
    moving in steps of 0.1, and 3263 in MILLILITRES, fifty times finer. Read on the percentage, a
    row where the car drove but the coarse gauge had not yet ticked is dropped, and there are a lot
    of them. Measured on @pdifeo's beta #28 bundle against photographs of his own dashboard, which
    states the petrol distance per drive:

        the car said   60.2 km      on the percentage   35.0 km  (−42 %)
                                    on the millilitres  54.0 km  (−10 %)

    The millilitres were in the same row the whole time: `positions.fuel_liters`, written since
    v2.14.1. ⚠️ Second time this file has made this mistake — `_reev_trip_fuel` had its noise floor
    on the percentage while reading the millilitres (beta #22/#23).

    ⛔ One column for the whole walk, never a mix: half the kilometres counted on a 47.5 mL grid and
    half on a 1 mL one is a total that means nothing.

    ⛔ **The rule that looks better and is not.** "Anchor on the last fuel CHANGE and credit every
    kilometre since" scores −2 % if you reconstruct the trail from the raw signal log — and +54 % on
    the real one, because it hands the generator the whole electric middle of a drive that burned a
    little at each end. The raw log records a signal only WHEN IT CHANGES, so rebuilding from it
    gives a timeline 3× sparser than `positions`, which gets a row every poll (~11 s while driving).
    Any rule tuned on that reconstruction is tuned on an artefact. Model the poll grid, not the
    signal log.

    ⛔ And there is **no "generator running" signal** in the cloud. 1277 looks exactly like one — 0
    across a pure-electric drive, 1 across a petrol one — and across all 13 days of the bundle it
    turns out to fire in one-minute bursts at the start and end of drives, with 0.001 L burned
    inside them against 24.9 L outside."""
    if not (vehicle_id and started_at and ended_at):
        return None
    try:
        rows = db.execute(
            "SELECT odometer_km, fuel_level_pct, fuel_liters FROM positions "
            "WHERE vehicle_id = ? AND recorded_at BETWEEN ? AND ? ORDER BY recorded_at, id",
            (vehicle_id, started_at, ended_at)).fetchall()
    except sqlite3.Error:
        return None
    pts = [(r["odometer_km"], r["fuel_level_pct"], r["fuel_liters"]) for r in rows
           if r["odometer_km"] is not None and r["fuel_level_pct"] is not None]
    if len(pts) < 2:
        return None
    fine = all(p[2] is not None for p in pts)     # the whole trail carries the car's own millilitres
    engine_km = engine_fuel_pct = 0.0
    for a, b in zip(pts, pts[1:]):
        dkm = b[0] - a[0]
        drop = (a[2] - b[2]) if fine else (a[1] - b[1])
        if dkm > 0 and drop > 0:             # moving AND burning → generator driving the car
            engine_km += dkm
            engine_fuel_pct += a[1] - b[1]   # always the percentage: reev_fuel_summary reads it
    if engine_km <= 0.5:
        return None
    return {"engine_km": round(engine_km, 1), "engine_fuel_pct": round(engine_fuel_pct, 2)}


def _cloud_fuel_index() -> dict:
    """{trip_id: litres} from the car's own cloud, for `_reev_trip_fuel` to prefer. Built ONCE per
    read like `_trip_fuel_rate_fn`: the match walks every staged record, which is fine once and
    quadratic per trip. Empty on a BEV, on an install whose cloud has never synced, and for any
    drive outside the cloud's 28-day window — and an empty index simply leaves the tank's answer."""
    try:
        from trip_energy import cloud_fuel_by_trip
        return cloud_fuel_by_trip(_get())
    except sqlite3.Error:
        return {}


def _reev_trip_fuel(fuel_start_pct, fuel_end_pct, distance_km, engine=None,
                    fuel_start_l=None, fuel_end_l=None, tank_l=None, cloud_l=None) -> dict:
    """REEV Phase C — per-trip fuel from the tank-% drop. There's no 'engine on' PID: the range-extender
    ran iff the fuel level dropped more than the signal-noise floor. `engine` (from _reev_engine_on) is
    the generator's driving footprint; when present the L/100 km is fuel-burned-while-driving over
    distance-while-driving — matching the car — instead of spreading the litres over the WHOLE trip
    (which under-reports on a mixed EV+generator drive). Falls back to the whole-trip distance when the
    per-position trail isn't available (old, pruned trips). Returns {fuel_used_l, fuel_l_100km,
    engine_ran, engine_km}; all inert when there's no fuel data (BEV) or the drive was pure-electric.

    The litres come from the car's OWN counter (fuel_start_l/fuel_end_l, signal 3263) when the trip
    has them; the tank-% × assumed-capacity path below is the fallback for a BEV, an unknown model,
    or any trip recorded before v2.14.1. `tank_l` overrides the assumed capacity (per model)."""
    out = {"fuel_used_l": None, "fuel_l_100km": None, "engine_ran": False, "engine_km": None,
           "fuel_refuelled": False, "mate_fuel_l": None, "cloud_fuel_l": cloud_l,
           "fuel_source": None}

    def _from_cloud(tank_l_value, engine_km_value):
        """The cloud's litres, with the tank's kept beside them. Applied at every exit below, because
        the tank has several ways of having no answer (no columns, a mid-drive refuel, a drop under
        the noise floor) and the cloud's figure is just as good on all of them."""
        out["mate_fuel_l"] = tank_l_value
        out["fuel_source"] = "cloud"
        out["fuel_used_l"] = round(cloud_l, 3)
        # The generator ran iff something was burned. A cloud 0.0 must not leave `engine_ran` true
        # from the tank's noise floor, and it must not leave it false when the cloud saw litres the
        # tank's threshold swallowed.
        out["engine_ran"] = cloud_l > 0
        out["engine_km"] = engine_km_value
        out["fuel_l_100km"] = (round(cloud_l / distance_km * 100, 1)
                               if distance_km and distance_km > 0.5 and cloud_l > 0 else None)
        return out

    _engine_km = (engine["engine_km"] if engine and engine.get("engine_km", 0) > 0.5 else None)
    measured = (fuel_start_l - fuel_end_l) if (fuel_start_l is not None and fuel_end_l is not None) else None
    # The litres stand on their own: a merged trip can hold a litre pair and no percentage one.
    if (fuel_start_pct is None or fuel_end_pct is None) and measured is None:
        return _from_cloud(None, _engine_km) if cloud_l is not None else out
    drop = fuel_start_pct - fuel_end_pct if fuel_start_pct is not None and fuel_end_pct is not None else None
    # The tank ended FULLER than it started: he filled up during the drive. The litres are then
    # start − end = a negative number, which fell straight into the "nothing burned" branch below
    # and published the trip as pure electric — generator off, zero litres, zero petrol kilometres.
    # Measured on @pdifeo's bundle (beta #30): 3 trips in 98, and on the 30 July one his own note
    # says the first climb was on petrol while the battery GAINED 3.5 points over 32 km, which is
    # the generator's signature and nothing else's.
    #
    # There is no independent "engine on" signal to fall back on (see the docstring), so what we
    # know is: something may well have been burned, and we cannot say how much. That is unknown,
    # not zero — and a zero is what quietly disappears into every fuel total.
    if drop is not None and drop < -_REEV_FUEL_MIN_DROP:
        # 🔑 The tank ended fuller, so IT cannot say what was burned — but the cloud can, and on this
        # one case it turns an "unknown" into a figure. `fuel_refuelled` stays true either way: the
        # tank really did move up, and a page that shows the litres should still be able to say so.
        out["fuel_refuelled"] = True
        return _from_cloud(None, _engine_km) if cloud_l is not None else out
    cap = tank_l if tank_l else reev_tank_l()
    # The noise floor belongs to whichever signal is actually being read. 3235 (%) moves in steps of
    # 0.1 — 50 mL of a 50 L tank — so 0.2 % is the right guard for it. 3263 counts in MILLILITRES,
    # fifty times finer, and gating IT on the percentage threw away every trip that burned under
    # ~100 mL: on a range-extender, which runs mostly electric with the generator cutting in and
    # out, those are not the exception but the norm. Measured on two owners' bundles (beta #23
    # @michapr: 9.64 L by the car's own counter against 5.9 reported — 3.7 L lost in sub-threshold
    # trips; beta #22 @pdifeo: ~2.1 L over 35 km reported as 0.3). The tank constants were right
    # all along; the guard was on the wrong signal, and it ran BEFORE the fine one was even read.
    if measured is not None and measured > _REEV_FUEL_MIN_L:
        tank = round(measured, 3)
    elif measured is None and drop > _REEV_FUEL_MIN_DROP:
        tank = round(drop / 100.0 * cap, 2)
    elif measured == 0:
        # 🔑 IDENTICAL at both ends, on a counter that resolves MILLILITRES: that is a measurement
        # saying the generator never ran, not an absence of one. It used to fall into the `None`
        # below beside "the tank was never read", and the page showed the two the same way — a blank.
        # Measured on @ebagnoli's 150 trips (29/09/2026): 79 land here, every one of them exactly
        # 0.0, not one in the 0–5 mL band. The percentage gauge gets NO such branch: signal 3235
        # steps by 0.1, about 47 mL of the tank, so a motionless gauge is compatible with a burn.
        tank = 0.0
    else:
        tank = None                     # nothing burned, or too little to tell from noise
    if cloud_l is not None:
        return _from_cloud(tank, _engine_km)
    out["mate_fuel_l"] = tank
    if tank is None:
        return out
    out["fuel_source"] = "mate"
    out["fuel_used_l"] = tank
    # `tank` is 0.0 on a drive the counter measured as pure-electric (see above). Everything below
    # is about a drive that BURNED something: a zero has no generator footprint to name and no rate
    # to print — 0 L/100 km is arithmetic on a zero, and it would read as a measured efficiency.
    out["engine_ran"] = tank > 0
    if not tank:
        return out
    # engine_km is still measured and still shown — it says how far the generator actually drove —
    # but it is NO LONGER the denominator. The L/100 km is over the WHOLE distance, which is what
    # the car itself reports (getPlugIn's oc100km) and therefore what the owner sees in the official
    # app. Dividing by the generator-on distance answers "how thirsty is the generator"; the app
    # answers "what did this drive cost in petrol", and two different answers under one label is
    # how a correct figure gets reported as a bug (@michapr, beta #23 — 15.9 here against the 2.2
    # his own arithmetic and his app both gave). Silvio's call, and it reverses the basis
    # reev_fuel_summary was built on.
    if engine and engine.get("engine_km", 0) > 0.5:
        out["engine_km"] = engine["engine_km"]
    if distance_km and distance_km > 0.5:
        out["fuel_l_100km"] = round(out["fuel_used_l"] / distance_km * 100, 1)
    return out


def _reev_trip_elec(ec_kwh, distance_km, engine_ran) -> dict:
    """REEV Phase D (beta #10 step 2) — the ELECTRIC side of an engine-on trip, from the cloud's METERED
    getEC, NOT from ΔSoC. On a series hybrid the generator recharges the pack mid-drive, so the net SoC
    change isn't the motor's appetite (that's the diluted ~0.5 the SoC path yields and we suppress);
    getEC counts real consumption, generator-proof. Over the FULL distance — the electric motor drives the
    whole trip, so (unlike fuel) there's no generator-on sub-distance to normalise over. Inert on a BEV /
    pure-electric / not-yet-enriched trip (returns None, None → the UI shows a 'getEC pending' hint).

    ⚠️ `ec_kwh`, the TOTAL that left the battery — not `ec_driving`, the motor's share of it. Silvio's
    rule, 05/08/26: *«la quota guida non dovremmo mai prenderla in considerazione, sempre l'energia
    totale, quello che facciamo anche per le EV»*. It used to show the driving share, and that is the
    number the cost is NOT billed on: `reev_trip_electric_cost` draws down the paid stock by `ec_kwh`.
    So a trip card said "ELECTRIC USED 1.7 kWh" over a cost worked out on 2.0 (@michapr, beta #11) —
    two electric figures on one card, and the one on show was not the one paid. A BEV has always been
    billed on the total; a range-extender now matches it."""
    out = {"reev_elec_kwh": None, "reev_elec_kwh_100km": None}
    if engine_ran and ec_kwh and distance_km and distance_km > 0:
        out["reev_elec_kwh"] = round(ec_kwh, 2)
        out["reev_elec_kwh_100km"] = round(ec_kwh / distance_km * 100, 1)
    return out


def auto_location_type(max_power_kw: float) -> str:
    p = max_power_kw or 0
    if p <= 8:   return "HOME"
    if p <= 22:  return "AC"
    if p <= 80:  return "FAST"
    return "HPC"


def _conn(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


DB_PATH = os.environ.get("DB_PATH", "leapmotor_mate.db")


class _SharedRead:
    """A read-only connection shared by everything running on one thread.

    Opening the connection was the expensive part of a small read: `get_setting` costs ~124 µs not
    because the query is hard but because the connection is new and its page cache is cold. One
    `get_vampire_drain` opened **1610** of them, `polling_summary` 579, and 119 queries in this
    module go through that path.

    Nothing is held back by sharing it. The connection is `mode=ro`, and SQLite gives each statement
    its own read transaction, so a commit from the poller — a different process — is visible on the
    very next read. That is the difference from the cache this replaces: a cached VALUE goes stale
    when someone else writes, a shared connection does not.

    `close()` does nothing, on purpose. About a hundred call sites close the connection they were
    handed, and they were right to when each got its own; closing the shared one would break every
    later read on the thread. It is let go when the thread ends, when `DB_PATH` moves, or when the
    file under that path is replaced.

    `__slots__` is deliberate: an attempt to set an attribute on it (`row_factory`, say) raises here
    instead of quietly applying to one reader's wrapper and not to the connection everyone shares.
    """

    __slots__ = ("_inner",)

    def __init__(self, inner: sqlite3.Connection):
        self._inner = inner

    def execute(self, *args, **kwargs):
        return self._inner.execute(*args, **kwargs)

    def executemany(self, *args, **kwargs):
        return self._inner.executemany(*args, **kwargs)

    def close(self):
        return None

    def __getattr__(self, name):
        return getattr(self._inner, name)


_read_connections = threading.local()


def _drop_read_connection():
    """Let go of this thread's shared read connection, if it holds one."""
    held = getattr(_read_connections, "held", None)
    _read_connections.held = None
    if held is not None:
        try:
            held[1]._inner.close()
        except Exception:                      # noqa: BLE001  — a closed or broken handle is fine
            pass


def _get():
    """This thread's read connection to `DB_PATH`, opened once.

    Keyed on the path AND on the file it currently names. A restore from backup used to swap a new
    file under the same name (it now copies into the live file, #383), and the demo flag still points
    the path at another file; without the device/inode in the key the reader would go on reading the
    file that was replaced under it, and would never say so. The `stat` costs about a microsecond
    against the ~30 the connection costs.
    """
    path = DB_PATH
    try:
        info = os.stat(path)
        key = (path, info.st_dev, info.st_ino)
    except OSError:
        key = (path, None, None)               # not there yet: a fresh install, before the first poll
    held = getattr(_read_connections, "held", None)
    if held is not None:
        if held[0] == key:
            return held[1]
        _drop_read_connection()
    shared = _SharedRead(_conn(path))          # only held once the connection actually opened
    _read_connections.held = (key, shared)
    return shared


ACTIVE_VEHICLE_SETTING = "active_vehicle_vin"
_read_vehicle_scope = threading.local()


@contextlib.contextmanager
def vehicle_scope(vehicle_id: int):
    """Every scoped read inside is this car's, whichever the sidebar picked: for work that goes car by car
    (a sweep). Synchronous work only, as held_vehicle_scope says."""
    previous = getattr(_read_vehicle_scope, "vehicle_id", None)
    _read_vehicle_scope.vehicle_id = (vehicle_id,)
    try:
        yield
    finally:
        _read_vehicle_scope.vehicle_id = previous


@contextlib.contextmanager
def held_vehicle_scope():
    """Hold the car every scoped read uses, for one SYNCHRONOUS stretch of work.

    `_current_vehicle_id` costs a query, and a page asks it around sixty times — 87 of the 178
    queries behind the battery card were that one question. Pinning it once answers them all.

    🔴 `_read_vehicle_scope` is a `threading.local` and this is an async app: a pin held across an
    `await` would leak into whatever else the loop runs on that thread. Only wrap work that does
    not await. A per-REQUEST scope would need contextvars, which is its own change.
    → tests/test_the_battery_page_asks_which_car_once.py
    """
    previous = getattr(_read_vehicle_scope, "vehicle_id", None)
    if previous is None:
        _read_vehicle_scope.vehicle_id = (_current_vehicle_id(),)
    try:
        yield
    finally:
        _read_vehicle_scope.vehicle_id = previous


def _current_vehicle_id():
    """The vehicle every read is scoped to: the one picked in the sidebar, else the first.

    🔑 One statement does both jobs, and that matters because it runs around sixty times per page
    render. `vin <> <chosen>` scores 0 for the picked car and 1 for every other, so the choice
    sorts first; ties — nobody has chosen, or the choice names a car that is no longer on the
    account — fall through to `id`, which is exactly the old first-vehicle behaviour. So the picker
    cannot strand the interface on a car that is not there, and an install with one car is
    untouched: filtering by its single id matches every row it has.

    Returns None only before the first vehicle is registered; `vehicle_id = COALESCE(?, vehicle_id)`
    then matches everything, so a fresh or minimal database behaves as it always did.
    """
    pinned = getattr(_read_vehicle_scope, "vehicle_id", None)
    if pinned is not None:
        return pinned[0]
    try:
        row = _get().execute(
            "SELECT id FROM vehicles ORDER BY vin <> COALESCE("
            "  (SELECT value FROM settings WHERE key = ?), ''), id LIMIT 1",
            (ACTIVE_VEHICLE_SETTING,)).fetchone()
    except sqlite3.OperationalError:      # a partial/minimal DB with no vehicles table → don't scope
        return None
    return row["id"] if row else None


def get_vehicles() -> list[dict]:
    """Every registered car, oldest first — what the picker lists. Empty before setup."""
    try:
        return [dict(r) for r in _get().execute(
            "SELECT * FROM vehicles ORDER BY id").fetchall()]
    except sqlite3.OperationalError:
        return []


# The C10 RWD default Mate itself wrote until v3.11.1, and what replaced it. 69.9 is the nameplate
# figure read as usable; @ghuaywen-ai's own charges (#246) showed the battery taking 100.8% of what
# his charger delivered on it — more energy in than out. Only installs still sitting on the exact
# old default are offered the correction: 4% high on every kWh, €/kWh and consumption figure they
# print. A number the owner typed is theirs. → [[pack-capacity-declared-is-gross-not-net]]
_SUPERSEDED_PACKS = {("C10", 69.9): 67.0}


def superseded_pack_kwh() -> "float | None":
    """The corrected pack for the SELECTED car if it is still on a default Mate has since
    disproved, else None. A suggestion for Settings to show — never a migration: a capacity is
    calibratable, some owners have measured theirs, and overwriting that is how a figure becomes
    impossible to trust."""
    try:
        v, _ = get_vehicle()
        cap = get_battery_capacity_kwh()
    except sqlite3.Error:
        return None
    if not v or cap is None:
        return None
    return _SUPERSEDED_PACKS.get(((v.get("car_type") or "").strip().upper(), round(cap, 1)))


_SETUP_STAMP_PREFIX = "vehicle_setup_done_"


def mark_vehicle_configured(vin: str = "") -> None:
    """Record that a human has answered for a car — which is what turns the "never set up" strip
    off. Named `vin`, or the SELECTED car when it is not given.

    Until v3.14.0 the wizard was the only writer of this mark, so a car the strip complained about
    could be corrected properly, from Settings, and go on being accused (@cookingeek, the first
    install with two real cars). Choosing that car's pack IS the answer to "nobody chose this car's
    pack", wherever it is chosen.

    🔴 One car, never install-wide: a third car nobody has looked at must keep its strip. Same rule
    as the capacity itself, where writing the first car's value while looking at the second was an
    ~80% error on everything derived from a percentage (#186)."""
    key = (vin or "").strip().lower()
    if not key:
        v, _ = get_vehicle()
        key = ((v or {}).get("vin") or "").strip().lower()
    if key:
        set_setting(f"{_SETUP_STAMP_PREFIX}{key}", "1")


def unconfigured_vehicles() -> list[dict]:
    """The cars nobody was ever asked about — a second car that walked in from the poller on an
    install where the login was already done, so the wizard never ran for it and it took its
    MODEL's default pack. On a C10 that default is the RWD: an AWD is then 20% off and a REEV
    2.4 times off, and every kWh, €/kWh and consumption figure of that car follows the wrong
    number in silence. Whoever shows this must offer the wizard, which is where a pack and a PIN
    are chosen.

    🔴 Silent by design in two cases, both of them "we do not know" rather than "all good":

      * before `vehicle_setup_backfilled` — the poller has not run its one-time stamping yet (a
        page rendered between the update and the poller's first start), so no stamp on a car
        means nothing at all;
      * before `setup_complete` — a fresh install is not an install with an unconfigured car.

    → the same trap as signal-absent-is-not-signal-zero, on a settings key."""
    try:
        if get_setting("vehicle_setup_backfilled", "") != "1":
            return []
        if get_setting("setup_complete", "") != "1":
            return []
        rows = _get().execute(
            "SELECT key FROM settings WHERE key LIKE ? AND value = '1'",
            (_SETUP_STAMP_PREFIX + "%",)).fetchall()
    except sqlite3.Error:      # minimal schema (no settings table): claim nothing
        return []
    seen = {r["key"][len(_SETUP_STAMP_PREFIX):] for r in rows}
    return [v for v in get_vehicles()
            if (v.get("vin") or "").strip() and (v["vin"]).strip().lower() not in seen]


def is_reev_car() -> bool:
    """Whether the SELECTED car is a range-extender.

    It was one flag for the install, written the first time any car reported a fuel tank. With a
    range-extender and a plain electric car on one account that put the REEV pages on both — and,
    worse on the official build, withheld the battery-derived figures from the very car they are
    correct for.

    The per-car key wins when it exists. Absence is not "no": a car the poller has not reached
    since the update has no key yet, and falls back to the account flag — which is exactly what it
    read before, so a half-updated install behaves as it used to rather than flipping to BEV and
    hiding a real range-extender's pages.
    """
    try:
        row = _get().execute("SELECT vin FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id "
                             "LIMIT 1", (_current_vehicle_id(),)).fetchone()
    except sqlite3.Error:
        row = None
    if row and row["vin"]:
        per_car = get_setting(f"is_reev_{str(row['vin']).lower()}", "")
        if per_car != "":
            return per_car == "1"
    return get_setting("is_reev", "0") == "1"


def set_active_vehicle(vin: str) -> bool:
    """Point every scoped read at `vin`. A VIN we do not have is refused rather than stored, so a
    stale bookmark or a hand-made request cannot blank the interface. Returns whether it changed."""
    try:
        if not _get().execute("SELECT 1 FROM vehicles WHERE vin = ?", (vin,)).fetchone():
            return False
    except sqlite3.OperationalError:
        return False
    set_setting(ACTIVE_VEHICLE_SETTING, vin)
    return True


# How many polls a car has to have answered before "it has never sent this" is a statement about
# the CAR rather than about how recently Mate was installed. 50 polls ≈ 25 minutes parked — cheap,
# and it means a fresh install shows every row until there is enough evidence to hide one.
_ABSENT_SENSOR_MIN_POLLS = 50
_ABSENT_SENSOR_WINDOW = 500      # how many recent polls the question is asked over

# The temperature sensors that can legitimately not exist on a car, and the column each lives in.
_OPTIONAL_TEMPS = {"inside_temp": "inside_temp",
                   "outside_temp": "outside_temp",
                   "battery_temp": "battery_min_temp",
                   "ac_target": "climate_target_temp"}


def never_reported_temps() -> set:
    """Which temperature sensors THIS car has never once reported (#144).

    Silvio, 08/08: *«se non è presente un sensore per la T03 dobbiamo nasconderlo, e non farlo più
    vedere»*. A row that reads "—" for ever is still a row promising a number that will never come.

    🔑 Hidden on the DATA, not on the model. "This car has never sent it in 88 000 polls" is a
    measurement; "T03s don't have it" would be a guess about every T03 from one owner's car, and
    these two are marked `core` precisely so no model list can silence them.
    → [[a-feature-switch-must-gate-the-data]]

    ⚠️ The poll floor is the whole safety of it: with three polls behind a fresh install, "never
    seen" means nothing at all, and hiding on it would blank rows that were about to work.

    ⚠️ Bounded to the most recent polls, and that is a performance decision with a correctness
    consequence worth stating: this runs on every render of the status card, and a full scan of
    `positions` means 100 000 rows per page on a month-old install. These signals arrive on every
    poll or on none — nothing sends a cabin temperature once a week — so the recent window answers
    the same question at a fixed cost, and a car whose sensor STARTS working is un-hidden within a
    few hours instead of never.
    """
    try:
        cols = ", ".join(f"SUM({c} IS NOT NULL) AS {k}" for k, c in _OPTIONAL_TEMPS.items())
        row = _get().execute(
            f"SELECT COUNT(*) AS n, {cols} FROM (SELECT {', '.join(_OPTIONAL_TEMPS.values())} "
            "  FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "  ORDER BY id DESC LIMIT ?)",
            (_current_vehicle_id(), _ABSENT_SENSOR_WINDOW)).fetchone()
    except sqlite3.Error:
        return set()
    if not row or int(row["n"] or 0) < _ABSENT_SENSOR_MIN_POLLS:
        return set()
    return {k for k in _OPTIONAL_TEMPS if not int(row[k] or 0)}


def _schedule_vin() -> str:
    """The VIN the charge-window keys of the car on screen are filed under ('' when unknown)."""
    try:
        row = _get().execute("SELECT vin FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id "
                             "LIMIT 1", (_current_vehicle_id(),)).fetchone()
        return (row["vin"] if row and row["vin"] else "").lower()
    except sqlite3.Error:
        return ""


def get_charge_schedule_window() -> dict:
    """The charging plan of the car ON SCREEN (#186). The poller reads each car's own plan from the
    cloud; one shared key meant the car polled last overwrote the other, and the Scheduling page
    showed one plan under both. Falls back to the shared keys, which is what installs have today."""
    vin = _schedule_vin()

    def _one(name, default=""):
        own = get_setting(f"charge_sched_{name}_{vin}", "") if vin else ""
        return own or get_setting(f"charge_sched_{name}", default)

    return {"enabled": _one("enabled", "0") == "1",
            "start": (_one("start") or "").strip(),
            "end": (_one("end") or "").strip()}


def set_charge_schedule_window(enabled: bool, start: str, end: str) -> None:
    """A plan the car just took from the Scheduling page, under the keys `get_charge_schedule_window`
    reads first: the car's own, which the poller otherwise refreshes only every 30 min (#173). Writing
    the shared keys alone left the chip on the old plan once the poller had filed one under the car
    (#186), and switched off on #395 the chip still showed it on. The poller's next read replaces it."""
    suffix = f"_{vin}" if (vin := _schedule_vin()) else ""
    set_setting(f"charge_sched_enabled{suffix}", "1" if enabled else "0")
    set_setting(f"charge_sched_start{suffix}", start)
    set_setting(f"charge_sched_end{suffix}", end)


def _selected_or_first(db) -> Optional[int]:
    """The car a WRITE belongs to: the one on screen, else the only/first one (#186).

    🔴 Three writes used `SELECT id FROM vehicles ORDER BY id LIMIT 1` — the FIRST car, always. On
    two cars that meant a hand-typed charge, a fuel purchase and a battery-capacity change all
    landing on the car you were not looking at. `set_vehicle_capacity_current` even said so in its
    own docstring — *"the multi-car step will resolve 'current' to the selected vehicle instead of
    the first"* — a note to a future that had arrived.

    The fallback is not decoration: `_current_vehicle_id()` is None on a database with no vehicles
    yet, and a manual charge typed during setup must still land somewhere."""
    vid = _current_vehicle_id()
    if vid is not None:
        return vid
    row = db.execute("SELECT id FROM vehicles ORDER BY id LIMIT 1").fetchone()
    return row["id"] if row else None


def _conn_rw() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


# How close a CSV line has to be to a charge already in the database to be the SAME session rather
# than a new one (#237, `import_charge_row`). A file that came out of Mate's own export matches to
# the microsecond; one typed by hand from a receipt does not, and a minute is well inside the gap
# between two real charging sessions. The energy has to agree too — either test alone is a
# coincidence waiting to happen, both together are not.
_IMPORT_MATCH_DAYS = 60.0 / 86400.0      # one minute, in the days julianday() speaks
_IMPORT_MATCH_KWH = 0.05


def get_setting(key: str, default: str = "") -> str:
    if key == ACTIVE_VEHICLE_SETTING and getattr(_read_vehicle_scope, "vehicle_id", None) is not None:
        # Cloud reads resolve their target through this setting, too. Only the export
        # worker sees the pinned value; the actual sidebar setting is never overwritten.
        return (get_vehicle()[0] or {}).get("vin") or default
    db = _get()
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def get_account_user() -> str:
    """The Leapmotor account this instance polls with — the login, not the car.

    Asked for in beta #13 by @ebagnoli, who runs several Mate instances on several Leapmotor
    accounts: the Settings card named the model and the VIN but never the account, so from
    inside Mate there was no way to tell one instance from another.

    The wizard stores it in settings; a dev/add-on install passes it in the environment and
    the setting stays empty — hence the fallback, which is the SAME precedence the command
    client uses for the credentials. Empty string when neither is set (fresh install), and
    the caller decides what to do with that (the Settings card hides the row)."""
    return get_setting("leapmotor_user") or os.environ.get("LEAPMOTOR_USER", "")


# The settings that silently change how Mate BEHAVES — nine sliders in five forms. #230: @adoewa's
# `charge_detect_min_a` sat at 14.5 A against a default of 2.0, above the 11-12 A a home AC charge
# moves the pack at, so no charge was ever recorded; he says he had set 2, and that the poll cadence
# had moved too. Each was a range slider in a form that saved on `change` — a stray drag while
# scrolling a phone wrote the value with no confirmation and no trace. The forms now need a Save
# press; this is the other half, so "it changed by itself" stops being unanswerable.
#
# ⚠️ Deliberately NOT everything: language, currency, prices and the rest are visible in the UI and
# change nothing about what gets recorded. A trail of everything is a trail nobody reads. And never
# a secret — the values are stored verbatim.
AUDITED_SETTINGS = (
    "poll_parked", "poll_driving", "charge_detect_min_a", "charge_reconstruct_min_pct",
    "vampire_min_drop_pct", "vampire_min_hours", "charge_dc_min_kw",
    "soh_temp_min_c", "map_station_min_sessions", "positions_retention_days",
)


def _ensure_settings_audit(db) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS settings_audit ("
               "id INTEGER PRIMARY KEY AUTOINCREMENT, changed_at TEXT NOT NULL, key TEXT NOT NULL,"
               " old_value TEXT, new_value TEXT)")


def log_login(outcome: str, process: str = "web", reason=None) -> None:
    """The web's own login attempts, in the same table the poller writes (poll_log). Best-effort:
    a row that cannot be written must not cost the command that needed the login."""
    try:
        db = _conn_rw()
        db.execute(
            "INSERT INTO poll_log (at, kind, outcome, process, reason) VALUES (?, 'login', ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), outcome, process,
             None if reason is None else str(reason)[:200]))
        db.commit()
        db.close()
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).debug("poll_log skipped: %s", exc)


def get_settings_audit(limit: int = 40) -> list:
    """The recent changes to the behaviour settings, newest first."""
    # ⚠️ Read-only, deliberately: a reader must never open the write connection just to CREATE a
    # table it might read. The table appears on the first audited write; until then "no such table"
    # is the honest answer and is caught below. The first version called `_conn_rw()` here and the
    # suite raised "SQLite objects created in a thread can only be used in that same thread".
    try:
        db = _get()
        return [dict(r) for r in db.execute(
            "SELECT changed_at, key, old_value, new_value FROM settings_audit"
            " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
    except sqlite3.Error:
        return []


def set_setting(key: str, value: str) -> None:
    db = _conn_rw()
    if key in AUDITED_SETTINGS:
        try:
            _ensure_settings_audit(db)
            row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            old = row[0] if row else None
            # Saving a form re-writes every field in it, so only real movement is recorded —
            # otherwise the trail fills with noise and the one line that matters is buried.
            if str(old) != str(value):
                db.execute("INSERT INTO settings_audit (changed_at, key, old_value, new_value)"
                           " VALUES (?,?,?,?)",
                           (datetime.now(timezone.utc).isoformat(), key, old, str(value)))
        except sqlite3.Error:
            pass                  # a trail that fails must never stop the setting being saved
    db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, str(value)))
    db.commit()
    _lang_memo[0] = None          # cheap and unconditional: any write re-reads the language once


def set_vehicle_capacity(vin: str, kwh: float) -> None:
    """Capacity onto ONE named car's row. The wizard uses it: it configures every car it found, and
    "current" has no meaning there — nothing is selected yet."""
    db = _conn_rw()
    db.execute("UPDATE vehicles SET capacity_kwh = ? WHERE lower(vin) = ?",
               (float(kwh), str(vin).lower()))
    db.commit()


def set_vehicle_capacity_current(kwh: float, nominal: float = None) -> None:
    """Mirror a capacity override onto the CURRENT vehicle's own row (vehicles.capacity_kwh), so the
    poller's per-vehicle energy math honours it — the poller reads the vehicle column, not the global
    setting, so writing only the global would leave the override ignored. Single-car today = the only
    row. Multi-car: 'current' IS the selected vehicle — writing the first car's capacity while
    looking at the second was an ~80% error on everything derived from a percentage (#186)."""
    db = _conn_rw()
    vid = _selected_or_first(db)
    if vid is None:
        return
    db.execute("UPDATE vehicles SET capacity_kwh = ? WHERE id = ?", (float(kwh), vid))
    if nominal is not None:
        db.execute("UPDATE vehicles SET capacity_nominal_kwh = ? WHERE id = ?", (float(nominal), vid))
    db.commit()


# ── Research / BetaTester mode (MateBetaTesterOnly build) ──────────────────────
def add_logbook_note(note: str) -> None:
    """Append a timestamped tester note (e.g. 'engine started to charge while driving')."""
    import time
    note = (note or "").strip()
    if not note:
        return
    db = _conn_rw()
    db.execute("INSERT INTO research_logbook (ts, note) VALUES (?, ?)",
               (int(time.time() * 1000), note[:2000]))
    db.commit()


def get_logbook(limit: int = 200):
    """Recent logbook notes, newest first → [{ts, note}]. Empty if the table isn't there yet."""
    try:
        rows = _get().execute(
            "SELECT ts, note FROM research_logbook ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        return [{"ts": r["ts"], "note": r["note"]} for r in rows]
    except Exception:  # noqa: BLE001
        return []


def count_raw_signals() -> int:
    """How many raw-signal rows have been captured (shown in the beta UI)."""
    try:
        return _get().execute(
            "SELECT COUNT(*) c FROM raw_signals_log WHERE vehicle_id = COALESCE(?, vehicle_id)",
            (_current_vehicle_id(),)).fetchone()["c"]
    except Exception:  # noqa: BLE001
        return 0


def latest_raw_signals() -> dict:
    """Latest value per raw signal id from the research capture — {sig_key: value}. Lets the REEV
    dashboard render from the last stored signals when a live cloud fetch isn't available (a replayed
    tester bundle, or a transient hiccup). Empty when nothing was captured (the normal build)."""
    try:
        rows = _get().execute(
            "SELECT sig_key, value FROM raw_signals_log WHERE id IN ("
            "  SELECT MAX(id) FROM raw_signals_log"
            "   WHERE vehicle_id = COALESCE(?, vehicle_id) GROUP BY sig_key)",
            (_current_vehicle_id(),)).fetchall()
        return {r["sig_key"]: r["value"] for r in rows}
    except Exception:  # noqa: BLE001
        return {}


def get_raw_signal_rows():
    """All captured raw-signal rows (ts, sig_key, value), oldest first — for the export."""
    try:
        rows = _get().execute(
            "SELECT ts, sig_key, value FROM raw_signals_log "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) ORDER BY ts ASC",
            (_current_vehicle_id(),)).fetchall()
        return [(r["ts"], r["sig_key"], r["value"]) for r in rows]
    except Exception:  # noqa: BLE001
        return []


def get_db_size_bytes() -> int:
    """Total on-disk size of the SQLite DB (main file + WAL/SHM sidecars)."""
    total = 0
    for suffix in ("", "-wal", "-shm"):
        try:
            total += os.path.getsize(DB_PATH + suffix)
        except OSError:
            pass
    return total


def get_trip_track(trip_id: int) -> list[dict]:
    """Full ordered GPS track for one trip (for GPX export — not downsampled). Group-aware: a
    merged trip returns the union of all its segments' tracks, in chronological order."""
    db = _get()
    ids = _segment_ids(db, trip_id)
    ph = ",".join("?" * len(ids))
    rows = db.execute(
        "SELECT recorded_at, latitude, longitude, speed_kmh, soc FROM trip_positions "
        f"WHERE trip_id IN ({ph}) AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "ORDER BY recorded_at, id",
        ids,
    ).fetchall()
    return [dict(r) for r in rows]


def checkpoint() -> None:
    """Flush the WAL into the main DB file so a file copy/download is consistent."""
    c = _conn_rw()
    try:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.commit()
    finally:
        c.close()


_SECRET_PREFIX = "enc:v1:"                                    # marks Fernet-encrypted secrets (crypto._PREFIX)
_RESTORE_REQUIRED_TABLES = frozenset({"settings", "vehicles", "positions"})


def _safe_unlink(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _db_snapshot(dest: str) -> None:
    """Copy the live DB to `dest` as a CONSISTENT point-in-time snapshot, using SQLite's own backup
    API — which holds a read transaction for the copy, so a writer committing meanwhile cannot show
    through half-applied. Separate function so the export can fall back when it raises."""
    src = sqlite3.connect(DB_PATH, timeout=30)
    try:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()


def gzip_db_stream(path: str | None = None, chunk_size: int = 256 * 1024):
    """Yield the SQLite database as a gzip byte stream, read and compressed in chunks so even a large
    backup never lands in memory whole (disc #264). The Export endpoint serves this as
    `leapmotor_mate.db.gz`; restore_database transparently un-gzips it, and a raw .db still restores.
    Level 6 — SQLite's telemetry rows gzip well, and 6 keeps the CPU cost small on a Pi.

    With no `path`, a SNAPSHOT of the live DB is taken first and that is what gets streamed. The
    checkpoint the caller does only settles instant zero: the poller keeps writing for the whole
    download, which on a Pi with a big database and a slow line lasts minutes. Measured — a download
    that began at 4000 rows, with 4000 written midway, produced a backup of 4005: not the state
    before, not the state after, an instant that never existed. (It was not corrupt; a VACUUM
    rewriting pages under the reader could go further, but that was not reproduced.)

    ⚠️ The snapshot needs room for a second copy of the DB for as long as the download lasts. If it
    cannot be taken — no disk space, an I/O error — the old behaviour is used instead: an imperfect
    backup beats no backup, and nobody loses the export because their device is full.

    An explicit `path` is streamed as-is, with no snapshot: it already IS a file nobody is writing."""
    tmp = None
    if not path:
        tmp = f"{DB_PATH}.snapshot.tmp"
        _safe_unlink(tmp)                      # un residuo di uno scaricamento interrotto a forza
        try:
            _db_snapshot(tmp)
            path = tmp
        except Exception as e:                 # noqa: BLE001 — spazio, I/O, permessi: si ripiega
            # Il ripiego NON è silenzioso: chi legge i registri deve poter sapere che quel backup
            # è stato preso alla vecchia maniera. `db_reader` non ha un registro suo (9000 righe che
            # non registrano niente), quindi si prende quello di sistema qui, come gli altri import
            # locali di questo file.
            import logging
            logging.getLogger("db_reader").warning(
                "backup snapshot failed (%s) — streaming the live file instead", e)
            _safe_unlink(tmp)
            tmp, path = None, DB_PATH
    comp = zlib.compressobj(6, zlib.DEFLATED, 31)   # wbits=31 → gzip header/trailer (not bare deflate)
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                out = comp.compress(chunk)
                if out:
                    yield out
        tail = comp.flush()
        if tail:
            yield tail
    finally:
        # Anche se l'utente chiude il browser a metà: il generatore viene chiuso e si passa di qui,
        # altrimenti ogni scaricamento interrotto lascerebbe una copia del database sul volume.
        if tmp:
            _safe_unlink(tmp)


# The largest database a .db.gz backup may hold. gzip reaches about 1000:1 on a file of zeros, so a
# few megabytes uploaded could ask for gigabytes; this is far above any real installation's database
# and well below a disk.
RESTORE_MAX_BYTES = 4 * 1024 ** 3


def _gunzip_backup(blob: bytes, path: str, chunk_size: int = 256 * 1024) -> None:
    """Write the database inside a gzip backup to `path`, a chunk at a time, so it is never in memory
    whole — the export streams for the same reason (gzip_db_stream) — and refuse one that would grow
    past RESTORE_MAX_BYTES. Raises ValueError; the caller removes the file.

    zlib, not gzip: zlib is already in every build (zipfile's ZIP_DEFLATED pulls it), so this needs no
    new module in the frozen MateDesktop shell. wbits=31 decodes the gzip wrapper; our export writes
    one gzip member."""
    inflate = zlib.decompressobj(31)
    written = 0
    try:
        with open(path, "wb") as f:
            # Fed a slice at a time: what a call leaves unread (unconsumed_tail) is a copy, and a
            # copy of the rest of a whole backup at every step would cost more than the restore.
            for start in range(0, len(blob), chunk_size):
                data = blob[start:start + chunk_size]
                while data and not inflate.eof:
                    out = inflate.decompress(data, chunk_size)
                    written += len(out)
                    if written > RESTORE_MAX_BYTES:
                        raise ValueError("backup is too large")
                    f.write(out)
                    data = inflate.unconsumed_tail
                if inflate.eof:
                    break
    except zlib.error as e:                # any malformed gzip is a bad upload, not a server bug
        raise ValueError("not a valid gzip backup") from e
    if not inflate.eof:
        raise ValueError("not a valid gzip backup")


def _check_backup(con, path: str) -> set:
    """The tables of an uploaded database, or ValueError when it is damaged or is not Mate's. The size comes
    first: SQLite reads the missing end of a cut last page as zeros, and no check sees that."""
    try:
        page = con.execute("PRAGMA page_size").fetchone()[0]
        if os.path.getsize(path) % page:
            raise ValueError("the file is cut short")
        found = con.execute("PRAGMA integrity_check(1)").fetchone()[0]
        if found != "ok":
            raise ValueError("integrity check: %s" % found)
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.OperationalError:                  # this machine's trouble, not the file's
        raise
    except sqlite3.DatabaseError as e:
        raise ValueError("a damaged database: %s" % e) from e
    missing = _RESTORE_REQUIRED_TABLES - tables
    if missing:
        raise ValueError("not a LeapMotor Mate backup (missing tables: %s)" % ", ".join(sorted(missing)))
    return tables


def restore_database(blob: bytes) -> dict:
    """Replace the live DB with an uploaded `leapmotor_mate.db` backup — losing ZERO data — while
    KEEPING the current install's freshly-entered credentials, so the user stays logged in.

    Why the secret-splice: the backup's own secrets were sealed with a DIFFERENT `/data/secret.key`
    (never exported, for security), so they'd be unreadable on this install. We therefore carry over
    the CURRENT encrypted secrets (the login the user just did) into the restored DB; EVERYTHING else
    — every row of research signals, trips, charges, positions, logbook, settings — comes from the
    backup byte-for-byte. If the user restored BEFORE logging in, there are no fresh secrets to keep
    and they simply log in afterwards. The page password set here stays too: the backup's row left
    Mate open when the backup was older than the password. With none set here, the backup's returns.

    Raises ValueError on a damaged/foreign file WITHOUT touching the live DB; any other error leaves it
    as it was too, since the copy into it is one transaction. The caller restarts the app
    (exit 42 → run.sh) so both processes reopen the restored DB and run migrations.

    The backup goes INTO the live database, through SQLite's own backup API, never over it: the
    poller holds the database open for as long as it runs, and on Windows a file another process
    holds cannot be replaced — every restore on MateDesktop for Windows answered HTTP 500 with
    `[WinError 5] Accesso negato` (#383, @matttiaromano; measured on 1.2.0 with 4.7.17). The page copy takes SQLite's write lock, so a poller
    write waits for it as for any other; the file name, and the poller's handle, stay untouched.
    → tests/test_a_restore_does_not_replace_the_file_the_poller_holds.py"""
    tmp = DB_PATH + ".restore.tmp"
    try:
        if blob[:2] == b"\x1f\x8b":                   # a gzip-compressed backup (.db.gz, disc #264)
            _gunzip_backup(blob, tmp)
        else:
            with open(tmp, "wb") as f:
                f.write(blob)
        with open(tmp, "rb") as f:
            if f.read(16) != b"SQLite format 3\x00":
                raise ValueError("not a valid SQLite database file")
        # The connection is closed before the file is deleted on EVERY path: a refused backup left
        # its temporary file behind on Windows, where an open file cannot be removed (the Windows
        # CI job, the first time it ran these tests).
        con = sqlite3.connect(tmp)
        try:
            con.row_factory = sqlite3.Row
            tables = _check_backup(con, tmp)
            # Carry over the CURRENT (fresh) encrypted secrets so the just-entered login survives the swap.
            from auth import PASSWORD_SETTING
            rw = _conn_rw()
            try:
                fresh = rw.execute("SELECT key, value FROM settings WHERE value LIKE ? OR (key = ? AND value <> '')",
                                   (_SECRET_PREFIX + "%", PASSWORD_SETTING)).fetchall()
            finally:
                rw.close()
            con.execute("DELETE FROM settings WHERE value LIKE ?", (_SECRET_PREFIX + "%",))
            for r in fresh:
                con.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (r["key"], r["value"]))
            con.commit()
            counts = {}
            for t in ("raw_signals_log", "positions", "trips", "charges", "research_logbook"):
                counts[t] = con.execute("SELECT COUNT(*) c FROM \"%s\"" % t).fetchone()["c"] if t in tables else 0
        finally:
            con.close()
    except Exception:
        _safe_unlink(tmp)
        raise
    try:
        src = sqlite3.connect(tmp)
        dst = sqlite3.connect(DB_PATH, timeout=30)
        try:
            src.backup(dst)                        # every page of the backup into the live file
            try:
                dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error as e:             # restored already: the next start checkpoints
                logging.getLogger("db_reader").warning("checkpoint after the restore failed: %s", e)
        finally:
            dst.close()
            src.close()
    finally:
        _safe_unlink(tmp)
    return {"counts": counts, "secrets_preserved": len(fresh)}


def abrp_cars_without_token() -> list[str]:
    """Cars that would send NOTHING to ABRP — the ones with no token of their own, once there is
    more than one car. With a single car the install-wide token still covers it, so the list is
    empty and nothing is claimed. Shown in Settings because otherwise the silence is invisible:
    the second car simply never appears on ABRP and nobody says why."""
    vehicles = get_vehicles()
    if len(vehicles) < 2:
        return []
    out = []
    for v in vehicles:
        vin = (v.get("vin") or "")
        if not get_secret(f"abrp_token_{vin.lower()}", ""):
            out.append(v.get("car_type") or vin[-6:])
    return out


def abrp_token_in_use() -> bool:
    """Whether ABRP would actually send anything, which is not the same as "a token exists".

    Mirrors the poller's rule in `Database.get_abrp_token`: a per-car token counts always, the
    install-wide one only while there is a single car. With two cars and nothing but the shared
    token the poller sends NOTHING — so a status dot reading that key alone would report "active"
    over silence, which is the kind of green light that costs an afternoon to disbelieve."""
    vehicles = get_vehicles()
    if any(get_secret(f"abrp_token_{(v.get('vin') or '').lower()}", "") for v in vehicles):
        return True
    return len(vehicles) <= 1 and bool(get_secret("abrp_token", ""))


def get_secret(key: str, default: str = "") -> str:
    """Read a secret setting, decrypting transparently (plaintext passes through)."""
    return crypto.decrypt(get_setting(key, default))


def set_secret(key: str, value: str) -> None:
    """Write a secret setting encrypted at rest (matches the poller's crypto/key)."""
    set_setting(key, crypto.encrypt(value or ""))


def _pin_key(vin: str) -> str:
    return f"leapmotor_pin_{str(vin).lower()}"


def get_operate_pin(vin: str = "") -> str:
    """The four digits that authorise a command ON THIS CAR (#186, @cookingeek).

    It was one PIN for the install. Eight steps of multi-car work made the battery capacity, the
    range-extender flag, the declared abilities, the model and the Home Assistant entities into facts
    about a *car* — and left the PIN behind. With two cars whose PINs differ, every command to the
    second one would have failed, and **only the commands**: reads carry no PIN, so the pages would
    have looked perfectly healthy while the buttons quietly did nothing.

    🔑 The cloud checks it per VIN — `/operPwd/verify` takes `operatePassword` *and* `vin` — and the
    PIN is set on the car itself, so each car has its own. `LEAPMOTOR_PIN` gives every car the same
    one, for an install configured from its environment.
    """
    if not vin:
        row = None
        try:
            row = _get().execute("SELECT vin FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id "
                                 "LIMIT 1", (_current_vehicle_id(),)).fetchone()
        except sqlite3.Error:
            pass
        vin = (row["vin"] if row and row["vin"] else "")
    return (get_secret(_pin_key(vin), "") if vin else "") or os.environ.get("LEAPMOTOR_PIN", "")


def set_operate_pin(pin: str, vin: str) -> None:
    """Store one car's PIN — or clear it, which leaves that car with `LEAPMOTOR_PIN` or none."""
    set_secret(_pin_key(vin), pin or "")


def boost_selected_car(seconds: float = 60.0) -> None:
    """Poll the car you are LOOKING AT quickly for a while, after a command from the page (#186).

    Per car, like everything else the poller schedules: one shared flag meant a command sent to the
    car in the garage also woke the one on the motorway — small, but it spends that car's cloud
    budget on a state nobody asked about. With no car registered yet it falls back to the shared key,
    which is what a fresh install has."""
    import time as _t
    vin = ""
    try:
        row = _get().execute("SELECT vin FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id "
                             "LIMIT 1", (_current_vehicle_id(),)).fetchone()
        vin = (row["vin"] if row and row["vin"] else "")
    except sqlite3.Error:
        pass
    key = f"boost_until_{vin.lower()}" if vin else "boost_until"
    set_setting(key, str(_t.time() + seconds))


def boost_every_car(seconds: float) -> None:
    """Poll every car quickly for a while — for a caller that cannot say which car it means: the
    "getting in the car" shortcut behind /api/boost. Same per-car key as boost_selected_car."""
    import time as _t
    until = str(_t.time() + seconds)
    for v in get_vehicles():
        set_setting(f"boost_until_{v['vin'].lower()}", until)


def per_car_pin_keys() -> list:
    """The per-car PIN settings that exist, so the boot decryption check can name them (#227)."""
    try:
        return [r["key"] for r in _get().execute(
            "SELECT key FROM settings WHERE key LIKE 'leapmotor_pin\\_%' ESCAPE '\\'").fetchall()]
    except sqlite3.Error:
        return []


# The secrets kept encrypted at rest. Mirrors poller/db.py's SECRET_KEYS — the same nine settings
# seen from the other process.
SECRET_KEYS = ("leapmotor_pass", "leapmotor_pin", "abrp_token", "mqtt_pass",
               "geocoder_key", "ha_token", "ocm_key", "tomtom_key", "ntfy_token")


_decryption_reported = False


def check_decryption() -> list:
    """Say — once, at boot, and in words — that the stored secrets belong to a key we no longer
    have. Returns the names of the unreadable ones.

    The poller has had this since the encryption landed. The web did not, and the web is the screen
    people are looking at: @Ng-EY (#227) restored a database whose secrets belonged to a
    `secret.key` a clean Docker restart had replaced, and got **101 identical generic warnings**
    with no hint of what to do. The instruction he needed already existed — in the other process's
    log, which he had no reason to open.
    """
    lost = []
    try:
        # …and the per-car PINs, which are not a fixed list: a secret missing from this check goes
        # missing in silence, which is the very thing #227 was about.
        for key in list(SECRET_KEYS) + per_car_pin_keys():
            if not crypto.can_decrypt(get_setting(key)):
                lost.append(key)
    except sqlite3.Error:
        return []
    global _decryption_reported
    if lost and not _decryption_reported:
        # Once per PROCESS, not once per call: `uvicorn.run("main:app")` imports web/main.py a
        # second time in the same process (as `main`, after `__main__`), so every module-level line
        # in it fires twice — that is riri19's doubled diagnostics. The flag lives HERE because
        # `db_reader` is cached in sys.modules and is therefore the one object both copies share.
        _decryption_reported = True
        # This module has no logger of its own — it is a reader, and every other message it could
        # want to emit belongs to its caller. One import here beats a module-level logger that
        # nothing else would ever use.
        import logging
        logging.getLogger("mate.web").error(
            "Cannot decrypt %d stored secret(s) (%s): wrong or missing /data/secret.key. "
            "Restore the key together with the database, or re-enter these in Settings. "
            "Trips and charges are not encrypted and are unaffected.",
            len(lost), ", ".join(lost))
    return lost


def get_or_create_device_id() -> str:
    """One stable device_id for this Mate install, shared by poller and web.
    Must match the poller's value so the whole app is a single Leapmotor device on
    the shared app cert (a random per-login device_id kept evicting other clients).
    INSERT OR IGNORE so poller and web converge on the same value."""
    import uuid
    did = get_setting("mate_device_id")
    if not did:
        db = _conn_rw()
        db.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?,?)",
            ("mate_device_id", uuid.uuid4().hex),
        )
        db.commit()
        did = get_setting("mate_device_id")
    return did


def is_setup_complete() -> bool:
    return get_setting("setup_complete") == "1"


# The UI language is read for EVERY number displayed (units.decimal_point / main._nice put the
# decimal separator where the language wants it), and a settings row costs ~0.5 ms to fetch — on a
# page with 200 figures that would be 100 ms of pure lookup. It changes about once in the life of
# an install, so it is memoised and the memo is dropped by set_setting when anything is written.
_lang_memo: list = [None]


def get_language() -> str:
    if _lang_memo[0] is None:
        _lang_memo[0] = get_setting("language", "en")
    return _lang_memo[0]


def range_at_charge_target(range_km, soc, charge_limit):
    """Estimated range at the car's charge target (disc #266, @adoewa): the same range ÷ SoC
    extrapolation the Overview showed at a fixed 100%, now aimed at `charge_limit` — the SoC the car
    will actually stop at. Returns {"km", "pct"}; pct falls back to 100 when charge_limit is None (the
    car hasn't reported a limit yet), so the figure is unchanged until a target is known. None when
    range or SoC can't carry an estimate."""
    if range_km is None or not soc or soc <= 0:
        return None
    pct = charge_limit or 100
    return {"km": range_km / soc * pct, "pct": pct}


# ── Currency ──────────────────────────────────────────────────────────────────
# Monetary amounts are formatted via the Jinja `money` filter using this table.
# Stored setting `currency` holds the ISO 4217 code; default EUR keeps the old
# behaviour. `pos` = symbol placement, `dec` = decimal digits. Names stay in
# English (international convention) so they need no translation.
CURRENCIES = {
    "EUR": {"name": "Euro",            "symbol": "€",   "pos": "after",  "dec": 2},
    "USD": {"name": "US Dollar",       "symbol": "$",   "pos": "before", "dec": 2},
    "GBP": {"name": "British Pound",   "symbol": "£",   "pos": "before", "dec": 2},
    "CHF": {"name": "Swiss Franc",     "symbol": "CHF", "pos": "before", "dec": 2},
    "SEK": {"name": "Swedish Krona",   "symbol": "kr",  "pos": "after",  "dec": 2},
    "NOK": {"name": "Norwegian Krone", "symbol": "kr",  "pos": "after",  "dec": 2},
    "DKK": {"name": "Danish Krone",    "symbol": "kr",  "pos": "after",  "dec": 2},
    "ISK": {"name": "Icelandic Króna", "symbol": "kr.", "pos": "after",  "dec": 0},
    "PLN": {"name": "Polish Złoty",    "symbol": "zł",  "pos": "after",  "dec": 2},
    "CZK": {"name": "Czech Koruna",    "symbol": "Kč",  "pos": "after",  "dec": 2},
    "HUF": {"name": "Hungarian Forint","symbol": "Ft",  "pos": "after",  "dec": 0},
    "RON": {"name": "Romanian Leu",    "symbol": "lei", "pos": "after",  "dec": 2},
    "BGN": {"name": "Bulgarian Lev",   "symbol": "лв",  "pos": "after",  "dec": 2},
    "HRK": {"name": "Croatian Kuna",   "symbol": "kn",  "pos": "after",  "dec": 2},
    "TRY": {"name": "Turkish Lira",    "symbol": "₺",   "pos": "before", "dec": 2},
    "CAD": {"name": "Canadian Dollar", "symbol": "$",   "pos": "before", "dec": 2},
    "AUD": {"name": "Australian Dollar","symbol": "$",  "pos": "before", "dec": 2},
    "NZD": {"name": "New Zealand Dollar","symbol": "$", "pos": "before", "dec": 2},
    "JPY": {"name": "Japanese Yen",    "symbol": "¥",   "pos": "before", "dec": 0},
    "CNY": {"name": "Chinese Yuan",    "symbol": "¥",   "pos": "before", "dec": 2},
    "INR": {"name": "Indian Rupee",    "symbol": "₹",   "pos": "before", "dec": 2},
    "BRL": {"name": "Brazilian Real",  "symbol": "R$",  "pos": "before", "dec": 2},
    "MXN": {"name": "Mexican Peso",    "symbol": "$",   "pos": "before", "dec": 2},
    "ZAR": {"name": "South African Rand","symbol": "R", "pos": "before", "dec": 2},
    "RUB": {"name": "Russian Ruble",   "symbol": "₽",   "pos": "after",  "dec": 2},
    "UAH": {"name": "Ukrainian Hryvnia","symbol": "₴",  "pos": "after",  "dec": 2},
    "ILS": {"name": "Israeli Shekel",  "symbol": "₪",   "pos": "before", "dec": 2},
    "KRW": {"name": "South Korean Won","symbol": "₩",   "pos": "before", "dec": 0},
    "SGD": {"name": "Singapore Dollar","symbol": "$",   "pos": "before", "dec": 2},
    "HKD": {"name": "Hong Kong Dollar","symbol": "$",   "pos": "before", "dec": 2},
    "THB": {"name": "Thai Baht",       "symbol": "฿",   "pos": "before", "dec": 2},
    "MYR": {"name": "Malaysian Ringgit","symbol": "RM", "pos": "before", "dec": 2},
}
_DEFAULT_CURRENCY = "EUR"


def get_currency_code() -> str:
    code = get_setting("currency", _DEFAULT_CURRENCY)
    return code if code in CURRENCIES else _DEFAULT_CURRENCY


def get_currency() -> dict:
    """Full metadata dict for the configured currency (always valid)."""
    return CURRENCIES[get_currency_code()]


def set_currency(code: str) -> None:
    if code in CURRENCIES:
        set_setting("currency", code)


def get_charge_prices() -> dict:
    db = _get()
    rows = db.execute(
        "SELECT key, value FROM settings WHERE key LIKE 'price_%_kwh'"
    ).fetchall()
    return {r["key"]: float(r["value"]) for r in rows}


# ── Charging-cost configuration (flat 24h vs time-of-use bands) ───────────────
# Stored in `settings`: cost_mode = 'flat'|'tou', tou_method = 'split'|'start',
# tou_bands = JSON list of {start, end, prices:{HOME,AC,FAST,HPC}}. The flat
# price_*_kwh values double as the "off-band" price in time-of-use mode.
_TOU_TYPES = ["HOME", "AC", "FAST", "HPC"]

# Every pricing mode the Costs page offers. ONE list, read by both the writer (`save_cost_modes`)
# and the reader (`get_cost_config`) — they used to carry a copy each, and when 'custom_kwh' shipped
# (v3.14.24, beta #13) only the reader's copy was updated: the page offered the mode, the save threw
# it away, and it came back 'flat' on the next load. Adding a mode means adding it HERE, once.
_COST_MODES = ("flat", "tou", "dynamic", "custom_kwh", "solar_manual")


def _mode_allowed(ctype: str, mode: str) -> bool:
    """Dynamic (HA sensor) is HOME-ONLY (Silvio 02/07): no HA integration exposes a price for
    public AC/DC/HPC charging — those are operator-billed, not a home tariff — so 'dynamic' on
    an away type is never a valid choice, whatever wrote it (UI, a raw API call, or a value
    saved before this rule existed).

    'custom_kwh' is HOME-only for the same reason turned around: it prices the charge on a
    kWh figure the OWNER's own HA helper produces (beta #13, @ebagnoli — solar at home, where
    only part of a charge is bought from the grid). Nobody has such a helper for a public
    charger, and the operator's bill is not ours to second-guess.

    'solar_manual' (#272, @kingean93) is the same case without Home Assistant: the owner types the
    solar kWh of each charge and Mate subtracts them from the measured wallbox energy. HOME-only
    for the same reason — a public charger delivers nobody's roof."""
    return (mode in ("flat", "tou")
            or (mode in ("dynamic", "custom_kwh", "solar_manual") and ctype == "HOME"))


def get_cost_config() -> dict:
    """Pricing config for the Costs page: mode, calc method and the user bands.

    `modes` (#106 fix) = the pricing mode PER CHARGE TYPE {HOME,AC,FAST,HPC}, resolved from the
    `cost_modes` JSON setting; types not explicitly set — or set to a mode `_mode_allowed`
    rejects (dynamic on an away type) — default from the legacy global `cost_mode`, read-time
    resolution, no write migration. The legacy-'dynamic' default is CORRECTIVE, see
    `_default_mode_for`."""
    raw = get_setting("tou_bands", "")
    try:
        bands = json.loads(raw) if raw else []
        if not isinstance(bands, list):
            bands = []
    except (ValueError, TypeError):
        bands = []
    legacy = get_setting("cost_mode", "flat")
    try:
        m = json.loads(get_setting("cost_modes", "") or "{}")
        m = m if isinstance(m, dict) else {}
    except (ValueError, TypeError):
        m = {}
    modes = {t: (m.get(t) if m.get(t) in _COST_MODES and _mode_allowed(t, m.get(t))
                 else _default_mode_for(t, legacy))
             for t in _TOU_TYPES}
    return {
        "mode":   legacy,
        "modes":  modes,
        "method": get_setting("tou_method", "split"),
        "bands":  bands,
    }


def _default_mode_for(ctype: str, legacy: str) -> str:
    """Per-type default when `cost_modes` doesn't name a type. Legacy global 'dynamic' was a
    pricing BUG for away charges (the single home-tariff sensor priced public AC/DC/HPC too —
    spot prices can sit near zero → silently wrong costs, the #106 report): the fix's migration
    CORRECTS it rather than preserving it — dynamic carries over to HOME only, public types drop
    to their fixed base prices. flat/tou never had the bug → they apply to every type as
    before."""
    if legacy == "dynamic":
        return "dynamic" if ctype == "HOME" else "flat"
    return legacy


def save_cost_modes(modes: dict) -> None:
    """Persist the per-charge-type pricing modes (#106). Values are sanitised to the known modes
    AND to `_mode_allowed` (dynamic and custom_kwh are HOME-only — rejected here too, not just at
    read time, so a raw API call can't park an away type on them in storage); unknown/rejected/
    missing types fall back to the legacy global mode at read time. When all four types agree,
    the legacy `cost_mode` is aligned too, so single-mode users keep a coherent value
    everywhere.

    ⚠️ This tuple and `get_cost_config`'s are the SAME list read twice; keep them together. When
    'custom_kwh' shipped (v3.14.24, beta #13) only the reader learned it, so the mode the page
    offered was silently dropped on save and came back 'flat' on the next page load. The feature
    was untestable through the UI while its own test — which mocks get_cost_config — stayed green.
    `test_every_mode_the_page_offers_can_be_saved` now pins the page's menu to this list."""
    clean = {t: v for t, v in (modes or {}).items()
             if t in _TOU_TYPES and v in _COST_MODES and _mode_allowed(t, v)}
    set_setting("cost_modes", json.dumps(clean))
    vals = set(clean.values())
    if len(clean) == len(_TOU_TYPES) and len(vals) == 1:
        set_setting("cost_mode", vals.pop())


def get_dynamic_price_entity() -> str:
    """Saved HA entity_id for the 'dynamic sensor' pricing mode, or '' if none chosen."""
    return get_setting("dynamic_price_entity_id", "")


def save_dynamic_price_entity(entity_id: str) -> None:
    set_setting("dynamic_price_entity_id", (entity_id or "").strip())


def get_dynamic_price_entity_for(ctype: str) -> str:
    """Dynamic-price sensor for ONE charge type (#106 fix): the per-type choice from the
    `dynamic_price_entities` JSON map. Only HOME falls back to the legacy single entity (that
    sensor IS the home tariff — a pre-fix dynamic setup keeps its home pricing with zero
    reconfiguration). Other types get NO silent fallback: an away type explicitly set to
    dynamic without its own sensor prices at its base — falling back to the home sensor would
    re-introduce the very bug this fixes."""
    try:
        raw = get_setting("dynamic_price_entities", "")
        m = json.loads(raw) if raw else {}
        e = (m.get(ctype) or "").strip() if isinstance(m, dict) else ""
    except Exception:  # noqa: BLE001 — settings table may not exist in minimal test DBs
        e = ""
    if e:
        return e
    return get_dynamic_price_entity() if ctype == "HOME" else ""


def save_dynamic_price_entity_for(ctype: str, entity_id: str) -> None:
    if ctype not in _TOU_TYPES:
        return
    try:
        raw = get_setting("dynamic_price_entities", "")
        m = json.loads(raw) if raw else {}
        m = m if isinstance(m, dict) else {}
    except (ValueError, TypeError):
        m = {}
    m[ctype] = (entity_id or "").strip()
    set_setting("dynamic_price_entities", json.dumps(m))


def home_prices_by_solar() -> bool:
    """Whether Casa is priced by subtracting the owner's own solar (#272). Asked once PER CHARGE
    CARD, so it reads the one setting it needs instead of `get_cost_config()`, which also parses
    the time-of-use bands and resolves all four charge types: measured at 459 µs a call against
    18 µs here, and a month of charges asks this thirty times.

    Still routed through `_mode_allowed`, so a mode saved before that rule existed — or by a raw
    API call — cannot turn the field on for a type that may not have it."""
    try:
        m = json.loads(get_setting("cost_modes", "") or "{}")
    except (ValueError, TypeError):
        return False
    mode = m.get("HOME") if isinstance(m, dict) else None
    return mode == "solar_manual" and _mode_allowed("HOME", "solar_manual")


def get_custom_kwh_entity_for(ctype: str) -> str:
    """The HA entity holding the kWh THIS charge should be billed for (beta #13). No legacy
    fallback to anything: this setting is new, and an empty value means the mode prices on the
    measured energy like flat does — never on some other type's sensor."""
    try:
        raw = get_setting("custom_kwh_entities", "")
        m = json.loads(raw) if raw else {}
        return (m.get(ctype) or "").strip() if isinstance(m, dict) else ""
    except Exception:  # noqa: BLE001 — settings table may not exist in minimal test DBs
        return ""


def save_custom_kwh_entity_for(ctype: str, entity_id: str) -> None:
    if ctype not in _TOU_TYPES:
        return
    try:
        raw = get_setting("custom_kwh_entities", "")
        m = json.loads(raw) if raw else {}
        m = m if isinstance(m, dict) else {}
    except (ValueError, TypeError):
        m = {}
    m[ctype] = (entity_id or "").strip()
    set_setting("custom_kwh_entities", json.dumps(m))


# ── Ready-triggered "prepare now" automation (design agreed 2026-07-02) ────────
# One JSON setting, read every poll by poller/ready_automation.py (which re-sanitises
# independently — defense in depth, same pattern already used for the per-type pricing
# modes: a write-time and a read-time guard, neither trusting the other alone).
_READY_PRESETS    = {"cool", "heat", "vent", "defrost", "none"}
_READY_SEAT_MODES = {"off", "heat", "vent"}


def ready_automation_key(vin: str = "") -> str:
    """Where THIS car's ready-automation config lives. Same shape as the ABRP token: per-VIN, with
    the install-wide key still covering a single-car install and covering NOBODY once there are two
    — turning on the climate of one car on another car's orders is not a fallback, it is the wrong
    car acting."""
    v = (vin or _selected_vin() or "").lower()
    return f"ready_automation_{v}" if v else "ready_automation"


def _selected_vin() -> str:
    try:
        row = _get().execute("SELECT vin FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id "
                             "LIMIT 1", (_current_vehicle_id(),)).fetchone()
    except sqlite3.Error:
        return ""
    return (row["vin"] if row and row["vin"] else "")


def _ready_automation_raw(vin: str = "") -> str:
    own = get_setting(ready_automation_key(vin), "")
    if own:
        return own
    try:
        one_car = len(get_vehicles()) <= 1
    except sqlite3.Error:
        one_car = True
    return get_setting("ready_automation", "") if one_car else ""


def get_ready_automation_config() -> dict:
    """Sanitised config for the Prepara Veicolo page's automation section — of the SELECTED car."""
    try:
        raw = json.loads(_ready_automation_raw() or "{}")
        if not isinstance(raw, dict):
            raw = {}
    except (ValueError, TypeError):
        raw = {}
    ac_preset = raw.get("ac_preset")
    if ac_preset not in _READY_PRESETS:
        ac_preset = None
    try:
        ac_temperature = int(float(raw.get("ac_temperature")))
    except (TypeError, ValueError):
        ac_temperature = 22
    windows_pct = raw.get("windows_pct")
    try:
        windows_pct = None if windows_pct is None else max(0, min(int(windows_pct), 100))
    except (TypeError, ValueError):
        windows_pct = None

    def _seat(key):
        v = raw.get(key)
        return v if v in _READY_SEAT_MODES else "off"

    try:
        temp_value = float(raw.get("temp_value"))
    except (TypeError, ValueError):
        temp_value = 25.0
    return {
        "enabled":         bool(raw.get("enabled")),
        "temp_enabled":    bool(raw.get("temp_enabled")),
        "temp_comparator": raw.get("temp_comparator") if raw.get("temp_comparator") in (">", "<") else ">",
        "temp_value":      temp_value,
        "ac_preset":       ac_preset or "off",   # "off" is a real <select> option, ac_preset=None isn't
        "ac_temperature":  ac_temperature,
        "windows_pct":     windows_pct,
        "seat_driver":     _seat("seat_driver"),
        "seat_copilot":    _seat("seat_copilot"),
        "steering":        bool(raw.get("steering")),
        "mirror":          bool(raw.get("mirror")),
    }


def save_ready_automation_config(form) -> None:
    """Parse + sanitise the automation form (Werkzeug/Starlette FormData) and persist it as one
    JSON setting. Mirrors _parse_prepare_form's field names (ac_mode/ac_temperature/seat_driver/
    seat_copilot/steering/mirror — the shared bundle_fields() macro) plus the automation-only
    fields (enabled/temp_*/windows_*)."""
    ac_mode = (form.get("ac_mode") or "off").strip()
    ac_preset = ac_mode if ac_mode in _READY_PRESETS else None
    try:
        ac_temperature = int(float(form.get("ac_temperature") or 22))
    except (TypeError, ValueError):
        ac_temperature = 22
    windows_enabled = (form.get("windows_enabled") or "") in ("1", "on", "true", "True")
    windows_pct = None
    if windows_enabled:
        try:
            windows_pct = max(0, min(int(float(form.get("windows_pct") or 0)), 100))
        except (TypeError, ValueError):
            windows_pct = 0

    def _seat(name):
        v = form.get("seat_" + name) or "off"
        return v if v in _READY_SEAT_MODES else "off"

    try:
        temp_value = float(form.get("temp_value") or 25)
    except (TypeError, ValueError):
        temp_value = 25.0
    cfg = {
        "enabled":         (form.get("ready_enabled") or "") in ("1", "on", "true", "True"),
        "temp_enabled":    (form.get("temp_enabled") or "") in ("1", "on", "true", "True"),
        "temp_comparator": form.get("temp_comparator") if form.get("temp_comparator") in (">", "<") else ">",
        "temp_value":      round(temp_value, 1),
        "ac_preset":       ac_preset,
        "ac_temperature":  ac_temperature,
        "windows_pct":     windows_pct,
        "seat_driver":     _seat("driver"),
        "seat_copilot":    _seat("copilot"),
        "steering":        (form.get("steering") or "") in ("1", "on", "true", "True"),
        "mirror":          (form.get("mirror") or "") in ("1", "on", "true", "True"),
    }
    # On the SELECTED car: with two cars a single blob meant one climate answering for both.
    set_setting(ready_automation_key(), json.dumps(cfg))


def save_cost_config(mode: str, method: str, bands: list) -> None:
    """Persist the Costs-page config. Bands are sanitised to {start,end,prices}."""
    mode   = mode   if mode   in ("flat", "tou", "dynamic") else "flat"
    method = method if method in ("split", "start") else "split"
    clean = []
    for b in bands or []:
        if not isinstance(b, dict):
            continue
        start = str(b.get("start", "")).strip()
        end   = str(b.get("end", "")).strip()
        if not start or not end:
            continue
        prices, src = {}, (b.get("prices") or {})
        for t in _TOU_TYPES:
            try:
                prices[t] = round(float(src.get(t)), 4)
            except (TypeError, ValueError):
                prices[t] = None
        # Days of the week the band applies to (0=Mon … 6=Sun). Empty/invalid =
        # every day, so a band always applies somewhere.
        raw_days = b.get("days")
        days = sorted({int(d) for d in raw_days
                       if isinstance(d, (int, float)) and 0 <= int(d) <= 6}) \
            if isinstance(raw_days, list) else []
        if not days:
            days = list(range(7))
        clean.append({"start": start, "end": end, "days": days, "prices": prices})
    set_setting("cost_mode", mode)
    set_setting("tou_method", method)
    set_setting("tou_bands", json.dumps(clean))


def _parse_hhmm(s) -> Optional[int]:
    """'HH:MM' → minute-of-day (0–1440), or None if unparseable."""
    try:
        h, m = str(s).split(":")
        v = int(h) * 60 + int(m)
        return v if 0 <= v <= 24 * 60 else None
    except (ValueError, AttributeError):
        return None


def _time_in_window(minute: int, start_min: int, end_min: int) -> bool:
    """Is minute-of-day inside [start, end)? Handles windows crossing midnight
    (start > end, e.g. 23:30→06:30). start == end means the whole day."""
    if start_min == end_min:
        return True
    if start_min < end_min:
        return start_min <= minute < end_min
    return minute >= start_min or minute < end_min


def _band_covers(b: dict, weekday: int, minute: int) -> bool:
    """Does this band cover (weekday, minute-of-day)? A band crossing midnight (start > end,
    e.g. 23:30→07:30) is anchored to the day it STARTS: its pre-midnight part [start,24:00)
    applies when that day is in `days`; its post-midnight part [00:00,end) belongs to the
    PREVIOUS day's membership — so a Saturday-only off-peak band also covers the early Sunday
    hours, but a Sunday-only band does not."""
    days = b.get("days")
    if not isinstance(days, list) or not days:
        days = list(range(7))
    s, e = _parse_hhmm(b.get("start")), _parse_hhmm(b.get("end"))
    if s is None or e is None:
        return False
    if s == e:                                        # whole-day band
        return weekday in days
    if s < e:                                         # same-day window
        return s <= minute < e and weekday in days
    if minute >= s and weekday in days:               # crosses midnight: pre-midnight → this day
        return True
    return minute < e and (weekday - 1) % 7 in days   # post-midnight → previous day


def _match_band(bands: list, weekday: int, minute: int):
    """First band that covers this (weekday, minute-of-day), regardless of charge type."""
    for b in bands:
        if _band_covers(b, weekday, minute):
            return b
    return None


def _band_priced(bands: list, ctype: str) -> bool:
    """True se ALMENO UNA fascia prezza esplicitamente questo tipo di ricarica — zero compreso.

    Serve a separare due zeri che in archivio sono identici:
      · lo zero DIGITATO in una fascia   → è un prezzo, e «gratis» è la risposta giusta;
      · la tariffa BASE a zero            → non è un prezzo: quasi sempre l'ha scritta la pagina
        Costi da sola, che precompilava tutti e quattro i campi con `0.00`, e chi riempiva solo
        «Casa» si portava in archivio tre zeri mai toccati.

    Senza questa distinzione le due modalità rispondevano in modo opposto allo STESSO zero: a
    tariffa fissa la ricarica restava non prezzata, a fasce risultava gratis — 40 kWh in rapida
    pagati davvero entravano nella media come pagati zero e diluivano la miscela di ogni viaggio
    successivo. Si allinea al ramo a tariffa fissa, che questa regola ce l'ha da sempre, perché
    l'altra direzione prezzerebbe a zero le ricariche di chiunque abbia quello 0.00 in archivio.
    Per «questa ricarica è stata gratis» c'è il contrassegno apposta (#120)."""
    return any((b.get("prices") or {}).get(ctype) is not None for b in (bands or []))


def _resolve_band_price(bands: list, ctype: str, weekday: int, minute: int,
                        base: float, base_set: bool):
    """TYPE-AWARE band price for a moment (#106 fix): the first band covering this moment
    WITH a price set for this charge type wins — a blank cell means "this band is not for
    this type", so overlapping windows can serve different types (the home 23-07 off-peak and
    a public AC network's own 22-06 band coexist; each type reads its own). Previously the
    first time-matching band won for every type and a blank cell dropped straight to base,
    which silently killed any later overlapping band. No band prices this type at this
    moment → the type's base price (is_set=False when that base isn't configured either →
    not costed)."""
    for b in bands:
        if _band_covers(b, weekday, minute):
            bp = (b.get("prices") or {}).get(ctype)
            if bp is not None:
                return float(bp), True
    return base, base_set


def _next_charge_start_utc(db, started_at, exclude_ids=()) -> Optional[str]:
    """UTC start of the first charge beginning strictly after `started_at` (a raw stored
    value), or None. Used to cap a charge's power-sample window: an orphan/overlapping
    charge whose ended_at bled past a later charge (see the poller's close_orphan_charges)
    must NOT absorb the next charge's power samples into its own window or cost.

    `exclude_ids` are rows that are not "a later charge" at all: the other pieces of THIS
    plug-in, which the car split and a merge joined back (#341). Counting one of those as the
    next charge cut the session's own curve at its first piece."""
    holes = ",".join("?" * len(exclude_ids))
    try:
        row = db.execute(
            "SELECT MIN(started_at) AS s FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) AND started_at > ?"
            + (f" AND id NOT IN ({holes})" if exclude_ids else ""),
            (_current_vehicle_id(), started_at, *exclude_ids)
        ).fetchone()
    except sqlite3.Error:
        return None   # no charges table (isolated unit tests) → no cap
    return _iso_to_utc(row["s"]) if (row and row["s"]) else None


# ── Which `positions` rows belong to a charge ────────────────────────────────────────────────────
# `positions.charging` is the car's OWN flag (`poller/client._is_charging`, which needs a current
# into the pack of at least `_CHARGE_CURRENT_MIN_A` — the user's charge-detection setting, 2.0 A by
# default). Some cars stop asserting it while they are still charging. @arzthilfe's C10 (#341) drops
# it the moment his wallbox goes from 11 A to 8 A, because the pack current then reads 1.7 A:
#
#     22:17:21  plug=1 chg=1 A=-2.3      <- 11 A
#     22:17:52  plug=1 chg=0 A=-1.7      <- 8 A: the flag goes, the current does not
#
# and the night carries on at A=-1.6/-1.7 with `State: charging` and the SoC rising 78.9 → 92.2.
# 146 of that session's 1177 polls are flagged. The SESSION is right — the state machine also holds
# it on the cable — so it is one row, unmerged; only the queries that read it back by the raw flag
# lost seven hours of it, the power chart he reported among them.
#
# Inside a session's window a NEGATIVE pack current IS charge, whatever the flag says. The two extra
# gates are the ones `_is_charging` uses, for the same reason: a car in gear or moving has a strongly
# negative pack current from regen, and an abandoned session whose `ended_at` bled past the drive
# that followed it (poller.close_orphan_charges) would otherwise pull that drive in.
#
# MEASURED on a real 375k-row history: of the 8581 unflagged rows with a charging-sign current, the
# motion gate excludes 8580. The one it keeps is 69 s inside a session whose flag had not caught up —
# one that should count. And NO parked sample sits between -0.5 A and 0, so the floor is below
# everything measured rather than fitted to it.
_CHARGE_SAMPLE_MIN_A = 0.5     # |pack current| under this, parked, is not energy


def _charging_sample(alias: str = "") -> str:
    """SQL predicate: this row is a sample of the charge whose window contains it.

    ⚠️ Only sound INSIDE a charge's window. On its own it matches every regen frame of every drive
    (the motion gate is a guard against a bled window, not a substitute for the window).

    🔴 Matched by idx_positions_charge_sample (schema.py) literally, not derived from this
    function — moving `_CHARGE_SAMPLE_MIN_A` or this shape without moving the index's WHERE
    clause the same way turns every per-charge query back into a table walk."""
    q = f"{alias}." if alias else ""
    return (f"({q}charging = 1 OR ({q}charge_current_a <= -{_CHARGE_SAMPLE_MIN_A} "
            f"AND COALESCE({q}speed_kmh, 0) <= 2 AND COALESCE({q}gear, 'P') = 'P'))")


def _own_id(charge) -> tuple:
    """To exclude below: a charge being edited is still in the database with its old start, which may come after
    the new one and is no next charge."""
    return (charge["id"],) if "id" in charge.keys() and charge["id"] is not None else ()


def _power_window_bounds(db, started_at, ended_at, exclude_ids=()):
    """(lower_utc, upper, upper_is_exclusive) for a charge's charging=1 samples, capping
    the upper bound at the next charge's start so a window/cost never leaks across charges.
    When capped, the upper bound is EXCLUSIVE (the next charge owns samples at its start).
    `exclude_ids`: rows that are this same plug-in's other pieces — see _next_charge_start_utc."""
    lo = _iso_to_utc(started_at) or started_at
    hi = _iso_to_utc(ended_at) or lo
    nxt = _next_charge_start_utc(db, started_at, exclude_ids)
    if nxt and nxt <= hi:
        return lo, nxt, True
    return lo, hi, False


def _charge_group_span(db, charge_id: int, started_at, ended_at):
    """(start, end, other_piece_ids) for the whole plug-in this row belongs to.

    A charge the car reported as several rows is ONE session everywhere the user looks — the
    header, the kilowatt-hours, the duration all come from `_charge_group_stats`. Its power curve
    has to span the same thing (#341, @arzthilfe: turning the wallbox down from 11 A to 8 A ended
    the chart at that moment, while the session ran on for another nine hours).

    `end` is None when any piece is still running: an open session has no upper bound yet. Alone,
    the row's own two timestamps and no ids, which is the query every unmerged charge already made.

    Only the PARENT widens. It is the row the session is read from — a merged child keeps the
    window it always had, so nothing that asks for a piece by id starts seeing the session twice.

    The ids come back so the cap can skip them: the second piece starts exactly where the first
    ends, and `_next_charge_start_utc` counting it as "the next charge" is what trimmed the curve
    in the first place.

    ⚠️ The CURVE only. The cost and energy readers price each piece separately and the group sums
    them afterwards, so widening their window would bill the same kilowatt-hours twice.
    → tests/test_a_merged_charges_power_curve_covers_the_whole_session.py"""
    if not _charges_have_merge(db):
        return started_at, ended_at, ()
    kids = [r["id"] for r in db.execute(
        "SELECT id FROM charges WHERE merged_into_id = ?", (charge_id,)).fetchall()]
    if not kids:
        return started_at, ended_at, ()
    holes = ",".join("?" * len(kids))
    rows = db.execute(f"SELECT started_at, ended_at FROM charges WHERE id IN ({holes})",
                      tuple(kids)).fetchall()
    starts = [started_at] + [r["started_at"] for r in rows if r["started_at"]]
    ends = [ended_at] + [r["ended_at"] for r in rows]
    return min(starts), (max(ends) if all(ends) else None), (charge_id, *kids)


# The charges Home Assistant did not answer for, with no fixed price to use instead: asked for again some
# minutes later (price_charges_the_sensor_missed). The setting keeps them through a restart.
_SENSOR_WAITING = "sensor_price_waiting"
_SENSOR_RETRY_S = 600
_unanswered: set = set()
_sensor_ask_at = 0.0             # time.monotonic() before which a Home Assistant that was silent is left alone


def _dynamic_sensor_cost(charge, energy: float, base: float, ctype: str = None) -> Optional[float]:
    """Cost from a live HA price-sensor history (Nordpool/Tibber/ENTSO-E-style dynamic
    tariffs): integrate the charge's real power curve same as TOU 'split', but price each
    interval by the sensor's value AT that instant (step-hold — these sensors update once
    an hour) instead of a static band. Falls back to the flat base price whenever the sensor
    isn't configured, HA is unreachable, or it has no history for the window. With no base price
    either (the Costs page hides it beside a sensor), a charge HA did not answer for is noted in
    `_unanswered`, to be asked for again (#559).
    `ctype` (#106): the charge type, to resolve its own per-type sensor; None = legacy single."""
    entity_id = get_dynamic_price_entity_for(ctype) if ctype else get_dynamic_price_entity()
    if not entity_id or not charge["ended_at"]:
        return round(energy * base, 2) if base else None

    import ha_client   # local: ha_client imports db_reader, so this avoids a circular import
    db = _get()
    lo, hi, excl = _power_window_bounds(db, charge["started_at"], charge["ended_at"], _own_id(charge))
    rows = db.execute(
        "SELECT recorded_at, charge_voltage_v, charge_current_a FROM positions "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " AND recorded_at >= ? AND recorded_at "
        + ("<" if excl else "<=")
        + " ? ORDER BY recorded_at",
        (_current_vehicle_id(), lo, hi),
    ).fetchall()
    samples = []
    for r in rows:
        dt = _local_dt(r["recorded_at"])
        if dt is not None:
            power = abs((r["charge_voltage_v"] or 0) * (r["charge_current_a"] or 0)) / 1000.0
            samples.append((dt, power))
    if len(samples) < 2:
        return round(energy * base, 2) if base else None

    price_hist = ha_client.read_history(entity_id, lo, hi)
    if not price_hist:
        if price_hist is None and not base and "id" in charge.keys():
            _unanswered.add(charge["id"])
        return round(energy * base, 2) if base else None

    idx, total_e, weighted = 0, 0.0, 0.0
    for (dt0, p0), (dt1, p1) in zip(samples, samples[1:]):
        hours = (dt1 - dt0).total_seconds() / 3600.0
        if hours <= 0 or hours > 0.25:   # mirrors compute_cost's TOU-split gap guard
            continue
        e = (p0 + p1) / 2.0 * hours
        if e <= 0:
            continue
        ts0 = dt0.timestamp()
        while idx + 1 < len(price_hist) and price_hist[idx + 1][0] <= ts0:
            idx += 1
        total_e += e
        weighted += e * price_hist[idx][1]

    if total_e <= 0:
        return round(energy * base, 2) if base else None
    # scale the time-weighted average price onto the authoritative (SOC) energy, same as
    # the TOU-split method, so the total stays consistent with the energy shown elsewhere.
    return round(energy * (weighted / total_e), 2)


def _custom_kwh_cost(charge, energy: float, base: float, ctype: str = "HOME") -> Optional[float]:
    """Cost = the owner's OWN kWh figure x the fixed price, read from an HA entity at the end of
    the charge (beta #13, @ebagnoli).

    He has solar. The price never moves — 0.24 — but only part of a charge is bought: the rest came
    off his roof, and his HA helper is the only thing that knows the split. We answered "use Dynamic"
    twice and were twice told we had misunderstood, and he was right both times. Dynamic varies the
    PRICE and weights it over the power curve; what he has is a number of kWh, already worked out,
    and what he wants is one multiplication.

    So this reads the entity's LAST value inside the session's window (up to the car's close of it,
    since the helper may post its figure after the charge stopped adding energy) and multiplies. Not
    the rise across the window, not an average: the value, as Silvio put it — the helper's job is to present
    the kWh this charge should be billed for, and ours is to price them. That is a deliberate
    simplification: a helper exposing a lifetime counter instead of a per-charge figure will price
    a fortune, and no guard here can tell the two apart.

    ⚠️ It prices the charge and NOTHING else. The energy Mate reports stays the measured one
    (`_billed_kwh`) — these kWh are a payment fact, not the energy that reached the battery, and
    letting them into the totals would put two different quantities under one word.

    Falls back to energy x base whenever the entity is unset, HA is unreachable, or it has no
    history in the window — the same rule as dynamic: never leave a charge silently uncosted."""
    entity_id = get_custom_kwh_entity_for(ctype)
    flat = round(energy * base, 2) if base else None
    if not entity_id or not charge["ended_at"]:
        return flat

    import ha_client   # local: ha_client imports db_reader, so this avoids a circular import
    db = _get()
    closed = charge["closed_at"] if "closed_at" in charge.keys() else None
    lo, hi, _excl = _power_window_bounds(db, charge["started_at"], closed or charge["ended_at"], _own_id(charge))
    hist = ha_client.get_history(entity_id, lo, hi)
    if not hist:
        return flat
    kwh = hist[-1][1]
    if kwh is None or kwh < 0:
        return flat
    return round(kwh * base, 2)


def _solar_kwh_cost(charge, energy: float, base: float) -> Optional[float]:
    """Cost = (the measured energy MINUS the owner's own solar kWh) x the fixed price (#272,
    @kingean93).

    The sibling of `_custom_kwh_cost` for an owner with solar and no Home Assistant helper: there
    the entity states how many kWh were BOUGHT, here the owner types how many came off the roof and
    Mate subtracts. Opposite directions, same destination — and the subtraction is the one the owner
    can read straight off an inverter, which is why it is the number we ask for.

    `energy` is what the caller already resolved as the billed figure — the wallbox counter delta on
    a HOME charge that has one. That is the only basis this mode is offered against: the field is
    hidden where no meter measured the charge, because a subtraction needs a minuend that was
    measured, not a battery estimate standing in for one.

    Like every mode here it PRICES the charge and nothing else: the energy Mate reports stays the
    measured one. And like `custom_kwh` it falls back to energy x base whenever the figure is
    absent — a charge nobody typed a number on is a charge billed in full, never an uncosted one."""
    solar = charge["solar_kwh"] if "solar_kwh" in charge.keys() else None
    flat = round(energy * base, 2) if base else None
    if not base or solar is None or solar <= 0:
        return flat
    # Clamped rather than trusted: the route refuses a figure above the measured energy, but a
    # charge can be re-priced later against a meter total that shrank (a dropped implausible
    # wallbox reading, #46/#215), and a negative cost is not a discount anybody offers.
    return round(max(energy - solar, 0.0) * base, 2)


def compute_cost(charge, config: Optional[dict] = None, ac_kwh: Optional[float] = None):
    """Cost for ONE charge using the pricing config in effect *now*. This is the
    single place a charge's cost is set, and it is frozen afterwards (no retroactive
    recompute when prices/bands change later). Returns a float (0.0 = free) or None
    when the type/price isn't known yet.
        flat        → energy × base price for the charge's type
        TOU 'start' → price of the band matching the start day+time (else base)
        TOU 'split' → energy split across bands by the real power curve, each
                      sample priced by the band matching its own day+time
        dynamic     → same power-curve split as TOU 'split', priced by a live HA
                      sensor's history instead of a static band (see _dynamic_sensor_cost)
        custom_kwh  → the fixed price x a kWh figure the owner's own HA helper produces
                      (see _custom_kwh_cost) — for a charge only partly bought from the grid
        solar_manual→ the fixed price x (the measured energy MINUS the solar kWh the owner typed
                      on the charge itself) — the same case with no HA helper (see _solar_kwh_cost)

    `ac_kwh`: for HOME charges on a configured wallbox, the caller passes the real AC energy the
    wallbox delivered (what you actually pay the utility, incl. AC→DC conversion losses). When given
    (>0) it replaces the DC SOC-energy as the billed amount; otherwise we bill the DC energy (the only
    figure we have for public/away charges). The band-weighting (timing) is unchanged — AC and DC flow
    at the same times — so only the total energy differs.
    """
    location_type = charge["location_type"]
    # #120: a charge the user marked FREE (a home solar/free charge kept under Home) costs 0, full
    # stop — authoritative over any tariff and unconditional, so every recompute path (auto-confirm,
    # the one-time repairs, a re-tag) that routes through here keeps it at 0.
    if "is_free" in charge.keys() and charge["is_free"]:
        return 0.0
    # `ac_kwh` (when given) is the wallbox energy the poller MEASURED for this charge — the counter
    # delta start→stop, an exact figure, not an estimate. HOME charges are billed on it; everything
    # else (and HOME without a wallbox) on the battery (DC/SoC) energy. The caller picks which.
    energy = ac_kwh if (ac_kwh and ac_kwh > 0) else (charge["energy_added_kwh"] or 0)
    if not location_type or energy <= 0:
        return None
    if location_type == "FREE":
        return 0.0

    if "charging_place_rate" in charge.keys() and charge["charging_place_rate"] is not None:
        import charging_places
        return charging_places.cost(dict(charge), ac_kwh)

    if config is None:
        config = get_cost_config()
    prices = get_charge_prices()
    key = PRICE_KEYS.get(location_type, "")
    base_set = key in prices
    base = float(prices.get(key, 0.0) or 0.0)

    # Pricing mode PER CHARGE TYPE (#106): this charge's type picks its own mode; a config
    # without the per-type map (older caller / pre-#106 settings) falls back to the global one.
    mode = (config.get("modes") or {}).get(location_type) or config.get("mode", "flat")
    if mode == "dynamic" and not _mode_allowed(location_type, mode):
        mode = "flat"   # defense in depth — dynamic is HOME-only, whatever handed us this config

    if mode == "dynamic":
        return _dynamic_sensor_cost(charge, energy, base, ctype=location_type)

    if mode == "custom_kwh":
        return _custom_kwh_cost(charge, energy, base, ctype=location_type)

    if mode == "solar_manual":
        return _solar_kwh_cost(charge, energy, base)

    bands = config.get("bands") or []
    if mode != "tou" or not bands:
        return round(energy * base, 2) if base else None

    def _start_band_cost():
        dt = _local_dt(charge["started_at"])
        if dt is None:
            return round(energy * base, 2) if base else None
        price, is_set = _resolve_band_price(bands, location_type,
                                            dt.weekday(), dt.hour * 60 + dt.minute,
                                            base, base_set)
        if price == 0 and not _band_priced(bands, location_type):
            return None       # tariffa base a zero → non è un prezzo, come nel ramo a tariffa fissa
        return round(energy * price, 2)

    if config.get("method") == "start":
        return _start_band_cost()

    # An in-progress charge (no ended_at) has no integrable curve yet → price by start band.
    if not charge["ended_at"]:
        return _start_band_cost()

    # method 'split': integrate the power curve, price each interval by its band. The window
    # is capped at the next charge's start so an orphan/overlapping charge can't integrate a
    # later charge's power (which would also distort the band weighting).
    db = _get()
    lo, hi, excl = _power_window_bounds(db, charge["started_at"], charge["ended_at"], _own_id(charge))
    rows = db.execute(
        "SELECT recorded_at, charge_voltage_v, charge_current_a FROM positions "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " AND recorded_at >= ? AND recorded_at "
        + ("<" if excl else "<=")
        + " ? ORDER BY recorded_at",
        (_current_vehicle_id(), lo, hi),
    ).fetchall()
    samples = []
    for r in rows:
        dt = _local_dt(r["recorded_at"])
        if dt is not None:
            power = abs((r["charge_voltage_v"] or 0) * (r["charge_current_a"] or 0)) / 1000.0
            samples.append((dt, power))

    total_e, weighted, any_set = 0.0, 0.0, False
    for (dt0, p0), (dt1, p1) in zip(samples, samples[1:]):
        hours = (dt1 - dt0).total_seconds() / 3600.0
        if hours <= 0 or hours > 0.25:   # skip non-positive AND multi-hour gaps (charger
            continue                     # paused / poll miss): never price a phantom interval
                                         # across the gap (same guard as _charge_energy_below_soc)
        e = (p0 + p1) / 2.0 * hours
        if e <= 0:
            continue
        price, is_set = _resolve_band_price(bands, location_type,
                                            dt0.weekday(), dt0.hour * 60 + dt0.minute,
                                            base, base_set)
        any_set = any_set or is_set
        total_e += e
        weighted += e * price

    if total_e <= 0:               # no usable curve → fall back to the start band
        return _start_band_cost()
    if weighted == 0 and not _band_priced(bands, location_type):
        return None                # stessa regola del ramo "start": una base a zero non è un prezzo
    # scale the time-weighted average price onto the authoritative (SOC) energy,
    # so the total stays consistent with the energy shown elsewhere.
    return round(energy * (weighted / total_e), 2)


def _merged_piece_ids(db, charge_id: int) -> list:
    """Every OTHER row in the merge-group this charge belongs to; [] when it is alone — or when the
    poller has not added the column yet, which is the same rule as everywhere else here."""
    if not _charges_have_merge(db):
        return []
    row = db.execute("SELECT id, merged_into_id FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not row:
        return []
    parent = row["merged_into_id"] or row["id"]
    ids = [r["id"] for r in db.execute(
        "SELECT id FROM charges WHERE merged_into_id=?", (parent,)).fetchall()]
    if parent != charge_id:
        ids.append(parent)
    return [i for i in ids if i != charge_id]


def update_charge_type(charge_id: int, location_type: str,
                       manual_cost: Optional[float] = None,
                       gross_kwh: Optional[float] = None,
                       solar_kwh: Optional[float] = None,
                       *, cost_manual: Optional[bool] = None,
                       _segment: bool = False,
                       _free: Optional[int] = None,
                       _no_cost: bool = False) -> dict:
    """Set location_type and (re)compute the cost from the pricing config in effect now (flat or
    time-of-use). Frozen afterwards (the 'new charges only' rule). HOME charges are billed on the
    wallbox energy the POLLER measured at charge start/stop (charges.ac_energy_kwh = the counter
    delta — exact, not estimated) when available; otherwise, and for every other type, on the
    battery (DC/SoC) energy.

    `location_type` is ALWAYS the truthful physical type now (HOME/AC/FAST/HPC/FREE) — it used to
    double as 'MANUAL', a pricing-basis flag wearing a location's name, which meant picking Manual
    on a real HPC session lost its HPC tag for good. `cost_manual` (the charges.cost_manual column)
    carries that second meaning instead, independent of type: `True` (from the pencil-cost field,
    `set_charge_cost`) stores `manual_cost` verbatim and freezes it against every automatic
    recompute; `False` clears a manual price back to the computed one; `None` (every OTHER caller —
    a badge re-tag, a FREE toggle, a gross/solar edit) leaves it exactly as it was, so retagging a
    manually-priced charge's TYPE can never silently touch its PRICE. It still feeds the WAC like
    any priced charge (rate = cost ÷ billed DC energy)."""
    with _conn_rw() as db:
        out = _update_charge_type(db, charge_id, location_type, manual_cost, solar_kwh=solar_kwh,
                                  cost_manual=cost_manual, _segment=_segment, _free=_free,
                                  _no_cost=_no_cost, gross_kwh=gross_kwh)
    _remember_unanswered()
    return out


def _remember_unanswered() -> None:
    """Outside the charge's transaction: the settings are written on a connection of their own."""
    waiting = _sensor_waiting()
    if not _unanswered <= waiting:
        set_setting(_SENSOR_WAITING, json.dumps(sorted(waiting | _unanswered)))


def _sensor_waiting() -> set:
    try:
        return {int(i) for i in json.loads(get_setting(_SENSOR_WAITING, "[]"))}
    except (ValueError, TypeError):
        return set()


def price_charges_the_sensor_missed() -> int:
    """Ask Home Assistant again for the charges it did not answer for (#559); returns how many got their
    price. At most every ten minutes, and it stops at the first silence: each question can take the eight
    seconds of the timeout. An empty history is an answer, and ends the wait.

    One row at a time: the other pieces of a merged charge may have been priced from a history Home
    Assistant no longer has. What the owner said meanwhile stands: another type, a typed cost, free."""
    global _sensor_ask_at
    try:
        waiting = _sensor_waiting()
    except sqlite3.Error:            # fresh install: no settings yet
        return 0
    if not waiting or time.monotonic() < _sensor_ask_at:
        return 0
    _sensor_ask_at = time.monotonic() + _SENSOR_RETRY_S
    priced, vehicle = 0, _current_vehicle_id()
    for charge_id in sorted(waiting):
        row = get_charge(charge_id)
        if row and vehicle is not None and row["vehicle_id"] != vehicle:
            continue                 # its readings are looked up for the car on screen: it waits for its own
        _unanswered.discard(charge_id)
        if row and row["location_type"] == "HOME" and row["cost"] is None and not _paid_by_its_group(row):
            if update_charge_type(charge_id, "HOME", _segment=True).get("cost") is not None:
                priced += 1
            elif charge_id in _unanswered:
                break
        waiting.discard(charge_id)
    else:
        _sensor_ask_at = 0.0         # it answers
    set_setting(_SENSOR_WAITING, json.dumps(sorted(waiting)))
    return priced


def _paid_by_its_group(row: dict) -> bool:
    """Whether this charge has no cost of its own because a total typed for the whole group pays for it."""
    if row.get("cost_manual"):
        return True
    parent = get_charge(row["merged_into_id"]) if row.get("merged_into_id") else {}
    return bool(parent.get("cost_manual") or (parent.get("gross_kwh") or 0) > 0)


def _metered_kwh(charge: dict, gross: float | None) -> float | None:
    """The energy a charge is priced on when something metered it, else None: the battery's figure.

    A public charger has no meter Mate can read, so the owner may type what its display said
    (#222 @ghuaywen-ai). It plays exactly the role the wallbox counter plays at home: you pay
    for what left the charger, conversion losses included, so it PRICES the charge here — and
    since 04/08 it is ALSO the energy Mate reports for that charge. `_billed_kwh` takes it
    over the battery figure; the reasoning for that change lives in its docstring, not here."""
    meter = charge.get("ac_energy_kwh")
    if charge["location_type"] == "HOME" and meter and meter > 0:
        return meter
    return gross if gross and gross > 0 else None


def _update_charge_type(db, charge_id: int, location_type: str,
                        manual_cost: float | None = None,
                        gross_kwh: float | None = None,
                        solar_kwh: float | None = None,
                        *, cost_manual: bool | None = None,
                        _segment: bool = False,
                        _free: int | None = None,
                        _no_cost: bool = False) -> dict:
    """Write the parent and its pieces within the caller's transaction."""
    if location_type not in CHARGE_TYPES:
        return {}
    row = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not row:
        return {}

    charge = dict(row)
    charge["location_type"] = location_type
    # #120: the FREE mark is HOME-only — switching to any other type drops it (free-away is the
    # FREE location_type). Kept as-is when the charge stays HOME.
    free = 1 if (location_type == "HOME" and
                 (charge.get("is_free") if _free is None else _free)) else 0
    charge["is_free"] = free
    gross = gross_kwh if gross_kwh is not None else (
        charge["gross_kwh"] if "gross_kwh" in charge.keys() else None)
    # #272 — the solar figure the owner typed, read by `_solar_kwh_cost` off this same dict. Put
    # the incoming value in BEFORE compute_cost runs, or the price would be computed against the
    # figure the row still holds and only the column would change.
    if solar_kwh is not None:
        charge["solar_kwh"] = solar_kwh
    billed = _metered_kwh(charge, gross)

    if _no_cost:
        # A piece of a group whose price is the GROUP's and already sits on the row that carries it
        # (a manually-priced total, or a typed #222 meter reading). The page SUMS the pieces, so a
        # second figure here would bill the same energy twice. The flag itself is untouched — this
        # piece has no cost to freeze or thaw either way.
        cost, new_cost_manual = None, charge.get("cost_manual")
    elif manual_cost is not None or cost_manual is True:
        # A new (or re-typed) manual total from the pencil-cost field.
        cost = round(manual_cost, 2) if manual_cost is not None else charge.get("cost")
        new_cost_manual = 1
    elif cost_manual is False:
        # The pencil-cost field was cleared: fall back to the computed default.
        cost, new_cost_manual = compute_cost(charge, ac_kwh=billed), 0
    elif charge.get("cost_manual"):
        # An ordinary re-tag (badge click, FREE toggle, gross/solar edit) on a charge that is
        # ALREADY manually priced: the type may be wrong and worth fixing, the price the owner
        # typed is not — leave both the cost and the flag exactly as they are.
        cost, new_cost_manual = charge.get("cost"), 1
    else:
        cost = compute_cost(charge, ac_kwh=billed)   # returns 0.0 when the charge is marked free
        new_cost_manual = 0

    # Built as a column list rather than three hand-written SQL strings: gross_kwh and solar_kwh
    # only join the UPDATE when actually being set (a re-tag must not rewrite a column it isn't
    # changing, and never names one a caller's minimal test table doesn't have), and now
    # cost_manual joins too — on every call, not just those two rare ones — so a fourth hardcoded
    # branch per combination stops being the shape that fits.
    # ...and each only where the column exists. The poller owns these migrations, so between an
    # update and its next start a typed figure would hit an UPDATE naming a column that is not
    # there — a 500 on the form instead of a stored number. Not storing it for those few seconds is
    # the lesser harm.
    set_cols = ["location_type=?", "cost=?", "is_free=?"]
    params: list = [location_type, cost, free]
    if gross_kwh is not None and _charges_have_gross(db):
        set_cols.append("gross_kwh=?")
        params.append(gross_kwh)
    elif solar_kwh is not None and _charges_have_solar(db):
        set_cols.append("solar_kwh=?")
        params.append(solar_kwh)
    if _charges_have_cost_manual(db):
        set_cols.append("cost_manual=?")
        params.append(new_cost_manual)
    params.append(charge_id)
    db.execute(f"UPDATE charges SET {', '.join(set_cols)} WHERE id=?", params)
    out = dict(db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone())

    # A merged charge is drawn as ONE row and its figures are the SUM of its pieces. Writing only
    # the row that was clicked left the children untyped and unpriced, so a 15 kWh charge split
    # 10 + 5 showed two thirds of its cost — at every type and every tariff. Found by @damde (#258).
    #
    # Each piece is priced by THIS function, so there is one pricing rule and not a second copy of
    # it: a piece bills on its own wallbox delta or its own energy, exactly as it would unmerged.
    # Two figures are the GROUP's rather than a piece's and must not be charged twice — a manually
    # typed total and a typed gross_kwh (#222) — so they stay on the row that carries them and the
    # other pieces take no cost at all. `out["cost_manual"]` — the value THIS call just wrote, not
    # the one `charge` held before it ran — is what decides that for the cascade below.
    #
    # What is NOT touched: the typed number itself. unmerge_charges promises the rows come back
    # exactly as they were, and splitting 30 kWh into 20 + 10 across two rows would break that
    # promise for a figure the owner typed by hand.
    #
    # All pieces share the parent's transaction so a failed child cannot leave a partial price.
    if not _segment:
        for oid in _merged_piece_ids(db, charge_id):
            _update_charge_type(db, oid, location_type, _segment=True, _free=free,
                                _no_cost=(bool(out.get("cost_manual")) or bool(gross and gross > 0)))
    return out


def repair_merged_charge_pieces() -> int:
    """One-time: give the pieces of an ALREADY-confirmed group the share they never got. Returns
    how many charges were repaired.

    update_charge_type prices every piece now — but only when someone confirms, and a charge already
    confirmed is never touched again. Measured on a container: the corrected code opened on a
    database written by the old one still shows 2,00 € for a 15 kWh home charge. Without this the
    fix reaches only people who have not yet hit the defect, which is exactly how the responsiveness
    badge shipped broken in August. → [[migration-on-the-alter-misses-who-already-updated]]

    🔑 The rate is the one the group was PRICED AT — the parent's own cost ÷ its own billed energy —
    never today's tariff. A confirmed cost is frozen ('new charges only'), so pricing the children
    at current prices would quietly rewrite a piece of history to patch an omission. And the parent
    itself is never written: only the children, only where they are missing.

    A price that belongs to the GROUP and already sits on the parent — a manually typed total, a
    typed gross_kwh (#222) — gives the children the type and no cost, the same answer a fresh
    confirm gives. Safe to run twice: the second pass finds nothing, because it selects on the
    absence it fills."""
    db = _conn_rw()
    if not _charges_have_merge(db):
        return 0
    has_gross = _charges_have_gross(db)
    g = "p.gross_kwh" if has_gross else "NULL"
    cm = "p.cost_manual" if _charges_have_cost_manual(db) else "NULL"
    try:
        rows = db.execute(
            f"""SELECT c.id AS cid, c.energy_added_kwh AS c_kwh, c.ac_energy_kwh AS c_meter,
                       p.id AS pid, p.location_type AS ptype, p.cost AS pcost,
                       p.energy_added_kwh AS p_kwh, p.ac_energy_kwh AS p_meter, {g} AS p_gross,
                       {cm} AS p_cost_manual
                  FROM charges c JOIN charges p ON p.id = c.merged_into_id
                 WHERE c.location_type IS NULL AND p.location_type IS NOT NULL""").fetchall()
    except sqlite3.Error:
        return 0
    n = 0
    for r in rows:
        ptype = r["ptype"]
        whole = bool(r["p_cost_manual"]) or bool(r["p_gross"] and r["p_gross"] > 0)
        cost = None
        if not whole and r["pcost"] is not None:
            # what the parent was billed ON, in _billed_kwh's own order
            p_billed = (r["p_meter"] if (ptype == "HOME" and r["p_meter"] and r["p_meter"] > 0)
                        else r["p_kwh"])
            c_billed = (r["c_meter"] if (ptype == "HOME" and r["c_meter"] and r["c_meter"] > 0)
                        else r["c_kwh"])
            if p_billed and p_billed > 0 and c_billed:
                cost = round(r["pcost"] / p_billed * c_billed, 2)
        db.execute("UPDATE charges SET location_type=?, cost=? WHERE id=?", (ptype, cost, r["cid"]))
        n += 1
    db.commit()
    return n


def get_charge(charge_id: int) -> dict:
    """One charge, read-only, exactly as stored — no join, no composition. For a route that needs
    to re-render the CURRENT state without changing anything (e.g. rejecting an unparseable typed
    value rather than silently treating it as a clear)."""
    row = _get().execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
    return dict(row) if row else {}


def set_charge_cost(charge_id: int, cost: Optional[float]) -> dict:
    """The pencil-cost field: the REAL total the owner paid, independent of the charge's type. This
    is what 'Manual' used to mean as a location_type — picking it lost the charge's real type
    (HOME/AC/FAST/HPC) for good, which is the whole bug this column exists to fix. Now the type
    stays whatever it truthfully is, and this is the only thing that changes.

    ⚠️ Opposite convention from `set_charge_gross_kwh`/`set_charge_solar_kwh` — on PURPOSE, do not
    align them. Those two fields always open EMPTY, so a stray open-and-Enter must be a no-op; this
    one opens PRE-FILLED with the current effective cost, so an empty submission is a deliberate
    CLEAR — it means "go back to the computed default", not "leave whatever's there". `cost=None`
    on an ALREADY-TYPED charge is that clear, routed through `update_charge_type(...,
    cost_manual=False)`, which recomputes the normal price the same way a fresh badge confirm would.

    A charge with no REAL type yet (`location_type IS NULL`, or the legacy `'MANUAL'` placeholder)
    is a genuinely different case, not routed through `update_charge_type` at all: that function
    needs a real type to compute a default FROM, and this field's own docstring promise —
    "independent of the charge's type" — means the box the template offers unconditionally (it is
    NOT gated on `location_type` the way gross_kwh/solar_kwh are) must actually work before a type
    is picked, not silently swallow what was typed. First version of this fix (see git log) made it
    a no-op instead of a 500 — quieter, but still wrong: 200 OK, the box closes, and the figure the
    owner just typed never lands anywhere (found in review, PR #284). So here: write (or, on an
    empty submission, clear) `cost`/`cost_manual` directly. There is no computed default without a
    real type, so "clear" here just means "nothing typed" rather than "recompute" — the type badge,
    confirmed later, is what actually prices the charge from scratch if nothing was hand-typed."""
    db = _conn_rw()
    row = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not row:
        return {}
    location_type = row["location_type"]
    if location_type in CHARGE_TYPES:
        if cost is None:
            return update_charge_type(charge_id, location_type, cost_manual=False)
        return update_charge_type(charge_id, location_type, manual_cost=cost, cost_manual=True)
    if not _charges_have_cost_manual(db):
        return dict(row)
    if cost is None:
        db.execute("UPDATE charges SET cost=NULL, cost_manual=0 WHERE id=?", (charge_id,))
    else:
        db.execute("UPDATE charges SET cost=?, cost_manual=1 WHERE id=?", (round(cost, 2), charge_id))
    db.commit()
    return dict(db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone())


def set_charge_gross_kwh(charge_id: int, gross_kwh: Optional[float]) -> dict:
    """#222 — store the kWh the charger's own display said it delivered, and NOTHING else about the
    charge. Its own type is handed back to update_charge_type unchanged, so the cost is recomputed on
    the same rule as everywhere else; a charge nobody has typed yet is left alone (the field is only
    offered on a typed charge, and an untyped one must not become typed by a side effect).

    `None` means the box came back empty — read it back and write nothing. That is not politeness:
    the field opens empty every time, so an accidental open followed by Enter has to be a no-op
    rather than an erasure. Zero is the deliberate way to take a wrong number back — every reader
    tests `gross_kwh > 0`, so a stored zero reads as never-typed and the cost falls straight back to
    the measured basis.

    `location_type not in CHARGE_TYPES`, not `not row["location_type"]` — a leftover `'MANUAL'` row
    is truthy but not a real type, and update_charge_type now rejects anything outside CHARGE_TYPES
    (see set_charge_cost's docstring for the 500 that bare truthiness check used to cause)."""
    with _conn_rw() as db:
        # The value, its scope and all affected costs must describe the same edit.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
        if not row or row["location_type"] not in CHARGE_TYPES:
            return dict(row) if row else {}
        if gross_kwh is None:
            return dict(row)
        if _charges_have_gross_from(db):
            # A replacement may cover fewer pieces after an unmerge; retire its old scope first.
            db.execute("UPDATE charges SET gross_kwh_from=NULL WHERE gross_kwh_from=?", (charge_id,))
            if gross_kwh > 0:
                ids = [charge_id, *_merged_piece_ids(db, charge_id)]
                db.execute(f"UPDATE charges SET gross_kwh_from=? WHERE id IN ({','.join('?' * len(ids))})",
                           (charge_id, *ids))
        return _update_charge_type(db, charge_id, row["location_type"], gross_kwh=gross_kwh)


def set_charge_solar_kwh(charge_id: int, solar_kwh: Optional[float]) -> dict:
    """#272 — store the kWh of this charge that came off the owner's own roof, and nothing else.

    Mirrors `set_charge_gross_kwh`: the type goes back to `update_charge_type` unchanged so the cost
    is recomputed on the one rule, an untyped charge is left alone, and `None` (an empty box) writes
    nothing — the field opens empty every time, so an accidental open followed by Enter must be a
    no-op rather than an erasure. Zero is the deliberate way to take a wrong number back.

    Returns `{"error": "too_much", "max": <kWh>}` when the figure exceeds the energy the wallbox
    measured. Refusing beats clamping here: the whole risk of this field is the owner typing the
    OPPOSITE number — what they bought instead of what the sun gave — and a silent clamp would
    price that mistake as a free charge without ever saying so. Equal to the measured energy is
    accepted: a charge entirely off the roof costs nothing, and that is a real case.

    `location_type not in CHARGE_TYPES`, not `not row["location_type"]` — see set_charge_cost's
    docstring: a leftover `'MANUAL'` row is truthy but not a real type."""
    db = _conn_rw()
    row = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not row or row["location_type"] not in CHARGE_TYPES:
        return dict(row) if row else {}
    if solar_kwh is None:
        return dict(row)
    measured = row["ac_energy_kwh"] or 0.0
    if solar_kwh > measured:
        return {**dict(row), "error": "too_much", "max": round(measured, 2)}
    return update_charge_type(charge_id, row["location_type"], solar_kwh=solar_kwh)


def set_charge_free(charge_id: int, free: bool) -> dict:
    """#120: mark/unmark a HOME charge as FREE — a home charge that cost nothing (self-produced
    solar, or any free charge at home). Mate can't tell solar from grid (no metering behind the
    meter), so this is a user declaration, not a measurement. The charge KEEPS its Home location
    (so it stays on the Home side of the Home-vs-Public split, unlike the FREE location_type which
    is 'free away') and its cost is pinned to 0. Unmarking recomputes the normal home cost. HOME-only:
    a no-op on any other type (free-away is the FREE type).

    `cost_manual=False` on the call below is deliberate, not the usual "ordinary re-tag preserves a
    typed price" rule: a home charge someone had manually priced, then marks free, means free — the
    mark is itself an explicit declaration and must win over a now-stale typed figure, in either
    direction (free → 0.0, unmarked → the normal computed price, never the old manual one)."""
    db = _conn_rw()
    row = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not row:
        return {}
    charge = dict(row)
    if charge.get("location_type") != "HOME":
        return charge   # the free mark lives only on HOME charges
    flag = 1 if free else 0
    db.execute("UPDATE charges SET is_free=? WHERE id=?", (flag, charge_id))
    db.commit()
    # The price is then whatever HOME costs with the mark now set — 0.0 while free, the normal home
    # cost when it is taken back — and update_charge_type is where that is decided, once, for this
    # row AND for every other piece of a merged group. Doing the arithmetic here instead left a
    # marked group costing its children's share: the page sums the pieces, and the mark stopped at
    # the row that was clicked.
    return update_charge_type(charge_id, "HOME", cost_manual=False)


def auto_confirm_home_charges() -> int:
    """Auto-assign HOME to closed, still-untyped charges where the wallbox measured real AC
    energy (opt-in `wallbox_auto_home` setting; idea credit: @hubcasale, PR #47): if YOUR
    wallbox saw energy flow during the session, the charge happened at home. DC/public
    charges and reconstructed ones carry no wallbox session energy, so they stay manual.
    Each hit goes through update_charge_type — the SAME path as a manual badge confirm —
    so the cost honours the pricing config (flat or TOU bands) and the AC-energy billing;
    the type stays user-editable afterwards. The 0.05 kWh floor mirrors the phantom-charge
    threshold (meter jitter must not tag a charge). Runs on page renders (a settings probe
    + one SELECT, normally 0 rows) and when the toggle is switched on; returns # confirmed."""
    try:
        if get_setting("wallbox_auto_home", "0") != "1":
            return 0
        rows = _get().execute(
            "SELECT id FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND location_type IS NULL AND ended_at IS NOT NULL "
            "AND COALESCE(reconstructed, 0) = 0 AND COALESCE(ac_energy_kwh, 0) > 0.05",
            (_current_vehicle_id(),)
        ).fetchall()
    except sqlite3.Error:   # fresh install — settings/charges tables not created yet
        return 0
    for r in rows:
        update_charge_type(r["id"], "HOME")
    return len(rows)


# The charges the prices in effect could not cost, so that they are not asked for on every page.
_unpriceable: dict = {"prices": None, "charges": set()}


def price_default_charges() -> int:
    """Price the charges that «I always charge at home» (v3.14.15, disc #255) created ALREADY typed.

    That opt-in makes a charge be born `location_type='HOME'` instead of untyped, to spare an owner
    who only ever charges at home one confirm per session. But the costing engine runs on a CONFIRM
    — by hand, or the wallbox auto-confirm above. Born confirmed, the charge went through neither:
    green HOME badge, cost '—'. And since the period spend and the average €/kWh count only priced
    charges, turning that switch on quietly stopped both from counting anything.

    🔑 Each hit goes through `update_charge_type` — the SAME path as a manual confirm, exactly like
    its wallbox sibling. That is also why the backlog needs no separate rule about "which tariff":
    an old charge is priced exactly as it would be if the owner pressed its badge today, and TOU
    bands read the charge's own hour either way.

    ⚠️ Only NULL costs are filled. A confirmed cost is frozen ('new charges only'), and a charge
    marked free (#120) holds 0.0, which is not NULL — neither is rewritten.

    Its public sibling (disc #536) types a charge AC or DC when it closes, and needs the same price.
    There only the charges closed since it was turned on are priced: an older AC or DC one with no
    cost, or one typed in without it, was left so by its owner.

    ⚠️ Bails out unless a tariff for the type is actually configured: with nothing to price with, the rows
    would stay in the set and be re-selected on every single page render. A sensor or a band is a tariff as
    much as a fixed price is (#559, @mrskizzex: with the sensor alone, no home charge was ever priced). A
    charge that still gets no cost is remembered until the prices change or Mate restarts.

    Runs on page renders and on charge_pricing's timer (a settings probe + one SELECT, normally 0 rows).
    Returns how many were priced."""
    global _sensor_ask_at
    try:
        default = get_setting("home_charges_default", "0")
        types = {"1": ("HOME",), "2": ("AC", "FAST")}.get(default, ())
        if not types:
            return 0
        prices, config = get_charge_prices(), get_cost_config()
        sensor = get_dynamic_price_entity_for("HOME")
        in_effect = json.dumps([prices, config, sensor], sort_keys=True, default=str)
        if _unpriceable["prices"] != in_effect:
            _unpriceable.update(prices=in_effect, charges=set())

        def can_price(kind):
            mode = config["modes"].get(kind)
            return (float(prices.get(PRICE_KEYS[kind]) or 0) > 0
                    or (mode == "dynamic" and bool(sensor) and time.monotonic() >= _sensor_ask_at)
                    or (mode == "tou" and _band_priced(config["bands"], kind)))
        types = [k for k in types if can_price(k)]
        if not types:
            return 0
        query = (f"SELECT id, location_type FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
                 f"AND location_type IN ({','.join('?' * len(types))}) AND ended_at IS NOT NULL "
                 f"AND cost IS NULL AND COALESCE(energy_added_kwh, 0) > 0")
        params = [_current_vehicle_id(), *types]
        if default == "2":
            query += " AND id > ? AND COALESCE(manual_entry, 0) = 0"
            params.append(int(get_setting(PUBLIC_DEFAULT_FROM_KEY, "0") or 0))
        rows = _get().execute(query, params).fetchall()
        skip = _unpriceable["charges"] | _sensor_waiting()
    except (sqlite3.Error, TypeError, ValueError):   # fresh install, or no usable price
        return 0
    priced = 0
    for r in rows:
        if r["id"] in skip:
            continue
        if update_charge_type(r["id"], r["location_type"]).get("cost") is not None:
            priced += 1
        elif r["id"] in _unanswered:                 # silent: the others would each wait for the timeout
            _sensor_ask_at = time.monotonic() + _SENSOR_RETRY_S
            break
        else:
            _unpriceable["charges"].add(r["id"])
    return priced


PUBLIC_DEFAULT_FROM_KEY = "public_charges_default_from"   # the last charge closed before it was turned on


def set_default_charge_type(value: str) -> str:
    """What a new charge is when nobody says: "0" unclassified, "1" Home, "2" public. One setting, so
    two of them can never be on together. Returns what was stored."""
    value = value if value in ("1", "2") else "0"
    if value == "2" and get_setting("home_charges_default", "0") != "2":
        last = _get().execute("SELECT MAX(id) FROM charges WHERE ended_at IS NOT NULL").fetchone()[0]
        set_setting(PUBLIC_DEFAULT_FROM_KEY, str(last or 0))
    set_setting("home_charges_default", value)
    return value


# ── 📍 charging-station labels (resolved by web/charger_locator.py) ───────────
# A candidate is a closed public charge with a GPS fix and no label yet. Home charges
# are excluded twice over — by the HOME type and by any wallbox session evidence — so a
# pure-home install never triggers a single network lookup.
_LOCATION_CANDIDATES_WHERE = (
    "ended_at IS NOT NULL AND location_name IS NULL "
    "AND latitude IS NOT NULL AND longitude IS NOT NULL "
    "AND latitude <> 0 AND longitude <> 0 "
    "AND COALESCE(location_type, '') <> 'HOME' "
    "AND wallbox_energy_start_kwh IS NULL AND COALESCE(ac_energy_kwh, 0) <= 0.05"
)


def has_location_lookup_candidates() -> bool:
    try:
        return _get().execute(
            f"SELECT 1 FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) AND {_LOCATION_CANDIDATES_WHERE} LIMIT 1",
            (_current_vehicle_id(),)
        ).fetchone() is not None
    except sqlite3.Error:  # fresh install — column not migrated by the poller yet
        return False


def get_location_lookup_candidates(limit: int = 40) -> list[dict]:
    try:
        rows = _get().execute(
            f"SELECT id, latitude, longitude FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
            f"AND {_LOCATION_CANDIDATES_WHERE} "
            "ORDER BY started_at DESC LIMIT ?", (_current_vehicle_id(), limit)).fetchall()
    except sqlite3.Error:
        return []
    return [dict(r) for r in rows]


def get_labelled_locations() -> list[tuple]:
    """(lat, lon, label, url) of every already-resolved charge — '' sentinels included —
    so a charge at an already-known spot reuses the answer (label AND link) instead of
    re-asking Overpass."""
    try:
        rows = _get().execute(
            "SELECT latitude, longitude, location_name, location_url FROM charges "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND location_name IS NOT NULL AND latitude IS NOT NULL AND longitude IS NOT NULL",
            (_current_vehicle_id(),)
        ).fetchall()
    except sqlite3.Error:
        return []
    return [(r["latitude"], r["longitude"], r["location_name"], r["location_url"]) for r in rows]


def set_charge_location_name(charge_id: int, name: str, url: "str | None" = None) -> None:
    db = _conn_rw()
    db.execute("UPDATE charges SET location_name=?, location_url=? WHERE id=?", (name, url, charge_id))
    db.commit()


def get_charge_location(charge_id: int) -> Optional[dict]:
    """Single-charge lookup for the 📍 manual recalc button — unlike
    get_location_lookup_candidates (only lists NOT-yet-labelled charges for the
    background sweep), this fetches any one charge regardless of its current label."""
    row = _get().execute(
        "SELECT id, vehicle_id, latitude, longitude, location_type, location_name, location_url, "
        "charging_place_name FROM charges WHERE id=?",
        (charge_id,)).fetchone()
    return dict(row) if row else None


def get_labelled_charges_missing_url(limit: int = 200) -> list[dict]:
    """Already-labelled charges with no link yet — the Settings 'recover missing
    links' backfill's queue. These predate the location_url column, or were resolved
    from a source that has none on its own (PUN alone). The mirror-image of
    get_location_lookup_candidates (which lists UN-labelled charges for the ongoing
    sweep)."""
    try:
        rows = _get().execute(
            "SELECT id, latitude, longitude, location_name FROM charges "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND location_name IS NOT NULL AND location_name != '' AND location_url IS NULL "
            "AND latitude IS NOT NULL AND longitude IS NOT NULL "
            "ORDER BY started_at DESC LIMIT ?",
            (_current_vehicle_id(), limit)).fetchall()
    except sqlite3.Error:
        return []
    return [dict(r) for r in rows]


def set_charge_location_url(charge_id: int, url: str) -> None:
    """Backfill-only: fills in JUST the link, leaving the already-saved name (which
    may have been hand-picked from an ambiguity popup) untouched."""
    db = _conn_rw()
    db.execute("UPDATE charges SET location_url=? WHERE id=?", (url, charge_id))
    db.commit()


def save_charge_note(charge_id: int, note: str) -> str:
    """#107: persist the optional free-text user note on a charge (empty string clears it); returns
    the note as stored."""
    note = (note or "").strip()[:1000]
    db = _conn_rw()
    db.execute("UPDATE charges SET note=? WHERE id=?", (note or None, charge_id))
    db.commit()
    return note


# #107: driving-mode tag values Mate accepts (manual — the cloud doesn't expose drive mode).
DRIVE_MODES = ("eco", "comfort", "normal", "sport", "custom")
# One list for every car, in the order the screen shows them. The C10's own display (photographed on
# @adoewa's MY2026 full-electric, discussion #180) offers ECO · Comfort · Sport · Custom — no
# "normal" at all — while @gm27271 reports Sport · Normal · Individual on his range-extender. Two
# cars, two lists, and the three we shipped matched neither. A union rather than a per-model table
# because this is a label the driver picks BY HAND: an entry their car doesn't have costs nothing,
# a missing one is the bug that was reported, and dropping "normal" would orphan every trip already
# tagged with it. "Custom" covers what some markets call Individual.


# D#513: the drivers log. A closed set, refused by the route when anything else arrives.
TRIP_CLASSES = ("business", "private")
TRIP_LOG_TEXT_MAX = 200           # purpose / business partner: a line, not a note


def save_trip_note(trip_id: int, note: str,
                   drive_mode: Optional[str] = None,
                   one_pedal: Optional[int] = None,
                   classification: Optional[str] = None,
                   purpose: Optional[str] = None,
                   business_partner: Optional[str] = None) -> None:
    """#107: persist the trip user note + manual driving tags. drive_mode is one of DRIVE_MODES
    (anything else clears it); one_pedal is 1/0/None (None = not set). Empty note clears it.
    D#513: classification is one of TRIP_CLASSES or None (not set); purpose and business_partner
    are trimmed, capped at TRIP_LOG_TEXT_MAX, empty clears them.
    Writes to the trip id as given — the detail page already resolves a merged child to its parent."""
    note = (note or "").strip()[:1000]
    dm = drive_mode if drive_mode in DRIVE_MODES else None
    op = one_pedal if one_pedal in (0, 1) else None
    cls = classification if classification in TRIP_CLASSES else None
    purpose = (purpose or "").strip()[:TRIP_LOG_TEXT_MAX]
    partner = (business_partner or "").strip()[:TRIP_LOG_TEXT_MAX]
    db = _conn_rw()
    db.execute("UPDATE trips SET note=?, drive_mode=?, one_pedal=?, classification=?, purpose=?,"
               " business_partner=? WHERE id=?",
               (note or None, dm, op, cls, purpose or None, partner or None, trip_id))
    db.commit()


def update_charge_price(key: str, value: float) -> None:
    """Persist a base €/kWh price. Per the 'new charges only' rule, this does NOT
    retroactively recompute already-recorded charges: a charge's cost is frozen
    when its type is confirmed, and only charges confirmed from here on use the
    new price. Same goes for time-of-use band/mode edits."""
    set_setting(key, str(value))


def import_charge_row(row: dict) -> str:
    """One CSV line into the database — FILLING IN the session it matches, or adding it (#237).

    Until now the importer only ever inserted. Re-importing a file therefore doubled the archive
    silently: 152 charges became 304, and the money with them. Nobody had reported it because
    nobody had a reason to import twice — until the odometer column gave them one. Someone who has
    already typed in a year of history must be able to add the kilometres to it without deleting
    anything first; asking them to wipe 152 rows by hand, in the right order, to repair a defect of
    ours was never a serious answer.

    A match is the same instant (within a minute — a file that came out of Mate's own export
    round-trips exactly, one typed by hand may not) AND the same energy to within 0.05 kWh. Both,
    because either alone is a coincidence waiting to happen.

    ⚠️ Declared, and deliberately narrow: **a matched row updates the odometer and nothing else.**
    Not the cost, not the type, not the SoC. Mate may have computed those from a real charging
    curve, and a re-import that quietly overwrote them would be a fresh way to lose data — the very
    thing this function exists to avoid. Correcting a price is what the charge's own edit form is
    for.

    Returns 'filled', 'added' or 'unchanged'.
    """
    started_at, energy = row.get("started_at"), row.get("energy_kwh")
    odo = row.get("odometer_km")
    db = _conn_rw()
    try:
        try:
            match = db.execute(
                "SELECT id FROM charges "
                " WHERE vehicle_id = COALESCE(?, vehicle_id) "
                "   AND ABS(julianday(started_at) - julianday(?)) <= ? "
                "   AND energy_added_kwh IS NOT NULL AND ABS(energy_added_kwh - ?) <= ? "
                " ORDER BY ABS(julianday(started_at) - julianday(?)) LIMIT 1",
                (_current_vehicle_id(), started_at, _IMPORT_MATCH_DAYS,
                 energy, _IMPORT_MATCH_KWH, started_at)).fetchone()
        except sqlite3.Error:
            match = None
        if match is not None:
            if odo is None or not _charges_have_odometer(db):
                return "unchanged"
            db.execute("UPDATE charges SET odometer_km = ? WHERE id = ?", (odo, match["id"]))
            db.commit()
            return "filled"
    finally:
        db.close()
    add_manual_charge(started_at, energy, row.get("cost"), row.get("charge_type", "AC"),
                      ended_at=row.get("ended_at"), start_soc=row.get("start_soc"),
                      end_soc=row.get("end_soc"), odometer_km=odo)
    return "added"


def add_manual_charge(started_at: str, energy_kwh: float, cost: Optional[float] = None,
                      charge_type: str = "AC", ended_at: Optional[str] = None,
                      start_soc: Optional[float] = None, end_soc: Optional[float] = None,
                      odometer_km: Optional[float] = None) -> int:
    """Insert a user-entered historical charge — e.g. sessions from before Mate was installed —
    so the lifetime totals / monthly report reflect them (#87). Date + energy are the essentials;
    cost, AC/DC and — optionally — start/end SoC can be given (the latter drives the card's SoC-gain
    tile, requested by @rossiadobe on #67). It stays SoH-safe either way: a manual charge has no power
    curve, so get_battery_health integrates ~0 energy and skips it regardless of SoC.

    `location_type` is the real AC/FAST type from the form's own AC/DC choice — it used to be the
    literal string 'MANUAL', which meant a hand-typed HPC-ish session could never be found by
    searching HPC. `cost_manual=1` is what now keeps the automatic costers from overwriting the
    cost the user typed (a hand-typed row's cost is manual by definition), and `manual_entry=1` is
    still what says the row was TYPED at all (#188) — a question `cost_manual` can't answer, since
    a REAL charge priced by hand is also `cost_manual=1`. Left as a plain INSERT rather than routed
    through `update_charge_type`/`compute_cost`: a row with no cost typed must stay `cost=NULL`
    exactly as it always has, not suddenly get auto-priced now that its type is a real one."""
    db = _conn_rw()
    try:
        vehicle_id = _selected_or_first(db)
        loc_type, ct = manual_charge_type(charge_type)
        # #237 — the odometer only joins the INSERT where the column exists: the migration lives in
        # the poller and the web never alters the database (see `_charges_have_odometer`). Zero is
        # not stored, for the same reason the poller refuses it: an odometer of 0 would place the
        # session at the factory gate rather than say nothing. cost_manual joins the same way,
        # guarded on its own migration.
        odo = float(odometer_km) if odometer_km else None
        cols = ["vehicle_id", "started_at", "ended_at", "energy_added_kwh", "duration_min",
                "charge_type", "location_type", "cost", "start_soc", "end_soc", "reconstructed",
                "manual_entry"]
        vals: list = [vehicle_id, started_at, ended_at or started_at, energy_kwh,
                      _span_minutes(started_at, ended_at), ct, loc_type, cost, start_soc, end_soc,
                      0, 1]
        if odo is not None and _charges_have_odometer(db):
            cols.append("odometer_km")
            vals.append(odo)
        if _charges_have_cost_manual(db):
            cols.append("cost_manual")
            vals.append(1)
        placeholders = ", ".join("?" * len(vals))
        cur = db.execute(f"INSERT INTO charges ({', '.join(cols)}) VALUES ({placeholders})", vals)
        db.commit()
        # lastrowid is Optional only for a cursor that last ran something other than an INSERT;
        # this one just inserted into a table with an INTEGER PRIMARY KEY, so it is the new id.
        return cur.lastrowid  # type: ignore[return-value]
    finally:
        db.close()


def _span_minutes(started_at: Optional[str], ended_at: Optional[str]) -> Optional[float]:
    """Minutes between two stored timestamps, or None when there is no real span. A typed-in charge
    that carries an end time deserves the same ⏱ duration a measured one shows — without this the
    card prints the two times and then nothing between them (#188)."""
    if not started_at or not ended_at or started_at == ended_at:
        return None
    try:
        a = datetime.fromisoformat(str(started_at).replace(" ", "T").replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(ended_at).replace(" ", "T").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    mins = (b - a).total_seconds() / 60.0
    return round(mins, 1) if mins > 0 else None


_KEEP: Any = object()        # an edit that does not name a field leaves the charge's own value


def update_manual_charge(charge_id: int, started_at: str = _KEEP, energy_kwh: float = _KEEP,
                         cost: Optional[float] = _KEEP, charge_type: str = _KEEP,
                         ended_at: Optional[str] = _KEEP, start_soc: Optional[float] = _KEEP,
                         end_soc: Optional[float] = _KEEP,
                         odometer_km: Optional[float] = _KEEP) -> Optional[str]:
    """Correct a charge the user typed in (#188) — @adoewa imported his whole history from a
    spreadsheet and could then change only its note, its AC/DC tag and its cost, while the times and
    the SoC (which the add form never even asked for) were frozen for good.

    Only the fields given are written. `ended_at=None` says the end is not known.

    `location_type` is kept in step with the AC/DC tag here too (`"FAST" if ct=="DC" else "AC"`) —
    it is the real, searchable type now, not the old 'MANUAL' placeholder, so editing the tag must
    still move it. A cost given here is a typed one (`cost_manual`). One that Mate computed is computed
    again when the energy, the times or the type it came from change.

    Guarded on manual_entry=1, and that guard is the point: on a MEASURED charge these fields are
    readings, and handing them to a form would let a typo overwrite what the car reported. A merged charge
    is refused as well: the card shows the sums of its pieces, and a save wrote them into the first one.
    Returns None when saved, else the key of the message that says why not; nothing is written then."""
    with contextlib.closing(_conn_rw()) as db, db:
        found = db.execute("SELECT * FROM charges WHERE id=? AND manual_entry=1", (charge_id,)).fetchone()
        if not found:
            return "charge_edit_not_manual"
        if _merged_piece_ids(db, charge_id):
            return "charge_times_merged"
        row, new = dict(found), {}
        if started_at is not _KEEP or ended_at is not _KEEP:
            start = row["started_at"] if started_at is _KEEP else started_at
            end = ended_at
            if end is _KEEP:                                # equal to the start, or unreadable (#451): not known
                end = row["ended_at"] if row["ended_at"] != row["started_at"] and _local_dt(row["ended_at"]) else None
            minutes = _span_minutes(_iso_to_utc(start), _iso_to_utc(end))
            if end and minutes is None:
                return "charge_times_order"
            new.update(started_at=start, ended_at=end or start, duration_min=minutes)
        if energy_kwh is not _KEEP:
            new["energy_added_kwh"] = energy_kwh
        if charge_type is not _KEEP:
            new["location_type"], new["charge_type"] = manual_charge_type(charge_type)
            if row.get("is_free") and new["location_type"] != "HOME":
                new["is_free"] = 0                          # as the badge does: the mark is Home's
        edited = {**row, **new}
        computed = (cost is _KEEP and bool(new) and row.get("cost_manual") == 0
                    and edited["location_type"] in CHARGE_TYPES)
        if computed:
            # Before the first write: it may wait for Home Assistant, and the poller must be able to write meanwhile.
            new["cost"] = compute_cost(edited, ac_kwh=_metered_kwh(edited, edited.get("gross_kwh")))
        elif cost is not _KEEP:
            new["cost"] = cost
            if _charges_have_cost_manual(db):
                new["cost_manual"] = 1
        if start_soc is not _KEEP:
            new["start_soc"] = start_soc
        if end_soc is not _KEEP:
            new["end_soc"] = end_soc
        # #237 — the odometer is written only where the column exists, and clearing it is a real
        # answer: someone who realises they typed the wrong reading must be able to take it back
        # out, not be stuck with a wrong kilometre for ever.
        if odometer_km is not _KEEP and _charges_have_odometer(db):
            new["odometer_km"] = float(odometer_km) if odometer_km else None
        if new:
            sets = ", ".join(f"{column}=?" for column in new)
            if computed:                                    # a price typed during that wait stays
                sets = sets.replace("cost=?", "cost=CASE WHEN cost_manual=1 THEN cost ELSE ? END")
            db.execute(f"UPDATE charges SET {sets} WHERE id=?", (*new.values(), charge_id))
    _remember_unanswered()
    return None


# The poller's ceiling for a reconstructed charge (poller/db.py _RECONSTRUCT_MAX_KW): above it the
# ΔSoC over the span is a glitch, not a charge. The trees cannot import each other.
_RECONSTRUCT_MAX_KW = 250.0


def set_reconstructed_charge_times(charge_id: int, started_at: Optional[str], ended_at: Optional[str]) -> Optional[str]:
    """Move the start and end of a RECONSTRUCTED charge (#501, @matttiaromano); None leaves that end as it
    is, to the second, which a form of hours and minutes cannot say. Returns None when saved, else the key of the message that says why not; nothing is written then.

    A recovered charge spans the gap between the last reading before the car went quiet and the
    first after it: 19/11 17:17 → 23/11 09:53 for a charge his wallbox ran on Saturday at 22:00. The
    owner knows when; Mate does not. Only the two times move: the SoC and the energy are the readings
    at the two ends of the gap, and they stay as the car reported them.

    The new span must lie inside the current one. The readings prove only that much, and the scan of
    "Recover missed charges" finds the charge again by its overlap with the gap — a charge moved out
    of it would be recovered a second time. Inside means a correction can only narrow; deleting the
    charge and recovering it again brings the whole gap back.

    Refused too: an end not after the start, a span that would need more than the poller's ceiling
    power to add the energy, and a merged charge, whose span is its pieces'. A cost Mate computed is
    computed again for the new start (a start-band tariff prices by it); one typed by hand is kept."""
    def _dt(s):
        """UTC, as the database stores it; an older zone-less value is UTC too."""
        try:
            d = datetime.fromisoformat(str(s).replace(" ", "T").replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)

    with _conn_rw() as db:
        row = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
        if (not row or not ("reconstructed" in row.keys() and row["reconstructed"])
                or ("manual_entry" in row.keys() and row["manual_entry"])):
            return "charge_times_not_reconstructed"
        if _merged_piece_ids(db, charge_id):
            return "charge_times_merged"
        old_s, old_e = _dt(row["started_at"]), _dt(row["ended_at"])
        new_s, new_e = _dt(started_at) if started_at else old_s, _dt(ended_at) if ended_at else old_e
        if (new_s, new_e) == (old_s, old_e):
            return None
        if new_s is None or new_e is None or new_e <= new_s:
            return "charge_times_order"
        if old_s is None or old_e is None or new_s < old_s or new_e > old_e:
            return "charge_times_outside"
        hours = (new_e - new_s).total_seconds() / 3600.0
        if (row["energy_added_kwh"] or 0) / hours > _RECONSTRUCT_MAX_KW:
            return "charge_times_power"
        db.execute("UPDATE charges SET started_at=?, ended_at=?, duration_min=? WHERE id=?",
                   (new_s.isoformat(), new_e.isoformat(), _span_minutes(new_s.isoformat(), new_e.isoformat()), charge_id))
        if row["location_type"] in CHARGE_TYPES:
            _update_charge_type(db, charge_id, row["location_type"])
    return None


TZ_REPAIR_ZONE_KEY = "charge_tz_repair_zone"      # which zone the conversion was made in
TZ_REPAIR_MAXID_KEY = "charge_tz_repair_max_id"   # the last row it covered


def _reanchor_iso(s, old_tz, new_tz):
    """A converted timestamp, moved from one assumed zone to another. Rendering it in the zone the
    conversion USED gives back the wall clock the user originally typed; anchoring that to the zone
    they have now is what they meant all along. Zone-less values are left alone — those never went
    through a conversion and belong to the normal path."""
    if not s:
        return s
    try:
        dt = datetime.fromisoformat(str(s).replace(" ", "T").replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        return s
    if dt.tzinfo is None:
        return s
    typed = dt.astimezone(old_tz).replace(tzinfo=None)
    return typed.replace(tzinfo=new_tz).astimezone(timezone.utc).isoformat()


def repair_manual_charge_timezones() -> int:
    """Anchor hand-entered charges to the zone the user actually reads them in (#181). Returns how
    many rows moved. ONLY touches rows marked manual_entry=1 — the poller's are already UTC.

    🔴 That predicate used to be location_type='MANUAL', and it was too wide by exactly one meaning:
    the same value is what someone picks on the badge to say "I'll type the price myself", on a REAL
    charge. Measured, and therefore selected here. A first pass leaves it alone (its timestamp carries
    a zone, so the wall-clock conversion is a no-op) — but on a later zone CHANGE it lands in the
    re-anchoring branch and the car's own timestamp is rewritten. Measured on a test install while
    building #188: a charge the car recorded at 07:54 UTC, tagged MANUAL for its price, came out at
    13:54 after a move from Europe/Rome to America/New_York.

    v2.12.1 shipped this with one marker: a row carrying a zone was considered done. That is
    idempotent, and it was wrong, because it freezes whatever zone happened to be configured at the
    FIRST start after the update. Installing and then choosing your zone is the normal order of
    events, so a whole install could be stamped as UTC and never look at itself again —
    @ghuaywen-ai's 150 charges, still eight hours out with the marker saying "converted".

    Two changes. **Nothing is converted until a zone has actually been chosen**: with no answer to
    "whose clock is this?", the honest move is to wait rather than guess and mark it settled. And the
    zone used is now recorded, so if it later changes, the rows this pass converted are re-anchored
    to the new one — bounded by the highest id it covered, because a charge added afterwards was
    already written correctly and must not move."""
    db = _conn_rw()
    try:
        chosen = (get_setting("timezone", "") or "").strip()
        if not chosen:
            return 0     # see above: converting now would bake in a zone the user hasn't picked
        tz = _local_tz()
        prev_zone = (get_setting(TZ_REPAIR_ZONE_KEY, "") or "").strip()
        rows = db.execute(
            "SELECT id, started_at, ended_at FROM charges WHERE manual_entry = 1").fetchall()
        try:
            covered = int(get_setting(TZ_REPAIR_MAXID_KEY, "0") or 0)
        except (TypeError, ValueError):
            covered = 0

        fixed = 0
        for r in rows:
            if prev_zone and prev_zone != chosen and r["id"] <= covered:
                old = _resolve_tz(prev_zone)
                started = _reanchor_iso(r["started_at"], old, tz)
                ended = _reanchor_iso(r["ended_at"], old, tz) if r["ended_at"] else r["ended_at"]
            else:
                started = local_to_utc_iso(r["started_at"], tz)
                ended = local_to_utc_iso(r["ended_at"], tz) if r["ended_at"] else r["ended_at"]
            if started != r["started_at"] or ended != r["ended_at"]:
                db.execute("UPDATE charges SET started_at = ?, ended_at = ? WHERE id = ?",
                           (started, ended, r["id"]))
                fixed += 1
        if fixed:
            db.commit()
        set_setting(TZ_REPAIR_ZONE_KEY, chosen)
        # The bound is written ONCE, by the pass that actually converted wall-clock text, and never
        # raised afterwards. A charge entered later was already stored correctly for the zone in
        # force at the time; re-anchoring it on a later zone change would corrupt a right answer —
        # moving to another country doesn't change when you plugged in.
        if not prev_zone and rows:
            set_setting(TZ_REPAIR_MAXID_KEY, str(max(r["id"] for r in rows)))
        return fixed
    except Exception:      # noqa: BLE001 — a repair must never stop the app from starting
        return 0
    finally:
        db.close()


# ── REEV fuel purchases (user-logged refuels → the fuel WAC €/L blend) ────────────
# A REEV's per-trip fuel COST needs a price for the litres it burned. There's no price in the cloud,
# so the user logs each refuel here (litres + €/L, or total + litres). Web-owned table (create-if-
# missing, like command_log) because the data is entered from the web UI — no poller round-trip.
def _ensure_fuel_purchases(db: sqlite3.Connection) -> None:
    """Create the refuels table if it is not there. Refuels are typed in by hand, so the table is
    made on first use rather than in the poller's schema.

    🔴 Thirteen call sites hand this a READ connection, which is opened `mode=ro` and cannot create
    anything — and most of them wrap this call and their own query in ONE `except sqlite3.Error`, so
    a failure here silently skips the query. That was invisible while every read opened its own
    connection: `CREATE TABLE IF NOT EXISTS` is a no-op against a connection whose cached schema
    already holds the table, so a fresh reader never tried to write and never raised. A connection
    opened BEFORE the first refuel does try, and raises "attempt to write a readonly database" from
    then on — which made the total drop every refuel (test_reev_total_consumption). So the refusal is
    swallowed here, where it is expected, instead of being allowed to eat somebody's read.
    A writer that genuinely cannot create the table still fails loudly on its own INSERT.
    """
    try:
        db.execute(
            "CREATE TABLE IF NOT EXISTS fuel_purchases ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER, ts TEXT NOT NULL, "
            "liters REAL NOT NULL, price_per_l REAL NOT NULL, total_cost REAL, "
            "fuel_before_pct REAL, note TEXT, created_at TEXT)")
    except sqlite3.OperationalError:
        pass


def _fuel_before_pct(db: sqlite3.Connection, vehicle_id, ts: str):
    """The tank % measured just BEFORE `ts` — the residual fuel the WAC weights the refuel against
    (the fuel twin of a charge's start_soc). Snapshotted at insert time so the blend survives the
    positions log being pruned. None when the car logged no fuel level before then."""
    try:
        r = db.execute(
            "SELECT fuel_level_pct FROM positions WHERE vehicle_id = ? AND recorded_at <= ? "
            "AND fuel_level_pct IS NOT NULL ORDER BY recorded_at DESC LIMIT 1",
            (vehicle_id, ts)).fetchone()
        return r["fuel_level_pct"] if r else None
    except sqlite3.Error:
        return None


def add_fuel_purchase(ts: str, liters: float, price_per_l: Optional[float] = None,
                      total_cost: Optional[float] = None, note: Optional[str] = None,
                      fuel_before_pct: Optional[float] = None,
                      vehicle_id: Optional[int] = None) -> int:
    """Log one REEV refuel. Either `price_per_l` or `total_cost` is enough — the other is derived
    (€/L = total/litres, or total = €/L·litres). Snapshots the tank % just before `ts` so the WAC
    weight is frozen against pruning. Feeds fuel_blended_price_at → the per-trip fuel cost.

    `fuel_before_pct` overrides that snapshot, and confirming a detected refuel is why it exists: the
    detection's own instant is the first reading that already shows the FULL tank, so re-deriving the
    residual from "the last reading at or before ts" would hand back the level after the fill.

    `vehicle_id` overrides the SIDEBAR car, and confirming a detected refuel is why THAT exists too:
    the detection knows which car burned the fuel, and the sidebar may be showing the other one. The
    detection row is deleted right after the confirm, so filing it under the wrong car cannot be
    repaired later — nothing is left that remembers whose it was. Typed-by-hand refuels keep the
    sidebar car: there the selected car IS the user's answer. → [[multi-car-scoping-audit]]"""
    liters = float(liters)
    if liters <= 0:
        raise ValueError("liters must be > 0")
    ppl = None if price_per_l in (None, "") else float(price_per_l)
    tot = None if total_cost in (None, "") else float(total_cost)
    if ppl is None and tot is None:
        raise ValueError("need price_per_l or total_cost")
    if ppl is None:
        ppl = tot / liters
    if tot is None:
        tot = ppl * liters
    if ppl <= 0:
        raise ValueError("price must be > 0")
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        if vehicle_id is None:
            vehicle_id = _selected_or_first(db)
        fb = fuel_before_pct if fuel_before_pct is not None else _fuel_before_pct(db, vehicle_id, ts)
        cur = db.execute(
            "INSERT INTO fuel_purchases (vehicle_id, ts, liters, price_per_l, total_cost, "
            "fuel_before_pct, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (vehicle_id, ts, liters, round(ppl, 4), round(tot, 2), fb, note,
             datetime.now(timezone.utc).isoformat()))
        db.commit()
        # lastrowid: Optional only for a cursor that last ran a non-INSERT — see add_manual_charge.
        return cur.lastrowid  # type: ignore[return-value]
    finally:
        db.close()


def list_fuel_purchases(limit: int = 200) -> list:
    """The user's refuels, newest first — for the Rifornimenti page and the tank state.

    ⚠️ SCOPED to the selected car, like every other reader of this table (reev_actual_spend, the WAC
    rate map, fuel_blended_price_at, generate_fuel_auto_note). It was the one that wasn't: on two
    REEVs the page summed both cars while the Statistics spend card summed one, two different numbers
    under the same word. The two calendars go through here, so they are scoped by this line too —
    which is exactly why the scope belongs HERE and not in each of them.
    → [[multi-car-scoping-audit]] · [[feedback-two-numbers-one-word]]"""
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        rows = db.execute(
            "SELECT id, ts, liters, price_per_l, total_cost, fuel_before_pct, note "
            "FROM fuel_purchases WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "ORDER BY ts DESC, id DESC LIMIT ?", (_current_vehicle_id(), int(limit))).fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()


# The cloud's OWN per-trip record, as the API-v2 history worker stages it in
# api_lab_cloud_history_records — allow-listed for the BetaTester bundle, and the single source of
# both the columns and their order (main.py's writer reads this tuple; two lists would drift, and a
# drifted column disappears silently).
#
# `driveReevOil` is why this exists: the fuel that ONE drive burned, by the car's own cloud. Measured
# 27/09/2026 on 183 records of a B10 — present on every one, reading 0.0, which is correct for a BEV
# and no answer for a range-extender. Its UNIT is LITRES, settled on 29/09/2026 against @ebagnoli's
# 19/09 drive: the official app states 77 km / 0.3 kWh / 4.9 L for it and the record reads
# `totalMileage` 77.0, `totalEnergy` 0.3, `driveReevOil` 4.9 — three fields agreeing at once, which
# a factor of a thousand could not survive. It is also the figure Mate now shows for such a drive
# (see `trip_energy.cloud_fuel_by_trip`), so this export is what would catch it drifting.
# `accountId` is dropped and the VIN masked — these rows identify an account and the pack travels.
# `started_at`/`ended_at` are derived because matching a record to a trip is the whole point: one REEV
# drive whose litres we know independently is what calibrates the unit.
RESEARCH_CLOUD_TRIP_FIELDS = (
    "started_at", "ended_at", "vin_masked", "zone",
    "routeStartTs", "routeEndTs",
    # distance twice: the km field is always an integer, the miles field carries the tenths
    "totalMileage", "totalMileageInMi",
    "totalEnergy", "maxSpeed", "maxSpeedInMi",
    "driveReevOil",
)


def _cloud_ms_to_iso(value):
    """Epoch milliseconds → ISO UTC, or None. The raw field is exported next to it, so a value the
    cloud sends in some other shape costs a readable column and not the row."""
    from datetime import datetime, timezone
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError):
        return None


def journal_mode() -> str | None:
    """The journal mode this database is REALLY in, straight from the file.

    `PRAGMA journal_mode=WAL` falls back silently where the filesystem cannot give SQLite the shared
    memory it needs — a network share, which is what a NAS volume often is — and then readers block
    writers and a busy moment reads as `database is locked` (#338). Nothing recorded which of the two
    an installation was in, so no bundle could tell the two diagnoses apart. Read-only: asking for
    the mode without assigning one does not change it."""
    try:
        row = _get().execute("PRAGMA journal_mode").fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def cloud_history_state() -> dict:
    """What the cloud history worker has actually staged, as COUNTS — for the public diagnostics
    text. Answers the first question a range-extender report has to answer: did the worker run, how
    many drives did it stage, and is `driveReevOil` populated or flat zero? Those are opposite
    conclusions ("the cloud sent no fuel" is not a Mate defect), and until now neither was visible.

    Counts and ranges only: no VIN, no accountId, no per-drive rows — that file is attached to public
    issues. The rows themselves go in the encrypted pack (research_cloud_trip_records).

    The import switch is reported as its two RAW inputs (the setting as stored, and how many trips
    carry a cloud link) instead of re-deciding it here: the decision belongs to
    poller/mate_api_runtime/cloud_import_policy.py, and a second copy of it would drift."""
    import json as _json
    db = _get()
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'"
                                      " AND name LIKE 'api_lab_cloud%'")}
    state = {"staged": "api_lab_cloud_history_records" in tables, "mileage": 0, "charge": 0,
             "first_at": None, "last_at": None, "oil_present": 0, "oil_positive": 0,
             "oil_max": None, "promoted_trips": 0, "import_setting": None, "last_sync": None,
             "charge_types": {}, "charge_first_at": None, "charge_last_at": None,
             "charge_positions": 0}
    if "api_lab_cloud_trip_links" in tables:
        state["promoted_trips"] = db.execute(
            "SELECT COUNT(*) FROM api_lab_cloud_trip_links").fetchone()[0]
    state["import_setting"] = get_setting("api_v2_import_cloud_trips", None)
    state["last_sync"] = get_setting("api_v2_history_sync", None)
    if not state["staged"]:
        return state
    for kind, count in db.execute("SELECT kind, COUNT(*) FROM api_lab_cloud_history_records"
                                  " GROUP BY kind"):
        if kind in ("mileage", "charge"):
            state[kind] = count
    starts = []
    for (payload,) in db.execute("SELECT payload_json FROM api_lab_cloud_history_records"
                                 " WHERE kind='mileage'"):
        try:
            record = _json.loads(payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        started = _cloud_ms_to_iso(record.get("routeStartTs"))
        if started:
            starts.append(started)
        oil = record.get("driveReevOil")
        # 🔑 Present-and-zero is an ANSWER (a BEV reports exactly that); absent is not. Counted apart.
        if isinstance(oil, (int, float)) and not isinstance(oil, bool):
            state["oil_present"] += 1
            if oil > 0:
                state["oil_positive"] += 1
            if state["oil_max"] is None or oil > state["oil_max"]:
                state["oil_max"] = oil
    if starts:
        state["first_at"], state["last_at"] = min(starts), max(starts)
    # The charge records, as the drives above: their period, the type as the cloud words it (the
    # import maps it to AC or DC, and a word it does not know to neither), and how many say where.
    starts, ends = [], []
    for (payload,) in db.execute("SELECT payload_json FROM api_lab_cloud_history_records"
                                 " WHERE kind='charge'"):
        try:
            record = _json.loads(payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        started = _cloud_ms_to_iso(record.get("chargeEarliestTs"))
        if started:
            starts.append(started)
            ends.append(_cloud_ms_to_iso(record.get("chargeLatestTs")) or started)
        kind = record.get("chargeType")
        if kind is None or (isinstance(kind, str) and not kind.strip()):
            kind = "(none)"
        elif isinstance(kind, (str, int)) and not isinstance(kind, bool) and str(kind).isprintable():
            kind = str(kind).strip()[:20]  # whatever word the cloud used, known to the import or not
        else:
            kind = "(invalid)"
        state["charge_types"][kind] = state["charge_types"].get(kind, 0) + 1
        lat, lon = (gps_position.coordinate(record.get(f"chargeStart{name}"), gps_position.LIMITS[axis])
                    for name, axis in (("Latitude", "lat"), ("Longitude", "lon")))
        if lat is not None and lon is not None and (lat or lon):  # 0, 0 is none, as for the import
            state["charge_positions"] += 1
    if starts:
        state["charge_first_at"], state["charge_last_at"] = min(starts), max(ends)
    return state


def research_cloud_trip_records() -> list:
    """The staged cloud per-trip records for the BetaTester bundle's cloud_trip_records.csv, oldest
    first. Reads what is STORED — not another live probe: on the one readable bundle we have (21/09)
    all five live probes returned `{"code":3,"message":"Token is invalid","data":null}`, because the
    probe logs in at export time. A staged table needs no token.

    Absent table (every install that never ran the history worker, which is most of them) and
    unparseable payloads both yield nothing rather than raising: this runs inside an export whose
    other files must still be produced."""
    import json as _json
    db = _get()
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                      " AND name='api_lab_cloud_history_records'").fetchone():
        return []
    from diagnostics import mask_vin       # local: diagnostics imports this module at its top
    out = []
    for (payload,) in db.execute("SELECT payload_json FROM api_lab_cloud_history_records"
                                 " WHERE kind='mileage'"):
        try:
            record = _json.loads(payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        row = {key: record.get(key) for key in RESEARCH_CLOUD_TRIP_FIELDS}
        row["started_at"] = _cloud_ms_to_iso(record.get("routeStartTs"))
        row["ended_at"] = _cloud_ms_to_iso(record.get("routeEndTs"))
        row["vin_masked"] = mask_vin(record.get("vin"))
        out.append(row)
    out.sort(key=lambda r: (r["routeStartTs"] is None, r["routeStartTs"] or 0))
    return out


def research_fuel_purchases() -> list:
    """Every refuel — with `vehicle_id` and `created_at` — for the BetaTester bundle's
    fuel_purchases.csv (beta #36). Unlike list_fuel_purchases (the UI's: newest-first, no scope, no
    entered-when), this carries the two columns a REEV cost analysis turns on, all rows, oldest
    first so it reads like a ledger. `note` is left for the export's allow-list to drop."""
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        rows = db.execute(
            "SELECT id, vehicle_id, ts, liters, price_per_l, total_cost, fuel_before_pct, created_at "
            "FROM fuel_purchases ORDER BY ts, id").fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()


def get_fuel_calendar_month(year: int, month: int) -> dict:
    """Per-day totals for the Rifornimenti calendar's Month view (beta #14 @gm27271, seconded by
    @michapr): how many refuels, how many litres and how much they cost on each day, plus the
    month's own total. The twin of get_charges_calendar_month, and deliberately built the same way —
    the grid only ever needs ~31 small numbers; the day's actual entries load when a cell is clicked.

    A refuel has no duration and no end, so unlike a charge there is nothing to group: one row is one
    stop at the pump. `has_cost` mirrors the charges calendar, where a total of 0 and a total nobody
    has priced yet must not look the same."""
    days: dict[int, dict] = {}
    total = {"count": 0, "liters": 0.0, "cost": 0.0, "has_cost": False}
    for p in list_fuel_purchases(limit=1_000_000):
        dt = _local_dt(p.get("ts"))
        if dt is None or dt.year != year or dt.month != month:
            continue
        d = days.setdefault(dt.day, {"count": 0, "liters": 0.0, "cost": 0.0, "has_cost": False})
        for node in (d, total):
            node["count"] += 1
            node["liters"] = round(node["liters"] + (p.get("liters") or 0), 2)
            if p.get("total_cost") is not None:
                node["cost"] = round(node["cost"] + (p["total_cost"] or 0), 2)
                node["has_cost"] = True
    return {"year": year, "month": month, "days": days, "total": total}


def get_fuel_calendar_day(year: int, month: int, day: int) -> list[dict]:
    """One calendar day's refuels, newest first — the Month view's day drawer. Timestamps come back
    localised, like the charges twin, so the template can slice them without converting again."""
    out = []
    for p in list_fuel_purchases(limit=1_000_000):
        dt = _local_dt(p.get("ts"))
        if dt is None or (dt.year, dt.month, dt.day) != (year, month, day):
            continue
        p = dict(p)
        p["ts"] = _local_iso(p.get("ts"))
        out.append(p)
    return out


def delete_fuel_purchase(purchase_id: int) -> bool:
    """⚠️ Scoped: an id belonging to the OTHER car is refused, not deleted. After the list fix such
    a row is no longer on screen to click — this is the second lock, for a hand-made request."""
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        cur = db.execute("DELETE FROM fuel_purchases WHERE id = ? "
                         "AND vehicle_id = COALESCE(?, vehicle_id)",
                         (int(purchase_id), _current_vehicle_id()))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def update_fuel_purchase(purchase_id: int, liters: Optional[float] = None,
                         price_per_l: Optional[float] = None,
                         total_cost: Optional[float] = None,
                         note: Optional[str] = None,
                         ts: Optional[str] = None) -> bool:
    """Edit an existing refuel (beta discussion #34 @pdifeo: "change the price per litre … even the
    other details"). Same derivation rule as add_fuel_purchase — a NEW €/L wins over a NEW total and
    derives it; a total with no €/L derives the €/L — so the stored pair stays consistent. Fields left
    as None keep their current value. `note=""` clears it.

    The price pair is re-derived from scratch each call: the edit form always posts both fields
    pre-filled, so what arrives is the user's full intent, never a half-update to merge blindly.
    `fuel_before_pct` (the WAC residual weight) is refreshed ONLY when the instant actually moves —
    a price correction must not rewrite history — and falls back to the old snapshot when no tank
    reading precedes the new ts."""
    liters = None if liters in (None, "") else float(liters)
    ppl = None if price_per_l in (None, "") else float(price_per_l)
    tot = None if total_cost in (None, "") else float(total_cost)
    if liters is not None and liters <= 0:
        raise ValueError("liters must be > 0")
    if (ppl is not None and ppl <= 0) or (tot is not None and tot <= 0):
        raise ValueError("price must be > 0")
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        row = db.execute(
            "SELECT vehicle_id, ts, liters, price_per_l, total_cost FROM fuel_purchases "
            "WHERE id = ? AND vehicle_id = COALESCE(?, vehicle_id)",   # ⚠️ mai l'auto accanto
            (int(purchase_id), _current_vehicle_id())).fetchone()
        if row is None:
            return False
        cur_ts = row["ts"]
        new_liters = round(liters, 2) if liters is not None else row["liters"]
        # Price contract, mirroring add_fuel_purchase: an arriving €/L always WINS (and derives the
        # total); an arriving total alone derives the €/L; nothing arriving keeps the stored pair —
        # unless the litres moved, in which case the pair is re-priced against the stored €/L so the
        # two columns can never disagree about what one litre cost.
        new_ppl, new_tot = row["price_per_l"], row["total_cost"]
        if ppl is not None:
            new_ppl, new_tot = ppl, ppl * new_liters
        elif tot is not None:
            new_tot, new_ppl = tot, tot / new_liters
        elif liters is not None:
            if new_ppl is not None:
                new_tot = new_ppl * new_liters
            elif new_tot is not None:
                new_ppl = new_tot / new_liters
        if new_ppl is not None and new_ppl <= 0:
            raise ValueError("price must be > 0")
        ts_changed = bool(ts) and ts != cur_ts
        new_ts = ts if ts_changed else cur_ts
        new_fb = None
        if ts_changed:
            old_fb_row = db.execute(
                "SELECT fuel_before_pct FROM fuel_purchases WHERE id = ?", (int(purchase_id),)
            ).fetchone()
            old_fb = old_fb_row["fuel_before_pct"] if old_fb_row else None
            new_fb = _fuel_before_pct(db, row["vehicle_id"], new_ts)
            if new_fb is None:
                new_fb = old_fb
        db.execute(
            "UPDATE fuel_purchases SET liters = ?, price_per_l = ?, total_cost = ?, "
            "note = COALESCE(?, note), ts = ?, fuel_before_pct = COALESCE(?, fuel_before_pct) "
            "WHERE id = ?",
            (new_liters, round(new_ppl, 4) if new_ppl is not None else None,
             round(new_tot, 2) if new_tot is not None else None,
             note if note is not None else None, new_ts, new_fb, int(purchase_id)))
        db.commit()
        return True
    finally:
        db.close()


def get_fuel_purchase(purchase_id: int) -> Optional[dict]:
    """One refuel by id — the pre-fill for the inline edit form (beta discussion #34)."""
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        r = db.execute(
            "SELECT id, vehicle_id, ts, liters, price_per_l, total_cost, fuel_before_pct, note "
            "FROM fuel_purchases WHERE id = ?", (int(purchase_id),)).fetchone()
        return dict(r) if r else None
    finally:
        db.close()


# ── Refuel auto-detection (beta #14 @gm27271) ───────────────────────────────────────────────────
# A tank can only rise one way: somebody put fuel in it. Nothing recuperates into it, nothing
# refills it while driving — so a rise in the car's OWN gauge *is* a refuel, and the only thing left
# to reject is the gauge's noise. That gives one rule and one guard:
#   • the level rises by at least _FUEL_DETECT_MIN_RISE_PCT between two consecutive readings, and
#   • it has not fallen back on the reading after that — a single high sample is a spike, not a fill.
# Deliberately NOTHING about gear or speed. A car can fall asleep at the pump and only report the
# new level when it wakes for the next drive, so demanding "parked in both frames" would lose
# exactly the refuels most worth catching.
#
# What we can and cannot know is the whole reason a detection is not a refuel until the user says so:
#   WHEN   an interval — after the last reading at the old level, by the first at the new one
#   LITRES an estimate — Δ% of a 50 L tank; the gauge is a float, not a flow meter
#   PRICE  never. The cloud has no idea what you paid, so that field is the user's and only his.
_FUEL_DETECT_MIN_RISE_PCT = 2.0   # 2 % of 50 L ≈ 1 L. The gauge itself steps at 0.1 % ≈ 50 mL, so
                                  # this is a noise floor, not a sensitivity limit — tune on real data.
_FUEL_DETECT_DEDUP_H = 12         # a rise this close to a refuel already logged is that same refuel
_FUEL_DETECT_SETTLE_MIN = 15      # a further rise within this of the last one is the SAME fill-up.
                                  # @pdifeo's gauge took 28 s to climb from 70.2 % to full, so this
                                  # is thirty times the measured settle — and still nowhere near
                                  # any believable gap between two real visits to a pump.


def _ensure_fuel_detected(db: sqlite3.Connection) -> None:
    """Detections live in their OWN table, never among the real refuels: until the user confirms one
    it must not move the tank value, the blended €/L or any month total. Confirming deletes the row
    (it becomes a fuel_purchases row); dismissing keeps it as status='dismissed' so the next scan
    cannot resurrect what he has already said no to."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS fuel_detected ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER, ts TEXT NOT NULL, "
        "ts_from TEXT NOT NULL, liters REAL NOT NULL, "
        "fuel_before_pct REAL, fuel_after_pct REAL, "
        "status TEXT NOT NULL DEFAULT 'pending', created_at TEXT)")


def _fuel_watermark_key(vehicle_id: int) -> str:
    """How far the refuel scan got, for ONE car. Named here rather than inline so the reader and
    the writer cannot drift apart — they are 50 lines and one early return away from each other."""
    return f"fuel_scan_watermark_{vehicle_id}"


def scan_fuel_refuels(vehicle_id: Optional[int] = None) -> int:
    """Walk the tank readings the car has already logged and record every rise as a pending refuel.
    Returns how many new ones it found.

    Runs over history, not as a live sentinel, which is the point: the first run finds the refuels
    from BEFORE the feature existed. It is incremental afterwards — a watermark holds the last
    reading examined — and idempotent regardless, because a rise is skipped when it was already
    dismissed or when a refuel is already logged near it."""
    vid = vehicle_id if vehicle_id is not None else _current_vehicle_id()
    if vid is None:
        return 0
    db = _conn_rw()
    try:
        _ensure_fuel_detected(db)
        _ensure_fuel_purchases(db)
        # Per VEHICLE, like every other per-car setting here (`is_reev_<vin>`,
        # `charge_limit_percent_<vin>`): the walk below is scoped to one car, so a single
        # install-wide mark let the first car to scan carry the second one past its own history —
        # and since the mark only moves forward, those refuels were skipped for good. Keyed on the
        # id rather than the VIN because that is what this function is given and what the query
        # filters on. The old shared key is deliberately NOT migrated onto either car: re-reading a
        # car's log costs one longer scan and cannot duplicate anything (`_flush_fuel_run` refuses
        # a run already filed or already logged by hand), while carrying it over would preserve the
        # very skip this fixes.
        mark = get_setting(_fuel_watermark_key(vid), "")
        rows = db.execute(
            "SELECT recorded_at, fuel_level_pct, fuel_liters FROM positions "
            "WHERE vehicle_id = ? AND fuel_level_pct IS NOT NULL AND recorded_at >= ? "
            "ORDER BY recorded_at", (vid, mark or "")).fetchall()
        tank = reev_tank_l()
        if len(rows) < 2:
            return 0
        found = 0
        run = None      # the fill-up currently being followed; see below
        for i in range(len(rows) - 1):
            before, after = rows[i]["fuel_level_pct"], rows[i + 1]["fuel_level_pct"]
            rising = after > before

            # ── extend the fill-up in progress ───────────────────────────────────
            # A float gauge does not jump to the final level, it CLIMBS there. Measured on
            # @pdifeo's C10 (beta #17, 30/07/2026): 70.2 → 78.0 → 87.0 → 98.1 → 100.0 % in four
            # steps over twenty-eight seconds, every one of them reported. Counting the steps
            # instead of the fill turned one tank into THREE refuels — and no floor can fix that:
            # raise it and you still get three, lower it and you get four.
            #
            # So once a fill is open, absorb every further rise near it, HOWEVER SMALL. The tail
            # is not a rounding detail: his last step is +1.9 points, under the floor, and
            # dropping it books 13.213 L against a real 14.110.
            # NB: measured to the reading being ABSORBED (i+1), not to rows[i] — rows[i] is the run's
            # own last reading, so that distance is always zero and the window would never bite.
            if run is not None and rising and \
                    _minutes_between(run["ts"], rows[i + 1]["recorded_at"]) <= _FUEL_DETECT_SETTLE_MIN:
                run.update(after=after, ts=rows[i + 1]["recorded_at"],
                           l_after=rows[i + 1]["fuel_liters"])
                continue
            if run is not None:
                found += _flush_fuel_run(db, vid, run, tank)
                run = None

            # ── or open a new one ────────────────────────────────────────────────
            if after - before < _FUEL_DETECT_MIN_RISE_PCT:
                continue
            # Confirm the rise held: the next reading must not have dropped back to the old level.
            # (The last pair in the log has nothing after it — leave it for the next scan, when it
            # will have.)
            nxt = rows[i + 2]["fuel_level_pct"] if i + 2 < len(rows) else None
            if nxt is None or nxt < before + _FUEL_DETECT_MIN_RISE_PCT / 2:
                continue
            run = {"ts_from": rows[i]["recorded_at"], "ts": rows[i + 1]["recorded_at"],
                   "before": before, "after": after,
                   "l_before": rows[i]["fuel_liters"], "l_after": rows[i + 1]["fuel_liters"]}
        if run is not None:
            found += _flush_fuel_run(db, vid, run, tank)
        # Stop one pair short: the final reading may yet be the "before" of a rise still arriving.
        db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                   (_fuel_watermark_key(vid), rows[-2]["recorded_at"]))
        db.commit()
        return found
    except sqlite3.Error:
        return 0
    finally:
        db.close()


def _minutes_between(a: str, b: str) -> float:
    """Minutes from `a` to `b`. A value that can't be parsed reads as forever, so a run is closed
    rather than extended across a timestamp nobody understands."""
    try:
        return abs((datetime.fromisoformat(str(b)) - datetime.fromisoformat(str(a))).total_seconds()) / 60
    except (ValueError, TypeError):
        return float("inf")


def _flush_fuel_run(db: sqlite3.Connection, vid: int, run: dict, tank: float) -> int:
    """Record one followed fill-up as a single pending detection. Returns 1 if it was new."""
    ts_from, ts = run["ts_from"], run["ts"]
    lo = (_iso_shift(ts_from, -_FUEL_DETECT_DEDUP_H), _iso_shift(ts, _FUEL_DETECT_DEDUP_H))
    if db.execute("SELECT 1 FROM fuel_purchases WHERE (vehicle_id = ? OR vehicle_id IS NULL) "
                  "AND ts BETWEEN ? AND ? LIMIT 1", (vid, lo[0], lo[1])).fetchone():
        return 0                                       # already logged by hand — same refuel
    if db.execute("SELECT 1 FROM fuel_detected WHERE vehicle_id = ? AND ts = ? LIMIT 1",
                  (vid, ts)).fetchone():
        return 0                                       # already known (pending or dismissed)
    # Litres: the car counts them itself (3263) — when both ends of the fill carry that, the figure
    # is MEASURED and the "≈" in front of it on the card stops being an apology. @gm27271's own fill
    # read 34.416 L against a pump ticket of 33.84. Percentage × assumed tank stays as the fallback
    # for rows written before v2.14.1.
    #
    # ⚠️ Unless the fill topped the gauge out, and this is where that was got wrong. @pdifeo's
    # 33.390 → 47.500 (beta #17) was read here as "47.5 confirms the C10 tank size on a second car":
    # 47 500 is the counter's CEILING, and in the same issue he had already said he stopped at the
    # pump's first click with room left. His next fill settled it (beta #21) — the pump gave
    # 10.51 L, the car reported 9.204, and both fills land on 47.500 exactly. The litres stay as
    # measured (they are the best we have); `_fill_is_capped` marks the row so the card can say
    # "≥" instead of "≈" and send the owner to the receipt.
    l_before, l_after = run["l_before"], run["l_after"]
    liters = ((l_after - l_before) if (l_before is not None and l_after is not None
                                       and l_after > l_before)
              else (run["after"] - run["before"]) / 100.0 * tank)
    db.execute(
        "INSERT INTO fuel_detected (vehicle_id, ts, ts_from, liters, fuel_before_pct, "
        "fuel_after_pct, status, created_at) VALUES (?,?,?,?,?,?,'pending',?)",
        (vid, ts, ts_from, round(liters, 2), run["before"], run["after"],
         datetime.now(timezone.utc).isoformat()))
    return 1


def _iso_shift(ts: str, hours: float) -> str:
    """`ts` moved by `hours`, as a stored-format ISO string — for the dedup window around a rise."""
    try:
        return (datetime.fromisoformat(str(ts)) + timedelta(hours=hours)).isoformat()
    except (ValueError, TypeError):
        return str(ts)


def _fill_is_capped(fuel_after_pct) -> bool:
    """True when a fill ended with the gauge reading FULL — so its litres are a lower bound.

    The car's litre counter is its own percentage scaled by a per-model constant, and both stop at
    the top in the same frame (100.0 % / 47 500 mL on a C10). Fuel that goes in above that is simply
    not counted: @pdifeo's pump gave 10.51 L into 9.204 L of nominal room (beta #21). Read off the
    PERCENTAGE, not the litres, so this holds on any model without knowing its ceiling — and so it
    also covers the rows written before v2.14.1, which carry no litres at all.

    Derived on read rather than stored: `fuel_after_pct` is already on every row, so the detections
    sitting pending right now start telling the truth as soon as this ships, with no migration."""
    return fuel_after_pct is not None and fuel_after_pct >= 100


def list_fuel_detected(vehicle_id: Optional[int] = None) -> list:
    """Refuels Mate spotted and the user has not yet ruled on, newest first."""
    vid = vehicle_id if vehicle_id is not None else _current_vehicle_id()
    db = _conn_rw()
    try:
        _ensure_fuel_detected(db)
        rows = db.execute(
            "SELECT id, ts, ts_from, liters, fuel_before_pct, fuel_after_pct FROM fuel_detected "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND status = 'pending' "
            "ORDER BY ts DESC, id DESC", (vid,)).fetchall()
        return [{**dict(r), "capped": _fill_is_capped(r["fuel_after_pct"])} for r in rows]
    except sqlite3.Error:
        return []
    finally:
        db.close()


def confirm_fuel_detected(det_id: int, liters: Optional[float] = None,
                          price_per_l: Optional[float] = None,
                          total_cost: Optional[float] = None,
                          note: Optional[str] = None) -> Optional[int]:
    """Turn a detection into a real refuel. The litres may be corrected (the estimate is a gauge
    reading, the pump gave him a number); the price is his either way. Returns the new purchase id.

    The refuel is filed at the detection's OWN instant, not "now" — which is also why its residual
    is exact where a hand-typed one can only be as good as the time typed."""
    db = _conn_rw()
    try:
        _ensure_fuel_detected(db)
        row = db.execute("SELECT * FROM fuel_detected WHERE id = ? AND status = 'pending'",
                         (int(det_id),)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        db.close()
    if row is None:
        return None
    n_liters = float(liters) if liters else float(row["liters"])
    pid = add_fuel_purchase(row["ts"], n_liters, price_per_l=price_per_l,
                            total_cost=total_cost, note=note,
                            fuel_before_pct=row["fuel_before_pct"],
                            # ⚠️ l'auto del RILEVAMENTO, non quella nella barra: fra due secondi
                            # la riga qui sotto viene cancellata e nessuno saprà più di chi era.
                            vehicle_id=row["vehicle_id"])
    db = _conn_rw()
    try:
        db.execute("DELETE FROM fuel_detected WHERE id = ?", (int(det_id),))
        db.commit()
    finally:
        db.close()
    return pid


def dismiss_fuel_detected(det_id: int) -> bool:
    """"That was not a refuel." Kept as a tombstone rather than deleted — the scan reads the same
    positions again and would otherwise offer it back every single time."""
    db = _conn_rw()
    try:
        _ensure_fuel_detected(db)
        cur = db.execute("UPDATE fuel_detected SET status = 'dismissed' WHERE id = ?", (int(det_id),))
        db.commit()
        return cur.rowcount > 0
    except sqlite3.Error:
        return False
    finally:
        db.close()


def latest_fuel_pct(vehicle_id: Optional[int] = None) -> Optional[float]:
    """Most recent tank % the car reported — for the Rifornimenti page's live tank state."""
    try:
        db = _get()
        r = db.execute(
            "SELECT fuel_level_pct FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND fuel_level_pct IS NOT NULL ORDER BY recorded_at DESC LIMIT 1",
            (vehicle_id if vehicle_id is not None else _current_vehicle_id(),)).fetchone()
        return r["fuel_level_pct"] if r else None
    except sqlite3.Error:
        return None


def latest_fuel_liters(vehicle_id: Optional[int] = None) -> Optional[float]:
    """Most recent litres the car itself counted (signal 3263) — None before v2.14.1 and on a BEV,
    where the caller falls back to the tank % times the model's capacity."""
    try:
        db = _get()
        r = db.execute(
            "SELECT fuel_liters FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND fuel_liters IS NOT NULL ORDER BY recorded_at DESC LIMIT 1",
            (vehicle_id if vehicle_id is not None else _current_vehicle_id(),)).fetchone()
        return r["fuel_liters"] if r else None
    except sqlite3.Error:
        return None


def upsert_vehicle(vin: str, car_type: str) -> None:
    """Pre-populate vehicles table from setup wizard (before first poller run)."""
    db = _conn_rw()
    db.execute(
        "INSERT OR IGNORE INTO vehicles (vin, car_type) VALUES (?,?)",
        (vin, car_type),
    )
    db.execute("UPDATE vehicles SET car_type=? WHERE vin=?", (car_type, vin))
    db.commit()


def configured_charge_limit(vin: str = "") -> int | None:
    """The car's REAL max-charge limit — the SoC it will actually stop at — for the Overview hero's
    "to X%" ETA label and for "Charge complete". It is `config["3"]["percent"]` exactly as the CAR
    reports it, captured by the poll loop on every change (it tracks the app's slider "even when the
    limit is changed from the official app", poller/main.py) and stored under the per-VIN key. So set
    the limit to 75 or 80 on the car and the hero reads exactly that.

    🔒 It is NEVER a value typed into Mate. The poll loop only ever writes the per-VIN key from the
    car's own report; the shared (non-VIN) `charge_limit_percent` key is what Mate's Set-limit button
    writes — a typed value — and is deliberately NOT consulted here. When the car hasn't reported a
    limit yet, this is None → the template shows the remaining time with no target, never a guessed
    100. → #33 (@pdifeo)."""
    if not vin:
        return None
    try:
        return int(get_setting(f"charge_limit_percent_{vin.lower()}", "") or 0) or None
    except (TypeError, ValueError):
        return None


def get_vehicle():
    db = _get()
    # `ORDER BY id` is load-bearing, not decoration: `vin` is UNIQUE, so SQLite has a covering
    # index over (vin, rowid) and an unordered `LIMIT 1` is free to scan THAT instead of the
    # table — handing back whichever car sorts first by VIN. With one car it can't show; with
    # two it picks by VIN spelling. Scope to the selected car and pin the order.
    v = db.execute("SELECT * FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id LIMIT 1",
                   (_current_vehicle_id(),)).fetchone()
    s = {r["key"]: r["value"] for r in db.execute("SELECT * FROM settings").fetchall()}
    return dict(v) if v else None, s


def clear_optimistic_status() -> None:
    """Remove the in-memory optimistic overlay (called when API does not confirm the command)."""
    _opt_by_vehicle.pop(_current_vehicle_id(), None)


def extend_optimistic_status() -> None:
    """Re-arm the optimistic overlay's TTL while a command is still being verified.
    The post-command verification can poll the cloud for up to ~30s waiting for the
    car's state to propagate; without this the overlay would expire mid-wait and the
    UI would briefly flash the stale pre-command state (GitHub #34)."""
    vid = _current_vehicle_id()
    entry = _opt_by_vehicle.get(vid)
    if entry and entry[0]:
        _opt_by_vehicle[vid] = (entry[0], time.time() + _OPT_TTL)


def write_optimistic_status(overrides: dict) -> None:
    """Copy the latest position row, apply field overrides, insert as new row.
       Also caches overrides in memory so get_latest_status() can re-apply them
       even if the poller overwrites the DB row before the UI refresh fires.
    """
    db = _conn_rw()
    # Clone the CURRENT vehicle's latest row (scoped) — an unscoped "latest" could clone another
    # car's position and insert the optimistic override under the wrong vehicle_id. No-op single-car.
    row = db.execute("SELECT * FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1",
                     (_current_vehicle_id(),)).fetchone()
    if not row:
        return
    d = dict(row)
    d.pop("id")
    d["recorded_at"] = datetime.now(timezone.utc).isoformat()
    d.update(overrides)
    cols = ", ".join(d.keys())
    placeholders = ", ".join("?" for _ in d)
    db.execute(f"INSERT INTO positions ({cols}) VALUES ({placeholders})", list(d.values()))
    db.commit()
    _opt_by_vehicle[_current_vehicle_id()] = (dict(overrides), time.time() + _OPT_TTL)


# ── GPS sign on the web write path (GitHub #158 — same root cause as #30/#43) ───────────
# The cloud sends the coordinates twice: signals 2/3 are SIGNED, 3724/3725 (and 2190/2191) are
# unsigned magnitudes. The poller resolves this properly, but this module kept its own copy of
# the parse for the after-a-command / Refresh-button write — and that copy read ONLY the unsigned
# pair. So a west-of-Greenwich car had its history stored
# correctly by the poller and then, on the very next Refresh, the NEWEST row filed at the
# mirrored longitude: Andreexylus' Lisbon B10 (-9.14) jumped to +9.14, i.e. the sea off
# Sardinia, which is what the Overview map shows. Everything east of Greenwich was unaffected,
# which is why it survived this long.
#
# The signed pair arrives in the very same dict get_fresh_signals() already returns, so it costs
# nothing to prefer it. When a poll omits it, re-apply the sign the poller persisted (#43) —
# the web is a separate process and can't see the poller's in-memory sign, but it can read the
# setting the poller writes. Unknown sign → magnitude as-is. Both now resolve through gps_position.


def _remembered_sign(axis: str, vin: Optional[str]) -> float:
    """The sign the poller learned for this car (db.set_gps_signs writes it per VIN), else the
    shared key every install predating that has. -1.0, 1.0, or 0.0 = never learned one."""
    own = get_setting(f"gps_{axis}_sign_{vin.lower()}", "") if vin else ""
    try:
        sign = float(own or get_setting(f"gps_{axis}_sign", "0") or 0)
    except (TypeError, ValueError):
        sign = 0.0
    return -1.0 if sign < 0 else (1.0 if sign > 0 else 0.0)


def remembered_signs(vin: Optional[str]) -> dict:
    """The sign per axis this car's positions are resolved with, as the diagnostics show it:
    '-1.0', '1.0' or 'unknown'."""
    return {axis: (str(s) if (s := _remembered_sign(axis, vin)) else "unknown") for axis in ("lat", "lon")}


def position_from_signals(signals: dict, vin: Optional[str] = None) -> tuple[float, float]:
    """(latitude, longitude) of a raw signal dict, by the poller's rule with the signs and the anchor
    it persisted. This write runs once, on a button: it cannot count polls, so it never learns (#232)
    — the poller stays the only process that does, and when it does the setting changes and this
    follows."""
    mem = gps_position.Memory(signs={axis: known for axis in ("lat", "lon")
                                     if (known := _remembered_sign(axis, vin))})
    gps_position.restore(mem, get_setting(f"gps_anchor_{vin.lower()}", "") if vin else "")
    return gps_position.resolve(mem, signals, learn=False)


def save_fresh_signals(signals: dict, vin: Optional[str] = None) -> None:
    """Write a fresh position row from raw API signals (called after a command).

    `vin` is the car the signals were read from: the row goes under that car, whatever the picker
    says by now (#338). Without it, under the picker's car."""
    # A frame without a charge level is no reading (capability_profile.has_soc_reading): the
    # poller stores nothing from it, and neither does its second writer — which used to store a
    # SoC the car did not send as 0 %.
    if not capability_profile.has_soc_reading(signals):
        logging.getLogger("db_reader").info(
            "Fresh status not stored: no usable SoC (100003=%r, 1204=%r, 3260=%r)",
            signals.get("100003"), signals.get("1204"), signals.get("3260"))
        return
    db = _conn_rw()
    # See get_vehicle(): an unordered LIMIT 1 rides the UNIQUE(vin) covering index and can name
    # the wrong car. This one WRITES a position row, so the wrong id would file live telemetry
    # under the other vehicle.
    if vin:
        row = db.execute("SELECT id, vin FROM vehicles WHERE vin = ? COLLATE NOCASE",
                         (vin,)).fetchone()
        vehicle_id, vin = (row[0], row[1]) if row else (None, None)
    else:
        vehicle_id = _current_vehicle_id()
        row = db.execute("SELECT vin FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        vin = row[0] if row else None
    if vehicle_id is None:
        return

    def sig(key, default=0):  return int(signals.get(key) or default)
    def sigf(key, default=0.0): return float(signals.get(key) or default)

    gear_map = {0: "P", 1: "R", 2: "N", 3: "D"}
    # Windows: flag OR position % (the T03 reports only the %, the B10 only the flag) — same shared
    # logic as the Vehicle page so the Overview tile / Commands grid agree with it (#62). use_pct is
    # gated by the capability profile, exactly as _parse_vehicle_status does.
    _wvin = vin or (get_vehicle()[0] or {}).get("vin")
    _wstates = capability_profile.window_open_states(
        signals, bool(_wvin) and capability_profile.is_shown(_wvin, "windows_pct"))
    windows_open = int(any(_wstates))
    windows_open_count = sum(1 for w in _wstates if w)

    # The poller's rules and floor, so the two writers of `positions` read a frame alike.
    plug_connected = is_plugged_in(signals)
    charging = is_charging(signals, charge_detect_min_a())

    db.execute(
        """INSERT INTO positions (
            vehicle_id, recorded_at,
            latitude, longitude, speed_kmh, odometer_km,
            soc, range_km, gear, charging,
            battery_min_temp, climate_target_temp, inside_temp,
            is_locked, climate_on, plug_connected,
            climate_cooling, climate_heating, climate_defrost,
            trunk_open, windows_open, sunshade_pct,
            remaining_charge_min, charge_voltage_v, charge_current_a, charge_completed, security_active,
            ready, windows_open_count,
            door_driver_open, door_passenger_open, door_rear_left_open, door_rear_right_open,
            window_fl_open, window_rl_open, ac_port_mode,
            fan_level, recirculation, climate_mode,
            fuel_level_pct, fuel_range_km, combined_range_km, fuel_liters, frame_ts,
            tire_fl_bar, tire_fr_bar, tire_rl_bar, tire_rr_bar,
            tire_fl_alarm, tire_fr_alarm, tire_rl_alarm, tire_rr_alarm
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            vehicle_id,
            datetime.now(timezone.utc).isoformat(),
            *position_from_signals(signals, vin),   # signed pair first (#158) — never the bare
                                                    # unsigned magnitude, or west cars land at sea
            _sf(signals, "1319"), _sf(signals, "1318"),   # _sf/_si: a signal the car did not send stays absent, not 0
            sigf("100003") or sigf("1204"),
            capability_profile.battery_range_km(signals),   # the poller's rule (#365)
            gear_map.get(sig("1010"), "P"),
            int(charging),
            # Absent stays absent, as the poller's _temp_or_none (#144): `float(x or 0)` filed a
            # temperature the car never sent as 0 °C, and on a T03, which sends no battery temperature,
            # one fresh reading during a charge made the charge cold to the SoH page (#435).
            _sf(signals, "1182"), _sf(signals, "2183"), _sf(signals, "1349"),
            None if (lock := _si(signals, "1298")) is None else int(lock == 1),
            int(sig("1938") == 1), int(plug_connected),
            int(sig("2669") == 2), int(sig("2681") == 2), int(sig("1945") == 2),
            None if (tailgate := _si(signals, "1281")) is None else int(tailgate != 0), windows_open,
            _si(signals, "1724"),
            sig("1200") or None,
            sigf("1177") or None,
            sigf("1178") or None,
            int(int(signals.get("3736") or 0) != 0),
            # assente → NULL, come il poller: due scrittori sullo stesso campo, una sola regola
            (None if signals.get("1255") is None else int(int(signals.get("1255") or 0) != 0)),
            None if (ready := _sf(signals, "1258")) is None else int(ready == 1),   # READY; absent → NULL
            windows_open_count,
            # The lock (above), the tailgate, the doors and the windows: absent → NULL, as the poller.
            *(None if (door := _si(signals, key)) is None else int(door != 0)
              for key in ("1277", "1278", "1279", "1280")),
            *(None if state is None else int(state) for state in (_wstates[0], _wstates[2])),
            int(signals.get("47") or 0),     # ac_port_mode — same as the poller; without it this
                                             # web-side write left NULL, fragmenting V2L sessions (#)
            sig("1941") or None,             # fan_level (1941 acAirVolume; 0 → NULL = no data)
            int(sig("1943") == 1),           # recirculation (1=recirc/in, 0=fresh/out)
            int(signals["3713"]) if signals.get("3713") is not None else None,  # climate_mode (3713)
            # REEV dual-energy (mirror the poller's save_position): fuel level % (3235) MUST be None on a
            # BEV — sigf() would coerce absent → 0.0 and wrongly trip the "has fuel" guard at 0%.
            float(signals["3235"]) if signals.get("3235") is not None else None,
            _sf(signals, "3259"), _sf(signals, "3261"),   # fuel range (3259) + combined range (3261); 0 is an empty tank
            None if (ml := _sf(signals, "3263")) is None else ml / 1000.0,   # the litres the car counts, in mL
            # The frame's own clock, read as the poller reads it: 0 or absent is no clock → NULL.
            int(signals.get("sts") or signals.get("1") or 0) or None,
            # Tyre pressures in bar, as the poller's client._bar reads them: kPa / 100, absent → NULL (D#483).
            *(None if (kpa := _sf(signals, k)) is None else round(kpa / 100.0, 2)
              for k in ("2646", "2653", "2660", "2667")),
            # …and the car's own low-pressure alarm per wheel, as the poller reads it (absent → NULL).
            *(_si(signals, k) for k in ("2641", "2648", "2655", "2662")),
        ),
    )
    db.commit()


# A poll that comes back without a GPS fix is stored as (0, 0): a missing coordinate parses to 0.0.
# Only the PAIR means "no fix": a car on the equator or the prime meridian keeps the other coordinate,
# and a real position. The bound is one unit of the sixth decimal the cloud reports coordinates in
# (~11 cm): anything smaller is zero at the data's own resolution.
_NO_FIX_DEG = 1e-6


def has_gps_fix(lat, lon) -> bool:
    """Whether a stored coordinate pair is a real position, not the (0, 0) of a poll without a fix."""
    return (lat is not None and lon is not None
            and not (abs(lat) < _NO_FIX_DEG and abs(lon) < _NO_FIX_DEG))


def last_climate_mode() -> Optional[int]:
    """The climate mode (3713: 1 cool, 3 heat, 4 vent) of the current car's latest reading with its
    climate on — what the T03's A/C switch starts again (#510). None when never read."""
    row = _get().execute(
        "SELECT climate_mode FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND climate_on = 1 AND climate_mode IN (1, 3, 4) ORDER BY id DESC LIMIT 1",
        (_current_vehicle_id(),)).fetchone()
    return row[0] if row else None


def get_latest_status() -> Optional[dict]:
    db = _get()
    row = db.execute(
        "SELECT * FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1",
        (_current_vehicle_id(),)
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    # The poller owns the frozen-drive guard. Do not infer a second timeout from frame age:
    # a fresh frame may carry a backdated clock. Only the frame it actually gave up on is stale.
    d["driving_stale"] = bool(d.get("frame_ts")) and str(d["frame_ts"]) == get_setting(
        f"frozen_drive_frame_{d['vehicle_id']}", "")
    # Apply in-memory optimistic overrides if still within TTL
    entry = _opt_by_vehicle.get(_current_vehicle_id())
    if entry and entry[0] and time.time() < entry[1]:
        d.update(entry[0])
    # GPS fallback: a poll can come back with no fix → (0,0). Don't let that blank the Overview
    # map (or reset Navigation's start point) — fall back to the last position that had a real
    # fix and flag it stale, so the last known location keeps showing. Only a true (0,0)/null is
    # treated as "no fix" (a car genuinely on the prime meridian at lon 0 is kept).
    fix = d          # the row whose position is shown, and so the one its age is read from
    if not has_gps_fix(d.get("latitude"), d.get("longitude")):
        last = db.execute(
            "SELECT * FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND latitude IS NOT NULL AND longitude IS NOT NULL "
            f"AND NOT (ABS(latitude) < {_NO_FIX_DEG} AND ABS(longitude) < {_NO_FIX_DEG}) "
            "ORDER BY id DESC LIMIT 1", (_current_vehicle_id(),)).fetchone()
        if last:
            fix = dict(last)
            d["latitude"], d["longitude"] = fix["latitude"], fix["longitude"]
            d["position_stale"] = True
    # Range fallback, the same way as the GPS above (#365): a frame that reported no range (the
    # C10's going-to-sleep frame sends 0 beside a full battery) must not blank the Overview — show
    # the last range the car did report, and say it is stale.
    if "range_km" in d and d["range_km"] is None:
        last_range = db.execute(
            "SELECT range_km FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND range_km IS NOT NULL ORDER BY id DESC LIMIT 1", (_current_vehicle_id(),)).fetchone()
        if last_range:
            d["range_km"] = last_range["range_km"]
            d["range_stale"] = True
    # Charge power: positions stores current/voltage, not a power column. Compute it (|I×V|) with
    # no current floor, as the poller does since #307 and the chart under a charge always did: at
    # 718 V a 1.7 kW home charge carries 2.4 A, and the 3 A this copy kept printed 0.00 kW over it
    # (#409). Zero current already reads zero. Signal 49 is NOT a power (it's the
    # left-mirror-heating flag) and must never be used here.
    cur_a = d.get("charge_current_a")
    volt_v = d.get("charge_voltage_v")
    if cur_a is not None and volt_v is not None:
        d["charge_power_kw"] = round(abs(cur_a * volt_v) / 1000.0, 2)
    else:
        d["charge_power_kw"] = 0.0
    # "Ventilating" = the REAL vent mode (signal 3713 climate_mode == 4), gated on A/C being on
    # (modes persist when off). The old derive-by-absence wrongly lit up for plain A/C-on / AUTO
    # (mode 0 = A/C on but not yet cooling) — confirmed on-car 2026-06-21.
    d["climate_venting"] = bool(d.get("climate_on")) and d.get("climate_mode") == 4
    # Signal 3736 is no "charge complete" (see the note beside this file's constants): kept for the
    # diagnostics bundle, and the completion is worked out below once the cable is known.
    d["charge_completed_raw"] = 1 if d.get("charge_completed") else 0
    # How long ago
    try:
        ts = datetime.fromisoformat(d["recorded_at"])
        now = datetime.now(timezone.utc)
        delta = int((now - ts).total_seconds())
        # Raw seconds for the templates, which render it in the reader's language via ago() — this
        # module has no translator. `last_seen` below stays as it is: English, and the only string
        # on the Overview that never spoke anyone else's language. It survives for any consumer
        # that still reads it; nothing on screen does.
        d["last_seen_s"] = delta
        if delta < 60:
            d["last_seen"] = f"{delta}s ago"
        elif delta < 3600:
            d["last_seen"] = f"{delta // 60}m ago"
        else:
            d["last_seen"] = f"{delta // 3600}h ago"
    except Exception:
        d["last_seen"] = "unknown"
    # The battery at the car's own limit (assumed 100 % if it reports none), and current going into it.
    car = db.execute("SELECT vin FROM vehicles WHERE id=?", (d["vehicle_id"],)).fetchone()
    limit = configured_charge_limit(car["vin"] if car else "") or 100
    at_limit = d.get("soc") is not None and d["soc"] >= limit - _AT_THE_LIMIT_PCT
    current_in = (d.get("charge_current_a") or 0) <= -_CHARGE_SAMPLE_MIN_A
    current_out = (d.get("charge_current_a") or 0) >= _CHARGE_SAMPLE_MIN_A   # the pack supplying a load
    # A charge already running does not vanish from the screen because the current dipped (#307).
    # `charging` on a position row is the poll's own answer, and it comes from `_is_charging`, which
    # refuses a pack current below `charge_detect_min_a`. That threshold exists to notice a charge
    # has STARTED; asked whether an open one is still running it says no, and every charge block on
    # the Overview reads this flag. @arzthilfe turns his wallbox from 11 A down to 8 A, the pack
    # draws 1.6 A against his 2.0 A floor, and the screen empties while the battery keeps rising —
    # on a frame two seconds old, with the session open and the state machine still in CHARGING.
    # The same "one threshold, two jobs" as the 0.00 kW power reading (v3.18.3); this is its half.
    # The cable is the guard: unplugged, the answer is the poll's again, so a session left open by
    # any other defect cannot print "charging" for ever. At the car's limit with no current going in
    # the charge is over, not dipping: the car ends its session some time after the energy stops.
    # Current out of the pack is no dip either: the car is running a load from it.
    if not d.get("charging") and d.get("plug_connected") and not current_out and (current_in or not at_limit):
        open_charge = db.execute(
            "SELECT 1 FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NULL LIMIT 1", (_current_vehicle_id(),)).fetchone()
        if open_charge:
            d["charging"] = 1
    # The cable in the port, as the pages read it: the charge session (`plug_connected`), or the
    # AC port reporting a cable while the charger withholds the current (a schedule on a wallbox).
    parked = (d.get("gear") or "P") == "P" and (d.get("speed_kmh") or 0) <= 1
    d["cable_connected"] = None if d.get("plug_connected") is None else bool(
        d["plug_connected"] or (d.get("ac_port_mode") == 1 and parked))
    # Complete: cable in, nothing flowing, the battery at the car's limit.
    d["charge_completed"] = bool(d["cable_connected"] and not d.get("charging") and not current_in and at_limit)
    _data_age(d)
    # How old the POSITION is: the fix's own, when the map falls back to one — the poll without a
    # fix is seconds old, the position it falls back to may be days old.
    d["position_age_s"] = _position_age_s(fix.get("frame_ts"), fix.get("recorded_at"))
    return d


# How far the data must fall BEHIND THE ROW before the Overview says so. Comfortably above every
# poll cadence (10s driving, 60s charging), so a slow-but-genuine update is never called stale.
DATA_AGE_STALE_S = 300


def _frame_age_s(frame_ts) -> Optional[int]:
    """Seconds since the car's own clock stamped a frame, or None when there is nothing honest to
    say: no clock reported, or a car clock ahead of the host (not a staleness signal)."""
    if not frame_ts:
        return None
    try:
        stamped = datetime.fromtimestamp(int(frame_ts) / 1000, timezone.utc)
        age = int((datetime.now(timezone.utc) - stamped).total_seconds())
    except Exception:  # noqa: BLE001
        return None
    return age if age >= 0 else None


def _position_age_s(frame_ts, recorded_at) -> Optional[int]:
    """How old a position is: its frame's age (#232), else the time since Mate wrote its row — a
    car that reports no clock has nothing better."""
    age = _frame_age_s(frame_ts)
    if age is not None:
        return age
    try:
        return int((datetime.now(timezone.utc) - datetime.fromisoformat(recorded_at)).total_seconds())
    except Exception:  # noqa: BLE001
        return None


def _data_age(d: dict) -> None:
    """Age of the DATA, as opposed to the age of the row (#178 @riri19).

    `last_seen` is now − when Mate wrote the row: it is always a few seconds, because Mate polls
    on a timer and the cloud always answers. When the car can't reach the cloud, the cloud re-serves
    the last frame it received — so a fresh row can carry half-hour-old contents, and the Overview
    looks healthy while the car is out of touch. `frame_ts` is the car's own clock on that frame, so
    now − frame_ts is how old what you're reading really is.

    It is shown only when it says something, and TWO conditions gate it.

    First, the data must have fallen behind THE ROW, not merely be old in absolute terms. The two
    ages usually move together — if Mate itself hasn't polled for nine minutes, then "9 min ago" and
    "data 9m old" are the same fact printed twice, which is the duplicate-number defect we've been
    told about before. What's worth saying is the DIVERGENCE: Mate keeps getting answers while the
    car behind them has stopped moving.

    Second, the last frame must have had the car DRIVING or CHARGING. A car asleep in a garage
    overnight legitimately has hours-old data, and announcing that every morning is the "light that
    cries wolf every night" we turned down in #130. Parked and unplugged, Mate stays quiet.
    """
    d["data_age"] = None
    d["data_age_s"] = None
    age = _frame_age_s(d.get("frame_ts"))
    if age is None:
        return
    d["data_age_s"] = age
    moving = bool(d.get("charging")) or (d.get("gear") == "D") or float(d.get("speed_kmh") or 0) > 0
    behind = age - int(d.get("last_seen_s") or 0)      # how far the DATA trails the ROW
    if behind < DATA_AGE_STALE_S or not moving:
        return
    d["data_age"] = (f"{age // 60}m" if age < 3600 else
                     f"{age // 3600}h {(age % 3600) // 60}m" if age < 86400 else
                     f"{age // 86400}d")


LINK_FRESH_S = DATA_AGE_STALE_S      # one threshold for "current": the row and the card agree
_LINK_RED = ("login_refused", "fetch_failed", "not_polling")


def _heartbeat_grace_s() -> int:
    """How long the heartbeat may be silent before the poller counts as missing: two parked
    cadences and a minute, so an install polling every ten minutes is not told the poller is gone
    between two polls. The heartbeat is written once per round and every five seconds while a
    startup login waits."""
    try:
        parked = int(get_setting("poll_parked", str(POLL_PARKED_DEFAULT_S)) or POLL_PARKED_DEFAULT_S)
    except (TypeError, ValueError):
        parked = POLL_PARKED_DEFAULT_S
    return 2 * parked + 60


def _local_hhmm(epoch=None, iso=None) -> Optional[str]:
    """dd/mm HH:MM in the reader's zone, from an epoch or a stored UTC ISO string."""
    if epoch is not None:
        iso = datetime.fromtimestamp(float(epoch), timezone.utc).isoformat()
    dt = _local_dt(iso)
    return dt.strftime("%d/%m %H:%M") if dt else None


def _iso_epoch(iso) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return None


def _iso_age_s(iso, now: float) -> Optional[int]:
    epoch = _iso_epoch(iso)
    return None if epoch is None else max(0, int(now - epoch))


_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def _error_text(reason) -> Optional[str]:
    """The error as the poller stored it, for the banner and the hover: the user asked why, so the
    message itself — with any address the cloud echoed back masked, and cut to one screen line."""
    if not reason:
        return None
    text = _EMAIL_RE.sub("…@…", str(reason)).strip()
    return text if len(text) <= 200 else text[:199] + "…"


def data_link(status) -> dict:
    """Whether the data on the Overview can be trusted, for the link tile: a state, and the facts
    each of its hovers shows (`_link_details`).

    Judged in this order, and the first that applies wins:
      1. the poller's heartbeat — silent past its grace, and nothing else can be trusted: the
         session state below was written by a process that is not reporting any more;
      2. the account's session, as the poller reports it in `poll_link` — refused;
      3. THIS car's last fetch, in `poll_link_<vin>` — failed. Two cars are two requests, and
         the page is about the car it shows, not about whichever car was polled last;
      4. the age of the frame on the row, from the car's own clock — the same threshold and the
         same "no clock, no age" as `_data_age`.
    A car that has said nothing all night is `no_new_data` and grey — a quiet car is not a broken
    link; the amber mark is the existing #178 rule (the frame froze while driving or charging).
    """
    now = time.time()
    out = {"state": "fresh", "since_s": None, "since_local": None, "retry_min": None,
           "reason": None, "bad_creds": False, "amber": False, "last_state": None,
           "last_error": None, "red": False, "retry_local": None}
    frame_age = _frame_age_s((status or {}).get("frame_ts"))
    try:
        beat = float(get_setting("last_loop_ts", "0") or 0)
    except (TypeError, ValueError):
        beat = 0.0
    link = _link_setting("poll_link")
    vid = _current_vehicle_id()          # the car the page shows — with a position row or without one
    vin = _vin_of(vid)
    fetch = _link_setting(f"poll_link_{vin.lower()}") if vin else {}
    # the layer that failed, if one did: the session outranks the car's fetch, and a login the
    # poller could not even put to the cloud (it timed out on the way) fails every car's fetch
    broken = failure = None
    if link.get("state") == "refused":
        broken, failure = link, "login_refused"
    elif link.get("state") == "failed":
        broken, failure = link, "fetch_failed"
    elif fetch.get("state") == "failed":
        broken, failure = fetch, "fetch_failed"
    if beat <= 0 or now - beat > _heartbeat_grace_s():
        out["state"] = "not_polling"
        out["since_s"] = int(now - beat) if beat > 0 else None
        out["since_local"] = _local_hhmm(epoch=beat) if beat > 0 else None
        if broken:
            out["last_error"] = broken["state"]
            out["reason"] = _error_text(broken.get("reason"))
    elif broken:
        out["state"] = failure
        out["since_local"] = _local_hhmm(iso=broken.get("since"))
        out["since_s"] = _iso_age_s(broken.get("since"), now)
        out["reason"] = _error_text(broken.get("reason"))
        out["bad_creds"] = bool(broken.get("bad_creds"))
        nr = broken.get("next_retry_ts")
        if nr:
            out["retry_min"] = max(1, (max(0, int(nr - now)) + 59) // 60)
            out["retry_local"] = _local_hhmm(epoch=nr)     # a future clock; "in N min" is retry_min
    else:
        age = frame_age
        if age is None:
            out["state"] = "age_unknown"
        elif age >= LINK_FRESH_S:
            out["state"] = "no_new_data"
            out["since_s"] = age
            out["since_local"] = _local_hhmm(epoch=now - age)
            out["amber"] = bool(status.get("data_age"))     # the #178 rule: moving or charging
            out["last_state"] = ("charging" if status.get("charging")
                                 else "driving" if status.get("gear") == "D" or float(status.get("speed_kmh") or 0) > 0
                                 else "parked")
    out["red"] = out["state"] in _LINK_RED
    out.update(_link_details(status, now, beat, link, vid))
    return out


def _link_setting(key) -> dict:
    try:
        return json.loads(get_setting(key, "") or "{}")
    except ValueError:
        return {}


def _vin_of(vehicle_id) -> Optional[str]:
    if vehicle_id is None:
        return None
    row = _get().execute("SELECT vin FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    return row["vin"] if row and row["vin"] else None


def _moment(epoch, now: float) -> Optional[dict]:
    """A point in time for a tooltip: the local clock and how long ago — every one the same shape."""
    if not epoch:
        return None
    return {"local": _local_hhmm(epoch=epoch), "age_s": max(0, int(now - float(epoch)))}


def _link_details(status, now: float, beat: float, link: dict, vid) -> dict:
    """What a hover on each dot says — facts, not help text: when the poller started and last
    beat; when the cloud last answered and last failed, and the session as it stands; when the
    car last spoke and what it was doing. Every moment is a `_moment`, so the tooltips read alike.
    `vid` is the car shown: its polls; the session's refusals are everyone's."""
    db = _get()
    # Bounded by the retention window, which is also all there is: without a floor the healthy case
    # — no failure to find — walks every row in the table, on a tile that refreshes every 30 s.
    floor = (datetime.fromtimestamp(now, timezone.utc) - timedelta(days=8)).isoformat()
    last_ok = db.execute("SELECT at FROM poll_log WHERE at >= ? AND kind='poll' "
                         "AND outcome IN ('answer','empty') "
                         "AND vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1",
                         (floor, vid)).fetchone()
    last_bad = db.execute("SELECT at, outcome, reason FROM poll_log WHERE at >= ? AND kind='poll' "
                          "AND outcome IN ('failed','refused') "
                          "AND (outcome = 'refused' OR vehicle_id = COALESCE(?, vehicle_id)) "
                          "ORDER BY id DESC LIMIT 1", (floor, vid)).fetchone()
    try:
        started = float(get_setting("poller_started_ts", "0") or 0)
    except (TypeError, ValueError):
        started = 0.0
    frame_age = _frame_age_s((status or {}).get("frame_ts"))
    car_state = None
    if status:
        car_state = ("charging" if status.get("charging")
                     else "driving" if status.get("gear") == "D" or float(status.get("speed_kmh") or 0) > 0
                     else "parked")
    return {
        "mate": {"started": _moment(started, now), "beat": _moment(beat, now)},
        "cloud": {"session": link.get("state") or "unknown",
                  "since": _moment(_iso_epoch(link.get("since")), now),
                  "last_ok": _moment(_iso_epoch(last_ok["at"]) if last_ok else None, now),
                  "last_bad": _moment(_iso_epoch(last_bad["at"]) if last_bad else None, now),
                  "last_bad_what": (f"{last_bad['outcome']}: {_error_text(last_bad['reason']) or ''}".rstrip(": ")
                                    if last_bad else None)},
        # the frame by the car's own clock; when it carries none, when the poller received it
        "car": {"frame": _moment(now - frame_age if frame_age is not None else None, now),
                "received": _moment(_iso_epoch((status or {}).get("recorded_at")), now), "state": car_state},
    }


POLL_WINDOW_S = 300
# What wins a window: a failure anywhere in it (what stops the data matters more than what got
# through beside it); otherwise the best frame that arrived — one current frame means the link
# worked, however many re-served ones came with it.
_POLL_RANK = {"gap": 0, "old": 1, "noclock": 2, "current": 3, "empty": 4, "failed": 5, "refused": 6}
_POLL_COUNTED = ("current", "old", "noclock", "empty", "failed", "refused")


def _poll_cell(outcome, frame_age_s) -> str:
    """A poll row as one word for the strip: the request's outcome, and for an answer whether the
    frame it carried was current (under LINK_FRESH_S), older, or without a clock."""
    if outcome != "answer":
        return outcome                       # empty | failed | refused
    if frame_age_s is None:
        return "noclock"
    return "current" if int(frame_age_s) < LINK_FRESH_S else "old"


def polling_summary(now: Optional[float] = None) -> dict:
    """What the poller has been getting, for Diagnostics and the bundle.

    `strip`: the last 24 h as 288 windows of five minutes of wall clock, each {cell, from, to}:
    the outcome that wins the window ('gap' where no poll ran) and its local times for a hover.
    Windows, not polls: the cadence is 10–30 s and user-set, so a count of polls says nothing on
    its own. `days`: seven local days of counts,
    today included. `no_poll_min` is five times the number of CLOSED windows with no poll —
    from the first row kept, up to now — so it is a lower-resolution figure, never the length of
    an outage, and it never counts the future part of today or the days before history began.
    """
    now = time.time() if now is None else now
    db = _get()
    rows = [dict(r) for r in db.execute(
        "SELECT at, kind, outcome, frame_age_s, process FROM poll_log "
        "WHERE at >= ? ORDER BY id",
        ((datetime.fromtimestamp(now, timezone.utc) - timedelta(days=8)).isoformat(),)).fetchall()]
    polls, logins = [], []
    for r in rows:
        try:
            ts = datetime.fromisoformat(r["at"]).timestamp()
        except (TypeError, ValueError):
            continue
        (polls if r["kind"] == "poll" else logins).append((ts, r))
    first_at = polls[0][0] if polls else None

    # the strip: 288 windows ending now
    start = now - 288 * POLL_WINDOW_S
    strip = ["gap"] * 288
    for ts, r in polls:
        if ts < start or ts >= now:
            continue
        i = int((ts - start) // POLL_WINDOW_S)
        cell = _poll_cell(r["outcome"], r["frame_age_s"])
        if _POLL_RANK[cell] > _POLL_RANK[strip[i]]:
            strip[i] = cell

    # seven local days of counts
    tz = _local_tz()
    today = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    days = []
    for back in range(6, -1, -1):
        day_start = today - timedelta(days=back)
        d0, d1 = day_start.timestamp(), (day_start + timedelta(days=1)).timestamp()
        day = {"day": day_start.strftime("%Y-%m-%d"), "polls": 0, "no_poll_min": 0,
               "login_ok_poller": 0, "login_ok_web": 0,
               "login_refused_poller": 0, "login_refused_web": 0}
        day.update({k: 0 for k in _POLL_COUNTED})
        seen = set()
        for ts, r in polls:
            if d0 <= ts < d1:
                day["polls"] += 1
                day[_poll_cell(r["outcome"], r["frame_age_s"])] += 1
                seen.add(int((ts - d0) // POLL_WINDOW_S))
        for ts, r in logins:
            if d0 <= ts < d1 and r["outcome"] in ("ok", "refused"):
                proc = "web" if r["process"] == "web" else "poller"
                day[f"login_{r['outcome']}_{proc}"] += 1
        if first_at is not None:
            lo = max(d0, first_at)
            hi = min(d1, now)
            w0 = int((lo - d0 + POLL_WINDOW_S - 1) // POLL_WINDOW_S)     # first window fully after lo
            w1 = int((hi - d0) // POLL_WINDOW_S)                          # windows closed before hi
            day["no_poll_min"] = 5 * sum(1 for w in range(w0, w1) if w not in seen)
        days.append(day)
    # each cell carries its own window in words, so a colour is never the only thing that says
    # what it is (a hover shows "13:05–13:10 · session refused")
    def _hhmm(epoch):
        # `tz` is resolved once above: 288 windows with two ends each asked for it 576 times, and
        # every one of those reads opened its own SQLite connection — 578 of the 579 queries this
        # card costs. → tests/test_the_drain_card_reads_the_clock_once.py for the same defect
        dt = _local_dt(datetime.fromtimestamp(epoch, timezone.utc).isoformat(), tz)
        return dt.strftime("%H:%M") if dt else "?"
    cells = [{"cell": c, "from": _hhmm(start + i * POLL_WINDOW_S),
              "to": _hhmm(start + (i + 1) * POLL_WINDOW_S)} for i, c in enumerate(strip)]
    return {"strip": cells, "window_s": POLL_WINDOW_S, "days": days,
            "first_at": _local_hhmm(epoch=first_at) if first_at else None}


def delete_trip(trip_id: int) -> bool:
    """Permanently remove a trip and its GPS track. Returns True if a trip was deleted.
    Day/month/lifetime trip totals recompute from the DB, so they update automatically."""
    db = _conn_rw()
    # Deleting a merged trip removes the whole group (the parent + every child) and their tracks.
    ids = [trip_id] + [r["id"] for r in db.execute(
        "SELECT id FROM trips WHERE merged_into_id=?", (trip_id,)).fetchall()]
    ph = ",".join("?" * len(ids))
    cur = db.execute(f"DELETE FROM trips WHERE id IN ({ph})", ids)
    db.execute(f"DELETE FROM trip_positions WHERE trip_id IN ({ph})", ids)
    db.commit()
    return cur.rowcount > 0


# ── Phase 2: per-trip EC (driving) energy enrichment ─────────────────────────
# The cloud getEC endpoint gives the official DRIVING-energy split (Guida/AC/Altro) for a trip's
# exact window. We enrich NEW trips (after the feature's cutoff) and, when enabled, make EC the
# trip's energy — backing up the SoC value so it's fully reversible. Old trips stay SoC.
def _trip_epoch(s):
    """A stored trip timestamp (UTC ISO, possibly naive) → epoch seconds, or None."""
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return int(d.timestamp())
    except Exception:
        return None


def trip_epoch_window(trip: dict):
    """(begin_ts, end_ts) for a trip dict."""
    return _trip_epoch(trip.get("started_at")), _trip_epoch(trip.get("ended_at"))


def trip_ec_window(trip: dict, pad_s: int = 120):
    """Window for the getEC QUERY.

    getEC stamps a driving session's whole energy at ONE instant — the cloud anchor ≈ the real
    Ready-on (power-on). A query [begin, end] returns that energy only when begin ≤ anchor ≤ end. So:
      START = on_lo, the LAST ready=0 sample before the session (the car was provably OFF there →
              guaranteed ≤ the anchor, at ANY poll cadence). NOT sess["on"] (the first ready=1 poll):
              that can sit up to a poll interval (~30 s cold) AFTER the anchor → getEC None and the
              trip wrongly drops to SoC (#117 — verified same trip: one account caught it at
              on=08:33:09, another missed at 08:33:13, a 4 s knife-edge; on_lo=08:32:59 catches both).
              No magic pad. FALLBACK (no ready data): T0 − pad_s clamped to the previous trip midpoint.
      END   = T1, with NO padding — the energy is at the START anchor, so any end past it works; T1 is
              always past the anchor, and T1 + pad would risk the FUTURE (None) / the next trip.

    CAVEAT — the cloud's SESSION ≠ Mate's TRIP. The session runs from READY (power-on) until the car
    is switched OFF, so it can span SEVERAL Mate trips + long idle in Park (verified 22/06: trips
    133+134, the car never powered off between them → ONE session anchored at the first start; the
    second trip's window, being AFTER that anchor, returns None). Consequences: the FIRST drive after
    Ready catches the anchor and gets the WHOLE session (which may include pre-drive climate / idle /
    later drives → can over-read); a LATER drive in the same no-power-off run sits past the anchor →
    getEC returns None → the trip stays on the SoC estimate. The bigger the Ready→D gap (sitting in
    Ready with climate before shifting to D), the more likely a later trip misses it. Upstream (cloud
    session definition, not fixable here); ec_enrich._ec_implausible catches the absurd over-reads.
    Returns (begin_ts, end_ts) or (None, None)."""
    b, e = trip_epoch_window(trip)
    if not b or not e:
        return (None, None)
    # PRIMARY: begin = on_lo (last ready=0 before the session) — provably ≤ the cloud anchor at any
    # cadence, so getEC always catches it. NOT sess["on"] (first ready=1 poll), which can land a poll
    # interval AFTER the anchor → None (#117). end stays T1 (always past the start anchor).
    sess = ready_session(trip)
    if sess and sess.get("on_lo") is not None:
        return (int(sess["on_lo"]), int(e))
    # FALLBACK (no ready data, or no off-sample before the session): T0 − pad, clamped to prev midpoint.
    db = _get()
    begin = b - pad_s
    prev = db.execute(
        "SELECT MAX(ended_at) AS m FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND merged_into_id IS NULL "
        "AND ended_at IS NOT NULL AND ended_at < ?", (_current_vehicle_id(), trip.get("started_at"))).fetchone()
    if prev and prev["m"]:
        pe = _trip_epoch(prev["m"])
        if pe:
            begin = max(begin, (pe + b) // 2)
    return (int(begin), int(e))


# Two different questions used to share one number. They are not the same question.
#
# _READY_BLIP_S — how short a ready=0 gap has to be before we call it a signal glitch rather than
# the driver switching the car off. It was 90 s, on the strength of "signal blips seen in the log".
# Measured afterwards on eight bundles from three owners (beta #19): of 123 distinct READY
# switch-offs in three weeks, only THREE are under 90 s — 38.8 s, 72.0 s and 89.8 s — and the 72 s
# one is @michapr's real power-off, which Mate swallowed and then told him the car had never been
# switched off. The blips the number defended against amount to that single 38.8 s event, so 60 s
# still absorbs it and stops eating everything else.
_READY_BLIP_S = 60
# _READY_MATCH_SLACK_S — how far a session may miss the trip it belongs to and still be matched to
# it. Nothing to do with blips: it absorbs the ~1 minute the gear-P trip-end lags behind ready-off
# (PARKED_CONFIRM = 6 polls). Lowering it with the other one would have left it exactly equal to
# the lag it exists to cover.
_READY_MATCH_SLACK_S = 90
# How long a stretch of polls that didn't report READY may last and still join the ready=1 runs on
# either side of it. The floor is above the widest parked cadence the settings allow (10–600 s), so
# even the slowest poller bridges a missed reading; the 3× term keeps that margin at three polls
# when the user has widened the interval. Beyond it the stretch confirms nothing — see ready_session.
_READY_CARRY_MIN_S = 900


# The poller's cadence as Settings ▸ Poll stores it: the default and the range the form accepts.
# One definition for the form that writes it and every reader here; the poller keeps its own copy of
# the defaults, because it cannot import the web.
POLL_PARKED_DEFAULT_S, POLL_PARKED_RANGE_S = 30, (10, 600)
POLL_DRIVING_DEFAULT_S, POLL_DRIVING_RANGE_S = 10, (10, 60)


def poll_seconds(driving: bool) -> int:
    """The user's poll interval for a parked or a driving car, clamped to the range the settings
    form allows so a hand-edited row cannot stretch anything that depends on it without limit."""
    key, default, (lo, hi) = (("poll_driving", POLL_DRIVING_DEFAULT_S, POLL_DRIVING_RANGE_S)
                              if driving else
                              ("poll_parked", POLL_PARKED_DEFAULT_S, POLL_PARKED_RANGE_S))
    try:
        return max(lo, min(int(float(get_setting(key, str(default)) or default)), hi))
    except (TypeError, ValueError, OverflowError):          # OverflowError: "inf", "1e999"
        return default


def _parked_poll_seconds() -> int:
    """The parked interval, which bounds the READY carry window below."""
    return poll_seconds(driving=False)
_READY_LOOKBACK_S = 6 * 3600  # how far around the trip to scan positions for the session bounds


def _one_power_on(gap_s: float, zero: bool, unknown: bool, parked: bool, carry_max: float) -> bool:
    """Whether two ready=1 runs `gap_s` apart are one power-on, given what the polls between them
    held: an observed ready=0 (`zero`), a poll that didn't report READY (`unknown`), and one of
    those in P (`parked`).

    An observed zero is a blip only while it is short, and a poll without READY never says more
    than a zero would. In P it joins the runs only as briefly: a confirmed park and a plug-in both
    close a trip on a reading in P (the poller stores a missing gear as P), and past a blip nothing
    tells such a stop from a switch-off. Out of P it joins them within `carry_max`; the frozen-frame
    guard closes a trip in gear, but only after half an hour, beyond the window. Out of P is no
    proof the car stayed on — it only leaves the window to decide."""
    return (not zero or gap_s < _READY_BLIP_S) and not (
        unknown and ((parked and gap_s >= _READY_BLIP_S) or gap_s > carry_max))


def ready_session(trip: dict):
    """Reconstruct the car's power-on session (READY/ON3, PID 1258) that brackets this trip, from the
    per-poll `positions.ready` log. The cloud's getEC session runs from Ready-ON to power-OFF and can
    span SEVERAL Mate trips + idle (verified 22/06: trips 133+134 = one session) → this is the REAL
    getEC window AND tells us whether a trip shares its session with others.

    Returns {on, off, n_trips, trip_ids} (epoch seconds) or None when no ready data covers the trip
    (old trips before the signal existed → caller falls back to the T0−2min window). Brief ready=0
    dips shorter than _READY_BLIP_S are treated as still-on (blips). Polls that didn't report READY
    join the runs around them in P only as briefly as a blip, and out of P within the carry window;
    a session split there could not be confirmed as one, which is not the same as the car having
    been switched off."""
    t0, t1 = _trip_epoch(trip.get("started_at")), _trip_epoch(trip.get("ended_at"))
    if not t0 or not t1:
        return None
    db = _get()
    lo = datetime.fromtimestamp(t0 - _READY_LOOKBACK_S, timezone.utc).isoformat()
    hi = datetime.fromtimestamp(t1 + _READY_LOOKBACK_S, timezone.utc).isoformat()
    rows = db.execute(
        "SELECT recorded_at, ready, gear, frame_ts FROM positions "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND recorded_at >= ? AND recorded_at <= ? "
        "ORDER BY recorded_at", (_current_vehicle_id(), lo, hi)).fetchall()
    # A poll that got back a frame already read is no new reading of READY (#487): parked out of
    # signal, the cloud served one frame, in D with READY=1, for 2 h 40 min, and the two drives
    # around it came back as one power-on. It counts as a poll that didn't report READY.
    samples, seen = [], None
    for r in rows:
        e = _trip_epoch(r["recorded_at"])
        if e is None:
            continue
        repeat = r["frame_ts"] is not None and r["frame_ts"] == seen
        seen = r["frame_ts"]
        samples.append((e, None if repeat else r["ready"], r["gear"]))
    if not any(rd == 1 for _, rd, _ in samples):
        return None                          # no ready=1 anywhere → no session info
    # Build ready=1 runs, and join two runs when what lies between them doesn't break the power-on.
    # A NULL is a poll that didn't report READY: neither on nor off. It is never carried forward (on
    # a car that reports READY rarely, beta #19, a carried ready=1 outlasted a real power-off) and
    # never stands for the observed off that on_lo below needs.
    carry_max = max(_READY_CARRY_MIN_S, 3 * _parked_poll_seconds())
    merged, zero, unknown, parked = [], False, False, False
    for e, rd, gear in samples:
        if rd != 1:
            zero, unknown = zero or rd == 0, unknown or rd is None
            parked = parked or (rd is None and gear == "P")
            continue
        if merged and _one_power_on(e - merged[-1][1], zero, unknown, parked, carry_max):
            merged[-1][1] = e
        else:
            merged.append([e, e])
        zero, unknown, parked = False, False, False
    # The session = the run that brackets the trip (small slack: the gear-P trip-end lags ready-off
    # by ~1 min, and ready-on can sit a poll after T0).
    at = next((i for i, (s, e) in enumerate(merged)
               if s - _READY_MATCH_SLACK_S <= t0 and t1 <= e + _READY_MATCH_SLACK_S), None)
    if at is None:                           # fallback: any run overlapping the trip
        at = next((i for i, (s, e) in enumerate(merged) if not (e < t0 or s > t1)), None)
    if at is None:
        return None
    on, off = merged[at]
    # on_lo = last OBSERVED ready=0 before the run = lower bracket of the real Ready-on. The true
    # power-on (= getEC anchor) sits between on_lo and `on` (≤ one poll interval), so on_lo is
    # provably ≤ the anchor → the safe getEC begin (see trip_ec_window). Only a zero after the run
    # before this one counts: the car was on in that run, so an older zero brackets nothing here.
    # None when no such zero was observed (caller then uses its fallback).
    since = merged[at - 1][1] if at else float("-inf")
    on_lo = max((ts for ts, rd, _ in samples if since < ts < on and rd == 0), default=None)
    # Count finalized, non-merged trips whose span falls inside the session — the DRIVES. A row of
    # no distance is not one: the Leapmotor history import writes a trip per cloud record, including
    # the 0 km ones it keeps for a manoeuvre, with no positions and no SoC. Counting those made the
    # conversion refuse a session the user then could not fix — merging the two real halves leaves
    # the 0 km row outside the group, so the guard refused again (9 of Silvio's 74 shared sessions).
    olo = datetime.fromtimestamp(on - _READY_MATCH_SLACK_S, timezone.utc).isoformat()
    ohi = datetime.fromtimestamp(off + _READY_MATCH_SLACK_S, timezone.utc).isoformat()
    trs = db.execute(
        "SELECT id, started_at, ended_at FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND merged_into_id IS NULL AND COALESCE(distance_km, 0) > 0 "
        "AND ended_at IS NOT NULL AND ended_at >= ? AND started_at <= ? ORDER BY started_at",
        (_current_vehicle_id(), olo, ohi)).fetchall()
    ids = []
    for tr in trs:
        ts0, ts1 = _trip_epoch(tr["started_at"]), _trip_epoch(tr["ended_at"])
        if ts0 and ts1 and ts0 >= on - _READY_MATCH_SLACK_S and ts1 <= off + _READY_MATCH_SLACK_S:
            ids.append(tr["id"])
    return {"on": int(on), "off": int(off),
            "on_lo": int(on_lo) if on_lo is not None else None,
            "n_trips": len(ids), "trip_ids": ids}


def get_trips_needing_ec(cutoff_iso: str, limit: int = 5, min_age_s: int = 600,
                         giveup_age_s: int = 6 * 3600) -> list[dict]:
    """Finalized, non-merged trips started on/after `cutoff_iso` whose cloud EC isn't STABLE yet,
    within the re-fetchable window: ended between `giveup_age_s` and `min_age_s` ago. The cloud
    aggregates a fresh trip's EC with a lag and writes it incrementally, so we keep re-reading
    (store_trip_ec overwrites with the latest) until two equal reads lock it (ec_stable=1) or it
    ages out. Returns ec_kwh too so the sweep can compare to the previous read. Skips zero-distance."""
    now = datetime.now(timezone.utc)
    not_after = (now - timedelta(seconds=min_age_s)).isoformat()      # ended_at <= this (old enough)
    not_before = (now - timedelta(seconds=giveup_age_s)).isoformat()  # ended_at >= this (not too old)
    db = _conn_rw()
    rows = db.execute(
        """SELECT id, started_at, ended_at, distance_km, ec_kwh,
                  efficiency_kwh_100km, efficiency_soc, start_soc, end_soc FROM trips
           WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id IS NULL AND ended_at IS NOT NULL
             AND started_at >= ? AND ended_at <= ? AND ended_at >= ?
             AND COALESCE(ec_stable, 0) = 0 AND COALESCE(ec_tried, 0) < 80 AND distance_km > 0
             AND COALESCE(reconstructed, 0) = 0
           ORDER BY started_at DESC LIMIT ?""",
        (_current_vehicle_id(), cutoff_iso, not_after, not_before, int(limit))).fetchall()
    return [dict(r) for r in rows]


def store_trip_ec(trip_id: int, ec: Optional[dict], distance_km, apply_energy: bool,
                  stable: bool = False) -> None:
    """Record an EC enrichment attempt. Always bumps ec_tried. With data: store the split + total
    (overwriting any earlier partial read), back up the SoC efficiency once, and (if apply_energy)
    override efficiency_kwh_100km with the EC-derived value. `stable=True` locks the trip
    (ec_stable=1) so the sweep stops re-fetching it."""
    db = _conn_rw()
    if not ec:
        db.execute("UPDATE trips SET ec_tried = COALESCE(ec_tried, 0) + 1 WHERE id=?", (trip_id,))
        db.commit()
        return
    drv, ac, oth, tot = ec.get("driving_kwh"), ec.get("ac_kwh"), ec.get("other_kwh"), ec.get("total_kwh")
    db.execute(
        """UPDATE trips SET ec_tried = COALESCE(ec_tried, 0) + 1,
               ec_kwh=?, ec_driving=?, ec_ac=?, ec_other=?, ec_stable=?
           WHERE id=?""",
        (tot, drv, ac, oth, 1 if stable else 0, trip_id))
    # Override the trip's energy/efficiency only once the EC is STABLE — a fresh trip's cloud value
    # is written incrementally, so applying an early partial read would show a wrong figure. Back up
    # the SoC efficiency at the same moment so the override stays exactly reversible.
    if apply_energy and stable and tot is not None and distance_km and distance_km > 0:
        # REEV: never let getEC (electric energy spread over the FULL distance) become the trip's
        # efficiency when the range-extender ran — that's exactly the diluted ~0.5 figure we suppress
        # (beta #10). The AND-NOT self-gates to REEV engine-on trips; BEV/pure-EV trips override as before.
        db.execute(
            """UPDATE trips SET efficiency_soc = COALESCE(efficiency_soc, efficiency_kwh_100km),
                   efficiency_kwh_100km=? WHERE id=?
               AND NOT (fuel_start_pct IS NOT NULL AND fuel_end_pct IS NOT NULL
                        AND fuel_start_pct - fuel_end_pct > ?)""",
            (round(tot / distance_km * 100, 1), trip_id, _REEV_FUEL_MIN_DROP))
    db.commit()


def apply_ec_trip_energy() -> int:
    """Flag ON: make EC the energy for every trip that has EC data (backing up SoC first)."""
    db = _conn_rw()
    cur = db.execute(
        """UPDATE trips SET efficiency_soc = COALESCE(efficiency_soc, efficiency_kwh_100km),
               efficiency_kwh_100km = ROUND(ec_kwh / distance_km * 100, 1)
           WHERE ec_kwh IS NOT NULL AND ec_stable = 1 AND distance_km > 0
             AND NOT (fuel_start_pct IS NOT NULL AND fuel_end_pct IS NOT NULL
                      AND fuel_start_pct - fuel_end_pct > ?)""", (_REEV_FUEL_MIN_DROP,))
    db.commit()
    return cur.rowcount


def revert_ec_trip_energy() -> int:
    """Flag OFF: restore the original SoC efficiency for every overridden trip."""
    db = _conn_rw()
    cur = db.execute(
        "UPDATE trips SET efficiency_kwh_100km = efficiency_soc WHERE efficiency_soc IS NOT NULL")
    db.commit()
    return cur.rowcount


def revert_trip_ec(trip_id: int) -> bool:
    """Undo ONE trip's getEC conversion ('Revert to estimate' button): restore the SoC efficiency
    backed up at apply time, drop the EC split, and clear the lock so the trip shows the estimate
    again (and the Convert button comes back). ec_tried is parked at the sweep's give-up threshold
    (see get_trips_needing_ec: `ec_tried < 80`) so the background sweep won't silently re-convert a
    trip the user explicitly reverted — a manual Convert still works (convert_trip ignores ec_tried).
    Only touches trips that were actually converted (efficiency_soc set). Returns True if reverted."""
    db = _conn_rw()
    cur = db.execute(
        """UPDATE trips
              SET efficiency_kwh_100km = COALESCE(efficiency_soc, efficiency_kwh_100km),
                  ec_kwh = NULL, ec_driving = NULL, ec_ac = NULL, ec_other = NULL,
                  ec_stable = 0, ec_tried = 80
            WHERE id = ? AND efficiency_soc IS NOT NULL""",
        (trip_id,))
    db.commit()
    return cur.rowcount > 0


def delete_charge(charge_id: int) -> bool:
    """Permanently remove a charge session, with every piece merged into it, as delete_trip does. Returns
    True if one was deleted. Day/month/lifetime charge totals recompute from the DB automatically. The
    shared per-poll positions log is untouched."""
    db = _conn_rw()
    pieces = " OR merged_into_id=:id" if _charges_have_merge(db) else ""
    cur = db.execute(f"DELETE FROM charges WHERE id=:id{pieces}", {"id": charge_id})
    db.commit()
    return cur.rowcount > 0


def repair_charge_pieces_left_behind() -> int:
    """Make a charge of its own of every piece whose first row is gone; returns how many. Up to 5.15.0
    deleting a merged charge deleted that row alone (#558, @mrskizzex): the others were on no page, so
    nothing could delete them, while the cost per 100 km and the energy in the battery counted them."""
    db = _conn_rw()
    if not _charges_have_merge(db):
        return 0
    cur = db.execute("UPDATE charges SET merged_into_id=NULL WHERE merged_into_id IS NOT NULL "
                     "AND merged_into_id NOT IN (SELECT id FROM charges)")
    db.commit()
    return cur.rowcount


# ── Command responsiveness log (car↔cloud reachability proxy) ────────────────
# A remote command is the ONLY moment Mate talks to the car in real time — polls just read
# the cloud's CACHED state, so they succeed even when the car has weak coverage. Logging each
# command's outcome therefore measures how responsive the car itself is (a proxy for the
# cellular coverage where it's parked) — which is exactly what a "cloud OK but car didn't
# confirm" timeout is telling us. This is why one user can see timeouts while everyone else is fine.
def _ensure_command_log(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS command_log ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, "
        "action TEXT, outcome TEXT NOT NULL, latency_ms INTEGER, vin TEXT)")
    # The car was never recorded at all, so with two of them one badge answered for both: the
    # timeouts of the car in the garage pulled down the score of the one parked outside, and the
    # figure stayed plausible.
    cols = {r[1] for r in db.execute("PRAGMA table_info(command_log)").fetchall()}
    if "vin" not in cols:
        db.execute("ALTER TABLE command_log ADD COLUMN vin TEXT")
    _recover_anonymous_commands(db)


_COMMAND_LOG_BACKFILL_KEY = "command_log_vin_backfilled"


def _recover_anonymous_commands(db: sqlite3.Connection) -> None:
    """Give the pre-v3.13.0 commands back to the car they were sent to — once, if it is knowable.

    Adding the vin column left every earlier row without a car, and the badge counts only rows that
    carry one: a working install lost up to 90 days of history in a single upgrade and printed a
    dash until three fresh commands rebuilt it.

    It reads the STATE, not the moment the column appeared. Hanging the recovery off that ALTER
    would only ever reach installs still on 3.12.0 — the ones that already took 3.13.0 have the
    column since that upgrade, and their dash would never lift.

    The count of cars decides. With ONE car there is nothing to guess: every command ever sent went
    to it. With two or more the rows belong to nobody and stay NULL — attributing them to the oldest
    car, or the selected one, or any car at all, would judge one car's coverage on another's diary,
    which is the defect v3.13.0 just closed. With none registered yet nothing is decided: the
    question is asked again next time rather than answered at random."""
    try:
        done = db.execute("SELECT value FROM settings WHERE key = ?",
                          (_COMMAND_LOG_BACKFILL_KEY,)).fetchone()
        if done and done[0] == "1":
            return
        cars = db.execute("SELECT vin FROM vehicles WHERE vin IS NOT NULL AND vin != ''").fetchall()
    except sqlite3.Error:
        return          # minimal schema, no settings/vehicles: skip the recovery, never raise
    if not cars:
        return
    if len(cars) == 1:
        db.execute("UPDATE command_log SET vin = ? WHERE vin IS NULL", (cars[0][0],))
    # `_conn_rw()` hands out a fresh connection every call and nobody closes it, so an uncommitted
    # write dies with it: without this the badge was right exactly once — the same connection could
    # see its own pending write — and every later page load found the work undone.
    db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, '1')",
               (_COMMAND_LOG_BACKFILL_KEY,))
    db.commit()


def log_command(action: str, outcome: str, latency_ms: Optional[int] = None,
                vin: str = "") -> Optional[int]:
    """Record one remote-command outcome (confirmed|timeout_car|cloud_unreachable|rejected) FOR ONE
    CAR. Best-effort: never raises into the command path. Keeps ~90 days. Returns the row's id, so
    a command the cloud only accepted can be settled later by the car's own state (D#511), or None.

    An empty vin writes an anonymous row rather than refusing: the command must never fail because
    of its own diary. Anonymous rows are then left out of the badge — see command_responsiveness."""
    try:
        db = _conn_rw()
        _ensure_command_log(db)
        row = db.execute(
            "INSERT INTO command_log (ts, action, outcome, latency_ms, vin) VALUES (?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(), action, outcome, latency_ms,
             (vin or "").strip() or None)).lastrowid
        db.execute("DELETE FROM command_log WHERE ts < ?",
                   ((datetime.now(timezone.utc) - timedelta(days=90)).isoformat(),))
        db.commit()
        return row
    except Exception:
        return None


def settle_command(row_id: Optional[int], outcome: str, latency_ms: Optional[int]) -> None:
    """Settle a command the cloud only accepted with what the car's own state then showed (D#511):
    `car_state_confirmed` after `latency_ms`, or `car_state_not_seen` within the wait. Only a row
    still `accepted_unconfirmed` changes: the car's own answer is never overwritten. Best-effort.
    The badge counts only confirmed/timeout_car, so a settled row stays out of it, as before."""
    if row_id is None:
        return
    try:
        db = _conn_rw()
        _ensure_command_log(db)
        db.execute("UPDATE command_log SET outcome = ?, latency_ms = ? "
                   "WHERE id = ? AND outcome = 'accepted_unconfirmed'", (outcome, latency_ms, row_id))
        db.commit()
    except Exception:
        pass


def command_outcome_text(outcome: Optional[str], latency_ms: Optional[int], t) -> str:
    """A command's outcome as the Events page says it; a settled row says after how many seconds the
    car's state showed the change. An outcome the locale does not name is shown as it is."""
    text = t(f"events_outcome_{outcome}")
    if text.startswith("events_outcome_"):
        return outcome or ""
    if outcome == "car_state_confirmed":
        return text.format(s=int((latency_ms or 0) / 1000))
    return text


def command_responsiveness(last_n: int = 24, min_samples: int = 3) -> dict:
    """How reliably the car answers commands — a proxy for its cellular coverage. Window is by
    COUNT (the LAST `last_n` commands), NOT by time: it stays visible between command sessions
    and recovers to green within ~last_n good commands (old timeouts scroll out). Only
    'confirmed' vs 'timeout_car' count (a cloud/network or auth failure isn't the car's fault).
    ALWAYS returns a dict so the badge stays visible — state='unknown' until min_samples commands."""
    rows = []
    try:
        db = _conn_rw()
        _ensure_command_log(db)
        # Only THIS car's commands, and only the rows that carry a car: an anonymous row (written
        # before the column existed, or by a path with no VIN) belongs to nobody, and counting it
        # would judge one car on another's coverage.
        rows = db.execute(
            "SELECT outcome, latency_ms FROM command_log "
            "WHERE outcome IN ('confirmed','timeout_car') AND vin IS NOT NULL "
            "AND lower(vin) = lower(?) ORDER BY id DESC LIMIT ?",
            (_selected_vin(), last_n)).fetchall()
    except Exception:
        rows = []
    total = len(rows)
    if total < min_samples:
        return {"state": "unknown", "confirmed": 0, "timeouts": 0, "total": total,
                "rate": None, "last_n": last_n, "avg_latency_ms": None}
    confirmed = sum(1 for r in rows if r["outcome"] == "confirmed")
    lat = [r["latency_ms"] for r in rows
           if r["outcome"] == "confirmed" and r["latency_ms"] is not None]
    rate = confirmed / total
    state = ("responsive" if rate >= 0.8 else
             "intermittent" if rate >= 0.4 else "unresponsive")
    return {"state": state, "confirmed": confirmed, "timeouts": total - confirmed,
            "total": total, "rate": round(rate, 2), "last_n": last_n,
            "avg_latency_ms": int(sum(lat) / len(lat)) if lat else None}


# ── Manual trip merge (reversible) ──────────────────────────────────────────────
# A merged trip is a parent + child trips (merged_into_id = parent.id), joined by the user when
# a journey was split by a SHORT, NON-charging stop. Nothing is deleted or overwritten — the group
# stats are computed on the fly, so "unmerge" restores the originals exactly.
TRIP_MERGE_GAP_DEFAULT = 5    # minutes — a stop under this is plausibly ONE continuous drive split by
                              # a brief pause (lights/gate/quick drop-off). A 15-30 min stop is a real
                              # destination = two separate trips → never auto-suggested for merge. The
                              # merge UI slider still opens up to TRIP_MERGE_GAP_MAX for manual merges.
TRIP_MERGE_GAP_MIN = 5
TRIP_MERGE_GAP_MAX = 90


def _gap_minutes(end_iso, start_iso):
    """Minutes from end_iso to start_iso (raw stored UTC ISO). None if unparseable."""
    try:
        return (datetime.fromisoformat(start_iso) - datetime.fromisoformat(end_iso)).total_seconds() / 60.0
    except (TypeError, ValueError):
        return None


def _whole_minutes(parts, total: int) -> list:
    """`parts` (minutes) as whole minutes adding up to `total`, the printed duration they split: scaled
    onto it, floored, and the minutes left over given to the parts that lost the most in the flooring.

    Parts that are all zero carry no split to scale; they share the duration equally rather than
    taking a minute each and leaving the rest of it unaccounted for."""
    weight = sum(parts)
    exact = ([p * total / weight for p in parts] if weight and parts
             else [total / len(parts)] * len(parts) if parts else [])
    whole = [math.floor(e) for e in exact]
    for i in sorted(range(len(exact)), key=lambda i: whole[i] - exact[i])[:total - sum(whole)]:
        whole[i] += 1
    return whole


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


_FROZEN_MIN_SPEED_KMH = 8.0   # below this a real stop (red light / traffic) legitimately repeats
                              # identical soc/position — never flag it, only above-floor "cruising"
_FROZEN_POS_EPS_KM = 0.03     # ~30m — GPS-precision-level "hasn't moved", well under what even a
                              # slow-cruising car covers over one real polling interval
_FROZEN_SOC_EPS = 0.1         # % — SoC ticks are quantized; under this counts as "unchanged"
_FROZEN_SPEED_EPS_KMH = 0.5
_FROZEN_MIN_RUN_S = 60        # shorter runs are more likely 1-2 coincidental polls than a genuine
                              # stuck cloud cache — restore them rather than risk dropping real data


def _telemetry_frozen(prev: dict, cur: dict) -> bool:
    """True when `cur` repeats `prev`'s speed, SoC AND position while claiming a real driving speed —
    physically impossible for a moving car, and the substance-level twin of the write-time stale-frame
    guard (poller/recorder.py #128): that guard catches an identical RAW cloud timestamp, but if the
    cloud re-serves a cached snapshot wrapped in a FRESH timestamp each poll, the payload underneath —
    speed, SoC, GPS — stays frozen while the timestamp moves, and #128's identity check misses it."""
    if cur.get("speed_kmh") is None or prev.get("speed_kmh") is None:
        return False
    if (cur["speed_kmh"] or 0) < _FROZEN_MIN_SPEED_KMH:
        return False
    if abs(cur["speed_kmh"] - prev["speed_kmh"]) >= _FROZEN_SPEED_EPS_KMH:
        return False
    if cur.get("soc") is None or prev.get("soc") is None or abs(cur["soc"] - prev["soc"]) >= _FROZEN_SOC_EPS:
        return False
    if cur.get("latitude") is None or prev.get("latitude") is None:
        return False
    return _haversine_km(prev["latitude"], prev["longitude"], cur["latitude"], cur["longitude"]) < _FROZEN_POS_EPS_KM


def _filter_frozen_telemetry(positions: list[dict]) -> list[dict]:
    """Drop a run of trip_positions samples where the cloud kept re-serving a CACHED vehicle snapshot —
    speed/SoC/GPS frozen — while its own wrapper timestamp still advanced each poll (see
    _telemetry_frozen). Every sample here is DRIVING by construction (trip_positions only records
    driving polls), so a run this way above walking pace is never legitimate. Runs AFTER the fact, so
    it also cleans up trips already recorded with a live cloud hiccup. Keeps the point right before
    the freeze as the last-known-good anchor and the resume point after it; the resulting recorded_at
    gap is exactly what the trip-profile chart already renders as a break. A run shorter than
    _FROZEN_MIN_RUN_S is left alone: too brief to trust over the risk of discarding real data."""
    n = len(positions)
    if n < 3:
        return positions
    dup = [False] * n
    for i in range(1, n):
        dup[i] = _telemetry_frozen(positions[i - 1], positions[i])
    drop = [False] * n
    i = 1
    while i < n:
        if not dup[i]:
            i += 1
            continue
        j = i
        while j < n and dup[j]:
            j += 1
        span = _gap_minutes(positions[i - 1].get("recorded_at"), positions[j - 1].get("recorded_at"))
        if span is None or span * 60 >= _FROZEN_MIN_RUN_S:
            for k in range(i, j):
                drop[k] = True
        i = j
    return [p for p, d in zip(positions, drop) if not d]


def _trip_points(db, seg_ids: list) -> list[dict]:
    """The readings a trip is drawn from: every piece of its group in time order, the stretches the
    cloud served frozen left out (_filter_frozen_telemetry)."""
    ph = ",".join("?" * len(seg_ids))
    rows = db.execute(
        "SELECT recorded_at, latitude, longitude, speed_kmh, soc, elevation_m, power_kw, battery_temp_c, "
        "range_km, outside_temp_c, trip_id FROM trip_positions "
        f"WHERE trip_id IN ({ph}) ORDER BY recorded_at, id", seg_ids).fetchall()
    return _filter_frozen_telemetry([dict(r) for r in rows])


def _interpolate_elevation(positions: list[dict]) -> list[dict]:
    """Fill elevation_m gaps BETWEEN two known samples by linear interpolation over elapsed time.
    Legitimate because altitude changes physically continuously (unlike SoC/speed, which can have
    genuine jumps) — the same technique route-elevation profiles use to draw a smooth line from sparse
    samples. A leading/trailing gap (no known value on ONE side) is left None — never extrapolated
    beyond what was actually measured. Mutates and returns `positions`."""
    known = [i for i, p in enumerate(positions) if p.get("elevation_m") is not None]
    if len(known) < 2:
        return positions
    epochs = [_trip_epoch(p.get("recorded_at")) for p in positions]
    for a, b in zip(known, known[1:]):
        ea, eb = epochs[a], epochs[b]
        if ea is None or eb is None or eb <= ea:
            continue
        va, vb = positions[a]["elevation_m"], positions[b]["elevation_m"]
        for i in range(a + 1, b):
            if epochs[i] is None:
                continue
            frac = (epochs[i] - ea) / (eb - ea)
            positions[i]["elevation_m"] = va + (vb - va) * frac
    return positions


def _children_by_parent(db, parents=None) -> dict:
    """Merged child trips grouped by parent id: of every group when `parents` is None, else of those
    parents only (an empty list reads nothing). A group keeps all its segments, whatever their dates."""
    if parents is None:
        batches = [None]
    else:
        ids = sorted({p["id"] for p in parents})
        # 500 stays under the 999 variables older SQLite builds allow in one statement.
        batches = [ids[i:i + 500] for i in range(0, len(ids), 500)]
    out: dict = {}
    for batch in batches:
        cond = "IS NOT NULL" if batch is None else f"IN ({','.join('?' * len(batch))})"
        for r in db.execute(f"SELECT * FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id {cond}",
                            [_current_vehicle_id(), *(batch or [])]):
            out.setdefault(r["merged_into_id"], []).append(dict(r))
    return out


def _charges_have_merge(db) -> bool:
    """Whether the charges table carries the merge column yet.

    Same rule as _charges_have_gross, and the same reason: the migration lives in the POLLER, the
    web serves the same file and never alters it, so between an update and the poller's next start
    the column is simply absent — and a query naming it is a 500 on the Charges page, not a missing
    figure. Asked per call, never cached: the poller can add it while the web is running."""
    try:
        return any(r[1] == "merged_into_id" for r in db.execute("PRAGMA table_info(charges)"))
    except sqlite3.Error:
        return False


def _charge_children_by_parent(db) -> dict:
    """All merged child charges grouped by parent id (one query). Twin of _children_by_parent.
    Empty on a database the poller has not migrated yet — nothing is merged there by definition."""
    if not _charges_have_merge(db):
        return {}
    out: dict = {}
    for r in db.execute("SELECT * FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
                        "AND merged_into_id IS NOT NULL", (_current_vehicle_id(),)).fetchall():
        out.setdefault(r["merged_into_id"], []).append(dict(r))
    return out


def _merged_into_column(db) -> str:
    """`merged_into_id` for a SELECT, or a NULL in its place on a database not migrated yet."""
    return "merged_into_id" if _charges_have_merge(db) else "NULL AS merged_into_id"


def _charges_as_shown(rows) -> list:
    """Stored charge rows folded into the charges the Charges page shows: each merged group's
    pieces together, every other row on its own. Needs `id` and `merged_into_id` on each row."""
    groups: dict = {}
    for r in rows:
        groups.setdefault(r["merged_into_id"] or r["id"], []).append(r)
    return list(groups.values())


def charge_is_dc(c: dict) -> bool:
    """Whether a charge, or a merged session, reads as DC, by the poller's rule: the charge card's tag
    and the AC/DC totals."""
    return charge_kind.is_dc(c.get("charge_type"), c.get("max_power_kw"), charge_kind.DC_MIN_KW_DEFAULT)


def open_charge_is_dc(peak_kw) -> bool:
    """Whether an open charge will be typed DC when it ends: its peak so far against the poller's
    threshold. Until then its row holds the schema's default type, not a recorded one."""
    return charge_kind.is_dc(None, peak_kw, charge_kind.dc_min_kw(get_setting("charge_dc_min_kw", "11")))


def _charge_group_stats(parent: dict, children: list) -> dict:
    """Parent dict enriched with the combined figures of [parent + children] — one plug-in the car
    reported as several rows, read back as the single session it was.

    Pure display math: the stored rows are never touched, which is what makes the merge reversible.
    The merge guards promise no other charge and no driving inside the gaps, so the group's SoC span
    is the real one — that is the figure the state-of-health divides by, and the reason a split
    charge lies to it (partial energy over partial ΔSoC).

    ⚠️ `duration_min` is END MINUS START, so the pause inside the group counts. That is the OPPOSITE
    of _trip_group_stats, which SUMS its segments — and deliberately so: a merged trip's duration is
    time spent driving, while a charge's is the window the user sees on the page ("18:00 → 18:38").
    It does inflate the average duration on the Charges page, which already mixes reconstructed
    sessions into that same average; this rides on that open defect rather than adding a second one
    in silence.

    ⚠️ Nothing is rounded here. Summing three pieces and rounding would invent a precision the
    figures do not have, and Mate shows measured values at full precision.
    """
    d = dict(parent)
    d["merged_count"] = 1 + len(children)
    d["is_merged"] = bool(children)
    if not children:
        return d
    pieces = sorted([parent, *children], key=lambda c: c.get("started_at") or "")
    first, last = pieces[0], pieces[-1]
    d["started_at"], d["start_soc"] = first.get("started_at"), first.get("start_soc")
    d["ended_at"], d["end_soc"] = last.get("ended_at"), last.get("end_soc")
    # A figure NOBODY reported stays missing: gross_kwh is typed by the owner, and summing None as 0
    # would turn "never entered" into a perfectly credible zero. → [[signal-absent-is-not-signal-zero]]
    for f in ("energy_added_kwh", "cost", "ac_energy_kwh", "wb_stuck_kwh"):
        vals = [c[f] for c in pieces if c.get(f) is not None]
        d[f] = sum(vals) if vals else None
    # The typed figures IN EFFECT, not every figure a piece ever carried: one typed on the merged
    # card covers the pieces, and a figure a piece was typed before that stays on its row (never
    # rewritten, so an unmerge gives it back) without counting — see `_gross_figures`.
    figures = _gross_figures(pieces)[0]
    d["gross_kwh"] = sum(f["gross_kwh"] for f in figures.values()) if figures else None
    peaks = [c["max_power_kw"] for c in pieces if c.get("max_power_kw") is not None]
    d["max_power_kw"] = max(peaks) if peaks else None
    # The type follows the piece that carried the most energy: a DC stop inside an AC night must not
    # make the group read as AC, nor the other way round.
    d["charge_type"] = max(pieces, key=lambda c: c.get("energy_added_kwh") or 0).get("charge_type")
    d["duration_min"] = _minutes_between(d["started_at"], d["ended_at"])
    d["child_ids"] = [c["id"] for c in children]
    # The pieces themselves, for `_billed_kwh`: the sums above lose which piece the meter measured,
    # and the billed figure of a group is decided piece by piece. Private, and a list, so the CSV
    # export drops it like `child_ids`.
    d["_pieces"] = pieces
    return d


def whole_charge(charge: dict) -> dict:
    """`charge`, the stored row an edit has just written, as the page draws it: with the pieces joined to it.
    The writers answer with that one row; a card redrawn from it showed the first piece's cost and energy."""
    db = _get()
    if not charge or not _charges_have_merge(db):
        return charge
    return _charge_group_stats(charge, [dict(r) for r in db.execute(
        "SELECT * FROM charges WHERE merged_into_id=?", (charge["id"],)).fetchall()])


def _segment_ids(db, trip_id: int) -> list:
    """Every trip id in the merge-group containing trip_id (parent + children); [trip_id] if none."""
    row = db.execute("SELECT id, merged_into_id FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                     (trip_id, _current_vehicle_id())).fetchone()
    if not row:
        return [trip_id]
    parent = row["merged_into_id"] or row["id"]
    return [parent] + [r["id"] for r in
            db.execute("SELECT id FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id=?",
                       (_current_vehicle_id(), parent)).fetchall()]


def trip_group(trip_id: int):
    """The drive `trip_id` belongs to, as getEC has to see it: a merged group as one trip (the parent's
    row with the combined span, distance and SoC) with every segment's id; a plain trip as itself.
    A merge of close trips is one cloud driving session. None when the trip is gone, or belongs to a
    car other than the selected one; a merge never crosses cars, so the parent is not asked again."""
    db = _get()
    row = db.execute("SELECT * FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                     (trip_id, _current_vehicle_id())).fetchone()
    if not row:
        return None
    t = dict(row)
    if t.get("merged_into_id"):
        parent = db.execute("SELECT * FROM trips WHERE id=?", (t["merged_into_id"],)).fetchone()
        if parent:
            t = dict(parent)
    children = _children_by_parent(db, [t]).get(t["id"], [])
    grp = _trip_group_stats(t, children) if children else t
    return grp, {t["id"]} | {c["id"] for c in children}


def _trip_group_stats(parent: dict, children: list) -> dict:
    """Parent dict enriched with the combined stats of [parent + children] (earliest start →
    latest end). Pure display math — stored rows are untouched. The merge guard guarantees no
    charge in any gap, so the SoC delta (energy/efficiency) stays valid."""
    d = dict(parent)
    d["merged_count"] = 1
    d["is_merged"] = False
    d["additional_segment_notes"] = []
    if not children:
        return d
    segs = sorted([parent, *children], key=lambda t: t.get("started_at") or "")
    d["additional_segment_notes"] = [
        {
            "id": segment["id"],
            "started_at": segment.get("started_at"),
            "ended_at": segment.get("ended_at"),
            "note": segment.get("note"),
        }
        for segment in segs[1:]
        if (segment.get("note") or "").strip()
    ]
    first, last = segs[0], segs[-1]
    d["started_at"], d["start_soc"] = first.get("started_at"), first.get("start_soc")
    d["start_odometer_km"] = first.get("start_odometer_km")
    d["start_lat"], d["start_lon"] = first.get("start_lat"), first.get("start_lon")
    d["ended_at"], d["end_soc"] = last.get("ended_at"), last.get("end_soc")
    d["end_odometer_km"] = last.get("end_odometer_km")
    d["end_lat"], d["end_lon"] = last.get("end_lat"), last.get("end_lon")
    so, eo = first.get("start_odometer_km"), last.get("end_odometer_km")
    if so is not None and eo is not None and eo >= so and so > 0:
        d["distance_km"] = round(eo - so, 2)
    else:
        d["distance_km"] = round(sum((s.get("distance_km") or 0) for s in segs), 2)
    d["duration_min"] = round(sum((s.get("duration_min") or 0) for s in segs), 1)   # DRIVING only
    d["regen_kwh"] = round(sum((s.get("regen_kwh") or 0) for s in segs), 3)
    # Fuel spans the group exactly like SoC does — first segment's start, last segment's end (beta
    # #20, @michapr). It used to be left on the parent row alone, and merge_trips makes the EARLIER
    # trip the parent: merging a short electric hop with the long generator-on drive that followed it
    # took the hop's flat tank as the whole group's, so the litres vanished and the trip's cost fell
    # from 7.53 € to 0.50 € — the petrol simply stopped being counted. Taken from the first and last
    # segment that actually HAS a reading rather than blindly first/last, since a segment can carry
    # none (a BEV, or a trip recorded before the signal was read). A start read in a LATER segment
    # than the end is no pair: it runs time backwards, and a refuel between them reads as petrol burned.
    for _s, _e in (("fuel_start_pct", "fuel_end_pct"), ("fuel_start_l", "fuel_end_l")):
        i = next((k for k, s in enumerate(segs) if s.get(_s) is not None), None)
        j = next((k for k in reversed(range(len(segs))) if segs[k].get(_e) is not None), None)
        backwards = i is not None and j is not None and i > j
        d[_s] = None if i is None or backwards else segs[i][_s]
        d[_e] = None if j is None or backwards else segs[j][_e]
    # Elevation is per-segment like regen_kwh, but None here means "not enriched yet" (not "zero") —
    # summing None-as-0 would show a misleading "+0 m" while some segments still await the Open-Meteo
    # sweep. Only aggregate once EVERY segment has a value; the outside temperature is the mean of the
    # segments that do have one (a merged group can span more than one weather hour).
    if all(s.get("elevation_gain_m") is not None for s in segs):
        d["elevation_gain_m"] = round(sum(s["elevation_gain_m"] for s in segs))
        d["elevation_loss_m"] = round(sum(s["elevation_loss_m"] for s in segs))
    else:
        d["elevation_gain_m"] = None
        d["elevation_loss_m"] = None
    # Temperature is start-point/end-point (not aggregated): the group's start temp is the FIRST
    # segment's start, its end temp the LAST segment's end (segs is sorted by started_at).
    d["outside_temp_start_c"] = first.get("outside_temp_start_c")
    d["outside_temp_end_c"] = last.get("outside_temp_end_c")
    ssoc, esoc, dist = d["start_soc"], d["end_soc"], d.get("distance_km") or 0
    # REEV: if the range-extender ran anywhere in the group (fuel dropped in a segment, or across them
    # by the group's tank — a refuel between segments hides it there), net SoC ≠ traction energy, so a
    # combined electric kWh/100km is meaningless — leave it blank (beta #10); the fuel figure is shown
    # instead. Self-gates to REEV engine-on groups (BEV fuel is NULL).
    def _burned(fs, fe):
        return fs is not None and fe is not None and (fs - fe) > _REEV_FUEL_MIN_DROP
    _reev_engine = (_burned(d["fuel_start_pct"], d["fuel_end_pct"])
                    or any(_burned(s.get("fuel_start_pct"), s.get("fuel_end_pct")) for s in segs))
    if _reev_engine:
        d["efficiency_kwh_100km"] = None
    elif ssoc is not None and esoc is not None and dist > 0:
        energy = max(soc_kwh(ssoc - esoc), 0)
        d["efficiency_kwh_100km"] = round(energy / dist * 100, 1) if energy > 0 else None
    # If the group was converted to the official cloud EC (stored on the parent over the COMBINED
    # distance, e.g. convert-on-merge), prefer it over the SoC estimate so the headline matches the
    # breakdown card. (Skipped for a REEV engine-on group — same reason as above.)
    if not _reev_engine and d.get("ec_stable") and d.get("ec_kwh") is not None and dist > 0:
        d["efficiency_kwh_100km"] = round(d["ec_kwh"] / dist * 100, 1)
    d["merged_count"] = len(segs)
    d["is_merged"] = True
    d["segment_ids"] = [s["id"] for s in segs]
    return d


def get_mergeable_pairs(gap_min: int = TRIP_MERGE_GAP_DEFAULT) -> list:
    """Eligible adjacent top-level trip pairs for the merge UI: B starts within gap_min of A's
    (group) end AND B's start SoC is not higher than A's end SoC (a SoC rise = a charge in the
    gap → never mergeable). Returns [{a_id, b_id, gap_min}]."""
    db = _get()
    kids = _children_by_parent(db)
    tops = [dict(r) for r in db.execute(
        "SELECT * FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id IS NULL "
        "AND ended_at IS NOT NULL "
        "ORDER BY started_at", (_current_vehicle_id(),)).fetchall()]
    groups = [_trip_group_stats(t, kids.get(t["id"], [])) for t in tops]
    pairs = []
    for a, b in zip(groups, groups[1:]):
        gap = _gap_minutes(a.get("ended_at"), b.get("started_at"))
        if gap is None or gap < 0 or gap >= gap_min:
            continue
        if (a.get("end_soc") is not None and b.get("start_soc") is not None
                and b["start_soc"] > a["end_soc"]):
            continue   # SoC rose → charged in the gap
        pairs.append({"a_id": a["id"], "b_id": b["id"], "gap_min": round(gap)})
    return pairs


def get_merge_candidates(gap_min: int = TRIP_MERGE_GAP_DEFAULT, day=None) -> list[dict]:
    """Mergeable pairs (get_mergeable_pairs) hydrated with full trip_row.html-ready data —
    the day drawer's 🔗 view. Previously these surfaced as inline connectors between adjacent
    rows in the full year/month/day accordion, then as one flat all-history list when the
    calendar replaced it; that list carried no date at all, so 22 pairs came back as bare
    clock times and two of them (17:52 and 17:53, weeks apart) sat four rows from each other
    — #204 @riri19. The drawer already prints the date as its heading, so the pairs moved
    back under it.

    `day` (a date) scopes them to ONE calendar day, which is what the drawer asks for; None
    keeps every pair. A pair is anchored to the EARLIER trip's local day, so one straddling
    midnight appears on the day the merged trip would start — the merged trip takes the
    parent's date, so that's the day it will end up on. Measured on 302 real trips: 22 pairs
    at the default gap, 160 at the widest, none straddling midnight — the anchor decides a
    case that so far only exists in theory, but it has to decide it. Most-recent-first."""
    pairs = get_mergeable_pairs(gap_min)
    if not pairs:
        return []
    trips_by_id = {t["id"]: t for t in _localized_trips(get_trips(limit=1_000_000))}
    out = []
    for p in pairs:
        a, b = trips_by_id.get(p["a_id"]), trips_by_id.get(p["b_id"])
        if not (a and b):
            continue
        # `_dt` is the same localized field get_trips_calendar_day buckets on, so the pairs and
        # the list under them can never disagree about which day a trip belongs to — near
        # midnight that's the whole ballgame. (started_at is localized by now too, so slicing it
        # would land on the same day; _dt is just the date itself instead of a string prefix.)
        if day is not None and a["_dt"].date() != day:
            continue
        out.append({"a": a, "b": b, "gap_min": p["gap_min"]})
    out.sort(key=lambda p: p["b"]["started_at"], reverse=True)
    return out


# A plugged-in car at rest reads a few tenths of an amp; anything at or below this is not a charge,
# and taking it for one would warn every install on the 2 A default.
_RESTING_CURRENT_A = 1.0


def charge_detect_min_a() -> float:
    """The charge-detection floor (A) the user set, which the poller applies each cycle."""
    return float(get_setting("charge_detect_min_a", "2.0") or 2.0)


def charge_threshold_too_high() -> "float | None":
    """The highest charging current this car has ever shown, when the charge-detection floor is set
    ABOVE it — i.e. when that setting has switched the detector off. None when it hasn't, or when
    nothing has been measured yet.

    #250 @riri19: his floor sat at 13.5 A and his car charges at home at 12.9–13.4 A. Over two days
    the poller read "charging" in seven frames — the jitter that touched the floor — and his second
    session opened at 93.5% where the first had ended at 80%: 13.5 points, 10.2 kWh by his own
    wallbox counter, with no charge to account for them. A floor that high does not produce "no
    charges", which anyone would notice. It produces HALF a charge.

    Measured on `positions`, not on `charges`: the poller records the current on every poll whatever
    it believes the state to be, so this reading survives exactly the setting that hides the
    charges. Which is the point — a check that used the charges would go quiet at the same moment
    the problem starts."""
    try:
        floor = charge_detect_min_a()
    except (TypeError, ValueError):
        return None
    try:
        row = _get().execute(
            "SELECT MAX(ABS(charge_current_a)) AS peak FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND charge_current_a IS NOT NULL "
            "AND ABS(charge_current_a) > ?",
            (_current_vehicle_id(), _RESTING_CURRENT_A)).fetchone()
    except sqlite3.Error:
        return None
    peak = (row or {})["peak"] if row else None
    if peak is None:
        return None                      # never seen a charge — nothing to compare against
    peak = round(float(peak), 1)
    return peak if floor > peak else None


def get_merge_chains(gap_min: int = TRIP_MERGE_GAP_DEFAULT, day=None) -> list[list[dict]]:
    """The same proposals as get_merge_candidates, but as CHAINS: each trip once, with the
    connector to the next one on it. `[[{"trip": …, "link": {"b_id", "gap_min"} | None}, …], …]`.

    Pairs were what the view drew, and pairs overlap: a trip between two others is the second of
    one and the first of the next, so it was drawn twice. On @riri19's own fortnight (#249) at the
    90-minute stop he had chosen: 23 pairs, **46 cards for 34 trips**, 12 of them repeated — and
    his 14 August became ten cards under a heading reading "6 trips".

    Nothing changes underneath: a merge is still between two adjacent trips, and each connector
    carries exactly its own two ids. Chains keep the pairs' order (most recent first); inside a
    chain the trips run in the order they were driven, which is the order the pair drew them in.
    """
    pairs = get_merge_candidates(gap_min, day=day)
    if not pairs:
        return []
    # `pairs` is most-recent-first; walking it oldest-first makes the chains build forwards, and
    # `next_of` says which trip follows which. A trip can start at most one chain and continue at
    # most one, because the pairs come from adjacent trips in a single ordered pass.
    ordered = list(reversed(pairs))
    next_of = {p["a"]["id"]: p for p in ordered}
    continues = {p["b"]["id"] for p in ordered}
    chains = []
    for p in ordered:
        if p["a"]["id"] in continues:
            continue                                   # not a head — some other pair leads here
        chain, cur = [], p
        while cur is not None:
            chain.append({"trip": cur["a"],
                          "link": {"b_id": cur["b"]["id"], "gap_min": cur["gap_min"]}})
            nxt = next_of.get(cur["b"]["id"])
            if nxt is None:
                chain.append({"trip": cur["b"], "link": None})
            cur = nxt
        chains.append(chain)
    chains.reverse()                                   # back to most-recent-first
    return chains


def merge_trips(parent_id: int, child_id: int, gap_min: int = TRIP_MERGE_GAP_DEFAULT) -> dict:
    """Merge child into parent (the earlier of the two becomes the parent). Re-validates the
    eligibility server-side. Reversible: only sets merged_into_id, nothing is overwritten."""
    db = _conn_rw()
    a = db.execute("SELECT * FROM trips WHERE id=? AND merged_into_id IS NULL", (parent_id,)).fetchone()
    b = db.execute("SELECT * FROM trips WHERE id=? AND merged_into_id IS NULL", (child_id,)).fetchone()
    if not a or not b:
        return {"ok": False, "error": "not_found_or_already_merged"}
    # Two ids, and nothing checked they were the same CAR (#186): merging one car's drive into the
    # other's puts kilometres and energy inside a trip that never made them — and a merge writes
    # only the marker, so it looks perfectly tidy. → [[merged-trip-child-keeps-its-own-data]]
    if a["vehicle_id"] != b["vehicle_id"]:
        return {"ok": False, "error": "different_car"}
    a, b = dict(a), dict(b)
    if (a.get("started_at") or "") > (b.get("started_at") or ""):
        a, b = b, a                                   # parent = earlier trip
    kids = _children_by_parent(db, [a, b])
    a_grp = _trip_group_stats(a, kids.get(a["id"], []))
    gap = _gap_minutes(a_grp.get("ended_at"), b.get("started_at"))
    if gap is None or gap < 0:
        return {"ok": False, "error": "gap_too_large"}
    if gap >= gap_min:
        # Normally a stop ≥ gap_min is a separate trip. EXCEPTION: if the two trips share ONE power-on
        # (Ready) session — the car was never switched off between them — the cloud bundles them into
        # one driving session anyway, so allow the merge at ANY gap (the only way to get the official
        # combined figure). Detected from the real positions.ready log.
        sess = ready_session(a_grp)
        if not (sess and b["id"] in sess.get("trip_ids", [])):
            return {"ok": False, "error": "gap_too_large"}
    if (a_grp.get("end_soc") is not None and b.get("start_soc") is not None
            and b["start_soc"] > a_grp["end_soc"]):
        return {"ok": False, "error": "soc_rose_charge_in_gap"}
    # absorb B and any of B's own children into A (flatten the chain so all point to A)
    db.execute("UPDATE trips SET merged_into_id=? WHERE id=? OR merged_into_id=?",
               (a["id"], b["id"], b["id"]))
    db.commit()
    return {"ok": True, "parent_id": a["id"]}


def unmerge_trip(parent_id: int) -> dict:
    """Split a merged group back into its original trips — clears merged_into_id on every child.
    All rows were untouched, so they reappear exactly as before."""
    db = _conn_rw()
    cur = db.execute("UPDATE trips SET merged_into_id=NULL WHERE merged_into_id=?", (parent_id,))
    # The parent may hold the COMBINED cloud EC (from a convert-on-merge); once split it no longer
    # matches the standalone trip → drop it and restore the SoC efficiency (the user can re-convert
    # the standalone trip). Only touches a parent that actually carries an EC override.
    # Imported cloud energy is original data, not a convert-on-merge override.
    if parent_id not in _cloud_trip_ids(db):
        db.execute(
            "UPDATE trips SET efficiency_kwh_100km=COALESCE(efficiency_soc, efficiency_kwh_100km), "
            "efficiency_soc=NULL, ec_kwh=NULL, ec_driving=NULL, ec_ac=NULL, ec_other=NULL, ec_stable=0 "
            "WHERE id=? AND ec_kwh IS NOT NULL", (parent_id,))
    db.commit()
    return {"ok": True, "restored": cur.rowcount}


# How far apart two rows may sit and still be one plug-in.
#
# Measured on a real 29-pair history rather than picked: the gaps are bimodal. The splits sit at
# 1.0, 1.0, 1.2, 1.5 and 3.0 minutes — four of them inside the one night that came back as six rows
# (#56 to #61) — while genuinely separate charges start at 30 minutes and up. Exactly one pair lands
# between, at 17.6 minutes, and that is the kind of call the person who was there should make.
#
# So 30 covers every split ever measured with room to spare, and it is not what protects anyway:
# the charge-in-the-gap and drove-in-the-gap guards below are. A tighter window would only refuse
# honest merges after a long pause.
CHARGE_MERGE_GAP_DEFAULT = 30
# A real pause leaves the SoC where it was, give or take the tenth of a point the car rounds to.
# A fall bigger than this means the car went somewhere between the two rows.
_CHARGE_MERGE_SOC_TOLERANCE = 2.0


def merge_charges(parent_id: int, child_id: int, gap_min: int = CHARGE_MERGE_GAP_DEFAULT) -> dict:
    """Join two charge rows the car split by declaring the cable gone on a pause.

    Reversible: only merged_into_id is written, so unmerge brings the originals back untouched.
    That is the whole reason this exists instead of a grace window in the poller — a window would
    have to GUESS how long a real pause lasts, and a closed charge is never recomputed, so a wrong
    guess would be silent and permanent. Here the user decides, and can undo.

    Which makes the guards the important part: a merge moves kilowatt-hours and euros into a row
    that did not make them, and leaves everything looking perfectly tidy. Refused when the two rows
    are not the same car, when either is still running or already merged, when they are further
    apart than gap_min, when ANOTHER charge sits between them, or when the car drove in the gap —
    a trip overlapping it, or a SoC that FELL (the mirror of the trips rule, where a SoC that ROSE
    means a charge in the gap).
    """
    db = _conn_rw()
    a = db.execute("SELECT * FROM charges WHERE id=? AND merged_into_id IS NULL "
                   "AND ended_at IS NOT NULL", (parent_id,)).fetchone()
    b = db.execute("SELECT * FROM charges WHERE id=? AND merged_into_id IS NULL "
                   "AND ended_at IS NOT NULL", (child_id,)).fetchone()
    if not a or not b:
        return {"ok": False, "error": "not_found_or_already_merged"}
    if a["vehicle_id"] != b["vehicle_id"]:
        return {"ok": False, "error": "different_car"}
    a, b = dict(a), dict(b)
    if (a.get("started_at") or "") > (b.get("started_at") or ""):
        a, b = b, a                                   # parent = the earlier row
    kids = _charge_children_by_parent(db)
    place_facts = {(r.get('charging_place_id'), r.get('charging_place_rate'))
                   for r in [a, b, *kids.get(a['id'], []), *kids.get(b['id'], [])]}
    if len(place_facts) > 1 and any(pid is not None for pid, _ in place_facts):
        return {"ok": False, "error": "different_charging_place"}
    a_grp = _charge_group_stats(a, kids.get(a["id"], []))
    gap = _gap_minutes(a_grp.get("ended_at"), b.get("started_at"))
    if gap is None or gap < 0 or gap >= gap_min:
        return {"ok": False, "error": "gap_too_large"}
    group_ids = [a["id"], b["id"], *(c["id"] for c in kids.get(a["id"], [])),
                 *(c["id"] for c in kids.get(b["id"], []))]
    holes = ",".join("?" * len(group_ids))
    other = db.execute(
        f"SELECT 1 FROM charges WHERE vehicle_id=? AND ended_at IS NOT NULL "
        f"AND started_at > ? AND started_at < ? AND id NOT IN ({holes}) LIMIT 1",
        (a["vehicle_id"], a_grp["ended_at"], b["started_at"], *group_ids)).fetchone()
    if other:
        return {"ok": False, "error": "charge_in_gap"}
    drove = db.execute(
        "SELECT 1 FROM trips WHERE vehicle_id=? AND started_at <= ? "
        "AND COALESCE(ended_at, started_at) >= ? LIMIT 1",
        (a["vehicle_id"], b["started_at"], a_grp["ended_at"])).fetchone()
    if drove:
        return {"ok": False, "error": "drove_in_gap"}
    if (a_grp.get("end_soc") is not None and b.get("start_soc") is not None
            and b["start_soc"] < a_grp["end_soc"] - _CHARGE_MERGE_SOC_TOLERANCE):
        return {"ok": False, "error": "drove_in_gap"}
    # absorb B and any of B's own children into A, so every piece points at the parent
    db.execute("UPDATE charges SET merged_into_id=? WHERE id=? OR merged_into_id=?",
               (a["id"], b["id"], b["id"]))
    db.commit()
    return {"ok": True, "parent_id": a["id"]}


# How long a pause may last and still be joined without asking (#374, @Andreexylus).
#
# The join itself is the manual one, with every one of its guards; this only decides when nobody
# needs to be asked first. The car declares the cable GONE the instant the current stops — measured
# on a B10 the night of 29→30 July, cable in at 19:30 and out the next morning, untouched in
# between, recorded as SIX charges with pauses of 60, 70, 180 and 60 s. A load-balancing wallbox, a
# solar-surplus charger or a utility pacing the load all look like that from inside the car.
#
# Every pause ever measured here sits inside six minutes: those four, then 61, 61, 91, 91, 182, 256
# and 334 s across the 35 charges in the same database since, and 30 to 60 s on eleven pauses over
# six nights in @Andreexylus's bundle. The next gap up in that history is 40 minutes and gives
# itself away anyway by a SoC that FELL. So six minutes is the worst pause measured, rounded up —
# deliberately NOT the half hour the manual join allows, because that window is where the call
# belongs to the person who was there, and it stays theirs.
#
# Nothing is lost if this is ever wrong: the pieces are joined, never rewritten, and **Split** puts
# them back exactly as the car reported them.
CHARGE_PAUSE_JOIN_GAP = 6
_CHARGE_JOIN_CURSOR = "charges_pause_join_cursor"
_CHARGE_JOIN_BATCH = 200


def join_charges_split_by_a_pause() -> int:
    """Join the rows one plug-in was cut into, without waiting to be asked. Returns rows joined.

    Each charge is examined ONCE, in id order, behind a cursor — the same device the events
    derivation uses. That is what makes this safe to run on every render: a charge the owner later
    splits is never looked at again, so the automatic join can never undo a human decision. On the
    first run the cursor is at 0, so it walks the history once and the nights already in the
    database are put back together too.

    The decision is `merge_charges`, called with a tighter window and nothing else changed: same
    car, both closed, neither already merged, no other charge in the gap, no trip overlapping it,
    the SoC not fallen, the same charging place. A charge still running is left alone until it ends
    — the cursor stops before it rather than stepping over it.

    A render with nothing to do pays a settings read and one indexed SELECT on the read connection
    and stops there; only a round that actually has charges to look at reaches `merge_charges`,
    which opens the write connection itself."""
    try:
        db = _get()                       # the read connection: a render that has nothing to do
        cursor = int(get_setting(_CHARGE_JOIN_CURSOR, "0") or 0)   # pays this and stops here
        row = db.execute("SELECT MIN(id) FROM charges WHERE ended_at IS NULL").fetchone()
        first_open = row[0] if row else None
        rows = db.execute(
            "SELECT id, vehicle_id, started_at FROM charges WHERE id > ? AND ended_at IS NOT NULL"
            " AND (? IS NULL OR id < ?) ORDER BY id LIMIT ?",
            (cursor, first_open, first_open, _CHARGE_JOIN_BATCH)).fetchall()
        if not rows:
            return 0
        joined, seen = 0, cursor
        for r in rows:
            seen = r["id"]
            prev = db.execute(
                "SELECT COALESCE(merged_into_id, id) AS head FROM charges WHERE vehicle_id = ?"
                " AND ended_at IS NOT NULL AND started_at < ? AND id != ?"
                " ORDER BY started_at DESC LIMIT 1",
                (r["vehicle_id"], r["started_at"], r["id"])).fetchone()
            if prev is None or prev["head"] == r["id"]:
                continue
            out = merge_charges(prev["head"], r["id"], gap_min=CHARGE_PAUSE_JOIN_GAP)
            if out.get("ok"):
                joined += 1
                logging.getLogger("db_reader").info(
                    "Charge #%d joined to #%d — the cable read gone for less than %d min, which "
                    "is a pause, not an unplug", r["id"], prev["head"], CHARGE_PAUSE_JOIN_GAP)
        if seen != cursor:
            set_setting(_CHARGE_JOIN_CURSOR, str(seen))
        return joined
    except Exception as e:  # noqa: BLE001 — a card must never take the page down
        logging.getLogger("db_reader").debug("join_charges_split_by_a_pause skipped: %s", e)
        return 0


def unmerge_charges(parent_id: int) -> dict:
    """Split a merged charge back into the rows the car reported. Nothing was ever overwritten,
    so they come back exactly as they were — including the split figures."""
    db = _conn_rw()
    cur = db.execute("UPDATE charges SET merged_into_id=NULL WHERE merged_into_id=?", (parent_id,))
    db.commit()
    return {"ok": True, "restored": cur.rowcount}


def preview_merge(parent_id: int, child_id: int) -> Optional[dict]:
    """Group stats the merge WOULD produce (for the confirm dialog), without committing."""
    db = _get()
    a = db.execute("SELECT * FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                   (parent_id, _current_vehicle_id())).fetchone()
    b = db.execute("SELECT * FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                   (child_id, _current_vehicle_id())).fetchone()
    if not a or not b:
        return None
    a, b = dict(a), dict(b)
    if (a.get("started_at") or "") > (b.get("started_at") or ""):
        a, b = b, a
    kids = _children_by_parent(db, [a, b])
    children = kids.get(a["id"], []) + [b] + kids.get(b["id"], [])
    g = _trip_group_stats(a, children)
    drive = g.get("duration_min") or 0
    elapsed = _gap_minutes(g.get("started_at"), g.get("ended_at"))
    g["stop_min"] = round(max(elapsed - drive, 0)) if elapsed is not None else None
    g["started_at"] = _local_iso(g.get("started_at"))
    g["ended_at"] = _local_iso(g.get("ended_at"))
    return g


def get_merge_preview_route(a_id: int, b_id: int, max_points: int = 120) -> list[dict]:
    """Downsampled union GPS track of the two trips' groups — for the merge-preview thumbnail."""
    db = _get()
    ids = list(dict.fromkeys(_segment_ids(db, a_id) + _segment_ids(db, b_id)))
    ph = ",".join("?" * len(ids))
    rows = db.execute(
        f"SELECT latitude, longitude FROM trip_positions WHERE trip_id IN ({ph}) "
        "AND latitude IS NOT NULL AND longitude IS NOT NULL ORDER BY recorded_at, id", ids).fetchall()
    pts = [dict(r) for r in rows]
    if len(pts) <= max_points:
        return pts
    step = len(pts) / max_points
    out = [pts[int(i * step)] for i in range(max_points)]
    out[-1] = pts[-1]
    return out


def _cloud_trip_ids(db) -> set:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_lab_cloud_trip_links'").fetchone():
        return set()
    return {r[0] for r in db.execute("SELECT trip_id FROM api_lab_cloud_trip_links")}


def _trip_display_source(trip, segment_ids, cloud_ids, gps_ids):
    trip["is_cloud"] = bool(segment_ids) and all(i in cloud_ids for i in segment_ids)
    trip["cloud_zero_segment"] = (trip["is_cloud"] and not trip.get("is_merged")
                                  and trip.get("distance_km") == 0)
    trip["has_gps"] = any(i in gps_ids for i in segment_ids)


_NUMBER_FIRST = {"fr", "gb", "ie", "lu"}     # countries that write the house number before the street


def _address_label(a) -> str | None:
    """A short name for an address: the place's own name, else "road number", else the suburb, then
    the locality unless it repeats them; failing all, the first part of the provider's full text."""
    head = a["name"]
    if not head and a["road"]:
        number_first = a["country_code"] in _NUMBER_FIRST
        head = " ".join(p for p in ((a["house_number"], a["road"]) if number_first
                                    else (a["road"], a["house_number"])) if p)
    head = head or a["suburb"]
    label = ", ".join(p for p in (head, a["locality"] if a["locality"] != head else None) if p)
    return label or (a["display_name"] or "").split(",")[0].strip() or None


def _place_sources() -> tuple[dict, dict]:
    """What names a point: the addresses found, by geohash-8 cell, and the enabled charging places, by car."""
    db = _get()
    found = {r["geohash"]: r for r in db.execute(
        "SELECT geohash, provider, name, house_number, road, suburb, locality, country_code, display_name"
        " FROM addresses WHERE status = 'found'")}
    places: dict = {}
    for p in db.execute("SELECT id, vehicle_id, name, latitude, longitude, radius_m FROM charging_places"
                        " WHERE enabled = 1"):
        places.setdefault(p["vehicle_id"], []).append(dict(p))
    return found, places


def _point_place(sources: tuple[dict, dict], vehicle_id, lat, lon) -> tuple[dict | None, dict | None]:
    """The car's charging place whose radius holds the point, and the address of the point's cell as
    `label`, `street` (the same without the place's own name), `osm` (it comes from OpenStreetMap) and
    `display_name`; either None, both without a GPS fix."""
    import geohash
    if not has_gps_fix(lat, lon):
        return None, None
    found, places = sources
    a = found.get(geohash.encode(lat, lon, 8))
    address = a and {"label": _address_label(a), "street": _address_label({**dict(a), "name": None, "display_name": None}),
                     "osm": a["provider"] == "nominatim", "display_name": a["display_name"]}
    return _nearest_place(places.get(vehicle_id, []), lat, lon), address


def trip_places(trips: list[dict]) -> bool:
    """Name each trip's start and end, `start_place` and `end_place` (None without a GPS fix or an
    address), and set `search_text`, what a searched word is looked for in: the note, both names and
    both full addresses. A charging place whose radius holds the point names it before any address,
    and `start_place_charging`/`end_place_charging` say so. Returns places_credit(trips)."""
    if not trips:
        return False
    sources = _place_sources()
    for t in trips:
        words = [t.get("note")]
        for end in ("start", "end"):
            near, address = _point_place(sources, t.get("vehicle_id"), t.get(f"{end}_lat"), t.get(f"{end}_lon"))
            label = near["name"] if near else address and address["label"]
            words += [label, address and address["display_name"]]
            t[f"{end}_place"], t[f"{end}_place_osm"] = label, bool(not near and address and address["osm"])
            t[f"{end}_place_charging"] = near is not None
        t["search_text"] = " ".join(w for w in words if w)
    return places_credit(trips)


def get_last_full_charge() -> dict | None:
    """The selected car's latest closed charge that ended at 100% (D#490), named by where it
    happened like the Charges page names it, with how many local days ago it ended; None if none.
    100 means 100: a charge that stopped at 99.9 is not one."""
    row = _get().execute(
        "SELECT * FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
        "AND end_soc >= 100 ORDER BY ended_at DESC LIMIT 1", (_current_vehicle_id(),)).fetchone()
    if row is None:
        return None
    charge = dict(row)
    charge_places([charge])
    tz = _local_tz()
    ended = _local_dt(charge["ended_at"], tz)
    charge["days_ago"] = (datetime.now(tz).date() - ended.date()).days if ended else None
    charge["ended_day"] = ended.date() if ended else None
    return charge


def charge_places(charges: list[dict]) -> None:
    """Name each charge by where it happened, `place`: the charging place assigned to it, else the
    station found or typed ('' is a lookup that found none), else the car's charging place whose radius
    holds its point (`place_charging`), else the address of its cell (`place_osm` when from
    OpenStreetMap). `address`/`address_osm`: that address without the place's own name, which beside a
    station is often the station's, whatever names the charge. `gps_fix`, `address_found`: whether its
    point is a real position and its cell has an address. `search_text`: the note, the station, both
    places' names and the address as a card shows it, with and without its name, and in full."""
    if not charges:
        return
    sources = _place_sources()
    for c in charges:
        near, address = _point_place(sources, c.get("vehicle_id"), c.get("latitude"), c.get("longitude"))
        c["gps_fix"], c["address_found"] = has_gps_fix(c.get("latitude"), c.get("longitude")), address is not None
        named = c.get("charging_place_name") or c.get("location_name")
        c["place"] = named or (near and near["name"]) or (address and address["label"])
        c["place_charging"] = not named and near is not None
        c["place_osm"] = bool(not named and not near and address and address["osm"])
        c["address"], c["address_osm"] = address and address["street"], bool(address and address["osm"])
        words = (c.get("note"), c.get("location_name"), c.get("charging_place_name"), near and near["name"],
                 address and address["label"], c["address"], address and address["display_name"])
        c["search_text"] = " ".join(w for w in words if w)


def places_credit(trips: list[dict]) -> bool:
    """Whether a name trip_places gave these trips comes from OpenStreetMap, whose licence wants it
    credited where it shows."""
    return any(t.get("start_place_osm") or t.get("end_place_osm") for t in trips)


def _groups_within(table: str, merged: bool, since: str | None, until: str | None) -> tuple[str, tuple]:
    """The condition keeping the sessions of `table` that OVERLAP [since, until), each merged group
    from its earliest time to its latest, start or end: a stepped-back host clock writes a rebuilt
    session's end before its start. No window, no condition."""
    if since is None and until is None:
        return "", ()
    group = "COALESCE(merged_into_id, id)" if merged else "id"
    times = "julianday(started_at), julianday(COALESCE(ended_at, started_at))"
    return (f" AND id IN (SELECT {group} FROM {table} WHERE vehicle_id = COALESCE(?, vehicle_id) GROUP BY 1"
            f" HAVING (? IS NULL OR MAX(MAX({times})) >= julianday(?))"
            f" AND (? IS NULL OR MIN(MIN({times})) < julianday(?)))",
            (_current_vehicle_id(), since, since, until, until))


def get_trips(limit: int = 500, since: str | None = None, until: str | None = None) -> list[dict]:
    """`since`/`until` (UTC ISO) keep the trips that OVERLAP that window — a trip that began before
    it and ended inside it is part of what happened in it. Composing a trip is not free (its group,
    its source, its fuel), so a caller that wants a few days of them should say so rather than
    compose the whole history and throw most of it away: that is what the Events page did, and its
    cost followed the length of the history instead of the days asked for."""
    db = _get()
    within, args = _groups_within("trips", True, since, until)
    rows = db.execute(
        f"""SELECT * FROM trips
           WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL AND merged_into_id IS NULL{within}
           ORDER BY started_at DESC
           LIMIT ?""",
        (_current_vehicle_id(), *args, limit),
    ).fetchall()
    kids = _children_by_parent(db, rows)
    # Built ONCE for the whole list — the fuel twin of the electric rate timeline. Per trip it would
    # replay every refuel from the beginning, which is quadratic down a long list.
    _fuel_rate_at = _trip_fuel_rate_fn()
    _cloud_fuel = _cloud_fuel_index()
    cloud_ids = _cloud_trip_ids(db)
    gps_ids = {r[0] for r in db.execute(
        "SELECT DISTINCT trip_id FROM trip_positions WHERE latitude IS NOT NULL AND longitude IS NOT NULL")}
    out = []
    for r in rows:
        kids_r = kids.get(r["id"], [])
        td = _trip_group_stats(dict(r), kids_r)
        _trip_display_source(td, [r["id"]] + [k["id"] for k in kids_r], cloud_ids, gps_ids)
        # REEV Phase C — per-trip fuel so the list can flag engine-on trips (⛽) at a glance. Same
        # generator-on basis as the detail page; the positions walk runs only for trips that actually
        # burned fuel (a REEV drives mostly electric), so the list stays cheap.
        _fs, _fe = td.get("fuel_start_pct"), td.get("fuel_end_pct")
        _eng = None
        if _fs is not None and _fe is not None and (_fs - _fe) > _REEV_FUEL_MIN_DROP:
            _seg = [r["id"]] + [k["id"] for k in kids_r]
            _b = db.execute(
                f"SELECT MIN(started_at) s, MAX(ended_at) e FROM trips WHERE id IN ({','.join('?' * len(_seg))})",
                _seg).fetchone()
            _eng = _reev_engine_on(db, r["vehicle_id"], _b["s"], _b["e"])
        td.update(_reev_trip_fuel(_fs, _fe, td.get("distance_km"), _eng,
                                  td.get("fuel_start_l"), td.get("fuel_end_l"),
                                  cloud_l=_cloud_fuel.get(r["id"])))
        # …and what those litres COST, the same allocation the detail page makes: litres × the
        # tank's blended €/L at the trip's start. Without it the trips reached the day and month
        # totals carrying petrol nobody could price, and those totals showed the electric half of a
        # range-extender's bill — 0.08 € on a day that burned 8.3 L (@michapr, beta #11). The rate
        # timeline is built once per call, not per trip.
        td["fuel_cost"] = None
        if td.get("fuel_used_l"):
            _fp = _fuel_rate_at(r["vehicle_id"], r["started_at"])
            if _fp and _fp > 0:
                td["fuel_cost"] = round(td["fuel_used_l"] * _fp, 2)
        # …and the ELECTRIC counterpart, the same call the detail page makes. Without it the list
        # can only ever show one of the two energies: a generator trip has its efficiency blanked on
        # purpose (finalize_trip), so the ⚡ pill has nothing to print and only the ⛽ line survives —
        # "only one will be shown" (@michapr, beta #11). ec_driving is a stored column, so this
        # costs a dict lookup, not a cloud call.
        td.update(_reev_trip_elec(td.get("ec_kwh"), td.get("distance_km"), td.get("engine_ran")))
        out.append(td)
    return _select_ev_energy(out)


def _t975(dof: int) -> float:
    """Student's t at 97.5 % (Abramowitz & Stegun 26.7.5; within 0.05 % of the table from 4 dof):
    the coverage factor of a 95 % interval, which k = 2 gives only from about 60 dof."""
    z = statistics.NormalDist().inv_cdf(0.975)
    g = ((z ** 3 + z) / 4,
         (5 * z ** 5 + 16 * z ** 3 + 3 * z) / 96,
         (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / 384,
         (79 * z ** 9 + 776 * z ** 7 + 1482 * z ** 5 - 1920 * z ** 3 - 945 * z) / 92160)
    return z + sum(gi / dof ** (i + 1) for i, gi in enumerate(g))


def _cubic_trend(ts: list, ys: list, ws: Optional[list] = None) -> Optional[dict]:
    """`y = a·T³ + b·T² + c·T + d` by least squares (D#498): consumption climbs in the cold, drops
    towards a mild day and climbs again when the car cools its cabin, and a straight line can only
    say one of those. On one install's 412 trips the line explained 4 % of the spread, the cubic
    29.7 %.

    Solved by hand (no numpy in the image): the normal equations on z = (T − mid)/half, the trips'
    temperatures centred and scaled to [−1, 1], then the coefficients expanded back to °C: on T itself
    a few degrees far from 0 °C make 1, T, T², T³ nearly the same column, and the solver loses the
    digits the curve is drawn with. Unrounded — the same numbers
    draw the curve and go to Home Assistant, which multiplies them. None below eight trips or four
    distinct temperatures: fewer pin no unique cubic, and a curve drawn from one would be invented.
    `t_min`/`t_max` travel with it: outside them the cubic is an extrapolation.

    `ws` weighs each point (r² too): with a trip's kilometres, the curve is the kWh per 100 km
    DRIVEN at a temperature — the ratio of the sums, which a mean of per-trip ratios is not.

    `cov` (the covariance of the coefficients in z) and `k` give the curve's 95 % interval at any
    T: ± k·√(gᵀ·cov·g), g = [1, z, z², z³], z = (T − mid)/half. It is how well the CURVE is known
    there, narrow where many trips were, not the spread of single trips."""
    n = len(ts)
    if n < 8 or len(set(ts)) < 4:
        return None
    ws = ws or [1.0] * n
    mid, half = (max(ts) + min(ts)) / 2.0, (max(ts) - min(ts)) / 2.0
    zs = [(t - mid) / half for t in ts]
    m = [[sum(w * z ** (i + j) for z, w in zip(zs, ws)) for j in range(4)]
         + [sum(w * y * z ** i for z, y, w in zip(zs, ys, ws))]
         + [1.0 if j == i else 0.0 for j in range(4)] for i in range(4)]   # …and the inverse
    tiny = 1e-12 * m[0][0]                       # relative: the sums scale with the weights
    for col in range(4):                         # Gauss–Jordan, partial pivoting
        piv = max(range(col, 4), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < tiny:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(4):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    k = [m[i][4] / m[i][i] for i in range(4)]    # in z: k0 + k1·z + k2·z² + k3·z³
    # (T − mid)ⁱ/halfⁱ expanded: the coefficient of Tʲ gathers k_i·C(i, j)·(−mid)^(i−j)/halfⁱ.
    raw = [sum(k[i] * math.comb(i, j) * (-mid) ** (i - j) / half ** i for i in range(j, 4)) for j in range(4)]
    d, c, b, a = raw
    my = sum(w * y for y, w in zip(ys, ws)) / sum(ws)
    ss_tot = sum(w * (y - my) ** 2 for y, w in zip(ys, ws))
    ss_res = sum(w * (y - sum(k[i] * z ** i for i in range(4))) ** 2 for z, y, w in zip(zs, ys, ws))
    s2 = ss_res / (n - 4)
    return {"a": a, "b": b, "c": c, "d": d,
            "r2": round(1 - ss_res / ss_tot, 2) if ss_tot else 0.0,
            "n": n, "t_min": min(ts), "t_max": max(ts), "mid": mid, "half": half,
            "cov": [[s2 * m[i][5 + j] / m[i][i] for j in range(4)] for i in range(4)],
            "k": round(_t975(n - 4), 3)}


def _linear_trend(ts: list, ys: list, ws: list) -> Optional[dict]:
    """The straight line through the same trips, weighed the same way (D#498, @Dawe02): the one
    figure an owner carries away, so much consumption for every 10 °C. `slope10` is that change per
    +10 °C, unrounded; `r2` says how little of the spread a line explains, so the page can print
    both. Not drawn, not on MQTT: the curve is the trend, this is its summary."""
    sw = sum(ws)
    if not ts or sw <= 0:
        return None
    tm = sum(w * t for t, w in zip(ts, ws)) / sw
    ym = sum(w * y for y, w in zip(ys, ws)) / sw
    stt = sum(w * (t - tm) ** 2 for t, w in zip(ts, ws))
    if stt <= 0:
        return None
    slope = sum(w * (t - tm) * (y - ym) for t, y, w in zip(ts, ys, ws)) / stt
    ss_tot = sum(w * (y - ym) ** 2 for y, w in zip(ys, ws))
    ss_res = sum(w * (y - ym - slope * (t - tm)) ** 2 for t, y, w in zip(ts, ys, ws))
    return {"slope10": slope * 10.0, "r2": round(1 - ss_res / ss_tot, 2) if ss_tot else 0.0}


def efftemp_trend_key(vin: str) -> str:
    """Where one car's trend waits for the poller to publish it. 🔴 The poller spells the same key
    (poller/main.py): the trees cannot import each other, a test holds the two together."""
    return f"efftemp_trend_{str(vin).lower()}"


def store_efftemp_trends() -> int:
    """Each car's trend, as its Statistics page draws it, stored for the poller's MQTT bridge
    (D#498). Computed here because the temperatures are written here. Only a change is written; a
    car with no trend stores that it has none — never zeros, which Home Assistant would multiply.
    Returns how many cars changed."""
    changed = 0
    for v in get_vehicles():
        with vehicle_scope(v["id"]):
            out = get_efficiency_vs_temp(include_fuel=is_reev_car())
        raw = json.dumps({"elec": out["trend"], "fuel": out["fuel_trend"]}, sort_keys=True)
        key = efftemp_trend_key(v["vin"])
        if get_setting(key, "") != raw:
            set_setting(key, raw)
            changed += 1
    return changed


def get_efficiency_vs_temp(include_fuel: bool = False, min_km: float = 3.0) -> dict:
    """Consumption against OUTSIDE temperature, one point per finished trip — the data behind the
    Statistics scatter (the question every owner asks: *how much does MY car really drink at 5°C?*).
    The temperatures are the trip's own outside_temp_start_c/end_c, collected by the elevation
    enrichment (Open-Meteo) — no new cloud calls here.

    The electric series reads each trip's consumption as the Trips list does (`_select_ev_energy`). On
    a range-extender that is the stored efficiency_kwh_100km, which finalize_trip blanks on every
    generator-on trip — so there it is battery-only by construction, the same basis as the
    average-efficiency card above it (beta #24). The petrol series (L/100 km vs °C) is
    REEV-only and follows the usual is_reev+research gate via `include_fuel`; it walks the engine
    detection exactly like get_trips does, group-aware for merged families and skipping mid-trip
    refuels, whose litres are unknowable.

    Short trips (< min_km) stay out: preconditioning spread over three kilometres reads as a cold
    penalty that isn't one. Points come back oldest-first so a time tooltip reads forward. The
    trips are those of the two years up to the newest one: every season twice, at a cost a small
    box can carry (a van driving fifteen trips a day stays near 11,000 points)."""
    db = _get()
    # Back from the newest trip, not from today: a car left standing keeps its curve.
    newest = db.execute(
        "SELECT MAX(started_at) FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND ended_at IS NOT NULL AND merged_into_id IS NULL", (_current_vehicle_id(),)).fetchone()[0]
    since = (datetime.fromisoformat(newest) - timedelta(days=730)).isoformat() if newest else ""
    # No `efficiency_kwh_100km IS NOT NULL` here ON PURPOSE: on a REEV exactly the generator-on
    # trips carry a NULL there (finalize blanks it), and they are the petrol series' whole point.
    # The electric points filter the column themselves below.
    rows = db.execute(
        """SELECT * FROM trips
           WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL
             AND merged_into_id IS NULL AND started_at >= ?
           ORDER BY started_at DESC""",
        (_current_vehicle_id(), since)).fetchall()
    # A merged trip is its whole group — distance, consumption, first start to last end — as on the
    # Trips page; its first segment alone is neither the trip nor a measure of it.
    kids = _children_by_parent(db, rows)

    def _temp(r) -> Optional[float]:
        vals = [v for v in (r["outside_temp_start_c"], r["outside_temp_end_c"]) if v is not None]
        return sum(vals) / len(vals) if vals else None

    def _series(pts: list[dict], ykey: str) -> dict:
        acc: dict[int, list] = {}
        for p in pts:
            acc.setdefault(int(math.floor(p["t"] / 5.0)) * 5, []).append(p[ykey])
        bins = [{"lo": lo, "hi": lo + 5, "mean": round(sum(v) / len(v), 2), "n": len(v)}
                for lo, v in sorted(acc.items())]
        # Each trip weighs its kilometres: a 3 km hop says less about consumption per 100 km than a
        # 60 km drive, and short trips run high in the cold (warm-up, heating).
        ts, ys, ws = [p["t"] for p in pts], [p[ykey] for p in pts], [p["km"] for p in pts]
        trend = _cubic_trend(ts, ys, ws)
        # The line is printed beside the curve, so it exists exactly where the curve does.
        return {"bins": bins, "trend": trend, "line": _linear_trend(ts, ys, ws) if trend else None}


    groups = [_trip_group_stats(dict(r), kids.get(r["id"], [])) for r in rows]
    _select_ev_energy(groups)                   # each trip's energy as the Trips list reads it
    pts = []
    for td in groups:
        if (td.get("distance_km") or 0) < min_km:
            continue
        if td["efficiency_kwh_100km"] is None:
            continue                            # a generator trip (or unmeasured) — petrol series' business
        t = _temp(td)
        if t is None:
            continue
        pts.append({"id": td["id"], "t": round(t, 1),
                    "e": round(td["efficiency_kwh_100km"], 2),
                    "km": round(td["distance_km"], 1),
                    "ts": (td["started_at"] or "")[:10]})
    pts.reverse()                                   # oldest first
    out = {"points": pts, "min_km": min_km, **_series(pts, "e")}

    fuel_pts = []
    if include_fuel:
        _cloud_fuel = _cloud_fuel_index()
        for r in rows:
            kids_r = kids.get(r["id"], [])
            td = _trip_group_stats(dict(r), kids_r)
            if (td.get("distance_km") or 0) < min_km:
                continue
            _fs, _fe = td.get("fuel_start_pct"), td.get("fuel_end_pct")
            _fsl, _fel = td.get("fuel_start_l"), td.get("fuel_end_l")
            # 🔑 A pre-filter on the tank, widened for the third source. This is the trap named on
            # `_REEV_FUEL_ANY_DROP_SQL`: v3.6.6 fixed the litres in the reader and left filters like
            # this one in front of it, so a row was dropped before the better signal could be read.
            # A drive the cloud has litres for, or whose litre counter fell, qualifies whatever the
            # percentage did; the floors are the reader's.
            if (r["id"] not in _cloud_fuel
                    and not (_fsl is not None and _fel is not None and _fsl > _fel)
                    and (_fs is None or _fe is None or (_fs - _fe) <= _REEV_FUEL_MIN_DROP)):
                continue
            seg = [r["id"]] + [k["id"] for k in kids_r]
            b = db.execute(
                f"SELECT MIN(started_at) s, MAX(ended_at) e FROM trips WHERE id IN ({','.join('?' * len(seg))})",
                seg).fetchone()
            eng = _reev_engine_on(db, r["vehicle_id"], b["s"], b["e"])
            f = _reev_trip_fuel(td.get("fuel_start_pct"), td.get("fuel_end_pct"),
                                td.get("distance_km"), eng,
                                td.get("fuel_start_l"), td.get("fuel_end_l"),
                                cloud_l=_cloud_fuel.get(r["id"]))
            l100 = f.get("fuel_l_100km")
            t = _temp(td)
            if not l100 or t is None:
                continue                            # includes mid-trip refuels: litres unknown
            fuel_pts.append({"id": r["id"], "t": round(t, 1), "l": round(l100, 2),
                             "km": round(td.get("distance_km") or 0.0, 1),
                             "ts": (r["started_at"] or "")[:10]})
        fuel_pts.reverse()
    out["fuel_points"] = fuel_pts
    out.update({f"fuel_{k}": v for k, v in _series(fuel_pts, "l").items()})
    return out


def reev_fuel_summary() -> Optional[dict]:
    """REEV — the range-extender's REAL fuel appetite, from the engine-on trips (on-board): total
    litres burned, generator-on driving km, and the L/100km WHILE the generator drove the car. This is
    the number that matters to a REEV owner — unlike the cloud's period average (fuel over ALL km), which
    a mostly-electric REEV dilutes to near zero, and unlike spreading the litres over the whole trip. The
    average uses fuel-while-driving over distance-while-driving (see _reev_engine_on); `total_l` stays the
    full litres that left the tank. None when the engine never ran (or no fuel data)."""
    db = _get()
    try:
        # EVERY finished trip, not only the ones whose tank dropped (@michapr, beta #26). The
        # denominator was moved onto the whole distance in v3.6.9, but this query still filtered the
        # rows to generator trips first, so `total_km` could never see an electric kilometre: on his
        # data it read 5.85 L/100 km — litres over the 164 km of his 6 generator trips — where the
        # true figure over all 479 km is 2.00, and his own car's cloud reports 2.9.
        # 🔑 The denominator was corrected; the set of rows it sums over was not.
        rows = db.execute(
            "SELECT id, vehicle_id, started_at, ended_at, distance_km, fuel_start_pct, fuel_end_pct, "
            "fuel_start_l, fuel_end_l "
            "FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL",
            (_current_vehicle_id(),)).fetchall()
    except sqlite3.Error:
        return None
    tank = reev_tank_l()
    # €/L blended over time, built ONCE — the same lookup the trips list and the calendar use, so
    # the cost card cannot disagree with them (beta #25: the card said 116 €, the Trips page 18.54 €
    # for the same 9.6 litres, because the card was summing the PURCHASES).
    _fuel_rate_at = _trip_fuel_rate_fn()
    total_l, engine_km, engine_l, n = 0.0, 0.0, 0.0, 0
    total_cost = 0.0
    total_km = 0.0        # EVERY kilometre driven — the L/100 km denominator, as the car's own is
    _cloud_fuel = _cloud_fuel_index()
    for r in rows:
        eng = _reev_engine_on(db, r["vehicle_id"], r["started_at"], r["ended_at"])
        # Through _reev_trip_fuel, like the trips list and the period card. It used to work the
        # litres out again right here — a third copy of a rule that had just been corrected in one
        # place, which is how this total stayed on the old answer after v3.6.6. Same reason the cloud
        # index is passed rather than consulted here: a card reading 3.9 L over a list of drives
        # adding up to 4.9 is that defect wearing a different hat.
        f = _reev_trip_fuel(r["fuel_start_pct"], r["fuel_end_pct"], r["distance_km"], eng,
                            r["fuel_start_l"], r["fuel_end_l"],
                            cloud_l=_cloud_fuel.get(r["id"]))
        drop_l = f["fuel_used_l"]
        # ⚠️ The distance is added FIRST and unconditionally: a trip driven on the battery burned no
        # petrol but was still driven, and it is exactly what the L/100 km has to be spread over.
        # The `continue` below used to sit above this line, which is the whole defect.
        total_km += r["distance_km"] or 0
        if not drop_l:
            continue                      # nothing burned (or under both floors) — but the km count
        total_l += drop_l
        rate = _fuel_rate_at(r["vehicle_id"], r["started_at"])
        if rate:
            total_cost += drop_l * rate
        if eng:
            engine_km += eng["engine_km"]
            engine_l += eng["engine_fuel_pct"] / 100.0 * tank
        else:  # positions pruned → fall back to the whole-trip distance + full drop
            engine_km += r["distance_km"] or 0
            engine_l += drop_l
        n += 1
    if not n:
        return None
    return {
        "engine_trips": n,
        "total_l": round(total_l, 1),
        "engine_km": round(engine_km, 1),
        # Over ALL the kilometres, not the generator-on ones — same basis as the car's own figure
        # and as every other L/100 km in Mate since beta #23. `engine_km` above still says how far
        # the generator drove; it is reported, not divided by.
        "avg_l_100km": round(total_l / total_km * 100, 1) if total_km > 0.5 else None,
        # …except HERE, and only here: what the generator itself drinks while it is running
        # (@michapr, beta #26 — «certainly an interesting technical metric»). On his history that
        # is 15.2 against the 2.0 above, SEVEN TIMES apart under the same unit on the same page —
        # so whatever shows it has to say *while running* right next to the number.
        # 🔑 `total_l`, not the `engine_l` this loop also has: `engine_l` is engine_fuel_pct against
        # a NOMINAL tank, while `total_l` comes off the car's own millilitre counter wherever the
        # trip carries it. Measured litres over measured distance, or the pair means nothing.
        "engine_l_100km": round(total_l / engine_km * 100, 1) if engine_km > 0.5 else None,
        # What that petrol COST — litres burned × the blended €/L of the tank at the time, which is
        # exactly what the Trips page charges per trip. NOT the sum of the refuels: a tank you paid
        # for is mostly still in the tank (beta #25 — 60 L bought, 9.6 burned, and the card was
        # billing all 60 against 479 km, i.e. 12 €/litre). `reev_actual_spend` keeps summing the
        # purchases and is right to: that card answers "what did you buy".
        "total_cost": round(total_cost, 2) if total_cost else None,
    }


def reev_total_consumption() -> Optional[dict]:
    """REEV — what the driving actually COST, over every trip, in the two things you pay for.

    Mate's efficiency figure deliberately goes blank on a trip where the range-extender ran: a
    SoC drop stops measuring how efficiently the battery drove you once the generator has been
    refilling the pack underneath. That is right for the question "how efficient was this", and
    it leaves the other question — "what did this cost me" — unanswered on exactly the long
    trips that cost the most. Two REEV owners arrived at that hole independently, from different
    cars, in the same week (@michapr, who proposed this, and @gm27271).

    Cost does not care where the electrons came from. Fuel burned is fuel you bought; the NET
    drop in the battery is grid energy you bought. Whatever the generator moved from the tank
    into the pack is already counted once, in the litres — so subtracting it from the battery
    side is not losing it, it is refusing to bill it twice. No trip is excluded.

    Verified against physics rather than argued: on one 541 km range-extender day in @gm27271's
    signal bundle, this SoC-based figure came to 11.5 kWh while integrating the pack's own volts
    × amps over the same day gave 11.7 — two independent methods, 2% apart. (The same bundle also
    shows why the cloud's own kWh cannot answer this: the generator put 44 kWh back into that
    pack over a week, and the cloud counts none of it.)

    None until there is at least half a kilometre to divide by."""
    db = _get()
    try:
        row = db.execute(
            """SELECT SUM(distance_km) AS km,
                      SUM((start_soc - end_soc) / 100.0 * ?) AS kwh,
                      -- Only tank drops. A trip that ENDS fuller than it started is a refuel,
                      -- and a refuel is a purchase, not negative consumption: counted signed, one
                      -- fill-up erases weeks of real burning. Found by running this over a real
                      -- range-extender history, where a single 6% → 76% stop turned 22 litres
                      -- burned into MINUS 23. Same guard reev_fuel_summary already applies.
                      -- Litres straight off the car's own counter (3263) where the trip carries it;
                      -- the tank-% × capacity below is the fallback for trips predating v2.14.1.
                      SUM(CASE WHEN fuel_start_l IS NOT NULL AND fuel_end_l IS NOT NULL
                                AND fuel_start_l > fuel_end_l
                               THEN fuel_start_l - fuel_end_l
                               WHEN fuel_start_pct IS NOT NULL AND fuel_end_pct IS NOT NULL
                                AND fuel_start_pct > fuel_end_pct
                               THEN (fuel_start_pct - fuel_end_pct) / 100.0 * ? END) AS litres
                 FROM trips
                WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL""",
            (get_battery_capacity_kwh(), reev_tank_l(), _current_vehicle_id())).fetchone()
    except sqlite3.Error:
        return None
    km = (row["km"] if row else None) or 0
    if km < 0.5:
        return None
    # The battery side can come out NEGATIVE over a period: a generator that hands the pack more
    # than the driving took out leaves you with stored energy you paid for in petrol, already
    # billed in the litres beside it. Reporting a negative kWh/100km would read as a defect, so
    # the electric side floors at zero and the fuel figure carries that period on its own.
    kwh = max((row["kwh"] or 0), 0.0)
    litres = row["litres"] or 0
    return {
        "total_km": round(km, 1),
        "total_kwh": round(kwh, 1),
        "total_fuel_l": round(litres, 1),
        "kwh_100km": round(kwh / km * 100, 1),
        "fuel_l_100km": round(litres / km * 100, 1),
    }


_BREAKEVEN_THIN_KM = 100.0   # a side resting on less than this is shown, but declared as thin


def reev_breakeven_kwh_price() -> Optional[dict]:
    """REEV — above which €/kWh does charging stop being cheaper than the generator?

    @ebagnoli's question (beta #13): *«dovrebbe apparire da qualche parte il costo al KWh in Euro
    dell'elettricità alla colonnina affinché la ricarica elettrica risulti conveniente rispetto alla
    benzina»*. He charges at home off solar surplus, so his own answer is "always" — the number he
    wants is for standing in front of a public column with a tank in the car.

        break-even €/kWh = (€/L × L/100km WITH THE GENERATOR) ÷ (kWh/100km DRIVING ELECTRIC)

    🔴 The two rates are each measured on their OWN kilometres, and that is the whole difficulty.
    `reev_total_consumption` already publishes a kWh/100km and an L/100km — both divided by the
    WHOLE distance, which is exactly right for "what did the driving cost me" and exactly wrong
    here. Reusing them would drag the petrol rate down by every electric kilometre and answer a
    question nobody asked, under numbers that look like the right ones.
    → [[feedback-two-numbers-one-word]]

    The electric side comes from trips the generator sat out: on a generator trip the pack is being
    refilled underneath, so `ec_kwh` there is not a description of electric driving
    → [[reev-getec-is-battery-not-traction]]. The petrol side is `reev_fuel_summary`'s engine-on
    figure, already measured over the distance the generator actually drove (@michapr, beta #26).
    The price is the blend of HIS OWN refuels — never a pump price we made up.

    Returns None rather than a guess when a half is missing: no generator kilometres, no refuel, no
    electric trips. And when a side rests on less than `_BREAKEVEN_THIN_KM`, the answer still comes
    but carries `thin` — on @ebagnoli's own history the petrol half is **46 km, one trip**, and a
    bare number would hide that. → [[feedback-verified-vs-inferred]]
    """
    if not is_reev_car():
        return None
    fuel = reev_fuel_summary()
    if not fuel or not fuel.get("engine_l_100km") or not fuel.get("engine_km"):
        return None                                  # the generator has never driven: nothing to compare

    db = _get()
    rows = db.execute(
        "SELECT id, started_at, distance_km, ec_kwh, fuel_start_l, fuel_end_l,"
        "       fuel_start_pct, fuel_end_pct FROM trips "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
        "AND merged_into_id IS NULL AND ec_kwh IS NOT NULL AND distance_km > 0",
        (_current_vehicle_id(),)).fetchall()
    km = kwh = 0.0
    trips = 0
    for r in rows:
        # Engine-on is read off the TANK, the same test _reev_engine_on applies: a level that fell
        # during the trip means the generator ran, whichever column carries it.
        burned = ((r["fuel_start_l"] or 0) - (r["fuel_end_l"] or 0)) if r["fuel_start_l"] is not None else \
                 ((r["fuel_start_pct"] or 0) - (r["fuel_end_pct"] or 0))
        if burned > 0:
            continue                                 # generator trip → its kWh is not electric driving
        km += r["distance_km"] or 0
        kwh += r["ec_kwh"] or 0
        trips += 1
    if km <= 0.5 or kwh <= 0:
        return None

    price = fuel_blended_price_at(_current_vehicle_id() or 1, datetime.now(timezone.utc).isoformat())
    if not price:
        return None                                  # no refuel of his own → no euro to divide

    elec_100 = kwh / km * 100
    fuel_100 = fuel["engine_l_100km"]
    thin = ("fuel" if fuel["engine_km"] < _BREAKEVEN_THIN_KM
            else "elec" if km < _BREAKEVEN_THIN_KM else None)
    return {
        "breakeven_kwh": round(price * fuel_100 / elec_100, 3),
        "elec_kwh_100km": round(elec_100, 1),
        "elec_km": round(km, 1),
        "elec_trips": trips,
        "fuel_l_100km": round(fuel_100, 1),
        "fuel_km": fuel["engine_km"],
        "fuel_price_l": round(price, 3),
        "petrol_100km": round(price * fuel_100, 2),   # what those 100 km cost on petrol
        "thin": thin,
        "thin_km": _BREAKEVEN_THIN_KM,
    }


def reev_actual_spend() -> Optional[dict]:
    """REEV — what was actually BOUGHT, beside the figure derived from the car's own gauges.

    reev_total_consumption above works out both sides from percentages: the pack's SoC drop
    against a nominal capacity, the tank's level against a nominal 50 litres. That is the right
    tool where nothing better exists — it needs no prices, no typing, and it works trip by trip.
    But on a lifetime total nothing better is not the situation Mate is in: every charge it
    recorded already carries its energy AND its cost, and every refuel the owner entered already
    carries litres off a receipt. Measured beats derived, and it beats it in three separate ways.

    It reads the AC side. _billed_kwh returns the wallbox's own kWh for a home charge, which is
    what the meter charged you; the SoC-derived figure is the DC energy that reached the battery,
    smaller by the 10-15% lost in conversion (see the answer to #134 — the gap is physics, not a
    bug). A cost card built on the DC side understates the bill, always in the same direction.

    It needs no assumption about the car. No nominal pack capacity, so battery ageing cannot
    skew it; no linear fuel float, so a tank that reads optimistically near the bottom cannot.

    It sees what never became a trip. Vampire drain, preconditioning, cabin heating on the
    driveway: electricity bought and paid for that appears in no trip's SoC delta.

    What it cannot do is the other's job. It measures PURCHASES over a period, not consumption
    over those kilometres — charge the car tonight and drive it next week and the two land in
    different places — and it only knows the refuels somebody bothered to enter. Hence both,
    side by side, saying plainly which is which. None when nothing has been bought yet."""
    db = _get()
    try:
        charges = [dict(r) for r in db.execute(
            "SELECT energy_added_kwh, ac_energy_kwh, location_type, cost"
            + (", gross_kwh" if _charges_have_gross(db) else "") + " FROM charges "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL",
            (_current_vehicle_id(),)).fetchall()]
    except sqlite3.Error:
        charges = []
    kwh = sum(_billed_kwh(c) for c in charges)
    elec_cost = sum(c["cost"] for c in charges if c.get("cost"))
    litres = fuel_cost = 0.0
    try:
        _ensure_fuel_purchases(db)
        r = db.execute(
            "SELECT COALESCE(SUM(liters), 0) AS l, COALESCE(SUM(total_cost), 0) AS c "
            "FROM fuel_purchases WHERE vehicle_id = COALESCE(?, vehicle_id)",
            (_current_vehicle_id(),)).fetchone()
        litres, fuel_cost = (r["l"] or 0), (r["c"] or 0)
    except sqlite3.Error:
        pass
    if kwh <= 0 and litres <= 0:
        return None
    return {
        "kwh": round(kwh, 1),
        "litres": round(litres, 1),
        "cost": round(elec_cost + fuel_cost, 2) if (elec_cost or fuel_cost) else None,
        "charges": len(charges),
        # Told plainly rather than hidden: a total that is missing every refuel the owner never
        # typed in is not "what you spent", it is "what Mate was told about".
        "has_fuel_entries": litres > 0,
    }


def _priced_euros(db, vid, where: str = "", params: tuple = ()) -> float:
    """The euros of the closed, PRICED charges matching `where`. Same definition of "priced" as
    everywhere else — `cost IS NOT NULL`, and zero is a price (#218)."""
    try:
        r = db.execute(
            "SELECT COALESCE(SUM(cost), 0) AS e FROM charges "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
            "AND cost IS NOT NULL AND cost >= 0" + where, (vid, *params)).fetchone()
        return float(r["e"] or 0.0)
    except sqlite3.Error:
        return 0.0


def _km_basis(db, allow_odometer: bool = True) -> Optional[dict]:
    """WHICH kilometres the cost card divides by, and WHICH euros belong to them (#237).

    The rule this whole function exists to enforce, in one line:

        🔑 **the numerator and the denominator must come out of the same stretch of time.**

    Before it, they did not. The euros were summed over the entire archive while the kilometres
    came from the recorded trips alone, so @nico89612 — who typed in 152 charges from before he
    installed Mate — read **4838.43 €/100 km**: months of spending over the 46 km of a single
    afternoon. Nothing about that number was a rounding error; the two halves described different
    years. The same card's OTHER half, the kWh/100 km, was already windowed correctly, which is how
    the split was found: his 19.2 kWh/100 km reproduces to the decimal.

    Two bases, and the one that prices MORE of what he actually spent wins:

    · **trips** — Mate's own reconstructed distance, with the euros starting where the kilometres
      start. A charge that ended before the first recorded trip has no kilometres to be divided by
      and contributes nothing. The RIGHT edge is deliberately left open: a charge made after the
      last trip will get its kilometres tomorrow, and excluding it would make the figure jitter
      day to day for everyone — the same "a full tank raises it until you drive it" property
      Silvio already accepted on the petrol side.

    · **odometer** — the car's own counter, between the first and the last charge carrying one
      (`charges.odometer_km`, stamped by the poller, typed on a manual charge, back-filled once
      from `positions`). Brim-to-brim, exactly as a driver measures fuel: the euros of every charge
      from the first stamped one up to — but NOT including — the last, because the energy of the
      closing charge is still in the battery. Measured on a real B10 the two agree: 6.19 against
      6.20 €/100 km. It is not a redefinition, it is the same answer from the car's own numbers.

    Why "prices more of the spending" rather than a coverage threshold: a threshold is a number
    somebody invented, and every install would sit near it differently. This comparison is a fact
    about the data — and it makes the change INERT for anyone with an ordinary history. On Silvio's
    B10 the trips price 119.74 € of 119.74 and the odometer 104.27, so the trips win and the card
    does not move at all. It only flips for the person the trips cannot speak for: someone whose
    charges reach back further than Mate's kilometres do, which is exactly #237.

    ⚠️ Declared simplification: on a range-extender the odometer basis is not offered. The petrol
    half of this card is measured per TRIP (litres burned × the blended €/L), so re-basing the
    electricity on the odometer would put the two halves back on two windows — the very defect
    being fixed. `allow_odometer` carries that.

    None when nothing can be divided at all.
    """
    vid = _current_vehicle_id()
    total_eur = _priced_euros(db, vid)

    best = None
    try:
        first = db.execute(
            "SELECT started_at, start_soc FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NOT NULL ORDER BY started_at LIMIT 1", (vid,)).fetchone()
        last = db.execute(
            "SELECT ended_at, end_soc FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NOT NULL ORDER BY ended_at DESC LIMIT 1", (vid,)).fetchone()
        km = (db.execute(
            "SELECT SUM(distance_km) AS k FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NOT NULL", (vid,)).fetchone()["k"]) or 0.0
    except sqlite3.Error:
        first = last = None
        km = 0.0
    if first and last and km >= 0.5:
        where, params = " AND ended_at >= ?", (first["started_at"],)
        best = {
            "basis": "trips", "km": float(km), "since": first["started_at"],
            "where": where, "params": params,
            "covers": _priced_euros(db, vid, where, params),
            # The energy balance keeps its OWN, stricter window: it is arithmetic on the SoC at both
            # ends, so a charge must sit entirely inside or it would be billed to kilometres that
            # are not in the divisor (beta #25 documents this at length).
            "bal": (first["started_at"], last["ended_at"], first["start_soc"], last["end_soc"]),
        }

    if allow_odometer and _charges_have_odometer(db):
        try:
            stamped = db.execute(
                "SELECT started_at, odometer_km, start_soc FROM charges "
                "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
                "AND odometer_km IS NOT NULL AND odometer_km > 0 ORDER BY started_at", (vid,)
            ).fetchall()
        except sqlite3.Error:
            stamped = []
        if len(stamped) >= 2:
            a, b = stamped[0], stamped[-1]
            span = float(b["odometer_km"]) - float(a["odometer_km"])
            # A span that does not move forward is not a measurement: an odometer typed in wrong,
            # or two charges at the same reading with no driving in between. Refused, not absorbed.
            if span >= 0.5:
                where = " AND started_at >= ? AND started_at < ?"
                params = (a["started_at"], b["started_at"])
                cand = {
                    "basis": "odometer", "km": span, "since": a["started_at"],
                    "where": where, "params": params,
                    "covers": _priced_euros(db, vid, where, params),
                    "bal": (a["started_at"], b["started_at"], a["start_soc"], b["start_soc"]),
                }
                # Strictly more, so a tie leaves an existing install exactly where it was.
                if best is None or cand["covers"] > best["covers"]:
                    best = cand
    return best


def cost_per_100km(fuel_l_burned=None) -> Optional[dict]:
    """What 100 km have COST: every euro spent, divided by every kilometre driven.

    The range-extender version of this card was written by @michapr on his own fork (30/07/26) and
    never offered as a pull request. His priced the CONSUMPTION — efficiency × the rate paid per
    kWh — and so did the first version here. Silvio's call, 05/08/26, in one sentence: *«se deve
    essere un costo deve essere totale non parziale»*, and he is right about what that first version
    left out. Measured on his own history for #207, only **71.8%** of a bill lands on trips at all.
    The rest leaves the battery standing still — climate, preconditioning, the on-board charger's
    own losses — and it was money he paid. A card headed "cost" that quietly answers "cost of the
    driving" is a partial figure wearing a total's name.

    So nothing is multiplied by a rate here, and that makes the whole meter-versus-battery argument
    disappear: there is no divisor left to choose. `cost` is what the charge was BILLED — wallbox
    meter included, exactly as `compute_cost` wrote it — and the euros are added, not divided into
    anything. It is also why no €/kWh appears on this card: none is computed.

    ⚠️ Which way it can be wrong, and it is always the SAME way — LOW:

      · a charge with no price contributes kilometres to the divisor and nothing to the numerator;
      · a refuel the owner never entered does the same.

    Both are counted and said out loud, because a floor that admits it is a floor is honest and a
    floor presented as a total is the defect this card exists to avoid. Never silently completed
    with a guess: an unpriced charge is unknown, not free.

    `fuel_l_burned` is what distinguishes the two cars. None means a car with no tank, and then the
    fuel table is not read at all — not even for the stray rows a database keeps from the days its
    owner had the range-extender variant selected.

    None until something has been driven and at least one euro is known."""
    db = _get()
    basis = _km_basis(db, allow_odometer=not fuel_l_burned)
    if basis is None or basis["km"] < 0.5:
        return None
    km, since_trip = basis["km"], basis["since"]

    # "Priced" means here what it means everywhere else in Mate — `cost IS NOT NULL`, and a charge
    # that cost ZERO is priced (#218, free solar). `price_coverage` owns that rule where an AVERAGE
    # is taken; nothing is averaged here, so only its definition is borrowed, not its arithmetic.
    #
    # 🔑 …and it is counted over the window the KILOMETRES cover, which is the whole of #237. The
    # money used to be summed over the entire archive while the divisor came from the trips alone:
    # @nico89612 typed in 152 charges from before Mate was installed and read 4838.43 €/100 km —
    # months of euros over 46 km of one afternoon. `_km_basis` owns the window; here it is only
    # obeyed.
    elec_cost = 0.0
    priced_n = total_n = 0
    since_charge = None
    try:
        # Counted the way the Charges page shows them (#366): a merged group is ONE charge, priced
        # when any of its pieces carries a price — `_charge_group_stats`, the page's own rule. The
        # euros are every piece's either way; counting stored rows announced the merged piece
        # without a price of its own as a charge nobody priced ("missing 1 of 6" beside 5 shown).
        for pieces in _charges_as_shown(db.execute(
                "SELECT id, cost, ended_at, " + _merged_into_column(db) + " FROM charges "
                "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL"
                + basis["where"], (_current_vehicle_id(), *basis["params"])).fetchall()):
            total_n += 1
            priced = [c for c in pieces
                      if c["cost"] is not None and c["cost"] >= 0]   # negative is nonsense, not a discount
            if not priced:
                continue
            priced_n, elec_cost = priced_n + 1, elec_cost + sum(c["cost"] for c in priced)
            first = min(c["ended_at"] for c in priced)
            if since_charge is None or first < since_charge:
                since_charge = first
    except sqlite3.Error:
        pass

    fuel_cost, fuel_n, since_fuel = 0.0, 0, None
    if fuel_l_burned is not None:
        try:
            _ensure_fuel_purchases(db)
            for p in db.execute(
                    "SELECT total_cost, ts FROM fuel_purchases "
                    "WHERE vehicle_id = COALESCE(?, vehicle_id)",
                    (_current_vehicle_id(),)).fetchall():
                if p["total_cost"] is None or p["total_cost"] < 0:
                    continue
                # ⚠️ COUNTED, not added into the figure. Summing the purchases charged a full tank
                # to the kilometres it has not driven yet — beta #25: 60 L bought, 9.6 burned, and
                # the card read 24.18 €/100km against the Trips page's 3.87 for the same petrol,
                # i.e. 12 €/litre. The count still drives the "no refuel entered" warning and the
                # window's start date, both of which are about what Mate was TOLD.
                fuel_n += 1
                if since_fuel is None or p["ts"] < since_fuel:
                    since_fuel = p["ts"]
        except sqlite3.Error:
            pass

    # What the petrol BURNED cost — litres × the blended €/L of the tank at the time, the same
    # figure the Trips page charges per trip. Without a single refuel entered there is no €/L to
    # multiply by, so it stays 0 and `fuel_missing` says the total is a floor.
    if fuel_l_burned:
        fuel_cost = (reev_fuel_summary() or {}).get("total_cost") or 0.0

    if priced_n == 0 and fuel_n == 0:
        return None

    kwh_100km, kwh_charges, kwh_missing = _energy_balance_kwh(db, km, basis)

    per100 = 100.0 / km
    return {
        "elec_100km": round(elec_cost * per100, 2) if priced_n else None,
        "fuel_100km": round(fuel_cost * per100, 2) if fuel_n else None,
        "total_100km": round((elec_cost + fuel_cost) * per100, 2),
        # Nothing priced at all on a side that was used: the total below is missing that side whole.
        "elec_missing": total_n > 0 and priced_n == 0,
        "fuel_missing": bool(fuel_l_burned) and fuel_n == 0,
        # …and the partial case, where SOME charges carry no price. Same direction, smaller.
        "partial": priced_n > 0 and priced_n < total_n,
        "priced_charges": priced_n,
        "total_charges": total_n,
        "fuel_entries": fuel_n,
        # How many kWh those kilometres took — see `_energy_balance_kwh`. None when the balance
        # cannot be trusted, never 0.0. `kwh_missing` counts in-window sessions with no energy
        # figure: an absent reading makes the balance a FLOOR, it does not make it smaller.
        "kwh_100km": kwh_100km,
        "kwh_charges": kwh_charges,
        "kwh_missing": kwh_missing,
        "km": round(km, 1),
        # WHOSE kilometres those are. "trips" = what Mate reconstructed while it was watching;
        # "odometer" = the car's own counter, between the first and the last charge that carries
        # one. The page says it out loud rather than leaving the reader to assume, because the two
        # answer different questions and on a real B10 they are 4.4% apart (1725 km on the dial
        # against 1650 recorded over the same ten weeks).
        "basis": basis["basis"],
        # WHEN this window opens — the earliest row that feeds the figure. Silvio, 05/08: the card
        # has to say that these are Mate's kilometres since Mate started, not the car's odometer.
        # Measured on his own B10 the same day: 4803 km on the dashboard, 1877 recorded here, and
        # the first note read «diviso i 1877 km percorsi» as though the car had done that much.
        # Compared as ISO strings, which is safe because the DB is UTC everywhere by construction.
        #
        # ⚠️ It can no longer reach back BEFORE the kilometres, which is the visible half of #237:
        # a charge outside the window contributes no euros, so it cannot open a window it does not
        # pay into. `since_charge` is now already inside by construction — it is kept in the min()
        # because on the odometer basis the first charge IS the opening row.
        "since": min([s for s in (since_trip, since_charge, since_fuel) if s], default=None),
    }


def _energy_balance_kwh(db, km: float, basis: dict) -> tuple:
    """How many kWh those `km` took, as a closed-system BALANCE — never trip by trip.

    @michapr, BetaTester #25, 06/08/26, worked out on his own history and cross-checked two ways.
    His own reason for not taking the obvious road, which is also Silvio's rule for this card:

        «`reev_total_consumption()`'s `kwh_100km` looks like the obvious answer, but it's trip-only
        by construction […] it would still miss every kWh that left the pack outside of a trip.»

    Measured for #207, only 71.8% of a bill lands on a trip at all. So the window is treated as one
    system and nothing is attributed to a journey:

        consumed = (energy charged INSIDE the window) − (net change in stored energy across it)

    🔑 **The same formula is right on both cars, and that is not a coincidence.** Energy enters the
    pack from the grid and — on a range-extender — from the generator:

        Δstored = charged + generator − consumed   →   consumed = charged + generator − Δstored

    so `charged − Δstored` is what left the pack MINUS the generator's share: the grid-derived half
    alone. On a card that prices fuel separately that is precisely the number wanted — the same
    refusal to bill the tank twice that `reev_total_consumption` documents. On a BEV `generator` is
    zero and it degenerates to plain consumption. No `is_reev` branch exists here, and none is
    needed.

    The window is the one this card sums kilometres over — handed in by `_km_basis`, so the cost
    and the kWh can never again describe two different stretches of time (#237). On the trip basis
    that is the first trip's `started_at` to the last trip's `ended_at`, exactly as before; on the
    odometer basis it is the first stamped charge to the last. A charge counts only if its OWN
    window sits entirely inside — one that ends before the start, or starts after the end, has
    already been absorbed into the SoC at that boundary, and counting it would bill it twice.
    (@michapr's July 9 session, ending 17:33 before a first trip on the 10th, is exactly that case.)

    ⚠️ The estimate enters only through the SMALL term. `Δstored` is SoC × NOMINAL capacity, and an
    LFP's SoC is counted rather than measured — drift ±15%. On his window that term is 3.80 kWh
    against 63.89 charged, 6%, so even a 15% error there moves the answer under 1%. A window that
    ends much fuller or emptier than it started leans on it harder, and there is no way around that
    from the cloud.

    Returns `(kwh_100km, counted, missing)`. `kwh_100km` is None — not 0.0 — whenever the balance
    cannot be trusted: nothing charged inside the window, no SoC at a boundary, or a balance that
    comes out at or below zero. A car that drove 200 km did not use 0 kWh; printing that would be
    a wrong number wearing the confidence of a measurement.
    """
    vid = _current_vehicle_id()
    # The window comes from whoever owns the divisor (#237). Before that it was derived from the
    # trips here, independently — which was right while the euros were the only thing out of step,
    # and would have become a second bug the moment the divisor could be the odometer instead: the
    # cost over one stretch and the kWh over another, side by side under one heading.
    from_ts, to_ts, soc_from, soc_to = basis["bal"]
    if not from_ts or not to_ts or soc_from is None or soc_to is None:
        return None, 0, 0

    # Entirely inside, on both edges. ISO strings compare correctly because the DB is UTC
    # throughout by construction — the same assumption `since` above already relies on.
    try:
        rows = db.execute(
            "SELECT id, energy_added_kwh, " + _merged_into_column(db) + " FROM charges "
            " WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
            "   AND started_at >= ? AND ended_at <= ?",
            (vid, from_ts, to_ts)).fetchall()
    except sqlite3.Error:
        return None, 0, 0

    # Charges as the page shows them (#366): a merged group with a measured piece is counted, one
    # with none is missing — never one more charge than the page lists. The kWh are every piece's.
    kwh, counted, missing = 0.0, 0, 0
    for pieces in _charges_as_shown(rows):
        measured = [c["energy_added_kwh"] for c in pieces if c["energy_added_kwh"] is not None]
        if measured:
            kwh, counted = kwh + sum(measured), counted + 1
        else:
            missing += 1
    if not counted:
        return None, 0, missing

    net = soc_kwh(soc_to - soc_from)
    consumed = kwh - net
    if consumed <= 0:
        return None, counted, missing
    return round(consumed * 100.0 / km, 1), counted, missing


def _trip_blended_rate_fn():
    """Blended €/kWh-over-time lookup, built once from ALL priced charges (same basis as
    get_trip_detail's own per-trip rate) — shared by the Trips calendar and search so every
    view prices a trip identically."""
    cost_bp: dict = {}
    seen_ch: dict = {}
    for c in _get().execute(
            "SELECT vehicle_id, ended_at, start_soc, end_soc, cost, ac_energy_kwh, location_type, "
            "energy_added_kwh FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NOT NULL AND cost IS NOT NULL "
            "AND energy_added_kwh > 0 ORDER BY vehicle_id, ended_at", (_current_vehicle_id(),)).fetchall():
        seen_ch.setdefault(c["vehicle_id"], []).append(dict(c))
        cost_bp.setdefault(c["vehicle_id"], []).append(
            (c["ended_at"], _wac_blend(seen_ch[c["vehicle_id"]])))

    def _rate_at(vehicle_id, ts_utc):
        rate = None
        for ended_at, wac in cost_bp.get(vehicle_id, ()):   # ascending → last ≤ ts wins
            if ended_at <= ts_utc:
                rate = wac
            else:
                break
        return rate
    return _rate_at


def _prepared_trips(trips: list[dict]) -> list[dict]:
    """A trip list made ready to show: a trip with no readable start is left out, and the rest get local
    start/end times, the ec_pending flag (the car's own energy figure still to come, ⏳) and a private
    `_dt` (aware, local-tz datetime) for the caller's OWN day/date bucketing or filtering. What they
    cost is _localized_trips()'s to add: a list that shows none, as the Overview's, takes this alone,
    since pricing replays the whole charge history."""
    ec_on = get_setting("ec_trip_energy_enabled", "1") == "1"
    ec_cutoff = get_setting("ec_trip_since", "")
    now_ts = datetime.now(timezone.utc).timestamp()
    zone = _local_tz()          # once for the whole list, not once per trip
    out = []
    for t in trips:
        if not t.get("started_at"):
            continue
        dt = _local_dt(t["started_at"], zone)
        if dt is None:
            continue
        ee = _trip_epoch(t.get("ended_at")) if t.get("ended_at") else None
        t["ec_pending"] = bool(
            ec_on and not t.get("ec_stable") and ec_cutoff
            and t["started_at"] >= ec_cutoff
            and ee and (now_ts - ee) < 6 * 3600)
        t["started_at"] = dt.isoformat()
        t["ended_at"] = _local_iso(t.get("ended_at"), zone)
        t["_dt"] = dt
        out.append(t)
    return _clear_cloud_pending(out)


def _localized_trips(trips: list[dict]) -> list[dict]:
    """_prepared_trips() plus `cost`, shared by the Trips calendar, search, Statistics and the Monthly
    Report: the electric cost of the trip, priced the SAME way the trip detail prices it so every page
    agrees. On a REEV that is the depleting PAID STOCK (reev_trip_electric_cost, generator kWh free); on
    a BEV it is efficiency × distance × the blended €/kWh in effect AT the trip's time (_wac_blend),
    unchanged."""
    trips = list(trips)                                        # read twice: for its UTC starts, then prepared
    utc_start = {id(t): t.get("started_at") for t in trips}   # the rate is looked up in UTC, as stored
    out = _prepared_trips(trips)
    rate_at = _trip_blended_rate_fn()
    reev_costs = _reev_electric_cost_by_trip()   # {} on a BEV → the BEV branch below runs unchanged
    for t in out:
        if reev_costs:
            # REEV: the electric cost from the depleting PAID STOCK the trip detail uses, so list,
            # calendar, Statistics and Report all agree — and generator kWh come out free (already
            # paid in litres). See _paid_stock_replay / reev_trip_electric_cost.
            t["cost"] = reev_costs.get(t["id"], 0.0)
        else:
            # BEV: the blended €/kWh — every kWh in the pack has an invoice. UNCHANGED from before.
            km = t.get("distance_km") or 0
            eff = t.get("efficiency_kwh_100km")
            energy = (t["energy_kwh"] if t.get("energy_source") else ((eff * km / 100) if (eff and km) else 0))
            rate = rate_at(t.get("vehicle_id"), utc_start[id(t)]) if energy else None
            t["cost"] = (energy * rate) if (energy and rate) else 0
    return out


def _totals_node() -> dict:
    return {"count": 0, "cloud_zero_count": 0, "km": 0.0, "regen": 0.0, "cost": 0.0, "fuel_l": 0.0,
            "_eff_wsum": 0.0, "_eff_wdist": 0.0, "_ec_kwh": 0.0, "_ec_km": 0.0, "_kwh": []}


def _totals_add(node: dict, trip: dict) -> None:
    """Fold one trip into a totals node. Efficiency is a DISTANCE-WEIGHTED mean, never a plain
    average of the per-trip figures — a 2 km hop and a 200 km drive must not count the same."""
    figured = not zero_unvouched(trip)
    if trip.get("energy_source"):
        trip = dict(trip, ec_kwh=trip["energy_kwh"])
    km = trip.get("distance_km") or 0
    eff = trip.get("efficiency_kwh_100km") if figured else None
    node["count"] += 1
    node["cloud_zero_count"] = node.get("cloud_zero_count", 0) + int(bool(trip.get("cloud_zero_segment")))
    node["km"] = round(node["km"] + km, 2)
    node["regen"] = round(node["regen"] + (trip.get("regen_kwh") or 0), 3)
    # `cost_total`, not `cost`: the latter is the ELECTRIC line by design (see get_trip_detail — the
    # petrol is a field of its own so every existing reader keeps the meaning it had). Folding the
    # electric half alone gave @michapr a 28 July of "129 km · 8.3 L · 0.08 €" and a July strip of
    # "416 km · 9.6 L · 9.02 €" (beta #11): his generator drives carry no efficiency, so they have no
    # electric cost at all, and the tank they emptied was in no total. On a BEV `fuel_cost` is None,
    # so `cost_total` IS `cost` and nothing moves.
    node["cost"] = round(node["cost"] + (trip.get("cost") or 0)
                         + (trip.get("fuel_cost") or 0), 2)
    # The petrol half, for a range-extender. Straight off the trip, which get_trips already worked
    # out through _reev_trip_fuel — the one reader — so the day line, the month line and the drawer
    # header cannot drift from the trips they are made of (@michapr, BetaTester #11: "missing the
    # data still here: at the top of calendar and at the top of the trips").
    node["fuel_l"] = round(node["fuel_l"] + (trip.get("fuel_used_l") or 0), 3)
    # The battery's own drop, kept as PERCENT so the pack capacity is read once per node instead of
    # once per trip. Seals into kwh_100km — the electric figure over ALL the kilometres, the same
    # ones the litres above are divided by. `avg_eff` cannot do that job on a range-extender: Mate
    # stores no efficiency for a generator trip, so it covers the battery-driven half alone and the
    # strip printed two "per 100 km" figures on different distances (@michapr, beta #11 and #24).
    # The electric side, from `ec_kwh` — what the car METERED leaving the battery, and what the money
    # beside it is billed on (reev_trip_electric_cost draws the paid stock down by exactly this).
    # ⚠️ Not ΔSoC, which is what this used at first: on a series hybrid the generator refills the pack
    # mid-drive, so the net SoC change is not the motor's appetite, and a consumption pill computed
    # that way sat next to a cost computed another way — a third basis in one row (@michapr, beta #11:
    # "3.2 kWh/100km" shown against the 2.71 his own getEC figures give).
    # ⚠️ And not `ec_driving` either. Silvio's rule, 05/08/26: always the TOTAL energy, exactly as a
    # BEV is treated. The driving share is never the figure to show.
    # ⚠️ Its OWN distance, not `node["km"]`. getEC is not on every trip — it arrives with a later poll
    # and is missing outright on anything Mate recorded before the feature existed. On the real B10
    # here that is 123 trips of 323, 1016 km of 1824: dividing the kWh we do have by every kilometre
    # driven would have printed a consumption not far off HALF the truth, and printed it in confident
    # black and white. A missing signal is not a zero → [[signal-absent-is-not-signal-zero]].
    _ec = trip.get("ec_kwh") if figured else None
    if (_ec is not None) and km > 0:
        node["_ec_kwh"] += _ec
        node["_ec_km"] += km
    if (eff is not None) and km > 0:
        node["_eff_wsum"] += km * eff
        node["_eff_wdist"] += km
    node["_kwh"].append(trip_energy_used(trip))


def _totals_seal(node: dict) -> dict:
    """Turn the running weights into avg_eff and drop them. Call once per node."""
    node["avg_eff"] = round(node["_eff_wsum"] / node["_eff_wdist"], 1) if node["_eff_wdist"] > 0 else None
    # Energy Used's rule, trip by trip, so the months add up to what Statistics gives for all of them.
    node["kwh_used"] = energy_used_total(node["_kwh"])
    # Over ALL the kilometres, like the car's own figure and every other L/100 km in Mate since
    # BetaTester #23 — not over the ones the generator ran.
    node["fuel_l_100km"] = (round(node["fuel_l"] / node["km"] * 100, 1)
                            if node["fuel_l"] > 0 and node["km"] > 0.5 else None)
    # …and the electric side, over the kilometres getEC actually covers — which is NOT the fuel
    # denominator above. Litres come off a gauge every trip has; getEC is a reading that can be
    # absent, so the two figures on this strip are honest about different distances rather than one
    # of them being quietly diluted. Only produced when something actually came out of the pack; a
    # range-extender day driven entirely on the generator has no electric figure to show rather than
    # a zero.
    # ONE guard, not two: an earlier version had a second `> 0` test saying the same thing, and a
    # mutation that removed either survived every test — there was no behaviour between them.
    _ec, _ec_km = node["_ec_kwh"], node["_ec_km"]
    node["kwh_100km"] = (round(_ec / _ec_km * 100, 1)
                         if _ec > 0 and _ec_km > 0.5 else None)
    # How much of the strip's distance that figure speaks for. The template needs it to say so when
    # the answer is "not all of it" — a consumption over 44% of the kilometres, printed beside a
    # L/100 km over all of them, is two numbers under one word if nothing marks the difference.
    node["kwh_100km_km"] = round(_ec_km, 1) if node["kwh_100km"] is not None else None
    del node["_eff_wsum"]
    del node["_eff_wdist"]
    del node["_ec_kwh"]
    del node["_ec_km"]
    del node["_kwh"]
    return node


def trips_totals(trips: list[dict]) -> dict:
    """Totals for an arbitrary set of trips — the day drawer's header (#175). Deliberately built on
    the SAME three helpers the month calendar uses: the day line and the month line sit centimetres
    apart on screen, so a second implementation of the weighted mean would eventually disagree with
    the first and the page would contradict itself."""
    node = _totals_node()
    for t in trips:
        _totals_add(node, t)
    return _totals_seal(node)


def trips_day_totals(trips: list[dict]) -> dict:
    """The day drawer's heading: `trips_totals` plus the battery the day's trips used. One function
    for both routes that render the drawer, so the heading cannot differ between them."""
    node = trips_totals(trips)
    node.update(_day_battery(trips))
    node.update(_day_drive_time(trips))
    return node


def _day_battery(trips: list[dict]) -> dict:
    """Battery over a day of localized trips: first start → last end when nothing charged between
    them, else the trips' change beside the charges'. Any reading missing → no figure."""
    out = {"soc_from": None, "soc_to": None, "soc_trips": None, "soc_charges": None}
    # A 0 km cloud segment drove nothing and has no state of charge, which would cost the day its figure.
    trips = [t for t in trips if not t.get("cloud_zero_segment")]
    if not trips:
        return out
    # By the instant: two local times in one zone compare by the wall clock, wrong in the hour the clocks go back.
    first, last = min(trips, key=lambda t: t["_dt"].timestamp()), max(trips, key=lambda t: t["_dt"].timestamp())
    # Up to the last trip's start: nothing charges while it drives, and its end may be on the car's clock.
    # julianday, not text: trips arrive in local time with an offset, charges are stored in UTC.
    charges = _get().execute(
        "SELECT start_soc, end_soc FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND ended_at IS NOT NULL AND julianday(started_at) BETWEEN julianday(?) AND julianday(?)",
        (_current_vehicle_id(), first["started_at"], last["started_at"])).fetchall()
    if not charges:
        if first.get("start_soc") is not None and last.get("end_soc") is not None:
            out.update(soc_from=first["start_soc"], soc_to=last["end_soc"])
        return out
    drives = [(t.get("start_soc"), t.get("end_soc")) for t in trips]
    gains = [(c["start_soc"], c["end_soc"]) for c in charges]
    if all(a is not None and b is not None for a, b in drives + gains):
        # Each part to the tenth its row prints, so the heading is what the rows add up to.
        out.update(soc_trips=round(sum(round(b, 1) - round(a, 1) for a, b in drives), 1),
                   soc_charges=round(sum(round(b, 1) - round(a, 1) for a, b in gains), 1))
    return out


def _day_drive_time(trips: list[dict]) -> dict:
    """Minutes driven over a day of trips, by the Statistics rule: a reconstructed segment's duration is
    the offline gap it was found across, not driving. Counted per stored segment, as Statistics counts,
    because a merged trip can hold both kinds. A driven segment without a duration → no figure."""
    out = {"drive_min": None, "drive_time_excluded": 0}
    ids = [t["id"] for t in trips]
    if not ids:
        return out
    marks = ",".join("?" * len(ids))
    # By the trips shown, not by date: a merged trip's later segment can fall on the next day.
    segments = _get().execute(
        "SELECT COALESCE(merged_into_id, id) AS trip, duration_min, COALESCE(reconstructed, 0) AS reconstructed "
        f"FROM trips WHERE id IN ({marks}) OR merged_into_id IN ({marks})", ids + ids).fetchall()
    driven: dict = {}
    for seg in segments:
        if not seg["reconstructed"]:
            driven.setdefault(seg["trip"], []).append(seg["duration_min"])
        elif seg["duration_min"] is not None:
            out["drive_time_excluded"] += 1
    mins = [m for group in driven.values() for m in group]
    if mins and None not in mins:
        # Whole minutes as a row prints them, a merged one summed to the tenth first: without
        # reconstructed segments the heading is what the rows add up to.
        out["drive_min"] = sum(round(round(sum(group), 1)) for group in driven.values())
    return out

def get_trips_calendar_month(year: int, month: int) -> dict:
    """Per-day totals for the Viaggi calendar's Month view: session count, distance, regen
    and derived cost for each day of `year`/`month` (local time), plus the month's own
    total. Mirrors get_charges_calendar_month; the day's actual trips are fetched lazily
    (see get_trips_calendar_day) only when a cell is clicked."""
    trips = _localized_trips(get_trips(limit=1_000_000))
    days: dict[int, dict] = {}
    total = _totals_node()
    for t in trips:
        dt = t["_dt"]
        if dt.year != year or dt.month != month:
            continue
        d = days.setdefault(dt.day, _totals_node())
        for node in (d, total):
            _totals_add(node, t)
    for node in list(days.values()) + [total]:
        _totals_seal(node)
    return {"year": year, "month": month, "days": days, "total": total}


def get_trips_calendar_day(year: int, month: int, day: int, to_day: "int | None" = None) -> list[dict]:
    """The trip_row.html-ready trips for ONE calendar day, or for `day`..`to_day` of the month —
    backs the Month view's day drawer, most-recent-first."""
    last = to_day or day
    trips = _localized_trips(get_trips(limit=1_000_000))
    trips = [t for t in trips if t["_dt"].year == year and t["_dt"].month == month and day <= t["_dt"].day <= last]
    trips.sort(key=lambda t: t["started_at"], reverse=True)
    return trips


def search_trips(text: str = "", date_from: str = "", date_to: str = "",
                  km_min: "float | None" = None, km_max: "float | None" = None,
                  eff_min: "float | None" = None, eff_max: "float | None" = None,
                  duration_min: "float | None" = None, duration_max: "float | None" = None,
                  drive_mode: str = "") -> list[dict]:
    """Flat, most-recent-first list of trips matching ALL given filters — the Viaggi search
    bar. `text` matches the note or a place the trip started or ended at, its name or its full
    address (substring, case-insensitive; see trip_places); `drive_mode` is
    comfort/normal/sport (#107); the km/efficiency/duration filters are inclusive ranges;
    `date_from`/`date_to` are inclusive "YYYY-MM-DD" LOCAL calendar dates."""
    trips = _localized_trips(get_trips(limit=1_000_000))
    trip_places(trips)
    q = (text or "").strip().lower()
    dm = (drive_mode or "").strip().lower()
    try:
        d_from = date.fromisoformat(date_from) if date_from else None
    except ValueError:
        d_from = None
    try:
        d_to = date.fromisoformat(date_to) if date_to else None
    except ValueError:
        d_to = None
    out = []
    for t in trips:
        if q and q not in t["search_text"].lower():
            continue
        if dm and (t.get("drive_mode") or "").lower() != dm:
            continue
        km = t.get("distance_km") or 0
        if km_min is not None and km < km_min:
            continue
        if km_max is not None and km > km_max:
            continue
        eff = t.get("efficiency_kwh_100km")
        if eff_min is not None and (eff is None or eff < eff_min):
            continue
        if eff_max is not None and (eff is None or eff > eff_max):
            continue
        dur = t.get("duration_min") or 0
        if duration_min is not None and dur < duration_min:
            continue
        if duration_max is not None and dur > duration_max:
            continue
        day_ = t["_dt"].date()
        if d_from and day_ < d_from:
            continue
        if d_to and day_ > d_to:
            continue
        out.append(t)
    out.sort(key=lambda t: t["started_at"], reverse=True)
    return out


def get_trip_years() -> list[int]:
    """Distinct years (local time, most recent first) with at least one trip — populates
    the Viaggi calendar's year-jump pills with only years the user actually has data for."""
    # The timestamps alone answer this. Asking `get_trips` for them ran the whole pipeline —
    # cloud-energy matching, the getEC columns, the per-trip cost — for a set of years: 80.5 ms on
    # a real database, four times that on an add-on, on every open of the Trips page.
    # 🔴 Not `strftime('%Y')` in SQL: the column is UTC and these are LOCAL years, so a drive at
    # 23:30 on 31 December belongs to the next one. → tests/test_the_year_pills_do_not_load_every_trip.py
    zone = _local_tz()
    years = set()
    try:
        rows = _get().execute(
            "SELECT started_at FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND started_at IS NOT NULL", (_current_vehicle_id(),)).fetchall()
    except sqlite3.OperationalError:
        return []
    for row in rows:
        dt = _local_dt(row["started_at"], zone)
        if dt:
            years.add(dt.year)
    return sorted(years, reverse=True)


def get_trip_local_date(trip_id: int) -> "date | None":
    """The local calendar date a trip falls on, or None if it doesn't exist — used to open
    the Viaggi calendar on the right month when following a ?highlight=<id> link."""
    row = _get().execute("SELECT started_at FROM trips WHERE id=?", (trip_id,)).fetchone()
    if not row or not row["started_at"]:
        return None
    dt = _local_dt(row["started_at"])
    return dt.date() if dt else None


def get_trips_grouped() -> list[dict]:
    """Return trips nested as year → month → day for the sidebar tree view."""
    trips = get_trips()
    _zone = _local_tz()          # once for the tree, not once per trip
    from collections import OrderedDict

    def _node(label):
        return {"label": label, "km": 0, "count": 0, "regen": 0.0, "cost": 0.0,
                "_eff_wsum": 0.0, "_eff_wdist": 0.0, "avg_eff": None}

    def _add(node, km, eff, regen, cost):
        node["km"]    = round(node["km"] + km, 2)
        node["count"] += 1
        node["regen"] = round(node["regen"] + (regen or 0), 3)
        node["cost"]  = round(node["cost"] + (cost or 0), 2)
        if eff and km > 0:
            node["_eff_wsum"]  += km * eff
            node["_eff_wdist"] += km

    def _finalize(node):
        if node["_eff_wdist"] > 0:
            node["avg_eff"] = round(node["_eff_wsum"] / node["_eff_wdist"], 1)

    lang = get_language()
    # Provisional-SoC marker per trip (same rule as get_trip_detail) so the list shows which trips are
    # still waiting for the official cloud value. Settings read once, not per trip.
    _ec_on = get_setting("ec_trip_energy_enabled", "1") == "1"
    _ec_cutoff = get_setting("ec_trip_since", "")
    _now_ts = datetime.now(timezone.utc).timestamp()
    # Cost per group = Σ per-trip cost, each at the battery's blended €/kWh AT the trip's time (#53,
    # same basis as get_trip_detail). The blend only moves when a PRICED charge ends, so build that
    # (ended_at → blended price) timeline ONCE per vehicle instead of calling blended_price_at per trip.
    _cost_bp: dict = {}
    _seen_ch: dict = {}
    for _c in _get().execute(
            "SELECT vehicle_id, ended_at, start_soc, end_soc, cost, ac_energy_kwh, location_type, "
            "energy_added_kwh FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NOT NULL AND cost IS NOT NULL "
            "AND energy_added_kwh > 0 ORDER BY vehicle_id, ended_at", (_current_vehicle_id(),)).fetchall():
        _seen_ch.setdefault(_c["vehicle_id"], []).append(dict(_c))
        _cost_bp.setdefault(_c["vehicle_id"], []).append(
            (_c["ended_at"], _wac_blend(_seen_ch[_c["vehicle_id"]])))

    def _rate_at(vehicle_id, ts_utc):
        """Blended €/kWh in effect at ts_utc = the last breakpoint whose charge ended at/before it."""
        rate = None
        for ended_at, wac in _cost_bp.get(vehicle_id, ()):   # ascending → last ≤ ts wins
            if ended_at <= ts_utc:
                rate = wac
            else:
                break
        return rate

    years: dict = OrderedDict()
    for t in trips:
        if not t.get("started_at"):
            continue
        dt = _local_dt(t["started_at"], _zone)
        if dt is None:
            continue
        # ec_pending + cost rate must use the RAW (UTC) started_at — capture before the local rewrite.
        _raw_start = t["started_at"]
        _ee = _trip_epoch(t.get("ended_at")) if t.get("ended_at") else None
        t["ec_pending"] = bool(
            _ec_on and not t.get("ec_stable") and _ec_cutoff
            and t["started_at"] >= _ec_cutoff
            and _ee and (_now_ts - _ee) < 6 * 3600)
        # Rewrite to local-time ISO so the template (started_at[11:16]) shows local
        t["started_at"] = dt.isoformat()
        t["ended_at"] = _local_iso(t.get("ended_at"), _zone)

        yr  = dt.strftime("%Y")
        mo  = i18n.fmt_month_year(lang, dt)
        day = i18n.fmt_day_month_year(lang, dt)

        years.setdefault(yr, {**_node(yr), "months": OrderedDict()})
        years[yr]["months"].setdefault(mo, {**_node(mo), "days": OrderedDict()})
        years[yr]["months"][mo]["days"].setdefault(day, {**_node(day), "trips": []})

        years[yr]["months"][mo]["days"][day]["trips"].append(t)

        km  = t.get("distance_km") or 0
        eff = t.get("efficiency_kwh_100km")
        regen = t.get("regen_kwh") or 0
        energy = (eff * km / 100) if (eff and km) else 0
        rate = _rate_at(t.get("vehicle_id"), _raw_start) if energy else None
        cost = (energy * rate) if (energy and rate) else 0
        for node in [years[yr], years[yr]["months"][mo], years[yr]["months"][mo]["days"][day]]:
            _add(node, km, eff, regen, cost)

    # Compute weighted avg efficiency for every node
    for yr_node in years.values():
        _finalize(yr_node)
        for mo_node in yr_node["months"].values():
            _finalize(mo_node)
            for day_node in mo_node["days"].values():
                _finalize(day_node)

    return list(years.values())


def get_trips_summary() -> dict:
    """Grand totals for the trips dashboard hero (no extra polling — pure SQL).

    Values are returned RAW, with no rounding — the template decides how to
    display them. avg_eff is a weighted mean (an inherently fractional ratio)."""
    db = _get()
    r = db.execute(
        """SELECT SUM(CASE WHEN merged_into_id IS NULL THEN 1 ELSE 0 END) AS n,
                  COALESCE(SUM(distance_km), 0)              AS km,
                  COALESCE(SUM(regen_kwh), 0)                AS regen,
                  SUM(distance_km * efficiency_kwh_100km)    AS eff_wsum,
                  SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL
                           THEN distance_km END)             AS eff_wdist
           FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL""",
        (_current_vehicle_id(),)
    ).fetchone()
    return _ev_energy_summary({
        "cloud_zero_count": sum(1 for row in db.execute(
            "SELECT id FROM trips t WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "AND ended_at IS NOT NULL AND merged_into_id IS NULL AND distance_km=0 "
            "AND NOT EXISTS (SELECT 1 FROM trips c WHERE c.merged_into_id=t.id)",
            (_current_vehicle_id(),)) if row[0] in _cloud_trip_ids(db)),
        "count":    r["n"],
        "km":       r["km"] or 0,
        "regen":    r["regen"] or 0,
        "avg_eff":  (r["eff_wsum"] / r["eff_wdist"]) if r["eff_wdist"] else None,
    })


def get_first_trip_date() -> Optional[str]:
    """Earliest trip date (YYYY-MM-DD, local) — the lower bound for the 'all-time' EC window on the
    Trips page. None if there are no trips yet."""
    db = _get()
    r = db.execute("SELECT MIN(started_at) AS m FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
                   "AND started_at IS NOT NULL", (_current_vehicle_id(),)).fetchone()
    if not r or not r["m"]:
        return None
    return (_local_iso(r["m"]) or r["m"])[:10]


def get_first_trip_ts() -> Optional[int]:
    """Epoch seconds of the earliest recorded trip's start — the lower bound of Mate's LOCAL trip
    coverage. Cloud getEC windows can reach back to the car's first day (long before Mate was
    installed), so callers pairing local trip totals with a getEC total use this to detect when
    the two do NOT cover the same span (GitHub #105). None if there are no trips yet."""
    db = _get()
    r = db.execute("SELECT MIN(started_at) AS m FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
                   "AND started_at IS NOT NULL", (_current_vehicle_id(),)).fetchone()
    dt = _local_dt(r["m"]) if r else None
    return int(dt.timestamp()) if dt else None


def _wac_blend(charges) -> Optional[float]:
    """Weighted-average-cost blended €/kWh of the battery after a chronological list of PRICED
    charges (GitHub #53). Pure (no DB) so it's simulation/unit-testable: each item is a dict with
    start_soc, end_soc, cost, ac_energy_kwh, location_type, energy_added_kwh.

    Model: the battery is ONE reservoir at a blended price; only a charge moves the price,
    consumption never does → replay the charges, anchoring the mix on each charge's SoC. Capacity
    CANCELS out (SoC ratios), so this is capacity-free and robust to SoH error. Update per charge:

        p' = (start_soc·p + (end_soc − start_soc)·rate) / end_soc

    where rate = the FULL cost paid ÷ the energy that actually REACHED THE BATTERY
    (`energy_added_kwh`). Bootstrap: the first priced charge sets p to its own rate (the pre-existing
    energy is valued at the first thing we can measure). Unconfirmed charges (cost=NULL) are simply
    ABSENT from this list → carry-forward, i.e. the blend is unchanged across them — Mate's framework
    rule "no cost until confirmed, HOME excluded".

    ⚠️ A charge that cost ZERO is NOT one of those. `cost=0.0` is only ever written deliberately —
    the #120 free mark (own solar), the FREE type, a band priced at 0, a manual 0 — while an unknown
    price is `cost=NULL` (`compute_cost` returns None, never 0, when no tariff applies). The guard
    here used to drop `rate <= 0`, so free energy really sitting in the pack left the blend at the
    last PAID rate: @oenukr charged from his roof and Mate billed his trips more than he had ever
    spent (#218). Zero is a price. Only a NEGATIVE rate is nonsense and still skipped.

    ⚠️ The divisor used to be `_billed_kwh`, which for a HOME charge with a wallbox reading is the
    METER's AC kWh. That priced battery energy at the wall's rate, so the 8-15% the on-board charger
    turns into heat — real money, off your bill — landed on no trip at all and the trip costs summed
    to LESS than what was spent. A trip consumes what is in the pack, so that is what has to be
    divided into. Only home-with-wallbox charges were ever affected: every other charge already had
    the meter and the battery agreeing, because there is no meter (Silvio's call, 31/07/26).
    `_billed_kwh` is a different question and keeps its own answer — the per-charge card, the period
    totals and the €/kWh on the Charges page show what the CHARGER billed (meter, or the figure the
    owner typed from its display). This one divides by what reached the battery, because that is
    what a trip consumes.
    """
    p = None
    for c in charges:
        ss, es = c.get("start_soc"), c.get("end_soc")
        if ss is None or es is None or es <= 0 or es <= ss:
            continue                         # need a real SoC rise to weight the mix
        basis = c.get("energy_added_kwh")
        cost = c.get("cost")
        if cost is None or not basis or basis <= 0:
            continue                         # unpriced → must not move the blend
        rate = cost / basis
        if rate < 0:
            continue                         # below zero is not a price anyone paid → nonsense
        p = rate if p is None else (ss * p + (es - ss) * rate) / es
    return p


def _priced_charge_groups(vehicle_id: int, extra_sql: str = "", params: tuple = ()) -> list[dict]:
    """Le ricariche PREZZATE di un'auto, con i pezzi di una sessione unita **già ricomposti**.

    Chi accoppia il costo di una riga con l'energia della stessa riga non può leggere le righe
    grezze. Quando un gruppo unito è prezzato da un totale a mano — o da un lordo digitato (#222) —
    `update_charge_type` lascia tutti gli euro sul padre e scrive `cost=NULL` sui figli, di
    proposito: quel prezzo appartiene al GRUPPO. Un lettore che filtrava `cost IS NOT NULL` buttava
    via i figli e divideva il totale del gruppo per i soli kWh del padre. Misurato: 10 + 5 kWh
    pagati 6,00 € davano **0,60 €/kWh invece di 0,40**, e da lì ogni viaggio successivo veniva
    prezzato al 50% in più.

    La ricomposizione è quella di `_charge_group_stats`, la stessa che disegna la pagina Ricariche:
    UNA somma sola, letta da due parti. Sommarli una seconda volta qui sarebbe stato il difetto di
    stanotte da capo. → [[feedback-gate-a-feature-find-every-copy]]

    🔑 Il filtro sul prezzo si applica DOPO la ricomposizione: un figlio senza costo non è una
    ricarica non prezzata, è mezzo gruppo.

    ⚠️ Le colonne facoltative si chiedono PRIMA di nominarle: su un archivio non ancora migrato non
    esistono, e una lettura che le nomina comunque fa cadere la pagina invece di mostrare un dato in
    meno. Senza unione non c'è niente da ricomporre e si torna alle righe grezze."""
    db = _get()
    unite = _charges_have_merge(db)
    campi = ["id", "started_at", "ended_at", "start_soc", "end_soc", "cost", "ac_energy_kwh",
             "location_type", "energy_added_kwh", "max_power_kw", "charge_type"]
    if _charges_have_gross(db):
        campi.append("gross_kwh")
    if unite:
        campi.append("merged_into_id")
    rows = [dict(r) for r in db.execute(
        f"SELECT {', '.join(campi)} FROM charges WHERE vehicle_id = ? AND ended_at IS NOT NULL "
        f"{extra_sql} ORDER BY ended_at", (vehicle_id, *params)).fetchall()]
    if not unite:
        return [r for r in rows
                if r.get("cost") is not None and (r.get("energy_added_kwh") or 0) > 0]
    figli: dict = {}
    for r in rows:
        if r.get("merged_into_id"):
            figli.setdefault(r["merged_into_id"], []).append(r)
    fuori = []
    for r in rows:
        if r.get("merged_into_id"):
            continue                                  # arriva dentro il suo gruppo
        g = _charge_group_stats(r, figli.get(r["id"], []))
        if g.get("cost") is not None and (g.get("energy_added_kwh") or 0) > 0:
            fuori.append(g)
    return fuori


def blended_price_at(vehicle_id: int, ts: str) -> Optional[float]:
    """Blended €/kWh of the battery (WAC, #53) for `vehicle_id` at instant `ts` — the price in
    effect for a trip starting then, set by every PRICED charge that ended at/before `ts`. None until
    the first priced charge (early trips stay uncosted, as today). Recomputed from history each call
    (no stored state) → self-corrects the moment a charge's cost is assigned/edited."""
    return _wac_blend(_priced_charge_groups(vehicle_id, "AND ended_at <= ?", (ts,)))


def current_blended_price() -> Optional[float]:
    """The blend RIGHT NOW — the €/kWh of the energy sitting in the battery at this moment (#200).

    Same number `blended_price_at` gives a trip, read at `now` instead of at the trip's start: the
    rate the next trip will be costed at. Asked for by @riri19, who could see a trip's cost in € but
    not the price behind it, and had to work backwards by hand to check it.

    A helper rather than the call inlined, because the Overview's battery card is rendered from TWO
    routes — the page itself and `/api/status-card`, which replaces it on the live refresh. One of
    them missing this would make the figure vanish a few seconds after the page loads.
    """
    return blended_price_at(_current_vehicle_id(), datetime.now(timezone.utc).isoformat())


def _paid_stock_replay(events, capacity_kwh: float) -> list[dict]:
    """REEV — replay of (priced charges, trip draws) in time order, returning what each draw COST.

    The battery of a range-extender takes energy from TWO sources but money from ONE. The socket
    adds kWh *and* euros. The generator adds kWh only: those kWh were already paid for **in litres**,
    on the very trip that burned them (see `_reev_trip_fuel`), so charging for them again would bill
    the same petrol twice. Hence the generator never appears in this replay — it shows up only
    through its consequence, that a draw can be LARGER than the paid stock left. The excess is free.

    A DEPLETING STOCK, not a blended price. `_wac_blend` gives a €/kWh that charges raise and nothing
    ever consumes, which is right on a BEV (every kWh in the pack has an invoice) and wrong here: a
    REEV owner who charges once a month would pay grid rate for a month of generator kWh. Worse, a
    blend leaves an exponential tail that keeps billing bought energy after it is gone — 28 kWh
    bought, 10 a day: on day three they are finished, full stop, not 0.44 then 0.15 then 0.05.
    First-in-first-out is also the PHYSICAL order: the car empties the pack and only then fires the
    generator, so the accounting order and the car's behaviour are the same order.

    Each event is a dict: {"kind": "charge"|"draw", "id", "kwh", "cost", "start_soc"}. Pure (no DB)
    like `_wac_blend`, so it can be simulated and unit-tested. Returns one row per draw with
    paid_kwh / free_kwh / cost / rate.
    """
    qp = v = 0.0            # kWh bought at the socket still in the pack, and what they cost
    out = []
    for e in events:
        if e.get("kind") == "charge":
            # Re-anchor to the pack's REAL content. Between charges the pack also loses energy that
            # is not a trip draw — vampire drain, preconditioning, climate while parked (beta #18
            # michapr: 1.6% burned standing still). Without this the paid stock would never shrink
            # for those and would leave behind kWh that were paid for but no longer exist.
            ss = e.get("start_soc")
            if ss is not None and capacity_kwh:
                anchor = soc_kwh(max(0.0, ss), capacity_kwh)
                if anchor < qp:
                    v = v * (anchor / qp) if qp > 0 else 0.0
                    qp = anchor
            kwh, cost = e.get("kwh") or 0.0, e.get("cost")
            if kwh > 0 and cost is not None and cost > 0:
                qp += kwh
                v += cost
            continue
        draw = max(0.0, e.get("kwh") or 0.0)
        paid = min(draw, qp)
        cost = paid * (v / qp) if qp > 0 else 0.0
        qp -= paid
        v = max(0.0, v - cost)          # float drift must never leave a negative balance behind
        out.append({"id": e.get("id"), "draw_kwh": round(draw, 3),
                    "paid_kwh": round(paid, 3), "free_kwh": round(draw - paid, 3),
                    "cost": round(cost, 4), "rate": round(cost / paid, 4) if paid > 0 else 0.0})
    return out


def _reev_stock_rows(vehicle_id) -> list[dict]:
    """Replay a REEV's whole history — every priced charge and every trip draw, in time order — and
    return the per-draw paid-stock rows (`_paid_stock_replay`). Shared by `reev_trip_electric_cost`
    (one trip, the detail) and `_reev_electric_cost_by_trip` (the whole list, for `_localized_trips`),
    so the single-trip price and the list/Report price can never come from two different replays."""
    cap = get_battery_capacity_kwh()
    db = _get()
    # Gruppi ricomposti, non righe grezze: un gruppo unito prezzato da un totale a mano tiene tutti
    # gli euro sul padre e `cost=NULL` sui figli, quindi filtrare le righe su `cost IS NOT NULL`
    # faceva entrare nella scorta il costo INTERO con i kWh di UN pezzo solo. Gli euro tornavano
    # comunque (la scorta li consuma tutti) ma i primi prelievi venivano pagati troppo e i kWh
    # comprati dei pezzi scartati finivano contati come energia gratis del generatore.
    charges = [{"ts": g["ended_at"], "kwh": g["energy_added_kwh"], "cost": g["cost"],
                "start_soc": g["start_soc"]}
               for g in _priced_charge_groups(vehicle_id)]
    trips = db.execute(
        "SELECT id, ended_at ts, ec_kwh, ec_stable, start_soc, end_soc FROM trips "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL AND merged_into_id IS NULL",
        (vehicle_id,)).fetchall()

    events = [{"kind": "charge", "ts": r["ts"], "kwh": r["kwh"], "cost": r["cost"],
               "start_soc": r["start_soc"]} for r in charges]
    for r in trips:
        if r["ec_kwh"] and r["ec_stable"]:
            draw = r["ec_kwh"]
        elif r["start_soc"] is not None and r["end_soc"] is not None:
            draw = soc_kwh(r["start_soc"] - r["end_soc"], cap)
        else:
            draw = 0.0
        events.append({"kind": "draw", "ts": r["ts"], "id": r["id"], "kwh": max(0.0, draw)})

    # A charge and a trip can share a timestamp only by accident; when they do, settle the charge
    # first — you cannot spend energy that arrives in the same instant.
    events.sort(key=lambda e: (e["ts"] or "", 0 if e["kind"] == "charge" else 1))
    return _paid_stock_replay(events, cap)


def reev_trip_electric_cost(vehicle_id: int, trip_id: int) -> Optional[dict]:
    """REEV — what the electricity of ONE trip cost, from the depleting paid stock.

    Replays every priced charge and every trip draw in time order (`_paid_stock_replay`) and returns
    this trip's row: {paid_kwh, free_kwh, cost, rate}. None when the car isn't a range-extender, or
    when this trip has no draw to price.

    The draw is `ec_kwh` — the energy the car itself metered leaving the battery — falling back to
    the SoC drop when the cloud hasn't locked a value. On a REEV that fallback is the weaker of the
    two: mid-drive the generator refills the pack, so the SoC drop is a NET figure and understates
    what actually came out (see the note on `_reev_trip_elec`).

    The stock is measured in the DC kWh that reached the pack (`energy_added_kwh`) against the FULL
    cost paid — it has to be an amount the pack can actually hold, and it is what makes "billed +
    left over == spent" come out exact. `_wac_blend` divides on the same basis since 31/07/26, so
    the two agree and the same charge prices a REEV trip and a BEV trip identically.

    Recomputed from history on each call, no stored counter — same reason as `blended_price_at`:
    correct a charge's price months later and every trip after it re-derives itself.
    """
    if not is_reev_car():
        return None
    for row in _reev_stock_rows(vehicle_id):
        if row["id"] == trip_id:
            return row
    return None


def _reev_electric_cost_by_trip() -> dict:
    """{trip_id: electric €} from ONE paid-stock replay — the batch twin of `reev_trip_electric_cost`,
    so `_localized_trips` prices a REEV's whole list from the SAME depleting stock the trip detail
    uses, in O(history) instead of O(trips × history). Returns {} on a BEV — which is exactly what
    keeps the BEV branch of `_localized_trips` on `_wac_blend`, byte-for-byte unchanged."""
    if not is_reev_car():
        return {}
    return {row["id"]: row["cost"] for row in _reev_stock_rows(_current_vehicle_id())
            if row.get("id") is not None}


def _fuel_wac_blend(purchases, tank_l: float = _REEV_TANK_L) -> Optional[float]:
    """Weighted-average-cost blended €/L of the tank after a chronological list of refuels — the FUEL
    twin of _wac_blend (#53). Pure (no DB) so it's simulation/unit-testable — hence `tank_l` as an
    argument rather than a lookup. Each item is a dict with fuel_before_pct (tank % just before this
    refuel), liters (added), price_per_l (€/L paid).

    Same reservoir model as the battery: the tank is ONE blend, only a refuel moves the price and
    driving never does. Each refuel mixes the RESIDUAL (fuel_before_pct, at the running blend) with the
    ADDED litres (as a % of the tank, liters/50·100, at the paid rate):

        p' = (fs·p + add_pct·rate) / (fs + add_pct)

    Litres CANCEL (fuel-% ratios) so it's tank-size-free. Bootstrap: the first refuel sets the blend to
    its own €/L (pre-existing fuel is valued at the first thing we can price). A refuel whose residual
    is unknown (fuel_before_pct=None — e.g. no car data before it) can't weight the mix → it only
    bootstraps if it's the first, else carries the blend forward unchanged."""
    p = None
    for pur in purchases:
        rate = pur.get("price_per_l")
        liters = pur.get("liters")
        if rate is None or rate <= 0 or not liters or liters <= 0:
            continue                         # unpriced / empty → can't price, must not move the blend
        fs = pur.get("fuel_before_pct")
        if fs is None or fs < 0:
            if p is None:
                p = rate                     # first refuel, unknown residual → bootstrap to its rate
            continue                         # else carry-forward (an unknown residual can't weight)
        add_pct = liters / tank_l * 100.0
        p = rate if p is None else (fs * p + add_pct * rate) / (fs + add_pct)
    return p


def _trip_fuel_rate_fn():
    """Blended €/L-over-time lookup, built ONCE from every refuel — the fuel twin of
    `_trip_blended_rate_fn`, and for the same reason: `fuel_blended_price_at` replays the whole
    history on each call, which is fine for one trip detail and quadratic down a 500-trip list.

    Exists because the day and month totals were showing the ELECTRIC half of a range-extender's
    bill: the trips the calendar folds carried `fuel_used_l` and no price to multiply it by, since
    nobody computed one outside the detail page (@michapr, beta #11 — "8.3 litres ... should be more
    as 0.05€"). Returns (vehicle_id, ts) → €/L, or None before that car's first logged refuel."""
    seen: dict = {}
    time_line: dict = {}
    db = _get()
    try:
        _ensure_fuel_purchases(db)
        rows = db.execute(
            "SELECT vehicle_id, ts, fuel_before_pct, liters, price_per_l FROM fuel_purchases "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) ORDER BY vehicle_id, ts, id",
            (_current_vehicle_id(),)).fetchall()
    except sqlite3.Error:
        rows = []
    tank = reev_tank_l()
    for p in rows:
        vid = p["vehicle_id"]
        seen.setdefault(vid, []).append(dict(p))
        time_line.setdefault(vid, []).append((p["ts"], _fuel_wac_blend(seen[vid], tank)))

    def rate_at(vehicle_id, ts_utc):
        best = None
        for when, price in time_line.get(vehicle_id, ()):      # ascending → last ≤ ts wins
            if ts_utc and when <= ts_utc:
                best = price
            else:
                break
        return best
    return rate_at


def fuel_blended_price_at(vehicle_id: int, ts: str) -> Optional[float]:
    """Blended €/L of the tank (fuel WAC) for `vehicle_id` at instant `ts` — the price in effect for an
    engine-on trip starting then, set by every refuel logged at/before `ts`. None until the first
    refuel (engine trips before it stay uncosted, like the battery before its first priced charge).
    Recomputed from history each call (no stored state) → self-corrects when a refuel is added/edited.
    The FUEL twin of blended_price_at."""
    db = _conn_rw()
    try:
        _ensure_fuel_purchases(db)
        rows = db.execute(
            "SELECT fuel_before_pct, liters, price_per_l FROM fuel_purchases "
            "WHERE (vehicle_id = ? OR vehicle_id IS NULL) AND ts <= ? ORDER BY ts, id",
            (vehicle_id, ts)).fetchall()
        return _fuel_wac_blend([dict(r) for r in rows], reev_tank_l())
    finally:
        db.close()


def get_adjacent_trips(trip_id: int) -> dict:
    """{prev_id, next_id} — the top-level trip immediately before/after this one in time, for
    the trip detail page's ←/→ navigation. A merged child resolves to its parent group's
    started_at first (same as get_trip_detail): children have no place of their own in the
    Viaggi list, so stepping through them would land on a page that isn't next in that list."""
    db = _get()
    row = db.execute("SELECT id, merged_into_id FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                     (trip_id, _current_vehicle_id())).fetchone()
    if not row:
        return {"prev_id": None, "next_id": None}
    parent_id = row["merged_into_id"] or row["id"]
    parent = db.execute("SELECT started_at FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                        (parent_id, _current_vehicle_id())).fetchone()
    if not parent:
        return {"prev_id": None, "next_id": None}
    prev_row = db.execute(
        "SELECT id FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id IS NULL "
        "AND started_at < ? ORDER BY started_at DESC LIMIT 1", (_current_vehicle_id(), parent["started_at"])).fetchone()
    next_row = db.execute(
        "SELECT id FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id IS NULL "
        "AND started_at > ? ORDER BY started_at ASC LIMIT 1", (_current_vehicle_id(), parent["started_at"])).fetchone()
    return {"prev_id": prev_row["id"] if prev_row else None,
            "next_id": next_row["id"] if next_row else None}


def _trip_stop_charges(db, vehicle_id, raw_ended_at) -> list[dict]:
    """Charges during the stop right after a trip ends — what the trip's own map marks
    alongside the start/end flags. A charge belongs to THIS trip's stop if it started at/after
    the trip's end and before the next top-level trip started: nowhere else the car could have
    been charging in that window, so no separate GPS-proximity check is needed. `raw_ended_at`
    must be the UN-localized value (trips.started_at is stored the same raw way), or every
    comparison below silently misses by the local UTC offset.

    Home-wallbox charges are excluded — same _is_home_charge test the general Map's station
    cluster already uses, so a trip that simply ends back at the driver's own wallbox doesn't
    get a "charging stop" marker for parking in their own driveway."""
    if not raw_ended_at:
        return []
    nxt = db.execute(
        "SELECT MIN(started_at) AS s FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND merged_into_id IS NULL AND started_at > ?", (vehicle_id, raw_ended_at)).fetchone()
    hi = nxt["s"] if nxt and nxt["s"] else None
    q = ("SELECT id, latitude, longitude, location_name, location_url, charge_type, cost, "
         "energy_added_kwh, ac_energy_kwh, location_type, started_at, ended_at"
         + (", gross_kwh" if _charges_have_gross(db) else "") + " FROM charges "
         "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
         + ("AND merged_into_id IS NULL " if _charges_have_merge(db) else "")
         + "AND latitude IS NOT NULL AND longitude IS NOT NULL AND started_at >= ?")
    params = [vehicle_id, raw_ended_at]
    if hi:
        q += " AND started_at < ?"
        params.append(hi)
    q += " ORDER BY started_at"
    home = _learned_wallbox_location(vehicle_id)
    out = []
    for r in db.execute(q, params).fetchall():
        c = dict(r)
        # `not lat or not lon`, the SAME guard get_charging_stations uses — and it is the falsy
        # test on purpose: a charge the car reported with no GPS fix is stored as 0,0, which is
        # NOT NULL and would otherwise earn a marker in the Gulf of Guinea (measured: 5 132 km
        # from the trip it was attached to).
        if not c.get("latitude") or not c.get("longitude") or _is_home_charge(c, home):
            continue
        c["kwh"] = round(_billed_kwh(c), 2)
        c["started_at"] = _local_iso(c["started_at"])
        out.append(c)
    return out


def get_trip_detail(trip_id: int) -> Optional[dict]:
    db = _get()
    row = db.execute("SELECT * FROM trips WHERE id = ? AND vehicle_id = COALESCE(?, vehicle_id)",
                     (trip_id, _current_vehicle_id())).fetchone()
    if not row:
        return None
    # A merged child resolves to (and shows) its parent group.
    parent_id = row["merged_into_id"] or row["id"]
    trip = db.execute("SELECT * FROM trips WHERE id = ? AND vehicle_id = COALESCE(?, vehicle_id)",
                      (parent_id, _current_vehicle_id())).fetchone()
    children = _children_by_parent(db, [trip]).get(parent_id, [])
    seg_ids = _segment_ids(db, parent_id)
    ph = ",".join("?" * len(seg_ids))
    # Frozen stretches are dropped (see _trip_points) BEFORE anything else reads `positions` — so the
    # chart, the map track and the speed stats below all agree on what actually happened, instead of
    # the chart alone showing a gap while the stats stay skewed.
    positions = _trip_points(db, seg_ids)
    # Whether the chart has a real point to draw a Quota line from — checked BEFORE interpolation
    # (which needs one to fill from). A trip enriched before per-point storage existed has
    # elevation_gain_m/loss_m set but every trip_positions.elevation_m still NULL: the aggregate being
    # present must not hide the recalculate button in that case (see template).
    elevation_profile_available = any(p.get("elevation_m") is not None for p in positions)
    # elevation_m is only fetched for the DOWNSAMPLED subset the sweep queried Open-Meteo for — fill
    # the rest by interpolation so the chart draws a smooth line, not one broken at every un-sampled point.
    positions = _interpolate_elevation(positions)
    # Same solid/gap-bridge split the global Map and the report's month map use (see
    # _split_track_gaps) — a real signal-loss stretch draws dashed instead of as a solid line
    # implying an actually-driven straight path. Kept SEPARATE from `positions` itself: the
    # SoC/speed chart below indexes `positions` 1:1 by position, and rounding/regrouping it here
    # would break that alignment.
    route_segments = _split_track_gaps(positions)
    trip_d = _trip_group_stats(dict(trip), children)
    _trip_display_source(trip_d, seg_ids, _cloud_trip_ids(db),
                         set(seg_ids) if any(p.get("latitude") is not None and p.get("longitude") is not None
                                             for p in positions) else set())
    trip_d["route_segments"] = route_segments
    trip_d["elevation_profile_available"] = elevation_profile_available
    # The stops INSIDE a joined journey. The chart draws every segment's points in one row, so a
    # pause between two pieces comes out as a blank stretch identical to a signal dropout — and the
    # same chart already blanks real dropouts and cloud-cached stretches. @pdifeo (#159) asked for
    # this after we twice explained his own coffee stop as a network problem: "dal min 14 al 21 mi
    # sono fermato. Poi ho unito i viaggi."
    #
    # Each piece keeps its own start and end (a merge writes only the marker), so a pause is simply
    # the hole between one piece's end and the next one's start. Raw ISO on purpose: the chart maps
    # them onto its own time axis, and a localized string would have to be parsed back.
    _pieces = sorted([dict(trip)] + [dict(k) for k in children],
                     key=lambda r: r.get("started_at") or "")
    _pauses = []
    for _a, _b in zip(_pieces, _pieces[1:]):
        _mins = _gap_minutes(_a.get("ended_at"), _b.get("started_at"))
        if _mins is not None and _mins > 0:
            _pauses.append({"from": _a["ended_at"], "to": _b["started_at"],
                            "minutes": int(round(_mins))})
    trip_d["merge_pauses"] = _pauses
    if trip_d.get("is_merged"):
        elapsed = _gap_minutes(trip_d.get("started_at"), trip_d.get("ended_at"))
        trip_d["stop_min"] = (round(max(elapsed - (trip_d.get("duration_min") or 0), 0))
                              if elapsed is not None else None)
    # The charge(s) at THIS trip's destination — read before ended_at below is overwritten
    # with its localized form, since trips.started_at in the DB is stored raw/UTC like it is.
    trip_d["charges"] = _trip_stop_charges(db, trip["vehicle_id"], trip_d.get("ended_at"))
    trip_d["started_at"] = _local_iso(trip_d.get("started_at"))
    trip_d["ended_at"] = _local_iso(trip_d.get("ended_at"))
    # #279: the later pieces' notes print their times with the same [11:16] slice as the header, so
    # they need the same conversion — left raw, they showed UTC under a local header (@pdifeo: 05:53
    # on top, 04:04 → 04:28 below).
    for _seg in trip_d["additional_segment_notes"]:
        _seg["started_at"] = _local_iso(_seg["started_at"])
        _seg["ended_at"] = _local_iso(_seg["ended_at"])

    # #107: per-trip user note + manual driving tags — read from the parent row (the detail page
    # always shows the parent, so the note/tags saved against it are the ones edited here).
    _tp = dict(trip)
    trip_d["note"] = _tp.get("note")
    trip_d["drive_mode"] = _tp.get("drive_mode")
    trip_d["one_pedal"] = _tp.get("one_pedal")
    for _k in ("classification", "purpose", "business_partner"):     # D#513, same parent row
        trip_d[_k] = _tp.get(_k)

    # Speed stats derived from the GPS track (speed_kmh per point).
    speeds = [p["speed_kmh"] for p in positions if p["speed_kmh"] is not None]
    trip_d["max_speed_kmh"] = round(max(speeds)) if speeds else None
    # Average over moving points only (>1 km/h) so long idle stretches don't skew it.
    moving = [s for s in speeds if s > 1]
    trip_d["avg_speed_kmh"] = round(sum(moving) / len(moving)) if moving else None
    trip_d["median_speed_kmh"] = round(statistics.median(moving)) if moving else None

    # Driving and stopped are the spans after each reading, moving above walking pace or not. A span
    # counts only inside one joined piece, cut to that piece's start and end (the end can be the car's
    # clock, the readings carry ours), and when no longer than 3 usual steps (else it is a hole in the
    # recording); what no span covers is reported as unknown, never given to either.
    trip_d["driving_min"] = trip_d["stopped_min"] = trip_d["unknown_min"] = None
    bounds = {}
    for piece in _pieces:
        try:
            bounds[piece["id"]] = (datetime.fromisoformat(piece["started_at"]).timestamp(),
                                   datetime.fromisoformat(piece["ended_at"]).timestamp())
        except (TypeError, ValueError):
            continue          # a piece without an end: its spans stay unknown
    stamps = []
    for p in positions:
        try:
            stamps.append((p.get("trip_id"), datetime.fromisoformat(p["recorded_at"]).timestamp(),
                           p.get("speed_kmh")))
        except (TypeError, ValueError):
            continue
    spans = [(a[0], a[1], b[1], a[2]) for a, b in pairwise(stamps) if a[0] == b[0] and b[1] > a[1]]
    if spans and (trip_d.get("duration_min") or 0) > 0:
        limit = 3 * sorted(end - start for _, start, end, _ in spans)[len(spans) // 2]
        moving = still = 0.0
        for piece_id, start, end, kmh in spans:
            if end - start > limit or kmh is None or piece_id not in bounds:
                continue
            lo, hi = bounds[piece_id]
            cut = max(min(end, hi) - max(start, lo), 0) / 60
            if kmh > 1:
                moving += cut
            else:
                still += cut
        # Only the stored duration's rounding to a tenth of a minute can leave the cut spans above it.
        unknown = max(trip_d["duration_min"] - moving - still, 0)
        trip_d["driving_min"], trip_d["stopped_min"], trip_d["unknown_min"] = _whole_minutes(
            (moving, still, unknown), int(round(trip_d["duration_min"])))

    # Battery power at each poll: + out of the pack, − back into it (regeneration).
    powers = [p["power_kw"] for p in positions if p.get("power_kw") is not None]
    trip_d["max_power_kw"] = max(powers) if powers and max(powers) > 0 else None
    trip_d["max_regen_kw"] = -min(powers) if powers and min(powers) < 0 else None
    # The car reports only its coldest cell; its highest and lowest reading of the drive.
    temps = [p["battery_temp_c"] for p in positions if p.get("battery_temp_c") is not None]
    trip_d["battery_temp_max_c"] = max(temps) if temps else None
    trip_d["battery_temp_min_c"] = min(temps) if temps else None
    # Outside: the readings along the way (the outside-temperature switch), else the two lookups at the ends.
    outside = ([p["outside_temp_c"] for p in positions if p.get("outside_temp_c") is not None]
               or [v for v in (trip_d.get("outside_temp_start_c"), trip_d.get("outside_temp_end_c"))
                   if v is not None])
    trip_d["outside_temp_max_c"] = max(outside) if outside else None
    trip_d["outside_temp_min_c"] = min(outside) if outside else None

    # ── #18: total energy consumed + trip cost ──────────────────────────────────
    # Energy consumed = efficiency × distance / 100 (consistent with the stored efficiency).
    eff = trip_d.get("efficiency_kwh_100km")
    dist = trip_d.get("distance_km") or 0
    _select_ev_energy([trip_d])
    trip_d["energy_kwh"] = (trip_d["energy_kwh"] if trip_d.get("energy_source") else (round(eff * dist / 100, 2) if (eff and dist) else None))
    # D#512 — the same split the trip's row shows, from the readings this page already holds.
    trip_d["energy_split"] = (None if trip_d.get("efficiency_kwh_100km") is None or is_reev_car() else
                              _energy_split(db, trip["vehicle_id"], positions, trip_energy_used(trip_d), dist))
    # Samples several seconds apart miss short peaks; the car's own record of the drive does not.
    if trip_d.get("cloud_max_speed_kmh") is not None:
        trip_d["max_speed_kmh"] = round(trip_d["cloud_max_speed_kmh"])
    trip_d["max_speed_sampled"] = (trip_d.get("cloud_max_speed_kmh") is None
                                   and trip_d.get("max_speed_kmh") is not None)

    # NET change in the pack over the trip, signed — and only kept when the pack ended FULLER than it
    # started (beta #11, @michapr + @gm27271). On a range-extender the generator can put back more
    # than the motor took out; the poller computes exactly this at trip close and then discards it,
    # because a SoC-derived consumption is meaningless once the pack is being refilled mid-drive
    # (beta #10) — so the cell those two photographed was never a suppressed value, it was nothing at
    # all. Derived here from the stored SoC pair rather than kept in a column, so every trip already
    # recorded gets it without a migration.
    #
    # NOT the same quantity as energy_kwh above, and that is why it has its own label: energy_kwh is
    # the GROSS energy that left the pack (getEC, when the cloud has it), which stays positive even on
    # a trip that ended with more charge. Printing a minus sign on that one would answer the question
    # with the wrong number. Only the negative case is surfaced: where the net is positive, the
    # consumption figure beside it already says so, and two numbers under one word is its own defect.
    _s0, _s1 = trip_d.get("start_soc"), trip_d.get("end_soc")
    trip_d["battery_net_kwh"] = None
    if _s0 is not None and _s1 is not None and _s1 > _s0:
        trip_d["battery_net_kwh"] = round(soc_kwh(_s0 - _s1), 2)

    # REEV Phase C — per-trip fuel consumption from the fuel-tank % drop (signal 3235). L/100 km is over
    # the generator-on DRIVING distance (across every merged segment), not the whole trip → matches the car.
    # From the GROUP, not from `_tp` (the parent row): on a merged trip the parent is only the first
    # segment, and its tank says nothing about what the later segments burned — see beta #20.
    # 🔴 The LITRES have to come from the group too, and until 07/08/26 they did not: this call read
    # the percentages off `trip_d` (the group) and the litres off `_tp` (the parent row), one line
    # apart, against what the comment above says. `_reev_trip_fuel` PREFERS the measured litres
    # whenever they are there, so the parent's won and the group's petrol was thrown away — beta #20
    # coming back through the millilitre path added later in v2.14.1, which the percentage fix of the
    # time never covered. Measured on a merged 30 + 30 km group burning 2.9 L: the trips list said
    # 4.8 L/100km (it has always passed the group) and this page said 2.5 — the same trip, two pages,
    # two answers, exactly the disagreement @michapr opened beta #27 about. Not research-gated, so it
    # reached every range-extender owner who merges two trips. `_trip_group_stats` had the right
    # figures in `trip_d` all along.
    _fs, _fe = trip_d.get("fuel_start_pct"), trip_d.get("fuel_end_pct")
    _fbounds = db.execute(f"SELECT MIN(started_at) s, MAX(ended_at) e FROM trips WHERE id IN ({ph})",
                          seg_ids).fetchone()
    _feng = _reev_engine_on(db, trip["vehicle_id"], _fbounds["s"], _fbounds["e"])
    # The cloud's litres for THIS drive, keyed on the group's parent — the same id the trips list
    # looks up, so the two pages cannot answer differently (the defect the block above describes).
    trip_d.update(_reev_trip_fuel(_fs, _fe, dist, _feng,
                                  trip_d.get("fuel_start_l"), trip_d.get("fuel_end_l"),
                                  cloud_l=_cloud_fuel_index().get(trip["id"])))
    # REEV Phase D — the electric counterpart, from the metered getEC (driverEC) not ΔSoC. Shown
    # research-only next to the fuel so REEV testers can validate it against the car's own dashboard
    # before we ever promote it to the headline efficiency (see _reev_trip_elec).
    trip_d.update(_reev_trip_elec(_tp.get("ec_kwh"), dist, trip_d.get("engine_ran")))
    # REEV — fuel COST of this engine-on trip: litres burned × the tank's BLENDED €/L at the trip's
    # start (fuel WAC, the twin of the battery's blended_price_at / #53). None until the user logs a
    # refuel. It's an allocation of what that fuel cost, not a price measured at the pump.
    trip_d["fuel_cost"] = None
    trip_d["fuel_price_per_l"] = None
    if trip_d.get("fuel_used_l"):
        _fp = fuel_blended_price_at(trip["vehicle_id"], trip["started_at"])
        if _fp and _fp > 0:
            trip_d["fuel_price_per_l"] = round(_fp, 3)
            trip_d["fuel_cost"] = round(trip_d["fuel_used_l"] * _fp, 2)
    # Cost = trip energy × the battery's BLENDED €/kWh at the trip's start (weighted-average-cost,
    # GitHub #53). Replaces the old "rate of the single last charge", which over-billed every trip
    # after an expensive top-up (a small public charge made all the cheaper home energy bill at the
    # premium rate). The blend mixes every PRICED charge by the energy it added (blended_price_at /
    # _wac_blend); unconfirmed charges don't move it (Mate's "no cost until confirmed, HOME excluded").
    # Stores the number only — the `money` filter applies the currency. Final trip cost → 2 decimals.
    trip_d["cost"] = None
    trip_d["cost_per_kwh"] = None
    # A rate of ZERO is a rate. `if rate and rate > 0` treated 0.0 as "no price known" and the tile
    # printed "—", which says we don't know — to the one owner who knows exactly: the pack he
    # charged from his own roof cost him nothing, so the trip cost 0.00 and that is what it must
    # say. Same defect as #218 seen from the other end: there free energy left the price too HIGH,
    # here it erases it. `is None` is the only "unknown" (no priced charge yet); negatives can't
    # reach here, `_wac_blend` drops them.
    if trip_d["energy_kwh"] is not None:
        rate = blended_price_at(trip["vehicle_id"], trip["started_at"])
        if rate is not None and rate >= 0:
            trip_d["cost_per_kwh"] = round(rate, 4)
            trip_d["cost"] = round(trip_d["energy_kwh"] * rate, 2)
    # REEV — the blend above cannot answer this car. Its pack also takes kWh from the generator,
    # which are energy but not SPEND: they were already paid for in litres, on the trip that burned
    # them, and a price that only charges can move would bill them again at grid rate (an owner who
    # charges once a month would pay grid rate for a month of petrol-made kWh). Priced instead from
    # the paid stock, which depletes and can run out — see reev_trip_electric_cost. Replaces both
    # numbers rather than adding a third: the electric line of a trip has one right answer.
    trip_d["paid_kwh"] = trip_d["free_kwh"] = None
    _stock = reev_trip_electric_cost(trip["vehicle_id"], trip["id"])
    if _stock is not None and _stock["draw_kwh"] > 0:
        trip_d["paid_kwh"], trip_d["free_kwh"] = _stock["paid_kwh"], _stock["free_kwh"]
        trip_d["cost"] = round(_stock["cost"], 2)
        trip_d["cost_per_kwh"] = _stock["rate"] or None
    # The trip's real bill = electricity drawn from the pack + the petrol burned getting there.
    # Kept as its OWN field: `cost` stays the electric line (every existing reader expects that),
    # and a REEV trip whose electricity cost 0 still cost money — which is why the headline tile
    # showing "—" on a 24,63 € tank of petrol was wrong.
    _parts = [c for c in (trip_d.get("cost"), trip_d.get("fuel_cost")) if c is not None]
    trip_d["cost_total"] = round(sum(_parts), 2) if _parts else None

    # Provisional-SoC marker: a getEC-candidate trip (feature on, started on/after the cutoff) whose
    # official cloud value hasn't locked yet is showing the SoC ESTIMATE for energy/efficiency/cost.
    # Flag it so the UI can label it "provisional — waiting for cloud" instead of looking like a final
    # (and slightly imprecise) number. Only while still inside the enrichment retry window (~6h); older
    # trips the cloud never enriched stay plain SoC with no "waiting" claim.
    trip_d["ec_pending"] = False
    try:
        if get_setting("ec_trip_energy_enabled", "1") == "1" and not trip_d.get("ec_stable"):
            cutoff = get_setting("ec_trip_since", "")
            sa, ea = trip["started_at"], trip["ended_at"]
            ee = _trip_epoch(ea) if ea else None
            if cutoff and sa and sa >= cutoff and ee and \
                    (datetime.now(timezone.utc).timestamp() - ee) < 6 * 3600:
                trip_d["ec_pending"] = True
    except Exception:  # noqa: BLE001
        pass

    return _finish_ev_detail({
        **trip_d,
        "positions": positions,
    })


def _downsample(pts: list[dict], max_points: int) -> list[dict]:
    """Evenly reduce ``pts`` to at most ``max_points``, always keeping the last point."""
    if len(pts) <= max_points:
        return pts
    step = len(pts) / max_points
    sampled = [pts[int(i * step)] for i in range(max_points)]
    sampled[-1] = pts[-1]  # always keep the real end point
    return sampled


def get_trip_route(trip_id: int, max_points: int = 80) -> list[dict]:
    """Lat/lon track for a single trip, downsampled to at most ``max_points``
    points — used to draw the lightweight route thumbnail in the trips list."""
    db = _get()
    ids = _segment_ids(db, trip_id)
    ph = ",".join("?" * len(ids))
    rows = db.execute(
        "SELECT latitude, longitude FROM trip_positions "
        f"WHERE trip_id IN ({ph}) AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "ORDER BY recorded_at, id",
        ids,
    ).fetchall()
    return _downsample([dict(r) for r in rows], max_points)


_SIMILAR_TRIP_GEOHASH_PRECISION = 7      # ~150m cell — matches trips.start_geohash/end_geohash
_SIMILAR_TRIP_STEP_KM = 0.1              # resample the route every 100m
_SIMILAR_TRIP_OVERLAP_THRESHOLD = 0.7    # ≥70% cell overlap → same road, not just same endpoints


def _route_geohash_cells(db, trip_id: int, step_km: float = _SIMILAR_TRIP_STEP_KM,
                          precision: int = _SIMILAR_TRIP_GEOHASH_PRECISION) -> set:
    """Geohash cells covering a trip's route, sampled every step_km ALONG THE PATH — not
    just at however-often the poller happened to record a point (polling cadence varies
    with speed/signal, so raw points alone would over-sample a slow crawl through town and
    under-sample a fast highway stretch, skewing the overlap check below). Empty for a trip
    with no GPS trace (e.g. reconstructed from an offline SoC/odometer jump, see
    poller/db.py create_reconstructed_trip) — which is exactly right: with nothing to
    compare, it can never clear the overlap threshold in get_similar_trips, so it's
    silently excluded from "confirmed same route" results without its own special case."""
    import geohash
    ids = _segment_ids(db, trip_id)
    ph = ",".join("?" * len(ids))
    rows = db.execute(
        "SELECT latitude, longitude FROM trip_positions "
        f"WHERE trip_id IN ({ph}) AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "ORDER BY recorded_at, id", ids).fetchall()
    pts = [(r["latitude"], r["longitude"]) for r in rows]
    if not pts:
        return set()
    cells = {geohash.encode(pts[0][0], pts[0][1], precision)}
    cum = 0.0
    next_sample = step_km
    for (lat1, lon1), (lat2, lon2) in zip(pts, pts[1:]):
        seg = _haversine_km(lat1, lon1, lat2, lon2)
        if seg <= 0:
            continue
        seg_end = cum + seg
        while next_sample <= seg_end:
            frac = (next_sample - cum) / seg
            ilat = lat1 + (lat2 - lat1) * frac
            ilon = lon1 + (lon2 - lon1) * frac
            cells.add(geohash.encode(ilat, ilon, precision))
            next_sample += step_km
        cum = seg_end
    cells.add(geohash.encode(pts[-1][0], pts[-1][1], precision))
    return cells


def _jaccard(a: set, b: set) -> float:
    """Intersection-over-union of two cell sets — 0.0 when either is empty (rather than a
    ZeroDivisionError on an empty union), so a trip with no GPS trace at all simply never
    matches instead of needing its own guard at every call site."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def get_similar_trips(trip_id: int, overlap_threshold: float = _SIMILAR_TRIP_OVERLAP_THRESHOLD) -> list[dict]:
    """Other trips on the SAME route as `trip_id` — same direction only (start≈start,
    end≈end); a return trip is deliberately a SEPARATE group by default, since consumption
    and traffic often differ by direction (e.g. one leg uphill, the other downhill). Two
    stages: a geohash bucket on start/end (trips.start_geohash/end_geohash, ± the 8
    neighbor cells so a route right at a cell boundary isn't missed) narrows candidates to
    roughly the right corner of the map — cheap and indexable; then the ACTUAL path is
    compared via resampled-geohash overlap (_route_geohash_cells/_jaccard), because
    matching endpoints alone would also match a same-start/end trip that took a different
    road (a real risk with only a start/end + total-distance-tolerance check). Reconstructed
    trips (no GPS trace) can never clear the overlap threshold, so they're excluded from
    results without a special case. Live, on-demand computation (button-triggered) — pure
    local math on already-stored data, no network call, so unlike geocoding this is safe to
    run on every click without any usage-policy concern. Sorted oldest-first, for reading
    the efficiency trend over time."""
    import geohash
    db = _get()
    row = db.execute("SELECT * FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                     (trip_id, _current_vehicle_id())).fetchone()
    if not row:
        return []
    row = dict(row)
    parent_id = row["merged_into_id"] or row["id"]
    if parent_id != row["id"]:
        row = dict(db.execute("SELECT * FROM trips WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                              (parent_id, _current_vehicle_id())).fetchone())
    if row.get("start_lat") is None or row.get("end_lat") is None:
        return []

    my_cells = _route_geohash_cells(db, parent_id)
    if not my_cells:
        return []   # no GPS trace on THIS trip → nothing to validate a match against

    start_gh = row.get("start_geohash") or geohash.encode(row["start_lat"], row["start_lon"])
    end_gh = row.get("end_geohash") or geohash.encode(row["end_lat"], row["end_lon"])
    start_cells = {start_gh} | geohash.neighbors(start_gh)
    end_cells = {end_gh} | geohash.neighbors(end_gh)
    ph_s = ",".join("?" * len(start_cells))
    ph_e = ",".join("?" * len(end_cells))
    candidates = db.execute(
        f"SELECT * FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND merged_into_id IS NULL "
        f"AND id != ? AND ended_at IS NOT NULL "
        f"AND start_geohash IN ({ph_s}) AND end_geohash IN ({ph_e})",
        [_current_vehicle_id(), parent_id] + list(start_cells) + list(end_cells)
    ).fetchall()

    out = []
    for c in candidates:
        c = dict(c)
        overlap = _jaccard(my_cells, _route_geohash_cells(db, c["id"]))
        if overlap < overlap_threshold:
            continue
        c["overlap_pct"] = round(overlap * 100)
        c["started_at"] = _local_iso(c.get("started_at"))
        c["ended_at"] = _local_iso(c.get("ended_at"))
        seg_ids = _segment_ids(db, c["id"])
        ph_seg = ",".join("?" * len(seg_ids))
        speeds = [r["speed_kmh"] for r in db.execute(
            f"SELECT speed_kmh FROM trip_positions WHERE trip_id IN ({ph_seg}) "
            "AND speed_kmh IS NOT NULL", seg_ids).fetchall()]
        moving = [s for s in speeds if s > 1]   # idle stretches shouldn't skew the average
        c["avg_speed_kmh"] = round(sum(moving) / len(moving)) if moving else None
        out.append(c)
    out.sort(key=lambda t: t.get("started_at") or "")
    return out


def get_trips_needing_elevation(limit: int = 4) -> list[dict]:
    """Finalized trips (any segment — elevation is per-segment like regen_kwh, see _trip_group_stats)
    not yet enriched, under the retry ceiling, with a real GPS track and non-trivial distance (skip
    parking-lot-only hops). A trip that only got a temperature (elevation missed) keeps elev_done=0,
    so it stays selected until the elevation lands or the ceiling is hit.

    ⚠️ DELIBERATELY NOT scoped to the selected car, and it must stay that way. This is a maintenance
    QUEUE, read by elevation_enrich._sweep_now — not a page. Which car the user happens to be
    looking at has nothing to do with which trips still owe Open-Meteo an altitude, and adding the
    usual `vehicle_id = COALESCE(?, vehicle_id)` here would quietly stop enriching the other car's
    trips for as long as it is not the selected one. The defect would be an ABSENCE, so nobody would
    report it.

    A two-car audit flags this function for handing both cars the same trip ids. That is the right
    answer, not a leak: the giveaway is the caller, not the query."""
    db = _get()
    rows = db.execute(
        """SELECT id FROM trips
           WHERE ended_at IS NOT NULL AND COALESCE(elev_done, 0) = 0
             AND COALESCE(elev_tried, 0) < 3 AND COALESCE(distance_km, 0) > 0.3
             AND EXISTS (SELECT 1 FROM trip_positions WHERE trip_id = trips.id)
           ORDER BY started_at DESC LIMIT ?""",
        (int(limit),),
    ).fetchall()
    return [dict(r) for r in rows]


def trip_outside_temp_samples(trip_id: int) -> tuple:
    """The trip's OWN outside temperature, from the LIVE Open-Meteo samples the poller recorded along
    it (positions.outside_temp, opt-in): (first, last) over the trip's span. Real readings taken on the
    route, so they replace the two hourly endpoints elevation_enrich.fetch_trip_temperature computes
    post-hoc. (None, None) when the live feature was off for this trip → that lookup stays the fallback."""
    db = _get()
    tr = db.execute("SELECT vehicle_id, started_at, ended_at FROM trips WHERE id = ?",
                    (trip_id,)).fetchone()
    if not tr or not tr["started_at"]:
        return (None, None)
    rows = db.execute(
        "SELECT outside_temp FROM positions WHERE vehicle_id = ? AND outside_temp IS NOT NULL "
        "AND recorded_at >= ? AND recorded_at <= ? ORDER BY recorded_at",
        (tr["vehicle_id"], tr["started_at"], tr["ended_at"] or "9999-12-31")).fetchall()
    if not rows:
        return (None, None)
    return (rows[0]["outside_temp"], rows[-1]["outside_temp"])


def get_trip_points_for_elevation(trip_id: int, max_points: int = 60) -> list[dict]:
    """Lat/lon (+time) track of THIS trip segment only (enrichment runs per segment), downsampled to
    at most ``max_points`` to keep the Open-Meteo batch small. Frozen-telemetry duplicates are dropped
    BEFORE downsampling — left in, a long freeze wastes several slots on the same repeated coordinate
    (index-based downsampling has no notion of "already sampled here"), coarsening the profile over the
    rest of the trip for no benefit. recorded_at is included so the temperature lookup can use the
    segment's own time window (first→last point)."""
    db = _get()
    rows = db.execute(
        "SELECT id, recorded_at, latitude, longitude, speed_kmh, soc FROM trip_positions "
        "WHERE trip_id = ? AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "ORDER BY recorded_at, id",
        (trip_id,),
    ).fetchall()
    points = _filter_frozen_telemetry([dict(r) for r in rows])
    return _downsample(points, max_points)


def store_point_elevations(elevations_by_id: dict) -> None:
    """Persist per-point altitude (metres) keyed by trip_positions.id — the sparse subset the chart's
    _interpolate_elevation fills the gaps between. `{}`/None is a no-op."""
    if not elevations_by_id:
        return
    db = _conn_rw()
    db.executemany("UPDATE trip_positions SET elevation_m=? WHERE id=?",
                   [(v, k) for k, v in elevations_by_id.items()])
    db.commit()


def store_trip_elevation(trip_id: int, gain, loss,
                         outside_temp_start_c=None, outside_temp_end_c=None) -> None:
    """Record an enrichment attempt. Always bumps elev_tried; with a gain/loss result also stores it
    and marks elev_done=1 so the sweep stops re-fetching. The start/end outside temperatures, when
    present, are written in the same statement (best-effort, independent of the elevation result)."""
    db = _conn_rw()
    sets = ["elev_tried = COALESCE(elev_tried, 0) + 1"]
    params: list = []
    if gain is not None and loss is not None:
        sets += ["elevation_gain_m=?", "elevation_loss_m=?", "elev_done=1"]
        params += [gain, loss]
    if outside_temp_start_c is not None:
        sets.append("outside_temp_start_c=?")
        params.append(outside_temp_start_c)
    if outside_temp_end_c is not None:
        sets.append("outside_temp_end_c=?")
        params.append(outside_temp_end_c)
    params.append(trip_id)
    db.execute(f"UPDATE trips SET {', '.join(sets)} WHERE id=?", params)
    db.commit()


def get_charges(limit: int = 50, since: str | None = None, until: str | None = None) -> list[dict]:
    """The finished charges, most recent first — one row per CHARGE, not per stored row.

    A plug-in the car reported in pieces (it declares the cable gone the instant the current stops)
    comes back as one row once the user has merged them: the children drop out of the list and the
    parent carries the combined figures. `limit` therefore counts charges, which is what the page
    asks for — the last 50 charges, not the last 50 fragments.

    `since`/`until` (UTC ISO) keep the charges that OVERLAP that window, as `get_trips` does: a
    charge that began the evening before and ended in the morning belongs to both days."""
    db = _get()
    _zone = _local_tz()          # once for the list, not twice per charge
    merged = _charges_have_merge(db)
    within, args = _groups_within("charges", merged, since, until)
    rows = db.execute(
        "SELECT * FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
        + ("AND merged_into_id IS NULL" if merged else "") + within
        + " ORDER BY started_at DESC LIMIT ?",
        (_current_vehicle_id(), *args, limit),
    ).fetchall()
    kids = _charge_children_by_parent(db)
    # Compose FIRST, localise after: the group maths works on the stored UTC ISO, and swapping the
    # two would hand the user a correct date at the wrong hour.
    out = [_charge_group_stats(dict(r), kids.get(r["id"], [])) for r in rows]
    # Each row learns about the charge BEFORE it, so the page can offer to join them where the two
    # are close enough to be one plug-in the car reported in pieces. This is an offer, not a
    # permission: merge_charges re-checks every guard, including the ones too expensive to run for
    # a whole page (another charge in the gap, a trip in the gap).
    for i, d in enumerate(out):                       # newest first, so i+1 is the earlier charge
        earlier = out[i + 1] if i + 1 < len(out) else None
        d["prev_charge_id"] = earlier["id"] if earlier else None
        gap = _gap_minutes(earlier.get("ended_at"), d.get("started_at")) if earlier else None
        d["can_merge_prev"] = gap is not None and 0 <= gap < CHARGE_MERGE_GAP_DEFAULT
        d["started_at"] = _local_iso(d.get("started_at"), _zone)
        d["ended_at"] = _local_iso(d.get("ended_at"), _zone)
    return out


def preview_merge_charges(parent_id: int, child_id: int) -> Optional[dict]:
    """The charge the merge WOULD produce (for the confirm dialog), without committing."""
    db = _get()
    a = db.execute("SELECT * FROM charges WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                   (parent_id, _current_vehicle_id())).fetchone()
    b = db.execute("SELECT * FROM charges WHERE id=? AND vehicle_id = COALESCE(?, vehicle_id)",
                   (child_id, _current_vehicle_id())).fetchone()
    if not a or not b:
        return None
    a, b = dict(a), dict(b)
    if (a.get("started_at") or "") > (b.get("started_at") or ""):
        a, b = b, a
    kids = _charge_children_by_parent(db)
    g = _charge_group_stats(a, kids.get(a["id"], []) + [b] + kids.get(b["id"], []))
    g["pause_min"] = _gap_minutes(a.get("ended_at"), b.get("started_at"))
    g["started_at"] = _local_iso(g.get("started_at"))
    g["ended_at"] = _local_iso(g.get("ended_at"))
    return g


def get_last_charge_end() -> Optional[datetime]:
    """End time of the most recently COMPLETED charge (local-tz aware), or None if no
    charge has ever finished. Used to bound the "since last charge" getEC window."""
    db = _get()
    row = db.execute(
        "SELECT ended_at FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND ended_at IS NOT NULL ORDER BY ended_at DESC LIMIT 1",
        (_current_vehicle_id(),)
    ).fetchone()
    return _local_dt(row["ended_at"]) if row else None


def get_fuel_totals_between(begin_ts: int, end_ts: int) -> dict:
    """REEV — litres burned and generator-on distance for trips started within [begin_ts, end_ts].

    The counterpart of get_trip_totals_between for the petrol half, so a period card can show BOTH
    energies over the window the reader chose (@michapr, beta #11). getPlugIn already gives the two
    figures measured by the car, but on ITS window and no other — the request carries the VIN and
    nothing else — so a chosen period has to be answered from the trips.

    Not a SQL sum: the litres go through _reev_trip_fuel like everywhere else, which prefers the
    car's OWN counter (signal 3263) and only falls back to tank-% × assumed capacity on trips
    recorded before v2.14.1. ⚠️ A long window therefore mixes the two bases — measured litres for
    recent trips, derived for old ones — and no averaging here can undo that.

    The positions walk that finds the generator-on distance runs ONLY for trips whose tank actually
    dropped, so a mostly-electric REEV (and every BEV) costs one indexed query and nothing more.

    ⚠️ MERGED trips are counted, children included, and that is not an oversight — it was one. This
    was the single fuel total carrying `AND merged_into_id IS NULL`, and joining two trips writes
    that column and NOTHING else: the child keeps the tank reading it was recorded with. So the
    filter deleted the child's litres while `get_trip_totals_between` beside it kept the child's
    kilometres, and the card divided a short numerator by a full denominator. On @michapr's B10
    (beta #23, 05/08/26) his 07:56 trip on 28 July was merged into the 2 km one before it and
    carried 3.7 of his 9.6 L — which is precisely the 5.9 the card kept showing him, through four
    rounds of me looking somewhere else. Parent and child hold DISJOINT tank readings, so summing
    both is the whole group and double-counts nothing; every other fuel total already did this."""
    b = datetime.fromtimestamp(begin_ts, tz=timezone.utc).isoformat()
    e = datetime.fromtimestamp(end_ts, tz=timezone.utc).isoformat()
    out = {"fuel_l": 0.0, "engine_km": 0.0, "trip_count": 0}
    db = _get()
    _cloud_fuel = _cloud_fuel_index()
    # The tank filter, widened by the drives the cloud has litres for — the trap named on
    # `_REEV_FUEL_ANY_DROP_SQL`, which is about a filter dropping a row before the reader could
    # judge it. Inlined ids rather than a join: they come from our own index, they are integers, and
    # there are as many as the cloud's 28-day window holds.
    _ids = ",".join(str(int(i)) for i in _cloud_fuel)
    _drop = _REEV_FUEL_ANY_DROP_SQL if not _ids else (
        "(" + _REEV_FUEL_ANY_DROP_SQL + " OR id IN (" + _ids + "))")
    try:
        rows = db.execute(
            "SELECT id, vehicle_id, started_at, ended_at, distance_km, fuel_start_pct, fuel_end_pct,"
            " fuel_start_l, fuel_end_l FROM trips"
            " WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL"
            "   AND started_at >= ? AND started_at <= ?"
            "   AND " + _drop,
            (_current_vehicle_id(), b, e, _REEV_FUEL_MIN_DROP)).fetchall()
    except sqlite3.Error:
        return out                      # no fuel columns → a BEV, and nothing to add
    for r in rows:
        eng = _reev_engine_on(db, r["vehicle_id"], r["started_at"], r["ended_at"])
        f = _reev_trip_fuel(r["fuel_start_pct"], r["fuel_end_pct"], r["distance_km"], eng,
                            r["fuel_start_l"], r["fuel_end_l"],
                            cloud_l=_cloud_fuel.get(r["id"]))
        if f["fuel_used_l"]:
            out["fuel_l"] += f["fuel_used_l"]
            out["engine_km"] += f["engine_km"] or 0
            out["trip_count"] += 1
    out["fuel_l"] = round(out["fuel_l"], 2)
    out["engine_km"] = round(out["engine_km"], 1)
    return out


def _trips_have_ec(db) -> bool:
    """Whether the trips table carries `ec_kwh` yet. Same reasoning as `_charges_have_gross`: the
    column is in the schema AND in a migration, so between an update and the poller's next start it
    is simply absent, and naming it is a 500 on the page that asks. Asked per call — the poller can
    add it while the web is running."""
    try:
        return any(r[1] == "ec_kwh" for r in db.execute("PRAGMA table_info(trips)"))
    except sqlite3.Error:
        return False


def soc_held(t: dict) -> bool:
    """The battery read the same at both ends of the drive: what lets a 0.0 kWh stand as the car's figure."""
    ss, es = t.get("start_soc"), t.get("end_soc")
    return ss is not None and es is not None and ss == es


def zero_unvouched(t: dict) -> bool:
    """A cloud 0.0 kWh the battery does not vouch for (a reading missing, or changed): the cloud having
    nothing for the drive, so the trip counts in no average — neither the getEC pair nor the efficiency
    the same 0.0 was turned into. The zero is the stored getEC figure, or the one the matcher picked
    from the cloud's trip history (`energy_source` cloud). The sweep refuses such a zero before it is
    stored; the history, imported or matched without SoC, does not."""
    ec = t.get("energy_kwh") if t.get("energy_source") == "cloud" else t.get("ec_kwh")
    return ec == 0 and not soc_held(t)


# zero_unvouched() for a query, on the stored figure. Both comparisons are NULL with a value missing,
# hence the COALESCEs: under NOT, a NULL would drop the trip instead of keeping it.
ZERO_UNVOUCHED_SQL = "(COALESCE(ec_kwh = 0, 0) AND NOT COALESCE(start_soc = end_soc, 0))"


def trip_energy_used(t: dict) -> Optional[float]:
    """The energy a trip used, as Energy Used adds it up: the energy picked for the trip, else its
    consumption over its distance, else the car's settled getEC figure (a range-extender's generator
    trip has no consumption). None with none of them, or for a zero no reading vouches for."""
    if zero_unvouched(t):
        return None
    if t.get("energy_source"):
        return t["energy_kwh"]
    km, eff = t.get("distance_km"), t.get("efficiency_kwh_100km")
    if eff is not None:
        return km * eff / 100.0 if km is not None else None
    return t["ec_kwh"] if t.get("ec_kwh") is not None and t.get("ec_stable") == 1 else None


# trip_energy_used() for a query, on the stored figures.
TRIP_ENERGY_USED_SQL = (f"CASE WHEN {ZERO_UNVOUCHED_SQL} THEN NULL"
                        " WHEN efficiency_kwh_100km IS NOT NULL THEN distance_km * efficiency_kwh_100km / 100.0"
                        " WHEN ec_kwh IS NOT NULL AND ec_stable = 1 THEN ec_kwh END")


def energy_used_total(values) -> Optional[float]:
    """Energy Used over trips, from their trip_energy_used() figures: added exactly, so the order they
    come in cannot tip the sum across a hundredth, and rounded half up on that exact sum, as SQLite's
    ROUND does (in integers: the desktop shell carries no `decimal`). None with no figure at all."""
    values = [v for v in values if v is not None]
    if not values:
        return None
    n, d = math.fsum(values).as_integer_ratio()
    cents, rest = divmod(abs(n) * 100, d)
    cents += 2 * rest >= d
    return (cents if n >= 0 else -cents) / 100


def trip_kwh_used(t: dict) -> Optional[float]:
    """trip_energy_used() as a trip's row prints it: rounded as energy_used_total() rounds a total, so a trip
    alone in its day reads the day's figure."""
    return energy_used_total([trip_energy_used(t)])


def _energy_split(db, vehicle_id, points: list, energy, km) -> Optional[dict]:
    """D#512 — a trip's energy shared out between driving and standing in P with the car on.

    Each span after a reading takes that reading's battery power and class: parked in P and still
    (≤ 1 km/h), driving otherwise (moving, or any gear but P — a red light in D is driving). Spans are
    counted as the trip's driving/stopped minutes count them: inside one recorded piece, and no longer
    than three usual steps (else a hole, nobody's). The trip's OWN energy — the figure its row prints and
    its cost is priced on — is then split in the proportion of the two integrals, so the parts add up to
    it whatever the sampling misses. The gear is the poll's, from `positions` (trip_positions has none).
    None — absent, never 0 — when a counted reading has no power, a still reading has no gear, or there is
    no parked part to take out."""
    if not energy or energy <= 0 or not km or km <= 0 or len(points) < 2:
        return None
    stamps = []
    for p in points:
        try:
            stamps.append((datetime.fromisoformat(p["recorded_at"]).timestamp(), p))
        except (TypeError, ValueError):
            return None
    lo = datetime.fromtimestamp(stamps[0][0] - 2, timezone.utc).isoformat()
    hi = datetime.fromtimestamp(stamps[-1][0] + 2, timezone.utc).isoformat()
    gears = []
    for r in db.execute("SELECT recorded_at, gear FROM positions WHERE vehicle_id = ? AND recorded_at BETWEEN ? AND ?"
                        " ORDER BY recorded_at", (vehicle_id, lo, hi)):
        try:
            gears.append((datetime.fromisoformat(r["recorded_at"]).timestamp(), r["gear"]))
        except (TypeError, ValueError):
            continue
    spans = [(a, b[0] - a[0]) for a, b in pairwise(stamps)
             if a[1].get("trip_id") == b[1].get("trip_id") and b[0] > a[0]]
    if not spans:
        return None
    limit = 3 * sorted(d for _, d in spans)[len(spans) // 2]
    drove = parked = 0.0
    j = 0
    for (at, p), dt in spans:
        if dt > limit:
            continue
        if p.get("power_kw") is None:
            return None
        kmh = p.get("speed_kmh")
        gear = None
        while j + 1 < len(gears) and abs(gears[j + 1][0] - at) <= abs(gears[j][0] - at):
            j += 1
        if gears and abs(gears[j][0] - at) <= 2:
            gear = gears[j][1]
        if kmh is not None and kmh > 1 or gear not in (None, "P"):
            drove += p["power_kw"] * dt
        elif gear == "P":
            parked += p["power_kw"] * dt
        else:
            return None
    total = drove + parked
    if parked <= 0 or total <= 0 or parked >= total:
        return None
    parked_kwh = energy * parked / total
    # The trip's energy comes in tenths of a kWh: a parked share under half of one is below what that
    # figure can tell, and would print «of which 0.0 kWh parked» (most trips on the test car, 03/12/2026).
    if parked_kwh < 0.05:
        return None
    driving_kwh = energy - parked_kwh
    return {"total_kwh": energy, "parked_kwh": parked_kwh, "driving_kwh": driving_kwh,
            "driving_kwh_100km": driving_kwh / km * 100}


def trip_energy_split(t: dict) -> Optional[dict]:
    """_energy_split() for a trip's row (trip_row.html), on the energy the row prints. Only where the row
    shows a consumption, and not on a range-extender: its generator refills the pack mid-drive."""
    if t.get("efficiency_kwh_100km") is None or is_reev_car():
        return None
    db = _get()
    return _energy_split(db, t.get("vehicle_id") or _current_vehicle_id(),
                         _trip_points(db, _segment_ids(db, t["id"])), trip_energy_used(t), t.get("distance_km"))


def _merged_trip_statistics(db, begin=None, end=None):
    """Overrides for beta #44: aggregate logical trips, not their stored segments.

    None keeps the existing SQL path for old schemas and REEV without merges.
    EV totals apply the same read-only source selection as the trip list. Groups
    belong to the parent's start date, like the Trips list; children come with their parent
    whatever their own date, so a midnight boundary cannot split a group's energy/distance.
    This is read-only: conversion and unmerge still own the original rows.
    """
    if not any(r[1] == "merged_into_id" for r in db.execute("PRAGMA table_info(trips)")):
        return None
    ev = not is_reev_car()
    if not ev and not db.execute("SELECT 1 FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
                                 "AND merged_into_id IS NOT NULL LIMIT 1", (_current_vehicle_id(),)).fetchone():
        return None
    sql = ("SELECT * FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
           "AND ended_at IS NOT NULL AND merged_into_id IS NULL")
    args = [_current_vehicle_id()]
    if begin is not None:
        sql += " AND started_at >= ? AND started_at <= ?"
        args.extend((begin, end))
    rows = db.execute(sql, args).fetchall()
    kids = _children_by_parent(db, rows)
    groups = [_trip_group_stats(dict(r), kids.get(r["id"], [])) for r in rows]

    if ev:
        _select_ev_energy(groups)
        groups = [dict(g, ec_kwh=g["energy_kwh"]) if g.get("energy_source") else g
                  for g in groups]

    def rounded(value, digits):
        # Keep SQLite's rounding, not Python's ties-to-even, at the old SQL boundary.
        return db.execute("SELECT ROUND(?, ?)", (value, digits)).fetchone()[0]

    def total(values, digits=2):
        # Preserve SQL SUM's distinction between no observations and observed zero.
        values = [v for v in values if v is not None]
        return rounded(sum(values), digits) if values else None

    def energy(g):
        if g.get("energy_source"):
            return g["energy_kwh"]
        km, eff = g.get("distance_km"), g.get("efficiency_kwh_100km")
        return km * eff / 100.0 if km is not None and eff is not None else None

    figured = [g for g in groups if not zero_unvouched(g)]
    efficient = [g for g in figured if g.get("efficiency_kwh_100km") is not None]
    has_ec = _trips_have_ec(db)
    measured = [g for g in efficient if not has_ec or g.get("ec_kwh") is not None]
    measured_ids = {g["id"] for g in measured}
    period = {
        "trip_count": len(groups),
        "distance_km": total(g.get("distance_km") for g in groups),
        "duration_min": total((g.get("duration_min") for g in groups), 0),
        "energy_kwh": total((g["energy_kwh"] if g.get("energy_source") else g["distance_km"] * (g.get("efficiency_kwh_100km") or 0) / 100.0
                             if g.get("distance_km") is not None else None) for g in groups),
        "eff_km": total(g.get("distance_km") for g in efficient),
        "measured_energy_kwh": total(energy(g) if g["id"] in measured_ids else 0 for g in groups),
        "measured_eff_km": total(g.get("distance_km") for g in measured),
        # Keep in step with `ec_km_expr`/`ec_kwh_expr` in get_trip_totals_between: the two paths
        # answer the same question for different databases and must pick the same trips.
        "ec_km": (total(g.get("distance_km") if g.get("ec_kwh") is not None else 0
                         for g in figured) if has_ec else None),
        # The energy behind those kilometres, for the average that divides them (#303). A merged
        # group's `ec_kwh` already covers the whole group — convert-on-merge stores it on the
        # parent over the combined distance — so it pairs with the `ec_km` above as it stands.
        "ec_kwh_sum": (total(g.get("ec_kwh") or 0 for g in figured) if has_ec else None),
    }
    average_trips = measured if is_reev_car() else efficient
    # Match the existing choice: trip efficiency first; stable cloud EC only as fallback
    # (notably for REEV generator trips). Never override the owner's energy-source setting.
    covered = [g for g in figured if g.get("energy_source") or g.get("efficiency_kwh_100km") is not None
               or (g.get("ec_kwh") is not None and g.get("ec_stable") == 1)]
    best = [g["efficiency_kwh_100km"] for g in efficient
            if g["efficiency_kwh_100km"] > 0 and (g.get("distance_km") or 0) >= 15]
    regen = [g["regen_kwh"] for g in groups if g.get("regen_kwh") is not None]
    # Do not round numerator/denominator before division, as in the SQL weighted average.
    km = sum(g.get("distance_km") or 0 for g in average_trips)
    summary = {
        "trip_count": len(groups),
        "total_km": period["distance_km"],
        "total_kwh_used": energy_used_total(trip_energy_used(g) for g in groups),
        "energy_trips": len(covered) if groups else None,
        "energy_km": total((g.get("distance_km") for g in covered), 1),
        "avg_efficiency": (rounded(sum(energy(g) or 0 for g in average_trips) / km * 100, 1)
                           if km else None),
        "avg_efficiency_km": total((g.get("distance_km") for g in average_trips), 1),
        "best_efficiency": rounded(min(best), 1) if best else None,
        "avg_regen_kwh": rounded(sum(regen) / len(regen), 2) if regen else None,
    }
    return period, summary


def get_trip_totals_between(begin_ts: int, end_ts: int) -> dict:
    """Distance/duration/count/energy of LOCAL trips started within [begin_ts, end_ts] (epoch
    seconds) — paired by the caller with a live getEC total for the SAME window, to show distance +
    average kWh/100km alongside the official split (mirrors the car's own "since last charge"
    screen, which shows Distanza/Durata/Media next to the same Guida/AC/Altro breakdown).

    `energy_kwh` is Mate's OWN figure for the window — the same per-trip values the Trips page adds
    up, cloud getEC where the cloud had a usable one and the SoC estimate where it didn't. The
    caller uses it as the reference the cloud's period total is checked against (#212). A trip with
    no efficiency counts as 0, which can only make the local total SMALLER — i.e. the check errs
    toward leaving the cloud figure alone.

    `ec_km` is the distance of the trips that HAVE a cloud figure, and it is what an average over
    getEC energy must divide by (beta #40 @michapr). `distance_km` is what the car drove; the two
    differ by every trip the cloud never saw, and dividing one by the other prints an average that
    describes neither. The months already use this basis (`_totals_seal`'s `_ec_km`) and say so on
    the page — "over 395 km of 416".

    `eff_km` is the distance behind `energy_kwh` — the trips that carry an efficiency at all. On a
    range-extender that is the BATTERY-ONLY distance, because Mate blanks the efficiency of every
    trip the generator ran, and the pair is what the Statistics card already divides. It exists
    because `ec_km` is NOT that distance: a mixed trip has a getEC figure, so it lands inside
    `ec_km` while the generator was moving the car past the pack — measured on three owners'
    bundles, the trips with the engine running read 4.8 and 6.5 kWh/100 km against 14.3 and 16.1
    without it (@michapr, beta #41; getEC counts what LEAVES THE BATTERY, never the generator's
    path to the wheels → [[reev-getec-is-battery-not-traction]])."""
    b = datetime.fromtimestamp(begin_ts, tz=timezone.utc).isoformat()
    e = datetime.fromtimestamp(end_ts, tz=timezone.utc).isoformat()
    db = _get()
    merged = _merged_trip_statistics(db, b, e)
    if merged is not None:
        return merged[0]
    # NULL, not 0, where the column is missing: the caller reads a falsy ec_km as "no covered
    # distance known" and falls back to the whole distance — the behaviour before beta #40.
    # Keep in step with `ec_km`/`ec_kwh_sum` in _merged_trip_statistics: the two paths answer the
    # same question for different databases and must pick the same trips.
    figured = f" AND NOT {ZERO_UNVOUCHED_SQL}" if _trips_have_ec(db) else ""
    ec_km_expr = (f"ROUND(SUM(CASE WHEN ec_kwh IS NOT NULL{figured} THEN distance_km ELSE 0 END), 2)"
                  if _trips_have_ec(db) else "NULL")
    # …and the energy those same trips carry. The caller divides the two (#303): a cloud window
    # total describes every kilometre the cloud saw, `ec_km` only the ones Mate attached a figure
    # to, and pairing them inflates the average by exactly the coverage ratio. Same predicate as
    # `ec_km_expr`, so the two can never describe different trips.
    ec_kwh_expr = (f"ROUND(SUM(CASE WHEN ec_kwh IS NOT NULL{figured} THEN ec_kwh ELSE 0 END), 2)"
                   if _trips_have_ec(db) else "NULL")
    # `measured_*` is the same pair as `energy_kwh`/`eff_km` with the estimates taken out, and it
    # is a SEPARATE pair on purpose (beta #43 @michapr). `efficiency_kwh_100km` is not a
    # measurement by default: the poller writes it at trip end from ΔSoC × capacity
    # (poller/db.py, `energy_used_kwh`) and ec_enrich overwrites it with the getEC figure only once
    # the cloud answers, keeping the estimate in `efficiency_soc`. So the battery-only card, which
    # calls its number measured, was averaging estimates for every trip the cloud never covered —
    # on his bundle 4 trips and 5 km of 625, 14.30 against 14.26; small there only because 80 of
    # his 88 trips reached the cloud, and the four it drops are 1-2 km hops reading 35.7 and 18.8
    # kWh/100 km, which is what ΔSoC does over one kilometre.
    # `energy_kwh` itself must NOT be narrowed: it is also the local reference that catches a cloud
    # period total far below Mate's own trips (`flag_short_cloud_total`, #212 @riri19), and a
    # reference that ignores every trip the cloud missed is exactly the wrong one for judging what
    # the cloud reported. → tests/test_cloud_short_period.py
    measured = " AND ec_kwh IS NOT NULL" if _trips_have_ec(db) else ""
    row = db.execute(
        f"""SELECT COUNT(*) AS trip_count,
                  ROUND(SUM(distance_km), 2) AS distance_km,
                  ROUND(SUM(duration_min), 0) AS duration_min,
                  ROUND(SUM(distance_km * COALESCE(efficiency_kwh_100km, 0) / 100.0), 2) AS energy_kwh,
                  ROUND(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL{figured}
                                 THEN distance_km END), 2) AS eff_km,
                  ROUND(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL{measured}{figured}
                                 THEN distance_km * efficiency_kwh_100km / 100.0
                                 ELSE 0 END), 2) AS measured_energy_kwh,
                  ROUND(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL{measured}{figured}
                                 THEN distance_km END), 2) AS measured_eff_km,
                  {ec_km_expr} AS ec_km,
                  {ec_kwh_expr} AS ec_kwh_sum
           FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL
             AND started_at >= ? AND started_at <= ?""",
        (_current_vehicle_id(), b, e),
    ).fetchone()
    return dict(row) if row else {}


# The cloud's period total is only as complete as the car's uplink was. On a car that often can't
# reach the cloud while driving, whole sessions are simply absent from it — and unlike the per-trip
# path, which notices and falls back to the SoC estimate (ec_enrich._ec_implausible), the period
# cards used to print whatever came back. #212 @riri19: 27.1 kWh against the 36.3 his own trips add
# up to, from a car whose driving polls read a stale frame 59 % of the time (8.9 % on the drive the
# cloud got right, 75.1 % on the one it lost).
#
# The per-trip guard cannot be reused as-is: it fires on physically impossible efficiencies
# (< 5 kWh/100 km), and his 12.3 is perfectly plausible — it is only wrong RELATIVE to what Mate
# itself measured over the same window. So the reference here is the local trip sum.
#
# ⚠️ The threshold is measured on a thin sample: three months of a healthy car gave cloud/local
# 0.895, 1.032 and 0.982, and the broken month gave 0.747. 0.80 sits between them with about the
# same margin on each side. Widen it if a healthy month ever trips it.
_CLOUD_SHORT_RATIO = 0.80
_CLOUD_SHORT_MIN_KM = 20.0     # below this a window is too small for the ratio to mean anything
_CLOUD_SHORT_MIN_KWH = 3.0


def flag_short_cloud_total(eb: dict, tot: dict, dist_km: float) -> dict:
    """Mark (and correct) a cloud period total that is far below Mate's own trips for the window.

    Only the LOW side is guarded. A cloud total ABOVE the local sum is normal — it carries climate
    and standby energy that no trip is charged with — so it is left exactly as it is."""
    local_kwh = tot.get("energy_kwh") or 0
    cloud_kwh = eb.get("total_kwh") or 0
    if dist_km < _CLOUD_SHORT_MIN_KM or local_kwh < _CLOUD_SHORT_MIN_KWH:
        return eb
    if cloud_kwh >= local_kwh * _CLOUD_SHORT_RATIO:
        return eb
    eb = {**eb, "cloud_short": True, "cloud_total_kwh": cloud_kwh, "local_kwh": local_kwh}
    eb["local_avg_kwh100"] = round(local_kwh / dist_km * 100, 1) if dist_km > 0 else None
    return eb


_TYRE_CORNERS = ("fl", "fr", "rl", "rr")

# A tyre's word, by the bands the Vehicle page has always coloured it with: the car's own
# low-pressure alarm or under 2.0 bar is too low, under 2.3 low, up to 3.0 normal, up to 3.3 high,
# above too high. Too low and too high are red, low and high amber. One rule for both pages.
_TYRE_RED = ("too_low", "too_high")


def tyre_status(bar, alarm=None):
    """'too_low' | 'low' | 'normal' | 'high' | 'too_high', or None with no pressure to judge."""
    if bar is None:
        return None
    if alarm == 1 or bar < 2.0:
        return "too_low"
    if bar < 2.3:
        return "low"
    if bar <= 3.0:
        return "normal"
    return "high" if bar <= 3.3 else "too_high"


def tyre_warning() -> Optional[dict]:
    """The Overview's one word for the four tyres (D#483): {status, tyres} with the worst status and
    the wheels that carry it ([] when every tyre is normal), or None when the car never sent a
    pressure. Read from the last stored reading that has one, so a poll that missed the tyres does
    not empty the row; the Overview refreshes every 30 s and cannot ask the cloud as the Vehicle
    page does. The newest 2,000 readings bound the search on a car that sends none."""
    cols = ", ".join(f"tire_{c}_bar, tire_{c}_alarm" for c in _TYRE_CORNERS)
    try:
        row = _get().execute(
            f"SELECT {cols} FROM (SELECT * FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
            "ORDER BY id DESC LIMIT 2000) WHERE " + " OR ".join(
                f"tire_{c}_bar IS NOT NULL" for c in _TYRE_CORNERS) + " LIMIT 1",
            (_current_vehicle_id(),)).fetchone()
    except sqlite3.OperationalError:
        return None                  # a database from before the columns, read before the migration
    if not row:
        return None
    found = {c: tyre_status(row[f"tire_{c}_bar"], row[f"tire_{c}_alarm"]) for c in _TYRE_CORNERS}
    found = {c: s for c, s in found.items() if s is not None}
    bad = {c: s for c, s in found.items() if s != "normal"}
    if not bad:
        return {"status": "normal", "tyres": []}
    worst = next((s for s in _TYRE_RED if s in bad.values()), None) or (
        "low" if "low" in bad.values() else "high")
    return {"status": worst, "tyres": [c for c in _TYRE_CORNERS if bad.get(c) == worst]}


def get_tyre_pressure_days(days: int, now: Optional[datetime] = None) -> list:
    """Each tyre's lowest and highest pressure per day, and the outside temperature's, for the chart
    on the Vehicle page (D#483). One dict per day that has any of them, oldest first:
    {"day": "YYYY-MM-DD", "fl": (min, max) | None, "fr": …, "rl": …, "rr": …, "temp": (min, max) | None}.

    The day is the user's local day: its two midnights are worked out here, in the zone (so a DST
    day is 23 or 25 hours), and SQLite does MIN/MAX inside each on the (vehicle_id, recorded_at)
    index. Grouping 275k rows in Python instead cost 0.7 s for 90 days on a real database; this,
    0.12 s. MIN/MAX skip NULLs, so a reading the car did not send does not pull a minimum to 0, a
    tyre with none that day is None, and a day with no pressure at all is left out (its temperature
    with it). Values as stored
    (bar, °C), not rounded. `now` is for tests; the window is the last `days` local days."""
    tz = _local_tz()                                   # once, not per day
    now = (now or datetime.now(timezone.utc)).astimezone(tz)

    def midnight(d):
        return datetime(d.year, d.month, d.day, tzinfo=tz).astimezone(timezone.utc).isoformat()

    today = now.date()
    spans = [(d.isoformat(), midnight(d), midnight(d + timedelta(days=1)))
             for d in (today - timedelta(days=i) for i in range(days, -1, -1))]
    pairs = ", ".join(f"MIN({c}), MAX({c})" for c in (
        "tire_fl_bar", "tire_fr_bar", "tire_rl_bar", "tire_rr_bar", "outside_temp"))
    rows = _get().execute(
        f"WITH d(day, lo, hi) AS (VALUES {', '.join('(?,?,?)' for _ in spans)})"
        f" SELECT d.day, {pairs} FROM d JOIN positions p"
        " ON p.vehicle_id = COALESCE(?, p.vehicle_id) AND p.recorded_at >= d.lo AND p.recorded_at < d.hi"
        " GROUP BY d.day ORDER BY d.day",
        (*(x for span in spans for x in span), _current_vehicle_id())).fetchall()
    out = []
    for r in rows:
        vals = {k: (None if r[1 + 2 * i] is None else (r[1 + 2 * i], r[2 + 2 * i]))
                for i, k in enumerate((*_TYRE_CORNERS, "temp"))}
        # The chart is the tyres': a day the car sent no pressure is not a day of their history, even
        # with the outside temperature on — or an install that has it would draw a month of
        # temperature and no tyre on release day, and never say there is no history yet.
        if any(vals[k] is not None for k in _TYRE_CORNERS):
            out.append({"day": r[0], **vals})
    return out


# ── Statistics → Charts: any of the car's readings over any period ──────────────────────────────────────────
# The axis is a grid of slots, two places each: the slot's lowest and highest reading in the order they
# came, so a single 100 % in a year of 60 % stays on the chart and nothing is averaged (#417). A reading
# is a fresh frame: a row repeating the car's last frame says nothing new (the cloud re-serves it while
# the car sleeps).
CHART_SILENT_S = 30 * 60          # no fresh frame this long: the car sent nothing (Mate's own end-of-trip wait)
CHART_MIN_SLOT_S = 30
_CHART_AVAILABLE_ROWS = 20000     # about a week of rows: what the car sends now, not what it once sent
_CHART_IDENTITY = ("soc", "odometer_km", "speed_kmh", "gear", "charging")   # a frame without a clock
CHART_FOLD_MIN_S = 30 * 60        # a stop folds from this long, as long as the car takes to be asleep
CHART_FOLD_MARGIN_S = 10 * 60     # kept either side of a trip or charge: the cable going in, the cabin warming
CHART_FOLD_SLOTS = 4              # a folded stop's slots: about 8 px, at two pixels a slot


def chart_available(vehicle_id: int) -> set:
    """The Charts parameters this car has a reading of (or any wallbox sample): the list to add from offers
    only those. Looked for among its latest rows and, for what those lack, the rows of its last charge and its
    last trip, as some come only while charging or awake. Bounded, so a column the car never sends (fuel on a
    BEV) does not cost a walk of the whole table."""
    import chart_params as cp
    db = _get()
    out = set()

    def look(where, args):
        cols = [p for p in cp.PARAMS if not p.column.startswith("ha:") and p.key not in out]
        if cols:
            row = db.execute(f"SELECT {', '.join(f'MAX(({p.column}) IS NOT NULL)' for p in cols)} FROM {where}", args).fetchone()
            out.update(p.key for i, p in enumerate(cols) if row[i])

    look("(SELECT * FROM positions WHERE vehicle_id = ? ORDER BY id DESC LIMIT ?)", (vehicle_id, _CHART_AVAILABLE_ROWS))
    for table in ("charges", "trips"):
        last = db.execute(f"SELECT started_at, ended_at FROM {table} WHERE vehicle_id = ? ORDER BY started_at DESC LIMIT 1",
                          (vehicle_id,)).fetchone()
        start = _utc(last[0]) if last else None
        if start:
            end = _utc(last[1]) or start + timedelta(days=1)       # one still open: its first day
            look("positions WHERE vehicle_id = ? AND recorded_at BETWEEN ? AND ?", (vehicle_id, start.isoformat(), end.isoformat()))
    for p in cp.PARAMS:
        if p.column.startswith("ha:") and db.execute(
                "SELECT 1 FROM ha_samples WHERE vehicle_id = ? AND kind = ? LIMIT 1",
                (vehicle_id, p.column[3:])).fetchone():
            out.add(p.key)
    return out


def chart_known_since(vehicle_id: int) -> tuple[Optional[datetime], Optional[datetime]]:
    """Since when Mate knows this car and since when it watches it. It knows it from its first record of any
    kind the chart draws (a row, trip, charge, drive out of contact, wallbox sample, or event where the strip
    puts it: by the car's clock, never after Mate wrote it), or from when it was added if earlier: where "All"
    begins and the state strip starts; (None, None) while it has no record, nothing to draw yet. It watches the
    car from when it was added, or its first row or trip if earlier: what the car did before then, around a
    charge entered by hand, is not known, so no stop folds there. Retention removes old rows and their events,
    never the car, its trips, charges or samples."""
    import chart_params as cp
    kinds = [p.column[3:] for p in cp.PARAMS if p.column.startswith("ha:")]
    event_ms, *row = _get().execute(
        "SELECT (SELECT MIN(frame_ts) FROM events WHERE vehicle_id = ? AND frame_ts > 0), "
        "(SELECT MIN(recorded_at) FROM positions WHERE vehicle_id = ?), (SELECT MIN(started_at) FROM trips "
        "WHERE vehicle_id = ?), (SELECT created_at FROM vehicles WHERE id = ?), (SELECT MIN(started_at) FROM charges "
        "WHERE vehicle_id = ?), (SELECT MIN(started_at) FROM offline_gaps WHERE vehicle_id = ?), "
        "(SELECT MIN(at) FROM events WHERE vehicle_id = ?)"
        + "".join(", (SELECT MIN(recorded_at) FROM ha_samples WHERE vehicle_id = ? AND kind = ?)" for _ in kinds),
        (vehicle_id,) * 7 + tuple(x for k in kinds for x in (vehicle_id, k))).fetchone()
    first_row, first_trip, added, *rest = map(_utc, row)
    records = [t for t in (first_row, first_trip, *rest) if t]
    if not records:
        return None, None
    if event_ms and event_ms / 1000 < min(records).timestamp():     # a clock after the event was written places none
        records.append(datetime.fromtimestamp(event_ms / 1000, timezone.utc))
    watched = [t for t in (added, first_row, first_trip) if t]
    return min(records + watched), min(watched or records)


class _ChartAxis:
    """The chart's slots, two places each: `edges`, their n + 1 bounds in time order. Place 2k stands for
    slot k's start and 2k + 1 for its middle. `fold_of` is each slot's folded stop, by its index in `folds`."""

    def __init__(self, edges, folds=()):
        self.edges, self.n = edges, len(edges) - 1
        self.fold_of = [None] * self.n
        for j, (a, _b) in enumerate(folds):
            k = bisect.bisect_left(edges, a)
            self.fold_of[k:k + CHART_FOLD_SLOTS] = [j] * CHART_FOLD_SLOTS

    def slot(self, t):
        """The slot `t` falls in, the first or last for a time before or after the axis."""
        return min(self.n - 1, max(0, bisect.bisect_right(self.edges, t) - 1))

    def at(self, i):
        k = i // 2
        return self.edges[k] + ((self.edges[k + 1] - self.edges[k]) / 2 if i % 2 else 0)


class _ChartLine:
    """One parameter's places on the axis, laid as its readings [(t, value or None)] come in time order: data,
    the hover box's values and, for a slow one, the dashed line across each gap. It keeps what the axis
    holds, not the readings: each slot's lowest and highest, the reading before, and the gaps to join
    once the slots around them are known. Slot -1 stands for a reading before the period and n for one
    after it: they carry the line to its edges as across a gap inside it."""

    def __init__(self, axis, gap_s, slow, dec):
        self.at, self.n, self.gap_s, self.slow, self.dec = axis.at, axis.n, gap_s, slow, dec
        self.fold_of = axis.fold_of
        self.data, self.tip = [None] * (2 * self.n), [None] * (2 * self.n)
        self.slots, self.gaps, self.prev = {}, [], None

    def add(self, t, v, k):
        if 0 <= k < self.n and self.fold_of[k] is not None:
            return                            # a folded stop is a mark: no reading in it, and a gap across it
        if v is not None and 0 <= k < self.n:
            s = self.slots.get(k)
            if s is None:
                self.slots[k] = [t, v, t, v]
            else:
                if v < s[1]:
                    s[0], s[1] = t, v
                if v > s[3]:
                    s[2], s[3] = t, v
        prev, self.prev = self.prev, (t, v, k)
        if prev is None or prev[1] is None or v is None:
            return                            # a frame without the value: nothing is known across it
        t1, v1, k1 = prev
        if k - k1 < 2:
            return                            # neighbouring slots: never a gap, as gap_s is two of the widest
        across = any(f is not None for f in self.fold_of[max(0, k1 + 1):k])
        if t - t1 <= self.gap_s and not across:   # an empty slot between two readings: the line goes on
            for i in range(max(0, 2 * k1 + 2), min(2 * self.n, 2 * k)):
                self.data[i] = round(v1 + (v - v1) * (self.at(i) - t1) / (t - t1), self.dec)
                self.tip[i] = v1
        elif self.slow:
            self.gaps.append((t1, v1, k1, t, v, k))

    def done(self) -> dict:
        data, tip, n, at = self.data, self.tip, self.n, self.at
        for k, (tmin, vmin, tmax, vmax) in self.slots.items():
            data[2 * k], data[2 * k + 1] = (vmin, vmax) if tmin <= tmax else (vmax, vmin)
            tip[2 * k], tip[2 * k + 1] = data[2 * k], data[2 * k + 1]
        dashed = [None] * (2 * n) if self.slow else None
        for t1, v1, k1, t2, v2, k2 in self.gaps:      # a gap: the two real readings joined, faintly
            a, b = 2 * k1 + 1, 2 * k2
            # Each end where it is drawn: its place in the period, or the reading itself beyond an edge.
            ta, va = (at(a), data[a]) if k1 >= 0 else (t1, v1)
            tb, vb = (at(b), data[b]) if k2 < n else (t2, v2)
            for i in range(max(0, a), min(2 * n - 1, b) + 1):
                dashed[i] = round(va + (vb - va) * (at(i) - ta) / (tb - ta), self.dec)
        return {"data": data, "tip": tip, "dashed": dashed}


def _chart_fold(lo, hi, busy, n, since=None):
    """The axis of n slots over [lo, hi) with the car's long stops folded: the time more than
    CHART_FOLD_MARGIN_S from every trip, charge and drive out of contact (`busy`, [(start, end)]) is stopped,
    and each stop longer than CHART_FOLD_MIN_S takes CHART_FOLD_SLOTS slots, the longest first while they take
    at most half the axis as drawn. Before `since`, when Mate began to watch the car, nothing is known: no stop
    either. The rest shares the other slots evenly in time, each stretch of it a whole number of them.
    Returns the slots' bounds and the folded stops [(start, end)], or None when nothing folds."""
    near = [(max(lo, a - CHART_FOLD_MARGIN_S), min(hi, b + CHART_FOLD_MARGIN_S)) for a, b in busy]
    if not any(b > a for a, b in near):
        return None                       # nothing but stops: folding would leave nothing to draw
    if since is not None and since > lo:
        near.append((lo, min(hi, since)))
    kept = []
    for a, b in sorted(near):
        if b <= a:
            continue
        if kept and a <= kept[-1][1]:
            kept[-1][1] = max(kept[-1][1], b)
        else:
            kept.append([a, b])
    stops, x = [], lo
    for a, b in kept:
        if a > x:
            stops.append((x, a))
        x = b
    if hi > x:
        stops.append((x, hi))
    long_ = sorted((s for s in stops if s[1] - s[0] > CHART_FOLD_MIN_S), key=lambda s: s[0] - s[1])
    # The shortest fold goes while the folds would be more than half the axis: its slots are fewer when the
    # rest is short, as a slot is CHART_MIN_SLOT_S at least.
    for m in range(min(len(long_), (n // 2) // CHART_FOLD_SLOTS), 0, -1):
        folds = sorted(long_[:m])
        pieces, x = [], lo                # (start, end, folded) in time order
        for a, b in folds:
            if a > x:
                pieces.append((x, a, False))
            pieces.append((a, b, True))
            x = b
        if hi > x:
            pieces.append((x, hi, False))
        open_ = [(a, b) for a, b, f in pieces if not f]
        rest = sum(b - a for a, b in open_)
        room = max(len(open_), min(n - m * CHART_FOLD_SLOTS, math.ceil(rest / CHART_MIN_SLOT_S)))
        if m * CHART_FOLD_SLOTS <= room:
            break
    else:
        return None
    # Each open stretch its share of the room, one slot at least, the leftover by the largest remainders.
    share = [room * (b - a) / rest for a, b in open_]
    count = [max(1, int(x)) for x in share]
    while sum(count) > room:              # a slot given to a stretch short of one comes from the one then most over
        count[min((i for i in range(len(open_)) if count[i] > 1), key=lambda i: share[i] - count[i])] -= 1
    for i in sorted(range(len(open_)), key=lambda i: count[i] - share[i])[:room - sum(count)]:
        count[i] += 1
    edges, i = [], 0
    for a, b, folded in pieces:
        k = CHART_FOLD_SLOTS if folded else count[i]
        i += not folded
        edges += [a + (b - a) * j / k for j in range(k)]
    return edges + [hi], folds


def _chart_spans_in_slots(spans, axis):
    """[(start, end, code)] laid flat on the slots: each slot gets the code covering most of it (on a tie the
    one later in chart_params.STATES, as in an overlap), and None only where no span touches it."""
    import chart_params as cp
    rank = {s: i for i, s in enumerate(cp.STATES)}
    n, edges = axis.n, axis.edges
    cover = [dict() for _ in range(n)]
    for a, b, code in spans:
        k = max(0, bisect.bisect_right(edges, a) - 1)
        while k < n:
            s0 = edges[k]
            if s0 >= b:
                break
            part = min(b, edges[k + 1]) - max(a, s0)
            if part > 0:
                cover[k][code] = cover[k].get(code, 0) + part
            k += 1
    return [max(c, key=lambda s: (c[s], rank.get(s, -1))) if c else None for c in cover]


def _chart_runs(spans):
    """(start, end) pairs as runs in time order, those that overlap or touch joined, and the runs' ends: the
    first run to end after a time is a bisection away."""
    runs = []
    for a, b in sorted(spans):
        if runs and a <= runs[-1][1]:
            runs[-1][1] = max(runs[-1][1], b)
        else:
            runs.append([a, b])
    return runs, [b for _, b in runs]


def _chart_outside(a, b, runs, ends):
    """The stretches of [a, b) outside `runs`, with their `ends` (_chart_runs), as (start, end) pairs in time
    order. It starts from the first run to end after `a`: a gap costs the runs it crosses, not those before it."""
    out, x, i = [], a, bisect.bisect_right(ends, a)
    while i < len(runs) and runs[i][0] < b:
        if runs[i][0] > x:
            out.append((x, runs[i][0]))
        x, i = runs[i][1], i + 1
    if x < b:
        out.append((x, b))
    return out


def _chart_flat(spans, start, end):
    """Overlapping (start, end, state) laid flat between `start` and `end`: where two overlap, the one
    later in chart_params.STATES wins; time no span covers is parked. One pass over the spans' ends, with
    a count of the spans of each state open."""
    import chart_params as cp
    marks = sorted((x, d, cp.STATES.index(s)) for a, b, s in spans if a < end and b > start and a < b
                   for x, d in ((max(a, start), 1), (min(b, end), -1)))
    open_ = [0] * len(cp.STATES)
    out, x = [], start

    def lay(a, b):
        state = cp.STATES[max((i for i, c in enumerate(open_) if c), default=0)]   # STATES[0] is parked
        if out and out[-1][2] == state:
            out[-1] = (out[-1][0], b, state)
        else:
            out.append((a, b, state))
    for t, d, i in marks:
        if t > x:
            lay(x, t)
            x = t
        open_[i] += d
    if end > x:
        lay(x, end)
    return out


def stats_chart(vehicle_id: int, lo: datetime, hi: datetime, keys: list, strip_keys: list, buckets: int,
                system: str, now: Optional[datetime] = None, fold: bool = False) -> dict:
    """Everything the Charts tab draws for one car over [lo, hi): a line per parameter, the car's state
    and the event strips on one axis of `buckets` slots (two places each), the time in each state, and
    how much of the period fresh readings cover. With `fold`, the car's long stops take a few slots each, a
    mark with no readings drawn in it, and its trips and charges the rest (_chart_fold); the totals and the
    cover are in time all the same.

    One walk over the period's rows on the (vehicle_id, recorded_at) index — never COALESCE(?, vehicle_id),
    which without SQLite's statistics walks the whole table — and on either side of it to the readings
    around it. It finds the readings (fresh frames: a car's clock newer than any before, or without one to
    order frames by a row that differs from the one before), the stretches with no rows at all and those
    where the car's clock stood still, each as long as it was, then cut to the period. A gap in a line is
    readings further apart than 30 min or two slots, whichever is longer, so 90 days do not fall apart into
    single strokes; a slow quantity is carried across it by a dashed line between the two real readings
    around it."""
    import chart_params as cp
    now = now or datetime.now(timezone.utc)
    lo, hi = lo.astimezone(timezone.utc), min(hi, now).astimezone(timezone.utc)   # as stored: compared as text
    iso_lo, iso_hi = lo.isoformat(), hi.isoformat()
    t_lo, t_hi = lo.timestamp(), hi.timestamp()
    width = max(CHART_MIN_SLOT_S, (t_hi - t_lo) / max(1, buckets))
    # `buckets` slots, fewer only of the least width: D / (D / buckets) can round to just above `buckets`.
    n = max(1, min(buckets, math.ceil((t_hi - t_lo) / CHART_MIN_SLOT_S)))
    params = [cp.BY_KEY[k] for k in keys]
    pos = [p for p in params if not p.column.startswith("ha:")]
    db = _get()
    grace = _heartbeat_grace_s()

    known, watched = chart_known_since(vehicle_id)
    start = max(t_lo, known.timestamp()) if known else t_hi      # nothing to say before Mate knew the car
    since = max(start, watched.timestamp()) if watched else start   # nor of a stop before it watched the car

    # The car's state: what Mate recorded, the rest parked. Sessions as far as the fold's margin around the
    # period: one ending just before it keeps its margin inside. No session began before Mate knew the car, so
    # the margin is counted back from then, never from a period's start in year 1.
    near_lo = datetime.fromtimestamp(start - CHART_FOLD_MARGIN_S, timezone.utc).isoformat() if known else iso_hi
    near_hi = (hi + timedelta(seconds=CHART_FOLD_MARGIN_S)).isoformat()
    spans, trips, charges_at, offline = [], [], [], []
    for a, b, rec in db.execute(
            "SELECT started_at, ended_at, reconstructed FROM trips WHERE vehicle_id = ? AND started_at < ? "
            "AND COALESCE(ended_at, '9999') > ?", (vehicle_id, near_hi, near_lo)):
        ta, tb = _utc(a), _utc(b) or now
        if ta:
            trips.append((ta.timestamp(), tb.timestamp()))
            spans.append((ta.timestamp(), tb.timestamp(), "out_of_contact" if rec else "driving"))
    for a, b, kind in db.execute(
            "SELECT started_at, COALESCE(ended_at, closed_at), charge_type FROM charges WHERE vehicle_id = ? "
            "AND started_at < ? AND COALESCE(ended_at, closed_at, '9999') > ?", (vehicle_id, near_hi, near_lo)):
        ta, tb = _utc(a), _utc(b) or now
        if ta:
            charges_at.append((ta.timestamp(), tb.timestamp()))
            spans.append((ta.timestamp(), tb.timestamp(),
                          {"AC": "charging_ac", "DC": "charging_dc"}.get(kind, "charging")))
    for a, b in db.execute("SELECT started_at, ended_at FROM offline_gaps WHERE vehicle_id = ? AND started_at < ? "
                           "AND ended_at > ?", (vehicle_id, near_hi, near_lo)):
        if _utc(a) and _utc(b):
            offline.append((_utc(a).timestamp(), _utc(b).timestamp()))
            spans.append((*offline[-1], "out_of_contact"))
    charging, charge_ends = _chart_runs(charges_at)

    folded = _chart_fold(t_lo, t_hi, trips + charges_at + offline, n, since) if fold else None
    folds = folded[1] if folded else []
    axis = _ChartAxis(folded[0] if folded else [t_lo + k * width for k in range(n + 1)], folds)
    n = axis.n                                            # a fold of little time to share gives fewer slots
    # A gap is readings further apart than two of the widest slots outside the folds, so that readings in
    # neighbouring slots are never one.
    gap_s = max(CHART_SILENT_S, 2 * max(b - a for k, (a, b) in enumerate(pairwise(axis.edges)) if axis.fold_of[k] is None))

    cols = "".join(f", ({p.column}) AS c{i}" for i, p in enumerate(pos))
    sql = (f"SELECT recorded_at, frame_ts, {', '.join(_CHART_IDENTITY)}{cols} FROM positions "
           "WHERE vehicle_id = ? AND recorded_at {} ORDER BY recorded_at {}")

    future_ms = gps_position.FUTURE_CLOCK_MS

    def clock(frame, t):
        """The car's clock (ms) of a row written at `t`, or None when it has none to order frames by: as for the
        car's position (gps_position), none, not positive, or further ahead of Mate's than FUTURE_CLOCK_MS."""
        return frame if frame is not None and 0 < frame <= t * 1000 + future_ms else None

    def before_clock(frame):
        """FUTURE_CLOCK_MS before the car's clock `frame`, as rows are stamped: no row written earlier has a newer one."""
        return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=frame - future_ms)).isoformat()

    lines = {p.key: _ChartLine(axis, gap_s, p.slow, cp.decimals(p, system)) for p in params}

    def read(r, t, k):
        for i, p in enumerate(pos):
            v = r[f"c{i}"]
            lines[p.key].add(t, None if v is None else cp.convert(p, v, system), k)

    def newest_before(iso, frame):
        """The newest of the car's clocks in the rows before `iso` that the clock `frame` may be no newer than, or
        None: a row written earlier than FUTURE_CLOCK_MS before `frame` has an older clock."""
        rows = db.execute("SELECT recorded_at, frame_ts FROM positions WHERE vehicle_id = ? AND recorded_at >= ? "
                          "AND recorded_at < ? AND frame_ts > 0", (vehicle_id, before_clock(frame), iso))
        return max((f for a, f in rows if (rt := _utc(a)) and clock(f, rt.timestamp())), default=None)

    # One walk over the rows, each fresh one straight onto the lines (a long period's are not held), to the first
    # fresh row after the period whose car's clock is after it too. It begins at the last reading before the
    # period. Going back from the period, that is a row without the car's clock that differs from the row before
    # it: the newest clock before it is looked up only when a row with one comes (`seek`). Or, at a row with the
    # car's clock, the walk begins FUTURE_CLOCK_MS before that clock: no row written earlier can be newer, and
    # the newest frame comes after. What it finds without rows or a fresh frame is the car's history, cut to the
    # period only after: a short period says of its time what a longer one does.
    before = db.execute(sql.format("< ?", "DESC LIMIT 1"), (vehicle_id, iso_lo)).fetchone()
    begin, seek, later = iso_lo, False, None
    for p in db.execute(sql.format("< ?", "DESC"), (vehicle_id, iso_lo)):
        pt = _utc(p["recorded_at"])
        if pt is None:
            continue
        if later is not None and p[2:] != later[2:]:
            break
        if clock(p["frame_ts"], pt.timestamp()) is not None:
            begin, later = before_clock(p["frame_ts"]), None
            break
        later = p
    if later is not None:
        begin, seek = later["recorded_at"], True
    no_rows, silent = [], []
    prev_t = known.timestamp() if known and not before else None     # from when Mate knew the car to its first row
    prev_ident = fresh_at = newest = None
    past = False
    no_clock = None                    # a row of the period without the car's clock; the row before tells if none
    for r in db.execute(sql.format(">= ?", ""), (vehicle_id, begin)):
        rt = _utc(r["recorded_at"])
        if rt is None:
            continue
        t = rt.timestamp()
        if prev_t is not None and t - prev_t > grace:
            no_rows.append((prev_t, t))
        frame, ident = r["frame_ts"], r[2:]
        if frame is not None and not 0 < frame <= t * 1000 + future_ms:
            frame = None                                          # clock(), written out: a call a row slows a long period
        at = t if frame is None else min(frame / 1000, t)        # on the car's own clock, never ahead of the row
        # A frame is a reading when newer than every one before: not one served again, nor one Mate wrote again with
        # a field changed after a command. Without the car's clock a row is one when it differs from the row before.
        if frame is None:
            new = ident != prev_ident
        else:
            if seek:
                newest, seek = newest_before(begin, frame), False
            new = newest is None or frame > newest
            if new:
                newest = frame
        if t_lo <= t < t_hi:
            no_clock = no_clock or frame is None
        # Without the car's clock a repeat cannot be told from a reading the same as the last: the cover counts it.
        if (new or frame is None) and (fresh_at is None or at > fresh_at):   # a late frame takes back no cover
            if fresh_at is not None and at - fresh_at > CHART_SILENT_S:
                silent.append((fresh_at, at))
            fresh_at = at
        prev_t, prev_ident = t, ident
        if new and not past:
            read(r, t, -1 if t < t_lo else axis.slot(t) if t < t_hi else n)
            past = t >= t_hi           # the line's first reading after the period: its last
        if past and fresh_at >= t_hi:  # and the car's clock past it too: a frame can come long after its time
            break
    else:                              # no fresh row after the period: the rows end, and nothing came since
        now_t = now.timestamp()
        if prev_t is not None and now_t - prev_t > grace:
            no_rows.append((prev_t, now_t))
        if fresh_at is not None and min(now_t, prev_t) - fresh_at > CHART_SILENT_S:
            silent.append((fresh_at, min(now_t, prev_t + grace)))
    if no_clock is None:
        bt = _utc(before["recorded_at"]) if before is not None else None
        no_clock = bt is not None and clock(before["frame_ts"], bt.timestamp()) is None
    for p in params:
        if p.column.startswith("ha:"):
            q = "SELECT recorded_at, value FROM ha_samples WHERE vehicle_id = ? AND kind = ? AND recorded_at "
            line, kind = lines[p.key], p.column[3:]
            for sql_end, args, k in (("< ? ORDER BY recorded_at DESC LIMIT 1", (iso_lo,), -1),
                                     (">= ? AND recorded_at < ? ORDER BY recorded_at", (iso_lo, iso_hi), None),
                                     (">= ? ORDER BY recorded_at LIMIT 1", (iso_hi,), n)):
                for a, v in db.execute(q + sql_end, (vehicle_id, kind, *args)):
                    t = _utc(a).timestamp()
                    line.add(t, cp.convert(p, v, system), axis.slot(t) if k is None else k)
    lines = {key: line.done() for key, line in lines.items()}

    in_trip, trip_ends = _chart_runs(trips)

    def by_trips(a, b, outside):
        x, i = a, bisect.bisect_right(trip_ends, a)
        while x < b and i < len(in_trip) and in_trip[i][0] < b:
            ta, tb = in_trip[i]
            if ta > x:
                spans.append((x, ta, outside))
            spans.append((max(x, ta), min(tb, b), "silent"))
            x, i = min(tb, b), i + 1
        if x < b:
            spans.append((x, b, outside))
    try:
        keep = int(get_setting("positions_retention_days", "0") or 0)
    except ValueError:
        keep = 0
    edge = None
    if keep > 0:
        edge = now.timestamp() - keep * 86400
        # As prune_positions: the car's open trip keeps its rows from its start.
        open_since = _utc(db.execute("SELECT MIN(started_at) FROM trips WHERE vehicle_id = ? AND ended_at IS NULL",
                                     (vehicle_id,)).fetchone()[0])
        if open_since:
            edge = min(edge, open_since.timestamp())
    # No rows older than the retention keeps them were removed: nothing is said of the car then, asleep or
    # silent, but what Mate keeps of it, the trips and charges that show through.
    gone = [(a, min(b, edge)) for a, b in no_rows if edge is not None and a < edge]
    gone_ends = [b for _a, b in gone]
    # Silence is the car's in a trip; out of one it sleeps.
    for a, b in silent:
        for x, y in _chart_outside(a, b, gone, gone_ends):
            by_trips(x, y, "asleep")
    # No rows while driving is the car's silence too: the poller writes no row for a repeated frame then. A
    # charge Mate knows of shows through them as through its sleep: that nothing came is the cover's to say.
    for a, b in no_rows:
        for x, y in _chart_outside(a, b, charging, charge_ends):
            if edge is not None and x < edge:
                spans.append((x, min(y, edge), "removed"))
                x = edge
            if x < y:
                by_trips(x, y, "no_readings")
    flat = _chart_flat(spans, start, t_hi) if start < t_hi else []
    totals = {}
    for a, b, s in flat:
        totals[s] = totals.get(s, 0) + (b - a)
    states = _chart_spans_in_slots(flat, axis)

    # Why there were no readings, while poll_log still knows (it keeps a week).
    reasons = {}
    gaps = [(a, b) for a, b, s in flat if s == "no_readings"]
    if gaps:
        oldest = db.execute("SELECT MIN(at) FROM poll_log").fetchone()[0]
        oldest = _utc(oldest).timestamp() if oldest else None
        polls = sorted((_utc(a).timestamp(), o) for a, o in db.execute(
            "SELECT at, outcome FROM poll_log WHERE kind = 'poll' AND vehicle_id = ? AND at >= ? AND at < ?",
            (vehicle_id, datetime.fromtimestamp(gaps[0][0], timezone.utc).isoformat(),
             datetime.fromtimestamp(gaps[-1][1], timezone.utc).isoformat())))
        poll_at = [t for t, _ in polls]
        for a, b in gaps:                   # each gap the polls inside it, not all of them
            seen = {o for _, o in polls[bisect.bisect_right(poll_at, a):bisect.bisect_left(poll_at, b)]}
            why = ("unknown" if oldest is None or a < oldest else "refused" if "refused" in seen
                   else "failed" if "failed" in seen else "not_running" if not seen else "unknown")
            reasons[why] = reasons.get(why, 0) + (b - a)

    # An event's start and end are the rows of its kind next to each other in the order they were written, as
    # on the Events page (a stepped host clock can put an end before its start); each is then where the car's
    # clock puts it, never after Mate wrote it (a reading too is never ahead of its row), Mate's time when the
    # frame had no clock, and the pair is in the period when it overlaps it.
    strips = {}
    for s in (cp.STRIP_BY_KEY[k] for k in strip_keys):
        on = []
        for kind in s.kinds:
            began = None
            for r in _event_rows(db, vehicle_id, (kind,), lo, hi):      # the period's, not the kind's history
                state, wrote, frame = r["state"], _utc(r["at"]), r["frame_ts"]
                ts = wrote.timestamp() if wrote else None
                if (frame or 0) > 0:
                    ts = frame / 1000 if ts is None else min(frame / 1000, ts)
                if ts is None:
                    continue
                if state:
                    began = ts
                elif began is not None:
                    if began < t_hi and ts > t_lo:
                        on.append((began, ts, 1))
                    began = None
            if began is not None and began < t_hi:
                on.append((began, t_hi, 1))
        slots = _chart_spans_in_slots(on, axis)          # one code: any touch, so a minute shows in 90 days
        strips[s.key] = [1 if x else None for k in range(n) for x in (slots[k], slots[k])]

    # What fresh readings cover is the time between them, whatever the car was doing: a charge the car
    # said nothing through is on the strip as Mate recorded it, and not covered.
    period, lost, x = t_hi - start, 0.0, start
    for a, b in sorted([*silent, *no_rows, *((a, b) for a, b, s in spans if s in ("out_of_contact", "removed"))]):
        a, b = max(a, x), min(b, t_hi)
        if b > a:
            lost, x = lost + (b - a), b
    return {
        "times": [int(axis.at(i) * 1000) for i in range(2 * n)], "lines": lines, "folds": folds,
        "fold_of": [x for x in axis.fold_of for _ in (0, 1)],
        "states": [x for k in range(n) for x in (states[k], states[k])],
        "strips": strips, "totals": totals, "reasons": reasons, "no_clock": no_clock,
        "coverage": (period - lost) / period if period > 0 else 0.0,
        "lo": t_lo, "hi": t_hi, "start": start,
    }


def get_charge_power_curve(charge_id: int) -> dict:
    """Per-sample readings of one session, for the chart under the charge: the charging power and
    the SoC, and beside them what the car said at each poll — the coldest cell's temperature, the
    minutes it thought were left — and the outside temperature of its spot from the weather, where
    that is switched on. Not its range estimate: through a charge it climbs with the SoC (r >= 0.998
    on 29 real charges of a B10), so a line of it would only repeat the SoC's. A reading the poll did not carry is None, a hole in the
    line, never a 0; the car's countdown is stored only while it runs, so its line ends where the
    car stopped counting.
    Power = |pack_voltage(1177) x pack_current(1178)| / 1000 — the same value as the
    HA `sensor.leapmotor_charging_power`. NOT rounded to 1 decimal (that flattens the
    curve); kept at 3 decimals so the real variation shows. Samples come from the
    general `positions` log (may be pruned over time → empty for very old sessions)."""
    db = _get()
    ch = db.execute("SELECT started_at, ended_at FROM charges WHERE id = ? AND vehicle_id = COALESCE(?, vehicle_id)",
                    (charge_id, _current_vehicle_id())).fetchone()
    if not ch:
        return {"power": [], "soc": [], "times": [], "battery_temp": [], "outside_temp": [],
                "remaining_min": []}
    cols = ("recorded_at, charge_voltage_v, charge_current_a, soc, battery_min_temp, outside_temp, "
            "remaining_charge_min")
    start, end, pieces = _charge_group_span(db, charge_id, ch["started_at"], ch["ended_at"])
    if end:
        # Cap the upper bound at the next charge's start so an orphan/overlapping charge
        # (whose ended_at bled past a later charge — see close_orphan_charges) cannot absorb
        # the next charge's power samples into its curve. That leak would inflate BOTH the
        # AC-vs-DC wallbox comparison AND the HOME cost (which bills the AC energy derived from
        # this curve) — GitHub #24. Mirrors _charge_active_window / compute_cost. For a normal
        # charge the next charge starts after ended_at → no cap, identical behaviour.
        lo, hi, excl = _power_window_bounds(db, start, end, pieces)
        rows = db.execute(
            f"SELECT {cols} FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " AND recorded_at >= ? AND recorded_at "
            + ("<" if excl else "<=")
            + " ? ORDER BY recorded_at",
            (_current_vehicle_id(), lo, hi),
        ).fetchall()
    else:
        # Still in progress, open upper bound: every parked reading since the start, so a pause
        # (the car stopped, the cable still in) is drawn as 0 kW and the chart goes on growing.
        rows = db.execute(
            f"SELECT {cols}, charging, charge_current_a <= -{_CHARGE_SAMPLE_MIN_A} AS charging_current FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND recorded_at >= ? "
            "AND COALESCE(speed_kmh, 0) <= 2 AND COALESCE(gear, 'P') = 'P' ORDER BY recorded_at",
            (_current_vehicle_id(), start),
        ).fetchall()
    power, soc, times = [], [], []
    for r in rows:
        v = r["charge_voltage_v"] or 0
        a = r["charge_current_a"] or 0
        paused = end is None and not (r["charging"] == 1 or r["charging_current"])
        power.append(0.0 if paused else round(abs(v * a) / 1000.0, 3))
        soc.append(r["soc"])
        times.append(r["recorded_at"])  # raw UTC ISO — the chart's clock, and the wallbox history's alignment
    return {"power": power, "soc": soc, "times": times,
            "battery_temp": [r["battery_min_temp"] for r in rows],
            "outside_temp": [r["outside_temp"] for r in rows],
            "remaining_min": [r["remaining_charge_min"] for r in rows]}


def _wallbox_sample_kinds() -> dict[str, str]:
    """The roles of the wallbox mapping and the kinds `ha_samples` keeps their readings under. The names live
    with the table, in the poller's dependency-free module; on the path for the length of one import, since
    the two directories share module names."""
    poller = str(Path(__file__).resolve().parent.parent / "poller")
    sys.path.insert(0, poller)
    try:
        from schema import WALLBOX_ENERGY_KWH, WALLBOX_POWER_KW
    finally:
        sys.path.remove(poller)
    return {"power": WALLBOX_POWER_KW, "energy": WALLBOX_ENERGY_KWH}


# At import, not per read: the two directories share module names, and a path changed while another thread imports
# would hand it the poller's module.
WALLBOX_SAMPLE_KINDS = _wallbox_sample_kinds()


def wallbox_power_samples(lo: str, hi: str) -> list[tuple[float, float]]:
    """The wallbox's power as the poller read it from `lo` to `hi` (raw UTC ISO, as positions are stamped), as
    sorted (epoch, value): the shape ha_client.get_history gives, so a line drawn from Home Assistant's history
    draws from here unchanged. Empty for a charge none were kept for."""
    import ha_client
    kind = WALLBOX_SAMPLE_KINDS["power"]
    rows = _get().execute(
        "SELECT recorded_at, value FROM ha_samples WHERE vehicle_id = COALESCE(?, vehicle_id) AND kind = ? "
        "AND recorded_at >= ? AND recorded_at <= ? ORDER BY recorded_at",
        (_current_vehicle_id(), kind, lo, hi)).fetchall()
    return [(ha_client.epoch(r["recorded_at"]), r["value"]) for r in rows]


def home_or_unconfirmed_charges_without_wallbox_samples() -> list[sqlite3.Row]:
    """Finished charges at home, or not typed yet (no type, or the old "MANUAL") and so maybe at home, a merged
    group's parent and not its pieces, with no wallbox reading kept over their span: the ones from before Mate
    kept them, newest first, which is where Home Assistant's history still reaches."""
    return _get().execute(
        "SELECT c.id, c.vehicle_id FROM charges c WHERE c.ended_at IS NOT NULL "
        "AND (c.location_type IS NULL OR c.location_type IN ('HOME', 'MANUAL')) "
        "AND c.merged_into_id IS NULL AND c.vehicle_id = COALESCE(?, c.vehicle_id) AND NOT EXISTS ("
        "SELECT 1 FROM ha_samples s WHERE s.vehicle_id = c.vehicle_id AND s.kind = ? "
        "AND s.recorded_at BETWEEN c.started_at AND c.ended_at) ORDER BY c.started_at DESC",
        (_current_vehicle_id(), WALLBOX_SAMPLE_KINDS["power"])).fetchall()


def save_wallbox_samples(vehicle_id: int, times: list[str], kept: dict[str, list]) -> int:
    """Keep readings of the wallbox at the car's instants, {kind: values aligned to `times`}; a None is no
    reading and leaves no row, nor does a reading already kept at that instant, so a charge read again is
    kept once. Returns the rows written."""
    rows = [(vehicle_id, t, kind, float(v), vehicle_id, kind, t) for kind, values in kept.items()
            for t, v in zip(times, values) if v is not None]
    if not rows:
        return 0
    db = _conn_rw()
    before = db.total_changes
    db.executemany("INSERT INTO ha_samples (vehicle_id, recorded_at, kind, value) SELECT ?, ?, ?, ? WHERE NOT EXISTS ("
                   "SELECT 1 FROM ha_samples WHERE vehicle_id = ? AND kind = ? AND recorded_at = ?)", rows)
    written = db.total_changes - before
    db.commit()
    db.close()
    return written


def latest_charge_id_with_power() -> int | None:
    """Most recent charge that still has per-sample data (for the Wallbox page chart)."""
    db = _get()
    row = db.execute(
        "SELECT c.id FROM charges c WHERE c.vehicle_id = COALESCE(?, c.vehicle_id) AND EXISTS ("
        "  SELECT 1 FROM positions p WHERE p.vehicle_id = c.vehicle_id AND " + _charging_sample("p") + 
        "  AND p.recorded_at >= c.started_at"
        "  AND (c.ended_at IS NULL OR p.recorded_at <= c.ended_at)"
        ") ORDER BY c.started_at DESC LIMIT 1",
        (_current_vehicle_id(),)
    ).fetchone()
    return row["id"] if row else None


def charges_with_power(limit: int = 30) -> list[dict]:
    """Recent HOME charges (= the wallbox) that still have a power curve — raw
    {id, started_at, energy_added_kwh}. Only HOME charges are relevant to the
    wallbox comparison: public/away charges (and unconfirmed NULL ones) are excluded,
    which also avoids attributing another car's wallbox session to this car.

    Unlike _wallbox_home_charges_raw's own EXISTS, the `OR` in the upper bound here is NOT
    dead — an open charge (`ended_at IS NULL`) is still a candidate, so the NULL branch can
    fire for real. An OR still can't become an index constraint, so `COALESCE(c.ended_at,
    '9999')` keeps the same "open charge always qualifies" meaning while giving SQLite a
    single comparable upper bound to search on (#363)."""
    db = _get()
    rows = db.execute(
        "SELECT c.id, c.started_at, c.energy_added_kwh FROM charges c "
        "WHERE c.vehicle_id = COALESCE(?, c.vehicle_id) AND c.location_type = 'HOME' AND EXISTS ("
        "  SELECT 1 FROM positions p WHERE p.vehicle_id = c.vehicle_id AND " + _charging_sample("p") +
        "  AND p.recorded_at >= c.started_at"
        "  AND p.recorded_at <= COALESCE(c.ended_at, '9999')"
        ") ORDER BY c.started_at DESC LIMIT ?",
        (_current_vehicle_id(), limit),
    ).fetchall()
    return [dict(r) for r in rows]


def _wallbox_home_charges_raw() -> list[dict]:
    """All-time HOME charges that still have a power curve (same gate as charges_with_power,
    but selecting BOTH energy columns and unbounded — the Wallbox calendar's month totals and
    year-jump need the full history, not just the newest 30).

    The "has a power curve" check is a correlated EXISTS subquery against `positions`. Its
    upper bound used to read `(c.ended_at IS NULL OR p.recorded_at <= c.ended_at)` — an OR that
    is DEAD in this query (`c.ended_at IS NOT NULL` is already required three lines up), but an
    OR can never become an index constraint, so SQLite used only the lower bound and walked
    forward through however much of `positions` came after a charge with no matching sample.
    Dropping the dead branch lets it use BOTH bounds (`recorded_at>? AND recorded_at<?`).

    ProtossBlaster found this reading the diagnosis on #363 — an earlier version of this fix
    scanned every qualifying sample in `positions` into a Python list once per page load and
    checked each charge against it, which measured WORSE on his real bench (381k positions, 32
    HOME charges, none missing a sample): the `EXISTS` costs 0.0ms there either way, since it
    stops at the first match, while the Python scan paid ~41ms unconditionally, twice per page
    load. This one-line fix costs the same 0.0ms on that install and turns the pathological case
    (a charge with NO sample) from an 18.4ms table walk into another 0.0ms index search — so it
    wins on both shapes of database, with neither a Python-side list nor a hand-rolled binary
    search to keep in step with the schema."""
    db = _get()
    # ⚠️ COMPLETED charges only (Silvio, 06/08/26). While the energy is still flowing the meter
    # lags the car — @Wartopia's live 6 August charge read 2.74 kWh from the wall against 4.03
    # into the battery — so a running session drags every comparison on this page for as long as
    # the cable is in. Measured: 89.3 % became 93.6 % the moment one joined. Its own guards have
    # not run yet either: the ceiling and stuck-counter backstops fire at finalize_charge.
    rows = db.execute(
        "SELECT c.id, c.started_at, c.ended_at, c.energy_added_kwh, c.ac_energy_kwh FROM charges c "
        "WHERE c.vehicle_id = COALESCE(?, c.vehicle_id) AND c.location_type = 'HOME' "
        + ("AND c.merged_into_id IS NULL " if _charges_have_merge(db) else "")
        + "AND c.ended_at IS NOT NULL AND EXISTS ("
        "  SELECT 1 FROM positions p WHERE p.vehicle_id = c.vehicle_id AND " + _charging_sample("p") +
        "  AND p.recorded_at >= c.started_at AND p.recorded_at <= c.ended_at"
        ") ORDER BY c.started_at DESC",
        (_current_vehicle_id(),)).fetchall()
    # One entry per SESSION: two rows here are two Home Assistant history fetches and two
    # attributions for one plug-in, and the window has to reach the real end — stopping at the
    # first piece would leave the rest of the meter's kilowatt-hours outside it.
    kids = _charge_children_by_parent(db)
    return [_charge_group_stats(dict(r), kids.get(r["id"], [])) for r in rows]


def wallbox_session_energy(charge) -> dict:
    """One charge's AC-vs-DC comparison, from the STORED columns.

    The per-session twin of wallbox_ac_dc_totals, and it exists for the same reason: the day drawer
    and the sessions tree used to re-derive this by integrating the wallbox power sensor's Home
    Assistant history, one fetch per session, while the poller had already written the meter's own
    kWh onto the row (#229). Efficiency only when both figures are there — a battery figure with no
    meter figure is not a comparison.
    """
    get = charge.get if hasattr(charge, "get") else charge.__getitem__
    try:
        ac, dc = get("ac_energy_kwh"), get("energy_added_kwh")
    except (KeyError, IndexError):
        return {"ac_kwh": None, "dc_kwh": None, "eff": None}
    ac = ac if (ac and ac > 0) else None
    dc = dc if (dc and dc > 0) else None
    return {"ac_kwh": round(ac, 2) if ac else None,
            "dc_kwh": round(dc, 2) if dc else None,
            "eff": _round1(charge_efficiency(ac, dc))}


def _round1(x):
    """A tenth, for the pages whose contract is a tenth — None passes through."""
    return None if x is None else round(x, 1)


def charge_efficiency(ac, dc):
    """DC into the battery over AC from the wall, as a percentage — or None when that ratio would
    be a claim nobody can make (#295 @gm27271).

    The one definition, because there were two: the charge card hid a ratio above 100 % from the
    day it was written, the Wallbox page printed his 130.4 % and — the macro asking only whether
    the number is ≥ 88 — coloured it GREEN. A charge cannot put into the battery more than the wall
    gave it, so above 100 % the two figures are not comparable and the honest output is nothing.
    100 % itself stays: a coarse meter and a small charge land there legitimately.

    ⚠️ This withholds a RATIO. It never decides which of the two figures is wrong and never
    discards one — `poller/db.py` is deliberate that a DC figure resting on a battery capacity the
    owner types in must not be allowed to discredit a measured one. Both kWh stay on screen.

    ⚠️ Returned UNROUNDED, and the threshold reads the unrounded number. Rounding first made the
    function wrong twice over (@arekm, found on the v3.17.4 code while rebasing #297): 25.01 kWh
    into the battery for 25.00 from the wall is 100.04 %, impossible, but rounds to exactly 100.0
    and slipped through its own test; and the card, which rounds again for display, turned 85.48 %
    into 85.5 and then into 86 — a point higher than the same charge read in v3.17.3. Callers that
    publish a tenth round it themselves.
    """
    if not ac or not dc or ac <= 0 or dc <= 0:
        return None
    eff = 100 * dc / ac
    return eff if eff <= 100 else None


def charge_energy_view(c) -> dict:
    """Which kWh ONE charge leads with, and what stands under it — the charge card's rule, in the
    one place the card and the Overview's Last-charge tile both read it from.

        headline_kwh    the wallbox counter on a HOME charge that has one (`show_wb` on the card),
                        else the battery figure — or, on a merged charge whose pieces bill on
                        different figures, what they bill (`_billed_kwh`)
        headline        'wallbox' | 'battery' | 'delivered'
        has_home_meter  a stored home-meter reading, even if it covers only part of a group;
                        keeps the solar/gross editors independent of the headline variant
        battery_kwh     the battery figure, shown under the headline in the other two variants
        wallbox_eff     `charge_efficiency(counter, battery)` in the wallbox variant — the one
                        definition the Wallbox page reads too (#295) — or None
        gross_kwh       the charger's own kWh (#222) where the owner typed one — whichever figure
                        leads: the field that holds it keeps showing what was typed even on a home
                        charge the meter measured (re-tagged after typing), it is the CARD that
                        decides not to offer the field there
        gross_eff       100 × battery ÷ typed figure, unrounded, only when the typed figures
                        cover the whole charge, or None
        gross_lost_kwh  typed figure − battery, when `gross_eff` is shown

    A merged charge leads with the counter only when the counter measured EVERY piece: on 12 kWh
    metered for the first piece and nothing for the second, the group's summed columns read as
    "HOME with a counter" and the card said "12.0 kWh wallbox (billed)" over a cost computed on 17.
    Such a charge — a meter or a typed figure covering some pieces and not others — leads with the
    figure it bills, under the word the totals use for the same sum, and the battery figure under
    it; the gross line stays what it is on any card, the typed figure and the way to type one.
    A single charge never takes that variant: its billed figure IS the counter, the typed figure
    or the battery one.

    An efficiency is hidden when it would be nonsense: `wallbox_eff` above 100 % (charge_efficiency
    decides that) and `gross_eff` when the typed figure is not above the battery one. The two thresholds differ at
    exactly 100 % (the wallbox shows it, the gross hides it): that is how the two partials behaved
    before the rule moved here, kept as found; levelling them is a separate change.

    Not `wallbox_session_energy`: that one rounds, returns None on a zero battery figure and serves
    the Wallbox page's own colour thresholds."""
    ac = c.get("ac_energy_kwh")
    dc = c.get("energy_added_kwh") or 0
    g = c.get("gross_kwh")
    out = {"headline_kwh": dc, "headline": "battery", "battery_kwh": dc, "wallbox_eff": None,
           "gross_kwh": None, "gross_eff": None, "gross_lost_kwh": None,
           "has_home_meter": _metered_at_home(c)}
    if all(_metered_at_home(p) for p in c.get("_pieces") or [c]):
        out["headline_kwh"], out["headline"] = ac, "wallbox"
        out["wallbox_eff"] = charge_efficiency(ac, dc)
    else:
        billed = _billed_kwh(c)
        if abs(billed - (g if g and g > 0 else dc)) > 1e-9:
            out["headline_kwh"], out["headline"] = billed, "delivered"
    if g and g > 0:
        out["gross_kwh"] = g
        pieces = c.get("_pieces")
        # The battery sum covers the whole charge; a partial gross cannot measure its losses.
        covers_charge = not pieces or None not in _gross_figures(pieces)[1]
        if covers_charge and dc and g - dc > 0:
            out["gross_eff"], out["gross_lost_kwh"] = 100 * dc / g, g - dc
    return out


def wallbox_ac_dc_totals(charges) -> dict:
    """AC delivered vs DC into the battery over a set of charges, from the STORED columns.

    The one place that arithmetic lives, because there were two and they disagreed on the same
    screen (#229 @Wartopia: 141.5 % on the tiles, 92.5 % on the calendar underneath). The tiles were
    written on 3 June, when `ac_energy_kwh` did not exist yet and the only way to know the wall's
    kWh was to integrate the power sensor's Home Assistant history for every session, on every page
    load. The column arrived on 9 June; nobody moved them onto it.

    ⚠️ A charge counts only when it has BOTH figures. Adding its battery kWh while adding no meter
    kWh is what pushes the ratio above 100 % — the car cannot take more than the wall gave. And it
    is not a corner case: `finalize_charge` deliberately NULLs `ac_energy_kwh` when the counter ran
    away (#46) or stood still (#215), and every HOME charge recorded before the wallbox was
    configured has no meter figure at all.

    `skipped` is returned rather than swallowed: a total built on 3 charges of 10 is a different
    claim from one built on all 10, and the caller may want to say so.
    """
    ac = dc = 0.0
    counted = skipped = 0
    for c in charges:
        a = c.get("ac_energy_kwh") if hasattr(c, "get") else c["ac_energy_kwh"]
        d = c.get("energy_added_kwh") if hasattr(c, "get") else c["energy_added_kwh"]
        if not a or not d or a <= 0 or d <= 0:
            skipped += 1
            continue
        ac += a
        dc += d
        counted += 1
    if not counted:
        return {"ac": None, "dc": None, "eff": None, "counted": 0, "skipped": skipped}
    return {"ac": round(ac, 2), "dc": round(dc, 2),
            "eff": _round1(charge_efficiency(ac, dc)),
            "counted": counted, "skipped": skipped}


def get_wallbox_calendar_month(year: int, month: int) -> dict:
    """Per-day AC(wallbox)/DC(battery) totals for the Wallbox calendar's Month view — uses
    the ALREADY-STORED charge columns (ac_energy_kwh/energy_added_kwh), not the per-session
    HA-history integration main.py's _session_energy does. That stays lazy, computed only
    for the one day the user opens (see get_wallbox_calendar_day) instead of for every
    session up front — each call is a live Home Assistant history fetch."""
    per_day: dict[int, list] = {}
    month_rows = []
    for c in _wallbox_home_charges_raw():
        dt = _local_dt(c["started_at"])
        if dt is None or dt.year != year or dt.month != month:
            continue
        per_day.setdefault(dt.day, []).append(c)
        month_rows.append(c)
    # Through the SAME helper the lifetime tiles use, so the two figures on this one screen cannot
    # drift apart again — which is exactly how #229 happened. It also fixes the hole this loop had
    # of its own: it added a charge's battery kWh even when its meter kWh was missing, so a month
    # containing a dropped counter (#46/#215) or a pre-wallbox charge read above 100 %.
    days = {d: {**wallbox_ac_dc_totals(rows), "count": len(rows)} for d, rows in per_day.items()}
    total = {**wallbox_ac_dc_totals(month_rows), "count": len(month_rows)}
    return {"year": year, "month": month, "days": days, "total": total}


def get_wallbox_calendar_day(year: int, month: int, day: int) -> list[dict]:
    """{id, time} for each HOME-with-power charge on ONE calendar day, most-recent-first —
    the day-drawer computes each session's precise AC/DC comparison (_session_energy,
    main.py) lazily per row, not all up front like the old accordion did."""
    out = []
    for c in _wallbox_home_charges_raw():
        dt = _local_dt(c["started_at"])
        if dt and dt.year == year and dt.month == month and dt.day == day:
            # The two figures come from the row, not from a Home Assistant history fetch per
            # session (#229). Same numbers as the tiles and the month strip above — one screen,
            # one answer.
            out.append({"id": c["id"], "time": dt.strftime("%H:%M"), "_sort": c["started_at"],
                        **wallbox_session_energy(c)})
    out.sort(key=lambda s: s["_sort"], reverse=True)
    for s in out:
        del s["_sort"]
    return out


def get_wallbox_years() -> list[int]:
    """Distinct years (local time, most recent first) with at least one HOME charge that
    has a power curve — populates the Wallbox calendar's year-jump pills."""
    years = {dt.year for dt in (_local_dt(c["started_at"]) for c in _wallbox_home_charges_raw()) if dt}
    return sorted(years, reverse=True)


def is_home_charge(charge_id: int) -> bool:
    """True only when the charge is tagged HOME (= the wallbox)."""
    db = _get()
    row = db.execute("SELECT location_type FROM charges WHERE id = ? AND vehicle_id = COALESCE(?, vehicle_id)",
                     (charge_id, _current_vehicle_id())).fetchone()
    return bool(row) and row["location_type"] == "HOME"


def unconfirmed_charges_count() -> int:
    """How many FINISHED charges still have no REAL type set → need confirming. In-progress
    charges (ended_at NULL) are excluded: they can't be confirmed until they end, otherwise the
    banner would never clear while charging.

    "No real type" is `location_type IS NULL` OR the literal leftover `'MANUAL'` — a charge stuck
    there (from before cost_manual existed) shows the same "❓ Da confermare" badge as a NULL one
    (CHARGE_TYPES has no 'MANUAL' key either), so the banner counting only NULL silently missed it:
    the badge said unconfirmed, the banner didn't count it. Same fix in newest_unconfirmed_charge_id
    below.

    Minus the charges priced by hand (`is_manual_charge`): those read "✎ Manual", and the owner
    already answered for them — asking again was the regression of add-on #2."""
    db = _get()
    row = db.execute(
        # Only whole charges: a merged child is not a charge the user can confirm — the group
        # carries the parent's type, and counting the pieces would ask twice for one answer.
        "SELECT COUNT(*) n FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND (location_type IS NULL OR location_type = 'MANUAL') AND ended_at IS NOT NULL"
        + _and_not_priced_by_hand(db)
        + (" AND merged_into_id IS NULL" if _charges_have_merge(db) else ""),
        (_current_vehicle_id(),)
    ).fetchone()
    return row["n"] if row else 0


def _and_not_priced_by_hand(db) -> str:
    """The SQL half of `is_manual_charge`, for the two queries that count what is left to confirm.
    Empty before the poller's migration, when there is no cost_manual to read and no Manual charge
    can be told apart from an untyped one."""
    return " AND COALESCE(cost_manual, 0) = 0" if _charges_have_cost_manual(db) else ""


def newest_unconfirmed_charge_id() -> int:
    """The charge the "N to confirm" banner should take the reader to, or 0.

    The banner used to be a dead end: it said a charge needed a type and gave no way to reach it
    — you had to guess which day of the calendar it fell on and click that. That is #240's actual
    complaint, underneath the 500: *"the charging page shows the 1 charge to confirm on top but
    not showing at bottom"*.

    The NEWEST one on purpose: the banner appears right after a charge ends, and the charge the
    reader is looking for is the one they just did. Older ones surface as that one gets typed.
    """
    db = _get()
    row = db.execute(
        "SELECT id FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND (location_type IS NULL OR location_type = 'MANUAL') AND ended_at IS NOT NULL"
        + _and_not_priced_by_hand(db)
        + " ORDER BY started_at DESC LIMIT 1",
        (_current_vehicle_id(),)
    ).fetchone()
    return row["id"] if row else 0


def open_charge() -> dict | None:
    """The charge in progress (ended_at IS NULL): its id, local start, start SoC and type, or None."""
    row = _get().execute(
        "SELECT id, started_at, start_soc, location_type FROM charges WHERE ended_at IS NULL "
        "AND vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1",
        (_current_vehicle_id(),)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["started_at"] = _local_iso(d["started_at"])
    return d


_PACE_WINDOW_S = 1800     # the last stretch of a charge its pace is measured over
_PACE_MIN_RISE = 0.5      # % of the battery: a smaller rise is too little to measure a pace on


def _gain_between_rises(readings: list) -> Optional[tuple]:
    """(gain, hours) between the first and the last of the (epoch, value) readings whose value rose, None
    with fewer than two. A car reports in steps, and only from one step to another is the time the gain took."""
    rose = [now for was, now in zip(readings, readings[1:]) if now[1] > was[1]]
    if len(rose) < 2 or rose[-1][0] <= rose[0][0]:
        return None
    return rose[-1][1] - rose[0][1], (rose[-1][0] - rose[0][0]) / 3600


def charge_pace() -> Optional[dict]:
    """How fast the charge in progress fills the battery, measured over its last _PACE_WINDOW_S, each between
    its own rises: {"pct_h": % per hour, "km_h": km of range per hour, None unless the range rose twice}.
    None until the level has risen twice, by _PACE_MIN_RISE between them, and once the battery is full."""
    db = _get()
    ch = db.execute(
        "SELECT vehicle_id, started_at FROM charges WHERE ended_at IS NULL "
        "AND vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1", (_current_vehicle_id(),)).fetchone()
    if not ch:
        return None
    since = (datetime.now(timezone.utc) - timedelta(seconds=_PACE_WINDOW_S)).isoformat()
    rows = [(_iso_epoch(r["recorded_at"]) or 0, r["soc"], r["range_km"]) for r in db.execute(
        "SELECT recorded_at, soc, range_km FROM positions WHERE vehicle_id = ? AND recorded_at >= ? "
        "AND soc IS NOT NULL ORDER BY recorded_at", (ch["vehicle_id"], max(since, ch["started_at"])))]
    level = _gain_between_rises([(at, soc) for at, soc, _ in rows])
    if not level or level[0] < _PACE_MIN_RISE or rows[-1][1] >= 100:  # a car may jump to 100 as it finishes
        return None
    km = _gain_between_rises([(at, km) for at, _, km in rows if km is not None])
    return {"pct_h": level[0] / level[1], "km_h": km[0] / km[1] if km and km[0] > 0 else None}


def open_trip() -> dict | None:
    """The trip in progress (ended_at IS NULL): its id, local start, start SoC and odometer, and the readings
    so far as its trip page draws them (_trip_points), or None."""
    db = _get()
    row = db.execute(
        "SELECT id, started_at, start_soc, start_odometer_km FROM trips WHERE ended_at IS NULL "
        "AND merged_into_id IS NULL AND vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1",
        (_current_vehicle_id(),)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["started_at"] = _local_iso(d["started_at"])
    d["points"] = _trip_points(db, _segment_ids(db, d["id"]))
    return d


def open_charge_session_energy() -> Optional[float]:
    """The AC energy the wallbox has put into the charge IN PROGRESS — the reset-safe running sum the
    poller keeps on the open charge (ended_at IS NULL). This is what the live "Session energy" tile
    must read: taking ha_client's meter raw prints the whole life of a cumulative `_total` sensor
    instead, which is how @michapr's tile read 162.58 kWh (beta #37). None when no charge is open, so
    the tile says "—" rather than a figure for a session Mate is not tracking (car asleep, no plug
    signal from the cloud)."""
    row = _get().execute(
        "SELECT ac_energy_kwh FROM charges WHERE ended_at IS NULL "
        "AND vehicle_id = COALESCE(?, vehicle_id) ORDER BY id DESC LIMIT 1",
        (_current_vehicle_id(),)).fetchone()
    return row["ac_energy_kwh"] if row and row["ac_energy_kwh"] is not None else None


def latest_home_charge_cost():
    """Cost of the most recent home charge (= the wallbox) — from Mate's own charge
    records, so the Wallbox page reuses it instead of a separate HA cost sensor."""
    db = _get()
    # Of a joined charge any piece may be the priced one.
    priced = ("merged_into_id IS NULL AND (cost IS NOT NULL OR id IN (SELECT merged_into_id FROM charges "
              "WHERE merged_into_id IS NOT NULL AND cost IS NOT NULL))"
              if _charges_have_merge(db) else "cost IS NOT NULL")
    row = db.execute(
        "SELECT id FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) "
        f"AND location_type = 'HOME' AND {priced} ORDER BY started_at DESC LIMIT 1",
        (_current_vehicle_id(),)
    ).fetchone()
    return whole_charge(get_charge(row["id"]))["cost"] if row else None


def get_stats_grouped() -> list[dict]:
    """Trip stats nested year → month → day — built on `_localized_trips` + the `_totals_*` helpers,
    the SAME machinery as the Trips calendar (get_trips_calendar_month), so the Statistics page
    prints the SAME kWh/100km as the Trips page for one month. Before beta #35 (@michapr) it did not:
    it read the consumption from `efficiency_kwh_100km` over the km THAT has (→ 12.2), grouped by the
    car's UTC clock, and counted merged children — while the Trips page read getEC over the km getEC
    covers (→ 10.1), local, non-merged. `avg_efficiency` here IS that getEC figure (kwh_100km);
    `total_kwh` its share of Energy Used. Newest year/month/day first, trips kept chronological."""
    from collections import OrderedDict
    lang = get_language()
    years: "OrderedDict[str, dict]" = OrderedDict()
    for t in _localized_trips(get_trips(limit=1_000_000)):
        dt = t["_dt"]
        yr, mo_key, day_key = dt.strftime("%Y"), dt.strftime("%Y-%m"), dt.strftime("%Y-%m-%d")
        y = years.setdefault(yr, {"label": yr, "_n": _totals_node(), "months": OrderedDict()})
        mo = y["months"].setdefault(mo_key, {"label": i18n.fmt_month_year(lang, dt),
                                             "_n": _totals_node(), "_days": {}, "trips": []})
        d = mo["_days"].setdefault(day_key, {"year": yr, "month_key": mo_key, "day_key": day_key,
                                             "day_label": i18n.fmt_day_month_year(lang, dt),
                                             "_n": _totals_node()})
        for node in (y["_n"], mo["_n"], d["_n"]):
            _totals_add(node, t)
        mo["trips"].append({"id": t.get("id"), "started_at": t.get("started_at"),
                            "distance_km": t.get("distance_km"),
                            "efficiency_kwh_100km": t.get("efficiency_kwh_100km"),
                            "regen_kwh": t.get("regen_kwh"),
                            "label": dt.strftime("%d/%m %H:%M")})

    def _seal(node: dict) -> dict:
        s = _totals_seal(node.pop("_n"))
        node["trip_count"] = s["count"]
        node["total_km"] = s["km"]
        node["total_regen_kwh"] = round(s["regen"], 2)
        node["avg_efficiency"] = s["kwh_100km"]           # getEC ÷ km-with-getEC — the Trips figure
        node["avg_efficiency_km"] = s["kwh_100km_km"]     # how many km it speaks for
        # The FUEL half, for a range-extender (beta #35 follow-up, @michapr): on his months the
        # generator drives carry no efficiency at all, so the kWh figures above describe only part of
        # the driving and the litres that moved the car appeared nowhere on this page. Already summed
        # by _totals_seal — over ALL the kilometres, the car's own basis, NOT the getEC km the kWh
        # figure uses. Two denominators, so they stay under two different words.
        node["total_fuel_l"] = round(s["fuel_l"], 2)
        node["fuel_l_100km"] = s["fuel_l_100km"]
        node["total_kwh"] = s["kwh_used"] or 0.0
        return node

    out = []
    for yr in sorted(years, reverse=True):                # newest year first, as before
        y = years[yr]
        y["months"] = OrderedDict((mk, y["months"][mk]) for mk in sorted(y["months"], reverse=True))
        for mo in y["months"].values():
            mo["days"] = [_seal(mo["_days"][dk]) for dk in sorted(mo["_days"], reverse=True)]
            del mo["_days"]
            mo["trips"].sort(key=lambda tr: tr.get("started_at") or "")   # chronological for charts
            _seal(mo)
        _seal(y)
        out.append(y)
    return out


def get_monthly_stats() -> list[dict]:
    db = _get()
    rows = db.execute(
        """SELECT
               strftime('%Y-%m', started_at) AS month,
               COUNT(*)                       AS trip_count,
               ROUND(SUM(distance_km), 2)     AS total_km,
               ROUND(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL
                              THEN distance_km END), 2) AS km_with_eff,
               ROUND(SUM(distance_km * COALESCE(efficiency_kwh_100km,0) / 100), 2) AS total_kwh,
               ROUND(AVG(efficiency_kwh_100km), 1) AS avg_efficiency
           FROM trips
           WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL
           GROUP BY month
           ORDER BY month DESC
           LIMIT 12""",
        (_current_vehicle_id(),)
    ).fetchall()
    return [dict(r) for r in rows]


def _iso_to_utc(x):
    """Normalize any ISO timestamp to a UTC (+00:00) string so it compares correctly against
    positions.recorded_at (stored in UTC). get_charges() hands us LOCAL-offset timestamps, and a raw
    string compare of differently-offset ISO values is wrong — so always convert to UTC first."""
    if not x:
        return x
    import datetime
    try:
        dt = datetime.datetime.fromisoformat(x)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).isoformat()
    except Exception:
        return x


def get_position_near(ts: "str | None", tolerance_min: int = 20) -> "dict | None":
    """The single positions row closest to timestamp `ts` (within tolerance_min minutes
    either side): where the car was at one instant, a refuel's. None when `ts` is
    missing/unparseable, or nothing falls within the tolerance window (e.g. the sample was
    already pruned by the positions_retention_days setting)."""
    utc = _iso_to_utc(ts)
    if not utc:
        return None
    target = _trip_epoch(utc)
    if target is None:
        return None
    try:
        center = datetime.fromisoformat(utc)
    except Exception:
        return None
    lo = (center - timedelta(minutes=tolerance_min)).isoformat()
    hi = (center + timedelta(minutes=tolerance_min)).isoformat()
    rows = _get().execute(
        "SELECT * FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND recorded_at >= ? AND recorded_at <= ? ORDER BY recorded_at",
        (_current_vehicle_id(), lo, hi)).fetchall()
    if not rows:
        return None
    best = min(rows, key=lambda r: abs((_trip_epoch(r["recorded_at"]) or 0) - target))
    return dict(best)


_FUEL_NOTE_TOLERANCE_MIN = 20     # how far from the refuel a position may sit and still be "there"


def generate_fuel_auto_note(purchase_id: int, provider: str = "", api_key: "str | None" = None,
                            only_if_note_empty: bool = False) -> "str | None":
    """Write where you filled up into the refuel's own note.

    Asked for by **@gm27271** (beta discussion #14): *"add GPS coordinates of the gas station
    registered during the refueling timestamp… then users do not need to enter any notes"*. The
    cloud reports no station, so the place has to come from where the CAR was: the position nearest
    the refuel's timestamp, reverse-geocoded through the provider chosen for address lookups.

    The tolerance is the honest part. A refuel's timestamp is not always the moment fuel went in —
    on a detected one it is when the NEW level was first seen, which for someone who fills up and
    drives home is the next time the car woke. So a position is only accepted within
    _FUEL_NOTE_TOLERANCE_MIN of it; beyond that the car was demonstrably somewhere else and the
    note is left alone rather than naming the wrong forecourt. Returns the note it wrote, or None.

    `only_if_note_empty`: something you typed is never overwritten by an automatic call. The button
    always overwrites — the page asks first when there is something to lose."""
    import geocode
    row = _get().execute(
        "SELECT * FROM fuel_purchases WHERE id=? AND (vehicle_id = COALESCE(?, vehicle_id) "
        "OR vehicle_id IS NULL)", (purchase_id, _current_vehicle_id())).fetchone()
    if not row:
        return None
    row = dict(row)
    if only_if_note_empty and (row.get("note") or "").strip():
        return row.get("note")
    pos = get_position_near(row.get("ts"), tolerance_min=_FUEL_NOTE_TOLERANCE_MIN)
    if not pos or pos.get("latitude") is None or pos.get("longitude") is None:
        return None
    try:
        address = geocode.reverse_geocode(pos["latitude"], pos["longitude"], provider, api_key)
    except Exception:  # noqa: BLE001 — a DNS/timeout blip must not lose the refuel
        return None
    if not address:
        return None
    db = _conn_rw()
    try:
        db.execute("UPDATE fuel_purchases SET note=? WHERE id=?", (address, purchase_id))
        db.commit()
    except sqlite3.Error:
        return None
    finally:
        db.close()
    return address


def _charge_active_window(db, started_at, ended_at):
    """First & last sample with REAL charging power (positions.charging=1, which is set only when power
    flows — NOT on plug-in) inside the session window. Returns (start_utc_iso, end_utc_iso), or
    (None, None) when there are no power samples (e.g. pruned/old charges). Bounds are normalized to UTC
    because positions.recorded_at is UTC while the charge timestamps may arrive localized."""
    if not started_at:
        return None, None
    # Cap at the next charge's start so an orphan/overlapping charge (whose ended_at can
    # bleed past a later charge — see the poller's close_orphan_charges) cannot inherit the
    # next charge's last power sample as its own window end.
    lo, hi, excl = _power_window_bounds(db, started_at, ended_at)
    row = db.execute(
        "SELECT MIN(recorded_at) AS s, MAX(recorded_at) AS e FROM positions "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " AND recorded_at >= ? AND recorded_at "
        + ("<" if excl else "<=") + " ?",
        (_current_vehicle_id(), lo, hi),
    ).fetchone()
    return (row["s"], row["e"]) if (row and row["s"]) else (None, None)


def _charge_window_display(db, raw_start, raw_end) -> dict:
    """For the charges list: surface the REAL charging window (first→last power) only when it differs
    from the plug-in→unplug session window by more than a threshold — i.e. a delayed/scheduled charge
    or a long idle tail. For a normal charge the two coincide → {differs: False} (no extra clutter).
    Returns {differs: False} or {differs: True, real_start, real_end} (HH:MM, local)."""
    rs, re = _charge_active_window(db, raw_start, raw_end)
    if not rs:
        return {"differs": False}
    import datetime

    def _p(x):
        try:
            return datetime.datetime.fromisoformat(x)
        except Exception:
            return None

    s0, e0, rs0, re0 = _p(raw_start), _p(raw_end), _p(rs), _p(re)
    THRESH = 300  # seconds — below this the windows are "the same" (just poll granularity)
    differs = bool((s0 and rs0 and (rs0 - s0).total_seconds() > THRESH)
                   or (e0 and re0 and (e0 - re0).total_seconds() > THRESH))
    if not differs:
        return {"differs": False}
    return {"differs": True,
            "real_start": (_local_iso(rs) or "")[11:16],
            "real_end": (_local_iso(re) or "")[11:16]}


def _charges_have_gross(db) -> bool:
    """Whether the charges table carries the #222 column yet.

    The migration lives in the POLLER; the web serves the same database and never alters it. So
    between an update and the poller's next start — and for good on an install whose poller has not
    run — the column is simply absent, and a query that names it raises OperationalError, which is a
    500 on the Charges page. Found on Silvio's own instance hours after v3.6.6 shipped.

    Asked per call, not cached: the poller can add the column while the web is running, and a
    remembered "no" would keep the page degraded until someone restarted it."""
    try:
        return any(r[1] == "gross_kwh" for r in db.execute("PRAGMA table_info(charges)"))
    except sqlite3.Error:
        return False


def _charges_have_gross_from(db) -> bool:
    """Whether the charges table says which rows a typed gross_kwh covers (see `_gross_figures`).
    Same per-call reasoning as `_charges_have_gross`."""
    try:
        return any(r[1] == "gross_kwh_from" for r in db.execute("PRAGMA table_info(charges)"))
    except sqlite3.Error:
        return False


def _charges_have_cost_manual(db) -> bool:
    """Whether the charges table carries the cost_manual column yet (see poller/schema.py's
    migration comment for what it splits apart). Same per-call reasoning as `_charges_have_gross` —
    guarded rather than left bare like `is_free`, because this one gates money."""
    try:
        return any(r[1] == "cost_manual" for r in db.execute("PRAGMA table_info(charges)"))
    except sqlite3.Error:
        return False


def _charges_have_solar(db) -> bool:
    """Whether the charges table carries the #272 column yet. Same reasoning as
    `_charges_have_gross`: the migration lives in the poller, the web only reads, so between an
    update and the poller's next start the column is absent and any query naming it is a 500."""
    try:
        return any(r[1] == "solar_kwh" for r in db.execute("PRAGMA table_info(charges)"))
    except sqlite3.Error:
        return False


def charges_have_odometer() -> bool:
    """The same question, asked by a route so a template can hide a field it cannot store."""
    return _charges_have_odometer(_get())


def _charges_have_odometer(db) -> bool:
    """Whether the charges table carries the #237 odometer column yet. Same reasoning, same
    migration-lives-in-the-poller rule, and the same per-call question as `_charges_have_gross` —
    including the consequence Silvio's own instance taught us in v3.6.6: where the column cannot be
    stored, the field is not OFFERED either, so nobody types a number into a form that will drop
    it."""
    try:
        return any(r[1] == "odometer_km" for r in db.execute("PRAGMA table_info(charges)"))
    except sqlite3.Error:
        return False


def _metered_at_home(c) -> bool:
    """The home wallbox measured this row: the figure a HOME charge is billed on, and the one the
    card leads with. One test, because the billing rule and the card must agree on it."""
    return c.get("location_type") == "HOME" and (c.get("ac_energy_kwh") or 0) > 0


def _gross_figures(pieces) -> tuple[dict, dict]:
    """Which typed figure (#222) covers which piece of a merged charge.

    A figure typed on the merged card is the whole plug-in's; one typed on a row's own card before
    the merge is that row's, and a piece merged in afterwards is covered by neither. The rows cannot
    tell these apart by themselves, so `set_charge_gross_kwh` writes it down at the only moment it
    is known: `gross_kwh_from` on every row a figure covers names the row that holds it. Merging
    and unmerging rewrite nothing, so the scope survives both, in either direction.

    Returns ({holder id: holder row}, {holder id or None: [pieces it covers]}). A row whose
    `gross_kwh_from` names a row that is here and holds a figure is covered by that figure — even
    when it holds a figure of its own (typed before the merge, then superseded by one typed on the
    merged card: the older figure stays on its row, so an unmerge gives it back, and counts for
    nothing while it is covered). Otherwise a row holding a figure is covered by its own, and a row
    holding none is covered by none — it bills on its own rule, like before it was merged."""
    holders = {p.get("id"): p for p in pieces if (p.get("gross_kwh") or 0) > 0}
    covered: dict = {}
    for p in pieces:
        src = p.get("gross_kwh_from")
        if src not in holders:
            src = p.get("id") if p.get("id") in holders else None
        covered.setdefault(src, []).append(p)
    return {src: holders[src] for src in covered if src is not None}, covered


def _billed_kwh(c) -> float:
    """The energy figure SHOWN (and billed) for a charge — what came OUT of the charger:

        wallbox counter (measured)  →  the charger's own kWh (#222, typed)  →  battery kWh

    Single source of truth so the per-charge card, the period totals, get_charge_stats and the
    Ricariche calendar all agree. The card leads with the same figure (charge_energy_view), and the
    €/kWh on it divides by this. Same order as update_charge_type prices a charge, deliberately: the
    thing that billed you is the thing that delivered.

    ⚠️ The third branch is not a gross figure at all; it is the only number that exists for a charge
    with no meter and nothing typed, and leaving it out would make a month's total drop every time a
    public charge appeared.

    ⚠️ The middle branch means a TYPED number is now part of the energy Mate reports — it was kept
    out on purpose when #222 shipped, so a typo could not inflate a total. Silvio's call, 04/08: the
    Ricariche calendar had started saying "delivered" with the typed figure in it while this one
    still ignored it, and two totals under two words that mean the same thing is worse than one
    total that can be mistyped. It stays out of `_wac_blend`, which divides by the energy that
    actually reached the battery — a trip consumes that, not what the meter saw.

    ⚠️ A plug-in the car reported in PIECES (merged, `_charge_group_stats`) is the sum of the rule
    over its pieces, NOT the rule over the group's summed columns: the meter may have measured one
    piece and dropped the next as implausible (the poller does that), or the pieces may carry
    different types (merging never changes them), and on the summed columns "HOME with a counter"
    billed the metered piece alone — 12 kWh for 12 + 5, the same charge that read 17 before it was
    merged. A typed figure counts once for the pieces it covers (`_gross_figures` says which) —
    unless a home meter measured every one of them, which beats a typed figure exactly as on a
    single charge — and every piece no figure covers counts on its own rule beside it."""
    pieces = c.get("_pieces")
    if pieces:
        holders, covered = _gross_figures(pieces)
        total = 0.0
        for src, ps in covered.items():
            if src is None or all(_metered_at_home(p) for p in ps):
                total += sum(_billed_kwh(p) for p in ps)
            else:
                total += holders[src]["gross_kwh"]
        return total
    if _metered_at_home(c):
        return c["ac_energy_kwh"]
    g = c.get("gross_kwh")
    if g and g > 0:
        return g
    return c.get("energy_added_kwh") or 0


def billed_basis(c) -> str:
    """'delivered' or 'battery' — WHICH kilowatt-hours `_billed_kwh` just divided by.

    #346: the €/kWh on a charge card divides by `_billed_kwh`, and the card above it leads with
    `charge_energy_view`'s headline. On a public charge with the column's own figure typed in the two
    differ — headline 'battery' (41,2 kWh in the pack) while the rate divides by the typed 47,28 —
    so labelling the rate from the headline would have put the wrong word under a right number,
    which is the defect it was meant to fix, mirrored.

    Read from the same three branches as the figure, immediately above, so the word and the number
    cannot drift. A merged plug-in says 'battery' only when every piece contributed its battery
    figure."""
    pieces = c.get("_pieces")
    if pieces:
        return "battery" if all(billed_basis(p) == "battery" for p in pieces) else "delivered"
    if _metered_at_home(c):
        return "delivered"
    g = c.get("gross_kwh")
    return "delivered" if (g and g > 0) else "battery"


def price_coverage(cost_total, kwh_priced, priced_n, total_n) -> dict:
    """The €/kWh actually paid — over the PRICED charges ALONE — and how much of the period that
    covers. Single source of truth for the rule, because the obvious shortcut is wrong: a charge
    with no cost (untyped, or a type with no price configured) still has kWh, so dividing the
    spend by the period's TOTAL energy silently reports a price LOWER than the one you pay.
    Measured on a real month before this existed: 0.199 €/kWh on screen against 0.250 real, from
    ONE untagged charge out of ten.

    The flip side is that `avg_price` is then NOT `total_cost ÷ total_kwh` as those two appear on
    screen — divide them and you get a third number. Hence `partial`: the caller must SAY what the
    average was computed over instead of leaving the reader to do that division."""
    avg = (round(cost_total / kwh_priced, 3)
           if cost_total is not None and kwh_priced and kwh_priced > 0 else None)
    priced_n, total_n = priced_n or 0, total_n or 0
    return {"avg_price": avg, "priced_count": priced_n, "total_count": total_n,
            "partial": avg is not None and priced_n < total_n}


def _filter_by_station(charges: list[dict], station: str) -> list[dict]:
    """Narrow a charge list to the one physical station a "lat,lon" key (3-decimal rounded,
    from get_charging_stations()) identifies. Shared by the accordion, the calendar and
    search — a malformed key yields [], never a crash or the unfiltered set."""
    try:
        lat_r, lon_r = (round(float(v), 3) for v in station.split(","))
    except (ValueError, AttributeError):
        return []
    return [c for c in charges if c.get("latitude") is not None and c.get("longitude") is not None
            and round(c["latitude"], 3) == lat_r and round(c["longitude"], 3) == lon_r]


def get_charge_years(station: str | None = None) -> list[int]:
    """Distinct years (local time, most recent first) with at least one charge — populates
    the Ricariche calendar's year-jump pills with only years the user actually has data for."""
    charges = get_charges(limit=1_000_000)
    if station:
        charges = _filter_by_station(charges, station)
    years = {dt.year for dt in (_local_dt(c.get("started_at")) for c in charges) if dt}
    return sorted(years, reverse=True)


def _km_since_previous_map() -> dict:
    """{charge id → kilometres since the charge before it} (#237).

    Silvio's own idea, and it falls out of the odometer column for nothing: two consecutive
    readings, subtracted. It is the distance a battery actually covered — the one figure on the
    page a driver can check against their own memory of the week.

    Only where BOTH charges carry a reading, and only forwards. Measured on a real B10 over ten
    weeks: 26 stamped charges, gaps of 0 to 272 km, median 26, **not one negative**. The zeros are
    real and stay silent — ten of them the same afternoon, a car plugged in twice with no driving
    in between. A negative means a mistyped reading, and "-300 km since the last charge" would be
    worse than nothing at all.

    🔴 Computed over the WHOLE history and handed back keyed by id, never over the list being
    rendered. The Charges page shows one day at a time, and search shows whatever matched; pairing
    inside either of those would subtract two charges that are not neighbours and print a
    confident wrong number — the gap across a filtered-out session, called "since the previous
    charge".
    """
    out: dict = {}
    try:
        rows = _get().execute(
            "SELECT id, odometer_km FROM charges "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
            + ("AND merged_into_id IS NULL " if _charges_have_merge(_get()) else "")
            + "AND odometer_km IS NOT NULL AND odometer_km > 0 ORDER BY started_at",
            (_current_vehicle_id(),)).fetchall()
    except sqlite3.Error:
        return out
    prev = None
    for r in rows:
        if prev is not None and r["odometer_km"] >= prev:
            out[r["id"]] = round(r["odometer_km"] - prev, 1)
        prev = r["odometer_km"]
    return out


def get_charges_grouped(station: str | None = None) -> list[dict]:
    """Return charges nested as year → month → day. `station`, when given, is a
    "lat,lon" key from get_charging_stations() (same rounding) — narrows the tree to
    just the sessions charged at that one station, for the /charges?station= filtered view."""
    # #67 (rossiadobe): the grouped Charges page must show the FULL history — a default
    # limit would silently hide older charges (his CSV-imported ones before the newest 50
    # vanished, the list "stopped at October 2025"). The page is a collapsed accordion, so
    # loading everything is fine — same unbounded read the CSV export and monthly report use.
    charges = get_charges(limit=1_000_000)
    if station:
        charges = _filter_by_station(charges, station)
    from collections import OrderedDict
    db = _get()

    def _node(label):
        return {"label": label, "count": 0, "kwh": 0.0, "cost": 0.0, "has_cost": False, "months": OrderedDict()}

    def _day_node(label):
        return {"label": label, "count": 0, "kwh": 0.0, "cost": 0.0, "has_cost": False, "charges": []}

    lang = get_language()
    years: dict = OrderedDict()
    for c in charges:
        if not c.get("started_at"):
            continue
        dt = _local_dt(c["started_at"])
        if dt is None:
            continue
        # Real charging window (first→last power) vs the plug-in→unplug session — compute on the RAW
        # UTC timestamps BEFORE we localize them below.
        c["active_window"] = _charge_window_display(db, c.get("started_at"), c.get("ended_at"))
        c["started_at"] = dt.isoformat()
        c["ended_at"] = _local_iso(c.get("ended_at"))

        yr  = dt.strftime("%Y")
        mo  = i18n.fmt_month_year(lang, dt)
        day = i18n.fmt_day_month_year(lang, dt)

        years.setdefault(yr, _node(yr))
        years[yr]["months"].setdefault(mo, {**_node(mo), "days": OrderedDict()})
        years[yr]["months"][mo]["days"].setdefault(day, _day_node(day))

        years[yr]["months"][mo]["days"][day]["charges"].append(c)

        kwh  = _billed_kwh(c)   # wallbox AC for HOME (billed); DC otherwise — matches the card
        cost = c.get("cost") or 0
        for node in [years[yr], years[yr]["months"][mo], years[yr]["months"][mo]["days"][day]]:
            node["kwh"]   = round(node["kwh"] + kwh, 2)
            node["count"] += 1
            if c.get("cost") is not None:
                node["cost"]     = round(node["cost"] + cost, 2)
                node["has_cost"] = True

    return list(years.values())


def _undated_charges(charges: list[dict]) -> list[dict]:
    """The charges whose start cannot be read, made ready for charge_card.html (#451).

    `_localized_charges` drops them, so the calendar and the search never showed one. Up to 4.27.0 the
    form stored a date it could not read as typed — a browser's date box takes a year of five digits,
    72026 — and that row sorted after every real date: the Overview's last charge, and nowhere else
    to correct or delete it. Copies, not the rows given: the card is shown no time to draw, and the
    date as it is stored, so the reader sees what to correct."""
    out = []
    for c in charges:
        raw = c.get("started_at")
        if raw and _local_dt(raw) is None:
            c = dict(c)
            c["date_label"] = str(raw).replace(" ", "T").split("T")[0]
            c["started_at"] = c["ended_at"] = None
            out.append(c)
    return out


def _localized_charges(charges: list[dict], with_window: bool = True) -> list[dict]:
    """Per-charge localization shared by the Charges calendar and search: local start/end
    times + the real-charging-window display, same convention get_charges_grouped applies
    inline — so charge_card.html renders identically wherever it's included. Adds a private
    `_dt` (aware, local-tz datetime) for the caller's OWN day/date bucketing or filtering;
    never rendered, so its presence in the dict is harmless to charge_card.html.

    `with_window=False` skips `active_window` — one query against `positions` per charge,
    the whole cost of this function on an install with any real history — for a caller that
    only needs the cheap fields (`_dt`, localized start/end, `km_since_prev`). Filter or
    bucket the FULL history with that first, and only re-run this WITH the window on the
    handful of charges actually going to the page (see get_charges_calendar_day,
    search_charges) — computing it for every charge just to draw a month's day-counts, or to
    throw away everything but one day or one search's worth, was the whole reason opening
    Charges or a calendar day went from milliseconds to tens of seconds as the history grew.

    🔴 This is where the kilometres-since-the-last-charge land, and finding that out cost a
    round trip through a running container: the figure was first attached in
    `get_charges_grouped`, which reads plausibly enough — and which the Charges page does not
    call. Every card the user actually sees comes through HERE, from the calendar or from search.
    The test was green against a function nobody renders.
    → [[feedback-gate-a-feature-find-every-copy]]"""
    db = _get()
    gaps = _km_since_previous_map()
    out = []
    for c in charges:
        if not c.get("started_at"):
            continue
        dt = _local_dt(c["started_at"])
        if dt is None:
            continue
        if with_window:
            c["active_window"] = _charge_window_display(db, c.get("started_at"), c.get("ended_at"))
        c["started_at"] = dt.isoformat()
        c["ended_at"] = _local_iso(c.get("ended_at"))
        c["_dt"] = dt
        if c.get("id") in gaps:
            c["km_since_prev"] = gaps[c["id"]]
        out.append(c)
    return out


def charges_totals(charges: list) -> dict:
    """Totals for an arbitrary set of charges: the calendar's month strip, each day of the month and
    the searched period (disc #263, @joeyoong: his electricity is billed 22nd→21st, and the date
    filters could already pick that period while the results totalled nothing). One function, as
    `trips_totals` is for trips, so two lines centimetres apart cannot disagree about the same charges.

    `kwh` is the DELIVERED side (`_billed_kwh`: the wallbox counter, the charger's own kWh where the
    owner typed it, the battery figure where neither exists) and `battery_kwh` what reached the
    battery; the strip prints both whenever they differ, because the gap IS the conversion loss.
    `has_cost` keeps a period where nothing is priced from printing a confident 0.00."""
    total = {"count": 0, "kwh": 0.0, "battery_kwh": 0.0, "cost": 0.0, "has_cost": False}
    for c in charges:
        total["count"] += 1
        total["kwh"] = round(total["kwh"] + _billed_kwh(c), 2)
        total["battery_kwh"] = round(total["battery_kwh"] + (c.get("energy_added_kwh") or 0), 2)
        if c.get("cost") is not None:
            total["cost"] = round(total["cost"] + (c["cost"] or 0), 2)
            total["has_cost"] = True
    return total


def search_results_total_trips(trips: list) -> dict:
    """Totals for a list of SEARCHED trips (disc #263) — built on `_totals_add`/`_totals_seal`, the
    same machinery behind the Trips calendar and the Statistics page, so a searched period and a
    calendar month never disagree about the same trips. Cost is electricity + fuel, as everywhere."""
    node = _totals_node()
    for t in trips:
        _totals_add(node, t)
    return _totals_seal(node)


def get_charges_calendar_month(year: int, month: int, station: str | None = None) -> dict:
    """Per-day totals for the Ricariche calendar's Month view: how many sessions, kWh and
    cost landed on each day of `year`/`month` (local time, same billed-kWh convention as
    get_charges_grouped) plus the month's own total — the grid only needs counts, the
    day's actual charges are fetched lazily (see get_charges_calendar_day) when a cell is
    clicked, so a month never ships more than ~31 small numbers to the template. Never reads
    `active_window` — with_window=False skips computing it for the whole history just to sum
    counts/kWh/cost per day."""
    every = get_charges(limit=1_000_000)
    # A charge whose date cannot be read belongs to no month: carried beside the grid, whatever the month,
    # so it can be corrected or deleted (#451). Not under a station: it has no place to be filtered by.
    undated = [] if station else _undated_charges(every)
    charges = _localized_charges(every, with_window=False)
    if station:
        charges = _filter_by_station(charges, station)
    charges = [c for c in charges if c["_dt"].year == year and c["_dt"].month == month]
    by_day = sorted(charges, key=lambda c: c["_dt"].day)     # stable: a day's charges keep their order
    days = {d: charges_totals(list(cs)) for d, cs in groupby(by_day, key=lambda c: c["_dt"].day)}
    return {"year": year, "month": month, "days": days, "total": charges_totals(charges), "undated": undated}


def get_charges_calendar_day(year: int, month: int, day: int, station: str | None = None,
                             to_day: "int | None" = None) -> list[dict]:
    """The charge_card.html-ready charges for ONE calendar day, or for `day`..`to_day` of the month —
    backs the Month view's day drawer, most-recent-first.

    Two passes on purpose: with_window=False picks out WHICH charges belong to this one day
    from the cheap fields alone, and only THOSE few go through _localized_charges again to add
    `active_window` — the expensive half, one query per charge. Running it on the whole history
    just to keep one day's worth was the difference between this taking milliseconds and tens of
    seconds on a real install (see _localized_charges)."""
    cheap = _localized_charges(get_charges(limit=1_000_000), with_window=False)
    if station:
        cheap = _filter_by_station(cheap, station)
    last = to_day or day
    ids = {c["id"] for c in cheap
           if c["_dt"].year == year and c["_dt"].month == month and day <= c["_dt"].day <= last}
    if not ids:
        return []
    raw = [c for c in get_charges(limit=1_000_000) if c["id"] in ids]
    charges = _localized_charges(raw)
    charges.sort(key=lambda c: c["started_at"], reverse=True)
    charge_places(charges)
    return charges


def search_charges(text: str = "", charge_type: str = "",
                    cost_min: float | None = None, cost_max: float | None = None,
                    kwh_min: float | None = None, kwh_max: float | None = None,
                    date_from: str = "", date_to: str = "",
                    station: str | None = None) -> list[dict]:
    """Flat, most-recent-first list of charges matching ALL given filters — the Ricariche
    search bar. `text` matches the note, the station, a charging place's name or the address
    (substring, case-insensitive; see charge_places); `charge_type` is a location_type key
    (AC/FAST/HPC/HOME/FREE), or MANUAL; the kWh/cost filters compare against the SAME billed figure
    the card shows (_billed_kwh); `date_from`/`date_to` are inclusive "YYYY-MM-DD" LOCAL calendar dates.
    Loads the full history like get_charges_grouped (#67 — no default limit may hide
    older charges) and filters in Python — same convention as the calendar/accordion,
    no SQL date-math needed since _local_dt already localizes the timezone.

    Filters on the cheap pass first (with_window=False — none of the filters below read
    `active_window`) and only re-localizes WITH it for whatever survives, same reasoning as
    get_charges_calendar_day: the alternative pays for every charge in the whole history on
    every search, most of which the filters are about to throw away."""
    every = get_charges(limit=1_000_000)
    undated = [] if station else _undated_charges(every)       # #451: see get_charges_calendar_month
    charges = _localized_charges(every, with_window=False)
    if station:
        charges = _filter_by_station(charges, station)
    q = (text or "").strip().lower()
    ctype = (charge_type or "").strip().upper()
    try:
        d_from = date.fromisoformat(date_from) if date_from else None
    except ValueError:
        d_from = None
    try:
        d_to = date.fromisoformat(date_to) if date_to else None
    except ValueError:
        d_to = None
    if q:
        charge_places(charges)
        charge_places(undated)

    def matches(c):
        if q and q not in c["search_text"].lower():
            return False
        # MANUAL is not a type any more but it is still a filter: the charges priced by hand with
        # no type, the ones the badge calls "✎ Manual" (add-on #2) — old placeholder and new alike.
        if ctype and not (is_manual_charge(c) if ctype == "MANUAL"
                          else (c.get("location_type") or "") == ctype):
            return False
        kwh = _billed_kwh(c)
        if kwh_min is not None and kwh < kwh_min:
            return False
        if kwh_max is not None and kwh > kwh_max:
            return False
        cost = c.get("cost")
        if cost_min is not None and (cost is None or cost < cost_min):
            return False
        if cost_max is not None and (cost is None or cost > cost_max):
            return False
        return True

    out = []
    for c in charges:
        if not matches(c):
            continue
        day = c["_dt"].date()
        if d_from and day < d_from:
            continue
        if d_to and day > d_to:
            continue
        out.append(c)
    # A charge whose date cannot be read answers every filter but a date: no window holds it.
    lost = [c for c in undated if matches(c)] if not (d_from or d_to) else []
    ids = {c["id"] for c in out}
    if not ids and not lost:
        return []
    raw = [c for c in get_charges(limit=1_000_000) if c["id"] in ids]
    out = _localized_charges(raw)
    out.sort(key=lambda c: c["started_at"], reverse=True)
    charge_places(out)
    if lost:
        charge_places(lost)
    return lost + out


def get_stats_summary() -> dict:
    db = _get()
    # The average and the kilometres under it count a trip only where the CLOUD measured its
    # energy — on a RANGE-EXTENDER, where this pair is the one the page calls battery-only and
    # measured (beta #43 @michapr). `efficiency_kwh_100km` starts life as ΔSoC × capacity written
    # by the poller at trip end and is overwritten by the getEC figure only when the cloud answers,
    # so without this the "measured" average quietly averaged estimates too: on his bundle 4 trips,
    # 5 km of 625, 14.30 against 14.26.
    # NOT applied to a full-electric car: there the label promises nothing about the source, every
    # trip carries an efficiency, and dropping the ones the cloud never covered would shrink the
    # average's reach for no claim it has to keep.
    measured = (" AND ec_kwh IS NOT NULL"
                if (is_reev_car() and _trips_have_ec(db)) else "")
    # A 0.0 the battery does not vouch for is no figure here either, as the group path has it.
    measured += f" AND NOT {ZERO_UNVOUCHED_SQL}"
    trips = db.execute(
        """SELECT
               COUNT(*)                                                       AS trip_count,
               ROUND(SUM(distance_km), 2)                                    AS total_km,
               -- The trip's own efficiency FIRST — it already reflects the owner's choice about
               -- whether the car's getEC figure becomes a trip's energy (Settings), and preferring
               -- ec_kwh over it would silently overrule that setting: measured on a real BEV, the
               -- total moved 338.75 → 349.21 kWh for nobody's benefit. The car's measurement is the
               -- FALLBACK, for a trip that has no efficiency at all, and a trip
               -- with NEITHER contributes nothing — instead of contributing a ZERO, which is what
               -- COALESCE(efficiency,0) used to do. On a range-extender Mate deliberately blanks the
               -- efficiency of every trip the generator ran, so those trips were counted as having
               -- used no electricity at all: @michapr (BetaTester #24) read 37.85 kWh where his own
               -- SUM(ec_kwh) said 41.6, and could not trace the difference to anything on screen.
               -- With ec as the fallback those trips contribute what the CAR measured, and a BEV,
               -- whose trips all carry an efficiency, sees no change at all.
               ROUND(SUM({ENERGY_USED}), 2)                                AS total_kwh_used,
               -- …and how much of the driving that figure could speak for, so the page can say so
               -- rather than leave the reader to wonder.
               SUM(CASE WHEN {UNVOUCHED} THEN 0
                        WHEN efficiency_kwh_100km IS NOT NULL
                          OR (ec_kwh IS NOT NULL AND ec_stable = 1) THEN 1 ELSE 0 END) AS energy_trips,
               -- The DISTANCE behind that count, because the count alone makes a bad gate: two
               -- stray zero-kilometre trips would put "338 of 340" on every BEV for ever, about
               -- driving that never happened. The note is worth showing when real kilometres are
               -- missing from the total, and the count is what it then says.
               ROUND(SUM(CASE WHEN {UNVOUCHED} THEN NULL
                              WHEN efficiency_kwh_100km IS NOT NULL
                          OR (ec_kwh IS NOT NULL AND ec_stable = 1) THEN distance_km END), 1)
                                                                             AS energy_km,
               -- Reconstructed trips are left OUT of the clock and stay in everything else. Their
               -- duration is the length of the blackout the odometer jump was found across, not of
               -- any driving: a ten-minute errand discovered after a night of no contact carries
               -- nine hours. The kilometres and the energy are real — they are why the trip exists
               -- — so only the time comes out. → [[feedback-two-numbers-one-word]]
               ROUND(SUM(CASE WHEN COALESCE(reconstructed, 0) = 0
                              THEN duration_min END), 0)                     AS total_drive_min,
               SUM(CASE WHEN COALESCE(reconstructed, 0) = 1
                         AND duration_min IS NOT NULL THEN 1 ELSE 0 END)     AS drive_time_excluded,
               -- distance-weighted = total energy / total distance (#42): a simple AVG
               -- over-weights short trips and disagreed with both the Trips-page header
               -- and this page's own "energy used ÷ distance". Matches get_trips_summary.
               ROUND(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL{MEASURED}
                                   THEN distance_km * efficiency_kwh_100km END) /
                     NULLIF(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL{MEASURED}
                                     THEN distance_km END), 0), 1)           AS avg_efficiency,
               -- The kilometres that average actually covers. Not the same as the total on a
               -- range-extender, where a generator trip has no efficiency to average: 13.9 kWh/100km
               -- over 272 of 434 km is a different statement from 13.9 over all of them, and the
               -- card used to make the second one.
               ROUND(SUM(CASE WHEN efficiency_kwh_100km IS NOT NULL{MEASURED}
                              THEN distance_km END), 1)                      AS avg_efficiency_km,
               -- "Best" must come from a real trip, not a 3 km downhill coast or a glitch frame
               -- (#86): a min-distance floor keeps this metric representative of the car.
               ROUND(MIN(CASE WHEN efficiency_kwh_100km > 0 AND distance_km >= 15
                              THEN efficiency_kwh_100km END), 1) AS best_efficiency,
               ROUND(SUM(regen_kwh), 2)                                      AS total_regen_kwh,
               ROUND(AVG(regen_kwh), 2)                                      AS avg_regen_kwh,
               MIN(started_at)                                               AS _since_trip
           FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL"""
        .replace("{MEASURED}", measured).replace("{ENERGY_USED}", TRIP_ENERGY_USED_SQL)
        .replace("{UNVOUCHED}", ZERO_UNVOUCHED_SQL),
        (_current_vehicle_id(),)
    ).fetchone()
    charges = db.execute(
        """SELECT
               COUNT(*)                         AS charge_count,
               ROUND(SUM(energy_added_kwh), 2)  AS total_kwh_battery,
               ROUND(SUM(cost), 2)              AS total_cost,
               MIN(ended_at)                    AS _since_charge
           FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL""",
        (_current_vehicle_id(),)
    ).fetchone()
    t = dict(trips) if trips else {}
    merged = _merged_trip_statistics(db)
    if merged is not None:
        t.update(merged[1])
    # Driving time/excluded reconstructed durations and total regen stay per-segment:
    # merging must not turn a reconstructed segment's blackout into measured driving.
    c = dict(charges) if charges else {}
    # The energy charged is the BILLED one — `_billed_kwh`, the rule every other total on every
    # other page sums by — with what reached the battery beside it. It was the battery sum alone
    # here, the one total in Mate computed by a rule of its own. Over the merged sessions, not the
    # stored rows, for the reason get_charge_stats gives: a typed figure covers the whole plug-in.
    groups = get_charges(limit=1_000_000)
    c["charge_count"] = len(groups)
    c["total_kwh_charged"] = round(sum(_billed_kwh(g) for g in groups), 2) if groups else None
    total_kwh = t.get("total_kwh_used") or 0
    total_regen = t.get("total_regen_kwh") or 0
    t["regen_pct"] = round(total_regen / total_kwh * 100, 1) if total_kwh > 0 else None
    # When this page's window opens. Every figure on Statistics is Mate's OWN record — not one of
    # them is the car's lifetime counter, and the page never shows that counter at all. Silvio's
    # call, 05/08: say it once at the top rather than defending each card from the misreading.
    # Measured on his B10 the same day: 4803 km on the dashboard against 1877 recorded here.
    out = {**t, **c}
    out["since"] = min([s for s in (out.pop("_since_trip", None),
                                    out.pop("_since_charge", None)) if s], default=None)
    return out


def get_charge_stats() -> dict:
    db = _get()
    row = db.execute(
        """SELECT
               COUNT(*)                            AS session_count,
               -- what reached the battery, said beside the billed total (the month strip's pair)
               ROUND(SUM(energy_added_kwh), 2)    AS battery_kwh,
               ROUND(AVG(duration_min / 60.0), 1) AS avg_duration_h,
               ROUND(SUM(cost), 2)                AS total_cost,
               COUNT(cost)                        AS priced_count,
               ROUND(AVG(end_soc - start_soc), 1) AS avg_soc_delta,
               ROUND(MAX(max_power_kw), 2)        AS peak_power_kw
           FROM charges
           WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL""",
        (_current_vehicle_id(),)
    ).fetchone()
    if not row:
        return {}
    d = dict(row)
    # Several of those figures are wrong over the stored rows once a plug-in the car split into
    # several rows has been merged, so they are computed over the composed groups instead: the
    # session tally and the two averages would count the pieces several times, and the two billed
    # sums are not plain sums at all. The plain SUMs above are the ones a group's pieces really add
    # up to (the battery kWh, the money), so there the children are not just harmless, they are
    # required.
    #
    # ⚠️ `total_kwh`: the charger's own kWh (#222) is typed for the WHOLE plug-in and stored on the
    # parent alone, so applying `_billed_kwh` row by row adds the children's battery kWh to a figure
    # that already covers them — 10 + 5 kWh in the battery and 30 typed came out as 35, while the
    # card, the calendar and the AC/DC split (all over the groups) said 30. Same rule, over the
    # same groups.
    # ⚠️ `priced_kwh` is conditional on `cost IS NOT NULL`, and that condition does not survive the
    # split either. A group priced by a MANUAL total (or a typed #222 gross) keeps the whole cost on
    # the parent and writes cost=NULL on the children by design — so the children's kWh were dropped
    # from the denominator while all their euros stayed in the numerator, and the "€/kWh actually
    # paid" card read 0,60 for 15 kWh bought at 0,40.
    groups = get_charges(limit=1_000_000)
    d["session_count"] = len(groups)
    d["total_kwh"] = round(sum(_billed_kwh(g) for g in groups), 2) if groups else None
    d["priced_count"] = sum(1 for g in groups if g.get("cost") is not None)
    prezzati = [_billed_kwh(g) for g in groups if g.get("cost") is not None]
    d["priced_kwh"] = round(sum(prezzati), 2) if prezzati else None
    # A reconstructed charge has no duration to average: `duration_min` there is the length of the
    # BLACKOUT the SoC jump was found across, not of any charging. On the real database 27 observed
    # charges average 193 min, and the single reconstructed #55 (1091.5 min) pushed the card to
    # 3.8 h — +18% from one row. Left out, and counted so the card can say so; `session_count`
    # above still counts every charge, which is why staying silent here would make two tiles
    # disagree for no visible reason. → [[feedback-two-numbers-one-word]]
    durs = [g["duration_min"] for g in groups
            if g.get("duration_min") is not None and not g.get("reconstructed")]
    d["duration_excluded"] = sum(1 for g in groups
                                 if g.get("duration_min") is not None and g.get("reconstructed"))
    d["avg_duration_h"] = round(sum(durs) / len(durs) / 60.0, 1) if durs else None
    deltas = [g["end_soc"] - g["start_soc"] for g in groups
              if g.get("end_soc") is not None and g.get("start_soc") is not None]
    d["avg_soc_delta"] = round(sum(deltas) / len(deltas), 1) if deltas else None
    d.update(price_coverage(d.get("total_cost"), d.get("priced_kwh"),
                            d.get("priced_count"), d.get("session_count")))
    return d


_OFFLINE_GAPS_SHOWN = 20


def _recovered_in_window(started_at: str, ended_at: str) -> float:
    """Kilometres of this silence that Leapmotor's own trip history has since given back (#298,
    @arzthilfe). He asked the right question: eight of his eleven missing kilometres came back as
    imported trips, and the figure above them did not move.

    It still should not move — those kilometres WERE covered out of contact, which is what the
    figure counts, and the silence they sit in is still not divisible into drive, stop and drive.
    What was missing is the other half of the sentence: how much of it is no longer a mystery. So
    this is reported beside the measurement, never subtracted from it.

    Only trips wholly inside the window, and only ones the cloud gave a distance: a record the
    cloud itself returns with 0 km accounts for nothing. A partial overlap is left out — the window
    bounds the silence, not the drive, so a trip crossing its edge cannot say how much of itself
    belongs inside."""
    db = _get()
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                      "AND name='api_lab_cloud_trip_links'").fetchone():
        return 0.0
    row = db.execute(
        "SELECT COALESCE(SUM(t.distance_km), 0) FROM trips t"
        "  JOIN api_lab_cloud_trip_links l ON l.trip_id = t.id"
        " WHERE t.vehicle_id = COALESCE(?, t.vehicle_id) AND t.merged_into_id IS NULL"
        "   AND COALESCE(t.distance_km, 0) > 0"
        "   AND t.started_at >= ? AND COALESCE(t.ended_at, t.started_at) <= ?",
        (_current_vehicle_id(), started_at, ended_at)).fetchone()
    return round(row[0] or 0.0, 1)


def offline_gaps_summary(year: Optional[int] = None, month: Optional[int] = None) -> dict:
    """Kilometres the car covered while the cloud had nothing new to say — measured, and belonging
    to no trip.

    With `year`/`month`, only that month — the Viaggi calendar wants the month it is showing, while
    Statistics wants the running total (that page has no period at all, and its neighbours are all
    since-the-beginning). ⚠️ The month is the one on the clock AT HOME: the timestamps here are UTC
    like every other in the database, and 23:30 UTC on 31 July is already August in Rome. Filtering
    on UTC would put a figure under a calendar grid that disagrees with it.

    They used to be welded onto whichever trip opened next, which put them on the wrong trip and,
    because a trip's start time is the moment the link returned, on the wrong DAY. The silence can
    hold the tail of one drive, a night's parking and the start of another; nothing in the data says
    how it divides, so nothing here guesses. The four figures are what IS known.

    ⚠️ The euro is `None` when Mate has no average price — that average divides over PRICED charges
    alone (`price_coverage`), so an install that never typed a tariff has none. Printing 0,00 € there
    would invent a free kilometre; the caller shows the other three and leaves the money out.

    The window list is capped and the cap is REPORTED: a silent truncation reads as "these are all
    of them" when it is not."""
    empty = {"count": 0, "total_km": 0.0, "total_soc": 0.0, "total_kwh": 0.0,
             "cost": None, "avg_price": None, "windows": [], "shown": 0, "recovered_km": 0.0}
    try:
        rows = _get().execute(
            "SELECT started_at, ended_at, distance_km, soc_start, soc_end, energy_kwh"
            "  FROM offline_gaps WHERE vehicle_id = COALESCE(?, vehicle_id)"
            " ORDER BY started_at", (_current_vehicle_id(),)).fetchall()
    except sqlite3.Error:
        return empty                      # a card must never take the page down
    if year and month:
        def _in_month(r):
            d = _local_dt(r["started_at"])
            return d is not None and d.year == year and d.month == month
        rows = [r for r in rows if _in_month(r)]
    if not rows:
        return empty

    total_km = round(sum(r["distance_km"] or 0 for r in rows), 1)
    # SoC that only ever went DOWN: a rise inside a window is a charge, and counting it as a
    # negative loss would quietly refund energy the car never spent on the road.
    total_soc = round(sum(max((r["soc_start"] or 0) - (r["soc_end"] or 0), 0.0) for r in rows), 1)
    total_kwh = round(sum(r["energy_kwh"] or 0 for r in rows), 2)

    avg_price = None
    try:
        avg_price = get_charge_stats().get("avg_price")
    except Exception:  # noqa: BLE001 — the money is a decoration on top of the measurement
        pass
    cost = round(total_kwh * avg_price, 2) if (avg_price and total_kwh) else None

    windows = [{"start": r["started_at"], "end": r["ended_at"],
                "km": r["distance_km"], "soc": round(max((r["soc_start"] or 0)
                                                         - (r["soc_end"] or 0), 0.0), 1),
                "kwh": r["energy_kwh"],
                "recovered_km": _recovered_in_window(r["started_at"], r["ended_at"])}
               for r in rows][-_OFFLINE_GAPS_SHOWN:]
    return {"count": len(rows), "total_km": total_km, "total_soc": total_soc,
            "total_kwh": total_kwh, "cost": cost, "avg_price": avg_price,
            "windows": windows, "shown": len(windows),
            "recovered_km": round(sum(_recovered_in_window(r["started_at"], r["ended_at"])
                                      for r in rows), 1)}


def get_ac_dc_stats() -> dict:
    """Count + energy of AC vs DC charge sessions. DC = charge_type 'DC', or (when not
    set) a measured peak power above 11 kW (AC tops out at ~11 kW; DC is faster). `total`
    counts every finished charge regardless of confirmation — AC vs DC is a measured,
    objective fact the poller already records for all of them, confirmed or not.

    `home_count`/`home_kwh`, `public_count`/`public_kwh` and `unconfirmed_count`/`unconfirmed_kwh`
    are the OTHER, independent axis this feeds (the "Home vs Public" card) — `location_type`, not
    `charge_type`. `home_count + public_count + free_count + manual_count + unconfirmed_count`
    always equals `total`, by construction: every charge lands in exactly one.

    `free_count`/`free_kwh` are the charges typed FREE (a public charger that costs nothing): carved
    OUT of public rather than counted twice, so the card can show them as their own slice — only
    when there are any. A HOME charge flagged free (#120, solar) stays under Home, as the badge
    itself keeps it there.

    ⚠️ NOT nested under `ac` any more, and NOT gated on `is_dc`. It used to be — "every home
    wallbox charges on AC" — which is true almost always, but the type badge itself offers every
    type on every charge regardless of its OWN measured current: pick "Casa" on a DC-measured
    session (a fast home charger, a noisy reading, whatever the real reason) and it was HOME by
    every other measure in Mate, yet vanished from this card entirely — not home, not public, not
    unconfirmed, and the card's own total fell a charge short of the page header's (found in
    review, PR #284: "Ricariche 5" here, "Ricariche 6" on the header, on real test data). Home vs
    Public is answered purely by `location_type`; whether that same charge also happens to be AC or
    DC-measured is a completely separate question, answered by `ac`/`dc` above.

    `public_count`/`public_kwh` are NOT `total - home_count`: unlike AC/DC, "was this at home" is
    unknown for anything not yet confirmed — a charge still `location_type IS NULL`, or stuck on
    the legacy 'MANUAL' placeholder (see the MANUAL/cost_manual split), is neither known-home nor
    known-public, so counting it as public by subtraction silently mislabelled it (found in review:
    a MANUAL charge made at home showed up as "Pubblica"). Only a charge with a real, confirmed,
    non-HOME type counts as public.

    `manual_count`/`manual_kwh` are the charges priced by hand with no type (`is_manual_charge`):
    not public — a Manual charge made at home is not — and not waiting either, because the owner
    already answered with the price (add-on #2).

    `unconfirmed_count`/`unconfirmed_kwh` are that same not-yet-known remainder, made explicit.
    Without it the Home vs Public card's OWN donut (fed only `[home_count, public_count]`) silently
    normalised its percentages against just those two numbers instead of `total`, so on real data
    (1 confirmed public charge, 3 still unconfirmed) the ring showed "100% Pubblica" while the text
    beside it, dividing by `total`, correctly said 25% — two disagreeing numbers on one card, and
    the 3 unconfirmed charges nowhere in it at all (found in review, PR #284)."""
    # Read the composed charges, not the stored rows. Excluding merged children from a query here
    # would have counted right and lost their kilowatt-hours — the split pieces would simply stop
    # being AC or DC energy at all. The group carries both: one session, all the energy.
    rows = get_charges(limit=1_000_000)
    ac = {"count": 0, "kwh": 0.0}
    dc = {"count": 0, "kwh": 0.0}
    home_count, home_kwh = 0, 0.0
    public_count, public_kwh = 0, 0.0
    free_count, free_kwh = 0, 0.0
    manual_count, manual_kwh = 0, 0.0
    unconfirmed_count, unconfirmed_kwh = 0, 0.0
    for r in rows:
        is_dc = charge_is_dc(r)
        b = dc if is_dc else ac
        b["count"] += 1
        # _billed_kwh, like everything else on this page. It used to sum the battery energy while
        # ENERGIA TOTALE right below summed the billed one — two totals on ONE screen that did not
        # add up, off by the whole conversion loss (19.4 kWh on the test data). Older than today's
        # change; it just became impossible to miss once the totals beside it agreed.
        kwh = _billed_kwh(dict(r))
        b["kwh"] += kwh
        lt = r["location_type"]
        if lt == "HOME":            # regardless of is_dc — a real, confirmed type either way
            home_count += 1
            home_kwh += kwh
        elif lt == "FREE":          # public and costless: its own slice, not folded into "public"
            free_count += 1
            free_kwh += kwh
        elif lt in CHARGE_TYPES:    # a real, confirmed type other than HOME — genuinely public
            public_count += 1
            public_kwh += kwh
        elif is_manual_charge(r):   # priced by hand, no type: answered, but not where (add-on #2)
            manual_count += 1
            manual_kwh += kwh
        else:                       # NULL, or the legacy 'MANUAL' placeholder unpriced — not yet known
            unconfirmed_count += 1
            unconfirmed_kwh += kwh
    ac["kwh"] = round(ac["kwh"], 2)
    dc["kwh"] = round(dc["kwh"], 2)
    return {"ac": ac, "dc": dc, "total": ac["count"] + dc["count"],
            "home_count": home_count, "home_kwh": round(home_kwh, 2),
            "public_count": public_count, "public_kwh": round(public_kwh, 2),
            "free_count": free_count, "free_kwh": round(free_kwh, 2),
            "manual_count": manual_count, "manual_kwh": round(manual_kwh, 2),
            "unconfirmed_count": unconfirmed_count, "unconfirmed_kwh": round(unconfirmed_kwh, 2)}


# ── Monthly report (driving + charging + cost, one month) ──────────────────────

def _month_shift(month_key: str, delta: int) -> str:
    """'YYYY-MM' shifted by `delta` calendar months (delta may be negative)."""
    y, m = int(month_key[:4]), int(month_key[5:7])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def _report_bucket() -> dict:
    return {
        "trip_count": 0, "total_km": 0.0, "total_kwh_used": 0.0, "_kwh": [],
        "regen_kwh": 0.0, "drive_min": 0.0,
        "_eff_wsum": 0.0, "_eff_wdist": 0.0, "avg_efficiency": None,
        "charge_count": 0, "charge_kwh": 0.0, "charge_cost": 0.0, "has_cost": False,
        # priced-only twins: the €/kWh denominator (an unpriced charge brings kWh but no €)
        "charge_count_priced": 0, "charge_kwh_priced": 0.0,
        "unconfirmed": 0,
        # REEV — the petrol side of the month, so a range-extender owner gets a report about the
        # car he drives instead of one about half of it (Silvio's call, beta #11/#22). Litres BURNED
        # and their € (the per-trip WAC the Trips list already prices) come from the trips; litres and
        # € BOUGHT come from the refuels he entered, because a tank is filled on one day and burned
        # over the next fortnight — the two are different questions and summing them would answer neither.
        # The DRIVING cost, per trip, from the SAME machinery the Trips and Statistics pages use
        # (_localized_trips → t["cost"] = electric energy × the battery's blended €/kWh at the trip's
        # time; t["fuel_cost"] = the tank's WAC). NOT charge_cost/km, which counts energy charged but
        # not yet driven and so climbs on a charge alone, with the car parked (@michapr, #36 follow-up).
        "elec_cost_driven": 0.0,
        "fuel_l_burned": 0.0, "fuel_cost_burned": 0.0, "fuel_engine_km": 0.0,
        # Electric consumption MEASURED by the car (getEC per trip), so a month with generator
        # driving in it still gets an electric average. avg_efficiency above cannot: on a
        # range-extender trip Mate blanks efficiency_kwh_100km on purpose, and that average then
        # covers only the part of the month driven on the battery alone — without saying so.
        "_ec_kwh": 0.0, "_ec_km": 0.0, "avg_efficiency_measured": None,
        "refuel_count": 0, "refuel_l": 0.0, "refuel_cost": 0.0,
        "home":   {"count": 0, "kwh": 0.0, "cost": 0.0},
        "public": {"count": 0, "kwh": 0.0, "cost": 0.0},
        # Priced by hand with no type (`is_manual_charge`) — the same fourth count as the Home vs
        # Public card. It used to split in two here: the old Manual type fell into "public" (any
        # truthy location_type did) and a price typed with the pencil into "unconfirmed" (add-on #2).
        "manual": {"count": 0, "kwh": 0.0, "cost": 0.0},
        "_days": {},   # day-of-month -> {"km": float, "cost": float}
    }


def _collect_monthly_buckets() -> dict:
    """Bucket every trip and charge into its LOCAL 'YYYY-MM'. One pass, reused for the
    selected month, the previous month (deltas) and the month list (navigation). Trips come
    from get_trips() (merged-aware, same as the Trips page); charges carry the frozen per-row
    cost and the billed-kWh basis (_billed_kwh) so the report's € matches the Charges page."""
    buckets: dict = {}

    # Same trips the Trips and Statistics pages use, localized once — _localized_trips also derives
    # t["cost"] (electric energy × the battery's blended €/kWh at the trip's time), the electric half
    # of the DRIVING cost, so the Report's "cost per 100 km" is built from the very per-trip figures
    # the other pages sum instead of from charge_cost/km (@michapr, #36 follow-up).
    for tr in _localized_trips(get_trips(limit=1_000_000)):
        dt = tr.get("_dt")
        if dt is None:
            continue
        b = buckets.setdefault(dt.strftime("%Y-%m"), _report_bucket())
        km  = tr.get("distance_km") or 0
        figured = not zero_unvouched(tr)
        eff = tr.get("efficiency_kwh_100km") if figured else None
        b["trip_count"]     += 1
        b["total_km"]       += km
        b["_kwh"].append(trip_energy_used(tr))
        b["regen_kwh"]      += tr.get("regen_kwh") or 0
        # Same rule as the Statistics card: a reconstructed trip's "duration" is the blackout it
        # was found across, so it never becomes driving time — here too, or the monthly report and
        # the page would print different hours for the same month.
        if not tr.get("reconstructed"):
            b["drive_min"]  += tr.get("duration_min") or 0
        if eff and km > 0:
            b["_eff_wsum"]  += km * eff
            b["_eff_wdist"] += km
        b["_days"].setdefault(dt.day, {"km": 0.0, "cost": 0.0})["km"] += km
        # engine_km, not km: the L/100 km of a range-extender trip is over the distance the
        # generator actually drove, not the whole trip — the same basis reev_fuel_summary uses.
        b["fuel_l_burned"]  += tr.get("fuel_used_l") or 0
        # …and what those litres COST — the per-trip WAC get_trips allocates (litres × the tank's
        # blended €/L at the trip's start). The petrol half of "what did 100 km cost", so the Report's
        # cost tile stops showing only the electric charge on a month that ran on the generator (#36).
        b["fuel_cost_burned"] += tr.get("fuel_cost") or 0
        # …and the ELECTRIC driving cost — t["cost"] from _localized_trips (energy × the battery's
        # blended €/kWh at the trip's time). This + the fuel above is exactly node["cost"] in
        # _totals_add, so the Report's cost per 100 km equals the Trips and Statistics pages'.
        b["elec_cost_driven"] += tr.get("cost") or 0
        # getEC TOTAL (ec_kwh), NOT the driving share (ec_driving) — the SAME quantity the Trips and
        # Statistics pages divide by, so the three cannot print three different kWh/100km for one
        # month (beta #35, @michapr: the Report read 8.8 from ec_driving while the others read 10.1
        # from ec_kwh). Silvio's rule (05/08): always the total battery energy, never the driving
        # slice. Only trips the cloud has answered for — a NULL is "not measured yet", and
        # counting its kilometres for free would drag the average down. Same guard as _totals_add.
        _ec = tr.get("ec_kwh") if figured else None
        if _ec is not None and km > 0:
            b["_ec_kwh"] += _ec
            b["_ec_km"]  += km
        b["fuel_engine_km"] += tr.get("engine_km") or 0

    charges_zone = _local_tz()          # once for the month's charges
    for c in get_charges(limit=1_000_000):
        dt = _local_dt(c.get("started_at"), charges_zone)
        if dt is None:
            continue
        b = buckets.setdefault(dt.strftime("%Y-%m"), _report_bucket())
        kwh  = _billed_kwh(c)
        cost = c.get("cost")
        lt   = c.get("location_type")
        b["charge_count"] += 1
        b["charge_kwh"]   += kwh
        if cost is not None:
            b["charge_cost"] += cost
            b["has_cost"]     = True
            b["charge_count_priced"] += 1
            b["charge_kwh_priced"]   += kwh
        # Only the Manual charges move; everything else splits exactly as it always has, any
        # non-empty type other than HOME on the public side.
        grp = (b["home"] if lt == "HOME" else b["manual"] if is_manual_charge(c)
               else b["public"] if lt else None)
        if grp is not None:
            grp["count"] += 1
            grp["kwh"]   += kwh
            if cost is not None:
                grp["cost"] += cost
        else:
            b["unconfirmed"] += 1   # untyped charge: counted in totals, left out of the split
        if cost is not None:
            b["_days"].setdefault(dt.day, {"km": 0.0, "cost": 0.0})["cost"] += cost

    # REEV refuels — what was BOUGHT that month. Own table, own pass: they are typed in by the
    # owner and exist independently of any trip, so a month can hold a refuel and no engine-on
    # driving (filled on the 31st) or engine-on driving and no refuel (running down the tank).
    # Best-effort: the table only exists once a refuel has been entered.
    try:
        db = _get()
        _ensure_fuel_purchases(db)
        for f in db.execute(
                "SELECT ts, liters, total_cost FROM fuel_purchases "
                "WHERE vehicle_id = COALESCE(?, vehicle_id)", (_current_vehicle_id(),)).fetchall():
            dt = _local_dt(f["ts"])
            if dt is None:
                continue
            b = buckets.setdefault(dt.strftime("%Y-%m"), _report_bucket())
            b["refuel_count"] += 1
            b["refuel_l"]     += f["liters"] or 0
            b["refuel_cost"]  += f["total_cost"] or 0
            if f["total_cost"]:
                b["_days"].setdefault(dt.day, {"km": 0.0, "cost": 0.0})["cost"] += f["total_cost"]
    except sqlite3.Error:
        pass

    for b in buckets.values():
        b["total_kwh_used"] = energy_used_total(b.pop("_kwh")) or 0.0
        if b["_eff_wdist"] > 0:
            b["avg_efficiency"] = round(b["_eff_wsum"] / b["_eff_wdist"], 1)
        # The measured twin, over EVERY trip the cloud answered for — generator ones included.
        # ⚠️ getEC counts what LEFT THE BATTERY: on a generator trip the push that goes from the
        # range-extender straight to the wheels never passes through the pack and is invisible
        # here. That makes this the honest "electricity used" and NOT "what the motor consumed" —
        # the litres beside it are the other half of that answer.
        if b["_ec_km"] > 0:
            b["avg_efficiency_measured"] = round(b["_ec_kwh"] / b["_ec_km"] * 100, 1)
        for k in ("total_km", "regen_kwh", "charge_kwh", "charge_cost",
                  "charge_kwh_priced", "fuel_cost_burned", "elec_cost_driven"):
            b[k] = round(b[k], 2)
        b["drive_min"] = int(round(b["drive_min"]))
        for g in ("home", "public", "manual"):
            b[g]["kwh"]  = round(b[g]["kwh"], 2)
            b[g]["cost"] = round(b[g]["cost"], 2)
    return buckets


def get_monthly_report(month: Optional[str] = None) -> dict:
    """One-month digest combining driving, charging and cost, with deltas vs the previous
    calendar month and the list of months that have data (for the ◀ ▶ / dropdown nav).
    `month` = local 'YYYY-MM'; defaults to the most recent month with any data."""
    import calendar
    buckets = _collect_monthly_buckets()
    if not buckets:
        return {"has_data": False, "month": None, "months": []}

    # The current month always exists, even before its first trip. Without this the page silently
    # fell back to the newest month that HAD data: on the 2nd of August, with nothing driven yet,
    # it opened on "July 2026" showing July's totals — right numbers under the wrong month for
    # anyone who doesn't read the header. An empty month is an answer ("nothing yet"), not a
    # missing page. Costs nothing when the month already has data.
    buckets.setdefault(datetime.now(_local_tz()).strftime("%Y-%m"), _report_bucket())

    months_desc = sorted(buckets.keys(), reverse=True)
    if not month or month not in buckets:
        month = months_desc[0]

    lang = get_language()
    def _label(mk):
        return i18n.fmt_month_year(lang, datetime.strptime(mk, "%Y-%m"))

    cur      = buckets[month]
    prev_key = _month_shift(month, -1)
    prev     = buckets.get(prev_key)

    older = [m for m in months_desc if m < month]   # desc → nearest past is first
    newer = [m for m in months_desc if m > month]   # desc → nearest future is last

    def _delta(now, was):
        if not was:                                 # None or 0 → no meaningful %
            return {"diff": round(now, 2), "pct": None}
        return {"diff": round(now - was, 2), "pct": int(round((now - was) / was * 100))}

    # A month with nothing in it yet has nothing to compare: every delta would read −100 % against
    # the previous month, which describes the calendar rather than the driving.
    month_empty = cur["trip_count"] == 0 and cur["charge_count"] == 0

    deltas = None
    if prev and not month_empty:
        # The arrow beside the consumption tile. That tile shows the car's OWN metered figure for
        # the month (getEC over the month bounds), while this delta was computed from
        # efficiency_kwh_100km — a different quantity, so the arrow could disagree with the number
        # it sits next to. Worse on a range-extender, where that field is deliberately blank on
        # generator trips and the comparison then ran on the electric part of each month alone.
        # avg_efficiency_measured is the same metering as the tile, summed per trip, so both months
        # are weighed on one basis. Falls back when the enrichment has not answered yet.
        eff_d = None
        _cur_e = cur.get("avg_efficiency_measured") or cur["avg_efficiency"]
        _prv_e = prev.get("avg_efficiency_measured") or prev["avg_efficiency"]
        if _cur_e is not None and _prv_e is not None:
            eff_d = _delta(_cur_e, _prv_e)
        deltas = {
            "km":         _delta(cur["total_km"], prev["total_km"]),
            "kwh_used":   _delta(cur["total_kwh_used"], prev["total_kwh_used"]),
            "cost":       _delta(cur["charge_cost"], prev["charge_cost"]),
            "charge_kwh": _delta(cur["charge_kwh"], prev["charge_kwh"]),
            "efficiency": eff_d,
        }

    # Over the priced charges alone — dividing by charge_kwh (which counts the unpriced ones too)
    # under-reported the month's price; one untagged charge out of ten was worth −20%.
    price_cov = price_coverage(cur["charge_cost"] if cur["has_cost"] else None,
                               cur["charge_kwh_priced"], cur["charge_count_priced"],
                               cur["charge_count"])
    avg_price = price_cov["avg_price"]

    ndays = calendar.monthrange(int(month[:4]), int(month[5:7]))[1]
    daily = [{"day": d,
              "km":   cur["_days"].get(d, {}).get("km", 0.0),
              "cost": cur["_days"].get(d, {}).get("cost", 0.0)}
             for d in range(1, ndays + 1)]

    return {
        "has_data": True, "month_empty": month_empty,
        "month": month, "label": _label(month),
        "prev_month": older[0] if older else None,
        "next_month": newer[-1] if newer else None,
        "months": [{"key": m, "label": _label(m)} for m in months_desc],
        "cur": cur, "prev": prev, "prev_label": _label(prev_key) if prev else None,
        "deltas": deltas, "avg_price": avg_price, "price_cov": price_cov, "daily": daily,
    }


# ── Battery health (SoH) ───────────────────────────────────────────────────────

def get_battery_capacity_kwh() -> float:
    """Configured (nominal) usable battery capacity of the SELECTED car, set per-model at first run
    and overridable in Settings. The 100%-SoC reference for the health estimate, the energy balance
    and everything else that turns a percentage into kilowatt-hours.

    🔴 The per-car column has existed since v2.2.0, but only the WRITE side used it: the poller
    computed each car's energies from its own `vehicles.capacity_kwh` while this read — every
    display, every balance — went on returning the one global setting. Single-car that is the same
    number twice. With the picker it is not: choosing a T03 would have shown its 36 kWh pack
    reasoned about as a B10's 65, an 80% overstatement on every figure derived from a percentage.
    Found by a test written for the picker, not by anybody looking at this function.

    The global setting stays the fallback — it is what a database written before v2.2.0 has, and
    what a minimal/schema-less one falls back to."""
    try:
        row = _get().execute(
            "SELECT capacity_kwh FROM vehicles WHERE id = COALESCE(?, id) ORDER BY id LIMIT 1",
            (_current_vehicle_id(),)).fetchone()
        if row and row["capacity_kwh"]:
            return float(row["capacity_kwh"])
    except sqlite3.Error:
        pass
    try:
        return float(get_setting("battery_capacity_kwh", str(battery.FALLBACK_KWH)))
    except (TypeError, ValueError):
        return battery.FALLBACK_KWH


def soc_kwh(points: float, capacity_kwh: Optional[float] = None) -> float:
    """`points` of SoC in kWh of the selected car's pack, or of `capacity_kwh` when a loop read it once."""
    return battery.soc_kwh(points, get_battery_capacity_kwh() if capacity_kwh is None else capacity_kwh)


def selected_is_first_vehicle() -> bool:
    """Whether the car on screen is the install's first car, the one the install-wide settings that
    predate the per-car columns belong to. True before any car is registered."""
    vid = _current_vehicle_id()
    if vid is None:
        return True
    try:
        row = _get().execute("SELECT MIN(id) AS first FROM vehicles").fetchone()
    except sqlite3.Error:
        return True
    return not row or row["first"] is None or row["first"] == vid


def get_soh_reference_kwh() -> "float | None":
    """The SELECTED car's SoH reference, the as-new capacity battery health is measured against, or
    None when nobody has set one (the health page then uses the car's capacity).

    🔴 #472 (@moon-phoenix4, a B10 and a B03X): the health page and the settings form read the one
    install-wide `battery_capacity_nominal_kwh`, so setting the B03X's reference to its 53 kWh moved
    the B10's too, while `vehicles.capacity_nominal_kwh` sat there per car. The install-wide value
    predates that column and, like the install-wide capacity, belongs to the first car only."""
    vid = _current_vehicle_id()
    if vid is not None:
        try:
            row = _get().execute("SELECT capacity_nominal_kwh FROM vehicles WHERE id = ?", (vid,)).fetchone()
            if row and row["capacity_nominal_kwh"]:
                return float(row["capacity_nominal_kwh"])
        except sqlite3.Error:
            pass
    if not selected_is_first_vehicle():
        return None
    try:
        value = get_setting("battery_capacity_nominal_kwh", "")
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


_SCAN_MAX_KW = 250.0  # implied charge rate above this → spurious-SoC glitch, not a real charge
# The moving-endpoint exception needs much stronger evidence than a parked SoC rise. An hour
# without a new frame plus >=10 points is well outside ordinary polling gaps / BMS jitter.
_SCAN_OFFLINE_MIN_GAP_S = 3600
_SCAN_OFFLINE_MIN_RISE_PCT = 10.0
_SCAN_OFFLINE_MAX_KM = 3.0       # only the short exit from a garage, never an unobserved long drive
# Deliberately generous regen budget: 3 kWh/km exceeds even a lossless 3-tonne descent on a
# 30% slope (~2.5 kWh/km). Add a whole kilometre for odometer quantisation / braking energy.
# The net battery gain must EXCEED this budget; a distance allowance alone would admit regen.
_SCAN_REGEN_KWH_PER_KM = 3.0
_SCAN_ODOMETER_SLACK_KM = 1.0


def _scan_offline_charge(a, b, capacity_kwh: float) -> bool:
    """Conservative evidence of charging between two distinct frames, possibly still in D.

    Rows between them must have been repeats (collapsed by the caller). Require both clocks
    to show a long gap: a backdated frame or a recently replayed return cannot invent hours of
    charging. No clocks / invalid telemetry means no exception to the parked-only scan.
    """
    try:
        values = [a[k] for k in ("soc", "odometer_km", "frame_ts")]
        values += [b[k] for k in ("soc", "odometer_km", "frame_ts")]
        # The speed is only a sanity check: a missing one says nothing about a charge.
        values += [r["speed_kmh"] for r in (a, b) if r["speed_kmh"] is not None]
        if not all(v is not None and math.isfinite(v) for v in values):
            return False
        if not (0 < a["soc"] < b["soc"] <= 100 and a["odometer_km"] > 0
                and a["frame_ts"] > 0 and b["frame_ts"] > a["frame_ts"]):
            return False
        if any(r["charging"] or r["gear"] not in ("P", "D", "R", "N")
               or (r["speed_kmh"] or 0) < 0 for r in (a, b)):
            return False
        distance = b["odometer_km"] - a["odometer_km"]
        rise = b["soc"] - a["soc"]
        if not (0 <= distance <= _SCAN_OFFLINE_MAX_KM and rise >= _SCAN_OFFLINE_MIN_RISE_PCT):
            return False
        elapsed = (datetime.fromisoformat(b["recorded_at"])
                   - datetime.fromisoformat(a["recorded_at"])).total_seconds()
        frame_elapsed = (b["frame_ts"] - a["frame_ts"]) / 1000.0
        gap_s = min(elapsed, frame_elapsed)
        if gap_s < _SCAN_OFFLINE_MIN_GAP_S:
            return False
        energy = soc_kwh(rise, capacity_kwh)
        regen_budget = (distance + _SCAN_ODOMETER_SLACK_KM) * _SCAN_REGEN_KWH_PER_KM
        return regen_budget < energy <= _SCAN_MAX_KW * gap_s / 3600.0
    except (TypeError, ValueError, OverflowError):
        return False


def scan_missed_charges(threshold: float = 2.0, apply: bool = False) -> list[dict]:
    """Find charges that happened while the car was asleep/offline BEFORE live
    reconstruction existed (or while the poller was down) and were never logged — a
    SoC that ROSE while parked, not covered by any existing charge (GitHub #35, from
    the #29 follow-up). Returns candidate dicts; with apply=True also inserts them as
    reconstructed charges (charge_type 'AC', cost NULL until the user confirms the type,
    exactly like the live reconstruction path).

    Idempotent: an applied candidate's window is then covered by its own charge row, so
    a re-run's overlap check skips it — running it twice creates no duplicates.

    Guards against false positives (which a one-shot silent migration could not afford,
    hence this is preview-then-confirm): parked at both ends (charging=0, speed<=1), the
    odometer UNCHANGED across the whole run, and no overlap with any existing charge window.
    A BEV may also qualify across a long gap between distinct frames with a short odometer
    advance, but only when its net energy gain exceeds a generous regen budget. REEVs cannot
    use that exception: their generator can explain a battery gain while out of contact.
    As with offline_gaps, the interval bounds the silence, not the exact charging time, and
    the net SoC gain cannot recover energy spent driving inside it."""
    db = _conn_rw() if apply else _get()
    # See get_vehicle(): an unordered LIMIT 1 rides the UNIQUE(vin) covering index and can name
    # the wrong car — and with apply=True this INSERTS charges, so it would file reconstructed
    # sessions against the other vehicle.
    vehicle_id = _current_vehicle_id()
    if vehicle_id is None:
        return []
    rows = db.execute(
        "SELECT recorded_at, soc, charging, speed_kmh, gear, frame_ts, odometer_km, latitude, longitude "
        "FROM positions WHERE vehicle_id=? ORDER BY recorded_at, id",
        (vehicle_id,)).fetchall()
    # A re-served frame is not a new observation. Keep when it FIRST arrived, like the recorder's
    # last-fresh baseline for offline kilometres. Never bridge a fresh intermediate frame (even
    # one lacking SoC), or collapse inconsistent payloads merely because their clock is stuck.
    # Without the car's clock (a T03) a repeat cannot be told from a fresh frame: identical rows
    # are one observation, kept where it was first read — or a charge behind a frozen frame is
    # measured from the poll before, 30 s, and skipped as 1512 kW (#501).
    observations = []
    frame_fields = ("frame_ts", "soc", "odometer_km", "speed_kmh", "gear", "charging")
    for row in rows:
        if (observations
                and all(row[k] == observations[-1][k] for k in frame_fields)):
            continue
        observations.append(row)
    rows = observations
    charges = db.execute(
        "SELECT started_at, ended_at FROM charges WHERE vehicle_id=?", (vehicle_id,)).fetchall()
    cap = get_battery_capacity_kwh()
    allow_offline = not is_reev_car()

    def _parked(r):
        return (r["charging"] or 0) == 0 and (r["speed_kmh"] or 0) <= 1

    def _odo_same(a, b):
        # A missing odometer proves nothing about the car standing still.
        oa, ob = a["odometer_km"], b["odometer_km"]
        return oa is not None and ob is not None and abs(ob - oa) < 0.5

    def _rising(a, b):
        return a["soc"] is not None and b["soc"] is not None and b["soc"] > a["soc"]

    def _overlaps(start, end):
        for c in charges:
            cs, ce = c["started_at"], (c["ended_at"] or "9999")   # NULL end = open-ended
            if start <= ce and cs <= end:                          # inclusive interval overlap
                return True
        return False

    candidates, i, n = [], 0, len(rows)

    def _next_soc(k):
        """The next frame the parked scan may compare against.

        Frames the cloud gave no SoC for used to be excluded by the query itself. They are kept
        now because the offline exception must SEE them — a fresh frame without SoC still proves
        the car was in contact — but a parked rise observed across one must stay ONE charge.
        """
        while k < n and rows[k]["soc"] is None:
            k += 1
        return k

    while i < n - 1:
        a, b = rows[i], rows[i + 1]
        k = _next_soc(i + 1)
        rise_to = rows[k] if k < n else None
        parked_rise = (rise_to is not None and _rising(a, rise_to) and _parked(a)
                       and _parked(rise_to) and _odo_same(a, rise_to))
        if not (parked_rise or (allow_offline and _scan_offline_charge(a, b, cap))):
            i += 1
            continue
        # Extend the run while SoC keeps rising, parked, and the odometer never moves —
        # so one charge seen across several stale polls becomes ONE candidate, not many.
        run_start, run_end, j = (a, rise_to, k) if parked_rise else (a, b, i + 1)
        while parked_rise and j < n - 1:
            c, m = rows[j], _next_soc(j + 1)
            if m >= n:
                break
            d = rows[m]
            if _rising(c, d) and _parked(c) and _parked(d) and _odo_same(run_start, d):
                run_end, j = d, m
            else:
                break
        rise = run_end["soc"] - run_start["soc"]
        if rise >= threshold and run_start["soc"] >= 1.0 and not _overlaps(run_start["recorded_at"], run_end["recorded_at"]):
            try:
                dur = round((datetime.fromisoformat(run_end["recorded_at"])
                             - datetime.fromisoformat(run_start["recorded_at"])).total_seconds() / 60, 1)
            except (TypeError, ValueError):
                dur = None
            # Plausibility: a spurious SoC=0/low reading makes a "charge" of impossible power (a full
            # pack in seconds). Skip runs whose implied rate exceeds any real charger; keep when the
            # duration is unknown (start_soc>=1 already filters the zero-start glitch).
            implied_kw = soc_kwh(rise, cap) / (dur / 60.0) if dur and dur > 0 else None
            if implied_kw is not None and implied_kw > _SCAN_MAX_KW:
                i = j + 1
                continue
            candidates.append({
                "started_at": run_start["recorded_at"], "ended_at": run_end["recorded_at"],
                "start_soc": run_start["soc"], "end_soc": run_end["soc"],
                "energy_kwh": round(max(soc_kwh(rise, cap), 0), 3), "duration_min": dur,
                "latitude": run_end["latitude"], "longitude": run_end["longitude"],
            })
        i = j + 1

    if apply and candidates:
        for c in candidates:
            db.execute(
                """INSERT INTO charges
                   (vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh,
                    duration_min, latitude, longitude, charge_type, reconstructed)
                   VALUES (?,?,?,?,?,?,?,?,?,?,1)""",
                (vehicle_id, c["started_at"], c["ended_at"], c["start_soc"], c["end_soc"],
                 c["energy_kwh"], c["duration_min"], c["latitude"], c["longitude"], "AC"))
        db.commit()
    return candidates


_SOH_TOP_CUTOFF_SOC = 95.0    # above this the BMS re-anchors an LFP's counted SoC: points arrive
                              # without matching energy, so they are not part of the capacity sum
_SOH_SOC_BUDGET = 200.0       # how many SoC points the headline pools over (see get_battery_health)


def _charge_energy_below_soc(db, start: str, end: str | None, cap_soc: float,
                             exclude_ids: tuple = ()):
    """(energy, SoC reached) for the part of a charge BELOW `cap_soc`, or None when there is none.

    ∫|V·I|dt over the logged samples (trapezoidal, signals 1177/1178 — the same source as the
    power-curve chart), stopped where the SoC scale stops being energy. Measured, not derived from
    SoC, so dividing it by the SoC delta tracks battery ageing instead of being circular.
    On an LFP the open-circuit voltage is flat across the middle of the range, so the BMS counts
    coulombs and drifts; near the top the curve finally rises and it re-anchors — adding SoC points
    that no energy paid for. Dividing measured energy by a delta containing them under-states the
    pack, worst on a short top-up where they are most of the delta: @riri19's 94.9 % (#205), and a
    12.9-point charge in Silvio's own history that read 57.7 kWh against 64-67 everywhere else.

    Truncating rather than discarding is the point. A charge to 100 % is the one that re-calibrates
    the pack and belongs in the history; only its last few points are excluded from the arithmetic."""
    if end:
        lo, hi, excl = _power_window_bounds(db, start, end, exclude_ids)
        rows = db.execute(
            "SELECT recorded_at, soc, charge_voltage_v, charge_current_a FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " AND recorded_at >= ? "
            "AND recorded_at " + ("<" if excl else "<=") + " ? ORDER BY recorded_at",
            (_current_vehicle_id(), lo, hi)).fetchall()
    else:
        rows = db.execute(
            "SELECT recorded_at, soc, charge_voltage_v, charge_current_a FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " AND recorded_at >= ? "
            "ORDER BY recorded_at", (_current_vehicle_id(), start)).fetchall()
    energy, prev_t, prev_p, prev_soc, reached, covered = 0.0, None, 0.0, None, None, 0.0
    for r in rows:
        if r["soc"] is not None and r["soc"] > cap_soc:
            break
        try:
            t = datetime.fromisoformat(str(r["recorded_at"]).replace(" ", "T").rstrip("Z"))
        except Exception:  # noqa: BLE001
            continue
        p = abs((r["charge_voltage_v"] or 0) * (r["charge_current_a"] or 0)) / 1000.0
        if prev_t is not None:
            dt_h = (t - prev_t).total_seconds() / 3600.0
            if 0 < dt_h <= 0.25:                      # same gap guard as the full integral
                energy += (p + prev_p) / 2.0 * dt_h
                # 🔴 …and the SoC that rose across THAT interval, so the two halves of
                # energy ÷ ΔSoC span the same window. They did not: the integral skipped every
                # gap over 15 minutes while the SoC side counted the whole rise, gap included, so
                # each quiet minute pushed the estimate down and the pack read as aged — 67.4 kWh
                # became 54.7 with one hour of silence, with nothing on the page to say why
                # (#241, @riri19). Only rises: a dip is BMS jitter, never negative capacity.
                if r["soc"] is not None and prev_soc is not None and r["soc"] > prev_soc:
                    covered += r["soc"] - prev_soc
        prev_t, prev_p = t, p
        if r["soc"] is not None:
            reached = r["soc"]
            prev_soc = r["soc"]
    # `reached` stays None when not one sample carried a SoC (a partial frame, an older database).
    # The caller then falls back to the charge's own delta: we cannot truncate what we cannot see,
    # and an estimate with a known bias beats making the whole page disappear. `covered` is 0 in
    # that same case, and the caller treats it the same way.
    return (energy, reached, covered) if rows else None


_AC_CHARGE_TYPES = ('AC', 'HOME', 'FREE')   # types where DC fast-rate is impossible


def _charge_has_soc_jump(db, start: str, end: str | None,
                         max_rate_per_min: float = 0.8) -> bool:
    """True if any two consecutive charging samples in the session show a SoC rise rate
    faster than max_rate_per_min %/min — a BMS recalibration snap, not real energy.
    At AC rates (≤ 22 kW on 67 kWh), the physical max is ~0.55%/min; a threshold of 0.8
    leaves margin for fast 3-phase AC while still catching BMS jumps (e.g. +2.5%/min).
    Only call this for AC charge types — DC fast-charging can legitimately reach 3-4%/min.

    A rise of ONE step of the SoC's own resolution is a tick, never a jump. The T03 reports its SoC
    in whole points (no precise SoC, signal 100003), so each tick is a full point between two polls
    30 s apart, about 2 %/min: every AC charge of a T03 was left out of the SoH, and the page had no
    figure after four charges (#435, @matttiaromano: 123 of 831 charging pairs). The step is read
    from the charge itself — whole points when no sample carries a fraction, a tenth otherwise — so
    a precise SoC that leaps a whole point between two samples still counts as a jump.
    → tests/test_a_charge_whose_soc_counts_in_whole_points_is_not_a_jump.py"""
    clause = "recorded_at >= ? AND recorded_at <= ?" if end else "recorded_at >= ?"
    params = (start, end) if end else (start,)
    rows = db.execute(
        f"SELECT recorded_at, soc FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) AND {clause} "
        "AND " + _charging_sample() + " "
        "AND soc IS NOT NULL ORDER BY recorded_at",
        (_current_vehicle_id(), *params),
    ).fetchall()
    step = 1.0 if all(float(r["soc"]).is_integer() for r in rows) else SOC_QUANTUM
    prev_soc, prev_t = None, None
    for r in rows:
        soc = r["soc"]
        try:
            t = datetime.fromisoformat(str(r["recorded_at"]).replace(" ", "T").rstrip("Z"))
        except Exception:
            prev_soc, prev_t = soc, None
            continue
        if prev_soc is not None and prev_t is not None:
            dt_min = (t - prev_t).total_seconds() / 60.0
            rise = soc - prev_soc
            if 0 < dt_min <= 15.0 and rise > step + 1e-9 and rise / dt_min > max_rate_per_min:
                return True
        prev_soc, prev_t = soc, t
    return False


def _charge_has_active_use(db, start: str, end: str | None) -> bool:
    """True if any position sample during the charge window had cabin HVAC running
    (climate_cooling=1 or climate_heating=1 — not just climate_on, which also fires during
    battery thermal management and is too broad). A running cabin compressor/heater is a
    reliable proxy for 'user was in the car consuming power', which distorts the energy/SoC
    ratio used for the SoH estimate."""
    clause = "recorded_at >= ? AND recorded_at <= ?" if end else "recorded_at >= ?"
    params = (start, end) if end else (start,)
    row = db.execute(
        f"SELECT 1 FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) AND {clause} "
        "AND (climate_cooling = 1 OR climate_heating = 1) LIMIT 1",
        (_current_vehicle_id(), *params),
    ).fetchone()
    return row is not None


def _charge_temp_odo(db, start: str, end: str | None, zero_is_absent: bool = False):
    """Coldest battery temperature (°C) and the odometer (km) seen WHILE CHARGING in a session,
    from the positions log. The min temp is the conservative basis for the cold-charge gate; the
    odometer gives the per-distance (cycle-ageing) axis of the SoH trend.

    `zero_is_absent`: this car has never sent a battery temperature other than 0, so its zeros are
    the ones the web's fresh reading wrote for a signal the car did not send — see `_battery_health`."""
    if end:
        rows = db.execute(
            "SELECT battery_min_temp, odometer_km FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " "
            "AND recorded_at >= ? AND recorded_at <= ? ORDER BY recorded_at",
            (_current_vehicle_id(), start, end)).fetchall()
    else:
        rows = db.execute(
            "SELECT battery_min_temp, odometer_km FROM positions "
            "WHERE vehicle_id = COALESCE(?, vehicle_id) AND " + _charging_sample() + " "
            "AND recorded_at >= ? ORDER BY recorded_at", (_current_vehicle_id(), start)).fetchall()
    temps = [r["battery_min_temp"] for r in rows if r["battery_min_temp"] is not None
             and not (zero_is_absent and r["battery_min_temp"] == 0)]
    odos = [r["odometer_km"] for r in rows if r["odometer_km"] is not None]
    return (min(temps) if temps else None), (max(odos) if odos else None)


def get_battery_health(min_soc_delta: float = 12.0, temp_min_c: float | None = None,
                       min_start_soc: float = 15.0) -> dict:
    """Estimate usable battery capacity / state-of-health over time from charge sessions. For
    each charge with a meaningful SoC rise we integrate the measured DC energy and divide by the
    SoC delta → estimated full-pack capacity.

    Three LFP-specific refinements keep the trend honest — two guard the *ends* of the SoC scale,
    where the flat LFP voltage curve makes the BMS SoC least reliable:
    - **Cold charges are shown but excluded** from the headline/trend. A cold LFP pack delivers
      less and its BMS SoC drifts, so a winter session reads low — that's temperature, not ageing.
      Charges whose min battery temp is below `temp_min_c` (Settings `soh_temp_min_c`, default 15°C)
      get `excluded: True` and don't feed the figure, but stay in `points` for the chart.
    - **Charges ending near 100% weigh most** (the *top* guard): the BMS recalibrates SoC near full,
      so their SoC delta — and therefore the estimate — is the most trustworthy.
    - **Charges STARTING below `min_start_soc` (default 15%) are shown but excluded** (the *bottom*
      guard). Near-empty, each 1% holds less energy than capacity/100, so the BMS over-reports the
      SoC rise → `energy / ΔSoC` under-estimates capacity and the point plunges as an isolated
      outlier (reported by riri19, #125). Same treatment as cold: on the chart, out of the figure.

    Single sessions are noisy, so the headline is a weighted mean over the most recent valid ones.
    Charges with no stored telemetry (pruned) are skipped entirely."""
    with held_vehicle_scope():
        return _battery_health(min_soc_delta, temp_min_c, min_start_soc)


def _battery_health(min_soc_delta: float, temp_min_c, min_start_soc: float) -> dict:
    db = _get()
    # SoH is measured-vs-as-new, so the denominator is the ORIGINAL spec capacity, not
    # the energy-calc capacity the user may have overridden — otherwise adopting a
    # measured (already-aged) value would reset SoH to ~100% and hide the ageing.
    # The reference is snapshotted the first time the user overrides, and it is each car's own (#472).
    nominal = get_soh_reference_kwh() or get_battery_capacity_kwh()
    if temp_min_c is None:
        try:
            temp_min_c = float(get_setting("soh_temp_min_c", "15") or 15)
        except (TypeError, ValueError):
            temp_min_c = 15.0
    # Whole charges only. This is the reader a split session lies to hardest: it divides measured
    # energy by the SoC delta, and each piece hands it a fraction of the energy over a fraction of
    # the delta — two points estimating a pack the car does not have. Merged, the window spans the
    # whole session again (first start to last end) and the delta is the real one.
    rows = db.execute(
        "SELECT id, started_at, ended_at, start_soc, end_soc, charge_type "
        "FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NOT NULL "
        + ("AND merged_into_id IS NULL " if _charges_have_merge(db) else "")
        + "AND start_soc IS NOT NULL "
        "AND end_soc IS NOT NULL ORDER BY started_at",
        (_current_vehicle_id(),)
    ).fetchall()
    _kids = _charge_children_by_parent(db)
    rows = [_charge_group_stats(dict(r), _kids.get(r["id"], [])) for r in rows]
    zone = _local_tz()          # once for the whole chart, not once per charge dated
    # Before #435's fix the web's fresh reading stored a battery temperature the car did not send as 0 °C
    # (#435). A T03 sends none, so those zeros sit in its database and made three of four charges
    # "cold". A car that has never reported any other battery temperature did not report that one.
    zero_is_absent = db.execute(
        "SELECT 1 FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) AND battery_min_temp <> 0 "
        "LIMIT 1", (_current_vehicle_id(),)).fetchone() is None
    points = []
    for r in rows:
        delta = (r["end_soc"] or 0) - (r["start_soc"] or 0)
        if delta < min_soc_delta:                      # tiny top-ups → huge relative error
            continue
        # Capacity comes from the part of the charge BELOW the re-anchor zone; everything the user
        # SEES about the charge (its real delta, where it ended) is unchanged.
        below = _charge_energy_below_soc(db, r["started_at"], r["ended_at"], _SOH_TOP_CUTOFF_SOC,
                                         tuple(r.get("child_ids", ())))
        if not below:
            continue
        energy, reached, covered = below
        # The SoC that rose across the intervals whose energy was counted — the denominator that
        # matches this numerator. Falls back to the old whole-charge delta only when no sample
        # carried a SoC at all, which is also when `reached` is None (#241).
        used = covered if covered > 0 else (delta if reached is None
                                            else reached - (r["start_soc"] or 0))
        if used < min_soc_delta:                       # nothing left once the top is set aside
            continue
        if energy <= 0.1:                              # no usable telemetry (pruned / AC-only meter)
            continue
        est = energy / (used / 100.0)
        # Drop physically implausible estimates (sampling gaps, bad V/I spikes).
        if not (nominal * 0.5 <= est <= nominal * 1.15):
            continue
        temp, odo = _charge_temp_odo(db, r["started_at"], r["ended_at"], zero_is_absent)
        cold = temp is not None and temp < temp_min_c
        # Bottom guard: a charge that STARTED near-empty over-reports its SoC rise → capacity
        # under-estimate (the isolated low outlier riri19 saw). Excluded like cold; still charted.
        low_start = r["start_soc"] is not None and r["start_soc"] < min_start_soc
        soc_jump = (not cold and r["charge_type"] in _AC_CHARGE_TYPES
                    and _charge_has_soc_jump(db, r["started_at"], r["ended_at"]))
        active_use = (not cold and not soc_jump
                      and _charge_has_active_use(db, r["started_at"], r["ended_at"]))
        excluded = cold or soc_jump or active_use or low_start
        exclude_reason = ("cold" if cold else "soc_jump" if soc_jump
                          else "active_use" if active_use else "low_start" if low_start else None)
        dt = _local_dt(r["started_at"], zone)
        points.append({
            "charge_id": r["id"],
            "date": dt.strftime("%Y-%m-%d") if dt else (r["started_at"] or "")[:10],
            "ts": dt.isoformat() if dt else r["started_at"],
            "capacity_kwh": round(est, 1),
            "soh_pct": round(est / nominal * 100, 1) if nominal else None,
            "soc_delta": round(delta, 1),
            "soc_delta_used": round(used, 1),
            "end_soc": round(r["end_soc"], 1) if r["end_soc"] is not None else None,
            "energy_kwh": round(energy, 2),
            "temp_c": round(temp, 1) if temp is not None else None,
            "odometer_km": round(odo) if odo is not None else None,
            "charge_type": r["charge_type"],
            "excluded": excluded,
            "exclude_reason": exclude_reason,
        })
    valid = [p for p in points if not p["excluded"]]

    # Weight a session by how close it ended to a full (BMS-recalibrated) 100% — that's where the
    # LFP SoC is trustworthy, so its SoC delta (and the estimate) carries the least error.
    def _w(p):
        es = p.get("end_soc")
        return 1.0 if es is None else max(0.25, min(1.0, (es - 50.0) / 50.0))

    # Pool the recent charges instead of averaging their ratios: total energy over total SoC
    # covered. A charge then counts in proportion to how much of the scale it actually spanned —
    # @riri19's own suggestion (#205) — so a 13-point top-up can no longer weigh as much as a
    # 57-point charge, and nothing has to be thrown away to achieve it. The window is measured in
    # SoC POINTS rather than in number of charges, so someone who tops up often and someone who
    # charges deeply stand on the same amount of evidence.
    window, e_sum, d_sum = [], 0.0, 0.0
    for p in reversed(valid):
        window.append(p)
        e_sum += p["energy_kwh"]
        d_sum += p["soc_delta_used"]
        if d_sum >= _SOH_SOC_BUDGET:
            break
    if window and d_sum > 0:
        latest_cap = round(e_sum / (d_sum / 100.0), 1)
        latest_soh = round(latest_cap / nominal * 100, 1) if nominal else None
        # The scatter of the individual estimates behind that figure. It is a PRECISION, not an
        # accuracy: the divisor is still a counted SoC, so a tight band means the charges agree
        # with each other, not that the pack is truly this size. Shown so the headline stops
        # reading like a lab measurement (riri19's last point). One charge has no scatter.
        caps = [p["capacity_kwh"] for p in window]
        spread = round(statistics.pstdev(caps), 2) if len(caps) > 1 else None
    else:
        latest_cap = latest_soh = spread = None
    return {
        "nominal_kwh": round(nominal, 1),
        "points": points,
        "sample_count": len(valid),
        "excluded_count": len(points) - len(valid),
        "cold_count": sum(1 for p in points if p.get("exclude_reason") == "cold"),
        "active_use_count": sum(1 for p in points if p.get("exclude_reason") == "active_use"),
        "soc_jump_count": sum(1 for p in points if p.get("exclude_reason") == "soc_jump"),
        "low_start_count": sum(1 for p in points if p.get("exclude_reason") == "low_start"),
        "temp_min_c": round(temp_min_c, 1),
        "min_start_soc": round(min_start_soc, 1),
        "latest_capacity_kwh": latest_cap,
        "latest_spread_kwh": spread,
        "latest_spread_pct": round(spread / nominal * 100, 1) if (spread and nominal) else None,
        "window_count": len(window),
        "latest_soh_pct": latest_soh,
    }


# SoC arrives as preciseSoc (signal 100003) with 0.1% resolution, and a ±0.1% parked BMS
# jitter is real (both up- and down-ticks observed while parked, odometer flat). Worst case
# each window endpoint is one quantum off, so a window's drop carries up to ±0.2% of pure
# measurement error — which the %/day extrapolation multiplies by 24/hours (#41).
SOC_QUANTUM = 0.1
_DROP_ERR = 2 * SOC_QUANTUM
# The intrinsic noise floor: a parked drop below 2 sensor quanta is jitter, not drain. The user's
# `vampire_min_drop_pct` is a DISPLAY threshold layered on top — raising it thins the charted bars,
# but it must never make a car that DOES lose charge look like it has no parked data at all (#63).
# So we always collect windows down to this floor and tag which ones clear the user's threshold,
# letting the page tell "no parked data yet" apart from "data exists, just below your threshold".
_VAMPIRE_NOISE_FLOOR = 0.2


_VAMPIRE_ACTIVE_USE_RATE = 15.0  # %/day above this is active use (A/C, meeting, etc.), not standby
# A parked stretch this long that produced NO bar is worth naming in the diagnostics bundle. Below
# it, a car reports dozens of short stops a day and listing them would bury the one that matters.
_VAMPIRE_REJECT_MIN_HOURS = 1.0


def get_vampire_drain(min_hours: float = 1.0, min_drop_pct: float = 0.2,
                      lookback_days: int = 90, limit: int = 60) -> dict:
    """Vampire drain = SoC lost while the car is OFF (Ready/ON3 = 0) and NOT charging — measured
    exactly from power-OFF to the next power-ON (precise, via positions.ready; falls back to the old
    speed<1 "parked" test only for trips logged before the ready signal existed). This INCLUDES
    off-state remote heating/cooling (it ran while the car was off) and EXCLUDES on-state idle
    (Ready+P with climate, which belongs to the driving session). Scans the per-poll
    `positions` log, groups consecutive OFF samples (charging=0, not moving) into windows
    bounded by any charging or driving — driving is detected by speed OR a rise in odometer between
    idle samples, so a drive that happened during a reporting gap can't be mistaken for drain. Each
    kept window reports its SoC drop, a normalised %/day rate, the rate's quantization error band
    (`rate_err`) and whether the rate is trustworthy (`reliable`: a drop of at least 4 quanta AND
    an error band within ±1 %/day — short windows extrapolate a single sensor step into several
    %/day, see #41). Windows shorter than `min_hours` or with a drop below `min_drop_pct` (sensor
    jitter) are not charted, but every park >= `min_hours` — zero-drop ones included — feeds the
    time-weighted `typical_pct_per_day` headline. Pure read over data Mate already records every
    poll — no extra polling, no user input."""
    db = _get()
    # Collect down to the intrinsic noise floor regardless of the user's display threshold, so a
    # raised `min_drop_pct` thins the chart without hiding that drain exists at all (#63).
    floor = min(min_drop_pct, _VAMPIRE_NOISE_FLOOR)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).isoformat()
    # Once for the whole card, not twice per park closed. `_flush` localises a window's two ends,
    # and resolving the zone reads a setting on a connection of its own: 1608 reads and 0.195 s of
    # a 0.490 s call on a real database. → tests/test_the_drain_card_reads_the_clock_once.py
    zone = _local_tz()
    # Plain tuples, straight off the cursor. This is the one read in Mate measured in hundreds of
    # thousands of rows — 284 505 frames for ninety days on a real database — and a `sqlite3.Row`
    # per frame plus a name lookup per field is most of what it costs: 220.43 ms as Rows with
    # fetchall(), 150.65 ms like this, same frames. The loop below unpacks them in the SELECT's
    # order, so that order and this unpacking have to stay in step.
    # → tests/test_the_drain_card_reads_the_clock_once.py
    rows = db.execute(
        "SELECT recorded_at, soc, charging, speed_kmh, odometer_km, ac_port_mode, ready FROM positions "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND soc IS NOT NULL AND recorded_at >= ? ORDER BY recorded_at",
        (_current_vehicle_id(), cutoff),
    )
    rows.row_factory = None

    windows = []
    # 🔴 The parks that produced NO bar, and why. Without this the page and the bundle could only
    # say "nothing after the 5th", and there was no way to tell a stop that never happened from one
    # the car reported flat — #241, where a 19.5-hour park left no trace anywhere and two separate
    # theories about it turned out to be wrong. A rejection is a fact about the data; it belongs
    # next to the acceptances. → [[signal-absent-is-not-signal-zero]]
    rejected = []
    agg = {"drop": 0.0, "hours": 0.0}

    def _flush(w, ongoing=False, close=None, woke_driving=False):
        if not w:
            return
        soc_end, t_end = w["soc_last"], w["t_last"]
        # The park ended at a wake into driving/charging: the first fresh reading reveals the SoC
        # that actually drained DURING deep sleep — while asleep the car stops reporting and the
        # cloud serves a FROZEN SoC, so the parked samples sit flat and a slow loss is invisible
        # until wake (and is otherwise lost if the car is driven right away: the parked window
        # closes at the frozen value and the drop falls in the gap before the trip's start SoC).
        # Close the window at that fresh value + time so the drain is captured — but only when it's
        # a DROP (a rise = BMS recalibration / charge → keep the parked value, never invent drain).
        # `close` is the waking frame as (soc, recorded_at) — a pair, because the caller now reads
        # plain tuples off the cursor rather than building a row object per frame.
        if close is not None and close[0] is not None and close[0] < (soc_end or 0):
            soc_end, t_end = close[0], close[1]
        t0, t1 = _local_dt(w["t0"], zone), _local_dt(t_end, zone)
        if t0 is None or t1 is None:
            return
        hours = (t1 - t0).total_seconds() / 3600.0
        drop = (w["soc0"] or 0) - (soc_end or 0)
        pct_per_day = drop / hours * 24 if hours else 0
        # OFF-state high-rate windows are flagged (amber) as likely remote heating/cooling, but — unlike
        # the old speed-based logic — they are NOT excluded: drain while the car is OFF is OFF drain by
        # the Ready-OFF→Ready-ON definition (the in-card note says off-climate is included).
        active_use = pct_per_day > _VAMPIRE_ACTIVE_USE_RATE
        if hours >= min_hours:
            # Headline aggregate: every OFF stretch long enough to measure counts, including zero-drop
            # ones (a "drain happened"-only sample reads high — selection bias). SoC up-ticks are BMS
            # jitter → clamp to 0.
            agg["hours"] += hours
            agg["drop"] += max(drop, 0.0)
        # Compare the rounded drop: raw float drops sit a hair off the threshold
        # (56.8 − 56.4 = 0.3999…), so identical physical drops would randomly pass/fail.
        drop_r = round(drop, 1)
        if not (hours >= min_hours and drop_r >= floor - 1e-9) and hours >= _VAMPIRE_REJECT_MIN_HOURS:
            # Named, not swallowed. A flat park is the one that used to leave nothing at all:
            # the counters only ever saw windows that already cleared the noise floor, so
            # "the car reported the same SoC for nineteen hours" and "the car was never parked"
            # arrived on screen as the same blank.
            rejected.append({
                "start": t0.isoformat(), "end": t1.isoformat(), "hours": round(hours, 1),
                "soc_start": round(w["soc0"], 1), "soc_end": round(soc_end, 1),
                "drop_pct": drop_r,
                # 🔴 `woke_driving` first, and it is not a nicety. The park is closed by the
                # odometer guard below WITHOUT the wake-close, on purpose: the car had already
                # covered ground when it reported again, so its SoC now carries driving
                # consumption and calling that standby would inflate the drain. The refusal is
                # right — reading "flat" for it was not. On a car whose cloud freezes the SoC
                # while parked and only refreshes once it is moving, this is EVERY park, which is
                # why riri19's chart simply stopped (#241).
                "why": ("woke_driving" if woke_driving else
                        "short" if hours < min_hours else
                        "flat" if drop_r <= 0 else "below_noise_floor"),
                "ongoing": ongoing,
            })
        if hours >= min_hours and drop_r >= floor - 1e-9:
            err = _DROP_ERR / hours * 24
            windows.append({
                "start": t0.isoformat(), "end": t1.isoformat(),
                "hours": round(hours, 1),
                "soc_start": round(w["soc0"], 1), "soc_end": round(soc_end, 1),
                "drop_pct": drop_r,
                "pct_per_day": round(pct_per_day, 1),
                "rate_err": round(err, 1),
                # Two INDEPENDENT reasons an estimate can be untrustworthy, and the chart used to
                # blame the wrong one. #160: a 45.9-hour park with a 0.2% drop was labelled "short
                # stop" — the duration test had passed with ten times the margin (err 0.10 against
                # a limit of 1.0); what failed was the drop, two sensor steps where four are
                # needed. Saying "short" about a two-day park is simply false, and it sends the
                # user looking for a problem in the wrong place.
                "reliable": drop_r >= 2 * _DROP_ERR - 1e-9 and err <= 1.0,
                # Which test failed, so the label can say so. 'rate' = the window is too short and
                # a single sensor step extrapolates into several %/day; 'drop' = the window is long
                # enough but the battery barely moved, so drain cannot be told from rounding.
                "low_conf": (None if (drop_r >= 2 * _DROP_ERR - 1e-9 and err <= 1.0)
                             else "rate" if err > 1.0 else "drop"),
                "ongoing": ongoing,
                "active_use": active_use,
                # Clears the user's display threshold → charted as a bar; otherwise it's a real
                # parked window kept only to power the "below your threshold" hint + headline.
                "_charted": drop_r >= min_drop_pct - 1e-9,
            })

    cur = None
    # Unpacked in the SELECT's own order — keep the two in step.
    for at, soc, charging, speed_kmh, odo, ac_port_mode, rd in rows:
        # A V2L / bidirectional-discharge sample (ac_port_mode==2) is NOT standby: the car is parked
        # but actively powering an external load, so that SoC loss is V2L output, not vampire drain.
        # Treat it like charging — it BOUNDS the parked window and its drop is never read as drain.
        v2l = ac_port_mode == 2
        # OFF window = car powered down (Ready/ON3 = 0), not charging, not V2L. Falls back to the old
        # speed<1 test only when the ready signal is absent (trips before it was logged). The drain now
        # spans exactly Ready-OFF → next Ready-ON: on-state idle (Ready+P with climate) is NOT counted,
        # while OFF-state remote heating/cooling IS (per the in-card note).
        idle = (not charging) and (not v2l) and (rd == 0 if rd is not None else (speed_kmh or 0) < 1)
        # a rise in odometer since the window's last idle sample → a drive happened (even if its
        # samples were missed) → the park ended there.
        if (cur is not None and odo is not None and cur["odo_last"] is not None
                and odo - cur["odo_last"] > 0.5):
            _flush(cur, woke_driving=True)
            cur = None
        if not idle:                        # driving / charging / V2L now → park ended
            # Close at the wake's fresh SoC only on a DRIVING transition (the odometer-rise guard
            # above already split off any drive that happened in a gap, so a same-odometer drive
            # sample here is a genuine wake-after-park → its SoC is real standby drain). A CHARGING
            # or V2L transition is left as-is: the pre-charge gap is ambiguous (could be a drive to
            # the charger), and a V2L drop is bidirectional-discharge output (not standby) — so we
            # never infer drain from either.
            _flush(cur, close=(None if (charging or v2l) else (soc, at)))
            cur = None
            continue
        if cur is None:                     # start a new parked window
            cur = {"t0": at, "soc0": soc,
                   "t_last": at, "soc_last": soc, "odo_last": odo}
        else:                               # extend the current parked window
            cur["t_last"] = at
            cur["soc_last"] = soc
            if odo is not None:
                cur["odo_last"] = odo
    _flush(cur, ongoing=True)               # the trailing park is still open

    windows = windows[-limit:]
    # Split the kept (>= noise floor) windows into the ones charted at the user's display
    # threshold and the rest. `measurable` = real parked drain that exists regardless of the
    # slider; `below_threshold` powers the "data exists, just below your X% threshold" hint so a
    # raised slider never reads as "no parked data at all" (#63).
    charted = [w for w in windows if w.pop("_charted")]
    measurable = len(windows)
    active_use_count = sum(1 for w in charted if w.get("active_use"))
    # Time-weighted typical (total SoC lost / total parked time): quantization noise cancels
    # across windows instead of every short park voting like a long one, and slow drain below
    # the per-window display threshold still surfaces. Gated on `measurable` (not the charted
    # count) so the headline survives a raised display threshold; None while nothing clears the
    # noise floor, so young installs keep the no-data state.
    typical = round(agg["drop"] / agg["hours"] * 24, 1) if measurable and agg["hours"] else None
    # The rejections are capped like the windows, and the cap is REPORTED: a silent truncation
    # reads as "these are all of them" when it is not. → [[feedback-a-search-needs-an-upper-bound]]
    rejected_total = len(rejected)
    return {"windows": charted, "count": len(charted),
            "measurable_count": measurable, "below_threshold": measurable - len(charted),
            "active_use_count": active_use_count,
            "min_drop_pct": round(min_drop_pct, 1),
            # The user's own minimum park length, so the page can name it when that is what
            # rejected the most recent stop. `reject_min_hours` below is a different number:
            # the floor under which a park is not even worth listing as rejected.
            "min_hours": round(min_hours, 1),
            "typical_pct_per_day": typical, "lookback_days": lookback_days,
            "rejected": rejected[-limit:], "rejected_total": rejected_total,
            "reject_min_hours": _VAMPIRE_REJECT_MIN_HOURS}


# ── V2L (vehicle-to-load) discharge sessions ───────────────────────────────────
# Reconstructed ON-READ from the per-poll `positions` log (ac_port_mode + battery current/voltage)
# — same "pure read, no extra table" approach as get_vampire_drain. A session = a run of samples
# with ac_port_mode==2 (V2L mode active, signal 47). v2l_meter does the sums, for the poller's MQTT too:
# what left the battery is measured, what reached the load is an estimate.

def get_v2l_sessions(lookback_days: int = 90, limit: int = 50, vehicle_id: int | None = None) -> dict:
    db = _get()
    vid = vehicle_id if vehicle_id is not None else _current_vehicle_id()
    car, args = ("vehicle_id = ?", (vid,)) if vid is not None else ("1 = 1", ())
    cutoff = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).isoformat()
    # Only the V2L readings are walked, from their own index: the rest of the log is asked for one row at a time,
    # where a session starts or could have ended. Reading every frame took 480 ms on a 662 000-row log.
    # → tests/test_the_v2l_card_does_not_read_a_week_of_frames.py
    rows = db.execute(
        "SELECT recorded_at, soc, charge_current_a a, charge_voltage_v v, frame_ts FROM positions "
        f"WHERE {car} AND recorded_at >= ? AND ac_port_mode = 2 ORDER BY recorded_at", (*args, cutoff)).fetchall()

    def _not_v2l(after, before, more=""):
        """The last reading out of V2L between two times. A row with no mode at all is not one: it neither splits a
        session nor says what the car was using."""
        return db.execute(
            f"SELECT charge_current_a a, charge_voltage_v v FROM positions WHERE {car} AND recorded_at > ? "
            f"AND recorded_at < ? AND ac_port_mode <> 2 {more} ORDER BY recorded_at DESC LIMIT 1",
            (*args, after, before)).fetchone()

    sessions, cur, last = [], None, None
    for r in rows:
        t = _local_dt(r["recorded_at"])
        if t is None:
            continue
        # In V2L the car is read every 10 s: nothing fits between two readings closer than 15.
        if cur is not None and (t - cur["t_last"]).total_seconds() > 15 and _not_v2l(last, r["recorded_at"]):
            sessions.append(cur)
            cur = None
        if cur is None:
            idle = _not_v2l("", r["recorded_at"], "AND charge_current_a > 0")
            cur = {"t0": t, "soc0": r["soc"], "ongoing": False,
                   "meter": v2l_meter.Session((idle["a"] or 0.0) * (idle["v"] or 0.0) if idle else 0.0)}
        cur["meter"].add(t.timestamp(), r["a"], r["v"], r["frame_ts"])
        cur["t_last"], cur["soc_last"], last = t, r["soc"], r["recorded_at"]
    if cur is not None:
        cur["ongoing"] = _not_v2l(last, "9999") is None
        sessions.append(cur)

    def _summary(c):
        m, used = c["meter"], round((c["soc0"] or 0) - (c["soc_last"] or 0), 1)
        if not c["ongoing"]:
            m.settle()
        return {
            "start": c["t0"].isoformat(), "end": c["t_last"].isoformat(),
            "duration_min": round((c["t_last"] - c["t0"]).total_seconds() / 60.0, 1),
            "battery_wh": round(m.battery_wh, 1), "load_wh": round(m.load_wh, 1),
            "battery_w": round(m.battery_w), "load_w": round(m.load_w),
            "peak_w": round(m.peak_w), "own_w": round(m.own_w),
            "soc_used_pct": max(0.0, used), "ongoing": c["ongoing"],
        }

    sessions = [_summary(c) for c in sessions[-limit:]]
    return {"sessions": sessions, "count": len(sessions),
            "battery_wh": round(sum(s["battery_wh"] for s in sessions), 1),
            "load_wh": round(sum(s["load_wh"] for s in sessions), 1),
            "lookback_days": lookback_days}


def get_v2l_status(lookback_days: int = 7) -> dict:
    """Compact V2L summary for the Overview card — ALWAYS shown (we don't gate on model; the data
    decides). Idle until a V2L session appears, then live power, averaged over the last minute. `ever_used`
    separates idle-with-history from never-used; `power_max_w` (3500 W) scales the UI bar. Vehicle-scoped + a
    short lookback so the Overview's 10 s htmx auto-refresh stays a cheap indexed range scan."""
    try:
        veh, _ = get_vehicle()
        vehicle_id = veh.get("id") if veh else None
    except Exception:  # noqa: BLE001
        vehicle_id = None
    recent = get_v2l_sessions(lookback_days=lookback_days, limit=1, vehicle_id=vehicle_id)["sessions"]
    last = recent[-1] if recent else None
    active = bool(last and last.get("ongoing"))
    dur_min = int(round(last["duration_min"])) if last else 0
    return {
        "has_data": True,                          # always visible — never hide a feature on a guess
        "ever_used": last is not None,
        "active": active,
        "battery_w": last["battery_w"] if active else 0,
        "load_w": last["load_w"] if active else 0,
        "battery_wh": last["battery_wh"] if last else 0.0,
        "load_wh": last["load_wh"] if last else 0.0,
        "end": last["end"] if last else None,
        "duration": f"{dur_min // 60:02d}:{dur_min % 60:02d}",   # session length, hh:mm
        "power_max_w": 3500,
    }


def get_v2l_totals_kwh() -> dict:
    """Every V2L session together, in kWh, for the Statistics card: `battery` left the pack, `load` is the estimate
    of what reached the devices. Reconstructed from the positions log (no table), vehicle-scoped."""
    try:
        veh, _ = get_vehicle()
        vid = veh.get("id") if veh else None
    except Exception:  # noqa: BLE001
        vid = None
    every = get_v2l_sessions(lookback_days=36500, limit=1_000_000, vehicle_id=vid)
    return {"battery": round(every["battery_wh"] / 1000.0, 2), "load": round(every["load_wh"] / 1000.0, 2)}


# ── Global map (all tracks + frequent places) ──────────────────────────────────

_TRACK_GAP_MULTIPLIER = 3.0   # a jump this many times the trip's own median sample interval...
_TRACK_GAP_MIN_S = 60         # ...but never under a minute — keeps normal jitter at a fast
                              # poll rate from being mistaken for a real signal loss


def _split_track_gaps(rows: list[dict]) -> list[dict]:
    """One trip's time-ordered GPS rows → alternating solid/gap segments, so a real signal-loss
    stretch (tunnel, dead zone, a cloud hiccup) draws as a short dashed bridge instead of a solid
    line implying an actually-driven straight path — same treatment the trip-profile chart
    already gives a gap in SoC/speed (blank rather than joined). The threshold is relative to
    THIS trip's own typical sampling interval (median inter-sample delay × _TRACK_GAP_MULTIPLIER,
    floored at _TRACK_GAP_MIN_S), so it self-adjusts to whatever driving poll interval is
    configured instead of a hardcoded cadence.

    Each dict is {"points": [[lat,lon], ...], "gap": bool}; a gap segment is always exactly its
    two bounding (last-known, first-resumed) points. rows must be pre-sorted chronologically."""
    n = len(rows)
    if n == 0:
        return []
    if n < 2:
        return [{"points": [[round(rows[0]["latitude"], 5), round(rows[0]["longitude"], 5)]], "gap": False}]

    def pt(r):
        return [round(r["latitude"], 5), round(r["longitude"], 5)]

    times = [_trip_epoch(r["recorded_at"]) for r in rows]
    deltas = sorted(times[i] - times[i - 1] for i in range(1, n)
                    if times[i] is not None and times[i - 1] is not None and times[i] > times[i - 1])
    threshold = max(deltas[len(deltas) // 2] * _TRACK_GAP_MULTIPLIER, _TRACK_GAP_MIN_S) if deltas else _TRACK_GAP_MIN_S

    segments = []
    run = [rows[0]]
    for i in range(1, n):
        t0, t1 = times[i - 1], times[i]
        if t0 is not None and t1 is not None and (t1 - t0) > threshold:
            if len(run) >= 2:
                segments.append({"points": [pt(r) for r in run], "gap": False})
            segments.append({"points": [pt(rows[i - 1]), pt(rows[i])], "gap": True})
            run = [rows[i]]
        else:
            run.append(rows[i])
    if len(run) >= 2:
        segments.append({"points": [pt(r) for r in run], "gap": False})
    return segments


def _downsample_points(pts: list, keep: int) -> list:
    """Evenly reduce a plain [lat,lon] list to ``keep`` points, always ending on the real last
    point — the same index math _rows_to_segments has always used, factored out so it can be
    applied per solid RUN now instead of once per whole trip."""
    if keep >= len(pts):
        return pts
    st = len(pts) / keep
    ds = [pts[int(i * st)] for i in range(keep)]
    ds[-1] = pts[-1]
    return ds


def _rows_to_segments(rows, max_points: int) -> list[list[dict]]:
    """Group ordered (trip_id, lat, lon, recorded_at) rows into one track per trip (never joined
    across trips), each track split into alternating solid/gap-bridge segments (see
    _split_track_gaps). Solid runs are proportionally downsampled to ~max_points total (summed
    across every trip) while keeping each run's real first/last point; gap bridges are already
    just their 2 endpoints and are never thinned further. Shared by the global map
    (get_all_track) and the report's month map."""
    tracks: list[list[dict]] = []
    cur_id, cur_rows = None, []
    for r in rows:
        if r["trip_id"] != cur_id:
            if len(cur_rows) >= 2:
                tracks.append(_split_track_gaps(cur_rows))
            cur_rows, cur_id = [], r["trip_id"]
        cur_rows.append(r)
    if len(cur_rows) >= 2:
        tracks.append(_split_track_gaps(cur_rows))

    total = sum(len(seg["points"]) for t in tracks for seg in t if not seg["gap"])
    if total <= max_points or total == 0:
        return tracks
    step = total / max_points
    out = []
    for t in tracks:
        new_t = []
        for seg in t:
            if seg["gap"]:
                new_t.append(seg)
                continue
            keep = max(2, int(len(seg["points"]) / step))
            new_t.append({"points": _downsample_points(seg["points"], keep), "gap": False})
        out.append(new_t)
    return out


def get_all_track(max_points: int = 12000, max_trips: Optional[int] = None) -> list[list[dict]]:
    """Every trip's GPS track as a list of tracks (one per trip, never joined across trips),
    each itself a list of {"points": [[lat,lon],...], "gap": bool} segments — so the global map
    draws the actual driven roads as connected lines, with a real signal-loss stretch shown as a
    dashed bridge (_split_track_gaps) instead of a solid line implying an actually-driven path.
    Downsampled to roughly ``max_points`` total while always keeping each run's first and last
    point, so the lines stay continuous even when zoomed in.

    `max_trips` (None/0 = every trip) caps the map to the N most recently STARTED trips — a long
    driving history otherwise leaves the whole map a solid mess of hundreds of overlapping lines.
    Capping the trip COUNT (not just the point budget) also means the SAME max_points is spent on
    fewer trips, so each kept trip's own line stays closer to the actually-driven road instead of
    being thinned into long chords by a budget split hundreds of ways."""
    db = _get()
    trip_filter = "SELECT id FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id)"
    params: list = [_current_vehicle_id()]
    if max_trips:
        trip_filter += " ORDER BY started_at DESC LIMIT ?"
        params.append(max_trips)
    rows = db.execute(
        f"SELECT trip_id, latitude, longitude, recorded_at FROM trip_positions "
        f"WHERE trip_id IN ({trip_filter}) "
        "AND latitude IS NOT NULL AND longitude IS NOT NULL ORDER BY trip_id, id",
        params
    ).fetchall()
    return _rows_to_segments(rows, max_points)


def get_month_track(month: str, max_points: int = 8000) -> list[list[dict]]:
    """GPS tracks for every trip STARTED in the given local 'YYYY-MM' — the report's month
    map. Same shape/downsampling as get_all_track, scoped to one month's trips (parent and
    merged-child trips alike, so every road driven that month is drawn)."""
    if not month:
        return []
    db = _get()
    ids = []
    zone = _local_tz()          # once for the scan, not once per trip
    for r in db.execute("SELECT id, started_at FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
                        "AND started_at IS NOT NULL", (_current_vehicle_id(),)).fetchall():
        dt = _local_dt(r["started_at"], zone)
        if dt is not None and dt.strftime("%Y-%m") == month:
            ids.append(r["id"])
    if not ids:
        return []
    ph = ",".join("?" * len(ids))
    rows = db.execute(
        "SELECT trip_id, latitude, longitude, recorded_at FROM trip_positions "
        f"WHERE trip_id IN ({ph}) AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "ORDER BY trip_id, id", ids
    ).fetchall()
    return _rows_to_segments(rows, max_points)


def get_todays_track() -> dict:
    """The Overview map's line: the selected car's latest trip (by start, merged pieces included),
    drawn whole from the trip page's own points (_trip_points), with its solid runs and dashed gaps.
    Drawn while under way, and once ended only if its last reading is from today in the owner's
    timezone — by recorded_at, the host's clock, since trips.ended_at can be the car's.

    {"key", "segments", "live"}; the key changes with the points, so a map that has drawn them can be
    told they are unchanged. `live` is whether the trip is still under way (the Map draws only that one,
    D#518). {"key": None, "segments": [], "live": False} when there is nothing to draw — also when the
    newest trip has no readings, joined or not: an older line would end somewhere the car is not."""
    nothing = {"key": None, "segments": [], "live": False}
    db = _get()
    newest = db.execute("SELECT id, ended_at FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) "
                        "ORDER BY started_at DESC, id DESC LIMIT 1", (_current_vehicle_id(),)).fetchone()
    if not newest:
        return nothing
    # Its own last reading, before any frozen one is left out: a frozen end past midnight is still today.
    last = db.execute("SELECT MAX(recorded_at) FROM trip_positions WHERE trip_id = ?", (newest["id"],)).fetchone()[0]
    if last is None:
        return nothing
    day = _local_dt(last)
    if newest["ended_at"] is not None and (day is None or day.date() != today_local()):
        return nothing
    seg_ids = _segment_ids(db, newest["id"])
    points = _trip_points(db, seg_ids)
    # Points are only appended and the filter only ever changes the last run, so a changed line has
    # another count or another last point.
    return {"key": f"{seg_ids[0]}:{len(points)}:{points[-1]['recorded_at']}",
            "segments": _split_track_gaps(points), "live": newest["ended_at"] is None}


def get_frequent_places(min_visits: int = 2, top_n: int = 15) -> list[dict]:
    """Cluster trip start/end points into recurring places (Home, Work, …) by snapping
    coordinates to a ~110 m grid (3 decimals) and counting visits. Returns the busiest
    clusters with an averaged centre and a visit count — no reverse geocoding, so it
    stays offline and cheap."""
    db = _get()
    rows = db.execute(
        "SELECT start_lat, start_lon, end_lat, end_lon FROM trips "
        "WHERE vehicle_id = COALESCE(?, vehicle_id)",
        (_current_vehicle_id(),)
    ).fetchall()
    buckets: dict[tuple, dict] = {}
    for r in rows:
        for lat, lon in ((r["start_lat"], r["start_lon"]), (r["end_lat"], r["end_lon"])):
            if lat is None or lon is None:
                continue
            key = (round(lat, 3), round(lon, 3))
            b = buckets.setdefault(key, {"lat": 0.0, "lon": 0.0, "visits": 0})
            b["lat"] += lat
            b["lon"] += lon
            b["visits"] += 1
    places = [
        {"latitude": round(b["lat"] / b["visits"], 6),
         "longitude": round(b["lon"] / b["visits"], 6),
         "visits": b["visits"]}
        for b in buckets.values() if b["visits"] >= min_visits
    ]
    places.sort(key=lambda p: p["visits"], reverse=True)
    return places[:top_n]


# Mirrors poller/db.py's _WB_HOME_* constants/_learned_wallbox_location: location_type == "HOME"
# is only ever set by the user or by the (off-by-default) wallbox_auto_home setting, so on a
# typical install it's NULL on every home charge and can't be relied on to exclude them here.
# The wallbox's own learned position — median of the charges where it measured real energy,
# same signal v2.8.1 uses to gate wallbox-counter attribution — is true on a default install.
_WB_HOME_RADIUS_KM = 1.0
_WB_HOME_MIN_KWH = 2.0
_WB_HOME_MIN_SAMPLES = 2


def _learned_wallbox_location(vehicle_id):
    """Median lat/lon of charges where the wallbox measured > _WB_HOME_MIN_KWH (rules out standby
    creep). None until _WB_HOME_MIN_SAMPLES such charges exist — a fresh install has no signal yet."""
    db = _get()
    rows = db.execute(
        "SELECT latitude, longitude FROM charges "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "AND COALESCE(ac_energy_kwh, 0) > ?",
        (vehicle_id, _WB_HOME_MIN_KWH)).fetchall()
    if len(rows) < _WB_HOME_MIN_SAMPLES:
        return None
    lats = sorted(r["latitude"] for r in rows)
    lons = sorted(r["longitude"] for r in rows)
    return lats[len(lats) // 2], lons[len(lons) // 2]


def _is_home_charge(c: dict, home) -> bool:
    """True for a charge that belongs to the home-wallbox bubble, not the station map: an explicit
    HOME tag (works whenever it's set), or — the default-install case — a charge within
    _WB_HOME_RADIUS_KM of the learned wallbox location."""
    if c.get("location_type") == "HOME":
        return True
    if home is None:
        return False
    lat, lon = c.get("latitude"), c.get("longitude")
    if lat is None or lon is None:
        return False
    return _haversine_km(lat, lon, home[0], home[1]) <= _WB_HOME_RADIUS_KM


def get_charging_stations(min_sessions: int = 1, top_n: Optional[int] = 15, recent_n: int = 6) -> list[dict]:
    """Cluster completed charges into physical charging stations for the map's concentration
    bubbles — same ~110 m grid (3-decimal rounding) as get_frequent_places, so a station
    resolves to one bubble even though each session's own GPS fix jitters slightly. Each
    cluster carries its most-common resolved name (set by charger_locator's OSM/OCM sweep)
    and its most recent sessions (for the map popup). `key` is "lat,lon" rounded to the SAME
    3 decimals used to bucket, so /charges?station=<key> re-selects the identical cluster.
    top_n mirrors get_frequent_places (15) so a driver with many charge spots doesn't get a
    marker — and a JSON blob — per stop. min_sessions does NOT: a place visited once isn't a
    "frequent place", but a station used once IS the interesting datum here (the charger you
    stopped at on a trip), and dropping singletons would leave a driver who charged at six
    different chargers on one holiday looking at an empty map. top_n alone bounds the payload;
    ties on `sessions` keep get_charges' recency order, so the cap takes the newest one-offs.

    Note: the 3-decimal grid, inherited from get_frequent_places, can round two GPS fixes
    ~2 m apart into different buckets and split one physical station into two markers with
    split totals — a real (not just cosmetic) split here, since totals are billed amounts.
    Deferred: a true proximity merge is more work than this fix warrants.

    HOME charges are excluded — a home wallbox isn't a "colonnina" and, being by far the most
    visited spot for most drivers, would otherwise dominate the concentration map as one giant
    unnamed bubble (HOME charges never resolve a location_name — see _LOCATION_CANDIDATES_WHERE).
    Home charging already has its own bubble via get_frequent_places."""
    charges = get_charges(limit=1_000_000)
    home = _learned_wallbox_location(_current_vehicle_id())
    buckets: dict[tuple, dict] = {}
    for c in charges:
        lat, lon = c.get("latitude"), c.get("longitude")
        if not lat or not lon or _is_home_charge(c, home):
            continue
        key = (round(lat, 3), round(lon, 3))
        b = buckets.setdefault(key, {"lat": 0.0, "lon": 0.0, "n": 0, "kwh": 0.0,
                                      "cost": 0.0, "has_cost": False, "names": {}, "charges": []})
        b["lat"] += lat
        b["lon"] += lon
        b["n"] += 1
        b["kwh"] += _billed_kwh(c)
        if c.get("cost") is not None:
            b["cost"] += c["cost"]
            b["has_cost"] = True
        if c.get("location_name"):
            b["names"][c["location_name"]] = b["names"].get(c["location_name"], 0) + 1
        b["charges"].append(c)

    stations = []
    for (lat_r, lon_r), b in buckets.items():
        if b["n"] < min_sessions:
            continue
        b["charges"].sort(key=lambda c: c.get("started_at") or "", reverse=True)
        stations.append({
            "key": f"{lat_r:.3f},{lon_r:.3f}",
            "latitude": round(b["lat"] / b["n"], 6),
            "longitude": round(b["lon"] / b["n"], 6),
            "name": max(b["names"], key=b["names"].get) if b["names"] else None,
            "sessions": b["n"],
            "kwh": round(b["kwh"], 2),
            "cost": round(b["cost"], 2) if b["has_cost"] else None,
            "recent": [
                {"id": c["id"], "started_at": c["started_at"], "kwh": round(_billed_kwh(c), 2),
                 "cost": c.get("cost"), "charge_type": c.get("charge_type")}
                for c in b["charges"][:recent_n]
            ],
        })
    stations.sort(key=lambda s: s["sessions"], reverse=True)
    return stations if top_n is None else stations[:top_n]


def trip_local_start_hhmm(trip_id: int) -> Optional[str]:
    """A trip's start as HH:MM in the display time zone — for naming trips inside a message rather
    than calling them "the adjacent one" (beta #19). None when the trip or its start is missing."""
    row = _get().execute(
        "SELECT started_at FROM trips WHERE id = ? AND vehicle_id = COALESCE(?, vehicle_id)",
        (trip_id, _current_vehicle_id())).fetchone()
    if not row or not row["started_at"]:
        return None
    dt = _local_dt(row["started_at"])
    return dt.strftime("%H:%M") if dt else None


# EV source selection is read-only: historical GPS, SoC, getEC and estimates remain in the database
# unchanged. REEV energy is deliberately excluded — the generator recharges the pack mid-drive, so
# the cloud's `totalEnergy` is not that car's appetite. A range-extender's LITRES take the same cloud
# records by the same matcher, through `_cloud_fuel_index` into `_reev_trip_fuel`.
def _select_ev_energy(rows):
    from trip_energy import select_energy
    return select_energy(_get(), rows)


def _clear_cloud_pending(rows):
    for row in rows:
        if row.get("energy_source") == "cloud":
            row["ec_pending"] = False
    return rows


def _finish_ev_detail(row):
    if row is not None and row.get("energy_source") == "cloud":
        row["ec_pending"] = False
    return row


def _ev_energy_summary(summary):
    if is_reev_car():
        return summary
    # Through the strips' own totals, so the tile averages and sums by their rules.
    totals = trips_totals(get_trips(limit=1000000))
    summary["avg_eff"], summary["kwh_used"] = totals["avg_eff"], totals["kwh_used"]
    return summary


# Private charging places: settings per car; assignment and tariff snapshots per session.
def charging_places_context():
    db = _get()
    vehicle_id = _current_vehicle_id()
    places = [dict(r) for r in db.execute(
        'SELECT * FROM charging_places WHERE vehicle_id=? ORDER BY name,id', (vehicle_id,))]
    totals = [dict(r) for r in db.execute(
        'SELECT charging_place_name AS name, COUNT(*) AS sessions, SUM(cost) AS cost, '
        'SUM(CASE WHEN cost IS NULL AND NOT EXISTS ('
        'SELECT 1 FROM charges parent WHERE parent.id=charges.merged_into_id '
        'AND parent.cost IS NOT NULL AND (parent.cost_manual=1 OR parent.gross_kwh>0)'
        ') THEN 1 ELSE 0 END) AS unpriced '
        'FROM charges WHERE vehicle_id=? AND ended_at IS NOT NULL AND charging_place_id IS NOT NULL '
        'GROUP BY charging_place_id,charging_place_name ORDER BY name', (vehicle_id,))]
    return {'charging_places': places, 'charging_place_totals': totals, 'charging_place_vehicle_id': vehicle_id}


def save_charging_place(form):
    import charging_places
    vehicle_id = _current_vehicle_id()
    if vehicle_id is None or str(form.get('vehicle_id')) != str(vehicle_id):
        raise ValueError('place_invalid')
    values = charging_places.validate(*(form.get(k) for k in
                                         ('name','latitude','longitude','radius_m','rate','charge_type')))
    enabled = 1 if form.get('enabled') == 'on' else 0
    try:
        place_id = int(form.get('id') or 0)
    except (TypeError, ValueError):
        raise ValueError('place_invalid') from None
    with _conn_rw() as db:
        if place_id:
            cur = db.execute('UPDATE charging_places SET name=?,latitude=?,longitude=?,radius_m=?,rate=?,'
                             'charge_type=?,enabled=? WHERE id=? AND vehicle_id=?',
                             (*values, enabled, place_id, vehicle_id))
            if cur.rowcount != 1:
                raise ValueError('place_invalid')
        else:
            db.execute('INSERT INTO charging_places (name,latitude,longitude,radius_m,rate,charge_type,enabled,'
                       'vehicle_id) VALUES (?,?,?,?,?,?,?,?)', (*values, enabled, vehicle_id))


def assign_charging_place(charge_id, place_id):
    """Assign (or clear) a place on a charge — and, when it is part of a merged group, on every
    OTHER piece of that group too, the same way a type re-tag already cascades to them
    (_update_charge_type's own `_segment` loop). A merged charge is drawn as ONE row; snapshotting
    the place onto the clicked piece alone would leave the other pieces pointing at no place (or a
    stale one), which the totals in charging_places_context group by — a merged group used to be
    refused outright for exactly this reason ('unmerge first'), but cascading it is no different
    from what type changes already do safely."""
    import charging_places
    with _conn_rw() as db:
        row = db.execute('SELECT * FROM charges WHERE id=? AND vehicle_id=?',
                         (charge_id, _current_vehicle_id())).fetchone()
        if not row or not row['ended_at']:
            raise ValueError('place_closed_only')
        row = dict(row)
        group_ids = [charge_id, *_merged_piece_ids(db, charge_id)]
        if place_id:
            place = db.execute('SELECT * FROM charging_places WHERE id=? AND vehicle_id=?',
                               (place_id, row['vehicle_id'])).fetchone()
            if not place:
                raise ValueError('place_invalid')
            for gid in group_ids:
                charging_places.snapshot(db, gid, place, 'manual')
            return _update_charge_type(db, charge_id, place['charge_type'],
                                       _free=1 if row['location_type'] == 'FREE' else None)
        db.executemany('UPDATE charges SET charging_place_id=NULL, charging_place_name=NULL, '
                       'charging_place_rate=NULL, charging_place_source=NULL WHERE id=?',
                       [(gid,) for gid in group_ids])
        # A charge with no type yet has no cost to work out again: the row as it is now.
        return (_update_charge_type(db, charge_id, row['location_type'])
                or dict(db.execute('SELECT * FROM charges WHERE id=?', (charge_id,)).fetchone()))


# ── Events: what the car did, moment by moment ────────────────────────────────

# The groups the Events page's pills switch, and the kinds each covers. The signal kinds are the
# ones poller/events.py derives from `positions` (its RULES); `trip`, `charge` and `command` are read
# from their own tables and only shown beside them, never copied.
EVENT_GROUPS = {
    "security": ("unlocked",),
    "doors": ("door_driver", "door_passenger", "door_rear_left", "door_rear_right", "trunk"),
    "windows": ("window_fl", "window_rl", "sunshade_level"),
    "charging": ("cable", "v2l", "charge"),
    "climate": ("climate", "defrost", "rapid_heat", "rapid_cool"),
    "driving": ("ready", "trip"),
    "commands": ("command",),
}
EVENT_KINDS = tuple(k for kinds in EVENT_GROUPS.values() for k in kinds)
EVENT_SIGNAL_KINDS = tuple(k for k in EVENT_KINDS if k not in ("trip", "charge", "command"))
EVENT_LEVEL_KINDS = ("sunshade_level",)        # poller/events.py's LEVELS: a level reached, not a span
EVENT_GROUP_OF = {k: g for g, kinds in EVENT_GROUPS.items() for k in kinds}
EVENT_GROUP_ICONS = {"security": "🔒", "doors": "🚪", "windows": "🪟", "charging": "🔌",
                     "climate": "🌡️", "driving": "🚗", "commands": "📲"}
EVENT_GROUP_COLORS = {"security": "#f59e0b", "doors": "#a78bfa", "windows": "#38bdf8",
                      "charging": "#22c55e", "climate": "#f97316", "driving": "#14b8a6",
                      "commands": "#94a3b8"}
EVENT_ICONS = {
    "unlocked": "🔓", "door_driver": "🚪", "door_passenger": "🚪", "door_rear_left": "🚪",
    "door_rear_right": "🚪", "trunk": "📦", "window_fl": "🪟", "window_rl": "🪟",
    "sunshade_level": "☀️", "cable": "🔌", "v2l": "💡", "charge": "⚡", "climate": "🌡️", "defrost": "🧊", "rapid_heat": "🔥",
    "rapid_cool": "❄️", "ready": "🟢", "trip": "🗺", "command": "📲",
}
# How far back the Events list reaches, counted back from today: days as days, months to the same
# day of an earlier month. `all` has no lower bound.
EVENT_RANGES = ("3d", "7d", "30d", "3m", "6m", "12m", "all")
EVENTS_DEFAULT_RANGE = "3d"
EVENTS_PART_ROWS = 1000            # rows sent at once; the next part loads as the list's end comes into view
EVENT_COMMAND_ALIASES = {"_send_ac_on": "ac_settings"}     # the fan and recirculation go through one helper
EVENTS_CABLE_WAIT_MIN = 5          # a first charge later than this after the plug-in waited for something


@dataclass
class EventFilter:
    """What the Events page was asked for. `submitted` tells an empty `groups` apart from no filter
    at all: an unchecked checkbox sends nothing, so without the marker unchecking every pill would
    look like opening the page, and show everything."""
    q: str = ""
    groups: tuple = ()
    kinds: tuple = ()
    date_from: date | None = None
    date_to: date | None = None
    submitted: bool = False
    range: str = EVENTS_DEFAULT_RANGE

    @classmethod
    def from_query(cls, q: str = "", group=(), kind=(), date_from: str = "", date_to: str = "",
                   f: str = "", range: str = "") -> "EventFilter":
        def _day(s):
            try:
                d = date.fromisoformat(s) if s else None
            except ValueError:
                return None
            return d if d is None or date(1, 1, 2) <= d <= date(9999, 12, 30) else None   # a day ± its zone stays a datetime
        return cls(q=(q or "").strip(), groups=tuple(g for g in group if g in EVENT_GROUPS),
                   kinds=tuple(k for k in kind if k in EVENT_KINDS),
                   date_from=_day(date_from), date_to=_day(date_to), submitted=bool(f),
                   range=range if range in EVENT_RANGES else EVENTS_DEFAULT_RANGE)

    def shown_groups(self) -> tuple:
        return self.groups if (self.groups or self.submitted) else tuple(EVENT_GROUPS)

    def selected_kinds(self) -> set:
        kinds = {k for g in self.shown_groups() for k in EVENT_GROUPS[g]}
        return kinds & set(self.kinds) if self.kinds else kinds

    @property
    def custom(self) -> bool:
        """Dates typed in win over the range buttons; an empty date field is no bound."""
        return bool(self.date_from or self.date_to)

    def days(self, zone) -> tuple:
        """The first and last LOCAL day shown; a first day of None has no lower bound."""
        today = datetime.now(zone).date()
        if self.custom:
            last = self.date_to or today
            return self.date_from, max(self.date_from, last) if self.date_from else last
        if self.range == "all":
            return None, today
        n, unit = int(self.range[:-1]), self.range[-1]
        return (today - timedelta(days=n - 1) if unit == "d" else _months_back(today, n)), today


def _months_back(day: date, n: int) -> date:
    """The same day of the month `n` months earlier, the month's last day where it is shorter."""
    import calendar
    y, m = divmod(day.year * 12 + day.month - 1 - n, 12)
    m += 1
    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def _utc(s) -> datetime | None:
    """A stored timestamp as an aware UTC datetime — the poller's UTC ISO, or a localised ISO with
    its offset — so rows from different readers sort by the clock and not by their text."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace(" ", "T").rstrip("Z"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _event_row(source, item_id, kind, on, at, lat=None, lon=None, start=None, open=False, t=None,
               **more) -> dict:
    """One row of the Events page: something began (`on`; `open` while it lasts), ended (`on`
    False, with its `start` when that is known) or just happened (`on` None, a command). `t` is
    when it happened, the car's clock where the row has one; `at` is when Mate wrote it down, the
    clock of the trips and charges it is matched against."""
    return {"source": source, "id": item_id, "kind": kind, "on": on, "at": at, "t": at if t is None else t,
            "lat": lat, "lon": lon, "start": start, "end": None, "open": open, **more}


_EVENT_COLUMNS = ("id, vehicle_id, kind, at, frame_ts, state, latitude, longitude, soc, odometer_km, inside_temp,"
                  " climate_target_temp, outside_temp")
_EVENT_MARGIN = timedelta(days=1)      # how far a row's car clock is looked for from when Mate wrote it


def _event_rows(db, vehicle_id, kinds, start: datetime | None, end: datetime) -> list:
    """The `events` rows of these kinds that a view of [start, end) needs, in the order they were written
    (by id), without reading a kind's whole history. Per car and kind: from the first to the last written
    (a stepped host clock puts a row out of time order) among the rows of _EVENT_MARGIN before `start` to
    _EVENT_MARGIN after `end` and the last one before them, which says what held as the period began; with
    the row written before those and the end written after them, their pairs. With no `start`, the whole
    history."""
    if start is None:
        return [r for r in db.execute(f"SELECT {_EVENT_COLUMNS} FROM events WHERE vehicle_id = COALESCE(?, vehicle_id) "
                                      "ORDER BY id", (vehicle_id,)) if r["kind"] in kinds]
    cars = [vehicle_id] if vehicle_id is not None else [r[0] for r in db.execute("SELECT id FROM vehicles")]
    lo, hi = (start - _EVENT_MARGIN).astimezone(timezone.utc).isoformat(), (end + _EVENT_MARGIN).astimezone(timezone.utc).isoformat()
    of = f"SELECT {_EVENT_COLUMNS} FROM events WHERE vehicle_id = ? AND kind = ? AND "
    out = []
    for key in ((car, kind) for car in cars for kind in kinds):
        ids = [i for i in db.execute(
            "SELECT MIN(id), MAX(id), (SELECT id FROM events WHERE vehicle_id = ?1 AND kind = ?2 AND at < ?3 "
            "ORDER BY at DESC LIMIT 1) FROM events WHERE vehicle_id = ?1 AND kind = ?2 AND at >= ?3 AND at <= ?4",
            (*key, lo, hi)).fetchone() if i is not None]
        if not ids:
            continue
        first, last = min(ids), max(ids)
        out += db.execute(of + "id < ? ORDER BY id DESC LIMIT 1", (*key, first)).fetchall()
        out += db.execute(of + "id BETWEEN ? AND ? ORDER BY id", (*key, first, last)).fetchall()
        out += [r for r in db.execute(of + "id > ? ORDER BY id LIMIT 1", (*key, last)) if not r["state"]]
    return sorted(out, key=lambda r: r["id"])


def _signal_moments(db, vehicle_id, kinds: set, start: datetime | None, end: datetime) -> list[dict]:
    """The transitions of the selected signal kinds in [start, end) by the car's clock, each end
    with its start and each start with its end: the neighbouring row of its car and kind IN ID
    ORDER, the order they were written (_event_rows) — a stepped host clock can put
    the end before the start in time, and they are still a pair. The poller writes a kind's rows
    alternating 1, 0, 1…, so a start left without an end is the state the car is in. A level kind
    is a moment on its own, with the level it reached and no pair."""
    lo, hi = (start.timestamp() * 1000 if start else float("-inf")), end.timestamp() * 1000

    def moment(r, ms, start=None):
        return _event_row("signal", r["id"], r["kind"], r["state"] == 1, _utc(r["at"]), r["latitude"], r["longitude"],
                          start=start, t=datetime.fromtimestamp(ms / 1000, timezone.utc), soc=r["soc"],
                          odometer_km=r["odometer_km"], inside_temp=r["inside_temp"],
                          target_temp=r["climate_target_temp"], outside_temp=r["outside_temp"])
    began: dict = {}                     # (car, kind) → (its open start's row, its time, its row on the list or None)
    out = []
    for r in _event_rows(db, vehicle_id, kinds, start, end):
        ms = r["frame_ts"] or _utc(r["at"]).timestamp() * 1000
        key, shown = (r["vehicle_id"], r["kind"]), lo <= ms < hi
        if r["kind"] in EVENT_LEVEL_KINDS:
            if shown:
                out.append({**moment(r, ms), "on": None, "level": r["state"]})
            continue
        if r["state"] == 1:
            began[key] = (r, ms, moment(r, ms) if shown else None)
            if shown:
                out.append(began[key][2])
            continue
        opened = began.pop(key, None)
        if shown or (opened and opened[2]):
            m = moment(r, ms, opened and (opened[2] or moment(opened[0], opened[1])))
            if m["start"]:
                m["start"]["end"] = m
            if shown:
                out.append(m)
    for _, _, m in began.values():
        if m:
            m["open"] = True
    return out


def _session_moments(source, sessions, live) -> list[dict]:
    """A trip or a charge as two rows, its start and its end, and the one in progress (`live`) as
    its start alone. Each row carries the session as its page composes it (a merged group is one)."""
    def where(s, end):
        if source == "charge":
            return s.get("latitude"), s.get("longitude")
        return (s.get("end_lat"), s.get("end_lon")) if end else (s.get("start_lat"), s.get("start_lon"))
    out = []
    for s in sessions + live:
        at = _utc(s.get("started_at"))
        if at is None:
            continue
        start = _event_row(source, s["id"], source, True, at, *where(s, False), session=s, open=s in live)
        out.append(start)
        if s not in live:
            start["end"] = _event_row(source, s["id"], source, False, _utc(s["ended_at"]), *where(s, True),
                                      start=start, session=s)
            out.append(start["end"])
    return out


def _bounds(start: datetime | None, end: datetime) -> tuple[str | None, str]:
    """The window the three session readers below are given, as the ISO strings the tables hold.
    `start` is None for the whole history, and then only the upper bound applies."""
    return (start.isoformat() if start else None), end.isoformat()


def _trip_moments(db, vehicle_id, start, end) -> list[dict]:
    """The finished trips of the window as the Trips page composes them, plus the one in progress.

    ⚠️ The window is the one the page was asked for, applied HERE and not afterwards in Python.
    Composing a trip reads its group, its source and its fuel, so composing a whole history to keep
    three days of it made the page's cost follow the length of the history: measured in a container
    limited to a quarter of a core, 3 days 0.29 s, 30 days 0.60 s, `all` 1.88 s — the first two
    doing nearly the work of the third."""
    live = [dict(r) for r in db.execute(
        "SELECT * FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id) AND ended_at IS NULL "
        "AND merged_into_id IS NULL ORDER BY id", (vehicle_id,)).fetchall()]
    since, until = _bounds(start, end)
    trips = get_trips(limit=1_000_000, since=since, until=until)
    trip_places(trips + live)
    return _session_moments("trip", trips, live)


def _charge_moments(db, vehicle_id, start, end) -> list[dict]:
    """The finished charges of the window as the Charges page composes them, plus the one in
    progress. Bounded like the trips above, and for the same reason."""
    live = []
    if (c := open_charge()):
        row = db.execute("SELECT vehicle_id, latitude, longitude, charging_place_name, location_name, note"
                         " FROM charges WHERE id = ?", (c["id"],)).fetchone()
        live = [{**c, **dict(row)}]
    since, until = _bounds(start, end)
    charges = get_charges(limit=1_000_000, since=since, until=until)
    charge_places(charges + live)
    return _session_moments("charge", charges, live)


def _command_moments(db, start, end) -> list[dict]:
    """The commands sent from Mate's pages to the selected car in the window, when the log exists
    (the web creates it on the first command). A command is one moment, so the bound is its own
    time — this reader had no bound at all."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'command_log'").fetchone():
        return []
    since, until = _bounds(start, end)
    rows = db.execute(
        "SELECT id, ts, action, outcome, " + ("latency_ms" if any(
            c[1] == "latency_ms" for c in db.execute("PRAGMA table_info(command_log)")) else "NULL AS latency_ms")
        + " FROM command_log WHERE vin IS NOT NULL AND lower(vin) = lower(?)"
        " AND (? IS NULL OR ts >= ?) AND ts < ? ORDER BY id",
        (_selected_vin(), since, since, until)).fetchall()
    return [_event_row("command", r["id"], "command", None, _utc(r["ts"]), action=r["action"],
                    outcome=r["outcome"], latency_ms=r["latency_ms"]) for r in rows if _utc(r["ts"])]


def _add_context(moments: list[dict], db, vehicle_id) -> None:
    """What a signal row's own question needs beyond the row: how far a READY span drove and what it
    used, whether the climate ran parked or during a trip and what it did to the cabin, whether the
    cable charged and how long it waited first. From the two ends' readings and at most one read of
    `trips` and one of `charges`, whatever the view's filters, each walked once in time order."""
    climates, cables = [], []
    for m in moments:
        start, kind = m["start"], m["kind"]
        if m["source"] != "signal":
            continue
        if kind == "climate" and m["on"]:
            climates.append(m)
        if start is None:
            continue
        if kind == "ready":
            if None not in (start["odometer_km"], m["odometer_km"]) and m["odometer_km"] >= start["odometer_km"]:
                m["distance_km"] = m["odometer_km"] - start["odometer_km"]
            m["soc_from"], m["soc_to"] = start["soc"], m["soc"]
        elif kind == "climate":
            m["cabin_from"], m["cabin_to"] = start["inside_temp"], m["inside_temp"]
        elif kind == "cable":
            cables.append(m)
    if climates:
        # Every stored piece on its own: the pause inside a merged trip is time parked.
        now = datetime.now(timezone.utc)
        trips = sorted((_utc(r[0]), _utc(r[1]) or now) for r in db.execute(
            "SELECT started_at, ended_at FROM trips WHERE vehicle_id = COALESCE(?, vehicle_id)"
            " AND started_at IS NOT NULL", (vehicle_id,)))
        k = -1                                   # the last trip begun by the climate's start
        for m in sorted(climates, key=lambda m: m["at"]):
            while k + 1 < len(trips) and trips[k + 1][0] <= m["at"]:
                k += 1
            m["ctx"] = "during_trip" if k >= 0 and trips[k][1] >= m["at"] else "parked"
    if cables:
        # The stored rows, not the merged groups: an unmerged plug-in in two pieces is one cable.
        charges = sorted((_utc(r[0]), r[1] or 0) for r in db.execute(
            "SELECT started_at, energy_added_kwh FROM charges WHERE vehicle_id = COALESCE(?, vehicle_id)"
            " AND started_at IS NOT NULL", (vehicle_id,)))
        lo = 0
        for m in sorted(cables, key=lambda m: m["start"]["at"]):
            start = m["start"]
            while lo < len(charges) and charges[lo][0] < start["at"]:
                lo += 1
            hi = lo
            while hi < len(charges) and charges[hi][0] <= m["at"]:
                hi += 1
            inside = charges[lo:hi]
            if inside:
                m["energy_kwh"] = sum(kwh for _, kwh in inside)
                m["soc_from"], m["soc_to"] = start["soc"], m["soc"]
                # The wait ends when energy flows: a 0 kWh session is the charger still holding it.
                began = next((at for at, kwh in inside if kwh > 0), None)
                if began is not None and (began - start["at"]).total_seconds() / 60 > EVENTS_CABLE_WAIT_MIN:
                    m["waited_min"] = (began - start["at"]).total_seconds() / 60


def events_live(db, vehicle_id) -> dict:
    """Whether an open state may say "(in progress)": the detector has read the history through
    (`caught_up`, else `pct` of it so far, as the poller's state says) and the car's last frame is
    younger than three parked polls (`fresh`). A fresh ROW is not enough: while the car sleeps the
    cloud serves the same frame again and the poller stores it with a fresh time (#232)."""
    row = db.execute(
        "SELECT id, frame_ts, recorded_at FROM positions WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "ORDER BY id DESC LIMIT 1", (vehicle_id,)).fetchone()
    if not row:
        return {"caught_up": True, "fresh": False, "last_frame": None, "pct": 100}
    stored = db.execute("SELECT value FROM settings WHERE key = ?", (f"events_state_{vehicle_id}",)).fetchone()
    state = json.loads(stored[0]) if stored else {}
    age = _position_age_s(row["frame_ts"], row["recorded_at"])
    last_frame = (datetime.fromtimestamp(row["frame_ts"] / 1000, timezone.utc) if row["frame_ts"]
                  else _utc(row["recorded_at"]))
    return {"caught_up": bool(state.get("caught_up")), "pct": int(state.get("pct", 0)),
            "fresh": age is not None and age < 3 * poll_seconds(driving=False),
            "last_frame": last_frame}


def _anchor(m) -> str:
    return f"ev-{m['source']}-{m['id']}" + ("" if m["source"] in ("signal", "command") else "-on" if m["on"] else "-off")


def _nearest_place(places, lat, lon) -> dict | None:
    """The charging place whose radius holds the point, the nearest of several."""
    import charging_places
    best = None
    for p in places:
        d = charging_places.distance_m(lat, lon, p["latitude"], p["longitude"])
        if d <= p["radius_m"] and (best is None or d < best[0]):
            best = (d, p)
    return best[1] if best else None


# What a row may print beside its label; absent from a row, None.
_EVENT_FIGURES = ("extra", "distance_km", "energy_kwh", "duration_min", "soc_from", "soc_to", "cost",
                  "waited_min", "ctx", "target_temp", "outside_temp", "cabin_from", "cabin_to",
                  "from_anchor", "from_hms", "from_day", "place_key", "place_at", "point", "words",
                  "place_osm")


def _present_event(m: dict, zone, live: dict, t, places, lang) -> None:
    """The row as the page prints it: label, times, the place, and for an end the time it began. A
    state still open says so only when the detector is up to date and the car's frame is fresh;
    with the frame stale it names the frame's time, and while the history is still being read it
    says nothing, because its end may not be read yet."""
    for field in _EVENT_FIGURES:
        m.setdefault(field, None)
    local, wrote = m["t"].astimezone(zone), m["at"].astimezone(zone)
    m["day"], m["hms"], m["hour"] = local.date(), local.strftime("%H:%M:%S"), local.strftime("%H:00")
    # The day heading names the day; Mate's clock names its own only where it wrote on another.
    mate = wrote.strftime("%H:%M:%S") if wrote.date() == local.date() else \
        f"{i18n.fmt_day_month_year(lang, wrote.date())} {wrote.strftime('%H:%M:%S')}"
    m["time_title"] = t("events_time_mate").format(time=mate)
    if m["source"] == "signal":
        m["time_title"] = f"{t('events_time_car').format(time=m['hms'])} · {m['time_title']}"
    m["anchor"], m["icon"] = _anchor(m), EVENT_ICONS[m["kind"]]
    m["color"] = EVENT_GROUP_COLORS[EVENT_GROUP_OF[m["kind"]]]
    edge = "on" if m["on"] else "off"
    if m["kind"] in EVENT_LEVEL_KINDS:
        m["label"] = (t(f"events_{m['kind']}_level").format(pct=m["level"]) if m["level"]
                      else t(f"events_{m['kind']}_off"))
    elif m["source"] == "signal":
        m["label"] = t(f"events_{m['kind']}_{edge}")
    elif m["source"] in ("trip", "charge"):
        m["label"] = t(f"events_{m['source']}_{'started' if m['on'] else 'ended'}")
    else:
        m["label"] = t("events_kind_command")
        outcome = command_outcome_text(m["outcome"], m.get("latency_ms"), t)
        # The logged action is the name of the function that sent it, never shown as it is.
        action = t(f"events_cmd_{EVENT_COMMAND_ALIASES.get(m['action'], m['action'])}")
        m["extra"] = outcome if action.startswith("events_cmd_") else f"{action} · {outcome}"
    s = m.get("session") or {}
    m["words"] = s.get("search_text", s.get("note"))      # searched, not printed: see trip_places
    m["has_fix"] = has_gps_fix(m["lat"], m["lon"])
    if m["source"] == "charge":                    # as its card names it, without the "(charging place)" mark
        m["place"], m["place_osm"] = s.get("place"), s.get("place_osm")
    elif m["source"] == "trip":                    # its own end's name: a charging place, else the address
        end = "start" if m["on"] else "end"
        m["place"], m["place_osm"] = s.get(f"{end}_place"), s.get(f"{end}_place_osm")
    else:
        m["place"] = None
    if m["has_fix"]:
        # Inside a charging place the place is the point (names repeat, so by id); elsewhere a ~110 m grid.
        near = _nearest_place(places, m["lat"], m["lon"])
        m["place_key"] = f"place:{near['id']}" if near else f"{round(m['lat'], 3):.3f},{round(m['lon'], 3):.3f}"
        m["place_at"] = (near["latitude"], near["longitude"]) if near else None
        m["place"] = m["place"] or (near and near["name"])
    m["still_open"] = m["open"] and live["caught_up"] and live["fresh"]
    m["last_frame_hhmm"] = (live["last_frame"].astimezone(zone).strftime("%H:%M")
                            if m["open"] and live["caught_up"] and not live["fresh"] and live["last_frame"] else None)
    start = m["start"]
    if start is not None and m["t"] >= start["t"]:
        m["duration_min"] = (m["t"] - start["t"]).total_seconds() / 60
    if m["on"] is False and m["source"] in ("trip", "charge"):          # the figures of its page
        m["soc_from"], m["soc_to"] = s.get("start_soc"), s.get("end_soc")
        if m["source"] == "trip":
            # Driving time, as Trips shows it: the pause inside a merged trip is not part of it.
            m["distance_km"], m["duration_min"] = s.get("distance_km"), s.get("duration_min")
        else:
            m["energy_kwh"], m["cost"] = s.get("energy_added_kwh"), s.get("cost")
    if start is not None:
        s_local = start["t"].astimezone(zone)
        m["from_anchor"], m["from_hms"] = _anchor(start), s_local.strftime("%H:%M:%S")
        m["from_day"] = (None if s_local.date() == local.date()
                         else i18n.fmt_day_month_year(lang, s_local.date()))


def _event_lines(items: list[dict], lo: datetime | None, hi: datetime, weekdays, lang) -> tuple[list, int, list]:
    """The list as the page draws it, top to bottom: a heading per local day, a separator per hour
    and the rows, each line with its cells of the tracks that join an end to its start, as in a
    graph of git history. A pair spans the rows between its two ends whichever is higher (a stepped
    clock can put the start above its end); a partner outside the days shown runs the track off
    that edge of the list, faded, and a state still on runs it to the top. A partner the word
    filter hid gets no track. Each pair takes the lowest track free over its rows, track 0 next to
    the dots; returns the lines, the number of tracks, and each track's straight runs as
    (first line, end line, track, cell class)."""
    n = len(items)
    row_of = {m["anchor"]: i for i, m in enumerate(items)}

    def beyond(m):                       # where a partner off the list lies: an edge, or None if filtered out
        if (lo is None or m["t"] >= lo) and m["t"] < hi:
            return None
        return n if m["t"] < hi else -1
    pairs = []                           # (top row, bottom row, group, faded); -1 and n are the list's edges
    for i, m in enumerate(items):
        g = EVENT_GROUP_OF[m["kind"]]
        partner = m["start"] if m["start"] is not None else m["end"] if m["on"] else None
        if partner is not None:
            j = row_of.get(_anchor(partner))
            if j is None:
                edge = beyond(partner)
                if edge is not None:
                    pairs.append((min(i, edge), max(i, edge), g, True))
            elif m["start"] is not None:                  # a pair on the list is drawn once, from its end
                pairs.append((min(i, j), max(i, j), g, False))
        elif m["open"]:
            pairs.append((-1, i, g, False))
    pairs.sort()
    ends: list = []                      # per track, the bottom row of its last pair
    placed = []
    for top, bottom, g, faded in pairs:
        lane = next((k for k, e in enumerate(ends) if e < top), len(ends))
        ends[lane:lane + 1] = [bottom]
        placed.append((top, bottom, g, faded, lane))

    lines, line_of, day, hour = [], [], None, None
    for m in items:
        if m["day"] != day:
            day, hour = m["day"], None
            lines.append({"kind": "day", "label": f"{weekdays[day.weekday()]} {i18n.fmt_day_month_year(lang, day)}"})
        if m["hour"] != hour:
            hour = m["hour"]
            lines.append({"kind": "hour", "label": hour})
        line_of.append(len(lines))
        lines.append({"kind": "row", "e": m, "joined": False, "frame": ""})
        # Signal rows of one car time, written down together, are one frame from the car: its changes, in no order.
        above = lines[-2]
        if (above["kind"] == "row" and m["source"] == above["e"]["source"] == "signal"
                and (m["t"], m["at"]) == (above["e"]["t"], above["e"]["at"])):
            above["frame"] = above["frame"] or "first"
            if above["frame"] == "last":
                above["frame"] = "mid"
            lines[-1]["frame"] = "last"
    cells = [[[] for _ in ends] for _ in lines]
    runs = []
    for top, bottom, g, faded, lane in placed:
        first = line_of[top] + 1 if top >= 0 else 0
        last = line_of[bottom] if bottom < n else len(lines)
        runs.append((first, last, lane, f"{'w' if faded else 'v'}-{g}"))
        for k in range(first, last):
            cells[k][lane].append(runs[-1][3])
        for row, corner in ((top, "n"), (bottom, "u")):
            if 0 <= row < n:
                k = line_of[row]
                cells[k][lane].append(f"{corner}-{g}")
                for inner in range(lane):
                    cells[k][inner].append(f"h-{g}")
                lines[k]["joined"] = True
    for line, row in zip(lines, cells):
        line["cells"] = [" ".join(c) for c in reversed(row)]          # outermost track first, left to right
    return lines, len(ends), runs


def _event_part(lines: list, lanes: int, runs: list, part: int) -> tuple[list, list | None]:
    """The lines of one part of the list, EVENTS_PART_ROWS rows with the headings before them, and
    for a part that is followed by another, the track cells running on into it: the line that
    loads the next part carries them, so the tracks have no gap while it loads."""
    starts, rows = [0], 0
    for k, line in enumerate(lines):
        if line["kind"] == "row":
            rows += 1
            if rows % EVENTS_PART_ROWS == 0 and k + 1 < len(lines):
                starts.append(k + 1)
    if part >= len(starts):
        return [], None
    if part + 1 == len(starts):
        return lines[starts[part]:], None
    cut, on = starts[part + 1], [""] * lanes
    for first, last, lane, cls in runs:
        if first <= cut <= last:
            on[lane] = cls
    return lines[starts[part]:cut], on[::-1]


# The last composition of the Events page, so a reader scrolling the parts of one list does not pay
# for it again at every part. Composing is the page's whole cost — four sources read, matched into
# pairs, given their context and laid out into tracks — and `_event_part` only slices the result.
# Measured in a container limited to a quarter of a core, on a database of 634 trips and 4,516
# events: the `all` range composes in 0.61 s, and asking for its second part cost another 0.70 s.
#
# ⚠️ It must not change what the page SAYS. The parts of one list share a `version`, and a part
# asked for with another version comes back as the first part, the list having changed meanwhile —
# that guard is what keeps the parts consistent with each other, and a cache keyed on the version
# the client sends would quietly retire it. So validity is not the version but `PRAGMA
# data_version`, which SQLite moves whenever ANOTHER connection commits — every poll, and every
# merge or note written by the web on its own write connection — read on a connection this module
# holds, because the value only means something to the connection that read it (see below).
# Unchanged means nothing has been
# written since, so the composition cannot have changed and the version it carries is still the one
# a fresh composition would produce. Changed means we compose again and the guard runs exactly as
# before. One entry: a reader scrolls one list.
_events_cache: dict = {}


_version_conn: list = [None, None]           # [path, connection]
_version_lock = threading.Lock()             # one connection, many request threads


def _data_version(_db=None) -> int:
    """How many times another connection has committed to this database, as SQLite counts it.

    ⚠️ Read on a connection of our OWN, held here, and never on the caller's. `PRAGMA data_version`
    is a per-connection counter: it moves when ANOTHER connection commits, and its absolute value
    means nothing outside the connection that read it. The web serves its requests from a thread
    pool with a read connection per thread, so comparing a value taken on one thread with a value
    taken on another compares two unrelated counters — which can match by accident, and did: two
    tests of the parts went green while the cache served a list a write had already changed.

    So one connection answers this question for the whole process, opened on first use and reopened
    when the path changes (the demo flag points it elsewhere). It only ever reads the pragma."""
    path = DB_PATH
    with _version_lock:                      # one connection is not a thread-safe cursor
        if _version_conn[0] != path or _version_conn[1] is None:
            if _version_conn[1] is not None:
                try:
                    _version_conn[1].close()
                except sqlite3.Error:
                    pass
            _version_conn[0], _version_conn[1] = path, _conn(path)
        return _version_conn[1].execute("PRAGMA data_version").fetchone()[0]


def _cache_key(flt: "EventFilter", lang: str, vehicle_id) -> tuple:
    return (vehicle_id, lang, flt.q, flt.groups, flt.kinds, flt.date_from, flt.date_to,
            flt.submitted, flt.range)


def _events_version(lines: list, points: list) -> str:
    """What a later part must match to join the parts on the page: the lines in order with their
    track cells, and the map's points. A row written meanwhile moves the cut, the tracks or the
    points' numbers; an address found meanwhile, a row's place."""
    crc = zlib.crc32(repr(points).encode())
    for line in lines:
        e = line["e"] if line["kind"] == "row" else None
        key = (e["anchor"], e.get("place"), e.get("place_osm")) if e else line["label"]
        crc = zlib.crc32(f"{key}|{line['cells']}|{line.get('joined')}\n".encode(), crc)
    return f"{crc:08x}"


def get_events_grouped(flt: EventFilter, t, lang: str, part: int = 0, asked: str | None = None) -> dict:
    """The Events page: every moment of the selected car in the days asked for (the last three by
    default), newest first, one heading per LOCAL day — a state beginning and the same state ending
    are two rows, the end saying how long it lasted. Four sources composed in Python — the signal
    transitions, the trips, the charges and the commands — each through its own reader and all on
    one UTC clock before sorting; the map's points are the places of the rows listed. The whole
    range is composed and its tracks laid out; `lines` is the `part` asked for, `more` the cells
    of the line that loads the next one, `version` what the parts of one list share: a part `asked`
    for with another version comes back as the first part, the list having changed meanwhile."""
    db = _get()
    vehicle_id = _current_vehicle_id()
    key, seen = _cache_key(flt, lang, vehicle_id), _data_version()
    held = _events_cache.get("one")
    if part and held is not None and held["key"] == key and held["seen"] == seen:
        return _event_answer(held, part, asked)        # the same list, still untouched: just slice it
    zone = _local_tz()
    first, last = flt.days(zone)
    start = datetime(first.year, first.month, first.day, tzinfo=zone).astimezone(timezone.utc) if first else None
    end = (datetime(last.year, last.month, last.day, tzinfo=zone) + timedelta(days=1)).astimezone(timezone.utc)
    kinds = flt.selected_kinds()
    items = []
    if kinds & set(EVENT_SIGNAL_KINDS):
        items += _signal_moments(db, vehicle_id, kinds, start, end)
    if "trip" in kinds:
        items += _trip_moments(db, vehicle_id, start, end)
    if "charge" in kinds:
        items += _charge_moments(db, vehicle_id, start, end)
    if "command" in kinds:
        items += _command_moments(db, start, end)
    items = [m for m in items if (start is None or start <= m["t"]) and m["t"] < end]
    _add_context(items, db, vehicle_id)
    live = events_live(db, vehicle_id)
    places = [dict(p) for p in db.execute(
        "SELECT id, name, latitude, longitude, radius_m FROM charging_places"
        " WHERE vehicle_id = COALESCE(?, vehicle_id) AND enabled = 1", (vehicle_id,))]
    for m in items:
        _present_event(m, zone, live, t, places, lang)
    q = flt.q.lower()
    if q:
        items = [m for m in items if any(q in (m.get(f) or "").lower() for f in ("label", "place", "extra", "words"))]
    items.sort(key=lambda m: (m["t"], m["id"]), reverse=True)        # one second: the later write first
    listed = {m["anchor"] for m in items}
    by_day: dict = {}
    points: dict = {}
    for m in items:
        m["from_listed"] = m.get("from_anchor") in listed
        by_day.setdefault(m["day"], []).append(m)
        if m["has_fix"]:
            # The first row of a point is its newest, where a click on the point scrolls the list.
            p = points.setdefault(m["place_key"], {"key": m["place_key"], "row": m["anchor"], "at": m["place_at"],
                                                   "lat": 0.0, "lon": 0.0, "n": 0, "i": len(points)})
            p["lat"] += m["lat"]
            p["lon"] += m["lon"]
            p["n"] += 1
            m["point"] = p["i"]
    for p in points.values():                                       # a charging place stands where it is set
        p["lat"], p["lon"] = p["at"] or (round(p["lat"] / p["n"], 6), round(p["lon"] / p["n"], 6))
    weekdays = i18n.weekday_abbrs(lang)
    days = [{"date": d, "label": f"{weekdays[d.weekday()]} {i18n.fmt_day_month_year(lang, d)}",
             "items": by_day[d]} for d in sorted(by_day, reverse=True)]
    points = [{"key": p["key"], "row": p["row"], "lat": p["lat"], "lon": p["lon"]} for p in points.values()]
    lines, lanes, runs = _event_lines(items, start, end, weekdays, lang)
    composed = {"key": key, "seen": seen, "days": days, "lines": lines, "lanes": lanes, "runs": runs,
                "version": _events_version(lines, points), "count": len(items), "live": live,
                "first": first, "last": last, "points": points,
                "address_credit": any(m["place_osm"] for m in items)}
    _events_cache["one"] = composed
    return _event_answer(composed, part, asked)


def _event_answer(composed: dict, part: int, asked: str | None) -> dict:
    """One part of a composed list. The version guard lives here, so it reads the same whether the
    composition was just made or came back from the cache."""
    version = composed["version"]
    if part and asked is not None and version != asked:
        part = 0
    lines, more = _event_part(composed["lines"], composed["lanes"], composed["runs"], part)
    return {"days": composed["days"], "lines": lines, "more": more, "part": part, "version": version,
            "lanes": composed["lanes"], "count": composed["count"], "live": composed["live"],
            "first": composed["first"], "last": composed["last"], "points": composed["points"],
            "address_credit": composed["address_credit"]}