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

from .alerts import ALERT_KINDS, DEFAULT_ALERT_ON
from .api import NukiWebApi, NukiWebAuthError, NukiWebError
from .const import (
    CONF_AIRBNB_URL, CONF_ALERT_COMBINE, CONF_ALERT_NOTIFY, CONF_ALERT_ON, CONF_ALERTS, CONF_AUTO_DELETE,
    CONF_AUTO_DELETE_DAYS, CONF_BOOKING_URL, CONF_CHECK_IN, CONF_CHECK_OUT, CONF_HOURS_AHEAD, CONF_LOCK_ID,
    CONF_MAX_NIGHTS, CONF_NOTIFY, CONF_QUIET, CONF_QUIET_ALWAYS, CONF_QUIET_END, CONF_QUIET_START,
    CONF_QUIET_SUMMARY, DEFAULT_AUTO_DELETE, DEFAULT_AUTO_DELETE_DAYS, DEFAULT_CHECK_IN, DEFAULT_CHECK_OUT,
    DEFAULT_HOURS_AHEAD, DEFAULT_MAX_NIGHTS, DEFAULT_QUIET_END, DEFAULT_QUIET_START, DOMAIN,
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


def _kinds_selector() -> selector.SelectSelector:
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=list(ALERT_KINDS), multiple=True, translation_key="alert_kind",
        mode=selector.SelectSelectorMode.LIST))


class NukiBrownOptionsFlow(OptionsFlow):
    """Two pages: guest door codes (calendars, times, clean-up) and door alerts."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["bookings", "alerts"])

    def _save(self, changes: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(data={**self.config_entry.options, **changes})

    def _notify_ok(self, value: str | None) -> bool:
        value = (value or "").strip()
        return not value or self.hass.services.has_service("notify", value.removeprefix("notify."))

    async def async_step_alerts(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        values = dict(self.config_entry.options)
        if user_input is not None:
            if not self._notify_ok(user_input.get(CONF_ALERT_NOTIFY)):
                errors[CONF_ALERT_NOTIFY] = "unknown_notify"
            if not errors:
                user_input[CONF_ALERT_NOTIFY] = (user_input.get(CONF_ALERT_NOTIFY) or "").strip()
                return self._save(user_input)
            values.update(user_input)
        schema = vol.Schema({
            vol.Required(CONF_ALERTS, default=values.get(CONF_ALERTS, False)): selector.BooleanSelector(),
            vol.Optional(CONF_ALERT_NOTIFY, description={"suggested_value": values.get(CONF_ALERT_NOTIFY, "")}):
                selector.TextSelector(),
            vol.Required(CONF_ALERT_ON, default=values.get(CONF_ALERT_ON, DEFAULT_ALERT_ON)): _kinds_selector(),
            vol.Required(CONF_ALERT_COMBINE, default=values.get(CONF_ALERT_COMBINE, True)): selector.BooleanSelector(),
            vol.Required(CONF_QUIET, default=values.get(CONF_QUIET, False)): selector.BooleanSelector(),
            vol.Required(CONF_QUIET_START, default=values.get(CONF_QUIET_START, DEFAULT_QUIET_START)):
                selector.TimeSelector(),
            vol.Required(CONF_QUIET_END, default=values.get(CONF_QUIET_END, DEFAULT_QUIET_END)): selector.TimeSelector(),
            vol.Required(CONF_QUIET_ALWAYS, default=values.get(CONF_QUIET_ALWAYS, ["wrong_code"])): _kinds_selector(),
            vol.Required(CONF_QUIET_SUMMARY, default=values.get(CONF_QUIET_SUMMARY, True)): selector.BooleanSelector(),
        })
        return self.async_show_form(step_id="alerts", data_schema=schema, errors=errors)

    async def async_step_bookings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        values = dict(self.config_entry.options)
        if user_input is not None:
            errors = _url_errors(user_input)
            if not self._notify_ok(user_input.get(CONF_NOTIFY)):
                errors[CONF_NOTIFY] = "unknown_notify"
            if not errors:
                for key in (CONF_BOOKING_URL, CONF_AIRBNB_URL, CONF_NOTIFY):
                    user_input[key] = (user_input.get(key) or "").strip()
                return self._save(user_input)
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
        return self.async_show_form(step_id="bookings", data_schema=schema, errors=errors)
