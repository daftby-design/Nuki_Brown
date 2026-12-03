"""Config flow for Nuki Brown."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from .api import NukiWebApi, NukiWebAuthError, NukiWebError
from .const import (
    CONF_AIRBNB_URL, CONF_AUTO_DELETE, CONF_AUTO_DELETE_DAYS, CONF_BOOKING_URL, CONF_CHECK_IN, CONF_CHECK_OUT,
    CONF_HOURS_AHEAD, CONF_LOCK_ID, CONF_MAX_NIGHTS, CONF_NOTIFY, DEFAULT_AUTO_DELETE, DEFAULT_AUTO_DELETE_DAYS,
    DEFAULT_CHECK_IN, DEFAULT_CHECK_OUT, DEFAULT_HOURS_AHEAD, DEFAULT_MAX_NIGHTS, DOMAIN,
)

TOKEN_SCHEMA = vol.Schema({vol.Required(CONF_API_TOKEN): selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))})
URL = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.URL))


def _calendar_fields(values: Mapping[str, Any]) -> dict:
    return {
        vol.Optional(CONF_BOOKING_URL, description={"suggested_value": values.get(CONF_BOOKING_URL, "")}): URL,
        vol.Optional(CONF_AIRBNB_URL, description={"suggested_value": values.get(CONF_AIRBNB_URL, "")}): URL,
        vol.Required(CONF_CHECK_IN, default=values.get(CONF_CHECK_IN, DEFAULT_CHECK_IN)): selector.TimeSelector(),
        vol.Required(CONF_CHECK_OUT, default=values.get(CONF_CHECK_OUT, DEFAULT_CHECK_OUT)): selector.TimeSelector(),
    }


def _url_errors(values: Mapping[str, Any]) -> dict[str, str]:
    errors = {}
    for key in (CONF_BOOKING_URL, CONF_AIRBNB_URL):
        url = (values.get(key) or "").strip()
        if url and not url.lower().startswith(("https://", "http://")):
            errors[key] = "invalid_url"
    return errors


async def _locks(hass, token: str) -> list[dict]:
    return await NukiWebApi(async_get_clientsession(hass), token).smartlocks()


class NukiBrownConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Nuki lock: API token, then which lock, then the booking calendars."""

    VERSION = 1

    def __init__(self) -> None:
        self._token = ""
        self._locks: dict[str, str] = {}
        self._lock_id: int | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._token = user_input[CONF_API_TOKEN].strip()
            try:
                locks = await _locks(self.hass, self._token)
            except NukiWebAuthError:
                errors["base"] = "invalid_auth"
            except NukiWebError:
                errors["base"] = "cannot_connect"
            else:
                self._locks = {str(lk["smartlockId"]): lk.get("name") or str(lk["smartlockId"])
                               for lk in locks if "smartlockId" in lk}
                if not self._locks:
                    errors["base"] = "no_locks"
                elif len(self._locks) == 1:
                    return await self.async_step_lock({CONF_LOCK_ID: next(iter(self._locks))})
                else:
                    return await self.async_step_lock()
        return self.async_show_form(step_id="user", data_schema=TOKEN_SCHEMA, errors=errors)

    async def async_step_lock(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._lock_id = int(user_input[CONF_LOCK_ID])
            await self.async_set_unique_id(str(self._lock_id))
            self._abort_if_unique_id_configured()
            return await self.async_step_bookings()
        options = [selector.SelectOptionDict(value=k, label=f"{v} ({k})") for k, v in self._locks.items()]
        return self.async_show_form(step_id="lock", data_schema=vol.Schema({
            vol.Required(CONF_LOCK_ID): selector.SelectSelector(selector.SelectSelectorConfig(options=options)),
        }))

    async def async_step_bookings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _url_errors(user_input)
            if not errors:
                return self.async_create_entry(
                    title=self._locks.get(str(self._lock_id), "Nuki lock"),
                    data={CONF_API_TOKEN: self._token, CONF_LOCK_ID: self._lock_id},
                    options={
                        CONF_BOOKING_URL: (user_input.get(CONF_BOOKING_URL) or "").strip(),
                        CONF_AIRBNB_URL: (user_input.get(CONF_AIRBNB_URL) or "").strip(),
                        CONF_CHECK_IN: user_input[CONF_CHECK_IN],
                        CONF_CHECK_OUT: user_input[CONF_CHECK_OUT],
                        CONF_HOURS_AHEAD: DEFAULT_HOURS_AHEAD,
                        CONF_MAX_NIGHTS: DEFAULT_MAX_NIGHTS,
                        CONF_AUTO_DELETE: DEFAULT_AUTO_DELETE,
                        CONF_AUTO_DELETE_DAYS: DEFAULT_AUTO_DELETE_DAYS,
                        CONF_NOTIFY: "",
                    },
                )
        return self.async_show_form(step_id="bookings", data_schema=vol.Schema(_calendar_fields(user_input or {})),
                                    errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            try:
                locks = await _locks(self.hass, token)
            except NukiWebAuthError:
                errors["base"] = "invalid_auth"
            except NukiWebError:
                errors["base"] = "cannot_connect"
            else:
                if not any(str(lk.get("smartlockId")) == str(entry.data[CONF_LOCK_ID]) for lk in locks):
                    errors["base"] = "wrong_account"
                else:
                    return self.async_update_reload_and_abort(entry, data_updates={CONF_API_TOKEN: token})
        return self.async_show_form(step_id="reauth_confirm", data_schema=TOKEN_SCHEMA, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NukiBrownOptionsFlow()


class NukiBrownOptionsFlow(OptionsFlow):
    """Calendars, times and clean-up settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        values = dict(self.config_entry.options)
        if user_input is not None:
            errors = _url_errors(user_input)
            notify = (user_input.get(CONF_NOTIFY) or "").strip()
            if notify and not self.hass.services.has_service("notify", notify.removeprefix("notify.")):
                errors[CONF_NOTIFY] = "unknown_notify"
            if not errors:
                for key in (CONF_BOOKING_URL, CONF_AIRBNB_URL, CONF_NOTIFY):
                    user_input[key] = (user_input.get(key) or "").strip()
                return self.async_create_entry(data=user_input)
            values.update(user_input)
        schema = vol.Schema({
            **_calendar_fields(values),
            vol.Required(CONF_HOURS_AHEAD, default=values.get(CONF_HOURS_AHEAD, DEFAULT_HOURS_AHEAD)):
                selector.NumberSelector(selector.NumberSelectorConfig(min=1, max=168, step=1, unit_of_measurement="h",
                                                                      mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_MAX_NIGHTS, default=values.get(CONF_MAX_NIGHTS, DEFAULT_MAX_NIGHTS)):
                selector.NumberSelector(selector.NumberSelectorConfig(min=1, max=365, step=1,
                                                                      mode=selector.NumberSelectorMode.BOX)),
            vol.Required(CONF_AUTO_DELETE, default=values.get(CONF_AUTO_DELETE, DEFAULT_AUTO_DELETE)):
                selector.BooleanSelector(),
            vol.Required(CONF_AUTO_DELETE_DAYS, default=values.get(CONF_AUTO_DELETE_DAYS, DEFAULT_AUTO_DELETE_DAYS)):
                selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=30, step=1, unit_of_measurement="d",
                                                                      mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_NOTIFY, description={"suggested_value": values.get(CONF_NOTIFY, "")}):
                selector.TextSelector(),
        })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
