"""Diagnostics download."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import GarageConfigEntry, diag


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GarageConfigEntry) -> dict[str, Any]:
    return diag(entry)
