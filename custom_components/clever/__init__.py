"""The (unofficial) Clever integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import CleverClient
from .const import CONF_EMAIL, CONF_PASSWORD, CONF_REFRESH_TOKEN, CONF_UID
from .coordinator import CleverCoordinator

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SWITCH, Platform.NUMBER, Platform.TIME]

type CleverConfigEntry = ConfigEntry[CleverCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: CleverConfigEntry) -> bool:
    client = CleverClient(
        async_get_clientsession(hass),
        entry.data[CONF_EMAIL],
        entry.data.get(CONF_PASSWORD),
        entry.data.get(CONF_REFRESH_TOKEN),
        entry.data.get(CONF_UID),
    )
    coordinator = CleverCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CleverConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
