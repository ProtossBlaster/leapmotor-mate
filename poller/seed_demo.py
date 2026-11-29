#!/usr/bin/env python3
"""Seed a self-contained DEMO database for Mate (MATE_DEMO mode).

Generates ~30 days of realistic, internally-consistent usage for a fictional
Leapmotor B10 owner based near Bologna: weekday commutes, cheap overnight home
AC charging on a TOU off-peak band, and one "weekend al mare" to Rimini with an
expensive DC HPC charge — so every page (Overview, Trips, Charges, Costs/WAC,
Statistics, Monthly report, Battery SoH, Vampire drain, Wallbox) is populated.

No real account, car or cloud. Dates are anchored to "now" at seed time, so the
demo always shows the last ~30 days. Re-run regenerates from scratch. The last week is
written the way a real car's polling writes it (see _dense_week), so a chart of any reading
has something to draw.

Run:  DB_PATH=/data/demo.db python /app/poller/seed_demo.py
"""
import json
import math
import os
import random
import shutil
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geohash  # noqa: E402
from db import Database, haversine_km  # noqa: E402

DB_PATH = os.environ.get("DB_PATH", "/data/demo.db")
CAP = 65.0                      # usable kWh (B10 Pro Max)
random.seed(7)                  # reproducible → stable screenshots

# ── Neutral geography (NOT the maintainer's home) ────────────────────────────
HOME = (44.4949, 11.3426)       # Bologna
WORK = (44.5632, 11.2280)       # ~14 km NW
RIMINI = (44.0594, 12.5683)     # "weekend al mare"
HPC = (44.1390, 12.2430)        # A14 service area (return-leg fast charge)

COMMUTE_WP = [HOME, (44.5180, 11.3050), (44.5400, 11.2650), WORK]
SEA_WP = [HOME, (44.4200, 11.5500), (44.3300, 11.8200), (44.2200, 12.0500),
          HPC, (44.1050, 12.3900), RIMINI]

EFF_CITY = 16.5                 # kWh/100km
EFF_HWY = 18.5

DENSE_DAYS = 7                  # the last week: a row per poll, the car's own clock, temperatures, tyres
PARKED_POLL_S, DRIVING_POLL_S = 30, 10
AWAKE_S = 30 * 60               # after anything happens the car keeps sending fresh frames this long
WAKE_S = 90                     # then it sleeps, waking now and then for a frame or two
UTC_OFFSET_H = 1                # Bologna in winter, for the shape of the outside temperature's day
TYRE_COLD_BAR = {"fl": 2.47, "fr": 2.45, "rl": 2.51, "rr": 2.49}   # at 7 °C


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def charge_minutes(dsoc, kw, dc=False):
    """How long adding `dsoc` points of charge takes at `kw`."""
    dc_energy = dsoc / 100.0 * CAP / 0.985               # ∫V·I delivered (SoH ~98.5%)
    return (dc_energy / kw) * 60.0 * (1.25 if dc else 1.0)  # DC tapers a bit


def _seg_track(wps, n):
    """n points walked evenly along the polyline wps, with small lateral jitter."""
    segs = [(wps[i], wps[i + 1]) for i in range(len(wps) - 1)]
    seg_len = [haversine_km(a[0], a[1], b[0], b[1]) for a, b in segs]
    total = sum(seg_len) or 1.0
    out = []
    for k in range(n):
        d = total * k / max(1, n - 1)
        acc = 0.0
        for (a, b), L in zip(segs, seg_len):
            if acc + L >= d or (a, b) == segs[-1]:
                t = (d - acc) / L if L else 0.0
                lat = a[0] + (b[0] - a[0]) * t
                lon = a[1] + (b[1] - a[1]) * t
                if 0 < k < n - 1:
                    lat += random.uniform(-0.004, 0.004)
                    lon += random.uniform(-0.004, 0.004)
                out.append((lat, lon))
                break
            acc += L
    return out


BASE_COLS = ("latitude", "longitude", "speed_kmh", "odometer_km", "soc", "range_km", "gear", "charging",
             "is_locked", "climate_on", "plug_connected", "charge_voltage_v", "charge_current_a",
             "remaining_charge_min", "charge_completed", "windows_open", "windows_open_count", "trunk_open",
             "security_active", "battery_min_temp", "outside_temp", "inside_temp", "climate_target_temp")
DENSE_COLS = ("frame_ts", "ready", "tire_fl_bar", "tire_fr_bar", "tire_rl_bar", "tire_rr_bar",
              "tire_fl_alarm", "tire_fr_alarm", "tire_rl_alarm", "tire_rr_alarm")


def _insert(c, row, cols):
    c.execute(f"INSERT INTO positions (vehicle_id, recorded_at, {', '.join(cols)}) "
              f"VALUES (1, ?{', ?' * len(cols)})", (iso(row["dt"]), *(row.get(k) for k in cols)))


def _toward(v, target, dt_s, tau_s):
    """First-order lag: where `v` gets in `dt_s` seconds heading for `target`."""
    return target + (v - target) * math.exp(-dt_s / tau_s)


def _lerp(a, b, t0, t1, t):
    return a if t1 <= t0 else a + (b - a) * (t - t0).total_seconds() / (t1 - t0).total_seconds()


def _in_story_order(frames, since):
    """`frames`, in the order the story generated them, without those from `since` on recorded later than one
    generated after them: they overlap that later activity."""
    kept, earliest_after = [], None
    for f in reversed(frames):
        if f["dt"] < since or earliest_after is None or f["dt"] <= earliest_after:
            kept.append(f)
        earliest_after = f["dt"] if earliest_after is None else min(earliest_after, f["dt"])
    return kept[::-1]


def _dense_week(frames, before, drives, home_ac, lo, now, rnd):
    """The last week as a real car's polling writes it, from the story's sparse frames.

    A row every 30 s (10 s while driving). Between frames the car keeps the state of the last one, and
    moves along its trip's track. The car sends fresh frames while driving and charging and for
    AWAKE_S after anything else happens, then sleeps: the cloud repeats its last frame, and each row
    repeats it too, own clock and all, until a 3-hourly wake. Temperatures and tyre pressures follow
    the outside air's day, warming while driving and charging. One 25-minute stretch has no rows at
    all, as when Mate itself was not running. Returns the rows and the wallbox's power while charging at
    home.
    """
    # A park's 3-hourly sample running into the next morning's commute would put the car back at home in it.
    seq = [before] + sorted(_in_story_order(frames, lo), key=lambda f: f["dt"])
    end = seq[-1]["dt"]
    day_offset = {}

    def outside(t):
        day = t.date()
        if day not in day_offset:
            day_offset[day] = rnd.uniform(-1.5, 1.5)
        h = (t.hour + UTC_OFFSET_H + t.minute / 60) % 24
        return 7 + day_offset[day] + 4 * math.sin(2 * math.pi * (h - 9) / 24)

    batt = cabin = tyre = outside(lo)
    rows, last, model_t, prev_speed = [], None, lo, 0.0
    fi, di, gap_until, happened = 0, 0, None, before["dt"]   # happened: when the car last did anything
    t = lo
    while t <= end:
        while fi + 1 < len(seq) and seq[fi + 1]["dt"] <= t:
            fi += 1
            if seq[fi]["kind"] != "wake":
                happened = seq[fi]["dt"]
        f, nxt = seq[fi], seq[fi + 1] if fi + 1 < len(seq) else None
        if f["charging"] and nxt is not None and not nxt["charging"] and t > f["dt"]:
            f = nxt                                         # a charge is over at its last frame: the car as it settles
        while di < len(drives) and drives[di]["arr"] < t:
            di += 1
        trip = drives[di] if di < len(drives) and drives[di]["dep"] <= t else None
        near_trip = di < len(drives) and drives[di]["dep"] - timedelta(minutes=2) <= t
        ended = drives[di - 1] if di > 0 and not trip else None     # the trip before, once over
        just_arrived = ended is not None and (t - ended["arr"]).total_seconds() <= 120
        if trip:
            happened = t

        # The temperatures go on while the car sleeps; a row only shows them when its frame is fresh.
        dt_s, model_t, out = (t - model_t).total_seconds(), t, outside(t)
        dc = f["charging"] and abs((f["charge_voltage_v"] or 0) * (f["charge_current_a"] or 0)) > 30000
        if trip:
            batt, tyre = _toward(batt, out + 12, dt_s, 2400), _toward(tyre, out + 18, dt_s, 1200)
        elif f["charging"]:
            batt, tyre = _toward(batt, out + (24 if dc else 6), dt_s, 1500 if dc else 3600), _toward(tyre, out, dt_s, 3600)
        else:
            batt, tyre = _toward(batt, out, dt_s, 10800), _toward(tyre, out, dt_s, 3600)
        heating = bool(trip) or f["climate_on"]
        target = trip["climate_target_temp"] if trip else f["climate_target_temp"]
        cabin = _toward(cabin, target if heating else out, dt_s, 480 if heating else 5400)

        if gap_until is None and t >= now - timedelta(days=3) and 12 <= (t.hour + UTC_OFFSET_H) % 24 < 17 \
                and not trip and not near_trip and (nxt is None or nxt["dt"] > t + timedelta(minutes=40)) \
                and (t - happened).total_seconds() > AWAKE_S:
            gap_until = t + timedelta(minutes=25)
        if gap_until and t < gap_until:
            t += timedelta(seconds=PARKED_POLL_S)
            continue

        fresh = bool(trip) or f["charging"] or (t - happened).total_seconds() <= AWAKE_S \
            or (f["kind"] == "wake" and (t - f["dt"]).total_seconds() <= WAKE_S)
        if not fresh and last is not None:
            rows.append(dict(last, dt=t))
        else:
            r = {k: f.get(k) for k in BASE_COLS}
            if trip:
                pts = trip["pts"]
                k = max(i for i, p in enumerate(pts) if p[0] <= t)
                a, b = pts[k], pts[min(k + 1, len(pts) - 1)]
                speed = max(0.0, _lerp(a[3], b[3], a[0], b[0], t) + (rnd.gauss(0, 4) if 0 < k < len(pts) - 1 else 0))
                r.update(latitude=_lerp(a[1], b[1], a[0], b[0], t), longitude=_lerp(a[2], b[2], a[0], b[0], t),
                         speed_kmh=round(speed), soc=round(_lerp(a[4], b[4], a[0], b[0], t), 1),
                         odometer_km=round(_lerp(a[5], b[5], a[0], b[0], t)), gear="D", is_locked=0,
                         climate_target_temp=trip["climate_target_temp"])
                r["range_km"] = round(r["soc"] * 4.2)
                dt_s = (t - last["dt"]).total_seconds() if last else DRIVING_POLL_S
                acc = (speed - prev_speed) / 3.6 / max(dt_s, 1)
                kw = 0.35 + 0.115 * speed + 0.00055 * speed ** 2 + 1.9 * speed / 3.6 * acc
                kw = max(-45.0, kw * (0.65 if kw < 0 else 1.0))
                prev_speed = speed
            else:
                prev_speed = 0.0
                if f["gear"] == "D" and ended:      # the trip is over: parked where it ended, locked once left
                    p = ended["pts"][-1]
                    r.update(gear="P", speed_kmh=0, is_locked=int((t - ended["arr"]).total_seconds() > 150),
                             climate_on=0, latitude=p[1], longitude=p[2],
                             soc=round(p[4], 1), odometer_km=round(p[5]), range_km=round(p[4] * 4.2))
                kw = None
                if f["charging"] and nxt is not None and nxt["charging"]:
                    for col in ("soc", "charge_voltage_v", "charge_current_a", "remaining_charge_min"):
                        r[col] = _lerp(f[col], nxt[col], f["dt"], nxt["dt"], t)
                    r.update(soc=round(r["soc"], 1), charge_voltage_v=round(r["charge_voltage_v"], 1),
                             charge_current_a=round(r["charge_current_a"], 3),
                             remaining_charge_min=int(r["remaining_charge_min"]), range_km=round(r["soc"] * 4.2))
            if not f["charging"]:
                volts = 340 + 0.5 * r["soc"]
                amps = 0.0 if kw is None else kw * 1000 / volts
                r.update(charge_voltage_v=round(volts - 0.04 * amps, 1), charge_current_a=round(amps, 3))
            r.update(dt=t, outside_temp=round(out, 1), battery_min_temp=float(round(batt)),
                     inside_temp=round(cabin * 2) / 2,
                     frame_ts=int((t - timedelta(seconds=rnd.uniform(1.5, 6))).timestamp() * 1000),
                     ready=int(bool(trip) or near_trip or just_arrived))
            for w, cold in TYRE_COLD_BAR.items():
                r[f"tire_{w}_bar"] = round(cold * (273.15 + tyre) / (273.15 + 7), 2)
                r[f"tire_{w}_alarm"] = 0
            rows.append(r)
        last = rows[-1]
        step = DRIVING_POLL_S if trip or near_trip else PARKED_POLL_S + rnd.uniform(0, 1.5)
        t += timedelta(seconds=step)

    wallbox, ri = [], 0
    for start, stop, _loc, _dc in home_ac:
        t = start
        while t <= stop:
            while ri + 1 < len(rows) and rows[ri + 1]["dt"] <= t:
                ri += 1
            r = rows[ri]
            if r["charging"]:
                wallbox.append((iso(t), round(abs(r["charge_voltage_v"] * r["charge_current_a"]) / 1000 * 1.07, 2)))
            t += timedelta(seconds=31)
    return rows, wallbox


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    for ext in ("-wal", "-shm"):
        if os.path.exists(DB_PATH + ext):
            os.remove(DB_PATH + ext)
    db = Database(DB_PATH)
    c = db._conn

    c.execute("INSERT INTO vehicles (id, vin, car_type, year) VALUES (1, ?, 'B10', 2025)",
              ("LFZDEMO0MATE000DEMO",))
    c.execute("INSERT INTO charging_places (vehicle_id, name, latitude, longitude, radius_m, rate) "
              "VALUES (1, 'Casa', ?, ?, 100, 0.25)", HOME)

    bands = [{"start": "07:00", "end": "23:00",
              "prices": {"HOME": 0.35, "AC": 0.45, "FAST": 0.55, "HPC": 0.69},
              "days": []}]
    settings = {
        "setup_complete": "1",
        "demo_mode": "1",
        "language": "en",
        "unit_system": "metric",
        "leapmotor_user": "demo@leapmotor-mate.app",
        "battery_capacity_kwh": "65.0",
        "battery_capacity_nominal_kwh": "67.1",
        "cost_mode": "tou",
        "tou_method": "split",
        "tou_bands": json.dumps(bands),
        "price_home_kwh": "0.25",   # off-peak / off-band
        "price_ac_kwh": "0.45",
        "price_fast_kwh": "0.55",
        "price_hpc_kwh": "0.69",
        "currency": "€",
        "wallbox_auto_home": "1",
        "wallbox_enabled": "1",
    }
    for k, v in settings.items():
        c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, v))

    # Bundle the generic B10 model image so /api/car-picture serves it (no cloud in demo).
    _src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_car.png")
    _dst = os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "car_picture.png")
    if os.path.exists(_src):
        try:
            shutil.copyfile(_src, _dst)
        except OSError:
            pass

    # Bundle the layer package too → /api/car-picture composes the LIVE image (charge-cable
    # animation / doors / windows) in the demo, not just the static render. Falls back to the
    # static one above if the package isn't shipped.
    _psrc = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_car_pkg.zip")
    _pdst = os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "car_picture_pkg.zip")
    if os.path.exists(_psrc):
        try:
            shutil.copyfile(_psrc, _pdst)
        except OSError:
            pass

    # ── state ────────────────────────────────────────────────────────────────
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=30)).replace(hour=6, minute=30, second=0, microsecond=0)
    state = {"odo": 11840.0, "soc": 78.0, "t": start}

    frames = []       # every row, in the order the story generates them; written out at the end
    drives = []       # each trip's whole track, for the last week's rows while driving
    charges_at = []   # (start, end, location, dc)

    def pos(dt, lat, lon, kind="event", **kw):
        """A row; `kind` "wake" is a sleeping car's periodic sample, which keeps it awake only briefly."""
        d = {"speed_kmh": 0, "charging": 0, "is_locked": 1, "climate_on": 0,
             "gear": "P", "plug_connected": 0, "charge_voltage_v": None,
             "charge_current_a": None, "remaining_charge_min": None,
             "charge_completed": 0, "windows_open": 0, "windows_open_count": 0,
             "trunk_open": 0, "security_active": 1, "battery_min_temp": 17.0,
             "outside_temp": round(random.uniform(8, 24), 1),
             "inside_temp": round(random.uniform(16, 22), 1), "climate_target_temp": 21.0}
        d.update(kw)
        d.update(dt=dt, latitude=lat, longitude=lon, odometer_km=round(state["odo"], 0),
                 soc=round(state["soc"], 1), range_km=round(state["soc"] * 4.2, 0), kind=kind)
        frames.append(d)

    def precondition(dep, lat, lon):
        """The cabin heated from the app before leaving: two frames, so the Events page keeps it,
        the first still cold and the last warm, so its end says what it did."""
        for minutes, cabin in ((9, 14.0), (5, 17.5), (1, 20.5)):
            pos(dep - timedelta(minutes=minutes), lat, lon, climate_on=1, inside_temp=cabin)
        pos(dep, lat, lon, inside_temp=20.5)

    def plug_in(at, lat, lon):
        """The cable in at the wallbox hours before its schedule starts the charge."""
        for minutes in (0, 3):
            pos(at + timedelta(minutes=minutes), lat, lon, plug_connected=1)

    def unload(arr, lat, lon):
        """The tailgate open for a couple of minutes after arriving."""
        for minutes in (1, 2):
            pos(arr + timedelta(minutes=minutes), lat, lon, is_locked=0, trunk_open=1)
        pos(arr + timedelta(minutes=4), lat, lon)

    def drive(dep, wps, dist_km, eff, avg_kmh, climate=False):
        e = dist_km * eff / 100.0
        dsoc = e / CAP * 100.0
        dur = dist_km / avg_kmh * 60.0
        arr = dep + timedelta(minutes=dur)
        s0, o0 = state["soc"], state["odo"]
        s1, o1 = s0 - dsoc, o0 + dist_km
        n = max(8, int(dur / 4))
        track = _seg_track(wps, n)
        c.execute(
            "INSERT INTO trips (vehicle_id, started_at, ended_at, start_lat, start_lon, end_lat, "
            "end_lon, distance_km, start_soc, end_soc, start_odometer_km, end_odometer_km, "
            "regen_kwh, duration_min, efficiency_kwh_100km) VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (iso(dep), iso(arr), wps[0][0], wps[0][1], wps[-1][0], wps[-1][1], round(dist_km, 1),
             round(s0, 1), round(s1, 1), round(o0, 0), round(o1, 0), round(e * 0.18, 2),
             round(dur, 0), round(eff, 1)))
        tid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        drives.append({"dep": dep, "arr": arr, "climate_target_temp": 20.0, "pts": []})
        for i, (lat, lon) in enumerate(track):
            tt = dep + timedelta(minutes=dur * i / max(1, n - 1))
            sp = 0 if i in (0, n - 1) else round(avg_kmh * random.uniform(0.6, 1.4))
            sc = s0 - dsoc * i / max(1, n - 1)
            c.execute("INSERT INTO trip_positions (trip_id, recorded_at, latitude, longitude, "
                      "speed_kmh, soc) VALUES (?,?,?,?,?,?)", (tid, iso(tt), lat, lon, sp, round(sc, 1)))
            drives[-1]["pts"].append((tt, lat, lon, sp, sc, o0 + dist_km * i / max(1, n - 1)))
            if i % 3 == 0:  # mirror a sparser path into positions (map/history)
                state["odo"] = o0 + dist_km * i / max(1, n - 1)
                state["soc"] = sc
                pos(tt, lat, lon, speed_kmh=sp, gear="D", is_locked=0, climate_on=int(climate),
                    climate_target_temp=20.0)
        state["soc"], state["odo"], state["t"] = s1, o1, arr
        return arr

    def charge(plug_t, loc, target_soc, kw, price_per_kwh, dc=False, station=None):
        s0 = state["soc"]
        if target_soc <= s0:
            return plug_t
        dsoc = target_soc - s0
        energy = dsoc / 100.0 * CAP                         # battery energy
        dur = charge_minutes(dsoc, kw, dc)
        end_t = plug_t + timedelta(minutes=dur)
        lat, lon = (HOME if loc == "HOME" else (HPC if dc else WORK))
        ac_energy = round(energy / 0.9, 2) if loc == "HOME" else None  # wallbox AC (≈11% loss)
        billed = ac_energy if loc == "HOME" else round(energy, 2)
        cost = round(billed * price_per_kwh, 2)
        c.execute(
            "INSERT INTO charges (vehicle_id, started_at, ended_at, start_soc, end_soc, "
            "energy_added_kwh, duration_min, latitude, longitude, charge_type, location_type, "
            "max_power_kw, cost, ac_energy_kwh, location_name) VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (iso(plug_t), iso(end_t), round(s0, 1), round(target_soc, 1), round(energy, 2),
             round(dur, 0), lat, lon, "DC" if dc else "AC", loc, round(kw, 0), cost, ac_energy, station))
        charges_at.append((plug_t, end_t, loc, dc))
        steps = max(5, int(dur / 3))
        for i in range(steps + 1):
            tt = plug_t + timedelta(minutes=dur * i / steps)
            sc = s0 + dsoc * i / steps
            taper = 1.0 - 0.5 * max(0.0, (sc - 60) / 40) if dc else 1.0
            v = 402 if dc else 366
            a = (kw * 1000 / v) * taper
            state["soc"] = sc
            pos(tt, lat, lon, charging=1, plug_connected=1, is_locked=1,
                charge_voltage_v=round(v + random.uniform(-4, 4), 1),
                charge_current_a=round(-a, 1),   # into the pack: negative, as the car reports it
                remaining_charge_min=int(dur * (1 - i / steps)),
                charge_completed=1 if sc >= 99.5 else 0)
        state["soc"], state["t"] = target_soc, end_t
        # settle: plugged, idle
        pos(end_t + timedelta(minutes=2), lat, lon, plug_connected=1,
            charge_completed=1 if target_soc >= 99.5 else 0)
        return end_t

    def park(dt, lat, lon, hours):
        """Overnight/idle samples (vampire drain reads these)."""
        steps = max(1, int(hours / 3))
        for i in range(1, steps + 1):
            tt = dt + timedelta(hours=3 * i)
            state["soc"] = max(2.0, state["soc"] - 0.04 * 3)   # ~0.3 %/day vampire
            pos(tt, lat, lon, kind="wake")
        state["t"] = dt + timedelta(hours=hours)

    # ── generate the month ───────────────────────────────────────────────────
    day = start
    sea_done = False
    for n in range(30):
        wd = day.weekday()
        morning = day.replace(hour=8, minute=random.randint(0, 30))
        # the one weekend at the sea (a Saturday in week 3)
        if wd == 5 and 12 <= n <= 20 and not sea_done:
            sea_done = True
            t = day.replace(hour=9, minute=10)
            if state["soc"] < 90:
                t = charge(day.replace(hour=1, minute=0), "HOME", 95, 7.4, 0.25)
                park(state["t"], *HOME, hours=6)
                t = day.replace(hour=9, minute=10)
            t = drive(t, SEA_WP, 121.0, EFF_HWY, 92, climate=True)   # Bologna → Rimini, cooled
            for minutes in (1, 2):                                   # parked, the cooling off
                pos(t + timedelta(minutes=minutes), *RIMINI)
            park(t, *RIMINI, hours=5)
            t = charge(state["t"], "HPC", 85, 110, 0.69, dc=True, station="Rubicone Est HPC")   # the expensive HPC
            t = drive(t + timedelta(minutes=20), list(reversed(SEA_WP)), 121.0, EFF_HWY, 90)
            park(t, *HOME, hours=10)
            day = day + timedelta(days=1)
            continue
        if wd < 5:  # weekday commute
            precondition(morning, *HOME)
            t = drive(morning, COMMUTE_WP, 14.0, EFF_CITY, 34)
            park(t, *WORK, hours=8)
            t = drive(state["t"], list(reversed(COMMUTE_WP)), 14.0, EFF_CITY, 32)
            unload(t, *HOME)
            # occasional evening errand
            if random.random() < 0.3:
                t = drive(t + timedelta(minutes=40),
                          [HOME, (44.4750, 11.3650), HOME], 7.0, EFF_CITY, 28)
            # charge overnight when low, on the off-peak band (after 23:00)
            if state["soc"] < 45:
                plug_in(day.replace(hour=19, minute=30), *HOME)
                charge(day.replace(hour=23, minute=20), "HOME", 90, 7.4, 0.25)
                park(state["t"], *HOME, hours=6)
            else:
                park(t, *HOME, hours=12)
        else:       # weekend: mostly parked, maybe an errand
            if random.random() < 0.6:
                t = drive(day.replace(hour=10, minute=30),
                          [HOME, (44.4600, 11.2900), (44.4750, 11.3650), HOME], 12.0, EFF_CITY, 26)
                park(t, *HOME, hours=20)
            else:
                park(day.replace(hour=8), *HOME, hours=22)
            if state["soc"] < 50:
                charge(day.replace(hour=23, minute=30), "HOME", 90, 7.4, 0.25)
        day = day + timedelta(days=1)

    # ── the story ends now, as a real car's record does: nothing after it, and the car at home in a charge
    #    in progress, for the Overview's charge animation and the live Wallbox panel out of the box. It is
    #    the charge under way then (or ending just now); with none, one begun at the wallbox since the last,
    #    half its way to full done, at most an hour of it ──────────────────────
    margin = now - timedelta(minutes=10)      # a charge ending within it is still the one in progress

    def under_way():
        return c.execute("SELECT id, start_soc, ended_at FROM charges WHERE ended_at > ? "
                         "ORDER BY started_at DESC LIMIT 1", (iso(margin),)).fetchone()

    def soc_at(t):
        """The battery as the story left it by `t`: in the last frame it wrote recorded by then."""
        return next(f for f in reversed(frames) if f["dt"] <= t)["soc"]

    if under_way() is None:
        last_end = datetime.fromisoformat(c.execute("SELECT MAX(ended_at) FROM charges").fetchone()[0])
        begin = max(now - min(timedelta(hours=1), timedelta(minutes=charge_minutes(100 - soc_at(now), 7.4) / 2)),
                    last_end + timedelta(minutes=3))      # once the last one has settled
        state["soc"] = soc_at(begin)
        charge(begin, "HOME", 100, 7.4, 0.25)
    cid, s0, end = under_way()
    # From the last charge over, the frames in step with the story: a park written before a charge runs on
    # into it and past it, and would put the battery back.
    since = c.execute("SELECT MAX(started_at) FROM charges WHERE ended_at <= ?", (iso(margin),)).fetchone()[0]
    # Nothing after now, nor after the charge's end if that was just now: it is still in progress.
    end = min(now, datetime.fromisoformat(end))
    frames[:] = [f for f in _in_story_order(frames, datetime.fromisoformat(since)) if f["dt"] <= end]
    state["soc"] = soc_at(now)
    c.execute("UPDATE charges SET ended_at = NULL, end_soc = NULL, energy_added_kwh = NULL, duration_min = NULL, "
              "cost = NULL, ac_energy_kwh = ? WHERE id = ?", (round((state["soc"] - s0) / 100 * CAP / 0.9, 2), cid))

    # Where the trips start and end and the charges are, as the address lookup stores it: asked at every
    # seeding, it would ask again.
    for (lat, lon), number, road, town in ((HOME, "12", "Via Saragozza", "Bologna"),
                                           (WORK, "8", "Via dell'Industria", "Calderara di Reno"),
                                           (RIMINI, "30", "Viale Regina Elena", "Rimini"),
                                           (HPC, None, "Autostrada Adriatica", "Gatteo")):
        c.execute("INSERT INTO addresses (geohash, latitude, longitude, provider, status, house_number, road,"
                  " locality, country_code, display_name, looked_up_at) VALUES (?, ?, ?, 'demo', 'found', ?, ?, ?,"
                  " 'it', ?, ?)", (geohash.encode(lat, lon, 8), lat, lon, number, road, town,
                                   ", ".join(p for p in (number, road, town, "Italia") if p), iso(now)))

    lo = (now - timedelta(days=DENSE_DAYS)).replace(hour=2, minute=0, second=0, microsecond=0)
    old = [f for f in frames if f["dt"] < lo]
    for f in old:
        _insert(c, f, BASE_COLS)
    rows, wallbox = _dense_week([f for f in frames if f["dt"] >= lo], max(old, key=lambda f: f["dt"]),
                                [d for d in drives if d["dep"] >= lo],
                                [(a, min(b, now), loc, dc) for a, b, loc, dc in charges_at  # the open one: so far
                                 if a >= lo and loc == "HOME" and not dc],
                                lo, now, random.Random(11))
    for r in rows:
        _insert(c, r, BASE_COLS + DENSE_COLS)
    # Mate's own log of each poll, so the stretch without rows reads as Mate not running.
    c.executemany("INSERT INTO poll_log (at, vehicle_id, kind, outcome, frame_age_s) VALUES (?, 1, 'poll', 'answer', ?)",
                  [(iso(r["dt"]), max(0, int(r["dt"].timestamp() - r["frame_ts"] / 1000))) for r in rows])
    c.executemany("INSERT INTO ha_samples (vehicle_id, recorded_at, kind, value) VALUES (1, ?, 'wallbox_power_kw', ?)",
                  wallbox)

    c.commit()
    db.derive_events(1, max_rows=None)        # the demo runs the web alone, so the poller's job is done here
    counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("trips", "charges", "positions", "trip_positions", "events", "ha_samples", "poll_log")}
    print("demo.db seeded at", DB_PATH, counts,
          "| last soc", round(state["soc"], 1), "| odo", round(state["odo"]))


if __name__ == "__main__":
    main()
