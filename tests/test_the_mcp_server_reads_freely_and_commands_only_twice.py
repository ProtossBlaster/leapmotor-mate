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
            "available_commands": lambda: ["lock", "find_car"],
            "run_command": lambda n: sent.append(n) or {"ok": True}}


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
