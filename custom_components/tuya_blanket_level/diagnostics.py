"""Diagnostics for Tuya Blanket Local. Local keys are never included."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import BlanketConfigEntry
from .const import CONF_LOCAL_KEY

TO_REDACT = {CONF_LOCAL_KEY}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BlanketConfigEntry
) -> dict[str, Any]:
    """Each controller's address, connection and last reported values."""
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "controllers": {
            device_id: {
                "name": link.name,
                "host": link.host,
                "connected": link.connected,
                "connected_since": link.connected_since,
                "last_error": link.last_error,
                "dp_ids": link.dp_ids,
                "values": link.values,
            }
            for device_id, link in entry.runtime_data.items()
        },
    }
