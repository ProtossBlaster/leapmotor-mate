"""Editing a scheduled preparation changes what the driver changed, and nothing else.

The page shows a part of what an entry holds, and a save wrote the whole entry anew from the form: to
move the time was to turn a seat from level 1 to 3, the cabin from 20 °C to 18 and the wheel from level I
to II, and to drop the key and the address of a destination set in the official app. The entry now starts
from the one on the car, read at the save, as the official app does it.
"""
import json
import re

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")

import main
from fastapi.testclient import TestClient
from test_a_preparation_the_app_wrote_goes_back_as_it_came import EVENING, _as_received, _car

AIR = {"circle": "out", "mode": "cold", "operate": "manual", "position": "all", "temperature": "20",
       "windlevel": "3", "wshld": "1", "enable": True}
SEATS = {"driver": "1", "copilot": "12", "left_rear": "0", "right_rear": "0", "enable": True}
PLACE = {"address": "Long Street 1", "addressname": "Work", "addresskey": "place-7",
         "latitude": "51.5", "longitude": "-0.1", "linenum": "0", "enable": True}
WHEEL = {"level": "1", "enable": True}
ALL = "air_condition ac_temperature driver copilot steeringWheelHeatCtrl rearMirrorHeating"


def _entry(**parts):
    return {"datacontent": parts, "days": [1], "enable": False, "set_id": "work", "name": "To work",
            "start_time": "2026-12-28 06:45:00"}


@pytest.fixture
def save(monkeypatch):
    """Save the form over `on_the_car` and give back what went out, or the page's answer when nothing did."""
    def _save(on_the_car, **form):
        _, sent = _car(monkeypatch, on_the_car)
        answer = TestClient(main.app).post("/api/prepare-car/schedule", data={
            "set_id": "work", "start_time": "07:15", "days": ["1", "2"], "ac_mode": "cool", "seat_driver": "heat",
            "seat_copilot": "vent", "steering": "1", **form})
        return sent[0] if sent else answer.text
    return _save


VENT = dict(_entry(air_condition={**AIR, "mode": "nohotcold"}), set_id="vent")
WORK = _entry(air_condition=AIR, seat_setting={**SEATS, "isHeat": True}, steeringWheelHeatCtrl=WHEEL, syn_path=PLACE,
              rearMirrorHeating={"value": "1", "enable": False})


def test_another_time_changes_the_time(save):
    *others, written = save([WORK, EVENING], keep=ALL)
    assert [_as_received(e) for e in others] == [EVENING]
    assert written["datacontent"] == {"air_condition": AIR, "seat_setting": SEATS, "steeringWheelHeatCtrl": WHEEL,
                                      "syn_path": PLACE}
    assert (written["start_time"][11:], written["days"], written["name"]) == ("07:15:00", [1, 2], "To work")
    assert written["enable"] is True                 # saving switches it on, as in the official app


def test_a_part_that_was_touched_is_the_forms(save):
    written = save([WORK], keep=ALL.replace("steeringWheelHeatCtrl ", ""))[-1]["datacontent"]
    assert written["steeringWheelHeatCtrl"]["level"] == "2"
    assert written["air_condition"] == AIR and written["seat_setting"] == SEATS


@pytest.mark.parametrize("touched, form, seats", [
    ("driver", {"seat_driver": "off"}, {"driver": "0"}), ("copilot", {"seat_copilot": "heat"}, {"copilot": "3"}),
    ("driver", {"seat_driver": "vent", "seat_copilot": "off"}, {"driver": "13"})])
def test_one_seat_leaves_the_other_at_its_level(save, touched, form, seats):
    written = save([WORK], keep=ALL.replace(touched + " ", ""), **form)[-1]["datacontent"]
    assert written["seat_setting"] == {**SEATS, **seats}


@pytest.mark.parametrize("on_the_car", [{}, {"seat_setting": {**SEATS, "enable": False}}], ids=["none", "switched off"])
@pytest.mark.parametrize("seat", ["driver", "copilot"])
def test_one_seat_can_be_added_to_an_entry_without_any(save, seat, on_the_car):
    other = {"driver": "copilot", "copilot": "driver"}[seat]
    written = save([_entry(air_condition=AIR, **on_the_car)], keep=ALL.replace(seat + " ", ""),
                   **{f"seat_{seat}": "heat", f"seat_{other}": "off"})[-1]["datacontent"]
    assert written["seat_setting"] == {"left_rear": "0", "right_rear": "0", other: "0", seat: "3", "enable": True}


def test_another_temperature_leaves_the_fan_and_the_air_intake(save):
    vent = {**AIR, "mode": "nohotcold", "windlevel": "2"}
    written = save([_entry(air_condition=vent)], keep=ALL.replace("ac_temperature ", ""), ac_mode="vent",
                   ac_temperature="23")[-1]["datacontent"]
    assert written["air_condition"] == {**vent, "temperature": "23"}


def test_an_ac_switched_on_elsewhere_meanwhile_stays_as_it_is(save):
    """The form was opened without one, and its free slider was moved."""
    written = save([_entry(air_condition=AIR, seat_setting=SEATS)], keep=ALL.replace("ac_temperature ", ""), ac_mode="off",
                   ac_temperature="23")[-1]["datacontent"]
    assert written == {"air_condition": AIR, "seat_setting": SEATS}


def test_both_seats_switched_off_go(save):
    written = save([WORK], keep="air_condition", seat_driver="off", seat_copilot="off")[-1]["datacontent"]
    assert "seat_setting" not in written


def test_a_part_switched_off_goes(save):
    written = save([WORK], keep=ALL.replace("air_condition ", ""), ac_mode="off")[-1]["datacontent"]
    assert "air_condition" not in written and written["seat_setting"] == SEATS


def test_an_entry_gone_from_the_car_is_not_written_back(save):
    assert "no longer on the car" in save([EVENING], keep=ALL)


@pytest.mark.parametrize("keep", [ALL, ALL.replace("driver ", ""), "air_condition"])
def test_what_mate_cannot_write_back_is_refused_rather_than_dropped(save, keep):
    heated = _entry(seat_setting={**SEATS, "left_rear": "3"})
    assert "rear-seat" in save([heated], keep=keep, seat_driver="off")


# ── The page ──────────────────────────────────────────────────────────────────
pytest.importorskip("playwright.sync_api", reason="needs playwright + `playwright install chromium`")
from test_the_commands_page_in_a_browser import browser, mate  # noqa: E402,F401


@pytest.fixture
def page(mate, browser, monkeypatch):  # noqa: F811
    """The Prepare page listing WORK, EVENING and VENT; what it posts is caught in `page.sent`."""
    _car(monkeypatch, [WORK, EVENING, VENT])
    listed = TestClient(main.app).get("/api/prepare-car/schedules").text
    page = browser.new_page()
    page.sent = []
    page.route("**/api/prepare-car/schedules", lambda r: r.fulfill(content_type="text/html", body=listed))

    def saved(route):
        page.sent.append(route.request.post_data)
        gone = re.search(r"set_id=([^&]*)", route.request.post_data)[1] if route.request.url.endswith("delete") else None
        route.fulfill(content_type="text/html", body="<span>✓</span>", headers={
            "HX-Trigger": json.dumps({"prepareCarSaved": {"gone": gone}}) if gone else "prepareCarSaved"})
    for path in ("schedule", "schedule/delete"):
        page.route(f"**/api/prepare-car/{path}", saved)
    page.goto(mate.url + "/prepare-car")
    page.wait_for_selector("#prep-list [data-entry]")
    yield page
    page.close()


def _field(page, name):
    return page.input_value(f'#prep-sched-form input[name="{name}"]')


def _edit(page, n):
    page.locator("#prep-list [data-entry]").nth(n).click()
    page.wait_for_timeout(100)


def test_the_page_names_the_parts_left_alone(page):
    _edit(page, 0)
    assert _field(page, "keep") == ALL
    page.fill('#prep-sched-form input[name="start_time"]', "07:15")
    page.locator('#prep-sched-form input[name="steering"] + span').click()
    assert _field(page, "keep") == ALL.replace("steeringWheelHeatCtrl ", "")
    _edit(page, 2)
    page.press('#prep-sched-form input[name="ac_temperature"]', "ArrowRight")
    assert (_field(page, "ac_temperature"), _field(page, "keep")) == ("21", ALL.replace("ac_temperature ", ""))


def test_the_form_shows_the_temperature_the_car_has(page):
    """Cooling picked here is 18 °C; the official app can set another."""
    shown = lambda: page.text_content('#prep-sched-form input[name="ac_temperature"] + span')
    _edit(page, 0)
    assert shown() == "20°C"
    page.locator('#prep-sched-form input[name="ac_mode"][value="heat"] + span').click()
    assert shown() == "32°C"


def test_a_new_preparation_after_an_edit_takes_nothing_from_it(page):
    _edit(page, 0)
    page.click("#prep-sch-cancel")
    assert (_field(page, "set_id"), _field(page, "keep")) == ("", "")


@pytest.mark.parametrize("deleted, left", [(1, "work"), (0, "")])
def test_deleting_another_entry_leaves_the_one_being_edited(page, deleted, left):
    _edit(page, 0)
    page.locator('#prep-list form button').nth(deleted).click()
    page.wait_for_timeout(200)
    page.keyboard.press("Enter")                     # the in-app "are you sure?"
    page.wait_for_timeout(400)
    assert len(page.sent) == 1 and _field(page, "set_id") == left
