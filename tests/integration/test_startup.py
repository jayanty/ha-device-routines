"""A start that fails says why, on screen (decision L87, `startup.py`).

The first test is the live finding of 2026-12-10 kept as a harness test: core 2026.11
moved a name the adapter imported from the timer component, so after an update to core
2026.12 the package stopped importing, and Home Assistant showed "Not loaded" with the
reason in its log only.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import importlib
import json
from pathlib import Path
import re
import string
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

from homeassistant.components import timer
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import __version__ as HA_VERSION  # noqa: N812
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import async_get_integration
import pytest
from pytest_homeassistant.common import MockConfigEntry

import custom_components.device_routines as doorway
from custom_components.device_routines import migration, runtime, startup
from custom_components.device_routines.const import DOMAIN, ISSUES_URL, TROUBLESHOOTING_URL
from custom_components.device_routines.store import RoutineStore

COMPONENT = Path(startup.__file__).resolve().parent
HEALTH = "sensor.device_routines_health"
# What the adapter of 1.0.1 did on its line 52, against a core that moved the name.
MOVED_NAME = "\n" * 51 + "from homeassistant.components.timer import NO_SUCH_NAME\n"
MOVED_NAME_ERROR = (
    "ImportError: cannot import name 'NO_SUCH_NAME' from 'homeassistant.components.timer'"
)
LOG_LINE = "cannot start on Home Assistant"


ADAPTER = f"{doorway.__name__}.ha_adapter"


def adapter_that_does_not_import(name: str) -> ModuleType:
    """Import a module as `startup` does, the adapter failing as it did on 2026-12-10."""
    if name == ADAPTER:
        exec(compile(MOVED_NAME, str(COMPONENT / "ha_adapter.py"), "exec"), {})  # noqa: S102
    return importlib.import_module(name)


@pytest.fixture
def broken_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the adapter fail to import, for `startup` only."""
    monkeypatch.setattr(
        startup, "importlib", SimpleNamespace(import_module=adapter_that_does_not_import)
    )


@pytest.fixture
def adapter_gone() -> Iterator[None]:
    """Import the integration afresh where no import of the adapter succeeds.

    `broken_adapter` fails the check of `startup` alone. This fails every import of the
    adapter, as the newer core did: the manager's too, and with it any module that imports
    the manager before the check runs.
    """
    package = doorway.__name__
    parent, _, name = package.rpartition(".")
    own = [found for found in sys.modules if found == package or found.startswith(f"{package}.")]
    saved = {found: sys.modules.pop(found) for found in own}
    sys.modules[ADAPTER] = None  # type: ignore[assignment]  # how Python marks "cannot import"
    try:
        yield
    finally:
        for found in [found for found in sys.modules if found.startswith(f"{package}.")]:
            del sys.modules[found]
        sys.modules.update(saved)
        setattr(sys.modules[parent], name, doorway)


def issue_of(hass: HomeAssistant) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, startup.SETUP_FAILED)


def entry_state(hass: HomeAssistant, entry: MockConfigEntry) -> ConfigEntryState:
    """Read the state afresh, so a type checker cannot narrow it across a reload."""
    found = hass.config_entries.async_get_entry(entry.entry_id)
    assert found is not None
    return found.state


async def set_up(hass: HomeAssistant, entry: MockConfigEntry) -> bool:
    entry.add_to_hass(hass)
    loaded = await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return loaded


# --------------------------------------------------------------------------------------
# The import check
# --------------------------------------------------------------------------------------


def test_every_module_of_the_integration_imports_on_this_core() -> None:
    """The check itself, on the pinned core: the canary of every core after it."""
    assert startup.import_failure() is None


def test_a_failure_names_the_error_and_the_integrations_own_line() -> None:
    with pytest.raises(ImportError) as raised:
        adapter_that_does_not_import(ADAPTER)

    failure = startup.describe(raised.value)

    assert failure.error.startswith(MOVED_NAME_ERROR)
    assert failure.where == "ha_adapter.py, line 52"
    assert "Traceback (most recent call last)" in failure.trace
    assert "NO_SUCH_NAME" in failure.trace


def test_an_error_outside_the_integration_has_no_line_and_a_long_one_is_cut() -> None:
    try:
        raise ValueError("far\n  too   long " + "x" * 400)  # noqa: TRY301
    except ValueError as error:
        failure = startup.describe(error)

    assert failure.where == "-"
    assert failure.error.startswith("ValueError: far too long xxx")
    assert len(failure.error) == 300
    assert failure.error.endswith("...")


@pytest.mark.usefixtures("broken_adapter")
def test_the_import_check_returns_the_first_module_that_fails() -> None:
    failure = startup.import_failure()

    assert failure is not None
    assert failure.where == "ha_adapter.py, line 52"


# --------------------------------------------------------------------------------------
# A module that does not import: the failure of 2026-12-10
# --------------------------------------------------------------------------------------


@pytest.mark.usefixtures("broken_adapter")
async def test_a_module_that_does_not_import_is_reported_in_repairs_and_on_the_entry(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    assert not await set_up(hass, mock_config_entry)

    integration = await async_get_integration(hass, DOMAIN)
    reason = {
        "version": str(integration.version),
        "ha_version": HA_VERSION,
        "error": f"{MOVED_NAME_ERROR} ({timer.__file__})",
        "where": "ha_adapter.py, line 52",
    }
    issue = issue_of(hass)
    assert issue is not None
    assert issue.active
    assert not issue.is_fixable
    assert issue.severity is ir.IssueSeverity.ERROR
    assert issue.learn_more_url == TROUBLESHOOTING_URL
    assert issue.translation_key == startup.SETUP_FAILED
    assert issue.translation_placeholders == {**reason, "issues_url": ISSUES_URL}
    # The entry says the same thing where a person looks first.
    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_config_entry.error_reason_translation_key == startup.SETUP_FAILED
    assert mock_config_entry.error_reason_translation_placeholders == reason
    assert MOVED_NAME_ERROR in (mock_config_entry.reason or "")
    assert "ha_adapter.py, line 52" in (mock_config_entry.reason or "")
    # Nothing of the integration came up, and the log holds the traceback once, although
    # the component's setup and the entry's both met the failure.
    assert hass.states.get(HEALTH) is None
    assert not hass.services.has_service(DOMAIN, "pause")
    assert caplog.text.count(LOG_LINE) == 1
    assert "Traceback (most recent call last)" in caplog.text


@pytest.mark.usefixtures("adapter_gone")
async def test_an_adapter_no_module_can_import_still_reaches_the_entry_with_its_reason(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Home Assistant imports the config flow before it sets the entry up.

    Were the flow to import the manager, the entry would read "Import error" and no more.
    """
    assert not await set_up(hass, mock_config_entry)

    issue = issue_of(hass)
    assert issue is not None
    placeholders = issue.translation_placeholders or {}
    assert placeholders["error"].startswith("ModuleNotFoundError: import of ")
    assert "ha_adapter" in placeholders["error"]
    assert re.fullmatch(r"\w+\.py, line \d+", placeholders["where"])
    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_config_entry.error_reason_translation_key == startup.SETUP_FAILED
    assert "ha_adapter" in (mock_config_entry.reason or "")
    assert placeholders["where"] in (mock_config_entry.reason or "")
    assert sys.modules[f"{doorway.__name__}.config_flow"] is not None


@pytest.mark.usefixtures("broken_adapter")
async def test_a_migration_is_refused_and_a_removal_still_works_when_nothing_imports(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    # Home Assistant has the integration from its loader before it calls into it.
    await async_get_integration(hass, DOMAIN)

    assert await doorway.async_migrate_entry(hass, mock_config_entry) is False
    assert issue_of(hass) is not None

    # Removing the entry cannot apply On removal, and takes the issue with it.
    await doorway.async_remove_entry(hass, mock_config_entry)
    assert issue_of(hass) is None


async def test_the_doorway_hands_a_migration_to_the_migration_module(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Any] = []

    async def migrate(_hass: HomeAssistant, entry: Any) -> bool:
        asked.append(entry)
        return True

    monkeypatch.setattr(migration, "async_migrate_entry", migrate)

    assert await doorway.async_migrate_entry(hass, mock_config_entry) is True
    assert asked == [mock_config_entry]
    assert issue_of(hass) is None


# --------------------------------------------------------------------------------------
# A setup that raises
# --------------------------------------------------------------------------------------


def failing_load(error: Exception) -> Callable[[RoutineStore], Any]:
    async def async_load(_store: RoutineStore) -> None:
        raise error

    return async_load


async def test_a_setup_that_raises_is_reported_and_the_next_good_start_clears_it(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(RoutineStore, "async_load", failing_load(RuntimeError("store unreadable")))
        assert not await set_up(hass, mock_config_entry)

    issue = issue_of(hass)
    assert issue is not None
    placeholders = issue.translation_placeholders or {}
    assert placeholders["error"] == "RuntimeError: store unreadable"
    assert placeholders["where"].startswith("runtime.py, line ")
    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert "RuntimeError: store unreadable" in (mock_config_entry.reason or "")
    assert caplog.text.count(LOG_LINE) == 1
    # The actions were registered before the entry failed: they answer that it is not loaded.
    assert hass.services.has_service(DOMAIN, "pause")

    assert await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert entry_state(hass, mock_config_entry) is ConfigEntryState.LOADED
    assert issue_of(hass) is None
    health = hass.states.get(HEALTH)
    assert health is not None
    assert health.state == "ok"


async def test_home_assistants_own_setup_errors_keep_their_meaning(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not ready means try again: it is no failure to report."""
    monkeypatch.setattr(RoutineStore, "async_load", failing_load(ConfigEntryNotReady("later")))

    assert not await set_up(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert issue_of(hass) is None


async def test_removing_a_loaded_entry_applies_on_removal_through_the_doorway(
    hass: HomeAssistant, init_integration: MockConfigEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    removed: list[Any] = []

    async def remove(_hass: HomeAssistant, entry: Any) -> None:
        removed.append(entry)

    monkeypatch.setattr(runtime, "async_remove_entry", remove)

    await doorway.async_remove_entry(hass, init_integration)

    assert removed == [init_integration]


# --------------------------------------------------------------------------------------
# The strings
# --------------------------------------------------------------------------------------


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_the_issue_and_the_entry_reason_use_exactly_the_placeholders_given() -> None:
    strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    issue = strings["issues"][startup.SETUP_FAILED]
    reason = {"version", "ha_version", "error", "where"}

    assert fields(issue["title"]) == set()
    assert fields(issue["description"]) == reason | {"issues_url"}
    assert fields(strings["exceptions"][startup.SETUP_FAILED]["message"]) == reason
