"""Tests for setting up Tuya Blanket Local and using its entities."""

import asyncio

import pytest

from custom_components.tuya_blanket_level.const import (
    CONF_DEVICES,
    CONF_HOST,
    CONF_LOCAL_KEY,
    DOMAIN,
    PRODUCT_EXTRA_DPS,
)
from custom_components.tuya_blanket_level.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from .conftest import add_tuya_entry, our_entry, tuya_blanket
from .fake_blanket import DEVICE_ID, LOCAL_KEY, FakeBlanket

POWER = "switch.dom_electric_blanket_power"
PREHEAT = "switch.dom_electric_blanket_preheat"
LEVEL = "number.dom_electric_blanket_level"
TIMER = "select.dom_electric_blanket_auto_off_timer"

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _settle(hass: HomeAssistant, predicate, timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)
            await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str | None:
    state = hass.states.get(entity_id)
    return state.state if state else None


async def _setup(hass: HomeAssistant, entry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_control_and_push(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """Values show up, commands reach the controller, and button presses come back."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)

    assert _state(hass, LEVEL) == "10.0"
    assert _state(hass, PREHEAT) == STATE_OFF
    assert _state(hass, TIMER) == "12_hr"
    level = hass.states.get(LEVEL)
    assert (
        level.attributes["min"],
        level.attributes["max"],
        level.attributes["step"],
    ) == (1, 20, 1)

    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: POWER}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, POWER) == STATE_ON)
    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: LEVEL, "value": 20}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, LEVEL) == "20.0")
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: PREHEAT}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, PREHEAT) == STATE_ON)
    assert point_at.commands == [{"1": True}, {"2": 20}, {"8": True}]

    # Someone presses down on the controller.
    point_at.press({"2": 19})
    await _settle(hass, lambda: _state(hass, LEVEL) == "19.0")

    # The address found by discovery is kept for next time.
    assert entry.data[CONF_DEVICES][DEVICE_ID][CONF_HOST] == "127.0.0.1"

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, DEVICE_ID), entry.entry_id
    )
    assert device is not None
    assert (device.name, device.model, device.model_id) == (
        "Dom Electric Blanket",
        "Secure Comfort",
        "zqa5ujrmha74xtrv",
    )

    assert await hass.config_entries.async_unload(entry.entry_id)
    await _settle(hass, lambda: point_at.connected == 0)


async def test_upgrade_from_0_1_keeps_the_level_entity(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, point_at: FakeBlanket
) -> None:
    """Version 0.1 stored nothing; the level keeps its entity id and history."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    old = entity_registry.async_get_or_create(
        "number",
        DOMAIN,
        f"{DEVICE_ID}_temp_set",
        config_entry=entry,
        suggested_object_id="dom_electric_blanket_level",
    )
    assert old.entity_id == LEVEL

    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, LEVEL) == "10.0")
    assert entity_registry.async_get(LEVEL).unique_id == f"{DEVICE_ID}_temp_set"
    assert entry.data[CONF_DEVICES][DEVICE_ID][CONF_LOCAL_KEY] == LOCAL_KEY
    assert entry.data[CONF_DEVICES][DEVICE_ID]["dps"] == {
        "switch": 1,
        "temp_set": 2,
        "countdown_set": 5,
        "preheat": 8,
        **PRODUCT_EXTRA_DPS["zqa5ujrmha74xtrv"],
    }


async def test_first_start_waits_for_tuya(hass: HomeAssistant) -> None:
    """With nothing stored yet, setup waits until Tuya has loaded."""
    entry = our_entry(hass)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_works_without_tuya_once_imported(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """After the first start, Tuya and the internet are not needed."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    assert await hass.config_entries.async_unload(entry.entry_id)

    # Tuya fails to load this time (say, no internet).
    tuya = hass.config_entries.async_entries("tuya")[0]
    await hass.config_entries.async_remove(tuya.entry_id)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: POWER}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, POWER) == STATE_ON)


async def test_reconnects_after_a_drop(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """A dropped connection shows unavailable, then comes back by itself."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    handshakes = point_at.handshakes

    point_at.drop_connections()
    await _settle(
        hass,
        lambda: point_at.handshakes > handshakes and _state(hass, POWER) == STATE_OFF,
    )

    # While it is gone, the entities show it and a command fails clearly.
    await point_at.stop()
    await _settle(hass, lambda: _state(hass, POWER) == STATE_UNAVAILABLE)
    with pytest.raises(HomeAssistantError, match="not connected"):
        await entry.runtime_data[DEVICE_ID].async_set("switch", True)


async def test_finds_a_moved_controller(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """If the stored address stops working, discovery finds the new one."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    assert await hass.config_entries.async_unload(entry.entry_id)

    devices = {k: dict(v) for k, v in entry.data[CONF_DEVICES].items()}
    devices[DEVICE_ID][CONF_HOST] = "192.0.2.1"  # an address nothing answers on
    hass.config_entries.async_update_entry(entry, data={CONF_DEVICES: devices})
    point_at.discover.reset_mock()

    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF, timeout=10)
    assert point_at.discover.called
    assert entry.data[CONF_DEVICES][DEVICE_ID][CONF_HOST] == "127.0.0.1"


async def test_new_key_from_tuya(hass: HomeAssistant, point_at: FakeBlanket) -> None:
    """After a re-pair, the controller refuses the old key; Tuya's new one is used."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    assert await hass.config_entries.async_unload(entry.entry_id)

    # The controller was paired again: new key. Tuya has not downloaded it yet.
    point_at.key = b"fedcba9876543210"
    await _setup(hass, entry)
    issue_id = f"key_rejected_{DEVICE_ID}"
    await _settle(
        hass, lambda: ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
    )
    assert _state(hass, POWER) == STATE_UNAVAILABLE

    # Tuya reloads and has the new key: it is picked up and saved.
    tuya = hass.config_entries.async_entries("tuya")[0]
    tuya.runtime_data.manager.device_map[DEVICE_ID].local_key = "fedcba9876543210"
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF, timeout=10)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None
    assert entry.data[CONF_DEVICES][DEVICE_ID][CONF_LOCAL_KEY] == "fedcba9876543210"


async def test_diagnostics_never_show_the_key(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """Diagnostics show the connection and values, never the local key."""
    add_tuya_entry(hass, tuya_blanket())
    entry = our_entry(hass)
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert LOCAL_KEY not in repr(diagnostics)
    controller = diagnostics["controllers"][DEVICE_ID]
    assert controller["connected"] is True
    assert controller["values"]["2"] == 10
