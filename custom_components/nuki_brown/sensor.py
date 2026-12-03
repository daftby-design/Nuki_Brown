"""Sensors: battery, door, guest codes and last activity."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import bookings
from .const import (
    CODE_PREFIX, CONF_CHECK_IN, CONF_CHECK_OUT, DEFAULT_CHECK_IN, DEFAULT_CHECK_OUT, DOOR_SENSOR_ABSENT, DOOR_STATES,
    LOG_ACTIONS, LOG_TRIGGERS,
)
from .coordinator import NukiBrownConfigEntry, NukiBrownCoordinator, NukiBrownData
from .entity import NukiBrownEntity

PARALLEL_UPDATES = 0


def _codes(data: NukiBrownData, coordinator: NukiBrownCoordinator) -> list[dict[str, Any]]:
    """Keypad codes for display, including ones just created that Nuki hasn't listed yet."""
    now = dt_util.utcnow()
    out, names = [], set()
    for auth in data.codes:
        name = auth.get("name") or ""
        names.add(name)
        out.append({"name": name, "label": bookings.friendly_name(name, CODE_PREFIX),
                    "code": str(auth["code"]) if auth.get("code") else None,
                    "start": auth.get("allowedFromDate"), "end": auth.get("allowedUntilDate"),
                    "status": bookings.code_status(auth, now)})
    for name, rec in coordinator.records.items():
        if name not in names and datetime.fromisoformat(rec["until"]) > now:
            out.append({"name": name, "label": bookings.friendly_name(name, CODE_PREFIX), "code": rec["code"],
                        "start": rec["from"], "end": rec["until"], "status": "sending"})
    return sorted(out, key=lambda c: c["start"] or "")


def _next_arrival(data: NukiBrownData, coordinator: NukiBrownCoordinator) -> dict[str, Any] | None:
    upcoming = [c for c in _codes(data, coordinator) if c["status"] in ("upcoming", "sending") and c["end"]]
    return upcoming[0] if upcoming else None


def _last_event(data: NukiBrownData) -> dict[str, Any] | None:
    return data.activity[0] if data.activity else None


@dataclass(frozen=True, kw_only=True)
class NukiBrownSensorDescription(SensorEntityDescription):
    value: Callable[[NukiBrownData, NukiBrownCoordinator], Any]
    attrs: Callable[[NukiBrownData, NukiBrownCoordinator], dict[str, Any]] | None = None
    exists: Callable[[NukiBrownData], bool] = lambda data: True


def _event(e: dict[str, Any]) -> dict[str, Any]:
    how = "keypad" if e.get("source") == 1 else "fingerprint" if e.get("source") == 2 else LOG_TRIGGERS.get(e.get("trigger"))
    return {"date": e.get("date"),
            "event": LOG_ACTIONS.get(e.get("action"), f"action_{e.get('action')}"),
            "by": bookings.friendly_name(e.get("name") or "", CODE_PREFIX) or None,
            "how": how, "succeeded": e.get("state", 0) == 0,
            "wrong_code": e.get("state") == 224}


def _activity_attrs(data: NukiBrownData, _c) -> dict[str, Any]:
    e = _last_event(data)
    if not e:
        return {"recent": []}
    latest = _event(e)
    latest.pop("date")
    return {**latest, "recent": [_event(x) for x in data.activity[:20]]}


def _codes_attrs(data: NukiBrownData, c: NukiBrownCoordinator) -> dict[str, Any]:
    """The codes, plus what the dashboard card needs to create and delete them."""
    return {"codes": _codes(data, c), "config_entry_id": c.config_entry.entry_id,
            "check_in": c.opt(CONF_CHECK_IN, DEFAULT_CHECK_IN), "check_out": c.opt(CONF_CHECK_OUT, DEFAULT_CHECK_OUT),
            "code_prefix": CODE_PREFIX}


SENSORS: tuple[NukiBrownSensorDescription, ...] = (
    NukiBrownSensorDescription(
        key="battery", device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda d, _c: (d.lock.get("state") or {}).get("batteryCharge"),
        exists=lambda d: "batteryCharge" in (d.lock.get("state") or {}),
    ),
    NukiBrownSensorDescription(
        key="door", translation_key="door", device_class=SensorDeviceClass.ENUM,
        options=sorted(set(DOOR_STATES.values())),
        value=lambda d, _c: DOOR_STATES.get((d.lock.get("state") or {}).get("doorState"), "unknown"),
        exists=lambda d: (d.lock.get("state") or {}).get("doorState", 0) not in DOOR_SENSOR_ABSENT,
    ),
    NukiBrownSensorDescription(
        key="active_codes", translation_key="active_codes", state_class=SensorStateClass.MEASUREMENT,
        value=lambda d, c: sum(1 for x in _codes(d, c) if x["status"] == "active"),
        attrs=_codes_attrs,
    ),
    NukiBrownSensorDescription(
        key="next_arrival", translation_key="next_arrival", device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda d, c: (n := _next_arrival(d, c)) and dt_util.parse_datetime(n["start"]),
        attrs=lambda d, c: ({"guest": n["label"], "code": n["code"], "until": n["end"]}
                            if (n := _next_arrival(d, c)) else {}),
    ),
    NukiBrownSensorDescription(
        key="last_activity", translation_key="last_activity", device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda d, _c: (e := _last_event(d)) and dt_util.parse_datetime(e.get("date") or ""),
        attrs=_activity_attrs,
    ),
    NukiBrownSensorDescription(
        key="last_booking_check", translation_key="last_booking_check", device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda d, _c: d.last_booking_run,
        attrs=lambda d, _c: {"problem": d.booking_problem} if d.booking_problem else {},
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: NukiBrownConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(NukiBrownSensor(coordinator, desc) for desc in SENSORS if desc.exists(coordinator.data))


class NukiBrownSensor(NukiBrownEntity, SensorEntity):
    entity_description: NukiBrownSensorDescription
    # Door codes stay out of the recorder database, so they don't end up in history.
    _unrecorded_attributes = frozenset({"codes", "code", "recent", "config_entry_id", "check_in", "check_out",
                                        "code_prefix"})

    def __init__(self, coordinator: NukiBrownCoordinator, description: NukiBrownSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator.data, self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs is None:
            return None
        return self.entity_description.attrs(self.coordinator.data, self.coordinator)
