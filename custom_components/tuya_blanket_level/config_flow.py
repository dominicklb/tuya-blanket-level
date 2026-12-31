"""Config flow for Tuya Blanket Local."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import CONF_DEVICES, CONF_NAME, DOMAIN, NAME
from .tuya_import import blankets_from_tuya


class TuyaBlanketLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add every blanket the Tuya integration knows, in one step."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the blankets found in Tuya, then add them."""
        blankets = blankets_from_tuya(self.hass)
        if not blankets:
            return self.async_abort(reason="no_blankets")
        if user_input is not None:
            return self.async_create_entry(title=NAME, data={CONF_DEVICES: blankets})
        names = ", ".join(sorted(data[CONF_NAME] for data in blankets.values()))
        return self.async_show_form(
            step_id="user", description_placeholders={"blankets": names}
        )
