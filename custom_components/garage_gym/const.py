"""Constants for Garage Gym."""

from __future__ import annotations

from typing import Any

DOMAIN = "garage_gym"
SUBENTRY_TIMER = "timer"

CONF_SENSOR = "temperature_sensor"
CONF_HEATER = "heater"
CONF_FREEZE = "freeze_protection"
CONF_FREEZE_ON = "freeze_on_below"
CONF_FREEZE_OFF = "freeze_off_at"
CONF_CUTOFF = "cutoff"
CONF_WORKOUT = "workout_warmup"
CONF_DAYS = "days"
CONF_WORKOUT_TIME = "workout_time"
CONF_WORKOUT_TEMP = "workout_temperature"
CONF_WORKOUT_MINUTES = "workout_minutes"
CONF_MAX_WARMUP = "max_warmup_minutes"
CONF_RATE = "heat_rate"
CONF_MAX_RUN = "max_run_hours"
CONF_STALE = "stale_minutes"

# Timer subentry
CONF_ENTITY = "entity"
CONF_ON_TIME = "on_time"
CONF_OFF_TIME = "off_time"
CONF_COND_SENSOR = "condition_sensor"
CONF_COND = "condition"
COND_OPTIONS = ["none", "above", "below"]
CONF_COND_VALUE = "condition_value"
CONF_TIMER_MAX = "max_minutes"

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DEFAULTS_F: dict[str, Any] = {
    CONF_FREEZE: True, CONF_FREEZE_ON: 35, CONF_FREEZE_OFF: 40, CONF_CUTOFF: 65,
    CONF_WORKOUT: True, CONF_DAYS: list(WEEKDAYS), CONF_WORKOUT_TIME: "06:00:00", CONF_WORKOUT_TEMP: 58,
    CONF_WORKOUT_MINUTES: 90, CONF_MAX_WARMUP: 180, CONF_RATE: 10, CONF_MAX_RUN: 4, CONF_STALE: 30,
}
DEFAULTS_C: dict[str, Any] = {**DEFAULTS_F, CONF_FREEZE_ON: 2, CONF_FREEZE_OFF: 4, CONF_CUTOFF: 18,
                              CONF_WORKOUT_TEMP: 14.5, CONF_RATE: 5.5}

TICK_SECONDS = 60
HYSTERESIS_F = 1.0
REST_MINUTES = 30  # after hitting the max run time, rest this long
STORAGE_VERSION = 1
