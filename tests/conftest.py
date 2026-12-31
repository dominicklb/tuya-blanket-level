"""Fixtures for Tuya Blanket Local tests.

Run inside a Home Assistant core checkout (see the README): link this folder
into tests/ and custom_components/tuya_blanket_level into
tests/testing_config/custom_components/.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
import sys

import pytest

# Make the custom_components package importable outside a hass instance.
# Not resolve(): this folder is linked into the core checkout's tests/.
_TESTING_CONFIG = Path(__file__).absolute().parents[1] / "testing_config"
if str(_TESTING_CONFIG) not in sys.path:
    sys.path.insert(0, str(_TESTING_CONFIG))

from .fake_blanket import FakeBlanket  # noqa: E402


@pytest.fixture
async def fake_blanket(socket_enabled: None) -> AsyncGenerator[FakeBlanket]:
    """A simulated controller on 127.0.0.1."""
    blanket = FakeBlanket()
    await blanket.start()
    yield blanket
    await blanket.stop()


# Home Assistant fixtures

from collections.abc import Generator  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from unittest.mock import patch  # noqa: E402

from pytest_homeassistant.common import MockConfigEntry  # noqa: E402

from custom_components.tuya_blanket_level import link as link_module  # noqa: E402
from custom_components.tuya_blanket_level.const import DOMAIN  # noqa: E402
from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402

from .fake_blanket import DEVICE_ID, LOCAL_KEY  # noqa: E402

DEVICE_NAME = "Dom Electric Blanket"


def tuya_blanket(
    local_key: str = LOCAL_KEY, product_id: str = "zqa5ujrmha74xtrv"
) -> SimpleNamespace:
    """A blanket as the Tuya integration's SDK describes it."""
    return SimpleNamespace(
        id=DEVICE_ID,
        name=DEVICE_NAME,
        category="dr",
        local_key=local_key,
        product_id=product_id,
        product_name="Secure Comfort",
        local_strategy={
            1: {"status_code": "switch"},
            2: {"status_code": "temp_set"},
            5: {"status_code": "countdown_set"},
            8: {"status_code": "preheat"},
        },
        function={
            "temp_set": SimpleNamespace(
                values='{"unit":"","min":1,"max":20,"scale":0,"step":1}'
            )
        },
        status_range={},
    )


def add_tuya_entry(hass: HomeAssistant, *devices: SimpleNamespace) -> MockConfigEntry:
    """A loaded Tuya entry whose SDK knows ``devices``."""
    entry = MockConfigEntry(domain="tuya", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        manager=SimpleNamespace(
            device_map={d.id: d for d in devices},
            # What Tuya's own unload touches when the test ends.
            mq=None,
            remove_device_listener=lambda listener: None,
        ),
        listener=None,
    )
    return entry


def our_entry(hass: HomeAssistant, data: dict | None = None) -> MockConfigEntry:
    """Our config entry; empty data is what version 0.1 stored."""
    entry = MockConfigEntry(domain=DOMAIN, data=data if data is not None else {})
    entry.add_to_hass(hass)
    return entry


@pytest.fixture(autouse=True)
def fast_retries() -> Generator[None]:
    """Reconnect quickly in tests."""
    with patch.object(link_module, "RETRY_DELAYS", (0.01, 0.01, 0.01, 0.01, 0.01)):
        yield


@pytest.fixture
def point_at(fake_blanket: FakeBlanket) -> Generator[FakeBlanket]:
    """Connections and discovery lead to the simulated controller."""

    async def discover(source_ip, wanted=None, timeout=5.0):
        return {DEVICE_ID: {"gwId": DEVICE_ID, "ip": "127.0.0.1", "version": "3.5"}}

    with (
        patch.object(link_module, "TCP_PORT", fake_blanket.port),
        patch.object(link_module, "async_discover", side_effect=discover) as mock,
    ):
        fake_blanket.discover = mock
        yield fake_blanket
