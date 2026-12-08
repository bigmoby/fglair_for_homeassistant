"""After a command, Home Assistant shows the new values at once.

These tests use the real SplitAC of pyfujitsugeneral (no mock) with a fake
cloud that, like the real one, keeps the values written to the unit.
"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.climate import (
    ATTR_FAN_MODE,
    ATTR_HVAC_MODE,
    ATTR_PRESET_MODE,
    ATTR_SWING_MODE,
    DOMAIN as CLIMATE_DOMAIN,
    FAN_HIGH,
    PRESET_BOOST,
    PRESET_ECO,
    SERVICE_SET_FAN_MODE,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_PRESET_MODE,
    SERVICE_SET_SWING_MODE,
    SERVICE_SET_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    HVACMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    CONF_PASSWORD,
    CONF_REGION,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.fglair_heatpump_controller.const import (
    CONF_TEMPERATURE_OFFSET,
    CONF_TOKENPATH,
    DOMAIN,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

DSN = "AC000W000000001"
ALL_CAPABILITIES = (1 << 19) - 1


class FakeCloud:
    """The FGLair cloud of one unit: it keeps the values written to it."""

    def __init__(self) -> None:
        """Start with a unit in heat mode at 22 degrees."""
        names = {
            "device_name": "Living Room",
            "device_capabilities": ALL_CAPABILITIES,
            "operation_mode": 6,
            "adjust_temperature": 220,
            "display_temperature": 7150,
            "fan_speed": 2,
            "economy_mode": 0,
            "powerful_mode": 0,
            "min_heat": 0,
            "outdoor_low_noise": 0,
            "af_vertical_swing": 0,
            "af_vertical_direction": 2,
            "af_vertical_num_dir": 4,
            "af_horizontal_swing": 0,
            "af_horizontal_direction": 3,
            "af_horizontal_num_dir": 5,
            "op_status": 0,
        }
        self.props: dict[str, dict[str, Any]] = {
            name: {"key": key, "value": value}
            for key, (name, value) in enumerate(names.items(), start=1)
        }
        self.props["refresh"] = {"key": 99, "value": 0}
        self.history: dict[int, list[int]] = {self.props["operation_mode"]["key"]: [6]}
        self.reads = 0
        self.writes: list[tuple[int, Any]] = []

    async def get_properties(self, dsn: str) -> list[dict[str, Any]]:
        """Answer a read of all the properties of the unit."""
        self.reads += 1
        stamp = dt_util.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        return [
            {
                "property": {
                    "name": name,
                    "key": prop["key"],
                    "value": prop["value"],
                    "data_updated_at": stamp,
                }
            }
            for name, prop in self.props.items()
        ]

    async def set_property(self, key: int, value: Any) -> None:
        """Keep a written value, as the cloud does."""
        self.writes.append((key, value))
        stored = int(float(str(value)))  # the cloud stores integers
        for prop in self.props.values():
            if prop["key"] == key:
                prop["value"] = stored
        self.history.setdefault(key, []).append(stored)

    async def get_history(self, key: int) -> list[dict[str, Any]]:
        """Answer the history of a property, oldest first."""
        return [{"datapoint": {"value": v}} for v in self.history.get(key, [])]


@pytest.fixture
def cloud() -> Iterator[FakeCloud]:
    """Patch the FGLair API client with the fake cloud."""
    fake = FakeCloud()
    client = MagicMock()
    client.async_authenticate = AsyncMock(return_value="token")
    client.async_get_devices_dsn = AsyncMock(return_value=[DSN])
    client.async_get_device_properties = AsyncMock(side_effect=fake.get_properties)
    client.async_set_device_property = AsyncMock(side_effect=fake.set_property)
    client.async_get_device_property = AsyncMock(side_effect=fake.get_history)
    with patch(
        "custom_components.fglair_heatpump_controller.FGLairApiClient",
        return_value=client,
    ):
        yield fake


@pytest.fixture
async def entity_id(hass: HomeAssistant, cloud: FakeCloud) -> str:
    """Set up the integration and return the climate entity."""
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
    [climate] = hass.states.async_entity_ids(CLIMATE_DOMAIN)
    return climate


async def _call(
    hass: HomeAssistant, entity_id: str, service: str, **data: Any
) -> State:
    await hass.services.async_call(
        CLIMATE_DOMAIN, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    return state


COMMANDS = [
    (SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: HVACMode.COOL}, "state", HVACMode.COOL),
    (SERVICE_TURN_OFF, {}, "state", HVACMode.OFF),
    (SERVICE_SET_TEMPERATURE, {ATTR_TEMPERATURE: 24}, ATTR_TEMPERATURE, 24),
    (SERVICE_SET_FAN_MODE, {ATTR_FAN_MODE: FAN_HIGH}, ATTR_FAN_MODE, FAN_HIGH),
    (
        SERVICE_SET_PRESET_MODE,
        {ATTR_PRESET_MODE: PRESET_ECO},
        ATTR_PRESET_MODE,
        PRESET_ECO,
    ),
    (
        SERVICE_SET_PRESET_MODE,
        {ATTR_PRESET_MODE: PRESET_BOOST},
        ATTR_PRESET_MODE,
        PRESET_BOOST,
    ),
    (
        SERVICE_SET_SWING_MODE,
        {ATTR_SWING_MODE: "Vertical_1"},
        ATTR_SWING_MODE,
        "Vertical_1",
    ),
]


@pytest.mark.parametrize("command", COMMANDS)
async def test_state_after_a_command(
    hass: HomeAssistant,
    entity_id: str,
    cloud: FakeCloud,
    command: tuple[str, dict[str, Any], str, Any],
) -> None:
    """The new value is shown as soon as the command returns."""
    service, data, attribute, expected = command
    reads = cloud.reads

    state = await _call(hass, entity_id, service, **data)

    shown = state.state if attribute == "state" else state.attributes.get(attribute)
    assert shown == expected
    assert cloud.reads == reads + 1  # the coordinator refresh only


async def test_state_after_commands_in_a_row(
    hass: HomeAssistant, entity_id: str, cloud: FakeCloud
) -> None:
    """Commands in a row are shown at once, also within the refresh debounce.

    The coordinator refresh after a command is debounced (10 s): the commands
    that follow within that time must not wait for it to be shown.
    """
    state = await _call(hass, entity_id, SERVICE_SET_HVAC_MODE, hvac_mode="cool")
    assert state.state == HVACMode.COOL

    state = await _call(hass, entity_id, SERVICE_SET_TEMPERATURE, temperature=19)
    assert (state.state, state.attributes[ATTR_TEMPERATURE]) == (HVACMode.COOL, 19)

    state = await _call(hass, entity_id, SERVICE_SET_FAN_MODE, fan_mode=FAN_HIGH)
    assert state.attributes[ATTR_FAN_MODE] == FAN_HIGH

    state = await _call(
        hass, entity_id, SERVICE_SET_PRESET_MODE, preset_mode=PRESET_ECO
    )
    assert state.attributes[ATTR_PRESET_MODE] == PRESET_ECO

    state = await _call(hass, entity_id, SERVICE_TURN_OFF)
    assert state.state == HVACMode.OFF

    state = await _call(hass, entity_id, SERVICE_TURN_ON)
    assert (state.state, state.attributes[ATTR_TEMPERATURE]) == (HVACMode.COOL, 19)

    # The debounced refresh confirms the same values from the cloud
    reads = cloud.reads
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await hass.async_block_till_done()
    assert cloud.reads == reads + 1
    state = hass.states.get(entity_id)
    assert state is not None
    assert (state.state, state.attributes[ATTR_TEMPERATURE]) == (HVACMode.COOL, 19)
    assert state.attributes[ATTR_PRESET_MODE] == PRESET_ECO
