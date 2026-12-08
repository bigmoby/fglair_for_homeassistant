"""Logins: one throttle per account, shared by every client of the account.

The library logs in one at a time and waits after a failed login (2, 4, 8 ...
up to 30 minutes). The integration creates a new client at every setup retry
or reload, and gives all of them the account's throttle, so a new client keeps
waiting instead of logging in again.
"""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_REGION, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pyfujitsugeneral import client as library_client
from pyfujitsugeneral.client import LoginThrottle
from pyfujitsugeneral.exceptions import FGLairGeneralException
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fglair_heatpump_controller import LOGIN_THROTTLES
from custom_components.fglair_heatpump_controller.const import (
    CONF_TEMPERATURE_OFFSET,
    CONF_TOKENPATH,
    DOMAIN,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

ACCOUNT = "user@example.com"
DSN = "AC000W000000001"
SIGN_IN = "https://user-field-eu.aylanetworks.com/users/sign_in.json"
DEVICES = "https://ads-field-eu.aylanetworks.com/apiv1/devices.json"
PROPERTIES = f"https://ads-field-eu.aylanetworks.com/apiv1/dsns/{DSN}/properties.json"


def _entry(hass: HomeAssistant, tmp_path: Path, account: str = ACCOUNT) -> Any:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=account,
        data={
            CONF_USERNAME: account,
            CONF_PASSWORD: "secret",
            CONF_REGION: "eu",
            CONF_TOKENPATH: str(tmp_path / f"{account}.token"),
            CONF_TEMPERATURE_OFFSET: 0.0,
        },
    )
    entry.add_to_hass(hass)
    return entry


# --- the throttle given to the clients -----------------------------------------


@pytest.fixture
def client_factory() -> Iterator[MagicMock]:
    """Patch the client class; the device list is not available."""
    client = MagicMock()
    client.async_get_devices_dsn = AsyncMock(side_effect=FGLairGeneralException)
    with patch(
        "custom_components.fglair_heatpump_controller.FGLairApiClient",
        return_value=client,
    ) as factory:
        yield factory


async def test_setup_not_ready_without_device_list(
    hass: HomeAssistant, tmp_path: Path, client_factory: MagicMock
) -> None:
    """Device list not available (cloud or login problem): setup is retried later."""
    entry = _entry(hass, tmp_path)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.entry_id not in hass.data.get(DOMAIN, {})
    client_factory.assert_called_once()
    throttle = client_factory.call_args.kwargs["login_throttle"]
    assert hass.data[LOGIN_THROTTLES] == {ACCOUNT: throttle}


async def test_every_client_of_an_account_gets_its_throttle(
    hass: HomeAssistant, tmp_path: Path, client_factory: MagicMock
) -> None:
    """Setup retries of an account share one throttle; accounts have their own."""
    entry = _entry(hass, tmp_path)
    other = _entry(hass, tmp_path, "other@example.com")

    await hass.config_entries.async_setup(entry.entry_id)  # sets up both entries
    await hass.config_entries.async_reload(entry.entry_id)  # a retry
    await hass.async_block_till_done()

    throttles: dict[str, list[Any]] = {}
    for call in client_factory.call_args_list:
        throttles.setdefault(call.args[0], []).append(call.kwargs["login_throttle"])
    first, retry = throttles[ACCOUNT]
    [other_account] = throttles[other.data[CONF_USERNAME]]
    assert isinstance(first, LoginThrottle)
    assert retry is first
    assert other_account is not first


# --- with the real client of the library ---------------------------------------


class _Response:
    def __init__(self, status: int, payload: Any) -> None:
        self.status = status
        self._payload = payload

    async def __aenter__(self) -> _Response:
        await asyncio.sleep(0)
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise aiohttp.ClientResponseError(MagicMock(), (), status=self.status)

    async def json(self) -> Any:
        return self._payload


class FakeCloud:
    """An aiohttp session of the FGLair cloud: it accepts the tokens it gave."""

    def __init__(self) -> None:
        """Accept logins; no token given yet."""
        self.logins_accepted = True
        self.tokens: set[str] = set()
        self.logins = 0

    def post(self, url: str, headers: dict[str, str], data: str) -> _Response:
        """Answer a login: a new token, or 401 when logins are refused."""
        assert url == SIGN_IN
        self.logins += 1
        if not self.logins_accepted:
            return _Response(401, None)
        token = f"token-{self.logins}"
        self.tokens.add(token)
        return _Response(200, {"access_token": token})

    def get(self, url: str, headers: dict[str, str]) -> _Response:
        """Answer a request: 401 for a token the cloud did not give."""
        token = headers.get("Authorization", "").removeprefix("auth_token ")
        if token not in self.tokens:
            return _Response(401, None)
        if url == DEVICES:
            return _Response(200, [{"device": {"dsn": DSN}}])
        assert url == PROPERTIES
        return _Response(
            200,
            [{"property": {"name": "operation_mode", "key": 1, "value": 0}}],
        )


@pytest.fixture
def clock() -> Iterator[SimpleNamespace]:
    """Control time.monotonic of the library only (not of Home Assistant)."""
    fake = SimpleNamespace(now=1000.0)
    with patch.object(
        library_client, "time", SimpleNamespace(monotonic=lambda: fake.now)
    ):
        yield fake


@pytest.fixture
def cloud() -> Iterator[FakeCloud]:
    """Give the integration the fake cloud as its aiohttp session."""
    fake = FakeCloud()
    with patch(
        "custom_components.fglair_heatpump_controller.async_get_clientsession",
        return_value=fake,
    ):
        yield fake


async def test_setup_retry_waits_after_a_failed_login(
    hass: HomeAssistant,
    tmp_path: Path,
    cloud: FakeCloud,
    clock: SimpleNamespace,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """After a failed login, the client of the next setup does not log in.

    It logs in again only after the wait (2 minutes after the first failure).
    """
    caplog.set_level("INFO")
    entry = _entry(hass, tmp_path)
    cloud.logins_accepted = False

    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert cloud.logins == 1

    # A retry within the wait: a new client, no login
    clock.now += 119
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert cloud.logins == 1

    # After the wait the cloud accepts the login again
    clock.now += 2
    cloud.logins_accepted = True
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert cloud.logins == 2
    assert "FGLair login successful again" in caplog.text
    assert hass.data[LOGIN_THROTTLES][ACCOUNT].backoff == 0

    assert await hass.config_entries.async_unload(entry.entry_id)
