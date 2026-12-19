"""The B10's shade only opens or closes, but stops when told the opposite (web/sunshade_timing.py).

The model is the measured one — ~5.6 % a second between the two call starts — so
these tests pin the arithmetic and the sequence, not the car: the right direction first, the opposite
second, the planned gap between them, and nothing timed for an end stop or a step too small to see.
"""
import sunshade_timing as st


def test_only_measured_models_are_timed():
    assert st.supported("B10") and st.supported("b10")
    assert not st.supported("T03") and not st.supported("")


def test_the_plan_picks_direction_and_time():
    direction, gap = st.plan("B10", 30, 60)
    assert direction == 100 and abs(gap - 30 / 5.63) < 1e-9
    direction, gap = st.plan("B10", 85, 55)
    assert direction == 0 and 5.2 < gap < 5.4


def test_end_stops_and_tiny_steps_are_not_timed():
    assert st.plan("B10", 40, 0) is None          # a plain close reaches it exactly
    assert st.plan("B10", 40, 100) is None
    assert st.plan("B10", 40, 43) is None         # under the car's 5 % step


def test_the_move_sends_direction_then_the_opposite_after_the_gap():
    sent, now = [], [0.0]
    def send(v):
        sent.append((v, round(now[0], 2)))
        now[0] += 0.6                              # a cloud call takes time
        return True, "ok"
    res = st.move("B10", 30, 60, send, sleep=lambda s: now.__setitem__(0, now[0] + s),
                  clock=lambda: now[0])
    assert [v for v, _ in sent] == [100, 0]
    assert abs(sent[1][1] - sent[0][1] - res["gap_planned_s"]) < 0.01
    assert res["moved"] and res["target"] == 60


def test_a_refused_first_command_sends_no_stop():
    sent = []
    res = st.move("B10", 30, 60, lambda v: (sent.append(v), (False, "no"))[1], sleep=lambda s: None)
    assert sent == [100] and not res["ok"]


def test_goto_corrects_once_from_where_the_car_says_it_stopped():
    sent, now = [], [0.0]
    def send(v):
        sent.append(v); now[0] += 0.6; return True, "ok"
    positions = iter([60, 70])                      # first pass falls 10 short, the correction lands
    res = st.goto("B10", 30, 70, send, lambda after: next(positions),
                  sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0])
    assert sent == [100, 0, 100, 0] and res["position"] == 70 and len(res["passes"]) == 2


def test_goto_leaves_a_close_enough_stop_alone():
    sent = []
    res = st.goto("B10", 30, 60, lambda v: (sent.append(v), (True, "ok"))[1], lambda after: 55,
                  sleep=lambda s: None)
    assert sent == [100, 0] and res["position"] == 55 and len(res["passes"]) == 1


def test_the_resting_position_is_two_agreeing_readings_after_the_stop():
    readings = iter([(90, 100), (101, 80), (105, 60), (110, 60)])   # (car time, %): old, moving, rest
    now = [100.0]
    pos = st.settled_position(lambda: next(readings), after=99.0,
                              sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0])
    assert pos == 60


def test_the_commands_page_offers_the_slider_only_where_timed():
    import pathlib
    grid = (pathlib.Path(__file__).resolve().parent.parent / "web" / "templates" / "partials"
            / "cmd_grid.html").read_text(encoding="utf-8")
    assert "shade_timed" in grid and "shadeSet(" in grid
    page = (pathlib.Path(__file__).resolve().parent.parent / "web" / "templates"
            / "commands.html").read_text(encoding="utf-8")
    assert "function shadeSet" in page and "api/sunshade" in page


def test_goto_keeps_correcting_up_to_three_passes():
    sent, now = [], [0.0]
    def send(v):
        sent.append(v); now[0] += 0.6; return True, "ok"
    positions = iter([25, 60, 50])                  # overshoot, then over-correct, then right
    res = st.goto("B10", 80, 50, send, lambda after: next(positions),
                  sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0])
    assert res["position"] == 50 and len(res["passes"]) == 3
    assert sent == [0, 100, 100, 0, 0, 100]         # close…stop, open…stop, close…stop
