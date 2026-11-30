"""Sensors: heater status, warm-up start, heat-up rate, setup check, and each timer's status."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GarageConfigEntry
from .coordinator import GarageController
from .entity import GarageEntity, TimerEntity, timer_subentries

MODES = ["off", "no_reading", "cutoff", "resting", "freeze", "warmup", "workout", "boost", "idle"]


async def async_setup_entry(
    hass: HomeAssistant, entry: GarageConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([HeaterStatus(c), WarmupStarts(c), HeatRate(c), SetupCheck(c)])
    for sub in timer_subentries(c):
        async_add_entities([TimerStatus(c, sub)], config_subentry_id=sub.subentry_id)


class HeaterStatus(GarageEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = MODES

    def __init__(self, controller: GarageController) -> None:
        super().__init__(controller, "heater_status")

    @property
    def native_value(self) -> str:
        return self.coordinator.decision.mode

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        return {"reason": c.decision.reason, "heater_should_be_on": c.decision.on,
                "changed_by_hand": c.manual_mode is not None, "activity": list(c.activity)[:15]}


class WarmupStarts(GarageEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, controller: GarageController) -> None:
        super().__init__(controller, "warmup_starts")

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.warmup_starts()


class HeatRate(GarageEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller: GarageController) -> None:
        super().__init__(controller, "heat_rate")
        self._attr_native_unit_of_measurement = f"{controller.hass.config.units.temperature_unit}/h"

    @property
    def native_value(self) -> float:
        return round(self.coordinator.learner.rate, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"learned_from_runs": self.coordinator.learner.samples}


class SetupCheck(GarageEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["ok", "warning", "problem"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller: GarageController) -> None:
        super().__init__(controller, "setup_check")

    @property
    def native_value(self) -> str:
        return self.coordinator.setup_report()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"report": self.coordinator.setup_report()[1]}


class TimerStatus(TimerEntity, SensorEntity):
    def __init__(self, controller: GarageController, subentry: ConfigSubentry) -> None:
        super().__init__(controller, subentry, "timer_status")

    @property
    def native_value(self) -> str | None:
        reason = self.coordinator.timer_reason.get(self.sid)
        return reason[:255] if reason else None
