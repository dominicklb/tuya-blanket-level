"""Base entity for one value of one blanket controller."""

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .link import BlanketLink


class BlanketEntity(Entity):
    """Shows one data point of a controller and follows its reports."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, link: BlanketLink, code: str, translation_key: str) -> None:
        """Set up the entity for the data point named ``code``."""
        self._link = link
        self._code = code
        self._dp = str(link.dp_ids[code])
        self._attr_translation_key = translation_key
        # The level keeps the unique id it had in version 0.1, so its entity id
        # and history carry over.
        self._attr_unique_id = f"{link.device_id}_{code}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, link.device_id)},
            name=link.name,
            manufacturer="Tuya",
            model=link.product_name,
            model_id=link.product_id,
        )

    @property
    def available(self) -> bool:
        """Available while connected and the controller has reported this value."""
        return self._link.connected and self._dp in self._link.values

    @property
    def _value(self) -> Any:
        return self._link.values.get(self._dp)

    async def async_added_to_hass(self) -> None:
        """Follow the controller's reports."""
        self.async_on_remove(self._link.add_listener(self.async_write_ha_state))
