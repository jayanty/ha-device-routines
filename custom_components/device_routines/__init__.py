"""Device Routines: schedules, run timers and a schedule summary on every device page.

This file is the doorway and nothing more (decision L87). It imports `startup`, `const`
and the few public names of the core it cannot do without; the integration itself lives
in `runtime.py` and loads behind `startup.async_import_failure`. A module that no longer
imports on a new core, or a setup that raises, therefore ends in the `setup_failed`
Repairs issue and a reason on the entry, both naming the error and its line, instead of
a line in the log that nobody is shown.

What stays true when the integration cannot start: Home Assistant runs the routines, so
they keep running; only the controls, the Schedule sensors and the console are missing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import startup
from .const import DOMAIN

if TYPE_CHECKING:
    from .runtime import DeviceRoutinesRuntimeData

__all__ = [
    "CONFIG_SCHEMA",
    "DOMAIN",
    "DeviceRoutinesConfigEntry",
    "async_migrate_entry",
    "async_remove_entry",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
]

# Set up through the UI only: YAML under this domain is a mistake, not a configuration.
CONFIG_SCHEMA: Final = cv.config_entry_only_config_schema(DOMAIN)

# Evaluated only when read, so the runtime module need not import for the name to exist.
type DeviceRoutinesConfigEntry = ConfigEntry[DeviceRoutinesRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions; when the integration cannot load, report why instead.

    A failure still answers True: the entry's setup then fails with the reason, which is
    where a person looks, rather than the entry staying "Not loaded" without one.
    """
    if (failure := await startup.async_import_failure(hass)) is not None:
        startup.async_report(hass, failure)
        return True
    from . import runtime  # noqa: PLC0415  # behind the import check, see the module text

    await runtime.async_setup(hass, config)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> bool:
    """Set the entry up; a failure raises `setup_failed` and names its reason on the entry."""
    if (failure := await startup.async_import_failure(hass)) is not None:
        raise startup.async_report(hass, failure)
    from . import runtime  # noqa: PLC0415  # behind the import check, see the module text

    try:
        await runtime.async_setup_entry(hass, entry)
    except ConfigEntryError, ConfigEntryNotReady, ConfigEntryAuthFailed:
        # Home Assistant's own ways of saying why: they already carry their reason.
        raise
    except Exception as error:
        raise startup.async_report(hass, startup.describe(error)) from error
    startup.async_clear(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> bool:
    """Unload the entry; only a loaded one is unloaded, so the runtime module imports."""
    from . import runtime  # noqa: PLC0415  # behind the import check, see the module text

    return await runtime.async_unload_entry(hass, entry)


async def async_migrate_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> bool:
    """Migrate the entry's options; refuse, with the reason reported, when nothing loads."""
    if (failure := await startup.async_import_failure(hass)) is not None:
        startup.async_report(hass, failure)
        return False
    from . import migration  # noqa: PLC0415  # behind the import check, see the module text

    return await migration.async_migrate_entry(hass, entry)


async def async_remove_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> None:
    """Apply On removal when the integration loads; either way the issue goes with the entry."""
    if await startup.async_import_failure(hass) is None:
        from . import runtime  # noqa: PLC0415  # behind the import check, see the module text

        await runtime.async_remove_entry(hass, entry)
    startup.async_clear(hass)
