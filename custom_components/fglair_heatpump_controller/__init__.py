"""Custom integration to integrate FGLair Home Assistant Integration
with Home Assistant.
"""

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_REGION, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util.hass_dict import HassKey
from pyfujitsugeneral.client import FGLairApiClient, LoginThrottle
from pyfujitsugeneral.exceptions import FGLairGeneralException

from .const import (
    CONF_TEMPERATURE_OFFSET,
    CONF_TOKENPATH,
    DEFAULT_TEMPERATURE_OFFSET,
    DEFAULT_TIMEOUT,
    DEFAULT_TOKEN_PATH,
    DOMAIN,
    PLATFORMS,
    STARTUP_MESSAGE,
)
from .coordinator import FglairDataUpdateCoordinator

__all__ = ["FglairDataUpdateCoordinator"]

_LOGGER: logging.Logger = logging.getLogger(__package__)

# The login throttle of each account (username), for all the clients created for it
LOGIN_THROTTLES: HassKey[dict[str, LoginThrottle]] = HassKey(
    f"{DOMAIN}_login_throttles"
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Establish connection with FGLair."""

    if hass.data.get(DOMAIN) is None:
        hass.data.setdefault(DOMAIN, {})
        _LOGGER.info(STARTUP_MESSAGE)

    username: str = entry.data[CONF_USERNAME]
    password: str = entry.data[CONF_PASSWORD]
    region: str = entry.data[CONF_REGION]
    tokenpath = entry.data.get(CONF_TOKENPATH, DEFAULT_TOKEN_PATH)

    # One client shared by the background poll and the climate platform. The stored
    # token (file tokenpath) is used first; a new login only happens when the cloud
    # refuses it. The FGLair cloud answers many logins in a row with 401 and then
    # stays locked for minutes: the library logs in one at a time and waits after a
    # failed login. The account's throttle outlives this client, so the client of the
    # next setup retry (or reload) keeps waiting instead of logging in again. If the
    # setup fails, the integration reports "not ready" and Home Assistant retries by
    # itself with a growing interval.
    throttle = hass.data.setdefault(LOGIN_THROTTLES, {}).setdefault(
        str(username), LoginThrottle()
    )
    client = FGLairApiClient(
        username,
        password,
        region,
        tokenpath,
        async_get_clientsession(hass),
        login_throttle=throttle,
    )
    try:
        async with asyncio.timeout(DEFAULT_TIMEOUT):
            devices = await client.async_get_devices_dsn()
    except (FGLairGeneralException, TimeoutError) as exception:
        raise ConfigEntryNotReady(
            f"FGLair cloud not reachable or login failed ({exception})"
        ) from exception

    coordinator = FglairDataUpdateCoordinator(hass, client=client)
    coordinator.set_devices(
        devices,
        tokenpath,
        entry.data.get(CONF_TEMPERATURE_OFFSET, DEFAULT_TEMPERATURE_OFFSET),
    )
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload FGLair config."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
