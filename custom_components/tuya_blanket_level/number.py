"""Heat level."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlanketConfigEntry
from .const import CODE_LEVEL, SCHEDULES, schedule_code
from .entity import BlanketEntity
from .link import BlanketLink
from .schedule import check_no_overlap


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlanketConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a level for each controller, and one for each of its schedules."""
    async_add_entities(
        BlanketLevel(link)
        for link in entry.runtime_data.values()
        if CODE_LEVEL in link.dp_ids
    )
    async_add_entities(
        BlanketScheduleLevel(link, number)
        for link in entry.runtime_data.values()
        for number in SCHEDULES
        if schedule_code(number, "level") in link.dp_ids
    )


class BlanketLevel(BlanketEntity, NumberEntity):
    """The heat level, for example 1 to 20."""

    _attr_mode = NumberMode.AUTO

    def __init__(self, link: BlanketLink) -> None:
        """Set up the level from its range in Tuya's data."""
        super().__init__(link, CODE_LEVEL, "level")
        spec = link.level_range
        self._scale = int(spec.get("scale", 0))
        factor = 10**self._scale
        self._attr_native_min_value = spec.get("min", 1) / factor
        self._attr_native_max_value = spec.get("max", 20) / factor
        self._attr_native_step = spec.get("step", 1) / factor

    @property
    def native_value(self) -> float | None:
        """The level the controller reports."""
        value = self._value
        return None if value is None else value / 10**self._scale

    async def async_set_native_value(self, value: float) -> None:
        """Set the level."""
        await self._link.async_set(self._code, round(value * 10**self._scale))


class BlanketScheduleLevel(BlanketEntity, NumberEntity):
    """The heat level of one built-in schedule; 0 turns that schedule off."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.AUTO
    _attr_native_min_value = 0
    _attr_native_step = 1

    def __init__(self, link: BlanketLink, number: int) -> None:
        """Set up the level, up to the controller's highest heat level."""
        code = schedule_code(number, "level")
        super().__init__(link, code, code)
        self._number = number
        self._attr_native_max_value = link.level_range.get("max", 20)

    @property
    def native_value(self) -> float | None:
        """The level the controller reports."""
        value = self._value
        return None if value is None else float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Set the level; turning a schedule on must not make it overlap the other."""
        level = round(value)
        if level:
            check_no_overlap(self._link, self._number, level=level)
        await self._link.async_set(self._code, level)
