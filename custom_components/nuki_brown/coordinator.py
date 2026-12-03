"""Data coordinator for Nuki Brown: lock state, keypad codes, activity and booking runs."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import alerts, bookings
from .api import NukiWebApi, NukiWebAuthError, NukiWebError, fetch_calendar
from .const import (
    ALERT_COMBINE_WINDOW, ALERT_INTERVAL, ALERT_MAX_AGE, BOOKINGS_INTERVAL, CODE_PREFIX, CONF_AIRBNB_URL,
    CONF_ALERT_COMBINE, CONF_ALERT_NOTIFY, CONF_ALERT_ON, CONF_ALERTS, CONF_AUTO_DELETE, CONF_AUTO_DELETE_DAYS,
    CONF_BOOKING_URL, CONF_CHECK_IN, CONF_CHECK_OUT, CONF_HOURS_AHEAD, CONF_LOCK_ID, CONF_MAX_NIGHTS, CONF_NOTIFY,
    CONF_QUIET, CONF_QUIET_ALWAYS, CONF_QUIET_END, CONF_QUIET_START, CONF_QUIET_SUMMARY, DEFAULT_AUTO_DELETE,
    DEFAULT_AUTO_DELETE_DAYS, DEFAULT_CHECK_IN, DEFAULT_CHECK_OUT, DEFAULT_HOURS_AHEAD, DEFAULT_MAX_NIGHTS,
    DEFAULT_QUIET_END, DEFAULT_QUIET_START, DOMAIN, EVENT_CODE_CREATED, EVENT_CODE_REVOKED, EVENT_DOOR_ALERT,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1

type NukiBrownConfigEntry = ConfigEntry[NukiBrownCoordinator]


@dataclass
class NukiBrownData:
    """One snapshot of the lock."""

    lock: dict[str, Any]
    codes: list[dict[str, Any]]
    activity: list[dict[str, Any]] = field(default_factory=list)
    last_booking_run: datetime | None = None
    booking_problem: str | None = None


def _parse_time(value: str, default: str) -> time:
    try:
        return time.fromisoformat(value or default)
    except ValueError:
        return time.fromisoformat(default)


class NukiBrownCoordinator(DataUpdateCoordinator[NukiBrownData]):
    """Polls the Nuki Web API and runs the Booking.com code automation."""

    config_entry: NukiBrownConfigEntry

    def __init__(self, hass: HomeAssistant, entry: NukiBrownConfigEntry, api: NukiWebApi) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.api = api
        self.lock_id: int = entry.data[CONF_LOCK_ID]
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.records: dict[str, dict[str, Any]] = {}      # codes this integration created: name -> details
        self._run_lock = asyncio.Lock()
        self._next_booking_run: datetime | None = None
        self._last_booking_run: datetime | None = None
        self._booking_problem: str | None = None
        # door alerts
        self._seen: set[str] = set()
        self._held: list[str] = []               # held back during quiet hours, for the morning summary
        self._pending: list[alerts.Pending] = []  # waiting a moment in case more events follow
        self._was_quiet: bool | None = None
        self._alert_busy = False
        self._alert_unsubs: list = []
        self._alert_retry = None

    # ---- settings ----
    def opt(self, key: str, default: Any) -> Any:
        return self.config_entry.options.get(key, default)

    @property
    def tz(self):
        return dt_util.get_default_time_zone()

    # ---- polling ----
    async def _async_setup(self) -> None:
        stored = await self._store.async_load() or {}
        self.records = stored.get("records", {})
        saved = stored.get("alerts", {})
        self._seen = set(saved.get("seen", []))
        self._held = list(saved.get("held", []))
        self._pending = [alerts.Pending.from_dict(p) for p in saved.get("pending", [])]

    async def _async_update_data(self) -> NukiBrownData:
        async with self._run_lock:
            try:
                locks = await self.api.smartlocks()
                codes = await self.api.keypad_codes(self.lock_id)
                try:
                    activity = await self.api.activity(self.lock_id)
                except NukiWebAuthError:
                    raise
                except NukiWebError as err:
                    _LOGGER.debug("Activity log unavailable: %s", err)
                    activity = self.data.activity if self.data else []
            except NukiWebAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except NukiWebError as err:
                raise UpdateFailed(str(err)) from err

            lock = next((lk for lk in locks if str(lk.get("smartlockId")) == str(self.lock_id)), None)
            if lock is None:
                raise UpdateFailed(f"Lock {self.lock_id} is no longer on this Nuki account")

            now = dt_util.utcnow()
            if self._next_booking_run is None or now >= self._next_booking_run:
                self._next_booking_run = now + BOOKINGS_INTERVAL
                try:
                    if await self._run_bookings(codes):
                        codes = await self.api.keypad_codes(self.lock_id)
                except NukiWebAuthError as err:
                    raise ConfigEntryAuthFailed(str(err)) from err
                except NukiWebError as err:
                    self._booking_problem = str(err)
                    _LOGGER.warning("Booking check failed: %s", err)

            self._forget_finished(now)
            return NukiBrownData(lock=lock, codes=codes, activity=activity,
                                 last_booking_run=self._last_booking_run, booking_problem=self._booking_problem)

    async def async_check_bookings_now(self) -> None:
        self._next_booking_run = None
        await self.async_refresh()

    # ---- the booking run ----
    async def _run_bookings(self, codes: list[dict]) -> bool:
        """Create, revoke and clean up codes. Returns True if anything changed on the lock."""
        session = async_get_clientsession(self.hass)
        tz, now = self.tz, dt_util.now()
        changed = False
        self._booking_problem = None

        booking_url = self.opt(CONF_BOOKING_URL, "")
        airbnb_url = self.opt(CONF_AIRBNB_URL, "")
        stays: dict[str, bookings.Window] = {}
        if booking_url:
            text = await fetch_calendar(session, booking_url)
            if not bookings.is_calendar(text):
                raise NukiWebError("The Booking.com link didn't return a calendar")
            stays = bookings.parse_booking_calendar(
                text, tz, _parse_time(self.opt(CONF_CHECK_IN, DEFAULT_CHECK_IN), DEFAULT_CHECK_IN),
                _parse_time(self.opt(CONF_CHECK_OUT, DEFAULT_CHECK_OUT), DEFAULT_CHECK_OUT), CODE_PREFIX)

        airbnb, airbnb_ok = [], True
        if airbnb_url:
            try:
                text = await fetch_calendar(session, airbnb_url)
                airbnb_ok = bookings.is_calendar(text)
                airbnb = bookings.parse_airbnb_calendar(text) if airbnb_ok else []
            except NukiWebError as err:
                airbnb_ok = False
                _LOGGER.warning("Airbnb calendar unavailable, no new codes this run: %s", err)
            if not airbnb_ok:
                self._booking_problem = "The Airbnb calendar couldn't be read; new codes are on hold"

        if booking_url:
            records = {name: (datetime.fromisoformat(r["from"]), datetime.fromisoformat(r["until"]))
                       for name, r in self.records.items()}
            plan = bookings.plan_bookings(
                now=now, tz=tz, stays=stays, airbnb=airbnb, airbnb_ok=airbnb_ok, records=records,
                lock_codes=codes, prefix=CODE_PREFIX,
                hours_ahead=float(self.opt(CONF_HOURS_AHEAD, DEFAULT_HOURS_AHEAD)),
                max_nights=int(self.opt(CONF_MAX_NIGHTS, DEFAULT_MAX_NIGHTS)),
            )
            for note in plan.notes:
                _LOGGER.debug(note)
            used = {str(c.get("code")) for c in codes if c.get("code")}
            used |= {r["code"] for r in self.records.values()}
            for name, start, end in plan.create:
                code = bookings.new_code(used)
                used.add(code)
                await self.api.create_code(self.lock_id, name, code, start, end)
                await self._record(name, code, start, end, booking=True)
                changed = True
            by_name = {c.get("name"): c for c in codes}
            for name, reason in plan.revoke:
                if (auth := by_name.get(name)) is not None:
                    await self.api.delete_codes(self.lock_id, [str(auth["id"])])
                    changed = True
                self.records.pop(name, None)
                await self._save()
                _LOGGER.info("Revoked code %s: %s", name, reason)
                self.hass.bus.async_fire(EVENT_CODE_REVOKED, {"name": name, "reason": reason, "lock_id": self.lock_id})

        days = float(self.opt(CONF_AUTO_DELETE_DAYS, DEFAULT_AUTO_DELETE_DAYS))
        if self.opt(CONF_AUTO_DELETE, DEFAULT_AUTO_DELETE) and await self.async_delete_expired(days, codes):
            changed = True
        self._last_booking_run = dt_util.utcnow()
        return changed

    async def _record(self, name: str, code: str, start: datetime, end: datetime, *, booking: bool) -> None:
        self.records[name] = {"code": code, "from": start.isoformat(), "until": end.isoformat(),
                              "created": dt_util.utcnow().isoformat(), "booking": booking}
        await self._save()
        message = bookings.guest_message(code, start, end, self.tz)
        details = {"name": name, "friendly_name": bookings.friendly_name(name, CODE_PREFIX), "code": code,
                   "start": start.isoformat(), "end": end.isoformat(), "message": message, "lock_id": self.lock_id,
                   "booking_com": booking}
        self.hass.bus.async_fire(EVENT_CODE_CREATED, details)
        _LOGGER.info("Created keypad code %s", name)
        await self._notify(details)

    async def _notify(self, details: dict[str, Any]) -> None:
        target = (self.opt(CONF_NOTIFY, "") or "").strip()
        if not target:
            return
        service = target.removeprefix("notify.")
        try:
            await self.hass.services.async_call("notify", service, {
                "title": f"Door code for {details['friendly_name']}",
                "message": details["message"],
            }, blocking=True)
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("Couldn't send the door-code notification via notify.%s: %s", service, err)

    async def _save(self) -> None:
        await self._store.async_save({"records": self.records, "alerts": {
            "seen": sorted(self._seen)[-500:], "held": self._held, "pending": [p.as_dict() for p in self._pending]}})

    # ---- door alerts ----
    @property
    def alerts_on(self) -> bool:
        return bool(self.opt(CONF_ALERTS, False))

    def async_start_alerts(self) -> None:
        """Check the activity log every minute while door alerts are switched on."""
        if not self.alerts_on:
            return
        self._alert_unsubs.append(async_track_time_interval(self.hass, self._alert_tick, ALERT_INTERVAL))
        self.hass.async_create_task(self._alert_tick())

    def async_stop_alerts(self) -> None:
        for unsub in self._alert_unsubs:
            unsub()
        self._alert_unsubs.clear()
        if self._alert_retry:
            self._alert_retry()
            self._alert_retry = None

    def _quiet_times(self) -> tuple[time | None, time | None]:
        if not self.opt(CONF_QUIET, False):
            return None, None
        return (_parse_time(self.opt(CONF_QUIET_START, DEFAULT_QUIET_START), DEFAULT_QUIET_START),
                _parse_time(self.opt(CONF_QUIET_END, DEFAULT_QUIET_END), DEFAULT_QUIET_END))

    async def _alert_tick(self, _now: datetime | None = None) -> None:
        if self._alert_busy:
            return
        self._alert_busy = True
        try:
            await self._check_alerts()
        finally:
            self._alert_busy = False

    async def _check_alerts(self) -> None:
        try:
            log = await self.api.activity(self.lock_id, limit=20)
        except NukiWebError as err:        # includes sign-in problems; the main refresh reports those
            _LOGGER.debug("Door alerts: couldn't read the activity log: %s", err)
            return
        now = dt_util.now()
        quiet = alerts.in_quiet_hours(now.time(), *self._quiet_times())
        first_run = not self._seen
        alert_on = set(self.opt(CONF_ALERT_ON, alerts.DEFAULT_ALERT_ON))
        always = set(self.opt(CONF_QUIET_ALWAYS, ["wrong_code"]))
        new = False
        for entry in reversed(log):                       # oldest first
            key = alerts.event_key(entry)
            if key in self._seen:
                continue
            self._seen.add(key)
            new = True
            if first_run:
                continue                                  # don't alert on history from before alerts were on
            kind, text = alerts.describe(entry, CODE_PREFIX)
            if kind not in alert_on:
                continue
            when = dt_util.parse_datetime(entry.get("date") or "") or now
            if now - when > ALERT_MAX_AGE:
                continue
            line = f"{dt_util.as_local(when):%H:%M} {text}"
            if quiet and kind not in always:
                self._held.append(line)
            else:
                self._pending.append(alerts.Pending(when, kind, line))

        window = ALERT_COMBINE_WINDOW if self.opt(CONF_ALERT_COMBINE, True) else timedelta(0)
        ready, self._pending, wait = alerts.ready_groups(self._pending, now, window)
        for group in ready:
            await self._send_alert(alerts.make_alert(group, self.tz))
        if wait is not None:                              # check again as soon as the group is complete
            if self._alert_retry:
                self._alert_retry()
            self._alert_retry = async_call_later(self.hass, wait.total_seconds() + 3, self._alert_retry_fired)

        if self._was_quiet and not quiet:
            if self._held and self.opt(CONF_QUIET_SUMMARY, True):
                await self._send_alert(alerts.summary_alert(self._held))
            self._held = []
        self._was_quiet = quiet
        if new:
            await self._save()
            if not first_run:
                await self.async_request_refresh()        # show the new lock state without waiting 5 minutes

    async def _alert_retry_fired(self, _now: datetime) -> None:
        self._alert_retry = None
        await self._alert_tick()

    async def _send_alert(self, alert: alerts.Alert) -> None:
        self.hass.bus.async_fire(EVENT_DOOR_ALERT, {"title": alert.title, "message": alert.message,
                                                    "urgent": alert.urgent, "kinds": alert.kinds, "lock_id": self.lock_id})
        target = (self.opt(CONF_ALERT_NOTIFY, "") or "").strip().removeprefix("notify.")
        if not target:
            return
        payload: dict[str, Any] = {"title": alert.title, "message": alert.message}
        if data := alerts.notify_data(target, alert.urgent):
            payload["data"] = data
        try:
            await self.hass.services.async_call("notify", target, payload, blocking=True)
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("Couldn't send the door alert via notify.%s: %s", target, err)

    async def async_test_alert(self) -> None:
        await self._send_alert(alerts.Alert("Test: door alert", f"{dt_util.now():%H:%M} This is a test door alert from Nuki Brown.", False))

    def _forget_finished(self, now: datetime) -> None:
        old = [n for n, r in self.records.items() if datetime.fromisoformat(r["until"]) < now - timedelta(days=2)]
        for name in old:
            self.records.pop(name)
        if old:
            self.hass.async_create_task(self._save())

    # ---- actions used by services and buttons ----
    async def async_create_code(self, name: str, start: datetime, end: datetime, code: str | None,
                                booking: bool) -> dict[str, Any]:
        full_name = (CODE_PREFIX if booking and not name.startswith(CODE_PREFIX) else "") + name.strip()
        if not name.strip():
            raise ValueError("Enter a name for the code")
        if len(full_name) > 20:
            raise ValueError("The name is too long (20 characters at most, including any 'BDC ' prefix)")
        if end <= start:
            raise ValueError("The end must be after the start")
        codes = self.data.codes if self.data else await self.api.keypad_codes(self.lock_id)
        used = {str(c.get("code")) for c in codes if c.get("code")} | {r["code"] for r in self.records.values()}
        if code:
            if not bookings.valid_code(code):
                raise ValueError("Codes are 6 digits using 1 to 9 (no zeros) and can't start with 12")
            if code in used:
                raise ValueError("That code is already in use on this lock")
        else:
            code = bookings.new_code(used)
        async with self._run_lock:
            await self.api.create_code(self.lock_id, full_name, code, start, end)
            await self._record(full_name, code, start, end, booking=booking)
        await self.async_request_refresh()
        return {"name": full_name, "code": code, "start": start.isoformat(), "end": end.isoformat(),
                "message": bookings.guest_message(code, start, end, self.tz)}

    async def async_delete_code(self, name: str) -> bool:
        codes = self.data.codes if self.data else []
        match = [c for c in codes if c.get("name") == name]
        if match:
            await self.api.delete_codes(self.lock_id, [str(c["id"]) for c in match])
        found = bool(match) or name in self.records
        if self.records.pop(name, None) is not None:
            await self._save()
        if match:
            self.hass.bus.async_fire(EVENT_CODE_REVOKED, {"name": name, "reason": "deleted", "lock_id": self.lock_id})
            await self.async_request_refresh()
        return found

    async def async_delete_expired(self, after_days: float, codes: list[dict] | None = None) -> int:
        codes = codes if codes is not None else (self.data.codes if self.data else [])
        old = bookings.expired_codes(codes, dt_util.utcnow(), after_days)
        if old:
            await self.api.delete_codes(self.lock_id, [str(c["id"]) for c in old])
            for c in old:
                self.records.pop(c.get("name"), None)
            await self._save()
            _LOGGER.info("Deleted %d expired keypad code(s)", len(old))
        return len(old)

    async def async_lock_action(self, action: str) -> None:
        await self.api.action(self.lock_id, action)

    async def async_sync(self) -> None:
        await self.api.sync(self.lock_id)
