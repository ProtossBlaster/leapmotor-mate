"""A charge or climate schedule Mate could not read is not one the car has not got.

Without an answer from the cloud both cards said "No schedule" and showed their own defaults, with the
schedule switched off: pressing Save then switched off the schedule on the car. They now say it could not
be read, and Save waits until it has been.
"""
import json

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")
pytest.importorskip("playwright.sync_api", reason="needs playwright + `playwright install chromium`")

import command_client
import main
from starlette.testclient import TestClient
from test_the_commands_page_in_a_browser import browser, mate  # noqa: F401 — the served Mate and its Chromium

PLAN = {"chargeEnable": 1, "chargesoc": 83, "starttime": "23:30", "endtime": "06:00",
        "cycles": "1,1,1,1,1,1,1", "circulation": 1, "recharge": 0}
CLIMATE = {"on": "1", "mode": "hot", "circle": "in", "wshld": "1", "temperature": "32", "days": [1],
           "start_time": "2027-01-04 06:45:00", "set_id": "x"}


@pytest.mark.parametrize("path, reader, empty", [("charge", "get_charge_schedule", {}), ("climate", "get_climate_schedule", [])])
def test_not_read_and_not_there_are_two_answers(monkeypatch, path, reader, empty):
    client = TestClient(main.app)
    monkeypatch.setattr(command_client, reader, lambda: None)
    assert client.get(f"/api/{path}-schedule").status_code == 503
    monkeypatch.setattr(command_client, reader, lambda: empty)
    answer = client.get(f"/api/{path}-schedule")
    assert (answer.status_code, answer.json()) == (200, {})


@pytest.fixture
def card(mate, browser):  # noqa: F811
    """The Scheduling page with one card's schedule answered as the test says; "lost" is a dropped connection."""
    page = browser.new_page()
    answers = {"charge": {}, "climate": {}}

    def reply(which):
        def _reply(route):
            a = answers[which]
            if a == "lost":
                route.abort()
            else:
                route.fulfill(status=503 if a is None else 200, content_type="application/json", body=json.dumps(a or {}))
        return _reply
    for which in answers:
        page.route(f"**/api/{which}-schedule", reply(which))

    def _open(which, answer):
        answers[which] = answer
        page.goto(mate.url + "/scheduling")
        page.wait_for_timeout(400)
        k = {"charge": "cs", "climate": "cls"}[which]
        return lambda: (page.is_enabled(f"#{k}-save"), page.text_content(f"#{k}-summary")), page, answers
    yield _open
    page.close()


@pytest.mark.parametrize("answer", [None, "lost"])
@pytest.mark.parametrize("which, plan, reads", [("charge", PLAN, "23:30"), ("climate", CLIMATE, "06:45")])
def test_save_waits_until_the_schedule_has_been_read(card, which, plan, reads, answer):
    state, page, answers = card(which, answer)
    ready, line = state()
    assert not ready and "could not be read" in line
    answers[which] = plan
    page.click(f"#{'cs' if which == 'charge' else 'cls'}-summary button")
    page.wait_for_timeout(400)
    ready, line = state()
    assert ready and reads in line
    if which == "charge":                # a target that is not a multiple of five can be sent back as it is
        assert page.eval_on_selector("#cs-soc", "el => [el.value, el.validity.valid]") == ["83", True]


@pytest.mark.parametrize("which, says", [("charge", "No schedule"), ("climate", "No pre-conditioning scheduled")])
def test_a_car_without_a_schedule_can_be_given_its_first(card, which, says):
    ready, line = card(which, {})[0]()
    assert ready and says in line
