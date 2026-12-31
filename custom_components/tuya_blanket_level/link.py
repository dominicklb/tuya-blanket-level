"""Keep one blanket controller connected over the local network."""

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
import logging
import time
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_DPS,
    CONF_HOST,
    CONF_LEVEL_RANGE,
    CONF_LOCAL_KEY,
    CONF_NAME,
    CONF_PRODUCT_ID,
    CONF_PRODUCT_NAME,
    DOMAIN,
)
from .discovery import async_discover
from .protocol import PORT, KeyRejected, TuyaLocalClient, TuyaLocalError

_LOGGER = logging.getLogger(__name__)

# Read at each connection, so tests can point it at a simulated controller.
TCP_PORT = PORT
RETRY_DELAYS = (2, 5, 10, 30, 60)
# Look for the controller again after this many failed connections in a row:
# its address may have changed.
REDISCOVER_AFTER = 2
# Treat the key as changed after this many handshakes in a row that the
# controller refused.
KEY_REJECTED_AFTER = 3
# After a command, ask for the values again if the controller has not reported
# them by then.
CONFIRM_DELAY = 2.0
# A connection that lasted this long counts as working: the next one starts
# at once instead of after a back-off delay.
STABLE_SESSION = 60.0


class BlanketLink:
    """One controller: its connection, its last reported values, its listeners."""

    def __init__(
        self,
        hass: HomeAssistant,
        device_id: str,
        data: dict[str, Any],
        source_ip: Callable[[], Awaitable[str]],
        on_host: Callable[[str], None],
        on_key_rejected: Callable[[bool], None],
        new_key: Callable[[], str | None],
    ) -> None:
        """Set up the link from our stored record of the controller."""
        self.hass = hass
        self.device_id = device_id
        self.name: str = data[CONF_NAME]
        self.host: str | None = data.get(CONF_HOST)
        self.dp_ids: dict[str, int] = data[CONF_DPS]
        self.product_id: str | None = data.get(CONF_PRODUCT_ID)
        self.product_name: str | None = data.get(CONF_PRODUCT_NAME)
        self.level_range: dict[str, int] = data.get(CONF_LEVEL_RANGE) or {}
        self.values: dict[str, Any] = {}
        self.connected = False
        self.last_error: str | None = None
        self.connected_since: float | None = None
        self._local_key: str = data[CONF_LOCAL_KEY]
        self._source_ip = source_ip
        self._on_host = on_host
        self._on_key_rejected = on_key_rejected
        self._new_key = new_key
        self._client: TuyaLocalClient | None = None
        self._rejected = 0
        self._issue_open = False
        self._listeners: set[CALLBACK_TYPE] = set()
        self._task: asyncio.Task[None] | None = None
        self._confirm: asyncio.TimerHandle | None = None

    # Listeners

    @callback
    def add_listener(self, update: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``update`` whenever the values or the connection change."""
        self._listeners.add(update)
        return lambda: self._listeners.discard(update)

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def _on_dps(self, dps: dict[str, Any]) -> None:
        self.values.update(dps)
        self._notify()

    @callback
    def _set_connected(self, connected: bool) -> None:
        if connected == self.connected:
            return
        self.connected = connected
        self.connected_since = time.time() if connected else None
        self._notify()

    def set_local_key(self, local_key: str) -> None:
        """Use a new local key from the next connection on."""
        self._local_key = local_key

    # Running

    def start(self, create_task: Callable[..., asyncio.Task[None]]) -> None:
        """Start keeping the controller connected."""
        self._task = create_task(self._run(), f"{DOMAIN} {self.name}")

    async def stop(self) -> None:
        """Disconnect and stop."""
        if self._confirm:
            self._confirm.cancel()
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._client:
            await self._client.close()
            self._client = None

    async def _run(self) -> None:
        failures = 0
        while True:
            if self.host is None or (failures and failures % REDISCOVER_AFTER == 0):
                try:
                    await self._rediscover()
                except Exception:  # never let the connection stop for good
                    _LOGGER.warning("%s: search failed", self.name, exc_info=True)
            if self.host is not None:
                started = time.monotonic()
                try:
                    await self._session(self.host)
                except KeyRejected as err:
                    self.last_error = str(err)
                    self._key_refused()
                except (OSError, TimeoutError, TuyaLocalError) as err:
                    self.last_error = str(err) or type(err).__name__
                    _LOGGER.debug(
                        "%s: connection failed: %s", self.name, self.last_error
                    )
                except Exception as err:  # never let the connection stop for good
                    self.last_error = str(err) or type(err).__name__
                    _LOGGER.warning(
                        "%s: unexpected error, will retry", self.name, exc_info=True
                    )
                else:
                    if time.monotonic() - started >= STABLE_SESSION:
                        # A connection that lasted: reconnect at once.
                        failures = 0
                        await asyncio.sleep(1)
                        continue
            failures += 1
            await asyncio.sleep(RETRY_DELAYS[min(failures, len(RETRY_DELAYS)) - 1])

    def _key_refused(self) -> None:
        self._rejected += 1
        if self._rejected < KEY_REJECTED_AFTER:
            return
        new_key = self._new_key()
        if new_key and new_key != self._local_key:
            _LOGGER.info(
                "%s: using the new local key from the Tuya integration", self.name
            )
            self._local_key = new_key
            self._rejected = 0
        elif not self._issue_open:
            _LOGGER.warning(
                "%s refused our local key %s times in a row; it may have been paired again",
                self.name,
                self._rejected,
            )
            self._issue_open = True
            self._on_key_rejected(True)

    def _key_accepted(self) -> None:
        self._rejected = 0
        if self._issue_open:
            self._issue_open = False
            self._on_key_rejected(False)

    async def _session(self, host: str) -> None:
        """Connect, read every value, then follow reports until the connection ends."""
        client = await TuyaLocalClient.connect(
            host, self.device_id, self._local_key, self._on_dps, port=TCP_PORT
        )
        self._key_accepted()
        self._client = client
        try:
            await client.query()
            self.last_error = None
            self._set_connected(True)
            _LOGGER.debug("%s: connected to %s", self.name, host)
            ended = await client.wait_closed()
        finally:
            self._client = None
            self._set_connected(False)
            await client.close()
        if ended is not None:
            self.last_error = str(ended) or type(ended).__name__
            _LOGGER.debug("%s: connection ended: %s", self.name, self.last_error)

    async def _rediscover(self) -> None:
        source_ip = await self._source_ip()
        found = await async_discover(source_ip, {self.device_id})
        if (info := found.get(self.device_id)) and (ip := info.get("ip")):
            if ip != self.host:
                _LOGGER.info("%s found at %s", self.name, ip)
                self.host = ip
                self._on_host(ip)

    # Commands

    def value(self, code: str) -> Any:
        """The last value the controller reported for ``code``, or None."""
        dp = self.dp_ids.get(code)
        return None if dp is None else self.values.get(str(dp))

    async def async_set(self, code: str, value: Any) -> None:
        """Set one value on the controller."""
        await self.async_set_many({code: value})

    async def async_set_many(self, changes: dict[str, Any]) -> None:
        """Set several values on the controller in one command."""
        dps = {str(self.dp_ids[code]): value for code, value in changes.items()}
        client = self._client
        if client is None or not self.connected:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_connected",
                translation_placeholders={"name": self.name},
            )
        try:
            await client.set_dps(dps)
        except TuyaLocalError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"name": self.name, "error": str(err)},
            ) from err
        if any(self.values.get(dp) != value for dp, value in dps.items()):
            self._schedule_confirm()

    @callback
    def _schedule_confirm(self) -> None:
        if self._confirm:
            self._confirm.cancel()
        self._confirm = self.hass.loop.call_later(
            CONFIRM_DELAY,
            lambda: self.hass.async_create_background_task(
                self._requery(), f"{DOMAIN} confirm {self.name}"
            ),
        )

    async def _requery(self) -> None:
        self._confirm = None
        if (client := self._client) is not None:
            try:
                await client.query()
            except TuyaLocalError as err:
                _LOGGER.debug("%s: could not read the values back: %s", self.name, err)
