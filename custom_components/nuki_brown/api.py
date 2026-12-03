"""Small async client for the Nuki Web API (https://api.nuki.io)."""
from __future__ import annotations

from datetime import datetime, UTC
from typing import Any

import aiohttp

from .bookings import KEYPAD_TYPE
from .const import API_URL

TIMEOUT = aiohttp.ClientTimeout(total=30)


class NukiWebError(Exception):
    """The Nuki Web API could not be reached or refused a request."""


class NukiWebAuthError(NukiWebError):
    """The API token was rejected."""


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class NukiWebApi:
    """Nuki Web API client.

    Codes are listed through the account-wide /smartlock/auth endpoint and filtered by lock,
    and created with the lock ID in the request body: this works for every lock ID.
    """

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self._session = session
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    async def _request(self, method: str, path: str, *, json: Any = None, params: dict | None = None) -> Any:
        try:
            async with self._session.request(method, API_URL + path, headers=self._headers, json=json,
                                             params=params, timeout=TIMEOUT) as resp:
                if resp.status in (401, 403):
                    raise NukiWebAuthError(f"Nuki rejected the API token ({resp.status})")
                if resp.status >= 300:
                    text = await resp.text()
                    raise NukiWebError(f"Nuki replied {resp.status}: {text[:200]}")
                if resp.status == 204:
                    return None
                body = await resp.read()
                if not body:
                    return None
                return await resp.json(content_type=None)
        except (TimeoutError, aiohttp.ClientError) as err:
            raise NukiWebError(f"Couldn't reach Nuki: {err}") from err

    async def smartlocks(self) -> list[dict]:
        return await self._request("GET", "/smartlock") or []

    async def keypad_codes(self, lock_id: int) -> list[dict]:
        """Keypad codes on this lock."""
        out = []
        for auth in await self._request("GET", "/smartlock/auth") or []:
            if "smartlockId" in auth and str(auth.get("smartlockId")) != str(lock_id):
                continue
            try:
                auth_type = int(auth.get("type"))
            except (TypeError, ValueError):
                continue
            if auth_type == KEYPAD_TYPE:
                out.append(auth)
        return out

    async def create_code(self, lock_id: int, name: str, code: str, start: datetime, end: datetime) -> None:
        await self._request("PUT", "/smartlock/auth", json={
            "smartlockIds": [lock_id], "name": name, "type": KEYPAD_TYPE, "code": int(code),
            "allowedFromDate": _iso(start), "allowedUntilDate": _iso(end),
            "allowedWeekDays": 127, "allowedFromTime": 0, "allowedUntilTime": 0,
        })

    async def delete_codes(self, lock_id: int, auth_ids: list[str]) -> None:
        if not auth_ids:
            return
        try:
            await self._request("DELETE", "/smartlock/auth", json=auth_ids)
        except NukiWebAuthError:
            raise
        except NukiWebError:
            for auth_id in auth_ids:
                await self._request("DELETE", f"/smartlock/{lock_id}/auth/{auth_id}")

    async def action(self, lock_id: int, action: str) -> None:
        """action: lock, unlock or unlatch."""
        numbers = {"unlock": 1, "lock": 2, "unlatch": 3}
        try:
            await self._request("POST", f"/smartlock/{lock_id}/action/{action}")
        except NukiWebAuthError:
            raise
        except NukiWebError:
            await self._request("POST", f"/smartlock/{lock_id}/action", json={"action": numbers[action]})

    async def sync(self, lock_id: int) -> None:
        """Ask Nuki to pull fresh data from the lock (uses a little lock battery)."""
        try:
            await self._request("POST", f"/smartlock/{lock_id}/sync")
        except NukiWebAuthError:
            raise
        except NukiWebError:
            await self._request("PUT", f"/smartlock/{lock_id}/sync")

    async def activity(self, lock_id: int, limit: int = 20) -> list[dict]:
        """Recent lock activity, newest first."""
        try:
            entries = await self._request("GET", "/smartlock/log", params={"limit": limit})
        except NukiWebAuthError:
            raise
        except NukiWebError:
            entries = await self._request("GET", f"/smartlock/{lock_id}/log", params={"limit": limit})
        entries = [e for e in entries or [] if "smartlockId" not in e or str(e.get("smartlockId")) == str(lock_id)]
        return sorted(entries, key=lambda e: e.get("date") or "", reverse=True)


async def fetch_calendar(session: aiohttp.ClientSession, url: str) -> str:
    """Download an iCal calendar export."""
    try:
        async with session.get(url, timeout=TIMEOUT) as resp:
            if resp.status >= 300:
                raise NukiWebError(f"Calendar replied {resp.status}")
            return await resp.text()
    except (TimeoutError, aiohttp.ClientError) as err:
        raise NukiWebError(f"Couldn't fetch calendar: {err}") from err
