"""A car left on in Park, standing still, can be locked (D#507).

@RickvDijk's B10 on 5.4.1, 1 December 2026 (his discussion and bundle): he parked and got out, the car
stayed on (ON3, READY, climate running), unlocked, in P at 0 km/h. Mate refused Lock at 15:37:17 with
`vehicle_operating_state_blocks_command`; the official app locked it at 15:38:37 (measured by the reporter).

Before every command the bridge reads the car's last frame and refuses anything but the configuration
commands while the car moves or is in ON3. Lock — cmd 110 with value `lock`, and nothing else — now goes
through ON3 when that frame is fresh (taken within the last minute), says speed exactly 0 and says gear P
(signal 1010 = 0; a T03 sends it by name, `gearStatus`). A frame without a gear or without a speed is
refused as before: Mate's poller writes "P" when the gear is missing, so a P on screen is not a P read.
Unlock, and every other command, is refused in ON3 exactly as before.
"""
import json
import threading

import pytest

import mate_api  # noqa: F401 — puts vendor/ and mate_api_runtime/ on sys.path
import api_v2_bridge as bridge
from leapmotor_cloud.transport import Response

VIN = 'LFZB10TEST00000001'
LOCK = ('110', '{"value":"lock"}')
UNLOCK = ('110', '{"value":"unlock"}')
FIND_CAR = ('120', '{"value":"true"}')
BLOCKED = 'vehicle_operating_state_blocks_command'


def _now_ms(seconds_ago=0):
    return str(int((bridge.time.time() - seconds_ago) * 1000))


def _api(monkeypatch, data):
    api = object.__new__(bridge.NewAPIClient)
    api._mutex = threading.RLock()
    api.operation_password = '123456'
    api.token = 'token'
    api.login = lambda: None
    api.route = lambda vin: {'appRegion': 'region', 'appCenter': 'center'}
    vehicle = bridge.Vehicle.from_dict({'vin': VIN, 'carType': 'B10', 'abilities': [10, 11]}, False)
    api.get_vehicle_list = lambda: [vehicle]
    api._get_vehicle_raw_status = lambda v: {'data': data}
    sent = []

    def wire(origin, path, body, **kwargs):
        sent.append((path, body))
        return {'code': 0}, Response(200, json.dumps(
            {'code': 0, 'data': {'eventId': 'synthetic', 'timeout': 30}}).encode())
    api._wire = wire
    monkeypatch.setattr(bridge, 'encrypt_operate_password', lambda pw, token: 'encrypted')
    return api, sent


def _send(api, command):
    cmd_id, content = command
    return api._remote_control_raw(vin=VIN, cmd_id=cmd_id, cmd_content=content, action_label='test')


def _left_on_in_park(**change):
    """B10 frame: fresh, ON3 on, 0 km/h, gear P. `None` removes a signal."""
    signal = {'1': _now_ms(), '1319': '0', '1258': '1', '1010': '0'}
    signal.update(change)
    return {'signal': {k: v for k, v in signal.items() if v is not None}}


def _sent_commands(sent):
    return [body for path, body in sent if 'appremotectl' in path]


def test_lock_reaches_the_car_left_on_in_park(monkeypatch):
    api, sent = _api(monkeypatch, _left_on_in_park())
    _send(api, LOCK)
    command = _sent_commands(sent)
    assert command and command[0]['cmdid'] == '110'
    assert json.loads(command[0]['state']) == {'value': 'lock'}
    assert api.last_new_command_receipt.outcome == 'accepted'


@pytest.mark.parametrize('change', [
    {'1010': '1'}, {'1010': '2'}, {'1010': '3'},          # R, N, D
    {'1319': '5'},                                        # moving
    {'1010': None},                                       # no gear in the frame
    {'1319': None},                                       # no speed in the frame
    {'1': _now_ms(seconds_ago=600)},                      # frame ten minutes old
    {'1': None},                                          # no time
    {'1': '0'},                                           # invalid time
], ids=['R', 'N', 'D', 'moving', 'gear_absent', 'speed_absent', 'stale', 'no_time', 'invalid_time'])
def test_lock_is_still_refused_when_park_and_standstill_are_not_read(monkeypatch, change):
    api, sent = _api(monkeypatch, _left_on_in_park(**change))
    with pytest.raises(bridge.LeapmotorApiError, match='Command not sent'):
        _send(api, LOCK)
    assert not _sent_commands(sent)


@pytest.mark.parametrize('command', [UNLOCK, FIND_CAR], ids=['unlock', 'find_car'])
def test_other_commands_are_still_refused_in_on3_and_park(monkeypatch, command):
    api, sent = _api(monkeypatch, _left_on_in_park())
    with pytest.raises(bridge.LeapmotorApiError, match=BLOCKED):
        _send(api, command)
    assert not _sent_commands(sent)


def test_a_t03_left_on_in_park_is_read_by_name(monkeypatch):
    """A T03 sends the gear as `gearStatus`: 0 in @DJ-Elo-Ostfriesland's parked frame (#368)."""
    frame = {'collectTimeMs': int(_now_ms()), 'speed': 0, 'bcmKeyPositionOn3': True, 'gearStatus': 0}
    api, sent = _api(monkeypatch, frame)
    _send(api, LOCK)
    assert _sent_commands(sent)


@pytest.mark.parametrize('gear', [3, None, False], ids=['D', 'absent', 'bool'])
def test_a_t03_left_on_without_park_is_refused(monkeypatch, gear):
    frame = {'collectTimeMs': int(_now_ms()), 'speed': 0, 'bcmKeyPositionOn3': True, 'gearStatus': gear}
    api, sent = _api(monkeypatch, {k: v for k, v in frame.items() if v is not None})
    with pytest.raises(bridge.LeapmotorApiError, match=BLOCKED):
        _send(api, LOCK)
    assert not _sent_commands(sent)
