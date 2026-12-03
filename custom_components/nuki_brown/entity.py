"""Base entity for Nuki Brown."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NukiBrownCoordinator

LOCK_MODELS = {0: "Smart Lock", 2: "Opener", 3: "Smart Door", 4: "Smart Lock 3.0 / 4.0", 5: "Smart Lock Ultra"}


class NukiBrownEntity(CoordinatorEntity[NukiBrownCoordinator]):
    """An entity belonging to one Nuki lock."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NukiBrownCoordinator, key: str) -> None:
        super().__init__(coordinator)
        lock = coordinator.data.lock
        self._attr_unique_id = f"{coordinator.lock_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(coordinator.lock_id))},
            name=lock.get("name") or "Nuki lock",
            manufacturer="Nuki",
            model=LOCK_MODELS.get(lock.get("type"), "Smart Lock"),
            sw_version=lock.get("firmwareVersion") and str(lock.get("firmwareVersion")),
            configuration_url="https://web.nuki.io",
        )

    @property
    def lock_state(self) -> dict[str, Any]:
        return self.coordinator.data.lock.get("state") or {}
