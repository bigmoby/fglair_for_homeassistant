"""Device and base entity of an FGLair unit."""

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from pyfujitsugeneral.splitAC import SplitAC, get_prop_from_json

from .const import DOMAIN
from .coordinator import (
    FglairDataUpdateCoordinator,
    FglairUnitData,
    device_is_available,
)

# The FGLair cloud reports this value for a property the model does not support
NOT_SUPPORTED = 65535


def property_value(unit: SplitAC, name: str) -> Any:
    """Return the value of a cloud property, None if missing or not supported."""
    value = get_prop_from_json(name, unit.get_properties()).get("value")
    if value is None or value in (NOT_SUPPORTED, str(NOT_SUPPORTED)):
        return None
    return value


def unit_device_info(unit: SplitAC, dsn: str) -> DeviceInfo:
    """Return the device of a unit, shared by all its entities."""
    name = property_value(unit, "device_name")
    model = property_value(unit, "model_name")
    return DeviceInfo(
        identifiers={(DOMAIN, dsn)},
        manufacturer="Fujitsu General",
        model=str(model) if model else None,
        name=str(name) if name else dsn,
    )


class FglairEntity(CoordinatorEntity[FglairDataUpdateCoordinator]):
    """Entity of an FGLair unit, updated by the coordinator."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: FglairDataUpdateCoordinator, dsn: str, key: str
    ) -> None:
        """Initialize the entity of one unit."""
        super().__init__(coordinator)
        self._dsn = dsn
        self._unit = coordinator.units[dsn]
        self._attr_unique_id = f"{dsn}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = unit_device_info(self._unit, dsn)

    @property
    def unit_data(self) -> FglairUnitData | None:
        """Return the data of the unit from the last poll, if any."""
        return (self.coordinator.data or {}).get(self._dsn)

    @property
    def available(self) -> bool:
        """Available while the data of the unit is fresh, as the climate entity."""
        data = self.unit_data
        return data is not None and device_is_available(
            data.last_poll, data.last_contact
        )
