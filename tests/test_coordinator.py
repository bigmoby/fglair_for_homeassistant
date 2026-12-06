"""Coordinator: one poll of the FGLair cloud for all units of the account."""

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
from pyfujitsugeneral.exceptions import FGLairGeneralException
from pyfujitsugeneral.splitAC import SplitAC
import pytest

from custom_components.fglair_heatpump_controller.climate import FujitsuClimate
from custom_components.fglair_heatpump_controller.const import (
    DEFAULT_TEMPERATURE_OFFSET,
    DEFAULT_TOKEN_PATH,
    REFRESH_MINUTES_INTERVAL,
    STALE_AFTER,
)
from custom_components.fglair_heatpump_controller.coordinator import (
    FglairDataUpdateCoordinator,
    FglairUnitData,
)

DSN_1 = "AC000W000000001"
DSN_2 = "AC000W000000002"
_S = timedelta(seconds=1)


def _stamp(delta: timedelta) -> str:
    """Return an FGLair timestamp, delta from now."""
    return (dt_util.utcnow() + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def _unit(refreshed: timedelta = timedelta(0)) -> MagicMock:
    """Return a unit that answers every request."""
    unit = MagicMock(spec=SplitAC)
    unit.async_update_properties = AsyncMock(
        return_value=[
            {
                "property": {
                    "name": "operation_mode",
                    "data_updated_at": _stamp(-60 * _S),
                }
            }
        ]
    )
    unit.async_get_display_temperature_degree = AsyncMock(return_value=21.5)
    unit.async_get_adjust_temperature_degree = AsyncMock(return_value=23.0)
    unit.get_refresh.return_value = {"key": 1, "data_updated_at": _stamp(refreshed)}
    unit.async_set_refresh = AsyncMock()
    unit.get_device_name.return_value = {"value": "Living Room"}
    return unit


def _coordinator(
    hass: HomeAssistant, **units: MagicMock
) -> FglairDataUpdateCoordinator:
    """Return a coordinator polling the given units."""
    coordinator = FglairDataUpdateCoordinator(hass, client=MagicMock())
    coordinator.devices = list(units)
    coordinator.units = dict(units)
    return coordinator


async def test_set_devices_creates_one_unit_per_device(hass: HomeAssistant) -> None:
    """One SplitAC per device, sharing the client of the coordinator."""
    coordinator = FglairDataUpdateCoordinator(hass, client=MagicMock())
    coordinator.set_devices([DSN_1, DSN_2], DEFAULT_TOKEN_PATH, 1.5)

    assert coordinator.devices == [DSN_1, DSN_2]
    assert list(coordinator.units) == [DSN_1, DSN_2]
    assert all(isinstance(unit, SplitAC) for unit in coordinator.units.values())


async def test_poll_reads_every_unit(hass: HomeAssistant) -> None:
    """Properties, temperatures and the last report of every unit."""
    unit_1, unit_2 = _unit(), _unit()
    coordinator = _coordinator(hass, **{DSN_1: unit_1, DSN_2: unit_2})

    data = await coordinator._async_update_data()

    assert set(data) == {DSN_1, DSN_2}
    unit_data = data[DSN_1]
    assert unit_data.current_temperature == 21.5
    assert unit_data.target_temperature == 23.0
    assert unit_data.last_contact is not None
    assert dt_util.utcnow() - unit_data.last_poll < 5 * _S
    unit_1.async_update_properties.assert_awaited_once()
    unit_2.async_update_properties.assert_awaited_once()


async def test_failing_unit_keeps_its_last_data(hass: HomeAssistant) -> None:
    """A unit that fails keeps its last data; the other units are updated."""
    good, bad = _unit(), _unit()
    coordinator = _coordinator(hass, **{DSN_1: good, DSN_2: bad})
    previous = FglairUnitData(dt_util.utcnow() - 2 * STALE_AFTER, None, 20.0, 22.0)
    coordinator.data = {DSN_2: previous}
    bad.async_update_properties.side_effect = FGLairGeneralException

    data = await coordinator._async_update_data()

    assert data[DSN_2] is previous
    assert data[DSN_1].current_temperature == 21.5


async def test_all_units_failing_raises_update_failed(hass: HomeAssistant) -> None:
    """Nothing could be read: the poll failed."""
    unit = _unit()
    unit.async_update_properties.side_effect = TimeoutError
    coordinator = _coordinator(hass, **{DSN_1: unit})

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_all_units_failing_keeps_the_last_data(hass: HomeAssistant) -> None:
    """After a first good poll, the entities keep being notified.

    They turn unavailable by themselves when the data gets too old.
    """
    unit = _unit()
    unit.async_update_properties.side_effect = FGLairGeneralException
    coordinator = _coordinator(hass, **{DSN_1: unit})
    previous = FglairUnitData(dt_util.utcnow() - 2 * STALE_AFTER, None, 20.0, 22.0)
    coordinator.data = {DSN_1: previous}

    assert await coordinator._async_update_data() == {DSN_1: previous}


async def test_no_units_is_not_a_failure(hass: HomeAssistant) -> None:
    """An account without units polls nothing."""
    assert await _coordinator(hass)._async_update_data() == {}


async def test_temperature_errors_keep_previous_values(hass: HomeAssistant) -> None:
    """A failing temperature read keeps the value of the previous poll."""
    unit = _unit()
    unit.async_get_display_temperature_degree.side_effect = FGLairGeneralException
    unit.async_get_adjust_temperature_degree.side_effect = FGLairGeneralException
    coordinator = _coordinator(hass, **{DSN_1: unit})

    data = await coordinator._async_update_data()
    assert data[DSN_1].current_temperature is None
    assert data[DSN_1].target_temperature is None

    coordinator.data = {
        DSN_1: FglairUnitData(dt_util.utcnow(), None, 20.0, 22.0),
    }
    data = await coordinator._async_update_data()
    assert data[DSN_1].current_temperature == 20.0
    assert data[DSN_1].target_temperature == 22.0


async def test_refresh_requested_only_when_old(hass: HomeAssistant) -> None:
    """The unit is asked to report again only after REFRESH_MINUTES_INTERVAL."""
    recent = _unit(refreshed=-_S)
    old = _unit(refreshed=-(REFRESH_MINUTES_INTERVAL + _S))
    coordinator = _coordinator(hass, **{DSN_1: recent, DSN_2: old})

    await coordinator._async_update_data()

    recent.async_set_refresh.assert_not_awaited()
    old.async_set_refresh.assert_awaited_once_with(1)


@pytest.mark.parametrize(
    "refresh",
    [{}, {"data_updated_at": None}, {"data_updated_at": "not a date"}],
)
async def test_bad_refresh_data_is_logged(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture, refresh: dict[str, Any]
) -> None:
    """Missing or invalid refresh data: one warning, the poll still succeeds."""
    unit = _unit()
    unit.get_refresh.return_value = refresh
    coordinator = _coordinator(hass, **{DSN_1: unit})

    data = await coordinator._async_update_data()

    assert DSN_1 in data
    assert f"Failed to request a refresh for unit {DSN_1}" in caplog.text


async def test_refresh_request_error_is_logged(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """A failing refresh request does not fail the poll."""
    unit = _unit(refreshed=-(REFRESH_MINUTES_INTERVAL + _S))
    unit.async_set_refresh.side_effect = FGLairGeneralException
    coordinator = _coordinator(hass, **{DSN_1: unit})

    data = await coordinator._async_update_data()

    assert DSN_1 in data
    assert "FGLairGeneralException" in caplog.text


def _climate(coordinator: FglairDataUpdateCoordinator, dsn: str) -> FujitsuClimate:
    """Return the climate entity of a unit of the coordinator."""
    return FujitsuClimate(
        fglair_api_client=coordinator.client,
        dsn=dsn,
        region="eu",
        tokenpath=DEFAULT_TOKEN_PATH,
        temperature_offset=DEFAULT_TEMPERATURE_OFFSET,
        hass=coordinator.hass,
        coordinator=coordinator,
    )


async def test_climate_reads_the_coordinator_data(hass: HomeAssistant) -> None:
    """The climate entity takes its state from the coordinator, without polling."""
    unit = MagicMock(spec=SplitAC)
    unit.get_properties.return_value = []
    unit.get_device_name.return_value = {"value": "Living Room"}
    unit.get_fan_speed_desc.return_value = "Auto"
    unit.get_operation_mode_desc.return_value = "heat"
    unit.get_swing_modes_supported.return_value = ""
    unit.vane_vertical_positions.return_value = []
    unit.vane_horizontal_positions.return_value = []
    coordinator = _coordinator(hass, **{DSN_1: unit})
    climate = _climate(coordinator, DSN_1)

    # Not polled yet: nothing to show
    coordinator.data = {}
    climate._update_from_coordinator()
    assert climate.available is False

    now = dt_util.utcnow()
    coordinator.data = {DSN_1: FglairUnitData(now, now - _S, 21.5, 23.0)}
    climate._update_from_coordinator()

    assert climate.available is True
    assert climate.current_temperature == 21.5
    assert climate.target_temperature == 23.0
    assert climate.should_poll is False
