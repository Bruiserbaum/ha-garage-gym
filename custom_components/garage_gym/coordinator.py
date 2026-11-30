"""Controller for Garage Gym: the heater and the timers (ice bath, sauna…)."""

from __future__ import annotations

from collections import deque
from datetime import datetime, time, timedelta
import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import Context, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COND,
    CONF_COND_SENSOR,
    CONF_COND_VALUE,
    CONF_CUTOFF,
    CONF_DAYS,
    CONF_ENTITY,
    CONF_FREEZE,
    CONF_FREEZE_OFF,
    CONF_FREEZE_ON,
    CONF_HEATER,
    CONF_MAX_RUN,
    CONF_MAX_WARMUP,
    CONF_OFF_TIME,
    CONF_ON_TIME,
    CONF_RATE,
    CONF_SENSOR,
    CONF_STALE,
    CONF_TIMER_MAX,
    CONF_WORKOUT,
    CONF_WORKOUT_MINUTES,
    CONF_WORKOUT_TEMP,
    CONF_WORKOUT_TIME,
    DEFAULTS_C,
    DEFAULTS_F,
    DOMAIN,
    HYSTERESIS_F,
    STORAGE_VERSION,
    SUBENTRY_TIMER,
    TICK_SECONDS,
    WEEKDAYS,
)
from .engine import (
    Decision,
    HeaterSettings,
    HeaterState,
    RateLearner,
    TimerSettings,
    TimerState,
    decide,
    next_workout,
    parse_time,
    timer_decide,
    warmup_start,
)

_LOGGER = logging.getLogger(__name__)
OFFLINE = {"unavailable", "unknown"}
SAFETY_MODES = {"no_reading", "cutoff", "resting"}
OUR_ECHO = timedelta(seconds=15)


def reading(state: State | None, stale_minutes: float, now: datetime) -> float | None:
    if state is None or state.state in OFFLINE:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    seen = getattr(state, "last_reported", None) or state.last_updated
    if stale_minutes and now - seen > timedelta(minutes=stale_minutes):
        return None
    return value


def is_on(state: State | None) -> bool | None:
    if state is None or state.state in OFFLINE:
        return None
    return state.state not in ("off", "idle", "closed", "standby")


class GarageController(DataUpdateCoordinator[None]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None)
        self.store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.enabled = True
        self.heater_state = HeaterState()
        self.learner = RateLearner(rate=float(self.opt(CONF_RATE)))
        self.decision = Decision(False, "idle", "starting")
        self.manual_mode: str | None = None  # heater changed by hand while in this mode
        self.timer_enabled: dict[str, bool] = {}
        self.timer_state: dict[str, TimerState] = {}
        self.timer_reason: dict[str, str] = {}
        self.activity: deque[str] = deque(maxlen=30)
        self._ours: dict[str, datetime] = {}
        self._contexts: deque[str] = deque(maxlen=100)
        self._live = False
        self._busy = False

    # ------------------------------------------------------------ settings

    @property
    def celsius(self) -> bool:
        return self.hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS

    def opt(self, key: str) -> Any:
        options = self.config_entry.options
        if key in options:
            return options[key]
        if key in self.config_entry.data:
            return self.config_entry.data[key]
        return (DEFAULTS_C if self.celsius else DEFAULTS_F).get(key)

    def set_live_option(self, key: str, value: Any) -> None:
        self._live = True
        self.hass.config_entries.async_update_entry(self.config_entry,
                                                    options={**self.config_entry.options, key: value})
        self.hass.async_create_task(self.async_evaluate())

    def consume_live_update(self) -> bool:
        live, self._live = self._live, False
        return live

    def settings(self) -> HeaterSettings:
        return HeaterSettings(
            freeze=bool(self.opt(CONF_FREEZE)),
            freeze_on=float(self.opt(CONF_FREEZE_ON)),
            freeze_off=float(self.opt(CONF_FREEZE_OFF)),
            cutoff=float(self.opt(CONF_CUTOFF)),
            workout=bool(self.opt(CONF_WORKOUT)),
            days=frozenset(self.opt(CONF_DAYS) or []),
            workout_time=parse_time(self.opt(CONF_WORKOUT_TIME), time(6)),
            target=float(self.opt(CONF_WORKOUT_TEMP)),
            workout_minutes=float(self.opt(CONF_WORKOUT_MINUTES)),
            max_warmup=float(self.opt(CONF_MAX_WARMUP)),
            max_run_hours=float(self.opt(CONF_MAX_RUN)),
            hysteresis=HYSTERESIS_F * (0.5 if self.celsius else 1),
        )

    def timers(self) -> list[ConfigSubentry]:
        return [s for s in self.config_entry.subentries.values() if s.subentry_type == SUBENTRY_TIMER]

    def timer_settings(self, sub: ConfigSubentry) -> TimerSettings:
        d = sub.data
        value = d.get(CONF_COND_VALUE)
        return TimerSettings(
            on_time=parse_time(d.get(CONF_ON_TIME), time(6)),
            off_time=parse_time(d.get(CONF_OFF_TIME), time(8)),
            days=frozenset(d.get(CONF_DAYS) or WEEKDAYS),
            condition=str(d.get(CONF_COND) or "none") if d.get(CONF_COND_SENSOR) else "none",
            value=float(value) if value not in (None, "") else None,
            max_minutes=float(d.get(CONF_TIMER_MAX) or 0),
        )

    # ------------------------------------------------------------ lifecycle

    async def _async_update_data(self) -> None:
        return None

    async def async_load(self) -> None:
        data = await self.store.async_load() or {}
        if isinstance(data, dict):
            try:
                self.learner.rate = float(data.get("rate", self.learner.rate))
                self.learner.samples = int(data.get("samples", 0))
            except (TypeError, ValueError):
                pass

    def _save(self) -> None:
        self.store.async_delay_save(lambda: {"rate": self.learner.rate, "samples": self.learner.samples}, 5)

    async def async_start(self) -> None:
        entry = self.config_entry
        watched = [self.opt(CONF_SENSOR), self.opt(CONF_HEATER)]
        for sub in self.timers():
            watched += [sub.data.get(CONF_ENTITY), sub.data.get(CONF_COND_SENSOR)]
        watched = sorted({w for w in watched if w})
        entry.async_on_unload(async_track_state_change_event(self.hass, watched, self._on_change))
        entry.async_on_unload(async_track_time_interval(self.hass, self._on_tick, timedelta(seconds=TICK_SECONDS)))
        await self.async_evaluate()

    async def _on_tick(self, _now: datetime) -> None:
        await self.async_evaluate()

    @callback
    def _on_change(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        new, old = event.data["new_state"], event.data["old_state"]
        if new is not None and old is not None and is_on(new) != is_on(old) and is_on(new) is not None:
            if not self._is_ours(entity_id, new):
                self._manual(entity_id, bool(is_on(new)))
        self.hass.async_create_task(self.async_evaluate())

    def _is_ours(self, entity_id: str, state: State) -> bool:
        if state.context and state.context.id in self._contexts:
            return True
        sent = self._ours.get(entity_id)
        return sent is not None and dt_util.utcnow() - sent < OUR_ECHO

    def _manual(self, entity_id: str, on: bool) -> None:
        if entity_id == self.opt(CONF_HEATER):
            self.manual_mode = self.decision.mode
            self._log(f"Heater turned {'on' if on else 'off'} by hand; left alone while {self.decision.mode}")
            return
        for sub in self.timers():
            if sub.data.get(CONF_ENTITY) == entity_id:
                st = self.timer_state.setdefault(sub.subentry_id, TimerState())
                if st.was_in_window:
                    st.manual_until_window_end = True
                    self._log(f"{sub.title} turned {'on' if on else 'off'} by hand")

    # ------------------------------------------------------------ deciding

    def temperature(self, now: datetime | None = None) -> float | None:
        return reading(self.hass.states.get(self.opt(CONF_SENSOR)), float(self.opt(CONF_STALE) or 0),
                       now or dt_util.utcnow())

    async def async_evaluate(self) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            await self._evaluate_heater()
            await self._evaluate_timers()
        finally:
            self._busy = False
        self.async_update_listeners()

    async def _evaluate_heater(self) -> None:
        now = dt_util.now()
        heater = self.opt(CONF_HEATER)
        hstate = self.hass.states.get(heater)
        on = bool(is_on(hstate))
        temp = self.temperature()
        st = self.heater_state
        if on and st.run_since is None:
            st.run_since = now
        elif not on:
            st.run_since = None
        before = self.learner.samples
        self.learner.heater(on, now, temp)
        if self.learner.samples != before:
            self._log(f"Heat-up rate now {self.learner.rate:g}°/h")
            self._save()
        decision = decide(now, temp, on, self.settings(), st, self.learner.rate)
        if decision.mode != self.decision.mode:
            self._log(f"Heater: {decision.reason}")
            if self.manual_mode and self.manual_mode != decision.mode:
                self.manual_mode = None
        self.decision = decision
        if not self.enabled or hstate is None or hstate.state in OFFLINE:
            return
        if decision.mode not in SAFETY_MODES and self.manual_mode == decision.mode:
            return
        if decision.on != on:
            # Safety (no reading, cutoff, resting) always turns it off, even after a hand change.
            await self._switch(heater, decision.on)

    async def _evaluate_timers(self) -> None:
        now = dt_util.now()
        for sub in self.timers():
            entity = sub.data.get(CONF_ENTITY)
            st = self.timer_state.setdefault(sub.subentry_id, TimerState())
            state = self.hass.states.get(entity) if entity else None
            cond = sub.data.get(CONF_COND_SENSOR)
            value = reading(self.hass.states.get(cond), 0, now) if cond else None
            want, why = timer_decide(now, self.timer_settings(sub), st, value, is_on(state))
            if not self.timer_enabled.get(sub.subentry_id, True):
                why = "switched off: " + why
                if want is True:
                    want = None
            if why != self.timer_reason.get(sub.subentry_id):
                self.timer_reason[sub.subentry_id] = why
            if not self.enabled or state is None or state.state in OFFLINE or want is None:
                continue
            if want != is_on(state):
                self._log(f"{sub.title}: {'on' if want else 'off'} ({why})")
                await self._switch(entity, want)

    async def _switch(self, entity_id: str, on: bool) -> None:
        context = Context()
        self._contexts.append(context.id)
        self._ours[entity_id] = dt_util.utcnow()
        try:
            await self.hass.services.async_call("homeassistant", "turn_on" if on else "turn_off",
                                                {"entity_id": entity_id}, blocking=True, context=context)
        except Exception as err:  # noqa: BLE001 - keep running for the other devices
            _LOGGER.warning("Turning %s %s failed: %s", entity_id, "on" if on else "off", err)
            self._log(f"⚠️ {entity_id}: turning {'on' if on else 'off'} failed")

    # ------------------------------------------------------------ actions

    async def async_boost(self, minutes: float | None = None) -> None:
        minutes = float(minutes or self.opt(CONF_WORKOUT_MINUTES))
        self.heater_state.boost_until = dt_util.now() + timedelta(minutes=minutes)
        self.manual_mode = None
        self._log(f"Warm up now for {minutes:g} min")
        await self.async_evaluate()

    async def async_cancel(self) -> None:
        st = self.heater_state
        st.boost_until = None
        if st.warming_for:
            st.skipped, st.warming_for = st.warming_for, None  # don't start again for this workout
        self._log("Warm-up cancelled")
        await self.async_evaluate()

    def warmup_starts(self) -> datetime | None:
        now = dt_util.now()
        return warmup_start(now, self.temperature(), self.settings(), self.heater_state, self.learner.rate)

    def _log(self, text: str) -> None:
        self.activity.appendleft(f"{dt_util.now():%a %H:%M} {text}")

    # ------------------------------------------------------------ report

    def setup_report(self) -> tuple[str, list[str]]:
        lines: list[str] = []
        bad = warn = False
        s = self.settings()
        unit = "°C" if self.celsius else "°F"

        def ok(t: str) -> None:
            lines.append(f"✅ {t}")

        def warning(t: str) -> None:
            nonlocal warn
            warn = True
            lines.append(f"⚠️ {t}")

        def problem(t: str) -> None:
            nonlocal bad
            bad = True
            lines.append(f"❌ {t}")

        lines.append(f"**Heater:** {self.decision.reason}")
        if not self.enabled:
            warning("Automatic control is switched off")
        sensor = self.opt(CONF_SENSOR)
        st = self.hass.states.get(sensor)
        temp = self.temperature()
        if st is None:
            problem(f"Temperature sensor {sensor} not found")
        elif temp is None:
            problem(f"{sensor} is {st.state} or hasn't reported for {self.opt(CONF_STALE)} min; the heater stays off")
        else:
            ok(f"{st.name}: {temp:g}{unit}")
        heater = self.opt(CONF_HEATER)
        hs = self.hass.states.get(heater)
        if hs is None:
            problem(f"Heater {heater} not found")
        elif hs.state in OFFLINE:
            problem(f"Heater {hs.name} is {hs.state}")
        else:
            ok(f"Heater {hs.name} is {hs.state}")
        if s.freeze:
            ok(f"Freeze protection: on below {s.freeze_on:g}{unit}, off at {s.freeze_off:g}{unit}")
        else:
            lines.append("➖ Freeze protection off")
        ok(f"Overheat cutoff {s.cutoff:g}{unit}; never runs more than {s.max_run_hours:g} h straight")
        if s.target >= s.cutoff:
            warning(f"Workout temperature {s.target:g}{unit} is at or above the cutoff; it stops at "
                    f"{s.cutoff - s.hysteresis:g}{unit}")
        if s.workout:
            nxt = next_workout(dt_util.now(), s)
            starts = self.warmup_starts()
            ok(f"Workouts {', '.join(d.title() for d in WEEKDAYS if d in s.days) or 'no days'} at "
               f"{s.workout_time:%H:%M}, {s.target:g}{unit} for {s.workout_minutes:g} min"
               + (f"; next {nxt:%a %H:%M}" if nxt else "")
               + (f", warm-up from about {starts:%H:%M}" if starts else ""))
            lines.append(f"➖ Heat-up rate {self.learner.rate:g}{unit}/h "
                         + (f"(learned from {self.learner.samples} run(s))" if self.learner.samples else "(starting guess)"))
        else:
            lines.append("➖ Workout warm-up off")
        if self.manual_mode:
            lines.append(f"✋ Heater changed by hand; left alone while {self.manual_mode}")
        timers = self.timers()
        if timers:
            lines.append("**Timers**")
        for sub in timers:
            ent = sub.data.get(CONF_ENTITY)
            es = self.hass.states.get(ent) if ent else None
            if es is None:
                problem(f"{sub.title}: {ent} not found")
                continue
            ok(f"{sub.title} ({es.name}) is {es.state}: {self.timer_reason.get(sub.subentry_id, '')}")
            if (cond := sub.data.get(CONF_COND_SENSOR)) and self.hass.states.get(cond) is None:
                problem(f"{sub.title}: condition sensor {cond} not found")
        return ("problem" if bad else "warning" if warn else "ok"), lines

    async def async_run_setup_check(self) -> None:
        level, lines = self.setup_report()
        title = {"ok": "✅ Garage Gym: all good", "warning": "⚠️ Garage Gym: check these",
                 "problem": "❌ Garage Gym: problems found"}[level]
        persistent_notification.async_create(self.hass, "\n\n".join(lines), title=title,
                                             notification_id=f"{DOMAIN}_{self.config_entry.entry_id}_check")
        self.async_update_listeners()
