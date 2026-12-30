"""What a route puts back on a joined charge's card is what the page draws when the day is opened again.

A charge the car reported in pieces is one row, and its figures are the sum of its pieces. Every edit on the card
(type, price, 🆓, place, the charger's kWh, the solar kWh) was answered with the first piece alone: a home charge of
10 + 5 kWh at 0.20 read 2.00 € after picking its type, and 3.00 € once the day was opened again."""
import sqlite3
from html.parser import HTMLParser

import db as poller_db
import db_reader
import pytest

pytest.importorskip("httpx", reason="Starlette's TestClient is built on httpx")
pytest.importorskip("fastapi")

_PIECE = ("INSERT INTO charges (id, vehicle_id, started_at, ended_at, start_soc, end_soc, energy_added_kwh, ac_energy_kwh,"
          " location_type, latitude, longitude, merged_into_id) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, 45.0, 7.0, ?)")


def _texts(html):
    """{id: the words inside it} for every element that has an id."""
    class Reader(HTMLParser):
        def __init__(self):
            super().__init__()
            self.open, self.words = [], {}

        def handle_starttag(self, tag, attrs):
            if tag not in ("input", "br", "img", "option", "path"):
                self.open.append(dict(attrs).get("id"))

        def handle_endtag(self, tag):
            if tag not in ("option", "path"):
                self.open.pop()

        def handle_data(self, data):
            for i in filter(None, self.open):
                self.words[i] = " ".join(f"{self.words.get(i, '')} {data}".split())

    r = Reader()
    r.feed(html)
    return r.words


@pytest.fixture
def page(tmp_path, monkeypatch):
    """page(location_type, meter, modes): the web app on a charge of 10 + 5 kWh, joined."""
    import main
    from starlette.testclient import TestClient

    def start(location_type=None, meter=False, modes="{}"):
        path = str(tmp_path / "joined.db")
        poller_db.Database(path)
        monkeypatch.setattr(db_reader, "DB_PATH", path)
        con = sqlite3.connect(path)
        con.execute("INSERT INTO vehicles (id, vin) VALUES (1, 'V')")
        for cid, start_h, end_h, soc, kwh, parent in ((1, 8, 9, 20, 10, None), (2, 9, 10, 40, 5, 1)):
            con.execute(_PIECE, (cid, f"2026-07-05T{start_h:02d}:05:00+00:00", f"2026-07-05T{end_h:02d}:00:00+00:00", soc,
                                 soc + kwh * 2, kwh, kwh * 1.1 if meter else None, location_type, parent))
        con.execute("INSERT INTO charging_places (id, vehicle_id, name, latitude, longitude, radius_m, rate, enabled)"
                    " VALUES (1, 1, 'Office', 45.0, 7.0, 100, 0.3, 1)")
        con.commit()
        con.close()
        for key, value in {"setup_complete": "1", "timezone": "UTC", "price_home_kwh": "0.20", "price_fast_kwh": "0.50",
                           "cost_modes": modes}.items():
            db_reader.set_setting(key, value)
        return TestClient(main.app)
    return start


def _day(cli):
    return _texts(cli.get("/api/charges/calendar/day", params={"year": 2026, "month": 7, "day": 5}).text)


@pytest.mark.parametrize("setup, route, form, cost", [
    ({}, "type", {"location_type": "HOME"}, "3.00 €"),
    ({"location_type": "HOME"}, "cost", {"cost": "9.90"}, "9.90 €"),
    ({"location_type": "HOME"}, "cost", {"cost": ""}, "3.00 €"),
    ({"location_type": "HOME"}, "free", {"is_free": "0"}, "3.00 €"),
    ({}, "place", {"place_id": "1"}, "4.50 €"),
    ({"location_type": "FAST"}, "gross-kwh", {"gross_kwh": "18"}, "9.00 €"),
    ({"location_type": "FAST"}, "gross-kwh", {"gross_kwh": "0"}, "7.50 €"),
    ({"location_type": "HOME", "meter": True, "modes": '{"HOME": "solar_manual"}'}, "solar-kwh", {"solar_kwh": "4"}, "2.50 €"),
    ({"location_type": "HOME", "meter": True, "modes": '{"HOME": "solar_manual"}'}, "solar-kwh", {"solar_kwh": "0"}, "3.30 €"),
], ids=lambda v: v if isinstance(v, str) else "-".join(map(str, v.values())))
def test_the_answer_is_what_the_page_draws(page, setup, route, form, cost):
    cli = page(**setup)
    answer = cli.post(f"/api/charges/1/{route}", data=form)
    assert answer.status_code == 200
    drawn, after = _texts(answer.text), _day(cli)
    assert after["cost-1"].startswith(cost), after["cost-1"]
    assert "cost-1" in drawn
    for element, words in drawn.items():
        assert words == after[element], element


def test_a_price_that_cannot_be_read_leaves_the_whole_charge_on_the_card(page):
    cli = page(location_type="HOME")
    cli.post("/api/charges/1/type", data={"location_type": "HOME"})
    drawn = _texts(cli.post("/api/charges/1/cost", data={"cost": "a lot"}).text)
    assert drawn["cost-1"] == _day(cli)["cost-1"] and drawn["cost-1"].startswith("3.00 €")
