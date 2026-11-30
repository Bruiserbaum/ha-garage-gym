"""Numbers: workout temperature, overheat cutoff, freeze protection temperature (changed live)."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GarageConfigEntry
from .const import CONF_CUTOFF, CONF_FREEZE_OFF, CONF_FREEZE_ON, CONF_WORKOUT_TEMP
from .coordinator import GarageController
from .entity import GarageEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GarageConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([TempNumber(c, "workout_temperature", CONF_WORKOUT_TEMP),
                        TempNumber(c, "cutoff", CONF_CUTOFF),
                        TempNumber(c, "freeze_on_below", CONF_FREEZE_ON)])


class TempNumber(GarageEntity, NumberEntity):
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX

    def __init__(self, controller: GarageController, key: str, option: str) -> None:
        super().__init__(controller, key)
        self._option = option
        c = controller.celsius
        self._attr_native_unit_of_measurement = controller.hass.config.units.temperature_unit
        self._attr_native_min_value = -10 if c else 14
        self._attr_native_max_value = 40 if c else 104
        self._attr_native_step = 0.5 if c else 1

    @property
    def native_value(self) -> float:
        return float(self.coordinator.opt(self._option))

    async def async_set_native_value(self, value: float) -> None:
        c = self.coordinator
        target = value if self._option == CONF_WORKOUT_TEMP else float(c.opt(CONF_WORKOUT_TEMP))
        cutoff = value if self._option == CONF_CUTOFF else float(c.opt(CONF_CUTOFF))
        freeze_on = value if self._option == CONF_FREEZE_ON else float(c.opt(CONF_FREEZE_ON))
        if target >= cutoff:
            raise ServiceValidationError("The workout temperature must be below the overheat cutoff")
        if freeze_on >= cutoff:
            raise ServiceValidationError("Freeze protection must be below the overheat cutoff")
        if self._option == CONF_FREEZE_ON:
            gap = float(c.opt(CONF_FREEZE_OFF)) - float(c.opt(CONF_FREEZE_ON))
            c.set_live_option(CONF_FREEZE_OFF, value + max(gap, 1))
        c.set_live_option(self._option, value)
