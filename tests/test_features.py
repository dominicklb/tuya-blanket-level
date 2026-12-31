"""Tests for the schedules, the full timer list and the problem sensor."""

import pytest

from custom_components.tuya_blanket_level.const import (
    CONF_DEVICES,
    CONF_DPS,
    DOMAIN,
    PRODUCT_EXTRA_DPS,
    TIMER_OPTIONS,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    STATE_OFF,
    STATE_ON,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .conftest import add_tuya_entry, our_entry, tuya_blanket
from .fake_blanket import DEVICE_ID, LOCAL_KEY, FakeBlanket
from .test_init import _settle, _setup, _state

POWER = "switch.dom_electric_blanket_power"
TIMER = "select.dom_electric_blanket_auto_off_timer"
SCHEDULES = "switch.dom_electric_blanket_schedules"
PROBLEM = "binary_sensor.dom_electric_blanket_problem"
S1_LEVEL = "number.dom_electric_blanket_schedule_1_level"
S1_START = "time.dom_electric_blanket_schedule_1_start"
S1_END = "time.dom_electric_blanket_schedule_1_end"
S2_LEVEL = "number.dom_electric_blanket_schedule_2_level"
S2_START = "time.dom_electric_blanket_schedule_2_start"
S2_END = "time.dom_electric_blanket_schedule_2_end"

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _ready(hass: HomeAssistant) -> None:
    add_tuya_entry(hass, tuya_blanket())
    await _setup(hass, our_entry(hass))
    await _settle(hass, lambda: _state(hass, PROBLEM) == STATE_OFF)


async def _set_time(hass: HomeAssistant, entity_id: str, value: str) -> None:
    await hass.services.async_call(
        "time", "set_value", {ATTR_ENTITY_ID: entity_id, "time": value}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, entity_id) == value)


async def _set_level(hass: HomeAssistant, entity_id: str, value: int) -> None:
    await hass.services.async_call(
        "number",
        "set_value",
        {ATTR_ENTITY_ID: entity_id, "value": value},
        blocking=True,
    )
    await _settle(hass, lambda: _state(hass, entity_id) == f"{value:.1f}")


async def test_schedules_show_and_set(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, point_at: FakeBlanket
) -> None:
    """Each change reaches the controller as its whole schedule, in one command."""
    await _ready(hass)
    assert _state(hass, SCHEDULES) == STATE_OFF
    assert _state(hass, S1_LEVEL) == "0.0"
    assert _state(hass, S1_START) == "00:00:00"
    level = hass.states.get(S1_LEVEL)
    assert (level.attributes["min"], level.attributes["max"]) == (0, 20)
    assert entity_registry.async_get(S1_LEVEL).entity_category is EntityCategory.CONFIG
    assert entity_registry.async_get(S1_START).entity_category is EntityCategory.CONFIG
    assert entity_registry.async_get(PROBLEM).entity_category is (
        EntityCategory.DIAGNOSTIC
    )

    await _set_time(hass, S1_START, "21:05:00")
    await _set_time(hass, S1_END, "22:47:00")
    await _set_level(hass, S1_LEVEL, 15)
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: SCHEDULES}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, SCHEDULES) == STATE_ON)
    assert point_at.commands == [
        {"106": 0, "107": 21, "108": 5, "109": 0, "110": 0},
        {"106": 0, "107": 21, "108": 5, "109": 22, "110": 47},
        {"106": 15, "107": 21, "108": 5, "109": 22, "110": 47},
        {"116": True},
    ]

    # Schedule 2 set in the maker's app shows up here.
    point_at.press({"111": 3, "112": 23, "113": 10, "114": 6, "115": 30})
    await _settle(hass, lambda: _state(hass, S2_END) == "06:30:00")
    assert (_state(hass, S2_LEVEL), _state(hass, S2_START)) == ("3.0", "23:10:00")

    # Holding the controller's middle button turns schedules off.
    point_at.press({"116": False})
    await _settle(hass, lambda: _state(hass, SCHEDULES) == STATE_OFF)


async def test_overlapping_schedules_are_refused(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """Like the maker's app, the two schedules may not overlap, even past midnight."""
    await _ready(hass)
    # Schedule 1: 22:00 to 22:59 at 20. Schedule 2, off: 22:30 to 06:30.
    point_at.press({"106": 20, "107": 22, "108": 0, "109": 22, "110": 59})
    point_at.press({"111": 0, "112": 22, "113": 30, "114": 6, "115": 30})
    await _settle(hass, lambda: _state(hass, S2_START) == "22:30:00")
    sent = len(point_at.commands)

    # Turning schedule 2 on would overlap schedule 1.
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", "set_value", {ATTR_ENTITY_ID: S2_LEVEL, "value": 2}, blocking=True
        )
    # An end time belongs to its schedule: starting at 22:59 still overlaps.
    await _set_time(hass, S2_START, "22:59:00")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", "set_value", {ATTR_ENTITY_ID: S2_LEVEL, "value": 2}, blocking=True
        )
    await _set_time(hass, S2_START, "23:00:00")
    await _set_level(hass, S2_LEVEL, 2)

    # Schedule 2 now runs 23:00 to 06:30; moving schedule 1 into the early
    # morning would overlap its part after midnight.
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "time",
            "set_value",
            {ATTR_ENTITY_ID: S1_START, "time": "05:00:00"},
            blocking=True,
        )
    assert point_at.commands[sent:] == [
        {"111": 0, "112": 22, "113": 59, "114": 6, "115": 30},
        {"111": 0, "112": 23, "113": 0, "114": 6, "115": 30},
        {"111": 2, "112": 23, "113": 0, "114": 6, "115": 30},
    ]

    # A schedule that is off can be moved anywhere.
    await _set_level(hass, S1_LEVEL, 0)
    await _set_time(hass, S1_START, "05:00:00")


async def test_timer_choices_and_power(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """All 23 timer settings; like the app, the timer needs the blanket on."""
    await _ready(hass)
    assert hass.states.get(TIMER).attributes["options"] == TIMER_OPTIONS
    assert len(TIMER_OPTIONS) == 23
    assert "cancel" not in TIMER_OPTIONS

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "select",
            "select_option",
            {ATTR_ENTITY_ID: TIMER, "option": "2_hr"},
            blocking=True,
        )
    assert point_at.commands == []

    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: POWER}, blocking=True
    )
    await _settle(hass, lambda: _state(hass, POWER) == STATE_ON)
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: TIMER, "option": "1_hr_30_min"},
        blocking=True,
    )
    await _settle(hass, lambda: _state(hass, TIMER) == "1_hr_30_min")
    assert point_at.commands == [{"1": True}, {"5": "1_hr_30_min"}]


async def test_problem_sensor(hass: HomeAssistant, point_at: FakeBlanket) -> None:
    """The fault flag the controller raises with no blanket plugged in."""
    await _ready(hass)
    point_at.press({"117": True})
    await _settle(hass, lambda: _state(hass, PROBLEM) == STATE_ON)
    point_at.press({"117": False})
    await _settle(hass, lambda: _state(hass, PROBLEM) == STATE_OFF)


async def test_a_0_2_entry_gains_the_new_controls(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """A blanket stored by 0.2 (four data points) gains the rest, even without Tuya."""
    four = {"switch": 1, "temp_set": 2, "countdown_set": 5, "preheat": 8}
    entry = our_entry(
        hass,
        {
            CONF_DEVICES: {
                DEVICE_ID: {
                    "name": "Dom Electric Blanket",
                    "local_key": LOCAL_KEY,
                    "product_id": "zqa5ujrmha74xtrv",
                    "product_name": "Secure Comfort",
                    CONF_DPS: four,
                    "level_range": {"min": 1, "max": 20, "step": 1, "scale": 0},
                }
            }
        },
    )
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, SCHEDULES) == STATE_OFF)
    assert entry.data[CONF_DEVICES][DEVICE_ID][CONF_DPS] == {
        **PRODUCT_EXTRA_DPS["zqa5ujrmha74xtrv"],
        **four,
    }


async def test_other_blankets_get_no_extra_controls(
    hass: HomeAssistant, point_at: FakeBlanket
) -> None:
    """The extra data points are known only for the Secure Comfort controller."""
    add_tuya_entry(hass, tuya_blanket(product_id="someotherblanket"))
    entry = our_entry(hass)
    await _setup(hass, entry)
    await _settle(hass, lambda: _state(hass, POWER) == STATE_OFF)
    assert hass.states.get(SCHEDULES) is None
    assert hass.states.get(PROBLEM) is None
    assert hass.states.get(S1_START) is None
    assert hass.states.async_entity_ids("time") == []
    assert set(entry.data[CONF_DEVICES][DEVICE_ID][CONF_DPS]) == {
        "switch",
        "temp_set",
        "countdown_set",
        "preheat",
    }
    assert DOMAIN == "tuya_blanket_level"
