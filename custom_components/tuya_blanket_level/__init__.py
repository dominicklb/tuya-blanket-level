"""Heat level control for Tuya electric blankets.

A stopgap until Home Assistant's own Tuya integration maps the "temp_set" heat
level of electric blankets. It adds no login and no libraries of its own: it
reuses the connection of the Tuya integration that is already set up.
"""

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import SIGNAL_REFRESH, TUYA_DOMAIN

PLATFORMS = [Platform.NUMBER]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the blanket level controls once Tuya is loaded."""
    tuya_entries = hass.config_entries.async_entries(TUYA_DOMAIN)
    if not any(e.state is ConfigEntryState.LOADED for e in tuya_entries):
        raise ConfigEntryNotReady("The Tuya integration is not loaded yet")

    # When Tuya reloads, it replaces its connection: pick up the new one once
    # it is loaded, and show the controls as unavailable in between.
    for tuya_entry in tuya_entries:

        @callback
        def _tuya_state_changed(tuya_entry: ConfigEntry = tuya_entry) -> None:
            if tuya_entry.state is ConfigEntryState.LOADED:
                hass.config_entries.async_schedule_reload(entry.entry_id)
            else:
                async_dispatcher_send(hass, SIGNAL_REFRESH)

        entry.async_on_unload(tuya_entry.async_on_state_change(_tuya_state_changed))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the blanket level controls."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
