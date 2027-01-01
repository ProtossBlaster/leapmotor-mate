"""ntfy push notifications (D#515) — optional, off unless the user turns them on in Settings.

Sends the changes of state Mate already detects for the Events page (`events.RULES`: lock, doors,
tailgate, windows, tyre pressure warnings, cable, V2L, battery heating, climate, defrost, rapid
heating/cooling, READY) to an ntfy topic, as one short message per car and poll round. Nothing new is
detected here: this only forwards what `events.consume` has just stored, and only when it was stored LIVE (see `events.consume`'s
`on_live`), never the history an install reads back.

Stdlib only (urllib). Best-effort: the HTTP call runs on one worker thread behind a small queue,
so a slow or unreachable server never holds up the poll loop; a request that does not fit in the
queue is dropped, and a failed one is logged once, without the token, and not retried.

The web imports this module for its "Send a test" button, so it imports nothing of the poller's.
The queue is a deque under a Condition, not `queue.Queue`: MateDesktop's frozen shell carries only
the modules its `payload_deps.py` declares, and `queue` is not one of them (CI of v5.6.0).
"""
import json
import collections
import logging
import re
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

log = logging.getLogger(__name__)

DEFAULT_SERVER = "https://ntfy.sh"
TIMEOUT_S = 10
QUEUE_MAX = 20
MAX_AGE = timedelta(minutes=10)        # a change stored longer ago than this is not news
TITLE = "Leapmotor Mate"

# The Events page's groups (web/db_reader.EVENT_GROUPS) for the kinds events.py derives; a kind
# outside these (the sunshade level) is not sent.
GROUPS = {
    "security": ("unlocked",),
    "doors": ("door_driver", "door_passenger", "door_rear_left", "door_rear_right", "trunk"),
    "windows": ("window_fl", "window_fr", "window_rl", "window_rr"),
    "tyres": ("tyre_fl", "tyre_fr", "tyre_rl", "tyre_rr"),
    "charging": ("cable", "v2l", "battery_heat"),
    "climate": ("climate", "defrost", "rapid_heat", "rapid_cool"),
    "driving": ("ready",),
}
_TOPIC_RE = re.compile(r"^[-_A-Za-z0-9]{1,64}$")
_LOCALES = Path(__file__).resolve().parent.parent / "web" / "locales"


class Request(NamedTuple):
    server: str
    topic: str
    token: str
    title: str
    body: str


def valid_server(url: str) -> bool:
    return bool(re.match(r"^https?://[^\s/]+", url or ""))


def valid_topic(topic: str) -> bool:
    return bool(_TOPIC_RE.match(topic or ""))


def _scrub(text: str, token: str) -> str:
    return text.replace(token, "***") if token else text


def post(req: Request) -> tuple[bool, str]:
    """POST one message. Returns (sent, reason); never raises, never puts the token in the reason."""
    http = urllib.request.Request(
        f"{req.server.rstrip('/')}/{req.topic}", data=req.body.encode("utf-8"), method="POST",
        headers={"Title": req.title})
    if req.token:
        http.add_header("Authorization", f"Bearer {req.token}")
    try:
        with urllib.request.urlopen(http, timeout=TIMEOUT_S) as resp:
            resp.read()
        return True, ""
    except Exception as exc:  # noqa: BLE001 — a notification must never break polling
        reason = _scrub(str(exc), req.token)
        log.warning("ntfy: send failed: %s", reason)
        return False, reason


class _Queue:
    """A bounded FIFO for the worker: put_nowait drops instead of blocking; join waits until every
    request taken has been handled."""

    def __init__(self, maxsize: int):
        self._items: "collections.deque[Request]" = collections.deque()
        self._maxsize = maxsize
        self._unfinished = 0
        self._cond = threading.Condition()

    def put_nowait(self, item: Request) -> bool:
        with self._cond:
            if len(self._items) >= self._maxsize:
                return False
            self._items.append(item)
            self._unfinished += 1
            self._cond.notify_all()
            return True

    def get(self) -> Request:
        with self._cond:
            while not self._items:
                self._cond.wait()
            return self._items.popleft()

    def task_done(self) -> None:
        with self._cond:
            self._unfinished -= 1
            self._cond.notify_all()

    def join(self) -> None:
        with self._cond:
            while self._unfinished:
                self._cond.wait()


_queue = _Queue(QUEUE_MAX)
_worker = None
_worker_lock = threading.Lock()


def _run() -> None:
    while True:
        req = _queue.get()
        try:
            post(req)
        finally:
            _queue.task_done()


def submit(req: Request) -> None:
    """Hand a request to the worker thread; drop it if the queue is full. Never blocks."""
    global _worker
    with _worker_lock:
        if _worker is None:
            _worker = threading.Thread(target=_run, name="ntfy", daemon=True)
            _worker.start()
    if not _queue.put_nowait(req):
        log.warning("ntfy: queue full, notification dropped")


def _labels(lang: str) -> dict:
    out = {}
    for name in ("en", lang):
        try:
            out.update(json.loads((_LOCALES / f"{name}.json").read_text(encoding="utf-8"))["translations"])
        except (OSError, ValueError, KeyError):
            pass
    return out


def chosen_groups(groups_setting: str) -> list:
    """The groups the `ntfy_groups` setting names. Never saved = none: on the test car the six
    groups together came to about 24 messages a day (03/12/2026), and a channel that busy gets
    switched off — so a group is sent only once the user has ticked it."""
    return [g for g in (groups_setting or "").split(",") if g in GROUPS]


def chosen_kinds(groups_setting: str) -> set:
    return {k for g in chosen_groups(groups_setting) for k in GROUPS[g]}


def notify(db, vehicle_id: int, events: list) -> None:
    """Send the live changes `events.consume` has just stored for this car, if ntfy is on.
    `events` are the rows as consume builds them: (vehicle_id, kind, at, frame_ts, state, …)."""
    if db.get_setting("ntfy_enabled", "0") != "1":
        return
    topic = db.get_setting("ntfy_topic", "")
    server = db.get_setting("ntfy_server", "") or DEFAULT_SERVER
    if not valid_topic(topic) or not valid_server(server):
        return
    kinds = chosen_kinds(db.get_setting("ntfy_groups", ""))
    floor = datetime.now(timezone.utc) - MAX_AGE
    labels = _labels(db.get_setting("language", "en") or "en")
    lines = []
    for ev in events:
        kind, at, state = ev[1], ev[2], ev[4]
        if kind not in kinds:
            continue
        try:
            when = datetime.fromisoformat(at)
        except (TypeError, ValueError):
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if when < floor:
            continue
        key = f"events_{kind}_{'on' if state else 'off'}"
        lines.append(labels.get(key, key))
    if not lines:
        return
    title = TITLE
    cars = db._conn.execute("SELECT car_type, vin FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if cars and db._conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0] > 1:
        title = f"{TITLE} - {cars['car_type'] or ''} {(cars['vin'] or '')[-6:]}".rstrip()
    submit(Request(server, topic, db.get_secret("ntfy_token", ""), title, "\n".join(lines)))
