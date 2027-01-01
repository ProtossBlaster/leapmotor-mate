"""The moments the car's state changed, derived from the `positions` rows the poller already stores.

Every poll stores one row of flags (lock, doors, cable, climate, READY…); this reads those rows in
the order they were written and keeps one `events` row per change, at the first frame that shows
it: a door is open for less time than two polls are apart, so a state seen in one frame is a state
the car was in. A repeated frame — the same `frame_ts` served again while the car sleeps — says
nothing new; it only starts a kind that has no state yet, as an update adding one finds the car
asleep, and what it reports on waking is then a change. Only a level (the sunshade) waits for a
second frame, which tells where it stopped from what it moved past.

The reading position and the per-kind state live in one `settings` row per car, written in the same
transaction as the events it produced, so a restart at any point neither repeats nor loses a change.
The cursor is the row id: the two writers (poller and web) both append, and a write delayed by a lock
lands after the cursor in id order where it would land before it in time order. Deleting rows lets
SQLite reuse the newest ids, so every deletion of `positions` ends with `clamp_cursors`.
"""
import json
import logging

log = logging.getLogger(__name__)

STATE_KEY = "events_state_{vehicle_id}"


def _flag(column):
    return lambda r: None if r[column] is None else int(r[column] != 0)


def _unlocked(r):
    return None if r["is_locked"] is None else int(r["is_locked"] != 1)


def cable_in_port(plug_connected, ac_port_mode, gear, speed_kmh) -> bool:
    """The cable in the port: the charge session (1149), or the AC port reporting a cable (47 at 1) on a
    parked car. A car that has finished its charge, or waits for its schedule, ends the session with the
    cable still in. The events read it here and the MQTT plug sensor through
    `client.VehicleData.cable_connected` (#429); the web keeps its own copy in
    `db_reader.get_latest_status`, and `test_the_mqtt_plug_sensor_shows_the_cable_the_pages_show` holds
    the sensor and the pages to one answer."""
    parked = gear in (None, "P") and (speed_kmh or 0) <= 1
    return bool(plug_connected) or (ac_port_mode == 1 and parked)


def _cable(r):
    """The cable in the port: the charge session, or the AC port reporting a cable on a parked car
    while the charger withholds the current (a wallbox waiting for its schedule)."""
    if r["plug_connected"] is None:
        return None
    return int(cable_in_port(r["plug_connected"], r["ac_port_mode"], r["gear"], r["speed_kmh"]))


def _v2l(r):
    return None if r["ac_port_mode"] is None else int(r["ac_port_mode"] == 2)


def _battery_heat(r):
    return None if r["thermal_request"] is None else int(r["thermal_request"] == 4)


def _tyre_warning(column):
    """The car's own pressure warning for one wheel, on at 1, as the Vehicle page reads it."""
    return lambda r: None if r[column] is None else int(r[column] == 1)


def _climate(r):
    return None if r["climate_on"] is None else int(r["climate_on"] == 1)


def _ready(r):
    return None if r["ready"] is None else int(r["ready"] == 1)


# kind → the state a stored row says it was in (0/1), or None when the row says nothing about it.
RULES = {
    "unlocked": _unlocked,
    "door_driver": _flag("door_driver_open"),
    "door_passenger": _flag("door_passenger_open"),
    "door_rear_left": _flag("door_rear_left_open"),
    "door_rear_right": _flag("door_rear_right_open"),
    "trunk": _flag("trunk_open"),
    "window_fl": _flag("window_fl_open"),
    "window_fr": _flag("window_fr_open"),
    "window_rl": _flag("window_rl_open"),
    "window_rr": _flag("window_rr_open"),
    "tyre_fl": _tyre_warning("tire_fl_alarm"),
    "tyre_fr": _tyre_warning("tire_fr_alarm"),
    "tyre_rl": _tyre_warning("tire_rl_alarm"),
    "tyre_rr": _tyre_warning("tire_rr_alarm"),
    "cable": _cable,
    "v2l": _v2l,
    "battery_heat": _battery_heat,
    "climate": _climate,
    "defrost": _flag("climate_defrost"),
    "rapid_heat": _flag("climate_heating"),
    "rapid_cool": _flag("climate_cooling"),
    "ready": _ready,
}

# kind → the level a stored row says it was at, or None. An event is where the level settled for two
# frames, one moment rather than a span: the sunshade stays open for days, and moves only when asked.
LEVELS = {
    "sunshade_level": lambda r: r["sunshade_pct"],
}
_DETECTED = {**RULES, **LEVELS}

_COLUMNS = ("id, recorded_at, frame_ts, latitude, longitude, soc, odometer_km, inside_temp, "
            "climate_target_temp, outside_temp, gear, speed_kmh, is_locked, door_driver_open, "
            "door_passenger_open, door_rear_left_open, door_rear_right_open, trunk_open, "
            "window_fl_open, window_fr_open, window_rl_open, window_rr_open, plug_connected, ac_port_mode, "
            "climate_on, climate_defrost, climate_heating, climate_cooling, ready, sunshade_pct, "
            "tire_fl_alarm, tire_fr_alarm, tire_rl_alarm, tire_rr_alarm, thermal_request")


def load_state(conn, vehicle_id: int) -> dict:
    row = conn.execute("SELECT value FROM settings WHERE key = ?",
                       (STATE_KEY.format(vehicle_id=vehicle_id),)).fetchone()
    state = json.loads(row[0]) if row else {}
    state.setdefault("cursor_id", 0)
    state.setdefault("last_frame_ts", None)
    state.setdefault("kinds", {})
    return state


def consume(conn, vehicle_id: int, max_rows=5000, on_live=None) -> int:
    """Read this car's `positions` rows after the cursor, at most `max_rows` of them, and store the
    changes they show. Returns the number of rows read; a full batch means there is
    history still to read, and the next call carries on from where this one stopped. The state says
    whether the history has been read through (`caught_up`) and, until then, how much of it (`pct`):
    a row written since, by the web too, is the next round's, not history. That figure is counted as
    the rounds go by and kept in the state row, not queried per round — see below.

    `on_live`, if given, is called with the changes this call stored, once they are committed, and
    only when the history had already been read through before it (`caught_up`): the changes a
    catch-up finds are history, not news (ntfy, D#515). Whatever it raises is logged, not raised."""
    state = load_state(conn, vehicle_id)
    live = bool(state.get("caught_up"))
    sql = f"SELECT {_COLUMNS} FROM positions WHERE vehicle_id = ? AND id > ? ORDER BY id"
    args = [vehicle_id, state["cursor_id"]]
    if max_rows is not None:
        sql += " LIMIT ?"
        args.append(max_rows)
    rows = conn.execute(sql, args).fetchall()
    if not rows:
        if not state.get("caught_up"):              # the last batch was full and nothing came after it
            state["caught_up"], state["pct"] = True, 100
            with conn:
                _save_state(conn, vehicle_id, state)
        return 0
    kinds = state["kinds"]
    events = []
    for r in rows:
        state["cursor_id"] = r["id"]
        repeated = r["frame_ts"] is not None and r["frame_ts"] == state["last_frame_ts"]
        if r["frame_ts"] is not None:
            state["last_frame_ts"] = r["frame_ts"]
        for kind, rule in _DETECTED.items():
            if repeated and kind in kinds:
                continue
            value = rule(r)
            if value is None:
                continue
            k = kinds.get(kind)
            if k is None:
                kinds[kind] = {"confirmed": value, "pending": None, "first": None}
                continue
            if value == k["confirmed"]:
                k["pending"] = k["first"] = None
                continue
            first = k["first"] if k["pending"] == value else {
                "at": r["recorded_at"], "frame_ts": r["frame_ts"], "lat": r["latitude"],
                "lon": r["longitude"], "soc": r["soc"], "odo": r["odometer_km"],
                "inside": r["inside_temp"], "target": r["climate_target_temp"],
                "outside": r["outside_temp"]}
            if kind in LEVELS and k["pending"] != value:      # a level waits for its second frame
                k["pending"], k["first"] = value, first
                continue
            k["confirmed"] = value
            k["pending"] = k["first"] = None
            events.append((vehicle_id, kind, first["at"], first["frame_ts"], value, first["lat"],
                           first["lon"], first["soc"], first["odo"], first["inside"],
                           first["target"], first["outside"]))
    full = max_rows is not None and len(rows) >= max_rows
    state["caught_up"], state["pct"] = not full, 100
    if full:
        # The progress figure, counted rather than queried. Both halves used to be a full COUNT(*)
        # of `positions` on EVERY round — 11 ms each on a Raspberry Pi 5 against a ~119 ms round, a
        # fifth of the work for a number nobody watches that closely. `done` is what this reader has
        # read: the previous `done` plus this batch. `total` is read once, when catch-up begins, and
        # again only if `done` passes it — which means rows arrived while we were reading, and then
        # the question "how much of the history" has a new answer anyway.
        done = state.get("done", 0) + len(rows)
        total = state.get("total") or 0
        if total < done:
            total = conn.execute("SELECT COUNT(*) FROM positions WHERE vehicle_id = ?",
                                 (vehicle_id,)).fetchone()[0]
        state["done"], state["total"] = done, total
        state["pct"] = min(100, 100 * done // max(total, 1))
        log.info("%d rows read, %d kept, %d %% of history", len(rows), len(events), state["pct"])
    else:
        state.pop("done", None)                  # caught up: the next catch-up counts from scratch
        state.pop("total", None)
    with conn:
        conn.executemany(
            "INSERT INTO events (vehicle_id, kind, at, frame_ts, state, latitude, longitude, soc,"
            " odometer_km, inside_temp, climate_target_temp, outside_temp)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", events)
        _save_state(conn, vehicle_id, state)
    if on_live is not None and live and events:
        try:
            on_live(events)
        except Exception as exc:  # noqa: BLE001 — a notification must never cost the events
            log.warning("Live events not forwarded: %s", exc)
    return len(rows)


def _save_state(conn, vehicle_id: int, state: dict) -> None:
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                 (STATE_KEY.format(vehicle_id=vehicle_id), json.dumps(state)))


def prune(conn, cutoff: str, floors: dict | None = None) -> int:
    """Drop the spans that ended before `cutoff`, as pairs: a span that crosses it keeps its start,
    an open span keeps its start and later its end, so nothing in the kept period reopens or goes
    missing. The neighbour is the next row of the kind in write order, as the page reads it. A level
    (`LEVELS`) is a moment and goes on its own once it is older than `cutoff`. Returns the rows deleted.

    `floors` holds, per car, a time its rows must be kept from — the same floor
    `Database.prune_positions` gives the positions of a car with an OPEN TRIP, which is held back to
    the trip's start so the trip can still be closed on those readings. Without it here, that car's
    positions survived the retention and the events derived from them did not: the cursor is already
    past those rows, so the page lost the moments of an open trip and could never derive them again.
    A car with no floor is pruned by `cutoff` alone."""
    floors = floors or {}
    total = 0
    for vehicle_id, floor in floors.items():
        total += _prune_where(conn, min(cutoff, floor), "AND e.vehicle_id = ?", (vehicle_id,))
    rest = (" AND e.vehicle_id NOT IN (%s)" % ",".join("?" * len(floors))) if floors else ""
    return total + _prune_where(conn, cutoff, rest, tuple(floors))


def _prune_where(conn, cutoff: str, scope: str, args: tuple) -> int:
    """One pruning pass over the cars `scope` names. The window is computed over the whole table and
    the scope filters its rows, so a car's neighbours are its own whichever pass deletes them."""
    # The CTE sits inside the subquery: a statement that starts with WITH reports no row count.
    levels = ",".join("?" * len(LEVELS))
    return conn.execute(
        f"""DELETE FROM events WHERE id IN (
                WITH e AS (SELECT id, at, state, kind, vehicle_id,
                                  LEAD(at) OVER w AS next_at, LAG(at) OVER w AS prev_at
                           FROM events WINDOW w AS (PARTITION BY vehicle_id, kind ORDER BY id))
                SELECT id FROM e WHERE at < ? AND (kind IN ({levels})
                                                   OR (state = 1 AND next_at < ?)
                                                   OR (state = 0 AND COALESCE(prev_at, at) < ?))
                  {scope})""",
        (cutoff, *LEVELS, cutoff, cutoff, *args)).rowcount


def clamp_cursors(conn) -> None:
    """Pull every car's cursor back to its newest remaining row. Called by whatever deletes
    `positions`, in the same transaction: SQLite reuses the ids of deleted newest rows, and a cursor
    left beyond them would skip the rows written next."""
    for key, value in conn.execute("SELECT key, value FROM settings WHERE key LIKE 'events_state_%'"
                                   ).fetchall():
        state = json.loads(value)
        vehicle_id = int(key[len("events_state_"):])
        newest = conn.execute("SELECT COALESCE(MAX(id), 0) FROM positions WHERE vehicle_id = ?",
                              (vehicle_id,)).fetchone()[0]
        if state.get("cursor_id", 0) > newest:
            state["cursor_id"] = newest
            # The counted progress describes rows that are no longer there. Forget it rather than
            # report a percentage of a history that just got shorter; the next round counts again.
            state.pop("done", None)
            state.pop("total", None)
            conn.execute("UPDATE settings SET value = ? WHERE key = ?", (json.dumps(state), key))
