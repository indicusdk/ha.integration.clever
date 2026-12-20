"""Base entity for Clever."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CleverCoordinator


class CleverEntity(CoordinatorEntity[CleverCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CleverCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.box}_{coordinator.conn}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.box}_{coordinator.conn}")},
            name="Clever ladeboks",
            manufacturer="Clever",
            serial_number=str(coordinator.box),
        )

    @property
    def state_data(self) -> dict:
        return self.coordinator.data.state or {}
