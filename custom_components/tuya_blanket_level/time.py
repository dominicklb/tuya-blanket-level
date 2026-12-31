"""Start and end times of the controller's built-in schedules."""

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlanketConfigEntry
from .const import SCHEDULES, schedule_code
from .entity import BlanketEntity
from .link import BlanketLink
from .schedule import check_no_overlap


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlanketConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a start and an end time for each schedule a controller has."""
    async_add_entities(
        BlanketScheduleTime(link, number, edge)
        for link in entry.runtime_data.values()
        for number in SCHEDULES
        for edge in ("start", "end")
        if schedule_code(number, f"{edge}_hour") in link.dp_ids
    )


class BlanketScheduleTime(BlanketEntity, TimeEntity):
    """When one schedule starts or ends: an hour and a minute on the controller."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, link: BlanketLink, number: int, edge: str) -> None:
        """Set up the time from its hour and minute data points."""
        self._number = number
        self._edge = edge
        self._hour = schedule_code(number, f"{edge}_hour")
        self._minute = schedule_code(number, f"{edge}_minute")
        code = schedule_code(number, edge)
        super().__init__(link, code, code, dp_codes=(self._hour, self._minute))

    @property
    def native_value(self) -> time | None:
        """The time the controller reports."""
        hour, minute = self._link.value(self._hour), self._link.value(self._minute)
        if not isinstance(hour, int) or not isinstance(minute, int):
            return None
        if not (0 <= hour < 24 and 0 <= minute < 60):
            return None
        return time(hour, minute)

    async def async_set_value(self, value: time) -> None:
        """Set the hour and the minute together."""
        check_no_overlap(
            self._link,
            self._number,
            **{f"{self._edge}_hour": value.hour, f"{self._edge}_minute": value.minute},
        )
        await self._link.async_set_many(
            {self._hour: value.hour, self._minute: value.minute}
        )
