"""Cloud connection and unit connection of FGLair units."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.dt import utcnow

from .const import DOMAIN, STALE_AFTER
from .coordinator import FglairDataUpdateCoordinator
from .entity import FglairEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create a cloud connection and a unit connection sensor per unit."""
    coordinator: FglairDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        sensor(coordinator, dsn)
        for dsn in coordinator.units
        for sensor in (FglairCloudConnectionSensor, FglairUnitConnectionSensor)
    )


class FglairCloudConnectionSensor(FglairEntity, BinarySensorEntity):
    """On while Home Assistant can read the unit from the FGLair cloud.

    Off means a cloud or login problem: it says nothing about the unit itself.
    """

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: FglairDataUpdateCoordinator, dsn: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, dsn, "cloud_connection")

    @property
    def available(self) -> bool:
        """Always available: it reports the connection problems itself."""
        return True

    @property
    def is_on(self) -> bool:
        """Return True if the last successful poll of the unit is recent."""
        data = self.unit_data
        return data is not None and utcnow() - data.last_poll <= STALE_AFTER


class FglairUnitConnectionSensor(FglairEntity, BinarySensorEntity):
    """On while the unit itself keeps reporting to the FGLair cloud.

    Only the properties the unit writes count (see newest_report), so the
    refresh requests of the integration do not keep it on. It needs a recent
    poll to know: without one it is unavailable, and Cloud connection is off.
    """

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: FglairDataUpdateCoordinator, dsn: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, dsn, "unit_connection")

    @property
    def available(self) -> bool:
        """Available while the poll is fresh, also when the unit went silent."""
        data = self.unit_data
        return data is not None and utcnow() - data.last_poll <= STALE_AFTER

    @property
    def is_on(self) -> bool | None:
        """Return True if the unit reported at most STALE_AFTER before the poll."""
        data = self.unit_data
        if data is None or data.last_contact is None:
            return None
        return data.last_poll - data.last_contact <= STALE_AFTER
