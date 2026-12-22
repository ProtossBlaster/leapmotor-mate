"""Settings → Automatic backup (poller/auto_backup.py).

What has to hold for a backup to be worth having:
  * the file is the same gzip format the Export button writes, so Restore takes it as it is;
  * it is a consistent snapshot that passes an integrity check;
  * only the newest N are kept, and files the feature did not write are never touched;
  * it runs once per local day, from the chosen hour, and never when switched off;
  * a destination that cannot be written is reported, not raised into the poller;
  * a damaged database never takes the place of a good backup.
"""
import gzip
import os
import sqlite3
from datetime import datetime

import auto_backup


def _db(path):
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE trips (id INTEGER PRIMARY KEY, km REAL)")
    con.executemany("INSERT INTO trips (km) VALUES (?)", [(i,) for i in range(50)])
    con.commit()
    return con  # held open: the backup must see rows still in the WAL


def _cfg(folder, **kw):
    return {"enabled": True, "dir": str(folder), "hour": 3, "keep": 14, "key": False, **kw}


def test_backup_is_a_restorable_gzip_snapshot(tmp_path):
    db = tmp_path / "leapmotor_mate.db"
    held = _db(db)
    out = tmp_path / "backups"
    res = auto_backup.run_backup(str(db), _cfg(out), datetime(2026, 12, 20, 3, 5))
    held.close()
    assert res["ok"], res
    assert res["file"] == "leapmotor_mate-20261220-0305.db.gz"
    raw = tmp_path / "restored.db"
    raw.write_bytes(gzip.decompress((out / res["file"]).read_bytes()))
    assert sqlite3.connect(raw).execute("SELECT count(*) FROM trips").fetchone()[0] == 50
    assert not [f for f in os.listdir(out) if f.endswith(".tmp") or f.endswith(".tmp.db")]


def test_only_the_newest_are_kept_and_foreign_files_are_left_alone(tmp_path):
    db = tmp_path / "leapmotor_mate.db"
    _db(db).close()
    out = tmp_path / "backups"
    out.mkdir()
    (out / "my-notes.txt").write_text("mine")
    for day in range(1, 6):
        auto_backup.run_backup(str(db), _cfg(out, keep=3), datetime(2026, 12, day, 3, 0))
    assert auto_backup.list_backups(str(out)) == [
        "leapmotor_mate-20261203-0300.db.gz",
        "leapmotor_mate-20261204-0300.db.gz",
        "leapmotor_mate-20261205-0300.db.gz",
    ]
    assert (out / "my-notes.txt").read_text() == "mine"


def test_a_damaged_database_leaves_the_good_backups_alone(tmp_path):
    """5.13.0 checked the copy, kept it whatever the check said and pruned after it. The poller tries a
    failed backup again every hour, so with 14 kept, 14 hours on a damaged database left 14 damaged
    files and none of the good ones."""
    db = tmp_path / "mate.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE trips (id INTEGER PRIMARY KEY, note TEXT)")
    con.executemany("INSERT INTO trips (note) VALUES (?)", [("x" * 200,) for _ in range(2000)])
    con.commit()
    con.close()
    out = tmp_path / "backups"
    for day in (1, 2, 3):
        assert auto_backup.run_backup(str(db), _cfg(out, keep=3), datetime(2026, 12, day, 3, 0))["ok"]
    good = {f: (out / f).read_bytes() for f in os.listdir(out)}
    page = 4096
    data = bytearray(db.read_bytes())
    middle = len(data) // page // 2 * page
    data[middle:middle + page] = bytes(page)          # one page lost, the header still fine
    db.write_bytes(data)
    for hour in (3, 4, 5, 6):
        res = auto_backup.run_backup(str(db), _cfg(out, keep=3), datetime(2026, 12, 4, hour, 0))
        assert not res["ok"] and res["error"].startswith("integrity check"), res
        assert res["file"] == ""
    assert {f: (out / f).read_bytes() for f in os.listdir(out)} == good


def test_the_key_is_copied_only_when_asked(tmp_path):
    db = tmp_path / "leapmotor_mate.db"
    _db(db).close()
    (tmp_path / "secret.key").write_text("k")
    out = tmp_path / "backups"
    auto_backup.run_backup(str(db), _cfg(out), datetime(2026, 12, 1, 3, 0))
    assert not (out / "secret.key").exists()
    auto_backup.run_backup(str(db), _cfg(out, key=True), datetime(2026, 12, 2, 3, 0))
    assert (out / "secret.key").read_text() == "k"


def test_once_a_day_from_the_chosen_hour():
    cfg = _cfg("x", hour=12)
    noon = datetime(2026, 12, 20, 12, 0)
    assert not auto_backup.is_due(cfg, 0, datetime(2026, 12, 20, 11, 59))
    assert auto_backup.is_due(cfg, 0, noon)
    assert not auto_backup.is_due(cfg, noon.timestamp(), datetime(2026, 12, 20, 23, 0))
    assert auto_backup.is_due(cfg, noon.timestamp(), datetime(2026, 12, 21, 12, 0))
    assert not auto_backup.is_due({**cfg, "enabled": False}, 0, noon)
    assert not auto_backup.is_due({**cfg, "dir": ""}, 0, noon)


def test_an_unwritable_destination_is_reported_not_raised(tmp_path):
    db = tmp_path / "leapmotor_mate.db"
    _db(db).close()
    blocker = tmp_path / "file-not-folder"
    blocker.write_text("x")
    res = auto_backup.run_backup(str(db), _cfg(blocker / "sub"), datetime(2026, 12, 20, 3, 0))
    assert not res["ok"] and res["error"]


def test_the_poller_hook_backs_up_once_and_records_it(tmp_path, monkeypatch):
    db = tmp_path / "leapmotor_mate.db"
    _db(db).close()
    store = {"auto_backup_enabled": "1", "auto_backup_dir": str(tmp_path / "b"), "auto_backup_hour": "3"}

    class FakeDb:
        def get_setting(self, k, d=""):
            return store.get(k, d)

        def set_setting(self, k, v):
            store[k] = v

    monkeypatch.setattr(auto_backup, "_last_attempt", 0.0)
    res = auto_backup.maybe_backup(FakeDb(), str(db), datetime(2026, 12, 20, 4, 0))
    assert res and res["ok"]
    assert auto_backup.last_result(store.get)["file"] == res["file"]
    # a second loop the same hour does nothing (the in-process gate)
    assert auto_backup.maybe_backup(FakeDb(), str(db), datetime(2026, 12, 20, 4, 1)) is None


def test_the_hour_is_mates_own_zone_not_the_process_clock(monkeypatch):
    """The desktop app's children run on UTC: 12:00 in Prague must mean 12:00 in Prague."""
    from zoneinfo import ZoneInfo
    monkeypatch.delenv("TZ", raising=False)
    now = auto_backup.local_now(lambda k, d="": "Europe/Prague" if k == "timezone" else d)
    assert now.utcoffset() == datetime.now(ZoneInfo("Europe/Prague")).utcoffset()
    assert auto_backup.local_now(lambda k, d="": "Not/AZone" if k == "timezone" else d).tzinfo is not None
    prague = ZoneInfo("Europe/Prague")
    noon = datetime(2026, 12, 20, 12, 0, tzinfo=prague)
    # backed up at 00:30 Prague = 23:30 UTC the day before: still today in Prague, so not due again
    just_after_midnight = datetime(2026, 12, 20, 0, 30, tzinfo=prague).timestamp()
    assert not auto_backup.is_due(_cfg("x", hour=12), just_after_midnight, noon)


def test_a_failed_backup_does_not_mark_the_day_done():
    """Folder offline or the sync client holding the file: tried again an hour later, not tomorrow."""
    store = {}
    auto_backup.record(store.__setitem__, {"ok": False, "error": "WinError 32"})
    assert "auto_backup_last_ts" not in store and "WinError" in store["auto_backup_last"]
    auto_backup.record(store.__setitem__, {"ok": True})
    assert store["auto_backup_last_ts"]


def test_mates_own_folders_are_refused(tmp_path):
    """Inside the install the backup lands in `web/static` (served without a login when no password
    is set), so the database and the copied secret.key would be a download away."""
    db = tmp_path / "leapmotor_mate.db"
    _db(db).close()
    static = os.path.join(auto_backup._INSTALL_DIR, "web", "static")
    res = auto_backup.run_backup(str(db), _cfg(static, key=True), datetime(2026, 12, 20, 3, 5))
    assert not res["ok"] and "installation" in res["error"]
    assert not auto_backup.list_backups(static)
    assert not os.path.exists(os.path.join(static, "secret.key"))
    # the data folder itself is refused, a folder inside it is fine (the add-on's /data/backup)
    assert auto_backup.refused_folder(str(tmp_path), str(db)) == auto_backup.REFUSED_DATA
    assert not auto_backup.refused_folder(str(tmp_path / "backup"), str(db))


def test_the_backup_needs_no_module_the_desktop_shell_lacks():
    """MateDesktop's shell declares the stdlib it carries; `gzip` is not among them, `zlib` is."""
    import ast
    tree = ast.parse(open(auto_backup.__file__, encoding="utf-8").read())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert "gzip" not in names
