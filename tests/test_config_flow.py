"""Tests for adding Tuya Blanket Local."""

from unittest.mock import patch

import pytest

from custom_components.tuya_blanket_level.const import (
    CONF_DEVICES,
    CONF_LOCAL_KEY,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import add_tuya_entry, our_entry, tuya_blanket
from .fake_blanket import DEVICE_ID, LOCAL_KEY

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_adds_the_blankets_tuya_knows(hass: HomeAssistant) -> None:
    """The form names the blankets; confirming stores them with their keys."""
    add_tuya_entry(hass, tuya_blanket())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["description_placeholders"] == {"blankets": "Dom Electric Blanket"}

    with patch(
        "custom_components.tuya_blanket_level.async_setup_entry", return_value=True
    ) as setup:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done()
    assert setup.called
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Tuya Blanket Local"
    assert result["data"][CONF_DEVICES][DEVICE_ID][CONF_LOCAL_KEY] == LOCAL_KEY


async def test_needs_tuya_first(hass: HomeAssistant) -> None:
    """Without Tuya there is nothing to add."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_blankets"


async def test_only_one_entry(hass: HomeAssistant) -> None:
    """One entry covers every blanket."""
    add_tuya_entry(hass, tuya_blanket())
    our_entry(hass, {CONF_DEVICES: {}})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"
