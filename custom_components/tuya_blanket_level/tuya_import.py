"""Read each blanket's id, name, local key and data point map from Tuya.

The Tuya integration already downloads this from the Smart Life cloud. We copy
it into our own config entry, inside Home Assistant, so the blankets work
locally even when Tuya can't load (no internet). The key never leaves Home
Assistant.
"""

import json
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import (
    BLANKET_CATEGORY,
    CODE_LEVEL,
    CODE_POWER,
    CONF_DPS,
    CONF_LEVEL_RANGE,
    CONF_LOCAL_KEY,
    CONF_NAME,
    CONF_PRODUCT_ID,
    CONF_PRODUCT_NAME,
    KNOWN_CODES,
    PRODUCT_EXTRA_DPS,
    TUYA_DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_LEVEL_RANGE = {"min": 1, "max": 20, "step": 1, "scale": 0}


def tuya_devices(hass: HomeAssistant) -> dict[str, Any]:
    """Every device of every loaded Tuya entry, by id."""
    devices: dict[str, Any] = {}
    for tuya_entry in hass.config_entries.async_entries(TUYA_DOMAIN):
        if tuya_entry.state is not ConfigEntryState.LOADED:
            continue
        manager = getattr(getattr(tuya_entry, "runtime_data", None), "manager", None)
        if manager is None:
            continue
        devices.update(manager.device_map)
    return devices


def blankets_from_tuya(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """The blankets Tuya knows, described for our config entry."""
    found: dict[str, dict[str, Any]] = {}
    for device_id, device in tuya_devices(hass).items():
        if getattr(device, "category", None) != BLANKET_CATEGORY:
            continue
        if (described := describe(device)) is not None:
            found[device_id] = described
    return found


def local_key_from_tuya(hass: HomeAssistant, device_id: str) -> str | None:
    """The local key Tuya has now for one device, if Tuya is loaded."""
    device = tuya_devices(hass).get(device_id)
    return getattr(device, "local_key", None) or None


def describe(device: Any) -> dict[str, Any] | None:
    """Our record for one Tuya blanket, or None if it can't work locally."""
    local_key = getattr(device, "local_key", None)
    if not local_key:
        _LOGGER.warning("%s has no local key in Tuya; skipping it", device.name)
        return None
    dps: dict[str, int] = {}
    for dp_id, info in (getattr(device, "local_strategy", None) or {}).items():
        if (code := info.get("status_code")) in KNOWN_CODES:
            dps[code] = int(dp_id)
    if CODE_POWER not in dps:
        _LOGGER.warning(
            "%s does not list its data points for local control; skipping it",
            device.name,
        )
        return None

    level_range = dict(DEFAULT_LEVEL_RANGE)
    spec = device.function.get(CODE_LEVEL) or device.status_range.get(CODE_LEVEL)
    if spec is not None:
        try:
            values = json.loads(spec.values or "{}")
        except ValueError:
            values = {}
        for key in level_range:
            if isinstance(values.get(key), int):
                level_range[key] = values[key]

    return with_product_extras(
        {
            CONF_NAME: device.name,
            CONF_LOCAL_KEY: local_key,
            CONF_PRODUCT_ID: getattr(device, "product_id", None),
            CONF_PRODUCT_NAME: getattr(device, "product_name", None),
            CONF_DPS: dps,
            CONF_LEVEL_RANGE: level_range,
        }
    )


def with_product_extras(data: dict[str, Any]) -> dict[str, Any]:
    """Add the data points Tuya's spec leaves out for this product, if we know them.

    Codes Tuya does list keep Tuya's numbers.
    """
    extra = PRODUCT_EXTRA_DPS.get(data.get(CONF_PRODUCT_ID) or "")
    if not extra:
        return data
    return {**data, CONF_DPS: {**extra, **data[CONF_DPS]}}
