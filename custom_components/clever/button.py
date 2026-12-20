"""Buttons for Clever (boost control)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CleverConfigEntry
from .api import CleverError
from .const import TIMED_BOOST_MINUTES
from .entity import CleverEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CleverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    cl = c.client
    async_add_entities(
        [
            CleverButton(c, "boost", "mdi:lightning-bolt", lambda b, n: cl.boost(b, n)),
            CleverButton(c, "timed_boost", "mdi:timer-play", lambda b, n: cl.timed_boost(b, n, TIMED_BOOST_MINUTES)),
            CleverButton(c, "unboost", "mdi:leaf", lambda b, n: cl.unboost(b, n)),
        ]
    )


class CleverButton(CleverEntity, ButtonEntity):
    def __init__(self, c, key: str, icon: str, fn) -> None:
        super().__init__(c, key)
        self._attr_translation_key = key
        self._attr_icon = icon
        self._fn = fn

    async def async_press(self) -> None:
        try:
            await self._fn(self.coordinator.box, self.coordinator.conn)
        except CleverError as err:
            raise HomeAssistantError(f"Clever: {err}") from err
        await self.coordinator.async_request_refresh()
