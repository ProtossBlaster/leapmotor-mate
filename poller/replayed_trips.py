"""A drive the car sends again later is the drive the cloud history already has: make them one.

01/12/2026, Silvio on mate-test: behind a frame frozen from 14:23 to 20:07, the car sent the
afternoon's two drives again at 20:07 and 20:44, frame by frame, each frame stamped with the time
it was SENT. Mate built them as two new drives (20:07–20:22, 20:44–21:32), while the cloud history
held the real ones (17:22–17:43, 18:13–19:22) with the right times and no route. The import only
refuses a record whose time overlaps a local trip, and a replay never overlaps the drive it
repeats, so every drive showed twice — in either order of arrival.

A closed trip from frames L is the cloud record H when, all together:
  - H started before L, at most 24 h before;
  - their kilometres differ by at most 1 (the cloud gives whole kilometres);
  - L started on the odometer the car had when H began: H's kilometres are not in it yet.
The last one is what tells a replay from a second real drive of the same length: between two
real drives the odometer moves. The odometer when H began is the highest the car had shown by
then — in a frame, or at the end of a trip — since an odometer never goes back and the frames
behind a frozen link keep repeating the old one.

H keeps its number, its times and its link (so the record is not imported again); it takes L's
route, every point moved back by the gap between the two starts, and what the frames measured:
where it began and ended, odometer, battery, kilometres. L goes. The oldest record first, so an
out-and-back pairs in order: the way back starts on the odometer the way out ended on.
"""
from datetime import datetime, timedelta

WINDOW = timedelta(hours=24)
KM_TOLERANCE = 1.0
# What the frames measured, taken from the trip built on them.
_MEASURED = ("start_lat", "start_lon", "end_lat", "end_lon", "start_geohash", "end_geohash",
             "start_soc", "end_soc", "start_odometer_km", "end_odometer_km", "distance_km",
             "regen_kwh", "drive_mode", "one_pedal", "fuel_start_pct", "fuel_end_pct",
             "fuel_start_l", "fuel_end_l", "elevation_gain_m", "elevation_loss_m", "elev_tried",
             "elev_done", "outside_temp_start_c", "outside_temp_end_c")


def _time(iso):
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00"))


def _odometer_when(conn, vehicle_id, at):
    row = conn.execute(
        "SELECT MAX(o) FROM (SELECT odometer_km AS o FROM positions WHERE vehicle_id=?"
        " AND odometer_km > 0 AND julianday(recorded_at) <= julianday(?)"
        " UNION ALL SELECT end_odometer_km FROM trips WHERE vehicle_id=? AND merged_into_id IS NULL"
        " AND end_odometer_km > 0 AND julianday(ended_at) <= julianday(?))",
        (vehicle_id, at, vehicle_id, at)).fetchone()
    return row[0]


def unite(conn):
    """Join every replayed trip to its cloud record. Returns [(replayed id, record id)], in order."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                        " AND name='api_lab_cloud_trip_links'").fetchone():
        return []
    linked = {r[0] for r in conn.execute("SELECT trip_id FROM api_lab_cloud_trip_links")}
    if not linked:
        return []
    cols = [r[1] for r in conn.execute("PRAGMA table_info(trips)")]
    measured = [c for c in _MEASURED if c in cols]
    children = {r[0] for r in conn.execute(
        "SELECT merged_into_id FROM trips WHERE merged_into_id IS NOT NULL")}

    # IMMEDIATE: the poller and the history worker both call this, each on its own connection; the
    # second must read what the first wrote, or it moves the same points back twice.
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        joined = _unite(conn, linked, cols, measured, children)
    except BaseException:
        conn.rollback()
        raise
    conn.commit()
    return joined


def _unite(conn, linked, cols, measured, children):
    def row(trip_id):
        return dict(zip(cols, conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()))

    joined = []
    records = conn.execute(
        "SELECT id FROM trips WHERE merged_into_id IS NULL AND start_odometer_km IS NULL"
        " AND COALESCE(distance_km, 0) > 0 AND ended_at IS NOT NULL ORDER BY started_at").fetchall()
    for (record_id,) in records:
        if record_id not in linked or record_id in children:
            continue
        h = row(record_id)
        start = _time(h["started_at"])
        odometer = _odometer_when(conn, h["vehicle_id"], h["started_at"])
        if odometer is None:
            continue
        for (cand_id,) in conn.execute(
                "SELECT id FROM trips WHERE vehicle_id=? AND merged_into_id IS NULL"
                " AND ended_at IS NOT NULL AND start_odometer_km IS NOT NULL"
                " AND end_odometer_km IS NOT NULL AND julianday(started_at) > julianday(?)"
                " ORDER BY started_at", (h["vehicle_id"], h["started_at"])).fetchall():
            if cand_id in linked or cand_id in children:
                continue
            l = row(cand_id)
            gap = _time(l["started_at"]) - start
            if gap > WINDOW:
                break
            if (abs((l["distance_km"] or 0) - h["distance_km"]) > KM_TOLERANCE
                    or abs(l["start_odometer_km"] - odometer) >= 0.5):
                continue
            _join(conn, h, l, gap, measured)
            linked.add(cand_id)  # gone: no other record may take it
            joined.append((cand_id, record_id))
            break
    return joined


def _join(conn, h, l, gap, measured):
    for (pid, at) in conn.execute("SELECT id, recorded_at FROM trip_positions WHERE trip_id=?",
                                  (l["id"],)).fetchall():
        conn.execute("UPDATE trip_positions SET trip_id=?, recorded_at=? WHERE id=?",
                     (h["id"], (_time(at) - gap).isoformat(), pid))
    values = [l[c] for c in measured]
    sets = ", ".join(f"{c}=?" for c in measured)
    conn.execute(f"UPDATE trips SET {sets} WHERE id=?", (*values, h["id"]))
    # The record's energy is the cloud's; its consumption follows the kilometres now measured.
    if h.get("ec_kwh") and l["distance_km"]:
        conn.execute("UPDATE trips SET efficiency_kwh_100km=? WHERE id=?",
                     (round(h["ec_kwh"] * 100 / l["distance_km"], 2), h["id"]))
    conn.execute("DELETE FROM trips WHERE id=?", (l["id"],))
