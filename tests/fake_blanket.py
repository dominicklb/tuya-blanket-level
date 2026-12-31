"""A simulated blanket controller that speaks Tuya protocol 3.5.

It plays the device side of the protocol the way real controllers do: it
proves it knows the local key during the handshake, answers queries and
commands, pushes a status report after every change, and drops the connection
when a frame does not authenticate (a wrong key). Like the Beautyrest
controller, it takes a schedule only as a whole: a command that changes part of
one is acknowledged and then ignored. test_protocol.py checks it
against the real tinytuya library, so the other tests can trust it.
"""

from __future__ import annotations

import asyncio
from hashlib import sha256
import hmac
import json
import os
import time
from typing import Any

from custom_components.tuya_blanket_level._tinytuya import (
    command_types as CT,
    header as H,
)
from custom_components.tuya_blanket_level._tinytuya.crypto_helper import AESCipher
from custom_components.tuya_blanket_level._tinytuya.message_helper import (
    TuyaMessage,
    pack_message,
    parse_header,
    unpack_message,
)

DEVICE_ID = "eb0000000000000000test"
LOCAL_KEY = "0123456789abcdef"
# What a real Secure Comfort controller reports, blanket plugged in: power,
# level, timer, preheat, then two schedules (106-115), schedules on (116) and
# the fault flag (117).
SCHEDULE_BLOCKS = (
    frozenset(str(dp) for dp in range(106, 111)),
    frozenset(str(dp) for dp in range(111, 116)),
)

DEFAULT_DPS = {
    "1": False,
    "2": 10,
    "5": "12_hr",
    "8": False,
    **{str(dp): 0 for dp in range(106, 116)},
    "116": False,
    "117": False,
}


class _Session:
    def __init__(self, writer: asyncio.StreamWriter) -> None:
        self.writer = writer
        self.key: bytes | None = None
        self.seqno = 100

    def send(self, cmd: int, payload: bytes, key: bytes, retcode: int = 0) -> None:
        msg = TuyaMessage(
            self.seqno, cmd, retcode, payload, 0, True, H.PREFIX_6699_VALUE, True
        )
        self.seqno += 1
        self.writer.write(pack_message(msg, hmac_key=key))


class FakeBlanket:
    """One simulated controller listening on 127.0.0.1."""

    def __init__(
        self, local_key: str = LOCAL_KEY, dps: dict[str, Any] | None = None
    ) -> None:
        self.key = local_key.encode()
        self.dps: dict[str, Any] = dict(DEFAULT_DPS if dps is None else dps)
        self.commands: list[dict[str, Any]] = []
        self.heartbeats = 0
        self.handshakes = 0
        self.refused = 0
        self.ack_commands = True
        # Read frames but answer nothing, like a controller that has hung.
        self.muted = False
        self._sessions: list[_Session] = []
        self._server: asyncio.Server | None = None
        self.port = 0

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        self.drop_connections()
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    def drop_connections(self) -> None:
        for session in list(self._sessions):
            session.writer.close()
        self._sessions.clear()

    @property
    def connected(self) -> int:
        return sum(1 for s in self._sessions if s.key is not None)

    def press(self, changes: dict[str, Any]) -> None:
        """Someone changed something on the controller itself."""
        self.dps.update(changes)
        self._push(changes)

    def _push(self, changes: dict[str, Any]) -> None:
        body = json.dumps(
            {"protocol": 4, "t": int(time.time()), "data": {"dps": changes}},
            separators=(",", ":"),
        ).encode()
        for session in self._sessions:
            if session.key is not None:
                session.send(CT.STATUS, H.PROTOCOL_35_HEADER + body, session.key)

    async def _read(self, reader: asyncio.StreamReader, key: bytes) -> TuyaMessage:
        head = await reader.readexactly(18)
        header = parse_header(head)
        rest = await reader.readexactly(header.total_length - 18)
        return unpack_message(head + rest, hmac_key=key, header=header, no_retcode=True)

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        session = _Session(writer)
        self._sessions.append(session)
        try:
            msg = await self._read(reader, self.key)
            if not msg.crc_good or msg.cmd != CT.SESS_KEY_NEG_START:
                self.refused += 1
                return
            local_nonce = msg.payload[:16]
            remote_nonce = os.urandom(16)
            session.send(
                CT.SESS_KEY_NEG_RESP,
                remote_nonce + hmac.new(self.key, local_nonce, sha256).digest(),
                self.key,
            )
            msg = await self._read(reader, self.key)
            proof = hmac.new(self.key, remote_nonce, sha256).digest()
            if (
                not msg.crc_good
                or msg.cmd != CT.SESS_KEY_NEG_FINISH
                or msg.payload != proof
            ):
                self.refused += 1
                return
            mixed = bytes(a ^ b for a, b in zip(local_nonce, remote_nonce, strict=True))
            session.key = AESCipher(self.key).encrypt(
                mixed, use_base64=False, pad=False, iv=local_nonce[:12]
            )[12:28]
            self.handshakes += 1

            while True:
                msg = await self._read(reader, session.key)
                if not msg.crc_good:
                    return
                if self.muted:
                    continue
                if msg.cmd in (CT.DP_QUERY_NEW, CT.DP_QUERY):
                    body = json.dumps(
                        {
                            "protocol": 4,
                            "t": int(time.time()),
                            "data": {"dps": self.dps},
                        },
                        separators=(",", ":"),
                    ).encode()
                    session.send(msg.cmd, body, session.key)
                elif msg.cmd == CT.CONTROL_NEW:
                    payload = msg.payload
                    assert payload.startswith(H.PROTOCOL_35_HEADER)
                    changes = json.loads(payload[len(H.PROTOCOL_35_HEADER) :])["data"][
                        "dps"
                    ]
                    self.commands.append(changes)
                    if not self.ack_commands:
                        continue
                    session.send(CT.CONTROL_NEW, b"", session.key)
                    if any(
                        block & changes.keys() and not block <= changes.keys()
                        for block in SCHEDULE_BLOCKS
                    ):
                        continue
                    self.dps.update(changes)
                    self._push(changes)
                elif msg.cmd == CT.HEART_BEAT:
                    self.heartbeats += 1
                    session.send(CT.HEART_BEAT, b"", session.key)
        except asyncio.IncompleteReadError, ConnectionError:
            pass
        finally:
            if session in self._sessions:
                self._sessions.remove(session)
            writer.close()
