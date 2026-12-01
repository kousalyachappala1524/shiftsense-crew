"""Edge cases for the DGCA FDTL engine (CAR 7-J-III Rev 1). Times are IST, December 2026."""

from datetime import datetime, timedelta, timezone

import pytest

from crew.model import Duty, Sector
from rules import dgca_fdtl
from rules.fdtl import encroaches_night, local_nights_within
from rules.profiles import DGCA_CAR_7J3_REV1 as P
from tests.conftest import even_legs, flight_duty, hard_rules, roster_of, t


def check(*duties, **kw):
    return dgca_fdtl.validate(roster_of(*duties, **kw))


# ---------------------------------------------------------------- night window 00:00-06:00
def test_fdp_ending_exactly_at_midnight_is_not_night():
    d = flight_duty("D1", t(14, "14:00"), [(t(14, "21:00"), t(15, "00:00"))])
    rep = check(d)
    assert rep.facts[0]["night"] is False and rep.legal


def test_fdp_one_minute_into_night_switches_to_night_table():
    d = flight_duty("D1", t(14, "14:00"), [(t(14, "21:01"), t(15, "00:01"))])
    rep = check(d)
    assert rep.facts[0]["night"] is True
    assert "DGCA-FDP" in hard_rules(rep)  # 10h01 > 10h night cap


def test_report_exactly_0600_is_day_and_0559_is_night():
    day = flight_duty("D1", t(14, "06:00"), [(t(14, "06:45"), t(14, "08:45"))])
    night = flight_duty("D2", t(16, "05:59"), [(t(16, "06:45"), t(16, "08:45"))])
    assert check(day).facts[0]["night"] is False
    assert check(night).facts[0]["night"] is True


def test_night_helpers():
    assert not encroaches_night(t(14, "18:00"), t(15, "00:00"), P)
    assert encroaches_night(t(15, "05:59"), t(15, "07:00"), P)
    # 22:00 Mon to 06:00 Wed holds two full local nights (22:00-06:00)
    assert local_nights_within(t(14, "22:00"), t(16, "06:00"), P) == 2
    assert local_nights_within(t(14, "23:00"), t(16, "05:59"), P) == 0


# ---------------------------------------------------------------- 2 landings at night
def test_two_landings_in_a_night_fdp_is_legal():
    d = flight_duty("D1", t(14, "21:30"), [(t(14, "22:30"), t(14, "23:30")), (t(15, "00:10"), t(15, "01:10"))])
    assert check(d).legal


def test_third_landing_in_a_night_fdp_is_blocked():
    d = flight_duty("D1", t(14, "20:00"), even_legs(t(14, "21:00"), 3, 60))
    assert "DGCA-NIGHT-LANDINGS" in hard_rules(check(d))


def test_three_landings_by_day_are_fine():
    d = flight_duty("D1", t(14, "08:00"), even_legs(t(14, "09:00"), 3, 60))
    assert check(d).legal


# ---------------------------------------------------------------- FDP and flight-time caps
@pytest.mark.parametrize("on, ok", [("02:00", True), ("02:01", False)])
def test_night_fdp_cap_is_10h(on, ok):
    d = flight_duty("D1", t(14, "16:00"), [(t(14, "23:00"), t(15, on))])
    assert ("DGCA-FDP" not in hard_rules(check(d))) is ok


@pytest.mark.parametrize("on, ok", [("02:00", True), ("02:01", False)])
def test_night_flight_time_cap_is_8h(on, ok):
    d = flight_duty("D1", t(14, "17:00"), [(t(14, "18:00"), t(15, on))])
    assert ("DGCA-FLIGHT-TIME" not in hard_rules(check(d))) is ok


@pytest.mark.parametrize("on, ok", [("17:00", True), ("17:01", False)])
def test_day_flight_time_cap_is_10h_for_one_landing(on, ok):
    d = flight_duty("D1", t(14, "06:00"), [(t(14, "07:00"), t(14, on))])
    assert ("DGCA-FLIGHT-TIME" not in hard_rules(check(d))) is ok


def test_two_landings_allow_only_9h_flight_time():
    d = flight_duty("D1", t(14, "06:00"), [(t(14, "07:00"), t(14, "11:30")), (t(14, "12:10"), t(14, "16:41"))])
    rep = check(d)
    assert "DGCA-FLIGHT-TIME" in hard_rules(rep)
    assert rep.facts[0]["limit_row"].startswith("DGCA 6.1.2")


@pytest.mark.parametrize("on, ok", [("18:30", True), ("18:31", False)])
def test_three_landings_fdp_cap_is_12h30(on, ok):
    legs = [(t(14, "07:00"), t(14, "09:00")), (t(14, "10:00"), t(14, "12:00"))]
    legs.append((t(14, "16:30") if on == "18:30" else t(14, "16:31"), t(14, on)))
    d = flight_duty("D1", t(14, "06:00"), legs)
    assert ("DGCA-FDP" not in hard_rules(check(d))) is ok


@pytest.mark.parametrize("last_off, ok", [("16:00", True), ("16:01", False)])
def test_six_landings_fdp_cap_is_11h(last_off, ok):
    legs = even_legs(t(14, "06:30"), 5, 60, 30)
    off = t(14, last_off)
    legs.append((off, off + timedelta(hours=1)))
    d = flight_duty("D1", t(14, "06:00"), legs)
    assert ("DGCA-FDP" not in hard_rules(check(d))) is ok


def test_seventh_landing_is_blocked():
    d = flight_duty("D1", t(14, "06:00"), even_legs(t(14, "06:30"), 7, 45, 25))
    assert "DGCA-LANDINGS" in hard_rules(check(d))


@pytest.mark.parametrize("post, ok", [(60, True), (61, False)])
def test_duty_period_is_max_fdp_plus_one_hour(post, ok):
    d = flight_duty("D1", t(14, "06:00"), [(t(14, "07:00"), t(14, "11:00")), (t(14, "15:00"), t(14, "19:00"))], post=post)
    rep = check(d)
    assert rep.facts[0]["fdp_h"] == 13.0
    assert ("DGCA-DUTY-PERIOD" not in hard_rules(rep)) is ok


# ---------------------------------------------------------------- rest before an FDP
def _short_day(duty_id, day, report="06:00"):
    r = t(day, report)
    return flight_duty(duty_id, r, [(r + timedelta(hours=1), r + timedelta(hours=5))])  # duty 5h30


@pytest.mark.parametrize("report, ok", [("23:30", True), ("23:29", False)])
def test_minimum_rest_is_12h(report, ok):
    d1 = _short_day("D1", 14)  # release 11:30
    r2 = t(14, report)
    d2 = flight_duty("D2", r2, [(r2 + timedelta(minutes=15), r2 + timedelta(minutes=75))])
    assert ("DGCA-REST" not in hard_rules(check(d1, d2))) is ok


@pytest.mark.parametrize("report, ok", [("09:00", True), ("08:59", False)])
def test_rest_must_be_at_least_the_preceding_duty(report, ok):
    d1 = flight_duty("D1", t(14, "06:00"), [(t(14, "07:00"), t(14, "11:00")), (t(14, "15:00"), t(14, "19:00"))])
    # duty period 13h30 (FDP 13h + 30 min) -> rest must be 13h30, not just 12h
    r2 = t(15, report)
    d2 = flight_duty("D2", r2, [(r2 + timedelta(hours=1), r2 + timedelta(hours=2))])
    assert ("DGCA-REST" not in hard_rules(check(d1, d2))) is ok


def test_rest_after_duty_over_18h_must_include_a_local_night():
    long = flight_duty("D1", t(14, "06:00"), [(t(14, "07:00"), t(14, "12:00")), (t(15, "00:00"), t(15, "00:30"))])
    # release 01:00 on the 15th after a 19h duty; next report 20:00 the 15th = 19h rest, no full local night
    nxt = flight_duty("D2", t(15, "20:00"), [(t(15, "20:30"), t(15, "21:30"))])
    assert "DGCA-REST-LOCAL-NIGHT" in hard_rules(check(long, nxt))
    later = flight_duty("D2", t(16, "08:00"), [(t(16, "08:30"), t(16, "09:30"))])
    assert "DGCA-REST-LOCAL-NIGHT" not in hard_rules(check(long, later))


def test_overlapping_duties_are_blocked():
    d1 = _short_day("D1", 14)
    d2 = flight_duty("D2", t(14, "11:00"), [(t(14, "12:00"), t(14, "13:00"))])
    assert "DGCA-OVERLAP" in hard_rules(check(d1, d2))


# ---------------------------------------------------------------- weekly rest
def _day_duty(day, report="06:00", block=120):
    r = t(day, report)
    return flight_duty(f"D{day}", r, [(r + timedelta(hours=1), r + timedelta(hours=1, minutes=block))])


def test_five_on_two_off_keeps_weekly_rest():
    duties = [_day_duty(d) for d in (7, 8, 9, 10, 11, 14, 15, 16)]
    assert "DGCA-WEEKLY-REST" not in hard_rules(check(*duties, last_weekly=t(7, "06:00")))


def test_working_past_168h_without_weekly_rest_is_blocked():
    duties = [_day_duty(d) for d in range(7, 15)]  # 8 days in a row
    rep = check(*duties, last_weekly=t(7, "06:00"))
    assert "DGCA-WEEKLY-REST" in hard_rules(rep)


def _rest_scenario(release_time: str):
    """Duty ending on the 9th at release_time, then exactly 48h off, then daily duties."""
    on = (datetime.strptime(release_time, "%H:%M") - timedelta(minutes=30)).strftime("%H:%M")
    d9 = flight_duty("D9", t(9, "14:00"), [(t(9, "15:00"), t(9, on))])
    r11 = t(11, release_time)
    d11 = flight_duty("D11", r11, [(r11 + timedelta(minutes=15), r11 + timedelta(minutes=105))])
    rest = [_day_duty(d, "14:00") for d in (12, 13, 14, 15)]
    return [_day_duty(7), _day_duty(8), d9, d11, *rest]


def test_48h_with_only_one_local_night_is_not_a_weekly_rest():
    rep = check(*_rest_scenario("23:00"), last_weekly=t(7, "06:00"))  # 23:00 -> 23:00 holds 1 local night
    weekly = [v for v in rep.hard if v.rule == "DGCA-WEEKLY-REST"]
    assert weekly and "48h00m with 1 local night" in weekly[0].detail


def test_48h_with_two_local_nights_is_a_weekly_rest():
    rep = check(*_rest_scenario("22:00"), last_weekly=t(7, "06:00"))  # 22:00 -> 22:00 holds 2 local nights
    assert "DGCA-WEEKLY-REST" not in hard_rules(rep)


def _night(day):
    return flight_duty(f"N{day}", t(day, "22:00"), [(t(day, "23:00"), t(day + 1, "01:00"))])  # release 01:30


def test_weekly_rest_rises_to_60h_after_more_than_three_night_duties():
    duties = [_night(8), _night(9), _night(11), _night(12), _day_duty(15, "08:00")]  # 54h30 off, 2 local nights
    rep = check(*duties, last_weekly=t(7, "20:00"))
    assert "DGCA-WEEKLY-REST-60H" in hard_rules(rep)


def test_three_night_duties_keep_the_48h_weekly_rest():
    late_day = flight_duty("L12", t(12, "14:00"), [(t(12, "15:00"), t(12, "23:00"))])  # release 23:30, not night
    duties = [_night(8), _night(9), _night(11), late_day, _day_duty(15, "06:00")]   # 54h30 off
    rep = check(*duties, last_weekly=t(7, "20:00"))
    assert not {"DGCA-WEEKLY-REST-60H", "DGCA-WEEKLY-REST"} & hard_rules(rep)


# ---------------------------------------------------------------- consecutive nights (13.1)
def test_two_consecutive_nights_are_fine():
    rep = check(_night(8), _night(9), last_weekly=t(7, "20:00"))
    assert not [v for v in rep.violations if v.rule == "DGCA-CONSECUTIVE-NIGHTS"]


def test_third_consecutive_night_uses_the_once_per_168h_exception():
    rep = check(_night(8), _night(9), _night(10), last_weekly=t(7, "20:00"))
    assert "DGCA-CONSECUTIVE-NIGHTS" not in hard_rules(rep)
    assert any(v.rule == "DGCA-CONSECUTIVE-NIGHTS" for v in rep.advisories)


def test_four_consecutive_nights_are_blocked():
    rep = check(*[_night(d) for d in (8, 9, 10, 11)], last_weekly=t(7, "20:00"))
    assert "DGCA-CONSECUTIVE-NIGHTS" in hard_rules(rep)


def test_second_run_of_three_nights_within_168h_is_blocked():
    rep = check(*[_night(d) for d in (8, 9, 10, 12, 13, 14)], last_weekly=t(7, "20:00"))
    assert "DGCA-CONSECUTIVE-NIGHTS" in hard_rules(rep)


# ---------------------------------------------------------------- cumulative limits (para 8)
def _five_hour_day(day, extra_min=0):
    r = t(day, "06:00")
    return flight_duty(f"F{day}", r, [(t(day, "07:00"), t(day, "09:30")), (t(day, "10:10"), t(day, "12:40") + timedelta(minutes=extra_min))])


def test_35h_flight_time_in_7_days_is_the_limit():
    exact = [_five_hour_day(d) for d in range(8, 15)]
    assert "DGCA-CUM-FLIGHT" not in hard_rules(check(*exact))
    over = exact[:-1] + [_five_hour_day(14, extra_min=1)]
    assert "DGCA-CUM-FLIGHT" in hard_rules(check(*over))


@pytest.mark.parametrize("carry, blocked", [(57, False), (58, True)])
def test_60h_duty_in_7_days(carry, blocked):
    d = _day_duty(14)  # 3h30 duty; carried-in duty spread over the 7 days before it
    rep = check(d, carry={"duty": {7: carry}})
    assert ("DGCA-CUM-DUTY" in hard_rules(rep)) is blocked


@pytest.mark.parametrize("carry, blocked", [(97, False), (99, True)])
def test_100h_flight_time_in_28_days(carry, blocked):
    d = _day_duty(14)  # 2h flight time
    rep = check(d, carry={"flight": {28: carry}})
    assert ("DGCA-CUM-FLIGHT" in hard_rules(rep)) is blocked


# ---------------------------------------------------------------- standby (para 11)
@pytest.mark.parametrize("end, place, blocked", [("18:00", "home", False), ("18:01", "home", True),
                                                 ("14:00", "airport", False), ("14:01", "airport", True)])
def test_standby_length_limits(end, place, blocked):
    sb = Duty("S1", "C1", t(14, "06:00"), kind="standby", standby_end=t(14, end), standby_place=place)
    assert ("DGCA-STANDBY" in hard_rules(check(sb))) is blocked


@pytest.mark.parametrize("on, ok", [("22:30", True), ("22:31", False)])
def test_home_standby_over_6h_cuts_fdp_by_half_the_standby(on, ok):
    # 7h home standby before report -> 13h max FDP minus 3h30 = 9h30
    d = flight_duty("D1", t(14, "13:00"), [(t(14, "14:00"), t(14, on))],
                    standby_start=t(14, "06:00"), standby_place="home")
    assert ("DGCA-FDP" not in hard_rules(check(d))) is ok


def test_home_standby_under_6h_does_not_cut_fdp():
    d = flight_duty("D1", t(14, "11:59"), [(t(14, "12:30"), t(14, "17:30")), (t(14, "18:10"), t(14, "21:59"))],
                    standby_start=t(14, "06:00"), standby_place="home")  # FDP 10h, standby 5h59
    assert check(d).legal


@pytest.mark.parametrize("on, ok", [("19:00", True), ("19:01", False)])
def test_airport_standby_counts_fully_towards_fdp(on, ok):
    d = flight_duty("D1", t(14, "10:00"), [(t(14, "11:00"), t(14, on))],
                    standby_start=t(14, "06:00"), standby_place="airport")
    assert ("DGCA-FDP" not in hard_rules(check(d))) is ok


# ---------------------------------------------------------------- time zones and input safety
def test_utc_input_gives_the_same_answer_as_ist():
    ist = flight_duty("D1", t(14, "20:00"), even_legs(t(14, "21:00"), 3, 60))
    utc = Duty("D1", "C1", ist.report.astimezone(timezone.utc),
               tuple(Sector(s.flight, s.dep, s.arr, s.off_block.astimezone(timezone.utc), s.on_block.astimezone(timezone.utc))
                     for s in ist.sectors))
    assert hard_rules(check(ist)) == hard_rules(check(utc)) == {"DGCA-NIGHT-LANDINGS"}


def test_naive_datetimes_are_rejected():
    with pytest.raises(ValueError):
        Sector("X1", "DEL", "BOM", datetime(2026, 12, 14, 8, 0), datetime(2026, 12, 14, 10, 0))


def test_every_violation_cites_a_car_paragraph():
    d = flight_duty("D1", t(14, "20:00"), even_legs(t(14, "21:00"), 3, 60))
    assert all(v.reference.startswith("CAR 7-J-III para") for v in check(d).violations)
