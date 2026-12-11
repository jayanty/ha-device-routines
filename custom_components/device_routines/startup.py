"""What a person sees when Device Routines cannot start (decision L87).

Home Assistant reports an integration that fails to import, or whose entry fails to set
up, in its log only: the entry reads "Not loaded" or "Failed to set up" and nothing on
screen says why. Core 2026.11 moved a name the adapter imported, the package stopped
importing, and that was all there was to see.

So the package's `__init__` imports this module and `const` and nothing else of the
integration, and everything else loads behind it:

- `import_failure` imports every module of the package and returns the first one that
  fails, with the error in one line and the integration's own line it came from. It
  reads files, so it runs in the import executor (`async_import_failure`).
- `async_report` raises the one `setup_failed` Repairs issue, which names the installed
  version, the core version, the error and the line, logs the traceback once per
  distinct failure, and returns the `ConfigEntryError` that puts the same reason on the
  entry in Settings, Devices and services.
- `async_clear` deletes the issue once the entry has loaded, or is removed.

Like every module but the adapter, this one uses the public core only (the issue
registry, the exceptions, the loader), and as little of it as it can: what it imports is
what must not move for a failure to be reported at all.
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import logging
from pathlib import Path
import pkgutil
import traceback
from typing import Final

from homeassistant.const import __version__ as HA_VERSION  # noqa: N812
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import async_get_loaded_integration

from .const import DOMAIN, ISSUES_URL, TROUBLESHOOTING_URL

_LOGGER = logging.getLogger(__name__)

SETUP_FAILED: Final = "setup_failed"

_PACKAGE_DIR: Final = Path(__file__).resolve().parent
# Long enough for an import error with both names in it, short enough for a card.
_MAX_ERROR: Final = 300
_UNKNOWN_LINE: Final = "-"


@dataclass(frozen=True, slots=True)
class Failure:
    """Why the integration cannot start: the error, its line here and the traceback."""

    error: str
    where: str
    trace: str


def _own_line(error: BaseException) -> str:
    """Return the deepest line of the integration's own code in the traceback."""
    for frame in reversed(traceback.extract_tb(error.__traceback__)):
        path = Path(frame.filename)
        if path.is_relative_to(_PACKAGE_DIR):
            return f"{path.relative_to(_PACKAGE_DIR).as_posix()}, line {frame.lineno}"
    return _UNKNOWN_LINE


def describe(error: BaseException) -> Failure:
    """Return an error as one line, the line of this integration it came from, and all of it."""
    text = " ".join(f"{type(error).__name__}: {error}".split())
    if len(text) > _MAX_ERROR:
        text = text[: _MAX_ERROR - 3] + "..."
    trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    return Failure(error=text, where=_own_line(error), trace=trace)


def import_failure() -> Failure | None:
    """Import every module of the integration; return the first failure, or None.

    A module that imported before is not read again, so the check costs nothing once
    the integration runs. Blocking on the first call: run it in the import executor.
    """
    package = __package__ or ""
    for module in sorted(pkgutil.iter_modules([str(_PACKAGE_DIR)]), key=lambda found: found.name):
        try:
            importlib.import_module(f"{package}.{module.name}")
        except Exception as error:  # noqa: BLE001  # whatever a module raises is the finding
            return describe(error)
    return None


async def async_import_failure(hass: HomeAssistant) -> Failure | None:
    """Return why the integration's modules do not import on this core, or None."""
    return await hass.async_add_import_executor_job(import_failure)


@callback
def async_report(hass: HomeAssistant, failure: Failure) -> ConfigEntryError:
    """Raise `setup_failed` for a failure and return the error that names it on the entry."""
    version = str(async_get_loaded_integration(hass, DOMAIN).version or "0.0.0")
    reason = {
        "version": version,
        "ha_version": HA_VERSION,
        "error": failure.error,
        "where": failure.where,
    }
    known = ir.async_get(hass).async_get_issue(DOMAIN, SETUP_FAILED)
    placeholders = {**reason, "issues_url": ISSUES_URL}
    if known is None or known.translation_placeholders != placeholders:
        _LOGGER.error(
            "Device Routines %s cannot start on Home Assistant %s: %s (%s)\n%s",
            version,
            HA_VERSION,
            failure.error,
            failure.where,
            failure.trace,
        )
    ir.async_create_issue(
        hass,
        DOMAIN,
        SETUP_FAILED,
        is_fixable=False,
        is_persistent=False,
        learn_more_url=TROUBLESHOOTING_URL,
        severity=ir.IssueSeverity.ERROR,
        translation_key=SETUP_FAILED,
        translation_placeholders=placeholders,
    )
    return ConfigEntryError(
        translation_domain=DOMAIN,
        translation_key=SETUP_FAILED,
        translation_placeholders=reason,
    )


@callback
def async_clear(hass: HomeAssistant) -> None:
    """Delete `setup_failed`: the entry loaded, or is gone."""
    ir.async_delete_issue(hass, DOMAIN, SETUP_FAILED)
