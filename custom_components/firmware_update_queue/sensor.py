"""Status sensor for the firmware update queue."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .entity import QueueEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    async_add_entities(
        [
            QueueSensor(entry.runtime_data, entry, "queue"),
            QueueProgressSensor(entry.runtime_data, entry, "progress"),
        ]
    )


class QueueSensor(QueueEntity, SensorEntity):
    """Number of updates left in the queue, with details as attributes."""

    _attr_name = None  # takes the device name: sensor.firmware_update_queue
    _attr_icon = "mdi:update"
    _attr_native_unit_of_measurement = "updates"

    @property
    def native_value(self) -> int:
        return len(self._manager.queue)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        manager = self._manager
        return {
            "status": manager.status,
            "paused": manager.paused,
            "current": manager.current,
            "current_name": manager.name_of(manager.current)
            if manager.current
            else None,
            "progress": manager.progress,
            "remaining": manager.remaining_text,
            "start_at": manager.start_at.isoformat() if manager.start_at else None,
            "queue": list(manager.queue),
            "queue_names": [manager.name_of(e) for e in manager.queue],
            "history": manager.history[:20],
        }


class QueueProgressSensor(QueueEntity, SensorEntity):
    """Percent done of the update that is installing, with time left."""

    _attr_name = "Progress"
    _attr_icon = "mdi:progress-download"
    _attr_native_unit_of_measurement = "%"

    @property
    def native_value(self) -> int | None:
        return self._manager.progress

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        manager = self._manager
        return {
            "current": manager.current,
            "current_name": manager.name_of(manager.current)
            if manager.current
            else None,
            "remaining": manager.remaining_text,
            "remaining_seconds": manager.remaining,
        }
