"""Door alerts: what a lock log entry means, quiet hours, and combining events that happen close together.

Pure functions with no Home Assistant imports, so they can be tested on their own.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, tzinfo
from typing import Any

from .bookings import friendly_name

ALERT_KINDS = ("unlocked", "locked", "opened", "wrong_code", "door_opened", "door_closed")
DEFAULT_ALERT_ON = ["unlocked", "locked", "wrong_code"]

_ACTIONS = {1: ("unlocked", "Unlocked"), 2: ("locked", "Locked"), 3: ("opened", "Opened"),
            4: ("locked", "Locked (Lock 'n' Go)"), 5: ("opened", "Opened (Lock 'n' Go)"),
            240: ("door_opened", "Door opened"), 241: ("door_closed", "Door closed")}
_HOW = {0: "using the Nuki app", 1: "by hand", 2: "using the button on the lock", 3: "automatically",
        4: "from Nuki Web", 5: "using the Nuki app", 6: "by auto-lock", 7: "using the keypad", 255: "using the keypad"}
TITLES = {"unlocked": "Door unlocked", "locked": "Door locked", "opened": "Door opened",
          "wrong_code": "Wrong code entered", "door_opened": "Door opened", "door_closed": "Door closed"}
_SHORT = {"unlocked": "unlocked", "locked": "locked", "opened": "opened", "wrong_code": "wrong code",
          "door_opened": "opened", "door_closed": "closed"}


def event_key(entry: dict[str, Any]) -> str:
    return str(entry.get("id") or f"{entry.get('date')}|{entry.get('action')}|{entry.get('state')}")


def describe(entry: dict[str, Any], prefix: str) -> tuple[str | None, str | None]:
    """(kind, sentence) for a log entry, or (None, None) for events that never raise an alert."""
    if entry.get("state") == 224:
        return "wrong_code", "Wrong code entered on the keypad"
    kind, what = _ACTIONS.get(entry.get("action"), (None, None))
    if kind is None:
        return None, None
    if kind in ("door_opened", "door_closed"):
        return kind, what
    if entry.get("state", 0) not in (0, None):
        what += " (failed)"
    who = (entry.get("name") or "").strip()
    who = "" if who == "Nuki Web" else friendly_name(who, prefix)
    how = "using the keypad" if entry.get("source") == 1 else _HOW.get(entry.get("trigger"), "")
    return kind, " ".join(p for p in (what, f"by {who}" if who else "", how) if p)


def in_quiet_hours(now: time, start: time | None, end: time | None) -> bool:
    if start is None or end is None or start == end:
        return False
    return (start <= now < end) if start < end else (now >= start or now < end)


@dataclass
class Pending:
    """An alert waiting to be sent."""

    when: datetime
    kind: str
    line: str

    @property
    def urgent(self) -> bool:
        return self.kind == "wrong_code"

    def as_dict(self) -> dict[str, str]:
        return {"when": self.when.isoformat(), "kind": self.kind, "line": self.line}

    @classmethod
    def from_dict(cls, d: dict[str, str]) -> Pending:
        return cls(datetime.fromisoformat(d["when"]), d["kind"], d["line"])


@dataclass
class Alert:
    title: str
    message: str
    urgent: bool
    kinds: list[str] = field(default_factory=list)


def make_alert(items: list[Pending], tz: tzinfo) -> Alert:
    first = items[0].when.astimezone(tz)
    if len(items) == 1:
        title = f"{TITLES.get(items[0].kind, 'Door')} at {first:%H:%M}"
    else:
        words: list[str] = []
        for i in items:
            w = _SHORT.get(i.kind, i.kind)
            if not words or words[-1] != w:
                words.append(w)
        title = f"Door: {', '.join(words)} at {first:%H:%M}"
    return Alert(title, "\n".join(i.line for i in items), any(i.urgent for i in items), [i.kind for i in items])


def ready_groups(pending: list[Pending], now: datetime, window: timedelta) -> tuple[list[list[Pending]], list[Pending], timedelta | None]:
    """Split waiting alerts into groups of events less than `window` apart.

    Returns (groups to send now, alerts still waiting, time until the waiting group is complete).
    The newest group waits until `window` after its first event, in case more events follow.
    """
    groups: list[list[Pending]] = []
    for p in sorted(pending, key=lambda p: p.when):
        if groups and p.when - groups[-1][0].when < window:
            groups[-1].append(p)
        else:
            groups.append([p])
    if groups and window > timedelta(0) and now - groups[-1][0].when < window:
        last = groups.pop()
        return groups, last, window - (now - last[0].when)
    return groups, [], None


def summary_alert(lines: list[str]) -> Alert:
    n = len(lines)
    return Alert(f"Overnight: {n} door event{'s' if n != 1 else ''}", "\n".join(lines), False)


def notify_data(service: str, urgent: bool) -> dict[str, Any] | None:
    """Extra data so urgent alerts stand out on the phone, where the notify platform supports it."""
    if not urgent:
        return None
    if service.startswith("mobile_app_"):
        return {"push": {"interruption-level": "time-sensitive"}, "ttl": 0, "priority": "high"}
    if "pushover" in service:
        return {"priority": 1}
    return None
