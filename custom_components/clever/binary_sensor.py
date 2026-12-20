"""Binary sensors for Clever."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CleverConfigEntry
from .api import dig
from .entity import CleverEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CleverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([ConnectedSensor(c), ChargingSensor(c), BoostSensor(c), SmartChargingSensor(c)])


class ConnectedSensor(CleverEntity, BinarySensorEntity):
    _attr_translation_key = "connected"
    _attr_device_class = BinarySensorDeviceClass.PLUG

    def __init__(self, c) -> None:
        super().__init__(c, "connected")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.live_ok

    @property
    def is_on(self) -> bool:
        s = self.coordinator.data.session
        return bool(s) and not s.get("chargingEnd")


class ChargingSensor(CleverEntity, BinarySensorEntity):
    """On while the box is actually delivering power (live, from Firestore)."""

    _attr_translation_key = "charging"
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING

    def __init__(self, c) -> None:
        super().__init__(c, "charging")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.live_ok

    @property
    def is_on(self) -> bool:
        s = self.coordinator.data.session or {}
        return not s.get("chargingEnd") and s.get("cpmsChargingStatus") == "Charging"


def _current_plan_segment(s: dict) -> dict:
    from .sensor import current_segment

    return current_segment(dig(s, "chargingPlan", "segments"))


class BoostSensor(CleverEntity, BinarySensorEntity):
    _attr_translation_key = "boosted"
    _attr_icon = "mdi:lightning-bolt"

    def __init__(self, c) -> None:
        super().__init__(c, "boosted")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.live_ok

    @property
    def is_on(self) -> bool:
        s = self.coordinator.data.session or {}
        if s.get("chargingEnd"):
            return False
        reason = (_current_plan_segment(s).get("reason") or {})
        return bool(
            reason.get("strategy") == "Boost"
            or dig(s, "chargingPlan", "boostStatus", "isBoosted")
            or dig(s, "boostStatus", "isBoosted")
            or dig(s, "smartChargingFlow", "boostStatus", "isBoosted")
        )


class SmartChargingSensor(CleverEntity, BinarySensorEntity):
    _attr_translation_key = "smart_charging"
    _attr_icon = "mdi:leaf"

    def __init__(self, c) -> None:
        super().__init__(c, "smart_charging")

    @property
    def is_on(self) -> bool | None:
        v = self.coordinator.data.installation.get("smartChargingIsEnabled")
        return None if v is None else bool(v)
