"""Buttons for the firmware update queue."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .entity import QueueEntity
from .manager import QueueManager

BUTTONS = (
    ("start_now", "Start now", "mdi:play-circle-outline"),
    ("add_all_pending", "Add all pending", "mdi:playlist-plus"),
    ("clear", "Clear", "mdi:playlist-remove"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    manager: QueueManager = entry.runtime_data
    async_add_entities(
        QueueButton(manager, entry, key, name, icon) for key, name, icon in BUTTONS
    )


class QueueButton(QueueEntity, ButtonEntity):
    """One queue command."""

    def __init__(self, manager, entry, key: str, name: str, icon: str) -> None:
        super().__init__(manager, entry, key)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon

    async def async_press(self) -> None:
        if self._key == "start_now":
            self._manager.start_now()
        elif self._key == "add_all_pending":
            # held so a start time can still be chosen
            self._manager.add_all_pending(hold=True)
        else:
            self._manager.clear()
