"""Unit tests for the booking logic. Run with:  pytest

bookings.py has no Home Assistant imports, so it is loaded straight from its file and
these tests run without Home Assistant installed.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
import importlib.util
from pathlib import Path
import random
import sys
from zoneinfo import ZoneInfo

import pytest

_PATH = Path(__file__).parents[1] / "custom_components" / "nuki_brown" / "bookings.py"
_spec = importlib.util.spec_from_file_location("nuki_brown_bookings", _PATH)
b = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = b
_spec.loader.exec_module(b)

TZ = ZoneInfo("Europe/London")
P = "BDC "
IN, OUT = time(15), time(11)


def cal(*events: tuple[str, str, str]) -> str:
    body = "".join(
        f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:{s}\r\nDTEND;VALUE=DATE:{e}\r\nSUMMARY:{summary}\r\nEND:VEVENT\r\n"
        for s, e, summary in events
    )
    return "BEGIN:VCALENDAR\r\n" + body + "END:VCALENDAR"


def at(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=TZ)


def plan(now, stays, *, airbnb=(), airbnb_ok=True, records=None, lock_codes=(), hours=30, max_nights=30):
    return b.plan_bookings(now=now, tz=TZ, stays=stays, airbnb=list(airbnb), airbnb_ok=airbnb_ok,
                           records=records or {}, lock_codes=list(lock_codes), prefix=P,
                           hours_ahead=hours, max_nights=max_nights)


def nuki(name, window):
    return {"id": name, "name": name, "type": 13, "allowedFromDate": window[0].isoformat(),
            "allowedUntilDate": window[1].isoformat()}


def test_parse_booking_calendar_uses_check_in_and_out_times():
    stays = b.parse_booking_calendar(cal(("20261201", "20261204", "CLOSED - Not available")), TZ, IN, OUT, P)
    assert stays == {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 4, 11))}


def test_parse_handles_folded_lines_and_bst():
    text = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:2026\r\n 0701\r\nDTEND;VALUE=DATE:20260703\r\nEND:VEVENT\r\nEND:VCALENDAR"
    (start, end), = b.parse_booking_calendar(text, TZ, IN, OUT, P).values()
    assert start.utcoffset() == timedelta(hours=1) and end.day == 3


def test_airbnb_only_reserved_counts():
    text = cal(("20261201", "20261203", "Reserved"), ("20261210", "20261212", "Airbnb (Not available)"))
    assert [s.isoformat() for s, _ in b.parse_airbnb_calendar(text)] == ["2026-12-01"]


def test_new_code_rules():
    rng = random.Random(1)
    for _ in range(500):
        c = b.new_code(set(), rng)
        assert b.valid_code(c)
    assert not b.valid_code("120345") and not b.valid_code("123456") and b.valid_code("456789")


def test_one_code_per_stay_and_rerun_creates_nothing():
    stays = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 4, 11))}
    first = plan(at(2026, 11, 30, 18), stays)
    assert [c[0] for c in first.create] == ["BDC 20261201"]
    records = {name: (s, e) for name, s, e in first.create}
    assert plan(at(2026, 11, 30, 19), stays, records=records).create == []


def test_not_created_before_hours_ahead():
    stays = {"BDC 20261210": (at(2026, 12, 10, 15), at(2026, 12, 12, 11))}
    assert plan(at(2026, 12, 8, 12), stays, hours=30).create == []
    assert len(plan(at(2026, 12, 9, 12), stays, hours=30).create) == 1


def test_drifting_start_date_is_the_same_stay():
    records = {"BDC 20261129": (at(2026, 11, 29, 15), at(2026, 12, 2, 11))}
    stays = {"BDC 20261130": (at(2026, 11, 30, 15), at(2026, 12, 2, 11))}   # calendar now shows today
    p = plan(at(2026, 11, 30, 16), stays, records=records)
    assert p.create == [] and p.revoke == []


def test_code_on_the_lock_counts_even_without_a_record():
    window = (at(2026, 12, 1, 15), at(2026, 12, 4, 11))
    p = plan(at(2026, 11, 30, 18), {"BDC 20261201": window}, lock_codes=[nuki("BDC 20261201", window)])
    assert p.create == []


def test_turnover_day_gives_each_guest_a_code():
    stays = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 3, 11)),
             "BDC 20261203": (at(2026, 12, 3, 15), at(2026, 12, 5, 11))}
    p = plan(at(2026, 12, 2, 12), stays, hours=48)
    assert [c[0] for c in p.create] == ["BDC 20261201", "BDC 20261203"]


def test_extended_stay_gets_extra_nights_only():
    records = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 3, 11))}
    stays = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 5, 11))}
    p = plan(at(2026, 12, 2, 12), stays, records=records, hours=48)
    assert p.create == [("BDC 20261203 ext", at(2026, 12, 3, 11), at(2026, 12, 5, 11))]


def test_long_block_is_a_closure():
    stays = {"BDC 20270424": (at(2027, 4, 24, 15), at(2027, 7, 15, 11))}
    p = plan(at(2027, 4, 23, 16), stays, max_nights=30)
    assert p.create == [] and "closure" in p.notes[0]


def test_airbnb_reservation_gets_no_code_but_mirror_does():
    stays = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 3, 11))}
    airbnb = b.parse_airbnb_calendar(cal(("20261201", "20261203", "Reserved")))
    assert plan(at(2026, 11, 30, 18), stays, airbnb=airbnb).create == []
    mirror = b.parse_airbnb_calendar(cal(("20261201", "20261203", "Airbnb (Not available)")))
    assert len(plan(at(2026, 11, 30, 18), stays, airbnb=mirror).create) == 1


def test_airbnb_calendar_failure_creates_nothing():
    stays = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 3, 11))}
    assert plan(at(2026, 11, 30, 18), stays, airbnb_ok=False).create == []


def test_cancelled_before_arrival_is_revoked():
    records = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 3, 11))}
    other = {"BDC 20261220": (at(2026, 12, 20, 15), at(2026, 12, 22, 11))}
    p = plan(at(2026, 11, 30, 18), other, records=records)
    assert [r[0] for r in p.revoke] == ["BDC 20261201"]


def test_never_revoked_mid_stay_or_on_empty_calendar():
    records = {"BDC 20261201": (at(2026, 12, 1, 15), at(2026, 12, 3, 11))}
    other = {"BDC 20261220": (at(2026, 12, 20, 15), at(2026, 12, 22, 11))}
    assert plan(at(2026, 12, 2, 12), other, records=records).revoke == []        # guest already inside
    assert plan(at(2026, 11, 30, 18), {}, records=records).revoke == []          # empty calendar


def test_expired_codes_skip_codes_without_end_date():
    now = at(2026, 12, 10)
    codes = [nuki("old", (at(2026, 12, 1), at(2026, 12, 3))), nuki("recent", (at(2026, 12, 8), at(2026, 12, 9, 20))),
             {"id": "cleaner", "name": "Cleaner", "type": 13}]
    assert [c["id"] for c in b.expired_codes(codes, now, 1)] == ["old"]
    assert [c["id"] for c in b.expired_codes(codes, now, 0)] == ["old", "recent"]


def test_guest_message_and_friendly_name():
    msg = b.guest_message("458213", at(2026, 12, 1, 15), at(2026, 12, 4, 11), TZ)
    assert msg.startswith("Your door code is 458213\n\nIt works from Tue 1 Dec, 15:00 until Fri 4 Dec, 11:00.")
    assert "arrow button on the keypad" in msg
    assert b.friendly_name("BDC 20261201", P) == "Booking.com guest (1 Dec)"
    assert b.friendly_name("BDC 20261203 ext", P) == "Booking.com guest (3 Dec) extra nights"
    assert b.friendly_name("Cleaner", P) == "Cleaner"


@pytest.mark.parametrize("auth,status", [
    ({"enabled": False}, "disabled"),
    ({"allowedUntilDate": "2026-12-01T10:00:00.000Z"}, "expired"),
    ({"allowedFromDate": "2026-12-20T10:00:00.000Z", "allowedUntilDate": "2026-12-22T10:00:00.000Z"}, "upcoming"),
    ({}, "active"),
])
def test_code_status(auth, status):
    assert b.code_status(auth, at(2026, 12, 10)) == status
