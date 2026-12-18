"""ABRP (A Better Route Planner) live telemetry — optional, opt‑in.

Sends the car's live data to ABRP so it can do live route planning. Off unless the
user enables it and provides their personal ABRP token. The integrator api_key is
the public shared telemetry key used by many community projects, so no per‑app
registration is needed. Stdlib only (urllib) — no extra dependency. Best‑effort:
never raises to the poller loop.
"""
import json
import logging
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

import battery
from db import _coord_valid

log = logging.getLogger(__name__)

_API_URL = "https://api.iternio.com/1/tlm/send"
_API_KEY = "6f6a554f-d8c8-4c72-8914-d5895f58b1eb"  # public shared telemetry key
_TIMEOUT = 10


@dataclass(frozen=True)
class CarFacts:
    """What Mate knows about the car from its own database rather than from the cloud frame:
    the frame is the car's word, these are the install's. All optional; an absent one is not sent."""
    capacity_kwh: float | None = None   # usable pack size, per vehicle (vehicles.capacity_kwh)


NOTHING_SENT = ("", 0)   # the (token, frame timestamp) pair of a car that has not sent a point yet


def is_new_point(token: str, data, last_sent: tuple) -> bool:
    """Whether this frame is worth a point for this token. A sleeping car repeats one frame for
    hours and ABRP counts every arrival as fresh contact, so a frame goes once per token: a token
    changed in Settings has seen nothing yet. A frame without a timestamp cannot be told apart."""
    return not data.timestamp_ms or (token, data.timestamp_ms) != last_sent


def send(token: str, data, facts: CarFacts | None = None) -> bool:
    """Send one telemetry frame to ABRP; True once ABRP has taken it. No‑op without a token."""
    if not token:
        return False
    tlm = _build_tlm(data, facts)
    qs = urllib.parse.urlencode({
        "api_key": _API_KEY,
        "token": token,
        "tlm": json.dumps(tlm, separators=(",", ":")),
    })
    try:
        with urllib.request.urlopen(f"{_API_URL}?{qs}", timeout=_TIMEOUT) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace"))
        if body.get("status") != "ok":
            log.warning("ABRP: %s", body)
            return False
        return True
    except Exception as exc:  # noqa: BLE001 — telemetry must never break polling
        log.warning("ABRP: send failed: %s", exc)
        return False


def _build_tlm(data, facts: CarFacts | None = None) -> dict:
    """Map VehicleData (+ CarFacts) → ABRP telemetry payload (null fields filtered out)."""
    facts = facts or CarFacts()
    fix = _coord_valid(data.latitude, data.longitude)   # a frame without a fix reads (0, 0)
    tlm = {
        # the time of the reading (a sleeping car repeats one frame for hours), not of the send
        "utc": data.timestamp_ms // 1000 if data.timestamp_ms else int(time.time()),
        "soc": data.soc,
        "speed": data.speed_kmh,
        "lat": data.latitude if fix else None,
        "lon": data.longitude if fix else None,
        "is_charging": data.charging_status > 0,
        "is_dcfc": (data.charging_status > 0 and data.dc_gun_connected
                    if data.dc_gun_connected is not None else None),
        "is_parked": data.vehicle_state == "parked",
        "odometer": data.odometer_km if data.odometer_reported else None,   # 0 in memory when absent
        "ext_temp": data.outside_temp,
        "cabin_temp": data.inside_temp,
    }
    if data.range_km and data.range_km > 0:
        tlm["est_battery_range"] = data.range_km
    if data.charge_voltage_v and data.charge_voltage_v > 0:
        tlm["voltage"] = data.charge_voltage_v
        # signed as the spec wants (output +, charging/regen −), on every point that measured a
        # current, 0 kW included; a current the car did not send is no power, not 0 kW
        if data.charge_current_a is not None:
            tlm["power"] = round(data.charge_current_a * data.charge_voltage_v / 1000.0, 3)
    if data.charge_current_a is not None:
        tlm["current"] = data.charge_current_a
    if data.battery_min_temp:
        tlm["batt_temp"] = data.battery_min_temp
    if data.climate_target_temp and data.climate_target_temp > 0:
        tlm["hvac_setpoint"] = data.climate_target_temp
    if data.climate_power is not None:
        # 1348 is a heating power in watts: Mate saw it follow the cabin heater, leapmotor-ha calls
        # it PTC power and ioBroker battery preheat power; nobody has seen it with cooling on
        tlm["hvac_power"] = round(data.climate_power / 1000.0, 3)
    if facts.capacity_kwh and facts.capacity_kwh > 0:
        tlm["capacity"] = facts.capacity_kwh
        tlm["soe"] = round(battery.soc_kwh(data.soc, facts.capacity_kwh), 2)
    for corner in ("fl", "fr", "rl", "rr"):
        bar = getattr(data, f"tire_{corner}_bar")
        if bar and bar > 0:
            tlm[f"tire_pressure_{corner}"] = round(bar * 100.0)     # ABRP wants kPa
    return {k: v for k, v in tlm.items() if v is not None}
