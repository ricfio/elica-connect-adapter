"""Tests for the Elica data update coordinator."""

import json
import logging
from unittest.mock import MagicMock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.elica_connect_adapter.const import DOMAIN
from custom_components.elica_connect_adapter.coordinator import (
    ElicaConnectCoordinator,
)

from .conftest import DEVICE_ID, create_mock_device


async def test_mqtt_payload_is_not_logged_or_retained(hass, caplog):
    """MQTT diagnostics omit raw message contents."""
    device = create_mock_device(id=DEVICE_ID)
    coordinator = ElicaConnectCoordinator(
        hass, MagicMock(), MockConfigEntry(domain=DOMAIN)
    )
    coordinator.data["devices"] = {DEVICE_ID: device}
    payload = json.dumps(
        [{"dataModel": {"64": 1}, "private_value": "mqtt-payload-sentinel"}]
    )

    with caplog.at_level(
        logging.DEBUG,
        logger="custom_components.elica_connect_adapter.coordinator",
    ):
        await coordinator._async_update_from_mqtt(f"elica/{device.cuid}/state", payload)

    assert "mqtt-payload-sentinel" not in caplog.text
    assert "last_message_payload" not in coordinator.data["mqtt_stats"]
