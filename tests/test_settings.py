"""Tests for keeping a receiver's settings while it is switched off."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shure_wireless.const import DOMAIN
from custom_components.shure_wireless.shure_client import ShureClient

from .conftest import MOCK_HOST, MOCK_NUM_CHANNELS, MOCK_PORT

KEPT = {"ch1_audio_gain": "12", "ch1_name": "Mic 1", "ch1_frequency": "470.125"}
NOT_KEPT = ("ch1_battery", "ch1_rf_level", "ch1_audio_gain_control", "rf_band")


def _state(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> str:
    """Return the state of the entity with this unique ID suffix."""
    unique_id = f"{entry.entry_id}_{key}"
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if entity.unique_id == unique_id:
            return hass.states.get(entity.entity_id).state
    raise AssertionError(f"{unique_id} not found")


def _saved(gain: int = 12, channels: int = MOCK_NUM_CHANNELS) -> dict[str, Any]:
    """Return a storage file as written by the integration."""
    return {
        "version": 1,
        "minor_version": 1,
        "data": {
            "receiver": {"model": "SLXD4D+", "firmware_version": "2.0.38.9"},
            "channels": {
                str(ch): {
                    "name": f"Mic {ch}",
                    "frequency": "470.125",
                    "group": "",
                    "channel_num": "",
                    "audio_gain": gain,
                }
                for ch in range(1, channels + 1)
            },
        },
    }


async def _setup_offline(hass: HomeAssistant, entry: MockConfigEntry, error: Exception) -> ShureClient:
    """Set up the entry with a real client whose receiver can't be reached."""
    client = ShureClient(MOCK_HOST, MOCK_PORT, MOCK_NUM_CHANNELS)
    client.connect = AsyncMock(side_effect=error)
    with patch("custom_components.shure_wireless.ShureClient", return_value=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return client


async def test_settings_kept_when_switched_off(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_setup_entry: MagicMock
) -> None:
    """Settings stay when the connection drops; live readings and controls don't."""
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    mock_setup_entry.connected = False
    mock_setup_entry.connect = AsyncMock(side_effect=OSError("unreachable"))
    await mock_config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    for key, value in KEPT.items():
        assert _state(hass, mock_config_entry, key) == value
    for key in NOT_KEPT:
        assert _state(hass, mock_config_entry, key) == STATE_UNAVAILABLE


async def test_settings_survive_restart_while_off(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, hass_storage: dict[str, Any]
) -> None:
    """With the receiver off at startup, the saved settings are shown, then refreshed."""
    hass_storage[f"{DOMAIN}.{mock_config_entry.entry_id}"] = _saved()
    client = await _setup_offline(hass, mock_config_entry, OSError("unreachable"))

    assert mock_config_entry.state is ConfigEntryState.LOADED
    for key, value in KEPT.items():
        assert _state(hass, mock_config_entry, key) == value
    for key in NOT_KEPT:
        assert _state(hass, mock_config_entry, key) == STATE_UNAVAILABLE

    # Switched on again, with the gain changed on the front panel
    async def connect() -> None:
        client._connected = True
        client._last_rx = float("inf")
        client._process_line("REP RF_BAND {G57}")
        client._process_line("REP 1 AUDIO_GAIN 020")

    client.connect = AsyncMock(side_effect=connect)
    client.send_command = AsyncMock()
    await mock_config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, mock_config_entry, "ch1_audio_gain") == "2"
    assert _state(hass, mock_config_entry, "rf_band") == "G57"

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    data = hass_storage[f"{DOMAIN}.{mock_config_entry.entry_id}"]["data"]
    assert data["channels"]["1"]["audio_gain"] == 2


@pytest.mark.parametrize(
    ("saved", "error"),
    [
        (None, OSError("unreachable")),
        (_saved(channels=1), OSError("unreachable")),
        (_saved(), ConnectionRefusedError("refused")),
    ],
    ids=["nothing saved", "channel count changed", "network control disabled"],
)
async def test_setup_retries(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    saved: dict[str, Any] | None,
    error: Exception,
) -> None:
    """Setup still retries when the saved settings can't stand in for the receiver."""
    if saved:
        hass_storage[f"{DOMAIN}.{mock_config_entry.entry_id}"] = saved
    await _setup_offline(hass, mock_config_entry, error)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_incomplete_settings_not_saved(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_setup_entry: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """Nothing is saved until every channel has reported."""
    mock_setup_entry.channels[2].audio_gain = None
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert f"{DOMAIN}.{mock_config_entry.entry_id}" not in hass_storage


async def test_saved_settings_removed_with_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_setup_entry: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """Removing the entry deletes its file."""
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert f"{DOMAIN}.{mock_config_entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(mock_config_entry.entry_id)
    assert f"{DOMAIN}.{mock_config_entry.entry_id}" not in hass_storage
