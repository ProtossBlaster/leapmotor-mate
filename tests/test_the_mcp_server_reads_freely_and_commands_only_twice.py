"""Settings → MCP server (web/mcp_server.py, POST /mcp).

  * off by default: /mcp answers 404 until switched on;
  * the bearer token is the login — none or a wrong one is 401, the browser cookie is not needed;
  * the protocol: initialize, tools/list, tools/call, notifications get no answer;
  * reading needs nothing more, but a command needs its own switch AND two calls: the first only
    returns a one-time code, only the second with that code sends — and a used, foreign or expired
    code sends nothing;
  * commands the car accepts without acting on them (sentry, battery-preheat-off) are never offered.
"""
import json

import pytest

import mcp_server


def _env(store, sent):
    class DB:
        @staticmethod
        def get_setting(k, d=""):
            return store.get(k, d)
    return {"db_reader": DB, "command_client": None,
            "available_commands": lambda: ["lock", "find_car", "seat_heat_driver", "windows", "sunshade"],
            "run_command": lambda n, lvl=None: sent.append(n if lvl is None else (n, lvl)) or {"ok": True},
            "window_stops": lambda: [0, 20, 50, 100]}


def _call(env, name, args=None, mid=1):
    r = mcp_server.handle({"jsonrpc": "2.0", "id": mid, "method": "tools/call",
                           "params": {"name": name, "arguments": args or {}}}, env, "test")
    return json.loads(r["result"]["content"][0]["text"]), r["result"]["isError"]


def test_initialize_and_tools_list():
    env = _env({}, [])
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-03-26"}}, env, "9.9")
    assert r["result"]["protocolVersion"] == "2025-03-26"
    assert r["result"]["serverInfo"]["version"] == "9.9"
    assert mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, env, "x") is None
    names = {t["name"] for t in mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                                  env, "x")["result"]["tools"]}
    assert {"vehicle_status", "list_trips", "list_charges", "send_command"} <= names
    send = next(t for t in mcp_server.tools_list() if t["name"] == "send_command")
    assert send["annotations"]["destructiveHint"] is True


def test_a_command_is_refused_while_commands_are_off():
    sent = []
    data, err = _call(_env({}, sent), "send_command", {"name": "lock"})
    assert err and not sent


def test_a_command_takes_two_calls_and_the_code_is_single_use():
    sent = []
    env = _env({"mcp_commands_enabled": "1"}, sent)
    first, err = _call(env, "send_command", {"name": "lock"})
    assert not err and first["needs_confirmation"] and not sent
    code = first["confirmation_code"]
    second, _ = _call(env, "send_command", {"name": "lock", "confirmation_code": code})
    assert second["sent"] and sent == ["lock"]
    again, err = _call(env, "send_command", {"name": "lock", "confirmation_code": code})
    assert err and sent == ["lock"]                      # used up


def test_a_code_for_one_command_does_not_send_another(monkeypatch):
    sent = []
    env = _env({"mcp_commands_enabled": "1"}, sent)
    code = _call(env, "send_command", {"name": "find_car"})[0]["confirmation_code"]
    _, err = _call(env, "send_command", {"name": "lock", "confirmation_code": code})
    assert err and not sent
    code = _call(env, "send_command", {"name": "lock"})[0]["confirmation_code"]
    monkeypatch.setattr(mcp_server.time, "time", lambda: 10 ** 12)          # far past the 2 minutes
    _, err = _call(env, "send_command", {"name": "lock", "confirmation_code": code})
    assert err and not sent


def test_an_unknown_command_is_refused():
    _, err = _call(_env({"mcp_commands_enabled": "1"}, []), "send_command", {"name": "sentry_on"})
    assert err


def test_the_token_is_compared_exactly():
    get = {"mcp_token": "abc"}.get
    assert mcp_server.authorized("Bearer abc", lambda k, d="": get(k, d))
    assert not mcp_server.authorized("Bearer abd", lambda k, d="": get(k, d))
    assert not mcp_server.authorized("abc", lambda k, d="": get(k, d))
    assert not mcp_server.authorized("Bearer abc", lambda k, d="": d)       # no token stored


# ── Through the web server ───────────────────────────────────────────────────────────────────────
fastapi = pytest.importorskip("fastapi", reason="web/main.py needs fastapi")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")


@pytest.fixture
def client(tmp_path, monkeypatch):
    import db as D
    import db_reader
    import main
    from starlette.testclient import TestClient
    D.Database(str(tmp_path / "m.db"))
    monkeypatch.setattr(db_reader, "DB_PATH", str(tmp_path / "m.db"))
    db_reader.set_setting("setup_complete", "1")
    return db_reader, main, TestClient(main.app)


def _post(c, body, token=None):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    return c.post("/mcp", json=body, headers=h)


def test_off_by_default_then_token_gated(client):
    db_reader, main, c = client
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    assert _post(c, init).status_code == 404
    db_reader.set_setting("mcp_enabled", "1")
    db_reader.set_setting("mcp_token", "t0k3n")
    assert _post(c, init).status_code == 401
    assert _post(c, init, "wrong").status_code == 401
    r = _post(c, init, "t0k3n")
    assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "leapmotor-mate"
    assert _post(c, {"jsonrpc": "2.0", "method": "notifications/initialized"}, "t0k3n").status_code == 202


def test_reading_works_and_staged_commands_are_never_offered(client):
    db_reader, main, c = client
    db_reader.set_setting("mcp_enabled", "1")
    db_reader.set_setting("mcp_token", "t")
    r = _post(c, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                  "params": {"name": "list_trips", "arguments": {"limit": 5}}}, "t")
    assert r.status_code == 200 and not r.json()["result"]["isError"], r.text
    assert json.loads(r.json()["result"]["content"][0]["text"]) == {"trips": []}
    for staged in ("sentry_on", "sentry_off", "battery_preheat_off"):
        assert staged not in main._mcp_available_commands()


# ── Levels, positions and checking that the car did it ───────────────────────────────────────────

def test_a_seat_level_is_sent_and_bound_to_its_code():
    sent = []
    env = _env({"mcp_commands_enabled": "1"}, sent)
    code = _call(env, "send_command", {"name": "seat_heat_driver", "level": 1})[0]["confirmation_code"]
    _, err = _call(env, "send_command", {"name": "seat_heat_driver", "level": 3, "confirmation_code": code})
    assert err and not sent                                  # a code for level 1 does not send level 3
    code = _call(env, "send_command", {"name": "seat_heat_driver", "level": 1})[0]["confirmation_code"]
    out, err = _call(env, "send_command", {"name": "seat_heat_driver", "level": 1,
                                           "confirmation_code": code, "wait_for_car": False})
    assert not err and sent == [("seat_heat_driver", 1)]
    _, err = _call(env, "send_command", {"name": "seat_heat_driver", "level": 7})
    assert err


def test_positions_snap_to_what_the_car_can_do():
    env = {**_env({"mcp_commands_enabled": "1"}, []), "risky_allowed": True}
    first, _ = _call(env, "send_command", {"name": "windows", "percent": 56})
    assert first["percent_sent"] == 50
    first, _ = _call(env, "send_command", {"name": "sunshade", "percent": 33.3})
    assert first["percent_sent"] == 0 and "note_position" in first      # the shade: closed or open only
    first, _ = _call(env, "send_command", {"name": "sunshade", "percent": 60})
    assert first["percent_sent"] == 100
    assert mcp_server.snap_percent("windows", 10, [0, 20, 50, 100]) == 0     # a tie goes to the lower
    assert mcp_server.snap_percent("sunshade", 100) == 100


def test_the_check_waits_for_a_reading_newer_than_the_command():
    """The optimistic value written right after a command must not confirm it: only a frame the car
    sent after the command counts."""
    sent_at = 1000.0
    readings = iter([
        (990.0, {}, {"seat_heat_driver": 2}),     # older frame, already showing the optimistic 2
        (1010.0, {}, {"seat_heat_driver": 0}),    # the car's first answer: not yet
        (1015.0, {}, {"seat_heat_driver": 2}),    # now it is
    ])
    clock = iter(range(0, 1000, 5))
    res = mcp_server.verify("seat_heat_driver", 2, sent_at, lambda: next(readings),
                            sleep=lambda s: None, clock=lambda: next(clock))
    assert res["verified"] is True and res["observed"] == {"seat_heat_driver": 2}


def test_a_car_that_never_answers_is_reported_not_confirmed():
    clock = iter(range(0, 10000, 5))
    res = mcp_server.verify("lock", None, 1000.0, lambda: (900.0, {"is_locked": 1}, {}),
                            sleep=lambda s: None, clock=lambda: next(clock))
    assert res["verified"] is False


def test_a_command_with_nothing_to_read_back_says_so():
    res = mcp_server.verify("find_car", None, 0, lambda: (1, {}, {}))
    assert res["verified"] is None


def test_the_shade_counts_as_moved_near_the_asked_position():
    ok = mcp_server.expectation("sunshade", 30)[0][2]
    assert ok(28) and ok(40) and not ok(100) and not ok(0)
    closed = mcp_server.expectation("sunshade", 0)[0][2]
    assert closed(0) and not closed(5)


def test_a_timed_shade_keeps_its_percent():
    assert mcp_server.snap_percent("sunshade", 33.3, shade_timed=True) == 35
    assert mcp_server.snap_percent("sunshade", 33.3, shade_timed=False) == 0


# ── Security fixes (review, 20. 12. 2026) ─────────────────────────────────────────────────────────

def test_opening_the_car_needs_its_own_switch_on_mcp():
    sent = []
    env = _env({"mcp_commands_enabled": "1"}, sent)
    env["available_commands"] = lambda: ["lock", "unlock", "windows", "unlock_charger"]
    for name, args in (("unlock", {}), ("unlock_charger", {}), ("windows", {"percent": 50})):
        out, err = _call(env, "send_command", {"name": name, **args})
        assert err and "confirmation_code" not in out, name
    out, err = _call(env, "send_command", {"name": "windows", "percent": 0})    # closing is not opening
    assert not err and out["confirmation_code"]
    env["risky_allowed"] = True
    out, err = _call(env, "send_command", {"name": "unlock"})
    assert not err and out["confirmation_code"] and not sent


def test_a_command_the_car_already_shows_is_not_sent():
    """The command endpoint toggles: "A/C on" sent to a car whose A/C is on would switch it off."""
    sent = []
    env = _env({"mcp_commands_enabled": "1"}, sent)
    env["read_state"] = lambda: (1000.0, {"is_locked": True}, {})
    out, err = _call(env, "send_command", {"name": "lock"})
    assert out.get("already") and "confirmation_code" not in out and not sent


def test_only_a_hash_of_the_token_is_kept():
    store = {"mcp_token": "plain"}
    get, put = (lambda k, d="": store.get(k, d)), store.__setitem__
    assert mcp_server.authorized("Bearer plain", get, put)
    assert store["mcp_token"] == "" and store["mcp_token_hash"] == mcp_server.token_hash("plain")
    assert mcp_server.authorized("Bearer plain", get, put)
    assert not mcp_server.authorized("Bearer other", get, put)


def test_a_bad_params_value_is_a_jsonrpc_error_not_a_crash():
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": [1]},
                          _env({}, []), "test")
    assert r["error"]["code"] == -32602


def test_a_shade_near_but_not_at_the_target_is_still_moved():
    env = _env({"mcp_commands_enabled": "1"}, [])
    env.update(shade_timed=True, read_state=lambda: (1000.0, {"sunshade_pct": 65, "windows_open": 1}, {}))
    out, _ = _call(env, "send_command", {"name": "sunshade", "percent": 50})
    assert out.get("confirmation_code") and not out.get("already")
    env["risky_allowed"] = True
    out, _ = _call(env, "send_command", {"name": "windows", "percent": 50})
    assert out.get("confirmation_code")
    env["read_state"] = lambda: (1000.0, {"sunshade_pct": 50}, {})
    out, _ = _call(env, "send_command", {"name": "sunshade", "percent": 50})
    assert out.get("already")


def test_a_timed_shade_answers_at_once_and_moves_in_the_background():
    env = _env({"mcp_commands_enabled": "1"}, [])
    env.update(shade_timed=True, read_state=lambda: (1000.0, {"sunshade_pct": 0}, {}),
               run_command=lambda n, lvl=None: {"ok": True, "moved": True, "background": True, "target": lvl})
    code = _call(env, "send_command", {"name": "sunshade", "percent": 40})[0]["confirmation_code"]
    out, err = _call(env, "send_command", {"name": "sunshade", "percent": 40, "confirmation_code": code})
    assert not err and out["sent"] and out["moving"] and out["verified"] is None
