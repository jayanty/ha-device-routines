"""Constants shared across the integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "device_routines"
INTEGRATION_TITLE: Final = "Device Routines"

# Where a person reads on, or reports, when an issue has no fix flow. In this module so
# that `startup.py` can name them without importing anything else (decision L87).
TROUBLESHOOTING_URL: Final = (
    "https://github.com/jayanty/ha-device-routines/blob/main/docs/user-guide.md#troubleshooting"
)
ISSUES_URL: Final = "https://github.com/jayanty/ha-device-routines/issues"

# The hub device that holds the house wide entities (PRD 4.4).
HUB_IDENTIFIER: Final = "hub"
HUB_MODEL: Final = "Hub"

# Platforms forwarded to the config entry, in setup order. Later phases append their
# platforms here.
PLATFORMS: Final[list[Platform]] = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.BUTTON,
    Platform.DATETIME,
]

# Health sensor states (TECH_SPEC 10.3).
HEALTH_OK: Final = "ok"
HEALTH_DEGRADED: Final = "degraded"
HEALTH_ERROR: Final = "error"
HEALTH_STATES: Final[list[str]] = [HEALTH_OK, HEALTH_DEGRADED, HEALTH_ERROR]

# How the running code reached this instance (TECH_SPEC 4.10).
CHANNEL_DEV: Final = "dev"
CHANNEL_HACS: Final = "hacs"
CHANNEL_UNKNOWN: Final = "unknown"

# The config entry data key holding the integration's system user (decision L23).
CONF_SYSTEM_USER_ID: Final = "system_user_id"

# Bus events the manager fires when a routine becomes paused or skipping and when that
# ends (PRD FR-R17; the trigger platform of Build A lane 13 listens to them). Data:
# `device_id`, `automation_id` and `until` (the Paused until value, ISO 8601).
EVENT_PAUSED: Final = "device_routines_paused"
EVENT_RESUMED: Final = "device_routines_resumed"

# Device page entity keys whose entity ids the blueprint reads (TECH_SPEC 4.5): the
# manager registers both at opt in, before the platforms add the entities.
KEY_MANUAL_OVERRIDE: Final = "manual_override"
KEY_PAUSED_UNTIL: Final = "paused_until"

# The platform of every device page entity key (TECH_SPEC 4.5), so a key and a device id
# name one registry entry.
ENTITY_PLATFORMS: Final[Mapping[str, str]] = {
    "schedule": Platform.SENSOR,
    "routine": Platform.SWITCH,
    "on_time": Platform.TIME,
    "off_time": Platform.TIME,
    # The sun companions of the two times (FR-R10): a kind select and an offset number.
    "on_kind": Platform.SELECT,
    "off_kind": Platform.SELECT,
    "on_sun_offset": Platform.NUMBER,
    "off_sun_offset": Platform.NUMBER,
    "days": Platform.SELECT,
    "turn_off_after": Platform.NUMBER,
    "turn_back_on_after": Platform.NUMBER,
    "catch_up": Platform.SWITCH,
    "respect_manual": Platform.SWITCH,
    "skip_next": Platform.BUTTON,
    "resume": Platform.BUTTON,
    KEY_PAUSED_UNTIL: Platform.DATETIME,
    KEY_MANUAL_OVERRIDE: Platform.SWITCH,
    "target": Platform.SELECT,
}

# The attribute naming why a device page control is unavailable (TECH_SPEC 4.5).
ATTR_REASON: Final = "reason"
