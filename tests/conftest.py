"""Shared fixtures."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goes_bridge.const import DOMAIN

NOW = "2026-12-20T16:30:00+00:00"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(hass, enable_custom_integrations):
    """Let Home Assistant load the integration, and report in °F/mph/inHg like the source."""
    hass.config.units = US_CUSTOMARY_SYSTEM


@pytest.fixture
def state() -> dict:
    return json.loads((Path(__file__).parent / "fixtures" / "state.json").read_text())


@pytest.fixture
def client(state):
    """Replace the HTTP calls of the client with the recorded snapshot."""
    with (
        patch(
            "custom_components.goes_bridge.coordinator.GoesBridgeClient.async_get_state",
            return_value=state,
        ) as get_state,
        patch(
            "custom_components.goes_bridge.coordinator.GoesBridgeClient.async_get_image",
            return_value=b"\xff\xd8jpeg",
        ) as get_image,
    ):
        yield {"state": get_state, "image": get_image}


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Vitality GOES",
        unique_id="xyz_xxz001",
        data={"host": "station.example", "port": 8765},
    )
