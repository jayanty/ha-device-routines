"""The loaded entry: its runtime data, and how it is set up, unloaded and removed.

A zero field config entry, the hub device with its Health sensor, diagnostics, the
SummaryCoordinator that puts a Schedule sensor on every device an automation acts on, and
the RoutineManager (Build A lane 5) that turns device settings into managed automations
and keeps them healthy. Everything the entry owns hangs on `entry.runtime_data`; nothing
is kept in `hass.data`.

The package's `__init__` calls into this module only after every module of the
integration imported (`startup.py`, decision L87), so a core this code does not load on
is reported in Repairs instead of only in the log.

Setup order: the Store loads, the manager starts (it reconciles at once in a running
instance, or after the started event while Home Assistant boots), the platforms come up
on the reconciled state, the summary starts, so its first index already sees the
routines, and the console panel is registered last, once everything it calls exists.

Removing the entry applies On removal (PRD 8.2, TECH_SPEC 4.12, Build A lane 10) in
`async_remove_entry`, after the entry unloaded: one call into
`maintenance.async_remove_integration`, where the removal logic lives (decision L51).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import ha_adapter, health, maintenance, panel, repairs, websocket_api
from .attribution import Attributor
from .const import DOMAIN, PLATFORMS
from .ha_adapter import AdapterReport
from .health import HealthMonitor
from .manager import RoutineManager
from .sentence import load_phrases
from .services import async_setup_services
from .settings import GlobalSettings, from_options
from .store import RoutineStore
from .summary import SummaryCoordinator

if TYPE_CHECKING:
    from . import DeviceRoutinesConfigEntry


@dataclass(frozen=True, slots=True)
class DeviceRoutinesRuntimeData:
    """What the loaded entry owns."""

    version: str
    health: HealthMonitor
    settings: GlobalSettings
    adapter: AdapterReport
    summary: SummaryCoordinator
    store: RoutineStore
    manager: RoutineManager


async def async_setup(hass: HomeAssistant, config: ConfigType) -> None:
    """Register the actions (quality rule `action-setup`); the rest waits for an entry."""
    async_setup_services(hass)


async def async_setup_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> None:
    """Build the runtime data, start the manager and set up the platforms."""
    integration = await async_get_integration(hass, DOMAIN)
    version = str(integration.version or "0.0.0")
    settings = from_options(entry.options)
    phrases = await hass.async_add_executor_job(load_phrases, hass.config.language)
    store = RoutineStore(hass)
    await store.async_load()
    summary = SummaryCoordinator(hass, entry.entry_id, settings, phrases)
    adapter = ha_adapter.check(hass)
    repairs.async_sync_adapter_issue(hass, adapter)
    manager = RoutineManager(hass, entry, store, summary, Attributor)
    # Health follows the manager from before its first reconcile (Build A lane 15).
    monitor = await health.async_start_monitor(hass, version, manager)
    entry.async_on_unload(monitor.async_stop)
    entry.runtime_data = DeviceRoutinesRuntimeData(
        version=version,
        health=monitor,
        settings=settings,
        adapter=adapter,
        summary=summary,
        store=store,
        manager=manager,
    )
    websocket_api.async_register(hass)
    await manager.async_start()
    entry.async_on_unload(manager.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await summary.async_start()
    entry.async_on_unload(summary.async_stop)
    await panel.async_register_panel(hass)


async def async_unload_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> bool:
    """Take the platforms down and the panel; the manager and the summary stop on unload."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        panel.async_unregister_panel(hass)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: DeviceRoutinesConfigEntry) -> None:
    """Apply On removal, then remove what the integration created (L51, maintenance.py)."""
    await maintenance.async_remove_integration(hass, entry)
