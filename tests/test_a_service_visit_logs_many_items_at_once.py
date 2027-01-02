"""A service visit logs many items of the programme at once (D#509, @VladimirB78).

At the first annual service of his C10 Vladimir had to log every item on its own, each time with the
same date, odometer, cost and note. Now one form takes the items done, the date, the odometer, the
total cost and one note. The visit is one entry of the log book (kind "service") that keeps the date,
the odometer, the total cost and the note; every item done is a row of its own, as a single log is,
on the same date and odometer and tied to the visit by `visit_id`, so each item's next due moves on.
The cost is the visit's, once: the items carry none. Deleting the visit deletes its items.
"""
import pytest

VIN, OTHER = "LFZVISIT00000001", "LFZVISIT00000002"


@pytest.fixture
def car(tmp_path, monkeypatch):
    import db as D
    import db_reader
    import maintenance

    path = str(tmp_path / "t.db")
    pdb = D.Database(path)
    c = pdb._conn
    c.execute("INSERT INTO vehicles (id,vin,car_type) VALUES (1,?,'C10')", (VIN,))
    c.execute("INSERT INTO vehicles (id,vin,car_type) VALUES (2,?,'C10')", (OTHER,))
    c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('timezone','Europe/Rome')")
    c.execute("INSERT INTO positions (vehicle_id,recorded_at,soc,charging,speed_kmh,odometer_km)"
              " VALUES (1,'2026-11-28T12:00:00+00:00',50,0,0,15230)")
    c.commit()
    pdb._conn.close()
    monkeypatch.setattr(db_reader, "DB_PATH", path)
    db_reader.set_active_vehicle(VIN)
    return maintenance, db_reader


ITEMS = ["cabin_filter_replace", "brake_pads_inspect", "tire_inspect"]


def _rows(db_reader, vid=1):
    return [dict(r) for r in db_reader._get().execute(
        "SELECT id, service_type, done_date, done_odometer_km, note, cost, visit_id FROM maintenance_logs"
        " WHERE vehicle_id=? ORDER BY id", (vid,))]


def test_one_visit_writes_the_visit_and_every_item_with_the_same_date_and_odometer(car):
    maintenance, db_reader = car
    assert maintenance.add_visit({"id": 1, "car_type": "C10"}, ITEMS, "2026-11-28", 15200,
                                 "primo tagliando", 189.5) is None
    visit, *items = _rows(db_reader)
    assert (visit["service_type"], visit["done_date"], visit["done_odometer_km"], visit["note"],
            visit["cost"], visit["visit_id"]) == ("event_service", "2026-11-28", 15200,
                                                  "primo tagliando", 189.5, None)
    assert [i["service_type"] for i in items] == ITEMS
    for i in items:
        assert (i["done_date"], i["done_odometer_km"], i["visit_id"]) == ("2026-11-28", 15200, visit["id"])
        assert i["cost"] is None and i["note"] is None          # the cost and the note are the visit's


def test_each_item_done_moves_its_own_next_due(car):
    maintenance, _ = car
    maintenance.add_visit({"id": 1, "car_type": "C10"}, ITEMS, "2026-11-28", 15200, "", None)
    rows = {r["service_type"]: r for r in maintenance.compute({"id": 1, "car_type": "C10"}, 15230, "en")["rows"]}
    for st in ITEMS:
        assert rows[st]["from_log"], st
    assert not rows["coolant_replace"]["from_log"]


def test_the_log_book_shows_the_visit_once_with_its_items_and_total_cost(car):
    maintenance, _ = car
    maintenance.add_visit({"id": 1, "car_type": "C10"}, ITEMS, "2026-11-28", 15200, "primo tagliando", 189.5)
    [e] = maintenance.events(1)
    assert (e["kind"], e["date"], e["km"], e["note"], e["cost"]) == \
        ("service", "2026-11-28", 15200, "primo tagliando", 189.5)
    assert e["items"] == ITEMS
    [v] = maintenance.events_view(1, "it")
    labels = {r["service_type"]: r["label"] for r in maintenance.compute({"id": 1, "car_type": "C10"}, 15230, "it")["rows"]}
    assert v["item_labels"] == [labels[st] for st in ITEMS]


def test_a_blank_odometer_is_the_one_mate_read_that_day(car):
    maintenance, db_reader = car
    maintenance.add_visit({"id": 1, "car_type": "C10"}, ITEMS[:1], "2026-11-28", None, "", None)
    assert {r["done_odometer_km"] for r in _rows(db_reader)} == {15230}


def test_deleting_the_visit_deletes_its_items_and_nothing_else(car):
    maintenance, db_reader = car
    maintenance.add_log(1, "coolant_inspect", "2026-10-01", 14000, "", None)       # a single log
    maintenance.add_event(1, "damage", "2026-10-02", 14100, "", None)
    maintenance.add_visit({"id": 1, "car_type": "C10"}, ITEMS, "2026-11-28", 15200, "", 100.0)
    visit_id = next(e["id"] for e in maintenance.events(1) if e["kind"] == "service")
    maintenance.delete_event(2, visit_id)                                         # another car: nothing
    assert len(_rows(db_reader)) == 6
    maintenance.delete_event(1, visit_id)
    assert [r["service_type"] for r in _rows(db_reader)] == ["coolant_inspect", "event_damage"]


@pytest.mark.parametrize("items, day, cost, why", [
    ([], "2026-11-28", None, "visit_no_items"),
    (["cabin_filter_replace", "flux_capacitor"], "2026-11-28", None, "registry_bad_kind"),
    (["event_damage"], "2026-11-28", None, "registry_bad_kind"),
    (ITEMS, "28/11/2026", None, "registry_bad_date"),
    (ITEMS, "2026-11-28", -5.0, "registry_bad_cost"),
])
def test_a_wrong_visit_writes_nothing(car, items, day, cost, why):
    maintenance, db_reader = car
    assert maintenance.add_visit({"id": 1, "car_type": "C10"}, items, day, 15200, "", cost) == why
    assert _rows(db_reader) == []


def test_an_item_logged_twice_in_the_form_is_written_once(car):
    maintenance, db_reader = car
    maintenance.add_visit({"id": 1, "car_type": "C10"}, ["tire_inspect", "tire_inspect"], "2026-11-28", 1, "", None)
    assert [r["service_type"] for r in _rows(db_reader)] == ["event_service", "tire_inspect"]


def test_the_service_kind_is_not_offered_in_the_log_book_form(car):
    """A visit without items is not a visit: it is made only by its own form."""
    maintenance, _ = car
    assert "service" not in maintenance.EVENT_KINDS
    assert maintenance.add_event(1, "service", "2026-11-28", None, "", None) == "registry_bad_kind"


def test_the_route_saves_a_visit_from_the_form(car):
    from fastapi.testclient import TestClient
    import main
    maintenance, db_reader = car
    with TestClient(main.app) as client:
        r = client.post("/api/maintenance/visit", data={
            "date": "2026-11-28", "km": "15200", "cost": "189,50", "note": "primo tagliando",
            "service_type": ITEMS})
    assert r.status_code == 200
    visit, *items = _rows(db_reader)
    assert (visit["cost"], visit["note"]) == (189.5, "primo tagliando")
    assert [i["service_type"] for i in items] == ITEMS


def test_a_visit_without_an_odometer_gets_the_last_one_of_its_day_where_midnight_is_at_half_past(car):
    maintenance, db_reader = car
    db_reader.set_setting("timezone", "Asia/Kolkata")
    with db_reader._conn_rw() as conn:                                  # 23:55 and 00:05 there
        conn.executemany("INSERT INTO positions (vehicle_id,recorded_at,odometer_km) VALUES (1,?,?)", [
            ("2026-11-28T18:25:00+00:00", 15330), ("2026-11-28T18:35:00+00:00", 15340)])
    for day in ("2026-11-28", "2026-11-29"):
        maintenance.add_visit({"id": 1, "car_type": "C10"}, ITEMS[:1], day, None, "", None)
    assert [r["done_odometer_km"] for r in _rows(db_reader)] == [15330, 15330, 15340, 15340]


def test_the_route_refuses_a_cost_that_is_not_a_number_and_says_why(car):
    from fastapi.testclient import TestClient
    import main
    _, db_reader = car
    with TestClient(main.app) as client:
        r = client.post("/api/maintenance/visit", data={"date": "2026-11-28", "cost": "tanto",
                                                       "service_type": ITEMS})
    assert _rows(db_reader) == []
    assert r.status_code == 400 and "The cost must be a number" in r.text


def test_the_page_offers_the_visit_form_with_every_item_of_the_programme(car):
    from fastapi.testclient import TestClient
    import main
    maintenance, db_reader = car
    db_reader.set_setting("setup_complete", "1")
    with TestClient(main.app) as client:
        html = client.get("/maintenance").text
        refused = client.post("/api/maintenance/visit", data={"date": "2026-11-28"})
    assert refused.status_code == 400 and "Choose at least one item." in refused.text
    assert 'hx-post="api/maintenance/visit"' in html
    n = len(maintenance.compute({"id": 1, "car_type": "C10"}, 15230, "en")["rows"])
    assert html.count('name="service_type" value=') - html.count('type="hidden" name="service_type"') == n


# ── One item on its own follows the same rules ────────────────────────────────
def test_one_item_logged_without_kilometres_counts_from_the_ones_of_that_day(car):
    """Without them the kilometres went on counting from delivery, and the item just done stayed overdue."""
    from fastapi.testclient import TestClient
    import main
    maintenance, db_reader = car
    with TestClient(main.app) as client:
        r = client.post("/api/maintenance/log", data={
            "service_type": "cabin_filter_replace", "date": "2026-11-28", "km": "", "cost": "12,50"})
    assert r.status_code == 200 and r.headers["HX-Retarget"] == "#maint-content"
    [row] = _rows(db_reader)
    assert (row["done_date"], row["done_odometer_km"], row["cost"]) == ("2026-11-28", 15230, 12.5)


@pytest.mark.parametrize("typed, why", [
    ({"cost": "-15"}, "The cost must be a number"), ({"cost": "abc"}, "The cost must be a number"),
    ({"cost": "nan"}, "The cost must be a number"), ({"km": "-1"}, "The kilometres must be a number"),
    ({"km": "abc"}, "The kilometres must be a number"), ({"date": "28/11/2026"}, "The date is not valid"),
    ({"service_type": "event_damage"}, "Choose a type")])
def test_one_item_with_a_wrong_value_is_refused_and_says_why(car, typed, why):
    from fastapi.testclient import TestClient
    import main
    _, db_reader = car
    with TestClient(main.app) as client:
        r = client.post("/api/maintenance/log", data={
            "service_type": "cabin_filter_replace", "date": "2026-11-28", "km": "15200", **typed})
    assert r.status_code == 400 and why in r.text
    assert _rows(db_reader) == []


def test_deleting_a_service_twice_deletes_only_the_one_that_was_shown(car):
    """Two windows on the same page: the second click used to take the entry before it as well, and the
    item went back to years ago. An entry written after the first click is not the one shown either."""
    from fastapi.testclient import TestClient
    import main
    maintenance, db_reader = car
    c10 = {"id": 1, "car_type": "C10"}
    maintenance.add_log(1, "tire_inspect", "2025-11-28", 9000, "", None)
    maintenance.add_visit(c10, ITEMS, "2026-11-28", 15200, "", 100.0)
    shown = next(r for r in maintenance.compute(c10, 15230, "en")["rows"] if r["service_type"] == "tire_inspect")
    with db_reader._conn_rw() as conn:
        conn.execute("UPDATE maintenance_logs SET created_at = '2026-11-28 10:00:00' WHERE id = ?", (shown["log_id"],))
    click = {"service_type": "tire_inspect", "id": shown["log_id"], "created_at": "2026-11-28 10:00:00"}
    left = ["tire_inspect", "event_service", "cabin_filter_replace", "brake_pads_inspect"]
    with TestClient(main.app) as client:
        for _ in range(2):
            assert client.post("/api/maintenance/unlog", data=click).status_code == 200
            assert [r["service_type"] for r in _rows(db_reader)] == left
        maintenance.add_log(1, "tire_inspect", "2026-11-27", 15190, "", None)
        assert _rows(db_reader)[-1]["id"] == shown["log_id"]                    # SQLite gave the id out again
        client.post("/api/maintenance/unlog", data=click)
    assert [r["service_type"] for r in _rows(db_reader)] == [*left, "tire_inspect"]
