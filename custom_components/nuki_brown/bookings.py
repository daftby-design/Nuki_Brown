"""Booking logic for Nuki Brown: calendars in, keypad codes out.

Pure Python with no Home Assistant imports, so it can be unit tested on its own.

Rules (ported from the original nuki_pins.py script):
* One keypad code per Booking.com stay. A stay is recognised by the nights it covers,
  not by its start date, so a calendar that shifts an ongoing stay's start date, a
  restart or a lost record never creates a second code.
* A check-out day that is also the next guest's check-in day is not an overlap.
* An extended stay gets one extra code covering only the extra nights ("... ext").
* Stays that match an Airbnb reservation get no code (Nuki's own Airbnb link handles them).
* Calendar entries longer than ``max_nights`` are closures, not guests.
* A code is revoked as "cancelled" only if its stay has not started, so a calendar
  glitch mid-stay can never lock a guest out. An empty calendar is treated as a fetch
  problem, not as "everything cancelled".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
import random
import re

KEYPAD_TYPE = 13

_EVENT_SPLIT = "BEGIN:VEVENT"
_UNFOLD = re.compile(r"\r?\n[ \t]")
_DTSTART = re.compile(r"DTSTART[^:\r\n]*:(\d{8})")
_DTEND = re.compile(r"DTEND[^:\r\n]*:(\d{8})")
_SUMMARY = re.compile(r"SUMMARY[^:\r\n]*:(.*)")

Window = tuple[datetime, datetime]


def _events(text: str) -> list[str]:
    return _UNFOLD.sub("", text).split(_EVENT_SPLIT)[1:]


def is_calendar(text: str) -> bool:
    """True if the text looks like an iCal calendar."""
    return "BEGIN:VCALENDAR" in text


def parse_booking_calendar(text: str, tz: tzinfo, check_in: time, check_out: time, prefix: str) -> dict[str, Window]:
    """Return {code name: (from, until)} for every stay in a Booking.com calendar export."""
    stays: dict[str, Window] = {}
    for block in _events(text):
        start, end = _DTSTART.search(block), _DTEND.search(block)
        if not (start and end):
            continue
        day_in = datetime.strptime(start.group(1), "%Y%m%d").date()
        day_out = datetime.strptime(end.group(1), "%Y%m%d").date()
        stays[prefix + start.group(1)] = (
            datetime.combine(day_in, check_in, tz),
            datetime.combine(day_out, check_out, tz),
        )
    return stays


def parse_airbnb_calendar(text: str) -> list[tuple[date, date]]:
    """Return (first night, check-out day) for real Airbnb reservations only.

    Airbnb labels reservations "Reserved". Everything else ("Airbnb (Not available)") is a
    block, including mirrors of Booking.com stays, so it is ignored.
    """
    out: list[tuple[date, date]] = []
    for block in _events(text):
        summary, start, end = _SUMMARY.search(block), _DTSTART.search(block), _DTEND.search(block)
        if not (summary and start and end) or "reserved" not in summary.group(1).lower():
            continue
        out.append((
            datetime.strptime(start.group(1), "%Y%m%d").date(),
            datetime.strptime(end.group(1), "%Y%m%d").date(),
        ))
    return out


def local_dates(window: Window, tz: tzinfo) -> tuple[date, date]:
    return window[0].astimezone(tz).date(), window[1].astimezone(tz).date()


def overlapping(window: Window, others: list[Window], tz: tzinfo) -> list[Window]:
    """Windows sharing at least one night with this one (same-day turnover is not an overlap)."""
    a, b = local_dates(window, tz)
    return [w for w in others if local_dates(w, tz)[0] < b and a < local_dates(w, tz)[1]]


def overlaps_airbnb(window: Window, airbnb: list[tuple[date, date]], tz: tzinfo) -> bool:
    a, b = local_dates(window, tz)
    return any(s < b and a < e for s, e in airbnb)


def new_code(used: set[str], rng: random.Random | None = None) -> str:
    """Six digits 1-9 (Nuki keypads have no zero), not starting with 12, not already in use."""
    rng = rng or random.SystemRandom()
    while True:
        code = "".join(str(rng.randint(1, 9)) for _ in range(6))
        if not code.startswith("12") and code not in used:
            return code


def valid_code(code: str) -> bool:
    return len(code) == 6 and code.isdigit() and "0" not in code and not code.startswith("12")


def parse_nuki_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def auth_window(auth: dict) -> Window | None:
    start, end = parse_nuki_time(auth.get("allowedFromDate")), parse_nuki_time(auth.get("allowedUntilDate"))
    return (start, end) if start and end else None


@dataclass
class Plan:
    """What a booking run should do."""

    create: list[tuple[str, datetime, datetime]] = field(default_factory=list)   # (name, from, until)
    revoke: list[tuple[str, str]] = field(default_factory=list)                   # (name, reason)
    notes: list[str] = field(default_factory=list)


def plan_bookings(
    *,
    now: datetime,
    tz: tzinfo,
    stays: dict[str, Window],
    airbnb: list[tuple[date, date]],
    airbnb_ok: bool,
    records: dict[str, Window],
    lock_codes: list[dict],
    prefix: str,
    hours_ahead: float,
    max_nights: int,
) -> Plan:
    """Decide which codes to create and which to revoke.

    ``records`` are codes this integration created (name -> window), ``lock_codes`` the
    keypad codes Nuki currently lists for the lock.
    """
    plan = Plan()
    windows: list[Window] = list(records.values())
    for auth in lock_codes:
        if str(auth.get("name", "")).startswith(prefix) and (w := auth_window(auth)):
            windows.append(w)

    for name, (start, end) in sorted(stays.items()):
        if end <= now:
            continue
        if not airbnb_ok:
            plan.notes.append(f"{name}: waiting, the Airbnb calendar couldn't be read")
            continue
        code_name, code_from = name, start
        hits = overlapping((start, end), windows, tz)
        if hits:
            covered_to = max(w[1] for w in hits)
            if covered_to.astimezone(tz).date() >= end.astimezone(tz).date():
                continue                                   # every night already has a code
            code_name = f"{prefix}{covered_to.astimezone(tz):%Y%m%d} ext"   # extended stay: extra nights only
            code_from = covered_to
        if code_from - now > timedelta(hours=hours_ahead):
            continue
        nights = (end.astimezone(tz).date() - start.astimezone(tz).date()).days
        if nights > max_nights:
            plan.notes.append(f"{name}: {nights} nights is longer than {max_nights}, treated as a closure")
            continue
        if overlaps_airbnb((start, end), airbnb, tz):
            plan.notes.append(f"{name}: matches an Airbnb reservation, Nuki's Airbnb link handles it")
            continue
        plan.create.append((code_name, code_from, end))
        windows.append((code_from, end))

    stay_windows = list(stays.values())
    for name, (start, end) in records.items():
        if end <= now:
            continue
        gone = bool(stays) and not overlapping((start, end), stay_windows, tz)
        clash = airbnb_ok and overlaps_airbnb((start, end), airbnb, tz)
        if gone and start > now:
            plan.revoke.append((name, "no longer in the Booking.com calendar"))
        elif clash:
            plan.revoke.append((name, "matches an Airbnb reservation"))
    return plan


def expired_codes(lock_codes: list[dict], now: datetime, after_days: float) -> list[dict]:
    """Keypad codes whose end date passed more than ``after_days`` ago. Codes with no end date are never included."""
    cutoff = now - timedelta(days=after_days)
    out = []
    for auth in lock_codes:
        end = parse_nuki_time(auth.get("allowedUntilDate"))
        if end and end < cutoff:
            out.append(auth)
    return out


def code_status(auth: dict, now: datetime) -> str:
    if auth.get("enabled") is False:
        return "disabled"
    start, end = parse_nuki_time(auth.get("allowedFromDate")), parse_nuki_time(auth.get("allowedUntilDate"))
    if end and end < now:
        return "expired"
    if start and start > now:
        return "upcoming"
    return "active"


def _nice(dt: datetime, tz: tzinfo) -> str:
    local = dt.astimezone(tz)
    return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}"


def guest_message(code: str, start: datetime, end: datetime, tz: tzinfo) -> str:
    """The plain-English message for a guest."""
    return "\n".join([
        f"Your door code is {code}",
        "",
        f"It works from {_nice(start, tz)} until {_nice(end, tz)}.",
        "",
        "To get in:",
        "Type your code on the keypad. The door will unlock.",
        "",
        "To lock the door from inside:",
        "1. Lift the handle up, then let it go.",
        "2. Press the button on the handle.",
        "",
        "To lock the door from outside:",
        "1. Lift the handle up, then let it go.",
        "2. Press the arrow button on the keypad.",
    ])


def friendly_name(name: str, prefix: str) -> str:
    """'BDC 20261201' -> 'Booking.com guest (1 Dec)'."""
    if not name.startswith(prefix):
        return name
    rest = name[len(prefix):]
    extra = rest.endswith(" ext")
    rest = rest.removesuffix(" ext")
    try:
        day = datetime.strptime(rest, "%Y%m%d")
        label = f"Booking.com guest ({day.day} {day:%b})"
    except ValueError:
        label = rest or "Booking.com guest"
    return label + (" extra nights" if extra else "")
