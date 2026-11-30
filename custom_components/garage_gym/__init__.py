"""Garage Gym: a heater with freeze protection, overheat cutoff and workout warm-up, plus timers."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_VERSION
from .coordinator import GarageController

PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SENSOR, Platform.SWITCH, Platform.TIME]

type GarageConfigEntry = ConfigEntry[GarageController]


async def async_setup_entry(hass: HomeAssistant, entry: GarageConfigEntry) -> bool:
    controller = GarageController(hass, entry)
    await controller.async_load()
    entry.runtime_data = controller
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await controller.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GarageConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GarageConfigEntry) -> None:
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()


async def _async_update_listener(hass: HomeAssistant, entry: GarageConfigEntry) -> None:
    if entry.runtime_data.consume_live_update():
        return
    await hass.config_entries.async_reload(entry.entry_id)


def diag(entry: GarageConfigEntry) -> dict[str, Any]:
    c = entry.runtime_data
    level, report = c.setup_report()
    return {
        "data": dict(entry.data), "options": dict(entry.options),
        "timers": {s.title: dict(s.data) for s in entry.subentries.values()},
        "decision": {"on": c.decision.on, "mode": c.decision.mode, "reason": c.decision.reason},
        "rate": c.learner.rate, "samples": c.learner.samples,
        "activity": list(c.activity),
        "setup_check": {"level": level, "report": report},
    }
