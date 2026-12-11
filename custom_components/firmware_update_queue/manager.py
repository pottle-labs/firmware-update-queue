"""Queue manager: installs updates one at a time and persists across restarts."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
import logging
import math
import time
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STARTED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    AVAILABLE_TIMEOUT,
    CONF_DELAY,
    CONF_FIRMWARE_ONLY,
    CONF_TIMEOUT,
    DEFAULT_DELAY,
    DEFAULT_FIRMWARE_ONLY,
    DEFAULT_TIMEOUT,
    HISTORY_LIMIT,
    POLL_INTERVAL,
    SETTLE_TIMEOUT,
    START_TIMEOUT,
    STARTUP_DELAY,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_SCHEDULED,
    STATUS_UPDATING,
    STORAGE_KEY,
    STORAGE_VERSION,
    SYSTEM_TITLES,
    SYSTEM_UPDATES,
)

_LOGGER = logging.getLogger(__name__)

FEATURE_INSTALL = 1  # UpdateEntityFeature.INSTALL


def _in_progress(state: State | None) -> bool:
    """Return True if the update entity reports an install in progress.

    Newer HA reports a bool, older versions an int percentage.
    """
    if state is None:
        return False
    value = state.attributes.get("in_progress")
    if isinstance(value, bool):
        return value
    return isinstance(value, (int, float))


def decode_version(value: Any, manufacturer: str | None = None) -> str:
    """Make a Zigbee firmware number readable.

    Zigbee2MQTT reports firmware as one big number (16909063, which is
    0x01020307). Inovelli uses the last two bytes as the version (3.07).
    Other makers number their firmware differently (some use dates), so
    only Inovelli values are converted; everything else is returned as is.
    """
    text = "?" if value in (None, "") else str(value)
    if not manufacturer or manufacturer.lower() != "inovelli":
        return text
    if not text.isdigit() or len(text) < 6:
        return text
    number = int(text)
    if number > 0xFFFFFFFF:
        return text
    return f"{(number >> 8) & 0xFF}.{number & 0xFF:02d}"


class QueueManager:
    """Holds the queue and runs it."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.queue: list[str] = []
        self.start_at: datetime | None = None
        self.paused: bool = False
        self.history: list[dict[str, Any]] = []
        self.current: str | None = None
        self.status: str = STATUS_IDLE
        self._listeners: list[Callable[[], None]] = []
        self._wake = asyncio.Event()
        # live progress of the update that is installing
        self.progress: int | None = None
        self.remaining: int | None = None  # estimated seconds left
        self._samples: list[tuple[float, float]] = []

    # ------------------------------------------------------------ storage
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.queue = list(data.get("queue", []))
        self.paused = bool(data.get("paused", False))
        self.history = list(data.get("history", []))
        start = data.get("start_at")
        self.start_at = dt_util.parse_datetime(start) if start else None

    @callback
    def _data(self) -> dict[str, Any]:
        return {
            "queue": self.queue,
            "paused": self.paused,
            "history": self.history,
            "start_at": self.start_at.isoformat() if self.start_at else None,
        }

    @callback
    def _changed(self, wake: bool = True) -> None:
        """Persist, refresh entities, and optionally wake the runner."""
        self._store.async_delay_save(self._data, 1)
        for listener in list(self._listeners):
            listener()
        if wake:
            self._wake.set()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove

    # ------------------------------------------------------------ helpers
    def name_of(self, entity_id: str) -> str:
        state = self.hass.states.get(entity_id)
        if state and state.attributes.get("friendly_name"):
            return str(state.attributes["friendly_name"])
        return entity_id

    def rank(self, entity_id: str) -> int:
        """0 for ordinary updates; 1-3 for supervisor, core, OS (run last)."""
        if entity_id in SYSTEM_UPDATES:
            return SYSTEM_UPDATES[entity_id]
        state = self.hass.states.get(entity_id)
        if state is not None:
            return SYSTEM_TITLES.get(str(state.attributes.get("title")), 0)
        return 0

    def manufacturer_of(self, entity_id: str) -> str | None:
        try:
            from homeassistant.helpers import device_registry as dr
            from homeassistant.helpers import entity_registry as er

            entity = er.async_get(self.hass).async_get(entity_id)
            if entity is None or entity.device_id is None:
                return None
            device = dr.async_get(self.hass).async_get(entity.device_id)
            return device.manufacturer if device else None
        except Exception:  # noqa: BLE001 - cosmetic only
            return None

    def version_text(self, entity_id: str, value: Any) -> str:
        return decode_version(value, self.manufacturer_of(entity_id))

    @callback
    def pending_updates(self) -> list[dict[str, str]]:
        """Update entities that have an update waiting and are not queued."""
        firmware_only = self.entry.options.get(
            CONF_FIRMWARE_ONLY, DEFAULT_FIRMWARE_ONLY
        )
        found: list[dict[str, str]] = []
        for state in self.hass.states.async_all("update"):
            if state.state != STATE_ON or state.entity_id in self.queue:
                continue
            attrs = state.attributes
            try:
                features = int(attrs.get("supported_features", 0) or 0)
            except (TypeError, ValueError):
                features = 0
            if not features & FEATURE_INSTALL or _in_progress(state):
                continue
            if firmware_only and attrs.get("device_class") != "firmware":
                continue
            name = str(attrs.get("friendly_name") or state.entity_id)
            installed = self.version_text(
                state.entity_id, attrs.get("installed_version")
            )
            latest = self.version_text(state.entity_id, attrs.get("latest_version"))
            found.append(
                {
                    "entity_id": state.entity_id,
                    "name": name,
                    "label": f"{name}  ({installed} → {latest})",
                }
            )
        found.sort(key=lambda item: (self.rank(item["entity_id"]), item["name"].lower()))
        return found

    def describe(self) -> str:
        """One-line human summary of the queue."""
        parts = [f"{len(self.queue)} queued"]
        if self.paused:
            parts.append("paused")
        if self.current:
            parts.append(f"updating {self.name_of(self.current)}")
        elif self.start_at and self.start_at > dt_util.utcnow():
            local = dt_util.as_local(self.start_at)
            parts.append(f"starts {local.strftime('%b %d %H:%M')}")
        return ", ".join(parts)

    @staticmethod
    def _normalize(when: datetime | str | None) -> datetime | None:
        if when is None or when == "":
            return None
        if isinstance(when, str):
            when = dt_util.parse_datetime(when)
            if when is None:
                return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return dt_util.as_utc(when)

    # ------------------------------------------------------------ commands
    @callback
    def _maybe_hold(self, hold: bool) -> None:
        """Hold (pause) a fresh queue so the user can finish picking.

        Only when nothing is queued, running or scheduled yet.
        """
        if not hold or self.queue or self.current is not None:
            return
        if self.start_at is not None and self.start_at > dt_util.utcnow():
            return
        self.paused = True

    @callback
    def add(
        self,
        entity_ids: list[str],
        start_at: datetime | str | None = None,
        hold: bool = False,
    ) -> int:
        self._maybe_hold(hold)
        added = 0
        for entity_id in entity_ids:
            if entity_id not in self.queue:
                self.queue.append(entity_id)
                added += 1
        # stable sort: keeps the picked order, system updates go last
        self.queue.sort(key=self.rank)
        when = self._normalize(start_at)
        if when is not None:
            self.start_at = when
        self._changed()
        return added

    @callback
    def add_all_pending(self, hold: bool = False) -> int:
        return self.add([item["entity_id"] for item in self.pending_updates()], hold=hold)

    @callback
    def toggle(self, entity_ids: list[str], hold: bool = False) -> None:
        """Queue items that are not queued, remove ones that are."""
        to_add = [e for e in entity_ids if e not in self.queue]
        to_remove = [e for e in entity_ids if e in self.queue and e != self.current]
        if to_remove:
            self.remove(to_remove)
        if to_add:
            self.add(to_add, hold=hold)

    @callback
    def start_now(self) -> None:
        """Ignore any schedule or hold and start."""
        self.start_at = None
        self.paused = False
        self._changed()

    @callback
    def remove(self, entity_ids: list[str]) -> int:
        before = len(self.queue)
        # the update that is installing can't be stopped, so it stays listed
        self.queue = [
            e for e in self.queue if e not in entity_ids or e == self.current
        ]
        self._changed()
        return before - len(self.queue)

    @callback
    def clear(self) -> int:
        before = len(self.queue)
        self.queue = [e for e in self.queue if e == self.current]
        self._changed()
        return before - len(self.queue)

    @callback
    def set_start(self, start_at: datetime | str | None, resume: bool = False) -> None:
        """Set the start time; None means start as soon as possible."""
        self.start_at = self._normalize(start_at)
        if resume:
            self.paused = False
        self._changed()

    @callback
    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self._changed()

    # ------------------------------------------------------------ runner
    @callback
    def _set_status(self, status: str) -> None:
        if self.status != status:
            self.status = status
            self._changed(wake=False)

    @property
    def remaining_text(self) -> str | None:
        """Human text for the time left on the current update."""
        if self.current is None:
            return None
        if self.progress is None:
            return "in progress"
        if self.remaining is None:
            return "estimating time left"
        if self.remaining < 60:
            return "less than a minute left"
        return f"about {math.ceil(self.remaining / 60)} min left"

    @callback
    def _reset_progress(self) -> None:
        self.progress = None
        self.remaining = None
        self._samples = []

    @callback
    def _sample(self, entity_id: str) -> None:
        """Record progress and estimate time left from the recent speed."""
        state = self.hass.states.get(entity_id)
        pct: Any = None
        if state is not None:
            pct = state.attributes.get("update_percentage")
            if pct is None:
                legacy = state.attributes.get("in_progress")
                if not isinstance(legacy, bool) and isinstance(legacy, (int, float)):
                    pct = legacy
        try:
            pct = None if pct is None else float(pct)
        except (TypeError, ValueError):
            pct = None
        before = (self.progress, self.remaining_text)
        if pct is None:
            self.progress = None
            self.remaining = None
        else:
            now = time.monotonic()
            if self._samples and pct < self._samples[-1][1]:
                self._samples = []  # progress went backwards: start over
            self._samples.append((now, pct))
            # speed over the last 5 minutes
            self._samples = [s for s in self._samples if now - s[0] <= 300]
            first_t, first_p = self._samples[0]
            self.progress = int(pct)
            if now - first_t >= 30 and pct > first_p:
                rate = (pct - first_p) / (now - first_t)
                self.remaining = int((100 - pct) / rate)
        if (self.progress, self.remaining_text) != before:
            for listener in list(self._listeners):
                listener()

    async def _wait(
        self,
        predicate: Callable[[], bool],
        timeout: float,
        tick: Callable[[], None] | None = None,
    ) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if tick is not None:
                tick()
            if predicate():
                return True
            await asyncio.sleep(POLL_INTERVAL)
        return predicate()

    async def async_run(self) -> None:
        """Run forever; cancelled when the config entry unloads."""
        if not self.hass.is_running:
            started = asyncio.Event()

            @callback
            def _started(_: Event) -> None:
                started.set()

            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _started)
            await started.wait()
            # let MQTT / Zigbee entities repopulate their states
            await asyncio.sleep(STARTUP_DELAY)

        while True:
            self._wake.clear()

            if self.paused or not self.queue:
                self._set_status(STATUS_PAUSED if self.paused else STATUS_IDLE)
                await self._wake.wait()
                continue

            if self.start_at is not None:
                wait = (self.start_at - dt_util.utcnow()).total_seconds()
                if wait > 0:
                    self._set_status(STATUS_SCHEDULED)
                    try:
                        async with asyncio.timeout(min(wait, 3600)):
                            await self._wake.wait()
                    except TimeoutError:
                        pass
                    continue

            entity_id = self.queue[0]
            name = self.name_of(entity_id)
            self.current = entity_id
            self._reset_progress()
            self.status = STATUS_UPDATING
            self._changed(wake=False)

            try:
                result, success = await self._process(entity_id)
            except asyncio.CancelledError:
                self.current = None
                self._reset_progress()
                raise
            except Exception as err:  # noqa: BLE001 - never let the runner die
                _LOGGER.exception("Unexpected error updating %s", entity_id)
                result, success = f"Failed: {err}", False

            _LOGGER.info("%s (%s): %s", name, entity_id, result)
            self.current = None
            self._reset_progress()
            if entity_id in self.queue:
                self.queue.remove(entity_id)
            self.history.insert(
                0,
                {
                    "entity_id": entity_id,
                    "name": self.name_of(entity_id),
                    "result": result,
                    "success": success,
                    "finished": dt_util.now().isoformat(timespec="seconds"),
                },
            )
            del self.history[HISTORY_LIMIT:]

            if not self.queue:
                self.start_at = None
                self._notify_finished()
            self._changed(wake=False)

            if self.queue:
                await asyncio.sleep(
                    float(self.entry.options.get(CONF_DELAY, DEFAULT_DELAY))
                )

    async def _process(self, entity_id: str) -> tuple[str, bool]:
        """Install one update and wait for it to finish."""

        def state() -> State | None:
            return self.hass.states.get(entity_id)

        def available() -> bool:
            current = state()
            return current is not None and current.state not in (
                STATE_UNAVAILABLE,
                STATE_UNKNOWN,
            )

        def busy() -> bool:
            return _in_progress(state())

        def is_off() -> bool:
            current = state()
            return current is not None and current.state == STATE_OFF

        if not await self._wait(available, AVAILABLE_TIMEOUT):
            return "Failed: device unavailable", False

        if is_off() and not busy():
            return "Already up to date", True

        minutes = int(self.entry.options.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))
        timeout = minutes * 60

        # If it is already installing (e.g. HA restarted mid-update), just
        # wait for it rather than starting it again.
        if not busy():
            try:
                async with asyncio.timeout(timeout):
                    await self.hass.services.async_call(
                        "update",
                        "install",
                        {ATTR_ENTITY_ID: entity_id},
                        blocking=True,
                    )
            except TimeoutError:
                return f"Failed: timed out after {minutes} min", False
            except Exception as err:  # noqa: BLE001
                return f"Failed: {err}", False
            await self._wait(lambda: busy() or is_off(), START_TIMEOUT)

        if not await self._wait(
            lambda: not busy(), timeout, tick=lambda: self._sample(entity_id)
        ):
            return f"Failed: timed out after {minutes} min", False

        if await self._wait(is_off, SETTLE_TIMEOUT):
            current = state()
            version = current.attributes.get("installed_version") if current else None
            if version:
                return f"Updated to {self.version_text(entity_id, version)}", True
            return "Updated", True

        current = state()
        if current is not None and current.state == STATE_ON:
            return "Failed: update still pending afterwards", False
        return "Failed: device did not come back", False

    @callback
    def _notify_finished(self) -> None:
        recent = self.history[:10]
        lines = [
            f"- {'✅' if item['success'] else '❌'} {item['name']}: {item['result']}"
            for item in recent
        ]
        persistent_notification.async_create(
            self.hass,
            "The firmware update queue is empty. Most recent results:\n\n"
            + "\n".join(lines),
            title="Firmware update queue finished",
            notification_id="firmware_update_queue",
        )
