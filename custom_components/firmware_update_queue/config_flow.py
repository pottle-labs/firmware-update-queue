"""Config and options flow.

The options flow ("Configure") is the user interface: its "Add updates"
step builds a checklist at the moment it opens, containing only update
entities that currently have an update waiting.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateTimeSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_DELAY,
    CONF_FIRMWARE_ONLY,
    CONF_TIMEOUT,
    DEFAULT_DELAY,
    DEFAULT_FIRMWARE_ONLY,
    DEFAULT_TIMEOUT,
    DOMAIN,
)
from .manager import QueueManager


class FirmwareUpdateQueueConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create the single config entry."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=vol.Schema({}))
        return self.async_create_entry(title="Firmware Update Queue", data={})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return FirmwareUpdateQueueOptionsFlow()


class FirmwareUpdateQueueOptionsFlow(OptionsFlow):
    """The Configure dialog."""

    @property
    def _manager(self) -> QueueManager:
        return self.config_entry.runtime_data

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        manager = self._manager
        options = ["add"]
        if manager.queue:
            options += ["remove", "schedule"]
        options.append("resume" if manager.paused else "pause")
        options.append("settings")
        return self.async_show_menu(
            step_id="init",
            menu_options=options,
            description_placeholders={"status": manager.describe()},
        )

    # ---------------------------------------------------------------- add
    async def async_step_add(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        manager = self._manager
        pending = manager.pending_updates()
        if not pending:
            return self.async_abort(reason="no_pending")

        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get("select_all"):
                chosen = [item["entity_id"] for item in pending]
            else:
                chosen = list(user_input.get("updates", []))
            if chosen:
                added = manager.add(chosen, user_input.get("start_at"))
                return self.async_abort(
                    reason="queued",
                    description_placeholders={
                        "count": str(added),
                        "status": manager.describe(),
                    },
                )
            errors["base"] = "nothing_selected"

        schema = vol.Schema(
            {
                vol.Optional("updates", default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(
                                value=item["entity_id"], label=item["label"]
                            )
                            for item in pending
                        ],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional("select_all", default=False): BooleanSelector(),
                vol.Optional("start_at"): DateTimeSelector(),
            }
        )
        return self.async_show_form(
            step_id="add",
            data_schema=schema,
            errors=errors,
            description_placeholders={"count": str(len(pending))},
        )

    # ------------------------------------------------------------- remove
    async def async_step_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        manager = self._manager
        if user_input is not None:
            if user_input.get("clear_all"):
                removed = manager.clear()
            else:
                removed = manager.remove(list(user_input.get("items", [])))
            return self.async_abort(
                reason="removed",
                description_placeholders={
                    "count": str(removed),
                    "status": manager.describe(),
                },
            )
        schema = vol.Schema(
            {
                vol.Optional("items", default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(
                                value=entity_id, label=manager.name_of(entity_id)
                            )
                            for entity_id in manager.queue
                            if entity_id != manager.current
                        ],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional("clear_all", default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="remove", data_schema=schema)

    # ----------------------------------------------------------- schedule
    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        manager = self._manager
        if user_input is not None:
            if user_input.get("start_now"):
                manager.set_start(None)
            else:
                manager.set_start(user_input.get("start_at"))
            return self.async_abort(
                reason="scheduled",
                description_placeholders={"status": manager.describe()},
            )
        schema = vol.Schema(
            {
                vol.Optional("start_at"): DateTimeSelector(),
                vol.Optional("start_now", default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="schedule", data_schema=schema)

    # ------------------------------------------------------- pause/resume
    async def async_step_pause(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._manager.set_paused(True)
        return self.async_abort(reason="paused")

    async def async_step_resume(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._manager.set_paused(False)
        return self.async_abort(
            reason="resumed",
            description_placeholders={"status": self._manager.describe()},
        )

    # ----------------------------------------------------------- settings
    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_TIMEOUT: int(user_input[CONF_TIMEOUT]),
                    CONF_DELAY: int(user_input[CONF_DELAY]),
                    CONF_FIRMWARE_ONLY: bool(user_input[CONF_FIRMWARE_ONLY]),
                }
            )
        current = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_TIMEOUT, default=current.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=10,
                        max=480,
                        step=5,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_DELAY, default=current.get(CONF_DELAY, DEFAULT_DELAY)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=3600,
                        step=5,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_FIRMWARE_ONLY,
                    default=current.get(CONF_FIRMWARE_ONLY, DEFAULT_FIRMWARE_ONLY),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="settings", data_schema=schema)
