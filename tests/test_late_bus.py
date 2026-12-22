"""Tests for buses running past their scheduled drop-off."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
)

from .conftest import STUDENTS_URL, TRIPS_URL, VEHICLE_URL, student

TRACKER = "device_tracker.edulog_user_1_s1_vehicle_1"
ACTIVE = "binary_sensor.kid_s1_any_trip_active"
HEALTH = "sensor.kid_s1_telemetry_health"

SCHOOL = (41.80, -87.60)
HOME = (41.90, -87.65)
# About 2.4 miles from the home stop.
ON_THE_WAY = (41.865, -87.63)


def afternoon_trip() -> dict[str, Any]:
    """An afternoon trip: school at 14:40, home stop at 14:45."""
    return {
        "student": {"studentId": "s1"},
        "timezone": "America/New_York",
        "trips": [
            {
                "tripId": "pm",
                "tripName": "Afternoon",
                "type": "FromSchool",
                "vehicleId": "bus-7",
                "pickup": {
                    "time": "14:40:00",
                    "latitude": SCHOOL[0],
                    "longitude": SCHOOL[1],
                },
                "dropoff": {
                    "time": "14:45:00",
                    "latitude": HOME[0],
                    "longitude": HOME[1],
                    "stopName": "Home",
                },
            }
        ],
    }


def bus_at(
    aioclient_mock: AiohttpClientMocker,
    position: tuple[float, float],
    *,
    status: str = "live",
    last_fix: str | None = None,
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(STUDENTS_URL, json=[student("s1", "tenant-a")])
    aioclient_mock.post(TRIPS_URL, json=[afternoon_trip()])
    event: dict[str, Any] = {
        "latitude": position[0],
        "longitude": position[1],
        "positionStatus": status,
        "routeStatus": "secret-value",
    }
    if last_fix is not None:
        event["lastFixAt"] = last_fix
    aioclient_mock.get(VEHICLE_URL, json=[event])


async def setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    clock: str,
    position: tuple[float, float],
) -> None:
    freezer.move_to(f"2026-12-08 {clock}-05:00")
    bus_at(aioclient_mock, position)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def refresh_at(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entry: MockConfigEntry,
    clock: str,
) -> None:
    freezer.move_to(f"2026-12-08 {clock}-05:00")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_late_bus_tracked_until_it_arrives(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Past the scheduled drop-off, a late bus stays tracked until it arrives."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    assert hass.states.get(ACTIVE).state == "on"

    bus_at(aioclient_mock, ON_THE_WAY)
    await refresh_at(hass, freezer, config_entry, "14:50:00")
    assert hass.states.get(ACTIVE).state == "on"
    assert hass.states.get(TRACKER).attributes["latitude"] == ON_THE_WAY[0]

    bus_at(aioclient_mock, HOME)
    await refresh_at(hass, freezer, config_entry, "14:55:00")
    assert hass.states.get(TRACKER).attributes["latitude"] == HOME[0]

    await refresh_at(hass, freezer, config_entry, "14:55:30")
    assert hass.states.get(ACTIVE).state == "off"


async def test_late_bus_tracking_ends_after_grace(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """A bus that never arrives is tracked for 30 minutes past drop-off."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    bus_at(aioclient_mock, ON_THE_WAY)

    await refresh_at(hass, freezer, config_entry, "15:14:00")
    assert hass.states.get(ACTIVE).state == "on"
    await refresh_at(hass, freezer, config_entry, "15:15:00")
    assert hass.states.get(ACTIVE).state == "off"


async def test_on_time_bus_stops_at_scheduled_dropoff(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """A bus already at the stop by the drop-off time adds no extra polling."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    bus_at(aioclient_mock, HOME)
    await refresh_at(hass, freezer, config_entry, "14:44:00")
    assert hass.states.get(ACTIVE).state == "on"

    await refresh_at(hass, freezer, config_entry, "14:45:00")
    assert hass.states.get(ACTIVE).state == "off"


async def test_bus_at_stop_before_pickup_is_not_an_arrival(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Passing the drop-off stop before the pickup doesn't end a late trip."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:20:00", HOME)
    bus_at(aioclient_mock, ON_THE_WAY)

    await refresh_at(hass, freezer, config_entry, "14:50:00")
    assert hass.states.get(ACTIVE).state == "on"


async def test_unchanged_tracker_is_not_rewritten(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """A refresh that changes nothing doesn't write a new tracker state."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", ON_THE_WAY)
    before = hass.states.get(TRACKER)

    freezer.tick(timedelta(seconds=30))
    await config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(TRACKER).last_updated == before.last_updated


async def test_response_field_names_logged_without_values(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Debug logging lists the API's field names, never their values."""
    caplog.set_level(logging.DEBUG, logger="custom_components.edulog_bus_tracker")
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)

    assert "vehicle live event response fields:" in caplog.text
    assert "[].routeStatus" in caplog.text
    assert "student trips response fields:" in caplog.text
    assert "[].trips[].dropoff.stopName" in caplog.text
    assert "secret-value" not in caplog.text


async def test_parked_bus_stays_on_map_and_ends_trip(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """A bus parked at the stop, reported stale, is shown and ends the trip.

    Edulog marks the last fix stale a few minutes after a bus stops
    reporting, which is what a bus does once it parks.
    """
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    # Parked at the stop since 14:50 (19:50 UTC); Edulog now says stale.
    bus_at(aioclient_mock, HOME, status="stale", last_fix="2026-12-08T19:50:00.000Z")

    await refresh_at(hass, freezer, config_entry, "14:56:00")
    state = hass.states.get(TRACKER)
    assert state.attributes["latitude"] == HOME[0]
    assert state.attributes["position_status"] == "stale"
    assert state.attributes["last_fix"] == "2026-12-08T19:50:00+00:00"

    await refresh_at(hass, freezer, config_entry, "14:56:30")
    assert hass.states.get(ACTIVE).state == "off"
    # Still shown after the trip ends, until the fix is 15 minutes old.
    await refresh_at(hass, freezer, config_entry, "15:04:00")
    assert hass.states.get(TRACKER).attributes["latitude"] == HOME[0]
    await refresh_at(hass, freezer, config_entry, "15:05:30")
    assert "latitude" not in hass.states.get(TRACKER).attributes


async def test_position_does_not_return_when_the_bus_goes_offline(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Going from stale to offline keeps the same 15-minute limit."""
    last_fix = "2026-12-08T19:20:00.000Z"  # 14:20 local
    await setup(hass, freezer, aioclient_mock, config_entry, "14:20:00", HOME)

    bus_at(aioclient_mock, HOME, status="offline", last_fix=last_fix)
    await refresh_at(hass, freezer, config_entry, "14:30:00")
    assert hass.states.get(TRACKER).attributes["latitude"] == HOME[0]

    bus_at(aioclient_mock, HOME, status="stale", last_fix=last_fix)
    await refresh_at(hass, freezer, config_entry, "14:35:30")
    assert "latitude" not in hass.states.get(TRACKER).attributes

    bus_at(aioclient_mock, HOME, status="offline", last_fix=last_fix)
    await refresh_at(hass, freezer, config_entry, "14:36:30")
    assert "latitude" not in hass.states.get(TRACKER).attributes


@pytest.mark.parametrize("status", ["stale", "offline"])
async def test_old_fix_is_hidden(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    status: str,
) -> None:
    """A fix over 15 minutes old from a silent bus is hidden, not an arrival."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    bus_at(aioclient_mock, HOME, status=status, last_fix="2026-12-08T19:30:00.000Z")

    await refresh_at(hass, freezer, config_entry, "14:50:00")
    assert "latitude" not in hass.states.get(TRACKER).attributes
    await refresh_at(hass, freezer, config_entry, "14:50:30")
    # Not an arrival: the bus is still being looked for.
    assert hass.states.get("binary_sensor.kid_s1_location_polling").state == "on"


@pytest.mark.parametrize(
    ("status", "health"),
    [
        ("live", "healthy"),
        ("stale", "stale"),
        ("offline", "offline"),
        ("OFFLINE", "offline"),
    ],
)
async def test_telemetry_health_follows_position_status(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    status: str,
    health: str,
) -> None:
    """A last-known position from a silent bus is not healthy telemetry."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    assert hass.states.get(HEALTH).state == "healthy"

    bus_at(aioclient_mock, SCHOOL, status=status)
    await refresh_at(hass, freezer, config_entry, "14:35:00")
    assert hass.states.get(HEALTH).state == health

    bus_at(aioclient_mock, SCHOOL)
    await refresh_at(hass, freezer, config_entry, "14:36:00")
    assert hass.states.get(HEALTH).state == "healthy"


async def test_trip_is_active_only_while_the_bus_reports(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Trip time alone is not a trip; short stale gaps don't end one."""

    async def state_at(clock: str, status: str) -> str:
        bus_at(aioclient_mock, SCHOOL, status=status)
        await refresh_at(hass, freezer, config_entry, clock)
        # The bus is looked for all through trip time, reporting or not.
        polling = hass.states.get("binary_sensor.kid_s1_location_polling")
        assert polling.state == "on"
        return hass.states.get(ACTIVE).state

    await setup(hass, freezer, aioclient_mock, config_entry, "12:00:00", SCHOOL)
    assert hass.states.get(ACTIVE).state == "off"

    assert await state_at("14:12:00", "offline") == "off"
    assert await state_at("14:15:00", "stale") == "off"
    assert await state_at("14:20:00", "live") == "on"
    assert await state_at("14:25:00", "stale") == "on"
    assert await state_at("14:35:00", "live") == "on"
    aioclient_mock.clear_requests()
    aioclient_mock.get(STUDENTS_URL, json=[student("s1", "tenant-a")])
    aioclient_mock.post(TRIPS_URL, json=[afternoon_trip()])
    aioclient_mock.get(VEHICLE_URL, status=500)
    await refresh_at(hass, freezer, config_entry, "14:36:00")
    assert hass.states.get(ACTIVE).state == "on"
    assert await state_at("14:40:00", "offline") == "off"


async def test_no_vehicle_data_is_not_an_active_trip(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Edulog returns no position at all for a bus that is not running."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    assert hass.states.get(ACTIVE).state == "on"
    aioclient_mock.clear_requests()
    aioclient_mock.get(STUDENTS_URL, json=[student("s1", "tenant-a")])
    aioclient_mock.post(TRIPS_URL, json=[afternoon_trip()])
    aioclient_mock.get(VEHICLE_URL, json=[])
    await refresh_at(hass, freezer, config_entry, "14:31:00")
    assert hass.states.get(HEALTH).state == "no_data"
    assert hass.states.get(ACTIVE).state == "off"


async def test_each_trip_waits_for_its_own_live_report(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """A bus that ran yesterday does not make today's trip active."""
    await setup(hass, freezer, aioclient_mock, config_entry, "14:30:00", SCHOOL)
    assert hass.states.get(ACTIVE).state == "on"
    await refresh_at(hass, freezer, config_entry, "16:00:00")
    assert hass.states.get(ACTIVE).state == "off"

    bus_at(aioclient_mock, SCHOOL, status="stale")
    freezer.move_to("2026-12-09 14:30:00-05:00")
    await config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ACTIVE).state == "off"
