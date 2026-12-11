"""Firmware Update Queue: install updates one at a time, on a schedule."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .manager import QueueManager

PLATFORMS = [Platform.SENSOR, Platform.DATETIME, Platform.SWITCH, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ADD_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional("all_pending", default=False): cv.boolean,
        vol.Optional("start_at"): cv.datetime,
        vol.Optional("hold", default=False): cv.boolean,
    }
)
TOGGLE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional("hold", default=False): cv.boolean,
    }
)
REMOVE_SCHEMA = vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.entity_ids})
SCHEDULE_SCHEMA = vol.Schema({vol.Optional("start_at"): cv.datetime})
EMPTY_SCHEMA = vol.Schema({})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services."""

    def _manager() -> QueueManager:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                return entry.runtime_data
        raise ServiceValidationError("Firmware Update Queue is not set up")

    async def _add(call: ServiceCall) -> None:
        manager = _manager()
        entity_ids = list(call.data.get(ATTR_ENTITY_ID, []))
        if call.data["all_pending"]:
            entity_ids += [item["entity_id"] for item in manager.pending_updates()]
        if not entity_ids:
            raise ServiceValidationError("No updates to add")
        manager.add(entity_ids, call.data.get("start_at"), hold=call.data["hold"])

    async def _toggle(call: ServiceCall) -> None:
        _manager().toggle(list(call.data[ATTR_ENTITY_ID]), hold=call.data["hold"])

    async def _start_now(call: ServiceCall) -> None:
        _manager().start_now()

    async def _remove(call: ServiceCall) -> None:
        _manager().remove(list(call.data[ATTR_ENTITY_ID]))

    async def _clear(call: ServiceCall) -> None:
        _manager().clear()

    async def _schedule(call: ServiceCall) -> None:
        _manager().set_start(call.data.get("start_at"))

    async def _pause(call: ServiceCall) -> None:
        _manager().set_paused(True)

    async def _resume(call: ServiceCall) -> None:
        _manager().set_paused(False)

    hass.services.async_register(DOMAIN, "add", _add, schema=ADD_SCHEMA)
    hass.services.async_register(DOMAIN, "toggle", _toggle, schema=TOGGLE_SCHEMA)
    hass.services.async_register(DOMAIN, "start_now", _start_now, schema=EMPTY_SCHEMA)
    hass.services.async_register(DOMAIN, "remove", _remove, schema=REMOVE_SCHEMA)
    hass.services.async_register(DOMAIN, "clear", _clear, schema=EMPTY_SCHEMA)
    hass.services.async_register(DOMAIN, "schedule", _schedule, schema=SCHEDULE_SCHEMA)
    hass.services.async_register(DOMAIN, "pause", _pause, schema=EMPTY_SCHEMA)
    hass.services.async_register(DOMAIN, "resume", _resume, schema=EMPTY_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the queue."""
    manager = QueueManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Cancelled automatically when the entry unloads.
    entry.async_create_background_task(hass, manager.async_run(), DOMAIN)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the queue."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
