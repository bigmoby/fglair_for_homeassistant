"""Coordinator: one poll of the FGLair cloud for all units of an account."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.dt import parse_datetime, utcnow
from pyfujitsugeneral.client import FGLairApiClient
from pyfujitsugeneral.exceptions import FGLairGeneralException
from pyfujitsugeneral.splitAC import SplitAC

from .const import (
    DEFAULT_TIMEOUT,
    DOMAIN,
    REFRESH_MINUTES_INTERVAL,
    SCAN_INTERVAL,
    STALE_AFTER,
)

_LOGGER: logging.Logger = logging.getLogger(__package__)


@dataclass(frozen=True)
class FglairUnitData:
    """State of one unit after its last successful poll."""

    last_poll: datetime
    last_contact: datetime | None
    current_temperature: float | None
    target_temperature: float | None


def newest_report(properties: Any) -> datetime | None:
    """Return the last report of the unit: the newest data_updated_at it wrote.

    Every property carries a direction. "output" properties are written by the
    unit itself; "input" properties are written to the unit, among them
    refresh, which the integration writes every few minutes. Their timestamps
    move even when the unit no longer answers, so only output properties count.
    A payload without any direction (older cloud answers) counts all properties.
    """
    items = [
        item["property"]
        for item in (properties if isinstance(properties, list) else [])
        if isinstance(item, dict) and isinstance(item.get("property"), dict)
    ]
    if any("direction" in prop for prop in items):
        items = [prop for prop in items if prop.get("direction") == "output"]
    newest = None
    for prop in items:
        stamp = (
            parse_datetime(str(prop.get("data_updated_at")))
            if prop.get("data_updated_at")
            else None
        )
        if stamp is not None and (newest is None or stamp > newest):
            newest = stamp
    return newest


def device_is_available(
    last_poll: datetime | None, last_contact: datetime | None
) -> bool:
    """Fresh poll AND the unit reported at most STALE_AFTER before that poll."""
    if last_poll is None or utcnow() - last_poll > STALE_AFTER:
        return False
    return last_contact is None or last_poll - last_contact <= STALE_AFTER


class FglairDataUpdateCoordinator(DataUpdateCoordinator[dict[str, FglairUnitData]]):
    """Poll the properties of all units of the account in one place.

    The climate entities do not poll by themselves: they read the units and
    the data of this coordinator.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: FGLairApiClient,
    ) -> None:
        """Initialize."""
        self.client = client
        self.devices: list[str] = []
        self.units: dict[str, SplitAC] = {}

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )

    def set_devices(
        self, devices: list[str], tokenpath: str, temperature_offset: float
    ) -> None:
        """Create one SplitAC per unit, shared with the climate entities."""
        self.devices = devices
        self.units = {
            dsn: SplitAC(dsn, self.client, tokenpath, temperature_offset)
            for dsn in devices
        }

    async def _async_update_data(self) -> dict[str, FglairUnitData]:
        """Poll every unit; a unit that fails keeps the data of its last poll.

        The climate entity turns unavailable when that data gets too old (see
        device_is_available), so a short cloud problem does not flip every unit.
        The poll only fails when no unit has ever been read: after a failed poll
        the coordinator stops notifying the entities, so they could not notice
        that their data gets too old.
        """
        data = dict(self.data or {})
        failed = 0
        for dsn, unit in self.units.items():
            try:
                async with asyncio.timeout(DEFAULT_TIMEOUT):
                    data[dsn] = await self._async_update_unit(dsn, unit, data.get(dsn))
            except (FGLairGeneralException, TimeoutError) as exception:
                failed += 1
                _LOGGER.warning("Failed to update unit %s: %s", dsn, exception)

        if self.units and failed == len(self.units) and not data:
            raise UpdateFailed("No unit could be read from the FGLair cloud")
        return data

    async def _async_update_unit(
        self, dsn: str, unit: SplitAC, previous: FglairUnitData | None
    ) -> FglairUnitData:
        """Fetch the properties of one unit and the values read from them."""
        properties = await unit.async_update_properties()

        # These may ask the cloud for the property history: on failure keep the
        # value of the previous poll.
        current_temperature = previous.current_temperature if previous else None
        try:
            current_temperature = await unit.async_get_display_temperature_degree()
        except FGLairGeneralException as exception:
            _LOGGER.debug("Failed to read the display temperature: %s", exception)

        target_temperature = previous.target_temperature if previous else None
        try:
            target_temperature = await unit.async_get_adjust_temperature_degree()
        except FGLairGeneralException as exception:
            _LOGGER.debug("Failed to read the target temperature: %s", exception)

        await self._async_request_refresh_if_old(dsn, unit)

        return FglairUnitData(
            last_poll=utcnow(),
            last_contact=newest_report(properties),
            current_temperature=current_temperature,
            target_temperature=target_temperature,
        )

    async def _async_request_refresh_if_old(self, dsn: str, unit: SplitAC) -> None:
        """Ask the unit to report its display temperature again, if it is old."""
        try:
            # pyfujitsugeneral types get_refresh() as dict[str, int], but
            # data_updated_at is an ISO timestamp string.
            refreshed_at = datetime.strptime(
                str(unit.get_refresh()["data_updated_at"]), "%Y-%m-%dT%H:%M:%S%z"
            )
            _LOGGER.debug("Last refreshed update date [%s]", refreshed_at)
            if utcnow() > refreshed_at + REFRESH_MINUTES_INTERVAL:
                _LOGGER.debug("display_temperature will be refreshed in async mode")
                await unit.async_set_refresh(1)
        except (FGLairGeneralException, KeyError, TypeError, ValueError) as ex:
            # Timeout or cloud/login error: one line instead of a traceback - it is
            # retried with the next poll.
            _LOGGER.warning(
                "Failed to request a refresh for unit %s: %s: %s",
                dsn,
                type(ex).__name__,
                ex,
            )
