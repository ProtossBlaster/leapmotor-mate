"""The add-on's port 4000 can have a password of its own.

As a Home Assistant add-on Mate had no login at all: the ingress authenticates whoever opens the panel.
But an owner who opens port 4000 in the add-on's configuration gets a second door, on the network and
without Home Assistant in front, and Settings → Access was hidden there: nothing could be set, and
anything on the network could send the car a command. The password now exists for the add-on too. It is
asked only of what does not come through the ingress; the panel never asks for it.
"""
import pytest

pytest.importorskip("fastapi", reason="web.main needs the production web dependencies")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

from starlette.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import main  # noqa: E402
import security  # noqa: E402
from events_fixture import Car, web  # noqa: E402

PASSWORD = "correct horse"
PORT = {"Host": "192.168.1.10:4000"}


@pytest.fixture
def add_on(tmp_path, monkeypatch):
    web(Car(tmp_path), monkeypatch)
    monkeypatch.delenv("MATE_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    monkeypatch.setattr(auth, "_fernet", None)
    monkeypatch.setattr(auth, "_fails", {})
    panel = TestClient(main.app, client=(security.INGRESS_PROXY, 50000), follow_redirects=False)
    port = TestClient(main.app, client=("192.168.1.20", 50000), headers=PORT, follow_redirects=False)
    return panel, port


def test_without_a_password_nothing_changes(add_on):
    panel, port = add_on
    assert panel.get("/settings").status_code == 200
    assert port.get("/settings").status_code == 200


def test_the_port_asks_and_the_panel_does_not(add_on):
    panel, port = add_on
    assert panel.post("/api/settings/password",
                      data={"password": PASSWORD, "password2": PASSWORD}).status_code == 204
    page = port.get("/settings")
    assert page.status_code in (302, 303, 307) and page.headers["location"] == "/login"
    assert port.post("/api/settings/currency", data={"currency": "USD"}).status_code == 401
    panel.cookies.clear()
    assert panel.get("/settings").status_code == 200
    assert panel.post("/api/settings/currency", data={"currency": "EUR"}).status_code != 401


def test_the_password_opens_the_port(add_on):
    _, port = add_on
    auth.set_password(PASSWORD)
    assert port.get("/login").status_code == 200
    assert port.post("/login", data={"password": "wrong horse"}).status_code == 401
    assert port.post("/login", data={"password": PASSWORD}).headers["location"] == "/"
    assert port.get("/settings").status_code == 200


def test_the_panel_has_no_login_and_no_logout(add_on):
    panel, port = add_on
    saved = panel.post("/api/settings/password", data={"password": PASSWORD, "password2": PASSWORD})
    assert "set-cookie" not in saved.headers       # it would land on Home Assistant's own address
    assert panel.get("/login").headers["location"] == "/"
    assert 'href="logout"' not in panel.get("/settings").text
    port.post("/login", data={"password": PASSWORD})
    assert 'href="logout"' in port.get("/settings").text


def test_a_lost_password_is_replaced_from_the_panel(add_on):
    panel, port = add_on
    auth.set_password(PASSWORD)
    panel.post("/api/settings/password", data={"password": "battery staple", "password2": "battery staple"})
    assert port.post("/login", data={"password": PASSWORD}).status_code == 401
    assert port.post("/login", data={"password": "battery staple"}).status_code == 303


def test_settings_speaks_of_the_port(add_on):
    panel, _ = add_on
    page = panel.get("/settings").text
    assert 'id="security"' in page and "port 4000" in page
    assert "MATE_AUTH_PASSWORD" not in page        # an add-on has no such variable to set
    auth.set_password(PASSWORD)
    page = panel.get("/settings").text
    assert "Port 4000 asks for the password" in page


def test_the_add_on_is_not_told_it_is_open(add_on):
    """Mate cannot see whether the port is open, and most add-ons leave it closed."""
    panel, _ = add_on
    assert auth.unprotected() is False
    assert 'id="auth-bar"' not in panel.get("/settings").text
