"""Auto-off timer."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlanketConfigEntry
from .const import CODE_POWER, CODE_TIMER, DOMAIN, TIMER_OPTIONS
from .entity import BlanketEntity
from .link import BlanketLink


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlanketConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the timer for each controller that has one."""
    async_add_entities(
        BlanketTimer(link)
        for link in entry.runtime_data.values()
        if CODE_TIMER in link.dp_ids
    )


class BlanketTimer(BlanketEntity, SelectEntity):
    """How long the controller stays on before it turns itself off."""

    def __init__(self, link: BlanketLink) -> None:
        """Set up the timer."""
        super().__init__(link, CODE_TIMER, "timer")

    @property
    def options(self) -> list[str]:
        """The accepted values, plus any other value the controller reports."""
        value = self._value
        if isinstance(value, str) and value not in TIMER_OPTIONS:
            return [*TIMER_OPTIONS, value]
        return list(TIMER_OPTIONS)

    @property
    def current_option(self) -> str | None:
        """The timer the controller reports."""
        value = self._value
        return value if isinstance(value, str) else None

    async def async_select_option(self, option: str) -> None:
        """Set the timer; like the maker's app, only while the blanket is on."""
        if CODE_POWER in self._link.dp_ids and not self._link.value(CODE_POWER):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="timer_needs_power",
                translation_placeholders={"name": self._link.name},
            )
        await self._link.async_set(self._code, option)
