"""Async client for Clever's (unofficial) mobile-app backend (app 26.46.0, API v6).

How the Android app talks to Clever:
 * Login: Firebase Authentication with email + password (project clever-app-prod).
 * Clever REST API (https://mobileapp-backend.clever.dk/api/v6/) with
   `Authorization: Bearer <Firebase ID token>` plus a fixed `x-api-key` and app headers.
   Responses are wrapped as {"status": bool, "statusMessage": str, "data": ...}.
 * The live charging session is a Firestore document in database "user-database":
   v1-user-data/{uid}/active-transactions-v2/{id} (older: active-transactions).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import aiohttp

from .const import (
    API_KEY_HEADER,
    APP_VERSION,
    BASE_URL,
    FIREBASE_API_KEY,
    FIREBASE_PROJECT,
    ANDROID_CERT_SHA1,
    ANDROID_PACKAGE,
    FIRESTORE_DB,
)

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=20)

IDT_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
REFRESH_URL = "https://securetoken.googleapis.com/v1/token"
FIRESTORE_URL = (
    f"https://firestore.googleapis.com/v1/projects/{FIREBASE_PROJECT}/databases/{FIRESTORE_DB}/documents"
)


class CleverError(Exception):
    """Generic Clever error."""


class CleverAuthError(CleverError):
    """Credentials or token rejected."""


class CleverClient:
    """Async client for the Clever app backend."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str | None = None,
        refresh_token: str | None = None,
        uid: str | None = None,
    ) -> None:
        self._session = session
        self.email = email
        self._password = password
        self.refresh_token = refresh_token
        self.uid = uid
        self._id_token: str | None = None
        self._expires = 0.0
        self._lock = asyncio.Lock()
        self._claim_tried = False

    # ------------------------------------------------------------ firebase
    async def login(self) -> None:
        """Sign in with email + password (Firebase)."""
        if not self._password:
            raise CleverAuthError("No password stored")
        data = await self._firebase_post(
            f"{IDT_URL}?key={FIREBASE_API_KEY}",
            json_body={"email": self.email, "password": self._password, "returnSecureToken": True},
        )
        self._set_tokens(data["idToken"], data["refreshToken"], data.get("expiresIn"), data.get("localId"))

    async def _refresh(self) -> None:
        if not self.refresh_token:
            await self.login()
            return
        try:
            data = await self._firebase_post(
                f"{REFRESH_URL}?key={FIREBASE_API_KEY}",
                form={"grant_type": "refresh_token", "refresh_token": self.refresh_token},
            )
        except CleverAuthError:
            await self.login()
            return
        self._set_tokens(data["id_token"], data["refresh_token"], data.get("expires_in"), data.get("user_id"))

    def _set_tokens(self, id_token: str, refresh: str, expires_in: Any, uid: str | None) -> None:
        self._id_token = id_token
        self.refresh_token = refresh
        try:
            self._expires = time.time() + int(expires_in) - 120
        except (TypeError, ValueError):
            self._expires = time.time() + 3000
        if uid:
            self.uid = uid

    async def _firebase_post(self, url: str, json_body: dict | None = None, form: dict | None = None) -> dict:
        headers = {
            "X-Client-Version": "Android/Fallback/X23000000/FirebaseCore-Android",
            # Prove the request comes from the Clever app, so Google accepts the
            # Android-restricted Firebase API key (otherwise: 403 PERMISSION_DENIED).
            "X-Android-Package": ANDROID_PACKAGE,
            "X-Android-Cert": ANDROID_CERT_SHA1,
        }
        try:
            async with self._session.post(url, json=json_body, data=form, headers=headers, timeout=TIMEOUT) as resp:
                text = await resp.text()
                status = resp.status
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise CleverError(f"Cannot reach Firebase: {err}") from err
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        if status >= 400:
            msg = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
            _LOGGER.warning("Clever/Firebase login failed (%s): %s", status, msg or text[:200])
            if msg and any(m in msg for m in ("INVALID", "EMAIL_NOT_FOUND", "PASSWORD", "TOKEN", "USER_DISABLED", "CREDENTIAL")):
                raise CleverAuthError(msg)
            raise CleverError(msg or f"Firebase error {status}")
        return data

    async def _token(self) -> str:
        async with self._lock:
            if not self._id_token or time.time() >= self._expires:
                await self._refresh()
            return self._id_token  # type: ignore[return-value]

    # ----------------------------------------------------------- clever api
    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "x-api-key": API_KEY_HEADER,
            "App-Version": APP_VERSION,
            "App-Platform": "Android",
            "App-OS": "14",
            "App-Device": "Home Assistant",
            "Accept-Language": "da",
            "User-Agent": f"dk.clever.core.network/{APP_VERSION}",
            "Authorization": f"Bearer {token}",
        }

    async def _api(self, method: str, path: str, *, params: dict | None = None, body: Any = None, _retry: bool = True) -> Any:
        token = await self._token()
        try:
            async with self._session.request(
                method, BASE_URL + path, params=params, json=body, headers=self._headers(token), timeout=TIMEOUT
            ) as resp:
                text = await resp.text()
                status = resp.status
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise CleverError(f"Cannot reach Clever: {err}") from err
        if status in (401, 403) and _retry:
            _LOGGER.debug("Clever %s %s -> %s, refreshing token: %s", method, path, status, text[:200])
            async with self._lock:
                self._expires = 0
            if not self._claim_tried:
                # The app calls auth/add-claim to attach the customer to the Firebase user.
                self._claim_tried = True
                try:
                    await self._api("POST", "auth/add-claim", _retry=False)
                except CleverError as err:
                    _LOGGER.debug("add-claim failed: %s", err)
                async with self._lock:
                    self._expires = 0
            return await self._api(method, path, params=params, body=body, _retry=False)
        if status in (401, 403):
            _LOGGER.warning("Clever %s %s rejected (%s): %s", method, path, status, text[:300])
            raise CleverAuthError(f"{path} rejected ({status})")
        if status >= 400:
            _LOGGER.warning("Clever %s %s failed (%s): %s", method, path, status, text[:300])
            raise CleverError(f"{path} failed ({status})")
        try:
            data = json.loads(text) if text else None
        except ValueError:
            return text
        if isinstance(data, dict) and "status" in data and "data" in data:
            if data.get("status") is False:
                _LOGGER.warning("Clever %s %s: %s", method, path, data.get("statusMessage"))
                raise CleverError(str(data.get("statusMessage") or "error"))
            return data.get("data")
        return data

    # ------------------------------------------------------------ endpoints
    async def get_installations(self) -> list[dict]:
        data = await self._api("GET", "installations")
        return data if isinstance(data, list) else []

    async def get_history(self) -> list[dict]:
        data = await self._api("GET", "consumption/history")
        if isinstance(data, dict):
            return list(data.get("consumptionRecords") or [])
        return []

    async def get_energitillaeg(self) -> dict:
        data = await self._api("GET", "energysurcharge/estimated")
        return data if isinstance(data, dict) else {}

    async def get_charging_profiles(self) -> list[dict]:
        data = await self._api("GET", "chargingprofiles")
        return data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])

    def _sc(self, box: str, conn: int, action: str) -> str:
        return f"smartcharging/chargePoints/{box}/connectors/{conn}/{action}"

    async def boost(self, box: str, conn: int) -> None:
        await self._api("POST", self._sc(box, conn, "boost"))

    async def timed_boost(self, box: str, conn: int, minutes: int) -> None:
        await self._api("POST", self._sc(box, conn, "timebox-boost"), params={"durationInMinutes": minutes})

    async def unboost(self, box: str, conn: int) -> None:
        await self._api("POST", self._sc(box, conn, "unboost"))

    async def set_profile_preheat(self, profile_id: str, enable: bool) -> None:
        await self._api("PUT", f"chargingprofiles/{profile_id}/preheat", body={"enable": enable})

    async def set_profile_enabled(self, profile_id: str, enable: bool) -> None:
        await self._api("PUT", f"chargingprofiles/{profile_id}/enable", body={"enable": enable})

    async def set_profile_power_required(self, profile_id: str, kwh: int) -> None:
        """Set how many kWh the car should charge each session (0 = charge fully)."""
        await self._api(
            "PUT",
            f"chargingprofiles/{profile_id}/power-required",
            body={"powerRequired": int(kwh)},
        )

    async def set_profile_departure_time(self, profile_id: str, hhmm: str) -> None:
        """Set the 'ready by' departure time (local time of day, format HH:MM)."""
        await self._api(
            "PUT",
            f"chargingprofiles/{profile_id}/departure-time",
            body={"departureTime": hhmm},
        )

    # ------------------------------------------------------------ firestore
    async def get_active_transactions(self) -> list[dict]:
        """Read the live charging session(s) from Firestore.

        Reads both `active-transactions-v2` and `active-transactions` and returns all
        documents; the coordinator picks the newest one. (Before, a stale document in
        -v2 could hide the live session in the other collection.)
        """
        token = await self._token()
        if not self.uid:
            return []
        items: list[dict] = []
        refused = 0
        for coll in ("active-transactions-v2", "active-transactions"):
            url = f"{FIRESTORE_URL}/v1-user-data/{self.uid}/{coll}"
            try:
                async with self._session.get(
                    url, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT
                ) as resp:
                    text = await resp.text()
                    status = resp.status
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise CleverError(f"Cannot reach Firestore: {err}") from err
            if status == 200:
                docs = (json.loads(text) if text else {}).get("documents") or []
                items.extend(decode_fields(d.get("fields") or {}) for d in docs)
                continue
            if status in (401, 403):
                refused += 1
                _LOGGER.debug("Firestore %s refused (%s): %s", coll, status, text[:200])
                continue
            _LOGGER.debug("Firestore %s -> %s", coll, status)
        if refused == 2:
            raise CleverError("Firestore access refused")
        return items


# ---------------------------------------------------------------- helpers
def _decode_value(v: dict) -> Any:
    if "nullValue" in v:
        return None
    for k in ("stringValue", "booleanValue", "timestampValue", "referenceValue", "bytesValue"):
        if k in v:
            return v[k]
    if "integerValue" in v:
        return int(v["integerValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "mapValue" in v:
        return decode_fields(v["mapValue"].get("fields") or {})
    if "arrayValue" in v:
        return [_decode_value(x) for x in v["arrayValue"].get("values") or []]
    if "geoPointValue" in v:
        return v["geoPointValue"]
    return None


def decode_fields(fields: dict) -> dict:
    return {k: _decode_value(v) for k, v in fields.items()}


def to_dt(value: Any) -> datetime | None:
    """Epoch (s/ms/µs) or ISO string -> aware datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        v = float(value)
        if v > 1e14:
            v /= 1_000_000
        elif v > 1e11:
            v /= 1_000
        return datetime.fromtimestamp(v, tz=timezone.utc)
    from homeassistant.util import dt as dt_util

    dt = dt_util.parse_datetime(str(value))
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def dig(d: Any, *keys: str) -> Any:
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d
