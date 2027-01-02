"""A command that failed says how: refused, lost on the way, or never sent.

Everything but the cloud's yes read "Sent, the car didn't confirm in time": a command the cloud had
refused, and one that had no answer at all. The code of a refusal never reached the page, nor the list
of commands the cloud says this car has not got.

Each case here goes the whole way, from what the connection gives back to the page and the log of
commands. Only the connection itself is replaced; nothing leaves for a car.
"""
import json
import sqlite3

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")

import mate_api  # noqa: F401 — puts poller/mate_api_runtime on sys.path
import command_client as cc
import db as D
import db_reader
import main
from leapmotor_cloud.cloud import GLOBAL_ORIGIN
from leapmotor_cloud.transport import Response, TransportError
from test_a_preparation_the_app_wrote_goes_back_as_it_came import VIN, _car

MAYBE = "The command may have been carried out."


@pytest.fixture
def press(tmp_path, monkeypatch):
    """Send one command over a connection that gives `reply`; the PIN check before it passes."""
    path = str(tmp_path / "t.db")
    D.Database(path).close()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    sent = []

    def _press(reply):
        api, _ = _car(monkeypatch, [])
        del api._wire
        api.route = lambda vin: {"appRegion": GLOBAL_ORIGIN, "appCenter": GLOBAL_ORIGIN}
        api._new_key, api.language, api.device_id, api.user_id = b"k", "en-GB", "device", "1"
        api.account_cert_file = api.account_key_file = "/none"
        api._audit = lambda *a: None
        api._invalidate_session = lambda token: None

        class Connection:
            def send(self, request, client_cert):
                if "operPwd" in request.url:
                    return Response(200, b'{"code":0}')
                sent.append(request.url)
                if isinstance(reply, Exception):
                    raise reply
                return Response(*reply)
        api._transport = Connection()
        ok, msg = cc.prepare_car_now(cc.build_prepare_bundle(steering=True))
        assert not ok and len(sent) == 1, "asked once, never repeated"
        con = sqlite3.connect(path)
        logged = con.execute("SELECT outcome, code FROM command_log").fetchall()
        con.close()
        return main._cmd_error_html(msg), logged
    return _press


@pytest.mark.parametrize("reply, outcome, code, said, maybe", [
    ((200, b'{"code":71}'), "rejected", "71", "✗ Rejected by the Leapmotor cloud (code 71)", False),
    ((200, b'{"code":-2,"result":-2}'), "rejected", "-2", "✗ Rejected by the Leapmotor cloud (code -2)", False),
    ((200, b'{"code":302002004}'), "session_expired", None, "✗ Rejected: the Leapmotor cloud session has expired", False),
    ((401, b"{}"), "session_expired", None, "✗ Rejected: the Leapmotor cloud session has expired", False),
    (TransportError("timeout"), "no_answer", None, "No response from the Leapmotor cloud", True),
    (TransportError("connection_reset"), "no_answer", None, "No response from the Leapmotor cloud", True),
    (TransportError("dns_failure"), "cloud_unreachable", None, "Not sent: Leapmotor cloud unreachable", False),
    ((500, b'{"code":5}'), "bad_answer", None, "Invalid response from the Leapmotor cloud", True),
    ((502, b"<html>"), "bad_answer", None, "Invalid response from the Leapmotor cloud", True),
    ((200, b'{"code":0,"result":3}'), "bad_answer", None, "Invalid response from the Leapmotor cloud", True),
    ((200, b'{"code":"71"}'), "rejected", "71", "✗ Rejected by the Leapmotor cloud (code 71)", False),
    *(((200, b'{"code":%s}' % code), "bad_answer", None, "Invalid response from the Leapmotor cloud", True)
      for code in (b"null", b"false", b'"abc"', b'"00"')),
], ids=["refused", "refused-twice", "session", "session-401", "timeout", "dropped", "no-dns", "server-error",
        "not-json", "two-codes", "code-as-text", "null", "false", "abc", "00"])
def test_what_came_back_is_what_is_said(press, reply, outcome, code, said, maybe):
    page, logged = press(reply)
    assert said in page and (MAYBE in page) is maybe
    assert logged == [(outcome, code)]


def test_a_refusal_reaches_the_list_of_what_the_car_has_not_got(press):
    press((200, b'{"code":40,"result":40}'))
    assert [str(x) for x in cc.last_cloud_refusal()] == [VIN, "40"]


def test_a_server_error_is_not_taken_for_a_refusal(press):
    press((500, json.dumps({"code": 40}).encode()))
    assert cc.last_cloud_refusal() is None


def test_a_connection_lost_before_the_command_sent_nothing(monkeypatch):
    def lost(*a, **k):
        raise TransportError("timeout")
    _car(monkeypatch, [])
    ok, msg = cc._session._execute_inner(lost)
    assert not ok and msg.outcome == "cloud_unreachable"


def test_events_names_the_code_and_an_older_row_goes_without():
    t = main.i18n.get_t("en")
    assert db_reader.command_outcome_text("rejected", 300, t, "71") == "rejected by the Leapmotor cloud (code 71)"
    assert db_reader.command_outcome_text("rejected", 300, t) == "rejected"
