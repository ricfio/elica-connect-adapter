"""Tests for downloadable integration diagnostics."""

from types import SimpleNamespace

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.elica_connect_adapter.const import DOMAIN
from custom_components.elica_connect_adapter.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import DEVICE_ID, create_mock_device


async def test_diagnostics_include_state_without_sensitive_identifiers(
    hass: HomeAssistant,
) -> None:
    """Diagnostics retain useful state but omit credentials, IDs, and payloads."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"username": "private-user@example.com", "password": "private-password"},
        options={"scan_interval": 60},
    )
    device = create_mock_device(
        id=DEVICE_ID,
        dataModel={"64": 1, "110": 2},
    )
    coordinator = SimpleNamespace(
        data={
            "devices": {DEVICE_ID: device},
            "mqtt_stats": {
                "connected": True,
                "total_messages": 7,
                "last_message_timestamp": "2027-01-01T00:00:00+00:00",
                "last_message_payload": "private-mqtt-payload",
            },
        },
        last_update_success=True,
        update_interval=None,
    )
    hass.data[DOMAIN] = {entry.entry_id: {"coordinator": coordinator}}

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    serialized = repr(diagnostics)

    assert diagnostics["mqtt"]["total_messages"] == 7
    assert diagnostics["devices"][0]["capabilities"] == {"64": 1, "110": 2}
    assert "private-user@example.com" not in serialized
    assert "private-password" not in serialized
    assert device.uid not in serialized
    assert device.cuid not in serialized
    assert "private-mqtt-payload" not in serialized
