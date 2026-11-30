"""Switches: automatic control, freeze protection, workout warm-up, and one per timer."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import GarageConfigEntry
from .const import CONF_FREEZE, CONF_WORKOUT
from .coordinator import GarageController
from .entity import GarageEntity, TimerEntity, timer_subentries


async def async_setup_entry(
    hass: HomeAssistant, entry: GarageConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([AutoSwitch(c), OptionSwitch(c, "freeze_protection", CONF_FREEZE),
                        OptionSwitch(c, "workout_warmup", CONF_WORKOUT)])
    for sub in timer_subentries(c):
        async_add_entities([TimerSwitch(c, sub)], config_subentry_id=sub.subentry_id)


class AutoSwitch(GarageEntity, SwitchEntity, RestoreEntity):
    def __init__(self, controller: GarageController) -> None:
        super().__init__(controller, "automatic_control")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self.coordinator.enabled = last.state != STATE_OFF

    @property
    def is_on(self) -> bool:
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.enabled = True
        await self.coordinator.async_evaluate()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.enabled = False
        self.coordinator.async_update_listeners()


class OptionSwitch(GarageEntity, SwitchEntity):
    def __init__(self, controller: GarageController, key: str, option: str) -> None:
        super().__init__(controller, key)
        self._option = option

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.opt(self._option))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.set_live_option(self._option, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.set_live_option(self._option, False)


class TimerSwitch(TimerEntity, SwitchEntity, RestoreEntity):
    def __init__(self, controller: GarageController, subentry: ConfigSubentry) -> None:
        super().__init__(controller, subentry, "timer_enabled")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self.coordinator.timer_enabled[self.sid] = last.state != STATE_OFF

    @property
    def is_on(self) -> bool:
        return self.coordinator.timer_enabled.get(self.sid, True)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.timer_enabled[self.sid] = True
        await self.coordinator.async_evaluate()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.timer_enabled[self.sid] = False
        self.coordinator.async_update_listeners()
