"""Time entity for Clever: the 'ready by' departure time on the home charging profile."""

from __future__ import annotations

from datetime import time as dt_time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CleverConfigEntry
from .api import CleverError, dig
from .entity import CleverEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CleverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DepartureTimeEntity(entry.runtime_data)])


def _parse_hhmm(value) -> dt_time | None:
    if not value or not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) < 2:
        return None
    try:
        return dt_time(hour=int(parts[0]), minute=int(parts[1]))
    except (ValueError, TypeError):
        return None


class DepartureTimeEntity(CleverEntity, TimeEntity):
    """The time the car should be ready by ('afgang'); Clever charges cheapest to reach it."""

    _attr_translation_key = "departure_time"
    _attr_icon = "mdi:clock-end"

    def __init__(self, c) -> None:
        super().__init__(c, "departure_time")
        self._override: dt_time | None = None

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
    def native_value(self) -> dt_time | None:
        if self._override is not None:
            return self._override
        v = dig(self.coordinator.data.profile, "strategySettings", "departureTime")
        if v is None:
            v = (self.coordinator.data.profile or {}).get("departureTime")
        return _parse_hhmm(v)

    async def async_set_value(self, value: dt_time) -> None:
        if not self._profile_id:
            raise HomeAssistantError("Clever: ingen ladeprofil fundet")
        hhmm = value.strftime("%H:%M")
        try:
            await self.coordinator.client.set_profile_departure_time(self._profile_id, hhmm)
        except CleverError as err:
            raise HomeAssistantError(f"Clever: {err}") from err
        self._override = dt_time(hour=value.hour, minute=value.minute)
        self.async_write_ha_state()
        self.coordinator.force_slow_refresh()
        await self.coordinator.async_request_refresh()
