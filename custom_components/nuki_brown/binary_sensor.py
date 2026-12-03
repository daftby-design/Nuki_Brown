"""Binary sensors: low batteries, door open, connection."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOOR_SENSOR_ABSENT
from .coordinator import NukiBrownConfigEntry, NukiBrownData
from .entity import NukiBrownEntity

PARALLEL_UPDATES = 0


def _st(d: NukiBrownData) -> dict:
    return d.lock.get("state") or {}


@dataclass(frozen=True, kw_only=True)
class NukiBrownBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[NukiBrownData], bool | None]
    exists: Callable[[NukiBrownData], bool] = lambda d: True


BINARY_SENSORS: tuple[NukiBrownBinaryDescription, ...] = (
    NukiBrownBinaryDescription(
        key="battery_critical", translation_key="lock_battery", device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC, value=lambda d: bool(_st(d).get("batteryCritical")),
    ),
    NukiBrownBinaryDescription(
        key="keypad_battery_critical", translation_key="keypad_battery", device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC, value=lambda d: bool(_st(d).get("keypadBatteryCritical")),
        exists=lambda d: "keypadBatteryCritical" in _st(d),
    ),
    NukiBrownBinaryDescription(
        key="door_open", device_class=BinarySensorDeviceClass.DOOR,
        value=lambda d: {3: True, 2: False}.get(_st(d).get("doorState")),
        exists=lambda d: _st(d).get("doorState", 0) not in DOOR_SENSOR_ABSENT,
    ),
    NukiBrownBinaryDescription(
        key="connected", translation_key="connected", device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC, value=lambda d: d.lock.get("serverState", 0) == 0,
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: NukiBrownConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(NukiBrownBinarySensor(coordinator, d) for d in BINARY_SENSORS if d.exists(coordinator.data))


class NukiBrownBinarySensor(NukiBrownEntity, BinarySensorEntity):
    entity_description: NukiBrownBinaryDescription

    def __init__(self, coordinator, description: NukiBrownBinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.coordinator.data)
