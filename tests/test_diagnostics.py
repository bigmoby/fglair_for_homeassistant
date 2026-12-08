"""Diagnostics download with the raw cloud properties."""

from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import CONF_PASSWORD, CONF_REGION, CONF_TOKEN, CONF_USERNAME
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fglair_heatpump_controller.const import (
    CONF_TEMPERATURE_OFFSET,
    CONF_TOKENPATH,
    DOMAIN,
)
from custom_components.fglair_heatpump_controller.diagnostics import (
    REDACTED,
    async_get_config_entry_diagnostics,
)
from tests.test_device_sensors import _properties as unit_properties

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

DSN = "AC000W000000001"


def _properties() -> list[Any]:
    """Return an FGLair properties payload with a few sensitive values."""
    payload = unit_properties()
    for item in payload:
        prop = item["property"]
        prop["direction"] = "input" if prop["name"] == "refresh" else "output"
        if prop["name"] == "device_name":
            prop.update(
                base_type="string",
                data_updated_at="2026-12-06T10:00:00Z",
                device_key=123456,
            )
    for name, value in (
        ("building_name", "Home"),
        ("wifi_ssid", "MyNetwork"),
        ("ap_list", "MyNeighboursNetwork"),
        ("mcu_firmware_version", "1.2.3"),
        ("ap_id", 42),
    ):
        payload.append(
            {
                "property": {
                    "name": name,
                    "value": value,
                    "direction": "input",
                    "key": len(payload),
                }
            }
        )
    return payload


@pytest.fixture
def mock_client() -> Iterator[MagicMock]:
    """Patch the FGLair API client used by the integration."""
    client = MagicMock()
    client.async_authenticate = AsyncMock(return_value="token")
    client.async_get_devices_dsn = AsyncMock(return_value=[DSN])
    client.async_get_device_properties = AsyncMock(
        side_effect=lambda dsn: _properties()
    )
    with patch(
        "custom_components.fglair_heatpump_controller.FGLairApiClient",
        return_value=client,
    ):
        yield client


async def test_diagnostics(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """The properties of every unit, without login, serial or personal values."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="user@example.com",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "secret",
            CONF_REGION: "eu",
            CONF_TOKENPATH: "token.txt",
            CONF_TEMPERATURE_OFFSET: 0.0,
            CONF_TOKEN: "access-token",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["entry"]["data"] == {
        CONF_USERNAME: REDACTED,
        CONF_PASSWORD: REDACTED,
        CONF_REGION: "eu",
        CONF_TOKENPATH: REDACTED,
        CONF_TEMPERATURE_OFFSET: 0.0,
        CONF_TOKEN: REDACTED,
    }
    assert diag["last_update_success"] is True
    assert DSN not in str(diag)
    assert "secret" not in str(diag)
    [unit] = diag["units"]
    assert unit["unit"] == 1
    assert unit["last_poll_data"]["current_temperature"] is not None
    props = {prop["name"]: prop for prop in unit["properties"]}
    assert list(props) == sorted(props)
    assert props["device_name"] == {
        "name": "device_name",
        "base_type": "string",
        "direction": "output",
        "data_updated_at": "2026-12-06T10:00:00Z",
        "value": REDACTED,
    }
    assert props["building_name"]["value"] == REDACTED
    assert props["wifi_ssid"]["value"] == REDACTED
    assert props["model_name"]["value"] == "ASYG09KMTB"
    # Text is redacted unless it describes the hardware; numbers are kept
    assert props["ap_list"]["value"] == REDACTED
    assert props["mcu_firmware_version"]["value"] == "1.2.3"
    assert props["ap_id"]["value"] == 42
    assert props["operation_mode"] == {
        "name": "operation_mode",
        "direction": "output",
        "value": 0,
    }
    for value in (
        "Living Room",
        "Home",
        "MyNetwork",
        "MyNeighboursNetwork",
        "123456",
        "access-token",
    ):
        assert value not in str(diag)


async def test_diagnostics_before_the_first_poll(hass: HomeAssistant) -> None:
    """A unit without poll data yet is listed with its properties only."""
    coordinator = MagicMock()
    coordinator.units = {DSN: MagicMock()}
    coordinator.units[DSN].get_properties.return_value = [
        "garbage",
        {"property": 1},
    ]
    coordinator.data = None
    coordinator.last_update_success = False
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_REGION: "eu"})
    hass.data[DOMAIN] = {entry.entry_id: coordinator}

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["units"] == [{"unit": 1, "last_poll_data": None, "properties": []}]
    assert diag["entry"] == {"data": {CONF_REGION: "eu"}, "options": {}}
