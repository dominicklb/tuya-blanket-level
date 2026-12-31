"""Local connection to a Tuya device that speaks protocol 3.5.

Framing and encryption come from the reviewed tinytuya copy in ``_tinytuya``.
The connection logic is ours and follows tinytuya's ``XenonDevice`` for
protocol 3.5:

1. Session key: we send a random 16-byte nonce (command 3). The device answers
   with its own nonce and an HMAC of ours (command 4), which proves it knows
   the local key. We answer with an HMAC of its nonce (command 5). Both sides
   then derive the session key from the two nonces and the local key.
2. Every later frame is encrypted with the session key (AES-GCM, random nonce).
3. The device pushes status reports (command 8) whenever a value changes,
   including changes made on the controller itself.

Nothing here logs keys or payload bytes.
"""

import asyncio
from collections.abc import Callable
import contextlib
from hashlib import sha256
import hmac
import json
import logging
import os
import time
from typing import Any

from ._tinytuya import command_types as CT, header as H
from ._tinytuya.crypto_helper import AESCipher
from ._tinytuya.exceptions import DecodeError
from ._tinytuya.message_helper import (
    TuyaMessage,
    pack_message,
    parse_header,
    unpack_message,
)

_LOGGER = logging.getLogger(__name__)

PORT = 6668
CONNECT_TIMEOUT = 5.0
RESPONSE_TIMEOUT = 5.0
HEARTBEAT_INTERVAL = 10.0
# With a heartbeat every 10 s the device always has something to answer, so
# 30 s of silence means the connection is gone.
IDLE_TIMEOUT = 30.0

_HEADER_LEN = 18  # 6699 header: prefix, reserved, seqno, command, length


class TuyaLocalError(Exception):
    """The local connection failed."""


class KeyRejected(TuyaLocalError):
    """The device did not prove it knows our local key, or refused ours."""


class CommandFailed(TuyaLocalError):
    """The device answered a command with an error code."""


class TuyaLocalClient:
    """One open, authenticated connection to one device."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        device_id: str,
        local_key: bytes,
        on_dps: Callable[[dict[str, Any]], None],
    ) -> None:
        """Wrap an open TCP connection; use connect() instead."""
        self._reader = reader
        self._writer = writer
        self._device_id = device_id
        self._local_key = local_key
        self._on_dps = on_dps
        self._session_key: bytes | None = None
        self._seqno = 1
        self._waiters: dict[int, list[asyncio.Future[TuyaMessage]]] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._closed: asyncio.Future[BaseException | None] = (
            asyncio.get_running_loop().create_future()
        )

    @classmethod
    async def connect(
        cls,
        host: str,
        device_id: str,
        local_key: str | bytes,
        on_dps: Callable[[dict[str, Any]], None],
        port: int = PORT,
    ) -> TuyaLocalClient:
        """Open a connection and agree on a session key."""
        key = local_key.encode("latin1") if isinstance(local_key, str) else local_key
        if len(key) != 16:
            raise KeyRejected("the local key must be 16 characters")
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), CONNECT_TIMEOUT
        )
        client = cls(reader, writer, device_id, key, on_dps)
        try:
            await asyncio.wait_for(client._negotiate(), RESPONSE_TIMEOUT)
        except asyncio.IncompleteReadError as err:
            client._close_transport()
            # A device that drops the connection as soon as it sees our first
            # frame could not authenticate it: almost always a changed key.
            raise KeyRejected(
                "the device closed the connection during the handshake"
            ) from err
        except BaseException:
            client._close_transport()
            raise
        client._tasks = [
            asyncio.create_task(
                client._read_loop(), name=f"tuya_local read {device_id}"
            ),
            asyncio.create_task(
                client._heartbeat_loop(), name=f"tuya_local heartbeat {device_id}"
            ),
        ]
        return client

    # Session key

    async def _negotiate(self) -> None:
        local_nonce = os.urandom(16)
        self._write(CT.SESS_KEY_NEG_START, local_nonce, self._local_key)
        await self._writer.drain()

        msg = await self._read_frame(self._local_key)
        if not msg.crc_good:
            raise KeyRejected("the device's reply does not match our local key")
        if msg.cmd != CT.SESS_KEY_NEG_RESP or len(msg.payload) < 48:
            raise TuyaLocalError(f"unexpected handshake reply (command {msg.cmd})")
        remote_nonce = msg.payload[:16]
        expected = hmac.new(self._local_key, local_nonce, sha256).digest()
        if not hmac.compare_digest(expected, msg.payload[16:48]):
            raise KeyRejected("the device could not prove it knows our local key")

        proof = hmac.new(self._local_key, remote_nonce, sha256).digest()
        self._write(CT.SESS_KEY_NEG_FINISH, proof, self._local_key)
        await self._writer.drain()

        mixed = bytes(a ^ b for a, b in zip(local_nonce, remote_nonce, strict=True))
        sealed = AESCipher(self._local_key).encrypt(
            mixed, use_base64=False, pad=False, iv=local_nonce[:12]
        )
        # encrypt() returns nonce (12) + ciphertext (16) + tag (16)
        self._session_key = sealed[12:28]

    # Frames

    def _write(self, cmd: int, payload: bytes, key: bytes) -> None:
        msg = TuyaMessage(
            self._seqno, cmd, None, payload, 0, True, H.PREFIX_6699_VALUE, True
        )
        self._seqno += 1
        self._writer.write(pack_message(msg, hmac_key=key))

    async def _read_frame(self, key: bytes) -> TuyaMessage:
        head = await self._reader.readexactly(_HEADER_LEN)
        if head[:4] != H.PREFIX_6699_BIN:
            raise TuyaLocalError("the device sent a frame that is not protocol 3.5")
        try:
            header = parse_header(head)
        except DecodeError as err:
            raise TuyaLocalError(str(err)) from err
        rest = await self._reader.readexactly(header.total_length - _HEADER_LEN)
        try:
            return unpack_message(
                head + rest, hmac_key=key, header=header, no_retcode=False
            )
        except DecodeError as err:
            raise TuyaLocalError(str(err)) from err

    @staticmethod
    def _decode(payload: bytes) -> dict[str, Any] | None:
        if payload.startswith(H.PROTOCOL_VERSION_BYTES_35):
            payload = payload[len(H.PROTOCOL_35_HEADER) :]
        if not payload:
            return None
        try:
            data = json.loads(payload)
        except ValueError:
            _LOGGER.debug("Ignoring a payload that is not JSON")
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _dps_of(data: dict[str, Any] | None) -> dict[str, Any] | None:
        if not data:
            return None
        dps = data.get("dps")
        if not isinstance(dps, dict):
            inner = data.get("data")
            dps = inner.get("dps") if isinstance(inner, dict) else None
        return dps if isinstance(dps, dict) and dps else None

    # Loops

    async def _read_loop(self) -> None:
        assert self._session_key is not None
        error: BaseException | None = None
        try:
            while True:
                msg = await asyncio.wait_for(
                    self._read_frame(self._session_key), IDLE_TIMEOUT
                )
                if not msg.crc_good:
                    error = TuyaLocalError("a frame failed authentication")
                    break
                self._handle(msg)
        except asyncio.CancelledError:
            raise
        except (
            asyncio.IncompleteReadError,
            OSError,
            TimeoutError,
            TuyaLocalError,
        ) as err:
            error = err
        finally:
            self._finish(error)

    def _handle(self, msg: TuyaMessage) -> None:
        data = self._decode(msg.payload)
        if msg.cmd in (CT.STATUS, CT.DP_QUERY, CT.DP_QUERY_NEW, CT.CONTROL_NEW):
            if (dps := self._dps_of(data)) is not None:
                self._on_dps(dps)
        if waiters := self._waiters.get(msg.cmd):
            future = waiters.pop(0)
            if future.done():
                return
            if msg.retcode:
                future.set_exception(
                    CommandFailed(f"command {msg.cmd} failed with code {msg.retcode}")
                )
            else:
                future.set_result(msg)

    async def _heartbeat_loop(self) -> None:
        body = json.dumps(
            {"gwId": self._device_id, "devId": self._device_id}, separators=(",", ":")
        ).encode()
        try:
            while True:
                await asyncio.sleep(HEARTBEAT_INTERVAL)
                assert self._session_key is not None
                self._write(CT.HEART_BEAT, body, self._session_key)
                await self._writer.drain()
        except asyncio.CancelledError:
            raise
        except OSError as err:
            self._finish(err)

    # Requests

    async def _request(self, cmd: int, payload: bytes) -> TuyaMessage:
        if self._closed.done() or self._session_key is None:
            raise TuyaLocalError("the connection is closed")
        future: asyncio.Future[TuyaMessage] = asyncio.get_running_loop().create_future()
        waiters = self._waiters.setdefault(cmd, [])
        waiters.append(future)
        try:
            self._write(cmd, payload, self._session_key)
            await self._writer.drain()
            return await asyncio.wait_for(future, RESPONSE_TIMEOUT)
        except TimeoutError as err:
            raise TuyaLocalError(f"no answer to command {cmd}") from err
        except OSError as err:
            raise TuyaLocalError(str(err)) from err
        finally:
            if future in waiters:
                waiters.remove(future)

    async def query(self) -> dict[str, Any]:
        """Ask for every data point and return them."""
        msg = await self._request(CT.DP_QUERY_NEW, b"{}")
        return self._dps_of(self._decode(msg.payload)) or {}

    async def set_dps(self, dps: dict[str, Any]) -> None:
        """Change data points; the device reports the new values in a push."""
        body = json.dumps(
            {"protocol": 5, "t": int(time.time()), "data": {"dps": dps}},
            separators=(",", ":"),
        ).encode()
        await self._request(CT.CONTROL_NEW, H.PROTOCOL_35_HEADER + body)

    # Closing

    @property
    def is_closed(self) -> bool:
        """Whether the connection has ended."""
        return self._closed.done()

    async def wait_closed(self) -> BaseException | None:
        """Wait until the connection ends; return what ended it, if anything."""
        return await asyncio.shield(self._closed)

    async def close(self) -> None:
        """Close the connection."""
        self._finish(None)
        for task in self._tasks:
            if task is not asyncio.current_task():
                task.cancel()
        for task in self._tasks:
            if task is not asyncio.current_task():
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    def _finish(self, error: BaseException | None) -> None:
        if self._closed.done():
            return
        self._closed.set_result(error)
        for waiters in self._waiters.values():
            for future in waiters:
                if not future.done():
                    future.set_exception(TuyaLocalError("the connection closed"))
            waiters.clear()
        for task in self._tasks:
            if task is not asyncio.current_task():
                task.cancel()
        self._close_transport()

    def _close_transport(self) -> None:
        with contextlib.suppress(OSError):
            self._writer.close()
