"""Start time for the firmware update queue."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .entity import QueueEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    async_add_entities([QueueStartTime(entry.runtime_data, entry, "start_time")])


class QueueStartTime(QueueEntity, DateTimeEntity):
    """When the queue starts. Setting it also releases a held queue."""

    _attr_name = "Start time"
    _attr_icon = "mdi:calendar-clock"

    @property
    def native_value(self) -> datetime | None:
        return self._manager.start_at

    async def async_set_value(self, value: datetime) -> None:
        self._manager.set_start(value, resume=True)
