"""Weather and wind for each trip, from Open-Meteo.

Mate already stores a trip's outside temperature (elevation_enrich). This adds what else the sky did
to the drive: wind speed, gusts and the direction it blew FROM, how much of it was head- or tailwind
along the route actually driven, precipitation, cloud cover, humidity and the WMO weather code.

Source: Open-Meteo, keyless and free. A trip at most _MAX_PAST_DAYS old is read from the forecast
API with `past_days` (recent measured data, available as soon as the trip ends); an older one from
the ERA5 archive, so the whole history can be filled in, not only new trips. One request per trip
segment, a few points along the route in it.

Headwind is the wind component against the direction of travel, averaged over the route weighted by
distance: + is headwind, − is tailwind. A round trip with a steady wind comes out near zero, which is
what the average over the drive really was.

Runs as a background sweep (like elevation_enrich), only while Settings → Trips lets the GPS track
go to Open-Meteo (`elevation_enabled`), and while `trip_weather_enabled` is not "0".
"""
import json
import logging
import math
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import db_reader

log = logging.getLogger("trip_weather")

_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
_UA = "leapmotor-mate"
_TIMEOUT_S = 20
_SWEEP_TTL_S = 5 * 60
_BATCH = 12                 # trip segments per sweep — a long history fills in over some hours
_MAX_TRIES = 3
_MAX_PAST_DAYS = 90         # forecast past_days reaches 92; older trips go to the archive
_WEATHER_POINTS = 5         # points along the route asked about (each is one location in the call)
_HOURLY = ("wind_speed_10m", "wind_gusts_10m", "wind_direction_10m", "precipitation",
           "weather_code", "cloud_cover", "relative_humidity_2m")

_lock = threading.Lock()
_running = False
_bg_started = False
_table_ready_for = None     # the DB path the table was last made sure of


# ── storage ──────────────────────────────────────────────────────────────────────────────────────

def _ensure_table(db) -> None:
    global _table_ready_for
    if _table_ready_for == db_reader.DB_PATH:
        return
    db.execute("""CREATE TABLE IF NOT EXISTS trip_weather (
        trip_id       INTEGER PRIMARY KEY,
        wind_kmh      REAL,      -- mean wind speed at 10 m over the drive
        gust_kmh      REAL,      -- strongest gust
        wind_dir_deg  REAL,      -- direction the wind blew FROM (0 = north, 90 = east), vector mean
        headwind_kmh  REAL,      -- + headwind / − tailwind, along the route, distance-weighted
        precip_mm     REAL,      -- mean precipitation per hour
        weather_code  INTEGER,   -- WMO code, the most significant one on the drive
        cloud_pct     REAL,
        humidity_pct  REAL,
        source        TEXT,      -- 'forecast' or 'archive'
        tried         INTEGER DEFAULT 0,
        fetched_at    TEXT)""")
    db.commit()
    _table_ready_for = db_reader.DB_PATH


def _rw():
    db = db_reader._conn_rw()
    _ensure_table(db)
    return db


def _store(trip_id: int, w: dict | None) -> None:
    db = _rw()
    try:
        if w is None:
            db.execute("INSERT INTO trip_weather (trip_id, tried) VALUES (?, 1) "
                       "ON CONFLICT(trip_id) DO UPDATE SET tried = COALESCE(tried, 0) + 1", (trip_id,))
        else:
            cols = ("wind_kmh", "gust_kmh", "wind_dir_deg", "headwind_kmh", "precip_mm",
                    "weather_code", "cloud_pct", "humidity_pct", "source")
            vals = [w.get(c) for c in cols]
            db.execute(
                f"INSERT INTO trip_weather (trip_id, {', '.join(cols)}, tried, fetched_at) "
                f"VALUES (?, {', '.join('?' * len(cols))}, 1, ?) "
                f"ON CONFLICT(trip_id) DO UPDATE SET "
                + ", ".join(f"{c}=excluded.{c}" for c in cols)
                + ", tried = COALESCE(tried, 0) + 1, fetched_at = excluded.fetched_at",
                (trip_id, *vals, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        db.commit()
    finally:
        db.close()


def trips_needing_weather(limit: int = _BATCH) -> list[int]:
    """Finished trip segments with a GPS track and no weather yet, newest first, under the retry
    ceiling. Not scoped to the selected car (a maintenance queue, like get_trips_needing_elevation)."""
    db = _rw()
    try:
        rows = db.execute(
            """SELECT t.id FROM trips t LEFT JOIN trip_weather w ON w.trip_id = t.id
               WHERE t.ended_at IS NOT NULL AND COALESCE(t.distance_km, 0) > 0.3
                 AND (w.trip_id IS NULL OR (w.wind_kmh IS NULL AND COALESCE(w.tried, 0) < ?))
                 AND EXISTS (SELECT 1 FROM trip_positions p WHERE p.trip_id = t.id)
               ORDER BY t.started_at DESC LIMIT ?""", (_MAX_TRIES, int(limit))).fetchall()
        return [r[0] for r in rows]
    finally:
        db.close()


# ── maths (pure, tested) ─────────────────────────────────────────────────────────────────────────

def bearing_deg(lat1, lon1, lat2, lon2) -> float:
    """Initial great-circle bearing from point 1 to point 2, 0 = north, clockwise."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def headwind_component(speed_kmh: float, wind_from_deg: float, travel_deg: float) -> float:
    """Wind component against the travel direction: + headwind, − tailwind. Wind FROM the direction
    the car is heading is a full headwind."""
    return speed_kmh * math.cos(math.radians(travel_deg - wind_from_deg))


def mean_direction(speeds: list, dirs: list):
    """Speed-weighted vector mean of meteorological directions (FROM), or None when calm/empty."""
    u = v = 0.0
    for s, d in zip(speeds, dirs):
        if s is None or d is None:
            continue
        u += s * math.sin(math.radians(d))
        v += s * math.cos(math.radians(d))
    if abs(u) < 1e-9 and abs(v) < 1e-9:
        return None
    return round((math.degrees(math.atan2(u, v)) + 360.0) % 360.0)


# Rank of WMO codes by how much they matter to a drive, so the drive gets its "worst" weather.
def _code_rank(code) -> int:
    if code is None:
        return -1
    c = int(code)
    if c >= 95:
        return 100 + c          # thunderstorm
    if c in (66, 67, 56, 57):
        return 90 + c           # freezing rain / drizzle
    if 71 <= c <= 77 or c in (85, 86):
        return 80 + c           # snow
    if 61 <= c <= 65 or 80 <= c <= 82:
        return 70 + c           # rain
    if 51 <= c <= 55:
        return 60 + c           # drizzle
    if c in (45, 48):
        return 50 + c           # fog
    return c                    # 0–3 clear … overcast


def _parse(ts):
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _hour_index(times: list, dt) -> int | None:
    """Index of the hourly slot nearest to dt."""
    if dt is None or not times:
        return None
    target = (dt + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
    for i, ts in enumerate(times):
        if _parse(ts) == target:
            return i
    return None


def summarise(track: list[dict], locs: list[dict], loc_idx: list[int]) -> dict | None:
    """Weather of one drive from the Open-Meteo answer. `track` is the downsampled GPS track (lat,
    lon, recorded_at); `locs` the per-location hourly answers; `loc_idx[i]` which location stands
    for track point i. None when no point got a reading."""
    samples = []                      # per track point: dict of hourly values at its hour
    for i, p in enumerate(track):
        loc = locs[loc_idx[i]] if loc_idx[i] < len(locs) else None
        h = (loc or {}).get("hourly") or {}
        k = _hour_index(h.get("time") or [], _parse(p.get("recorded_at")))
        if k is None:
            samples.append(None)
            continue
        samples.append({v: ((h.get(v) or [])[k] if k < len(h.get(v) or []) else None)
                        for v in _HOURLY})
    good = [s for s in samples if s and s.get("wind_speed_10m") is not None]
    if not good:
        return None

    def _mean(key):
        vals = [s[key] for s in good if s.get(key) is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    gusts = [s["wind_gusts_10m"] for s in good if s.get("wind_gusts_10m") is not None]
    codes = [s["weather_code"] for s in good if s.get("weather_code") is not None]
    # Headwind over the route: each leg's travel bearing against the wind at its start point,
    # weighted by the leg's length. Legs shorter than 20 m say nothing about direction.
    num = den = 0.0
    for i in range(len(track) - 1):
        a, b, s = track[i], track[i + 1], samples[i] or samples[i + 1]
        if not s or s.get("wind_speed_10m") is None or s.get("wind_direction_10m") is None:
            continue
        dist = db_reader._haversine_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
        if dist < 0.02:
            continue
        brg = bearing_deg(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
        num += dist * headwind_component(s["wind_speed_10m"], s["wind_direction_10m"], brg)
        den += dist
    return {
        "wind_kmh": _mean("wind_speed_10m"),
        "gust_kmh": round(max(gusts), 1) if gusts else None,
        "wind_dir_deg": mean_direction([s["wind_speed_10m"] for s in good],
                                       [s.get("wind_direction_10m") for s in good]),
        "headwind_kmh": round(num / den, 1) if den > 0 else None,
        "precip_mm": _mean("precipitation"),
        "weather_code": max(codes, key=_code_rank) if codes else None,
        "cloud_pct": _mean("cloud_cover"),
        "humidity_pct": _mean("relative_humidity_2m"),
    }


# ── Open-Meteo ───────────────────────────────────────────────────────────────────────────────────

def _pick_points(track: list[dict], n: int = _WEATHER_POINTS) -> tuple[list[dict], list[int]]:
    """Up to n evenly spread points of the track (first and last included) to ask about, and for
    every track point the index of the nearest of them."""
    if len(track) <= n:
        return track, list(range(len(track)))
    picks = [round(j * (len(track) - 1) / (n - 1)) for j in range(n)]
    idx = [min(range(n), key=lambda j: abs(picks[j] - i)) for i in range(len(track))]
    return [track[k] for k in picks], idx


def fetch(track: list[dict]):
    """Ask Open-Meteo about the drive. Returns (summary, source) or (None, None). Never raises."""
    pts, idx = _pick_points(track)
    start, end = _parse(track[0].get("recorded_at")), _parse(track[-1].get("recorded_at"))
    if start is None:
        return None, None
    end = end or start
    params = {
        "latitude": ",".join(f"{p['latitude']:.3f}" for p in pts),
        "longitude": ",".join(f"{p['longitude']:.3f}" for p in pts),
        "hourly": ",".join(_HOURLY), "timezone": "UTC", "wind_speed_unit": "kmh",
    }
    days_ago = (datetime.now(timezone.utc).date() - start.date()).days
    if days_ago <= _MAX_PAST_DAYS:
        url, source = _FORECAST_URL, "forecast"
        params.update(past_days=max(1, days_ago + 1), forecast_days=1)
    else:
        url, source = _ARCHIVE_URL, "archive"
        params.update(start_date=start.date().isoformat(),
                      end_date=(end + timedelta(hours=1)).date().isoformat())
    try:
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=_TIMEOUT_S) as resp:
            data = json.load(resp)
    except Exception as e:  # noqa: BLE001 — timeout/HTTP/JSON: retry next sweep
        log.warning("trip_weather: Open-Meteo error: %s", e)
        return None, None
    locs = data if isinstance(data, list) else [data]
    summary = summarise(track, locs, idx)
    return (summary, source) if summary else (None, None)


def enrich_segment(seg_id: int) -> bool:
    track = db_reader.get_trip_points_for_elevation(seg_id, max_points=40)
    if len(track) < 2:
        _store(seg_id, None)
        return False
    summary, source = fetch(track)
    if summary:
        summary["source"] = source
    _store(seg_id, summary)
    if summary:
        log.info("trip_weather %s: wind %s km/h from %s°, headwind %s, code %s",
                 seg_id, summary["wind_kmh"], summary["wind_dir_deg"], summary["headwind_kmh"],
                 summary["weather_code"])
    return bool(summary)


# ── reading ──────────────────────────────────────────────────────────────────────────────────────

def _combine(rows: list[dict], dist: dict) -> dict | None:
    """One drive's weather from its segments' rows, weighted by each segment's distance."""
    rows = [r for r in rows if r.get("wind_kmh") is not None]
    if not rows:
        return None
    if len(rows) == 1:
        out = dict(rows[0])
    else:
        w = [max(dist.get(r["trip_id"]) or 0.0, 0.001) for r in rows]

        def _wmean(key):
            pairs = [(r[key], wi) for r, wi in zip(rows, w) if r.get(key) is not None]
            return round(sum(v * wi for v, wi in pairs) / sum(wi for _, wi in pairs), 1) if pairs else None

        gusts = [r["gust_kmh"] for r in rows if r.get("gust_kmh") is not None]
        codes = [r["weather_code"] for r in rows if r.get("weather_code") is not None]
        out = {k: _wmean(k) for k in ("wind_kmh", "headwind_kmh", "precip_mm", "cloud_pct", "humidity_pct")}
        out["gust_kmh"] = max(gusts) if gusts else None
        out["weather_code"] = max(codes, key=_code_rank) if codes else None
        out["wind_dir_deg"] = mean_direction([r["wind_kmh"] for r in rows], [r.get("wind_dir_deg") for r in rows])
    out.pop("trip_id", None)
    out.pop("tried", None)
    return out


def for_trips(trip_ids: list[int]) -> dict:
    """{trip_id: weather dict} for the given (parent) trips, merged segments combined."""
    if not trip_ids:
        return {}
    db = _rw()
    try:
        ids = [int(i) for i in trip_ids]
        q = ",".join("?" * len(ids))
        segs = db.execute(f"SELECT id, COALESCE(merged_into_id, id) AS parent, distance_km FROM trips "
                          f"WHERE id IN ({q}) OR merged_into_id IN ({q})", (*ids, *ids)).fetchall()
        by_parent, dist = {}, {}
        for s in segs:
            by_parent.setdefault(s["parent"], []).append(s["id"])
            dist[s["id"]] = s["distance_km"]
        all_ids = [i for v in by_parent.values() for i in v]
        if not all_ids:
            return {}
        q2 = ",".join("?" * len(all_ids))
        rows = {r["trip_id"]: dict(r) for r in
                db.execute(f"SELECT * FROM trip_weather WHERE trip_id IN ({q2})", all_ids).fetchall()}
    finally:
        db.close()
    out = {}
    for parent, seg_ids in by_parent.items():
        w = _combine([rows[i] for i in seg_ids if i in rows], dist)
        if w:
            out[parent] = w
    return out


_COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass(deg) -> str | None:
    return None if deg is None else _COMPASS[int((float(deg) % 360 + 22.5) // 45) % 8]


def weather_group(code) -> str | None:
    """WMO code → a coarse group with its own text and icon: clear, partly, overcast, fog, drizzle,
    rain, freezing, snow, thunder."""
    if code is None:
        return None
    c = int(code)
    if c == 0:
        return "clear"
    if c in (1, 2):
        return "partly"
    if c == 3:
        return "overcast"
    if c in (45, 48):
        return "fog"
    if c in (56, 57, 66, 67):
        return "freezing"
    if 51 <= c <= 55:
        return "drizzle"
    if 61 <= c <= 65 or 80 <= c <= 82:
        return "rain"
    if 71 <= c <= 77 or c in (85, 86):
        return "snow"
    if c >= 95:
        return "thunder"
    return None


WEATHER_ICON = {"clear": "☀️", "partly": "⛅", "overcast": "☁️", "fog": "🌫️", "drizzle": "🌦️",
                "rain": "🌧️", "freezing": "🧊", "snow": "❄️", "thunder": "⛈️"}



# ── sweep ────────────────────────────────────────────────────────────────────────────────────────

def _enabled() -> bool:
    return (db_reader.get_setting("elevation_enabled", "1") == "1"
            and db_reader.get_setting("trip_weather_enabled", "1") != "0")


def _sweep_now() -> None:
    global _running
    try:
        if not _enabled():
            return
        for seg_id in trips_needing_weather():
            enrich_segment(seg_id)
            time.sleep(1)           # be gentle with the free API while a long history fills in
    except Exception as e:  # noqa: BLE001
        log.warning("trip_weather sweep error: %s", e)
    finally:
        _running = False


def maybe_sweep() -> None:
    global _running
    try:
        if not _enabled():
            return
        last = float(db_reader.get_setting("trip_weather_sweep_at", "0") or 0)
        now = time.time()
        with _lock:
            if _running or now - last < _SWEEP_TTL_S:
                return
            db_reader.set_setting("trip_weather_sweep_at", str(now))
            _running = True
    except Exception as e:  # noqa: BLE001
        log.debug("trip_weather maybe_sweep skipped: %s", e)
        return
    threading.Thread(target=_sweep_now, daemon=True).start()


def start_background(interval_s: int = 300) -> None:
    global _bg_started
    with _lock:
        if _bg_started:
            return
        _bg_started = True

    def _loop():
        while True:
            try:
                time.sleep(interval_s)
                maybe_sweep()
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=_loop, daemon=True).start()
    log.info("trip_weather background sweeper started (every %ss)", interval_s)
