"""MCP server — Mate's data and commands for an AI assistant (Settings → MCP server).

Model Context Protocol over Streamable HTTP at `POST /mcp`, answered with plain JSON (no SSE, no
sessions — every tool call is a single request/response). JSON-RPC 2.0 is small enough to speak by
hand, so nothing is added to the requirements, which matters for the desktop app's frozen bundle.

Off by default. When on, every request must carry `Authorization: Bearer <token>`; the token is made
in Settings and compared in constant time. The cookie login does not apply here — the token is the
login — and the cross-site write guard in setup_check still runs before this route.

Reading is always allowed once the server is on. Commands to the car need their own switch AND two
calls: the first returns what would be sent and a one-time code, only a second call with that code
sends it. An assistant cannot press a button by itself in one step, and the code is single-use and
expires after two minutes.

Settings:  mcp_enabled "1" · mcp_token · mcp_commands_enabled "1"
"""
from __future__ import annotations

import hmac
import json
import secrets
import time
from datetime import date

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
CONFIRM_TTL_S = 120

_pending: dict[str, tuple[str, float]] = {}      # code → (command, expires_at)


def enabled(get_setting) -> bool:
    return get_setting("mcp_enabled", "0") == "1" and bool(get_setting("mcp_token", ""))


def commands_enabled(get_setting) -> bool:
    return get_setting("mcp_commands_enabled", "0") == "1"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def authorized(header: str, get_setting) -> bool:
    token = get_setting("mcp_token", "")
    if not token or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[7:].strip().encode(), token.encode())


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
    return {"vehicle": _clean(vehicle or {}, ("car_type", "model", "year", "battery_kwh", "name")),
            "status": _clean(status)}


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
    return res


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


def tool_send_command(args, env):
    db = env["db_reader"]
    name = str((args or {}).get("name") or "")
    if not commands_enabled(db.get_setting):
        return {"sent": False, "error": "Commands are switched off in Settings → MCP server."}
    if name not in env["available_commands"]():
        return {"sent": False, "error": f"Unknown or unavailable command: {name!r}."}
    now = time.time()
    for code, (_, exp) in list(_pending.items()):
        if exp < now:
            _pending.pop(code, None)
    code = str((args or {}).get("confirmation_code") or "")
    if not code:
        code = secrets.token_hex(3).upper()
        _pending[code] = (name, now + CONFIRM_TTL_S)
        return {"sent": False, "needs_confirmation": True, "command": name,
                "confirmation_code": code, "expires_in_s": CONFIRM_TTL_S,
                "note": "Nothing was sent. Confirm with the user, then call send_command again "
                        "with this confirmation_code. Cloud acceptance is not proof the car acted."}
    entry = _pending.pop(code, None)
    if not entry or entry[0] != name or entry[1] < now:
        return {"sent": False, "error": "Confirmation code invalid, used or expired — start again."}
    result = env["run_command"](name)
    return {"sent": True, "command": name, "result": result}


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
    "app_messages": (tool_app_messages, "Messages from the official Leapmotor app's inbox "
                     "(read from the Leapmotor cloud).", {"limit": "1-100"}, True),
    "list_commands": (tool_list_commands, "Commands this car accepts and whether sending is allowed.", {}, True),
    "send_command": (tool_send_command, "Send a remote command to the car (two steps: the first call "
                     "returns a confirmation code, the second sends). Only with the user's explicit "
                     "consent.", {"name": "command name", "confirmation_code": "from the first call"}, False),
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
            props[p] = {"type": "integer" if p == "limit" else "string", "description": hint}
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
            data, is_error = {"error": f"{type(e).__name__}: {e}"}, True
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}],
            "isError": is_error}}
    return _err(mid, -32601, f"Method not found: {method}")
