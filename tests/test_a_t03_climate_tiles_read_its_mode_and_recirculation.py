"""A T03's climate tiles must show the mode and the recirculation the car reports — GitHub #510.

The tiles light from signal 3713 (climate mode: 0 auto / 1 cool / 3 heat / 4 vent) and 1943
(recirculation: 1 = recirculate / 0 = fresh air). A B10/C10 sends them as numeric ids. The T03 sends
named fields, and the adapter that rebuilds the numeric dict looked for `climateMode` and
`recirculationMode` — names the T03 never sends. So on every T03 the Cool / Heat / Vent tiles stayed
"Off" and the recirculation tile stayed locked, whatever the car was doing.

Measured by the reporter on a T03 (02/12/2026, each field changed alone via cmd 170, unfiltered
read-back every 5 s): the T03 reports the mode as `acCoolingAndHeating` — 1 after `mode=cold`,
0 after `mode=nohotcold`, 2 after `mode=hot` — and the recirculation as `acCircleMode`, true after
`circle=in`, false after `circle=out`. Those values are translated here to the encoding the rest of
Mate already reads for 3713 / 1943. A value outside the measured ones stays ABSENT, never a guess.
"""
import json

import client
import command_client as cc
import db as D
import db_reader


def _t03(**fields) -> dict:
    """The `data` block of a T03 status: named fields at the top level, no `signal`."""
    return {"soc": 70, "gearStatus": 0, "speed": 0.0, "acSwitch": True, "acSetting": 22,
            "acAirVolume": 4, **fields}


# ── the adapter: T03 values → the 3713 / 1943 encoding ─────────────────────────────────────────

def test_the_poller_reads_the_t03_mode_in_mates_encoding():
    for t03, mate in ((1, 1), (2, 3), (0, 4)):   # cold→cool, hot→heat, nohotcold→vent
        vd = client._parse_signal("VIN510", client._named_fields_to_signal(_t03(acCoolingAndHeating=t03)))
        assert vd.climate_mode == mate, (t03, vd.climate_mode)


def test_the_poller_reads_the_t03_recirculation():
    on = client._parse_signal("VIN510", client._named_fields_to_signal(_t03(acCircleMode=True)))
    off = client._parse_signal("VIN510", client._named_fields_to_signal(_t03(acCircleMode=False)))
    assert (on.recirculation, off.recirculation) == (True, False)
    assert client._named_fields_to_signal(_t03(acCircleMode=True))["1943"] == 1
    assert client._named_fields_to_signal(_t03(acCircleMode=False))["1943"] == 0


def test_a_mode_the_car_did_not_send_stays_unknown():
    """Absent is not zero: no field, or a value nobody measured, leaves 3713 out — not 0 (AUTO)."""
    assert "3713" not in client._named_fields_to_signal(_t03())
    assert "3713" not in client._named_fields_to_signal(_t03(acCoolingAndHeating=5))
    assert "3713" not in client._named_fields_to_signal(_t03(acCoolingAndHeating=True))
    assert "1943" not in client._named_fields_to_signal(_t03())
    assert "1943" not in client._named_fields_to_signal(_t03(acCircleMode="in"))
    assert client._parse_signal("VIN510", client._named_fields_to_signal(_t03())).climate_mode is None


def test_a_named_climate_mode_still_wins():
    """If a response ever carries `climateMode` itself, it is already in Mate's encoding."""
    sig = client._named_fields_to_signal(_t03(climateMode=0, acCoolingAndHeating=1,
                                              recirculationMode=0, acCircleMode=True))
    assert (sig["3713"], sig["1943"]) == (0, 0)


def test_the_two_copies_of_the_adapter_agree():
    for f in ({"acCoolingAndHeating": 0, "acCircleMode": True},
              {"acCoolingAndHeating": 1, "acCircleMode": False},
              {"acCoolingAndHeating": 2}, {"acCoolingAndHeating": 7}, {}):
        assert client._named_fields_to_signal(_t03(**f)) == cc._named_fields_to_signal(_t03(**f))


# ── the web: what the tiles read ───────────────────────────────────────────────────────────────

def _web_db(tmp_path, monkeypatch):
    path = str(tmp_path / "t03.db")
    db = D.Database(path)
    db._conn.execute("INSERT INTO vehicles (id, vin, car_type) VALUES (1,'VIN510','T03')")
    db._conn.commit()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    return path


def test_the_refresh_button_stores_what_lights_the_vent_and_recirculation_tiles(tmp_path, monkeypatch):
    _web_db(tmp_path, monkeypatch)
    db_reader.save_fresh_signals(cc._named_fields_to_signal(_t03(acCoolingAndHeating=0, acCircleMode=True)))
    st = db_reader.get_latest_status()
    assert st["climate_on"] and st["climate_mode"] == 4 and st["climate_venting"] is True
    assert st["recirculation"] == 1


def test_the_refresh_button_stores_heat_and_fresh_air(tmp_path, monkeypatch):
    _web_db(tmp_path, monkeypatch)
    db_reader.save_fresh_signals(cc._named_fields_to_signal(_t03(acCoolingAndHeating=2, acCircleMode=False)))
    st = db_reader.get_latest_status()
    assert st["climate_mode"] == 3 and st["recirculation"] == 0


# ── the tile actions, now that they read a real state ──────────────────────────────────────────

class _FakeApi:
    def __init__(self): self.calls = []
    def _remote_control(self, *, vin, action, cmd_content):
        self.calls.append((action, json.loads(cmd_content)))
        return {"code": 0}


class _FakeSession:
    def __init__(self): self.api = _FakeApi()
    def execute(self, fn):
        fn(self.api, "VIN")
        return True, "ok"


def _stub(monkeypatch, car_type, status):
    fake = _FakeSession()
    monkeypatch.setattr(cc, "_session", fake)
    monkeypatch.setattr(cc, "_session_car_type", lambda: car_type)
    monkeypatch.setattr(db_reader, "get_latest_status", lambda: status)
    monkeypatch.setattr(db_reader, "get_vehicle", lambda: (None, {}))
    return fake


def test_the_t03_recirculation_tile_flips_the_state_the_car_reports(monkeypatch):
    """Before #510 the stored recirculation was always 0 on a T03, so the toggle always sent `in`."""
    fake = _stub(monkeypatch, "T03", {"climate_mode": 3, "recirculation": 1, "fan_level": 4,
                                      "climate_target_temp": 23})
    cc.recirc_toggle()
    body = fake.api.calls[-1][1]
    assert (body["circle"], body["operate"], body["mode"]) == ("out", "manual", "hot")
    assert (body["windlevel"], body["temperature"]) == ("4", "23")


def test_a_t03_in_vent_keeps_the_token_it_was_measured_with(monkeypatch):
    """The T03 reports `nohotcold` as 0 (→ 3713=4). A fan, temperature or recirculation change must
    send `nohotcold` back, the token measured on the T03 — not `wind`, which nobody measured there."""
    st = {"climate_mode": 4, "recirculation": 0, "fan_level": 3, "climate_target_temp": 24}
    fake = _stub(monkeypatch, "T03", st)
    cc.set_fan_level(5)
    cc.set_recirc(True)
    cc.set_climate_temp(21)
    assert [b["mode"] for _a, b in fake.api.calls] == ["nohotcold"] * 3
    assert {b["operate"] for _a, b in fake.api.calls} == {"manual"}


def test_a_b10_in_vent_is_unchanged(monkeypatch):
    st = {"climate_mode": 4, "recirculation": 0, "fan_level": 3, "climate_target_temp": 24}
    fake = _stub(monkeypatch, "B10", st)
    cc.set_fan_level(5)
    cc.set_recirc(True)
    cc.set_climate_temp(21)
    assert [b["mode"] for _a, b in fake.api.calls] == ["wind"] * 3
