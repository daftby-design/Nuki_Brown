"""Tests for the door-alert logic (no Home Assistant needed)."""
from datetime import datetime, time, timedelta, timezone
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "nuki_brown"


# alerts.py does "from .bookings import friendly_name": load both as a tiny package.
_pkg_spec = importlib.util.spec_from_file_location("nbpkg", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
_pkg = importlib.util.module_from_spec(_pkg_spec)
sys.modules["nbpkg"] = _pkg
for _name in ("bookings", "alerts"):
    _spec = importlib.util.spec_from_file_location(f"nbpkg.{_name}", ROOT / f"{_name}.py")
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[_spec.name] = _mod
    _spec.loader.exec_module(_mod)
alerts = sys.modules["nbpkg.alerts"]

UTC = timezone.utc
T0 = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
WINDOW = timedelta(minutes=1)


def p(seconds, kind="unlocked", line=None):
    return alerts.Pending(T0 + timedelta(seconds=seconds), kind, line or f"{kind} {seconds}")


def test_describe_guest_keypad_unlock():
    kind, text = alerts.describe({"action": 1, "trigger": 255, "source": 1, "name": "BDC 20261203", "state": 0}, "BDC ")
    assert kind == "unlocked"
    assert text == "Unlocked by Booking.com guest (3 Dec) using the keypad"


def test_describe_wrong_code_and_ignored_events():
    assert alerts.describe({"action": 1, "state": 224, "source": 1}, "BDC ")[0] == "wrong_code"
    assert alerts.describe({"action": 252}, "BDC ") == (None, None)
    assert alerts.describe({"action": 2, "trigger": 6, "name": "Nuki Web"}, "BDC ") == ("locked", "Locked by auto-lock")
    assert alerts.describe({"action": 1, "state": 1, "name": "Sarah", "trigger": 0}, "BDC ")[1] == \
        "Unlocked (failed) by Sarah using the Nuki app"


def test_quiet_hours_overnight_and_daytime():
    assert alerts.in_quiet_hours(time(23, 30), time(22, 0), time(7, 0))
    assert alerts.in_quiet_hours(time(3, 0), time(22, 0), time(7, 0))
    assert not alerts.in_quiet_hours(time(8, 0), time(22, 0), time(7, 0))
    assert alerts.in_quiet_hours(time(1, 0), time(0, 0), time(9, 0))
    assert not alerts.in_quiet_hours(time(9, 0), time(0, 0), time(9, 0))
    assert not alerts.in_quiet_hours(time(3, 0), None, None)


def test_events_within_a_minute_wait_then_go_as_one():
    pending = [p(0), p(20, "door_opened"), p(50, "locked")]
    ready, waiting, wait = alerts.ready_groups(pending, T0 + timedelta(seconds=55), WINDOW)
    assert ready == [] and len(waiting) == 3 and wait == timedelta(seconds=5)
    ready, waiting, wait = alerts.ready_groups(pending, T0 + timedelta(seconds=63), WINDOW)
    assert len(ready) == 1 and len(ready[0]) == 3 and waiting == [] and wait is None
    alert = alerts.make_alert(ready[0], UTC)
    assert alert.title == "Door: unlocked, opened, locked at 18:00"
    assert alert.message.count("\n") == 2 and not alert.urgent


def test_separate_bursts_and_no_combining():
    pending = [p(0), p(30, "locked"), p(400, "unlocked")]
    ready, waiting, _ = alerts.ready_groups(pending, T0 + timedelta(seconds=420), WINDOW)
    assert [len(g) for g in ready] == [2] and len(waiting) == 1
    ready, waiting, wait = alerts.ready_groups(pending, T0 + timedelta(seconds=420), timedelta(0))
    assert [len(g) for g in ready] == [1, 1, 1] and waiting == [] and wait is None


def test_wrong_code_makes_the_group_urgent():
    alert = alerts.make_alert([p(0), p(10, "wrong_code")], UTC)
    assert alert.urgent and alert.title == "Door: unlocked, wrong code at 18:00"
    assert alerts.make_alert([p(0, "wrong_code")], UTC).title == "Wrong code entered at 18:00"


def test_notify_data_for_phone_app_and_pushover():
    assert alerts.notify_data("mobile_app_tonys_iphone", False) is None
    assert alerts.notify_data("mobile_app_tonys_iphone", True)["push"]["interruption-level"] == "time-sensitive"
    assert alerts.notify_data("pushover", True) == {"priority": 1}
    assert alerts.notify_data("email_me", True) is None


def test_pending_round_trips_through_storage():
    item = p(5, "locked", "18:00 Locked by hand")
    assert alerts.Pending.from_dict(item.as_dict()) == item


def test_summary():
    assert alerts.summary_alert(["a", "b"]).title == "Overnight: 2 door events"
    assert alerts.summary_alert(["a"]).title == "Overnight: 1 door event"
