"""The Nuki lock itself."""
from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity, LockEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import NukiWebError
from .const import (
    LOCK_STATE_LOCKED, LOCK_STATE_LOCKING, LOCK_STATE_MOTOR_BLOCKED, LOCK_STATE_UNLATCHED, LOCK_STATE_UNLATCHING,
    LOCK_STATE_UNLOCKING,
)
from .coordinator import NukiBrownConfigEntry
from .entity import NukiBrownEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: NukiBrownConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([NukiBrownLock(entry.runtime_data)])


class NukiBrownLock(NukiBrownEntity, LockEntity):
    """Lock, unlock and open (unlatch) through the Nuki Web API."""

    _attr_name = None
    _attr_supported_features = LockEntityFeature.OPEN

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "lock")
        self._pending: str | None = None

    @property
    def _state(self) -> int | None:
        return self.lock_state.get("state")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.lock.get("serverState", 0) == 0

    @property
    def is_locked(self) -> bool | None:
        return None if self._state is None else self._state == LOCK_STATE_LOCKED

    @property
    def is_locking(self) -> bool:
        return self._pending == "lock" or self._state == LOCK_STATE_LOCKING

    @property
    def is_unlocking(self) -> bool:
        return self._pending in ("unlock", "unlatch") or self._state in (LOCK_STATE_UNLOCKING, LOCK_STATE_UNLATCHING)

    @property
    def is_open(self) -> bool:
        return self._state == LOCK_STATE_UNLATCHED

    @property
    def is_jammed(self) -> bool:
        return self._state == LOCK_STATE_MOTOR_BLOCKED

    async def _do(self, action: str) -> None:
        try:
            await self.coordinator.async_lock_action(action)
        except NukiWebError as err:
            raise HomeAssistantError(f"The lock didn't respond: {err}") from err
        self._pending = action
        self.async_write_ha_state()
        # The lock reports back to Nuki's servers a few seconds later.
        for delay in (5, 15, 40):
            async_call_later(self.hass, delay, self._refresh_later)
        async_call_later(self.hass, 60, self._give_up_waiting)

    @callback
    def _give_up_waiting(self, _now) -> None:
        if self._pending is not None:
            self._pending = None
            self.async_write_ha_state()

    @callback
    def _refresh_later(self, _now) -> None:
        self.hass.async_create_task(self.coordinator.async_request_refresh())

    @callback
    def _handle_coordinator_update(self) -> None:
        state = self._state
        if self._pending == "lock" and state == LOCK_STATE_LOCKED or \
           self._pending in ("unlock", "unlatch") and state not in (LOCK_STATE_LOCKED, LOCK_STATE_LOCKING, None):
            self._pending = None
        super()._handle_coordinator_update()

    async def async_lock(self, **kwargs: Any) -> None:
        await self._do("lock")

    async def async_unlock(self, **kwargs: Any) -> None:
        await self._do("unlock")

    async def async_open(self, **kwargs: Any) -> None:
        await self._do("unlatch")
