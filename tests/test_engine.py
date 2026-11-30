"""Heater and timer decisions."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from custom_components.garage_gym.engine import (
    WEEKDAYS,
    HeaterSettings,
    HeaterState,
    RateLearner,
    TimerSettings,
    TimerState,
    decide,
    in_window,
    next_workout,
    timer_decide,
    warmup_minutes,
)

TZ = timezone(timedelta(hours=-8))
MON = datetime(2026, 11, 30, 3, 0, tzinfo=TZ)  # a Monday, 03:00


def S(**kw) -> HeaterSettings:
    base = dict(freeze=True, freeze_on=35, freeze_off=40, cutoff=65, workout=True, days=frozenset(WEEKDAYS),
                workout_time=time(6), target=58, workout_minutes=90, max_warmup=180, max_run_hours=4, hysteresis=1)
    return HeaterSettings(**{**base, **kw})


def test_safety_first() -> None:
    st = HeaterState()
    assert decide(MON, None, True, S(), st, 10).mode == "no_reading"
    assert decide(MON, 65, True, S(), st, 10).mode == "cutoff"
    d = decide(MON, 66, False, S(), HeaterState(boost_until=MON + timedelta(hours=1)), 10)
    assert not d.on and d.mode == "cutoff"


def test_freeze_with_hysteresis() -> None:
    st = HeaterState()
    assert decide(MON.replace(hour=12), 36, False, S(), st, 10).mode == "idle"
    d = decide(MON.replace(hour=12), 35, False, S(), st, 10)
    assert d.on and d.mode == "freeze"
    assert decide(MON.replace(hour=12), 39, True, S(), st, 10).on  # keeps going to 40
    assert not decide(MON.replace(hour=12), 40, True, S(), st, 10).on
    assert not decide(MON.replace(hour=12), 34, False, S(freeze=False), HeaterState(), 10).on


def test_warmup_starts_in_time_and_latches() -> None:
    assert warmup_minutes(40, 58, 10, 180) == 18 / 10 * 60 + 15  # 123 min
    assert warmup_minutes(20, 58, 10, 180) == 180
    st = HeaterState()
    assert decide(MON.replace(hour=3, minute=50), 40, False, S(), st, 10).mode == "idle"
    d = decide(MON.replace(hour=3, minute=58), 40, False, S(), st, 10)
    assert d.on and d.mode == "warmup" and st.warming_for == MON.replace(hour=6)
    # Warmer now (shorter lead) but it stays latched and holds the target
    d = decide(MON.replace(hour=5), 57.5, True, S(), st, 10)
    assert d.on and d.mode == "warmup"
    assert not decide(MON.replace(hour=5, minute=30), 58, True, S(), st, 10).on
    assert decide(MON.replace(hour=6, minute=30), 56, False, S(), st, 10).mode == "workout"
    assert decide(MON.replace(hour=6, minute=30), 56, False, S(), st, 10).on
    d = decide(MON.replace(hour=7, minute=31), 56, True, S(), st, 10)
    assert not d.on and d.mode == "idle" and st.warming_for is None
    # Target is capped below the cutoff
    st = HeaterState()
    d = decide(MON.replace(hour=5, minute=59), 63.5, True, S(target=70), st, 10)
    assert d.on is False or "64" in d.reason


def test_workout_days_and_skip() -> None:
    s = S(days=frozenset({"wed"}))
    assert next_workout(MON, s) == datetime(2026, 12, 2, 6, 0, tzinfo=TZ)
    assert next_workout(MON, S(workout=False)) is None
    st = HeaterState(skipped=MON.replace(hour=6))
    assert decide(MON.replace(hour=5), 40, False, S(), st, 10).mode == "idle"


def test_max_run_rests() -> None:
    st = HeaterState(run_since=MON - timedelta(hours=4), boost_until=MON + timedelta(hours=2))
    d = decide(MON, 45, True, S(), st, 10)
    assert d.mode == "resting" and not d.on
    assert decide(MON + timedelta(minutes=10), 45, False, S(), st, 10).mode == "resting"
    assert decide(MON + timedelta(minutes=31), 45, False, S(), st, 10).on


def test_rate_learner() -> None:
    rl = RateLearner(rate=10)
    rl.heater(True, MON, 40)
    rl.heater(False, MON + timedelta(hours=1), 52)
    assert rl.rate == 12 and rl.samples == 1
    rl.heater(True, MON, 40)
    rl.heater(False, MON + timedelta(minutes=10), 45)  # too short
    assert rl.samples == 1
    rl.heater(True, MON, 40)
    rl.heater(False, MON + timedelta(hours=2), 52)
    assert rl.rate == round(12 * 0.7 + 6 * 0.3, 2)


def test_timer_window() -> None:
    days = frozenset(WEEKDAYS)
    assert in_window(MON.replace(hour=23), time(22), time(2), days)
    assert in_window(MON.replace(hour=1), time(22), time(2), days)
    assert not in_window(MON.replace(hour=1), time(22), time(2), frozenset({"mon"}))  # started Sunday
    s = TimerSettings(time(6), time(8), days, "above", 40)
    st = TimerState()
    assert timer_decide(MON.replace(hour=5), s, st, 45, False)[0] is None
    assert timer_decide(MON.replace(hour=6), s, st, 45, False)[0] is True
    assert timer_decide(MON.replace(hour=6, minute=30), s, st, 39, True)[0] is False
    assert timer_decide(MON.replace(hour=6, minute=40), s, st, None, False)[0] is False
    assert timer_decide(MON.replace(hour=8), s, st, 45, True)[0] is False  # window ended
    assert timer_decide(MON.replace(hour=9), s, st, 45, False)[0] is None
    capped = TimerSettings(time(6), time(8), days, max_minutes=30)
    st = TimerState()
    assert timer_decide(MON.replace(hour=12), capped, st, None, True)[0] is None
    assert timer_decide(MON.replace(hour=12, minute=31), capped, st, None, True)[0] is False
