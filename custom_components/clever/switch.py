"""Switches for Clever: preheat (klimastart) and smart charging on the home charging profile."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CleverConfigEntry
from .api import CleverError, dig
from .entity import CleverEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CleverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([PreheatSwitch(c), SmartChargingSwitch(c)])


class _ProfileSwitch(CleverEntity, SwitchEntity):
    """Switch backed by a setting on the home charging profile."""

    def __init__(self, c, key: str) -> None:
        super().__init__(c, key)
        self._override: bool | None = None

    @property
    def _profile_id(self) -> str | None:
        return (self.coordinator.data.profile or {}).get("id")

    @property
    def available(self) -> bool:
        return super().available and bool(self._profile_id)

    def _handle_coordinator_update(self) -> None:
        self._override = None
        super()._handle_coordinator_update()

    async def _call(self, on: bool) -> None:
        raise NotImplementedError

    async def _set(self, on: bool) -> None:
        if not self._profile_id:
            raise HomeAssistantError("Clever: ingen ladeprofil fundet")
        try:
            await self._call(on)
        except CleverError as err:
            raise HomeAssistantError(f"Clever: {err}") from err
        self._override = on
        self.async_write_ha_state()
        self.coordinator.force_slow_refresh()
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class PreheatSwitch(_ProfileSwitch):
    _attr_translation_key = "preheat"
    _attr_icon = "mdi:car-defrost-front"

    def __init__(self, c) -> None:
        super().__init__(c, "preheat")

    @property
    def is_on(self) -> bool | None:
        if self._override is not None:
            return self._override
        v = dig(self.coordinator.data.profile, "strategySettings", "preheatDurationMinutes")
        return None if v is None else v > 0

    async def _call(self, on: bool) -> None:
        await self.coordinator.client.set_profile_preheat(self._profile_id, on)


class SmartChargingSwitch(_ProfileSwitch):
    _attr_translation_key = "smart_charging_switch"
    _attr_icon = "mdi:leaf"

    def __init__(self, c) -> None:
        super().__init__(c, "smart_charging_switch")

    @property
    def is_on(self) -> bool | None:
        if self._override is not None:
            return self._override
        disabled = dig(self.coordinator.data.profile, "strategySettings", "disabled")
        return None if disabled is None else not disabled

    async def _call(self, on: bool) -> None:
        await self.coordinator.client.set_profile_enabled(self._profile_id, on)
