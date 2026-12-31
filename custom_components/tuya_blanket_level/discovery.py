"""Find Tuya protocol 3.5 devices on the local network.

These devices do not announce themselves. Like the Smart Life app, we broadcast
a request on UDP port 7000 and they answer with their id, address and protocol
version. Both directions are encrypted with Tuya's public discovery key (the
MD5 of a fixed string, the same for every device), so no device secret is
involved.
"""

import asyncio
from hashlib import md5
import json
import logging
import socket
from typing import Any

from ._tinytuya import command_types as CT, header as H
from ._tinytuya.exceptions import DecodeError
from ._tinytuya.message_helper import TuyaMessage, pack_message, unpack_message

_LOGGER = logging.getLogger(__name__)

DISCOVERY_PORT = 7000
DISCOVERY_KEY = md5(b"yGAdlopoPVldABfn").digest()
DEFAULT_TIMEOUT = 5.0

# One search at a time: the replies arrive on a shared port.
_LOCK = asyncio.Lock()


def request_packet(source_ip: str) -> bytes:
    """The broadcast that asks devices to identify themselves."""
    body = json.dumps({"from": "app", "ip": source_ip}, separators=(",", ":")).encode()
    msg = TuyaMessage(0, CT.REQ_DEVINFO, None, body, 0, True, H.PREFIX_6699_VALUE, True)
    return pack_message(msg, hmac_key=DISCOVERY_KEY)


def parse_reply(data: bytes) -> dict[str, Any] | None:
    """Decode one device's answer, or None if it is not one."""
    if data[:4] != H.PREFIX_6699_BIN:
        return None
    try:
        msg = unpack_message(data, hmac_key=DISCOVERY_KEY, no_retcode=None)
    except DecodeError, ValueError, TypeError:
        return None
    if not msg.crc_good:
        return None
    try:
        info = json.loads(msg.payload)
    except ValueError:
        return None
    if not isinstance(info, dict) or not info.get("gwId"):
        return None
    return info


class _Listener(asyncio.DatagramProtocol):
    def __init__(self, wanted: set[str] | None, done: asyncio.Event) -> None:
        self.found: dict[str, dict[str, Any]] = {}
        self._wanted = wanted
        self._done = done

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        info = parse_reply(data)
        if info is None:
            return
        info.setdefault("ip", addr[0])
        self.found[info["gwId"]] = info
        if self._wanted and self._wanted <= self.found.keys():
            self._done.set()


def _make_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("", DISCOVERY_PORT))
    sock.setblocking(False)
    return sock


async def async_discover(
    source_ip: str,
    wanted: set[str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, dict[str, Any]]:
    """Return {device id: reply} for the devices that answer within the timeout.

    With ``wanted``, stop as soon as all of those devices have answered.
    """
    async with _LOCK:
        loop = asyncio.get_running_loop()
        done = asyncio.Event()
        try:
            sock = _make_socket()
        except OSError as err:
            _LOGGER.warning(
                "Can't listen on UDP port %s to find blankets: %s", DISCOVERY_PORT, err
            )
            return {}
        transport, listener = await loop.create_datagram_endpoint(
            lambda: _Listener(wanted, done), sock=sock
        )
        try:
            packet = request_packet(source_ip)
            # Ask twice: a single UDP broadcast can be lost on Wi-Fi.
            for _ in range(2):
                transport.sendto(packet, ("255.255.255.255", DISCOVERY_PORT))
                try:
                    await asyncio.wait_for(done.wait(), timeout / 2)
                    break
                except TimeoutError:
                    continue
        finally:
            transport.close()
        return listener.found
