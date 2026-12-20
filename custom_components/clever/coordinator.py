"""Coordinator for the Clever integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import CleverAuthError, CleverClient, CleverError, dig, to_dt
from .const import (
    CONF_BOX_ID,
    CONF_CONNECTOR_ID,
    CONF_REFRESH_TOKEN,
    CONF_UID,
    DOMAIN,
    SCAN_INTERVAL,
    SLOW_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class CleverData:
    session: dict[str, Any] | None = None  # active transaction (Firestore) for our box
    live_ok: bool = True  # False if Firestore could not be read
    installation: dict[str, Any] = field(default_factory=dict)
    profile: dict[str, Any] = field(default_factory=dict)  # home charging profile
    energitillaeg: dict[str, Any] = field(default_factory=dict)
    kwh_month_home: float | None = None
    kwh_month_total: float | None = None
    kwh_year_home: float | None = None
    last_charge: datetime | None = None
    last_charge_kwh: float | None = None


class CleverCoordinator(DataUpdateCoordinator[CleverData]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: CleverClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self.box: str = entry.data[CONF_BOX_ID]
        self.conn: int = entry.data[CONF_CONNECTOR_ID]
        self._slow_at: datetime | None = None
        self._slow = CleverData()

    def force_slow_refresh(self) -> None:
        self._slow_at = None

    async def _async_update_data(self) -> CleverData:
        try:
            data = await self._update()
        except CleverAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CleverError as err:
            raise UpdateFailed(str(err)) from err
        entry = self.config_entry
        if entry is not None and (
            self.client.refresh_token != entry.data.get(CONF_REFRESH_TOKEN)
            or self.client.uid != entry.data.get(CONF_UID)
        ):
            self.hass.config_entries.async_update_entry(
                entry,
                data={**entry.data, CONF_REFRESH_TOKEN: self.client.refresh_token, CONF_UID: self.client.uid},
            )
        return data

    async def _update(self) -> CleverData:
        now = dt_util.now()
        if self._slow_at is None or now - self._slow_at >= SLOW_INTERVAL:
            await self._update_slow()
            self._slow_at = now
        session = None
        live_ok = True
        try:
            session = _newest_session(await self.client.get_active_transactions(), self.box)
        except CleverAuthError:
            raise
        except CleverError as err:
            _LOGGER.debug("live session unavailable: %s", err)
            live_ok = False
        return replace(self._slow, session=session, live_ok=live_ok)

    async def _update_slow(self) -> None:
        slow = CleverData()
        # installation
        try:
            for inst in await self.client.get_installations():
                if str(inst.get("chargeBoxId")) == str(self.box):
                    slow.installation = inst
                    break
        except CleverAuthError:
            raise
        except CleverError as err:
            _LOGGER.debug("installations failed: %s", err)
            slow.installation = self._slow.installation
        # home charging profile
        try:
            profiles = await self.client.get_charging_profiles()
            slow.profile = _pick_home_profile(profiles, self.box)
        except CleverAuthError:
            raise
        except CleverError as err:
            _LOGGER.debug("charging profiles failed: %s", err)
            slow.profile = self._slow.profile
        # energitillæg
        try:
            slow.energitillaeg = await self.client.get_energitillaeg()
        except CleverAuthError:
            raise
        except CleverError as err:
            _LOGGER.debug("energitillaeg failed: %s", err)
            slow.energitillaeg = self._slow.energitillaeg
        # history
        try:
            records = await self.client.get_history()
        except CleverAuthError:
            raise
        except CleverError as err:
            _LOGGER.debug("history failed: %s", err)
            records = None
        if records is None:
            for k in ("kwh_month_home", "kwh_month_total", "kwh_year_home", "last_charge", "last_charge_kwh"):
                setattr(slow, k, getattr(self._slow, k))
        else:
            month_start = dt_util.start_of_local_day().replace(day=1)
            year_start = month_start.replace(month=1)
            m_home = m_total = y_home = 0.0
            last: tuple[datetime, float] | None = None
            for r in records:
                start = to_dt(r.get("startTimeUtc"))
                stop = to_dt(r.get("stopTimeUtc")) or start
                try:
                    kwh = float(r.get("kWh") or 0)
                except (TypeError, ValueError):
                    kwh = 0.0
                if start is None:
                    continue
                home = str(r.get("chargePointId")) == str(self.box)
                if start >= month_start:
                    m_total += kwh
                    if home:
                        m_home += kwh
                if start >= year_start and home:
                    y_home += kwh
                if stop and (last is None or stop > last[0]):
                    last = (stop, kwh)
            slow.kwh_month_home = round(m_home, 2)
            slow.kwh_month_total = round(m_total, 2)
            slow.kwh_year_home = round(y_home, 2)
            if last:
                slow.last_charge, slow.last_charge_kwh = last[0], round(last[1], 2)
        self._slow = slow


def _pick_home_profile(profiles: list[dict], box: str) -> dict:
    """The home profile: type 'home', or one whose filters mention our charge box."""
    for p in profiles:
        if str(box) in str(dig(p, "filters") or ""):
            return p
    for p in profiles:
        if "home" in str(p.get("type") or "").lower():
            return p
    return profiles[0] if profiles else {}


def _newest_session(transactions: list[dict], box: str) -> dict | None:
    """The current session: the one for our box with the newest start time.

    Several transactions can be stored at once (old, finished ones linger until they
    expire). A new session can't start while another is charging, so the newest one is
    the live one. Idea from ham-der-udvikleren/clever-home-assistant (MIT).
    """
    best: dict | None = None
    best_start = None
    for tx in transactions:
        if tx.get("chargePointId") and str(tx.get("chargePointId")) != str(box):
            continue
        start = to_dt(tx.get("chargingStart")) or to_dt(tx.get("timeStamp"))
        if start is None:
            if best is None:
                best = tx
            continue
        if best_start is None or start > best_start:
            best, best_start = tx, start
    return best
