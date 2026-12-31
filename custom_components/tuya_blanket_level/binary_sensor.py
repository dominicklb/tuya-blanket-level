"""The controller's fault flag."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlanketConfigEntry
from .const import CODE_FAULT
from .entity import BlanketEntity
from .link import BlanketLink


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlanketConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the problem sensor for each controller that reports faults."""
    async_add_entities(
        BlanketFault(link)
        for link in entry.runtime_data.values()
        if CODE_FAULT in link.dp_ids
    )


class BlanketFault(BlanketEntity, BinarySensorEntity):
    """On while the controller reports a fault, such as no blanket plugged in."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, link: BlanketLink) -> None:
        """Set up the problem sensor."""
        super().__init__(link, CODE_FAULT, "fault")

    @property
    def is_on(self) -> bool | None:
        """Whether the controller reports a fault."""
        value = self._value
        return None if value is None else bool(value)
