"""Diagnostics download: the raw cloud properties of every unit.

The properties are not entities: they are only collected when a user downloads
the diagnostics, for troubleshooting. Values that can identify the user or their
home (names given in the app, network data) and the login are redacted, and the
units are numbered instead of named by their serial number (DSN).
"""

from dataclasses import asdict
import re
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_TOKEN, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_TOKENPATH, DOMAIN
from .coordinator import FglairDataUpdateCoordinator

REDACTED = "**REDACTED**"

TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_TOKEN, CONF_TOKENPATH}

# Fields of a cloud property that are copied; anything else is left out
PROPERTY_FIELDS = (
    "name",
    "display_name",
    "base_type",
    "direction",
    "read_only",
    "data_updated_at",
    "value",
)

# Properties whose value is redacted: names given in the app, network and
# location data, keys
SENSITIVE_PROPERTY = re.compile(
    r"name|ssid|(^|_)(mac|ip|lat|lon|latitude|longitude)(_|$)|address|location"
    r"|key|token|serial|dsn",
)

# Text values are redacted too, unless they describe the hardware: names, network
# data and the like are text, while the state of a unit is made of numbers
SAFE_TEXT_PROPERTY = re.compile(r"model|version|firmware")


def _is_sensitive(name: str, prop: dict[str, Any]) -> bool:
    """Return True if the value of a property must not leave Home Assistant."""
    if SAFE_TEXT_PROPERTY.search(name):
        return False
    is_text = prop.get("base_type") == "string" or isinstance(prop.get("value"), str)
    return is_text or SENSITIVE_PROPERTY.search(name) is not None


def _property(prop: dict[str, Any]) -> dict[str, Any]:
    """Return the fields of one cloud property, with a sensitive value redacted."""
    out = {field: prop[field] for field in PROPERTY_FIELDS if field in prop}
    if "value" in out and _is_sensitive(str(prop.get("name") or ""), prop):
        out["value"] = REDACTED
    return out


def _properties(properties: Any) -> list[dict[str, Any]]:
    """Return the cloud properties of a unit, sorted by name."""
    items = [
        _property(item["property"])
        for item in (properties if isinstance(properties, list) else [])
        if isinstance(item, dict) and isinstance(item.get("property"), dict)
    ]
    return sorted(items, key=lambda prop: str(prop.get("name") or ""))


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return the diagnostics of a config entry."""
    coordinator: FglairDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    units = []
    for number, (dsn, unit) in enumerate(coordinator.units.items(), start=1):
        data = (coordinator.data or {}).get(dsn)
        units.append(
            {
                "unit": number,
                "last_poll_data": asdict(data) if data is not None else None,
                "properties": _properties(unit.get_properties()),
            }
        )
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "last_update_success": coordinator.last_update_success,
        "units": units,
    }
