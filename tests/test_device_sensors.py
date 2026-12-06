"""Device per unit, temperature, diagnostic and cloud connection sensors."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import (
    CONF_PASSWORD,
    CONF_REGION,
    CONF_USERNAME,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pyfujitsugeneral.exceptions import FGLairGeneralException
from pyfujitsugeneral.splitAC import SplitAC
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.fglair_heatpump_controller.binary_sensor import (
    FglairUnitConnectionSensor,
)
from custom_components.fglair_heatpump_controller.const import (
    CONF_TEMPERATURE_OFFSET,
    CONF_TOKENPATH,
    DOMAIN,
)
from custom_components.fglair_heatpump_controller.coordinator import FglairUnitData
from custom_components.fglair_heatpump_controller.entity import property_value
from custom_components.fglair_heatpump_controller.sensor import outdoor_temperature

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

DSN = "AC000W000000001"


def _properties(**overrides: Any) -> list[dict[str, Any]]:
    """Return an FGLair properties payload; None leaves a property out."""
    props: dict[str, Any] = {
        "device_name": "Living Room",
        "model_name": "ASYG09KMTB",
        "operation_mode": 0,
        "adjust_temperature": 220,
        "display_temperature": 7150,
        "outdoor_temperature": 5850,
        "error_code": 0,
        "op_status": 16777216,
        "fan_speed": 0,
        "economy_mode": 0,
        "powerful_mode": 0,
        "min_heat": 0,
        "af_vertical_swing": 0,
        "af_vertical_direction": 1,
        "af_vertical_num_dir": 4,
    }
    props.update(overrides)
    payload = [
        {"property": {"name": name, "value": value, "key": index}}
        for index, (name, value) in enumerate(props.items())
        if value is not None
    ]
    payload.append(
        {
            "property": {
                "name": "refresh",
                "value": 0,
                "key": len(payload),
                "data_updated_at": dt_util.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        }
    )
    return payload


@pytest.fixture
def overrides() -> dict[str, Any]:
    """Property values to change for a test."""
    return {}


@pytest.fixture
def mock_client(overrides: dict[str, Any]) -> Iterator[MagicMock]:
    """Patch the FGLair API client used by the integration."""
    client = MagicMock()
    client.async_authenticate = AsyncMock(return_value="token")
    client.async_get_devices_dsn = AsyncMock(return_value=[DSN])
    client.async_get_device_properties = AsyncMock(
        side_effect=lambda dsn: _properties(**overrides)
    )
    with patch(
        "custom_components.fglair_heatpump_controller.FGLairApiClient",
        return_value=client,
    ):
        yield client


@pytest.fixture
async def config_entry(
    hass: HomeAssistant,
    mock_client: MagicMock,
    enable_custom_integrations: None,
) -> MockConfigEntry:
    """Set up the integration with one unit."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="user@example.com",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "secret",
            CONF_REGION: "eu",
            CONF_TOKENPATH: "token.txt",
            CONF_TEMPERATURE_OFFSET: 0.0,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, entity_id: str) -> str:
    """Return the state of an entity that must exist."""
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


async def test_one_device_per_unit(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """The climate entity and the sensors share one device per unit."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, DSN), config_entry.entry_id
    )
    assert device is not None
    assert device.name == "Living Room"
    assert device.manufacturer == "Fujitsu General"
    assert device.model == "ASYG09KMTB"

    entities = er.async_entries_for_device(entity_registry, device.id)
    assert {entry.unique_id for entry in entities} == {
        f"{DSN}_climate",
        f"{DSN}_indoor_temperature",
        f"{DSN}_outdoor_temperature",
        f"{DSN}_error_code",
        f"{DSN}_op_status",
        f"{DSN}_cloud_connection",
        f"{DSN}_unit_connection",
    }
    # The climate entity keeps its entity ID
    assert hass.states.get("climate.living_room") is not None


@pytest.mark.usefixtures("config_entry")
async def test_sensor_values(hass: HomeAssistant) -> None:
    """Temperatures in degrees C, diagnostics as the unit reports them."""
    assert _state(hass, "sensor.living_room_indoor_temperature") == "21.5"
    assert _state(hass, "sensor.living_room_outdoor_temperature") == "8.5"
    assert _state(hass, "sensor.living_room_error_code") == "0"
    assert _state(hass, "sensor.living_room_operation_status") == "Defrost"
    assert _state(hass, "binary_sensor.living_room_cloud_connection") == STATE_ON
    assert _state(hass, "binary_sensor.living_room_unit_connection") == STATE_ON


@pytest.mark.parametrize(
    "overrides",
    [
        {"outdoor_temperature": None, "error_code": None, "op_status": None},
        {"outdoor_temperature": 65535, "error_code": 65535, "op_status": 65535},
    ],
)
async def test_unsupported_properties_create_no_sensor(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """A property the unit does not report or support gets no sensor."""
    unique_ids = {
        entry.unique_id
        for entry in er.async_entries_for_config_entry(
            entity_registry, config_entry.entry_id
        )
    }
    assert unique_ids == {
        f"{DSN}_climate",
        f"{DSN}_indoor_temperature",
        f"{DSN}_cloud_connection",
        f"{DSN}_unit_connection",
    }


@pytest.mark.parametrize("overrides", [{"device_name": None, "model_name": None}])
async def test_device_without_name_uses_the_dsn(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    config_entry: MockConfigEntry,
) -> None:
    """Without a name the device is named after its DSN."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, DSN), config_entry.entry_id
    )
    assert device is not None
    assert device.name == DSN
    assert device.model is None


@pytest.mark.usefixtures("config_entry")
async def test_cloud_problem(
    hass: HomeAssistant,
    mock_client: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without polls the sensors turn unavailable and the cloud connection off."""
    mock_client.async_get_device_properties.side_effect = FGLairGeneralException
    for _ in range(11):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert _state(hass, "sensor.living_room_indoor_temperature") == STATE_UNAVAILABLE
    assert _state(hass, "sensor.living_room_error_code") == STATE_UNAVAILABLE
    # Reports the problem itself, so it stays available
    assert _state(hass, "binary_sensor.living_room_cloud_connection") == STATE_OFF
    # Without a poll it cannot tell whether the unit still reports
    assert (
        _state(hass, "binary_sensor.living_room_unit_connection") == STATE_UNAVAILABLE
    )

    mock_client.async_get_device_properties.side_effect = lambda dsn: _properties()
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert _state(hass, "sensor.living_room_indoor_temperature") == "21.5"
    assert _state(hass, "binary_sensor.living_room_cloud_connection") == STATE_ON


def _reported(output_at: str) -> list[dict[str, Any]]:
    """Properties with directions: the unit reported at output_at, refresh now."""
    payload = _properties()
    for item in payload:
        prop = item["property"]
        if prop["name"] == "refresh":
            prop["direction"] = "input"
        else:
            prop["direction"] = "output"
            prop["data_updated_at"] = output_at
    return payload


@pytest.mark.usefixtures("config_entry")
async def test_silent_unit(
    hass: HomeAssistant,
    mock_client: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A unit that stops reporting turns the unit connection off.

    The cloud still answers, and the refresh the integration writes keeps
    getting new timestamps: only what the unit writes itself counts.
    """
    silent_since = dt_util.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    mock_client.async_get_device_properties.side_effect = lambda dsn: _reported(
        silent_since
    )
    for _ in range(11):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert _state(hass, "binary_sensor.living_room_cloud_connection") == STATE_ON
    assert _state(hass, "binary_sensor.living_room_unit_connection") == STATE_OFF
    assert _state(hass, "climate.living_room") == STATE_UNAVAILABLE
    assert _state(hass, "sensor.living_room_indoor_temperature") == STATE_UNAVAILABLE

    # The unit reports again
    mock_client.async_get_device_properties.side_effect = lambda dsn: _reported(
        dt_util.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert _state(hass, "binary_sensor.living_room_unit_connection") == STATE_ON
    assert _state(hass, "sensor.living_room_indoor_temperature") == "21.5"


async def test_unit_connection_without_report(hass: HomeAssistant) -> None:
    """Without any report of the unit the state is unknown."""

    coordinator = MagicMock()
    coordinator.units = {DSN: MagicMock(spec=SplitAC)}
    coordinator.units[DSN].get_properties.return_value = []
    sensor = FglairUnitConnectionSensor(coordinator, DSN)
    coordinator.data = {}
    assert sensor.available is False
    assert sensor.is_on is None
    now = dt_util.utcnow()
    coordinator.data = {
        DSN: FglairUnitData(
            last_poll=now,
            last_contact=None,
            current_temperature=None,
            target_temperature=None,
        )
    }
    assert sensor.available is True
    assert sensor.is_on is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (5850, 8.5),
        (5000, 0.0),
        (4500, -5.0),
        (0, None),
        (None, None),
        ("5850", None),
        (True, None),
    ],
)
def test_outdoor_temperature(raw: Any, expected: float | None) -> None:
    """The raw value is (degrees + 50) * 100; 0 means not measured."""
    assert outdoor_temperature(raw) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 0), ("x", "x"), (65535, None), ("65535", None)],
)
def test_property_value(value: Any, expected: Any) -> None:
    """65535 means that the model does not support the property."""
    unit = MagicMock(spec=SplitAC)
    unit.get_properties.return_value = [
        {"property": {"name": "error_code", "value": value, "key": 1}}
    ]
    assert property_value(unit, "error_code") == expected
    assert property_value(unit, "missing") is None
