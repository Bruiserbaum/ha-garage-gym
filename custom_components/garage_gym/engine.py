"""Pure decision logic for Garage Gym (no Home Assistant imports).

The heater: safety first (no reading, overheat cutoff, max run time), then
freeze protection, then warming up for the next workout (started early enough
to reach the target by workout time, using a learned heat-up rate), then a
manual "warm up now" boost. Timers (ice bath pump, sauna…) run inside a daily
window, optionally only while a sensor is above or below a value.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass(frozen=True)
class HeaterSettings:
    freeze: bool
    freeze_on: float
    freeze_off: float
    cutoff: float
    workout: bool
    days: frozenset[str]
    workout_time: time
    target: float
    workout_minutes: float
    max_warmup: float  # minutes
    max_run_hours: float
    hysteresis: float


@dataclass(frozen=True)
class Decision:
    on: bool
    mode: str  # off|no_reading|cutoff|resting|freeze|warmup|workout|boost|idle
    reason: str


def next_workout(now: datetime, s: HeaterSettings) -> datetime | None:
    """The next workout start that hasn't ended yet (today's counts until it's over)."""
    if not s.workout or not s.days:
        return None
    for i in range(0, 8):
        day: date = (now + timedelta(days=i)).date()
        if WEEKDAYS[day.weekday()] not in s.days:
            continue
        start = datetime.combine(day, s.workout_time, tzinfo=now.tzinfo)
        if start + timedelta(minutes=s.workout_minutes) > now:
            return start
    return None


def warmup_minutes(temp: float, target: float, rate_per_hour: float, max_minutes: float) -> float:
    """How long before workout time to start heating: time to climb plus a 15 min margin."""
    if temp >= target:
        return 15.0
    rate = max(rate_per_hour, 0.5)
    return max(15.0, min(max_minutes, (target - temp) / rate * 60 + 15))


@dataclass
class HeaterState:
    """What the controller remembers between ticks."""

    warming_for: datetime | None = None  # the workout a warm-up has started for (latched)
    boost_until: datetime | None = None
    run_since: datetime | None = None  # heater on (by us) since
    rest_until: datetime | None = None
    freeze_active: bool = False
    skipped: datetime | None = None  # a workout whose warm-up was cancelled


def decide(now: datetime, temp: float | None, heater_on: bool, s: HeaterSettings, st: HeaterState,
           rate: float) -> Decision:
    """Decide the heater, updating the latches in ``st``."""
    if temp is None:
        st.freeze_active = False
        return Decision(False, "no_reading", "no reading from the temperature sensor: heater kept off")
    if temp >= s.cutoff:
        st.freeze_active = False
        return Decision(False, "cutoff", f"{temp:g}° is at or above the {s.cutoff:g}° cutoff")
    if st.rest_until and now < st.rest_until:
        return Decision(False, "resting", f"ran {s.max_run_hours:g} h straight; resting until {st.rest_until:%H:%M}")
    st.rest_until = None
    if heater_on and st.run_since and now - st.run_since >= timedelta(hours=s.max_run_hours):
        st.rest_until = now + timedelta(minutes=30)
        st.run_since = None
        return Decision(False, "resting", f"ran {s.max_run_hours:g} h straight; resting 30 min")

    # Freeze protection: on below freeze_on, off again at freeze_off.
    if s.freeze and (temp <= s.freeze_on or (st.freeze_active and temp < s.freeze_off)):
        st.freeze_active = True
        freeze = Decision(True, "freeze", f"{temp:g}° — keeping it above freezing (on below {s.freeze_on:g}°, "
                                          f"off at {s.freeze_off:g}°)")
    else:
        st.freeze_active = False
        freeze = None

    target = min(s.target, s.cutoff - s.hysteresis)

    def hold(mode: str, why: str) -> Decision:
        if temp < target - s.hysteresis or (heater_on and temp < target):
            return Decision(True, mode, f"{why}: heating to {target:g}° (now {temp:g}°)")
        return Decision(False, mode, f"{why}: at {temp:g}°, target {target:g}°")

    # Warm-up for the next workout, latched once started so it doesn't stop as the room warms.
    workout = next_workout(now, s)
    if st.warming_for and (not s.workout or now >= st.warming_for + timedelta(minutes=s.workout_minutes)):
        st.warming_for = None
    if workout and st.warming_for is None and workout != st.skipped:
        lead = warmup_minutes(temp, target, rate, s.max_warmup)
        if now >= workout - timedelta(minutes=lead):
            st.warming_for = workout
    if st.warming_for:
        mode = "workout" if now >= st.warming_for else "warmup"
        why = (f"workout until {st.warming_for + timedelta(minutes=s.workout_minutes):%H:%M}" if mode == "workout"
               else f"warming up for the {st.warming_for:%H:%M} workout")
        d = hold(mode, why)
        return freeze if (freeze and not d.on) else d

    if st.boost_until and now < st.boost_until:
        d = hold("boost", f"warm up now, until {st.boost_until:%H:%M}")
        return freeze if (freeze and not d.on) else d
    st.boost_until = None

    if freeze:
        return freeze
    if workout:
        return Decision(False, "idle", f"next workout {workout:%a %H:%M}")
    return Decision(False, "idle", "nothing scheduled")


def warmup_start(now: datetime, temp: float | None, s: HeaterSettings, st: HeaterState, rate: float) -> datetime | None:
    """When the next warm-up starts (or started), for display."""
    if st.warming_for:
        return None
    workout = next_workout(now, s)
    if workout is None or temp is None or workout == st.skipped:
        return None
    target = min(s.target, s.cutoff - s.hysteresis)
    return workout - timedelta(minutes=warmup_minutes(temp, target, rate, s.max_warmup))


@dataclass
class RateLearner:
    """Learns how fast the heater warms the garage (degrees per hour)."""

    rate: float
    start: tuple[datetime, float] | None = None
    samples: int = 0

    def heater(self, on: bool, now: datetime, temp: float | None) -> None:
        if on and self.start is None and temp is not None:
            self.start = (now, temp)
        elif not on and self.start is not None:
            self.finish(now, temp)

    def finish(self, now: datetime, temp: float | None) -> None:
        start, self.start = self.start, None
        if start is None or temp is None:
            return
        hours = (now - start[0]).total_seconds() / 3600
        rise = temp - start[1]
        if hours < 1 / 3 or rise <= 0:
            return
        measured = max(0.5, min(40.0, rise / hours))
        self.rate = measured if self.samples == 0 else round(self.rate * 0.7 + measured * 0.3, 2)
        self.samples += 1


# ------------------------------------------------------------------ timers


@dataclass(frozen=True)
class TimerSettings:
    on_time: time
    off_time: time
    days: frozenset[str]
    condition: str = "none"  # none|above|below
    value: float | None = None
    max_minutes: float = 0


def in_window(now: datetime, on: time, off: time, days: frozenset[str]) -> bool:
    """Inside on..off today (or a window that started yesterday and runs past midnight)."""
    t = now.time()
    today = WEEKDAYS[now.weekday()]
    yesterday = WEEKDAYS[(now.weekday() - 1) % 7]
    if on == off:
        return False
    if on < off:
        return today in days and on <= t < off
    return (today in days and t >= on) or (yesterday in days and t < off)


@dataclass
class TimerState:
    on_since: datetime | None = None
    manual_until_window_end: bool = False
    was_in_window: bool = False


def timer_decide(now: datetime, s: TimerSettings, st: TimerState, reading: float | None, is_on: bool | None
                 ) -> tuple[bool | None, str]:
    """(True=turn on, False=turn off, None=leave it, reason)."""
    window = in_window(now, s.on_time, s.off_time, s.days)
    started = window and not st.was_in_window
    ended = st.was_in_window and not window
    st.was_in_window = window
    if started or ended:
        st.manual_until_window_end = False
    if is_on and st.on_since is None:
        st.on_since = now
    if not is_on:
        st.on_since = None
    if s.max_minutes and is_on and st.on_since and now - st.on_since >= timedelta(minutes=s.max_minutes):
        return False, f"on for {s.max_minutes:g} min, the most allowed"
    if ended:
        return False, f"window ended at {s.off_time:%H:%M}"
    if not window:
        return None, f"off-window; runs {s.on_time:%H:%M}–{s.off_time:%H:%M}"
    if st.manual_until_window_end:
        return None, "changed by hand; left alone until this window ends"
    if s.condition in ("above", "below") and s.value is not None:
        if reading is None:
            return False, "no reading from the condition sensor"
        ok = reading > s.value if s.condition == "above" else reading < s.value
        if not ok:
            return False, f"in window, but {reading:g} isn't {s.condition} {s.value:g}"
        return True, f"in window and {reading:g} is {s.condition} {s.value:g}"
    return True, f"in window until {s.off_time:%H:%M}"


def parse_time(value: Any, default: time) -> time:
    try:
        return time.fromisoformat(str(value))
    except (TypeError, ValueError):
        return default
