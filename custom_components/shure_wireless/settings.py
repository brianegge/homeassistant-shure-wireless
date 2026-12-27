"""Remember a receiver's settings, so they can still be shown while it is switched off."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .shure_client import ShureClient

STORAGE_VERSION = 1
SAVE_DELAY_S = 5

RECEIVER_FIELDS = ("model", "firmware_version")
# Settings stored on the receiver itself. They can't change while it is off, unlike
# levels, battery and transmitter status, which are never kept.
CHANNEL_FIELDS = ("name", "frequency", "group", "channel_num", "audio_gain")


class SettingsStore:
    """The last known settings of one receiver."""

    def __init__(self, hass: HomeAssistant, entry_id: str, client: ShureClient) -> None:
        """Initialize."""
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")
        self._client = client
        self._saved: dict[str, Any] | None = None

    def _snapshot(self) -> dict[str, Any] | None:
        """Return the settings, or None until the receiver has reported all of them."""
        client = self._client
        if not client.receiver.model or any(ch.audio_gain is None or not ch.name for ch in client.channels.values()):
            return None
        return {
            "receiver": {field: getattr(client.receiver, field) for field in RECEIVER_FIELDS},
            "channels": {
                str(num): {field: getattr(channel, field) for field in CHANNEL_FIELDS}
                for num, channel in client.channels.items()
            },
        }

    async def async_restore(self) -> bool:
        """Fill the client with the saved settings. Returns False if there are none that fit."""
        data = await self._store.async_load()
        if not data or set(data["channels"]) != {str(num) for num in self._client.channels}:
            return False
        for field in RECEIVER_FIELDS:
            setattr(self._client.receiver, field, data["receiver"][field])
        for num, channel in self._client.channels.items():
            for field in CHANNEL_FIELDS:
                setattr(channel, field, data["channels"][str(num)][field])
        self._saved = data
        return True

    @callback
    def async_save_if_changed(self) -> None:
        """Schedule a save if a setting is different from what was last saved."""
        snapshot = self._snapshot()
        if snapshot is None or snapshot == self._saved:
            return
        self._saved = snapshot
        self._store.async_delay_save(lambda: snapshot, SAVE_DELAY_S)

    async def async_flush(self) -> None:
        """Write any scheduled save now."""
        if self._saved is not None:
            await self._store.async_save(self._saved)


async def async_remove_settings(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the saved settings of a removed config entry."""
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}").async_remove()
