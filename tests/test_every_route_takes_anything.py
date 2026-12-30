"""Every route of the app, sent in every field what nobody planned for.

Whatever comes in, the answer is an answer and not a crash, and none of it comes back as markup: a form can carry a
script, and so can the message of a cloud, a broker or a Home Assistant that refuses what the form asked for.
"""
import re

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")

import whole_app  # noqa: E402

HOSTILE = "é'\"><mate-was-here>"
# These end the process, or put another database in place of this one.
NOT_SENT = re.compile(r"demo/|factory-reset|desktop-remove|import/database|account/logout|auto-backup/run|/setup|application-bundle")


class Refusal(Exception):
    def __str__(self):
        return HOSTILE


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The app, its outside world answering every call with a refusal that carries markup."""
    import command_client
    import ha_client
    import httpx
    import main
    path = whole_app.demo(tmp_path)
    client = whole_app.web(path, monkeypatch)
    monkeypatch.setattr(main, "_restart_container", lambda: None)
    monkeypatch.setattr(command_client._session, "execute", lambda *a, **k: (False, HOSTILE))

    def refuse(*a, **k):
        raise Refusal
    monkeypatch.setattr(ha_client.urllib.request, "urlopen", refuse)
    assert httpx                                             # the test client's own calls do not go through urllib
    return client, path


def _routes(client, method):
    """The addresses of each route; of one that takes a number, for a low one and for one that no row has."""
    for route in client.app.routes:
        if method in (getattr(route, "methods", None) or ()) and not NOT_SENT.search(route.path):
            for number in ("1", "999999") if "{" in route.path else ("1",):
                yield re.sub(r"\{(\w+)\}", lambda m: number if m.group(1).endswith("id") else "lock", route.path)


def _wrong(answer):
    if answer.status_code >= 500:
        return f"answers {answer.status_code}"
    if "html" in answer.headers.get("content-type", "") and "mate-was-here" in whole_app.read(answer.text).tags:
        return "puts what it was sent on the page as markup"


@pytest.mark.parametrize("value", [HOSTILE, ""])
def test_no_form_crashes_a_route_or_comes_back_as_markup(app, value):
    client, _ = app
    form = dict.fromkeys(whole_app.form_fields(), value)
    wrong = [f"POST {p}: {w}" for p in _routes(client, "POST") if (w := _wrong(client.post(p, data=form, follow_redirects=False)))]
    assert not wrong, f"every field sent as {value!r}:\n" + "\n".join(wrong)


@pytest.mark.parametrize("value", [HOSTILE, ""])
def test_no_address_crashes_a_route_or_comes_back_as_markup(app, value):
    client, _ = app
    query = dict.fromkeys(whole_app.form_fields(), value)
    wrong = [f"GET {p}: {w}" for p in _routes(client, "GET") if not whole_app.NOT_A_PAGE.search(p) and p != "/healthz"
             and p != "/api/debug/signals" and (w := _wrong(client.get(p, params=query, follow_redirects=False)))]
    assert not wrong, f"every parameter sent as {value!r}:\n" + "\n".join(wrong)


@pytest.mark.parametrize("edit, sent", [("type", {"location_type": "HOME"}), ("cost", {"cost": "5"}), ("free", {"is_free": "1"}),
                                        ("gross-kwh", {"gross_kwh": "20"}), ("solar-kwh", {"solar_kwh": "3"})])
def test_an_edit_of_a_charge_that_is_gone_finds_none(app, edit, sent):
    """Deleted in another tab. The sweep above sends no value that an edit accepts."""
    assert app[0].post(f"/api/charges/999999/{edit}", data=sent).status_code == 404
