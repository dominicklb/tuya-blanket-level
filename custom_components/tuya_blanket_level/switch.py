"""Power and preheat switches."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlanketConfigEntry
from .const import CODE_POWER, CODE_PREHEAT, CODE_SCHEDULES
from .entity import BlanketEntity

# Schedules: whether the two built-in schedules run (the clock icon).
SWITCHES = (
    (CODE_POWER, "power"),
    (CODE_PREHEAT, "preheat"),
    (CODE_SCHEDULES, "schedules"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlanketConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches each controller has."""
    async_add_entities(
        BlanketSwitch(link, code, key)
        for link in entry.runtime_data.values()
        for code, key in SWITCHES
        if code in link.dp_ids
    )


class BlanketSwitch(BlanketEntity, SwitchEntity):
    """An on/off data point."""

    @property
    def is_on(self) -> bool | None:
        """Whether the controller reports it on."""
        value = self._value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn it on."""
        await self._link.async_set(self._code, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn it off."""
        await self._link.async_set(self._code, False)
