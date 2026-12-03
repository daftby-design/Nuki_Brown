"""Buttons: check bookings now, ask the lock to sync, delete expired codes, send a test door alert."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NukiWebError
from .coordinator import NukiBrownConfigEntry, NukiBrownCoordinator
from .entity import NukiBrownEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class NukiBrownButtonDescription(ButtonEntityDescription):
    press: Callable[[NukiBrownCoordinator], Awaitable]


async def _sync(c: NukiBrownCoordinator) -> None:
    await c.async_sync()
    await c.async_request_refresh()


async def _expired(c: NukiBrownCoordinator) -> None:
    await c.async_delete_expired(0)
    await c.async_request_refresh()


BUTTONS: tuple[NukiBrownButtonDescription, ...] = (
    NukiBrownButtonDescription(key="check_bookings", translation_key="check_bookings",
                               press=lambda c: c.async_check_bookings_now()),
    NukiBrownButtonDescription(key="sync", translation_key="sync", entity_category=EntityCategory.DIAGNOSTIC,
                               press=_sync),
    NukiBrownButtonDescription(key="delete_expired", translation_key="delete_expired",
                               entity_category=EntityCategory.CONFIG, press=_expired),
    NukiBrownButtonDescription(key="test_alert", translation_key="test_alert",
                               entity_category=EntityCategory.CONFIG, press=lambda c: c.async_test_alert()),
)


async def async_setup_entry(hass: HomeAssistant, entry: NukiBrownConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(NukiBrownButton(entry.runtime_data, d) for d in BUTTONS)


class NukiBrownButton(NukiBrownEntity, ButtonEntity):
    entity_description: NukiBrownButtonDescription

    def __init__(self, coordinator, description: NukiBrownButtonDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        try:
            await self.entity_description.press(self.coordinator)
        except NukiWebError as err:
            raise HomeAssistantError(str(err)) from err
