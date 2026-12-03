"""Diagnostics for Nuki Brown (download from the integration page). Secrets and codes are removed."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import HomeAssistant

from .const import CONF_AIRBNB_URL, CONF_BOOKING_URL
from .coordinator import NukiBrownConfigEntry

REDACT = {CONF_API_TOKEN, CONF_BOOKING_URL, CONF_AIRBNB_URL, "code", "accountUserId", "authId", "macAddress"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: NukiBrownConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "entry": async_redact_data({"data": dict(entry.data), "options": dict(entry.options)}, REDACT),
        "lock": async_redact_data(data.lock, REDACT),
        "codes": async_redact_data(data.codes, REDACT),
        "records": async_redact_data(coordinator.records, REDACT),
        "recent_activity": async_redact_data(data.activity[:10], REDACT),
        "last_booking_run": data.last_booking_run and data.last_booking_run.isoformat(),
        "booking_problem": data.booking_problem,
    }
