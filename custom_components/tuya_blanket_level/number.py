"""Heat level number entities for Tuya electric blankets."""

import json
import logging
from typing import Any

from tuya_sharing import CustomerDevice, Manager, SharingDeviceListener

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect, dispatcher_send
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    BLANKET_CATEGORY,
    LEVEL_CODE,
    SIGNAL_REFRESH,
    SIGNAL_UPDATE,
    TUYA_DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class _UpdateListener(SharingDeviceListener):
    """Pass Tuya's device updates on to our entities.

    Tuya calls this from its own thread, so it only sends a signal.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    def update_device(
        self,
        device: CustomerDevice,
        updated_status_properties: list[str] | None = None,
        dp_timestamps: dict | None = None,
    ) -> None:
        dispatcher_send(self._hass, SIGNAL_UPDATE.format(device.id))

    def add_device(self, device: CustomerDevice) -> None:
        """New devices appear after Tuya reloads, which reloads us too."""

    def remove_device(self, device_id: str) -> None:
        dispatcher_send(self._hass, SIGNAL_UPDATE.format(device_id))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a level control for each blanket that reports a numeric level."""
    entities: list[BlanketLevelNumber] = []
    for tuya_entry in hass.config_entries.async_entries(TUYA_DOMAIN):
        if tuya_entry.state is not ConfigEntryState.LOADED:
            continue
        manager: Manager = tuya_entry.runtime_data.manager

        listener = _UpdateListener(hass)
        manager.add_device_listener(listener)
        entry.async_on_unload(
            lambda manager=manager, listener=listener: manager.remove_device_listener(
                listener
            )
        )

        devices = dr.async_get(hass)
        for device in manager.device_map.values():
            if device.category == BLANKET_CATEGORY and LEVEL_CODE in device.function:
                # Show the control on the blanket's existing Tuya device page.
                device_entry = devices.async_get_device_by_identifier(
                    (TUYA_DOMAIN, device.id), tuya_entry.entry_id
                )
                entities.append(
                    BlanketLevelNumber(tuya_entry, manager, device, device_entry)
                )

    _LOGGER.debug("Adding %s blanket level control(s)", len(entities))
    async_add_entities(entities)


class BlanketLevelNumber(NumberEntity):
    """The heat level of one blanket controller."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "level"
    _attr_mode = NumberMode.AUTO

    def __init__(
        self,
        tuya_entry: ConfigEntry,
        manager: Manager,
        device: CustomerDevice,
        device_entry: dr.DeviceEntry | None,
    ) -> None:
        """Set up the control from the level's range in the Tuya data."""
        self._tuya_entry = tuya_entry
        self._manager = manager
        self.device_entry = device_entry
        self._device_id = device.id
        spec: dict[str, Any] = json.loads(device.function[LEVEL_CODE].values or "{}")
        self._scale = int(spec.get("scale", 0))
        factor = 10**self._scale
        self._attr_native_min_value = spec.get("min", 1) / factor
        self._attr_native_max_value = spec.get("max", 20) / factor
        self._attr_native_step = spec.get("step", 1) / factor
        self._attr_unique_id = f"{device.id}_{LEVEL_CODE}"

    @property
    def _device(self) -> CustomerDevice | None:
        return self._manager.device_map.get(self._device_id)

    @property
    def available(self) -> bool:
        """Available while Tuya is loaded and the blanket is online."""
        if self._tuya_entry.state is not ConfigEntryState.LOADED:
            return False
        device = self._device
        return bool(device and device.online and LEVEL_CODE in device.status)

    @property
    def native_value(self) -> float | None:
        """Return the level the blanket last reported."""
        device = self._device
        if device is None or (raw := device.status.get(LEVEL_CODE)) is None:
            return None
        return raw / 10**self._scale

    async def async_set_native_value(self, value: float) -> None:
        """Send the new level through Tuya's connection."""
        raw = round(value * 10**self._scale)
        await self.hass.async_add_executor_job(
            self._manager.send_commands,
            self._device_id,
            [{"code": LEVEL_CODE, "value": raw}],
        )

    async def async_added_to_hass(self) -> None:
        """Follow the blanket's reports."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_UPDATE.format(self._device_id),
                self._handle_update,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_REFRESH, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
