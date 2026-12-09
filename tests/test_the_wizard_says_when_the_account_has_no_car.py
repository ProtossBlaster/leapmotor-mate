"""An account that signs in but has no car is told apart from a refused login.

Signing in with an account the car is not shared to yet (or that the dealer has not linked the car
to) answered *Detect my car* with a bare "No vehicle found on this account", and the container log
showed only `POST /api/setup/detect-vehicle 400`: whoever runs Mate could not tell it from a refused
password without opening the browser's developer tools. The detection now flags it, the wizard says
what to do, and the reason of any failed detection is written to the log (never the credentials).
"""
import asyncio
import logging
import pathlib
import shutil
import subprocess

import pytest
from test_the_wizard_lets_a_two_car_account_finish import _rendered_script

import command_client

ROOT = pathlib.Path(__file__).resolve().parent.parent


class _SignsInWithNoCar:
    def __init__(self, **kw): pass
    def login(self): pass
    def get_vehicle_list(self): return []


class _Refused:
    def __init__(self, **kw): pass
    def login(self): raise RuntimeError("New API sign-in unavailable; stage=login; HTTP=200; API=302010108")


def test_an_account_with_no_car_is_flagged(monkeypatch):
    monkeypatch.setattr(command_client, "LeapmotorApiClient", _SignsInWithNoCar)
    result = command_client.detect_vehicle("synthetic-user", "synthetic-password", "1234")
    assert result["no_vehicle"] is True
    assert result["error"] == "No vehicle found on this account"


def test_a_refused_login_is_not_flagged_as_no_car(monkeypatch):
    monkeypatch.setattr(command_client, "LeapmotorApiClient", _Refused)
    assert "no_vehicle" not in command_client.detect_vehicle("synthetic-user", "synthetic-password", "1234")


def test_a_failed_detection_is_logged_without_the_credentials(monkeypatch, caplog):
    import main
    monkeypatch.setattr(command_client, "LeapmotorApiClient", _SignsInWithNoCar)

    class _Request:
        async def json(self):
            return {"user": "synthetic-user", "password": "synthetic-password", "pin": "1234"}

    with caplog.at_level(logging.WARNING, logger="mate.web"):
        response = asyncio.run(main.detect_vehicle_api(_Request()))
    assert response.status_code == 400
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "No vehicle found on this account" in logged
    assert "synthetic-password" not in logged and "synthetic-user" not in logged and "1234" not in logged


def test_the_wizard_says_what_to_do_when_the_account_has_no_car(tmp_path):
    """Run in node against the real script: see setup_wizard_detection_fails.cjs."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js required to run the wizard's own script")
    subprocess.run([node, str(ROOT / "tests/setup_wizard_detection_fails.cjs"),
                    str(_rendered_script(tmp_path)), "novehicle"], check=True)
