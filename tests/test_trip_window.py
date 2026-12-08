"""Tests for the trip polling window."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.edulog_bus_tracker.coordinator import (
    _next_polling_start_time,
    _trip_is_active,
)

TZ = ZoneInfo("America/New_York")


def at(clock: str, day: int = 8) -> datetime:
    """Return a time on December `day`, 2026, in New York."""
    hour, minute = (int(part) for part in clock.split(":"))
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


def trip(
    pickup: str | None, dropoff: str, route_stops: list[tuple[int, str]] | None = None
) -> dict[str, Any]:
    record: dict[str, Any] = {"dropoff": {"time": dropoff}}
    if pickup is not None:
        record["pickup"] = {"time": pickup}
    if route_stops is not None:
        record["routeStops"] = [
            {"stopSeqNumber": sequence, "time": clock} for sequence, clock in route_stops
        ]
    return record


# A real afternoon trip: the route's first stop (lowest stopSeqNumber) is
# timed at 17:01:30, three minutes after the student's 16:58:30 drop-off.
AFTER_DROPOFF_ROUTE = trip(
    "16:25:00", "16:58:30", [(1, "17:01:30"), (2, "16:25:00"), (3, "16:58:30")]
)


@pytest.mark.parametrize(
    ("now", "active"),
    [
        (at("08:30"), False),
        (at("12:00"), False),
        (at("15:54"), False),
        (at("15:55"), True),
        (at("16:31"), True),
        (at("16:58"), True),
        (at("17:00"), False),
        (at("17:30"), False),
        (at("23:00"), False),
        (at("02:00"), False),
    ],
)
def test_route_start_after_dropoff_does_not_poll_all_day(
    now: datetime, active: bool
) -> None:
    """The window is 30 min before the pickup to the drop-off, not all day."""
    assert _trip_is_active(AFTER_DROPOFF_ROUTE, now, TZ) is active


def test_route_start_after_dropoff_next_poll() -> None:
    """After the drop-off, the next window opens 30 minutes before pickup."""
    assert _next_polling_start_time(AFTER_DROPOFF_ROUTE, at("17:30"), TZ) == at(
        "15:55", day=9
    )
    assert _next_polling_start_time(AFTER_DROPOFF_ROUTE, at("09:00"), TZ) == at(
        "15:55"
    )


@pytest.mark.parametrize(
    ("now", "active"),
    [(at("06:19"), False), (at("06:20"), True), (at("06:59"), True), (at("07:00"), False)],
)
def test_route_start_at_pickup(now: datetime, active: bool) -> None:
    """A normal route: 30 minutes before its first stop until drop-off."""
    morning = trip("06:50:00", "07:00:00", [(1, "06:50:00"), (2, "07:00:00")])
    assert _trip_is_active(morning, now, TZ) is active


@pytest.mark.parametrize(
    ("now", "active"), [(at("07:14"), False), (at("07:15"), True), (at("08:29"), True)]
)
def test_earlier_route_start_opens_window_early(now: datetime, active: bool) -> None:
    """A route that starts before the student's stop is tracked from its start."""
    morning = trip("08:11:00", "08:30:00", [(1, "07:45:00"), (2, "08:11:00")])
    assert _trip_is_active(morning, now, TZ) is active


def test_implausibly_early_route_start_is_ignored() -> None:
    """A route start hours before the pickup falls back to the pickup."""
    afternoon = trip("16:25:00", "16:58:30", [(1, "06:00:00"), (2, "16:25:00")])
    assert _trip_is_active(afternoon, at("10:00"), TZ) is False
    assert _trip_is_active(afternoon, at("16:00"), TZ) is True


@pytest.mark.parametrize(
    ("now", "active"),
    [(at("22:29"), False), (at("22:30"), True), (at("00:30", day=9), True), (at("01:00", day=9), False)],
)
def test_overnight_trip(now: datetime, active: bool) -> None:
    """A trip whose own drop-off is after midnight still works."""
    late = trip("23:00:00", "01:00:00")
    assert _trip_is_active(late, now, TZ) is active


def test_route_start_without_pickup() -> None:
    """Without a pickup time, a plausible route start opens the window."""
    no_pickup = trip(None, "08:30:00", [(1, "08:00:00")])
    assert _trip_is_active(no_pickup, at("07:29"), TZ) is False
    assert _trip_is_active(no_pickup, at("07:30"), TZ) is True
    assert _trip_is_active(no_pickup, at("08:30"), TZ) is False
