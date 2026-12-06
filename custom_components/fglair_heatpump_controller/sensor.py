"""Temperature and diagnostic sensors of FGLair units."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import FglairDataUpdateCoordinator
from .entity import FglairEntity, property_value


def outdoor_temperature(raw: object) -> float | None:
    """Convert the raw outdoor temperature ((degrees + 50) * 100) to degrees C.

    0 and missing values mean that the unit does not measure it.
    """
    if not isinstance(raw, int | float) or isinstance(raw, bool) or raw == 0:
        return None
    return round((raw - 5000) / 100, 1)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the sensors a unit supports, after the first poll."""
    coordinator: FglairDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[SensorEntity] = []
    for dsn, unit in coordinator.units.items():
        entities.append(FglairIndoorTemperatureSensor(coordinator, dsn))
        if outdoor_temperature(property_value(unit, "outdoor_temperature")) is not None:
            entities.append(FglairOutdoorTemperatureSensor(coordinator, dsn))
        if property_value(unit, "error_code") is not None:
            entities.append(FglairErrorCodeSensor(coordinator, dsn))
        if property_value(unit, "op_status") is not None:
            entities.append(FglairOperationStatusSensor(coordinator, dsn))

    async_add_entities(entities)


class _TemperatureSensor(FglairEntity, SensorEntity):
    """Temperature measured by a unit."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1


class FglairIndoorTemperatureSensor(_TemperatureSensor):
    """Indoor temperature, as shown by the climate entity."""

    def __init__(self, coordinator: FglairDataUpdateCoordinator, dsn: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, dsn, "indoor_temperature")

    @property
    def native_value(self) -> float | None:
        """Return the indoor temperature."""
        data = self.unit_data
        return data.current_temperature if data else None


class FglairOutdoorTemperatureSensor(_TemperatureSensor):
    """Outdoor temperature, for units that measure it."""

    def __init__(self, coordinator: FglairDataUpdateCoordinator, dsn: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, dsn, "outdoor_temperature")

    @property
    def native_value(self) -> float | None:
        """Return the outdoor temperature."""
        return outdoor_temperature(property_value(self._unit, "outdoor_temperature"))


class FglairErrorCodeSensor(FglairEntity, SensorEntity):
    """Error code reported by the unit."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: FglairDataUpdateCoordinator, dsn: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, dsn, "error_code")

    @property
    def native_value(self) -> str | None:
        """Return the error code as the unit reports it."""
        value = property_value(self._unit, "error_code")
        return None if value is None else str(value)


class FglairOperationStatusSensor(FglairEntity, SensorEntity):
    """Operation status of the unit (normal, defrost)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: FglairDataUpdateCoordinator, dsn: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, dsn, "op_status")

    @property
    def native_value(self) -> str | None:
        """Return the operation status."""
        return self._unit.get_op_status_desc()
