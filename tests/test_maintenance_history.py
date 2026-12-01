import sqlite3
from datetime import date

import i18n
import jinja2
import maintenance
import units


def test_history_includes_older_services_and_log_book_entries_for_the_selected_car(monkeypatch):
    with sqlite3.connect(":memory:") as conn:
        conn.row_factory = sqlite3.Row
        maintenance._ensure_table(conn)
        conn.executemany(
            "INSERT INTO maintenance_logs "
            "(vehicle_id, service_type, done_date, done_odometer_km, note, cost) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, "tire_inspect", "2024-02-29", 1000, "First check", None),
                (1, "event_other", "2024-02-29", None, "Wheel cleaned", 0),
                (1, "tire_inspect", "2024-03-01", 1100, "Second check", None),
                (2, "tire_inspect", "2024-04-01", 3000, "Other car", None),
            ],
        )
        monkeypatch.setattr(maintenance.db_reader, "_get", lambda: conn)
        monkeypatch.setattr(units, "get_unit_system", lambda: "metric")
        vehicle = {"id": 1, "car_type": "B10"}
        latest = maintenance.history_view(vehicle, "en")
        february = maintenance.history_view(vehicle, "en", date(2024, 2, 1))
        april = maintenance.history_view(vehicle, "en", date(2024, 4, 1))

    assert latest["label"] == "March 2024"
    assert latest["previous"] == "2024-02-01"
    assert latest["next"] == "2024-04-01"
    assert february["days"][:3] == [None, None, None]
    leap_day = february["days"][-1]
    assert leap_day["id"] == "2024-02-29"
    assert [entry["note"] for entry in leap_day["entries"]] == ["Wheel cleaned", "First check"]
    assert leap_day["entries"][0]["cost"] == 0
    assert leap_day["entries"][1]["km_disp"] == "1,000 km"
    assert list(leap_day["icons"]) == ["📝", "🛞"]
    assert not april["has_entries"]
    assert april["days"][-1]["number"] == 30


def test_brake_fluid_due_date_moves_from_delivery_to_last_replacement(monkeypatch):
    vehicle = {"id": 1, "car_type": "B10"}
    monkeypatch.setattr(maintenance, "get_baseline", lambda: ("2026-09-14", 0, True))
    monkeypatch.setattr(maintenance, "latest_logs", lambda vid: {})
    monkeypatch.setattr(units, "get_unit_system", lambda: "metric")
    with sqlite3.connect(":memory:") as conn:
        monkeypatch.setattr(maintenance.db_reader, "_get", lambda: conn)
        services = maintenance.compute(vehicle, 500, "en")["rows"]
        september = maintenance.history_view(vehicle, "en", date(2028, 9, 1), services)
    brake_due = next(day for day in september["days"] if day and day["number"] == 14)
    assert "🛑" in brake_due["due_icons"]
    assert any(item["service_type"] == "brake_fluid_replace" for item in brake_due["due"])
    assert brake_due["can_log"]
    assert brake_due["future"] == (date(2028, 9, 14) > date.today())
    assert brake_due["completion_date"] == min(date(2028, 9, 14), date.today()).isoformat()

    monkeypatch.setattr(maintenance, "latest_logs", lambda vid: {
        "brake_fluid_replace": {"done_date": "2028-08-25", "done_odometer_km": 42000},
    })
    services = {row["service_type"]: row for row in maintenance.compute(vehicle, 42000, "en")["rows"]}
    assert services["brake_fluid_replace"]["due_date"] == date(2030, 8, 25)
    assert services["reducer_oil_replace"]["due_date"] is None


def test_calendar_tyre_log_records_selected_readings_and_rejects_bad_values(monkeypatch):
    writes = []
    monkeypatch.setattr(maintenance, "add_log", lambda *args: writes.append(args))
    monkeypatch.setattr(units, "get_unit_system", lambda: "imperial_uk")
    vehicle = {"id": 1, "car_type": "B10"}
    form = {
        "date": "2025-05-01", "service_type": "tire_inspect", "km": "100",
        "note": "Cold readings", "front_left_pressure": "33",
        "front_left_single": "7", "front_left_inner": "6,5",
        "front_left_middle": "6", "rear_right_outer": "5",
    }

    assert maintenance.add_calendar_log(vehicle, {**form, "tread_mode": "3"}, "en") is None
    assert writes[-1][4] == "Cold readings\nFront left: Pressure 33 psi, Inner 6.5 mm, Middle 6 mm\nRear right: Outer 5 mm"
    assert maintenance.add_calendar_log(vehicle, {**form, "tread_mode": "1"}, "en") is None
    assert writes[-1][4] == "Cold readings\nFront left: Pressure 33 psi, Tread 7 mm"
    assert maintenance.add_calendar_log(vehicle, {**form, "front_left_pressure": "NaN"}, "en") == "maintenance_bad_numbers"
    assert len(writes) == 2


def test_month_picker_and_today_target_highlight_the_selected_calendar_day(monkeypatch):
    monkeypatch.setattr(units, "get_unit_system", lambda: "metric")
    picked = date(2027, 8, 2)
    month = maintenance.history_view(None, "en", date(2026, 12, 1), selected_day=picked)
    assert month["label"] == "August 2027"
    assert [day["id"] for day in month["days"] if day and day["selected"]] == ["2027-08-02"]

    today = date.today()
    month = maintenance.history_view(None, "en", selected_day=today)
    env = jinja2.Environment(loader=jinja2.FileSystemLoader("web/templates"))
    html = env.get_template("partials/maintenance_history.html").render(
        month=month, m=maintenance.chrome("en"), t=i18n.get_t("en"),
        maintenance_weekdays=i18n.weekday_abbrs("en"), tyre_positions=maintenance.TYRE_POSITIONS,
    )
    assert f'type="month" name="month" value="{today.isoformat()[:7]}"' in html
    assert f'hx-get="api/maintenance/calendar?date={today.isoformat()}"' in html
    assert 'aria-current="date"' in html
    assert 'onchange="if (this.reportValidity()) this.form.requestSubmit()"' in html


def test_delete_calendar_entry_only_removes_matching_car_date_and_id(monkeypatch):
    with sqlite3.connect(":memory:") as conn:
        maintenance._ensure_table(conn)
        conn.executemany(
            "INSERT INTO maintenance_logs (vehicle_id, service_type, done_date) VALUES (?, ?, ?)",
            [(1, "tire_inspect", "2026-10-31"), (1, "event_other", "2026-10-31"),
             (2, "tire_inspect", "2026-10-31")],
        )
        monkeypatch.setattr(maintenance.db_reader, "_conn_rw", lambda: conn)
        maintenance.delete_calendar_entry(1, 3, date(2026, 10, 31))
        maintenance.delete_calendar_entry(1, 1, date(2026, 11, 1))
        assert conn.execute("SELECT COUNT(*) FROM maintenance_logs").fetchone()[0] == 3
        maintenance.delete_calendar_entry(1, 1, date(2026, 10, 31))
        assert conn.execute("SELECT id FROM maintenance_logs ORDER BY id").fetchall() == [(2,), (3,)]


def test_tyre_overview_uses_lowest_tread_and_car_pressure_before_logged_pressure(monkeypatch):
    monkeypatch.setattr(maintenance, "latest_logs", lambda vid: {
        "tire_inspect": {"done_date": "2026-10-31", "note":
                        "Front left: Pressure 34 psi, Inner 2 mm, Middle 4 mm\n"
                        "Front right: Pressure 30.5 psi, Tread 2.5 mm\n"
                        "Rear left: Tread 4 mm\nRear right: Tread 4.1 mm"},
    })
    monkeypatch.setattr(maintenance.db_reader, "latest_tyre_pressure_frame",
                        lambda vid: {"tire_fl_bar": 2.1, "tire_rl_bar": 31 / units.bar_to_psi(1)})
    data = maintenance.tyre_overview(1, "en")
    front_left, front_right, rear_left, rear_right = data["tyres"]
    assert [tyre["colour"] for tyre in data["tyres"]] == ["red", "amber", "amber", "green"]
    assert (front_left["depth"], front_left["pressure"], front_left["low_pressure"]) == ("2", "30.5", True)
    assert not front_left["manual_pressure"]
    assert front_right["manual_pressure"] and front_right["low_pressure"]
    assert not rear_left["low_pressure"]
    assert rear_right["pressure"] is None


def test_tyre_overview_preserves_legacy_notes_as_a_lower_bound(monkeypatch):
    note = "All pressures down to 30, re inflated to 33 front 36 rear. All tyres above 6mm"
    monkeypatch.setattr(maintenance, "latest_logs", lambda vid: {
        "tire_inspect": {"done_date": "2026-10-31", "note": note},
    })
    monkeypatch.setattr(maintenance.db_reader, "latest_tyre_pressure_frame", lambda vid: None)
    monkeypatch.setattr(units, "get_unit_system", lambda: "imperial_uk")
    data = maintenance.tyre_overview(1, "en")
    assert [tyre["depth"] for tyre in data["tyres"]] == [">6"] * 4
    assert [tyre["colour"] for tyre in data["tyres"]] == ["green"] * 4
    assert [tyre["pressure"] for tyre in data["tyres"]] == ["33", "33", "36", "36"]
