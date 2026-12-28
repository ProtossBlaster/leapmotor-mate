"""A prepare-car schedule written by the Android app no longer blocks every save and delete (#556).

A save or a delete sends the car's WHOLE list back (cmd 361 replaces it), and Mate checked every entry
of it against the form the iPhone app writes. The Android app (1.16.4) writes two things that form has
not got: `isHeat` in the seats, and an item switched off left in place with `enable: false`. So one such
entry refused the save of another one: «unsupported payload fields», or «preparation items must be
explicitly enabled». What the car already holds now goes back as the cloud gave it, as the app sends it;
what Mate writes itself is checked as before.

The same list read an item that is there as an item that is on: a mirror switched off in the app was
listed, and Edit ticked it.

And a list that could not be read is not an empty one: a save sent the new entry alone and a delete sent
nothing at all, which cleared every schedule off the car, and the page said «Schedule saved».
"""
import copy
import json
import logging
import re
import threading
from html import unescape

import pytest

pytest.importorskip("fastapi", reason="web/main.py needs fastapi (absent in the minimal CI env)")

import mate_api  # noqa: F401 — puts poller/mate_api_runtime on sys.path, as the poller process does
import api_v2_bridge as bridge
import command_client as cc
import main
from fastapi.testclient import TestClient
from leapmotor_cloud.mate_compat import MateAPIError
from leapmotor_cloud.transport import Response

VIN = "LFZB10TEST0000556"
ABILITIES = [6, 9, 10, 15, 19, 21, 38, 42, 43, 52]
AIR = {"circle": "in", "mode": "hot", "operate": "manual", "position": "all", "temperature": "32",
       "windlevel": "7", "wshld": "1", "enable": True}
SEATS = {"driver": "3", "copilot": "0", "left_rear": "0", "right_rear": "0", "enable": True}


def _entry(set_id, start, days, **items):
    return {"datacontent": items, "days": days, "enable": False, "set_id": set_id, "start_time": start}


# #556's two schedules, as the Android app writes them.
MORNING = _entry("morning", "2026-12-27 06:50:00", [0, 1, 2, 6], air_condition=AIR, seat_setting=SEATS,
                 steeringWheelHeatCtrl={"level": "2", "enable": True},
                 rearMirrorHeating={"value": "1", "enable": False})
EVENING = _entry("evening", "2026-12-28 19:54:00", [1, 2, 3, 4], seat_setting={**SEATS, "isHeat": True},
                 steeringWheelHeatCtrl={"level": "2", "enable": True},
                 rearMirrorHeating={"value": "2", "enable": True})


def _car(monkeypatch, on_the_car, rights="360,361"):
    """The web's own session on a real client whose cloud is a list: what is sent, and nothing leaves."""
    monkeypatch.setenv("TZ", "Europe/Brussels")
    monkeypatch.setattr(bridge, "encrypt_operate_password", lambda pw, token: "encrypted")
    api = object.__new__(bridge.NewAPIClient)
    api._mutex = threading.RLock()
    api.operation_password, api.token, api.last_new_command_receipt = "123456", "token", None
    api.login = lambda: None
    api.route = lambda vin: {"appRegion": "region", "appCenter": "center"}
    vehicle = bridge.Vehicle.from_dict(
        {"vin": VIN, "carType": "B10", "rudder": "left", "abilities": ABILITIES,
         "rightList": rights + ",170,180,301,320,370,440", "moduleRights": "200"}, True)
    api.get_vehicle_list = lambda: [vehicle]
    api._get_vehicle_raw_status = lambda v: {"data": {"signal": {
        "1": str(int(bridge.time.time() * 1000)), "1319": "0", "1258": "0"}}}
    api.get_prepare_car_schedule = lambda vin: copy.deepcopy(on_the_car)
    sent = []

    def wire(origin, path, body, **kwargs):
        if body.get("cmdid"):
            sent.append(json.loads(body["state"])["controls"])
        return {"code": 0}, Response(200, json.dumps({"code": 0, "data": None}).encode())
    api._wire = wire
    session = cc._session
    monkeypatch.setattr(session, "_api", api, raising=False)
    monkeypatch.setattr(session, "_connect", lambda: None)
    monkeypatch.setattr(session, "_target", lambda: vehicle)
    monkeypatch.setattr(session, "_use_pin_of", lambda vin: True)
    return api, sent


@pytest.fixture
def client():
    return TestClient(main.app)


FORM = {"start_time": "06:50", "days": ["0", "1", "2", "6"], "ac_mode": "heat", "ac_temperature": "32",
        "seat_driver": "heat", "seat_copilot": "off", "steering": "1", "mirror": "1"}


def _as_received(entry):
    return {k: v for k, v in entry.items() if k != "update_time"}


@pytest.mark.parametrize("edited, others", [
    ("morning", [EVENING]), ("evening", [MORNING]), ("", [MORNING, EVENING])])
def test_a_save_goes_through_beside_the_apps_own(client, monkeypatch, edited, others):
    _, sent = _car(monkeypatch, [MORNING, EVENING])
    answer = client.post("/api/prepare-car/schedule", data={**FORM, "set_id": edited})
    assert "✓" in answer.text, answer.text
    *kept, written = sent[0]
    assert [_as_received(e) for e in kept] == others
    assert written["datacontent"]["air_condition"] == AIR
    assert written["datacontent"]["rearMirrorHeating"] == {"value": "2", "enable": True}


@pytest.mark.parametrize("gone, left", [("evening", MORNING), ("morning", EVENING)])
def test_a_delete_goes_through_and_keeps_the_other_as_it_was(client, monkeypatch, gone, left):
    _, sent = _car(monkeypatch, [MORNING, EVENING])
    answer = client.post("/api/prepare-car/schedule/delete", data={"set_id": gone})
    assert "✓" in answer.text, answer.text
    assert [_as_received(e) for e in sent[0]] == [left]


def test_a_spent_one_time_entry_still_leaves_the_list(client, monkeypatch):
    # The cloud refuses the whole list for one of them (#116).
    _, sent = _car(monkeypatch, [_entry("once", "2020-01-01 12:00:00", [], air_condition=AIR), EVENING])
    answer = client.post("/api/prepare-car/schedule", data={**FORM, "set_id": ""})
    assert "✓" in answer.text, answer.text
    assert [_as_received(e) for e in sent[0][:-1]] == [EVENING]


def test_what_mate_writes_is_still_checked(monkeypatch):
    _, sent = _car(monkeypatch, [MORNING])
    ok, why = cc.set_prepare_car_schedule([MORNING], {**EVENING, "update_time": "1798000000000"})
    assert not ok and "unsupported payload fields" in why
    assert sent == []


def test_a_car_without_the_right_is_still_refused(monkeypatch):
    api, sent = _car(monkeypatch, [MORNING], rights="360")
    with pytest.raises(MateAPIError, match="361"):
        api._remote_control_raw(vin=VIN, cmd_id="361", cmd_content='{"controls":[]}',
                                action_label="prepare_car_alarm", received=[MORNING])
    assert sent == []


def test_the_log_keeps_what_the_app_wrote_and_not_whose_it_is(monkeypatch, caplog):
    place = {"address": "Home street 1", "addressname": "Home", "addresskey": "my home", "config": "0110",
             "latitude": "50.1", "longitude": "4.2", "linenum": "0", "enable": True}
    named = {**EVENING, "name": "Anna's car", "desc": "to school",
             "datacontent": {**EVENING["datacontent"], "syn_path": place}}
    _car(monkeypatch, [named])
    with caplog.at_level(logging.INFO, logger="mate.cloud"):
        ok, why = cc.set_prepare_car_schedule([named])
    assert ok, why
    line = next(r.getMessage() for r in caplog.records if "(361) sent" in r.getMessage())
    assert '"isHeat":true' in line
    for private in ("Home", "my home", "50.1", "4.2", "Anna", "school", "evening"):
        assert private not in line


def test_an_item_switched_off_in_the_app_is_neither_listed_nor_ticked(client, monkeypatch):
    _car(monkeypatch, [MORNING, EVENING])
    page = client.get("/api/prepare-car/schedules").text
    morning, evening = [json.loads(unescape(e)) for e in re.findall(r"data-entry='([^']*)'", page)]
    assert set(morning["datacontent"]) == {"air_condition", "seat_setting", "steeringWheelHeatCtrl"}
    assert evening == EVENING                         # everything on: as the car has it
    assert page.count(main.i18n.get_t("en")("prep_mirror")) == 1      # the evening's alone


@pytest.mark.parametrize("route, form", [("schedule", {**FORM, "set_id": ""}),
                                         ("schedule/delete", {"set_id": "evening"})])
def test_a_list_that_could_not_be_read_is_never_written_over(client, monkeypatch, route, form):
    api, sent = _car(monkeypatch, [MORNING, EVENING])
    monkeypatch.setattr(cc._session, "_reset", lambda *a, **k: None)

    def refused(vin):
        raise MateAPIError("Invalid schedule response")
    api.get_prepare_car_schedule = refused
    answer = client.post(f"/api/prepare-car/{route}", data=form)
    assert sent == []
    assert "✓" not in answer.text and main.i18n.get_t("en")("prep_unreadable") in unescape(answer.text)
    assert "HX-Trigger" not in answer.headers


def test_a_list_that_could_not_be_read_does_not_read_as_none(client, monkeypatch):
    t = main.i18n.get_t("en")
    monkeypatch.setattr(cc, "get_prepare_car_schedule", lambda: None)
    page = unescape(client.get("/api/prepare-car/schedules").text)
    assert t("prep_unreadable") in page and t("prep_no_sched") not in page
    monkeypatch.setattr(cc, "get_prepare_car_schedule", lambda: [])
    page = unescape(client.get("/api/prepare-car/schedules").text)
    assert t("prep_no_sched") in page and t("prep_unreadable") not in page


def test_the_first_entry_of_an_empty_list_is_saved(client, monkeypatch):
    _, sent = _car(monkeypatch, [])
    answer = client.post("/api/prepare-car/schedule", data={**FORM, "set_id": ""})
    assert "✓" in answer.text, answer.text
    assert len(sent[0]) == 1


def test_the_demo_has_no_schedules_rather_than_unreadable_ones(monkeypatch):
    import types

    import demo
    monkeypatch.setenv("MATE_DEMO", "1")
    cloud = types.SimpleNamespace(_session=types.SimpleNamespace(), get_prepare_car_schedule=lambda: None)
    demo.install(cloud)
    assert cloud.get_prepare_car_schedule() == []
