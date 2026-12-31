"""A trip or a charge recorded in two pieces and joined reads as the one it is, on every page.

Two copies of the demo: in one, some trips and charges are cut in two and joined again, as a restart, a pause at the
wallbox or the reader's own merge leaves them. The pages that add up, average or draw the history must read the same
on both. A page that looks at the first piece alone, or counts the second one again, differs.
"""
import bisect
import difflib
import json
import re
import shutil
import sqlite3

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")

import whole_app  # noqa: E402

# "Trips this month (53)", "Charge sessions: 26": how many there are is right to the last one.
COUNTED = re.compile(r"Trips this month \(\d+\)|Charge sessions: \d+")
# Pages about the pieces themselves, about what the database holds, about the places a drive stopped at, or about now.
ABOUT_THE_PIECES = re.compile(r"^/map|^/settings|^/events|/api/events|/api/diagnostics|merge|^/api/wallbox/compare|^/api/polling-card")


def _middle(con, table, row):
    """The time a row is cut at: of a trip, that of a reading, which ends one piece as the next one begins the other."""
    middle, = con.execute("SELECT strftime('%Y-%m-%dT%H:%M:%S+00:00', (julianday(?) + julianday(?)) / 2)",
                          (row["started_at"], row["ended_at"])).fetchone()
    if table == "trips":
        middle, = con.execute("SELECT MIN(recorded_at) FROM trip_positions WHERE trip_id = ? AND recorded_at >= ?",
                              (row["id"], middle)).fetchone()
    return middle


def _to_cut(con, table):
    con.row_factory = sqlite3.Row
    rows = con.execute(f"SELECT * FROM {table} WHERE ended_at IS NOT NULL ORDER BY id").fetchall()
    assert len(rows) > 5
    return [dict(row) for row in rows[::2]]


def read_twice_in_the_middle(path):
    """The demo reads a drive every few minutes, a car every ten seconds: a second reading right after the middle one."""
    con = sqlite3.connect(path)
    columns = [c[1] for c in con.execute("PRAGMA table_info(trip_positions)") if c[1] not in ("id", "recorded_at")]
    for row in _to_cut(con, "trips"):
        con.execute(f"INSERT INTO trip_positions (recorded_at, {', '.join(columns)}) SELECT strftime('%Y-%m-%dT%H:%M:%f+00:00',"
                    f" recorded_at, '+0.01 seconds'), {', '.join(columns)} FROM trip_positions WHERE trip_id = ? AND"
                    " recorded_at = ?", (row["id"], _middle(con, "trips", row)))
    con.commit()
    con.close()


def _cut(con, table, row, columns):
    """The row's second half as a row of its own, joined to it; `columns` are shared out between the two."""
    middle = _middle(con, table, row)
    first, second = dict(row), dict(row)
    second.pop("id")
    second["merged_into_id"] = row["id"]
    first["ended_at"] = second["started_at"] = middle
    for start, end in (("start_soc", "end_soc"), ("start_odometer_km", "end_odometer_km"), ("start_lat", "end_lat"),
                       ("start_lon", "end_lon"), ("fuel_start_pct", "fuel_end_pct"), ("fuel_start_l", "fuel_end_l")):
        if row.get(start) is not None and row.get(end) is not None:
            first[end] = second[start] = round((row[start] + row[end]) / 2, 6)
    if "outside_temp_start_c" in row:                        # read at each end; a piece may lack the end it did not see
        first["outside_temp_end_c"] = second["outside_temp_start_c"] = None
    for column in columns:
        if row.get(column) is not None:
            first[column], second[column] = row[column] / 2, row[column] / 2
    con.execute(f"UPDATE {table} SET {', '.join(f'{c} = :{c}' for c in first)} WHERE id = :id", first)
    new = con.execute(f"INSERT INTO {table} ({', '.join(second)}) VALUES ({', '.join(':' + c for c in second)})", second).lastrowid
    if table == "trips":
        con.execute("UPDATE trip_positions SET trip_id = ? WHERE trip_id = ? AND recorded_at > ?", (new, row["id"], middle))


def in_pieces(path):
    con = sqlite3.connect(path)
    shared = {"trips": ["distance_km", "duration_min", "regen_kwh", "ec_kwh", "ec_driving", "ec_ac", "ec_other"],
              "charges": ["energy_added_kwh", "duration_min", "ac_energy_kwh", "cost", "gross_kwh"]}
    for table, columns in shared.items():
        for row in _to_cut(con, table):
            _cut(con, table, row, columns)
    con.commit()
    con.close()


def _points(value, key=""):
    """The numbers a chart is given, but for a curve fitted to its points: its figures swing with their rounding."""
    if isinstance(value, dict):
        return [n for k, v in value.items() for n in _points(v, k)]
    if isinstance(value, list):
        return [n for v in value for n in _points(v, key)]
    fitted = key in ("a", "b", "c", "d", "r2", "slope10", "cov")
    return [str(value)] if type(value) in (int, float) and not fitted else []


def _reading(client, addresses=()):
    """The numbers of every page, and how many trips and charges it says there are. Each of `addresses` is a page too."""
    answers = whole_app.pages(client)
    answers.update({a: client.get(a, follow_redirects=False) for a in addresses if a not in answers})
    broken = [f"{a} answers {r.status_code}" for a, r in answers.items()
              if r.status_code == 500 or a in addresses and r.status_code != 200]
    assert not broken, "\n".join(broken)
    got, counted = {}, {}
    for address, answer in answers.items():
        if (answer.status_code == 200 and "html" in answer.headers.get("content-type", "")
                and not ABOUT_THE_PIECES.search(address)):
            words = [w for w in whole_app.read(answer.text).words if "r²" not in w]
            counted[address] = COUNTED.findall(" ".join(words))
            got[address] = re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"\d+[smhd] ago", "", " ".join(words)))
            for drawn in re.findall(r"= ([\[{].*[\]}]);$", answer.text, re.MULTILINE):
                try:
                    got[address] += _points(json.loads(drawn))
                except ValueError:
                    pass                                                                   # an object of the script's own
    return got, counted


def _lost(whole, pieces):
    """The numbers of `whole` with none of their own in `pieces`. A page may say how many pieces there are, so it can
    hold more numbers. The energy of a piece is worked out from figures stored to a tenth: within 5 %, or for a
    printed fraction one unit of its last digit. The counts are compared by themselves, as printed."""
    there = sorted(float(n.replace(",", ".")) for n in pieces)
    lost = []
    for number in sorted(whole, key=lambda n: float(n.replace(",", "."))):
        value, fraction = float(number.replace(",", ".")), re.split("[.,]", number)[1:]
        near = max(0.05 * abs(value), 1.001 * 10 ** -len(fraction[0]) if fraction else 0)
        at = bisect.bisect_left(there, value - near)
        if at < len(there) and there[at] <= value + near:
            there.pop(at)
        else:
            lost.append(number)
    return lost


def test_the_pages_read_a_history_in_pieces_as_the_whole(tmp_path, monkeypatch):
    path = whole_app.demo(tmp_path)
    read_twice_in_the_middle(path)
    whole, how_many = _reading(whole_app.web(path, monkeypatch))
    cut = path + ".pieces"
    shutil.copyfile(path, cut)
    in_pieces(cut)
    assert len(whole) > 60
    pieces, now_many = _reading(whole_app.web(cut, monkeypatch), whole)
    again, _ = _reading(whole_app.web(path, monkeypatch), whole)
    wrong = []
    for address in sorted(whole):
        # What else the clock moves is not in the same place, or not the same, when the whole is read again.
        same = difflib.SequenceMatcher(None, whole[address], again[address], autojunk=False).get_matching_blocks()
        steady = [n for at, _, size in same for n in whole[address][at:at + size]]
        if lost := _lost(steady, pieces[address]):
            wrong.append(f"{address} no longer says {', '.join(lost[:8])}")
    assert len(set(sum(how_many.values(), []))) >= 2, "no page says how many trips or charges there are"
    wrong += [f"{address} says {now_many[address]}, not {said}" for address, said in how_many.items()
              if said != now_many[address]]
    assert not wrong, "read as pieces, not as the trip or the charge they are:\n" + "\n".join(wrong)
