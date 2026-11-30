"""Base entities for Garage Gym."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SUBENTRY_TIMER
from .coordinator import GarageController


class GarageEntity(CoordinatorEntity[GarageController]):
    _attr_has_entity_name = True

    def __init__(self, controller: GarageController, key: str) -> None:
        super().__init__(controller)
        entry = controller.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title,
                                            manufacturer="BaumHome", model="Garage Gym")


class TimerEntity(CoordinatorEntity[GarageController]):
    _attr_has_entity_name = True

    def __init__(self, controller: GarageController, subentry: ConfigSubentry, key: str) -> None:
        super().__init__(controller)
        entry = controller.config_entry
        self.sid = subentry.subentry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{subentry.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, f"{entry.entry_id}_{subentry.subentry_id}")},
                                            name=subentry.title, manufacturer="BaumHome", model="Garage Gym timer")


def timer_subentries(controller: GarageController) -> list[ConfigSubentry]:
    return [s for s in controller.config_entry.subentries.values() if s.subentry_type == SUBENTRY_TIMER]
