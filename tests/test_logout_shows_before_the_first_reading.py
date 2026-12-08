"""*Log out* and *Delete account* show also before Mate has read the car.

Both sat inside the vehicle card, drawn only when the database holds a car. An account whose car
was never read (the Overview stuck on «Waiting for first data») had no way to log out and set up
again: the setup page sends a finished setup away, and Settings had no button.
"""
import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("httpx", reason="Starlette TestClient needs httpx")

import db as D
import db_reader
import main
from starlette.testclient import TestClient


@pytest.fixture
def settings_page(tmp_path, monkeypatch):
    def make(with_car, env_user=None):
        db = str(tmp_path / f"{with_car}.db")
        c = D.Database(db)._conn
        for key, value in (("setup_complete", "1"), ("language", "en"), ("timezone", "UTC"),
                           ("leapmotor_user", "owner@example.com")):
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
        if with_car:
            c.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,'LVIN0000000000001','T03')")
        c.commit()
        c.close()
        monkeypatch.setattr(db_reader, "DB_PATH", db)
        monkeypatch.setattr(db_reader, "_current_vehicle_id", lambda: 1 if with_car else None)
        if env_user:
            monkeypatch.setenv("LEAPMOTOR_USER", env_user)
        else:
            monkeypatch.delenv("LEAPMOTOR_USER", raising=False)
        r = TestClient(main.app).get("/settings")
        assert r.status_code == 200, r.text
        return r.text
    return make


@pytest.mark.parametrize("with_car", [False, True])
def test_log_out_and_delete_account_show_with_and_without_a_car(settings_page, with_car):
    html = settings_page(with_car)
    assert 'hx-post="api/account/logout"' in html
    assert 'hx-post="api/account/factory-reset"' in html
    assert "owner@example.com" in html


def test_without_a_car_the_card_shows_no_car_rows_and_no_pin_form(settings_page):
    html = settings_page(False)
    assert "LVIN" not in html
    assert 'hx-post="api/settings/pin"' not in html


def test_with_a_car_the_card_keeps_its_rows_and_pin_form(settings_page):
    html = settings_page(True)
    assert "LVIN0000000000001" in html
    assert 'hx-post="api/settings/pin"' in html


def test_a_login_from_the_environment_still_has_no_log_out(settings_page):
    html = settings_page(False, env_user="owner@example.com")
    assert 'hx-post="api/account/logout"' not in html
