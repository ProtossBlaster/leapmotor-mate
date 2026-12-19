"""Sunshade to any percent by timing — the B10's shade has only "open" and "close" (cmd 240 accepts
value 0 or 10), but a moving shade STOPS when it is told the opposite. So: send the direction, wait,
send the opposite, and it rests where it was at that moment.

Measured on a B10, 20/12/2026 — eleven runs, both directions, 2.6–6.7 s between the two commands.
The time between the STARTS of the two cloud calls predicts the distance with no dead time worth
keeping (the cloud delays both commands alike, so it cancels out): about 5.6 % a second either way,
a full travel ≈ 18 s. The cloud's delay still varies from call to call, so one pass lands within
about ±5 %, sometimes 10 %; `goto` therefore reads where the shade stopped and, when that is more
than one 5 % step off, corrects with shorter moves (up to three passes in all).

  open   3.12 s → +20    3.76 s → +15    4.67 s → +30    6.12 s → +35    6.66 s → +40   6.70 s → +30
  close  2.61 s → −15    4.16 s → −25    4.60 s → −30    5.89 s → −30    6.74 s → −40

Only models listed in RATES are moved this way; anything else stays open/close.
"""
from __future__ import annotations

import time

# car type → (% per second, dead time in s between the two call starts)
RATES = {"B10": (5.63, 0.0)}
MIN_STEP = 5                          # the car reports in 5 % steps; less is not a move


def supported(car_type: str) -> bool:
    return (car_type or "").upper() in RATES


def plan(car_type: str, current: float, target: float):
    """(command value 0/100 for the direction, seconds between the two call starts), or None when the
    target is an end stop (a plain command reaches it exactly) or within one step of where it is."""
    target = max(0, min(100, int(round(target))))
    if target in (0, 100):
        return None
    delta = target - float(current or 0)
    if abs(delta) < MIN_STEP:
        return None
    rate, dead = RATES[(car_type or "").upper()]
    return (100 if delta > 0 else 0), abs(delta) / rate + dead


def move(car_type: str, current: float, target: float, send, sleep=time.sleep, clock=time.time) -> dict:
    """Run the timed move with `send(value)` → (ok, message) for value 0 or 100. Never raises."""
    p = plan(car_type, current, target)
    if p is None:
        return {"ok": True, "moved": False, "note": "nothing to time (end stop or already there)"}
    direction, gap = p
    started = clock()
    ok, msg = send(direction)
    if not ok:
        return {"ok": False, "moved": False, "message": msg}
    sleep(max(0.0, gap - (clock() - started)))
    stop_started = clock()
    ok2, msg2 = send(0 if direction == 100 else 100)
    return {"ok": bool(ok2), "moved": True, "message": msg2, "direction": direction,
            "gap_planned_s": round(gap, 2), "gap_s": round(stop_started - started, 2),
            "stop_sent_at": clock(), "from": current, "target": int(round(target))}


def goto(car_type: str, current: float, target: float, send, read_position,
         sleep=time.sleep, clock=time.time, tolerance: int = MIN_STEP, max_passes: int = 3) -> dict:
    """Timed move, then — while the car's own reading shows it more than `tolerance` off — another,
    shorter move from where it actually stopped, up to `max_passes` in all. Each pass is shorter, so
    the cloud's varying delay matters less each time (on a B10 one stop command was once seconds
    late: 80 → 25 % for a target of 50, then 60 on the correction). `read_position(after_ts)` returns
    the position the car reports once it has come to rest after that moment, or None."""
    passes, pos = [], current
    while len(passes) < max_passes:
        p = move(car_type, pos, target, send, sleep, clock)
        passes.append(p)
        if not p.get("moved") or not p.get("ok"):
            break
        pos = read_position(p["stop_sent_at"])
        if pos is None or abs(pos - int(round(target))) <= tolerance:
            break
    if len(passes) == 1 and not passes[0].get("moved"):
        return {**passes[0], "passes": passes}
    return {"ok": all(p.get("ok") for p in passes), "moved": True, "position": pos,
            "target": int(round(target)), "from": current, "passes": passes}


def settled_position(read, after: float, sleep=time.sleep, clock=time.time, timeout: float = 75,
                     step: float = 5) -> int | None:
    """The shade's position once it has come to rest: the first two readings the car sent after
    `after` that agree. `read()` returns (when the car sent the reading, its percent)."""
    deadline, last, seen = clock() + timeout, None, []
    while clock() < deadline:
        read_at, pct = read()
        if read_at and read_at > after + 1 and read_at != last:
            last = read_at
            seen.append(pct)
            if len(seen) >= 2 and seen[-1] == seen[-2]:
                return seen[-1]
        sleep(step)
    return seen[-1] if seen else None
