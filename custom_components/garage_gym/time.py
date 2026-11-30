"""Workout time (changed live)."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GarageConfigEntry
from .const import CONF_WORKOUT_TIME
from .coordinator import GarageController
from .engine import parse_time
from .entity import GarageEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GarageConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([WorkoutTime(entry.runtime_data)])


class WorkoutTime(GarageEntity, TimeEntity):
    def __init__(self, controller: GarageController) -> None:
        super().__init__(controller, "workout_time")

    @property
    def native_value(self) -> time:
        return parse_time(self.coordinator.opt(CONF_WORKOUT_TIME), time(6))

    async def async_set_value(self, value: time) -> None:
        self.coordinator.set_live_option(CONF_WORKOUT_TIME, value.strftime("%H:%M:%S"))
