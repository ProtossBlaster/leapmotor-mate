"""Each trip gets its wind and weather from Open-Meteo (web/trip_weather.py). No network here —
the Open-Meteo answer is scripted."""
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi", reason="web needs fastapi (absent in the minimal CI test env)")
import db as D
import db_reader
import trip_weather as TW


# ── maths ─────────────────────────────────────────────────────────────────────────────────────

def test_bearing_points_the_way_the_car_drives():
    assert round(TW.bearing_deg(50.0, 15.0, 50.1, 15.0)) == 0          # north
    assert round(TW.bearing_deg(50.0, 15.0, 50.0, 15.1)) == 90         # east
    assert round(TW.bearing_deg(50.1, 15.0, 50.0, 15.0)) == 180        # south


def test_wind_from_where_the_car_heads_is_a_headwind():
    assert TW.headwind_component(20, 0, 0) == pytest.approx(20)        # north wind, driving north
    assert TW.headwind_component(20, 180, 0) == pytest.approx(-20)     # south wind = tailwind
    assert TW.headwind_component(20, 90, 0) == pytest.approx(0, abs=1e-9)   # crosswind


def test_mean_direction_wraps_round_north():
    assert TW.mean_direction([10, 10], [350, 10]) == 0
    assert TW.mean_direction([10, 10], [0, 180]) is None               # they cancel out


def test_the_worst_weather_of_the_drive_wins():
    assert TW.weather_group(max([0, 3, 61, 2], key=TW._code_rank)) == "rain"
    assert TW.weather_group(max([61, 73], key=TW._code_rank)) == "snow"
    assert TW.weather_group(max([73, 95], key=TW._code_rank)) == "thunder"


def test_compass_names_eight_directions():
    assert [TW.compass(d) for d in (0, 44, 46, 180, 300, 359)] == ["N", "NE", "NE", "S", "NW", "N"]


def _hourly(t0, hours, speed, direction, code=3):
    return {"hourly": {
        "time": [(t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)],
        "wind_speed_10m": [speed] * hours, "wind_gusts_10m": [speed * 2] * hours,
        "wind_direction_10m": [direction] * hours, "precipitation": [0.4] * hours,
        "weather_code": [code] * hours, "cloud_cover": [80] * hours,
        "relative_humidity_2m": [70] * hours}}


def test_a_drive_north_into_a_north_wind_has_a_headwind():
    t0 = datetime(2026, 12, 20, 8, tzinfo=timezone.utc)
    track = [{"latitude": 50.0 + i * 0.01, "longitude": 15.0,
              "recorded_at": (t0 + timedelta(minutes=5 * i)).isoformat()} for i in range(6)]
    w = TW.summarise(track, [_hourly(t0, 3, 18.0, 0, code=61)], [0] * 6)
    assert w["wind_kmh"] == 18.0 and w["gust_kmh"] == 36.0 and w["wind_dir_deg"] == 0
    assert w["headwind_kmh"] == pytest.approx(18.0, abs=0.1)
    assert TW.weather_group(w["weather_code"]) == "rain" and w["precip_mm"] == 0.4


def test_there_and_back_in_a_steady_wind_is_about_even():
    t0 = datetime(2026, 12, 20, 8, tzinfo=timezone.utc)
    lats = [50.0, 50.01, 50.02, 50.01, 50.0]
    track = [{"latitude": la, "longitude": 15.0,
              "recorded_at": (t0 + timedelta(minutes=5 * i)).isoformat()} for i, la in enumerate(lats)]
    w = TW.summarise(track, [_hourly(t0, 3, 18.0, 0)], [0] * 5)
    assert abs(w["headwind_kmh"]) < 0.5


def test_no_hour_in_the_answer_is_no_weather():
    t0 = datetime(2026, 12, 20, 8, tzinfo=timezone.utc)
    track = [{"latitude": 50.0, "longitude": 15.0, "recorded_at": t0.isoformat()}] * 2
    assert TW.summarise(track, [_hourly(t0 - timedelta(days=3), 3, 10, 0)], [0, 0]) is None


def test_old_trips_go_to_the_archive(monkeypatch):
    asked = []

    def _open(req, timeout):
        asked.append(req.full_url)
        raise OSError("offline")

    monkeypatch.setattr(TW.urllib.request, "urlopen", _open)
    old = datetime.now(timezone.utc) - timedelta(days=400)
    new = datetime.now(timezone.utc) - timedelta(days=2)
    for t in (old, new):
        TW.fetch([{"latitude": 50.0, "longitude": 15.0, "recorded_at": t.isoformat()}] * 2)
    assert "archive-api" in asked[0] and "start_date" in asked[0]
    assert "api.open-meteo.com/v1/forecast" in asked[1] and "past_days" in asked[1]


# ── stored, read back, handed to MCP ──────────────────────────────────────────────────────────

def _setup(tmp_path, monkeypatch):
    pdb = D.Database(str(tmp_path / "t.db"))
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "t.db"))
    ended = datetime.now(timezone.utc) - timedelta(hours=1)
    started = ended - timedelta(minutes=20)
    for tid, parent, dist in ((1, None, 10.0), (2, 1, 5.0)):
        pdb._conn.execute(
            "INSERT INTO trips (id, vehicle_id, started_at, ended_at, distance_km, merged_into_id) "
            "VALUES (?, 1, ?, ?, ?, ?)", (tid, started.isoformat(), ended.isoformat(), dist, parent))
        for i in range(4):
            pdb._conn.execute(
                "INSERT INTO trip_positions (trip_id, recorded_at, latitude, longitude) VALUES (?, ?, ?, ?)",
                (tid, (started + timedelta(minutes=5 * i)).isoformat(), 50.0 + i * 0.01, 15.0))
    pdb._conn.commit()
    db_reader.set_setting("elevation_enabled", "1")
    return pdb


def test_the_sweep_stores_each_segment_and_a_merged_trip_reads_as_one(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    winds = {1: (10.0, 0), 2: (40.0, 0)}
    assert sorted(TW.trips_needing_weather()) == [1, 2]

    def _fetch(track):
        seg = calls.pop(0)
        return ({"wind_kmh": winds[seg][0], "gust_kmh": winds[seg][0] * 2, "wind_dir_deg": 0,
                 "headwind_kmh": winds[seg][0], "precip_mm": 0.0, "weather_code": 3 if seg == 1 else 71,
                 "cloud_pct": 90.0, "humidity_pct": 80.0}, "forecast")

    calls = [1, 2]
    monkeypatch.setattr(TW, "fetch", _fetch)
    monkeypatch.setattr(TW.time, "sleep", lambda s: None)
    for seg in (1, 2):
        assert TW.enrich_segment(seg)
    assert TW.trips_needing_weather() == []
    w = TW.for_trips([1])[1]
    assert w["wind_kmh"] == 20.0                     # (10×10 + 40×5) / 15
    assert w["gust_kmh"] == 80.0 and TW.weather_group(w["weather_code"]) == "snow"


def test_a_failed_lookup_is_retried_only_a_few_times(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(TW, "fetch", lambda track: (None, None))
    for _ in range(TW._MAX_TRIES):
        for seg in TW.trips_needing_weather():
            TW.enrich_segment(seg)
    assert TW.trips_needing_weather() == []


def test_the_switch_keeps_the_route_at_home(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    db_reader.set_setting("elevation_enabled", "0")
    assert not TW._enabled()
    db_reader.set_setting("elevation_enabled", "1")
    db_reader.set_setting("trip_weather_enabled", "0")
    assert not TW._enabled()


def test_every_language_has_the_weather_texts():
    import json, pathlib
    keys = ["trip_weather", "trip_wind", "trip_headwind", "trip_headwind_against", "trip_headwind_tail",
            "trip_headwind_none", "trip_wind_gusts"] + [f"weather_{g}" for g in TW.WEATHER_ICON] \
        + [f"compass_{c}" for c in TW._COMPASS]
    for p in (pathlib.Path(__file__).parent.parent / "web" / "locales").glob("*.json"):
        tr = json.loads(p.read_text(encoding="utf-8"))["translations"]
        assert not [k for k in keys if not tr.get(k)], p.name
