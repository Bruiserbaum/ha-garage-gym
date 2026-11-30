"""Buttons: warm up now, cancel warm-up, run setup check."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GarageConfigEntry
from .coordinator import GarageController
from .entity import GarageEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GarageConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([GarageButton(c, "warm_up_now"), GarageButton(c, "cancel_warm_up"),
                        GarageButton(c, "run_setup_check")])


class GarageButton(GarageEntity, ButtonEntity):
    def __init__(self, controller: GarageController, key: str) -> None:
        super().__init__(controller, key)
        if key == "run_setup_check":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        c = self.coordinator
        key = self.translation_key
        if key == "warm_up_now":
            await c.async_boost()
        elif key == "cancel_warm_up":
            await c.async_cancel()
        else:
            await c.async_run_setup_check()
