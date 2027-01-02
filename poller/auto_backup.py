"""Automatic database backup to a folder (Settings → Automatic backup).

The Export button needs someone to press it. On a machine that is also where the data lives — the
desktop app above all — the one copy is one disk failure away from gone, and "the cloud keeps no
history to replay". This writes a dated, gzip-compressed snapshot to a folder of the user's choice
(typically one a sync client already uploads: OneDrive, Dropbox, a NAS share) once a day, and keeps
the newest N.

The file is the same `leapmotor_mate.db.gz` format the Export button produces, so Settings →
Restore takes it as it is.

Settings (all strings, in the `settings` table):
  auto_backup_enabled   "1" to turn it on                        (default off)
  auto_backup_dir       destination folder                       (required when on)
  auto_backup_hour      local hour of day 0–23 to back up from    (default 3)
  auto_backup_keep      how many backups to keep                  (default 14)
  auto_backup_key       "1" to copy secret.key alongside          (default off)
  auto_backup_last_ts   unix time of the last attempt
  auto_backup_last      JSON {ok, at, file, size_kb, check, error} of the last attempt

The poller calls `maybe_backup(db)` once per loop, which runs the backup beside the loop; the web calls
`run_backup()` directly for the "Back up now" button, so the user sees the result at once.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import zlib
from datetime import datetime

log = logging.getLogger(__name__)

PREFIX = "leapmotor_mate-"
SUFFIX = ".db.gz"
DEFAULT_HOUR = 3
DEFAULT_KEEP = 14
WORK_PREFIX = ".leapmotor_mate-backup-"      # the working copy's folder, beside the database

# Mate's install: the code, and `web/static`, which the web serves to anyone who can reach it.
_INSTALL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _real(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:      # another drive on Windows
        return False


REFUSED_NO_FOLDER = "no folder set"
REFUSED_INSTALL = "the folder is inside Mate's own installation"
REFUSED_DATA = "the folder is Mate's own data folder; use a folder inside it or elsewhere"
REFUSED_NOT_FULL = "the folder is not a full path on the machine Mate runs on"
REFUSED_NOT_KEPT = "the folder is inside the container and is gone when the container is recreated"
NO_ANSWER = "the folder has not answered for an hour"


def _mount_points(table: str = "/proc/self/mountinfo") -> list[str]:
    """What is mounted, as the kernel lists it: the fifth field, a space in a name written \\040."""
    with open(table, encoding="utf-8", errors="surrogateescape") as f:
        return [re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[4]) for line in f]


def _goes_with_the_container(target: str) -> bool:
    """Whether a folder is on the container's own disk: nothing mounted into the container holds it.
    The backup would be written, reported as done and thrown away at the next update (@ikorpershoek:
    /share in an add-on that did not mount it). The image sets MATE_CONTAINER; anywhere else a folder
    stays where it is."""
    if os.environ.get("MATE_CONTAINER") != "1":
        return False
    try:
        mounted = _mount_points()
    except (OSError, IndexError):      # not readable here: never a reason to refuse a backup
        return False
    return not any(point != "/" and _inside(target, point) for point in mounted)


def refused_folder(folder: str, db_path: str | None = None) -> str:
    """Why `folder` cannot take backups, or "" when it can.

    Mate's own folders are refused. Inside the install a backup lands in `web/static` or next to
    it, and the web serves that folder without a login when no password is set: the database and,
    with "copy secret.key", the key would be a download away. A code update can also replace the
    install. The data folder itself is refused too: the copied key would overwrite the live
    `secret.key` with itself and the backups would sit beside the database they are meant to
    survive. A folder *inside* the data folder is allowed: the add-on's own backups in Home Assistant
    take it along. In a container, a folder that nothing mounted holds is refused as well."""
    if not folder:
        return REFUSED_NO_FOLDER
    # A path that is not absolute here would be resolved against Mate's working folder — inside
    # the install in the Docker image and the add-on — and then refused as "inside Mate", which
    # says nothing about what was really wrong. That is what a network path typed as on Windows
    # (\\nas\share) or as a URL (smb://nas/share) becomes on Linux (#542, @ikorpershoek).
    # //nas/share does count as absolute there, but it is the local folder /nas/share: the backup
    # would be reported as done and sit inside the container.
    if not os.path.isabs(folder) or "://" in folder or (os.name != "nt" and folder.startswith("//")):
        return REFUSED_NOT_FULL
    target = _real(folder)
    if _inside(target, _real(_INSTALL_DIR)):
        return REFUSED_INSTALL
    data_dir = os.path.dirname(os.path.abspath(db_path or os.environ.get("DB_PATH", "leapmotor_mate.db")))
    if target == _real(data_dir):
        return REFUSED_DATA
    if _goes_with_the_container(target):
        return REFUSED_NOT_KEPT
    return ""


def _int(value, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def config(get_setting) -> dict:
    """The backup settings, read through whichever `get_setting(key, default)` the caller has."""
    return {
        "enabled": get_setting("auto_backup_enabled", "0") == "1",
        "dir": (get_setting("auto_backup_dir", "") or "").strip(),
        "hour": _int(get_setting("auto_backup_hour", str(DEFAULT_HOUR)), DEFAULT_HOUR, 0, 23),
        "keep": _int(get_setting("auto_backup_keep", str(DEFAULT_KEEP)), DEFAULT_KEEP, 1, 365),
        "key": get_setting("auto_backup_key", "0") == "1",
    }


def local_now(get_setting) -> datetime:
    """Now in Mate's own zone — Settings' timezone, else TZ, else the system's. The process clock
    is not good enough: the desktop app's children and a bare Docker container run on UTC, so a
    backup set for 12:00 in Prague would have run at 13:00 and been named an hour off."""
    name = ((get_setting("timezone", "") or "") or os.environ.get("TZ", "")).strip()
    if name:
        try:
            from zoneinfo import ZoneInfo
            return datetime.now(ZoneInfo(name))
        except Exception:  # noqa: BLE001 — an unknown zone name falls back, never raises
            pass
    return datetime.now().astimezone()


def list_backups(folder: str) -> list[str]:
    """This feature's backups in `folder`, oldest first (the names sort by date)."""
    try:
        return sorted(f for f in os.listdir(folder) if f.startswith(PREFIX) and f.endswith(SUFFIX))
    except OSError:
        return []


def _workspace(db_path: str) -> tempfile.TemporaryDirectory:
    """A folder beside the database for the working copy, removed when the backup is over. One a killed
    process left there is a day old or more, and goes first: it is as big as the database."""
    data_dir = os.path.dirname(os.path.abspath(db_path))
    for left in (os.path.join(data_dir, name) for name in os.listdir(data_dir) if name.startswith(WORK_PREFIX)):
        try:
            if time.time() - os.path.getmtime(left) > 86400:
                shutil.rmtree(left)
        except OSError:      # the web or the poller has just finished with its own
            pass
    return tempfile.TemporaryDirectory(prefix=WORK_PREFIX, dir=data_dir, ignore_cleanup_errors=True)


def run_backup(db_path: str, cfg: dict, now: datetime | None = None) -> dict:
    """Write one backup now and prune the old ones. Never raises: the result says what happened.

    The snapshot is taken with SQLite's backup API (a consistent point in time even while the poller
    writes), checked with `integrity_check` as a restore is, and compressed, all beside the live
    database; the folder only receives the finished file, under its final name once it is whole.
    SQLite locks the file it writes, and a NAS over SMB may not grant the lock: writing the snapshot there
    waited for it for ever and left an empty file (#555, @ikorpershoek). A copy that fails the check is not kept and nothing is
    pruned for it: the poller tries again every hour, and each damaged copy would push out a good one.
    Files this feature did not write are never touched."""
    now = now or datetime.now()
    result = {"ok": False, "at": now.isoformat(timespec="seconds"), "file": "", "size_kb": 0,
              "check": "", "error": ""}
    folder = cfg.get("dir") or ""
    refused = refused_folder(folder, db_path)
    if refused:
        result["error"] = refused
        return result
    tmp = None
    try:
        os.makedirs(folder, exist_ok=True)
        name = f"{PREFIX}{now:%Y%m%d-%H%M}{SUFFIX}"
        final = os.path.join(folder, name)
        with _workspace(db_path) as work:
            raw, packed = os.path.join(work, "copy.db"), os.path.join(work, "copy.gz")
            src = sqlite3.connect(db_path, timeout=30)
            try:
                # The copy would be whole: SQLite fills a cut last page with zeros, and no check sees it then.
                if os.path.getsize(db_path) % src.execute("PRAGMA page_size").fetchone()[0]:
                    raise ValueError("the database file is cut short")
                out = sqlite3.connect(raw)
                try:
                    src.backup(out)
                finally:
                    out.close()
            finally:
                src.close()

            chk = sqlite3.connect(raw)
            try:
                result["check"] = str(chk.execute("PRAGMA integrity_check(1)").fetchone()[0])[:200]
            except sqlite3.DatabaseError as e:
                result["check"] = f"error: {e}"[:200]
            finally:
                chk.close()

            if result["check"] == "ok":
                # gzip format through zlib (wbits 31): `gzip` is not in the MateDesktop shell, `zlib` is.
                packer = zlib.compressobj(6, zlib.DEFLATED, 31)
                with open(raw, "rb") as fin, open(packed, "wb") as fout:
                    for chunk in iter(lambda: fin.read(256 * 1024), b""):
                        fout.write(packer.compress(chunk))
                    fout.write(packer.flush())
                tmp = os.path.join(folder, f".{name}.tmp")
                shutil.copyfile(packed, tmp)
                os.replace(tmp, final)
                tmp = None

        if result["check"] != "ok":
            result["error"] = "integrity check: " + result["check"]
        else:
            result.update(file=name, size_kb=os.path.getsize(final) // 1024)

            key_src = os.path.join(os.path.dirname(os.path.abspath(db_path)), "secret.key")
            key_dst = os.path.join(folder, "secret.key")
            if cfg.get("key") and os.path.exists(key_src):
                shutil.copy2(key_src, key_dst)

            for old in list_backups(folder)[:-int(cfg.get("keep") or DEFAULT_KEEP)]:
                try:
                    os.remove(os.path.join(folder, old))
                except OSError as e:
                    log.warning("auto backup: could not remove %s: %s", old, e)
            result["ok"] = True
    except Exception as e:  # noqa: BLE001 — a backup must never take the poller down
        result["error"] = f"{type(e).__name__}: {e}"[:300]
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
    if result["ok"]:
        log.info("auto backup: %s (%d kB)", result["file"], result["size_kb"])
    else:
        log.warning("auto backup failed: %s", result["error"])
    return result


def record(set_setting, result: dict) -> None:
    """The result is always kept for Settings to show; the day counts as done only on success, so a
    failed run (folder offline, OneDrive holding the file) is tried again an hour later."""
    if result.get("ok"):
        set_setting("auto_backup_last_ts", str(time.time()))
    set_setting("auto_backup_last", json.dumps(result, ensure_ascii=False))


def last_result(get_setting) -> dict | None:
    try:
        return json.loads(get_setting("auto_backup_last", "") or "null")
    except ValueError:
        return None


def is_due(cfg: dict, last_ts: float, now: datetime) -> bool:
    """Once per local day, from the chosen hour on. A machine that was off at that hour backs up
    as soon as it is on again the same day — and a day it was off entirely is simply skipped."""
    if not cfg["enabled"] or not cfg["dir"] or now.hour < cfg["hour"]:
        return False
    if not last_ts:
        return True
    return datetime.fromtimestamp(last_ts, now.tzinfo).date() < now.date()


# The gate inside one poller run, as for the daily prune: a destination that keeps failing (a sync
# folder on a drive that went away) must not be retried every poll.
_last_attempt = 0.0
_running: threading.Thread | None = None
_finished: list[dict] = []


def maybe_backup(db, db_path: str | None = None, now: datetime | None = None) -> dict | None:
    """Called by the poller once per loop. Starts the backup when due, and on a later loop records how it
    ended and returns it. The loop never waits: the folder can be on a NAS that is slow or switched off,
    and a loop that waits for it is a car nobody reads."""
    global _last_attempt, _running
    db_path = db_path or os.environ.get("DB_PATH", "leapmotor_mate.db")
    try:
        if _finished:
            result = _finished.pop()
            record(db.set_setting, result)
            return result
        if time.time() - _last_attempt < 3600:
            return None
        cfg = config(db.get_setting)
        now = now or local_now(db.get_setting)
        if _running is not None and _running.is_alive():
            _last_attempt = time.time()
            log.warning("auto backup: %s", NO_ANSWER)
            record(db.set_setting, {"ok": False, "at": now.isoformat(timespec="seconds"), "error": NO_ANSWER})
            return None
        last_ts = float(db.get_setting("auto_backup_last_ts", "0") or 0)
        if not is_due(cfg, last_ts, now):
            return None
        _last_attempt = time.time()
        _running = threading.Thread(target=lambda: _finished.append(run_backup(db_path, cfg, now)),
                                    name="auto-backup", daemon=True)
        _running.start()
    except Exception as exc:  # noqa: BLE001
        log.warning("auto backup skipped: %s", exc)
    return None
