"""Shared fixtures: a config entry for the integration, set up the way a user's system does."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.device_routines.config_flow import DeviceRoutinesConfigFlow
from custom_components.device_routines.const import DOMAIN, INTEGRATION_TITLE


@pytest.fixture
def hass_config_dir(tmp_path_factory: pytest.TempPathFactory) -> str:
    """Give every test its own empty config directory.

    Setting the integration up installs the routine blueprint into the config directory
    (TECH_SPEC 7 step 2); the harness default is one directory under `tests/` shared by
    every test, so each test writes into its own temporary one instead, apart from
    `tmp_path`, which tests use for their own files. The harness `hass` fixture loads
    `custom_components/device_routines` by itself (decision L86).
    """
    return str(tmp_path_factory.mktemp("config"))


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return the single config entry the zero field flow creates."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=INTEGRATION_TITLE,
        data={},
        options={},
        unique_id=DOMAIN,
        entry_id="device-routines-test-entry",
        minor_version=DeviceRoutinesConfigFlow.MINOR_VERSION,
    )


@pytest.fixture
async def init_integration(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Set the integration up and return its loaded entry."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_config_entry
