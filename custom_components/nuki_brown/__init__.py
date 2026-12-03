"""Nuki Brown: Booking.com and Airbnb guest door codes for Nuki keypads."""
from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_TOKEN, Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .api import NukiWebApi, NukiWebError
from .const import (
    ATTR_BOOKING, ATTR_CODE, ATTR_CONFIG_ENTRY_ID, ATTR_END, ATTR_NAME, ATTR_START, CARD_URL, DOMAIN, VERSION,
    SERVICE_CHECK_BOOKINGS, SERVICE_CREATE_CODE, SERVICE_DELETE_CODE, SERVICE_DELETE_EXPIRED,
)
from .coordinator import NukiBrownConfigEntry, NukiBrownCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.LOCK, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ENTRY_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string})
CREATE_SCHEMA = ENTRY_SCHEMA.extend({
    vol.Required(ATTR_NAME): vol.All(cv.string, vol.Length(min=1, max=20)),
    vol.Required(ATTR_START): cv.datetime,
    vol.Required(ATTR_END): cv.datetime,
    vol.Optional(ATTR_CODE): vol.All(cv.string, vol.Match(r"^[1-9]{6}$")),
    vol.Optional(ATTR_BOOKING, default=False): cv.boolean,
})
DELETE_SCHEMA = ENTRY_SCHEMA.extend({vol.Required(ATTR_NAME): cv.string})
EXPIRED_SCHEMA = ENTRY_SCHEMA.extend({vol.Optional("older_than_days", default=0): vol.All(vol.Coerce(float), vol.Range(min=0))})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration's actions and its dashboard card."""
    await _async_register_card(hass)

    def coordinator_for(call: ServiceCall) -> NukiBrownCoordinator:
        entry = hass.config_entries.async_get_entry(call.data[ATTR_CONFIG_ENTRY_ID])
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_found")
        if entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_not_loaded")
        return entry.runtime_data

    def local(value):
        return dt_util.as_local(value if value.tzinfo else value.replace(tzinfo=dt_util.get_default_time_zone()))

    async def create_code(call: ServiceCall) -> ServiceResponse:
        coordinator = coordinator_for(call)
        try:
            return await coordinator.async_create_code(
                call.data[ATTR_NAME], local(call.data[ATTR_START]), local(call.data[ATTR_END]),
                call.data.get(ATTR_CODE), call.data[ATTR_BOOKING])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except NukiWebError as err:
            raise HomeAssistantError(str(err)) from err

    async def delete_code(call: ServiceCall) -> ServiceResponse:
        try:
            found = await coordinator_for(call).async_delete_code(call.data[ATTR_NAME])
        except NukiWebError as err:
            raise HomeAssistantError(str(err)) from err
        return {"deleted": found}

    async def delete_expired(call: ServiceCall) -> ServiceResponse:
        try:
            count = await coordinator_for(call).async_delete_expired(call.data["older_than_days"])
        except NukiWebError as err:
            raise HomeAssistantError(str(err)) from err
        return {"deleted": count}

    async def check_bookings(call: ServiceCall) -> None:
        await coordinator_for(call).async_check_bookings_now()

    hass.services.async_register(DOMAIN, SERVICE_CREATE_CODE, create_code, schema=CREATE_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_DELETE_CODE, delete_code, schema=DELETE_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_DELETE_EXPIRED, delete_expired, schema=EXPIRED_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_CHECK_BOOKINGS, check_bookings, schema=ENTRY_SCHEMA)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the Nuki Brown card and load it on every dashboard, so no manual resource is needed."""
    if hass.http is None:       # e.g. while checking the configuration
        return
    path = Path(__file__).parent / "frontend" / "nuki-brown-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), True)])
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")


async def async_setup_entry(hass: HomeAssistant, entry: NukiBrownConfigEntry) -> bool:
    """Set up Nuki Brown from a config entry."""
    api = NukiWebApi(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])
    coordinator = NukiBrownCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    coordinator.async_start_alerts()
    entry.async_on_unload(coordinator.async_stop_alerts)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NukiBrownConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_options_updated(hass: HomeAssistant, entry: NukiBrownConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
