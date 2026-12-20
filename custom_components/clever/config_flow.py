"""Config flow for the (unofficial) Clever integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .api import CleverAuthError, CleverClient, CleverError
from .const import (
    CONF_BOX_ID,
    CONF_CONNECTOR_ID,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_UID,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class CleverConfigFlow(ConfigFlow, domain=DOMAIN):
    """Log in with the same email + password as the Clever app."""

    VERSION = 2

    async def _try_login(self, email: str, password: str) -> tuple[dict | None, str | None]:
        async with aiohttp.ClientSession() as session:
            client = CleverClient(session, email, password)
            try:
                await client.login()
                installs = await client.get_installations()
            except CleverAuthError as err:
                _LOGGER.warning("Clever login rejected: %s", err)
                return None, "invalid_auth"
            except CleverError as err:
                _LOGGER.warning("Clever login failed: %s", err)
                return None, "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Clever login")
                return None, "unknown"
        if not installs:
            return None, "no_charger"
        inst = installs[0]
        return {
            CONF_EMAIL: email,
            CONF_PASSWORD: password,
            CONF_REFRESH_TOKEN: client.refresh_token,
            CONF_UID: client.uid,
            CONF_BOX_ID: str(inst.get("chargeBoxId")),
            CONF_CONNECTOR_ID: int(inst.get("connectorId") or 1),
        }, None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip().lower()
            await self.async_set_unique_id(email)
            self._abort_if_unique_id_configured()
            data, error = await self._try_login(email, user_input[CONF_PASSWORD])
            if data:
                return self.async_create_entry(title=f"Clever ({email})", data=data)
            if error == "no_charger":
                return self.async_abort(reason="no_charger")
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_EMAIL): str, vol.Required(CONF_PASSWORD): str}),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data, error = await self._try_login(entry.data[CONF_EMAIL], user_input[CONF_PASSWORD])
            if data:
                return self.async_update_reload_and_abort(entry, data_updates=data)
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"email": entry.data[CONF_EMAIL]},
            errors=errors,
        )
