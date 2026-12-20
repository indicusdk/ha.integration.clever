"""Sensors for Clever."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CleverConfigEntry
from .api import dig, to_dt
from .coordinator import CleverData
from .entity import CleverEntity


def status_of(d: CleverData) -> str | None:
    s = d.session
    if not d.live_ok:
        return None
    if not s:
        return "Ikke tilsluttet"
    if s.get("chargingEnd"):
        return "Afsluttet"
    if s.get("isStopRequested"):
        return "Stopper"
    postponed = to_dt(dig(s, "chargingPlan", "postponedUntil"))
    if postponed and postponed > dt_util.utcnow():
        return "Venter (smart opladning)"
    if s.get("cpmsChargingStatus") == "Charging" or dig(
        s, "vehicleStateOfCharge", "vehicleChargeState", "isCharging"
    ) is True:
        return "Lader"
    return "Tilsluttet"


def current_segment(segments: list | None) -> dict:
    """The plan segment that is active now (segments span past, now and future)."""
    if not segments:
        return {}
    now = dt_util.utcnow()
    cur = segments[0] if isinstance(segments[0], dict) else {}
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        st = to_dt(seg.get("start"))
        if st is not None and st <= now:
            cur = seg
        else:
            break
    return cur


def _status_message(d: CleverData) -> str | None:
    """The status line the Clever app shows (e.g. 'Charging', 'Waiting for cheap power')."""
    if not d.live_ok or not d.session:
        return None
    seg = current_segment(dig(d.session, "chargingPlan", "appChargeSegments"))
    title = seg.get("appSegmentTitle") or {}
    if isinstance(title, dict):
        return title.get("da") or title.get("en") or next(iter(title.values()), None)
    return str(title) if title else None


def _expected_finish(d: CleverData):
    s = d.session or {}
    if s.get("chargingEnd"):
        return None
    return to_dt(dig(s, "chargingPlan", "earliestFinishedAt"))


def _session_kwh(d: CleverData) -> float | None:
    if not d.live_ok:
        return None
    s = d.session or {}
    wh = s.get("consumedWh")
    if wh is None:
        kwh = dig(s, "consumption", "totalKwh")
        return round(float(kwh), 2) if kwh is not None else 0.0
    return round(float(wh) / 1000, 2)


def _soc(d: CleverData) -> float | None:
    v = dig(d.session, "vehicleStateOfCharge", "vehicleChargeState", "batteryLevel")
    if isinstance(v, (int, float)):
        return round(v * 100 if v <= 1 else v, 0)
    return None


def _tillaeg(d: CleverData) -> float | None:
    v = (d.energitillaeg or {}).get("energySurchargePriceDkk")
    try:
        return round(float(v), 4) if v is not None else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, kw_only=True)
class CleverSensorDescription(SensorEntityDescription):
    value_fn: Callable[[CleverData], Any]
    attr_fn: Callable[[CleverData], dict[str, Any] | None] | None = None


SENSORS: tuple[CleverSensorDescription, ...] = (
    CleverSensorDescription(
        key="status",
        translation_key="status",
        icon="mdi:ev-station",
        value_fn=status_of,
        attr_fn=lambda d: {
            "stop_reason": (d.session or {}).get("stopReason"),
            "error": (d.session or {}).get("errorType"),
            "cpms_status": (d.session or {}).get("cpmsChargingStatus"),
        }
        if d.session
        else None,
    ),
    CleverSensorDescription(
        key="status_message",
        translation_key="status_message",
        icon="mdi:message-text-outline",
        value_fn=_status_message,
    ),
    CleverSensorDescription(
        key="session_energy",
        translation_key="session_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=_session_kwh,
    ),
    CleverSensorDescription(
        key="soc",
        translation_key="soc",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=_soc,
    ),
    CleverSensorDescription(
        key="session_started",
        translation_key="session_started",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: to_dt((d.session or {}).get("chargingStart")),
    ),
    CleverSensorDescription(
        key="postponed_until",
        translation_key="postponed_until",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-start",
        value_fn=lambda d: to_dt(dig(d.session, "chargingPlan", "postponedUntil")),
    ),
    CleverSensorDescription(
        key="expected_finish",
        translation_key="expected_finish",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:flag-checkered",
        value_fn=_expected_finish,
    ),
    CleverSensorDescription(
        key="kwh_month_home",
        translation_key="kwh_month_home",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda d: d.kwh_month_home,
    ),
    CleverSensorDescription(
        key="kwh_month_total",
        translation_key="kwh_month_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda d: d.kwh_month_total,
    ),
    CleverSensorDescription(
        key="kwh_year_home",
        translation_key="kwh_year_home",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=0,
        value_fn=lambda d: d.kwh_year_home,
    ),
    CleverSensorDescription(
        key="last_charge",
        translation_key="last_charge",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.last_charge,
    ),
    CleverSensorDescription(
        key="last_charge_kwh",
        translation_key="last_charge_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda d: d.last_charge_kwh,
    ),
    CleverSensorDescription(
        key="energitillaeg",
        translation_key="energitillaeg",
        icon="mdi:cash",
        native_unit_of_measurement="DKK/kWh",
        suggested_display_precision=2,
        value_fn=_tillaeg,
        attr_fn=lambda d: {
            "gennemsnitspris_dkk": (d.energitillaeg or {}).get("averagePriceDkk"),
            "graensepris_dkk": (d.energitillaeg or {}).get("cutOffPriceDkk"),
            "periode_start": (d.energitillaeg or {}).get("startDate"),
            "periode_slut": (d.energitillaeg or {}).get("endDate"),
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: CleverConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(CleverSensor(coordinator, d) for d in SENSORS)


class CleverSensor(CleverEntity, SensorEntity):
    entity_description: CleverSensorDescription

    def __init__(self, coordinator, description: CleverSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attr_fn
        return fn(self.coordinator.data) if fn else None
