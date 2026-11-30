"""Config, options and timer (subentry) flows for Garage Gym."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector as sel

from .const import (
    COND_OPTIONS,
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
    SUBENTRY_TIMER,
    WEEKDAYS,
)

_SWITCHABLE = ["switch", "input_boolean", "climate", "fan", "light", "water_heater"]


def _defaults(hass: HomeAssistant) -> dict[str, Any]:
    return dict(DEFAULTS_C if hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS else DEFAULTS_F)


def _temp(hass: HomeAssistant) -> sel.NumberSelector:
    unit = hass.config.units.temperature_unit
    return sel.NumberSelector(sel.NumberSelectorConfig(min=-20, max=120, step=0.5, unit_of_measurement=unit,
                                                       mode=sel.NumberSelectorMode.BOX))


def _num(lo: float, hi: float, step: float, unit: str) -> sel.NumberSelector:
    return sel.NumberSelector(sel.NumberSelectorConfig(min=lo, max=hi, step=step, unit_of_measurement=unit,
                                                       mode=sel.NumberSelectorMode.BOX))


def _days() -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(options=WEEKDAYS, multiple=True, translation_key="days",
                                                       mode=sel.SelectSelectorMode.LIST))


def _devices_schema() -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_SENSOR): sel.EntitySelector(sel.EntitySelectorConfig(domain="sensor",
                                                                               device_class="temperature")),
        vol.Required(CONF_HEATER): sel.EntitySelector(sel.EntitySelectorConfig(domain=_SWITCHABLE)),
    })


def _settings_schema(hass: HomeAssistant) -> vol.Schema:
    t = _temp(hass)
    return vol.Schema({
        vol.Required(CONF_FREEZE): sel.BooleanSelector(),
        vol.Required(CONF_FREEZE_ON): t,
        vol.Required(CONF_FREEZE_OFF): t,
        vol.Required(CONF_CUTOFF): t,
        vol.Required(CONF_WORKOUT): sel.BooleanSelector(),
        vol.Required(CONF_DAYS): _days(),
        vol.Required(CONF_WORKOUT_TIME): sel.TimeSelector(),
        vol.Required(CONF_WORKOUT_TEMP): t,
        vol.Required(CONF_WORKOUT_MINUTES): _num(15, 360, 5, "min"),
        vol.Required(CONF_MAX_WARMUP): _num(15, 480, 5, "min"),
        vol.Required(CONF_MAX_RUN): _num(0.5, 24, 0.5, "h"),
        vol.Required(CONF_STALE): _num(5, 240, 5, "min"),
    })


def _check_settings(data: dict[str, Any]) -> dict[str, str]:
    if float(data[CONF_FREEZE_OFF]) <= float(data[CONF_FREEZE_ON]):
        return {CONF_FREEZE_OFF: "off_above_on"}
    if float(data[CONF_CUTOFF]) <= float(data[CONF_FREEZE_OFF]):
        return {CONF_CUTOFF: "cutoff_too_low"}
    if float(data[CONF_WORKOUT_TEMP]) >= float(data[CONF_CUTOFF]):
        return {CONF_WORKOUT_TEMP: "target_above_cutoff"}
    if data.get(CONF_WORKOUT) and not data.get(CONF_DAYS):
        return {CONF_DAYS: "no_days"}
    return {}


class GarageGymFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GarageOptionsFlow:
        return GarageOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TIMER: TimerFlow}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data = user_input
            return await self.async_step_settings()
        schema = vol.Schema({vol.Required(CONF_NAME, default="Garage gym"): sel.TextSelector(),
                             **_devices_schema().schema})
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_settings(user_input)
            if not errors:
                name = self._data.pop(CONF_NAME)
                return self.async_create_entry(title=name, data=self._data, options=user_input)
        return self.async_show_form(step_id="settings", data_schema=self.add_suggested_values_to_schema(
            _settings_schema(self.hass), user_input or _defaults(self.hass)), errors=errors)


class GarageOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["settings", "devices"])

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_settings(user_input)
            if not errors:
                return self.async_create_entry(data={**self.config_entry.options, **user_input})
        current = {**_defaults(self.hass), **self.config_entry.options}
        return self.async_show_form(step_id="settings", data_schema=self.add_suggested_values_to_schema(
            _settings_schema(self.hass), user_input or current), errors=errors)

    async def async_step_devices(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self.hass.config_entries.async_update_entry(self.config_entry, data={**self.config_entry.data, **user_input})
            return self.async_create_entry(data=dict(self.config_entry.options))
        return self.async_show_form(step_id="devices", data_schema=self.add_suggested_values_to_schema(
            _devices_schema(), dict(self.config_entry.data)))


class TimerFlow(ConfigSubentryFlow):
    """A device that runs part of the day: ice bath pump, sauna, fan…"""

    def _schema(self) -> vol.Schema:
        return vol.Schema({
            vol.Required(CONF_NAME): sel.TextSelector(),
            vol.Required(CONF_ENTITY): sel.EntitySelector(sel.EntitySelectorConfig(domain=_SWITCHABLE)),
            vol.Required(CONF_ON_TIME): sel.TimeSelector(),
            vol.Required(CONF_OFF_TIME): sel.TimeSelector(),
            vol.Required(CONF_DAYS): _days(),
            vol.Optional(CONF_COND_SENSOR): sel.EntitySelector(sel.EntitySelectorConfig(domain="sensor")),
            vol.Required(CONF_COND): sel.SelectSelector(sel.SelectSelectorConfig(
                options=COND_OPTIONS, translation_key="condition", mode=sel.SelectSelectorMode.DROPDOWN)),
            vol.Optional(CONF_COND_VALUE): _num(-50, 1000, 0.5, ""),
            vol.Required(CONF_TIMER_MAX): _num(0, 1440, 5, "min"),
        })

    def _check(self, data: dict[str, Any]) -> dict[str, str]:
        if not str(data.get(CONF_NAME) or "").strip():
            return {CONF_NAME: "required"}
        if data.get(CONF_ON_TIME) == data.get(CONF_OFF_TIME):
            return {CONF_OFF_TIME: "same_time"}
        if not data.get(CONF_DAYS):
            return {CONF_DAYS: "no_days"}
        if data.get(CONF_COND) in ("above", "below") and (not data.get(CONF_COND_SENSOR)
                                                         or data.get(CONF_COND_VALUE) is None):
            return {CONF_COND_VALUE: "condition_incomplete"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._check(user_input)
            if not errors:
                return self.async_create_entry(title=user_input.pop(CONF_NAME).strip(), data=user_input)
        defaults = {CONF_ON_TIME: "06:00:00", CONF_OFF_TIME: "08:00:00", CONF_DAYS: list(WEEKDAYS),
                    CONF_COND: "none", CONF_TIMER_MAX: 0}
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(
            self._schema(), user_input or defaults), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        sub = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._check(user_input)
            if not errors:
                return self.async_update_and_abort(self._get_entry(), sub, title=user_input.pop(CONF_NAME).strip(),
                                                   data=user_input)
        return self.async_show_form(step_id="reconfigure", data_schema=self.add_suggested_values_to_schema(
            self._schema(), user_input or {**sub.data, CONF_NAME: sub.title}), errors=errors)
