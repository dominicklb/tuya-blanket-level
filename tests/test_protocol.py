"""Tests for the protocol 3.5 connection and for discovery."""

import asyncio
import json
from typing import Any
from unittest.mock import patch

import pytest
import tinytuya

from custom_components.tuya_blanket_level import discovery, protocol
from custom_components.tuya_blanket_level._tinytuya import (
    command_types as CT,
    header as H,
)
from custom_components.tuya_blanket_level._tinytuya.message_helper import (
    TuyaMessage,
    pack_message,
    unpack_message,
)
from custom_components.tuya_blanket_level.protocol import KeyRejected, TuyaLocalClient

from .fake_blanket import DEVICE_ID, LOCAL_KEY, FakeBlanket


async def _wait_for(predicate, timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


async def test_fake_blanket_matches_tinytuya(fake_blanket: FakeBlanket) -> None:
    """The simulated controller works with the real tinytuya library.

    tinytuya talks to real protocol 3.5 devices in the field, so this shows the
    simulation follows the real protocol and the other tests can rely on it.
    """

    def run() -> tuple[dict[str, Any], dict[str, Any]]:
        device = tinytuya.Device(
            DEVICE_ID, "127.0.0.1", LOCAL_KEY, version=3.5, port=fake_blanket.port
        )
        device.set_socketRetryLimit(1)
        status = device.status()
        result = device.set_value(2, 15)
        device.close()
        return status, result

    status, result = await asyncio.to_thread(run)
    assert status["dps"] == {"1": False, "2": 10, "5": "12_hr", "8": False}
    assert result["dps"] == {"2": 15}
    assert fake_blanket.dps["2"] == 15


async def test_query_command_and_push(fake_blanket: FakeBlanket) -> None:
    """Handshake, read every value, change one, and follow a button press."""
    reports: list[dict[str, Any]] = []
    client = await TuyaLocalClient.connect(
        "127.0.0.1", DEVICE_ID, LOCAL_KEY, reports.append, port=fake_blanket.port
    )
    try:
        assert await client.query() == {"1": False, "2": 10, "5": "12_hr", "8": False}

        await client.set_dps({"1": True})
        assert fake_blanket.commands == [{"1": True}]
        await _wait_for(lambda: {"1": True} in reports)

        fake_blanket.press({"2": 13})
        await _wait_for(lambda: {"2": 13} in reports)
    finally:
        await client.close()
    assert client.is_closed


async def test_same_answers_as_tinytuya(fake_blanket: FakeBlanket) -> None:
    """Our client and tinytuya read the same values from the same controller."""
    fake_blanket.dps.update({"1": True, "2": 17})
    client = await TuyaLocalClient.connect(
        "127.0.0.1", DEVICE_ID, LOCAL_KEY, lambda dps: None, port=fake_blanket.port
    )
    ours = await client.query()
    await client.close()

    def run() -> dict[str, Any]:
        device = tinytuya.Device(
            DEVICE_ID, "127.0.0.1", LOCAL_KEY, version=3.5, port=fake_blanket.port
        )
        try:
            return device.status()["dps"]
        finally:
            device.close()

    assert ours == await asyncio.to_thread(run)


async def test_wrong_key_is_rejected(fake_blanket: FakeBlanket) -> None:
    """A controller that can't authenticate us drops the connection."""
    with pytest.raises(KeyRejected):
        await TuyaLocalClient.connect(
            "127.0.0.1",
            DEVICE_ID,
            "fedcba9876543210",
            lambda dps: None,
            port=fake_blanket.port,
        )
    assert fake_blanket.refused == 1


async def test_impostor_is_rejected(socket_enabled: None) -> None:
    """A device with a different key can't pass as the controller."""
    impostor = FakeBlanket(local_key="fedcba9876543210")
    await impostor.start()
    try:
        with pytest.raises(KeyRejected):
            await TuyaLocalClient.connect(
                "127.0.0.1", DEVICE_ID, LOCAL_KEY, lambda dps: None, port=impostor.port
            )
    finally:
        await impostor.stop()


async def test_key_must_be_16_characters() -> None:
    """A malformed key is refused before connecting."""
    with pytest.raises(KeyRejected):
        await TuyaLocalClient.connect("127.0.0.1", DEVICE_ID, "short", lambda dps: None)


async def test_heartbeat_and_idle_timeout(fake_blanket: FakeBlanket) -> None:
    """Heartbeats keep the connection; silence from the device ends it."""
    with (
        patch.object(protocol, "HEARTBEAT_INTERVAL", 0.05),
        patch.object(protocol, "IDLE_TIMEOUT", 0.5),
    ):
        client = await TuyaLocalClient.connect(
            "127.0.0.1", DEVICE_ID, LOCAL_KEY, lambda dps: None, port=fake_blanket.port
        )
        await _wait_for(lambda: fake_blanket.heartbeats >= 3)
        assert not client.is_closed

        # The device hangs: it keeps the connection open but answers nothing.
        fake_blanket.muted = True
        ended = await asyncio.wait_for(client.wait_closed(), 2)
        assert isinstance(ended, TimeoutError)
        await client.close()


async def test_unanswered_command_raises(fake_blanket: FakeBlanket) -> None:
    """A command the device never acknowledges fails instead of hanging."""
    fake_blanket.ack_commands = False
    with patch.object(protocol, "RESPONSE_TIMEOUT", 0.2):
        client = await TuyaLocalClient.connect(
            "127.0.0.1", DEVICE_ID, LOCAL_KEY, lambda dps: None, port=fake_blanket.port
        )
        with pytest.raises(protocol.TuyaLocalError):
            await client.set_dps({"1": True})
        await client.close()


async def test_closed_connection_fails_commands(fake_blanket: FakeBlanket) -> None:
    """After the device drops us, commands fail at once."""
    client = await TuyaLocalClient.connect(
        "127.0.0.1", DEVICE_ID, LOCAL_KEY, lambda dps: None, port=fake_blanket.port
    )
    fake_blanket.drop_connections()
    await asyncio.wait_for(client.wait_closed(), 2)
    with pytest.raises(protocol.TuyaLocalError):
        await client.set_dps({"1": True})
    await client.close()


def test_discovery_request_and_reply() -> None:
    """The discovery request is what devices expect, and replies decode."""
    packet = discovery.request_packet("192.168.1.20")
    msg = unpack_message(packet, hmac_key=discovery.DISCOVERY_KEY, no_retcode=True)
    assert msg.crc_good
    assert msg.cmd == CT.REQ_DEVINFO
    assert json.loads(msg.payload) == {"from": "app", "ip": "192.168.1.20"}
    # Our own request, heard back on the shared port, is not a device.
    assert discovery.parse_reply(packet) is None

    info = {
        "ip": "192.168.1.30",
        "gwId": DEVICE_ID,
        "version": "3.5",
        "productKey": "x",
    }
    reply = pack_message(
        TuyaMessage(
            0,
            CT.REQ_DEVINFO,
            0,
            json.dumps(info).encode(),
            0,
            True,
            H.PREFIX_6699_VALUE,
            True,
        ),
        hmac_key=discovery.DISCOVERY_KEY,
    )
    assert discovery.parse_reply(reply) == info
    assert discovery.parse_reply(b"\x00\x00\x55\xaa" + bytes(30)) is None
    assert discovery.parse_reply(reply[:-20] + bytes(20)) is None
