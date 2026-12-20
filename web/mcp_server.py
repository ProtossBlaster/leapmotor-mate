"""MCP server — Mate's data and commands for an AI assistant (Settings → MCP server).

Model Context Protocol over Streamable HTTP at `POST /mcp`, answered with plain JSON (no SSE, no
sessions — every tool call is a single request/response). JSON-RPC 2.0 is small enough to speak by
hand, so nothing is added to the requirements, which matters for the desktop app's frozen bundle.

Off by default. When on, every request must carry `Authorization: Bearer <token>`; the token is made
in Settings and compared in constant time. The cookie login does not apply here — the token is the
login — and the cross-site write guard in setup_check still runs before this route.

Reading is always allowed once the server is on. Commands to the car need their own switch AND two
calls: the first returns what would be sent and a one-time code, only a second call with that code
sends it. On /mcp both calls come from the assistant, so the two steps alone do NOT stop a model that
decides (or is tricked) to send: the human check there is the client's own tool-permission prompt.
That is why the commands that open the car — unlock, trunk, windows, charger lock — need a second switch of their
own and are off by default.

A command whose effect the car already reports (A/C already on, already locked) is not sent: the
command endpoint behind it toggles, so sending "on" to something on would switch it off.

Tokens are stored only as SHA-256 hashes, so a database backup or export does not carry them.

Settings:  mcp_enabled "1" · mcp_token_hash · mcp_commands_enabled "1" · mcp_risky_commands "1"
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from datetime import date

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
CONFIRM_TTL_S = 120
MAX_PENDING = 20
# Commands that open the car to someone standing next to it.
RISKY = {"unlock", "open_trunk", "open_windows", "unlock_charger"}

_pending: dict[str, tuple[str, float]] = {}      # code → (command, expires_at)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def stored_hash(get_setting, set_setting, prefix: str) -> str:
    """The token's hash; a token stored in plain text by an earlier version is hashed and dropped."""
    plain = get_setting(f"{prefix}_token", "")
    if plain:
        if set_setting:
            set_setting(f"{prefix}_token_hash", token_hash(plain))
            set_setting(f"{prefix}_token", "")
        return token_hash(plain)
    return get_setting(f"{prefix}_token_hash", "")


def check_token(header: str, expected_hash: str) -> bool:
    if not expected_hash or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(token_hash(header[7:].strip()), expected_hash)


def enabled(get_setting, set_setting=None) -> bool:
    return get_setting("mcp_enabled", "0") == "1" and bool(stored_hash(get_setting, set_setting, "mcp"))


def commands_enabled(get_setting) -> bool:
    return get_setting("mcp_commands_enabled", "0") == "1"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def authorized(header: str, get_setting, set_setting=None) -> bool:
    return check_token(header, stored_hash(get_setting, set_setting, "mcp"))


def is_risky(name: str, level) -> bool:
    return name in RISKY or (name == "windows" and int(level or 0) > 0)


def already_done(name, level, read_state) -> dict | None:
    """The car's latest reading already shows the command's effect → what it shows, else None.
    Stricter than the after-the-fact check for positions: a shade within ±15 % of the target counts
    as having moved there, but is not "already there" (65 % is not 50 %); window readings say only
    open or closed, so only "closed" can be already so."""
    if name == "sunshade":
        pct = int(level or 0)
        checks = [("status", "sunshade_pct",
                   lambda v, p=pct: int(v or 0) == p if p in (0, 100) else abs(int(v or 0) - p) < 5)]
    elif name == "windows" and int(level or 0) > 0:
        return None
    else:
        checks = expectation(name, level)
    if not checks or read_state is None:
        return None
    try:
        _, status, comfort = read_state()
    except Exception:  # noqa: BLE001
        return None
    src = {"status": status or {}, "comfort": comfort or {}}
    if any(src[w].get(k) is None for w, k, _ in checks):
        return None
    if all(test(src[w].get(k)) for w, k, test in checks):
        return {k: src[w].get(k) for w, k, _ in checks}
    return None


# ── Tools ─────────────────────────────────────────────────────────────────────────────────────────

def _date_arg(args, key):
    v = (args or {}).get(key)
    if not v:
        return None
    return date.fromisoformat(str(v)[:10]).isoformat()


def _limit(args, default=50, hi=500):
    try:
        return max(1, min(hi, int((args or {}).get("limit", default))))
    except (TypeError, ValueError):
        return default


def _clean(d: dict, keys=None) -> dict:
    out = {}
    for k, v in d.items():
        if k.startswith("_") or v is None or isinstance(v, (bytes, bytearray)):
            continue
        if keys and k not in keys:
            continue
        if isinstance(v, float):
            v = round(v, 3)
        out[k] = v
    return out


_TRIP_KEYS = ("id", "started_at", "ended_at", "distance_km", "duration_min", "energy_kwh",
              "efficiency_kwh_100km", "regen_kwh", "cost", "start_soc", "end_soc",
              "start_place", "end_place", "start_address", "end_address", "note",
              "outside_temp_start_c", "outside_temp_end_c", "drive_mode", "purpose")
_CHARGE_KEYS = ("id", "started_at", "ended_at", "energy_added_kwh", "start_soc", "end_soc",
                "duration_min", "charge_type", "location_type", "cost", "max_power_kw",
                "location_name", "charging_place_name", "is_free", "note", "odometer_km")


def tool_vehicle_status(args, env):
    db = env["db_reader"]
    vehicle, _ = db.get_vehicle()
    status = db.get_latest_status() or {}
    out = {"vehicle": _clean(vehicle or {}, ("car_type", "model", "year", "battery_kwh", "name")),
           "status": _clean(status)}
    if "read_state" in env:
        out["comfort"] = env["read_state"]()[2] or {}     # seats 0–3, steering, mirrors
    return out


def tool_list_trips(args, env):
    db = env["db_reader"]
    since, until = _date_arg(args, "from_date"), _date_arg(args, "to_date")
    rows = db._localized_trips(db.get_trips(limit=_limit(args), since=since,
                                            until=(until + "T23:59:59") if until else None))
    return {"trips": [_clean(t, _TRIP_KEYS) for t in rows]}


def tool_list_charges(args, env):
    db = env["db_reader"]
    since, until = _date_arg(args, "from_date"), _date_arg(args, "to_date")
    rows = db.get_charges(limit=_limit(args), since=since,
                          until=(until + "T23:59:59") if until else None)
    return {"charges": [_clean(c, _CHARGE_KEYS) for c in rows]}


def tool_monthly_summary(args, env):
    db = env["db_reader"]
    months = []
    for y in db.get_stats_grouped():
        for key, m in (y.get("months") or {}).items():
            months.append({"month": key, **_clean(
                {k: v for k, v in m.items() if not isinstance(v, (list, dict))})})
    return {"months": months}


def tool_battery_health(args, env):
    h = env["db_reader"].get_battery_health() or {}
    return {k: (v[-30:] if isinstance(v, list) else v) for k, v in h.items() if not k.startswith("_")}


def tool_petrol_comparison(args, env):
    import ice_compare
    db = env["db_reader"]
    if not ice_compare.enabled(db.get_setting):
        return {"enabled": False, "note": "Switched off in Settings → Petrol car comparison."}
    res = ice_compare.compare(db._localized_trips(db.get_trips(limit=1_000_000)), db.get_setting)
    for m in res["months"]:
        m.pop("_dt", None)
    # Which fuel the prices are for: the comparison itself is fuel-neutral (a price per litre), and an
    # assistant left to guess called a diesel comparison "petrol".
    if db.get_setting("ice_csu_enabled", "0") == "1":
        res["fuel"] = {"0722101": "diesel (ČSÚ weekly prices)"}.get(
            db.get_setting("ice_csu_fuel", "0722201"), "Natural 95 petrol (ČSÚ weekly prices)")
    else:
        res["fuel"] = "as entered by the user in Settings (type not recorded)"
    return res


def tool_cloud_history(args, env):
    """What the Leapmotor cloud's own trip/charge history sync staged and imported (counts and ranges,
    no rows) — the same view the diagnostics bundle carries."""
    state = env["db_reader"].cloud_history_state()
    if isinstance(state.get("last_sync"), str):
        try:
            state["last_sync"] = json.loads(state["last_sync"])
        except ValueError:
            pass
    return state


def tool_schedules(args, env):
    if "read_schedules" not in env:
        return {"error": "Schedules are not available here."}
    return env["read_schedules"]()


def tool_app_messages(args, env):
    msgs = env["command_client"].get_messages(page_size=_limit(args, 20, 100))
    if msgs is None:
        return {"error": "The Leapmotor cloud did not answer."}
    return msgs


def tool_list_commands(args, env):
    return {"commands_enabled": commands_enabled(env["db_reader"].get_setting),
            "commands": env["available_commands"](),
            "how": "send_command(name) returns a confirmation_code; call send_command(name, "
                   "confirmation_code) within 2 minutes to send it. Ask the user first."}


# Commands that take a level: seat heating/ventilation 0–3 per side (0 = off), as the Commands page's
# sliders send them. name → (function, position as the seat endpoint names it, comfort-state key).
LEVEL_COMMANDS = {
    "seat_heat_driver":    ("heat", "driver",  "seat_heat_driver"),
    "seat_heat_passenger": ("heat", "copilot", "seat_heat_passenger"),
    "seat_vent_driver":    ("vent", "driver",  "seat_vent_driver"),
    "seat_vent_passenger": ("vent", "copilot", "seat_vent_passenger"),
}

# What the car reports once a command has been carried out: (where, key, test). "status" is the
# latest position row, "comfort" the seat/steering/mirror sensors. A command missing here (find car,
# battery preheat, unlock the charge cable…) has nothing the car reports back, so it stays unverified.
_EXPECT = {
    "lock":               [("status", "is_locked", lambda v: v == 1)],
    "unlock":             [("status", "is_locked", lambda v: v == 0)],
    "open_trunk":         [("status", "trunk_open", lambda v: v == 1)],
    "close_trunk":        [("status", "trunk_open", lambda v: v == 0)],
    "open_windows":       [("status", "windows_open", lambda v: v == 1)],
    "close_windows":      [("status", "windows_open", lambda v: v == 0)],
    "ac_on":              [("status", "climate_on", lambda v: v == 1)],
    "ac_off":             [("status", "climate_on", lambda v: v == 0)],
    "quick_cool":         [("status", "climate_cooling", lambda v: v == 1)],
    "quick_heat":         [("status", "climate_heating", lambda v: v == 1)],
    "windshield_defrost": [("status", "climate_defrost", lambda v: v == 1)],
    "open_sunshade":      [("status", "sunshade_pct", lambda v: (v or 0) > 0)],
    "close_sunshade":     [("status", "sunshade_pct", lambda v: (v or 0) == 0)],
    "seat_heat_driver_on":  [("comfort", "seat_heat_driver", lambda v: (v or 0) > 0)],
    "seat_heat_driver_off": [("comfort", "seat_heat_driver", lambda v: (v or 0) == 0)],
    "seat_vent_driver_on":  [("comfort", "seat_vent_driver", lambda v: (v or 0) > 0)],
    "seat_vent_driver_off": [("comfort", "seat_vent_driver", lambda v: (v or 0) == 0)],
    "steering_heat_on":   [("comfort", "steering_heat", lambda v: (v or 0) > 0)],
    "steering_heat_off":  [("comfort", "steering_heat", lambda v: (v or 0) == 0)],
    "mirror_heat_on":     [("comfort", "mirror_heat_left", lambda v: (v or 0) > 0)],
    "mirror_heat_off":    [("comfort", "mirror_heat_left", lambda v: (v or 0) == 0)],
}
# Commands that take a position in percent. Windows snap to the stops the car actuates (the B10
# only 0/20/50/100 — see main._WINDOWS_STOPS); the sunshade takes tenths (cmd 240, value 0–10), so
# the shade only closed or fully open: cmd 240's contract accepts value 0 or 10, nothing between
# (command_contracts.py), so its percent snaps to 0/100 — from 50 % up it opens. The B10 cannot report
# a window's position, only open/closed; the shade reports its opening in percent.
PERCENT_COMMANDS = ("windows", "sunshade")

# Climate, navigation, preparation, schedules and the wallbox: each takes its own arguments, is
# normalised here into the form the matching Mate endpoint takes (EXT_ROUTES), and the normalised
# form is what the confirmation code is bound to — so a yes to "22 °C" never sends 32.
EXT_ROUTES = {
    "climate_temp": "/api/climate-temp", "fan_level": "/api/climate-fan",
    "recirculation": "/api/climate-recirc", "navigate_to": "/api/nav/send",
    "prepare_car_now": "/api/prepare-car/now", "prepare_car_off": "/api/prepare-car/off",
    "charge_schedule": "/api/charge-schedule", "climate_schedule": "/api/climate-schedule",
    "prepare_car_schedule": "/api/prepare-car/schedule",
    "delete_prepare_schedule": "/api/prepare-car/schedule/delete",
    "wallbox_current": None,                      # through Home Assistant, in-process
}
PRESETS = ("cool", "heat", "vent", "defrost")
_DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _flag(v, default=None):
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "on", "yes", "ano")


def _hhmm(v) -> str | None:
    import re
    m = re.match(r"^\s*(\d{1,2})[:.](\d{2})\s*$", str(v or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _days(v) -> list[str] | None:
    """Day names Monday-first ("mon".."sun"); "daily", "weekdays", "weekend" or a comma list.
    None when a name is not understood; [] when none were given."""
    if v is None or v == "":
        return []
    if isinstance(v, (list, tuple)):
        words = [str(x).strip().lower()[:3] for x in v]
    else:
        s = str(v).strip().lower()
        if s in ("daily", "every day", "all"):
            return list(_DAY_NAMES)
        if s in ("weekdays", "workdays"):
            return list(_DAY_NAMES[:5])
        if s in ("weekend", "weekends"):
            return list(_DAY_NAMES[5:])
        words = [w.strip()[:3] for w in s.replace(";", ",").split(",") if w.strip()]
    if any(w not in _DAY_NAMES for w in words):
        return None
    return [d for d in _DAY_NAMES if d in words]


def _mon_first(days):                 # charge schedule: 0 = Monday
    return [str(_DAY_NAMES.index(d)) for d in days]


def _sun_first(days):                 # climate and preparation schedules: 0 = Sunday
    return [str((_DAY_NAMES.index(d) + 1) % 7) for d in days]


def _bundle_form(args) -> tuple[dict | None, str | None]:
    """The preparation fields: preset + temperature, seat heating/ventilation, wheel, mirrors."""
    form = {}
    preset = str(args.get("preset") or "").strip().lower()
    if preset:
        if preset not in PRESETS:
            return None, f"preset must be one of {', '.join(PRESETS)}."
        form["ac_mode"] = preset
        if preset in ("cool", "heat"):
            try:
                t = int(round(float(args.get("temperature") or (22 if preset == "heat" else 20))))
            except (TypeError, ValueError):
                return None, "temperature must be a number 18–32."
            if not 18 <= t <= 32:
                return None, "temperature must be 18–32 °C."
            form["ac_temperature"] = str(t)
    for key, mode in (("seat_heat", "heat"), ("seat_vent", "vent")):
        who = str(args.get(key) or "").strip().lower()
        if who in ("", "none", "off"):
            continue
        if who not in ("driver", "passenger", "both"):
            return None, f"{key} must be driver, passenger, both or none."
        if who in ("driver", "both"):
            form["seat_driver"] = mode
        if who in ("passenger", "both"):
            form["seat_copilot"] = mode
    if _flag(args.get("steering"), False):
        form["steering"] = "1"
    if _flag(args.get("mirror"), False):
        form["mirror"] = "1"
    if not form:
        return None, "Say what to prepare: preset, seat_heat/seat_vent, steering or mirror."
    return form, None


def normalize_ext(name: str, args: dict, env: dict) -> tuple[dict | None, str | None]:
    """The arguments of an EXT_ROUTES command → the endpoint's form fields (or an error)."""
    if name == "climate_temp":
        try:
            t = int(round(float(args.get("temperature"))))
        except (TypeError, ValueError):
            return None, "climate_temp needs temperature 18–32 (°C)."
        if not 18 <= t <= 32:
            return None, "The temperature can be 18–32 °C."
        return {"temp": str(t)}, None
    if name == "fan_level":
        try:
            lvl = int(args.get("level"))
        except (TypeError, ValueError):
            return None, "fan_level needs level 1–7."
        if not 1 <= lvl <= 7:
            return None, "The fan level can be 1–7."
        return {"level": str(lvl)}, None
    if name == "recirculation":
        on = _flag(args.get("on"))
        if on is None:
            return None, "recirculation needs on: true (recirculate) or false (fresh air)."
        return {"on": "1" if on else "0"}, None
    if name == "navigate_to":
        address = str(args.get("address") or "").strip()[:200]
        if not address:
            return None, "navigate_to needs an address."
        found = env["geocode"](address) if "geocode" in env else None
        if not found:
            return None, f"Address not found: {address!r}."
        label = str(found.get("label") or address)
        return {"lat": str(found["lat"]), "lon": str(found["lon"]), "address": label,
                "name": label[:30]}, None
    if name == "prepare_car_now":
        return _bundle_form(args)
    if name == "prepare_car_off":
        return {}, None
    if name == "charge_schedule":
        enabled = _flag(args.get("enabled"), True)
        start, end = _hhmm(args.get("start_time")), _hhmm(args.get("end_time"))
        if enabled and (not start or not end):
            return None, "charge_schedule needs start_time and end_time as HH:MM."
        try:
            soc = int(round(float(args.get("percent") or 100)))
        except (TypeError, ValueError):
            return None, "percent must be 50–100."
        if not 50 <= soc <= 100:
            return None, "The charge target can be 50–100 %."
        days = _days(args.get("days") or "daily")
        if days is None:
            return None, "days: mon..sun, comma separated, or daily / weekdays / weekend."
        return {"enabled": "1" if enabled else "0", "soc_limit": str(soc),
                "start_time": start or "00:00", "end_time": end or "06:00", "days": _mon_first(days)}, None
    if name == "climate_schedule":
        enabled = _flag(args.get("enabled"), True)
        preset = str(args.get("preset") or "heat").strip().lower()
        if preset not in PRESETS:
            return None, f"preset must be one of {', '.join(PRESETS)}."
        start = _hhmm(args.get("start_time"))
        if enabled and not start:
            return None, "climate_schedule needs start_time as HH:MM."
        try:
            t = int(round(float(args.get("temperature") or 22)))
        except (TypeError, ValueError):
            return None, "temperature must be 18–32."
        days = _days(args.get("days"))
        if days is None:
            return None, "days: mon..sun, comma separated, or daily / weekdays / weekend (none = once)."
        return {"enabled": "1" if enabled else "0", "preset": preset, "start_time": start or "07:00",
                "temperature": str(max(18, min(t, 32))), "days": _sun_first(days)}, None
    if name == "prepare_car_schedule":
        start = _hhmm(args.get("start_time"))
        if not start:
            return None, "prepare_car_schedule needs start_time as HH:MM."
        days = _days(args.get("days"))
        if days is None:
            return None, "days: mon..sun, comma separated, or daily / weekdays / weekend (none = once)."
        form, err = _bundle_form(args)
        if err:
            return None, err
        return {**form, "start_time": start, "days": _sun_first(days)}, None
    if name == "delete_prepare_schedule":
        set_id = str(args.get("set_id") or "").strip()
        if not set_id:
            return None, "delete_prepare_schedule needs set_id (from the schedules tool)."
        return {"set_id": set_id}, None
    if name == "wallbox_current":
        try:
            amps = float(args.get("amps"))
        except (TypeError, ValueError):
            return None, "wallbox_current needs amps."
        if not 6 <= amps <= 32:
            return None, "The wallbox current can be 6–32 A."
        return {"max_current": f"{amps:g}"}, None
    return None, f"Unknown command {name!r}."


def snap_percent(name: str, pct: float, window_stops=None, shade_timed=False) -> int:
    pct = max(0.0, min(100.0, float(pct)))
    if name == "windows":
        stops = window_stops or list(range(0, 101))
        return min(stops, key=lambda s: (abs(s - pct), s))
    if shade_timed:                       # sunshade_timing.py: any position, in the car's 5 % steps
        return int(round(pct / 5.0)) * 5
    return 100 if pct >= 50 else 0


VERIFY_TIMEOUT_S = 75
VERIFY_STEP_S = 5


def expectation(name: str, level=None):
    if name == "windows":
        want = 1 if int(level or 0) > 0 else 0
        return [("status", "windows_open", lambda v, w=want: int(v or 0) == w)]
    if name == "sunshade":
        pct = int(level or 0)
        return [("status", "sunshade_pct",
                 lambda v, p=pct: int(v or 0) == 0 if p == 0 else abs(int(v or 0) - p) <= 15)]
    if name == "charge_limit":
        return [("comfort", "charge_limit", lambda v, p=int(level or 0): v is not None and int(v) == p)]
    if name == "climate_temp" and isinstance(level, dict):
        t = int(level["temp"])
        return [("status", "climate_on", lambda v: int(v or 0) == 1),
                ("status", "climate_target_temp", lambda v, t=t: v is not None and int(float(v)) == t)]
    if name == "fan_level" and isinstance(level, dict):
        f = int(level["level"])
        return [("status", "climate_on", lambda v: int(v or 0) == 1),
                ("status", "fan_level", lambda v, f=f: v is not None and int(v) == f)]
    if name == "recirculation" and isinstance(level, dict):
        on = int(level["on"])
        return [("status", "recirculation", lambda v, on=on: v is not None and int(v) == on)]
    if name in LEVEL_COMMANDS:
        key, lvl = LEVEL_COMMANDS[name][2], int(level or 0)
        return [("comfort", key, lambda v, lvl=lvl: int(v or 0) == lvl)]
    return _EXPECT.get(name)


def verify(name: str, level, sent_at: float, read_state, sleep=time.sleep, clock=time.time) -> dict:
    """Wait for the first reading the car sent AFTER the command, then check it.

    Right after a command the web writes an optimistic comfort value so the page does not look
    stuck — reading it at once would only confirm itself. A reading is taken as the car's own only
    when its timestamp is later than the moment the command was sent."""
    checks = expectation(name, level)
    if not checks:
        return {"verified": None, "note": "The car reports nothing that shows this command."}
    deadline = clock() + VERIFY_TIMEOUT_S
    observed = {}
    while True:
        read_at, status, comfort = read_state()
        if read_at and read_at > sent_at + 1:
            src = {"status": status or {}, "comfort": comfort or {}}
            observed = {k: src[w].get(k) for w, k, _ in checks}
            if all(test(src[w].get(k)) for w, k, test in checks):
                return {"verified": True, "observed": observed,
                        "after_s": round(read_at - sent_at)}
        if clock() >= deadline:
            return {"verified": False, "observed": observed,
                    "note": "No reading from the car showed the change within "
                            f"{VERIFY_TIMEOUT_S} s (asleep, out of signal, or not carried out)."}
        sleep(VERIFY_STEP_S)


def tool_send_command(args, env):
    db = env["db_reader"]
    args = args or {}
    name = str(args.get("name") or "")
    level = args.get("level")
    if not env.get("commands_enabled", commands_enabled(db.get_setting)):
        return {"sent": False, "error": "Commands are switched off in Settings."}
    if name not in env["available_commands"]():
        return {"sent": False, "error": f"Unknown or unavailable command: {name!r}."}
    asked = None
    if name in LEVEL_COMMANDS:
        try:
            level = int(level)
        except (TypeError, ValueError):
            return {"sent": False, "error": "This command needs level 0–3 (0 = off)."}
        if not 0 <= level <= 3:
            return {"sent": False, "error": "level must be 0–3 (0 = off)."}
    elif name in EXT_ROUTES:
        level, err = normalize_ext(name, args, env)
        if err:
            return {"sent": False, "error": err}
    elif name == "charge_limit":
        try:
            level = int(round(float(args.get("percent"))))
        except (TypeError, ValueError):
            return {"sent": False, "error": "charge_limit needs percent 50–100."}
        if not 50 <= level <= 100:
            return {"sent": False, "error": "The charge limit can be 50–100 %."}
    elif name in PERCENT_COMMANDS:
        try:
            asked = float(args.get("percent"))
        except (TypeError, ValueError):
            return {"sent": False, "error": "This command needs percent 0–100 (0 = closed)."}
        stops = env["window_stops"]() if "window_stops" in env else None
        level = snap_percent(name, asked, stops, shade_timed=bool(env.get("shade_timed")))
    else:
        level = None
    if is_risky(name, level) and not env.get("risky_allowed", False):
        return {"sent": False, "error": "Unlocking and opening the car are switched off for this client "
                                        "(Settings → MCP server → allow unlocking and opening)."}
    now = time.time()
    for code, (_, exp) in list(_pending.items()):
        if exp < now:
            _pending.pop(code, None)
    what = (f"{name}:{json.dumps(level, sort_keys=True)}" if isinstance(level, dict)
            else f"{name}:{level}" if level is not None else name)
    code = str(args.get("confirmation_code") or "")
    if not code:
        done = already_done(name, level, env.get("read_state"))
        if done is not None:
            return {"sent": False, "already": True, "command": name, "level": level, "observed": done,
                    "note": "The car already reports this; nothing to send."}
        while len(_pending) >= MAX_PENDING:
            _pending.pop(next(iter(_pending)))
        code = secrets.token_hex(3).upper()
        _pending[code] = (what, now + CONFIRM_TTL_S)
        out = {"sent": False, "needs_confirmation": True, "command": name, "level": level,
               "confirmation_code": code, "expires_in_s": CONFIRM_TTL_S,
               "note": "Nothing was sent. Confirm with the user, then call send_command again "
                       "with the same name (and level/percent) and this confirmation_code."}
        if asked is not None:
            out.update(percent_asked=asked, percent_sent=level)
            if name == "sunshade" and not env.get("shade_timed") and asked not in (0, 100):
                out["note_position"] = "The shade only closes or opens fully (from 50 % it opens)."
            elif name == "sunshade" and 0 < level < 100:
                out["note_position"] = ("A middle position is reached by timing (open/close, then "
                                        "stop): usually within ±5 %; the car's reading shows where it is.")
            elif name == "windows" and asked != level:
                out["note_position"] = f"The car only does these window positions: {stops}."
        return out
    entry = _pending.pop(code, None)
    if not entry or entry[0] != what or entry[1] < now:
        return {"sent": False, "error": "Confirmation code invalid, used, expired or for another "
                                        "command — start again."}
    if already_done(name, level, env.get("read_state")) is not None:
        return {"sent": False, "already": True, "command": name, "level": level,
                "note": "The car already reports this; nothing sent."}
    sent_at = time.time()
    result = env["run_command"](name, level)
    out = {"sent": True, "command": name, "level": level, "result": result}
    if name in PERCENT_COMMANDS:
        out["percent_sent"] = level
    if isinstance(result, dict) and result.get("ok") is False:
        out["verified"] = False
        return out
    if args.get("wait_for_car", True) is not False and "read_state" in env:
        if name == "sunshade" and isinstance(result, dict) and result.get("background"):
            out.update(verified=None, moving=True,
                       note="The shade is moving to the percent in the background (timed, with up to "
                            "three corrections; about a minute). vehicle_status shows where it stopped.")
        elif name == "sunshade" and isinstance(result, dict) and result.get("moved"):
            pos = result.get("position")              # read by sunshade_timing.goto from the car
            out.update(position=pos, passes=len(result.get("passes") or []),
                       verified=pos is not None and abs(int(pos) - int(level)) <= 10)
        else:
            out.update(verify(name, level, sent_at, env["read_state"]))
    return out


TOOLS = {
    "vehicle_status": (tool_vehicle_status, "The car's latest state as Mate last read it: battery, "
                       "range, location, lock, charging, climate, tyres, odometer.", {}, True),
    "list_trips": (tool_list_trips, "Recorded trips, newest first, with distance, energy, kWh/100 km "
                   "and cost.", {"from_date": "YYYY-MM-DD", "to_date": "YYYY-MM-DD", "limit": "1-500"}, True),
    "list_charges": (tool_list_charges, "Recorded charging sessions, newest first, with energy, SoC, "
                     "type and cost.", {"from_date": "YYYY-MM-DD", "to_date": "YYYY-MM-DD", "limit": "1-500"}, True),
    "monthly_summary": (tool_monthly_summary, "Per-month totals: trips, km, consumption, regen.", {}, True),
    "battery_health": (tool_battery_health, "Estimated usable capacity / state of health from charges.", {}, True),
    "petrol_comparison": (tool_petrol_comparison, "What the same driving would have cost in a petrol "
                          "car, per month (when switched on in Settings).", {}, True),
    "schedules": (tool_schedules, "The car's stored schedules: charging window, climate "
                  "pre-conditioning and one-touch preparations (with the set_id each can be deleted by).",
                  {}, True),
    "app_messages": (tool_app_messages, "Messages from the official Leapmotor app's inbox "
                     "(read from the Leapmotor cloud).", {"limit": "1-100"}, True),
    "cloud_history": (tool_cloud_history, "How Mate's sync of the Leapmotor cloud's trip and charge "
                      "history stands: records staged per kind, date ranges, last sync summary.", {}, True),
    "list_commands": (tool_list_commands, "Commands this car accepts and whether sending is allowed.", {}, True),
    "send_command": (tool_send_command, "Send a remote command to the car (two steps: the first call "
                     "returns a confirmation code, the second sends it and then waits up to 75 s for the "
                     "car's next reading to confirm it was carried out). Seat heat/vent commands "
                     "(seat_heat_driver, seat_vent_passenger, …) take a level 0–3; windows and sunshade take a "
                     "percent (windows snap to the stops the car can do; on a B10 the shade goes to any percent in 5 % "
                     "steps by timing, within about ±5 %; on other models it only closes or opens fully); charge_limit takes "
                     "a percent 50–100 (the SoC charging stops at). "
                     "Also: climate_temp (temperature 18–32 °C; switches the climate on), fan_level (level 1–7), "
                     "recirculation (on true/false), navigate_to (address: sent to the car's navigation), "
                     "prepare_car_now / prepare_car_schedule (preset cool|heat|vent|defrost with temperature, "
                     "seat_heat or seat_vent driver|passenger|both, steering, mirror; the schedule also takes "
                     "start_time HH:MM and days), prepare_car_off, delete_prepare_schedule (set_id from the "
                     "schedules tool), charge_schedule (start_time, end_time, percent, days, enabled), "
                     "climate_schedule (preset, start_time, temperature, days, enabled) and wallbox_current "
                     "(amps 6–32, through Home Assistant). days: mon..sun comma separated, or daily, "
                     "weekdays, weekend. Only with the user's "
                     "explicit consent.", {"name": "command name", "level": "0-3 for seat heat/vent",
                                            "percent": "0-100 for windows / sunshade, 50-100 for charge_limit / charge_schedule",
                                            "temperature": "18-32 °C", "on": "true/false (recirculation)",
                                            "address": "destination for navigate_to",
                                            "preset": "cool | heat | vent | defrost",
                                            "seat_heat": "driver | passenger | both | none",
                                            "seat_vent": "driver | passenger | both | none",
                                            "steering": "true to heat the steering wheel",
                                            "mirror": "true to heat the mirrors",
                                            "start_time": "HH:MM", "end_time": "HH:MM",
                                            "days": "mon..sun comma separated, daily, weekdays or weekend",
                                            "enabled": "false to switch a schedule off",
                                            "set_id": "a preparation schedule's id", "amps": "6-32 A",
                                            "confirmation_code": "from the first call",
                                            "wait_for_car": "false to skip waiting for confirmation"}, False),
}


try:                                     # the petrol comparison is a separate, optional module
    import ice_compare as _ice  # noqa: F401
except ImportError:
    TOOLS.pop("petrol_comparison", None)


def tools_list() -> list[dict]:
    out = []
    for name, (_, desc, params, read_only) in TOOLS.items():
        props = {}
        for p, hint in params.items():
            kind = ("integer" if p in ("limit", "level") else "number" if p in ("percent", "temperature", "amps")
                    else "boolean" if p in ("wait_for_car", "on", "steering", "mirror", "enabled") else "string")
            props[p] = {"type": kind, "description": hint}
        schema = {"type": "object", "properties": props}
        if name == "send_command":
            schema["required"] = ["name"]
        out.append({"name": name, "description": desc, "inputSchema": schema,
                    "annotations": {"readOnlyHint": read_only, "destructiveHint": not read_only,
                                    "openWorldHint": name in ("app_messages", "send_command")}})
    return out


# ── JSON-RPC ──────────────────────────────────────────────────────────────────────────────────────

def _err(mid, code, msg):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": msg}}


def handle(message: dict, env: dict, version: str):
    """One JSON-RPC message → its response, or None for a notification."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _err(None, -32600, "Invalid Request")
    mid, method, params = message.get("id"), message.get("method"), message.get("params") or {}
    if not isinstance(params, dict):
        return _err(mid, -32602, "params must be an object") if mid is not None else None
    if mid is None:
        return None                                   # notifications/initialized and the like
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "leapmotor-mate", "version": version},
            "instructions": "Data of one Leapmotor car recorded by LeapMotor Mate. Times are UTC "
                            "unless stated. Never send a command without the user's explicit consent."}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": tools_list()}}
    if method == "tools/call":
        name = params.get("name")
        if name not in TOOLS:
            return _err(mid, -32602, f"Unknown tool: {name}")
        try:
            data = TOOLS[name][0](params.get("arguments") or {}, env)
            is_error = isinstance(data, dict) and bool(data.get("error"))
        except ValueError as e:
            data, is_error = {"error": f"Bad argument: {e}"}, True
        except Exception as e:  # noqa: BLE001 — a tool failure is a result, not a dropped request
            # The kind of failure only: messages can carry paths and internals, and they travel on
            # on to the assistant and its provider.
            data, is_error = {"error": f"internal error ({type(e).__name__})"}, True
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}],
            "isError": is_error}}
    return _err(mid, -32601, f"Method not found: {method}")
