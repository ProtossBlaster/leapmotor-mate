"""ntfy push notifications (D#515, @maginius): the changes of state Mate already detects for the
Events page (poller/events.py), sent to an ntfy topic — and nothing else.

Off by default. Sent only for changes derived LIVE: the history an install reads back in slices
(the first rounds after an update, or after the events table is rebuilt) is not news, and a row
older than a few minutes is not either. The HTTP call is the stdlib's, mocked here: no test reaches
the network. A send that fails is logged without the token and never reaches the poll loop.
"""
import logging
from datetime import datetime, timedelta, timezone

import pytest

import crypto
import ntfy_push
from events_fixture import Car

TOKEN = "tk_SECRET_9f8e7d"


class Fake:
    """urllib.request.urlopen as ntfy would answer it, recording every request."""

    def __init__(self, fail=None):
        self.requests, self.fail = [], fail

    def __call__(self, req, timeout=None):
        self.requests.append({"url": req.full_url, "body": req.data.decode(),
                              "headers": {k.lower(): v for k, v in req.header_items()},
                              "timeout": timeout})
        if self.fail:
            raise self.fail

        class R:
            status = 200
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return b"{}"
        return R()


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(ntfy_push.urllib.request, "urlopen", f)
    # The poller hands the request to a worker thread; here it is sent on the spot.
    monkeypatch.setattr(ntfy_push, "submit", lambda req: ntfy_push.post(req))
    return f


def caught_up(car):
    """A car whose history has been read through: the next change is a live one."""
    car.frame()
    car.frame()
    car.derive()
    car.derive()


def enable(car, topic="mate-test", groups="security,doors,windows,charging,climate,driving"):
    car.db.set_setting("ntfy_enabled", "1")
    car.db.set_setting("ntfy_topic", topic)
    if groups is not None:
        car.db.set_setting("ntfy_groups", groups)


def unlock(car):
    car.frame(**{"1298": 0})
    car.frame(**{"1298": 0})


# ── the poller side ───────────────────────────────────────────────────────────

def test_off_by_default_nothing_is_sent(tmp_path, fake):
    car = Car(tmp_path)
    caught_up(car)
    unlock(car)
    car.db.derive_events(car.vid, on_live=lambda ev: ntfy_push.notify(car.db, car.vid, ev))
    assert ("unlocked", 1) in [(k, s) for k, s, _ in car.events()], "the change was detected"
    assert fake.requests == []


def test_a_live_change_is_posted_to_the_topic(tmp_path, fake):
    car = Car(tmp_path)
    caught_up(car)
    enable(car)
    car.db.set_secret("ntfy_token", TOKEN)
    unlock(car)
    car.db.derive_events(car.vid, on_live=lambda ev: ntfy_push.notify(car.db, car.vid, ev))
    assert len(fake.requests) == 1, fake.requests
    r = fake.requests[0]
    assert r["url"] == "https://ntfy.sh/mate-test"
    assert r["body"] == "Unlocked"
    assert r["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert r["timeout"] and r["timeout"] <= 10


def test_the_message_is_in_the_installs_language(tmp_path, fake):
    car = Car(tmp_path)
    caught_up(car)
    enable(car)
    car.db.set_setting("language", "it")
    unlock(car)
    car.db.derive_events(car.vid, on_live=lambda ev: ntfy_push.notify(car.db, car.vid, ev))
    import json, pathlib
    it = json.loads((pathlib.Path(ntfy_push.__file__).resolve().parent.parent / "web" / "locales"
                     / "it.json").read_text())["translations"]
    assert fake.requests[0]["body"] == it["events_unlocked_on"]


def test_switched_on_with_no_group_chosen_nothing_is_sent(tmp_path, fake):
    """On a real car the six groups together came to about 24 messages a day (30 days of the test
    car's events, 03/12/2026): a channel that busy gets switched off. So no group is sent until the
    user ticks it."""
    car = Car(tmp_path)
    caught_up(car)
    enable(car, groups=None)
    unlock(car)
    car.db.derive_events(car.vid, on_live=lambda ev: ntfy_push.notify(car.db, car.vid, ev))
    assert fake.requests == []


def test_a_group_left_out_is_not_sent(tmp_path, fake):
    car = Car(tmp_path)
    caught_up(car)
    enable(car, groups="charging,climate")
    unlock(car)
    car.db.derive_events(car.vid, on_live=lambda ev: ntfy_push.notify(car.db, car.vid, ev))
    assert fake.requests == []


def test_the_history_read_back_is_not_sent(tmp_path, fake):
    """The first rounds read the history; a change found there happened long ago."""
    car = Car(tmp_path)
    enable(car)
    car.frame()
    car.frame()
    unlock(car)
    calls = []
    car.db.derive_events(car.vid, on_live=calls.append)
    assert ("unlocked", 1) in [(k, s) for k, s, _ in car.events()]
    assert calls == [], "the history batch is not live"
    assert fake.requests == []


def test_an_old_row_is_not_news(tmp_path, fake):
    car = Car(tmp_path)
    enable(car)
    old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    ntfy_push.notify(car.db, car.vid, [(car.vid, "unlocked", old, None, 1) + (None,) * 7])
    assert fake.requests == []
    now = datetime.now(timezone.utc).isoformat()
    ntfy_push.notify(car.db, car.vid, [(car.vid, "unlocked", now, None, 1) + (None,) * 7])
    assert len(fake.requests) == 1


def test_a_failed_send_does_not_raise_and_does_not_log_the_token(tmp_path, monkeypatch, caplog):
    car = Car(tmp_path)
    enable(car)
    car.db.set_secret("ntfy_token", TOKEN)
    monkeypatch.setattr(ntfy_push.urllib.request, "urlopen",
                        Fake(fail=OSError(f"refused with Bearer {TOKEN}")))
    monkeypatch.setattr(ntfy_push, "submit", lambda req: ntfy_push.post(req))
    caplog.set_level(logging.DEBUG)
    now = datetime.now(timezone.utc).isoformat()
    ntfy_push.notify(car.db, car.vid, [(car.vid, "unlocked", now, None, 1) + (None,) * 7])
    assert "ntfy" in caplog.text.lower(), "the failure is logged"
    assert TOKEN not in caplog.text


def test_a_notification_that_raises_does_not_stop_the_events(tmp_path):
    car = Car(tmp_path)
    caught_up(car)
    unlock(car)

    def boom(ev):
        raise RuntimeError("x")
    car.db.derive_events(car.vid, on_live=boom)      # must not raise
    assert ("unlocked", 1) in [(k, s) for k, s, _ in car.events()]


def test_the_worker_queue_never_blocks_the_poller(monkeypatch):
    """A server that hangs fills the queue; the poller drops what does not fit and goes on."""
    import threading
    import time
    gate, sent = threading.Event(), []
    monkeypatch.setattr(ntfy_push, "post", lambda req: (gate.wait(5), sent.append(req)))
    t0 = time.monotonic()
    for _ in range(ntfy_push.QUEUE_MAX + 20):
        ntfy_push.submit(ntfy_push.Request("https://ntfy.invalid", "t", "", "Mate", "x"))
    assert time.monotonic() - t0 < 1, "submit waited for the server"
    gate.set()
    ntfy_push._queue.join()            # every queued request handled by the fake before it is undone
    assert 0 < len(sent) <= ntfy_push.QUEUE_MAX + 1, "what did not fit was dropped, not retried"


def test_the_token_is_a_secret_encrypted_at_rest(tmp_path):
    car = Car(tmp_path)
    car.db.set_secret("ntfy_token", TOKEN)
    raw = car.db.get_setting("ntfy_token")
    assert raw != TOKEN and crypto.is_encrypted(raw)
    import db as D
    import db_reader
    assert "ntfy_token" in D.SECRET_KEYS and "ntfy_token" in db_reader.SECRET_KEYS


def test_the_poll_loop_passes_the_notifier():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parent.parent / "poller" / "main.py").read_text()
    assert "db.derive_events(ctx.vehicle_id, on_live=" in src


# ── the web side: Settings ────────────────────────────────────────────────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    from events_fixture import web
    car = Car(tmp_path)
    return car, web(car, monkeypatch)


def test_settings_save_and_validate(client):
    car, c = client
    r = c.post("/api/settings/ntfy", data={"ntfy_enabled": "1", "ntfy_server": "ftp://x",
                                          "ntfy_topic": "ok"})
    assert r.status_code == 400
    r = c.post("/api/settings/ntfy", data={"ntfy_enabled": "1", "ntfy_server": "https://ntfy.sh",
                                          "ntfy_topic": "bad topic/"})
    assert r.status_code == 400
    assert car.db.get_setting("ntfy_enabled", "0") == "0", "nothing saved from a refused form"
    r = c.post("/api/settings/ntfy", data={"ntfy_enabled": "1", "ntfy_server": "https://push.example.org/",
                                          "ntfy_topic": "my_car-1", "ntfy_token": TOKEN,
                                          "ntfy_groups": ["security", "charging", "nonsense"]})
    assert r.status_code == 200
    assert car.db.get_setting("ntfy_enabled") == "1"
    assert car.db.get_setting("ntfy_server") == "https://push.example.org"
    assert car.db.get_setting("ntfy_topic") == "my_car-1"
    assert car.db.get_setting("ntfy_groups") == "security,charging"
    assert car.db.get_secret("ntfy_token") == TOKEN
    page = c.get("/settings").text
    assert TOKEN not in page
    assert 'name="ntfy_topic"' in page
    # An empty token field keeps the stored one.
    c.post("/api/settings/ntfy", data={"ntfy_server": "https://push.example.org", "ntfy_topic": "my_car-1"})
    assert car.db.get_secret("ntfy_token") == TOKEN
    assert car.db.get_setting("ntfy_enabled") == "0"


def test_the_test_button_posts_one_message(client, monkeypatch):
    car, c = client
    f = Fake()
    monkeypatch.setattr(ntfy_push.urllib.request, "urlopen", f)
    car.db.set_secret("ntfy_token", TOKEN)
    r = c.post("/api/settings/ntfy/test", data={"ntfy_server": "https://ntfy.sh", "ntfy_topic": "mate-test"})
    assert r.status_code == 200
    assert len(f.requests) == 1
    assert f.requests[0]["url"] == "https://ntfy.sh/mate-test"
    assert f.requests[0]["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in r.text


def test_the_test_button_reports_a_failure_without_the_token(client, monkeypatch):
    car, c = client
    monkeypatch.setattr(ntfy_push.urllib.request, "urlopen", Fake(fail=OSError(f"no {TOKEN}")))
    car.db.set_secret("ntfy_token", TOKEN)
    r = c.post("/api/settings/ntfy/test", data={"ntfy_server": "https://ntfy.sh", "ntfy_topic": "mate-test"})
    assert r.status_code == 200
    assert TOKEN not in r.text
    assert "no" in r.text
