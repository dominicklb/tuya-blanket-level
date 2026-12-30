"""Test Tuya Blanket Level against Home Assistant's Tuya integration.

Runs inside a Home Assistant core checkout: copy this file into
tests/components/tuya/ and link custom_components/tuya_blanket_level into
tests/testing_config/custom_components/. It needs the dr_zqa5ujrmha74xtrv
fixture (an electric blanket reporting its level as temp_set 1-20).
"""

from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from tuya_sharing import CustomerDevice, Manager

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant

from . import initialize_entry

ENTITY_ID = "number.electric_blanket_level"


@pytest.fixture(autouse=True)
def platform_autouse():
    """Keep core Tuya from creating its own number entities."""
    with patch("homeassistant.components.tuya.PLATFORMS", [Platform.SWITCH]):
        yield


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain="tuya_blanket_level", data={})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.usefixtures("enable_custom_integrations", "no_quirk")
@pytest.mark.parametrize("mock_device_code", ["dr_zqa5ujrmha74xtrv"])
async def test_level_read_set_and_update(
    hass: HomeAssistant,
    mock_manager: Manager,
    mock_config_entry: MockConfigEntry,
    mock_device: CustomerDevice,
) -> None:
    """The level shows the device's value, sends changes and follows reports."""
    await initialize_entry(hass, mock_manager, mock_config_entry, mock_device)
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "15.0"
    assert state.attributes["min"] == 1
    assert state.attributes["max"] == 20
    assert state.attributes["step"] == 1

    # It sits on the blanket's existing Tuya device.
    device_ids = {
        e.device_id
        for e in hass.data["entity_registry"].entities.values()
        if e.platform in ("tuya", "tuya_blanket_level")
    }
    assert len(device_ids) == 1

    await hass.services.async_call(
        "number", "set_value", {"entity_id": ENTITY_ID, "value": 7}, blocking=True
    )
    mock_manager.send_commands.assert_called_once_with(
        mock_device.id, [{"code": "temp_set", "value": 7}]
    )

    # A report from the device (for example its own buttons) updates the state.
    mock_device.status["temp_set"] = 9
    for listener in list(mock_manager.device_listeners):
        listener.update_device(mock_device, ["temp_set"], None)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "9.0"

    mock_device.online = False
    for listener in list(mock_manager.device_listeners):
        listener.update_device(mock_device, None, None)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("enable_custom_integrations", "no_quirk")
@pytest.mark.parametrize("mock_device_code", ["dr_zqa5ujrmha74xtrv"])
async def test_unload_and_tuya_reload(
    hass: HomeAssistant,
    mock_manager: Manager,
    mock_config_entry: MockConfigEntry,
    mock_device: CustomerDevice,
) -> None:
    """Unloading removes our listener; a Tuya reload brings the level back."""
    await initialize_entry(hass, mock_manager, mock_config_entry, mock_device)
    entry = await _setup(hass)
    assert len(mock_manager.device_listeners) == 2  # Tuya's and ours

    with patch(
        "homeassistant.components.tuya.coordinator.Manager", return_value=mock_manager
    ):
        await hass.config_entries.async_reload(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(ENTITY_ID).state == "15.0"
    assert len(mock_manager.device_listeners) == 2

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(mock_manager.device_listeners) == 1


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_waits_for_tuya(hass: HomeAssistant) -> None:
    """Without a loaded Tuya entry, setup is retried later."""
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY
