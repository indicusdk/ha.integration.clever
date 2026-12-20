"""Number entities for Clever: kWh per charge on the home charging profile."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CleverConfigEntry
from .api import CleverError, dig
from .entity import CleverEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CleverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([PowerRequiredNumber(entry.runtime_data)])


class PowerRequiredNumber(CleverEntity, NumberEntity):
    """How many kWh the car should charge each session (the Clever app's 'charge amount')."""

    _attr_translation_key = "power_required"
    _attr_icon = "mdi:battery-charging-high"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, c) -> None:
        super().__init__(c, "power_required")
        self._override: float | None = None

    @property
    def _profile_id(self) -> str | None:
        return (self.coordinator.data.profile or {}).get("id")

    @property
    def available(self) -> bool:
        return super().available and bool(self._profile_id)

    def _handle_coordinator_update(self) -> None:
        self._override = None
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> float | None:
        if self._override is not None:
            return self._override
        v = dig(self.coordinator.data.profile, "strategySettings", "powerRequired")
        if v is None:
            v = (self.coordinator.data.profile or {}).get("powerRequired")
        try:
            return None if v is None else float(v)
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        if not self._profile_id:
            raise HomeAssistantError("Clever: ingen ladeprofil fundet")
        kwh = int(round(value))
        try:
            await self.coordinator.client.set_profile_power_required(self._profile_id, kwh)
        except CleverError as err:
            raise HomeAssistantError(f"Clever: {err}") from err
        self._override = float(kwh)
        self.async_write_ha_state()
        self.coordinator.force_slow_refresh()
        await self.coordinator.async_request_refresh()
