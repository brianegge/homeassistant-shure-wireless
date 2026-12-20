"""Constants for the Shure Wireless integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "shure_wireless"

DEFAULT_PORT: Final = 2202

HEARTBEAT_INTERVAL: Final = 60

# A receiver that loses power never closes its TCP connection, and writes to it
# keep "succeeding" until the kernel gives up retransmitting (about 15 minutes).
# A live receiver answers every heartbeat's GETs and pushes a SAMPLE every 30 s,
# so silence for two heartbeats means it is gone.
STALE_TIMEOUT: Final = 2 * HEARTBEAT_INTERVAL

PLATFORMS: Final[list[str]] = ["binary_sensor", "button", "number", "sensor", "switch"]

# Entities an SLX-D / SLX-D+ receiver can never fill: its command set has no remote
# mute, feedback reduction, squelch, TX power or offset, battery health, per-antenna
# levels, or settable panel lock. Keys are unique-ID suffixes: per channel they
# follow "{entry_id}_ch{n}_", the receiver-level one follows "{entry_id}_".
SLXD_UNSUPPORTED_CHANNEL_KEYS: Final = frozenset(
    {
        "tx_mute",
        "audio_mute",
        "audio_mute_control",
        "battery_health",
        "feedback_reduction",
        "antenna",
        "tx_rf_power",
        "tx_offset",
        "squelch",
    }
)
SLXD_UNSUPPORTED_RECEIVER_KEYS: Final = frozenset({"panel_lock"})
