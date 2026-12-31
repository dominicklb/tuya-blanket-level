"""The controller's two built-in daily schedules.

Each schedule is a heat level (0 = off) with a start and an end time; a schedule
may run past midnight. The maker's manual says the two can't overlap, so we
refuse a change that would make them overlap, as its app does. An end time
counts as part of its schedule: the manual's example ends one at 22:59 and starts
the next at 23:00.

The controller acknowledges a command that changes part of a schedule (its level,
or one time) and then ignores it, while the app's changes arrive as a whole
schedule. So every change sends all five values of that schedule in one command.
"""

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .const import DOMAIN, SCHEDULE_FIELDS, SCHEDULES, schedule_code
from .link import BlanketLink

DAY = 24 * 60


def schedule_values(link: BlanketLink, number: int) -> dict[str, int | None]:
    """One schedule's fields, as the controller reports them."""
    return {
        field: link.value(schedule_code(number, field)) for field in SCHEDULE_FIELDS
    }


def schedule_codes(number: int) -> tuple[str, ...]:
    """The codes of one schedule's fields, its level first."""
    return tuple(schedule_code(number, field) for field in SCHEDULE_FIELDS)


def _minutes(values: dict[str, int | None]) -> set[int]:
    """The minutes of the day a schedule covers; none if it is off or incomplete."""
    if not values.get("level") or any(v is None for v in values.values()):
        return set()
    start = values["start_hour"] * 60 + values["start_minute"]  # type: ignore[operator]
    end = values["end_hour"] * 60 + values["end_minute"]  # type: ignore[operator]
    if start <= end:
        return set(range(start, end + 1))
    return set(range(start, DAY)) | set(range(end + 1))


def check_no_overlap(link: BlanketLink, number: int, **changes: int) -> None:
    """Refuse ``changes`` to schedule ``number`` if it would overlap the other one."""
    mine = {**schedule_values(link, number), **changes}
    for other in SCHEDULES:
        if other == number:
            continue
        if _minutes(mine) & _minutes(schedule_values(link, other)):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="schedules_overlap",
                translation_placeholders={"name": link.name},
            )


async def async_set_schedule(link: BlanketLink, number: int, **changes: int) -> None:
    """Change fields of schedule ``number``, sending the whole schedule at once."""
    check_no_overlap(link, number, **changes)
    values = {**schedule_values(link, number), **changes}
    if any(value is None for value in values.values()):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="not_connected",
            translation_placeholders={"name": link.name},
        )
    await link.async_set_many(
        {schedule_code(number, field): value for field, value in values.items()}
    )
