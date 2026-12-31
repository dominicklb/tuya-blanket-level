"""Tuya Blanket Local: control Tuya electric blankets over the local network.

Each blanket controller is reached directly on the home network (Tuya
protocol 3.5), with no cloud in the path. Each connection finds its controller
on the network (see discovery.py), again whenever its address may have
changed. The Tuya integration is needed only to read each controller's local
key once; after that the blankets work even when Tuya or the internet is down.
"""

from typing import Any

from homeassistant.components import network
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir

from .const import (
    CONF_DEVICES,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_NAME,
    DOMAIN,
    ISSUE_KEY_REJECTED,
    TUYA_DOMAIN,
)
from .link import BlanketLink
from .tuya_import import blankets_from_tuya, local_key_from_tuya, with_product_extras

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.TIME,
]

type BlanketConfigEntry = ConfigEntry[dict[str, BlanketLink]]


async def async_source_ip(hass: HomeAssistant) -> str:
    """Our address on the home network, for the discovery request."""
    return (
        await network.async_get_source_ip(hass, target_ip=network.IPV4_BROADCAST_ADDR)
        or "0.0.0.0"
    )


def _merge_from_tuya(
    devices: dict[str, dict[str, Any]], from_tuya: dict[str, dict[str, Any]]
) -> bool:
    """Take new keys and names from Tuya. Return True if Tuya has a new blanket."""
    for device_id, fresh in from_tuya.items():
        if (data := devices.get(device_id)) is not None:
            data[CONF_LOCAL_KEY] = fresh[CONF_LOCAL_KEY]
            data[CONF_NAME] = fresh[CONF_NAME]
    return any(device_id not in devices for device_id in from_tuya)


async def async_setup_entry(hass: HomeAssistant, entry: BlanketConfigEntry) -> bool:
    """Connect to every blanket controller."""
    devices: dict[str, dict[str, Any]] = {
        device_id: dict(data)
        for device_id, data in entry.data.get(CONF_DEVICES, {}).items()
    }
    from_tuya = blankets_from_tuya(hass)
    if not devices:
        # First start, including after an upgrade from 0.1 (which stored nothing).
        if not from_tuya:
            raise ConfigEntryNotReady(
                "Waiting for the Tuya integration, needed once to read the blankets' local keys"
            )
        devices = from_tuya
    elif _merge_from_tuya(devices, from_tuya):
        for device_id, fresh in from_tuya.items():
            devices.setdefault(device_id, fresh)
    # Blankets added by an older version gain the data points learned since.
    devices = {
        device_id: with_product_extras(data) for device_id, data in devices.items()
    }
    if devices != entry.data.get(CONF_DEVICES):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_DEVICES: devices}
        )

    links: dict[str, BlanketLink] = {}
    for device_id, data in devices.items():
        links[device_id] = BlanketLink(
            hass,
            device_id,
            data,
            source_ip=lambda: async_source_ip(hass),
            on_host=lambda host, device_id=device_id: _save(
                hass, entry, device_id, CONF_HOST, host
            ),
            on_key_rejected=lambda rejected, device_id=device_id, name=data[CONF_NAME]: (
                _key_issue(hass, device_id, name, rejected)
            ),
            new_key=lambda device_id=device_id: _new_key(hass, entry, device_id),
        )
    entry.runtime_data = links

    @callback
    def _tuya_state_changed() -> None:
        """When Tuya loads again, take any new keys and names, and new blankets."""
        from_tuya = blankets_from_tuya(hass)
        if not from_tuya:
            return
        current = {k: dict(v) for k, v in entry.data.get(CONF_DEVICES, {}).items()}
        if _merge_from_tuya(current, from_tuya):
            hass.config_entries.async_schedule_reload(entry.entry_id)
            return
        if current != entry.data.get(CONF_DEVICES):
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_DEVICES: current}
            )
            for device_id, link in entry.runtime_data.items():
                link.set_local_key(current[device_id][CONF_LOCAL_KEY])

    for tuya_entry in hass.config_entries.async_entries(TUYA_DOMAIN):
        entry.async_on_unload(tuya_entry.async_on_state_change(_tuya_state_changed))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for link in links.values():
        link.start(
            lambda coro, name: entry.async_create_background_task(hass, coro, name)
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BlanketConfigEntry) -> bool:
    """Disconnect from the blankets."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    for link in entry.runtime_data.values():
        await link.stop()
    return unloaded


@callback
def _save(
    hass: HomeAssistant, entry: ConfigEntry, device_id: str, key: str, value: Any
) -> None:
    devices = {k: dict(v) for k, v in entry.data.get(CONF_DEVICES, {}).items()}
    if device_id in devices and devices[device_id].get(key) != value:
        devices[device_id][key] = value
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_DEVICES: devices}
        )


@callback
def _new_key(hass: HomeAssistant, entry: ConfigEntry, device_id: str) -> str | None:
    """A changed local key from Tuya, saved for next time."""
    key = local_key_from_tuya(hass, device_id)
    if key:
        _save(hass, entry, device_id, CONF_LOCAL_KEY, key)
    return key


@callback
def _key_issue(hass: HomeAssistant, device_id: str, name: str, rejected: bool) -> None:
    issue_id = ISSUE_KEY_REJECTED.format(device_id)
    if not rejected:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.ERROR,
        translation_key="key_rejected",
        translation_placeholders={"name": name},
    )
