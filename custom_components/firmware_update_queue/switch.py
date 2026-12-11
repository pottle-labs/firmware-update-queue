"""Pause switch for the firmware update queue."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .entity import QueueEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    async_add_entities([QueuePaused(entry.runtime_data, entry, "paused")])


class QueuePaused(QueueEntity, SwitchEntity):
    """On while the queue is paused or held."""

    _attr_name = "Paused"
    _attr_icon = "mdi:pause-circle-outline"

    @property
    def is_on(self) -> bool:
        return self._manager.paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._manager.set_paused(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._manager.set_paused(False)
